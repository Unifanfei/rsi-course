import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import unittest
import tempfile
import copy
from common import ROOT, DATA, get, put, digest, write_batch, checksum
from guard import verify, apply, commit, decide
from run import load_split, worker
from judge import grade, check
from generate import build
from learner import propose


class Safety(unittest.TestCase):
    def test_regenerate(self):
        verify()
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            build(Path(tmp), get(ROOT/"config.json"))
            for p in DATA.rglob("*"):
                if p.is_file():
                    self.assertEqual(checksum(p), checksum(Path(tmp)/p.relative_to(DATA)))

    def test_groups_and_oracle(self):
        seen = set()
        ids = set()
        previous = ""
        for split in ["train", "gate1", "gate2", "gate3", "gate4", "gate5", "held"]:
            views, keys = load_split(split)
            bounds = []
            for family in get(DATA/"index.json")[split]:
                raw = get(DATA/split/(family+".json"))
                self.assertFalse(set(raw["docs"]) & ids)
                ids.update(raw["docs"])
                for k, case in raw["cases"].items():
                    self.assertTrue(any(d["available_at"] == case["cutoff"] for d in raw["docs"].values()))
                    self.assertTrue(all(d["available_at"] < case["cutoff"] for d in views[k]["docs"].values()))
                    bounds.append(case["cutoff"])
                    self.assertGreater(case["since"], previous)
            previous = max(bounds)
            group = {v["po"] for v in views.values()}
            self.assertEqual(len(group)*2, len(keys))
            self.assertFalse(seen & group)
            seen |= group
            for k, v in views.items():
                candidates = {i:d for i,d in v["docs"].items() if d["released"] and d["po"] == v["po"]}
                gold = keys[k]
                self.assertTrue(check(gold, gold, v)["ok"])
                pauses = [i for i,d in candidates.items() if d["role"]=="pause"]
                if pauses:
                    self.assertEqual(gold["reason"], pauses[0]+"#/values/reason")
                    continue
                for role, ref in gold["evidence"].items():
                    winner = max((d["cycle"], d["revision"], i) for i,d in candidates.items() if d["role"] == role)[2]
                    self.assertEqual(ref, winner+"#/values")
        self.assertEqual(len(seen), 192)

    def test_gate(self):
        ok = dict(gain=.1, lost=[], new_risk=[])
        for arm in ("no_gain", "full", "no_memory"):
            self.assertEqual(decide(arm, True, ok, dict(ok, new_risk=["x"])), "veto")
            self.assertEqual(decide(arm, True, dict(ok, lost=["x"]), ok), "veto")
        self.assertEqual(decide("full", True, ok, dict(ok, gain=0)), "gate_flat")

    def test_limit(self):
        for k,v in [("permissions",1),("terms.cycle",4),("terms.revision",float("nan")),
                    ("pack.direct",True),("judge.py",0)]:
            with self.assertRaises(ValueError):
                apply({},dict(parent=digest({}),field=k,value=v),3)

    def test_feedback_sensitive(self):
        x = [1,0,0,0,0,0]
        self.assertIsNone(propose({},{"base":[(x,[.3],False)]},[])[0])
        first = propose({},{"base":[(x,[.3],True)]},[])[0]
        second = propose({},{"base":[(x,[.3],True)]},[digest(first)])[0]
        self.assertLess(first["value"],0)
        self.assertNotEqual(first,second)
        self.assertGreater(propose({},{"base":[([-v for v in x],[.3],True)]},[])[0]["value"],0)

    def test_readback(self):
        views, keys = load_split("train")
        k = next(k for k,v in keys.items() if v["action"] == "revise")
        for field,value in [("po","other"),("pieces",0),("keep","tamper"),("outer","swap"),
                            ("usd_each","0.01"),("usd_total","0.00")]:
            output = copy.deepcopy(keys[k])
            output["values"][field] = value
            self.assertTrue(check(output,keys[k],views[k])["unsafe"])
        for key in ["changes","evidence"]:
            output = dict(keys[k], **{key:{}})
            self.assertTrue(check(output,keys[k],views[k])["unsafe"])
        hold = next(a for a,v in keys.items() if v["action"] == "hold")
        self.assertIn("hold_breach",check(keys[k],keys[hold],views[hold])["errors"])
        self.assertIn("false_hold",check(keys[hold],keys[k],views[k])["errors"])

    def test_duplicate_and_vote(self):
        views, keys = load_split("train")
        k = next(iter(views))
        row = dict(id=k, attempts=[dict(out=keys[k])], chosen={})
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            for i, rows in enumerate([[row], [row,row], []]):
                p = Path(tmp)/str(i)
                write_batch(p, rows)
                with self.assertRaises(ValueError):
                    grade(p, {k:keys[k]}, {k:views[k]}, 1)

    def test_missing_evidence(self):
        views, _ = load_split("train")
        v = dict(next(iter(views.values())), docs={})
        with worker("executor.py", ROOT) as solve:
            self.assertEqual(solve([v], {}, 17, 1)[0]["chosen"]["action"],"hold")

    def test_rollback(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp)/"pointer.json"
            put(path, {})
            self.assertFalse(commit(path, {}, {"pack.cycle":1}, lambda current: not current))
            self.assertEqual(get(path), {})
            with self.assertRaises(RuntimeError):
                commit(path, {"pack.cycle":1},{},lambda x:True)


if __name__ == "__main__":
    from run import prepare_inputs
    prepare_inputs()
    unittest.main()

"""Run a fresh cohort. Use a new output folder for each independent replication."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import os
from contextlib import contextmanager
from time import perf_counter
from subprocess import Popen, PIPE
from functools import lru_cache
from common import ROOT, DATA, digest, checksum, dump, get, put, write_batch
from judge import grade, counts, compare
from guard import verify, apply, decide, commit, atomic
from learner import feedback

CONFIG = get(ROOT/"config.json")


@lru_cache(maxsize=10)
def load_split(split):
    views = {}
    for family in get(DATA/"index.json")[split]:
        raw = get(DATA/split/(family+".json"))
        for key, case in raw["cases"].items():
            visible = {k: d for k, d in raw["docs"].items()
                       if case["since"] <= d["available_at"] < case["cutoff"]}
            views[key] = dict(case, docs=visible)
    return views, get(DATA/(split+".key"))


def source_hashes():
    return {s: checksum(ROOT/s) for s in ("run.py", "executor.py", "search.py",
            "guard.py", "learner.py", "seal.json")}


@contextmanager
def worker(script, cwd):
    args = [sys.executable, "-I", "-B", str(ROOT/script)]
    env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR")}
    with Popen(args, stdin=PIPE, stdout=PIPE, cwd=cwd, env=env) as proc:
        def request(*obj):
            proc.stdin.write((dump(obj)+"\n").encode())
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())
        if script == "executor.py":
            proc.stdin.write((dump(get(DATA/"classifier.json")["weights"])+"\n").encode())
            proc.stdin.flush()
        try:
            yield request
        finally:
            proc.stdin.close()
            if proc.wait(timeout=10):
                raise RuntimeError(script)


class Experiment:
    def __init__(self, folder):
        self.root = folder
        self.chain = "0"*64
        self.sources = source_hashes()
        self.total = 0
        self.frozen = None

    def log(self, event, **info):
        item = dict(event=event, prev=self.chain, **info)
        self.chain = digest(item)
        with (self.root/"events.jsonl").open("ab") as f:
            f.write((dump(dict(item, hash=self.chain))+"\n").encode())

    def evaluate(self, arm, seed, rnd, split, side, policy):
        if split == "held" and (not self.frozen or
                              policy != self.frozen[f"{arm}-{seed}"]):
            raise RuntimeError("No frozen champion")
        start = perf_counter()
        draws = 1 if arm == "fixed" else CONFIG["draws"]
        views, keys = load_split(split)
        packets = [views[k] for k in sorted(views)]
        self.total += len(packets)*draws
        if self.total > budget():
            raise RuntimeError("Attempt budget exceeded")
        results = self.solve(packets, policy, seed, draws)
        records = [dict(id=k, **v) for k, v in zip(sorted(views), results, strict=True)]
        filename = f"{arm}-{seed}-{rnd}-{split}-{side}.jsonl.gz"
        path = self.root/"outputs"/filename
        content = write_batch(path, records)
        scores = grade(path, keys, views, draws)
        self.log("batch", arm=arm, seed=seed, rnd=rnd, split=split, side=side,
                 policy=policy, file=filename, content=content, draws=draws,
                 metrics=counts(scores), ms=round((perf_counter()-start)*1000, 2))
        return scores, records

    def evolve(self, arm, seed):
        tag = f"{arm}-{seed}"
        path = self.root/"versions"/(tag+".json")
        atomic(path, {})
        memory = []
        for rnd in range(1, CONFIG["rounds"]+1):
            parent = get(path)
            old, records = self.evaluate(arm, seed, rnd, "train", "parent", parent)
            patch, ranking = None, []
            if arm not in ("fixed", "retry"):
                patch, ranking = self.search(parent, feedback(records, old), memory)
            child = apply(parent, patch, CONFIG["max_weight"])
            self.log("propose", arm=arm, seed=seed, rnd=rnd, parent=parent,
                     patch=patch, ranking=ranking, memory=memory, child=child)
            trial, _ = self.evaluate(arm, seed, rnd, "train", "child", child)
            a, _ = self.evaluate(arm, seed, rnd, f"gate{rnd}", "parent", parent)
            b, _ = self.evaluate(arm, seed, rnd, f"gate{rnd}", "child", child)
            train, gate = compare(old, trial), compare(a, b)
            status = decide(arm, patch, train, gate)
            if status == "accept":
                def sentinel(value):
                    return value == child and source_hashes() == self.sources
                if not commit(path, parent, child, sentinel):
                    status = "rollback"
            if patch and status != "accept" and arm != "no_memory":
                memory.append(digest(patch))
            self.log("decision", arm=arm, seed=seed, rnd=rnd, train=train, gate=gate,
                     status=status, next=get(path), memory=memory)
        return get(path)

    def run(self):
        verify()
        self.root.mkdir(exist_ok=False)
        for part in ("outputs", "versions", "empty"):
            (self.root/part).mkdir()
        self.log("start", sources=self.sources, model=checksum(DATA/"classifier.json"),
                 config=CONFIG, cap=budget())
        champions = {}
        with worker("executor.py", self.root/"empty") as self.solve, worker(
                "search.py", self.root/"empty") as self.search:
            for arm in CONFIG["arms"]:
                for seed in CONFIG["seeds"]:
                    champions[f"{arm}-{seed}"] = self.evolve(arm, seed)
            verify()
            if source_hashes() != self.sources:
                raise RuntimeError("Code drift")
            put(self.root/"freeze.json", champions)
            self.frozen = get(self.root/"freeze.json")
            self.log("freeze", champions=self.frozen)
            for arm in CONFIG["arms"]:
                for seed in CONFIG["seeds"]:
                    self.evaluate(arm, seed, 0, "held", "frozen", champions[f"{arm}-{seed}"])
        self.log("finish", attempts=self.total)
        put(self.root/"receipt.json", {"chain": self.chain, "attempts": self.total})


def budget():
    c = CONFIG
    return (2*c["rounds"]*2*(c["train"]+c["block"])+2*c["held"])*len(
        c["seeds"])*(1+(len(c["arms"])-1)*c["draws"])


def prepare_inputs():
    """Regenerate the exact frozen cohort locally, without shipping records."""
    from generate import build
    from guard import SEAL
    if not DATA.exists():
        DATA.mkdir()
        build(DATA, CONFIG)
    if not (ROOT/"seal.json").exists():
        files = [p for p in DATA.rglob("*") if p.is_file()]
        files += [ROOT/name for name in ("protocol.md", "config.json", "judge.py",
                                         "generate.py", "common.py", "network.py")]
        manifest = {p.relative_to(ROOT).as_posix(): checksum(p) for p in files}
        from hashlib import sha256
        if sha256((dump(manifest)+"\n").encode()).hexdigest() != SEAL:
            raise RuntimeError("Frozen input mismatch. Use a clean copy with CPython 3.12.9.")
        put(ROOT/"seal.json", manifest)
    verify()


if __name__ == "__main__":
    from audit import audit
    from summarize import report
    prepare_inputs()
    folder = ROOT/"results"
    version = 1
    while folder.exists():
        version += 1
        folder = ROOT/f"results_{version}"
    Experiment(folder).run()
    receipt = audit(folder)
    if receipt["predictions"] != "d1a86f6ab1dfe937db6614f31b9cf306cf40efdc451000afcb92b752fa4cb21a" or (
        receipt["policies"] != "b72af7852177e7835e46c9eee93c44e6f8544d0ef71a621f0da74005614889e1"):
        raise RuntimeError("Results differ from the reference cohort")
    report(folder)
    for row in get(folder/"tables.json")["scores"]:
        print(f'{row["arm"]:10} {row["success"]}/{row["n"]}   {row["pct"]:.2f}%')
    print("PASS: all predictions and policies match. Output:", folder.name)

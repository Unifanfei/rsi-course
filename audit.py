"""Offline regrade of every file and reconstruction of the complete policy chain."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
from common import DATA, digest, dump, get, checksum, read_batch, put
from guard import verify, apply, decide
from judge import grade, counts, compare
from learner import feedback, propose
from run import CONFIG, load_split, source_hashes, budget


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit(folder):
    verify()
    lines = (folder/"events.jsonl").read_bytes().splitlines()
    items = iter(map(json.loads, lines))
    prev = "0"*64
    files = set()
    outputs = []
    total = 0

    def event(kind, **fields):
        nonlocal prev
        e = next(items)
        signed = e.pop("hash")
        require(e["prev"] == prev and signed == digest(e), "Broken log")
        prev = signed
        require(e["event"] == kind, kind)
        for key, value in fields.items():
            require(dump(e[key]) == dump(value), key)
        return e

    def batch(rnd, split, side, policy):
        nonlocal total
        draws = 1 if arm == "fixed" else CONFIG["draws"]
        name = f"{arm}-{seed}-{rnd}-{split}-{side}.jsonl.gz"
        path = folder/"outputs"/name
        views, keys = load_split(split)
        records = read_batch(path)
        scores = grade(path, keys, views, draws)
        from hashlib import sha256
        content = sha256("".join(dump(r)+"\n" for r in records).encode()).hexdigest()
        event("batch", arm=arm, seed=seed, rnd=rnd, split=split, side=side,
              policy=policy, file=name, content=content, metrics=counts(scores), draws=draws)
        total += len(keys)*draws
        files.add(name)
        outputs.append(content)
        return scores, records

    event("start", sources=source_hashes(), config=CONFIG,
          model=checksum(DATA/"classifier.json"), cap=budget())
    champions = {}
    for arm in CONFIG["arms"]:
        for seed in CONFIG["seeds"]:
            policy = {}
            memory = []
            tag = f"{arm}-{seed}"
            for rnd in range(1, CONFIG["rounds"]+1):
                a, records = batch(rnd, "train", "parent", policy)
                patch, ranking = None, []
                if arm not in ("fixed", "retry"):
                    patch, ranking = propose(policy, feedback(records, a), memory)
                child = apply(policy, patch, CONFIG["max_weight"])
                event("propose", arm=arm, seed=seed, rnd=rnd, parent=policy, child=child,
                      memory=memory, patch=patch, ranking=ranking)
                b, _ = batch(rnd, "train", "child", child)
                c, _ = batch(rnd, f"gate{rnd}", "parent", policy)
                d, _ = batch(rnd, f"gate{rnd}", "child", child)
                train, gate = compare(a, b), compare(c, d)
                status = decide(arm, patch, train, gate)
                if status == "accept":
                    policy = child
                elif patch and arm != "no_memory":
                    memory.append(digest(patch))
                event("decision", arm=arm, seed=seed, rnd=rnd, train=train, gate=gate,
                      status=status, next=policy, memory=memory)
            require(get(folder/"versions"/(tag+".json")) == policy, "Pointer drift")
            champions[tag] = policy
    event("freeze", champions=champions)
    require(get(folder/"freeze.json") == champions, "Freeze changed")
    for arm in CONFIG["arms"]:
        for seed in CONFIG["seeds"]:
            batch(0, "held", "frozen", champions[f"{arm}-{seed}"])
    event("finish", attempts=budget())
    require(total == budget() and next(items, None) is None, "Budget or trailing rows")
    require(get(folder/"receipt.json") == {"chain": prev, "attempts": total}, "Receipt")
    require({f.name for f in (folder/"outputs").iterdir()} == files, "Extra outputs")
    result = dict(batches=len(files), attempts=total, events=len(lines),
                  predictions=digest(outputs), policies=digest(champions))
    print(dump(result))
    return result


if __name__ == "__main__":
    audit(Path(sys.argv[1] if len(sys.argv)>1 else "results"))

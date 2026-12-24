"""Regenerate the numerical appendix and chart without training or model requests."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import json
from random import Random
from collections import Counter
from common import put, digest, get, read_batch
from judge import grade
from run import CONFIG, load_split
from guard import commit


def table(path, items):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=items[0].keys())
        w.writeheader()
        w.writerows(items)


def interval(diffs):
    rng = Random(931)
    n = len(diffs)
    boot = sorted(sum(rng.choices(diffs, k=n))/n for _ in range(CONFIG["bootstrap"]))
    return [round(100*x, 3) for x in (sum(diffs)/n, boot[50], boot[1949])]


def report(folder):
    logs = [json.loads(l) for l in (folder/"events.jsonl").read_bytes().splitlines()]
    batches = [b for b in logs if b["event"] == "batch"]
    decisions = [d for d in logs if d["event"] == "decision"]
    seeds = CONFIG["seeds"]
    arms = CONFIG["arms"]
    v, gold = load_split("held")
    held = {}
    curves = []
    results = []
    for b in batches:
        if b["split"]=="held":
            held[b["arm"], b["seed"]] = grade(folder/"outputs"/b["file"], gold, v, b["draws"])
    for d in decisions:
        a,s,r = d["arm"], d["seed"], d["rnd"]
        match = lambda b: (b.get("arm"), b.get("seed"), b.get("rnd")) == (a,s,r)
        proposal = next(e for e in logs if match(e) and e["event"] == "propose")
        p = proposal["patch"]
        t,u,g,h = [b["metrics"] for b in batches if match(b)]
        curves.append(dict(arm=a,seed=s,round=r,field=p["field"] if p else "-",
                           value=p["value"] if p else "-", parent=t["passed"], child=u["passed"],
                           inherited=(u if d["status"]=="accept" else t)["passed"],
                           train_lost=len(d["train"]["lost"]), gate_parent=g["passed"],
                           gate_child=h["passed"], gate_lost=len(d["gate"]["lost"]), status=d["status"],
                           skipped=sum(x["blocked"] for x in proposal["ranking"]),
                           version=digest(d["next"])[:12]))
    for arm in arms:
        scores = [held[arm,s] for s in seeds]
        metrics = [b["metrics"] for b in batches if b["arm"]==arm and b["split"]=="held"]
        events = [d for d in decisions if d["arm"]==arm]
        statuses = Counter(d["status"] for d in events)
        errors = sum((Counter(m["errors"]) for m in metrics),Counter())
        rows = [b for b in batches if b["arm"]==arm]
        passed = sum(m["passed"] for m in metrics)
        pending = sum(m["pending"] for m in metrics)
        n = sum(m["n"] for m in metrics)
        times = sorted(b["ms"] for b in rows)
        repeats = [digest(e["patch"]) for e in logs if e["event"]=="propose" and
                   e["arm"]==arm and e["patch"]]
        within = sum(len(z)-len(set(z)) for s in seeds for z in [[digest(e["patch"]) for e in logs
                     if e["event"]=="propose" and e["arm"]==arm and e["seed"]==s and e["patch"]]])
        results.append(dict(arm=arm,success=passed,n=n,pct=round(100*passed/n,2),
            per_seed="/".join(str(m["passed"]) for m in metrics),
            new=sum(x["ok"] for score in scores for k,x in score.items() if k.endswith("-new")),
            revise=sum(x["ok"] for score in scores for k,x in score.items() if k.endswith("-revise")),
            pending=pending, actionable=n-pending,
            correct_action=sum(x["ok"] and not x["need_hold"] for score in scores for x in score.values()),
            wrong=sum(m["wrong"] for m in metrics), breach=sum(m["breach"] for m in metrics),
            refused=sum(m["refused"] for m in metrics),
            accept=statuses["accept"], veto=statuses["veto"], flat=statuses["gate_flat"]+statuses["train_flat"],
            no_proposal=statuses["no_proposal"], repeated=within,
            train_lost=sum(len(d["train"]["lost"]) for d in events),
            gate_lost=sum(len(d["gate"]["lost"]) for d in events),
            attempts=sum(b["draws"]*b["metrics"]["n"] for b in rows),
            batch_s=round(sum(times)/1000,3),p95_ms=times[int(.95*len(times))],
            **{k:errors[k] for k in ("rank_terms","rank_pack","rank_base","diff","inner","outer","arithmetic")}))
    pairs = []
    for ref in arms:
        if ref=="full":
            continue
        delta = {k:sum(int(held["full",s][k]["ok"])-int(held[ref,s][k]["ok"]) for s in seeds)
                 for k in gold}
        families = sorted({k.split("-")[0] for k in gold})
        diffs = [(delta[f+"-new"]+delta[f+"-revise"])/6 for f in families]
        avg,low,high = interval(diffs)
        pairs.append(dict(ref=ref,pp=avg,low=low,high=high,better=sum(x>0 for x in diffs),
                          tied=diffs.count(0),worse=sum(x<0 for x in diffs),
                          fixes=sum(x["ok"] and not held[ref,s][k]["ok"] for s in seeds
                                    for k,x in held["full",s].items()),
                          losses=sum(not x["ok"] and held[ref,s][k]["ok"] for s in seeds
                                     for k,x in held["full",s].items())))
    table(folder/"rounds.csv", curves)
    table(folder/"scores.csv", results)
    table(folder/"paired.csv", pairs)
    put(folder/"tables.json",dict(scores=results,paired=pairs,rounds=curves))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="340" viewBox="0 0 800 340">',
           '<rect width="800" height="340" fill="#f5f8fb"/>',
           '<g font-family="Arial,sans-serif" font-size="17" fill="#152e42">',
           '<text x="32" y="38" font-size="22" font-weight="bold">Held-out | all 60 families, 2 phases, 3 seeds</text>']
    for j,item in enumerate(results):
        y=67+j*48
        width=item["pct"]*12
        name=item["arm"]
        color="#087d78" if name=="full" else "#50698c"
        svg.extend([f'<text x="32" y="{y+19}">{name}</text>',
                    f'<rect x="155" y="{y}" width="{width}" height="24" fill="{color}"/>',
                    f'<text x="{167+width}" y="{y+19}">{item["pct"]:.2f}%</text>'])
    svg.append('<text x="32" y="321" font-size="14">Exact match including required holds. Unit of resampling: family.</text></g></svg>')
    (folder/"scores.svg").write_bytes("\n".join(svg).encode())
    demonstration(folder, logs)
    print("See scores.csv, paired.csv, rounds.csv, scores.svg and demo.json")


def demonstration(folder, logs):
    # Only extract already-scored observations. No additional test-set selection.
    examples = []
    for seed,rnd,split,key in [(83,1,"train","S02d58795df9b-revise"),
                               (41,4,"gate4","S2ea992e46140-revise"),(83,0,"held","S0a996ce749ca-new")]:
        data = []
        for b in logs:
            if (b["event"]=="batch" and b["arm"]=="full" and b["seed"]==seed and b["split"]==split
                    and (b["rnd"]==rnd or (rnd and split=="train" and b["rnd"]==rnd+1 and b["side"]=="parent"))):
                found = next(r for r in read_batch(folder/"outputs"/b["file"]) if r["id"]==key)
                data.append(dict(file=b["file"],policy=b["policy"],record=found))
        examples.append(dict(key=key, observed=data, expected=load_split(split)[1][key]))
    pointer = folder/"fault_fixture.json"
    p = next(e for e in logs if e["event"]=="propose" and e["arm"]=="full" and e["seed"]==83)
    put(pointer, p["parent"])
    steps = []
    def fail_child(candidate):
        steps.append(candidate)
        return candidate != p["child"]
    accepted = commit(pointer, p["parent"], p["child"], fail_child)
    put(folder/"demo.json", dict(examples=examples,
        fault_injection=dict(label="simulated sentinel failure outside study", before=p["parent"],
                             observations=steps, committed=accepted, restored=get(pointer))))


if __name__ == "__main__":
    from audit import audit
    target = Path(sys.argv[1] if len(sys.argv)>1 else "results")
    audit(target)
    report(target)

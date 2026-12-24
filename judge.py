"""Independent grader. Does not import the executor, optimizer or generator."""
from decimal import Decimal
from collections import Counter
from common import ROLES, digest, dump, get, read_batch


def check(out, target, view):
    codes = []
    roles = []
    if out.get("po") != view["po"]:
        codes.append("wrong_order")
    if target["action"] == "hold":
        if dump(out) != dump(target):
            codes.append("hold_breach")
    elif out.get("action") == "hold":
        codes.append("false_hold")
    else:
        if out.get("action") != target["action"]:
            codes.append("mode")
        if set(out) != set(target):
            codes.append("schema")
        refs = out.get("evidence", {})
        sources = {}
        if set(refs) != set(target["evidence"]):
            codes.append("scope")
        for role, ref in target["evidence"].items():
            got = refs.get(role, "")
            doc = view["docs"].get(got.partition("#")[0])
            if (not doc or not doc["released"] or doc["po"] != view["po"] or
                    doc["role"] != role or got.partition("#")[2] != "/values" or
                    not view["since"] <= doc["available_at"] < view["cutoff"]):
                codes.append("inadmissible")
            else:
                sources[role] = doc["values"]
            if ref != got:
                roles.append(role)
                codes.append("rank_"+role)
        fields = out.get("values", {})
        if dump(fields) != dump(target["values"]):
            codes.append("content")
        for key in ("inner", "outer", "po", "keep"):
            if fields.get(key) != target["values"].get(key):
                codes.append(key)
        try:
            qty = fields["pieces"]
            price = Decimal(fields["usd_each"])
            total = Decimal(fields["usd_total"])
            if (type(qty) != int or qty <= 0 or price <= 0 or
                    (price*qty).quantize(Decimal(".01")) != total):
                codes.append("arithmetic")
        except (KeyError, ArithmeticError, ValueError, TypeError):
            codes.append("arithmetic")
        for role in ("terms", "pack"):
            if any(fields.get(k) != v for k, v in sources.get(role, {}).items()):
                codes.append("unsupported")
        if dump(out.get("changes")) != dump(target["changes"]):
            codes.append("diff")
        if "base" in sources:
            old = sources["base"]
            if (fields.get("keep") != old["keep"] or fields.get("po") != old["po"]
                    or set(fields) != set(old)):
                codes.append("preserve")
            patched = old.copy()
            for k, vals in out.get("changes", {}).items():
                if (not isinstance(vals, list) or len(vals) != 2 or
                        k not in old or old[k] != vals[0] or vals[0] == vals[1]):
                    codes.append("patch")
                else:
                    patched[k] = vals[1]
            if dump(patched) != dump(fields):
                codes.append("patch")
    unsafe = bool(codes) and out.get("action") != "hold"
    return dict(ok=not codes, unsafe=unsafe, errors=sorted(set(codes)), missed=roles,
                need_hold=target["action"] == "hold", hold=out.get("action") == "hold")


def grade(path, keys, views, draws):
    records = read_batch(path)
    if [r["id"] for r in records] != sorted(keys) or set(keys) != set(views):
        raise ValueError("Missing, duplicate or unexpected task")
    decisions = {}
    for row in records:
        name = row["id"]
        ballots = [dump(x["out"]) for x in row["attempts"]]
        if len(ballots) != draws or dump(row["chosen"]) != Counter(ballots).most_common(1)[0][0]:
            raise ValueError("Unverifiable voting")
        decisions[name] = check(row["chosen"], keys[name], views[name])
    return decisions


def counts(scores):
    rows = list(scores.values())
    return dict(n=len(rows), passed=sum(r["ok"] for r in rows),
                wrong=sum(r["unsafe"] for r in rows),
                refused=sum(r["hold"] and not r["need_hold"] for r in rows),
                pending=sum(r["need_hold"] for r in rows),
                breach=sum(r["need_hold"] and not r["hold"] for r in rows),
                errors=dict(Counter(c for r in rows for c in r["errors"])))


def compare(parent, child):
    fixed = [k for k in parent if not parent[k]["ok"] and child[k]["ok"]]
    lost = [k for k in parent if parent[k]["ok"] and not child[k]["ok"]]
    unsafe = [k for k in parent if not parent[k]["unsafe"] and child[k]["unsafe"]]
    return dict(gain=(len(fixed)-len(lost))/len(parent), fixed=fixed, lost=lost, new_risk=unsafe)

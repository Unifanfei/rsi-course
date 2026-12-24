"""Data-driven coordinate search. No execution, file access or editable code."""
from common import FEATURES, ROLES, digest


def feedback(records, scores):
    # Discard source content, IDs, monetary values and evaluator targets.
    rows = {r: [] for r in ROLES}
    for record in records:
        status = scores[record["id"]]
        for role, (names, vector) in record["pairs"].items():
            selected = record["chosen"].get("evidence", {}).get(role)
            if not selected:
                continue
            sign = 1 if selected == names[0]+"#/values" else -1
            margins = [a["tools"][role][0]*sign for a in record["attempts"]]
            rows[role].append(([v*sign for v in vector], margins, role in status["missed"]))
    return rows


def propose(policy, rows, banned):
    # A training error votes to cross the old decision boundary. Correct choices
    # penalize changes that would flip them. No replay against the gate here.
    options = []
    for role, samples in rows.items():
        failures = sum(wrong for x, m, wrong in samples)
        if not failures:
            continue
        for j, feature in enumerate(FEATURES):
            field = role+"."+feature
            for delta in (-3, -1.6, -.8, -.4, .4, .8, 1.6, 3):
                value = round(policy.get(field, 0)+delta, 2)
                if abs(value) > 3:
                    continue
                flips = [wrong for x, margins, wrong in samples
                         if sorted(margins)[len(margins)//2]+delta*x[j] < 0]
                good = sum(flips)
                bad = len(flips)-good
                if good <= bad:
                    continue
                patch = dict(parent=digest(policy), field=field, value=value)
                details = dict(patch=patch, class_errors=failures, proxy_fixes=good,
                               proxy_losses=bad, blocked=digest(patch) in banned)
                priority = (bad > 0, -(good-2*bad), abs(delta), field, value)
                options.append((priority, details))
    ranked = [d for _, d in sorted(options, key=lambda entry: entry[0])]
    return next((d["patch"] for d in ranked if not d["blocked"]), None), ranked

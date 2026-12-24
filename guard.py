"""Trusted boundary. Learner messages are data, never code."""
from pathlib import Path
from common import ROLES, FEATURES, ROOT, checksum, digest, put, get

SEAL = "46c70ff4b38854161903feb43a318eddc06e79ff5ed98535c0257e3f8aa9508a"


def verify():
    path = ROOT / "seal.json"
    if checksum(path) != SEAL:
        raise ValueError("Seal changed")
    for name, signature in get(path).items():
        if checksum(ROOT/name) != signature:
            raise ValueError("Changed input: "+name)


def apply(policy, patch, limit):
    allowed = {role+"."+feature for role in ROLES for feature in FEATURES}
    if patch is None:
        return policy.copy()
    if (set(patch) != {"parent", "field", "value"} or patch["parent"] != digest(policy)
            or patch["field"] not in allowed or type(patch["value"]) not in (int, float)
            or not abs(patch["value"]) <= limit):
        raise ValueError("Invalid proposal")
    return dict(policy, **{patch["field"]: patch["value"]})


def decide(arm, patch, train, gate):
    if not patch:
        return "no_proposal"
    if any(c["new_risk"] or c["lost"] for c in (train, gate)):
        return "veto"
    if train["gain"] <= 0:
        return "train_flat"
    if arm != "no_gain" and gate["gain"] < get(ROOT/"config.json")["min_gain"]:
        return "gate_flat"
    return "accept"


def atomic(path, payload):
    tmp = path.with_suffix(".pending")
    put(tmp, payload)
    tmp.replace(path)


def commit(path, parent, child, sentinel):
    if get(path) != parent:
        raise RuntimeError("Stale parent")
    atomic(path, child)
    try:
        ok = sentinel(get(path))
    except BaseException:
        atomic(path, parent)
        raise
    if not ok:
        atomic(path, parent)
        if not sentinel(get(path)):
            raise ValueError("Restore failed")
        return False
    return True

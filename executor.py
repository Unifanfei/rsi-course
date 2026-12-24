"""Fixed inference process. Input is a batch of visible packets, NEVER evaluator keys."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import json
import heapq  # preload Counter.most_common dependency before blocking file reads
from collections import Counter
from functools import lru_cache
from decimal import Decimal
from common import ROLES, FEATURES, digest, dump
from network import forward


@lru_cache(maxsize=1024)
def topicality(title):
    return forward(NET, title)[-1]


def contrast(a, b):
    def order(k):
        return int(a[k] > b[k])-int(a[k] < b[k])
    return [order(k) for k in ("revision", "cycle", "issued", "direct", "available_at")]


def prepare(packet):
    po = packet["po"]
    docs = {k: d for k, d in packet["docs"].items()
            if d["po"] == po and d["released"] and
            packet["since"] <= d["available_at"] < packet["cutoff"]}
    pairs = {}
    for name, doc in docs.items():
        if doc["role"] == "pause":
            return dict(po=po, action="hold", reason=name+"#/values/reason"), {}
    for j, role in enumerate(ROLES):
        options = sorted(k for k, v in docs.items() if v["role"] == role)
        if not options and role == "base":
            continue
        if len(options) != 2:
            return dict(po=po, action="hold", reason="ambiguous"), {}
        a, b = (docs[k] for k in options)
        delta = topicality(a["title"])[j] - topicality(b["title"])[j]
        pairs[role] = [options, contrast(a, b)+[round(delta, 6)]]
    return None, pairs


def attempt(packet, pairs, policy, seed, draw):
    refs, picked, trace = {}, {}, {}
    for role, (names, x) in pairs.items():
        noise = int(digest([names, seed, draw])[:8], 16)/2**32-.5
        margin = .62*x[4]+.52*x[5]+.74*noise
        margin += sum(policy.get(role+"."+f, 0)*v for f, v in zip(FEATURES, x))
        margin = round(margin, 6)
        idx = int(margin < 0)
        chosen = names[idx]
        trace[role] = [margin, idx]
        refs[role] = chosen+"#/values"
        picked[role] = packet["docs"][chosen]["values"]
    po = packet["po"]
    values = dict(picked["terms"], **picked["pack"], po=po)
    if (values["pieces"] <= 0 or Decimal(values["usd_each"]) <= 0 or
            Decimal(values["usd_each"])*values["pieces"] != Decimal(values["usd_total"])):
        return dict(po=po, action="hold", reason="amount"), trace
    old = picked.get("base")
    changes = {}
    if old:
        if old["po"] != po or values["sku"] != old["sku"]:
            return dict(po=po, action="hold", reason="identity"), trace
        values["keep"] = old["keep"]
        changes = {k: [old[k], v] for k, v in values.items() if old[k] != v}
    return dict(po=po, action="revise" if old else "new", changes=changes,
                values=values, evidence=refs), trace


def solve(packet, policy, seed, draws):
    halt, pairs = prepare(packet)
    attempts = []
    for k in range(draws):
        out, tools = (halt, {}) if halt else attempt(packet, pairs, policy, seed, k)
        attempts.append(dict(out=out, tools=tools))
    choice = Counter(dump(a["out"]) for a in attempts).most_common(1)[0][0]
    return dict(pairs=pairs, attempts=attempts, chosen=json.loads(choice))


def restrict(event, args):
    if event in ("open", "os.system", "os.listdir", "os.scandir", "subprocess.Popen") or event.startswith("socket."):
        raise PermissionError(event)


if __name__ == "__main__":
    sys.addaudithook(restrict)
    NET = json.loads(sys.stdin.buffer.readline())
    for line in sys.stdin.buffer:
        packets, policy, seed, draws = json.loads(line)
        answers = [solve(v, policy, seed, draws) for v in packets]
        sys.stdout.buffer.write((dump(answers)+"\n").encode())
        sys.stdout.buffer.flush()

"""Canonical serialization, immutable evidence handles and policy vocabulary."""
import gzip
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ROLES = ("terms", "pack", "base")
FEATURES = ("revision", "cycle", "issued", "direct", "arrival", "topic")


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(x):
    return sha256(dump(x).encode()).hexdigest()


def checksum(p):
    return sha256(p.read_bytes()).hexdigest()


def put(path, obj):
    path.write_bytes((dump(obj) + "\n").encode())


def get(path):
    return json.loads(path.read_bytes())


def write_batch(path, rows):
    blob = "".join(dump(row) + "\n" for row in rows).encode()
    with path.open("xb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=4) as g:
            g.write(blob)
    return sha256(blob).hexdigest()


def read_batch(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        return [json.loads(line) for line in f]

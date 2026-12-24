"""Restricted optimization worker, separate from the experiment driver."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
from executor import restrict
from common import dump
from learner import propose

if __name__ == "__main__":
    sys.addaudithook(restrict)
    for line in sys.stdin.buffer:
        sys.stdout.buffer.write((dump(propose(*json.loads(line)))+"\n").encode())
        sys.stdout.buffer.flush()

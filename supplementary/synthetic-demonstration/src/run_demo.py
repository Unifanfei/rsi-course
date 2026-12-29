"""Read-only format demonstration for the synthetic demonstration dataset.

This script is not the paper experiment and emits no model-performance metric.
"""
import argparse, json
from collections import Counter
from pathlib import Path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True)
    ap.add_argument('--output', required=True)
    args = ap.parse_args()
    cases = json.loads(Path(args.input).read_text(encoding='utf-8'))
    assert len(cases) == 10, 'synthetic demonstration dataset must contain exactly 10 records'
    assert all('synthetic demonstration dataset' in c.get('notes','') for c in cases)
    out = {
        'dataset_label': 'synthetic demonstration dataset',
        'main_experiment': False,
        'records': len(cases),
        'labels': dict(Counter(c['label'] for c in cases)),
        'status_counts': dict(Counter(c['gold_status'] for c in cases)),
        'warning': 'Format demonstration only. Do not use as paper results.'
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(out, ensure_ascii=False))

if __name__ == '__main__':
    main()

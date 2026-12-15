"""Compare answer-free practice ledgers without printing row contents."""
import argparse
import json
import sys
from pathlib import Path


def read_ledger(lines):
    rows = {}
    duplicates = conflicts = invalid = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            key = tuple(row[k] for k in ('model', 'run_id', 'suite'))
            if not all(isinstance(v, str) and v for v in key):
                raise ValueError
            value = json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False)
        except (ValueError, TypeError, KeyError):
            invalid += 1
            continue
        if key in rows:
            duplicates += 1
            conflicts += rows[key] != value
        else:
            rows[key] = value
    return rows, {'duplicates': duplicates, 'conflicts': conflicts, 'invalid': invalid}


def compare(left, right):
    a, a_stats = read_ledger(left)
    b, b_stats = read_ledger(right)
    shared = a.keys() & b.keys()
    return {'left': {'identities': len(a), **a_stats},
            'right': {'identities': len(b), **b_stats},
            'left_only': len(a.keys() - b.keys()),
            'right_only': len(b.keys() - a.keys()),
            'matching': sum(a[k] == b[k] for k in shared),
            'conflicting': sum(a[k] != b[k] for k in shared)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('left', type=Path)
    parser.add_argument('right', help='local path or - for standard input')
    args = parser.parse_args()
    try:
        with args.left.open(encoding='utf-8') as left:
            if args.right == '-':
                result = compare(left, sys.stdin)
            else:
                with Path(args.right).open(encoding='utf-8') as right:
                    result = compare(left, right)
    except (OSError, UnicodeError):
        print('Unable to read ledger.', file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    bad = result['left_only'] or result['right_only'] or result['conflicting']
    bad = bad or any(result[side][field] for side in ('left', 'right')
                     for field in ('duplicates', 'conflicts', 'invalid'))
    return int(bool(bad))


if __name__ == '__main__':
    sys.exit(main())

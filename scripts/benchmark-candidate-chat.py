#!/usr/bin/env python3
"""Run the fixed chat ability suite in a supervised local lab store."""
import argparse
import json
import os
from pathlib import Path
import sys
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import candidate_benchmark, candidate_profiles, workload
from argoslive.owned_ollama import owned
from argoslive.bench_openclaw import graceful_termination


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--store', type=Path, required=True)
    p.add_argument('--tag', required=True)
    p.add_argument('--digest', required=True)
    p.add_argument('--suite', choices=('quick', 'standard'), default='standard')
    p.add_argument('--output-dir', type=Path, required=True)
    p.add_argument('--assistant-stopped', action='store_true', required=True)
    args = p.parse_args()
    candidate_profiles.resolve(args.tag)
    if not args.store.is_absolute() or not args.store.is_dir() or not args.output_dir.is_dir():
        p.error('Existing absolute lab store and private output directory required')
    with graceful_termination() as cancel, workload.reserve(Path.home(), 'evaluation') as slot:
        with owned(args.store) as client:
            client.timeout = 180
            try:
                result = candidate_benchmark.run(client, args.tag, args.digest, suite=args.suite, cancel=cancel)
            finally:
                client.unload(args.tag)
        path = args.output_dir / (uuid.uuid4().hex + '.json')
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(result, out, indent=2)
        slot.complete()
    print(json.dumps({'path': str(path), 'complete': result['complete'], 'outcomes': result['outcomes']}))
    return 0 if result['complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

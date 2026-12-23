#!/usr/bin/env python3
"""Probe an already imported candidate in a private supervised Ollama instance."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import candidate_probe, candidate_profiles, workload
from argoslive.owned_ollama import owned


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--store', type=Path, required=True)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--digest', required=True)
    parser.add_argument('--assistant-stopped', action='store_true', required=True)
    args = parser.parse_args()
    candidate_profiles.resolve(args.tag)
    if not args.store.is_absolute() or not args.store.is_dir():
        parser.error('An existing absolute lab model store is required')
    with workload.reserve(Path.home(), 'evaluation') as slot:
        with owned(args.store) as client:
            result = candidate_probe.run(client, args.tag, args.digest)
        slot.complete()
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

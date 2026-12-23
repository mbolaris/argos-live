#!/usr/bin/env python3
"""Write a new, private lab config. Never modifies the source profile."""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.candidate_profiles import lab_config


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--tag', required=True)
    p.add_argument('--endpoint', required=True)
    args = p.parse_args()
    config = lab_config(json.loads(args.source.read_text()), args.tag, args.endpoint)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        json.dump(config, out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Validate an original, exam-style Proctor cartridge and its review sidecar."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.proctor import compile_cartridge, exam_forms


def read(path):
    with Path(path).open('rb') as stream:
        return json.load(stream, object_pairs_hook=exam_forms._pairs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--definition', type=Path, default=exam_forms.DEFINITION)
    parser.add_argument('--sidecar', type=Path, default=exam_forms.SIDECAR)
    args = parser.parse_args(argv)
    definition, sidecar = read(args.definition), read(args.sidecar)
    summary = exam_forms.validate(definition, sidecar)
    with tempfile.TemporaryDirectory(prefix='argos-exam-check-') as temporary:
        compile_cartridge(definition, Path(temporary) / 'exam.sqlite3')
    print(f"Validated {summary['forms']} original forms: "
          f"{summary['practice_items']} practice and {summary['sealed_items']} sealed banked items; "
          'every route administers 10 Reading and Writing plus 10 Math items.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

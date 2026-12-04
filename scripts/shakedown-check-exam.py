#!/usr/bin/env python3
"""Validate an original, exam-style Proctor cartridge and its review sidecar."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.proctor import compile_cartridge, exam_forms, reasoning_forms


def read(path):
    with Path(path).open('rb') as stream:
        return json.load(stream, object_pairs_hook=exam_forms._pairs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kind', choices=('sat', 'reasoning'), default='sat')
    parser.add_argument('--definition', type=Path)
    parser.add_argument('--sidecar', type=Path)
    args = parser.parse_args(argv)
    validator = exam_forms if args.kind == 'sat' else reasoning_forms
    definition_path = args.definition or validator.DEFINITION
    sidecar_path = args.sidecar or validator.SIDECAR
    definition, sidecar = read(definition_path), read(sidecar_path)
    summary = validator.validate(definition, sidecar)
    with tempfile.TemporaryDirectory(prefix='argos-exam-check-') as temporary:
        compile_cartridge(definition, Path(temporary) / 'exam.sqlite3')
    if args.kind == 'sat':
        description = 'every route administers 10 Reading and Writing plus 10 Math items.'
    else:
        description = 'each form administers 20 items across three timed sections; no IQ score is reported.'
    print(f"Validated {summary['forms']} original forms: "
          f"{summary['practice_items']} practice and {summary['sealed_items']} sealed banked items; "
          f'{description}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

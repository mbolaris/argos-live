#!/usr/bin/env python3
"""Apply the right-information reading to saved document runs. Read-only.

Shows it beside each run's saved strict score, so earlier runs can be compared
without asking any model again.

    python3 scripts/score-document-information.py ~/.local/share/argos-live/results
"""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import doc_trial, document_information  # noqa: E402
from argoslive.results import Store  # noqa: E402

SUITES = {f'argos-openclaw-ability/documents-{name}/{doc_trial.load(name)["version"]}': doc_trial.load(name)['items']
          for name in ('short', *doc_trial.LONG_SUITES)}


def rows(store):
    found, skipped = [], 0
    for path in sorted(store.root.glob('*.json')):
        try:
            run = store.load(path.stem)
        except (ValueError, OSError):
            skipped += 1
            continue
        tasks = SUITES.get(run.get('suite_version'))
        if tasks is None or not (run.get('coverage') or {}).get('complete'):
            continue
        information = document_information.summarize(tasks, run['items'])
        found.append((run['created'], run['id'], run['model'], run['suite_version'].split('/')[1],
                      run['summary']['correct'], information))
    return sorted(found, key=lambda row: row[:2]), skipped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('results', type=Path)
    args = parser.parse_args(argv)
    found, skipped = rows(Store(args.results))
    print('| Created | Run | Model | Suite | Strict | Right information | Answer | Quote | Not stated | Summary |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for created, run_id, model, suite, strict, value in found:
        parts = ' | '.join(str(value['categories'][name]['found']) for name in doc_trial.CATEGORIES)
        print(f"| {created[:16]} | {run_id[:8]} | {model} | {suite} | {strict} | "
              f"{value['found']}/{value['total']} | {parts} |")
    print(f'\n{len(found)} complete document runs; {skipped} unreadable files skipped. {document_information.NOTE}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

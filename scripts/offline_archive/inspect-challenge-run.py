#!/usr/bin/env python3
"""Print compact per-case tool and answer excerpts for manual challenge scoring."""
import argparse
import json
import pathlib
import sys

ARCHIVE_LOGS = pathlib.Path('/mnt/argos-archive/logs')
DEFAULT_FILES = (
    ARCHIVE_LOGS / 'challenge-v1-model-comparison-20261211.json',
    ARCHIVE_LOGS / 'challenge-v1-qwen38-20261211.json',
)
DEFAULT_CASES = {'H01', 'H02', 'H03', 'H04', 'H05', 'H08', 'H10'}
SOURCE_TOOLS = ('memory_get', 'offline-kiwix__read')


def model_label(record, data, file):
    """Use run metadata for labels; filename heuristics only preserve legacy logs."""
    override = record.get('model_override')
    if isinstance(override, str) and override:
        if 'gpt-oss' in override.lower():
            return 'gpt-oss'
        if 'qwen4' in override.lower() or 'qwen4-' in override.lower():
            return 'qwen4'
        if 'qwen3.8' in override.lower() or 'qwen38' in override.lower():
            return 'qwen3.8'
        return override
    model = record.get('model')
    if isinstance(model, str) and model:
        return model
    provider = record.get('provider')
    if isinstance(provider, str) and provider:
        return provider
    override = data.get('model_override')
    if isinstance(override, str) and override:
        return model_label({'model_override': override}, {}, file)
    models = data.get('models')
    if isinstance(models, list):
        if len(models) == 1 and isinstance(models[0], str):
            return model_label({'model_override': models[0]}, {}, file)
        if len(models) > 1:
            return 'unknown'
    name = file.name.lower()
    if 'qwen38' in name or 'qwen3.8' in name:
        return 'qwen3.8'
    if 'gpt-oss' in name:
        return 'gpt-oss'
    if 'model-comparison' in name:
        return 'qwen4' if 'gpt-oss' not in name else 'gpt-oss'
    return 'unknown'


def matches(case_id, selector):
    return (case_id == selector or
            (case_id.split('_', 1)[0] == selector and '_' in case_id))


def inspect_record(data, file, record):
    tools = record.get('successful_tools', record.get('successfulTools', []))
    opened = any(name in tools for name in SOURCE_TOOLS)
    if 'source_open_receipt' in record:
        opened = bool(record['source_open_receipt'])
    print(json.dumps({
        'model': model_label(record, data, file), 'case': record.get('case_id'),
        'duration_ms': record.get('duration_ms'), 'tools': tools,
        'source_open_receipt': opened,
        'answer_excerpt': record.get('answer', '')[:650],
    }, ensure_ascii=False))


def inspect(file, selector):
    data = json.loads(file.read_text(encoding='utf-8'))
    found = False
    for record in data.get('records', []):
        if selector and not matches(record.get('case_id', ''), selector):
            continue
        found = True
        inspect_record(data, file, record)
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', nargs='?', type=pathlib.Path,
                        help='local saved JSON log (defaults to the archive SSD logs)')
    parser.add_argument('case', nargs='?', help='case ID or exact short prefix, such as H02')
    args = parser.parse_args(argv)
    files = [args.log] if args.log else list(DEFAULT_FILES)
    selector = args.case
    if selector is None and args.log is None:
        selected = DEFAULT_CASES
    else:
        selected = None
    if selector is None and selected:
        # Preserve the legacy default view while retaining stable input order.
        selector_filter = selected
    else:
        selector_filter = None
    missing_selector = True if selector else False
    for file in files:
        if not file.is_file():
            print(f"missing input log: {file}", file=sys.stderr)
            return 2
        if selector_filter:
            data = json.loads(file.read_text(encoding='utf-8'))
            for record in data.get('records', []):
                cid = record.get('case_id', '')
                if any(matches(cid, item) for item in selector_filter):
                    missing_selector = False
                    inspect_record(data, file, record)
        else:
            if not inspect(file, selector):
                continue
            missing_selector = False
    if selector and missing_selector:
        print(f"case not found: {selector}", file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

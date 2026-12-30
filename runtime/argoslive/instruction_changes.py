"""Bounded agent-chosen instruction experiments and an auditable host journal.

Only canonical AGENTS.md can change. No path, command, evaluator, permission or
provider credential is a tool argument. Same-UID unmediated writes remain outside
this cooperative boundary until protected service deployment.

The audit also compares the live evaluation configuration (model and generation
settings) with the one the journal last recorded, so an unmediated settings edit
fails the audit instead of silently changing what later runs measure. The owner
records an intended settings change with `acknowledge-configuration`; this is a
host command, never an agent tool.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import statistics
import copy
import sys

from . import evolution_recorder, storage, workload
from .assistant_trial import agents_path
from .bench_ability import summaries
from .evaluation_context import (configuration_receipt, configuration_from, receipt_from,
                                 workspace_context_receipt, EXECUTION_PATH)
from .model_selection import replace_raw
from .pull_jobs import read_json, write_json
from .results import Store, compare, identifier, same_hardware

SCHEMA = 'argos-instruction-change/1'
AUDIT_ERROR_CODES = frozenset({
    'journal-index-missing', 'unfinished-change',
    'external-adoption-snapshot-or-chain-mismatch', 'external-adoption-metadata-invalid',
    'external-adoption-evidence-snapshot-mismatch', 'external-adoption-runs-not-comparable',
    'external-adoption-run-contract-mismatch', 'external-adoption-resolution-invalid',
    'snapshot-or-chain-mismatch', 'patch-replay-mismatch', 'event-time-mismatch',
    'resolution-mismatch', 'resolution-byte-mismatch', 'measured-evidence-mismatch',
    'saved-evidence-mismatch', 'unverified-evidence-claimed-as-gain',
    'current-instructions-or-index-mismatch',
    'configuration-acknowledgement-mismatch', 'current-configuration-mismatch',
})
CONFIG_ACK_SCHEMA = 'argos-configuration-acknowledgement/1'
CONFIG_ACK_SOURCES = frozenset({'owner', 'model-selection'})
CHANGED_SETTINGS_LIMIT = 32
_POLICY_V1 = {'id': 'argos-practice-keep/1', 'repeats_each': 2,
              'minimum_correct_delta': {'openclaw-quick': 2, 'openclaw-standard': 4,
                                        'openclaw-challenge': 3, 'openclaw-tool-schema': 3,
                                        'openclaw-tool-plan': 3},
              'reliability_max_latency_ratio': 1.5}
_POLICY_V2 = {'id': 'argos-practice-keep/2', 'repeats_each': 2,
          'minimum_correct_delta': {'openclaw-quick': 2, 'openclaw-standard': 4,
                                    'openclaw-challenge': 3, 'openclaw-tool-schema': 3,
                                    'openclaw-tool-plan': 3, 'openclaw-tool-sequence': 3},
          # Challenge 1.0.0 asks for proposed tool calls without providing the
          # available tool inventory or schemas. Its tool-call score cannot
          # safely qualify an instruction change; the other four categories
          # remain usable. Later suite versions must be reviewed explicitly.
          'category_exclusions': {
              'argos-openclaw-ability/challenge/1.0.0': ['tool-call']},
          'category_contracts': {
              'argos-openclaw-ability/challenge/1.0.0': {
                  'choice': 8, 'instruction': 8, 'json': 8, 'numeric': 8, 'tool-call': 8}},
          'reliability_max_latency_ratio': 1.5}
_POLICY_V3 = copy.deepcopy(_POLICY_V2)
_POLICY_V3['id'] = 'argos-practice-keep/3'
# Challenge 1.1.0 action-03 left the case of the format argument unspecified.
# Category-level exclusion avoids counting an ambiguous item as evidence of a
# gain. Version 1.2.0 states the exact value and uses the complete form.
_POLICY_V3['category_exclusions']['argos-openclaw-ability/challenge/1.1.0'] = ['tool-call']
_POLICY_V3['category_contracts']['argos-openclaw-ability/challenge/1.1.0'] = {
    'choice': 8, 'instruction': 8, 'json': 8, 'numeric': 8, 'tool-call': 8}
POLICY = copy.deepcopy(_POLICY_V3)
POLICY['id'] = 'argos-practice-keep/4'
# Challenge 1.3.0 leaves classification, JSON keys, and a tool question unspecified.
POLICY['category_exclusions']['argos-openclaw-ability/challenge/1.3.0'] = ['choice', 'json', 'tool-call']
POLICY['category_contracts']['argos-openclaw-ability/challenge/1.3.0'] = {
    'choice': 8, 'instruction': 8, 'json': 8, 'numeric': 8, 'tool-call': 8}
_POLICY_V4 = copy.deepcopy(POLICY)
_POLICY_V5 = copy.deepcopy(_POLICY_V4)
_POLICY_V5['id'] = 'argos-practice-keep/5'
# The summary proxy is scored per category, so a suite-specific gate compares
# the repeated summary gains directly and preserves every other category.
_POLICY_V5['category_contracts']['argos-openclaw-ability/documents-short/1.1.0'] = {
    'answer': 8, 'quote': 8, 'not_stated': 8, 'summary': 8}
_POLICY_V5['category_keep_rules'] = {
    'argos-openclaw-ability/documents-short/1.1.0': {
        'primary_category': 'summary',
        'minimum_correct_delta': 1,
        'nonregression_categories': ['answer', 'quote', 'not_stated'],
    }}
POLICY = _POLICY_V5
_POLICY_V6 = copy.deepcopy(_POLICY_V5)
_POLICY_V6['id'] = 'argos-practice-keep/6'
_POLICY_V6['minimum_correct_delta'].update({'openclaw-challenge-hard': 4,
                                            'openclaw-documents-long': 3})
_POLICY_V6['partition_keep_rules'] = {
    'argos-openclaw-ability/challenge-hard/1.0.0': {'practice_minimum_delta': 4,
                                                     'heldout_nonregression': True},
    'argos-openclaw-ability/documents-long/1.0.0': {'practice_minimum_delta': 3,
                                                     'heldout_nonregression': True},
}
_POLICY_V7 = copy.deepcopy(_POLICY_V6)
_POLICY_V7['id'] = 'argos-practice-keep/7'
# Two identical runs of each worked suite on 2026-12-26 changed 7 of 24 and 10 of 30 answers. If those
# questions are coin flips, a simulated campaign with no real change passes a bar of 1 about 3% of
# the time and a bar of 2 about 1%. A bar of 3 would refuse most real gains of four questions.
_POLICY_V7['minimum_correct_delta'].update({'openclaw-long-jobs': 2, 'openclaw-pc-admin': 2})
_POLICY_V7['partition_keep_rules'].update({
    'argos-openclaw-ability/long-jobs/1.1.0': {'practice_minimum_delta': 2,
                                                'heldout_nonregression': True},
    'argos-openclaw-ability/pc-admin/1.2.0': {'practice_minimum_delta': 2,
                                               'heldout_nonregression': True,
                                               'partition_totals': {'practice': 15, 'heldout': 10}},
})
_POLICY_V8 = copy.deepcopy(_POLICY_V7)
_POLICY_V8['id'] = 'argos-practice-keep/8'
# long-jobs 1.2.0 replaces 1.1.0, which had no room for a gain of 2 at 16,384 answer tokens.
# Two identical runs on 2026-12-28 got about 77% right and changed 9 of 24 answers. Simulated at that
# rate, a campaign with no real change passes a bar of 2 about 1% of the time.
del _POLICY_V8['partition_keep_rules']['argos-openclaw-ability/long-jobs/1.1.0']
_POLICY_V8['partition_keep_rules']['argos-openclaw-ability/long-jobs/1.2.0'] = {
    'practice_minimum_delta': 2, 'heldout_nonregression': True,
    'partition_totals': {'practice': 16, 'heldout': 8}}
_POLICY_V9 = copy.deepcopy(_POLICY_V8)
_POLICY_V9['id'] = 'argos-practice-keep/9'
# Four runs with the same instructions on 2026-12-28 got 12, 12, 14 and 11 of 16 practice answers. Comparing the
# worst of two runs with the best of two then keeps only about 13% of changes that halve the mistakes.
# Totals over three runs each keep about 42% of them, and 3% to 4% of changes that do nothing.
# The slack on held-out answers and format errors covers the same run-to-run variation.
_POLICY_V9['partition_keep_rules']['argos-openclaw-ability/long-jobs/1.2.0'] = {
    'compare': 'totals', 'repeats_each': 3, 'practice_minimum_delta': 7,
    'heldout_nonregression': True, 'heldout_slack': 1, 'format_error_slack': 2,
    'partition_totals': {'practice': 16, 'heldout': 8}}
_POLICY_V10 = copy.deepcopy(_POLICY_V9)
_POLICY_V10['id'] = 'argos-practice-keep/10'
# long-jobs 1.3.0 is harder: about 10 of 16 practice answers should be right, against 12 to 14 in 1.2.0. That leaves more
# room for a gain and more luck, so the bar is one higher. A simulation from twelve runs of the old questions and
# eight trial answers to the new ones keeps about 68% of changes that halve the mistakes and 3% of useless ones.
_moved = _POLICY_V10['partition_keep_rules'].pop('argos-openclaw-ability/long-jobs/1.2.0')
_POLICY_V10['partition_keep_rules']['argos-openclaw-ability/long-jobs/1.3.0'] = {**_moved, 'practice_minimum_delta': 8}
POLICY = _POLICY_V10
KEEP_POLICIES = {policy['id']: policy for policy in
                 (_POLICY_V1, _POLICY_V2, _POLICY_V3, _POLICY_V4, _POLICY_V5, _POLICY_V6, _POLICY_V7,
                  _POLICY_V8, _POLICY_V9, POLICY)}


class Refused(ValueError):
    pass


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def text(value, limit, *, empty=False):
    try:
        valid = (isinstance(value, str) and (empty or bool(value.strip())) and
                 len(value.encode('utf-8')) <= limit and not any(ord(c) < 32 and c not in '\n\t' for c in value))
    except UnicodeError:
        valid = False
    if not valid:
        raise Refused('invalid-text')


def sha(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise Refused('invalid-instruction-hash')


def run_id(value):
    try:
        return identifier(value)
    except ValueError:
        raise Refused('invalid-saved-id') from None


def keep_policy(value=None):
    if value is None:
        return POLICY
    if not isinstance(value, dict):
        raise Refused('unknown-keep-policy')
    known = KEEP_POLICIES.get(value.get('id'))
    if known is None or value != known:
        raise Refused('unknown-keep-policy')
    return known


def qualification_metrics(run, policy):
    summary = run.get('summary', {})
    categories = summary.get('categories', {})
    suite_version = run.get('suite_version')
    excluded = policy.get('category_exclusions', {}).get(suite_version, [])
    if not excluded:
        return {'correct': summary['correct'], 'total': summary['total'],
                'format_errors': summary['format_errors'],
                'basis': {'suite_version': suite_version,
                          'included_categories': sorted(categories), 'excluded_categories': []}}
    expected = policy.get('category_contracts', {}).get(suite_version)
    if (not isinstance(expected, dict) or not isinstance(categories, dict) or
            set(categories) != set(expected) or any(name not in categories for name in excluded)):
        raise Refused('qualification-category-evidence-missing')
    fields = ('correct', 'total', 'format_errors')
    if any(not isinstance(stats, dict) or any(type(stats.get(field)) is not int or stats[field] < 0
                                               for field in fields) or
           stats['total'] != expected[name] or stats['correct'] > stats['total'] or
           stats['format_errors'] > stats['total'] for name, stats in categories.items()):
        raise Refused('qualification-category-evidence-invalid')
    if (any(type(summary.get(field)) is not int or summary[field] < 0 for field in fields) or
            any(sum(stats[field] for stats in categories.values()) != summary[field] for field in fields)):
        raise Refused('qualification-category-evidence-invalid')
    included = sorted(set(categories) - set(excluded))
    if not included:
        raise Refused('qualification-category-evidence-missing')
    selected = [categories[name] for name in included]
    return {'correct': sum(stats['correct'] for stats in selected),
            'total': sum(stats['total'] for stats in selected),
            'format_errors': sum(stats['format_errors'] for stats in selected),
            'basis': {'suite_version': suite_version,
                      'included_categories': included, 'excluded_categories': sorted(excluded)}}


def partition_metrics(run, expected_total, totals):
    """Validate a complete practice and held-out score summary for an EV2 keep decision."""
    summary = run.get('summary')
    partitions = summary.get('partitions') if isinstance(summary, dict) else None
    if not isinstance(partitions, dict) or set(partitions) != {'practice', 'heldout'}:
        raise Refused('qualification-partition-evidence-missing')
    values = {}
    for name, row in partitions.items():
        if (not isinstance(row, dict) or type(row.get('correct')) is not int
                or type(row.get('total')) is not int or row['total'] != totals[name]
                or not 0 <= row['correct'] <= totals[name]):
            raise Refused('qualification-partition-evidence-invalid')
        values[name] = row['correct']
    if (type(summary.get('format_errors')) is not int
            or not 0 <= summary['format_errors'] <= expected_total):
        raise Refused('qualification-partition-evidence-invalid')
    return {'practice': values['practice'], 'heldout': values['heldout'],
            'format_errors': summary['format_errors']}


def category_metrics(run, expected):
    summary = run.get('summary')
    if not isinstance(summary, dict):
        raise Refused('qualification-category-evidence-invalid')
    categories = summary.get('categories')
    fields = ('correct', 'total', 'format_errors')
    if (not isinstance(categories, dict) or set(categories) != set(expected) or
            any(not isinstance(stats, dict) or
                any(type(stats.get(field)) is not int or stats[field] < 0 for field in fields) or
                stats['total'] != expected[name] or stats['correct'] > stats['total'] or
                stats['format_errors'] > stats['total']
                for name, stats in categories.items()) or
            any(type(summary.get(field)) is not int or summary[field] < 0 for field in fields) or
            any(sum(stats[field] for stats in categories.values()) != summary[field] for field in fields)):
        raise Refused('qualification-category-evidence-invalid')
    return categories


def compares_totals(rule):
    return isinstance(rule, dict) and rule.get('compare') == 'totals'


def required_repeats(suite):
    """How many runs per set of instructions the suite's rule adds up, or None when it takes any number from two."""
    prefix = f'argos-openclaw-ability/{suite}/'
    return next((rule['repeats_each'] for version, rule in POLICY['partition_keep_rules'].items()
                 if version.startswith(prefix) and compares_totals(rule)), None)


def change_room(runs, policy=None):
    """Say whether any change could still be kept after these baselines, or None when unknown.

    The keep rule adds a fixed gain to the best baseline, so another baseline can only raise the
    bar. Once the bar is above the number of questions, no score can meet it. A rule that adds up
    its runs counts every question of every run instead. This only reads the rule; `evidence`
    alone decides a keep.
    """
    try:
        policy = keep_policy(policy)
        version, suite = runs[0]['suite_version'], runs[0]['suite']
        if any((run['suite_version'], run['suite']) != (version, suite) for run in runs):
            return None
        partition = policy.get('partition_keep_rules', {}).get(version)
        category = policy.get('category_keep_rules', {}).get(version)
        spare_errors = False
        if partition is not None:
            count = runs[0]['coverage']['total']
            totals = partition.get('partition_totals', {'practice': count / 2, 'heldout': count / 2})
            scored, total = 'practice', int(totals['practice'])
            scores = [partition_metrics(run, count, totals)['practice'] for run in runs]
            best = max(scores)
            gain = partition['practice_minimum_delta']
            if compares_totals(partition):
                best, total = sum(scores), total * partition['repeats_each']
        elif category is not None:
            expected = policy['category_contracts'][version]
            scored = category['primary_category']
            total, gain = expected[scored], category['minimum_correct_delta']
            best = max(category_metrics(run, expected)[scored]['correct'] for run in runs)
        else:
            gain = policy['minimum_correct_delta'].get(suite)
            if gain is None:
                return None
            metrics = [qualification_metrics(run, policy) for run in runs]
            scored, total = 'all', metrics[0]['total']
            best = max(value['correct'] for value in metrics)
            # These suites can also qualify by making fewer format errors at the same score.
            spare_errors = min(value['format_errors'] for value in metrics) > 0
    except (KeyError, TypeError, IndexError, AttributeError, Refused):
        return None
    return {'possible': best + gain <= total or spare_errors, 'scored': scored,
            'best': best, 'needed': best + gain, 'total': total}


def validate_request(operation, params):
    if not isinstance(params, dict):
        raise Refused('invalid-request')
    if operation in {'inspect', 'audit'}:
        if params:
            raise Refused('operation-takes-no-path-or-arguments')
    elif operation == 'adopt':
        if set(params) != {'expected_sha256', 'previous_sha256', 'reason',
                           'baseline_ids', 'candidate_ids'}:
            raise Refused('invalid-adoption-fields')
        sha(params['expected_sha256'])
        sha(params['previous_sha256'])
        text(params['reason'], 1024)
        for field in ('baseline_ids', 'candidate_ids'):
            values = params[field]
            if (not isinstance(values, list) or len(values) != 2 or
                    any(not isinstance(value, str) for value in values) or
                    len(set(values)) != 2):
                raise Refused('adoption-needs-two-distinct-runs-per-prompt')
            for value in values:
                run_id(value)
        if set(params['baseline_ids']) & set(params['candidate_ids']):
            raise Refused('adoption-run-groups-must-be-distinct')
    elif operation == 'edit':
        if set(params) != {'baseline_id', 'expected_sha256', 'find', 'replace', 'hypothesis'}:
            raise Refused('invalid-edit-fields')
        run_id(params['baseline_id'])
        sha(params['expected_sha256'])
        text(params['find'], 4096)
        text(params['replace'], 4096, empty=True)
        text(params['hypothesis'], 1024)
        if params['find'] == params['replace']:
            raise Refused('edit-does-not-change-bytes')
    elif operation == 'resolve':
        if set(params) - {'change_id', 'expected_sha256', 'action', 'baseline_ids', 'candidate_ids'}:
            raise Refused('invalid-resolution-fields')
        run_id(params.get('change_id'))
        sha(params.get('expected_sha256'))
        if params.get('action') not in {'keep', 'restore'}:
            raise Refused('invalid-resolution-action')
        for field in ('baseline_ids', 'candidate_ids'):
            values = params.get(field, [])
            if (not isinstance(values, list) or len(values) > 8 or
                    any(not isinstance(value, str) for value in values) or len(set(values)) != len(values)):
                raise Refused('invalid-evidence-ids')
            for value in values:
                run_id(value)
        if params['action'] == 'keep' and any(len(params.get(field, [])) < 2 for field in ('baseline_ids', 'candidate_ids')):
            raise Refused('keep-needs-two-baseline-and-two-candidate-runs')
    else:
        raise Refused('unsupported-instruction-operation')


def tool_schema_transfer(baselines, candidates):
    """Require both repeated candidate runs to preserve the best bundled held-out score."""
    try:
        baseline_scores = [run['summary']['partitions']['heldout']['correct'] for run in baselines]
        candidate_scores = [run['summary']['partitions']['heldout']['correct'] for run in candidates]
        if (len(baseline_scores) < 2 or len(candidate_scores) < 2 or
                any(type(score) is not int or not 0 <= score <= 20
                    for score in baseline_scores + candidate_scores)):
            raise KeyError('incomplete-heldout-repeats')
    except (KeyError, TypeError):
            raise Refused('tool-suite-evidence-missing-partition-scores') from None
    return ({'baseline_scores': baseline_scores, 'candidate_scores': candidate_scores,
             'minimum_candidate': min(candidate_scores), 'maximum_baseline': max(baseline_scores),
             'nonregression_met': min(candidate_scores) >= max(baseline_scores)},
            min(candidate_scores) >= max(baseline_scores))


def root_path(home):
    root = storage.safe_local(Path(home) / '.local/state/argos-live/instruction-changes')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def read_owned(path, limit):
    path = storage.safe_local(path)
    info = path.stat()
    if (not path.is_file() or info.st_nlink != 1 or info.st_size > limit or
            os.name != 'nt' and info.st_uid != os.getuid()):
        raise Refused('input-is-not-a-bounded-owner-file')
    raw = path.read_bytes()
    if len(raw) > limit:
        raise Refused('input-exceeds-limit')
    return raw


def inputs(home):
    expected = storage.safe_local(Path(home) / '.openclaw/workspace/AGENTS.md')
    if agents_path(home) != expected:
        raise Refused('managed-instructions-require-canonical-workspace')
    raw = read_owned(expected, 65536)
    raw.decode('utf-8')
    config = read_owned(Path(home) / '.openclaw/openclaw.json', 1024**2)
    return expected, raw, config, configuration_receipt(home)


def _settings_view(receipt):
    """The published, credential-free part of an evaluation configuration receipt."""
    def flatten(value, prefix):  # Leaves only; an empty object adds no setting.
        if isinstance(value, dict):
            for key in sorted(value):
                yield from flatten(value[key], f'{prefix}.{key}')
        else:
            yield prefix, value
    return dict(flatten({'model': receipt['model'], 'generation': receipt['configured_generation']}, 'evaluation'))


def changed_settings(journaled_raw, live_receipt):
    """Name each evaluation setting that differs, with both values (receipts hold no secrets)."""
    before = _settings_view(receipt_from(configuration_from(json.loads(journaled_raw))))
    after = _settings_view(live_receipt)
    return [{'setting': key.removeprefix('evaluation.'), 'journaled': before.get(key), 'live': after.get(key)}
            for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)][:CHANGED_SETTINGS_LIMIT]


def _snapshot_receipt_matches(raw, expected):
    """Replay immutable Ollama receipts across the removal of the disabled heartbeat.

    Callers separately verify the raw snapshot hash. Never use this for current
    settings, comparisons, or creating a new receipt.
    """
    projected = configuration_from(json.loads(raw))
    if receipt_from(projected)['sha256'] == expected:
        return True
    defaults = projected['agents']['defaults']
    if 'heartbeat' in defaults or not defaults['model']['primary'].startswith('ollama/'):
        return False
    # The historical projection always synthesized this exact field.
    defaults['heartbeat'] = {'every': '0m'}
    return receipt_from(projected)['sha256'] == expected


def journaled_configuration(root, current, last_intent, last_directory):
    """Return (sha256, openclaw.json bytes, acknowledgement count) the journal currently vouches for.

    The last instruction change records the configuration it was measured under.
    Owner acknowledgements made after that change extend it as a chain; ones made
    before a later change are superseded by that change's own record.
    """
    raw = read_owned(last_directory / 'openclaw.json', 1024**2)
    sha = last_intent['evaluation_config_sha256']
    floor = datetime.fromisoformat(read_json(last_directory / 'resolved.json')['observed'])
    directory = root / 'configuration'
    if not directory.exists():
        return sha, raw, 0
    records = []
    for child in storage.safe_local(directory).iterdir():
        if re.fullmatch('[a-f0-9]{32}', child.name):
            value = read_json(child / 'acknowledgement.json')
            if value.get('after_change_id') == current['last_id'] and value.get('after_sequence') == current['sequence']:
                records.append((value, child))
    records.sort(key=lambda item: item[0].get('index', 0))
    for index, (value, child) in enumerate(records, 1):
        snapshot = read_owned(child / 'openclaw.json', 1024**2)
        observed = datetime.fromisoformat(value['observed'])
        if (value.get('schema') != CONFIG_ACK_SCHEMA or value.get('id') != child.name or
                value.get('index') != index or value.get('previous_sha256') != sha or
                value.get('source') not in CONFIG_ACK_SOURCES or
                digest(snapshot) != value.get('config_sha256') or
                not _snapshot_receipt_matches(snapshot, value.get('sha256')) or
                observed.tzinfo is None or observed < floor):
            raise ValueError('configuration-acknowledgement-mismatch')
        try:
            text(value.get('reason'), 1024)
        except Refused:
            raise ValueError('configuration-acknowledgement-mismatch') from None
        sha, raw, floor = value['sha256'], snapshot, observed
    return sha, raw, len(records)


def acknowledge_configuration(home, reason, *, source='owner'):
    """Record the live evaluation configuration as intended. Host/owner only, never an agent tool.

    Without a recorded instruction change there is nothing to compare against,
    so nothing is written.
    """
    if source not in CONFIG_ACK_SOURCES:
        raise Refused('invalid-acknowledgement-source')
    text(reason, 1024)
    root = storage.safe_local(Path(home) / '.local/state/argos-live/instruction-changes')
    if not (root / 'state.json').exists():
        return {'status': 'no-journal'}
    current = state(root)
    if current['active'] is not None:
        raise Refused('instruction-change-active')
    if not current['sequence'] or not current['last_id']:
        return {'status': 'no-journal'}
    last_directory = root / current['last_id']
    journaled_sha, journaled_raw, count = journaled_configuration(
        root, current, read_json(last_directory / 'intent.json'), last_directory)
    _path, _raw, config, receipt = inputs(home)
    if receipt_from(configuration_from(json.loads(config)))['sha256'] != receipt['sha256']:
        raise Refused('configuration-changed-during-acknowledgement')
    if receipt['sha256'] == journaled_sha:
        return {'status': 'unchanged', 'sha256': journaled_sha}
    changed = changed_settings(journaled_raw, receipt)
    ack_id = secrets.token_hex(16)
    parent = root / 'configuration'
    parent.mkdir(mode=0o700, exist_ok=True)
    directory = parent / ack_id
    directory.mkdir(mode=0o700)
    new_file(directory / 'openclaw.json', config)
    immutable(directory / 'acknowledgement.json', {
        'schema': CONFIG_ACK_SCHEMA, 'id': ack_id, 'index': count + 1, 'observed': stamp(),
        'after_change_id': current['last_id'], 'after_sequence': current['sequence'],
        'previous_sha256': journaled_sha, 'sha256': receipt['sha256'], 'config_sha256': digest(config),
        'source': source, 'reason': reason, 'changed_settings': changed})
    return {'status': 'acknowledged', 'id': ack_id, 'previous_sha256': journaled_sha,
            'sha256': receipt['sha256'], 'changed_settings': changed}


def state(root):
    path = root / 'state.json'
    value = read_json(path) if path.exists() else {'schema': SCHEMA, 'sequence': 0, 'active': None, 'last_id': None}
    if value.get('schema') != SCHEMA or type(value.get('sequence')) is not int:
        raise workload.Busy(recovery=True)
    if value.get('active') and value['active'].get('phase') != 'applied':
        raise workload.Busy(recovery=True)
    return value


def new_file(path, raw):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if os.name != 'nt':
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def immutable(path, value):
    new_file(path, (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode())


def load_run(home, run_id, expected_hash, config_hash, context_hash, parent, generation):
    try:
        run = Store(Path(home) / '.local/share/argos-live/results').load(run_id)
    except ValueError:
        raise Refused('saved-run-is-missing-or-invalid') from None
    if (run.get('state') != 'completed' or not run.get('coverage', {}).get('complete') or
            run.get('settings', {}).get('execution_path') != EXECUTION_PATH or
            run.get('prompt_fingerprint', {}).get('workspace_agents_sha256') != expected_hash or
            run.get('prompt_fingerprint', {}).get('evaluation_config_sha256') != config_hash or
            run.get('prompt_fingerprint', {}).get('workspace_context_sha256') != context_hash or
            run.get('summary') != summaries(run.get('items', []))):
        raise Refused('run-does-not-match-this-instruction-experiment')
    # A model cannot borrow an old result from another controller reservation.
    matches = []
    for path in (Path(home) / '.local/state/argos-live/workload/child').glob('*.json'):
        child = read_json(path)
        if (child.get('parent_id'), child.get('generation'), child.get('kind'),
                child.get('state'), child.get('result_id')) == (parent, generation, 'evaluation', 'released', run_id):
            matches.append(child)
    if len(matches) != 1:
        raise Refused('run-is-not-from-this-host-controller')
    return run, matches[0]


def inspect(home, root):
    _path, raw, _config, receipt = inputs(home)
    current = state(root)
    last_sha = None
    if current.get('last_id'):
        last = read_json(root / current['last_id'] / 'resolved.json')
        last_sha = last.get('result_sha256')
    return {'status': 'inspected', 'instructions': raw.decode('utf-8'), 'sha256': digest(raw),
            'configuration': receipt, 'active_change': current.get('active'), 'keep_policy': copy.deepcopy(POLICY),
            'last_journal_sha256': last_sha,
            'untracked_edit_detected': bool(last_sha and last_sha != digest(raw)),
            'scope': 'configured instruction/practice evidence; not independent verification'}


def external_run(home, run_id, expected_hash, config_hash, context_hash):
    """Load a saved ability result tied to one exact prompt hash and any child receipt."""
    try:
        run = Store(Path(home) / '.local/share/argos-live/results').load(run_id)
    except ValueError:
        raise Refused('adoption-run-is-missing-or-invalid') from None
    if (run.get('kind') != 'ability' or run.get('state') != 'completed' or
            not run.get('coverage', {}).get('complete') or
            run.get('settings', {}).get('execution_path') != EXECUTION_PATH or
            run.get('prompt_fingerprint', {}).get('workspace_agents_sha256') != expected_hash or
            run.get('prompt_fingerprint', {}).get('evaluation_config_sha256') != config_hash or
            run.get('prompt_fingerprint', {}).get('workspace_context_sha256') != context_hash or
            run.get('summary') != summaries(run.get('items', []))):
        raise Refused('adoption-run-does-not-match-the-exact-prompt')
    matches = []
    for path in (Path(home) / '.local/state/argos-live/workload/child').glob('*.json'):
        child = read_json(path)
        if (child.get('kind'), child.get('state'), child.get('result_id')) == (
                'evaluation', 'released', run_id):
            matches.append(child)
    if len(matches) > 1:
        raise Refused('adoption-run-has-ambiguous-host-evaluations')
    # Old auto-climb runs may have complete saved result records without a
    # controller child receipt. Preserve those records, but never call them
    # controller-authorized evidence or use them to qualify an instruction.
    return run, matches[0] if matches else {
        'controller_admission': 'unavailable',
        'reason': 'No unique host-controller evaluation receipt was present.'}


def adopt(home, root, params, slot):
    """Journal an existing saved-run-linked edit without rewriting AGENTS.md or claiming a keep."""
    path, after, config, receipt = inputs(home)
    current = state(root)
    if current['active']:
        raise Refused('resolve-current-change-before-adopting-an-edit')
    if not current.get('last_id'):
        raise Refused('no-managed-baseline-for-external-edit')
    previous_dir = root / current['last_id']
    previous_resolved = read_json(previous_dir / 'resolved.json')
    previous_before = read_owned(previous_dir / 'before.bin', 65536)
    previous_after = read_owned(previous_dir / 'after.bin', 65536)
    previous_bytes = previous_before if previous_resolved.get('action') == 'restore' else previous_after
    previous_sha = digest(previous_bytes)
    if previous_sha != previous_resolved.get('result_sha256'):
        raise workload.Busy(recovery=True)
    if params['previous_sha256'] != previous_sha:
        raise Refused('journal-baseline-changed-since-inspection')
    if digest(after) != params['expected_sha256'] or digest(after) == previous_sha:
        raise Refused('no-matching-untracked-edit-to-adopt')
    context_hash = workspace_context_receipt(path.parent)
    previous_intent = read_json(previous_dir / 'intent.json')
    if context_hash != previous_intent.get('workspace_context_sha256'):
        raise Refused('workspace-context-changed-since-managed-baseline')

    baselines, candidates = [], []
    all_runs = []
    for ids, expected_hash, group in ((params['baseline_ids'], previous_sha, baselines),
                                      (params['candidate_ids'], digest(after), candidates)):
        for run_id_value in ids:
            run, admission = external_run(home, run_id_value, expected_hash, receipt['sha256'], context_hash)
            group.append((run, admission))
            all_runs.append(run)
    try:
        compare(all_runs)
    except ValueError:
        raise Refused('adoption-runs-are-not-comparable') from None
    if (any(run['model'] != all_runs[0]['model'] or not same_hardware(all_runs[0], run)
            for run in all_runs) or
            len({run.get('suite_version') for run in all_runs}) != 1):
        raise Refused('adoption-needs-one-suite-model-and-hardware')
    if max(datetime.fromisoformat(run['created']) for run, _ in baselines) > min(
            datetime.fromisoformat(run['created']) for run, _ in candidates):
        raise Refused('adoption-candidate-runs-must-follow-baseline-runs')

    parent = slot.record.get('parent_id')
    if not parent:
        raise Refused('instruction-adoption-requires-host-controller-delegation')
    observed = stamp()
    change_id = secrets.token_hex(16)
    directory = root / change_id
    directory.mkdir(mode=0o700)
    new_file(directory / 'before.bin', previous_bytes)
    new_file(directory / 'after.bin', after)
    new_file(directory / 'openclaw.json', config)
    evidence_dir = directory / 'evidence'
    evidence_dir.mkdir(mode=0o700)
    for group in (baselines, candidates):
        for run, admission in group:
            immutable(evidence_dir / (run['id'] + '.json'), run)
            immutable(evidence_dir / (run['id'] + '-admission.json'), admission)
    ids = {'baseline_ids': [run['id'] for run, _ in baselines],
           'candidate_ids': [run['id'] for run, _ in candidates]}
    admissions_complete = all(admission.get('schema') == 'argos-workload-child/1' and
                              admission.get('state') == 'released'
                              for group in (baselines, candidates) for _run, admission in group)
    immutable(directory / 'intent.json', {
        'schema': SCHEMA, 'kind': 'external-adoption', 'id': change_id,
        'sequence': current['sequence'] + 1, 'previous_id': current['last_id'],
        'parent_id': parent, 'generation': slot.record['generation'], 'observed': observed,
        'reason': params['reason'], 'before_sha256': previous_sha, 'after_sha256': digest(after),
        'workspace_context_sha256': context_hash, 'config_sha256': digest(config),
        'evaluation_config_sha256': receipt['sha256'], **ids})
    current.update(sequence=current['sequence'] + 1,
                   active={'id': change_id, 'phase': 'prepared'})
    write_json(root / 'state.json', current)
    # Recheck all inputs immediately before publishing the journal event.
    if (path.read_bytes() != after or
            (Path(home) / '.openclaw/openclaw.json').read_bytes() != config or
            workspace_context_receipt(path.parent) != context_hash):
        raise workload.Busy(recovery=True)
    immutable(directory / 'resolved.json', {
        'observed': stamp(), 'action': 'adopted-external', 'result_sha256': digest(after),
        **ids, 'qualified_experiment': False, 'independent_gain_verified': False,
        'host_controller_receipts_complete': admissions_complete,
        'qualification_limitation': 'External edits are recorded for continuity, not verified as host-managed keeps.'})
    current.update(active=None, last_id=change_id)
    write_json(root / 'state.json', current)
    evolution_recorder.observe_instruction_change(home, change_id, event='adopt')
    return {'status': 'adopted', 'change_id': change_id, 'sha256': digest(after),
            'qualified_experiment': False, 'independent_gain_verified': False,
            'baseline_ids': ids['baseline_ids'], 'candidate_ids': ids['candidate_ids'],
            'host_controller_receipts_complete': admissions_complete,
            'evidence_provenance': ('host-controller-evaluations' if admissions_complete else
                                    'saved-run-records-only'),
            'configuration_preserved': True, 'observed': observed}


def edit(home, root, params, slot):
    path, before, config, receipt = inputs(home)
    current = state(root)
    if current['active']:
        raise Refused('resolve-current-change-before-editing-again')
    if digest(before) != params['expected_sha256']:
        raise Refused('instructions-changed-since-inspection')
    if current['last_id']:
        resolved = read_json(root / current['last_id'] / 'resolved.json')
        if resolved['result_sha256'] != digest(before):
            raise Refused('untracked-owner-edit-needs-review')
    source = before.decode('utf-8')
    if source.count(params['find']) != 1:
        raise Refused('find-must-match-exactly-once')
    after = source.replace(params['find'], params['replace'], 1).encode('utf-8')
    if len(after) > 65536:
        raise Refused('resulting-instructions-exceed-limit')
    parent = slot.record.get('parent_id')
    if not parent:
        raise Refused('instruction-changes-require-host-controller-delegation')
    context_hash = workspace_context_receipt(path.parent)
    baseline, admission = load_run(home, params['baseline_id'], digest(before), receipt['sha256'], context_hash,
                                   parent, slot.record['generation'])
    observed = stamp()
    if datetime.fromisoformat(baseline['created']) > datetime.fromisoformat(observed):
        raise Refused('baseline-clock-is-ahead-of-this-change')
    change_id = secrets.token_hex(16)
    directory = root / change_id
    directory.mkdir(mode=0o700)
    new_file(directory / 'before.bin', before)
    new_file(directory / 'after.bin', after)
    new_file(directory / 'openclaw.json', config)
    immutable(directory / 'baseline.json', baseline)
    immutable(directory / 'baseline-admission.json', admission)
    intent = {'schema': SCHEMA, 'id': change_id, 'sequence': current['sequence'] + 1,
              'previous_id': current['last_id'], 'parent_id': parent, 'generation': slot.record['generation'],
              'observed': observed, 'hypothesis': params['hypothesis'], 'baseline_id': baseline['id'],
              'keep_policy': copy.deepcopy(POLICY),
              'find': params['find'], 'replacement': params['replace'],
              'before_sha256': digest(before), 'after_sha256': digest(after),
              'workspace_context_sha256': context_hash,
              'config_sha256': digest(config), 'evaluation_config_sha256': receipt['sha256'],
              'baseline_sha256': digest((json.dumps(baseline, sort_keys=True, indent=2) + '\n').encode())}
    immutable(directory / 'intent.json', intent)
    current.update(sequence=intent['sequence'], active={'id': change_id, 'phase': 'prepared'})
    write_json(root / 'state.json', current)
    # Admission serializes cooperating writers. Protected ownership is still
    # required to exclude an arbitrary same-UID editor's rename race.
    if path.read_bytes() != before or (Path(home) / '.openclaw/openclaw.json').read_bytes() != config:
        raise workload.Busy(recovery=True)
    replace_raw(path, after)
    if path.read_bytes() != after:
        raise workload.Busy(recovery=True)
    immutable(directory / 'applied.json', {'observed': stamp(), 'sha256': digest(path.read_bytes())})
    current['active'] = {'id': change_id, 'phase': 'applied', 'before_sha256': digest(before),
                         'after_sha256': digest(after), 'baseline_id': baseline['id']}
    write_json(root / 'state.json', current)
    evolution_recorder.observe_instruction_change(home, change_id, event='edit')
    return {'status': 'changed', 'change_id': change_id, 'before_sha256': digest(before),
            'after_sha256': digest(after), 'observed': intent['observed'], 'snapshot_saved': True}


def totals_keep(rule, base_parts, candidate_parts):
    """Judge added-up runs. The number of runs is fixed, because the bar was set for that number."""
    if len(base_parts) != rule['repeats_each'] or len(candidate_parts) != rule['repeats_each']:
        raise Refused('keep-needs-the-exact-number-of-runs')
    before, after = ({key: sum(part[key] for part in parts) for key in ('practice', 'heldout', 'format_errors')}
                     for parts in (base_parts, candidate_parts))
    gain = after['practice'] - before['practice']
    if gain < rule['practice_minimum_delta']:
        raise Refused('repeated-practice-gain-rule-not-met')
    if after['heldout'] < before['heldout'] - rule['heldout_slack']:
        raise Refused('heldout-partition-regression')
    if after['format_errors'] > before['format_errors'] + rule['format_error_slack']:
        raise Refused('repeated-format-nonregression-rule-not-met')
    return {'minimum_correct_gain': gain,
            'maximum_candidate_format_errors': max(part['format_errors'] for part in candidate_parts),
            'gain_kind': 'practice_total_with_heldout_guard',
            'heldout_validation': {'baseline_total_correct': before['heldout'],
                                   'candidate_total_correct': after['heldout'],
                                   'allowed_drop': rule['heldout_slack'], 'nonregression_met': True}}


def evidence(home, intent, directory, params, policy=None):
    policy = keep_policy(policy if policy is not None else intent.get('keep_policy'))
    baseline_ids = params.get('baseline_ids', [intent['baseline_id']])
    if intent['baseline_id'] not in baseline_ids:
        raise Refused('include-the-original-baseline')
    candidate_ids = params.get('candidate_ids', [])
    if len(set(baseline_ids + candidate_ids)) != len(baseline_ids + candidate_ids):
        raise Refused('evidence-runs-must-be-distinct')
    groups = []
    for ids, expected in ((baseline_ids, intent['before_sha256']), (candidate_ids, intent['after_sha256'])):
        group = []
        for run_id in ids:
            run, admission = load_run(home, run_id, expected, intent['evaluation_config_sha256'],
                                      intent['workspace_context_sha256'],
                                      intent['parent_id'], intent['generation'])
            created = datetime.fromisoformat(run['created'])
            if (expected == intent['before_sha256'] and created > datetime.fromisoformat(intent['observed']) or
                    expected == intent['after_sha256'] and created < datetime.fromisoformat(
                        read_json(directory / 'applied.json')['observed'])):
                raise Refused('evidence-is-not-from-the-measured-change-window')
            group.append((run, admission))
        groups.append(group)
    runs = [pair[0] for group in groups for pair in group]
    if len(runs) > 1:
        try:
            compare(runs)
        except ValueError:
            raise Refused('evidence-runs-are-not-comparable') from None
        if any(run['model'] != runs[0]['model'] or not same_hardware(runs[0], run) for run in runs):
            raise Refused('evidence-needs-the-same-model-tag-and-hardware')
    result = {'baseline_ids': baseline_ids, 'candidate_ids': candidate_ids,
              'qualified_experiment': bool(candidate_ids), 'independent_gain_verified': False}
    if params['action'] == 'keep':
        bases, candidates = [[pair[0] for pair in group] for group in groups]
        suite_version = bases[0]['suite_version']
        category_rule = policy.get('category_keep_rules', {}).get(suite_version)
        partition_rule = policy.get('partition_keep_rules', {}).get(suite_version)
        minimum = policy['minimum_correct_delta'].get(bases[0]['suite'])
        if minimum is None and category_rule is None and partition_rule is None:
            raise Refused('unsupported-keep-suite')
        base_metrics = [qualification_metrics(run, policy) for run in bases]
        candidate_metrics = [qualification_metrics(run, policy) for run in candidates]
        basis = base_metrics[0]['basis']
        if any(value['basis'] != basis for value in base_metrics + candidate_metrics):
            raise Refused('qualification-metric-changed-within-evidence')
        if partition_rule is not None:
            if (not isinstance(partition_rule, dict)
                    or type(partition_rule.get('practice_minimum_delta')) is not int
                    or partition_rule['practice_minimum_delta'] < 1
                    or partition_rule.get('heldout_nonregression') is not True):
                raise Refused('qualification-partition-policy-invalid')
            expected_total = bases[0].get('coverage', {}).get('total')
            if type(expected_total) is not int or expected_total < 2:
                raise Refused('qualification-partition-evidence-invalid')
            # Halves are equal unless the policy names both sizes.
            totals = partition_rule.get('partition_totals',
                                        {'practice': expected_total / 2, 'heldout': expected_total / 2})
            if sum(totals.values()) != expected_total:
                raise Refused('qualification-partition-evidence-invalid')
            base_parts = [partition_metrics(run, expected_total, totals) for run in bases]
            candidate_parts = [partition_metrics(run, expected_total, totals) for run in candidates]
            if compares_totals(partition_rule):
                result.update(policy=copy.deepcopy(policy), qualification_basis=basis,
                              **totals_keep(partition_rule, base_parts, candidate_parts))
                return result, groups
            baseline_practice = max(value['practice'] for value in base_parts)
            candidate_practice = min(value['practice'] for value in candidate_parts)
            practice_delta = candidate_practice - baseline_practice
            if practice_delta < partition_rule['practice_minimum_delta']:
                raise Refused('repeated-practice-gain-rule-not-met')
            baseline_heldout = max(value['heldout'] for value in base_parts)
            candidate_heldout = min(value['heldout'] for value in candidate_parts)
            if candidate_heldout < baseline_heldout:
                raise Refused('heldout-partition-regression')
            baseline_format_errors = min(value['format_errors'] for value in base_parts)
            candidate_format_errors = max(value['format_errors'] for value in candidate_parts)
            if candidate_format_errors > baseline_format_errors:
                raise Refused('repeated-format-nonregression-rule-not-met')
            result.update(policy=copy.deepcopy(policy), minimum_correct_gain=practice_delta,
                          maximum_candidate_format_errors=candidate_format_errors,
                          gain_kind='practice_accuracy_with_heldout_guard',
                          heldout_validation={'baseline_best_correct': baseline_heldout,
                                              'candidate_minimum_correct': candidate_heldout,
                                              'nonregression_met': True},
                          qualification_basis=basis)
            return result, groups
        if category_rule is not None:
            expected = policy.get('category_contracts', {}).get(suite_version)
            if not isinstance(expected, dict):
                raise Refused('qualification-category-evidence-missing')
            base_categories = [category_metrics(run, expected) for run in bases]
            candidate_categories = [category_metrics(run, expected) for run in candidates]
            primary = category_rule.get('primary_category')
            nonregression = category_rule.get('nonregression_categories')
            category_minimum = category_rule.get('minimum_correct_delta')
            if (primary not in expected or not isinstance(nonregression, list) or
                    any(name not in expected or name == primary for name in nonregression) or
                    type(category_minimum) is not int or category_minimum < 1):
                raise Refused('qualification-category-policy-invalid')
            reference_index = max(
                range(len(bases)),
                key=lambda index: (base_categories[index][primary]['correct'],
                                   -bases[index]['summary']['format_errors'],
                                   bases[index]['summary']['correct']))
            reference_categories = base_categories[reference_index]
            baseline_primary = reference_categories[primary]['correct']
            candidate_primary = min(stats[primary]['correct'] for stats in candidate_categories)
            category_delta = candidate_primary - baseline_primary
            if category_delta < category_minimum:
                raise Refused('repeated-category-practice-gain-rule-not-met')
            regressions = {
                name: {'baseline_reference': reference_categories[name]['correct'],
                       'candidate_minimum': min(stats[name]['correct'] for stats in candidate_categories)}
                for name in nonregression}
            if any(value['candidate_minimum'] < value['baseline_reference']
                   for value in regressions.values()):
                raise Refused('repeated-category-nonregression-rule-not-met')
            # The reference is the baseline with the best primary score; ties
            # prefer fewer format errors, then more total correct answers.
            baseline_format_errors = bases[reference_index]['summary']['format_errors']
            candidate_format_errors = max(run['summary']['format_errors'] for run in candidates)
            if candidate_format_errors > baseline_format_errors:
                raise Refused('repeated-format-nonregression-rule-not-met')
            result.update(policy=copy.deepcopy(policy), minimum_correct_gain=category_delta,
                          maximum_candidate_format_errors=candidate_format_errors,
                          gain_kind='category_accuracy',
                          category_keep_validation={
                              'suite_version': suite_version, 'primary_category': primary,
                              'reference_baseline_id': bases[reference_index]['id'],
                              'baseline_best_correct': baseline_primary,
                              'candidate_minimum_correct': candidate_primary,
                              'minimum_correct_delta': category_minimum,
                              'observed_correct_delta': category_delta,
                              'nonregression_categories': regressions,
                              'baseline_best_format_errors': baseline_format_errors,
                              'candidate_maximum_format_errors': candidate_format_errors,
                          },
                          qualification_basis=basis,
                          full_suite_minimum_correct_gain=(
                              min(run['summary']['correct'] for run in candidates) -
                              max(run['summary']['correct'] for run in bases)))
            return result, groups
        base_score = max(value['correct'] for value in base_metrics)
        candidate_score = min(value['correct'] for value in candidate_metrics)
        base_errors = min(value['format_errors'] for value in base_metrics)
        candidate_errors = max(value['format_errors'] for value in candidate_metrics)
        heldout_validation = None
        transfer_preserved = True
        if bases[0]['suite'] in ('openclaw-tool-schema', 'openclaw-tool-plan', 'openclaw-tool-sequence'):
            heldout_validation, transfer_preserved = tool_schema_transfer(bases, candidates)
        ratio = statistics.median(run['elapsed_seconds'] for run in candidates) / max(
            .000001, statistics.median(run['elapsed_seconds'] for run in bases))
        accuracy = (candidate_score - base_score >= minimum and candidate_errors <= base_errors
                    and transfer_preserved)
        reliability = (candidate_score >= base_score and candidate_errors < base_errors and
                       ratio <= policy['reliability_max_latency_ratio'] and transfer_preserved)
        if not transfer_preserved:
            raise Refused('heldout-tool-suite-regression')
        if not (accuracy or reliability):
            raise Refused('repeated-practice-gain-rule-not-met')
        result.update(policy=copy.deepcopy(policy), minimum_correct_gain=candidate_score - base_score,
                      maximum_candidate_format_errors=candidate_errors, latency_ratio=ratio,
                      gain_kind='accuracy' if accuracy else 'reliability',
                      heldout_validation=heldout_validation,
                      limitation='Configured model tag matched; installed weight identity/generalization need independent verification')
        if 'category_exclusions' in policy:
            result['qualification_basis'] = basis
            result['full_suite_minimum_correct_gain'] = (
                min(run['summary']['correct'] for run in candidates) -
                max(run['summary']['correct'] for run in bases))
    return result, groups


def resolve(home, root, params):
    path, raw, _config, receipt = inputs(home)
    current = state(root)
    if not current['active'] or current['active']['id'] != params['change_id']:
        raise Refused('change-is-not-active')
    directory = root / identifier(params['change_id'])
    intent = read_json(directory / 'intent.json')
    before = read_owned(directory / 'before.bin', 65536)
    after = read_owned(directory / 'after.bin', 65536)
    if digest(before) != intent['before_sha256'] or digest(after) != intent['after_sha256']:
        raise workload.Busy(recovery=True)
    if digest(raw) != params['expected_sha256'] or raw != after:
        if params['action'] == 'restore':
            evolution_recorder.observe_instruction_change(
                home, intent['id'], event='restore_failed',
                restore_info={'status': 'failed', 'expected_hash': intent['before_sha256'],
                              'actual_hash': digest(raw), 'reason': 'owner-edit-preserved'})
        raise Refused('candidate-instructions-were-edited-preserving-owner-bytes')
    if params['action'] == 'keep' and receipt['sha256'] != intent['evaluation_config_sha256']:
        raise Refused('configuration-changed-during-instruction-experiment')
    try:
        measured, groups = evidence(home, intent, directory, params,
                                    intent.get('keep_policy', _POLICY_V1))
    except Refused as error:
        if params['action'] != 'restore':
            raise
        # Restoring known bytes must not require a successful/comparable exam.
        # Unverified supplied IDs are not promoted into measurement claims.
        baseline_raw = read_owned(directory / 'baseline.json', 1024**2)
        if digest(baseline_raw) != intent['baseline_sha256']:
            raise workload.Busy(recovery=True)
        measured = {'baseline_ids': [intent['baseline_id']], 'candidate_ids': [],
                    'qualified_experiment': False, 'independent_gain_verified': False,
                    'rejected_evidence_code': str(error)}
        groups = [[(json.loads(baseline_raw), read_json(directory / 'baseline-admission.json'))], []]
    files = directory / 'evidence'
    files.mkdir(mode=0o700)
    for group in groups:
        for run, admission in group:
            immutable(files / (run['id'] + '.json'), run)
            immutable(files / (run['id'] + '-admission.json'), admission)
    action = params['action']
    immutable(directory / 'resolution-intent.json', {'observed': stamp(), 'action': action, **measured})
    current['active']['phase'] = 'resolving'
    write_json(root / 'state.json', current)
    if path.read_bytes() != after:
        raise workload.Busy(recovery=True)
    if action == 'restore':
        replace_raw(path, before)
    expected = before if action == 'restore' else after
    if path.read_bytes() != expected:
        if action == 'restore':
            evolution_recorder.observe_instruction_change(
                home, intent['id'], event='restore_failed',
                restore_info={'status': 'failed', 'expected_hash': intent['before_sha256'],
                              'actual_hash': digest(path.read_bytes()) if path.exists() else None,
                              'reason': 'restore-byte-mismatch'})
        raise workload.Busy(recovery=True)
    observed = stamp()
    immutable(directory / 'resolved.json', {'observed': observed, 'action': action,
              'result_sha256': digest(expected), **measured})
    current.update(active=None, last_id=intent['id'])
    write_json(root / 'state.json', current)
    evolution_recorder.observe_instruction_change(home, intent['id'], event='resolve')
    return {'status': 'restored' if action == 'restore' else 'kept', 'change_id': intent['id'],
            'sha256': digest(expected), 'observed': observed, 'configuration_preserved': True, **measured}


def perform(home, operation, params, *, delegation=None):
    stage = 'reservation'
    try:
        with workload.reserve(home, 'maintenance', delegation=delegation) as slot:
            try:
                stage = 'request-validation'
                validate_request(operation, params)
                if operation == 'audit':
                    stage = 'journal-audit'
                    result = audit(home)
                else:
                    stage = 'journal-root'
                    root = root_path(home)
                    if operation == 'inspect':
                        stage = 'instruction-inspect'
                        result = inspect(home, root)
                    elif operation == 'edit':
                        stage = 'instruction-edit'
                        result = edit(home, root, params, slot)
                    elif operation == 'adopt':
                        stage = 'instruction-adopt'
                        result = adopt(home, root, params, slot)
                    else:
                        stage = 'instruction-resolve'
                        result = resolve(home, root, params)
            except Refused as error:
                result = {'status': 'rejected', 'code': str(error), 'workspace_mutated': False}
            slot.complete()
            return result
    except workload.Busy as error:
        # This stage is a closed diagnostic for the host controller. It excludes
        # paths, prompts and raw exception messages while showing where a
        # delegated maintenance child hit its recovery guard.
        error.operation_stage = stage
        raise


def audit(home):
    """Verify host instruction events, snapshots and evidence; no prose inference.

    This does not certify the free-form IMPROVEMENT-LOG or independent model gain.
    It is read-only and never repairs/reclaims an uncertain journal.
    """
    report = {'schema': 'argos-instruction-audit/1',
              'scope': 'host instruction journal and the evaluation configuration it records',
              'status': 'failed', 'passed': False, 'changes': [],
              'full_log_claims_verified': False, 'independent_gain_verified': False}
    try:
        root = storage.safe_local(Path(home) / '.local/state/argos-live/instruction-changes')
        if not root.exists():
            report.update(status='empty', passed=True, qualified_experiments=0,
                          note='No host-managed instruction experiments have been recorded.')
            return report
        if not (root / 'state.json').exists():
            if any(root.iterdir()):
                raise ValueError('journal-index-missing')
            report.update(status='empty', passed=True, qualified_experiments=0,
                          note='No host-managed instruction experiments have been recorded.')
            return report
        current = read_json(root / 'state.json')
        if current['schema'] != SCHEMA or current['active'] is not None:
            raise ValueError('unfinished-change')
        entries = []
        for directory in root.iterdir():
            if re.fullmatch('[a-f0-9]{32}', directory.name):
                entries.append((read_json(directory / 'intent.json'), directory))
        entries.sort(key=lambda item: item[0]['sequence'])
        previous, previous_sha = None, None
        for index, (intent, directory) in enumerate(entries, 1):
            before = read_owned(directory / 'before.bin', 65536)
            after = read_owned(directory / 'after.bin', 65536)
            config = read_owned(directory / 'openclaw.json', 1024**2)
            if intent.get('kind') == 'external-adoption':
                resolved = read_json(directory / 'resolved.json')
                ids = {field: intent.get(field) for field in ('baseline_ids', 'candidate_ids')}
                if (intent['id'] != directory.name or intent['schema'] != SCHEMA or
                        intent['sequence'] != index or intent['previous_id'] != previous or
                        previous_sha is None or digest(before) != previous_sha or
                        digest(before) != intent['before_sha256'] or digest(after) != intent['after_sha256'] or
                        digest(config) != intent['config_sha256'] or
                        not _snapshot_receipt_matches(config, intent['evaluation_config_sha256']) or
                        workspace_context_receipt(inputs(home)[0].parent) != intent['workspace_context_sha256']):
                    raise ValueError('external-adoption-snapshot-or-chain-mismatch')
                text(intent['reason'], 1024)
                if (not isinstance(intent.get('parent_id'), str) or not intent['parent_id'] or
                        type(intent.get('generation')) is not int or intent['generation'] < 1 or
                        not isinstance(ids['baseline_ids'], list) or len(ids['baseline_ids']) != 2 or
                        not isinstance(ids['candidate_ids'], list) or len(ids['candidate_ids']) != 2 or
                        len(set(ids['baseline_ids'] + ids['candidate_ids'])) != 4):
                    raise ValueError('external-adoption-metadata-invalid')
                validate_request('adopt', {**ids, 'expected_sha256': digest(after),
                                           'previous_sha256': digest(before), 'reason': intent['reason']})
                groups = [[], []]
                for group_index, field in enumerate(('baseline_ids', 'candidate_ids')):
                    expected_hash = digest(before) if group_index == 0 else digest(after)
                    for run_id_value in ids[field]:
                        run, admission = external_run(home, run_id_value, expected_hash,
                                                      intent['evaluation_config_sha256'],
                                                      intent['workspace_context_sha256'])
                        if (read_json(directory / 'evidence' / (run_id_value + '.json')) != run or
                                read_json(directory / 'evidence' / (run_id_value + '-admission.json')) != admission):
                            raise ValueError('external-adoption-evidence-snapshot-mismatch')
                        groups[group_index].append((run, admission))
                admissions_complete = all(admission.get('schema') == 'argos-workload-child/1' and
                                          admission.get('state') == 'released'
                                          for group in groups for _run, admission in group)
                try:
                    compare([pair[0] for group in groups for pair in group])
                except ValueError:
                    raise ValueError('external-adoption-runs-not-comparable') from None
                runs = [pair[0] for group in groups for pair in group]
                if (len({run.get('suite_version') for run in runs}) != 1 or
                        any(run['model'] != runs[0]['model'] or not same_hardware(runs[0], run)
                            for run in runs) or
                        max(datetime.fromisoformat(run['created']) for run, _ in groups[0]) >
                        min(datetime.fromisoformat(run['created']) for run, _ in groups[1])):
                    raise ValueError('external-adoption-run-contract-mismatch')
                observed = datetime.fromisoformat(intent['observed'])
                resolved_observed = datetime.fromisoformat(resolved['observed'])
                if (observed.tzinfo is None or resolved_observed.tzinfo is None or
                        resolved_observed < observed or resolved.get('action') != 'adopted-external' or
                        resolved.get('result_sha256') != digest(after) or
                        resolved.get('baseline_ids') != ids['baseline_ids'] or
                        resolved.get('candidate_ids') != ids['candidate_ids'] or
                        resolved.get('qualified_experiment') is not False or
                        resolved.get('independent_gain_verified') is not False or
                        resolved.get('host_controller_receipts_complete') is not admissions_complete):
                    raise ValueError('external-adoption-resolution-invalid')
                def external_score(group):
                    values = [pair[0] for pair in group]
                    return {'run_ids': [run['id'] for run in values],
                            'scores': [{'correct': run['summary']['correct'], 'total': run['summary']['total'],
                                        'format_errors': run['summary']['format_errors']} for run in values]}
                report['changes'].append({
                    'change_id': intent['id'], 'action': 'adopted-external',
                    'before_sha256': digest(before), 'after_sha256': digest(after),
                    'qualified_experiment': False, 'independent_gain_verified': False,
                    'reason': intent['reason'], 'baseline': external_score(groups[0]),
                    'candidate': external_score(groups[1]),
                    'host_controller_receipts_complete': admissions_complete,
                    'evidence_provenance': ('host-controller-evaluations' if admissions_complete else
                                            'saved-run-records-only'),
                    'note': 'Recorded an existing agent/owner edit; evidence is preserved but this is not a host-managed keep.'})
                previous, previous_sha = intent['id'], digest(after)
                continue
            baseline = read_owned(directory / 'baseline.json', 1024**2)
            applied = read_json(directory / 'applied.json')
            resolved = read_json(directory / 'resolved.json')
            resolution = read_json(directory / 'resolution-intent.json')
            if (intent['id'] != directory.name or intent['schema'] != SCHEMA or
                    intent['sequence'] != index or intent['previous_id'] != previous or
                    digest(before) != intent['before_sha256'] or digest(after) != intent['after_sha256'] or
                    digest(config) != intent['config_sha256'] or digest(baseline) != intent['baseline_sha256'] or
                    not _snapshot_receipt_matches(config, intent['evaluation_config_sha256']) or
                    json.loads(baseline).get('prompt_fingerprint', {}).get('workspace_context_sha256') !=
                    intent['workspace_context_sha256'] or
                    applied['sha256'] != digest(after) or previous_sha is not None and digest(before) != previous_sha):
                raise ValueError('snapshot-or-chain-mismatch')
            source = before.decode('utf-8')
            if source.count(intent['find']) != 1 or source.replace(intent['find'], intent['replacement'], 1).encode() != after:
                raise ValueError('patch-replay-mismatch')
            timestamps = [datetime.fromisoformat(item['observed']) for item in (intent, applied, resolution, resolved)]
            if timestamps != sorted(timestamps) or any(item.tzinfo is None for item in timestamps):
                raise ValueError('event-time-mismatch')
            if resolution['action'] != resolved['action']:
                raise ValueError('resolution-mismatch')
            resulting = digest(before if resolved['action'] == 'restore' else after)
            if resolved['action'] not in {'keep', 'restore'} or resolved['result_sha256'] != resulting:
                raise ValueError('resolution-byte-mismatch')
            groups = [[], []]
            measured = {'baseline_ids': resolved.get('baseline_ids', []),
                        'candidate_ids': resolved.get('candidate_ids', []),
                        'qualified_experiment': False, 'independent_gain_verified': False}
            if not resolved.get('rejected_evidence_code'):
                policy = resolved.get('policy', intent.get('keep_policy', _POLICY_V1))
                measured, groups = evidence(home, intent, directory, {
                    'action': resolved['action'], 'baseline_ids': resolved['baseline_ids'],
                    'candidate_ids': resolved['candidate_ids']}, policy)
                if any(resolved.get(key) != value or resolution.get(key) != value for key, value in measured.items()):
                    raise ValueError('measured-evidence-mismatch')
                for group in groups:
                    for run, admission in group:
                        if (read_json(directory / 'evidence' / (run['id'] + '.json')) != run or
                                read_json(directory / 'evidence' / (run['id'] + '-admission.json')) != admission):
                            raise ValueError('saved-evidence-mismatch')
            elif resolved['action'] != 'restore' or resolved.get('qualified_experiment') is not False:
                raise ValueError('unverified-evidence-claimed-as-gain')
            def score_summary(group):
                values = [pair[0] for pair in group]
                return {'run_ids': [run['id'] for run in values],
                        'scores': [{'correct': run['summary']['correct'], 'total': run['summary']['total'],
                                    'format_errors': run['summary']['format_errors']} for run in values],
                        'median_elapsed_seconds': (statistics.median(run['elapsed_seconds'] for run in values)
                                                   if values else None)}

            baseline_scores = [pair[0]['summary']['correct'] for pair in groups[0]]
            candidate_scores = [pair[0]['summary']['correct'] for pair in groups[1]]
            worst_case_delta = (min(candidate_scores) - max(baseline_scores)
                                if baseline_scores and candidate_scores else None)
            change_report = {'change_id': intent['id'], 'action': resolved['action'],
                'before_sha256': digest(before), 'after_sha256': digest(after),
                'qualified_experiment': resolved['qualified_experiment'], 'observed': resolved['observed'],
                'baseline': score_summary(groups[0]), 'candidate': score_summary(groups[1]),
                'worst_case_correct_delta': worst_case_delta,
                'gain_kind': resolved.get('gain_kind'),
                'minimum_correct_gain': resolved.get('minimum_correct_gain'),
                'maximum_candidate_format_errors': resolved.get('maximum_candidate_format_errors'),
                'category_keep_validation': resolved.get('category_keep_validation'),
                'policy': resolved.get('policy')}
            if resolved.get('qualification_basis'):
                policy = keep_policy(resolved['policy'])
                for group, score_key in ((groups[0], 'baseline'), (groups[1], 'candidate')):
                    change_report[score_key]['qualification_scores'] = [
                        {'run_id': run['id'], 'correct': metrics['correct'],
                         'total': metrics['total'], 'format_errors': metrics['format_errors']}
                        for run, _admission in group
                        for metrics in [qualification_metrics(run, policy)]]
                base_qualified = [qualification_metrics(pair[0], policy)['correct'] for pair in groups[0]]
                candidate_qualified = [qualification_metrics(pair[0], policy)['correct'] for pair in groups[1]]
                change_report.update(qualification_basis=resolved['qualification_basis'],
                                     worst_case_qualification_correct_delta=(
                                         min(candidate_qualified) - max(base_qualified)
                                         if base_qualified and candidate_qualified else None),
                                     full_suite_minimum_correct_gain=resolved.get(
                                         'full_suite_minimum_correct_gain'))
            report['changes'].append(change_report)
            previous, previous_sha = intent['id'], resulting
        _path, live, _config, _receipt = inputs(home)
        if (not entries and current['sequence'] == 0 and current['last_id'] is None):
            report.update(status='empty', passed=True, qualified_experiments=0,
                          note='No host-managed instruction experiments have been recorded.')
            return report
        if (not entries or current['sequence'] != len(entries) or current['last_id'] != previous or
                digest(live) != previous_sha or
                workspace_context_receipt(_path.parent) != entries[-1][0]['workspace_context_sha256']):
            raise ValueError('current-instructions-or-index-mismatch')
        journaled_sha, journaled_raw, acknowledged = journaled_configuration(
            root, current, entries[-1][0], entries[-1][1])
        report['configuration'] = {'journaled_sha256': journaled_sha, 'live_sha256': _receipt['sha256'],
                                   'acknowledgements': acknowledged,
                                   'status': ('matches' if journaled_sha == _receipt['sha256'] else
                                              'changed-outside-journal')}
        if journaled_sha != _receipt['sha256']:
            report['configuration']['changed_settings'] = changed_settings(journaled_raw, _receipt)
            raise ValueError('current-configuration-mismatch')
        report.update(status='verified', passed=True,
                      qualified_experiments=sum(item['qualified_experiment'] for item in report['changes']),
                      adopted_external_edits=sum(item['action'] == 'adopted-external'
                                                 for item in report['changes']))
    except (ValueError, KeyError, OSError, TypeError) as error:
        report['error'] = type(error).__name__  # Never echo private inputs/paths.
        # These fixed codes describe journal consistency failures without
        # exposing paths, prompt text, or raw exception messages to the agent.
        if isinstance(error, ValueError) and str(error) in AUDIT_ERROR_CODES:
            report['error_code'] = str(error)
    return report


def main(argv=None):
    """Host/owner command line: audit the journal, or acknowledge an intended settings change."""
    parser = argparse.ArgumentParser(prog='python3 -m argoslive.instruction_changes',
                                     description='Audit the instruction journal or acknowledge a settings change.')
    parser.add_argument('--home', default=str(Path.home()))
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('audit', help='Verify the journal and the live evaluation configuration.')
    acknowledge = commands.add_parser(
        'acknowledge-configuration',
        help='Record the live model and generation settings as an intended owner change.')
    acknowledge.add_argument('--reason', required=True)
    args = parser.parse_args(argv)
    home = Path(args.home)
    if args.command == 'audit':
        result = audit(home)
        ok = result['passed']
    else:
        try:
            with workload.reserve(home, 'maintenance') as slot:
                result = acknowledge_configuration(home, args.reason)
                slot.complete()
        except Refused as error:
            result = {'status': 'rejected', 'code': str(error)}
        except workload.Busy:
            result = {'status': 'rejected', 'code': 'host-busy'}
        ok = result['status'] in ('acknowledged', 'unchanged', 'no-journal')
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

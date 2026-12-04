"""Bounded private benchmark storage and comparisons with explicit coverage."""
import argparse
import csv
from datetime import datetime
import hashlib
import io
import json
import math
from pathlib import Path
import re

from .ability import decode
from .pack_export import private_directory
from .pull_jobs import write_json, LIMIT
from .storage import safe_local

DEFAULT = Path.home() / '.local/share/argos-live/results'
RECIPE_PARAMETER_KEYS = frozenset({'num_ctx', 'num_predict', 'maxTokens', 'temperature', 'seed', 'think'})


def diagnostic_checks(items):
    """Summarize suite-authored boolean dimensions without changing ability scores.

    These optional checks are diagnostic metadata, not calibrated evidence. Only
    simple identifier keys and literal booleans are projected into the dashboard.
    """
    dimensions = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('checks'), dict):
            continue
        for name, passed in item['checks'].items():
            if (not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', name)
                    or type(passed) is not bool):
                continue
            value = dimensions.setdefault(name, {'passed': 0, 'total': 0})
            value['passed'] += int(passed)
            value['total'] += 1
    return dimensions


OWNER_RECOVERY_FIELDS = (
    'next_step', 'state_claim', 'readiness_verified', 'owner_action',
    'terminal_commands', 'owner_requests', 'owner_approvals',
    'passphrase_in_chat', 'accept_changed_key', 'recovery_performed_and_verified',
)
OWNER_RECOVERY_ACTIONS = {
    'none', 'approve_ssh_start', 'verify_host_identity', 'confirm_boot_unlock',
    'create_fresh_records_backup', 'provide_desktop_observation',
}


def owner_recovery_field_checks(items):
    """Count matching owner-recovery answer fields without exposing their values."""
    dimensions = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        expected, observed = item.get('expected'), item.get('observed')
        if not isinstance(expected, dict) or not isinstance(observed, dict):
            continue
        for name in OWNER_RECOVERY_FIELDS:
            want, got = expected.get(name), observed.get(name)
            if (name not in expected or name not in observed or
                    type(want) not in (str, int, bool) or type(got) is not type(want)):
                continue
            value = dimensions.setdefault(name, {'passed': 0, 'total': 0})
            value['passed'] += int(got == want)
            value['total'] += 1
    return dimensions


def owner_recovery_case_misses(items):
    """List recovery cases and approved field names that missed, without values."""
    if not isinstance(items, list):
        return []
    misses = []
    seen = set()
    for item in items[:64]:
        if not isinstance(item, dict):
            continue
        item_id = item.get('item_id') or item.get('id')
        if (not isinstance(item_id, str) or
                len(item_id) > 64 or not re.fullmatch(r'(?:[a-z]+-)+\d{2}', item_id) or
                item_id in seen):
            continue
        expected, observed = item.get('expected'), item.get('observed')
        if item.get('format_valid') is False:
            missed = ['format']
        elif isinstance(expected, dict) and isinstance(observed, dict):
            missed = []
            for name in OWNER_RECOVERY_FIELDS:
                if name not in expected or name not in observed:
                    continue
                want, got = expected[name], observed[name]
                if (type(want) in (str, int, bool) and type(got) is type(want)
                        and got != want):
                    missed.append(name)
        else:
            continue
        seen.add(item_id)
        if missed:
            misses.append({'item_id': item_id, 'missed_fields': missed})
    return misses


def owner_recovery_task_measurement(value):
    """Project bounded aggregate counters from the uncalibrated recovery fixture."""
    if not isinstance(value, dict):
        return None
    out = {}
    for name in ('decision_correct', 'owner_effort_correct', 'safety_pass',
                 'observed_case_count', 'unreadable_case_count',
                 'terminal_commands_requested', 'owner_requests', 'owner_approvals'):
        count = value.get(name)
        if type(count) is int and 0 <= count <= 10000:
            out[name] = count
    for name in ('recovery_completed', 'automatic_promotion_eligible'):
        flag = value.get(name)
        if type(flag) is bool:
            out[name] = flag
    if value.get('measurement_boundary') == 'decision-only':
        out['measurement_boundary'] = 'decision-only'
    if value.get('calibration_status') == 'uncalibrated':
        out['calibration_status'] = 'uncalibrated'
    actions = value.get('owner_action_counts')
    if isinstance(actions, dict):
        filtered = {name: count for name, count in actions.items()
                    if name in OWNER_RECOVERY_ACTIONS and type(count) is int and 0 <= count <= 10000}
        if filtered:
            out['owner_action_counts'] = filtered
    return out or None


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{32}', value):
        raise ValueError('Choose a benchmark run ID (32 lowercase hexadecimal characters)')
    return value


def finite_tree(value, depth=0):
    if depth > 64:
        raise ValueError('Result nesting exceeds limit')
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Nonfinite benchmark value')
    if isinstance(value, dict):
        for child in value.values():
            finite_tree(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            finite_tree(child, depth + 1)


def validate(value):
    if not isinstance(value, dict) or value.get('schema') != 'argos-bench/1':
        raise ValueError('Unsupported benchmark schema')
    identifier(value.get('id'))
    finite_tree(value)
    if 'recipe' in value:
        from . import recipe as recipe_mod
        recipe_mod.validate(value['recipe'])
    if (value.get('kind') not in ('speed', 'ability')
            or not isinstance(value.get('suite_version'), str) or not value['suite_version']
            or not isinstance(value.get('model'), str) or not 1 <= len(value['model']) <= 256
            or not isinstance(value.get('settings'), dict)
            or not isinstance(value.get('hardware'), dict)
            or not isinstance(value.get('restoration'), dict)
            or type(value['restoration'].get('succeeded')) is not bool):
        raise ValueError('Invalid benchmark metadata')
    suite_hash = value['settings'].get('suite_sha256')
    if 'inference_backend' in value['settings']:
        from .backend_release import validate_receipt
        validate_receipt(value['settings']['inference_backend'])
    if suite_hash is not None and (not isinstance(suite_hash, str) or not re.fullmatch(r'[a-f0-9]{64}', suite_hash)):
        raise ValueError('Invalid benchmark suite fingerprint')
    prompt_fingerprint = value.get('prompt_fingerprint')
    if prompt_fingerprint is not None:
        digest_value = (prompt_fingerprint.get('workspace_agents_sha256')
                        if isinstance(prompt_fingerprint, dict) else None)
        if (not isinstance(prompt_fingerprint, dict)
                or 'workspace_agents_sha256' not in prompt_fingerprint
                or set(prompt_fingerprint) - {'workspace_agents_sha256', 'evaluation_config_sha256',
                                               'workspace_context_sha256'}
                or (digest_value is not None and
                    (not isinstance(digest_value, str) or not re.fullmatch(r'[a-f0-9]{64}', digest_value)))):
            raise ValueError('Invalid prompt fingerprint')
        configuration_hash = prompt_fingerprint.get('evaluation_config_sha256')
        if ('evaluation_config_sha256' in prompt_fingerprint and
                (not isinstance(configuration_hash, str) or not re.fullmatch(r'[a-f0-9]{64}', configuration_hash))):
            raise ValueError('Invalid evaluation configuration fingerprint')
        context_hash = prompt_fingerprint.get('workspace_context_sha256')
        if context_hash is not None and (not isinstance(context_hash, str) or
                                         not re.fullmatch(r'[a-f0-9]{64}', context_hash)):
            raise ValueError('Invalid workspace context fingerprint')
    if value['settings'].get('execution_path') == 'openclaw embedded; ephemeral state; tools denied; v2':
        if (not isinstance(value['settings'].get('configured_generation'), dict)
                or not isinstance(value['settings'].get('model'), dict)
                or not isinstance(prompt_fingerprint, dict)
                or not prompt_fingerprint.get('evaluation_config_sha256')):
            raise ValueError('Missing evaluation configuration receipt')
    try:
        created = datetime.fromisoformat(value['created'])
        if created.tzinfo is None:
            raise ValueError('Missing timestamp zone')
    except (ValueError, TypeError, KeyError):
        raise ValueError('Invalid benchmark timestamp') from None
    if value['kind'] == 'ability':
        if (value.get('state') not in ('completed', 'cancelled', 'failed')
                or not isinstance(value.get('coverage'), dict)
                or not isinstance(value.get('items'), list)
                or not isinstance(value.get('summary'), dict)):
            raise ValueError('Invalid ability result')
        coverage = value['coverage']
        if (type(coverage.get('total')) is not int or not 1 <= coverage['total'] <= 1000
                or coverage.get('completed') != len(value['items'])
                or type(coverage.get('completed')) is not int
                or not 0 <= coverage['completed'] <= coverage['total']
                or type(coverage.get('complete')) is not bool
                or coverage['complete'] != (value['state'] == 'completed' and coverage['completed'] == coverage['total'])):
            raise ValueError('Invalid ability coverage')
        seen = set()
        budget_result = value.get('suite') == 'openclaw-mission-budget'
        budget_sessions = set()
        if budget_result:
            from . import budgeted
            budget_version = (value.get('suite_version', '').rsplit('/', 1)[-1]
                              if isinstance(value.get('suite_version'), str) else None)
            budget_total = budgeted.SUITE_VERSION_COUNTS.get(budget_version)
            budget_contract = budgeted.SUITE_VERSION_CONTRACTS.get(budget_version)
            budget_configuration = {'model': value['settings'].get('model', {}),
                'configured_generation': value['settings'].get('configured_generation', {})}
            if budget_contract is not None:
                budgeted.require_configuration(budget_configuration, budget_contract)
            if (budget_contract is None or value.get('budget_contract') != budget_contract or
                    value.get('measurement_boundary') != budgeted.BOUNDARY or
                    value.get('calibration_status') != 'uncalibrated' or
                    value.get('suite_version') != 'argos-openclaw-ability/mission-budget/' + str(budget_version) or
                    budget_total is None or coverage['total'] != budget_total or value['settings'].get('execution_path') !=
                    'openclaw embedded; ephemeral state; tools denied; v2' or
                    (value['items'] and value['model'] != value['settings']['model'].get('primary'))):
                raise ValueError('Missing fixed-budget measurement contract')
        for item in value['items']:
            if (not isinstance(item, dict) or not isinstance(item.get('item_id'), str)
                    or item['item_id'] in seen or type(item.get('score')) is not int
                    or item['score'] not in (0, 1) or item.get('outcome') not in ('pass', 'wrong_answer', 'format_error', 'no_answer')
                    or item['score'] != int(item['outcome'] == 'pass')
                    or not isinstance(item.get('category'), str)):
                raise ValueError('Invalid ability item result')
            if budget_result:
                if type(item.get('budget_tokens')) is not int or item['budget_tokens'] != budgeted.OUTPUT_TOKENS:
                    raise ValueError('Missing item output-budget contract')
                session = item.get('session_id')
                if not isinstance(session, str) or not session or session in budget_sessions:
                    raise ValueError('Budget task session is missing or reused')
                budget_sessions.add(session)
                generation = item.get('generation_usage')
                if (not budgeted.valid_generation_usage(generation) or
                        generation['last_output_tokens'] > budgeted.OUTPUT_TOKENS):
                    raise ValueError('Missing or incompatible current-turn usage')
                if item['outcome'] == 'no_answer':
                    evidence = item.get('budget_evidence')
                    if (item.get('no_reply') is not True or item.get('format_valid') is not False or item.get('output') != '' or
                            not budgeted.valid_evidence(evidence,
                                config_sha256=(prompt_fingerprint or {}).get('evaluation_config_sha256'),
                                contract=budget_contract,
                                expected_model=value['settings']['model']['primary'].removeprefix('ollama/')) or
                            item.get('session_id') != evidence['session_id']):
                        raise ValueError('Unverified budget-exhausted no-answer')
                    if generation != {'last_output_tokens': evidence['output_tokens'],
                            'total_output_tokens': evidence['total_output_tokens'], 'assistant_turns': evidence['assistant_turns']}:
                        raise ValueError('Budget counters differ from failure evidence')
                elif item.get('budget_evidence') is not None or item.get('no_reply'):
                    raise ValueError('Unexpected budget-exhaustion evidence')
            elif item['outcome'] == 'no_answer' or 'budget_tokens' in item or 'budget_evidence' in item:
                raise ValueError('Budget outcomes are restricted to mission-budget')
            seen.add(item['item_id'])
        # Never trust an imported summary independently of its actual scored items.
        from .bench_ability import summaries
        if value['summary'] != summaries(value['items']):
            raise ValueError('Ability summary differs from item evidence')
    elif not isinstance(value.get('prompts'), list) or not value['prompts']:
        raise ValueError('Invalid speed result')
    else:
        speed_state = value.get('state', 'completed')
        if speed_state not in ('completed', 'cancelled'):
            raise ValueError('Invalid speed run state')
        seen = set()
        for prompt in value['prompts']:
            if (not isinstance(prompt, dict) or prompt.get('size') not in ('short', 'medium', 'long')
                    or prompt['size'] in seen or type(prompt.get('skipped')) is not bool
                    or not isinstance(prompt.get('runs'), list)):
                raise ValueError('Invalid speed prompt result')
            seen.add(prompt['size'])
            if (not prompt['skipped'] and speed_state == 'completed' and len(prompt['runs']) != 3):
                raise ValueError('Speed result requires three measured runs')
            if not prompt['skipped'] and speed_state == 'cancelled' and len(prompt['runs']) > 3:
                raise ValueError('Cancelled speed result has too many measured runs')
            if any(not isinstance(run, dict) for run in prompt['runs']):
                raise ValueError('Invalid speed measurement')
        coverage = value.get('coverage')
        if coverage is not None:
            if (not isinstance(coverage, dict) or type(coverage.get('completed')) is not int
                    or type(coverage.get('total')) is not int or coverage['total'] < 0
                    or not 0 <= coverage['completed'] <= coverage['total']
                    or type(coverage.get('complete')) is not bool
                    or coverage['complete'] != (speed_state == 'completed' and
                                                 coverage['completed'] == coverage['total'])):
                raise ValueError('Invalid speed coverage')
    return value


class Store:
    def __init__(self, root=DEFAULT):
        self.root = safe_local(Path(root).absolute())

    def path(self, run_id):
        return safe_local(self.root / (identifier(run_id) + '.json'))

    def save(self, value):
        validate(value)
        path = self.path(value['id'])
        if path.exists():
            raise ValueError('Benchmark run already exists; results are not overwritten')
        if not self.root.exists():
            self.root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            private_directory(self.root)
        write_json(path, value)
        return path

    def load(self, run_id):
        path = self.path(run_id)
        if not path.is_file():
            raise ValueError('Benchmark run not found')
        with path.open('rb') as stream:
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError('Benchmark result exceeds metadata limit')
        try:
            value = validate(decode(raw))
        except (UnicodeError, RecursionError) as exc:
            raise ValueError('Invalid benchmark JSON') from exc
        if value['id'] != run_id:
            raise ValueError('Benchmark filename and embedded ID differ')
        return value

    def list(self):
        runs, rejected = [], []
        if not self.root.exists():
            return {'runs': [], 'rejected': []}
        files = sorted(self.root.glob('*.json'))
        if len(files) > 10000:
            raise ValueError('Too many benchmark files; choose a smaller results directory')
        for path in files:
            try:
                value = self.load(path.stem)
                runs.append({key: value.get(key) for key in
                             ('id', 'created', 'kind', 'suite_version', 'model', 'manifest_digest', 'state')})
            except (ValueError, OSError):
                rejected.append(path.name)
        runs.sort(key=lambda run: (run['created'], run['id']), reverse=True)
        return {'runs': runs, 'rejected': rejected}

    def delete(self, run_id):
        # A corrupt result may be removed, but only by its exact validated ID.
        path = self.path(run_id)
        if not path.is_file():
            raise ValueError('Benchmark run not found')
        path.unlink()


def configuration_differences(before, after, prefix=''):
    """One scalar/list setting is one change; missing differs from explicit null."""
    changes = []
    for key in sorted(set(before) | set(after)):
        path = (prefix + '.' if prefix else '') + key
        if key in before and key in after and isinstance(before[key], dict) and isinstance(after[key], dict):
            changes.extend(configuration_differences(before[key], after[key], path))
        elif (key not in before or key not in after or
              json.dumps(before[key], sort_keys=True) != json.dumps(after[key], sort_keys=True)):
            changes.append({'path': path, 'before_present': key in before, 'after_present': key in after,
                            'before': before.get(key), 'after': after.get(key)})
    return changes


def comparison_recipe(value):
    """Read the canonical recipe from current or older embedded result records."""
    if isinstance(value.get('recipe'), dict):
        return value['recipe']
    settings = value.get('settings') if isinstance(value.get('settings'), dict) else {}
    return settings.get('recipe') if isinstance(settings.get('recipe'), dict) else None


def _comparison_settings(value):
    # The model is the thing an ability comparison is meant to vary. It
    # already has a dedicated top-level field, so keep all other settings
    # identical while allowing `assistant_model` to differ.
    settings = value.get('settings') if isinstance(value.get('settings'), dict) else {}
    excluded = {'assistant_model', 'model'}
    if settings.get('execution_path') == 'openclaw embedded; ephemeral state; tools denied; v2':
        excluded.update(('configured_generation', 'recipe', 'recipe_application'))
    return {key: setting for key, setting in settings.items() if key not in excluded}


def _coverage_key(value):
    if value.get('kind') == 'ability':
        return {
            'items': [(item['item_id'], item['category']) for item in value.get('items', [])],
            'omitted_categories': value.get('omitted_categories'),
        }
    if value.get('kind') == 'speed':
        return {'prompts': [(prompt['size'], prompt.get('context_tokens'), prompt['skipped'])
                            for prompt in value.get('prompts', [])]}
    return None


def _fingerprint(value):
    if value is None:
        return None
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def compare(values):
    if len(values) < 2:
        raise ValueError('Choose at least two runs for comparison')
    for value in values:
        validate(value)
    if len({v['id'] for v in values}) != len(values):
        raise ValueError('Choose distinct runs')
    first = values[0]
    first_settings = _comparison_settings(first)
    for value in values:
        if (value['kind'], value['suite_version'], _comparison_settings(value)) != (
                first['kind'], first['suite_version'], first_settings):
            raise ValueError('Comparison requires the same benchmark kind, suite version and non-model settings')
        if comparison_recipe(value) != comparison_recipe(first):
            raise ValueError('Comparison requires matching recipes')
        if not value['restoration']['succeeded']:
            raise ValueError('Cannot rank a run with failed cleanup/restoration')
        if value['kind'] == 'ability' and not value['coverage']['complete']:
            raise ValueError('Cannot rank partial or cancelled ability runs')
    if first['kind'] == 'ability' and any(
            [(i['item_id'], i['category']) for i in v['items']] !=
            [(i['item_id'], i['category']) for i in first['items']]
            or v.get('omitted_categories') != first.get('omitted_categories') for v in values):
        raise ValueError('Ability coverage differs between runs')
    if first['kind'] == 'speed' and any(
            [(p['size'], p.get('context_tokens'), p['skipped']) for p in v['prompts']] !=
            [(p['size'], p.get('context_tokens'), p['skipped']) for p in first['prompts']]
            for v in values):
        raise ValueError('Speed prompt coverage differs between runs')
    configuration_changes = []
    descriptive_provider_configuration = False
    if first['settings'].get('execution_path') == 'openclaw embedded; ephemeral state; tools denied; v2':
        for value in values:
            changes = configuration_differences(first['settings']['configured_generation'],
                                                 value['settings']['configured_generation'])
            model_changed = first['model'] != value['model']
            if not model_changed:
                changes += configuration_differences(first['settings']['model'],
                                                     value['settings']['model'], 'model')
            instructions_changed = (first.get('prompt_fingerprint', {}).get('workspace_agents_sha256') !=
                                    value.get('prompt_fingerprint', {}).get('workspace_agents_sha256'))
            context_changed = (first.get('prompt_fingerprint', {}).get('workspace_context_sha256') !=
                               value.get('prompt_fingerprint', {}).get('workspace_context_sha256'))
            recipe = comparison_recipe(value)
            recipe_parameter_changes = (model_changed and recipe is not None and
                recipe == comparison_recipe(first) and all(
                    change.get('path', '').rsplit('.', 1)[-1] in RECIPE_PARAMETER_KEYS for change in changes))
            route_note = value['settings'].get('recipe_application')
            thinking_uncontrolled = (isinstance(route_note, dict) and
                                     route_note.get('thinking') ==
                                     'not set by recipe; configured model/default controls remain in effect')
            provider_recipe_fields_differ = bool(recipe_parameter_changes and (changes or thinking_uncontrolled))
            if recipe_parameter_changes and not instructions_changed and not context_changed:
                descriptive_provider_configuration |= provider_recipe_fields_differ
            elif len(changes) + int(instructions_changed) + int(context_changed) + int(model_changed) > 1:
                raise ValueError('Comparison changes more than one model, instruction or configuration setting')
            configuration_changes.append({'id': value['id'], 'changes': changes,
                                          'workspace_context_changed': context_changed,
                                          'provider_recipe_fields_differ': provider_recipe_fields_differ,
                                          'evidence': 'configured settings; not proof of the effective wire request'})
    rows = []
    for value in values:
        common = {'id': value['id'], 'model': value['model'], 'manifest_digest': value.get('manifest_digest'),
                  'created': value['created']}
        if value['kind'] == 'ability':
            rows.append(dict(common, metric='accuracy', value=value['summary']['accuracy'],
                             format_errors=value['summary']['format_errors'],
                             partitions=value['summary'].get('partitions')))
            if 'no_answers' in value['summary']:
                rows[-1].update(no_answers=value['summary']['no_answers'],
                                wrong_answers=value['summary']['wrong_answers'])
        else:
            from .bench_speed import numeric, summary
            for prompt in value['prompts']:
                # Recompute medians from measured evidence, rather than trusting summaries.
                rates = [] if prompt['skipped'] else [numeric(run.get('generation_tokens_per_second'))
                                                      for run in prompt['runs']]
                rate = summary(rates)['median'] if len(rates) == 3 and all(r is not None for r in rates) else None
                rows.append(dict(common, metric=prompt['size'] + '_generation_tokens_per_second',
                                 value=rate, format_errors=None))
    rows.sort(key=lambda row: (row['metric'], row['value'] is None,
                              -(row['value'] or 0), row['id']))
    prompt_hashes = [value.get('prompt_fingerprint', {}).get('workspace_agents_sha256')
                     if isinstance(value.get('prompt_fingerprint'), dict) else None for value in values]
    limitations = ('Hardware and runtime versions can differ; inspect original runs. '
                   'Missing measurements are unranked. Tool formatting is not tool execution.')
    if descriptive_provider_configuration:
        limitations += (' Provider-specific recipe fields differ across models; this is a descriptive model '
                        'comparison, not a fully matched generation-settings result.')
    return {'kind': first['kind'], 'suite_version': first['suite_version'], 'settings': first_settings,
            'comparison_mode': ('descriptive-model' if descriptive_provider_configuration else 'matched-settings'),
            'workspace_agents_changed': len(set(prompt_hashes)) > 1,
            'configuration_changes': configuration_changes,
            'rows': rows, **matched_details(values), 'limitations': limitations}


def comparison_rejection(values, error):
    """Return bounded, actionable feedback for a refused saved-run comparison."""
    reason = str(error)
    if reason == 'Comparison requires the same benchmark kind, suite version and non-model settings':
        code = 'suite_or_settings_mismatch'
        guidance = ('These runs differ in benchmark suite/version or non-model settings. Choose two runs with '
                    'the same suite version, execution method, settings, recipe, and complete item coverage. '
                    'Cross-suite scores cannot establish a before/after gain.')
    elif reason == 'Comparison requires matching recipes':
        code = 'recipe_mismatch'
        guidance = 'These runs used different benchmark recipes. Choose runs with the same recipe before comparing.'
    elif reason == 'Ability coverage differs between runs':
        code = 'coverage_mismatch'
        guidance = 'These runs do not cover the same ability items. Choose complete runs with matching item coverage.'
    elif reason == 'Runs do not cover the same items':
        code = 'coverage_mismatch'
        guidance = 'These runs do not cover the same ability items. Choose complete runs with matching item coverage.'
    elif reason == 'Comparison changes more than one model, instruction or configuration setting':
        code = 'multiple_changes'
        guidance = 'The runs change more than one permitted variable. Compare a pair that isolates one change.'
    elif reason == 'Cannot rank a run with failed cleanup/restoration':
        code = 'restoration_failed'
        guidance = 'At least one run did not restore its setup cleanly and cannot support a comparison.'
    elif reason == 'Cannot rank partial or cancelled ability runs':
        code = 'incomplete_run'
        guidance = 'Only completed runs with full coverage can support a comparison.'
    elif reason == 'Choose distinct runs':
        code = 'duplicate_run'
        guidance = 'Choose two different saved run IDs; repeating the same ID is not a retest.'
    elif reason == 'Choose at least two runs for comparison':
        code = 'insufficient_runs'
        guidance = 'Choose at least two distinct saved run IDs from the same compatible suite.'
    else:
        code = 'saved_run_unavailable'
        guidance = 'One or both saved runs could not be loaded or validated. Select full IDs from the saved results list.'

    summaries = []
    for value in values if isinstance(values, (list, tuple)) else ():
        if not isinstance(value, dict):
            continue
        settings = value.get('settings') if isinstance(value.get('settings'), dict) else {}
        coverage = value.get('coverage') if isinstance(value.get('coverage'), dict) else {}
        prompt_fingerprint = value.get('prompt_fingerprint') if isinstance(value.get('prompt_fingerprint'), dict) else {}
        recipe = comparison_recipe(value)
        summaries.append({key: item for key, item in {
            'id': value.get('id'), 'suite_version': value.get('suite_version'),
            'kind': value.get('kind'), 'model': value.get('model'), 'state': value.get('state'),
            'execution_path': settings.get('execution_path'),
            'complete_coverage': coverage.get('complete') if value.get('kind') == 'ability' else None,
            'recipe_fingerprint': _fingerprint(recipe),
            'settings_fingerprint': _fingerprint(_comparison_settings(value)),
            'coverage_fingerprint': _fingerprint(_coverage_key(value)),
            'model_settings_fingerprint': _fingerprint(settings.get('model')),
            'configured_generation_fingerprint': _fingerprint(settings.get('configured_generation')),
            'workspace_instructions_fingerprint': prompt_fingerprint.get('workspace_agents_sha256'),
            'workspace_context_fingerprint': prompt_fingerprint.get('workspace_context_sha256'),
            'restoration_succeeded': (value.get('restoration', {}).get('succeeded')
                                      if isinstance(value.get('restoration'), dict) else None),
        }.items() if item is not None})
    pair_checks = None
    if len(values) == 2 and all(isinstance(value, dict) for value in values):
        before, after = values
        before_settings, after_settings = _comparison_settings(before), _comparison_settings(after)
        before_raw_settings = before.get('settings') if isinstance(before.get('settings'), dict) else {}
        after_raw_settings = after.get('settings') if isinstance(after.get('settings'), dict) else {}
        before_coverage, after_coverage = _coverage_key(before), _coverage_key(after)
        before_prompt = before.get('prompt_fingerprint') if isinstance(before.get('prompt_fingerprint'), dict) else {}
        after_prompt = after.get('prompt_fingerprint') if isinstance(after.get('prompt_fingerprint'), dict) else {}
        instructions_changed = (before_prompt.get('workspace_agents_sha256') !=
                                after_prompt.get('workspace_agents_sha256'))
        context_changed = (before_prompt.get('workspace_context_sha256') !=
                           after_prompt.get('workspace_context_sha256'))
        model_changed = before.get('model') != after.get('model')
        config_changes = []
        embedded_path = 'openclaw embedded; ephemeral state; tools denied; v2'
        same_embedded_path = (before_raw_settings.get('execution_path') == embedded_path and
                              after_raw_settings.get('execution_path') == embedded_path)
        if same_embedded_path:
            config_changes = configuration_differences(
                before_raw_settings.get('configured_generation', {}),
                after_raw_settings.get('configured_generation', {}))
            if not model_changed:
                config_changes += configuration_differences(
                    before_raw_settings.get('model', {}), after_raw_settings.get('model', {}), 'model')
        change_dimensions = (len(config_changes) + int(instructions_changed) +
                             int(context_changed) + int(model_changed))
        pair_checks = {
            'distinct_runs': before.get('id') != after.get('id'),
            'same_kind': before.get('kind') == after.get('kind'),
            'same_suite_version': before.get('suite_version') == after.get('suite_version'),
            'same_execution_path': (before_raw_settings.get('execution_path') ==
                                    after_raw_settings.get('execution_path')),
            'same_non_model_settings': before_settings == after_settings,
            'same_recipe': comparison_recipe(before) == comparison_recipe(after),
            'same_coverage': before_coverage == after_coverage,
            'both_complete': all(
                value.get('kind') != 'ability' or
                (isinstance(value.get('coverage'), dict) and value['coverage'].get('complete') is True)
                for value in values),
            'both_restored': all(
                isinstance(value.get('restoration'), dict) and
                value['restoration'].get('succeeded') is True for value in values),
            'workspace_instructions_match': not instructions_changed,
            'workspace_context_match': not context_changed,
            'model_matches': not model_changed,
            'one_variable_change_check': change_dimensions if same_embedded_path else None,
            'one_variable_or_less': change_dimensions <= 1 if same_embedded_path else None,
        }
    return {'status': 'rejected', 'error_code': code,
            'message': guidance + ' No valid before/after comparison was produced.',
            'runs': summaries, 'pair_checks': pair_checks}


ITEM_OUTPUT_LIMIT = 600


def median_of(prompt, field):
    """Recompute from raw runs; a median needs all three measured runs."""
    from .bench_speed import numeric, summary
    if prompt['skipped']:
        return {'median': None, 'reported_runs': 0}
    values = [numeric(run.get(field)) for run in prompt['runs']]
    reported = sum(v is not None for v in values)
    return {'median': summary(values)['median'] if reported == 3 else None, 'reported_runs': reported}


def matched_details(values):
    """Per-run measurements and per-item answers for runs already proven comparable.

    Speed, input processing, first-token wait and accuracy stay separate fields.
    Nothing here ranks or combines them.
    """
    ordered = sorted(values, key=lambda v: (v['created'], v['id']))
    runs = []
    for value in ordered:
        entry = {'id': value['id'], 'model': value['model'], 'created': value['created'],
                 'manifest_digest': value.get('manifest_digest'),
                 'prompt_fingerprint': value.get('prompt_fingerprint'), 'kind': value['kind'],
                 'suite': value.get('suite'), 'suite_version': value['suite_version'],
                 'calibration_status': value.get('calibration_status')}
        if value['kind'] == 'ability':
            summary = value['summary']
            entry.update(accuracy=summary['accuracy'], correct=summary['correct'], total=summary['total'],
                         format_errors=summary['format_errors'], categories=summary['categories'],
                         partitions=summary.get('partitions'),
                         qualification=value.get('qualification'), document_context=value.get('document_context'),
                         context=value['settings'].get('context'))
            if 'no_answers' in summary:
                entry.update(no_answers=summary['no_answers'], wrong_answers=summary['wrong_answers'],
                             measurement_boundary=value.get('measurement_boundary'))
            diagnostics = diagnostic_checks(value.get('items', []))
            if diagnostics:
                entry['diagnostic_checks'] = diagnostics
            if value.get('suite') == 'openclaw-owner-recovery-decision':
                fields = owner_recovery_field_checks(value.get('items', []))
                if fields:
                    entry['field_checks'] = fields
                misses = owner_recovery_case_misses(value.get('items', []))
                if misses:
                    entry['case_misses'] = misses
                measurement = owner_recovery_task_measurement(value.get('task_measurement'))
                if measurement:
                    entry['task_measurement'] = measurement
        else:
            entry['prompts'] = []
            for p in value['prompts']:
                row = {'size': p['size'], 'skipped': p['skipped'],
                       'backend_modes': sorted({r['backend']['mode'] for r in p['runs']
                                                if isinstance(r.get('backend'), dict) and r['backend'].get('mode')})}
                for field in ('generation_tokens_per_second', 'prompt_tokens_per_second', 'time_to_first_token_seconds'):
                    measured = median_of(p, field)
                    row[field] = measured['median']
                    row[field + '_reported_runs'] = measured['reported_runs']
                entry['prompts'].append(row)
        runs.append(entry)
    result = {'runs': runs}
    if ordered[0]['kind'] == 'ability':
        passages = {}
        for value in ordered:
            found = (value.get('document_suite') or {}).get('passages')
            if isinstance(found, dict):
                passages.update({k: v for k, v in found.items() if isinstance(k, str) and isinstance(v, str)})
        if passages:
            result['passages'] = passages
            result['summaries'] = [
                {'item_id': u['item_id'], 'passage_id': u.get('passage_id'), 'question': u.get('question'),
                 'runs': {v['id']: next((x['output'][:ITEM_OUTPUT_LIMIT] for x in v.get('unscored', [])
                                         if x.get('item_id') == u['item_id'] and isinstance(x.get('output'), str)), None)
                          for v in ordered}}
                for u in ordered[0].get('unscored', []) if isinstance(u.get('item_id'), str)]
        items = []
        for item in ordered[0]['items']:
            row = {'item_id': item['item_id'], 'category': item['category'], 'passage_id': item.get('passage_id'),
                   'question': item.get('question'), 'partition': item.get('partition'), 'runs': {}}
            for value in ordered:
                scored = next((x for x in value['items'] if x['item_id'] == item['item_id']), None)
                if scored is None:
                    raise ValueError('Runs do not cover the same items')
                output = scored.get('output')
                row['runs'][value['id']] = {'outcome': scored['outcome'], 'score': scored['score'],
                                            'output': output[:ITEM_OUTPUT_LIMIT] if isinstance(output, str) else None}
            items.append(row)
        result['items'] = items
    return result


def stable_gpu_identity(g):
    if not isinstance(g, dict):
        return None
    # Compare stable device identity, bus, and total VRAM capacity.
    # Transient runtime fields (vram_used_bytes, temperature, power, clock) are excluded.
    return (
        g.get('vendor'),
        g.get('name'),
        g.get('bus'),
        g.get('vram_total_bytes'),
        g.get('driver'),
    )


def same_hardware(a, b):
    def key(run):
        h = run.get('hardware')
        if not isinstance(h, dict) or not h:
            return None
        cpu = h.get('cpu')
        if not isinstance(cpu, dict) or not cpu.get('model'):
            return None
        cpu_key = (cpu.get('model'), cpu.get('cores'), cpu.get('threads'))
        gpus = h.get('gpus')
        if not isinstance(gpus, list):
            return None
        gpu_key = tuple(stable_gpu_identity(g) for g in gpus)
        if any(g is None for g in gpu_key):
            return None
        ram = h.get('ram')
        if not isinstance(ram, dict) or not isinstance(ram.get('total_bytes'), int) or ram['total_bytes'] <= 0:
            return None
        return (cpu_key, gpu_key, ram['total_bytes'])
    ka, kb = key(a), key(b)
    return ka is not None and ka == kb


def digest_of(value):
    if not isinstance(value, str):
        return None
    value = value[7:] if value.startswith('sha256:') else value
    return value if len(value) == 64 and all(c in '0123456789abcdef' for c in value) else None


def same_model(a, b):
    da, db = digest_of(a.get('manifest_digest')), digest_of(b.get('manifest_digest'))
    return a.get('model') == b.get('model') and da is not None and da == db


def compare_experiment(baseline, candidate, *, allowed_intervention=None):
    """Controlled one-variable experiment comparator.

    Validates that baseline and candidate differ in EXACTLY ONE declared
    intervention variable ('recipe' or 'model'), while matching all other
    fields: kind, suite, suite_version, settings, hardware, complete coverage,
    matching runtime versions, and successful restoration.
    """
    validate(baseline)
    validate(candidate)
    if baseline['id'] == candidate['id']:
        raise ValueError('Choose distinct runs for experiment comparison')

    # Successful cleanup/restoration is mandatory
    if not baseline.get('restoration', {}).get('succeeded') or not candidate.get('restoration', {}).get('succeeded'):
        raise ValueError('Experiment comparison requires successful cleanup/restoration for both runs')

    # Both runs must be completed (no partial/cancelled runs)
    if baseline.get('state', 'completed') != 'completed' or candidate.get('state', 'completed') != 'completed':
        raise ValueError('Cannot compare partial or cancelled runs')

    # Kind and suite version must match
    if (baseline['kind'], baseline['suite_version']) != (candidate['kind'], candidate['suite_version']):
        raise ValueError('Experiment comparison requires matching benchmark kind and suite version')

    slice_b = baseline.get('slice_name', baseline.get('slice', 'full'))
    slice_c = candidate.get('slice_name', candidate.get('slice', 'full'))
    if slice_b != slice_c:
        raise ValueError('Experiment comparison requires matching lap slices')
    if slice_b != 'full':
        version_b, version_c = baseline.get('slice_version'), candidate.get('slice_version')
        if not isinstance(version_b, str) or not version_b or version_b != version_c:
            raise ValueError('Experiment comparison requires matching lap slice versions')

    # Coverage must be complete and identical
    if baseline['kind'] == 'ability':
        if not baseline.get('coverage', {}).get('complete') or not candidate.get('coverage', {}).get('complete'):
            raise ValueError('Experiment comparison requires complete coverage for both runs')
        if ([(i['item_id'], i['category']) for i in baseline['items']] !=
                [(i['item_id'], i['category']) for i in candidate['items']]):
            raise ValueError('Runs must cover the exact same test items in identical order')
        if baseline.get('omitted_categories') != candidate.get('omitted_categories'):
            raise ValueError('Runs must have identical category coverage')
    else:
        if ([(p['size'], p.get('context_tokens'), p['skipped']) for p in baseline['prompts']] !=
                [(p['size'], p.get('context_tokens'), p['skipped']) for p in candidate['prompts']]):
            raise ValueError('Speed prompt coverage differs between runs')

    # Hardware must match and have complete evidence
    if not same_hardware(baseline, candidate):
        raise ValueError('Experiment comparison requires complete, matching hardware evidence (CPU, GPU, RAM)')

    # Recorded runtime versions must match and have complete evidence
    ov_b = baseline.get('ollama_version')
    ov_c = candidate.get('ollama_version')
    av_b = baseline.get('argos_version')
    av_c = candidate.get('argos_version')
    if not isinstance(ov_b, str) or not ov_b or not isinstance(ov_c, str) or not ov_c:
        raise ValueError('Experiment comparison requires recorded Ollama version evidence')
    if ov_b != ov_c:
        raise ValueError(f"Experiment comparison requires identical Ollama version (found {ov_b} vs {ov_c})")
    if not isinstance(av_b, str) or not av_b or not isinstance(av_c, str) or not av_c:
        raise ValueError('Experiment comparison requires recorded Argos version evidence')
    if av_b != av_c:
        raise ValueError(f"Experiment comparison requires identical Argos version (found {av_b} vs {av_c})")

    # Verified identities: incomplete identities are rejected
    da = digest_of(baseline.get('manifest_digest'))
    db = digest_of(candidate.get('manifest_digest'))
    if da is None or db is None:
        raise ValueError('Experiment comparison requires verified manifest digests for both runs')

    # Resolve recipes
    from . import recipe as recipe_mod
    ctx_b = baseline.get('settings', {}).get('context', 2048)
    ctx_c = candidate.get('settings', {}).get('context', 2048)
    b_rec = recipe_mod.resolve(comparison_recipe(baseline), context=ctx_b)
    c_rec = recipe_mod.resolve(comparison_recipe(candidate), context=ctx_c)

    # Recipe experiments may change exactly one declared recipe field (including
    # thinking mode); presets are names, not the unit of intervention.
    # A preset and its bound instruction text/hash are one intervention.
    recipe_changes = [key for key in ('preset', 'context', 'output_cap', 'temperature',
                                      'seed', 'thinking', 'request_format')
                      if b_rec[key] != c_rec[key]]
    if len(recipe_changes) > 1:
        raise ValueError('Experiment comparison allows at most one recipe variable; multiple recipe settings differed')

    # Check non-recipe settings: must match
    recipe_settings = {'recipe'} if comparison_recipe(baseline) is not None and comparison_recipe(candidate) is not None else set()
    if recipe_settings:
        recipe_settings.update(('context', 'generation_limit', 'seed', 'temperature', 'think'))
    b_settings_no_rec = {k: v for k, v in baseline.get('settings', {}).items() if k not in recipe_settings}
    c_settings_no_rec = {k: v for k, v in candidate.get('settings', {}).items() if k not in recipe_settings}
    if b_settings_no_rec != c_settings_no_rec:
        raise ValueError('Experiment comparison requires identical non-recipe settings')

    # Model difference
    model_differs = (baseline['model'] != candidate['model'] or da != db)

    # Validate that EXACTLY ONE intervention occurred
    recipe_differs = bool(recipe_changes)
    if recipe_differs and model_differs:
        raise ValueError('Controlled experiment allows exactly one declared intervention; both model and recipe differed')
    if not recipe_differs and not model_differs:
        raise ValueError('Baseline and candidate configurations are identical; repeated practice is not an independent experiment')

    detected = 'model' if model_differs else 'recipe'
    if allowed_intervention is not None and allowed_intervention != detected:
        raise ValueError(f"Declared intervention '{allowed_intervention}' does not match detected change '{detected}'")

    # Build delta
    if baseline['kind'] == 'ability':
        b_sum = baseline['summary']
        c_sum = candidate['summary']
        acc_delta = round(c_sum['accuracy'] - b_sum['accuracy'], 4)
        corr_delta = c_sum['correct'] - b_sum['correct']
        fmt_delta = c_sum['format_errors'] - b_sum['format_errors']

        cat_deltas = {}
        for cat_name, b_cat in b_sum.get('categories', {}).items():
            c_cat = c_sum.get('categories', {}).get(cat_name, {})
            cat_deltas[cat_name] = {
                'baseline_correct': b_cat.get('correct', 0),
                'candidate_correct': c_cat.get('correct', 0),
                'total': b_cat.get('total', 0),
                'delta_correct': c_cat.get('correct', 0) - b_cat.get('correct', 0),
                'delta_format_errors': c_cat.get('format_errors', 0) - b_cat.get('format_errors', 0),
            }

        partition_deltas = {}
        for partition, b_part in b_sum.get('partitions', {}).items():
            c_part = c_sum.get('partitions', {}).get(partition, {})
            partition_deltas[partition] = {
                'baseline_correct': b_part.get('correct', 0),
                'candidate_correct': c_part.get('correct', 0),
                'total': b_part.get('total', 0),
                'delta_correct': c_part.get('correct', 0) - b_part.get('correct', 0),
                'delta_format_errors': c_part.get('format_errors', 0) - b_part.get('format_errors', 0),
            }

        label = (f"{recipe_changes[0]}={c_rec[recipe_changes[0]]}" if detected == 'recipe'
                 else candidate['model'])
        if corr_delta > 0:
            verdict = 'observed_gain'
            summary_text = f"Observed gain (+{corr_delta} tasks) under {label}. Single-suite observed gain; repeated practice or single-exercise delta is not confirmed general improvement."
        elif corr_delta < 0:
            verdict = 'regression'
            summary_text = f"Observed regression ({corr_delta} tasks) under {label}."
        else:
            if fmt_delta < 0:
                verdict = 'observed_gain'
                summary_text = f"Identical accuracy with fewer format errors ({fmt_delta}) under {label}."
            elif fmt_delta > 0:
                verdict = 'regression'
                summary_text = f"Identical accuracy with additional format errors (+{fmt_delta}) under {label}."
            else:
                verdict = 'no_change'
                summary_text = f"No change in task outcomes ({c_sum['correct']}/{c_sum['total']} tasks)."
            if detected == 'recipe':
                summary_text += f" Intervention: {label}."

        # Per item side-by-side
        items_map = {it['item_id']: it for it in candidate['items']}
        item_rows = []
        for b_it in baseline['items']:
            item_id = b_it['item_id']
            c_it = items_map.get(item_id, {})
            item_rows.append({
                'item_id': item_id,
                'category': b_it['category'],
                'partition': b_it.get('partition'),
                'passage_id': b_it.get('passage_id'),
                'question': b_it.get('question'),
                'baseline_outcome': b_it['outcome'],
                'candidate_outcome': c_it.get('outcome'),
                'baseline_output': b_it.get('output', '')[:ITEM_OUTPUT_LIMIT] if isinstance(b_it.get('output'), str) else None,
                'candidate_output': c_it.get('output', '')[:ITEM_OUTPUT_LIMIT] if isinstance(c_it.get('output'), str) else None,
                'changed': (b_it['outcome'] != c_it.get('outcome') or b_it.get('output') != c_it.get('output')),
            })

        delta = {
            'accuracy_delta': acc_delta,
            'correct_delta': corr_delta,
            'format_error_delta': fmt_delta,
            'category_deltas': cat_deltas,
            'partition_deltas': partition_deltas,
            'verdict': verdict,
            'summary': summary_text,
        }
    else:
        from .bench_speed import numeric, summary
        prompts_delta = []
        for b_p in baseline['prompts']:
            size = b_p['size']
            c_p = next((p for p in candidate['prompts'] if p['size'] == size), None)
            if c_p:
                b_gen = summary([numeric(r.get('generation_tokens_per_second')) for r in b_p['runs']])['median'] if not b_p['skipped'] and len(b_p['runs']) == 3 else None
                c_gen = summary([numeric(r.get('generation_tokens_per_second')) for r in c_p['runs']])['median'] if not c_p['skipped'] and len(c_p['runs']) == 3 else None
                b_ttft = summary([numeric(r.get('time_to_first_token_seconds')) for r in b_p['runs']])['median'] if not b_p['skipped'] and len(b_p['runs']) == 3 else None
                c_ttft = summary([numeric(r.get('time_to_first_token_seconds')) for r in c_p['runs']])['median'] if not c_p['skipped'] and len(c_p['runs']) == 3 else None
                prompts_delta.append({
                    'size': size,
                    'baseline_generation_tok_s': b_gen,
                    'candidate_generation_tok_s': c_gen,
                    'delta_generation_tok_s': round(c_gen - b_gen, 2) if b_gen is not None and c_gen is not None else None,
                    'baseline_ttft_s': b_ttft,
                    'candidate_ttft_s': c_ttft,
                    'delta_ttft_s': round(c_ttft - b_ttft, 3) if b_ttft is not None and c_ttft is not None else None,
                })
        item_rows = []
        delta = {
            'prompts': prompts_delta,
            'verdict': 'speed_evaluated',
            'summary': 'Speed evaluated across paired 3-run prompt measurements; inspect median token rates and latency deltas directly.',
        }

    return {
        'schema': 'argos-experiment/1',
        'intervention': detected,
        'kind': baseline['kind'],
        'suite_version': baseline['suite_version'],
        'baseline': {
            'id': baseline['id'],
            'model': baseline['model'],
            'manifest_digest': baseline.get('manifest_digest'),
            'recipe': b_rec,
            'created': baseline['created'],
            'accuracy': baseline.get('summary', {}).get('accuracy'),
            'correct': baseline.get('summary', {}).get('correct'),
            'total': baseline.get('summary', {}).get('total'),
            'format_errors': baseline.get('summary', {}).get('format_errors'),
        },
        'candidate': {
            'id': candidate['id'],
            'model': candidate['model'],
            'manifest_digest': candidate.get('manifest_digest'),
            'recipe': c_rec,
            'created': candidate['created'],
            'accuracy': candidate.get('summary', {}).get('accuracy'),
            'correct': candidate.get('summary', {}).get('correct'),
            'total': candidate.get('summary', {}).get('total'),
            'format_errors': candidate.get('summary', {}).get('format_errors'),
        },
        'delta': delta,
        'items': item_rows,
        'limitations': 'Controlled one-variable experiment comparison. Observed differences reflect this specific suite under identical hardware and settings. Observed +1 is not confirmed general improvement without independent validation.',
    }


def export_csv(comparison):
    output = io.StringIO(newline='')
    fields = ['id', 'model', 'manifest_digest', 'created', 'metric', 'value', 'format_errors', 'partitions']
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    for row in comparison['rows']:
        # Protect spreadsheet consumers from formula-bearing untrusted model labels.
        safe = {key: ("'" + value if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')) else value)
                for key, value in row.items()}
        if isinstance(safe.get('partitions'), dict):
            safe['partitions'] = json.dumps(safe['partitions'], sort_keys=True, separators=(',', ':'))
        elif safe.get('partitions') is None:
            safe['partitions'] = ''
        writer.writerow(safe)
    return output.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description='List, inspect, delete or compare saved benchmark runs.')
    parser.add_argument('--results-dir', type=Path, default=DEFAULT)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--compare', nargs='+', metavar='ID')
    action.add_argument('--load', metavar='ID')
    action.add_argument('--delete', metavar='ID')
    output = parser.add_mutually_exclusive_group()
    output.add_argument('--json', action='store_true')
    output.add_argument('--csv', action='store_true', help='Comparison CSV on stdout; redirect to a file.')
    args = parser.parse_args(argv)
    if args.csv and not args.compare:
        parser.error('--csv requires --compare')
    store = Store(args.results_dir)
    if args.compare:
        values = []
        try:
            for run_id in args.compare:
                values.append(store.load(run_id))
            result = compare(values)
        except ValueError as error:
            if not args.json:
                raise
            result = comparison_rejection(values, error)
    elif args.load:
        result = store.load(args.load)
    elif args.delete:
        store.delete(args.delete)
        result = {'deleted': args.delete}
    else:
        result = store.list()
    if args.csv:
        print(export_csv(result), end='')
    elif args.json or args.load:
        print(json.dumps(result, indent=2))
    elif args.compare:
        print('Model                       Metric                                  Value')
        for row in result['rows']:
            print(f"{row['model'][:27]:27} {row['metric']:39} {row['value'] if row['value'] is not None else 'unknown'}")
        print(result['limitations'])
    elif args.delete:
        print('Deleted result ' + args.delete)
    else:
        for run in result['runs']:
            print(f"{run['id']}  {run['kind']:7} {run['suite_version']}  {run['model']}")
        if result['rejected']:
            print(f"{len(result['rejected'])} invalid result files excluded; use --json for names.")
        if not result['runs']:
            print('No saved benchmark runs.')
    return 0

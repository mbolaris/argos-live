"""Score the configured OpenClaw assistant with Argos' fixed ability suite."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import signal
import threading
import time

from . import ability, budgeted, code_sandbox, coding, doc_trial, document_information, hw, ollama, owner_recovery_eval
from .assistant_trial import OpenClawRunner, TrialTurnError, agents_path
from .bench_ability import summaries
from .results import Store
from .evaluation_context import (EXECUTION_PATH, configuration_receipt, owner_configuration_sha256,
                                 workspace_context_receipt)
from .workload import Busy, held, reserve


PROTECTED_LIMIT = 1024 ** 2
MIN_TURN_SECONDS, MAX_TURN_SECONDS = 180, 600
SLOW_TOKENS_PER_SECOND = 60
SUITES = ('quick', 'standard', 'challenge', 'tool-schema', 'tool-plan', 'tool-sequence',
          'challenge-hard', 'challenge-deep', 'mission-ops', budgeted.SUITE, 'documents-short', 'documents-long',
          'documents-long-clear', *ability.WORKED_FAMILIES,
          owner_recovery_eval.SUITE, coding.SUITE)
# The clear form asks the same ten passages for the stated exception by name. It is a
# separate suite so its scores are never read as a change on documents-long.
LONG_DOCUMENT_SUITES = frozenset({'documents-long', 'documents-long-clear'})
DOCUMENT_SUITES = LONG_DOCUMENT_SUITES | {'documents-short'}
# These suites name a category on each item instead of using the scorer kind.
CATEGORIZED_SUITES = DOCUMENT_SUITES | set(ability.WORKED_FAMILIES) | {owner_recovery_eval.SUITE, coding.SUITE}
MODEL_DIGEST = re.compile(r'sha256:[0-9a-f]{64}')


def _prompt_fields(task):
    """Keep held-out prompt text out of live progress events."""
    if task.get('scorer', {}).get('partition') == 'heldout':
        return {'question_redacted': True}
    return {'question': task['prompt'], 'question_redacted': False}


def suite_choices():
    """Built-in suites plus the pack suites whose manifests ship in this build."""
    from .shakedown import packs
    return SUITES + tuple(packs.suite_name(manifest['pack']) for manifest in packs.available())


def model_manifest_digest(identity):
    """Read the exact active Ollama tag digest; absent/unreachable identity stays unknown."""
    if not isinstance(identity, str) or not identity.startswith('ollama/'):
        return None
    tag = identity.removeprefix('ollama/')
    try:
        models = ollama.Client(timeout=2).list().get('models', [])
    except (OSError, ValueError, TypeError, ollama.OllamaError):
        return None
    if not isinstance(models, list):
        return None
    row = next((entry for entry in models if isinstance(entry, dict)
                and tag in (entry.get('name'), entry.get('model'))), None)
    digest = row.get('digest') if isinstance(row, dict) else None
    # Ollama's /api/tags JSON uses a bare hexadecimal digest, while Argos
    # stores canonical OCI digests with the algorithm prefix.
    if isinstance(digest, str) and re.fullmatch(r'[0-9a-f]{64}', digest):
        digest = 'sha256:' + digest
    return digest if isinstance(digest, str) and MODEL_DIGEST.fullmatch(digest) else None


def named_model_digest(configuration, model_tag):
    """Return the explicitly named model's digest, or refuse a model that cannot be identified."""
    if model_tag is None:
        return None
    primary = configuration['model']['primary']
    if primary.startswith('ollama/'):
        digest = model_manifest_digest(primary)
        if digest is None:
            raise ValueError('Selected exact model is not installed with a verified digest, or the '
                             "assistant's model server is not running; no model pull was attempted")
        return digest
    if not primary.startswith('llamacpp/'):
        raise ValueError('Selected model provider has no supported local identity receipt')
    return None


def suite_content(suite, home=None):
    """Load an unchanged built-in task suite and return only machine-scored items."""
    from .shakedown import packs
    if packs.is_pack_suite(suite):
        # Benchmark questions are never in the repository: the form is built in
        # memory from the owner's downloaded files, verified by hash first.
        pack = packs.pack_of(suite)
        data = packs.load_form(pack, Path.home() if home is None else home)
        return data, data['items'], packs.manifest_path(pack), data['omitted_categories']
    if suite in DOCUMENT_SUITES:
        document_name = suite.removeprefix('documents-')
        data = doc_trial.load(document_name)
        path = doc_trial.DATA / (document_name + '.json')
        items = [item for item in data['items'] if item.get('scored') is True]
        omitted = list(data['omitted_categories'])
        return data, items, path, omitted
    if suite == owner_recovery_eval.SUITE:
        data = owner_recovery_eval.load()
        path = owner_recovery_eval.DATA
        return data, data['items'], path, data['omitted_categories']
    if suite == coding.SUITE:
        data = coding.load()
        return data, data['items'], coding.DATA, data['omitted_categories']
    data = ability.load(suite)
    return data, data['items'], ability.DATA / (suite + '.json'), data['omitted_categories']


def require_sandbox(suite):
    """Refuse the coding suite before any model work when its answers cannot be run safely."""
    if suite == coding.SUITE and not code_sandbox.available():
        raise code_sandbox.Unavailable(
            'The coding suite needs the code sandbox (bubblewrap), which is not working on this computer')


def score_item(suite, task, text):
    if suite in DOCUMENT_SUITES:
        return doc_trial.score(task, text)
    if suite == owner_recovery_eval.SUITE:
        return owner_recovery_eval.score(task, text)
    if suite == coding.SUITE:
        try:
            return coding.score(task, text)
        except (code_sandbox.Unavailable, OSError):
            # Losing the sandbox says nothing about the answer, so stop unscored.
            raise TrialTurnError('code-sandbox-unavailable') from None
    return ability.score(task, text)


@contextmanager
def graceful_termination():
    """CLI signals request cancellation; the runner must drain before saving."""
    cancelled = threading.Event()
    previous = {}
    if threading.current_thread() is threading.main_thread():
        def request_cancel(_signum, _frame):
            cancelled.set()
        for name in ('SIGINT', 'SIGTERM', 'SIGHUP'):
            number = getattr(signal, name, None)
            if number is not None:
                previous[number] = signal.signal(number, request_cancel)
    try:
        yield cancelled
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def protected_files(workspace):
    """Bytes of the assistant's own workspace files that benchmark tasks must not change."""
    saved = {}
    if workspace is None or not workspace.is_dir():
        return saved
    candidates = [path for path in workspace.iterdir() if path.is_file()]
    for folder in ('tools', 'skills'):
        if (workspace / folder).is_dir():
            candidates += [path for path in (workspace / folder).rglob('*') if path.is_file()]
    for path in candidates:
        if not path.is_symlink() and path.stat().st_size <= PROTECTED_LIMIT:
            saved[path.relative_to(workspace).as_posix()] = path.read_bytes()
    return saved


def changed_inputs(workspace, saved):
    """Detect changed inputs without overwriting controller work."""
    changed = []
    for name, original in saved.items():
        path = workspace / name
        try:
            if path.is_file() and not path.is_symlink() and path.read_bytes() == original:
                continue
            changed.append(name)
        except OSError:
            changed.append(name)
    return changed


def suite_configuration(home, suite, version, *, model_tag=None, recipe=None):
    """The settings this suite runs with, refused here when it cannot use them.

    The fixed-budget suite sets its own answer limit in the private copy. The
    receipt keeps the fingerprint of the owner's settings, which is what
    campaigns and the change journal compare.
    """
    configured = configuration_receipt(home, model_tag=model_tag, recipe=recipe)
    if suite != budgeted.SUITE:
        return configured
    fixed = (configured if recipe is not None else
             configuration_receipt(home, model_tag=model_tag, output_tokens=budgeted.OUTPUT_TOKENS))
    budgeted.require_configuration(fixed, budgeted.contract_for_version(version))
    return dict(fixed, sha256=configured['sha256'])


def run(*, suite='quick', home=None, runner=None, progress=None, clock=time.monotonic, cancel=None,
        delegation=None, results_dir=None, model_tag=None, recipe=None):
    """Evaluate and publish the outcome before returning/releasing admission."""
    home = Path.home() if home is None else Path(home)
    if suite == budgeted.SUITE:
        # A refusal inside the reservation would leave a quarantine.
        suite_configuration(home, suite, ability.load(suite)['version'], model_tag=model_tag, recipe=recipe)
    with reserve(home, 'evaluation', delegation=delegation) as slot:
        result = _run(suite=suite, home=home, runner=runner, progress=progress, clock=clock, cancel=cancel,
                      model_tag=model_tag, recipe=recipe)
        Store(results_dir if results_dir is not None else home / '.local/share/argos-live/results').save(result)
        slot.record_result(result['id'])
        if result['state'] == 'completed':
            slot.complete(result['id'])
        return result


def _run(*, suite='quick', home=None, runner=None, progress=None, clock=time.monotonic, cancel=None,
        item_ids=None, slice_name=None, slice_version=None, lap_id=None, model_tag=None, recipe=None):
    """Run fixed text tasks with copied instructions and no execution capabilities."""
    if home is not None:
        from .evaluation_control import Cancellation
        cancel = Cancellation(home, cancel)
    require_sandbox(suite)
    data, tasks, suite_path, omitted_categories = suite_content(suite, home=home)
    suite_total = len(tasks)
    if item_ids is not None:
        if (not isinstance(item_ids, list) or not item_ids or
                any(not isinstance(item_id, str) for item_id in item_ids) or
                len(set(item_ids)) != len(item_ids) or
                not isinstance(slice_name, str) or slice_name not in ('quick', 'standard', 'full') or
                slice_version != 'argos-shakedown-slice/1'):
            raise ValueError('Invalid fixed evaluation slice')
        by_id = {task['id']: task for task in tasks}
        if any(item_id not in by_id for item_id in item_ids):
            raise ValueError('Evaluation slice contains an unknown item')
        ordered_ids = [task['id'] for task in tasks if task['id'] in set(item_ids)]
        if ordered_ids != item_ids:
            raise ValueError('Evaluation slice must preserve the form item order')
        tasks = [by_id[item_id] for item_id in item_ids]
    elif slice_name is not None or slice_version is not None:
        raise ValueError('Slice metadata requires a fixed item list')
    suite_digest = hashlib.sha256(suite_path.read_bytes()).hexdigest()
    instruction_digest = None
    instruction_path = None
    if home is not None:
        instruction_path = agents_path(Path(home))
        if instruction_path.exists():
            instruction_digest = hashlib.sha256(instruction_path.read_bytes()).hexdigest()
    workspace_before = (set(os.listdir(instruction_path.parent))
                        if instruction_path is not None and instruction_path.parent.is_dir() else None)
    workspace = instruction_path.parent if workspace_before is not None else None
    protected = protected_files(workspace)
    if recipe is not None:
        from . import recipe as recipe_mod
        recipe = recipe_mod.validate(recipe)
    configuration = suite_configuration(home, suite, data['version'], model_tag=model_tag, recipe=recipe)
    budget_contract = budgeted.contract_for_version(data['version']) if suite == budgeted.SUITE else None
    selected_model_digest = named_model_digest(configuration, model_tag)
    owner_configuration = owner_configuration_sha256(home, model_tag=model_tag)
    workspace_context = workspace_context_receipt(workspace)
    backend_receipt = None

    def check_backend():
        from .backend_release import live_receipt
        try:
            return live_receipt()
        except (OSError, ValueError, TypeError, ollama.OllamaError):
            raise TrialTurnError('inference-backend-unverified') from None

    def protect(item_id):
        if cancel is not None and cancel.is_set():
            raise TrialTurnError('cancelled')
        if isinstance(runner, OpenClawRunner) and check_backend() != backend_receipt:
            raise TrialTurnError('inference-backend-changed-during-run')
        # Evaluation cannot edit owner files. A concurrent controller edit is
        # newer owner work: invalidate the comparison, never roll it back.
        changed = changed_inputs(workspace, protected) if protected else []
        try:
            context_unchanged = workspace_context_receipt(workspace) == workspace_context
        except (OSError, ValueError, TypeError):
            context_unchanged = False
        if changed or not context_unchanged:
            if not changed:
                changed = ['copied-context-inputs']
            result['workspace_changed'] = {'item_id': item_id, 'files': changed}
            raise TrialTurnError('workspace-changed-during-run')
        try:
            same = (owner_configuration_sha256(home, model_tag=model_tag) == owner_configuration and
                    configuration_receipt(home, model_tag=model_tag, recipe=recipe)['sha256'] == configuration['sha256'])
        except (OSError, ValueError, KeyError, TypeError):
            same = False
        if not same:
            raise TrialTurnError('configuration-changed-during-run')
    runner = runner or OpenClawRunner(home=home)
    if isinstance(runner, OpenClawRunner):
        provider, _separator, model = configuration['model']['primary'].partition('/')
        runner.expected_provider = provider
        runner.expected_model = model
        runner.cancel_event = cancel
        runner.model_tag = model_tag
        runner.recipe = recipe
        runner.output_tokens = budgeted.OUTPUT_TOKENS if suite == budgeted.SUITE else None
        runner.turn_seconds = turn_seconds(configuration, runner.output_tokens)
    started = clock()
    result = {
        'schema': 'argos-bench/1', 'id': secrets.token_hex(16),
        'created': datetime.now(timezone.utc).isoformat(), 'kind': 'ability',
        'suite': 'openclaw-' + suite,
        'suite_version': 'argos-openclaw-ability/' + suite + '/' + data['version'],
        'model': 'identity pending first OpenClaw turn', 'manifest_digest': None,
        'settings': {'execution_path': EXECUTION_PATH,
                     'suite_sha256': suite_digest, 'model': configuration['model'],
                     'configured_generation': configuration['configured_generation']},
        'prompt_fingerprint': {'workspace_agents_sha256': instruction_digest,
                               'evaluation_config_sha256': configuration['sha256'],
                               'workspace_context_sha256': workspace_context},
        'hardware': hw.snapshot(), 'state': 'running', 'items': [],
        'omitted_categories': omitted_categories,
        'restoration': {'succeeded': True, 'mutated': False},
    }
    if isinstance(runner, OpenClawRunner):
        result['turn_seconds'] = runner.turn_seconds
    if recipe is not None:
        result['recipe'] = recipe
    if recipe is not None and configuration['model']['primary'].startswith('llamacpp/'):
        result['settings']['recipe_application'] = {
            'context_tokens': configuration['model']['metadata'].get('contextTokens'),
            'max_output_tokens': configuration['model']['metadata'].get('maxTokens'),
            'temperature': configuration['configured_generation']['provider_model_params'].get('temperature'),
            'seed': configuration['configured_generation']['provider_model_params'].get('seed'),
            'thinking': 'not set by recipe; configured model/default controls remain in effect'}
    if item_ids is not None:
        result.update(slice_name=slice_name, slice_version=slice_version,
                      suite_total=suite_total, lap_id=lap_id)
    if suite == budgeted.SUITE:
        result.update(measurement_boundary=budgeted.BOUNDARY, calibration_status='uncalibrated',
                      budget_contract=dict(budget_contract))
    if isinstance(data.get('benchmark_pack'), dict):
        # Marks the run as a public subset wherever it is shown.
        result['benchmark_pack'] = data['benchmark_pack']
    try:
        if isinstance(runner, OpenClawRunner):
            backend_receipt = check_backend()
            if backend_receipt is not None:
                result['settings']['inference_backend'] = backend_receipt
        for index, task in enumerate(tasks, 1):
            item_id = task['id']
            item_category = (task['category'] if suite in CATEGORIZED_SUITES
                             else task['scorer']['kind'])
            protect(item_id)
            item_started = clock()
            if progress:
                progress({'phase': 'asking', 'completed': index - 1, 'run_id': result['id'],
                          'total': len(tasks), 'item_id': item_id, 'category': item_category,
                          **_prompt_fields(task), 'suite': suite,
                          'suite_version': result['suite_version'], 'model': result['model']})
            if isinstance(runner, OpenClawRunner):
                runner.set_failure_context(suite=suite, suite_version=result['suite_version'],
                                           run_id=result['id'], item_id=item_id,
                                           category=item_category)
            try:
                answer = runner.turn(task['prompt'])
            except TrialTurnError as exc:
                if exc.code != 'empty-reply':
                    raise
                evidence = None
                if suite == budgeted.SUITE:
                    evidence = budgeted.exhaustion_evidence(exc.usage, configuration,
                                                            contract=budget_contract)
                    if evidence is None:
                        raise TrialTurnError('unverified-no-answer')
                # The assistant ran but produced no usable answer: score it as a
                # wrong answer and keep going instead of voiding the whole run.
                scored = score_item(suite, task, '')
                scored.update(category=task['scorer']['kind'], output='', output_truncated=False,
                              no_reply=True, latency_seconds=max(0, clock() - item_started),
                              measurement={'source': 'OpenClaw CLI elapsed time', 'elapsed_seconds': None},
                              session_id=None)
                if exc.usage is not None:
                    # Counters only. They show whether the answer limit cut the thinking short.
                    scored['generation_usage'] = {'last_output_tokens': exc.usage['output_tokens'],
                        'total_output_tokens': exc.usage['total_output_tokens'],
                        'assistant_turns': exc.usage['assistant_turns']}
                if evidence is not None:
                    scored.update(outcome='no_answer', budget_tokens=budgeted.OUTPUT_TOKENS,
                                  budget_evidence=evidence, session_id=evidence['session_id'])
                    identity = evidence['provider'] + '/' + evidence['model']
                    if identity != configuration['model']['primary']:
                        raise TrialTurnError('model-mismatch')
                    model_digest = model_manifest_digest(identity)
                    if selected_model_digest is not None and model_digest != selected_model_digest:
                        raise TrialTurnError('model-mismatch')
                    if result['model'] not in ('identity pending first OpenClaw turn', identity):
                        raise TrialTurnError('model-mismatch')
                    result['model'] = identity
                    result['manifest_digest'] = model_digest
                    result['settings']['assistant_model'] = identity
                if suite in CATEGORIZED_SUITES:
                    scored['category'] = item_category
                if suite not in DOCUMENT_SUITES and task['scorer'].get('partition') in ('practice', 'heldout'):
                    scored['partition'] = task['scorer']['partition']
                elif suite in LONG_DOCUMENT_SUITES:
                    scored['partition'] = task['scorer']['partition']
                protect(item_id)
                result['items'].append(scored)
                if progress:
                    progress({'phase': 'scored', 'completed': index, 'run_id': result['id'],
                              'total': len(tasks), 'item_id': item_id, 'category': item_category,
                              **_prompt_fields(task),
                              'suite': suite, 'suite_version': result['suite_version'],
                              'model': result['model'], 'receipt': scored})
                continue
            protect(task['id'])
            identity = '/'.join(str(answer.get(key) or 'unknown') for key in ('provider', 'model'))
            if ((suite == budgeted.SUITE or model_tag is not None) and
                    identity != configuration['model']['primary']):
                raise TrialTurnError('model-mismatch')
            if suite == budgeted.SUITE and (not budgeted.valid_generation_usage(answer.get('generation_usage')) or
                    answer['generation_usage']['last_output_tokens'] > budgeted.OUTPUT_TOKENS):
                raise TrialTurnError('unverified-budget')
            if result['model'] == 'identity pending first OpenClaw turn':
                result['model'] = identity
                if isinstance(runner, OpenClawRunner) or selected_model_digest is not None:
                    model_digest = model_manifest_digest(identity)
                    if selected_model_digest is not None and model_digest != selected_model_digest:
                        raise TrialTurnError('model-mismatch')
                    result['manifest_digest'] = model_digest
                result['settings']['assistant_model'] = identity
            elif result['model'] != identity:
                raise TrialTurnError('model-mismatch')
            scored = score_item(suite, task, answer['text'])
            scored.update(
                category=item_category if suite in CATEGORIZED_SUITES
                else task['scorer']['kind'],
                output=answer['text'][:8192],
                output_truncated=len(answer['text'].encode('utf-8')) > 8192,
                latency_seconds=max(0, clock() - item_started),
                measurement={'source': 'OpenClaw CLI elapsed time',
                             'elapsed_seconds': answer['elapsed_seconds']},
                session_id=answer['session_id'])
            if suite == budgeted.SUITE:
                scored['budget_tokens'] = budgeted.OUTPUT_TOKENS
            if suite == budgeted.SUITE or budgeted.valid_generation_usage(answer.get('generation_usage')):
                scored['generation_usage'] = answer.get('generation_usage')
            if (isinstance(data.get('benchmark_pack'), dict) and
                    task['scorer'].get('kind') == 'numeric' and scored['outcome'] == 'format_error'):
                scored['display_reason'] = 'No readable answer.'
            if suite not in DOCUMENT_SUITES and task['scorer'].get('partition') in ('practice', 'heldout'):
                scored['partition'] = task['scorer']['partition']
            elif suite in LONG_DOCUMENT_SUITES:
                scored['partition'] = task['scorer']['partition']
            result['items'].append(scored)
            if progress:
                progress({'phase': 'scored', 'completed': index, 'run_id': result['id'],
                          'total': len(tasks), 'item_id': item_id, 'category': item_category,
                          **_prompt_fields(task),
                          'suite': suite, 'suite_version': result['suite_version'],
                          'model': result['model'], 'receipt': scored})
        protect('final')
        result['state'] = 'completed'
    except KeyboardInterrupt:
        result['state'] = 'cancelled'
        result['failure_code'] = 'cancelled'
    except TrialTurnError as exc:
        result['state'] = 'cancelled' if exc.code == 'cancelled' else 'failed'
        result['failure_code'] = exc.code
    if hashlib.sha256(suite_path.read_bytes()).hexdigest() != suite_digest:
        result['state'] = 'failed'
        result['failure_code'] = 'benchmark-changed-during-run'
    if workspace_before is not None:
        # Preserve concurrent owner/controller additions; never move them away.
        created = sorted(set(os.listdir(instruction_path.parent)) - workspace_before)
        if created:
            result['workspace_side_effects'] = {'added_entries': created, 'preserved': True}
            result['state'] = 'failed'
            result['failure_code'] = 'workspace-changed-during-run'
    if instruction_path is not None:
        current_digest = (hashlib.sha256(instruction_path.read_bytes()).hexdigest()
                          if instruction_path.exists() else None)
        if current_digest != instruction_digest:
            result['state'] = 'failed'
            result['failure_code'] = 'instruction-changed-during-run'
    result['elapsed_seconds'] = max(0, clock() - started)
    if selected_model_digest is not None and model_manifest_digest(configuration['model']['primary']) != selected_model_digest:
        result['state'] = 'failed'
        result['failure_code'] = 'model-changed-during-run'
    result['summary'] = summaries(result['items'])
    result['coverage'] = {'completed': len(result['items']),
                          'total': len(tasks),
                          'complete': result['state'] == 'completed' and
                                      len(result['items']) == len(tasks)}
    if suite in DOCUMENT_SUITES:
        document_scope = doc_trial.LONG_SCOPE if suite in LONG_DOCUMENT_SUITES else doc_trial.SCOPE
        result['qualification'] = doc_trial.qualify(
            result['items'], data['criteria'], complete=result['coverage']['complete'], scope=document_scope)
        # Kept outside the summary: keep decisions recompute and compare that field exactly.
        result['information'] = document_information.summarize(tasks, result['items'])
    elif suite == coding.SUITE:
        result['calibration_status'] = data['calibration_status']
    elif suite == owner_recovery_eval.SUITE:
        result['measurement_boundary'] = owner_recovery_eval.BOUNDARY
        result['calibration_status'] = data['calibration_status']
        result['task_measurement'] = owner_recovery_eval.summarize(result['items'])
    return result


def turn_seconds(configuration, output_tokens=None):
    """Time for one question: two full answers at a modest speed, and never less than three minutes.

    When a model uses its whole answer limit without replying, OpenClaw asks it once more. A fixed three
    minutes left no room for that once the limit reached 16,384 tokens, and one timeout ends the whole run.
    """
    limit = output_tokens
    if limit is None:
        limit = ((configuration.get('model') or {}).get('metadata') or {}).get('maxTokens')
        generation = configuration.get('configured_generation') or {}
        for layer in ('default_params', 'model_params', 'agent_model_params', 'agent_params'):
            limit = (generation.get(layer) or {}).get('maxTokens', limit)
    if type(limit) is not int or limit <= 0:
        return MIN_TURN_SECONDS
    return min(MAX_TURN_SECONDS, max(MIN_TURN_SECONDS, 30 + math.ceil(2 * limit / SLOW_TOKENS_PER_SECOND)))


class LiveBoard:
    """Publish a running benchmark's progress for the dashboard's live view."""

    def __init__(self, home, suite):
        self.path = Path(home) / '.local/state/argos-live/assistant-bench-live.json'
        self.state = {'schema': 'argos-assistant-bench-live/1', 'suite': 'openclaw-' + suite, 'phase': 'starting',
                      'started': datetime.now(timezone.utc).isoformat(), 'items': []}
        self.write()

    def write(self):
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = self.path.with_name('.' + self.path.name + '.tmp')
            temporary.write_text(json.dumps(self.state, ensure_ascii=False))
            os.replace(temporary, self.path)
        except OSError:
            pass  # The live view is a convenience; never let it break a benchmark.

    def update(self, event):
        self.state.update(phase='running', run_id=event.get('run_id'), total=event.get('total'),
                          completed=event.get('completed'), updated=datetime.now(timezone.utc).isoformat())
        for key in ('model', 'suite_version'):
            if event.get(key):
                self.state[key] = event[key]
        if event.get('phase') == 'asking':
            self.state['current'] = {'item_id': event.get('item_id'), 'category': event.get('category')}
        elif event.get('phase') == 'scored':
            receipt = event.get('receipt') or {}
            self.state['model'] = event.get('model')
            self.state['current'] = None
            self.state['items'].append({
                'item_id': event.get('item_id'), 'category': receipt.get('category'),
                'correct': bool(receipt.get('score')), 'outcome': receipt.get('outcome'),
                'display_reason': receipt.get('display_reason'),
                'no_reply': bool(receipt.get('no_reply')), 'answer': (receipt.get('output') or '')[:240],
                'seconds': round(receipt.get('latency_seconds') or 0, 1)})
            self.state['correct'] = sum(item['correct'] for item in self.state['items'])
        self.write()

    def finish(self, result):
        self.state.update(phase=result['state'], run_id=result['id'], summary=result.get('summary'),
                          coverage=result.get('coverage'), elapsed_seconds=round(result.get('elapsed_seconds') or 0, 1),
                          failure_code=result.get('failure_code'), current=None,
                          updated=datetime.now(timezone.utc).isoformat())
        self.write()


def main(argv=None, *, delegation=None):
    parser = argparse.ArgumentParser(description='Evaluate the configured OpenClaw assistant with fixed Argos tasks.')
    parser.add_argument('--suite', choices=suite_choices(), default='quick')
    parser.add_argument('--model-tag',
                        help='Exact allowlisted local model tag; llama.cpp uses provider/model-id form')
    parser.add_argument('--recipe', choices=('standard', 'concise'),
                        help='Apply the same recorded generation settings for matched model comparisons')
    parser.add_argument('--home', type=Path, default=Path.home())
    parser.add_argument('--results-dir', type=Path, default=Store().root)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    recipe = None
    if args.recipe:
        from . import recipe as recipe_module
        recipe = recipe_module.canonical(args.recipe)
    try:
        require_sandbox(args.suite)
    except code_sandbox.Unavailable as error:
        print(json.dumps({'status': 'unavailable', 'message': str(error)}))
        return 69
    try:
        # Refuse unusable settings or a missing model before admission. Raising
        # inside the reservation would leave a quarantine although no work was
        # ever launched.
        try:
            version = ability.load(args.suite)['version'] if args.suite == budgeted.SUITE else None
            named_model_digest(suite_configuration(args.home, args.suite, version, model_tag=args.model_tag,
                                                   recipe=recipe), args.model_tag)
        except ValueError:
            # Another run may have stopped the model server: that is busy, and
            # callers retry it, rather than a missing model.
            if delegation is None and held(args.home):
                raise Busy() from None
            raise
        with graceful_termination() as cancel, reserve(args.home, 'evaluation', delegation=delegation) as slot:
            # Admission precedes even live-board publication; a rejected request
            # must not overwrite the first run's progress or save a partial run.
            board = LiveBoard(args.home, args.suite)
            def progress(value):
                print(json.dumps(value, ensure_ascii=False), file=__import__('sys').stderr, flush=True)
                board.update(value)
            result = _run(suite=args.suite, home=args.home, progress=progress, cancel=cancel,
                          model_tag=args.model_tag, recipe=recipe)
            path = Store(args.results_dir).save(result)
            slot.record_result(result['id'])
            board.finish(result)
            if result['state'] == 'completed':
                slot.complete(result['id'])
    except Busy as error:
        print(json.dumps({'status': 'busy', 'recovery_required': error.recovery,
                          'message': str(error)}))
        return 75
    if args.json:
        print(json.dumps({'result': result, 'path': str(path)}, ensure_ascii=False))
    else:
        summary = result['summary']
        print(f"OpenClaw ability: {summary['correct']}/{summary['total']}; result {result['id']}")
        if 'information' in result:
            information = result['information']
            print(f"Right information found (guide only): {information['found']}/{information['total']}")
        print(f"Saved: {path}")
    # A saved partial run is a useful, inspectable outcome. Its state and
    # coverage prevent comparison; a nonzero exit would hide it from callers.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

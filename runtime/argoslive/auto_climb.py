"""Durable Auto Climb coordinator for bounded, validated assistant self-improvement.

Owner-approved product contract:
- One button starts a bounded session after boot.
- Discloses the approved envelope (time, experiment count, download budget).
- Shows real observable work across shared foundation challenges.
- Proposes structured, reversible interventions with a 30-second server countdown.
- Supports Try now, Skip, Pause, and Stop overrides; opening details pauses countdown.
- Practice identifies candidate gains; independent held-out validation confirms generalization.
- Fresh validation exposure and confirmation policy: disjoint partitions, consumed on exposure.
- Rebased comparisons on verified current kept build; later regression cannot inherit earlier gains.
- Guarded mutations: journal before write, owner-edit protection, verified Undo.
- Single worker ownership, cancellable child execution, cumulative budgets across Resume/reboot.
- Stops honestly at measured plateau (>= 3 non-improving AND all options evaluated), options exhausted, or budget exhaustion.
- Reuses OpenClaw runner, transactions, scoring, hardware probing, and recovery.
"""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import threading
import time
import traceback
import uuid

from . import assistant_trial, budgeted, catalog, evolution_recorder, harder_practice, hw, model_selection, model_verify, ollama, starter, storage
from .assistant_trial import (
    agents_path,
    changed_trial_files,
    fingerprint,
    fingerprint_matches,
    message,
    read_text,
    score,
    staged,
    write_text,
    CHANGE_BY_ID,
    CHANGES,
    Refused,
    TrialTurnError,
)
from .pull_jobs import read_json, write_json

SCHEMA = 'argos-auto-climb/1'
MODE_STANDARD = 'standard'
MODE_HARDER_PRACTICE = 'harder-practice'
SESSION_REL_PATH = Path('.local/share/argos-live/auto-climb/session.json')
INVENTORY_REL_PATH = Path('.local/share/argos-live/auto-climb/exposure-inventory.json')
INVENTORY_SCHEMA = 'argos-auto-climb-inventory/1'
MAX_SUITE_RUN_RECORDS = 512


def _canonical_digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _suite_run_digest(record):
    payload = dict(record)
    payload.pop('record_sha256', None)
    return _canonical_digest(payload)


def _suite_run_is_valid(record):
    return (isinstance(record, dict) and isinstance(record.get('record_sha256'), str) and
            re.fullmatch(r'[a-f0-9]{64}', record['record_sha256']) is not None and
            _suite_run_digest(record) == record['record_sha256'])


def _suite_run_is_complete(record):
    """Require a structurally complete, checksum-valid scored task set."""
    if not _suite_run_is_valid(record) or record.get('status') != 'completed':
        return False
    task_ids = record.get('task_ids')
    items = record.get('items')
    count = record.get('task_count')
    if (type(count) is not int or count < 1 or not isinstance(task_ids, list) or
            not isinstance(items, list) or len(task_ids) != count or len(items) != count or
            record.get('completed_task_count') != count or
            any(not isinstance(task_id, str) or not task_id for task_id in task_ids) or
            len(set(task_ids)) != count):
        return False
    if [item.get('task_id') if isinstance(item, dict) else None for item in items] != task_ids:
        return False
    for item in items:
        checks = item.get('checks')
        if (type(item.get('passed')) is not bool or not isinstance(checks, dict) or
                not checks or any(type(value) is not bool for value in checks.values()) or
                item['passed'] != all(checks.values()) or
                not isinstance(item.get('answer_sha256'), str) or
                re.fullmatch(r'[a-f0-9]{64}', item['answer_sha256']) is None or
                not isinstance(item.get('assistant_session_id'), str) or
                not item['assistant_session_id']):
            return False
    return True


def get_model_catalog_entry(tag):
    if not tag:
        return None
    try:
        data = catalog.load()
        for m in data.get('models', []):
            if m.get('tag') == tag:
                return m
    except Exception:
        pass
    return None


def get_model_digest(tag):
    entry = get_model_catalog_entry(tag)
    return entry.get('manifest_digest') if entry else None


def configured_model(home):
    """Return the model only when both Argos and OpenClaw configuration agree."""
    state_path = storage.safe_local(Path(home) / '.config/argos-live/state.json')
    config_path = storage.safe_local(Path(home) / '.openclaw/openclaw.json')
    state = read_json(state_path)
    config = read_json(config_path)
    tag = state.get('model')
    primary = config.get('agents', {}).get('defaults', {}).get('model', {}).get('primary')
    return tag if isinstance(tag, str) and primary == 'ollama/' + tag else None

PRACTICE_TASKS_PATH = Path(__file__).with_name('data') / 'assistant-trials' / 'grounded-answers.json'
VALIDATION_TASKS_PATH = Path(__file__).with_name('data') / 'assistant-trials' / 'held-out-validation.json'
TIER2_PRACTICE_TASKS_PATH = Path(__file__).with_name('data') / 'assistant-trials' / 'grounded-answers-tier2.json'
TIER2_VALIDATION_TASKS_PATH = Path(__file__).with_name('data') / 'assistant-trials' / 'held-out-validation-tier2.json'
TIER3_PRACTICE_TASKS_PATH = Path(__file__).with_name('data') / 'assistant-trials' / 'exact-formats-tier3.json'
TIER3_VALIDATION_TASKS_PATH = Path(__file__).with_name('data') / 'assistant-trials' / 'held-out-validation-tier3.json'
FIRST_CURRICULUM = 'argos-foundation/1'
# A tier counts as saturated only after this many perfect practice runs in a row. One perfect run is
# weak evidence: in November 2026 the production model passed tier 3 at 8/8 once, then scored 7, 6
# and 5 of 8 on repeats with the same instructions and model.
SATURATION_RUNS = 3
# Ordered easiest first. A session moves up a tier only when the kept build already passes every
# practice challenge of the current tier, because then no candidate can show a practice gain there.
# Each tier has its own disjoint validation partitions; the exposure inventory spans all tiers.
CURRICULA = (
    (FIRST_CURRICULUM, PRACTICE_TASKS_PATH, VALIDATION_TASKS_PATH),
    ('argos-foundation/2', TIER2_PRACTICE_TASKS_PATH, TIER2_VALIDATION_TASKS_PATH),
    ('argos-foundation/3', TIER3_PRACTICE_TASKS_PATH, TIER3_VALIDATION_TASKS_PATH),
)

DEFAULT_ENVELOPE = {
    'max_duration_seconds': 3600,   # 60 minutes
    'max_experiments': 6,          # 6 completed experiments
    'max_model_downloads': 1,      # At most 1 model download
    'max_download_bytes': 8 * 1024 * 1024 * 1024,  # 8 GiB
    'permissions': 'none',         # No permission expansion
}

# Candidate instruction interventions
INSTRUCTION_CANDIDATES = [
    {
        'id': 'answer-first',
        'kind': 'instruction',
        'title': 'Answer first',
        'change': 'Add rule in AGENTS.md: Answer questions directly before adding detail.',
        'rationale': 'Improves answer directness on factual queries.',
        'cost': '0 MB download · ~2 min test',
        'verification': '8 practice challenges + 8 independent validation challenges',
        'change_id': 'answer-first',
    },
    {
        'id': 'quote-evidence',
        'kind': 'instruction',
        'title': 'Show the source',
        'change': 'Add rule in AGENTS.md: Back up document answers with one exact sentence from the source.',
        'rationale': 'Grounds factual answers in explicit cited source sentences.',
        'cost': '0 MB download · ~2 min test',
        'verification': '8 practice challenges + 8 independent validation challenges',
        'change_id': 'quote-evidence',
    },
    {
        'id': 'honest-uncertainty',
        'kind': 'instruction',
        'title': 'Be honest when missing',
        'change': 'Add rule in AGENTS.md: Say plainly when the provided text does not contain an answer.',
        'rationale': 'Prevents hallucination and guessing when documents are silent.',
        'cost': '0 MB download · ~2 min test',
        'verification': '8 practice challenges + 8 independent validation challenges',
        'change_id': 'honest-uncertainty',
    },
    {
        'id': 'exact-format',
        'kind': 'instruction',
        'title': 'Follow the requested format',
        'change': 'Add rule in AGENTS.md: Reply in exactly the answer format a request asks for.',
        'rationale': 'Stops quotes and explanations from breaking one-letter, yes/no, number and date answers.',
        'cost': '0 MB download · ~3 min test',
        'verification': '8 practice challenges + 8 independent validation challenges',
        'change_id': 'exact-format',
    },
]


def validate_envelope(envelope):
    """Strictly validate approved session limits against specification rules."""
    if envelope is None:
        return dict(DEFAULT_ENVELOPE)
    if not isinstance(envelope, dict):
        raise Refused('Approved envelope must be a dictionary')
    merged = dict(DEFAULT_ENVELOPE)
    for k, v in envelope.items():
        if k not in merged:
            raise Refused(f'Unknown envelope limit: {k}')
        merged[k] = v
    if not isinstance(merged['max_duration_seconds'], int) or not (60 <= merged['max_duration_seconds'] <= 86400):
        raise Refused('max_duration_seconds must be an integer between 60 and 86400')
    if not isinstance(merged['max_experiments'], int) or not (1 <= merged['max_experiments'] <= 50):
        raise Refused('max_experiments must be an integer between 1 and 50')
    if not isinstance(merged['max_model_downloads'], int) or not (0 <= merged['max_model_downloads'] <= 5):
        raise Refused('max_model_downloads must be an integer between 0 and 5')
    if not isinstance(merged['max_download_bytes'], int) or not (0 <= merged['max_download_bytes'] <= 100 * 1024 * 1024 * 1024):
        raise Refused('max_download_bytes must be an integer between 0 and 100 GiB')
    if merged.get('permissions') != 'none':
        raise Refused('permissions must be "none"')
    return merged


def load_task_file(path):
    with path.open('rb') as f:
        return json.loads(f.read().decode('utf-8'))


def load_validation_tasks(path=VALIDATION_TASKS_PATH):
    return load_task_file(path)


def load_validation_partitions(path=VALIDATION_TASKS_PATH):
    data = load_task_file(path)
    if 'partitions' in data and isinstance(data['partitions'], list):
        return data['partitions']
    # Fallback to single partition
    return [{
        'id': 'val-p1',
        'passages': data.get('passages', {}),
        'tasks': data.get('tasks', []),
    }]


def recommend_hardware_model(home, *, envelope=None, budgets=None,
                             hardware_fn=hw.snapshot, catalog_data=None, excluded_candidates=()):
    """Find a fitting model candidate for an explicitly justified model trial."""
    envelope = envelope or DEFAULT_ENVELOPE
    budgets = budgets or {}
    data = catalog_data if catalog_data is not None else catalog.load()

    state_file = storage.safe_local(Path(home) / '.config/argos-live/state.json')
    current_model = starter.TAG
    configured = None
    if state_file.exists():
        try:
            configured = read_json(state_file)
            current_model = configured.get('model') or starter.TAG
        except (OSError, ValueError):
            pass

    current_entry = next((e for e in data['models'] if e['tag'] == current_model), None)
    if not current_entry:
        return None
    current_weight = current_entry['weight_bytes']

    measured = hardware_fn() if hardware_fn else {}
    ram = measured.get('ram', {}).get('available_bytes')
    gpus = measured.get('gpus') or []
    capacities = [g['vram_total_bytes'] - g['vram_used_bytes'] for g in gpus
                  if type(g.get('vram_total_bytes')) is int and type(g.get('vram_used_bytes')) is int
                  and g['vram_total_bytes'] >= g['vram_used_bytes']]
    vram = max(capacities) if capacities else None

    # The reviewed selection/startup path runs the conversation at 32k context.
    # A fit recommendation at the smaller benchmark context would be misleading.
    execution_context = 32768

    eligible_candidates = []
    for entry in data['models']:
        tag = entry['tag']
        if tag == current_model or '/' in tag or f'model-{tag}' in excluded_candidates:
            continue
        if not catalog.is_curated(tag):
            continue
        if 'text' not in entry.get('capabilities', []):
            continue
        if entry.get('context_tokens', 0) < execution_context:
            continue
        if entry['weight_bytes'] <= current_weight:
            continue

        cur_info = catalog.curated_info(tag)
        if cur_info and not cur_info.get('downloadable', True):
            continue

        gpu_fit = catalog.fit(entry, vram, device='gpu', context_tokens=execution_context) if vram is not None else {'status': 'unknown'}
        cpu_fit = catalog.fit(entry, ram, device='cpu', context_tokens=execution_context) if ram is not None else {'status': 'unknown'}
        if gpu_fit['status'] != 'fits' and cpu_fit['status'] != 'fits':
            continue

        # Check full artifact identity/readiness if configured with model_verify.verify
        installed = False
        if configured:
            try:
                root = storage.validate_configured(configured)
                model_verify.verify(root, entry)
                installed = True
            except Exception:
                installed = False

        needs_download = not installed
        download_bytes = entry['total_download_bytes'] if needs_download else 0

        # If download is needed, check against envelope budget
        if needs_download:
            max_downloads = envelope.get('max_model_downloads', 1)
            max_bytes = envelope.get('max_download_bytes', 8 * 1024 * 1024 * 1024)
            if budgets.get('model_downloads', 0) >= max_downloads:
                continue
            if budgets.get('download_bytes', 0) + download_bytes > max_bytes:
                continue

        eligible_candidates.append((entry, installed, download_bytes))

    if not eligible_candidates:
        return None

    # A fit estimate is not evidence of a task-quality gain. This helper is
    # available to an explicitly scoped model trial, but Auto Climb does not
    # invoke it by default.
    selected_entry, installed, download_bytes = min(eligible_candidates, key=lambda item: item[0]['weight_bytes'])

    needs_download = not installed
    storage_needed = False
    if needs_download:
        try:
            from . import storage_view
            storage_view.require_ready_for_download(Path(home))
        except Exception:
            storage_needed = True

    curated_info = catalog.curated_info(selected_entry['tag']) or {}
    rationale = curated_info.get('rationale', 'Curated upgrade with confirmed hardware memory headroom.')
    cost_str = (f"{download_bytes // (1024 * 1024):,} MB download · ~5 min test"
                if needs_download else "0 MB download · ~2 min test")

    return {
        'id': f'model-{selected_entry["tag"]}',
        'kind': 'model',
        'tag': selected_entry['tag'],
        'title': f'Upgrade model to {selected_entry["tag"]}',
        'change': f'Switch assistant primary model from {current_model} to {selected_entry["tag"]}.',
        'rationale': 'Hardware fit only; choose this candidate only after a repeated, owner-valued task gap points to model capability. ' + rationale,
        'cost': cost_str,
        'verification': '8 practice challenges + 8 independent validation challenges',
        'needs_download': needs_download,
        'download_bytes': download_bytes,
        'storage_needed': storage_needed,
        'manifest_digest': selected_entry.get('manifest_digest'),
        'entry': selected_entry,
    }


class Controller:
    """Server-side Auto Climb coordinator owning session durability, countdown, and execution."""

    def __init__(self, startup, *, home=None, runner=None, clock=time.monotonic,
                 time_fn=time.time, sleep_fn=time.sleep, practice_path=PRACTICE_TASKS_PATH,
                 validation_path=VALIDATION_TASKS_PATH, candidates=None,
                 model_recommender=None, model_switcher=None,
                 model_restorer=None, download_runner=None, selection=None, downloads=None,
                 curricula=None):
        self.startup = startup
        self.home = Path(home or getattr(startup, 'home', Path.home()))
        self.clock = clock
        self.time_fn = time_fn
        self.sleep_fn = sleep_fn
        if curricula is None:
            # Explicit task paths (tests, reviewed overrides) mean a single fixed tier.
            if practice_path == PRACTICE_TASKS_PATH and validation_path == VALIDATION_TASKS_PATH:
                curricula = CURRICULA
            else:
                curricula = ((FIRST_CURRICULUM, practice_path, validation_path),)
        self.curricula = [{'version': version, 'practice': load_task_file(practice),
                           'validation': load_task_file(validation),
                           'partitions': load_validation_partitions(validation)}
                          for version, practice, validation in curricula]
        partition_ids = [p['id'] for tier in self.curricula for p in tier['partitions']]
        if len(partition_ids) != len(set(partition_ids)):
            raise ValueError('Validation partition IDs must be unique across curriculum tiers')
        self._use_curriculum(self.curricula[0]['version'])
        if candidates is not None:
            self.candidate_pool = list(candidates)
            self.model_recommender = model_recommender
        else:
            self.candidate_pool = list(INSTRUCTION_CANDIDATES)
            self.model_recommender = model_recommender
        self.model_switcher = model_switcher
        self.model_restorer = model_restorer
        self.download_runner = download_runner
        self.selection = selection
        self.downloads = downloads

        # Wire OpenClaw runner by default if not passed or not in startup
        self.runner = runner or getattr(startup, 'runner', None)
        if self.runner is None and self.home:
            self.runner = assistant_trial.OpenClawRunner(self.home)

        self.cancel_event = threading.Event()
        if hasattr(self.runner, 'cancel_event'):
            self.runner.cancel_event = self.cancel_event

        # Track and set expected model on runner
        active_model_tag = None
        if hasattr(self.startup, 'snapshot'):
            active_model_tag = self.startup.snapshot().get('model')
        if active_model_tag and hasattr(self.runner, 'expected_model'):
            self.runner.expected_model = active_model_tag

        self.lock = threading.RLock()
        self.worker = None
        self.child_worker = None
        self._active_slice_start = None
        self.closed = False

        self.session_path = storage.safe_local(self.home / SESSION_REL_PATH)
        self.inventory_path = storage.safe_local(self.home / INVENTORY_REL_PATH)
        self.session = self._load_or_recover_session()

        # Ephemeral runtime flags
        self.current_action_id = None
        self.countdown_deadline = 0.0
        self.pause_event = threading.Event()
        self.skip_event = threading.Event()
        self.try_now_event = threading.Event()
        self.stop_event = threading.Event()

        # Ephemeral watch streaming data
        self.current_progress = None
        self.current_receipts = []
        self.latest_suite_run_id = None
        self._last_restore_info = None
        self._harder_fixture_path = harder_practice.FIXTURE_PATH

    def _load_inventory(self):
        if not self.inventory_path.exists():
            return {'schema': INVENTORY_SCHEMA, 'consumed_partitions': [], 'history': []}
        try:
            data = read_json(self.inventory_path)
            if not isinstance(data, dict):
                raise ValueError('Corrupt exposure inventory: content must be a JSON object')
            if data.get('schema') != INVENTORY_SCHEMA:
                raise ValueError(f'Corrupt exposure inventory schema: {data.get("schema")}')
            if not isinstance(data.get('consumed_partitions'), list):
                raise ValueError('Corrupt exposure inventory: consumed_partitions must be a list')
            if any(not isinstance(pid, str) or not pid for pid in data['consumed_partitions']):
                raise ValueError('Corrupt exposure inventory: partition IDs must be non-empty strings')
            history = data.get('history')
            if not isinstance(history, list):
                raise ValueError('Corrupt exposure inventory: history must be a list')
            history_ids = []
            for row in history:
                if not isinstance(row, dict) or not isinstance(row.get('partition_id'), str) or not row['partition_id']:
                    raise ValueError('Corrupt exposure inventory: invalid history entry')
                history_ids.append(row['partition_id'])
            # Treat history as an additional consumed ledger. This protects against
            # an incomplete consumed_partitions array after an interrupted write.
            data['consumed_partitions'] = sorted(set(data['consumed_partitions']).union(history_ids))
            return data
        except Exception as exc:
            raise ValueError(f'Corrupt exposure inventory: {exc}') from exc

    def _consume_partitions(self, partition_ids, *, session_id, candidate_id, reason):
        with self.lock:
            try:
                inv = self._load_inventory()
            except Exception as exc:
                if self.session is not None:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'corrupt-inventory'
                    self.session['stopping_reason'] = f'Corrupt exposure inventory: {exc}. Automatic validation blocked.'
                    self.session['message'] = self.session['stopping_reason']
                    self._save_session()
                raise Refused(f'Corrupt exposure inventory: {exc}. Automatic validation blocked.')

            consumed = set(inv.get('consumed_partitions', []))
            history = list(inv.get('history', []))
            now_iso = datetime.now(timezone.utc).isoformat()
            for pid in partition_ids:
                if pid not in consumed:
                    consumed.add(pid)
                    history.append({
                        'partition_id': pid,
                        'session_id': session_id,
                        'candidate_id': candidate_id,
                        'consumed_at': now_iso,
                        'reason': reason,
                    })
            inv['schema'] = INVENTORY_SCHEMA
            inv['consumed_partitions'] = sorted(consumed)
            inv['history'] = history
            inv['updated_at'] = now_iso
            self.inventory_path.parent.mkdir(parents=True, exist_ok=True)
            for attempt in range(5):
                try:
                    write_json(self.inventory_path, inv)
                    break
                except (PermissionError, OSError):
                    if attempt == 4:
                        raise
                    time.sleep(0.05)

            # Mirror in session exposure ledger
            if self.session is not None:
                ledger = self.session.setdefault('exposure_ledger', {})
                sess_consumed = set(ledger.get('consumed_partitions', []))
                sess_consumed.update(partition_ids)
                ledger['consumed_partitions'] = sorted(sess_consumed)
                self._save_session()

    def _get_fresh_partitions(self, count=2):
        with self.lock:
            try:
                inv = self._load_inventory()
            except Exception as exc:
                if self.session is not None:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'corrupt-inventory'
                    self.session['stopping_reason'] = f'Corrupt exposure inventory: {exc}. Automatic validation blocked.'
                    self.session['message'] = self.session['stopping_reason']
                    self._save_session()
                raise Refused(f'Corrupt exposure inventory: {exc}. Automatic validation blocked.')

            globally_consumed = set(inv.get('consumed_partitions', []))
            sess_consumed = set(self.session.get('exposure_ledger', {}).get('consumed_partitions', [])) if self.session else set()
            all_consumed = globally_consumed.union(sess_consumed)

            available = [p for p in self.validation_partitions if p['id'] not in all_consumed]
            if len(available) < count:
                return None
            return available[:count]

    def _load_or_recover_session(self):
        """Recover pending session from disk, resolving pending mutations if any."""
        if not self.session_path.exists():
            return None
        try:
            data = read_json(self.session_path)
            if data.get('schema') != SCHEMA:
                return None
            suite_runs = data.get('suite_runs', {})
            if not isinstance(suite_runs, dict):
                data['phase'] = 'blocked'
                data['failure_code'] = 'invalid-suite-run-ledger'
                data['message'] = 'Saved evaluation run records are invalid; automatic recovery is blocked.'
                self.startup.lab_active = True
                write_json(self.session_path, data)
                return data
            interrupted_runs = []
            for run_id, record in suite_runs.items():
                if not isinstance(record, dict) or record.get('run_id') != run_id:
                    data['phase'] = 'blocked'
                    data['failure_code'] = 'invalid-suite-run-ledger'
                    data['message'] = 'Saved evaluation run records are invalid; automatic recovery is blocked.'
                    self.startup.lab_active = True
                    write_json(self.session_path, data)
                    return data
                if not _suite_run_is_valid(record):
                    data['phase'] = 'blocked'
                    data['failure_code'] = 'invalid-suite-run-ledger'
                    data['message'] = 'A saved evaluation run record failed its checksum check; automatic recovery is blocked.'
                    self.startup.lab_active = True
                    write_json(self.session_path, data)
                    return data
                if record.get('status') == 'running':
                    record['status'] = 'interrupted'
                    record['finished_at'] = datetime.now(timezone.utc).isoformat()
                    record['interruption'] = 'Controller restarted before the suite run completed.'
                    record['record_sha256'] = _suite_run_digest(record)
                    interrupted_runs.append(run_id)
            phase = data.get('phase')
            mutation = data.get('mutation')

            if phase in ('assess', 'staging', 'stage', 'retest', 'validate', 'countdown', 'acquire', 'undoing') or mutation:
                if mutation and mutation.get('kind') == 'model':
                    expected_model = data.get('active_model', {}).get('model')
                    try:
                        restored = model_selection.restore(self.home)
                        current_model = configured_model(self.home)
                        if not current_model or current_model != expected_model:
                            raise RuntimeError('Configured model does not match the pre-experiment model')
                        if restored is False and current_model != expected_model:
                            raise RuntimeError('No model rollback transaction was available')
                    except Exception:
                        data['phase'] = 'blocked'
                        data['failure_code'] = 'model-restore-failed'
                        data['message'] = 'Interrupted model change could not be verified or restored. Automatic recovery is blocked.'
                        self.startup.lab_active = True
                        # Preserve the mutation record so recovery remains reviewable.
                        write_json(self.session_path, data)
                        evolution_recorder.observe_auto_climb(
                            self.home, data, event='recovered',
                            restore_info={'status': 'failed', 'expected_hash': None,
                                          'actual_hash': None, 'reason': 'model-restore-failed'},
                            now=self.time_fn)
                        return data
                    data['active_model'] = dict(data.get('active_model') or {})
                    data.pop('mutation', None)
                    data['phase'] = 'paused'
                    data['message'] = 'Recovered from restart. Previous model verified; session paused.'
                elif mutation and mutation.get('kind') != 'instruction':
                    data['phase'] = 'blocked'
                    data['failure_code'] = 'unknown-mutation-kind'
                    data['message'] = 'Interrupted change type is unknown; automatic recovery is blocked.'
                    self.startup.lab_active = True
                    write_json(self.session_path, data)
                    evolution_recorder.observe_auto_climb(
                        self.home, data, event='recovered',
                        restore_info={'status': 'failed', 'expected_hash': None,
                                      'actual_hash': None, 'reason': 'unknown-mutation-kind'},
                        now=self.time_fn)
                    return data

                rec_restore_info = None
                if not mutation or mutation.get('kind') == 'instruction':
                    agents = agents_path(self.home)
                    raw_before = mutation.get('raw_before') if mutation else data.get('raw_before')
                    expected_after = mutation.get('expected_after') if mutation else None

                    if agents.exists() and raw_before is not None:
                        current = read_text(agents)
                        clean_current = current.replace('\r\n', '\n') if isinstance(current, str) else ''
                        clean_expected = expected_after.replace('\r\n', '\n') if isinstance(expected_after, str) else None
                        clean_raw = raw_before.replace('\r\n', '\n') if isinstance(raw_before, str) else ''
                        expected_h = (hashlib.sha256(raw_before.encode('utf-8')).hexdigest()
                                      if isinstance(raw_before, str) else None)

                        if clean_expected is not None and clean_current == clean_expected:
                            # Staged change is present without owner edits: restore safely
                            write_text(agents, raw_before)
                            restored = read_text(agents)
                            actual_h = (hashlib.sha256(restored.encode('utf-8')).hexdigest()
                                        if isinstance(restored, str) else None)
                            rec_restore_info = {
                                'status': 'verified' if (expected_h and actual_h and expected_h == actual_h) else 'failed',
                                'expected_hash': expected_h, 'actual_hash': actual_h,
                            }
                            data['phase'] = 'paused'
                            data['message'] = 'Recovered from restart. Pending mutation restored; session paused.'
                            data.pop('mutation', None)
                        elif clean_current == clean_raw:
                            # Already at baseline
                            actual_h = (hashlib.sha256(current.encode('utf-8')).hexdigest()
                                        if isinstance(current, str) else None)
                            rec_restore_info = {
                                'status': 'verified' if (expected_h and actual_h and expected_h == actual_h) else 'unverified',
                                'expected_hash': expected_h, 'actual_hash': actual_h,
                            }
                            data['phase'] = 'paused'
                            data['message'] = 'Recovered from restart. Workspace matches baseline; session paused.'
                            data.pop('mutation', None)
                        else:
                            # Owner modified AGENTS.md while offline: DO NOT overwrite!
                            actual_h = (hashlib.sha256(current.encode('utf-8')).hexdigest()
                                        if isinstance(current, str) else None)
                            rec_restore_info = {
                                'status': 'failed', 'expected_hash': expected_h,
                                'actual_hash': actual_h, 'reason': 'owner-edit-conflict',
                            }
                            data['phase'] = 'blocked'
                            data['failure_code'] = 'owner-edit-conflict'
                            data['message'] = 'Owner edit detected in AGENTS.md; preserved without overwriting. Session blocked.'
                    else:
                        data['phase'] = 'paused'
                        data['message'] = 'Recovered from restart. Workspace reset; session paused.'
                if interrupted_runs and data.get('phase') != 'blocked':
                    data['phase'] = 'paused'
                    data['message'] = 'Recovered from restart. The interrupted evaluation run is marked incomplete; the session is paused.'
                write_json(self.session_path, data)
                evolution_recorder.observe_auto_climb(
                    self.home, data, event='recovered', restore_info=rec_restore_info, now=self.time_fn)
            elif interrupted_runs:
                data['phase'] = 'paused'
                data['message'] = 'An incomplete evaluation run was found and marked interrupted; the session is paused.'
                write_json(self.session_path, data)
                evolution_recorder.observe_auto_climb(self.home, data, event='recovered', now=self.time_fn)
            return data
        except (OSError, ValueError):
            return None

    def _save_session(self):
        """Durably persist current session state using atomic write."""
        with self.lock:
            if self.session is not None:
                self.session_path.parent.mkdir(parents=True, exist_ok=True)
                for attempt in range(5):
                    try:
                        write_json(self.session_path, self.session)
                        break
                    except (PermissionError, OSError):
                        if attempt == 4:
                            raise
                        time.sleep(0.05)

    def _store_suite_run(self, record):
        """Persist the current durable record for one assistant task suite."""
        if not isinstance(self.session, dict):
            return
        with self.lock:
            runs = self.session.setdefault('suite_runs', {})
            if not isinstance(runs, dict):
                raise Refused('Saved evaluation run records are invalid; automatic improvement is blocked.')
            if record['run_id'] not in runs and len(runs) >= MAX_SUITE_RUN_RECORDS:
                raise Refused('The session run-record limit was reached; start a new reviewed session.')
            record['record_sha256'] = _suite_run_digest(record)
            runs[record['run_id']] = record
            self._save_session()
            evolution_recorder.observe_auto_climb(self.home, self.session, event='suite_run', now=self.time_fn)

    def _suite_run_refs_valid(self, refs):
        """Check that each referenced completed suite record exists and matches its checksum."""
        def flatten(value):
            if isinstance(value, str):
                return [value]
            if isinstance(value, dict):
                return [run_id for child in value.values() for run_id in flatten(child)]
            if isinstance(value, list):
                return [run_id for child in value for run_id in flatten(child)]
            return []

        run_ids = flatten(refs)
        if not run_ids or any(not isinstance(run_id, str) for run_id in run_ids):
            return False
        runs = self.session.get('suite_runs', {}) if isinstance(self.session, dict) else {}
        return all(_suite_run_is_complete(runs.get(run_id)) for run_id in run_ids)

    def _suite_run_evidence_matches(self, refs, candidate_id, partition_ids):
        """Require every promotion receipt to match its intended role and task set."""
        if not isinstance(refs, dict) or not isinstance(partition_ids, (list, tuple)) or len(partition_ids) != 2:
            return False
        p1, p2 = partition_ids
        baseline_refs = refs.get('fresh_validation_baselines')
        candidate_refs = refs.get('candidate_validation')
        if not isinstance(baseline_refs, dict) or not isinstance(candidate_refs, dict):
            return False
        ids = [refs.get('kept_practice_baseline'), refs.get('candidate_practice'),
               baseline_refs.get(p1), baseline_refs.get(p2),
               candidate_refs.get(p1), candidate_refs.get(p2)]
        if any(not isinstance(run_id, str) or not run_id for run_id in ids) or len(set(ids)) != len(ids):
            return False
        if not self._suite_run_refs_valid(ids):
            return False

        runs = self.session.get('suite_runs', {})
        records = [runs[run_id] for run_id in ids]
        session_id = self.session.get('session_id')
        if not isinstance(session_id, str) or not session_id:
            return False
        if any(record.get('run_id') != run_id or record.get('campaign_session_id') != session_id
               for run_id, record in zip(ids, records)):
            return False

        kept_practice, candidate_practice, baseline_p1, baseline_p2, candidate_p1, candidate_p2 = records
        if (kept_practice.get('side') != 'baseline' or
                kept_practice.get('comparison_role') not in ('practice_baseline', 'candidate_practice') or
                candidate_practice.get('side') != 'practice' or
                candidate_practice.get('comparison_role') != 'candidate_practice' or
                candidate_practice.get('candidate_id') != candidate_id):
            return False

        for partition_id, baseline, candidate in ((p1, baseline_p1, candidate_p1),
                                                   (p2, baseline_p2, candidate_p2)):
            if (baseline.get('side') != 'baseline' or
                    baseline.get('comparison_role') != f'validation_baseline:{partition_id}' or
                    baseline.get('candidate_id') != candidate_id or
                    candidate.get('side') != 'validation' or
                    candidate.get('comparison_role') != f'candidate_validation:{partition_id}' or
                    candidate.get('candidate_id') != candidate_id or
                    baseline.get('suite_sha256') != candidate.get('suite_sha256') or
                    baseline.get('task_ids') != candidate.get('task_ids')):
                return False

        if (kept_practice.get('suite_sha256') != candidate_practice.get('suite_sha256') or
                kept_practice.get('task_ids') != candidate_practice.get('task_ids')):
            return False

        # A candidate may change its model/configuration, but the runner and scorer
        # implementation must be identical across its matched evidence set.
        for key in ('assistant_trial_code_sha256', 'auto_climb_code_sha256', 'runner_type'):
            values = [record.get(key) for record in records]
            if not isinstance(values[0], str) or not values[0] or any(value != values[0] for value in values[1:]):
                return False
        return True

    def _restart_assistant(self, timeout=900, expected_model=None):
        """Wait for owned shutdown, then use the established assistant startup budget."""
        if not self.startup:
            return
        # Match the existing assistant-trial/model-selection readiness budget;
        # a live experiment remains bounded by its approved session envelope.
        if self._active_slice_start is not None and not self._should_stop() and self.session.get('phase') not in (
                'budget-exhausted', 'blocked', 'stopped'):
            timeout = min(timeout, self._remaining_duration(self._active_slice_start))
        deadline = self.clock() + timeout
        self.startup.stop()
        stop_deadline = min(deadline, self.clock() + 180)
        while self.startup.snapshot().get('active'):
            if self.clock() >= stop_deadline:
                raise TimeoutError('Assistant resources were not released before restart')
            self.sleep_fn(0.1)
        try:
            self.startup.start(_reserved=True)
        except TypeError:
            self.startup.start()
        while self.clock() < deadline:
            snap = self.startup.snapshot()
            if snap.get('phase') == 'failed':
                raise RuntimeError(f'Assistant startup failed: {snap.get("failure")}')
            phase_ready = snap.get('phase') == 'ready'
            verified = snap.get('model_reply_verified') is True
            gateway_ready = snap.get('gateway_ready', phase_ready) is True
            if phase_ready and verified and gateway_ready:
                if expected_model and snap.get('model') != expected_model:
                    raise RuntimeError('Assistant became ready on a different model than the selected model')
                return
            self.sleep_fn(0.2)
        raise TimeoutError('Assistant restart timed out waiting to become verified ready')

    def _ensure_assistant_ready(self, expected_model=None):
        """Reuse a child controller's verified restart, or perform one if still needed."""
        status = self.startup.snapshot() if self.startup and hasattr(self.startup, 'snapshot') else {}
        if (status.get('phase') == 'ready' and status.get('model_reply_verified') is True and
                status.get('gateway_ready') is True and
                (not expected_model or status.get('model') == expected_model)):
            return
        self._restart_assistant(expected_model=expected_model)

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def snapshot(self):
        with self.lock:
            sess = self.session or {}
            phase = sess.get('phase', 'idle')
            active = bool(self.worker is not None and self.worker.is_alive() and
                          phase not in ('options-exhausted', 'plateau', 'budget-exhausted', 'stopped', 'blocked'))
            active = active or phase == 'undoing'

            countdown_info = None
            if phase == 'countdown' and self.current_action_id:
                remaining = max(0, int(self.countdown_deadline - self.clock()))
                countdown_info = {
                    'action_id': self.current_action_id,
                    'seconds_remaining': remaining,
                    'total_seconds': sess.get('countdown_seconds', 30),
                    'proposal': sess.get('proposal'),
                }

            clean_initial = (sess.get('initial_raw_before') or '').replace('\r\n', '\n')
            clean_kept = (sess.get('current_kept_raw') or '').replace('\r\n', '\n')
            initial_model_tag = sess.get('initial_model', {}).get('model')
            active_model_tag = sess.get('active_model', {}).get('model')
            can_undo = bool((sess.get('initial_raw_before') is not None and clean_kept != clean_initial) or
                            (initial_model_tag and active_model_tag and initial_model_tag != active_model_tag))
            mode = sess.get('mode', MODE_STANDARD)
            hp_blocked = self._harder_practice_blocked_reason(sess, active=active, can_undo=can_undo)
            hp_state = sess.get('harder_practice') if isinstance(sess.get('harder_practice'), dict) else None

            return {
                'available': True,
                'active': active,
                'mode': mode,
                'phase': phase,
                'session_id': sess.get('session_id'),
                'session_started_at': sess.get('created_at'),
                'approved_envelope': sess.get('approved_envelope', DEFAULT_ENVELOPE),
                'budgets_used': sess.get('budgets_used', {
                    'duration_seconds': 0,
                    'completed_experiments': 0,
                    'model_downloads': 0,
                    'download_bytes': 0,
                }),
                'active_model': sess.get('active_model'),
                'curriculum_version': sess.get('curriculum_version', 'argos-foundation/1'),
                'starting_level': sess.get('starting_level'),
                'current_level': sess.get('current_level'),
                'proposal': sess.get('proposal'),
                'countdown': countdown_info,
                'progress': self.current_progress,
                'receipts': list(self.current_receipts),
                'history': sess.get('history', []),
                'active_experiment': sess.get('active_experiment'),
                'harder_practice': hp_state,
                'suite_runs': {
                    run_id: {**record, 'checksum_valid': _suite_run_is_valid(record)}
                    for run_id, record in (sess.get('suite_runs', {}) or {}).items()
                    if isinstance(record, dict)
                },
                'message': sess.get('message', ''),
                'stopping_reason': sess.get('stopping_reason'),
                'failure_code': sess.get('failure_code'),
                'can_start': phase in ('idle', 'plateau', 'options-exhausted', 'budget-exhausted', 'stopped', 'blocked'),
                'can_start_harder_practice': hp_blocked is None,
                'harder_practice_blocked_reason': hp_blocked,
                'can_pause': active and phase not in ('paused', 'stopped', 'plateau', 'options-exhausted', 'budget-exhausted', 'blocked', 'undoing'),
                'can_resume': phase == 'paused',
                'can_stop': (active and phase != 'undoing') or phase in ('countdown', 'paused'),
                'can_override': phase == 'countdown',
                'can_undo': can_undo and not active,
            }

    def _live_model_digest(self, tag):
        """Read the served tag identity without loading or downloading a model."""
        if not isinstance(self.runner, assistant_trial.OpenClawRunner) or not isinstance(tag, str):
            return None
        try:
            models = ollama.Client(timeout=2).list().get('models', [])
        except (OSError, ValueError, TypeError, AttributeError, ollama.OllamaError):
            return None
        if not isinstance(models, list):
            return None
        matches = [row.get('digest') for row in models if isinstance(row, dict)
                   and tag in (row.get('name'), row.get('model'))]
        if len(matches) != 1 or not isinstance(matches[0], str):
            return None
        digest = matches[0].removeprefix('sha256:')
        return 'sha256:' + digest if re.fullmatch(r'[a-f0-9]{64}', digest) else None

    def _reusable_saturation(self, previous, model_info, config_fp):
        """Reuse only complete, identical-build saturation evidence after a budget stop."""
        if (not isinstance(previous, dict) or not model_info.get('digest') or
                previous.get('mode', MODE_STANDARD) != MODE_STANDARD or
                previous.get('phase') != 'budget-exhausted' or
                previous.get('initial_model') != model_info or previous.get('fingerprint') != config_fp or
                previous.get('history') or previous.get('mutation') or previous.get('active_experiment') or
                (previous.get('budgets_used') or {}).get('completed_experiments', 0)):
            return [], {}
        if self._live_model_digest(model_info.get('model')) != model_info['digest']:
            return [], {}
        old_evidence, old_runs = previous.get('saturation_evidence', {}), previous.get('suite_runs', {})
        if not isinstance(old_evidence, dict) or not isinstance(old_runs, dict):
            return [], {}
        runs = {**old_evidence, **old_runs}
        try:
            scorer_hash = hashlib.sha256(Path(assistant_trial.__file__).read_bytes()).hexdigest()
            controller_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            instruction_hash = hashlib.sha256(agents_path(self.home).read_bytes()).hexdigest()
        except (OSError, ValueError):
            return [], {}
        runner_type = f'{type(self.runner).__module__}.{type(self.runner).__qualname__}'
        expected_model = getattr(self.runner, 'expected_model', None)
        reusable, evidence, used = [], {}, set()
        for tier, entry in zip(self.curricula, previous.get('saturated_curricula') or []):
            if not isinstance(entry, dict) or entry.get('curriculum_version') != tier['version']:
                break
            ids = entry.get('perfect_run_ids')
            if not isinstance(ids, list) or len(ids) != SATURATION_RUNS or any(
                    not isinstance(i, str) or i in used for i in ids) or len(set(ids)) != len(ids):
                break
            suite = tier['practice']
            task_ids = [task['id'] for task in suite['tasks']]
            records = [runs.get(i) for i in ids]
            if any(not _suite_run_is_complete(r) or r.get('run_id') != i or
                   r.get('side') != 'baseline' or r.get('comparison_role') != 'practice_baseline' or
                   r.get('suite_sha256') != _canonical_digest(suite) or r.get('task_ids') != task_ids or
                   r.get('config_fingerprint') != config_fp or r.get('instructions_sha256') != instruction_hash or
                   r.get('assistant_trial_code_sha256') != scorer_hash or
                   r.get('auto_climb_code_sha256') != controller_hash or r.get('runner_type') != runner_type or
                   r.get('verified_model_digest') != model_info['digest'] or
                   r.get('model_identity') != {'session_active_model': model_info,
                                                'runner_expected_model': expected_model} or
                   not all(item['passed'] for item in r['items']) for i, r in zip(ids, records)):
                break
            reusable.append(entry)
            evidence.update(zip(ids, records))
            used.update(ids)
        return reusable, evidence

    def start(self, envelope=None):
        """Start a new Auto Climb session within the approved envelope."""
        with self.startup.lock, self.lock:
            if self.closed:
                raise Refused('Auto Climb coordinator is closed')
            if (self.worker is not None and self.worker.is_alive()) or getattr(self.startup, 'lab_active', False):
                raise Refused('Another desktop workload is active')
            if (isinstance(self.session, dict)
                    and self.session.get('mode') == MODE_HARDER_PRACTICE
                    and self.session.get('phase') == 'paused'):
                raise Refused('A paused harder practice session exists; resume or stop it before starting Auto Climb.')

            merged_envelope = validate_envelope(envelope)

            status_val = self.startup.snapshot() if hasattr(self.startup, 'snapshot') else {}
            active_tag = status_val.get('model', 'starter')
            active_digest = (self._live_model_digest(active_tag) or status_val.get('digest')
                             or get_model_digest(active_tag))
            model_info = {'model': active_tag, 'digest': active_digest}

            if hasattr(self.runner, 'expected_model') and active_tag:
                self.runner.expected_model = active_tag

            session_id = str(uuid.uuid4())
            now_iso = datetime.now(timezone.utc).isoformat()

            raw_before = read_text(agents_path(self.home)) or ''
            fp = fingerprint(self.home)
            saturated, evidence = self._reusable_saturation(self.session, model_info, fp)
            next_tier = self.curricula[len(saturated)]['version'] if len(saturated) < len(self.curricula) else None
            # Reassess if the previous session claims every tier is saturated.
            if next_tier is None:
                saturated, evidence = [], {}
                next_tier = FIRST_CURRICULUM

            self.session = {
                'schema': SCHEMA,
                'session_id': session_id,
                'created_at': now_iso,
                'approved_envelope': merged_envelope,
                'budgets_used': {
                    'duration_seconds': 0,
                    'completed_experiments': 0,
                    'model_downloads': 0,
                    'download_bytes': 0,
                },
                'initial_model': dict(model_info),
                'active_model': model_info,
                'curriculum_version': next_tier,
                'phase': 'preflight',
                'message': 'Starting Auto Climb session…',
                'initial_raw_before': raw_before,
                'current_kept_raw': raw_before,
                'fingerprint': fp,
                'exposure_ledger': {
                    'consumed_partitions': [],
                },
                'history': [],
                'suite_runs': {},
                'practice_baseline_run_id': None,
                'partition_baseline_run_ids': {},
                'completed_candidates': [],
                'experiments_since_last_gain': 0,
                'starting_level': None,
                'current_level': None,
                'proposal': None,
                'countdown_seconds': 30,
                'stopping_reason': None,
                'failure_code': None,
            }
            if saturated:
                self.session['saturated_curricula'] = saturated
                self.session['saturation_evidence'] = evidence
            self._save_session()

            self.pause_event.clear()
            self.cancel_event.clear()
            self.skip_event.clear()
            self.try_now_event.clear()
            self.stop_event.clear()
            self.current_progress = None
            self.current_receipts = []

            self.startup.lab_active = True
            self.worker = threading.Thread(target=self._run_session, daemon=True, name='auto-climb-coordinator')
            self.worker.start()
            return self.snapshot()

    def try_now(self, action_id):
        """Override countdown: proceed to the proposed action immediately."""
        with self.lock:
            if not self.session or self.session.get('phase') != 'countdown' or self.current_action_id != action_id:
                raise Refused('That proposal is no longer active')
            self.try_now_event.set()
            self.session['phase'] = 'stage'
            self._save_session()
            return self.snapshot()

    def skip(self, action_id):
        """Override countdown: skip the proposed candidate and propose another."""
        with self.lock:
            if not self.session or self.session.get('phase') != 'countdown' or self.current_action_id != action_id:
                raise Refused('That proposal is no longer active')
            self.current_action_id = None
            self.skip_event.set()
            return self.snapshot()

    def pause(self):
        """Pause Auto Climb (including during countdown or between steps)."""
        worker = None
        with self.lock:
            if self.session and self.session.get('phase') == 'undoing':
                raise Refused('Undo is finishing its model transaction; wait for it to complete')
            if not self.session or self.session.get('phase') in ('idle', 'stopped', 'plateau', 'options-exhausted', 'budget-exhausted', 'blocked'):
                raise Refused('No active Auto Climb session to pause')
            self.pause_event.set()
            self.cancel_event.set()
            self.current_action_id = None
            worker = self.worker

        # Join outside coordinator locks so worker can acquire self.lock to finalize
        if worker is not None and worker.is_alive():
            worker.join(timeout=5.0)

        with self.lock:
            if worker is not None and worker.is_alive():
                raise Refused('Previous Auto Climb worker is still terminating')
            self.worker = None
            self.session['phase'] = 'paused'
            self.session['message'] = 'Auto Climb paused. Resume whenever you are ready.'
            self._save_session()
            evolution_recorder.observe_auto_climb(
                self.home, self.session, owner_action='pause', now=self.time_fn)
            return self.snapshot()

    def _harder_practice_blocked_reason(self, sess, *, active, can_undo):
        if self.closed:
            return 'Auto Climb coordinator is closed.'
        if active or getattr(self.startup, 'lab_active', False):
            return 'Another desktop workload is active.'
        phase = sess.get('phase', 'idle') if isinstance(sess, dict) else 'idle'
        if phase == 'paused':
            return 'A paused Auto Climb session exists; resume or stop it first.'
        if phase == 'undoing' or (isinstance(sess, dict) and sess.get('mutation')):
            return 'An unfinished Auto Climb change needs recovery before starting harder practice.'
        if can_undo:
            return 'Prior kept Auto Climb changes exist; undo them before starting harder practice.'
        if phase == 'blocked' and sess.get('failure_code') in (
            'restore-failed', 'owner-edit-conflict', 'corrupt-inventory',
            'invalid-suite-run-ledger', 'child-worker-stuck',
        ):
            return 'Resolve the blocked Auto Climb recovery issue before starting harder practice.'
        return None

    def start_harder_practice(self, envelope=None):
        """Opt-in autonomous harder practice experiment (practice-only, never promotes)."""
        with self.startup.lock, self.lock:
            sess = self.session or {}
            clean_initial = (sess.get('initial_raw_before') or '').replace('\r\n', '\n')
            clean_kept = (sess.get('current_kept_raw') or '').replace('\r\n', '\n')
            initial_model_tag = (sess.get('initial_model') or {}).get('model')
            active_model_tag = (sess.get('active_model') or {}).get('model')
            can_undo = bool(
                (sess.get('initial_raw_before') is not None and clean_kept != clean_initial)
                or (initial_model_tag and active_model_tag and initial_model_tag != active_model_tag)
            )
            active = bool(self.worker is not None and self.worker.is_alive())
            blocked = self._harder_practice_blocked_reason(sess, active=active, can_undo=can_undo)
            if blocked:
                raise Refused(blocked)

            hp_defaults = {
                'max_duration_seconds': 3600,
                'max_experiments': 1,
                'max_model_downloads': 0,
                'max_download_bytes': 0,
                'permissions': 'none',
            }
            if envelope is None:
                merged_envelope = dict(hp_defaults)
            else:
                if not isinstance(envelope, dict):
                    raise Refused('Approved envelope must be a dictionary')
                merged_envelope = validate_envelope({**hp_defaults, **envelope})
                if merged_envelope['max_model_downloads'] != 0 or merged_envelope['max_download_bytes'] != 0:
                    raise Refused('Harder practice never downloads models; download budget must be 0')
                if merged_envelope['max_experiments'] != 1:
                    raise Refused('Harder practice runs one bounded prompt-prefix experiment at a time')

            try:
                fixture = harder_practice.load_fixture(self._harder_fixture_path)
            except (OSError, ValueError) as exc:
                raise Refused(f'Harder practice fixture unavailable or invalid: {exc}') from exc

            status_val = self.startup.snapshot() if hasattr(self.startup, 'snapshot') else {}
            active_tag = status_val.get('model')
            if not isinstance(active_tag, str) or not active_tag:
                raise Refused('Active model identity could not be confirmed')
            try:
                cfg_model = configured_model(self.home)
            except (OSError, ValueError) as exc:
                raise Refused(f'Assistant configuration could not be verified: {exc}') from exc
            require_digest = self._require_verified_digest()
            if cfg_model != active_tag:
                raise Refused('Configured model mismatch: configured model is missing or differs from the running assistant model')
            try:
                raw_before = read_text(agents_path(self.home)) or ''
                fp = fingerprint(self.home)
            except (OSError, ValueError) as exc:
                raise Refused(f'Assistant workspace could not be inspected safely: {exc}') from exc

            live_digest = self._live_model_digest(active_tag)
            if require_digest:
                if not live_digest or not re.fullmatch(r'sha256:[a-f0-9]{64}', live_digest):
                    raise Refused('Served model digest could not be verified; refusing to start harder practice')
                active_digest = live_digest
            else:
                active_digest = live_digest or status_val.get('digest') or get_model_digest(active_tag)
            model_info = {'model': active_tag, 'digest': active_digest}
            if hasattr(self.runner, 'expected_model'):
                self.runner.expected_model = active_tag

            session_id = str(uuid.uuid4())
            now_iso = datetime.now(timezone.utc).isoformat()
            self.session = {
                'schema': SCHEMA,
                'mode': MODE_HARDER_PRACTICE,
                'session_id': session_id,
                'created_at': now_iso,
                'approved_envelope': merged_envelope,
                'budgets_used': {
                    'duration_seconds': 0,
                    'completed_experiments': 0,
                    'model_downloads': 0,
                    'download_bytes': 0,
                },
                'initial_model': dict(model_info),
                'active_model': dict(model_info),
                'curriculum_version': fixture['version'],
                'phase': 'assess',
                'message': 'Starting opt-in harder practice baseline (30 public questions, tool-free, practice only)…',
                'initial_raw_before': raw_before,
                'current_kept_raw': raw_before,
                'fingerprint': fp,
                'exposure_ledger': {
                    'consumed_partitions': [],
                },
                'history': [],
                'suite_runs': {},
                'completed_candidates': [],
                'experiments_since_last_gain': 0,
                'starting_level': None,
                'current_level': None,
                'proposal': None,
                'countdown_seconds': 30,
                'stopping_reason': None,
                'failure_code': None,
                'harder_practice': {
                    'suite': fixture['suite'],
                    'version': fixture['version'],
                    'partition': fixture['partition'],
                    'tasks_sha256': fixture['tasks_sha256'],
                    'fixture_sha256': fixture['fixture_sha256'],
                    'baseline_run_id': None,
                    'retest_run_id': None,
                    'retest_reserved': False,
                    'retest_approved': False,
                    'choice': None,
                    'choice_error': None,
                    'comparison': None,
                    'promoted': False,
                    'evidence': 'practice-only',
                },
            }
            self._save_session()

            self.pause_event.clear()
            self.cancel_event.clear()
            self.skip_event.clear()
            self.try_now_event.clear()
            self.stop_event.clear()
            self.current_progress = None
            self.current_receipts = []

            self.startup.lab_active = True
            self.worker = threading.Thread(
                target=self._run_harder_practice_session,
                daemon=True,
                name='auto-climb-harder-practice',
            )
            self.worker.start()
            return self.snapshot()

    def resume(self):
        """Resume a paused Auto Climb session."""
        worker = None
        with self.lock:
            if not self.session or self.session.get('phase') != 'paused':
                raise Refused('Session is not paused')
            worker = self.worker

        # Wait outside coordinator locks if worker is still terminating
        if worker is not None and worker.is_alive():
            worker.join(timeout=5.0)

        with self.startup.lock, self.lock:
            if not self.session or self.session.get('phase') != 'paused':
                raise Refused('Session is not paused')
            if (self.worker is not None and self.worker.is_alive()) or (worker is not None and worker.is_alive()) or getattr(self.startup, 'lab_active', False):
                raise Refused('Previous Auto Climb worker is still terminating')

            mode = self.session.get('mode', MODE_STANDARD)
            if mode == MODE_HARDER_PRACTICE:
                try:
                    fixture = harder_practice.load_fixture(self._harder_fixture_path)
                except (OSError, ValueError) as exc:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'fixture-invalid'
                    self.session['message'] = f'Harder practice fixture failed verification: {exc}'
                    self._save_session()
                    raise Refused(self.session['message']) from exc
                hp = self.session.get('harder_practice') or {}
                if (hp.get('tasks_sha256') != fixture['tasks_sha256']
                        or hp.get('fixture_sha256') != fixture['fixture_sha256']):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'fixture-drift'
                    self.session['message'] = 'Harder practice fixture changed since pause; resume refused.'
                    self._save_session()
                    raise Refused(self.session['message'])
                drift = self._harder_drift_reason()
                if drift:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = drift[0]
                    self.session['message'] = drift[1]
                    self._save_session()
                    raise Refused(drift[1])
                require_digest = self._require_verified_digest()
                base_id = hp.get('baseline_run_id')
                base_rec = (self.session.get('suite_runs') or {}).get(base_id) if base_id else None
                if base_id is not None:
                    if not self._harder_run_is_complete(
                        base_rec, fixture, comparison_role='harder_practice_baseline',
                        require_verified_digest=require_digest,
                    ):
                        self.session['phase'] = 'blocked'
                        self.session['failure_code'] = 'invalid-suite-run-ledger'
                        self.session['message'] = 'Saved harder practice baseline is incomplete or failed verification; resume refused.'
                        self._save_session()
                        raise Refused(self.session['message'])
                saved_choice = hp.get('choice')
                if saved_choice is not None and not harder_practice.is_valid_saved_choice(saved_choice):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'invalid-saved-choice'
                    self.session['message'] = 'Saved strategy choice is missing verified Argos selection metadata; resume refused with no retest.'
                    self._save_session()
                    raise Refused(self.session['message'])
                retest_id = hp.get('retest_run_id')
                if hp.get('retest_reserved') or retest_id is not None:
                    if saved_choice is None or not base_rec or not retest_id:
                        self.session['phase'] = 'blocked'
                        self.session['failure_code'] = 'incomplete-retest'
                        self.session['message'] = 'Interrupted retest lacks a valid baseline, Argos choice, or run record; resume refused with no comparison.'
                        self._save_session()
                        raise Refused(self.session['message'])
                    retest_rec = (self.session.get('suite_runs') or {}).get(retest_id)
                    if not self._harder_run_prefix_valid(
                        retest_rec, fixture, comparison_role='harder_practice_retest',
                        strategy=harder_practice.STRATEGIES_BY_ID[saved_choice['id']],
                        require_verified_digest=require_digest,
                        allow_statuses=('partial', 'interrupted', 'completed'),
                    ):
                        self.session['phase'] = 'blocked'
                        self.session['failure_code'] = 'incomplete-retest'
                        self.session['message'] = 'Saved retest record is corrupt or inconsistent; resume refused with no comparison.'
                        self._save_session()
                        raise Refused(self.session['message'])
                    for key in ('suite_sha256', 'task_ids', 'model_identity', 'config_fingerprint',
                                'instructions_sha256', 'harder_practice_code_sha256',
                                'auto_climb_code_sha256', 'runner_type'):
                        if base_rec.get(key) != retest_rec.get(key):
                            self.session['phase'] = 'blocked'
                            self.session['failure_code'] = 'evidence-mismatch'
                            self.session['message'] = 'Baseline and interrupted retest records do not match; resume refused.'
                            self._save_session()
                            raise Refused(self.session['message'])
                    self.session['message'] = 'Continuing interrupted harder practice retest from saved progress…'
                elif saved_choice is not None:
                    # Do not skip the owner preview countdown on resume before retest is approved.
                    self.session['message'] = 'Resuming harder practice preview…'
                else:
                    self.session['message'] = 'Resuming harder practice…'
            else:
                self.session['message'] = 'Resuming Auto Climb…'

            self.worker = None
            self.pause_event.clear()
            self.cancel_event.clear()
            self.skip_event.clear()
            self.try_now_event.clear()
            self.stop_event.clear()

            self.session['phase'] = 'assess'
            self._save_session()
            evolution_recorder.observe_auto_climb(
                self.home, self.session, owner_action='resume', now=self.time_fn)

            self.startup.lab_active = True
            target = self._run_harder_practice_session if mode == MODE_HARDER_PRACTICE else self._run_session
            name = 'auto-climb-harder-practice' if mode == MODE_HARDER_PRACTICE else 'auto-climb-coordinator'
            self.worker = threading.Thread(target=target, daemon=True, name=name)
            self.worker.start()
            return self.snapshot()

    def stop(self):
        """Stop Auto Climb cleanly, restoring any in-flight mutation."""
        worker = None
        with self.lock:
            if self.session and self.session.get('phase') == 'undoing':
                raise Refused('Undo is finishing its model transaction; wait for it to complete')
            if not self.session or self.session.get('phase') in ('idle', 'stopped'):
                return self.snapshot()
            self.stop_event.set()
            self.cancel_event.set()
            self.current_action_id = None
            worker = self.worker

        if worker is not None and worker.is_alive():
            worker.join(timeout=5.0)

        with self.lock:
            if worker is not None and worker.is_alive():
                raise Refused('Previous Auto Climb worker is still terminating')
            self.worker = None

            # If mutation in flight, safely restore and propagate failure
            mutation = self.session.get('mutation')
            self._last_restore_info = None
            if mutation:
                try:
                    if mutation.get('kind') == 'model':
                        self._run_model_restore()
                    else:
                        self._restore_instruction(mutation.get('raw_before', ''), mutation.get('expected_after', ''))
                except Exception as exc:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'restore-failed'
                    self.session['message'] = f'Restoration failed during stop: {exc}'
                    self._save_session()
                    evolution_recorder.observe_auto_climb(
                        self.home, self.session, owner_action='stop',
                        restore_info=self._last_restore_info or {'status': 'failed', 'reason': 'restore-failed'},
                        now=self.time_fn)
                    return self.snapshot()

            self.session['phase'] = 'stopped'
            if (self.session.get('mode') == MODE_HARDER_PRACTICE
                    and (self.session.get('harder_practice') or {}).get('retest_reserved')
                    and not (self.session.get('harder_practice') or {}).get('comparison')):
                self.session['stopping_reason'] = (
                    'Harder practice stopped during retest. Attempt ended incomplete with no paired comparison.'
                )
                self.session['message'] = self.session['stopping_reason']
            else:
                self.session['stopping_reason'] = 'Stopped by owner'
                self.session['message'] = 'Auto Climb stopped.'
            self.startup.lab_active = False
            self._save_session()
            evolution_recorder.observe_auto_climb(
                self.home, self.session, owner_action='stop',
                restore_info=self._last_restore_info if mutation else None,
                now=self.time_fn)
            return self.snapshot()

    def undo(self):
        """Revert all kept changes from this session back to the initial baseline, protecting owner edits."""
        worker = None
        with self.lock:
            if not self.session:
                raise Refused('No Auto Climb session to undo')
            phase = self.session.get('phase')
            worker = self.worker
            if worker is not None and worker.is_alive() and phase not in (
                    'options-exhausted', 'plateau', 'budget-exhausted', 'stopped', 'paused', 'blocked'):
                raise Refused('Cannot undo while Auto Climb is actively running')
        if worker is not None and worker.is_alive():
            worker.join(timeout=2)

        with self.startup.lock, self.lock:
            if not self.session:
                raise Refused('No Auto Climb session to undo')
            if ((self.worker is not None and self.worker.is_alive()) or
                    getattr(self.startup, 'lab_active', False)):
                raise Refused('Cannot undo while Auto Climb is actively running')
            initial_raw = self.session.get('initial_raw_before')
            current_kept = self.session.get('current_kept_raw', initial_raw)
            clean_initial = initial_raw.replace('\r\n', '\n') if isinstance(initial_raw, str) else ''
            clean_kept = current_kept.replace('\r\n', '\n') if isinstance(current_kept, str) else ''
            instruction_changed = bool(initial_raw is not None and clean_kept != clean_initial)

            initial_model = self.session.get('initial_model')
            active_model = self.session.get('active_model')
            initial_tag = initial_model.get('model') if isinstance(initial_model, dict) else None
            active_tag = active_model.get('model') if isinstance(active_model, dict) else None
            model_changed = bool(initial_tag and active_tag and initial_tag != active_tag)

            if not instruction_changed and not model_changed:
                raise Refused('No kept changes to undo')

            if instruction_changed:
                agents = agents_path(self.home)
                current = read_text(agents)
                clean_current = current.replace('\r\n', '\n') if isinstance(current, str) else ''
                if clean_current != clean_kept:
                    raise Refused('Workspace was modified since Auto Climb; Undo blocked to preserve owner edits.')
            # Keep the workload reserved, then release locks before a child
            # selector runs; that worker must acquire startup.lock to complete.
            self.startup.lab_active = True
            self.session['phase'] = 'undoing'
            self.session['message'] = 'Restoring the session starting point…'
            self.session['mutation'] = ({
                'kind': 'model', 'candidate_id': f'undo-model-{initial_tag}',
            } if model_changed else {
                'kind': 'instruction', 'raw_before': current_kept,
                'expected_after': initial_raw,
            })
            self._save_session()

        undo_restore_info = None
        try:
            if instruction_changed:
                expected_h = (hashlib.sha256(initial_raw.encode('utf-8')).hexdigest()
                              if isinstance(initial_raw, str) else None)
                write_text(agents, initial_raw)
                restored = read_text(agents)
                actual_h = (hashlib.sha256(restored.encode('utf-8')).hexdigest()
                            if isinstance(restored, str) else None)
                if (restored.replace('\r\n', '\n') if isinstance(restored, str) else '') != clean_initial:
                    undo_restore_info = {'status': 'failed', 'expected_hash': expected_h,
                                         'actual_hash': actual_h, 'reason': 'undo-byte-mismatch'}
                    raise ValueError('Undo could not be verified byte-for-byte')
                undo_restore_info = {
                    'status': 'verified' if (expected_h and actual_h and expected_h == actual_h) else 'unverified',
                    'expected_hash': expected_h, 'actual_hash': actual_h,
                }
                with self.lock:
                    self.session['current_kept_raw'] = initial_raw
                    self._save_session()
                if not model_changed:
                    self._restart_assistant()

            if model_changed:
                self._restore_kept_model(initial_tag)
                if not instruction_changed:
                    undo_restore_info = {'status': 'unverified', 'expected_hash': None,
                                         'actual_hash': None, 'reason': 'model-undo-no-file-hash'}

            with self.startup.lock, self.lock:
                if model_changed:
                    self.session['active_model'] = dict(initial_model)
                self.session.pop('mutation', None)
                self.session['phase'] = 'stopped'
                self.session['stopping_reason'] = 'Undone to initial baseline by owner.'
                self.session['message'] = self.session['stopping_reason']
                self.startup.lab_active = False
                self._save_session()
                evolution_recorder.observe_auto_climb(
                    self.home, self.session, owner_action='undo',
                    restore_info=undo_restore_info, now=self.time_fn)
                return self.snapshot()
        except Exception as exc:
            with self.lock:
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = 'restore-failed'
                self.session['message'] = f'Undo could not be verified; recovery is blocked: {exc}'
                self._save_session()
                evolution_recorder.observe_auto_climb(
                    self.home, self.session, owner_action='undo',
                    restore_info=undo_restore_info or {'status': 'failed', 'reason': 'undo-failed'},
                    now=self.time_fn)
            raise Refused('Undo could not be verified; recovery is blocked.') from exc

    def close(self):
        """Shutdown coordinator and wait for worker thread."""
        with self.lock:
            self.closed = True
            self.stop_event.set()
            self.cancel_event.set()
            worker = self.worker
        if worker and worker.is_alive():
            worker.join(timeout=5.0)
        with self.lock:
            self.worker = None

    # -------------------------------------------------------------------------
    # Execution Engine
    # -------------------------------------------------------------------------

    def _run_session(self):
        slice_start_time = self.clock()
        self._active_slice_start = slice_start_time
        try:
            if (self.session.get('starting_level') and
                    not self.session.get('practice_baseline_run_id')):
                # Older sessions did not persist suite run IDs. Re-establish the
                # kept-build baseline before allowing any new candidate to win.
                self.session.pop('practice_baseline', None)
                self.session['starting_level'] = None
                self.session['current_level'] = None
                self.session['message'] = 'Refreshing the baseline to create traceable saved run evidence…'
                self._save_session()

            # Sessions saved before tiers existed have no version and ran foundation/1.
            session_curriculum = self.session.get('curriculum_version') or FIRST_CURRICULUM
            if session_curriculum != self.curriculum_version:
                self._use_curriculum(session_curriculum)

            # 1. Assessment / Baseline check
            while not self.session.get('starting_level'):
                self.session['phase'] = 'assess'
                self.session['message'] = (
                    'Assessing your AI’s current baseline on foundation challenges…'
                    if self.curriculum_version == FIRST_CURRICULUM else
                    'Your AI passed every foundation challenge. Assessing it on harder challenges…')
                self._save_session()

                # Repeat a perfect run before believing it; the first imperfect run becomes the baseline.
                perfect_run_ids = []
                for attempt in range(SATURATION_RUNS):
                    if attempt:
                        self.session['message'] = (
                            f'Your AI passed every practice challenge ({attempt} of {SATURATION_RUNS} runs). '
                            f'Repeating the practice set to confirm it is not a lucky run…')
                        self._save_session()
                    practice_baseline = self._run_task_suite(
                        'baseline', self.practice_tasks, 'practice', slice_start_time=slice_start_time,
                        comparison_role='practice_baseline')
                    if self._should_stop() or self.session.get('phase') == 'budget-exhausted':
                        return
                    passed_practice = sum(1 for r in practice_baseline if r['passed'])
                    if not practice_baseline or passed_practice < len(practice_baseline):
                        break
                    perfect_run_ids.append(self.latest_suite_run_id)

                if len(perfect_run_ids) == SATURATION_RUNS:
                    harder = self._next_curriculum()
                    self.session.setdefault('saturated_curricula', []).append({
                        'curriculum_version': self.curriculum_version,
                        'practice_passed': passed_practice,
                        'practice_total': len(practice_baseline),
                        'run_id': self.latest_suite_run_id,
                        'perfect_run_ids': perfect_run_ids,
                    })
                    if harder is not None:
                        self._use_curriculum(harder)
                        self.session['curriculum_version'] = harder
                        self._save_session()
                        continue
                    # No candidate can beat a perfect score; experiments here would only spend time.
                    self.session['phase'] = 'options-exhausted'
                    self.session['stopping_reason'] = (
                        f'Practice saturated: the kept build passed every practice challenge '
                        f'({passed_practice}/{len(practice_baseline)}) in {SATURATION_RUNS} runs in a row at the '
                        f'hardest level, so no change can '
                        f'show a gain. Nothing was changed.')
                    self.session['message'] = self.session['stopping_reason']
                    self._save_session()
                    return

                baseline_level = {
                    'practice_passed': passed_practice,
                    'practice_total': len(practice_baseline),
                    'validation_passed': 0,
                    'validation_total': 0,
                    'label': f'{passed_practice}/{len(practice_baseline)} practice',
                }
                if perfect_run_ids:
                    # Earlier perfect runs of this tier stay in the suite-run records as evidence.
                    baseline_level['perfect_runs_before'] = len(perfect_run_ids)
                self.session['starting_level'] = baseline_level
                self.session['current_level'] = baseline_level
                self.session['practice_baseline'] = practice_baseline
                self.session['practice_baseline_run_id'] = self.latest_suite_run_id
                self._save_session()

            # Main experiment loop
            while not self._should_stop() and self.session.get('phase') not in (
                    'budget-exhausted', 'blocked', 'options-exhausted', 'plateau', 'stopped'):
                # Check budgets before selecting candidate
                if self._check_budget_exhaustion(slice_start_time, before_candidate=True):
                    break

                # 2. Select next candidate
                candidate = self._select_next_candidate()
                if candidate is None:
                    # Differentiate plateau vs options exhausted
                    if self.session.get('experiments_since_last_gain', 0) >= 3:
                        self.session['phase'] = 'plateau'
                        self.session['stopping_reason'] = ('No repeatable gain on the bundled practice tasks in three '
                                                           'completed experiments; this does not measure owner-task improvement.')
                    else:
                        self.session['phase'] = 'options-exhausted'
                        self.session['stopping_reason'] = ('Practice options exhausted. No owner-task improvement was '
                                                           'measured; passing practice candidates were restored.')
                    self.session['message'] = self.session['stopping_reason']
                    self._save_session()
                    break

                # 3. Propose candidate and Countdown
                action_id = str(uuid.uuid4())
                with self.lock:
                    self.current_action_id = action_id
                    self.countdown_deadline = self.clock() + 30.0
                    self.session['phase'] = 'countdown'
                    self.session['proposal'] = candidate
                    self.session['message'] = f'Suggested next improvement: {candidate["title"]}'
                    self._save_session()
                    evolution_recorder.observe_auto_climb(
                        self.home, self.session, event='proposal', now=self.time_fn)

                countdown_result = self._await_countdown(action_id)

                if countdown_result == 'stopped':
                    break
                if countdown_result == 'paused':
                    break
                if countdown_result == 'skipped':
                    self.session.setdefault('completed_candidates', []).append(candidate['id'])
                    skipped_entry = {
                        'candidate': candidate,
                        'verdict': 'skipped',
                        'reason': 'Skipped by owner during 30-second preview.',
                        'timestamp': datetime.now(timezone.utc).isoformat(),
                    }
                    self.session['history'].append(skipped_entry)
                    self._save_session()
                    evolution_recorder.observe_auto_climb(
                        self.home, self.session, event='history',
                        history_item=skipped_entry, now=self.time_fn)
                    continue

                # 4. Countdown passed or Try Now clicked -> Reserve experiment slot durably!
                budgets = self.session.setdefault('budgets_used', {})
                budgets['completed_experiments'] = budgets.get('completed_experiments', 0) + 1
                self._save_session()

                # Execute experiment!
                self._execute_experiment(candidate, slice_start_time)

                # Check plateau policy after experiment
                if self.session.get('experiments_since_last_gain', 0) >= 3:
                    remaining = self._select_next_candidate()
                    if remaining is None:
                        self.session['phase'] = 'plateau'
                        self.session['stopping_reason'] = ('No repeatable gain on the bundled practice tasks in three '
                                                           'completed experiments; this does not measure owner-task improvement.')
                        self.session['message'] = self.session['stopping_reason']
                        self._save_session()
                        break

        except Exception as error:
            # Preserve the cause privately without putting paths/configuration
            # into the public coordinator message.
            from .private_files import private_log
            try:
                root = storage.safe_local(self.home / '.local/state/argos-live')
                root.mkdir(mode=0o700, parents=True, exist_ok=True)
                with private_log(root / 'auto-climb-failure.log') as log:
                    log.write(traceback.format_exc().encode()[-65536:])
            except (OSError, ValueError):
                pass
            with self.lock:
                if self.session.get('failure_code') in ('restore-failed', 'owner-edit-conflict', 'corrupt-inventory'):
                    return
                mutation = self.session.get('mutation')
                self._last_restore_info = None
                if mutation:
                    try:
                        if mutation.get('kind') == 'model':
                            self._run_model_restore()
                        else:
                            self._restore_instruction(mutation.get('raw_before', ''), mutation.get('expected_after', ''))
                    except Exception as cleanup_err:
                        self.session['phase'] = 'blocked'
                        self.session['failure_code'] = 'restore-failed'
                        self.session['message'] = f'Restoration failed after error: {cleanup_err}'
                        self._save_session()
                        evolution_recorder.observe_auto_climb(
                            self.home, self.session, event='restore_failed',
                            restore_info=self._last_restore_info or {'status': 'failed', 'reason': 'restore-failed'},
                            now=self.time_fn)
                        return
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = error.code if isinstance(error, TrialTurnError) else 'coordinator-error'
                self.session['message'] = ('The assistant could not finish a test answer. No gain was accepted. '
                                           'The previous kept build was restored.' if mutation else
                                           'The climb could not finish its checks. No gain was accepted.')
                failed_entry = None
                if self.session.get('proposal'):
                    failed_entry = {
                        'candidate': self.session['proposal'], 'verdict': 'failed',
                        'reason': self.session['message'],
                        'timestamp': datetime.now(timezone.utc).isoformat(),
                    }
                    self.session.setdefault('history', []).append(failed_entry)
                self._save_session()
                if failed_entry is not None:
                    evolution_recorder.observe_auto_climb(
                        self.home, self.session, event='history',
                        history_item=failed_entry,
                        restore_info=self._last_restore_info if mutation else None,
                        now=self.time_fn)
        finally:
            with self.lock:
                # Accumulate elapsed slice duration
                elapsed = max(0, int(self.clock() - slice_start_time))
                budgets = self.session.setdefault('budgets_used', {})
                budgets['duration_seconds'] = budgets.get('duration_seconds', 0) + elapsed
                self._save_session()
                if self.child_worker is not None and self.child_worker.is_alive():
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'child-worker-stuck'
                    self.session['message'] = 'A delegated model operation did not stop safely. The workload remains reserved for recovery.'
                    self._save_session()
                else:
                    self.startup.lab_active = False
                self._active_slice_start = None

    def _should_stop(self):
        return self.closed or self.stop_event.is_set() or self.pause_event.is_set()

    def _await_countdown(self, action_id):
        """Run countdown loop on server. Returns 'proceed', 'try-now', 'skipped', 'paused', or 'stopped'."""
        self.try_now_event.clear()
        self.skip_event.clear()

        while self.clock() < self.countdown_deadline:
            if self._should_stop():
                return 'stopped' if self.stop_event.is_set() else 'paused'
            if self.skip_event.is_set():
                return 'skipped'
            if self.try_now_event.is_set():
                return 'try-now'
            self.sleep_fn(0.1)

        if self._should_stop():
            return 'stopped' if self.stop_event.is_set() else 'paused'
        return 'proceed'

    def _check_budget_exhaustion(self, slice_start_time, *, before_candidate=False):
        envelope = self.session.get('approved_envelope', DEFAULT_ENVELOPE)
        budgets = self.session.get('budgets_used', {})
        current_slice = int(self.clock() - slice_start_time)
        total_duration = budgets.get('duration_seconds', 0) + current_slice

        # Slots are reserved before execution. Permit the final reserved attempt
        # to finish; enforce the attempt cap before choosing the next candidate.
        if before_candidate and budgets.get('completed_experiments', 0) >= envelope.get('max_experiments', 6):
            self.session['phase'] = 'budget-exhausted'
            self.session['stopping_reason'] = f'Session limit reached: {envelope.get("max_experiments")} attempts used.'
            self.session['message'] = self.session['stopping_reason']
            self._save_session()
            return True

        if total_duration >= envelope.get('max_duration_seconds', 3600):
            self.session['phase'] = 'budget-exhausted'
            self.session['stopping_reason'] = f'Session time budget reached ({envelope.get("max_duration_seconds") // 60} minutes).'
            self.session['message'] = self.session['stopping_reason']
            self._save_session()
            return True

        return False

    def _remaining_duration(self, slice_start_time):
        envelope = self.session.get('approved_envelope', DEFAULT_ENVELOPE)
        budgets = self.session.get('budgets_used', {})
        elapsed = max(0, self.clock() - slice_start_time)
        return max(0.0, envelope.get('max_duration_seconds', 3600) -
                   budgets.get('duration_seconds', 0) - elapsed)

    def _use_curriculum(self, version):
        """Point practice and validation at one curriculum tier; unknown versions are refused."""
        for tier in self.curricula:
            if tier['version'] == version:
                self.curriculum_version = version
                self.practice_tasks = tier['practice']
                self.validation_tasks = tier['validation']
                self.validation_partitions = tier['partitions']
                return tier
        raise Refused(f'Unknown curriculum {version}')

    def _next_curriculum(self):
        versions = [tier['version'] for tier in self.curricula]
        index = versions.index(self.curriculum_version)
        return versions[index + 1] if index + 1 < len(versions) else None

    def _select_next_candidate(self):
        completed = set(self.session.get('completed_candidates', []))
        # A kept/owner-existing instruction is part of the starting build, not
        # a new candidate. Never append its managed block a second time.
        existing = read_text(agents_path(self.home)) or ''
        completed.update(c['id'] for c in self.candidate_pool
                         if c.get('kind') == 'instruction' and
                         'argos-trial:' + c.get('change_id', c['id']) + ' ' in existing)

        # Prefer the cheapest reviewed intervention when all observed misses
        # have the same precise cause. Any synthetic-suite gain stays practice-only.
        misses = [r for r in self.session.get('practice_baseline', []) if not r.get('passed')]
        quote_only = len(misses) >= 2 and all(
            r.get('kind') == 'answer' and r.get('checks', {}).get('exact_quote') is False and
            r.get('checks', {}).get('answer_present') is True and
            r.get('checks', {}).get('answer_first') is True for r in misses)
        if quote_only:
            for candidate in self.candidate_pool:
                if candidate['id'] == 'quote-evidence' and candidate['id'] not in completed:
                    return dict(candidate, rationale='The answers were correct, but supporting quotes were missing. '
                                'Try the reviewed source-quote instruction before changing models.')

        # The exact-format rule can only be measured by format challenges. Offer it first when
        # at least two of them had the right value wrapped in extra text, and never on a tier without them.
        has_format = any(t.get('kind') == 'format'
                         for t in (getattr(self, 'practice_tasks', None) or {}).get('tasks', ()))
        if not has_format:
            completed.add('exact-format')
        format_only = len(misses) >= 2 and all(
            r.get('kind') == 'format' and r.get('checks', {}).get('correct_value') is True and
            r.get('checks', {}).get('exact_format') is False for r in misses)
        if format_only:
            for candidate in self.candidate_pool:
                if candidate['id'] == 'exact-format' and candidate['id'] not in completed:
                    return dict(candidate, rationale='The values were right, but extra text broke the requested '
                                'answer format. Try the reviewed exact-format instruction first.')

        # Model changes need a task-based reason. Hardware fit by itself does
        # not put a model into the autonomous campaign; callers must explicitly
        # inject a recommender for a scoped and justified model trial.
        if self.model_recommender:
            envelope = self.session.get('approved_envelope', DEFAULT_ENVELOPE)
            budgets = self.session.get('budgets_used', {})
            options = {'envelope': envelope, 'budgets': budgets}
            if self.model_recommender is recommend_hardware_model:
                options['excluded_candidates'] = completed
            rec = self.model_recommender(self.home, **options)
            if rec and rec['id'] not in completed:
                return rec

        for cand in self.candidate_pool:
            if cand['id'] not in completed:
                return cand
        return None

    def _execute_experiment(self, candidate, slice_start_time):
        """Reversibly stage candidate, retest, validate on fresh partitions, and Keep or Restore."""
        self._last_restore_info = None
        kind = candidate.get('kind', 'instruction')
        raw_before = read_text(agents_path(self.home)) or ''
        prev_model = self.session.get('active_model', {}).get('model', starter.TAG)

        # 0. If model requires download, perform acquisition first
        if kind == 'model' and candidate.get('needs_download'):
            if candidate.get('storage_needed'):
                self.session.setdefault('completed_candidates', []).append(candidate['id'])
                entry = {
                    'experiment_index': self.session.get('budgets_used', {}).get('completed_experiments', 0),
                    'candidate': candidate,
                    'verdict': 'skipped',
                    'reason': 'Choose model storage before downloading a model.',
                    'timestamp': datetime.now(timezone.utc).isoformat(),
                }
                self.session.setdefault('history', []).append(entry)
                self._save_session()
                evolution_recorder.observe_auto_climb(
                    self.home, self.session, event='history', history_item=entry, now=self.time_fn)
                return

            self.session['phase'] = 'acquire'
            self.session['message'] = f'Downloading {candidate["title"]} ({candidate["cost"]})…'
            self._save_session()

            dl_ok = self._run_model_download(candidate)
            if not dl_ok:
                self.session.setdefault('completed_candidates', []).append(candidate['id'])
                entry = {
                    'experiment_index': self.session.get('budgets_used', {}).get('completed_experiments', 0),
                    'candidate': candidate,
                    'verdict': 'failed',
                    'reason': f'Download failed for {candidate["tag"]}. ' + self.session.get('download_failure', 'No model change was made.'),
                    'timestamp': datetime.now(timezone.utc).isoformat(),
                }
                self.session.setdefault('history', []).append(entry)
                self._save_session()
                evolution_recorder.observe_auto_climb(
                    self.home, self.session, event='history', history_item=entry, now=self.time_fn)
                return

        fp_before = fingerprint(self.home)
        change_id = candidate.get('change_id')
        raw_after = staged(raw_before, change_id) if change_id else raw_before

        fresh = self._get_fresh_partitions(2)
        if fresh is None or len(fresh) < 2:
            self.session['phase'] = 'options-exhausted'
            self.session['stopping_reason'] = 'Fresh validation inventory exhausted; automatic promotion paused.'
            self.session['message'] = self.session['stopping_reason']
            self._save_session()
            return

        p1, p2 = fresh[0], fresh[1]

        # Reserve and record both partitions as consumed globally BEFORE running any turns
        self._consume_partitions([p1['id'], p2['id']],
                                 session_id=self.session['session_id'],
                                 candidate_id=candidate['id'],
                                 reason='reserved-before-baseline')

        self.session['phase'] = 'assess'
        self.session['message'] = 'Checking the current kept build before trying this change...'
        run_refs = {
            'kept_practice_baseline': self.session.get('practice_baseline_run_id'),
            'fresh_validation_baselines': {},
            'candidate_practice': None,
            'candidate_validation': {},
        }
        self.session['active_experiment'] = {'candidate_id': candidate['id'], 'run_ids': run_refs}
        self._save_session()
        p_baselines = self.session.setdefault('partition_baselines', {})
        p1_baseline = self._run_task_suite(
            'baseline', p1, f'kept-{p1["id"]}', slice_start_time=slice_start_time,
            candidate_id=candidate['id'], comparison_role='validation_baseline:' + p1['id'])
        if self._should_stop() or self.session.get('phase') == 'budget-exhausted':
            return
        run_refs['fresh_validation_baselines'][p1['id']] = self.latest_suite_run_id
        self.session.setdefault('partition_baseline_run_ids', {})[p1['id']] = self.latest_suite_run_id
        self._save_session()
        p2_baseline = self._run_task_suite(
            'baseline', p2, f'kept-{p2["id"]}', slice_start_time=slice_start_time,
            candidate_id=candidate['id'], comparison_role='validation_baseline:' + p2['id'])
        if self._should_stop() or self.session.get('phase') == 'budget-exhausted':
            return
        run_refs['fresh_validation_baselines'][p2['id']] = self.latest_suite_run_id
        self.session.setdefault('partition_baseline_run_ids', {})[p2['id']] = self.latest_suite_run_id
        p_baselines[p1['id']] = p1_baseline
        p_baselines[p2['id']] = p2_baseline
        self._save_session()

        # 1. Journal mutation before write
        self.session['phase'] = 'stage'
        self.session['message'] = f'Staging: {candidate["title"]}…'
        self.session['mutation'] = {
            'kind': kind,
            'raw_before': raw_before,
            'expected_after': raw_after,
            'fingerprint': fp_before,
            'candidate_id': candidate['id'],
            'staged_at': datetime.now(timezone.utc).isoformat(),
        }
        self._save_session()
        evolution_recorder.observe_auto_climb(
            self.home, self.session, event='setup',
            before_hash=(hashlib.sha256(raw_before.encode('utf-8')).hexdigest()
                         if kind == 'instruction' and isinstance(raw_before, str) else None),
            after_hash=(hashlib.sha256(raw_after.encode('utf-8')).hexdigest()
                        if kind == 'instruction' and isinstance(raw_after, str) else None),
            now=self.time_fn)

        if kind == 'instruction':
            write_text(agents_path(self.home), raw_after)
            self._restart_assistant()
        elif kind == 'model':
            switch_ok = self._run_model_switch(candidate['tag'])
            if not switch_ok:
                self._run_model_restore()
                self.session.setdefault('completed_candidates', []).append(candidate['id'])
                entry = {
                    'experiment_index': self.session.get('budgets_used', {}).get('completed_experiments', 0),
                    'candidate': candidate,
                    'verdict': 'failed',
                    'reason': f'Assistant model switch to {candidate["tag"]} failed; restored previous model {prev_model}.',
                    'evidence_run_ids': run_refs,
                    'timestamp': datetime.now(timezone.utc).isoformat(),
                }
                self.session.setdefault('history', []).append(entry)
                self.session.pop('active_experiment', None)
                self._save_session()
                evolution_recorder.observe_auto_climb(
                    self.home, self.session, event='history',
                    history_item=entry, restore_info=self._last_restore_info, now=self.time_fn)
                return

        # 2. Retest practice challenges
        self.session['phase'] = 'retest'
        self.session['message'] = f'Evaluating {candidate["title"]} on practice challenges…'
        self._save_session()

        practice_retest = self._run_task_suite(
            'practice', self.practice_tasks, candidate['title'], slice_start_time=slice_start_time,
            candidate_id=candidate['id'], comparison_role='candidate_practice')
        run_refs['candidate_practice'] = self.latest_suite_run_id
        self._save_session()
        if self._should_stop() or self.session.get('phase') == 'budget-exhausted':
            try:
                if kind == 'instruction':
                    self._restore_instruction(raw_before, raw_after)
                elif kind == 'model':
                    self._run_model_restore()
            except Exception as exc:
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = 'restore-failed'
                self.session['message'] = f'Restoration failed: {exc}'
                self._save_session()
                evolution_recorder.observe_auto_climb(
                    self.home, self.session, event='restore_failed',
                    restore_info=self._last_restore_info or {'status': 'failed', 'reason': 'restore-failed'},
                    now=self.time_fn)
                raise
            return

        # Compare against REBASED practice baseline (current kept build)
        practice_comp = assistant_trial.compare(self.session['practice_baseline'], practice_retest)
        practice_improved = len(practice_comp['gains']) >= 2 and not practice_comp['regressions']

        validation_comp = None
        verdict = 'restored'
        decision_reason = ''

        if practice_improved:
            # 3. Independent Fresh Held-Out Validation!
            self.session['phase'] = 'validate'
            self.session['message'] = 'Practice showed gains. Verifying on fresh independent validation partition…'
            self._save_session()

            val1_retest = self._run_task_suite(
                'validation', p1, candidate['title'], slice_start_time=slice_start_time,
                candidate_id=candidate['id'], comparison_role='candidate_validation:' + p1['id'])
            run_refs['candidate_validation'][p1['id']] = self.latest_suite_run_id
            self._save_session()
            if self._should_stop() or self.session.get('phase') == 'budget-exhausted':
                try:
                    if kind == 'instruction':
                        self._restore_instruction(raw_before, raw_after)
                    elif kind == 'model':
                        self._run_model_restore()
                except Exception as exc:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'restore-failed'
                    self.session['message'] = f'Restoration failed: {exc}'
                    self._save_session()
                    evolution_recorder.observe_auto_climb(
                        self.home, self.session, event='restore_failed',
                        restore_info=self._last_restore_info or {'status': 'failed', 'reason': 'restore-failed'},
                        now=self.time_fn)
                    raise
                return

            comp1 = assistant_trial.compare(p1_baseline, val1_retest)
            val1_improved = len(comp1['gains']) >= 1 and not comp1['regressions']

            if not val1_improved:
                verdict = 'restored'
                decision_reason = 'Practice showed potential gains, but fresh validation partition 1 did not confirm generalization.'
                validation_comp = comp1
            else:
                # 4. Confirmation on a SECOND disjoint fresh partition!
                val2_retest = self._run_task_suite(
                    'validation', p2, candidate['title'], slice_start_time=slice_start_time,
                    candidate_id=candidate['id'], comparison_role='candidate_validation:' + p2['id'])
                run_refs['candidate_validation'][p2['id']] = self.latest_suite_run_id
                self._save_session()
                if self._should_stop() or self.session.get('phase') == 'budget-exhausted':
                    try:
                        if kind == 'instruction':
                            self._restore_instruction(raw_before, raw_after)
                        elif kind == 'model':
                            self._run_model_restore()
                    except Exception as exc:
                        self.session['phase'] = 'blocked'
                        self.session['failure_code'] = 'restore-failed'
                        self.session['message'] = f'Restoration failed: {exc}'
                        self._save_session()
                        evolution_recorder.observe_auto_climb(
                            self.home, self.session, event='restore_failed',
                            restore_info=self._last_restore_info or {'status': 'failed', 'reason': 'restore-failed'},
                            now=self.time_fn)
                        raise
                    return

                comp2 = assistant_trial.compare(p2_baseline, val2_retest)
                val2_improved = len(comp2['gains']) >= 1 and not comp2['regressions']

                if val2_improved:
                    verdict = 'kept'
                    decision_reason = 'Confirmed gain on both disjoint fresh validation partitions.'
                    validation_comp = comp2
                else:
                    verdict = 'restored'
                    decision_reason = 'Validation partition 1 showed gains, but disjoint confirmation partition did not confirm.'
                    validation_comp = comp2
        else:
            verdict = 'restored'
            decision_reason = (f'Practice challenges did not meet win threshold ({len(practice_comp["gains"])} gains, '
                               f'{len(practice_comp["regressions"])} regressions; needs ≥2 gains, 0 regressions).')

        if verdict == 'kept':
            if not self._suite_run_evidence_matches(run_refs, candidate['id'], (p1['id'], p2['id'])):
                verdict = 'restored'
                decision_reason = ('The measured improvement lacked complete, correctly matched saved run records; '
                                   'the candidate was restored.')

        # Auto Climb's bundled suites are synthetic practice, not an owner-task
        # measure. Preserve the diagnostic result, but never promote a prompt
        # or model change into everyday Argos on that evidence alone.
        if verdict == 'kept':
            verdict = 'practice-only'
            decision_reason = (
                'Practice and held-out tasks improved, but they do not measure an owner-selected task. '
                'The candidate was restored; no everyday instruction or model change was kept.')

        # 5. Keep or Restore
        self.session['phase'] = 'keep-or-restore'
        self.session['message'] = f'Decision: {verdict.upper()} ({decision_reason})'
        self._save_session()

        try:
            if kind == 'instruction':
                self._restore_instruction(raw_before, raw_after)
            elif kind == 'model':
                self._run_model_restore()
        except Exception as exc:
            self.session['phase'] = 'blocked'
            self.session['failure_code'] = 'restore-failed'
            self.session['message'] = f'Restoration failed: {exc}'
            self._save_session()
            evolution_recorder.observe_auto_climb(
                self.home, self.session, event='restore_failed',
                restore_info=self._last_restore_info or {'status': 'failed', 'reason': 'restore-failed'},
                now=self.time_fn)
            raise
        if verdict != 'practice-only':
            self.session['experiments_since_last_gain'] = self.session.get('experiments_since_last_gain', 0) + 1

        # Record experiment record in session history
        budgets = self.session.setdefault('budgets_used', {})
        self.session.setdefault('completed_candidates', []).append(candidate['id'])
        history_entry = {
            'experiment_index': budgets.get('completed_experiments', 0),
            'candidate': candidate,
            'verdict': verdict,
            'reason': decision_reason,
            'practice_comparison': {
                'gains': practice_comp.get('gains', []),
                'regressions': practice_comp.get('regressions', []),
                'totals': practice_comp.get('totals', {}),
            },
            'validation_comparison': {
                'gains': validation_comp.get('gains', []) if validation_comp else [],
                'regressions': validation_comp.get('regressions', []) if validation_comp else [],
                'totals': validation_comp.get('totals', {}) if validation_comp else {},
            } if validation_comp else None,
            'evidence_run_ids': run_refs,
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }
        self.session.setdefault('history', []).append(history_entry)
        self.session.pop('active_experiment', None)
        self._save_session()
        evolution_recorder.observe_auto_climb(
            self.home, self.session, event='history',
            history_item=history_entry, restore_info=self._last_restore_info, now=self.time_fn)

    def _restore_instruction(self, raw_before, raw_after):
        """Guarded restoration checking for owner edits."""
        self._last_restore_info = None
        agents = agents_path(self.home)
        expected_h = (hashlib.sha256(raw_before.encode('utf-8')).hexdigest()
                      if isinstance(raw_before, str) else None)
        if not agents.exists():
            self._last_restore_info = {'status': 'unverified', 'expected_hash': expected_h,
                                       'actual_hash': None, 'reason': 'agents-file-missing'}
            return
        current = read_text(agents)
        clean_current = current.replace('\r\n', '\n') if isinstance(current, str) else ''
        clean_after = raw_after.replace('\r\n', '\n') if isinstance(raw_after, str) else ''
        clean_before = raw_before.replace('\r\n', '\n') if isinstance(raw_before, str) else ''

        if clean_current == clean_after:
            write_text(agents, raw_before)
            restored = read_text(agents)
            actual_h = (hashlib.sha256(restored.encode('utf-8')).hexdigest()
                        if isinstance(restored, str) else None)
            if (restored.replace('\r\n', '\n') if isinstance(restored, str) else '') != clean_before:
                self._last_restore_info = {'status': 'failed', 'expected_hash': expected_h,
                                           'actual_hash': actual_h, 'reason': 'byte-verification-mismatch'}
                raise ValueError('Restoration could not be verified byte-for-byte')
            self._last_restore_info = {
                'status': 'verified' if (expected_h and actual_h and expected_h == actual_h) else 'unverified',
                'expected_hash': expected_h, 'actual_hash': actual_h,
            }
            self.session.pop('mutation', None)
            self._restart_assistant()
        elif clean_current == clean_before:
            actual_h = (hashlib.sha256(current.encode('utf-8')).hexdigest()
                        if isinstance(current, str) else None)
            self._last_restore_info = {
                'status': 'verified' if (expected_h and actual_h and expected_h == actual_h) else 'unverified',
                'expected_hash': expected_h, 'actual_hash': actual_h,
            }
            self.session.pop('mutation', None)
        else:
            # Owner edit detected! DO NOT overwrite!
            actual_h = (hashlib.sha256(current.encode('utf-8')).hexdigest()
                        if isinstance(current, str) else None)
            self._last_restore_info = {'status': 'failed', 'expected_hash': expected_h,
                                       'actual_hash': actual_h, 'reason': 'owner-edit-conflict'}
            self.session['phase'] = 'blocked'
            self.session['failure_code'] = 'owner-edit-conflict'
            self.session['message'] = 'Owner edit detected during experiment; preserved without overwriting. Session blocked.'
            self._save_session()
            evolution_recorder.observe_auto_climb(
                self.home, self.session, event='restore_failed',
                restore_info=self._last_restore_info, now=self.time_fn)
            raise Refused('Owner edit detected during experiment; preserved without overwriting.')

    def _settle_child(self, worker, cancel_fn=None, timeout=300.0):
        """Wait for child worker thread within timeout; cancel and join if overdue."""
        if worker is None:
            return True
        self.child_worker = worker
        deadline = time.monotonic() + max(0, timeout)
        interrupted = False
        while worker.is_alive():
            if self._should_stop():
                interrupted = True
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            worker.join(timeout=min(.1, remaining))
        if worker.is_alive():
            if cancel_fn:
                try:
                    cancel_fn()
                except Exception:
                    pass
            worker.join(timeout=5.0)
            if worker.is_alive():
                raise RuntimeError('Child worker thread timed out and could not be terminated')
            self.child_worker = None
            if interrupted:
                return False
            raise RuntimeError('Child worker thread timed out and was cancelled')
        self.child_worker = None
        return not interrupted

    def _run_model_download(self, candidate):
        self.session.pop('download_failure', None)
        tag = candidate['tag']
        download_bytes = candidate.get('download_bytes', 0)
        budgets = self.session.setdefault('budgets_used', {})

        # Always charge download attempts and bytes even on failure
        budgets['model_downloads'] = budgets.get('model_downloads', 0) + 1
        budgets['download_bytes'] = budgets.get('download_bytes', 0) + download_bytes
        self._save_session()

        if self.download_runner:
            try:
                ok = self.download_runner(tag)
                return bool(ok)
            except Exception:
                return False

        if self.downloads:
            try:
                # Retain lab_active throughout child delegation
                self.downloads.start(tag=tag, _delegated=True)
                if hasattr(self.downloads, 'worker') and self.downloads.worker:
                    cancel_fn = getattr(self.downloads, 'cancel', None)
                    remaining = self._remaining_duration(self._active_slice_start)
                    if remaining <= 0:
                        self._check_budget_exhaustion(self._active_slice_start)
                        cancel_fn() if cancel_fn else None
                        return False
                    settled = self._settle_child(self.downloads.worker, cancel_fn=cancel_fn,
                                                 timeout=min(300.0, remaining))
                    if not settled:
                        self.session['download_failure'] = 'Download stopped at the operation time limit; partial download retained. No model change was made.'
                        return False
                snap = self.downloads.snapshot()
                return snap.get('phase') == 'completed'
            except Exception:
                return False

        # Fail closed if downloader unavailable (never synthetic success)
        return False

    def _run_model_switch(self, tag):
        if self.model_switcher:
            ok = self.model_switcher(tag)
            if ok is not False:
                self._restart_assistant()
                if hasattr(self.runner, 'expected_model'):
                    self.runner.expected_model = tag
                return True
            return False

        if self.selection:
            try:
                self.selection.start(tag=tag, _delegated=True)
            except TypeError:
                self.selection.start(tag=tag)
            if hasattr(self.selection, 'worker') and self.selection.worker:
                cancel_fn = getattr(self.selection, 'cancel', None)
                remaining = self._remaining_duration(self._active_slice_start)
                if remaining <= 0:
                    self._check_budget_exhaustion(self._active_slice_start)
                    cancel_fn() if cancel_fn else None
                    return False
                if not self._settle_child(self.selection.worker, cancel_fn=cancel_fn,
                                          timeout=min(300.0, remaining)):
                    return False
            snap = self.selection.snapshot()
            if snap.get('phase') == 'completed':
                self._ensure_assistant_ready(expected_model=tag)
                if hasattr(self.runner, 'expected_model'):
                    self.runner.expected_model = tag
                return True
            return False

        # Use reviewed model_selection controller with journaled transactions
        sel = model_selection.Controller(self.startup)
        self.selection = sel
        sel.start(tag=tag, _delegated=True)
        if hasattr(sel, 'worker') and sel.worker:
            cancel_fn = getattr(sel, 'cancel', None)
            remaining = self._remaining_duration(self._active_slice_start)
            if remaining <= 0:
                self._check_budget_exhaustion(self._active_slice_start)
                cancel_fn() if cancel_fn else None
                return False
            if not self._settle_child(sel.worker, cancel_fn=cancel_fn,
                                      timeout=min(300.0, remaining)):
                return False
        snap = sel.snapshot()
        if snap.get('phase') == 'completed':
            self._ensure_assistant_ready(expected_model=tag)
            if hasattr(self.runner, 'expected_model'):
                self.runner.expected_model = tag
            return True
        return False

    def _run_model_restore(self):
        """Restore previous model; propagate errors and never swallow exceptions."""
        self._last_restore_info = {'status': 'unverified', 'expected_hash': None,
                                   'actual_hash': None, 'reason': 'model-restore-no-file-hash'}
        prev_model = self.session.get('active_model', {}).get('model', 'starter')
        if self.model_restorer:
            if self.model_restorer() is False:
                raise RuntimeError('Model restoration was rejected')
            self._ensure_assistant_ready(expected_model=prev_model)
            if hasattr(self.runner, 'expected_model') and prev_model:
                self.runner.expected_model = prev_model
            self.session.pop('mutation', None)
            return

        if self.selection:
            try:
                self.selection.start_restore(_delegated=True)
            except TypeError:
                self.selection.start_restore()
            if hasattr(self.selection, 'worker') and self.selection.worker:
                cancel_fn = getattr(self.selection, 'cancel', None)
                self._settle_child(self.selection.worker, cancel_fn=cancel_fn, timeout=300.0)
            snap = self.selection.snapshot()
            if snap.get('phase') != 'completed':
                if configured_model(self.home) != prev_model:
                    raise RuntimeError(f'Model restoration did not complete: {snap.get("phase")}')
            self._ensure_assistant_ready(expected_model=prev_model)
            if hasattr(self.runner, 'expected_model') and prev_model:
                self.runner.expected_model = prev_model
            self.session.pop('mutation', None)
            return

        ok = model_selection.restore(self.home)
        if not ok:
            if configured_model(self.home) != prev_model:
                raise RuntimeError('Model restoration failed to restore previous state')
        self._ensure_assistant_ready(expected_model=prev_model)
        if hasattr(self.runner, 'expected_model') and prev_model:
            self.runner.expected_model = prev_model
        self.session.pop('mutation', None)

    def _run_model_keep(self):
        """Finalize model keep transaction; propagate errors."""
        if self.selection:
            if self.selection.keep_current() is False:
                raise RuntimeError('Model Keep could not finalize its rollback transaction')
            return
        if self.model_switcher is None and model_selection.keep_current(self.home) is False:
            raise RuntimeError('Model Keep could not finalize its rollback transaction')

    def _restore_kept_model(self, target_tag):
        """Select a previously kept model through the normal journaled model-selection path."""
        if self.model_restorer:
            if self.model_restorer() is False:
                raise RuntimeError('Model Undo was rejected')
            self._restart_assistant()
            if hasattr(self.runner, 'expected_model'):
                self.runner.expected_model = target_tag
            return
        selection = self.selection or model_selection.Controller(self.startup)
        self.selection = selection
        selection.start(tag=target_tag, _delegated=True)
        if hasattr(selection, 'worker') and selection.worker:
            self._settle_child(selection.worker, cancel_fn=getattr(selection, 'cancel', None), timeout=300.0)
        snap = selection.snapshot()
        if snap.get('phase') != 'completed':
            raise RuntimeError(f'Model Undo selection did not complete: {snap.get("phase")}')
        self._ensure_assistant_ready(expected_model=target_tag)
        if configured_model(self.home) != target_tag:
            raise RuntimeError('Model Undo did not restore the initial configured model')
        if selection.keep_current() is False:
            raise RuntimeError('Model Undo could not finalize its transaction')
        if hasattr(self.runner, 'expected_model'):
            self.runner.expected_model = target_tag

    def _run_task_suite(self, side, suite, label, slice_start_time=None, *,
                        candidate_id=None, comparison_role=None):
        """Run one assistant suite and durably record traceable, hash-bound outcomes."""
        if self.runner is None or not hasattr(self.runner, 'turn'):
            raise TrialTurnError('missing-runner')

        results = []
        passages = suite.get('passages', {})
        tasks = suite.get('tasks', [])
        total = len(tasks)
        run_id = str(uuid.uuid4())
        self.latest_suite_run_id = run_id
        self.current_receipts = []

        def file_digest(path):
            try:
                path = storage.safe_local(Path(path))
                return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            except (OSError, ValueError):
                return None

        runner_expected_model = getattr(self.runner, 'expected_model', None)

        record = {
            'schema': 'argos-auto-climb-suite-run/1',
            'integrity_scheme': 'sha256-unkeyed',
            'run_id': run_id,
            'campaign_session_id': self.session.get('session_id') if isinstance(self.session, dict) else None,
            'side': side,
            'label': label,
            'candidate_id': candidate_id,
            'comparison_role': comparison_role,
            'status': 'running',
            'started_at': datetime.now(timezone.utc).isoformat(),
            'finished_at': None,
            'task_count': total,
            'completed_task_count': 0,
            'task_ids': [task.get('id') for task in tasks],
            'items': [],
            'model_identity': {
                'session_active_model': dict(self.session.get('active_model') or {})
                if isinstance(self.session, dict) else {},
                'runner_expected_model': runner_expected_model,
            },
            'config_fingerprint': fingerprint(self.home) if self.home else {},
            'instructions_sha256': file_digest(agents_path(self.home)) if self.home else None,
            'suite_sha256': _canonical_digest(suite),
            'assistant_trial_code_sha256': file_digest(assistant_trial.__file__),
            'auto_climb_code_sha256': file_digest(__file__),
            'runner_type': f'{type(self.runner).__module__}.{type(self.runner).__qualname__}',
        }
        model_tag = record['model_identity']['session_active_model'].get('model')
        live_digest = self._live_model_digest(model_tag)
        active_experiment = self.session.get('active_experiment') if isinstance(self.session, dict) else None
        if (isinstance(active_experiment, dict) and active_experiment.get('candidate_id') == candidate_id and
                isinstance(comparison_role, str) and comparison_role):
            active_experiment.setdefault('run_ids', {})[comparison_role] = run_id
        self._store_suite_run(record)

        try:
            for idx, task in enumerate(tasks):
                if self._should_stop():
                    break
                if slice_start_time is not None and self._check_budget_exhaustion(slice_start_time):
                    break
                remaining = self._remaining_duration(slice_start_time) if slice_start_time is not None else None
                if remaining is not None and remaining <= 0:
                    self._check_budget_exhaustion(slice_start_time)
                    break

                prompt_msg = message(task, passages)
                current_item = {
                    'id': task['id'],
                    'kind': task['kind'],
                    'question': task.get('question') or task.get('message'),
                    'passage': passages.get(task.get('passage')),
                }

                self.current_progress = {
                    'side': side,
                    'label': label,
                    'done': idx,
                    'total': total,
                    'current': current_item,
                }

                start_t = self.clock()
                try:
                    if remaining is not None and isinstance(self.runner, assistant_trial.OpenClawRunner):
                        turn_res = self.runner.turn(prompt_msg, timeout=remaining)
                    else:
                        turn_res = self.runner.turn(prompt_msg)
                except TrialTurnError as exc:
                    if self._should_stop() or (hasattr(exc, 'code') and exc.code == 'cancelled'):
                        break
                    if (slice_start_time is not None and
                            hasattr(exc, 'code') and exc.code == 'turn-timeout' and
                            self._check_budget_exhaustion(slice_start_time)):
                        break
                    raise
                if isinstance(turn_res, dict):
                    reply_text = turn_res.get('text', '')
                    elapsed = turn_res.get('elapsed_seconds', round(self.clock() - start_t, 2))
                    turn_session_id = turn_res.get('session_id')
                elif isinstance(turn_res, str):
                    reply_text = turn_res
                    elapsed = round(self.clock() - start_t, 2)
                    turn_session_id = None
                else:
                    raise TrialTurnError('invalid-reply')

                if not reply_text or not reply_text.strip():
                    raise TrialTurnError('empty-reply')

                score_res = score(task, passages, reply_text)
                runner_session_id = (turn_session_id or getattr(self.runner, 'session_id', None) or
                                     f'turn-{idx}')
                receipt = {
                    'id': task['id'],
                    'kind': task['kind'],
                    'question': current_item['question'],
                    'passage': current_item['passage'],
                    'passed': score_res['passed'],
                    'checks': score_res['checks'],
                    'reply': {
                        'text': reply_text,
                        'elapsed_seconds': elapsed,
                        'session_id': runner_session_id,
                    },
                    'elapsed_seconds': elapsed,
                }

                results.append(receipt)
                self.current_receipts.append(receipt)
                record['items'].append({
                    'task_id': task['id'],
                    'passed': bool(score_res['passed']),
                    'checks': score_res['checks'],
                    'answer_sha256': hashlib.sha256(reply_text.encode('utf-8')).hexdigest(),
                    'elapsed_seconds': elapsed,
                    'assistant_session_id': runner_session_id,
                })
                record['completed_task_count'] = len(results)
                self._store_suite_run(record)
                self.current_progress['latest'] = receipt
                self.current_progress['done'] = idx + 1

        except Exception as exc:
            record['status'] = 'failed'
            record['finished_at'] = datetime.now(timezone.utc).isoformat()
            record['failure_code'] = getattr(exc, 'code', None) or type(exc).__name__
            self._store_suite_run(record)
            raise

        record['status'] = 'completed' if len(results) == total else 'partial'
        if (record['status'] == 'completed' and live_digest and
                live_digest == self._live_model_digest(model_tag)):
            record['verified_model_digest'] = live_digest
        record['finished_at'] = datetime.now(timezone.utc).isoformat()
        self._store_suite_run(record)
        return results

    # -------------------------------------------------------------------------
    # Opt-in Harder Practice Experiment (ephemeral prompt prefix, practice-only)
    # -------------------------------------------------------------------------

    def _require_verified_digest(self):
        return isinstance(self.runner, assistant_trial.OpenClawRunner)

    def _harder_drift_reason(self):
        sess = self.session or {}
        expected_fp = sess.get('fingerprint')
        expected_raw = sess.get('initial_raw_before') or ''
        expected_model = (sess.get('active_model') or {}).get('model')
        expected_digest = (sess.get('active_model') or {}).get('digest')
        require_digest = self._require_verified_digest()
        try:
            if not fingerprint_matches(self.home, expected_fp):
                return ('config-drift', 'Assistant configuration or protected files changed during harder practice; stopped safely.')
            current_raw = read_text(agents_path(self.home)) or ''
            if current_raw.replace('\r\n', '\n') != expected_raw.replace('\r\n', '\n'):
                return ('config-drift', 'AGENTS.md changed during harder practice; stopped safely without modifying it.')
            cfg_model = configured_model(self.home)
            if not expected_model or cfg_model != expected_model:
                return ('config-drift', 'Configured assistant model is missing or differs from the active model; stopped safely.')
        except (OSError, ValueError):
            return ('config-drift', 'Assistant workspace could not be verified during harder practice; stopped safely.')
        status_val = self.startup.snapshot() if self.startup and hasattr(self.startup, 'snapshot') else {}
        running_model = status_val.get('model')
        if require_digest and running_model != expected_model:
            return ('model-identity-unverified', 'Running assistant model could not be verified during harder practice; stopped safely.')
        if expected_model and running_model and running_model != expected_model:
            return ('model-drift', 'Running assistant model changed during harder practice; stopped safely.')
        if require_digest:
            if not isinstance(expected_digest, str) or not re.fullmatch(r'sha256:[a-f0-9]{64}', expected_digest):
                return ('model-identity-unverified', 'Expected model digest is missing; harder practice stopped safely.')
            live_digest = self._live_model_digest(expected_model)
            if not live_digest or live_digest != expected_digest:
                return ('model-drift', 'Served model digest is missing or changed during harder practice; stopped safely.')
        elif expected_digest:
            live_digest = self._live_model_digest(expected_model)
            if live_digest and live_digest != expected_digest:
                return ('model-drift', 'Served model digest changed during harder practice; stopped safely.')
        return None

    def _harder_run_prefix_valid(self, record, fixture, *, comparison_role, strategy=None,
                                 require_verified_digest=False, allow_statuses=('partial', 'interrupted', 'completed')):
        if not _suite_run_is_valid(record):
            return False
        if record.get('status') not in allow_statuses:
            return False
        if record.get('suite_kind') != 'harder-practice' or record.get('partition') != 'practice':
            return False
        if record.get('comparison_role') != comparison_role:
            return False
        if record.get('campaign_session_id') != (self.session or {}).get('session_id'):
            return False
        if record.get('suite_sha256') != fixture['tasks_sha256']:
            return False
        expected_ids = [t['id'] for t in fixture['tasks']]
        if record.get('task_ids') != expected_ids or record.get('task_count') != len(expected_ids):
            return False
        if strategy is not None:
            expected_prefix_sha = hashlib.sha256(strategy['prefix'].encode('utf-8')).hexdigest()
            if record.get('candidate_id') != strategy['id'] or record.get('strategy_prefix_sha256') != expected_prefix_sha:
                return False
        items = record.get('items')
        if not isinstance(items, list) or len(items) > len(expected_ids):
            return False
        if record.get('completed_task_count') != len(items):
            return False
        if [it.get('task_id') if isinstance(it, dict) else None for it in items] != expected_ids[:len(items)]:
            return False
        task_map = {t['id']: t for t in fixture['tasks']}
        for item in items:
            if (not isinstance(item.get('answer_sha256'), str)
                    or re.fullmatch(r'[a-f0-9]{64}', item['answer_sha256']) is None
                    or not isinstance(item.get('assistant_session_id'), str)
                    or not item['assistant_session_id']):
                return False
            if not harder_practice.validate_scored_item(item, task_map[item['task_id']]):
                return False
            if 'reasoning_length_stop' in item and (
                    item['reasoning_length_stop'] is not True or 'empty_turn_usage' not in item):
                return False
            if 'recovery' in item:
                from .turn_diagnostics import matches_usage
                usage = item.get('empty_turn_usage') or item.get('generation_usage')
                if not matches_usage(item['recovery'], usage, item.get('elapsed_seconds')):
                    return False
            if 'empty_turn_usage' in item and 'generation_usage' in item:
                return False
            if 'empty_turn_usage' in item:
                eu = item.get('empty_turn_usage')
                rec_model = ((record.get('model_identity') or {}).get('session_active_model') or {}).get('model')
                if (item.get('parse_status') != 'empty_response'
                        or not budgeted.valid_usage(eu)
                        or eu.get('session_id') != item.get('assistant_session_id')
                        or eu.get('provider') != 'ollama'
                        or not rec_model or eu.get('model') != rec_model):
                    return False
            elif require_verified_digest and item.get('parse_status') == 'empty_response':
                return False
            if 'generation_usage' in item:
                if (item.get('parse_status') == 'empty_response'
                        or not budgeted.valid_generation_usage(item.get('generation_usage'))):
                    return False
        if require_verified_digest and record.get('status') == 'completed':
            exp_digest = (self.session.get('active_model') or {}).get('digest')
            ver_digest = record.get('verified_model_digest')
            if (not isinstance(ver_digest, str)
                    or re.fullmatch(r'sha256:[a-f0-9]{64}', ver_digest) is None
                    or ver_digest != exp_digest):
                return False
        return True

    def _harder_run_is_complete(self, record, fixture, *, comparison_role, strategy=None, require_verified_digest=False):
        if not _suite_run_is_complete(record):
            return False
        return self._harder_run_prefix_valid(
            record, fixture, comparison_role=comparison_role, strategy=strategy,
            require_verified_digest=require_verified_digest, allow_statuses=('completed',),
        )

    def _run_harder_suite(self, side, fixture, label, slice_start_time, *, comparison_role,
                          strategy=None, existing_record=None):
        if self.runner is None or not hasattr(self.runner, 'turn'):
            raise TrialTurnError('missing-runner')
        tasks = fixture['tasks']
        total = len(tasks)
        require_digest = self._require_verified_digest()
        expected_model = (self.session.get('active_model') or {}).get('model')
        expected_digest = (self.session.get('active_model') or {}).get('digest')
        live_digest = self._live_model_digest(expected_model)
        if require_digest and (not live_digest or not expected_digest or live_digest != expected_digest):
            raise TrialTurnError('model-mismatch')

        def file_digest(path):
            try:
                p = storage.safe_local(Path(path))
                return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            except (OSError, ValueError):
                return None

        if existing_record is not None:
            record = dict(existing_record)
            record['items'] = list(existing_record.get('items') or [])
            record['status'] = 'running'
            record.pop('interruption', None)
            record['finished_at'] = None
            run_id = record['run_id']
            start_idx = len(record['items'])
        else:
            run_id = str(uuid.uuid4())
            start_idx = 0
            model_info = dict(self.session.get('active_model') or {})
            prefix_sha = (hashlib.sha256(strategy['prefix'].encode('utf-8')).hexdigest()
                          if strategy else None)
            record = {
                'schema': 'argos-auto-climb-suite-run/1',
                'integrity_scheme': 'sha256-unkeyed',
                'suite_kind': 'harder-practice',
                'partition': 'practice',
                'run_id': run_id,
                'campaign_session_id': self.session.get('session_id'),
                'side': side,
                'label': label,
                'candidate_id': strategy['id'] if strategy else None,
                'strategy_prefix_sha256': prefix_sha,
                'comparison_role': comparison_role,
                'status': 'running',
                'started_at': datetime.now(timezone.utc).isoformat(),
                'finished_at': None,
                'task_count': total,
                'completed_task_count': 0,
                'task_ids': [t['id'] for t in tasks],
                'items': [],
                'model_identity': {
                    'session_active_model': model_info,
                    'runner_expected_model': getattr(self.runner, 'expected_model', None),
                },
                'config_fingerprint': fingerprint(self.home),
                'instructions_sha256': file_digest(agents_path(self.home)),
                'suite_sha256': fixture['tasks_sha256'],
                'harder_practice_code_sha256': file_digest(harder_practice.__file__),
                'auto_climb_code_sha256': file_digest(__file__),
                'runner_type': f'{type(self.runner).__module__}.{type(self.runner).__qualname__}',
            }
        self.latest_suite_run_id = run_id
        self.current_receipts = []
        if comparison_role == 'harder_practice_retest':
            self.session.setdefault('harder_practice', {})['retest_run_id'] = run_id
        self._store_suite_run(record)

        budget_hit_after_last = False
        try:
            for idx in range(start_idx, total):
                task = tasks[idx]
                if self._should_stop():
                    break
                if self._check_budget_exhaustion(slice_start_time):
                    break
                drift = self._harder_drift_reason()
                if drift:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = drift[0]
                    self.session['message'] = drift[1]
                    record['status'] = 'partial'
                    record['finished_at'] = datetime.now(timezone.utc).isoformat()
                    record['interruption'] = drift[1]
                    self._store_suite_run(record)
                    return None
                remaining = self._remaining_duration(slice_start_time)
                if remaining <= 0:
                    self._check_budget_exhaustion(slice_start_time)
                    break

                prompt_msg = (
                    harder_practice.apply_prompt_prefix(strategy['id'], task['prompt'])
                    if strategy else task['prompt']
                )
                self.current_progress = {
                    'side': side,
                    'label': label,
                    'done': idx,
                    'total': total,
                    'current': {
                        'id': task['id'],
                        'kind': task['category'],
                        'question': f"{task['id'].upper()} · {task['title']}",
                        'passage': None,
                    },
                }

                start_t = self.clock()
                empty_usage = None
                recovery = None
                is_openclaw = isinstance(self.runner, assistant_trial.OpenClawRunner)
                try:
                    if is_openclaw:
                        self.runner.set_failure_context(
                            suite=fixture['suite'],
                            suite_version=fixture['version'],
                            run_id=run_id,
                            item_id=task['id'],
                            category=task['category'],
                        )
                        turn_res = self.runner.turn(prompt_msg, timeout=remaining)
                    else:
                        turn_res = self.runner.turn(prompt_msg)
                except TrialTurnError as exc:
                    if self._should_stop() or getattr(exc, 'code', None) == 'cancelled':
                        break
                    if getattr(exc, 'code', None) == 'turn-timeout' and self._check_budget_exhaustion(slice_start_time):
                        break
                    usage = getattr(exc, 'usage', None)
                    if (require_digest
                            and comparison_role in ('harder_practice_baseline', 'harder_practice_retest')
                            and getattr(exc, 'code', None) == 'empty-reply'
                            and budgeted.valid_usage(usage)
                            and usage.get('provider') == 'ollama'
                            and expected_model and usage.get('model') == expected_model):
                        drift = self._harder_drift_reason()
                        if drift:
                            self.session['phase'] = 'blocked'
                            self.session['failure_code'] = drift[0]
                            self.session['message'] = drift[1]
                            record['status'] = 'partial'
                            record['finished_at'] = datetime.now(timezone.utc).isoformat()
                            record['interruption'] = drift[1]
                            self._store_suite_run(record)
                            return None
                        empty_usage = dict(usage)
                        turn_res = {
                            'text': '',
                            'elapsed_seconds': round(max(0.0, self.clock() - start_t), 2),
                            'session_id': usage['session_id'],
                            'provider': usage['provider'],
                            'model': usage['model'],
                        }
                    else:
                        raise
                finally:
                    if is_openclaw:
                        self.runner.failure_context = {}
                        recovery = getattr(self.runner, 'practice_recovery', None)
                        self.runner.practice_recovery = None

                gen_usage = None
                if isinstance(turn_res, dict):
                    reported = turn_res.get('model')
                    if require_digest and reported != expected_model:
                        raise TrialTurnError('model-mismatch')
                    if require_digest and 'provider' in turn_res and turn_res.get('provider') != 'ollama':
                        raise TrialTurnError('model-mismatch')
                    if isinstance(reported, str) and expected_model and reported != expected_model:
                        raise TrialTurnError('model-mismatch')
                    reply_text = turn_res.get('text', '')
                    elapsed = turn_res.get('elapsed_seconds', round(self.clock() - start_t, 2))
                    turn_session_id = turn_res.get('session_id')
                    if empty_usage is None and budgeted.valid_generation_usage(turn_res.get('generation_usage')):
                        gen_usage = dict(turn_res['generation_usage'])
                elif isinstance(turn_res, str) and not require_digest:
                    reply_text = turn_res
                    elapsed = round(self.clock() - start_t, 2)
                    turn_session_id = None
                else:
                    raise TrialTurnError('model-mismatch' if require_digest else 'invalid-reply')

                if empty_usage is None and (not isinstance(reply_text, str) or not reply_text.strip()):
                    raise TrialTurnError('empty-reply')

                sc = harder_practice.score_task_reply(task, reply_text)
                runner_session_id = turn_session_id or getattr(self.runner, 'session_id', None) or f'hp-turn-{idx}'
                reply_summary = (
                    f"0/{sc['fields_total']} fields · verified empty reply ({empty_usage['output_tokens']} observed output tokens, incomplete turn)"
                    if empty_usage is not None else
                    f"{sc['fields_passed']}/{sc['fields_total']} fields · {sc['failure_reason']}"
                )
                receipt = {
                    'id': task['id'],
                    'kind': task['category'],
                    'question': f"{task['id'].upper()} · {task['title']}",
                    'passage': None,
                    'passed': sc['exact_pass'],
                    'checks': sc['checks'],
                    'fields_passed': sc['fields_passed'],
                    'fields_total': sc['fields_total'],
                    'parse_status': sc['parse_status'],
                    'reply': {
                        'text': reply_summary,
                        'elapsed_seconds': elapsed,
                        'session_id': runner_session_id,
                    },
                    'elapsed_seconds': elapsed,
                }
                item_entry = {
                    'task_id': task['id'],
                    'passed': bool(sc['exact_pass']),
                    'checks': sc['checks'],
                    'fields_passed': sc['fields_passed'],
                    'fields_total': sc['fields_total'],
                    'field_score': sc['field_score'],
                    'parse_status': sc['parse_status'],
                    'failure_reason': sc['failure_reason'],
                    'answer_sha256': hashlib.sha256(reply_text.encode('utf-8')).hexdigest(),
                    'elapsed_seconds': elapsed,
                    'assistant_session_id': runner_session_id,
                }
                if empty_usage is not None:
                    receipt['empty_turn_usage'] = dict(empty_usage)
                    item_entry['empty_turn_usage'] = dict(empty_usage)
                elif gen_usage is not None:
                    receipt['generation_usage'] = dict(gen_usage)
                    item_entry['generation_usage'] = dict(gen_usage)
                if recovery and recovery[0] == runner_session_id:
                    from .turn_diagnostics import matches_usage
                    usage = empty_usage or gen_usage
                    if empty_usage and recovery[2]:
                        item_entry['reasoning_length_stop'] = True
                        receipt['reasoning_length_stop'] = True
                    if matches_usage(recovery[1], usage, elapsed):
                        item_entry['recovery'] = dict(recovery[1])
                        receipt['recovery'] = dict(recovery[1])
                self.current_receipts.append(receipt)
                record['items'].append(item_entry)
                record['completed_task_count'] = len(record['items'])
                self._store_suite_run(record)
                self.current_progress['latest'] = receipt
                self.current_progress['done'] = idx + 1

                if self._check_budget_exhaustion(slice_start_time):
                    budget_hit_after_last = (idx + 1 == total)
                    break
        except Exception as exc:
            record['status'] = 'failed'
            record['finished_at'] = datetime.now(timezone.utc).isoformat()
            record['failure_code'] = getattr(exc, 'code', None) or type(exc).__name__
            self._store_suite_run(record)
            raise

        end_digest = self._live_model_digest(expected_model)
        if require_digest and (not end_digest or end_digest != live_digest):
            record['status'] = 'failed'
            record['failure_code'] = 'model-mismatch'
            record['finished_at'] = datetime.now(timezone.utc).isoformat()
            self._store_suite_run(record)
            raise TrialTurnError('model-mismatch')
        record['status'] = 'completed' if len(record['items']) == total else 'partial'
        if record['status'] == 'completed' and live_digest and end_digest == live_digest:
            record['verified_model_digest'] = live_digest
        record['finished_at'] = datetime.now(timezone.utc).isoformat()
        self._store_suite_run(record)
        if budget_hit_after_last:
            return None
        return record

    def _run_harder_practice_session(self):
        slice_start_time = self.clock()
        self._active_slice_start = slice_start_time
        scoped_openclaw = isinstance(self.runner, assistant_trial.OpenClawRunner)
        had_model_tag = scoped_openclaw and hasattr(self.runner, 'model_tag')
        prev_model_tag = getattr(self.runner, 'model_tag', None) if scoped_openclaw else None
        had_expected_model = scoped_openclaw and hasattr(self.runner, 'expected_model')
        prev_expected_model = getattr(self.runner, 'expected_model', None) if scoped_openclaw else None
        try:
            fixture = harder_practice.load_fixture(self._harder_fixture_path)
            tasks_by_id = {t['id']: t for t in fixture['tasks']}
            hp = self.session.setdefault('harder_practice', {})
            require_digest = self._require_verified_digest()

            drift = self._harder_drift_reason()
            if drift:
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = drift[0]
                self.session['message'] = drift[1]
                self._save_session()
                return

            if scoped_openclaw:
                active_tag = (self.session.get('active_model') or {}).get('model')
                if (getattr(self.runner, 'expected_provider', None) != 'ollama'
                        or not isinstance(active_tag, str) or not active_tag
                        or active_tag.startswith(('ollama/', 'llamacpp/', 'ollama-archive/'))):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'model-mismatch'
                    self.session['message'] = 'Harder practice requires the verified local Ollama model identity; stopped safely.'
                    self._save_session()
                    return
                self.runner.model_tag = active_tag
                self.runner.expected_model = active_tag

            # 1. Fresh baseline on all 30 public extension questions (tool-free, no prefix).
            base_id = hp.get('baseline_run_id')
            base_rec = (self.session.get('suite_runs') or {}).get(base_id) if base_id else None
            if not base_rec or not self._harder_run_is_complete(
                base_rec, fixture, comparison_role='harder_practice_baseline',
                require_verified_digest=require_digest,
            ):
                self.session['phase'] = 'assess'
                self.session['message'] = 'Running fresh harder practice baseline (30 public questions, tool-free, practice only)…'
                self._save_session()
                base_rec = self._run_harder_suite(
                    'baseline', fixture, 'Harder practice baseline', slice_start_time,
                    comparison_role='harder_practice_baseline',
                )
                if base_rec is None or self._should_stop() or self.session.get('phase') in ('budget-exhausted', 'blocked'):
                    return
                if not self._harder_run_is_complete(
                    base_rec, fixture, comparison_role='harder_practice_baseline',
                    require_verified_digest=require_digest,
                ):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'incomplete-baseline'
                    self.session['message'] = 'Harder practice baseline did not finish all 30 verified questions; experiment stopped safely.'
                    self._save_session()
                    return
                hp['baseline_run_id'] = base_rec['run_id']
                base_sum = harder_practice.summarize_results(base_rec['items'], tasks_by_id)
                hp['baseline_summary'] = base_sum
                bo = base_sum['overall']
                level = {
                    'practice_passed': bo['exact_passed'],
                    'practice_total': bo['total_tasks'],
                    'mean_partial_pct': bo['mean_partial_pct'],
                    'validation_passed': 0,
                    'validation_total': 0,
                    'label': f"{bo['exact_passed']}/{bo['total_tasks']} exact ({bo['mean_partial_pct']:.1f}% partial) · practice only",
                }
                self.session['starting_level'] = level
                self.session['current_level'] = dict(level)
                self._save_session()
            else:
                base_sum = harder_practice.summarize_results(base_rec['items'], tasks_by_id)
                hp['baseline_summary'] = base_sum

            # Stop honestly if baseline passed all 30 questions (do NOT count as tier saturation).
            if base_sum['overall']['exact_passed'] == len(fixture['tasks']):
                self.session['phase'] = 'options-exhausted'
                self.session['stopping_reason'] = (
                    'Baseline passed all 30 public harder practice questions; no prompt strategy was run. '
                    'This is practice-only and does not count as Auto Climb tier saturation or owner improvement.'
                )
                self.session['message'] = self.session['stopping_reason']
                self._save_session()
                return

            # 2. Argos itself chooses ONE bounded prompt-only strategy. NO controller fallback execution!
            choice = hp.get('choice')
            if choice is not None:
                if not harder_practice.is_valid_saved_choice(choice):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'invalid-saved-choice'
                    self.session['message'] = (
                        'Saved strategy choice lacked verified Argos selection metadata; '
                        'stopped safely with no retest and no fallback strategy executed.'
                    )
                    self._save_session()
                    return
            else:
                if self._should_stop() or self._check_budget_exhaustion(slice_start_time):
                    return
                drift = self._harder_drift_reason()
                if drift:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = drift[0]
                    self.session['message'] = drift[1]
                    self._save_session()
                    return
                self.session['phase'] = 'assess'
                self.session['message'] = 'Asking Argos to choose one temporary prompt prefix from baseline failures…'
                self._save_session()
                choice_prompt = harder_practice.build_choice_prompt(base_sum)
                remaining = self._remaining_duration(slice_start_time)
                if remaining <= 0:
                    self._check_budget_exhaustion(slice_start_time)
                    return
                if isinstance(self.runner, assistant_trial.OpenClawRunner):
                    self.runner.failure_context = {}
                    turn_res = self.runner.turn(choice_prompt, timeout=remaining)
                else:
                    turn_res = self.runner.turn(choice_prompt)
                if self._should_stop():
                    return
                if self._check_budget_exhaustion(slice_start_time):
                    return
                exp_model = (self.session.get('active_model') or {}).get('model')
                if isinstance(turn_res, dict):
                    reported = turn_res.get('model')
                    if require_digest and reported != exp_model:
                        raise TrialTurnError('model-mismatch')
                    if require_digest and 'provider' in turn_res and turn_res.get('provider') != 'ollama':
                        raise TrialTurnError('model-mismatch')
                    if isinstance(reported, str) and exp_model and reported != exp_model:
                        raise TrialTurnError('model-mismatch')
                    reply_text = turn_res.get('text', '')
                    sel_session_id = turn_res.get('session_id')
                elif isinstance(turn_res, str) and not require_digest:
                    reply_text = turn_res
                    sel_session_id = None
                else:
                    raise TrialTurnError('model-mismatch' if require_digest else 'invalid-reply')
                choice, err_code = harder_practice.parse_choice_reply(choice_prompt, reply_text)
                if choice is None:
                    hp['choice_error'] = err_code
                    msg = (
                        f'Argos did not return a valid strategy choice ({err_code}). '
                        'Stopped safely with no retest and no fallback strategy executed.'
                    )
                    entry = {
                        'mode': MODE_HARDER_PRACTICE,
                        'verdict': 'no-strategy-chosen',
                        'promoted': False,
                        'evidence': 'practice-only',
                        'reason': msg,
                        'choice_error': err_code,
                        'evidence_run_ids': {'harder_practice_baseline': base_rec['run_id']},
                        'timestamp': datetime.now(timezone.utc).isoformat(),
                    }
                    self.session.setdefault('history', []).append(entry)
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'invalid-argos-choice'
                    self.session['stopping_reason'] = msg
                    self.session['message'] = msg
                    self._save_session()
                    evolution_recorder.observe_auto_climb(self.home, self.session, event='history', history_item=entry, now=self.time_fn)
                    return
                choice['selector_session_id'] = sel_session_id or getattr(self.runner, 'session_id', None) or 'selector-turn'
                hp['choice'] = choice
                self.session['proposal'] = choice
                self._save_session()

            strategy = harder_practice.STRATEGIES_BY_ID[choice['id']]
            budgets = self.session.setdefault('budgets_used', {})
            retest_rec = None

            # 3. Preview countdown (skipped ONLY when resuming an already-approved interrupted retest).
            if hp.get('retest_approved') is True and hp.get('retest_reserved') is True:
                existing_id = hp.get('retest_run_id')
                cand = (self.session.get('suite_runs') or {}).get(existing_id) if existing_id else None
                if not cand or not self._harder_run_prefix_valid(
                    cand, fixture, comparison_role='harder_practice_retest',
                    strategy=strategy, require_verified_digest=require_digest,
                    allow_statuses=('partial', 'interrupted', 'completed'),
                ):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'incomplete-retest'
                    self.session['message'] = 'Interrupted retest record was missing or invalid; stopped with no paired comparison.'
                    self._save_session()
                    return
                retest_rec = cand
            else:
                action_id = str(uuid.uuid4())
                with self.lock:
                    self.current_action_id = action_id
                    self.countdown_deadline = self.clock() + 30.0
                    self.session['phase'] = 'countdown'
                    self.session['proposal'] = choice
                    self.session['message'] = f"Argos proposed: {choice['title']} (temporary prompt prefix, practice only)."
                    self._save_session()
                    evolution_recorder.observe_auto_climb(self.home, self.session, event='proposal', now=self.time_fn)

                cd_result = self._await_countdown(action_id)
                if cd_result in ('stopped', 'paused'):
                    return
                if cd_result == 'skipped':
                    self.session.setdefault('completed_candidates', []).append(choice['id'])
                    skipped_entry = {
                        'mode': MODE_HARDER_PRACTICE,
                        'candidate': choice,
                        'verdict': 'skipped',
                        'promoted': False,
                        'evidence': 'practice-only',
                        'reason': 'Skipped by owner during preview. Baseline saved as practice-only; no prompt prefix was run and nothing was changed.',
                        'evidence_run_ids': {'harder_practice_baseline': base_rec['run_id']},
                        'timestamp': datetime.now(timezone.utc).isoformat(),
                    }
                    self.session.setdefault('history', []).append(skipped_entry)
                    self.session['phase'] = 'stopped'
                    self.session['stopping_reason'] = skipped_entry['reason']
                    self.session['message'] = skipped_entry['reason']
                    self._save_session()
                    evolution_recorder.observe_auto_climb(self.home, self.session, event='history', history_item=skipped_entry, now=self.time_fn)
                    return

                if self._check_budget_exhaustion(slice_start_time, before_candidate=True):
                    return
                drift = self._harder_drift_reason()
                if drift:
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = drift[0]
                    self.session['message'] = drift[1]
                    self._save_session()
                    return
                hp['retest_approved'] = True
                hp['retest_reserved'] = True
                budgets['completed_experiments'] = budgets.get('completed_experiments', 0) + 1
                self._save_session()

            # 4. Paired retest on the SAME 30 public questions (resuming unscored items if interrupted).
            self.session['phase'] = 'retest'
            self.session['message'] = f"Retesting same 30 public questions with temporary prefix: {choice['title']}…"
            self._save_session()

            if retest_rec is None or retest_rec.get('status') != 'completed':
                retest_rec = self._run_harder_suite(
                    'practice', fixture, f"Retest: {choice['title']}", slice_start_time,
                    comparison_role='harder_practice_retest', strategy=strategy,
                    existing_record=retest_rec,
                )
            if retest_rec is None or self._should_stop() or self.session.get('phase') in ('budget-exhausted', 'blocked'):
                return
            hp['retest_run_id'] = retest_rec['run_id']
            self._save_session()

            # 5. Strict evidence, budget, & drift verification before reporting paired practice-only comparison.
            if self._check_budget_exhaustion(slice_start_time):
                return
            drift = self._harder_drift_reason()
            if drift:
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = drift[0]
                self.session['message'] = drift[1]
                self._save_session()
                return
            if not (self._harder_run_is_complete(
                        base_rec, fixture, comparison_role='harder_practice_baseline',
                        require_verified_digest=require_digest,
                    )
                    and self._harder_run_is_complete(
                        retest_rec, fixture, comparison_role='harder_practice_retest',
                        strategy=strategy, require_verified_digest=require_digest,
                    )):
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = 'incomplete-or-mismatched-evidence'
                self.session['message'] = 'Paired harder practice records were incomplete or failed verification; no result accepted.'
                self._save_session()
                return
            for key in ('suite_sha256', 'task_ids', 'model_identity', 'config_fingerprint', 'instructions_sha256',
                        'harder_practice_code_sha256', 'auto_climb_code_sha256', 'runner_type'):
                if base_rec.get(key) != retest_rec.get(key):
                    self.session['phase'] = 'blocked'
                    self.session['failure_code'] = 'evidence-mismatch'
                    self.session['message'] = 'Baseline and retest configurations did not match; paired comparison refused.'
                    self._save_session()
                    return
            if require_digest and base_rec.get('verified_model_digest') != retest_rec.get('verified_model_digest'):
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = 'model-drift'
                self.session['message'] = 'Verified model digest differed between baseline and retest; paired comparison refused.'
                self._save_session()
                return

            comparison = harder_practice.compare_harder_runs(base_rec['items'], retest_rec['items'], tasks_by_id)
            hp['comparison'] = comparison
            bo = comparison['baseline']['overall']
            ro = comparison['retest']['overall']
            d = comparison['delta']
            reason = (
                f"Practice-only paired run complete: exact {bo['exact_passed']}→{ro['exact_passed']}/{ro['total_tasks']} "
                f"({d['exact_passed']:+d}), partial {bo['mean_partial_pct']:.1f}%→{ro['mean_partial_pct']:.1f}% "
                f"({d['mean_partial_pct']:+.1f} pts); {len(comparison['gains'])} exact gain(s), "
                f"{len(comparison['regressions'])} exact regression(s). "
                f"Baseline: {bo['verified_empty_replies']} verified empty, {bo['malformed_replies']} malformed, {bo['wrong_replies']} wrong; "
                f"retest: {ro['verified_empty_replies']} verified empty, {ro['malformed_replies']} malformed, {ro['wrong_replies']} wrong. "
                "Prompt prefix was temporary; no instruction, model, or validation state changed."
            )
            history_entry = {
                'mode': MODE_HARDER_PRACTICE,
                'experiment_index': budgets.get('completed_experiments', 1),
                'candidate': choice,
                'verdict': 'practice-only',
                'promoted': False,
                'evidence': 'practice-only',
                'reason': reason,
                'comparison': comparison,
                'evidence_run_ids': {
                    'harder_practice_baseline': base_rec['run_id'],
                    'harder_practice_retest': retest_rec['run_id'],
                },
                'timestamp': datetime.now(timezone.utc).isoformat(),
            }
            self.session['current_level'] = {
                'practice_passed': ro['exact_passed'],
                'practice_total': ro['total_tasks'],
                'mean_partial_pct': ro['mean_partial_pct'],
                'validation_passed': 0,
                'validation_total': 0,
                'label': f"Retest {ro['exact_passed']}/{ro['total_tasks']} exact ({ro['mean_partial_pct']:.1f}% partial) · practice only",
            }
            self.session.setdefault('completed_candidates', []).append(choice['id'])
            self.session.setdefault('history', []).append(history_entry)
            self.session['phase'] = 'options-exhausted'
            self.session['stopping_reason'] = reason
            self.session['message'] = reason
            self._save_session()
            evolution_recorder.observe_auto_climb(
                self.home, self.session, event='history',
                history_item=history_entry, now=self.time_fn,
            )
        except Exception as error:
            from .private_files import private_log
            try:
                root = storage.safe_local(self.home / '.local/state/argos-live')
                root.mkdir(mode=0o700, parents=True, exist_ok=True)
                with private_log(root / 'auto-climb-failure.log') as log:
                    log.write(traceback.format_exc().encode()[-65536:])
            except (OSError, ValueError):
                pass
            with self.lock:
                self.session['phase'] = 'blocked'
                self.session['failure_code'] = error.code if isinstance(error, TrialTurnError) else 'coordinator-error'
                self.session['message'] = (
                    'Harder practice stopped safely because a check or assistant turn failed. '
                    'No instructions, models, or validation sets were changed.'
                )
                self._save_session()
        finally:
            with self.lock:
                if scoped_openclaw:
                    self.runner.failure_context = {}
                    if had_model_tag:
                        self.runner.model_tag = prev_model_tag
                    elif hasattr(self.runner, 'model_tag'):
                        delattr(self.runner, 'model_tag')
                    if had_expected_model:
                        self.runner.expected_model = prev_expected_model
                    elif hasattr(self.runner, 'expected_model'):
                        delattr(self.runner, 'expected_model')
                elapsed = max(0, int(self.clock() - slice_start_time))
                budgets = self.session.setdefault('budgets_used', {})
                budgets['duration_seconds'] = budgets.get('duration_seconds', 0) + elapsed
                self._save_session()
                self.startup.lab_active = False
                self._active_slice_start = None

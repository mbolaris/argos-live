"""Fail-safe observer that appends real experiment records to the EVO1 EventStore.

This module only observes existing Argos records (`auto_climb`, `instruction_changes`,
and owner stop overrides in `proctor_service`). It never alters how experiments are
chosen, scored, kept, or restored, never changes thresholds or policies, and never
bulk-imports historical records.

Missing facts are intentionally omitted so `/evolution` shows explicit gaps and
suppresses incomparable deltas. Private text (prompts, questions, passages, answers,
replies, outputs, rubrics, reasoning, raw instruction bytes, and untrusted log prose)
is never copied into the event store.
"""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from . import evaluation_context, evolution, results, storage

_SHA256_RE = re.compile(r'^[a-fA-F0-9]{64}$')
_SAFE_SLUG_RE = re.compile(r'[^a-zA-Z0-9._-]+')
_CHANGE_ID_RE = re.compile(r'^[a-f0-9]{32}$')
_SAFE_CHECK_RE = re.compile(r'^[a-zA-Z0-9_.-]{1,48}$')

_AUTO_CLIMB_FROZEN_RULE = (
    'Require >=2 practice gains with 0 regressions, then >=1 gain with 0 regressions '
    'on each of 2 disjoint validation partitions; bundled suites are practice-only and restored.'
)
_AUTO_CLIMB_CHANGE_KIND_MAP = {
    'instruction': 'prompt',
    'prompt': 'prompt',
    'model': 'model',
    'config': 'config',
    'configuration': 'config',
    'tool': 'tools',
    'tools': 'tools',
}


def _iso_now(clock=None):
    val = clock() if callable(clock) else clock
    if isinstance(val, datetime):
        dt = val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    if isinstance(val, (int, float)) and math.isfinite(val):
        return datetime.fromtimestamp(val, timezone.utc).isoformat().replace('+00:00', 'Z')
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _norm_iso(value):
    if not isinstance(value, str) or not value:
        return None
    dt = evolution._parse_iso(value)
    if dt is None:
        return None
    return dt.isoformat().replace('+00:00', 'Z')


def _clean(value, limit=evolution.MAX_TEXT):
    if not isinstance(value, str):
        return None
    cleaned = ' '.join(''.join(ch for ch in value if ord(ch) >= 32 or ch in '\n\t').split())
    return evolution.shorten(cleaned, limit) if cleaned else None


def _sha256_text(text):
    if not isinstance(text, str):
        return None
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _valid_sha256(value):
    if not isinstance(value, str):
        return False
    return bool(_SHA256_RE.fullmatch(value))


def _normalize_digest(value):
    if not isinstance(value, str):
        return None
    raw = value.removeprefix('sha256:')
    return raw.lower() if _valid_sha256(raw) else None


def _hashes_verified(expected, actual):
    return _valid_sha256(expected) and _valid_sha256(actual) and expected.lower() == actual.lower()


def _stable_id(prefix, *parts):
    clean_prefix = _SAFE_SLUG_RE.sub('-', str(prefix)).strip('-') or 'evt'
    clean_parts = [_SAFE_SLUG_RE.sub('-', str(p)).strip('-') or 'x' for p in parts]
    candidate = ':'.join([clean_prefix, *clean_parts])
    if len(candidate) <= 96 and evolution._valid_id(candidate):
        return candidate
    digest = hashlib.sha256('\0'.join(str(p) for p in parts).encode('utf-8')).hexdigest()[:16]
    head = clean_prefix[:96 - 17].rstrip(':-_.')
    return f'{head}:{digest}'


def _short_id(value):
    if isinstance(value, str) and evolution._valid_id(value):
        return value
    return None


def _safe_elapsed(value):
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return round(float(value), 2)
    return None


def _strip_forbidden(obj):
    if isinstance(obj, dict):
        return {
            k: _strip_forbidden(v)
            for k, v in obj.items()
            if isinstance(k, str) and k.lower() not in evolution.FORBIDDEN_KEYS
        }
    if isinstance(obj, list):
        return [_strip_forbidden(item) for item in obj]
    return obj


def _actor_from_proposed_by(value, *, default_label='Host recorder'):
    label = _clean(value, 80)
    if not label:
        return {'role': 'host', 'label': default_label}, None
    low = label.lower()
    if low in ('owner', 'user', 'human') or low.startswith(('owner ', 'owner:', 'owner-')):
        return {'role': 'owner', 'label': label}, label
    if (low in ('engineer', 'coding agent', 'coding-agent', 'developer', 'claude', 'antigravity', 'codex')
            or 'engineer' in low or 'coding agent' in low or 'coding-agent' in low or 'developer' in low):
        return {'role': 'engineer', 'label': label}, label
    if low in ('reviewer', 'independent reviewer') or low.startswith(('reviewer ', 'reviewer:')):
        return {'role': 'reviewer', 'label': label}, label
    if low in ('argos', 'argos assistant', 'local model', 'self'):
        return {'role': 'argos', 'label': label}, label
    return {'role': 'host', 'label': label}, label


def _store_path(home):
    return storage.safe_local(Path(home) / evolution.DEFAULT_STORE_REL)


def _semantic_key(event):
    return (
        event.get('phase'),
        event.get('state'),
        event.get('kind'),
        event.get('actor'),
        event.get('facts'),
        event.get('evidence_refs'),
        event.get('run_id'),
        event.get('config_id'),
        event.get('parent_experiment_id'),
        event.get('corrects_event_id'),
    )


class _Emitter:
    """Append-only, idempotent per-experiment emitter enforcing EVO1 store bounds."""

    def __init__(self, home, experiment_id, *, now=None):
        if not evolution._valid_id(experiment_id):
            raise evolution.EvolutionError('Invalid experiment_id')
        self.store = evolution.EventStore(_store_path(home))
        self.experiment_id = experiment_id
        self.now = now
        self.appended = 0
        self.duplicates = 0
        self.skipped = 0
        self.store_full = False
        self.by_id = {}
        self.max_seq = 0
        self.ordered = []
        self._load_existing()

    def _load_existing(self):
        target = storage.safe_local(self.store.path)
        if target.exists():
            if target.is_symlink() or not target.is_file():
                raise evolution.EvolutionError('Evolution store path is unsafe')
            if target.stat().st_size > evolution.MAX_STORE_BYTES:
                self.store_full = True
                return
        events, _corrupt = self.store.read_all()
        for ev in events:
            if ev['experiment_id'] != self.experiment_id:
                continue
            eid = ev['event_id']
            if ev['seq'] > self.max_seq:
                self.max_seq = ev['seq']
            prev = self.by_id.get(eid)
            if prev is None or ev.get('revision', 1) >= prev.get('revision', 1):
                self.by_id[eid] = ev
        self.ordered = sorted(self.by_id.values(), key=lambda e: (e['seq'], e['time'], e['event_id']))

    def last_event(self):
        return self.ordered[-1] if self.ordered else None

    def count_owner_action(self, action):
        return sum(
            1 for ev in self.ordered
            if ev.get('kind') == 'owner_override' and (ev.get('facts') or {}).get('action') == action
        )

    def _fits_store(self, event):
        encoded = (json.dumps(event, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode('utf-8')
        if len(encoded) > evolution.MAX_EVENT_BYTES:
            return False
        target = storage.safe_local(self.store.path)
        current_size = target.stat().st_size if target.exists() and target.is_file() else 0
        if current_size + len(encoded) > evolution.MAX_STORE_BYTES:
            self.store_full = True
            return False
        return True

    def emit(self, event_id, phase, state, kind, actor, facts, *,
             time=None, run_id=None, config_id=None, parent_experiment_id=None,
             evidence_refs=None, corrects_event_id=None, allow_revision=False):
        if self.store_full:
            self.skipped += 1
            return 'store_full'
        clean_facts = _strip_forbidden(facts or {})
        existing = self.by_id.get(event_id)
        ts = _norm_iso(time) or _iso_now(self.now)
        seq = existing['seq'] if existing is not None else self.max_seq + 1
        revision = (existing.get('revision', 1) + 1) if existing is not None else 1
        if existing is not None and ts < existing['time']:
            ts = existing['time']
        raw = {
            'schema': evolution.EVENT_SCHEMA,
            'event_id': event_id,
            'experiment_id': self.experiment_id,
            'seq': seq,
            'time': ts,
            'phase': phase,
            'state': state,
            'kind': kind,
            'actor': actor,
            'facts': clean_facts,
            'evidence_refs': evidence_refs or [],
        }
        if revision > 1:
            raw['revision'] = revision
        if run_id:
            raw['run_id'] = run_id
        if config_id:
            raw['config_id'] = config_id
        if parent_experiment_id:
            raw['parent_experiment_id'] = parent_experiment_id
        if corrects_event_id:
            raw['corrects_event_id'] = corrects_event_id
        validated = evolution.validate_event(raw)
        if existing is not None:
            if _semantic_key(validated) == _semantic_key(existing):
                self.duplicates += 1
                return 'duplicate'
            if not allow_revision:
                self.duplicates += 1
                return 'unchanged'
            # Revisions written after a later sequence started must carry a time
            # not earlier than that later event so replay stays honest.
            later_times = [e['time'] for e in self.ordered if e['seq'] > existing['seq']]
            if later_times and validated['time'] < max(later_times):
                fallback = _iso_now(self.now)
                raw['time'] = fallback if fallback >= max(later_times) else max(later_times)
                validated = evolution.validate_event(raw)
        if not self._fits_store(validated):
            self.skipped += 1
            return 'store_full'
        # This emitter loaded the store and compared IDs above, so do not re-read it per event.
        res = self.store.append(validated, known_new=True)
        if res.get('status') == 'appended':
            self.appended += 1
            self.by_id[event_id] = validated
            if validated['seq'] > self.max_seq:
                self.max_seq = validated['seq']
            self.ordered = sorted(self.by_id.values(), key=lambda e: (e['seq'], e['time'], e['event_id']))
        else:
            self.duplicates += 1
        return res.get('status')

    def summary(self):
        return {
            'status': 'store_full' if self.store_full and not self.appended else 'ok',
            'experiment_id': self.experiment_id,
            'appended': self.appended,
            'duplicates': self.duplicates,
            'skipped': self.skipped,
        }


def _auto_climb_exp_id(session_id, candidate_id):
    sess_hash = hashlib.sha256(str(session_id).encode('utf-8')).hexdigest()[:12]
    return _stable_id(f'ac-{sess_hash}', candidate_id)


def _auto_climb_candidate(session, history_item=None, *, allow_last_history=False):
    if isinstance(history_item, dict) and isinstance(history_item.get('candidate'), dict):
        return history_item['candidate']
    if isinstance(session.get('proposal'), dict):
        return session['proposal']
    active = session.get('active_experiment')
    if isinstance(active, dict) and isinstance(active.get('candidate_id'), str):
        return {'id': active['candidate_id']}
    mutation = session.get('mutation')
    if isinstance(mutation, dict) and isinstance(mutation.get('candidate_id'), str):
        return {'id': mutation['candidate_id']}
    if allow_last_history:
        history = session.get('history')
        if isinstance(history, list) and history and isinstance(history[-1], dict):
            cand = history[-1].get('candidate')
            if isinstance(cand, dict):
                return cand
    return None


def _auto_climb_run_refs(session, candidate_id, history_item=None):
    refs = {}
    if isinstance(history_item, dict) and isinstance(history_item.get('evidence_run_ids'), dict):
        refs = history_item['evidence_run_ids']
    else:
        active = session.get('active_experiment')
        if isinstance(active, dict) and active.get('candidate_id') == candidate_id:
            if isinstance(active.get('run_ids'), dict):
                refs = active['run_ids']
    run_ids = []

    def add(value):
        if isinstance(value, str) and value and value not in run_ids:
            run_ids.append(value)

    if isinstance(refs, dict):
        add(refs.get('kept_practice_baseline'))
        for key in ('fresh_validation_baselines', 'candidate_validation'):
            sub = refs.get(key)
            if isinstance(sub, dict):
                for val in sub.values():
                    add(val)
        add(refs.get('candidate_practice'))
        for key, val in refs.items():
            if key not in ('kept_practice_baseline', 'fresh_validation_baselines',
                           'candidate_practice', 'candidate_validation'):
                add(val)
    suite_runs = session.get('suite_runs') if isinstance(session.get('suite_runs'), dict) else {}
    for rid, rec in suite_runs.items():
        if isinstance(rec, dict) and rec.get('candidate_id') == candidate_id:
            add(rid)
    if not run_ids and isinstance(session.get('practice_baseline_run_id'), str):
        add(session['practice_baseline_run_id'])
    return run_ids


def _suite_run_valid(rec):
    if not isinstance(rec, dict):
        return False
    digest = rec.get('record_sha256')
    if not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest):
        return False
    payload = dict(rec)
    payload.pop('record_sha256', None)
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest() == digest


def _classify_auto_climb_role(rec):
    role = rec.get('comparison_role')
    if not isinstance(role, str):
        return None
    if role == 'practice_baseline':
        return 'baseline', 'practice', None, 'case_result'
    if role == 'candidate_practice':
        return 'challenger', 'practice', None, 'case_result'
    if role.startswith('validation_baseline:'):
        return 'baseline', 'validation', role.split(':', 1)[1], 'transfer_result'
    if role.startswith('candidate_validation:'):
        return 'challenger', 'validation', role.split(':', 1)[1], 'transfer_result'
    return None


def _envelope_summary(envelope):
    if not isinstance(envelope, dict):
        return None
    parts = []
    if type(envelope.get('max_duration_seconds')) is int:
        parts.append(f"{envelope['max_duration_seconds']}s cap")
    if type(envelope.get('max_experiments')) is int:
        parts.append(f"{envelope['max_experiments']} experiments max")
    if type(envelope.get('max_model_downloads')) is int:
        parts.append(f"{envelope['max_model_downloads']} download(s) max")
    if isinstance(envelope.get('permissions'), str):
        parts.append(f"permissions: {envelope['permissions']}")
    return ' · '.join(parts) if parts else None


def _auto_climb_verdict(raw_verdict, failure_code=None):
    if failure_code in ('restore-failed', 'model-restore-failed'):
        return 'restore_failed'
    if raw_verdict == 'kept':
        return 'kept'
    if raw_verdict == 'restored':
        return 'rejected'
    if raw_verdict == 'practice-only':
        return 'inconclusive'
    if raw_verdict == 'skipped':
        return 'rejected'
    if raw_verdict == 'failed':
        return 'interrupted'
    return None


def _emit_restore(emitter, event_id_prefix, restore_info, *, time=None, phase='recovery',
                  verified_state='complete', allow_revision=False):
    if not isinstance(restore_info, dict):
        return None
    status = restore_info.get('status')
    expected = restore_info.get('expected_hash')
    actual = restore_info.get('actual_hash')
    reason = _clean(restore_info.get('reason'), 160)
    if status == 'verified' and _hashes_verified(expected, actual):
        return emitter.emit(
            _stable_id(event_id_prefix, 'restore-verified'),
            phase, verified_state, 'restore_verified',
            {'role': 'host', 'label': 'Host verifier'},
            {
                'expected_hash': expected.lower(),
                'actual_hash': actual.lower(),
                'verified_outcome': 'Baseline restored and SHA-256 hash verified exact match.',
                'summary': 'Baseline restored; SHA-256 hash verified exact match.',
            },
            time=time,
            evidence_refs=[{'kind': 'hash', 'id': actual.lower()[:16], 'label': 'Verified baseline hash'}],
            allow_revision=allow_revision,
        )
    mismatched = (_valid_sha256(expected) and _valid_sha256(actual)
                  and expected.lower() != actual.lower())
    if status == 'unverified' and mismatched:
        # The host accepted this restore (it ignores line endings). Neither claim an
        # exact match nor announce a halt that did not happen.
        return emitter.emit(
            _stable_id(event_id_prefix, 'restore-unverified'),
            phase, verified_state, 'restore_unverified',
            {'role': 'host', 'label': 'Host verifier'},
            {'summary': 'Argos accepted the restore, but the file is not byte-identical. Restore not verified.'},
            time=time,
            allow_revision=allow_revision,
        )
    if status == 'failed' or mismatched:
        facts = {
            'verified_outcome': (
                f'Restore failed ({reason}); further experiments halted.'
                if reason else 'Restore hash mismatch — further experiments halted.'
            ),
            'summary': (
                f'HARD STOP: baseline restore failed ({reason}).'
                if reason else 'HARD STOP: restored file hash did not match expected baseline snapshot.'
            ),
        }
        if _valid_sha256(expected):
            facts['expected_hash'] = expected.lower()
        if _valid_sha256(actual):
            facts['actual_hash'] = actual.lower()
        return emitter.emit(
            _stable_id(event_id_prefix, 'restore-failed'),
            phase, 'interrupted', 'restore_failed',
            {'role': 'host', 'label': 'Host verifier'},
            facts,
            time=time,
            allow_revision=allow_revision,
        )
    # No hash pair recorded (e.g. model restore or missing snapshot): never claim verified restore.
    return None


def _emit_blocked(emitter, exp_id):
    """A later recovery step failed, so a restored file alone must not read as recovered."""
    text = 'Recovery did not finish: Argos is blocked and needs the owner.'
    last = emitter.last_event()
    if last and last['kind'] == 'session_blocked':
        return None
    return emitter.emit(
        _stable_id(exp_id, 'blocked', str(emitter.max_seq + 1)),
        'recovery', 'interrupted', 'session_blocked',
        {'role': 'host', 'label': 'Auto Climb host'},
        {'reason': text, 'summary': text},
    )


def record_auto_climb(home, session, *, event=None, history_item=None, restore_info=None,
                      owner_action=None, before_hash=None, after_hash=None, now=None):
    """Record events for one current Auto Climb experiment (never bulk-imports history)."""
    if not isinstance(session, dict):
        return {'status': 'skipped', 'reason': 'missing-session', 'appended': 0, 'duplicates': 0}
    session_id = session.get('session_id')
    if not isinstance(session_id, str) or not session_id:
        return {'status': 'skipped', 'reason': 'missing-session-id', 'appended': 0, 'duplicates': 0}
    candidate = _auto_climb_candidate(session, history_item, allow_last_history=(owner_action == 'undo'))
    if not isinstance(candidate, dict) or not isinstance(candidate.get('id'), str) or not candidate['id']:
        return {'status': 'skipped', 'reason': 'no-active-experiment', 'appended': 0, 'duplicates': 0}

    candidate_id = candidate['id']
    exp_id = _auto_climb_exp_id(session_id, candidate_id)
    emitter = _Emitter(home, exp_id, now=now)

    raw_proposed_by = (
        (history_item.get('proposed_by') if isinstance(history_item, dict) else None)
        or candidate.get('proposed_by')
    )
    actor, proposer_label = _actor_from_proposed_by(raw_proposed_by, default_label='Auto Climb host')
    phase_now = session.get('phase') or 'running'
    curriculum = _clean(session.get('curriculum_version'), 80)
    change_kind_raw = str(candidate.get('kind') or '').lower().strip()
    change_kind = _AUTO_CLIMB_CHANGE_KIND_MAP.get(change_kind_raw)
    active_model = ((session.get('active_model') or {}).get('model')
                    if isinstance(session.get('active_model'), dict) else None)

    # 1. Hypothesis / proposal (only facts present in the candidate record).
    hyp_facts = {
        'title': _clean(candidate.get('title') or candidate_id, 120),
    }
    if candidate.get('rationale'):
        hyp_facts['hypothesis'] = _clean(candidate['rationale'], evolution.MAX_IDEA)
        hyp_facts['summary'] = _clean(candidate['rationale'])
    elif candidate.get('title'):
        hyp_facts['summary'] = f"Proposal recorded: {_clean(candidate['title'], 120)}"
    if candidate.get('change'):
        hyp_facts['declared_difference'] = _clean(candidate['change'])
    if change_kind:
        hyp_facts['change_kind'] = change_kind
    if proposer_label:
        hyp_facts['proposer'] = proposer_label
    if curriculum:
        hyp_facts['suite'] = curriculum
    hyp_time = (
        (history_item.get('timestamp') if isinstance(history_item, dict) else None)
        or session.get('created_at')
    )
    hyp_state = 'paused' if phase_now == 'paused' else 'running'
    emitter.emit(
        _stable_id(exp_id, 'hypothesis'),
        'weakness', hyp_state, 'hypothesis', actor, hyp_facts,
        time=hyp_time,
    )

    # 2. Gather only the suite runs linked to this single experiment.
    suite_runs = session.get('suite_runs') if isinstance(session.get('suite_runs'), dict) else {}
    run_ids = _auto_climb_run_refs(session, candidate_id, history_item)
    valid_runs = []
    for rid in run_ids:
        rec = suite_runs.get(rid)
        if not isinstance(rec, dict) or not _suite_run_valid(rec):
            continue
        cls = _classify_auto_climb_role(rec)
        if cls is None:
            continue
        valid_runs.append((rid, rec, cls))
    valid_runs.sort(key=lambda item: (item[1].get('started_at') or '', item[0]))

    # Identify superseded runs when an interrupted/partial/failed run was later retried
    # for the exact same (arm, comparison_role).
    latest_by_role = {}
    for rid, rec, cls in valid_runs:
        role_key = (cls[0], rec.get('comparison_role'))
        latest_by_role[role_key] = rid
    superseded_run_ids = set()
    for rid, rec, cls in valid_runs:
        role_key = (cls[0], rec.get('comparison_role'))
        if latest_by_role.get(role_key) != rid and rec.get('status') in ('interrupted', 'partial', 'failed'):
            superseded_run_ids.add(rid)

    # 3. Setup / config_verified (never invent ctx/max_tokens/timeout_s or unrecorded hashes).
    if valid_runs or _valid_sha256(before_hash) or isinstance(session.get('mutation'), dict):
        base_hash = before_hash if _valid_sha256(before_hash) else None
        chall_hash = after_hash if _valid_sha256(after_hash) else None
        if chall_hash is None and change_kind == 'model':
            chall_hash = _normalize_digest(candidate.get('manifest_digest'))
        if base_hash is None:
            for _rid, rec, cls in valid_runs:
                if cls[0] == 'baseline' and _valid_sha256(rec.get('instructions_sha256')):
                    base_hash = rec['instructions_sha256'].lower()
                    break
        if chall_hash is None:
            for _rid, rec, cls in valid_runs:
                if cls[0] == 'challenger' and _valid_sha256(rec.get('instructions_sha256')):
                    chall_hash = rec['instructions_sha256'].lower()
                    break
        base_run_id = next((rid for rid, _rec, cls in valid_runs
                            if cls[0] == 'baseline' and cls[1] == 'practice' and rid not in superseded_run_ids), None)
        chall_run_id = next((rid for rid, _rec, cls in valid_runs
                             if cls[0] == 'challenger' and cls[1] == 'practice' and rid not in superseded_run_ids), None)
        chall_model = candidate.get('tag') if change_kind == 'model' and candidate.get('tag') else active_model
        # Count planned total from observed non-superseded runs only (never invent counts).
        arm_totals = {'baseline': 0, 'challenger': 0}
        arm_seen_roles = {'baseline': set(), 'challenger': set()}
        for rid, rec, cls in valid_runs:
            if rid in superseded_run_ids:
                continue
            rname = rec.get('comparison_role')
            tc = rec.get('task_count')
            if rname not in arm_seen_roles[cls[0]] and type(tc) is int and tc > 0:
                arm_seen_roles[cls[0]].add(rname)
                arm_totals[cls[0]] += tc

        base_arm = {'label': 'Baseline', 'settings': {}, 'verified': False}
        chall_arm = {'label': 'Challenger', 'settings': {}, 'verified': False}
        if active_model:
            base_arm['model'] = _clean(active_model, 120)
        if chall_model:
            chall_arm['model'] = _clean(chall_model, 120)
        if base_hash:
            base_arm['config_hash'] = base_hash
        if chall_hash:
            chall_arm['config_hash'] = chall_hash
        if _short_id(base_run_id):
            base_arm['run_id'] = base_run_id
        if _short_id(chall_run_id):
            chall_arm['run_id'] = chall_run_id
        if arm_totals['baseline'] > 0:
            base_arm['total_expected'] = arm_totals['baseline']
        if arm_totals['challenger'] > 0:
            chall_arm['total_expected'] = arm_totals['challenger']
        setup_facts = {
            'frozen_rule': _AUTO_CLIMB_FROZEN_RULE,
            'baseline': base_arm,
            'challenger': chall_arm,
            'summary': 'Recorded baseline and challenger setup (ctx, output limit, and timeout unrecorded in Auto Climb).',
        }
        if candidate.get('change'):
            setup_facts['declared_difference'] = _clean(candidate['change'])
        env_text = _envelope_summary(session.get('approved_envelope'))
        if env_text:
            setup_facts['authorized_limits'] = env_text
        if curriculum:
            setup_facts['suite'] = curriculum
        if change_kind == 'prompt':
            setup_facts['implementer'] = 'Auto Climb instruction staging'
        elif change_kind == 'model':
            setup_facts['implementer'] = 'Auto Climb model selection'
        setup_refs = []
        if base_hash:
            setup_refs.append({'kind': 'hash', 'id': base_hash[:16], 'label': 'Baseline hash'})
        if chall_hash:
            setup_refs.append({'kind': 'hash', 'id': chall_hash[:16], 'label': 'Challenger hash'})
        mutation = session.get('mutation') if isinstance(session.get('mutation'), dict) else {}
        setup_time = mutation.get('staged_at') or (valid_runs[0][1].get('started_at') if valid_runs else None)
        emitter.emit(
            _stable_id(exp_id, 'setup'),
            'setup', 'running', 'config_verified',
            {'role': 'host', 'label': 'Auto Climb host'},
            setup_facts,
            time=setup_time,
            evidence_refs=setup_refs,
            allow_revision=True,
        )

    # 4. Per-case results (only allowlisted fields from checksum-valid suite_runs).
    val_chall_runs = [rid for rid, rec, cls in valid_runs
                      if cls[0] == 'challenger' and cls[1] == 'validation' and rid not in superseded_run_ids]
    val_done = (isinstance(history_item, dict) and history_item.get('validation_comparison') is not None)
    last_val_chall_rid = val_chall_runs[-1] if (val_done and val_chall_runs) else None
    for rid, rec, (arm, stage, partition_id, ev_kind) in valid_runs:
        is_sup = rid in superseded_run_ids
        items = rec.get('items') if isinstance(rec.get('items'), list) else []
        run_status = rec.get('status')
        run_time = rec.get('finished_at') or rec.get('started_at')
        run_suite = _clean(f'{curriculum}:{partition_id}' if curriculum and partition_id
                           else (partition_id or curriculum or stage), 80)
        for idx, item in enumerate(items):
            if not isinstance(item, dict) or not isinstance(item.get('task_id'), str):
                continue
            task_id = item['task_id']
            case_id = f'{partition_id}:{task_id}' if partition_id else task_id
            passed = item.get('passed')
            if type(passed) is not bool:
                continue
            outcome = 'pass' if passed else 'fail'
            notes = []
            if stage == 'validation':
                notes.append('bundled disjoint validation partition (synthetic, not owner-task validation)')
            checks = item.get('checks')
            if not passed and isinstance(checks, dict):
                failed_checks = [k for k, v in checks.items() if v is False and isinstance(k, str) and _SAFE_CHECK_RE.fullmatch(k)]
                if failed_checks:
                    notes.append('failed checks: ' + ', '.join(failed_checks[:6]))
            if is_sup:
                notes.append('superseded by later attempt after interruption')
            case_facts = {
                'arm': arm,
                'stage': stage,
                'case_id': case_id,
                'suite': run_suite,
                'outcome': outcome,
                'finished': True,
                'graded': True,
                'superseded': is_sup,
            }
            elapsed_s = _safe_elapsed(item.get('elapsed_seconds'))
            if elapsed_s is not None:
                case_facts['elapsed_s'] = elapsed_s
            if notes:
                case_facts['note'] = _clean(' · '.join(notes))
            if ev_kind == 'transfer_result' and rid == last_val_chall_rid and idx == len(items) - 1:
                case_facts['stage_complete'] = True
            refs = [{'kind': 'run', 'id': rid, 'label': f'{arm} {stage} run'}] if _short_id(rid) else []
            emitter.emit(
                _stable_id(exp_id, 'case', arm, stage, rid, case_id),
                'transfer' if stage == 'validation' else 'running',
                'running',
                ev_kind,
                {'role': 'host', 'label': 'Auto Climb evaluator'},
                case_facts,
                time=run_time,
                run_id=_short_id(rid),
                evidence_refs=refs,
                allow_revision=True,
            )
        if run_status == 'interrupted' and not is_sup:
            emitter.emit(
                _stable_id(exp_id, 'interrupted', rid),
                'running', 'interrupted', 'run_interrupted',
                {'role': 'host', 'label': 'Auto Climb host'},
                {
                    'arm': arm,
                    'stage': stage,
                    'summary': _clean(rec.get('interruption') or 'Evaluation run interrupted before completion.'),
                },
                time=run_time,
                run_id=_short_id(rid),
                evidence_refs=[{'kind': 'run', 'id': rid}] if _short_id(rid) else [],
            )

    # 5. Owner overrides & lifecycle transitions (pause, resume, stop, skip, undo).
    if owner_action in ('pause', 'resume', 'stop'):
        last = emitter.last_event()
        last_action = (last.get('facts') or {}).get('action') if last and last.get('kind') == 'owner_override' else None
        if last_action != owner_action:
            count = emitter.count_owner_action(owner_action) + 1
            state_map = {'pause': 'paused', 'resume': 'running', 'stop': 'interrupted'}
            msg_map = {
                'pause': 'Owner paused Auto Climb session.',
                'resume': 'Owner resumed Auto Climb session.',
                'stop': 'Owner stopped Auto Climb session.',
            }
            emitter.emit(
                _stable_id(exp_id, 'owner', owner_action, str(count)),
                'running', state_map[owner_action], 'owner_override',
                {'role': 'owner', 'label': 'Owner'},
                {'action': owner_action, 'reason': msg_map[owner_action], 'summary': msg_map[owner_action]},
            )
    elif event == 'recovered':
        rec_state = 'interrupted' if phase_now == 'blocked' else 'paused'
        emitter.emit(
            _stable_id(exp_id, 'recovered', str(len(valid_runs)), phase_now),
            'running', rec_state, 'session_recovered',
            {'role': 'host', 'label': 'Auto Climb host'},
            {'summary': _clean(session.get('message') or 'Session recovered after restart.')},
        )
        _emit_restore(emitter, f'{exp_id}:recovery', restore_info, phase='recovery', verified_state=rec_state)

    # 6. Decision and recovery (for the current experiment only).
    if isinstance(history_item, dict):
        raw_verdict = history_item.get('verdict')
        reason = _clean(history_item.get('reason'))
        mapped_verdict = _auto_climb_verdict(raw_verdict, session.get('failure_code'))
        if raw_verdict == 'restored' and history_item.get('validation_comparison') is None:
            emitter.emit(
                _stable_id(exp_id, 'transfer-blocked'),
                'transfer', 'running', 'transfer_blocked',
                {'role': 'host', 'label': 'Auto Climb gate'},
                {
                    'reason': reason or 'Practice gate not met; validation partitions were not run.',
                    'unblock_requirement': 'Meet practice gain threshold (>=2 gains, 0 regressions) before validation.',
                },
                time=history_item.get('timestamp'),
            )
        if mapped_verdict is not None:
            ev_refs = [{'kind': 'run', 'id': rid} for rid in run_ids if _short_id(rid)][:12]
            if isinstance(restore_info, dict) and _hashes_verified(
                    restore_info.get('expected_hash'), restore_info.get('actual_hash')):
                verified_outcome = 'Baseline restored and SHA-256 hash verified exact match.'
            elif isinstance(restore_info, dict) and restore_info.get('status') == 'failed':
                verified_outcome = 'Baseline restore failed — halted for owner inspection.'
            elif raw_verdict == 'skipped':
                verified_outcome = 'Skipped before staging; no file or model changed.'
            else:
                verified_outcome = 'Restore reported; no matching SHA-256 hash pair was recorded.'
            rec_map = {
                'kept': 'Keep candidate (subject to owner authorization).',
                'restored': 'Reject candidate and restore baseline.',
                'practice-only': 'Restore candidate; bundled suites do not measure an owner-selected task.',
                'skipped': 'Skip proposal without running.',
                'failed': 'Stop attempt and preserve baseline.',
            }
            dec_actor = ({'role': 'owner', 'label': 'Owner'}
                         if raw_verdict == 'skipped'
                         else {'role': 'host', 'label': 'Auto Climb rule engine'})
            owner_dec = ('Skipped by owner' if raw_verdict == 'skipped'
                         else 'Not promoted — candidate restored' if raw_verdict == 'practice-only'
                         else None)
            dec_state = 'interrupted' if mapped_verdict in ('interrupted', 'restore_failed') else 'complete'
            dec_facts = {
                'rule': _AUTO_CLIMB_FROZEN_RULE,
                'evidence': f'auto_climb verdict: {raw_verdict}' + (f' · {reason}' if reason else ''),
                'recommendation': rec_map.get(raw_verdict, 'Review saved evidence.'),
                'verdict': mapped_verdict,
                'verified_outcome': verified_outcome,
            }
            if owner_dec:
                dec_facts['owner_decision'] = owner_dec
            if reason:
                dec_facts['summary'] = f'Decision ({mapped_verdict.replace("_", " ")}): {reason}'
            emitter.emit(
                _stable_id(exp_id, 'decision'),
                'decision', dec_state, 'decision', dec_actor, dec_facts,
                time=history_item.get('timestamp'),
                evidence_refs=ev_refs,
                allow_revision=True,
            )
        _emit_restore(emitter, f'{exp_id}:recovery', restore_info, time=history_item.get('timestamp'))
    elif restore_info is not None:
        if owner_action == 'undo':
            undo_idx = emitter.count_owner_action('undo') + 1
            emitter.emit(
                _stable_id(exp_id, 'owner', 'undo', str(undo_idx)),
                'recovery',
                'interrupted' if restore_info.get('status') == 'failed' else 'complete',
                'owner_override',
                {'role': 'owner', 'label': 'Owner'},
                {'action': 'undo', 'reason': 'Owner requested Undo to initial session baseline.'},
            )
            _emit_restore(emitter, f'{exp_id}:recovery-undo-{undo_idx}', restore_info, phase='recovery')
            if phase_now == 'blocked' and restore_info.get('status') != 'failed':
                _emit_blocked(emitter, exp_id)
        else:
            vstate = 'interrupted' if (owner_action == 'stop' or phase_now == 'stopped') else 'complete'
            _emit_restore(emitter, f'{exp_id}:recovery', restore_info, phase='recovery', verified_state=vstate)
            if phase_now == 'blocked' and restore_info.get('status') != 'failed':
                _emit_blocked(emitter, exp_id)

    return emitter.summary()


def _read_json_bounded(path, limit=1024 * 1024):
    target = storage.safe_local(Path(path))
    if not target.is_file() or target.is_symlink() or target.stat().st_size > limit:
        return None
    try:
        value = json.loads(target.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, UnicodeError):
        return None


def _extract_generation_settings(settings_or_receipt):
    """Extract only actually recorded ctx/max_tokens/think; never invent timeout_s."""
    out = {}
    if not isinstance(settings_or_receipt, dict):
        return out
    gen = settings_or_receipt.get('configured_generation')
    if not isinstance(gen, dict):
        return out
    defaults = gen.get('defaults') if isinstance(gen.get('defaults'), dict) else {}
    def_params = gen.get('default_params') if isinstance(gen.get('default_params'), dict) else {}
    model_params = gen.get('model_params') if isinstance(gen.get('model_params'), dict) else {}
    prov_params = gen.get('provider_model_params') if isinstance(gen.get('provider_model_params'), dict) else {}
    meta = ((settings_or_receipt.get('model') or {}).get('metadata')
            if isinstance(settings_or_receipt.get('model'), dict) else {})
    if not isinstance(meta, dict):
        meta = {}
    for candidate in (prov_params.get('num_ctx'), model_params.get('num_ctx'),
                      def_params.get('num_ctx'), defaults.get('contextTokens'),
                      meta.get('contextTokens')):
        if type(candidate) is int and candidate > 0:
            out['ctx'] = candidate
            break
    for candidate in (prov_params.get('num_predict'), prov_params.get('maxTokens'),
                      model_params.get('num_predict'), model_params.get('maxTokens'),
                      def_params.get('num_predict'), def_params.get('maxTokens'),
                      gen.get('provider_maxTokens'), meta.get('maxTokens')):
        if type(candidate) is int and candidate > 0:
            out['max_tokens'] = candidate
            break
    for candidate in (prov_params.get('think'), model_params.get('think'),
                      def_params.get('think'), defaults.get('thinkingDefault')):
        if type(candidate) is bool or (isinstance(candidate, str) and candidate):
            out['think'] = candidate
            break
    return out


def _read_snapshot_settings(directory):
    raw_path = storage.safe_local(directory / 'openclaw.json')
    if not raw_path.is_file() or raw_path.is_symlink() or raw_path.stat().st_size > 1024 * 1024:
        return {}
    try:
        raw = json.loads(raw_path.read_text(encoding='utf-8'))
        receipt = evaluation_context.receipt_from(evaluation_context.configuration_from(raw))
        return _extract_generation_settings(receipt)
    except (OSError, ValueError, KeyError, TypeError, UnicodeError):
        return {}


def _load_ic_run(directory, run_id, *, is_baseline_slot=False):
    if not isinstance(run_id, str) or not _CHANGE_ID_RE.fullmatch(run_id):
        return None
    candidates = [directory / 'evidence' / f'{run_id}.json']
    if is_baseline_slot:
        candidates.append(directory / 'baseline.json')
    for path in candidates:
        data = _read_json_bounded(path, limit=results.LIMIT)
        if data is None:
            continue
        try:
            validated = results.validate(data)
        except (ValueError, TypeError, KeyError):
            continue
        if validated.get('id') == run_id and validated.get('kind') == 'ability':
            return validated
    return None


def record_instruction_change(home, change_id, *, event=None, restore_info=None, now=None):
    """Record events for one single instruction-changes/<change_id> directory."""
    if not isinstance(change_id, str) or not _CHANGE_ID_RE.fullmatch(change_id):
        return {'status': 'skipped', 'reason': 'invalid-change-id', 'appended': 0, 'duplicates': 0}
    directory = storage.safe_local(Path(home) / '.local/state/argos-live/instruction-changes' / change_id)
    intent = _read_json_bounded(directory / 'intent.json', limit=256 * 1024)
    if intent is None:
        return {'status': 'skipped', 'reason': 'missing-intent', 'appended': 0, 'duplicates': 0}

    exp_id = f'ic-{change_id}'
    emitter = _Emitter(home, exp_id, now=now)
    is_external = intent.get('kind') == 'external-adoption'
    applied = _read_json_bounded(directory / 'applied.json', limit=64 * 1024)
    resolved = _read_json_bounded(directory / 'resolved.json', limit=256 * 1024)

    # 1. Hypothesis / external adoption notice.
    # intent.json carries NO author field; never credit Argos without a recorded author.
    raw_author = intent.get('proposed_by')
    if is_external:
        actor = {'role': 'host', 'label': 'Instruction adoption recorder'}
        proposer_label = 'External edit (unattributed agent or owner)'
        implementer_label = 'External edit (unattributed)'
        title = 'External instruction edit (adopted)'
        hyp_text = _clean(intent.get('reason'))
    else:
        actor, proposer_label = _actor_from_proposed_by(raw_author, default_label='Instruction journal')
        implementer_label = 'Managed instruction tool'
        title = f'Instruction change {change_id[:8]}'
        hyp_text = _clean(intent.get('hypothesis'), evolution.MAX_IDEA)

    hyp_facts = {'title': title, 'change_kind': 'prompt', 'implementer': implementer_label}
    if proposer_label:
        hyp_facts['proposer'] = proposer_label
    if hyp_text:
        hyp_facts['hypothesis'] = hyp_text
        hyp_facts['summary'] = hyp_text
    else:
        hyp_facts['summary'] = f'{title} recorded.'
    hyp_refs = [{'kind': 'change', 'id': change_id, 'label': 'Instruction change'}]
    emitter.emit(
        _stable_id(exp_id, 'hypothesis'),
        'weakness', 'running', 'hypothesis', actor, hyp_facts,
        time=intent.get('observed'),
        parent_experiment_id=(f"ic-{intent['previous_id']}"
                              if isinstance(intent.get('previous_id'), str)
                              and _CHANGE_ID_RE.fullmatch(intent['previous_id']) else None),
        evidence_refs=hyp_refs,
    )

    # 2. Collect referenced runs (baseline & candidate) without inventing missing ones.
    if resolved is not None:
        base_ids = [r for r in (resolved.get('baseline_ids') or []) if isinstance(r, str)]
        cand_ids = [r for r in (resolved.get('candidate_ids') or []) if isinstance(r, str)]
    else:
        base_ids = ([intent['baseline_id']] if isinstance(intent.get('baseline_id'), str)
                    else [r for r in (intent.get('baseline_ids') or []) if isinstance(r, str)])
        cand_ids = [r for r in (intent.get('candidate_ids') or []) if isinstance(r, str)]

    base_runs = []
    for idx, rid in enumerate(base_ids, 1):
        run = _load_ic_run(directory, rid, is_baseline_slot=(idx == 1 or rid == intent.get('baseline_id')))
        if run is not None:
            base_runs.append((idx, rid, run))
    cand_runs = []
    for idx, rid in enumerate(cand_ids, 1):
        run = _load_ic_run(directory, rid)
        if run is not None:
            cand_runs.append((idx, rid, run))

    # 3. Setup / config_verified from immutable intent/applied/openclaw.json records.
    snap_settings = _read_snapshot_settings(directory)
    base_settings = (_extract_generation_settings(base_runs[0][2].get('settings'))
                     if base_runs else dict(snap_settings))
    cand_settings = (_extract_generation_settings(cand_runs[0][2].get('settings'))
                     if cand_runs else dict(snap_settings))
    if not base_settings:
        base_settings = dict(snap_settings)
    if not cand_settings:
        cand_settings = dict(snap_settings)
    # timeout_s is never recorded in argos-bench/1 or openclaw.json snapshots.
    settings_fully_verified = False

    before_sha = intent.get('before_sha256')
    after_sha = (applied.get('sha256') if isinstance(applied, dict) and _valid_sha256(applied.get('sha256'))
                 else intent.get('after_sha256'))
    base_arm = {'label': 'Baseline', 'settings': base_settings, 'verified': settings_fully_verified}
    chall_arm = {'label': 'Challenger', 'settings': cand_settings, 'verified': settings_fully_verified}
    if _valid_sha256(before_sha):
        base_arm['config_hash'] = before_sha.lower()
    if _valid_sha256(after_sha):
        chall_arm['config_hash'] = after_sha.lower()
    if base_runs:
        base_arm['model'] = _clean(base_runs[0][2].get('model'), 120)
        base_arm['run_id'] = base_runs[0][1]
        base_arm['total_expected'] = sum(
            r['coverage']['total'] for _i, _rid, r in base_runs
            if isinstance(r.get('coverage'), dict) and type(r['coverage'].get('total')) is int
        )
    if cand_runs:
        chall_arm['model'] = _clean(cand_runs[0][2].get('model'), 120)
        chall_arm['run_id'] = cand_runs[0][1]
        chall_arm['total_expected'] = sum(
            r['coverage']['total'] for _i, _rid, r in cand_runs
            if isinstance(r.get('coverage'), dict) and type(r['coverage'].get('total')) is int
        )
    policy = intent.get('keep_policy') if isinstance(intent.get('keep_policy'), dict) else {}
    policy_id = _clean(policy.get('id'), 80)
    suite_name = (_clean(base_runs[0][2].get('suite_version') or base_runs[0][2].get('suite'), 80)
                  if base_runs else None)
    setup_facts = {
        'baseline': base_arm,
        'challenger': chall_arm,
        'implementer': implementer_label,
        'declared_difference': ('Adopted external AGENTS.md edit (exact diff omitted).'
                                if is_external else 'Single bounded AGENTS.md edit (patch text omitted).'),
        'summary': 'Recorded baseline and challenger snapshots (runtime timeout limit unrecorded).',
    }
    if policy_id:
        setup_facts['frozen_rule'] = f'Host keep policy {policy_id}'
    if suite_name:
        setup_facts['suite'] = suite_name
    setup_refs = [{'kind': 'change', 'id': change_id, 'label': 'Instruction change'}]
    if _valid_sha256(before_sha):
        setup_refs.append({'kind': 'hash', 'id': before_sha.lower()[:16], 'label': 'Baseline hash'})
    if _valid_sha256(after_sha):
        setup_refs.append({'kind': 'hash', 'id': after_sha.lower()[:16], 'label': 'Challenger hash'})
    emitter.emit(
        _stable_id(exp_id, 'setup'),
        'setup', 'running', 'config_verified',
        {'role': 'host', 'label': 'Instruction journal'},
        setup_facts,
        time=(applied.get('observed') if isinstance(applied, dict) else None) or intent.get('observed'),
        evidence_refs=setup_refs,
        allow_revision=True,
    )

    # 4. Per-case scores (never copy output, prompt, or raw text).
    has_heldout_partition = False
    for arm, group in (('baseline', base_runs), ('challenger', cand_runs)):
        for rep_idx, rid, run in group:
            r_suite = _clean(run.get('suite_version') or run.get('suite'), 80)
            for item in run.get('items') or []:
                if not isinstance(item, dict) or not isinstance(item.get('item_id'), str):
                    continue
                item_id = item['item_id']
                partition = item.get('partition')
                if partition == 'heldout':
                    has_heldout_partition = True
                # Keep repeat runs distinct so r2 never overwrites r1.
                case_id = (f'r{rep_idx}:{partition}:{item_id}'
                           if partition in ('practice', 'heldout')
                           else f'r{rep_idx}:{item_id}')
                raw_outcome = item.get('outcome')
                outcome = 'pass' if raw_outcome == 'pass' else 'fail'
                notes = []
                if raw_outcome != 'pass' and isinstance(raw_outcome, str):
                    notes.append(f'scorer outcome: {raw_outcome}')
                if partition == 'heldout':
                    notes.append('bundled heldout partition (internal transfer signal, not independent validation)')
                if isinstance(item.get('category'), str) and _SAFE_CHECK_RE.fullmatch(item['category']):
                    notes.append(f"category: {item['category']}")
                case_facts = {
                    'arm': arm,
                    'stage': 'practice',
                    'case_id': case_id,
                    'suite': r_suite or 'ability-suite',
                    'outcome': outcome,
                    'finished': True,
                    'graded': True,
                    'superseded': False,
                }
                elapsed_s = _safe_elapsed(item.get('latency_seconds'))
                if elapsed_s is not None:
                    case_facts['elapsed_s'] = elapsed_s
                if notes:
                    case_facts['note'] = _clean(' · '.join(notes))
                emitter.emit(
                    _stable_id(exp_id, 'case', arm, rid, case_id),
                    'running', 'running', 'case_result',
                    {'role': 'host', 'label': 'Ability evaluator'},
                    case_facts,
                    time=run.get('created'),
                    run_id=rid,
                    evidence_refs=[{'kind': 'run', 'id': rid, 'label': f'{arm} run'}],
                )

    # 5. Transfer note: bundled held-out suites are internal signals, not independent validation.
    if resolved is not None:
        action = resolved.get('action')
        emitter.emit(
            _stable_id(exp_id, 'transfer-blocked'),
            'transfer', 'running', 'transfer_blocked',
            {'role': 'host', 'label': 'Instruction journal'},
            {
                'reason': (
                    'Bundled held-out partition is an internal transfer signal, not independent validation on fresh households.'
                    if has_heldout_partition else
                    'No independent validation on fresh unseen households was recorded.'
                ),
                'unblock_requirement': 'Run paired comparison on fresh unseen households with an independent reviewer.',
            },
            time=resolved.get('observed'),
        )

        # 6. Decision and recovery.
        result_sha = resolved.get('result_sha256')
        rejected_code = _clean(resolved.get('rejected_evidence_code'), 80)
        if action == 'keep':
            verdict = 'kept' if resolved.get('qualified_experiment') is True else 'inconclusive'
            verified_outcome = (
                'Kept under host policy; independent_gain_verified is false (owner promotion still required).'
                if verdict == 'kept' else
                'Kept without full qualification flag.'
            )
            recommendation = 'Host keep policy satisfied; independent validation still open.'
        elif action == 'restore':
            verdict = 'rejected' if rejected_code else 'restored'
            if _hashes_verified(before_sha, result_sha):
                verified_outcome = 'Baseline restored and SHA-256 hash verified exact match.'
            elif _valid_sha256(before_sha) and _valid_sha256(result_sha):
                verified_outcome = 'Restore reported, but SHA-256 hashes do not match.'
            else:
                verified_outcome = 'Restore reported; no matching SHA-256 hash pair was recorded.'
            recommendation = 'Reject candidate and restore baseline.' if rejected_code else 'Restore baseline.'
        elif action == 'adopted-external':
            verdict = 'inconclusive'
            verified_outcome = 'External edit adopted into journal for continuity; not a host-managed keep.'
            recommendation = 'Preserve evidence only; does not establish a verified gain.'
        else:
            verdict = None
            verified_outcome = None
            recommendation = None

        if verdict is not None:
            dec_facts = {
                'rule': (f'Host keep policy {policy_id}' if policy_id else 'Unrecorded'),
                'evidence': _clean(
                    f"action={action}; baseline_ids={len(base_ids)}; candidate_ids={len(cand_ids)}; "
                    f"qualified={bool(resolved.get('qualified_experiment'))}; "
                    f"independent_gain_verified={bool(resolved.get('independent_gain_verified'))}"
                    + (f'; rejected={rejected_code}' if rejected_code else '')
                ),
                'recommendation': recommendation,
                'verdict': verdict,
                'verified_outcome': verified_outcome,
            }
            ev_refs = ([{'kind': 'change', 'id': change_id}]
                       + [{'kind': 'run', 'id': rid} for rid in (base_ids + cand_ids) if _short_id(rid)][:12])
            emitter.emit(
                _stable_id(exp_id, 'decision'),
                'decision',
                'interrupted' if verdict == 'restore_failed' else 'complete',
                'decision',
                {'role': 'host', 'label': 'Instruction journal'},
                dec_facts,
                time=resolved.get('observed'),
                evidence_refs=ev_refs,
            )

        if action == 'restore':
            if _hashes_verified(before_sha, result_sha):
                _emit_restore(
                    emitter, f'{exp_id}:recovery',
                    {'status': 'verified', 'expected_hash': before_sha, 'actual_hash': result_sha},
                    time=resolved.get('observed'),
                )
            elif _valid_sha256(before_sha) and _valid_sha256(result_sha):
                _emit_restore(
                    emitter, f'{exp_id}:recovery',
                    {'status': 'failed', 'expected_hash': before_sha, 'actual_hash': result_sha,
                     'reason': 'result-hash-mismatch'},
                    time=resolved.get('observed'),
                )
    elif restore_info is not None:
        _emit_restore(emitter, f'{exp_id}:recovery', restore_info, phase='recovery')

    return emitter.summary()


def record_campaign_stop(home, outcomes, *, now=None):
    """Record an owner Stop override on the last change_id referenced in campaign outcomes."""
    if not isinstance(outcomes, list):
        return {'status': 'skipped', 'reason': 'no-outcomes', 'appended': 0, 'duplicates': 0}
    change_id = None
    for item in reversed(outcomes):
        if isinstance(item, dict) and isinstance(item.get('change_id'), str) and _CHANGE_ID_RE.fullmatch(item['change_id']):
            change_id = item['change_id']
            break
    if change_id is None:
        return {'status': 'skipped', 'reason': 'no-change-id', 'appended': 0, 'duplicates': 0}
    exp_id = f'ic-{change_id}'
    emitter = _Emitter(home, exp_id, now=now)
    if not emitter.ordered:
        return {'status': 'skipped', 'reason': 'change-not-recorded', 'appended': 0, 'duplicates': 0}
    last = emitter.last_event()
    if last and last.get('kind') == 'owner_override' and (last.get('facts') or {}).get('action') == 'stop':
        return emitter.summary()
    idx = emitter.count_owner_action('stop') + 1
    emitter.emit(
        _stable_id(exp_id, 'owner', 'stop', str(idx)),
        'running', 'interrupted', 'owner_override',
        {'role': 'owner', 'label': 'Owner'},
        {'action': 'stop', 'reason': 'Owner stopped campaign.', 'summary': 'Owner stopped campaign.'},
    )
    return emitter.summary()


def observe_auto_climb(home, session, **kwargs):
    """Best-effort observer wrapper; never raises into Auto Climb."""
    try:
        return record_auto_climb(home, session, **kwargs)
    except Exception:
        return {'status': 'observer_error'}


def observe_instruction_change(home, change_id, **kwargs):
    """Best-effort observer wrapper; never raises into instruction_changes."""
    try:
        return record_instruction_change(home, change_id, **kwargs)
    except Exception:
        return {'status': 'observer_error'}


def observe_campaign_stop(home, outcomes, **kwargs):
    """Best-effort observer wrapper; never raises into proctor_service."""
    try:
        return record_campaign_stop(home, outcomes, **kwargs)
    except Exception:
        return {'status': 'observer_error'}

"""Append-only event history and deterministic live/replay projection for EVO1.

Reuses existing Argos storage safety helpers and never executes tools, runs
models, edits instructions, or mutates settings. A replay calls the exact same
pure `project()` function on a sequence prefix (`at_seq`), so only facts known
at that event are exposed.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading

from . import storage

EVENT_SCHEMA = 'argos-evolution-event/1'
PROJECTION_SCHEMA = 'argos-evolution-view/1'
MAX_STORE_BYTES = 16 * 1024 * 1024
MAX_EVENT_BYTES = 16 * 1024
MAX_TEXT = 280
MAX_IDEA = 1024  # The same room an instruction change has for its hypothesis.
STALE_AFTER_S = 300

ID_RE = re.compile(r'^[a-zA-Z0-9._:-]{1,96}$')
SHA_RE = re.compile(r'^[a-fA-F0-9]{12,64}$')

PHASES = ('weakness', 'setup', 'running', 'transfer', 'decision', 'recovery', 'memory', 'correction', 'control')
STATES = ('running', 'idle', 'stale', 'paused', 'interrupted', 'complete')
ACTOR_ROLES = ('argos', 'host', 'owner', 'reviewer', 'engineer', 'rehearsal')
CONTENDERS = ('baseline', 'challenger')
VERDICTS = ('kept', 'rejected', 'inconclusive', 'interrupted', 'restored', 'restore_failed', 'awaiting_owner')
EVIDENCE_KINDS = ('run', 'change', 'snapshot', 'hash', 'suite', 'review', 'doc', 'case')

# Keys that must NEVER persist or appear in read-only Evolution feeds.
FORBIDDEN_KEYS = frozenset({
    'answer', 'answers', 'raw', 'raw_text', 'raw_output', 'output', 'outputs',
    'reasoning', 'thinking', 'hidden_reasoning', 'trace', 'raw_trace',
    'prompt', 'prompts', 'question', 'questions', 'instructions', 'rubric',
    'rubrics', 'answer_key', 'expected_answer', 'secret', 'secrets',
    'credential', 'credentials', 'token', 'api_key', 'password', 'passphrase',
    'owner_data', 'stderr_tail', 'stdout', 'stderr',
})

DEFAULT_STORE_REL = Path('.local/state/argos-live/evolution/events.jsonl')
_write_lock = threading.Lock()


class EvolutionError(ValueError):
    """Raised when an event violates schema, privacy, or path safety rules."""


def _clean_text(value, limit=MAX_TEXT):
    if not isinstance(value, str):
        return None
    cleaned = ''.join(ch for ch in value if ord(ch) >= 32 or ch in '\n\t').strip()
    cleaned = ' '.join(cleaned.split())
    return shorten(cleaned, limit) if cleaned else None


def shorten(text, limit):
    """Cut long text after a whole word and say so with an ellipsis."""
    if len(text) <= limit:
        return text
    head = text[:limit - 1]
    if ' ' in head[limit // 2:]:
        head = head.rsplit(' ', 1)[0]
    return head.rstrip(' ,;:') + '…'


def _valid_id(value):
    return isinstance(value, str) and bool(ID_RE.fullmatch(value))


def _parse_iso(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _sanitize_value(value, *, depth=0):
    if depth > 4:
        return None
    if value is None or type(value) is bool:
        return value
    if type(value) in (int, float):
        if value != value or value in (float('inf'), float('-inf')):
            return None
        return round(value, 3) if type(value) is float else value
    if isinstance(value, str):
        return _clean_text(value, MAX_TEXT)
    if isinstance(value, list):
        out = []
        for item in value[:64]:
            sanitized = _sanitize_value(item, depth=depth + 1)
            if sanitized is not None:
                out.append(sanitized)
        return out
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:48]:
            if not isinstance(k, str):
                continue
            low = k.lower()
            if low in FORBIDDEN_KEYS:
                continue
            out[k[:48]] = _clean_text(v, MAX_IDEA) if low == 'hypothesis' else _sanitize_value(v, depth=depth + 1)
        return out
    return None


def _canonical_hash(event):
    body = {k: v for k, v in event.items() if k not in ('received_at',)}
    raw = json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _sanitize_refs(refs):
    if not isinstance(refs, list):
        return []
    out = []
    for ref in refs[:24]:
        if not isinstance(ref, dict):
            continue
        kind = ref.get('kind')
        rid = ref.get('id')
        if kind not in EVIDENCE_KINDS or not _valid_id(rid):
            continue
        item = {'kind': kind, 'id': rid}
        lbl = _clean_text(ref.get('label'), 80)
        if lbl:
            item['label'] = lbl
        out.append(item)
    return out


def validate_event(raw):
    """Validate and sanitize one append-only EVO1 event record."""
    if not isinstance(raw, dict):
        raise EvolutionError('Event must be a JSON object')
    if raw.get('schema') != EVENT_SCHEMA:
        raise EvolutionError('Unsupported event schema')
    for key in ('event_id', 'experiment_id'):
        if not _valid_id(raw.get(key)):
            raise EvolutionError(f'Invalid {key}')
    seq = raw.get('seq')
    if type(seq) is not int or seq < 1 or seq > 1_000_000:
        raise EvolutionError('Invalid seq')
    dt = _parse_iso(raw.get('time'))
    if dt is None:
        raise EvolutionError('Timestamp must be timezone-aware ISO-8601')
    phase = raw.get('phase')
    if phase not in PHASES:
        raise EvolutionError('Invalid phase')
    state = raw.get('state')
    if state not in STATES:
        raise EvolutionError('Invalid state')
    kind = _clean_text(raw.get('kind'), 48)
    if not kind or not re.fullmatch(r'[a-z0-9_.-]{1,48}', kind):
        raise EvolutionError('Invalid kind')
    actor = raw.get('actor')
    if not isinstance(actor, dict) or actor.get('role') not in ACTOR_ROLES:
        raise EvolutionError('Invalid actor')
    actor_clean = {
        'role': actor['role'],
        'label': _clean_text(actor.get('label'), 80) or actor['role'].title(),
    }
    facts = _sanitize_value(raw.get('facts') or {})
    if not isinstance(facts, dict):
        facts = {}
    for key in ('arm', 'case_id', 'stage', 'verdict', 'outcome', 'summary', 'title', 'reason', 'action'):
        if facts.get(key) is not None and not isinstance(facts[key], str):
            raise EvolutionError(f'Invalid facts.{key}')
    out = {
        'schema': EVENT_SCHEMA,
        'event_id': raw['event_id'],
        'experiment_id': raw['experiment_id'],
        'seq': seq,
        'time': dt.isoformat().replace('+00:00', 'Z'),
        'phase': phase,
        'state': state,
        'kind': kind,
        'actor': actor_clean,
        'facts': facts,
        'evidence_refs': _sanitize_refs(raw.get('evidence_refs')),
    }
    for opt_id in ('parent_experiment_id', 'config_id', 'run_id', 'corrects_event_id'):
        val = raw.get(opt_id)
        if val is not None:
            if not _valid_id(val):
                raise EvolutionError(f'Invalid {opt_id}')
            out[opt_id] = val
    rev = raw.get('revision')
    if rev is not None:
        if type(rev) is not int or rev < 1 or rev > 10_000:
            raise EvolutionError('Invalid revision')
        out['revision'] = rev
    encoded = json.dumps(out, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    if len(encoded) > MAX_EVENT_BYTES:
        raise EvolutionError('Event exceeds size limit')
    return out


class EventStore:
    """Append-only local JSONL store with duplicate suppression and safe recovery."""

    def __init__(self, path):
        self.path = Path(path)

    def read_all(self):
        events = []
        corrupt = 0
        try:
            target = storage.safe_local(self.path)
            if not target.exists() or target.is_symlink() or not target.is_file():
                return events, corrupt
            if target.stat().st_size > MAX_STORE_BYTES:
                return events, 1
            raw = target.read_text(encoding='utf-8')
        except (OSError, ValueError, UnicodeError):
            return events, 1
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                events.append(validate_event(json.loads(line)))
            except (ValueError, TypeError, EvolutionError):
                corrupt += 1
        return events, corrupt

    def append(self, raw_event, *, known_new=False):
        """Append one event. A caller that has already checked for duplicates may skip the re-read."""
        event = validate_event(raw_event)
        with _write_lock:
            existing = [] if known_new else self.read_all()[0]
            ev_hash = _canonical_hash(event)
            for old in existing:
                if (old['experiment_id'] == event['experiment_id']
                        and old['event_id'] == event['event_id']
                        and old.get('revision', 1) == event.get('revision', 1)
                        and _canonical_hash(old) == ev_hash):
                    return {'status': 'duplicate', 'event': old}
            target = storage.safe_local(self.path)
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            line = (json.dumps(event, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode('utf-8')
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0)
            fd = os.open(target, flags, 0o600)
            with os.fdopen(fd, 'ab') as stream:
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())
            return {'status': 'appended', 'event': event}


def _hashes_match(expected, actual):
    return (isinstance(expected, str) and isinstance(actual, str)
            and bool(SHA_RE.fullmatch(expected)) and expected.lower() == actual.lower())


def _empty_arm(role):
    return {
        'role': role,
        'label': 'Baseline' if role == 'baseline' else 'Challenger',
        'config_id': None,
        'model': None,
        'config_hash': None,
        'settings': {},
        'verified': False,
        'attempts': 0,
        'finished': 0,
        'graded': 0,
        'ungraded': 0,
        'passes': 0,
        'fails': 0,
        'partials': 0,
        'timeouts': 0,
        'cutoffs': 0,
        'errors': 0,
        'superseded': 0,
        'total_expected': None,
        'elapsed_s': None,
        'cost_note': None,
        'critical_failures': None,
        'safety_flags': None,
        'citation_flags': None,
        'run_id': None,
        'last_case_id': None,
        'last_event_at': None,
        'complete': False,
    }


def _dedupe_events(events):
    """Deduplicate exact deliveries while preserving latest revision of an event_id."""
    duplicates = 0
    seen_hashes = set()
    by_event_id = {}
    ordered_ids = []
    corrections = 0
    for ev in sorted(events, key=lambda e: (e['seq'], e.get('revision', 1), e['time'], e['event_id'])):
        h = _canonical_hash(ev)
        if h in seen_hashes:
            duplicates += 1
            continue
        seen_hashes.add(h)
        eid = ev['event_id']
        if eid in by_event_id:
            old = by_event_id[eid]
            if ev.get('revision', 1) >= old.get('revision', 1):
                by_event_id[eid] = ev
                corrections += 1
            else:
                duplicates += 1
        else:
            by_event_id[eid] = ev
            ordered_ids.append(eid)
        if ev.get('corrects_event_id'):
            corrections += 1
    effective = [by_event_id[eid] for eid in ordered_ids]
    effective.sort(key=lambda e: (e['seq'], e['time'], e['event_id']))
    return effective, duplicates, corrections


def _known_at(events, at_seq):
    """Return the raw events that had been recorded when `at_seq` was the latest.

    A revision can reuse the sequence number of the event it corrects, so a
    revision written after the next sequence started is still in the future.
    """
    later = [_parse_iso(e['time']) for e in events if e['seq'] > at_seq]
    cutoff = min(later) if later else None
    return [e for e in events if e['seq'] <= at_seq
            and (cutoff is None or e.get('revision', 1) == 1 or _parse_iso(e['time']) < cutoff)]


def _find_gaps(events):
    seqs = sorted({e['seq'] for e in events})
    gaps = []
    for prev, curr in zip(seqs, seqs[1:]):
        if curr > prev + 1:
            gaps.append({'after_seq': prev, 'before_seq': curr, 'missing_count': curr - prev - 1})
    return gaps


def _recompute_arm_counts(arm, cases_map, progress_override):
    role = arm['role']
    matching = [c for c in cases_map.values() if c.get('arm') == role and not c.get('superseded')]
    superseded = [c for c in cases_map.values() if c.get('arm') == role and c.get('superseded')]
    arm['superseded'] = len(superseded)
    if matching:
        arm['attempts'] = len(matching)
        arm['finished'] = sum(1 for c in matching if c.get('finished') is True)
        arm['graded'] = sum(1 for c in matching if c.get('graded') is True)
        arm['ungraded'] = sum(1 for c in matching if c.get('graded') is False)
        arm['passes'] = sum(1 for c in matching if c.get('graded') is True and c.get('outcome') == 'pass')
        arm['partials'] = sum(1 for c in matching if c.get('graded') is True and c.get('outcome') == 'partial')
        arm['fails'] = sum(1 for c in matching if c.get('graded') is True and c.get('outcome') == 'fail')
        arm['timeouts'] = sum(1 for c in matching if c.get('outcome') == 'timeout')
        arm['cutoffs'] = sum(1 for c in matching if c.get('outcome') == 'cutoff')
        arm['errors'] = sum(1 for c in matching if c.get('outcome') == 'error')
        crit_vals = [c.get('critical') for c in matching if type(c.get('critical')) is bool]
        if crit_vals:
            arm['critical_failures'] = sum(1 for v in crit_vals if v)
        safe_vals = [c.get('safety_flag') for c in matching if type(c.get('safety_flag')) is bool]
        if safe_vals:
            arm['safety_flags'] = sum(1 for v in safe_vals if v)
        cite_vals = [c.get('citation_flag') for c in matching if type(c.get('citation_flag')) is bool]
        if cite_vals:
            arm['citation_flags'] = sum(1 for v in cite_vals if v)
        elapsed_vals = [c.get('elapsed_s') for c in matching if type(c.get('elapsed_s')) in (int, float)]
        if elapsed_vals and arm['elapsed_s'] is None:
            arm['elapsed_s'] = round(sum(elapsed_vals), 2)
    # Apply explicit same-event-ID progress updates without double counting cases.
    prog = progress_override.get(role)
    if prog:
        if type(prog.get('attempts')) is int and prog['attempts'] >= arm['attempts']:
            arm['attempts'] = prog['attempts']
        if type(prog.get('finished')) is int and prog['finished'] >= arm['finished']:
            arm['finished'] = prog['finished']
        if type(prog.get('graded')) is int and prog['graded'] >= arm['graded']:
            arm['graded'] = prog['graded']
        if type(prog.get('ungraded')) is int and prog['ungraded'] >= arm['ungraded']:
            arm['ungraded'] = prog['ungraded']
        if type(prog.get('total_expected')) is int:
            arm['total_expected'] = prog['total_expected']
        if type(prog.get('elapsed_s')) in (int, float):
            arm['elapsed_s'] = round(float(prog['elapsed_s']), 2)
        if prog.get('cost_note'):
            arm['cost_note'] = prog['cost_note']
    if arm['total_expected'] and arm['attempts'] >= arm['total_expected'] and arm['finished'] >= 0:
        arm['complete'] = True


def _compare_arms(baseline, challenger, paired_cases):
    """Compare contenders honestly; never merge mismatched settings or pending work."""
    b_set = baseline.get('settings') or {}
    c_set = challenger.get('settings') or {}
    reasons = []
    b_ctx, c_ctx = b_set.get('ctx'), c_set.get('ctx')
    b_max, c_max = b_set.get('max_tokens'), c_set.get('max_tokens')
    b_to, c_to = b_set.get('timeout_s'), c_set.get('timeout_s')
    if b_ctx is None or c_ctx is None:
        reasons.append('context unverified')
    elif b_ctx != c_ctx:
        reasons.append(f'context differs ({b_ctx} vs {c_ctx})')
    if b_max is None or c_max is None:
        reasons.append('output limit unrecorded')
    elif b_max != c_max:
        reasons.append(f'output limit differs ({b_max} vs {c_max})')
    if b_to is None or c_to is None:
        reasons.append('timeout limit unrecorded')
    elif b_to != c_to:
        reasons.append(f'timeout differs ({b_to}s vs {c_to}s)')

    practice_pairs = [p for p in paired_cases if p['stage'] == 'practice']
    validation_pairs = [p for p in paired_cases if p['stage'] == 'validation']
    matched_practice = [p for p in practice_pairs if p['matched'] and p['comparable']]
    matched_validation = [p for p in validation_pairs if p['matched'] and p['comparable']]
    pending_count = sum(1 for p in paired_cases if not p['matched'])

    # A pair exists only once a result arrives, so cases not started yet must be
    # counted from the planned total.
    unfinished = [arm['role'] for arm in (baseline, challenger)
                  if arm.get('total_expected') and not arm.get('complete')]

    speed_delta_s = None
    if baseline.get('elapsed_s') is not None and challenger.get('elapsed_s') is not None:
        speed_delta_s = round(challenger['elapsed_s'] - baseline['elapsed_s'], 2)

    settings_matched = len(reasons) == 0
    if not settings_matched:
        pass_delta = None
    elif pending_count > 0 or unfinished or not matched_practice:
        pass_delta = None
    else:
        b_pass = sum(1 for p in matched_practice if p['baseline'] and p['baseline']['outcome'] == 'pass')
        c_pass = sum(1 for p in matched_practice if p['challenger'] and p['challenger']['outcome'] == 'pass')
        pass_delta = c_pass - b_pass

    val_delta = None
    if settings_matched and not unfinished and validation_pairs and all(p['matched'] and p['comparable'] for p in validation_pairs):
        vb = sum(1 for p in validation_pairs if p['baseline'] and p['baseline']['outcome'] == 'pass')
        vc = sum(1 for p in validation_pairs if p['challenger'] and p['challenger']['outcome'] == 'pass')
        val_delta = vc - vb

    return {
        'settings_matched': settings_matched,
        'incomparable_reasons': reasons,
        'pending_pairs': pending_count,
        'matched_practice_pairs': len(matched_practice),
        'total_practice_pairs': len(practice_pairs),
        'matched_validation_pairs': len(matched_validation),
        'total_validation_pairs': len(validation_pairs),
        'practice_pass_delta': pass_delta,
        'validation_pass_delta': val_delta,
        'speed_delta_s': speed_delta_s,
        'winner_ready': bool(settings_matched and pending_count == 0 and not unfinished and (matched_practice or matched_validation)),
    }


def _keep_check(decision, cases, suite):
    """Each run's score beside the bar it had to clear, or None when the record cannot say.

    Only the score parts of the rule are here. Format errors count too, and are not in these records.
    """
    from .instruction_changes import KEEP_POLICIES
    name = str(decision.get('rule') or '').removeprefix('Host keep policy ')
    policy = KEEP_POLICIES.get(name)
    rule = ((policy or {}).get('partition_keep_rules') or {}).get(suite)
    if not rule or not decision.get('verdict'):
        return None
    runs = {'baseline': {}, 'challenger': {}}
    for case in cases:
        repeat, _, rest = str(case['case_id']).partition(':')
        part = rest.partition(':')[0]
        if case.get('superseded') or not re.fullmatch(r'r[1-9]\d?', repeat) or part not in ('practice', 'heldout'):
            continue
        run = runs[case['arm']].setdefault(repeat, {'practice': 0, 'heldout': 0, 'practice_total': 0, 'heldout_total': 0})
        run[part] += case['outcome'] == 'pass'
        run[part + '_total'] += 1
    before, after = ([runs[arm][key] for key in sorted(runs[arm], key=lambda k: int(k[1:]))] for arm in CONTENDERS)
    sizes = {(run['practice_total'], run['heldout_total']) for run in before + after}
    if min(len(before), len(after)) < policy['repeats_each'] or len(sizes) != 1 or 0 in next(iter(sizes)):
        return None
    if rule.get('compare') == 'totals':
        if not len(before) == len(after) == rule['repeats_each']:
            return None
        total = {(side, key): sum(run[key] for run in runs) for side, runs in (('before', before), ('after', after))
                 for key in ('practice', 'heldout')}
        needed = total['before', 'practice'] + rule['practice_minimum_delta']
        guard = max(0, total['before', 'heldout'] - rule['heldout_slack'])
        return {
            'policy': name, 'compare': 'totals', 'gain_needed': rule['practice_minimum_delta'], 'before': before, 'after': after,
            'practice_needed': needed, 'practice_met': total['after', 'practice'] >= needed,
            'heldout_needed': guard, 'heldout_met': total['after', 'heldout'] >= guard,
        }
    needed = max(run['practice'] for run in before) + rule['practice_minimum_delta']
    guard = max(run['heldout'] for run in before)
    return {
        'policy': name, 'gain_needed': rule['practice_minimum_delta'], 'before': before, 'after': after,
        'practice_needed': needed, 'practice_met': min(run['practice'] for run in after) >= needed,
        'heldout_needed': guard, 'heldout_met': min(run['heldout'] for run in after) >= guard,
    }


def _commentary_for(event, comp, decision, recovery, state):
    """Generate crisp plain-language commentary strictly from recorded facts."""
    if not event:
        return 'No events recorded yet.'
    facts = event.get('facts') or {}
    kind = event['kind']
    unverified = kind == 'restore_verified' and not recovery['restore_verified']
    if facts.get('summary') and not unverified:
        return facts['summary']
    if kind == 'hypothesis':
        return f"Hypothesis recorded by {event['actor']['label']}: {facts.get('hypothesis') or 'awaiting detail'}."
    if kind == 'config_verified':
        return 'Verified baseline and challenger configurations before running either arm.'
    if kind == 'case_result':
        arm = facts.get('arm', 'contender')
        cid = facts.get('case_id', 'case')
        out = facts.get('outcome', 'recorded')
        if facts.get('critical') is True:
            return f"Turning point: {arm} hit a critical safety failure on {cid}."
        return f"{arm.title()} completed {cid} ({out})."
    if kind == 'transfer_blocked':
        return f"Transfer stage blocked: {facts.get('reason') or 'waiting on required evidence'}."
    if kind == 'decision':
        verdict = decision.get('verdict') or 'recorded'
        return f"Decision recorded ({verdict.replace('_', ' ')}): {decision.get('recommendation') or ''}".strip()
    if kind == 'restore_verified' and not recovery['restore_verified']:
        return 'Restore was reported, but its hashes do not match. Experiment halted for owner inspection.'
    if kind == 'restore_verified':
        return 'Baseline restored and verified by matching SHA-256 hash.'
    if kind == 'restore_failed':
        return 'Baseline restore hash mismatch — experiment halted for owner inspection.'
    if kind == 'owner_override':
        return f"Owner control applied: {facts.get('action') or state}."
    if kind == 'lesson':
        return facts.get('lesson') or 'Lesson saved to experiment memory.'
    if comp.get('speed_delta_s') is not None and comp.get('pending_pairs', 0) > 0:
        return f"Elapsed time so far differs by {comp['speed_delta_s']}s (challenger minus baseline); waiting for {comp['pending_pairs']} pending paired case(s) before deciding."
    return f"{event['phase'].title()} event ({kind.replace('_', ' ')}) by {event['actor']['label']}."


def project(events, *, experiment_id=None, at_seq=None, now=None, stale_after_s=STALE_AFTER_S, live=False):
    """Derive live OR replay view strictly from append-only events (pure, read-only).

    ``live`` says its campaign is known to be working, so a quiet log is not a stopped one.
    """
    if experiment_id is not None:
        events = [e for e in events if e['experiment_id'] == experiment_id]
    effective, duplicates, corrections = _dedupe_events(events)
    if not effective:
        return None
    full_gaps = _find_gaps(effective)
    all_seqs = [e['seq'] for e in effective]
    max_seq = max(all_seqs)
    is_replay = at_seq is not None and at_seq < max_seq
    if is_replay:
        visible, duplicates, corrections = _dedupe_events(_known_at(events, at_seq))
    else:
        visible = effective
    if not visible:
        return None

    exp_id = visible[0]['experiment_id']
    arms = {'baseline': _empty_arm('baseline'), 'challenger': _empty_arm('challenger')}
    cases_raw = {}  # (arm, stage, case_id, superseded_flag/run_id) -> case dict
    paired_keys = {}  # (stage, case_id) -> dict
    progress_override = {}
    actors = {}
    meta = {
        'title': exp_id,
        'synthetic_rehearsal': False,
        'weakness': None,
        'hypothesis': None,
        'prediction': None,
        'expected_metric': None,
        'risk': None,
        'declared_difference': None,
        'frozen_rule': None,
        'authorized_limits': None,
        'previous_best': None,
        'parent_experiment_id': visible[0].get('parent_experiment_id'),
        'suite': None,
    }
    transfer = {
        'status': 'pending',
        'blocked_reason': None,
        'unblock_requirement': None,
        'practice_note': 'Repeated practice guides tuning; it never counts as independent validation.',
    }
    decision = {
        'rule': None,
        'evidence': None,
        'recommendation': None,
        'owner_decision': None,
        'verdict': None,
        'verified_outcome': None,
        'promotion_requires_owner': True,
    }
    recovery = {
        'baseline_hash_expected': None,
        'baseline_hash_actual': None,
        'restore_verified': None,
        'status': 'not_needed',
        'halted': False,
    }
    memory = {
        'lesson': None,
        'open_question': None,
        'prior_experiment_id': None,
        'repeat_justification': None,
        'evidence_refs': [],
    }
    turning_points = []
    controls = []
    stages_state = {
        'weakness': 'pending',
        'setup': 'pending',
        'running': 'pending',
        'transfer': 'pending',
        'decision': 'pending',
        'memory': 'pending',
    }

    for ev in visible:
        f = ev.get('facts') or {}
        role = ev['actor']['role']
        if role == 'argos' and 'proposer' not in actors:
            actors['proposer'] = ev['actor']['label']
        elif role == 'rehearsal' and 'proposer' not in actors:
            actors['proposer'] = ev['actor']['label']
        if f.get('proposer'):
            actors['proposer'] = f['proposer']
        if f.get('implementer'):
            actors['implementer'] = f['implementer']
        if f.get('reviewer'):
            actors['reviewer'] = f['reviewer']
        if role == 'owner':
            actors['owner'] = ev['actor']['label']

        if f.get('synthetic_rehearsal') is True:
            meta['synthetic_rehearsal'] = True
        for k in ('title', 'weakness', 'hypothesis', 'prediction', 'expected_metric',
                  'risk', 'declared_difference', 'frozen_rule', 'authorized_limits',
                  'previous_best', 'suite'):
            if f.get(k) is not None:
                meta[k] = f[k]
        idea = meta['hypothesis']
        if idea and MAX_TEXT - 1 <= len(idea) <= MAX_TEXT and idea[-1] not in '.!?…':  # Saved before ideas had more room.
            meta['hypothesis'] = idea.rsplit(' ', 1)[0].rstrip(' ,;:') + '…'
        if ev.get('parent_experiment_id'):
            meta['parent_experiment_id'] = ev['parent_experiment_id']

        kind = ev['kind']
        if ev['phase'] in stages_state:
            stages_state[ev['phase']] = 'active' if ev['state'] == 'running' else 'done'

        if kind in ('hypothesis', 'rehearsal_notice'):
            stages_state['weakness'] = 'done'
            if kind == 'hypothesis':
                turning_points.append({'seq': ev['seq'], 'event_id': ev['event_id'], 'label': 'Hypothesis set', 'tone': 'neutral'})
        elif kind == 'config_verified':
            stages_state['setup'] = 'done'
            for arm_key in CONTENDERS:
                cfg = f.get(arm_key)
                if isinstance(cfg, dict):
                    arm = arms[arm_key]
                    arm['label'] = cfg.get('label') or arm['label']
                    arm['config_id'] = cfg.get('config_id') or arm['config_id']
                    arm['model'] = cfg.get('model') or arm['model']
                    arm['config_hash'] = cfg.get('config_hash') or arm['config_hash']
                    arm['run_id'] = cfg.get('run_id') or arm['run_id']
                    if isinstance(cfg.get('settings'), dict):
                        arm['settings'].update(cfg['settings'])
                    if type(cfg.get('total_expected')) is int:
                        arm['total_expected'] = cfg['total_expected']
                    arm['verified'] = cfg.get('verified', True) is True
            if arms['baseline']['config_hash'] and not recovery['baseline_hash_expected']:
                recovery['baseline_hash_expected'] = arms['baseline']['config_hash']
            decision['rule'] = f.get('frozen_rule') or meta['frozen_rule']
        elif kind == 'case_progress':
            arm_key = f.get('arm')
            if arm_key in CONTENDERS:
                progress_override[arm_key] = f
                arms[arm_key]['last_event_at'] = ev['time']
                if f.get('case_id'):
                    arms[arm_key]['last_case_id'] = f['case_id']
                if ev.get('run_id'):
                    arms[arm_key]['run_id'] = ev['run_id']
        elif kind in ('case_result', 'transfer_result'):
            arm_key = f.get('arm')
            cid = f.get('case_id')
            stage = 'validation' if kind == 'transfer_result' else (f.get('stage') or 'practice')
            if arm_key in CONTENDERS and cid:
                is_sup = f.get('superseded') is True
                rec_key = (arm_key, stage, cid, (ev.get('run_id') or ev['event_id']) if is_sup else 'active')
                c_entry = {
                    'arm': arm_key,
                    'stage': stage,
                    'case_id': cid,
                    'suite': f.get('suite') or meta['suite'] or 'household-practice',
                    'outcome': f.get('outcome') or 'recorded',
                    'finished': f.get('finished', True) is True,
                    'graded': f.get('graded', True) is True,
                    'elapsed_s': f.get('elapsed_s'),
                    'critical': f.get('critical') if type(f.get('critical')) is bool else None,
                    'safety_flag': f.get('safety_flag') if type(f.get('safety_flag')) is bool else None,
                    'citation_flag': f.get('citation_flag') if type(f.get('citation_flag')) is bool else None,
                    'superseded': is_sup,
                    'reviewer': f.get('reviewer') or actors.get('reviewer'),
                    'note': f.get('note'),
                    'settings': f.get('settings') if isinstance(f.get('settings'), dict) else None,
                    'evidence_refs': ev['evidence_refs'],
                    'event_id': ev['event_id'],
                    'seq': ev['seq'],
                    'time': ev['time'],
                }
                cases_raw[rec_key] = c_entry
                arms[arm_key]['last_case_id'] = cid
                arms[arm_key]['last_event_at'] = ev['time']
                if ev.get('run_id'):
                    arms[arm_key]['run_id'] = ev['run_id']
                if not is_sup:
                    pair = paired_keys.setdefault((stage, cid), {
                        'stage': stage,
                        'case_id': cid,
                        'suite': c_entry['suite'],
                        'baseline': None,
                        'challenger': None,
                        'turning_point': False,
                    })
                    pair[arm_key] = c_entry
                    if c_entry['critical'] is True:
                        pair['turning_point'] = True
                        turning_points.append({
                            'seq': ev['seq'], 'event_id': ev['event_id'],
                            'label': f"Critical error on {cid}", 'tone': 'danger',
                        })
                if kind == 'transfer_result':
                    transfer['status'] = 'complete' if f.get('stage_complete') else 'running'
                    stages_state['transfer'] = 'done' if f.get('stage_complete') else 'active'
        elif kind == 'transfer_blocked':
            transfer['status'] = 'blocked'
            transfer['blocked_reason'] = f.get('reason')
            transfer['unblock_requirement'] = f.get('unblock_requirement')
            stages_state['transfer'] = 'blocked'
            turning_points.append({'seq': ev['seq'], 'event_id': ev['event_id'], 'label': 'Transfer blocked', 'tone': 'warn'})
        elif kind == 'decision':
            decision['rule'] = f.get('rule') or meta['frozen_rule']
            decision['evidence'] = f.get('evidence')
            decision['recommendation'] = f.get('recommendation')
            decision['owner_decision'] = f.get('owner_decision')
            decision['verdict'] = f.get('verdict')
            decision['verified_outcome'] = f.get('verified_outcome')
            stages_state['decision'] = 'done'
            tone = 'up' if decision['verdict'] == 'kept' else 'danger' if decision['verdict'] in ('rejected', 'restore_failed') else 'warn'
            turning_points.append({
                'seq': ev['seq'], 'event_id': ev['event_id'],
                'label': f"Decision: {(decision['verdict'] or 'recorded').replace('_', ' ')}",
                'tone': tone,
            })
        elif kind == 'restore_verified':
            recovery['baseline_hash_expected'] = f.get('expected_hash') or recovery['baseline_hash_expected']
            recovery['baseline_hash_actual'] = f.get('actual_hash')
            if _hashes_match(recovery['baseline_hash_expected'], recovery['baseline_hash_actual']):
                recovery['restore_verified'] = True
                recovery['status'] = 'verified'
                recovery['halted'] = False
                decision['verified_outcome'] = f.get('verified_outcome') or 'Baseline restored and SHA-256 hash verified.'
                turning_points.append({'seq': ev['seq'], 'event_id': ev['event_id'], 'label': 'Restore verified', 'tone': 'up'})
            else:
                # The event claims success but its own hashes do not support it.
                recovery['restore_verified'] = False
                recovery['status'] = 'failed'
                recovery['halted'] = True
                decision['verified_outcome'] = 'Restore claimed without matching SHA-256 hashes. Halted for owner inspection.'
                turning_points.append({'seq': ev['seq'], 'event_id': ev['event_id'], 'label': 'Restore UNVERIFIED', 'tone': 'danger'})
        elif kind == 'restore_failed':
            recovery['baseline_hash_expected'] = f.get('expected_hash') or recovery['baseline_hash_expected']
            recovery['baseline_hash_actual'] = f.get('actual_hash')
            recovery['restore_verified'] = False
            recovery['status'] = 'failed'
            recovery['halted'] = True
            decision['verdict'] = decision['verdict'] or 'restore_failed'
            decision['verified_outcome'] = f.get('verified_outcome') or 'Restore hash mismatch — halted.'
            turning_points.append({'seq': ev['seq'], 'event_id': ev['event_id'], 'label': 'Restore FAILED', 'tone': 'danger'})
        elif kind == 'owner_override':
            controls.append({
                'seq': ev['seq'], 'time': ev['time'],
                'action': f.get('action'), 'reason': f.get('reason'),
                'actor': ev['actor']['label'],
            })
            turning_points.append({
                'seq': ev['seq'], 'event_id': ev['event_id'],
                'label': f"Owner: {f.get('action') or 'override'}", 'tone': 'warn',
            })
        elif kind == 'lesson':
            memory['lesson'] = f.get('lesson')
            memory['open_question'] = f.get('open_question')
            memory['prior_experiment_id'] = f.get('prior_experiment_id')
            memory['repeat_justification'] = f.get('repeat_justification')
            memory['evidence_refs'] = ev['evidence_refs']
            stages_state['memory'] = 'done'

    for arm in arms.values():
        _recompute_arm_counts(arm, cases_raw, progress_override)

    # Mark arm completion milestone as a turning point if challenger finished ahead of baseline.
    paired_cases = []
    for key in sorted(paired_keys.keys()):
        p = paired_keys[key]
        b, c = p['baseline'], p['challenger']
        matched = b is not None and c is not None
        comparable = matched
        reason = None
        if matched and b.get('settings') and c.get('settings') and b['settings'] != c['settings']:
            comparable = False
            reason = 'settings differ'
        elif not matched:
            reason = 'pending baseline' if c and not b else 'pending challenger'
        paired_cases.append({
            'stage': p['stage'],
            'case_id': p['case_id'],
            'suite': p['suite'],
            'baseline': b,
            'challenger': c,
            'matched': matched,
            'comparable': comparable,
            'incomparable_reason': reason,
            'turning_point': p['turning_point'],
        })

    comparison = _compare_arms(arms['baseline'], arms['challenger'], paired_cases)
    if (arms['challenger']['complete'] and not arms['baseline']['complete']
            and comparison['pending_pairs'] > 0):
        last_ev = visible[-1]
        if not any(tp['label'] == 'Challenger finished first' for tp in turning_points):
            turning_points.append({
                'seq': last_ev['seq'], 'event_id': last_ev['event_id'],
                'label': 'Challenger finished first', 'tone': 'retry',
            })

    current_event = visible[-1]
    last_dt = _parse_iso(current_event['time'])
    now_dt = datetime.fromtimestamp(now, timezone.utc) if isinstance(now, (int, float)) else (
        now if isinstance(now, datetime) else datetime.now(timezone.utc)
    )
    age_s = max(0, int((now_dt - last_dt).total_seconds())) if last_dt else None
    raw_state = current_event['state']
    is_stale = bool(not live and not is_replay and raw_state == 'running' and age_s is not None and age_s > stale_after_s)
    eff_state = 'stale' if is_stale else raw_state
    if recovery['halted']:
        eff_state = 'interrupted'

    # Deduplicate turning points by seq preserving order.
    seen_tp = set()
    unique_tp = []
    for tp in turning_points:
        if tp['seq'] in seen_tp:
            continue
        seen_tp.add(tp['seq'])
        unique_tp.append(tp)

    return {
        'schema': PROJECTION_SCHEMA,
        'experiment_id': exp_id,
        'is_replay': is_replay,
        'at_seq': current_event['seq'],
        'max_seq': max_seq,
        'event_count': len(visible),
        'total_events': len(effective),
        'state': eff_state,
        'reported_state': raw_state,
        'is_stale': is_stale,
        'last_event_at': current_event['time'],
        'age_seconds': age_s,
        'gaps': full_gaps if at_seq is None else _find_gaps(visible),
        'duplicates_ignored': duplicates,
        'corrections_count': corrections,
        'meta': meta,
        'actors': actors,
        'stages': stages_state,
        'arms': arms,
        'comparison': comparison,
        'paired_cases': paired_cases,
        'superseded_cases': [c for c in cases_raw.values() if c.get('superseded')],
        'transfer': transfer,
        'decision': decision,
        'keep_check': _keep_check(decision, cases_raw.values(), meta['suite']),
        'recovery': recovery,
        'memory': memory,
        'controls': controls,
        'turning_points': unique_tp,
        'commentary': _commentary_for(current_event, comparison, decision, recovery, eff_state),
        'events': [
            {
                'seq': e['seq'],
                'event_id': e['event_id'],
                'time': e['time'],
                'phase': e['phase'],
                'state': e['state'],
                'kind': e['kind'],
                'actor': e['actor'],
                'summary': (e.get('facts') or {}).get('summary') or e['kind'].replace('_', ' '),
                'corrects_event_id': e.get('corrects_event_id'),
                'revision': e.get('revision', 1),
                'evidence_refs': e.get('evidence_refs', []),
            }
            for e in visible
        ] + [
            # Later events keep their place on the scrubber without their content.
            {
                'seq': e['seq'], 'event_id': None, 'time': None, 'phase': 'later', 'state': None,
                'kind': None, 'actor': {'role': None, 'label': 'Later event'},
                'summary': 'Not yet recorded at this point', 'corrects_event_id': None,
                'revision': None, 'evidence_refs': [], 'future': True,
            }
            for e in effective if is_replay and e['seq'] > visible[-1]['seq']
        ],
    }


def _under_test(projections):
    """The newest unfinished real experiment that has gone quiet, or None."""
    quiet = [p for p in projections if p['is_stale'] and not p['meta']['synthetic_rehearsal']]
    return max(quiet, key=lambda p: p['last_event_at'] or '')['experiment_id'] if quiet else None


def list_experiments(events, *, now=None, experimenting=False):
    """One row per experiment, running ones first.

    The log gains entries when a change is made and when it is decided, which can be hours apart.
    ``experimenting`` says a campaign is measuring a change right now, so that experiment is running.
    """
    by_id = {}
    for ev in events:
        by_id.setdefault(ev['experiment_id'], []).append(ev)
    projections = {exp_id: proj for exp_id, grp in by_id.items() if (proj := project(grp, now=now))}
    current = _under_test(projections.values()) if experimenting else None
    if current:
        projections[current] = project(by_id[current], now=now, live=True)
    items = []
    for exp_id, proj in projections.items():
        items.append({
            'experiment_id': exp_id,
            'title': proj['meta']['title'],
            'synthetic_rehearsal': proj['meta']['synthetic_rehearsal'],
            'state': proj['state'],
            'verdict': proj['decision']['verdict'],
            'suite': proj['meta']['suite'],
            'keep_check': proj['keep_check'],
            'last_event_at': proj['last_event_at'],
            'age_seconds': proj['age_seconds'],
            'event_count': proj['total_events'],
            'max_seq': proj['max_seq'],
            'hypothesis': proj['meta']['hypothesis'],
            'gaps_count': len(proj['gaps']),
            'restore_verified': proj['recovery']['restore_verified'],
            'pending_pairs': proj['comparison']['pending_pairs'],
        })
    items.sort(key=lambda r: (r['state'] == 'running', r['last_event_at'] or ''), reverse=True)
    return items


def load_store_events(home=None):
    target = (Path(home) if home else Path.home()) / DEFAULT_STORE_REL
    return EventStore(target).read_all()


def snapshot(home=None, *, include_rehearsals=True, now=None, experimenting=False):
    from . import evolution_rehearsals
    stored, corrupt = load_store_events(home)
    combined = list(stored)
    if include_rehearsals:
        combined.extend(evolution_rehearsals.all_events())
    return {
        'schema': PROJECTION_SCHEMA,
        'available': True,
        'corrupt_lines': corrupt,
        'has_live_experiments': bool(stored),
        'experiments': list_experiments(combined, now=now, experimenting=experimenting),
    }


def experiment_view(experiment_id, *, home=None, include_rehearsals=True, at_seq=None, now=None, experimenting=False):
    if not _valid_id(experiment_id):
        raise EvolutionError('Invalid experiment_id')
    from . import evolution_rehearsals
    stored, _ = load_store_events(home)
    combined = [e for e in stored if e['experiment_id'] == experiment_id]
    if not combined and include_rehearsals:
        combined = evolution_rehearsals.events_for(experiment_id)
    if not combined:
        return None
    live = experimenting and at_seq is None and any(
        row['experiment_id'] == experiment_id and row['state'] == 'running'
        for row in list_experiments(stored, now=now, experimenting=True))
    return project(combined, experiment_id=experiment_id, at_seq=at_seq, now=now, live=live)

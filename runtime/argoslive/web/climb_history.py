"""Private per-decision records, independent of the mutable Auto Climb session."""
import hashlib
import json
from pathlib import Path
import re

from argoslive import storage
from argoslive.pull_jobs import write_json

SESSION = Path('.local/share/argos-live/auto-climb/session.json')
CHANGE_KINDS = {
    'instruction': 'prompt',
    'prompt': 'prompt',
    'model': 'model',
    'config': 'config',
    'configuration': 'config',
    'tool': 'tools',
    'tools': 'tools',
}
LESSONS = {
    'Practice challenges did not meet': 'Practice gains did not meet the acceptance threshold.',
    'Practice showed potential': 'Practice gains did not carry over to the first validation set.',
    'Validation partition 1': 'The first validation gain did not repeat on the confirmation set.',
    'The measured improvement lacked': 'Missing or mismatched run records prevented acceptance.',
    'Practice and held-out tasks': 'Practice and validation improved. An owner-selected task still needs to confirm the benefit.',
    'Confirmed gain on both': 'Two separate validation sets confirmed gains.',
    'Download failed': 'Model download failed before evaluation.',
    'Assistant model switch': 'The candidate model could not start.',
    'Skipped by owner': 'The owner skipped this proposal.',
    'Choose model storage': 'Model storage was unavailable.',
}


def _safe_short(value, limit=60):
    if not isinstance(value, str):
        return None
    cleaned = ' '.join(value.split())
    return cleaned[:limit] if cleaned else None


def _change_kind(candidate):
    raw = str(candidate.get('kind') or '').lower().strip()
    return CHANGE_KINDS.get(raw)


def _safe_tag(candidate):
    for key in ('tag', 'target_model', 'model', 'config_id', 'revision'):
        val = candidate.get(key)
        if isinstance(val, str) and re.fullmatch(r'[\w./:@-]{1,80}', val):
            return val
    return None


def project(session):
    session_id = session.get('session_id')
    if not isinstance(session_id, str) or not session_id:
        return
    key = hashlib.sha256(session_id.encode()).hexdigest()[:20]
    history = session.get('history')
    if not isinstance(history, list):
        return
    if not history and session.get('phase') == 'budget-exhausted' and session.get('created_at'):
        yield dict(id=key + '-end', session=key, time=session['created_at'], verdict='expired',
                   title='Auto Climb session', change_kind='experiment')
    for index, item in enumerate(history):
        if not isinstance(item, dict) or item.get('verdict') not in (
                'kept', 'restored', 'failed', 'skipped', 'practice-only'):
            continue
        candidate = item.get('candidate')
        if not isinstance(candidate, dict) or not isinstance(item.get('timestamp'), str):
            continue
        row = dict(id=f'{key}-{index}', session=key, time=item['timestamp'], verdict=item['verdict'],
                   title=str(candidate.get('title') or 'Experiment')[:100])
        kind = _change_kind(candidate)
        if kind:
            row['change_kind'] = kind
        tag = _safe_tag(candidate)
        if tag:
            row['target'] = tag
        proposer = _safe_short(item.get('proposed_by') or candidate.get('proposed_by'))
        if proposer:
            row['proposed_by'] = proposer
        for prefix, text in LESSONS.items():
            if str(item.get('reason')).startswith(prefix):
                row['lesson'] = text
                break
        for stage in ('practice', 'validation'):
            result = item.get(stage + '_comparison')
            if isinstance(result, dict):
                row[stage] = {k: len(result[k]) if isinstance(result.get(k), list) else 0
                              for k in ('gains', 'regressions')}
        refs = item.get('evidence_run_ids')
        if isinstance(refs, dict):
            ids = []
            for value in refs.values():
                for ref in (value.values() if isinstance(value, dict) else [value]):
                    if isinstance(ref, str) and re.fullmatch('[a-fA-F0-9-]{16,64}', ref):
                        ids.append(ref)
            row['evidence'] = list(dict.fromkeys(ids))[:12]
        yield row


# Phases in which nothing more happens to the proposal without a new session.
CLOSED_PHASES = {'idle', 'plateau', 'options-exhausted', 'budget-exhausted', 'stopped', 'blocked'}


def active_proposal(home):
    """Read-only non-sensitive summary of the current Auto Climb proposal/phase."""
    try:
        path = storage.safe_local(Path(home) / SESSION)
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 4_000_000:
            return None
        session = json.loads(path.read_text(encoding='utf8'))
        if not isinstance(session, dict):
            return None
        phase = _safe_short(session.get('phase'), 40)
        proposal = session.get('proposal') if isinstance(session.get('proposal'), dict) else None
        out = {
            'phase': phase or 'unknown',
            'active_model': _safe_short(session.get('active_model'), 80),
            'updated': _safe_short(session.get('created_at'), 40),
            'has_proposal': proposal is not None,
            'open': proposal is not None and bool(phase) and phase not in CLOSED_PHASES,
        }
        reason = _safe_short(session.get('stopping_reason'), 120)
        if reason:
            out['stopping_reason'] = reason
        if proposal:
            out['title'] = _safe_short(proposal.get('title'), 100)
            kind = _change_kind(proposal)
            if kind:
                out['change_kind'] = kind
            proposer = _safe_short(proposal.get('proposed_by'))
            if proposer:
                out['proposed_by'] = proposer
            tag = _safe_tag(proposal)
            if tag:
                out['target'] = tag
        return out
    except (OSError, ValueError):
        return None


def capture(path, session=None):
    path = storage.safe_local(path)
    if session is None:
        if not path.exists() or path.stat().st_size > 4_000_000:
            return
        session = json.loads(path.read_text(encoding='utf8'))
    if not isinstance(session, dict):
        return
    folder = storage.safe_local(path.parent / 'decision-history')
    for row in project(session):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = folder / (row['id'] + '.json')
        if not target.exists():
            write_json(target, row)


def timeline(home):
    entries = {}
    try:
        path = storage.safe_local(Path(home) / SESSION)
        folder = storage.safe_local(path.parent / 'decision-history')
        for file in folder.glob('*.json'):
            try:
                if file.is_symlink() or file.stat().st_size > 8192:
                    continue
                row = json.loads(file.read_text(encoding='utf8'))
                if isinstance(row, dict) and row.get('id') == file.stem and isinstance(row.get('time'), str):
                    entries[file.stem] = row
            except (OSError, ValueError):
                continue
        if path.stat().st_size <= 4_000_000:
            session = json.loads(path.read_text(encoding='utf8'))
            if isinstance(session, dict):
                for row in project(session):
                    entries[row['id']] = row
    except (OSError, ValueError):
        pass
    return sorted(entries.values(), key=lambda r: r['time'])[-500:]


if __name__ == '__main__':
    capture(Path.home() / SESSION)

"""The assistant test that is running now, when it was started outside the app's own controllers.

Baselines and other command-line runs save their progress to one small file. This reads that file and
returns only counts, names, times and the run's own id: never a question, an answer or a question's id
(those go only to `match`, which the server uses to compare with earlier runs). It takes no lock, because probing the workload lock could turn away a run that is just starting.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re

FILE = '.local/state/argos-live/assistant-bench-live.json'
MAX_BYTES = 8 * 2 ** 20
QUIET_SECONDS = 900  # One question may take ten minutes. After fifteen without news the run has ended or died.


def _seconds_since(stamp, now):
    moment = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (now - moment).total_seconds()


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _streaks(items):
    passed = missed = 0
    for item in reversed(items):
        if item.get('correct') is True and not missed:
            passed += 1
        elif item.get('correct') is False and not passed:
            missed += 1
        else:
            break
    return passed, missed


def current(home, match=None, *, now=None):
    """Return the running test in the shape of a Live tests activity, or None."""
    now = now or datetime.now(timezone.utc)
    path = Path(home) / FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        board = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(board, dict) or board.get('phase') not in ('starting', 'running'):
            return None
        if not -60 <= _seconds_since(board.get('updated') or board['started'], now) <= QUIET_SECONDS:
            return None
        elapsed = max(0, int(_seconds_since(board['started'], now)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    suite = str(board.get('suite') or '').removeprefix('openclaw-')
    items = [item for item in board.get('items') or [] if isinstance(item, dict)]
    asking = board.get('current') if isinstance(board.get('current'), dict) else {}
    category = asking.get('category')
    passed, missed = _streaks(items)
    if match is not None:
        match.update(run_id=board.get('run_id'), suite_version=board.get('suite_version'),
                     scored_ids=[item.get('item_id') for item in items])
    return {'kind': 'command-run', 'label': 'Test', 'title': suite if re.fullmatch(r'[a-z0-9-]{1,60}', suite) else 'Test',
            'model': str(board.get('model') or '')[:256], 'state': board['phase'], 'stage': '',
            'elapsed_seconds': elapsed, 'completed': _count(board.get('completed')), 'total': _count(board.get('total')),
            'correct': sum(item.get('correct') is True for item in items), 'scored_total': len(items),
            'pass_streak': passed, 'miss_streak': missed,
            'current': {'category': category[:80], 'state': 'asking'} if isinstance(category, str) else {}}


def owner_home(server):
    controller = getattr(server, 'lap_controller', None)
    return getattr(server, 'owner_home', None) or getattr(controller, 'home', None) or Path.home()

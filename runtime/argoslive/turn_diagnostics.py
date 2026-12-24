"""Per-task turn diagnostics for scored practice items; reports evidence, never infers it.

Rows carry only a public task ID, fixed enums and counters. Anything absent,
invalid or conflicting is ``None``. Imports nothing from ``harder_practice``, so
that module can import this one.
"""
from __future__ import annotations

import re
from typing import Any

from . import budgeted

RECOVERY_KEYS = frozenset(('retries', 'reason', 'recovery_ms'))
RECOVERY_REASONS = frozenset(('reasoning_only', 'empty_response', 'mixed'))
MALFORMED_STATUSES = frozenset(('invalid_json', 'multiple_json_blocks', 'json_not_object'))
MAX_ELAPSED_SECONDS = 86400
_TASK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')


def valid_recovery(value: Any) -> bool:
    """Validate the shape of one recovery record; it is not yet tied to a turn."""
    if not isinstance(value, dict) or set(value) != RECOVERY_KEYS:
        return False
    retries, reason, recovery_ms = value['retries'], value['reason'], value['recovery_ms']
    return (type(retries) is int and retries > 0 and
            isinstance(reason, str) and reason in RECOVERY_REASONS and
            # Two different reasons need at least two retries.
            (reason != 'mixed' or retries >= 2) and
            (recovery_ms is None or type(recovery_ms) is int and recovery_ms >= 0))


def _outcome(item: dict[str, Any]) -> str | None:
    status = item.get('parse_status')
    if not isinstance(status, str):
        return None
    if status == 'empty_response':
        return 'empty'
    if status in MALFORMED_STATUSES:
        return 'malformed'
    if status == 'ok':
        return 'exact' if item.get('passed') is True else 'incorrect'
    return None


def _usage(item: dict[str, Any], outcome: str) -> tuple[int | None, int | None, int | None]:
    """Return reported (calls, last tokens, total tokens), or all unknown."""
    if outcome == 'empty':
        usage, session = item.get('empty_turn_usage'), item.get('assistant_session_id')
        if ('generation_usage' not in item and budgeted.valid_usage(usage) and
                isinstance(session, str) and usage['session_id'] == session):
            return usage['assistant_turns'], usage['output_tokens'], usage['total_output_tokens']
    else:
        usage = item.get('generation_usage')
        if 'empty_turn_usage' not in item and budgeted.valid_generation_usage(usage):
            return usage['assistant_turns'], usage['last_output_tokens'], usage['total_output_tokens']
    return None, None, None


def _elapsed(value: Any) -> int | float | None:
    # The range comparison also rejects NaN and infinities.
    return value if type(value) in (int, float) and 0 <= value <= MAX_ELAPSED_SECONDS else None


def _creditable(recovery: Any, calls: int | None, elapsed: int | float | None) -> bool:
    if not valid_recovery(recovery) or calls is None or calls <= recovery['retries']:
        return False
    recovery_ms = recovery['recovery_ms']
    # Round so 1.13 s compares as 1130 ms, not 1129.999...
    return recovery_ms is None or elapsed is not None and recovery_ms <= round(elapsed * 1000)


def matches_usage(recovery, usage, elapsed):
    """Check new receipts against counters validated by the practice controller."""
    return (isinstance(usage, dict) and type(usage.get('assistant_turns')) is int
            and _creditable(recovery, usage['assistant_turns'], _elapsed(elapsed)))


def summarize(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return one privacy-safe row per identifiable scored item, in input order.

    An item without a safe task ID or a known parse status is omitted: no row
    could describe it without inventing an outcome.
    """
    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        task_id, outcome = item.get('task_id'), _outcome(item)
        if outcome is None or not isinstance(task_id, str) or _TASK_ID.fullmatch(task_id) is None:
            continue
        calls, last_tokens, total_tokens = _usage(item, outcome)
        elapsed = _elapsed(item.get('elapsed_seconds'))
        recovery = item.get('recovery')
        credited = recovery if _creditable(recovery, calls, elapsed) else {}
        rows.append({
            'task_id': task_id, 'outcome': outcome,
            'calls': calls, 'last_tokens': last_tokens, 'total_tokens': total_tokens,
            'retries': credited.get('retries'), 'reason': credited.get('reason'),
            'recovery_ms': credited.get('recovery_ms'), 'elapsed_seconds': elapsed,
            # Requires the session-bound terminal receipt and verified empty usage.
            'exhausted': True if (outcome == 'empty' and calls is not None
                                  and item.get('reasoning_length_stop') is True) else None,
        })
    return rows

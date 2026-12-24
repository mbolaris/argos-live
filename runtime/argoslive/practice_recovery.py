"""Bounded telemetry from the current harder-practice CLI process only."""
import json
import re


def reasoning_length_stop(stdout, session, model):
    """Use the terminal receipt, never a token count, for a reasoning-only length stop."""
    if not model or not isinstance(stdout, bytes) or len(stdout) > 1024**2:
        return False
    try:
        value = json.loads(stdout)
        meta = value.get('result', value)['meta']
        agent = meta['agentMeta']
        terminal = meta['agentTerminal']
        return (agent['sessionId'] == session and agent['provider'] == 'ollama'
                and agent['model'] == model and meta['finalAssistantVisibleText'] == ''
                and type(terminal['version']) is int and terminal['version'] == 1
                and terminal['lastMessageRole'] == 'assistant'
                and terminal['finalTextState'] == 'reasoning_only'
                and terminal['lastAssistantStopReason'] == 'length')
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False

# OpenClaw 2026.12.17. Unknown log forms are not evidence of a retry.
_EVENT = re.compile(
    rb'\[agent/embedded\] (reasoning-only assistant turn|empty response) detected: '
    rb'runId=([^ \r\n]+) sessionId=([^ \r\n]+) provider=([^ \r\n]+)'
    rb'(?: stopReason=[a-zA-Z0-9_-]+)? \xe2\x80\x94 retrying ([12])/([12]) '
    rb'with visible-answer continuation'
)


class RecoveryObserver:
    """Measure approximate CLI time after the first observed continuation warning."""

    def __init__(self, session, model):
        self.session = session.encode()
        self.provider = ('ollama/' + model).encode() if model else None
        self.first_seen = None

    def _events(self, data):
        if not isinstance(data, bytes) or len(data) > 1024 * 1024:
            return []
        events = []
        for line in data.splitlines():
            match = _EVENT.fullmatch(line)
            if match and match[3] == self.session and match[4] == self.provider:
                events.append(match)
                if len(events) > 3:
                    return []
        return events

    def observe(self, stderr, now):
        # communicate() reports cumulative stderr at each 200 ms timeout on Linux.
        if self.first_seen is None and stderr and b'visible-answer continuation' in stderr:
            events = self._events(stderr)
            if events:
                self.first_seen = (events[0][0], now)

    def finish(self, stderr, now):
        events = self._events(stderr)
        if not events:
            return None
        reasons = []
        for event in events:
            reasoning = event[1] == b'reasoning-only assistant turn'
            reason = 'reasoning_only' if reasoning else 'empty_response'
            if (event[2] != events[0][2] or int(event[6]) != (2 if reasoning else 1)
                    or int(event[5]) != reasons.count(reason) + 1):
                return None
            reasons.append(reason)
        ms = None
        if self.first_seen and self.first_seen[0] == events[0][0] and self.first_seen[1] < now:
            ms = round((now - self.first_seen[1]) * 1000)
        return {'retries': len(events), 'reason': reasons[0] if len(set(reasons)) == 1 else 'mixed',
                'recovery_ms': ms}

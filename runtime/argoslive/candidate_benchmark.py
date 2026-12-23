"""Chat-only ability measurements for verified candidate profiles."""
from collections import Counter
import hashlib
import json
import time

from . import ability
from .candidate_profiles import verify


def run(client, tag, digest, *, suite='standard', cancel=None, clock=time.monotonic):
    if suite not in ('quick', 'standard'):
        raise ValueError('Choose quick or standard')
    profile, _ = verify(client, tag, digest)
    data = ability.load(suite)
    items = data['items']
    rows = []
    for item in items:
        if cancel and cancel.is_set():
            break
        started = clock()
        reply = client.chat(tag, [{'role': 'user', 'content': item['prompt']}],
                            options=profile.options(), think=profile.think,
                            keep_alive='5m', cancel=cancel)
        stop = reply.get('final', {}).get('done_reason')
        scored = ability.score(item, reply.get('text', ''))
        if stop != 'stop':
            scored = {'outcome': 'incomplete', 'score': 0}
        rows.append({'id': item['id'], 'outcome': scored.get('outcome', 'unscored') if scored else 'unscored',
                     'score': scored.get('score') if scored else None,
                     'stop': stop if stop in ('stop', 'length') else 'unknown',
                     'seconds': max(0, clock() - started)})
    return {'schema': 'argos-candidate-chat-bench/1', 'tag': tag, 'digest': digest,
            'backend_version': client.version(), 'suite': suite, 'suite_version': data['version'],
            'suite_digest': hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
            'options': profile.options(), 'think': profile.think, 'request_format': 'chat',
            'total': len(items), 'completed': len(rows),
            'complete': len(rows) == len(items) and all(r['stop'] == 'stop' for r in rows),
            'outcomes': dict(Counter(r['outcome'] for r in rows)), 'items': rows}

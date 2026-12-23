"""Small compatibility probes. Tool calls are inspected and never executed."""
import json

from .candidate_profiles import verify

TOOL = {'type': 'function', 'function': {
    'name': 'lookup_item', 'description': 'Look up an item in the test inventory.',
    'parameters': {'type': 'object', 'properties': {'item': {'type': 'string'}},
                   'required': ['item'], 'additionalProperties': False}}}
FRAMING = ('<|message|>', '<|start|>', '<|eom|>', '<|eot|>', '<think>', '</think>')


def run(client, tag, digest, *, cancel=None):
    profile, capabilities = verify(client, tag, digest)
    options = profile.options()
    rows = []
    cases = [
        ('number', 'Reply with only the number: 10 times 3 minus 1.'),
        ('text', 'Reply with exactly READY.'),
        ('json', 'Reply with only a JSON object with the key "count" and value 3.'),
    ]
    def receipt(name, reply, passed, calls=0, format_status=None):
        final = reply.get('final', {})
        rows.append({'case': name, 'passed': bool(passed),
                     'framing_detected': any(s in reply.get('text', '') for s in FRAMING),
                     'stop_reason': final.get('done_reason') if final.get('done_reason') in
                     ('stop', 'length', 'load', 'unload') else 'unknown',
                     'tool_call_count': calls,
                     'elapsed_seconds': reply.get('elapsed_seconds')})
        if format_status is not None:
            rows[-1]['format_status'] = format_status
        if rows[-1]['framing_detected'] or rows[-1]['stop_reason'] != 'stop':
            rows[-1]['passed'] = False
    for name, prompt in cases:
        for endpoint in ('generate', 'chat'):
            kwargs = dict(options=options, think=profile.think, cancel=cancel, keep_alive='5m')
            if endpoint == 'generate':
                reply = client.generate(tag, prompt, **kwargs)
            else:
                reply = client.chat(tag, [{'role': 'user', 'content': prompt}], **kwargs)
            text = reply.get('text', '').strip()
            format_status = None
            if name == 'json':
                try:
                    value = json.loads(text)
                    passed = isinstance(value, dict) and value == {'count': 3} and type(value['count']) is int
                    format_status = 'valid' if passed else 'unexpected-value'
                except (ValueError, KeyError):
                    passed = False
                    format_status = 'markdown-fence' if text.startswith('```') else 'invalid-json'
            else:
                passed = text == {'number': '29', 'text': 'READY'}[name]
            receipt(endpoint + '-' + name, reply, passed, format_status=format_status)
    messages = [{'role': 'user', 'content': 'The count is 2.'},
                {'role': 'assistant', 'content': 'Understood.'},
                {'role': 'user', 'content': 'Correction, the count is 4. Reply with only the count.'}]
    reply = client.chat(tag, messages, options=options, think=profile.think, cancel=cancel, keep_alive='5m')
    receipt('chat-correction', reply, reply.get('text', '').strip() == '4')
    if 'tools' in capabilities:
        calls = []
        def collect(event):
            message = event.get('message', {})
            if isinstance(message, dict):
                value = message.get('tool_calls', [])
                if isinstance(value, list):
                    calls.extend(value)
        reply = client.chat(tag, [{'role': 'user', 'content': 'Use lookup_item to look up water.'}],
                            tools=[TOOL], callback=collect, options=options, think=profile.think,
                            cancel=cancel, keep_alive='5m')
        function = calls[0].get('function') if len(calls) == 1 and isinstance(calls[0], dict) else None
        valid = (isinstance(function, dict) and function.get('name') == 'lookup_item'
                 and function.get('arguments') == {'item': 'water'})
        receipt('chat-tool', reply, valid, len(calls))
    else:
        rows.append({'case': 'chat-tool', 'passed': False, 'status': 'unsupported'})
    return {'schema': 'argos-candidate-probe/1', 'tag': tag, 'digest': digest,
            'backend_version': client.version(), 'options': options, 'think': profile.think,
            'cases': rows, 'passed': all(r['passed'] for r in rows),
            'chat_passed': all(r['passed'] for r in rows if r['case'].startswith('chat-'))}

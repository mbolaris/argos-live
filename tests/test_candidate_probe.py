import sys
import copy
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import candidate_probe, candidate_profiles, candidate_benchmark
from unittest.mock import patch

DIGEST = 'a' * 64
QWEN = 'qwen4-unbound:v2-q4'
MUSE = 'muse-glimmer-unbound:1.5-q4'


class FakeClient:
    def __init__(self, tag=QWEN):
        self.tag = tag
        self.requests = []
        self.leak = False
        self.stop = 'stop'

    def list(self):
        return {'models': [{'name': self.tag, 'digest': DIGEST}]}

    def show(self, tag):
        return {'capabilities': ['completion', 'tools'] + (['thinking'] if tag == QWEN else [])}

    def version(self):
        return 'fixture'

    def reply(self, text):
        return {'text': ('<|message|>' if self.leak else '') + text,
                'final': {'done_reason': self.stop}, 'elapsed_seconds': 1}

    def generate(self, tag, prompt, **kw):
        self.requests.append(kw)
        return self.reply('29' if 'times' in prompt else 'READY' if 'READY' in prompt else '{"count":3}')

    def chat(self, tag, messages, **kw):
        self.requests.append(kw)
        if kw.get('tools'):
            kw['callback']({'message': {'tool_calls': [
                {'function': {'name': 'lookup_item', 'arguments': {'item': 'water'}}}]}})
            return self.reply('')
        if len(messages) > 1:
            return self.reply('4')
        return self.generate(tag, messages[0]['content'], **kw)


class CandidateTests(unittest.TestCase):
    def test_chat_benchmark_records_truncation_and_suite_identity(self):
        client = FakeClient()
        client.stop = 'length'
        data = {'version': 'test', 'items': [{'id': 'one', 'prompt': 'READY'}]}
        with patch.object(candidate_benchmark.ability, 'load', return_value=data), \
             patch.object(candidate_benchmark.ability, 'score', return_value={'score': 1, 'outcome': 'pass'}):
            result = candidate_benchmark.run(client, QWEN, DIGEST)
        self.assertFalse(result['complete'])
        self.assertEqual(result['items'][0]['outcome'], 'incomplete')
        self.assertEqual(result['request_format'], 'chat')
        self.assertNotIn('text', result['items'][0])
    def test_profiles_and_complete_probe(self):
        for tag, think in ((QWEN, False), (MUSE, None)):
            client = FakeClient(tag)
            result = candidate_probe.run(client, tag, DIGEST)
            self.assertTrue(result['passed'])
            self.assertTrue(result['chat_passed'])
            self.assertEqual(len(result['cases']), 8)
            self.assertTrue(all(r['think'] is think for r in client.requests))
            self.assertEqual(candidate_profiles.openclaw_entry(tag)['reasoning'], tag == QWEN)

    def test_unknown_and_digest_mismatch_rejected_before_inference(self):
        client = FakeClient()
        for tag, digest in [('unknown', DIGEST), (QWEN, 'b' * 64), (QWEN, '')]:
            with self.assertRaises(ValueError):
                candidate_probe.run(client, tag, digest)
        self.assertEqual(client.requests, [])

    def test_framing_and_length_stop_fail(self):
        client = FakeClient()
        client.leak = True
        self.assertFalse(candidate_probe.run(client, QWEN, DIGEST)['passed'])
        client.leak = False
        client.stop = 'length'
        self.assertFalse(candidate_probe.run(client, QWEN, DIGEST)['passed'])

    def test_capability_mismatch(self):
        client = FakeClient(MUSE)
        client.show = lambda tag: {'capabilities': ['completion', 'thinking']}
        with self.assertRaises(ValueError):
            candidate_probe.run(client, MUSE, DIGEST)

    def test_baseline_uses_same_chat_settings(self):
        client = FakeClient('qwen3.8:27b')
        client.show = lambda tag: {'capabilities': ['completion', 'thinking']}
        result = candidate_benchmark.run(client, 'qwen3.8:27b', DIGEST, suite='quick')
        self.assertEqual(result['options'], candidate_profiles.resolve(QWEN).options())
        self.assertIs(result['think'], False)

    def test_no_tool_support(self):
        client = FakeClient()
        client.show = lambda tag: {'capabilities': ['completion', 'thinking']}
        result = candidate_probe.run(client, QWEN, DIGEST)
        self.assertFalse(result['passed'])
        self.assertEqual(result['cases'][-1]['status'], 'unsupported')

    def test_lab_config_is_separate_and_rejects_fallbacks(self):
        source = {'models': {'providers': {'ollama': {'baseUrl': 'http://127.0.0.1:1', 'models': []}}},
                  'agents': {'defaults': {'model': {'primary': 'ollama/old'}}},
                  'tools': {'deny': ['exec']}}
        original = copy.deepcopy(source)
        result = candidate_profiles.lab_config(source, QWEN, 'http://127.0.0.1:11436')
        self.assertEqual(source, original)
        self.assertEqual(result['tools'], original['tools'])
        self.assertEqual(result['agents']['defaults']['model']['primary'], 'ollama/' + QWEN)
        for endpoint in ('https://example.com', 'http://127.0.0.1', 'http://192.168.1.2:11436'):
            with self.assertRaises(ValueError):
                candidate_profiles.lab_config(source, QWEN, endpoint)
        source['agents']['defaults']['model']['fallbacks'] = ['other']
        with self.assertRaises(ValueError):
            candidate_profiles.lab_config(source, QWEN, 'http://127.0.0.1:11436')

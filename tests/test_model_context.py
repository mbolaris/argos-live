from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import startup
from argoslive.model_context import DEFAULT_CONTEXT_TOKENS, configured_context_tokens


def config(rows):
    return {'models': {'providers': {'ollama': {'api': 'ollama', 'models': rows}}}}


class ConfiguredContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'openclaw.json'

    def write(self, value):
        self.path.write_text(value if isinstance(value, str) else json.dumps(value), encoding='utf-8')

    def test_reads_the_configured_model_row(self):
        self.write(config([
            {'id': 'qwen3:8b', 'contextWindow': 32768, 'params': {'num_ctx': 32768}},
            {'id': 'qwen3.8:27b', 'contextWindow': 65536, 'params': {'num_ctx': 65536}},
        ]))
        self.assertEqual(configured_context_tokens(self.path, 'qwen3.8:27b'), 65536)
        self.assertEqual(configured_context_tokens(self.path, 'ollama/qwen3.8:27b'), 65536)
        self.assertEqual(configured_context_tokens(self.path, 'qwen3:8b'), 32768)

    def test_num_ctx_is_preferred_and_context_window_is_the_fallback(self):
        self.write(config([{'id': 'a', 'contextWindow': 65536, 'params': {'num_ctx': 49152}},
                           {'id': 'b', 'contextWindow': 65536}]))
        self.assertEqual(configured_context_tokens(self.path, 'a'), 49152)
        self.assertEqual(configured_context_tokens(self.path, 'b'), 65536)

    def test_missing_or_invalid_settings_keep_the_default(self):
        self.assertEqual(configured_context_tokens(self.path, 'a'), DEFAULT_CONTEXT_TOKENS)  # no file
        for value in ('{not json', [], {'models': {}}, config('rows'),
                      config([{'id': 'other', 'contextWindow': 65536}]),
                      config([{'id': 'a', 'contextWindow': True}]),
                      config([{'id': 'a', 'contextWindow': 65536.0}]),
                      config([{'id': 'a', 'params': {'num_ctx': 1024}}]),
                      config([{'id': 'a', 'params': {'num_ctx': 10 ** 7}}])):
            with self.subTest(value=value):
                self.write(value)
                self.assertEqual(configured_context_tokens(self.path, 'a'), DEFAULT_CONTEXT_TOKENS)
        self.write(config([{'id': 'a', 'contextWindow': 65536}]))
        self.assertEqual(configured_context_tokens(self.path, None), DEFAULT_CONTEXT_TOKENS)


class StartupContextTests(unittest.TestCase):
    """Startup loads the model at its configured context, so Ollama reports that size to OpenClaw."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.backend_options, self.generate_options = [], []

    def controller(self):
        test = self

        class Client:
            def generate(self, model, prompt, **options):
                test.generate_options.append(options['options'])
                return {'text': 'Hello', 'time_to_first_token_seconds': .1, 'elapsed_seconds': .2,
                        'final': {'eval_count': 2, 'eval_duration': 1000000000}}
            def ps(self):
                return {'models': [{'name': 'qwen3.8:27b', 'size': 1, 'size_vram': 1}]}
            def unload(self, model):
                pass

        @contextmanager
        def backend(target, **options):
            self.backend_options.append(options)
            yield Client()

        @contextmanager
        def gateway(home, **options):
            yield 'http://127.0.0.1:18789'

        value = startup.Controller(
            self.home, configure=lambda home, **kw: None,
            resolve_source=lambda home: (home / 'image', 'qwen3.8:27b'),
            backend=backend, gateway=gateway, ready=lambda origin: True,
            conversation=lambda path, **kw: 'http://127.0.0.1:18789/chat')
        self.addCleanup(value.close)
        return value

    def run_until_ready(self):
        value = self.controller()
        value.start()
        deadline = time.monotonic() + 5
        while value.snapshot()['phase'] != 'ready':
            if time.monotonic() > deadline:
                self.fail('Startup did not reach ready: ' + json.dumps(value.snapshot()))
            time.sleep(.01)

    def test_configured_context_reaches_the_backend_and_the_warmup(self):
        (self.home / '.openclaw').mkdir()
        (self.home / '.openclaw/openclaw.json').write_text(json.dumps(config(
            [{'id': 'qwen3.8:27b', 'contextWindow': 65536, 'params': {'num_ctx': 65536}}])))
        self.run_until_ready()
        self.assertEqual(self.backend_options[0]['context_tokens'], 65536)
        self.assertEqual(self.generate_options[0]['num_ctx'], 65536)

    def test_without_settings_startup_keeps_32k(self):
        self.run_until_ready()
        self.assertEqual(self.backend_options[0]['context_tokens'], 32768)
        self.assertEqual(self.generate_options[0]['num_ctx'], 32768)


if __name__ == '__main__':
    unittest.main()

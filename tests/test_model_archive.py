"""Offline tests for the Models page of Argos Library. A small stand-in plays the part of Ollama."""
import contextlib
import hashlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

LIBRARY_DIR = Path(__file__).resolve().parents[1] / 'scripts/offline_archive/library'
sys.dont_write_bytecode = True
_SPEC = importlib.util.spec_from_file_location('argos_library', LIBRARY_DIR / 'argos_library.py')
lib = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lib)
ma = sys.modules['model_archive']
IMAGE = 'application/vnd.ollama.image.'


def gguf(facts, tensors):
    """A model file with real headers and no weights."""
    def text(value):
        return struct.pack('<Q', len(value.encode())) + value.encode()
    out = b'GGUF' + struct.pack('<IQQ', 3, len(tensors), len(facts))
    for key, value in facts.items():
        out += text(key)
        if isinstance(value, str):
            out += struct.pack('<I', 8) + text(value)
        elif isinstance(value, list):
            out += struct.pack('<IIQ', 9, 8, len(value)) + b''.join(text(v) for v in value)
        else:
            out += struct.pack('<II', 4, value)
    for name, shape in tensors.items():
        out += text(name) + struct.pack('<I', len(shape)) + struct.pack(f'<{len(shape)}Q', *shape) + struct.pack('<IQ', 0, 0)
    return out


DENSE = gguf({'general.architecture': 'qwen3', 'qwen3.block_count': 2, 'qwen3.context_length': 4096, 'qwen3.embedding_length': 10,
              'tokenizer.ggml.tokens': ['a', 'bc'], 'tokenizer.chat_template': '<think> tools'},
             {'token_embd.weight': [10, 100], 'blk.0.ffn_up.weight': [10, 50]})
MIXED = gguf({'general.architecture': 'moe', 'moe.expert_count': 8, 'moe.expert_used_count': 2},
             {'token_embd.weight': [10, 100], 'output.weight': [10, 100], 'blk.0.ffn_up_exps.weight': [10, 20, 8],
              'blk.0.attn_q.weight': [10, 30], 'per_layer_token_embd.weight': [10, 500]})
SEARCH = gguf({'general.architecture': 'nomic-bert'}, {'token_embd.weight': [10, 10]})


class Drive:
    """A drive laid out like the model drive."""

    def __init__(self, path):
        self.path, self.root = Path(path), Path(path) / 'models/ollama-store'
        (self.root / 'blobs').mkdir(parents=True)
        program = self.path / 'software/ollama/bin/ollama'
        program.parent.mkdir(parents=True)
        program.write_bytes(b'')

    def blob(self, data):
        digest = hashlib.sha256(data).hexdigest()
        (self.root / 'blobs' / f'sha256-{digest}').write_bytes(data)
        return {'digest': f'sha256:{digest}', 'size': len(data)}

    def manifest(self, weights, quant='Q4_K_M', extra=()):
        layers = [{'mediaType': IMAGE + 'model', **self.blob(w)} for w in weights]
        layers += [{'mediaType': IMAGE + kind, **self.blob(data)} for kind, data in extra]
        return {'config': self.blob(json.dumps({'file_type': quant}).encode()), 'layers': layers}

    def add(self, place, manifest, base='manifests'):
        path = self.root / base / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest), encoding='utf-8')


class StandIn(BaseHTTPRequestHandler):
    """Enough of Ollama to load a model and talk."""
    pace = 0
    words = ('Draw ', 'water ', 'from the **well**.')

    def log_message(self, *args):
        pass

    def reply(self, value, status=200):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply({'models': [{'name': name} for name in self.server.loaded]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.asked.append((self.path, body))
        if self.path == '/api/generate':
            self.server.gate.wait(20)
            if self.server.refuse:
                return self.reply({'error': self.server.refuse}, 500)
            self.server.loaded[:] = [body['model']]
            return self.reply({'done': True})
        self.send_response(200)
        self.end_headers()
        parts = [{'message': {'thinking': 'Hmm. '}}] * bool(body.get('think')) + [{'message': {'content': w}} for w in self.words]
        with contextlib.suppress(OSError):
            for part in parts + [{'done': True, 'done_reason': 'stop', 'eval_count': 3, 'eval_duration': 100_000_000}]:
                self.wfile.write(json.dumps(part).encode() + b'\n')
                self.wfile.flush()
                time.sleep(self.pace)


def stand_in(port=0):
    server = ThreadingHTTPServer(('127.0.0.1', port), StandIn)
    server.daemon_threads = True
    server.loaded, server.asked, server.refuse, server.gate = [], [], '', threading.Event()
    server.gate.set()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Program:
    """Stands in for the Ollama program: starting it starts the stand-in server."""
    started = []

    def __init__(self, command, env, **_):
        self.command, self.env, self.pid, self.code = command, env, 2 ** 22 + 1, None
        self.server = stand_in(int(env['OLLAMA_HOST'].rsplit(':', 1)[1]))
        Program.started.append(self)

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0
        self.server.shutdown()
        self.server.server_close()

    def wait(self, timeout=None):
        return self.code


def free_port():
    with ThreadingHTTPServer(('127.0.0.1', 0), StandIn) as server:
        return server.server_address[1]


class ModelCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.drive = Drive(self.temp / 'argos-models')
        self.drive.add('registry.ollama.ai/library/qwen3/8b', self.drive.manifest([DENSE]))
        self.neighbour = stand_in()
        self.addCleanup(self.neighbour.server_close)
        self.addCleanup(self.neighbour.shutdown)
        self.archive = ma.ModelArchive([self.drive.path], self.temp / 'state', self.temp / 'home',
                                       ((self.neighbour.server_address[1], 'The Argos assistant'),), free_port())
        self.addCleanup(self.archive.runner.stop)

    def names(self):
        return {m['name']: m for m in self.archive.scan()}


class RuntimeTests(unittest.TestCase):
    def test_version_check_rejects_wrong_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            program = Path(temp) / 'ollama'
            program.touch()
            with mock.patch.object(ma.subprocess, 'run') as run:
                run.return_value.returncode = 0
                run.return_value.stdout = ''
                run.return_value.stderr = 'Warning: client version is 0.40.21'
                with self.assertRaisesRegex(ma.ModelError, 'differs'):
                    ma.check_runtime(program)
                run.return_value.stderr = 'Warning: client version is ' + ma.OLLAMA_VERSION
                ma.check_runtime(program)


class ScanTests(ModelCase):
    def test_dense_model_uses_every_parameter(self):
        model = self.names()['qwen3:8b']
        self.assertEqual((model['title'], model['family'], model['country'], model['version']), ('Qwen3 8B', 'Qwen', 'CN', 3))
        self.assertEqual((model['total'], model['active'], model['steady'], model['table']), (1500, 1500, 1500, 0))
        self.assertEqual((model['layers'], model['context'], model['bits'], model['variant']), (2, 4096, 4, 'Q4_K_M'))
        self.assertTrue(model['thinks'] and model['tools'] and model['chats'])
        self.assertFalse(model['uncensored'] or model['sees'])

    def test_mixture_counts_only_the_experts_in_use(self):
        self.drive.add('registry.ollama.ai/library/moe/1b', self.drive.manifest([MIXED]))
        model = self.names()['moe:1b']
        # 1000 output + 300 shared, and 2 of 8 experts of 200 each. The lookup table is counted apart.
        self.assertEqual((model['total'], model['steady'], model['active'], model['table']), (3900, 1300, 1700, 5000))
        self.assertEqual((model['experts'], model['experts_used']), (8, 2))
        self.assertEqual((model['family'], model['country']), ('moe', None))

    def test_uncensored_search_and_picture_models_are_marked(self):
        self.drive.add('hf.co/someone/Qwen3-8B-abliterated-GGUF/Q8_0', self.drive.manifest([DENSE], 'Q8_0', [('projector', b'eyes')]))
        self.drive.add('registry.ollama.ai/library/nomic-embed-text/v1.5', self.drive.manifest([SEARCH], 'F16'))
        models = self.names()
        changed = models['hf.co/someone/Qwen3-8B-abliterated-GGUF:Q8_0']
        self.assertTrue(changed['uncensored'] and changed['sees'])
        self.assertEqual(changed['bits'], 8)
        self.assertNotEqual(changed['group'], models['qwen3:8b']['group'])
        self.assertFalse(models['nomic-embed-text:v1.5']['chats'])

    def test_newer_manifest_lists_and_missing_twins(self):
        real = self.drive.manifest([DENSE])
        listing = {'manifests': [{'format': 'safetensors', 'digest': 'sha256:' + '0' * 64},
                                 {'format': 'gguf', **self.drive.blob(json.dumps(real).encode())}]}
        self.drive.add('registry.ollama.ai/library/qwen3/14b', listing, 'manifests-v2')
        twin = {**real, 'layers': real['layers'] + [{'mediaType': 'application/vnd.other+json', 'digest': 'sha256:' + '1' * 64, 'size': 9}]}
        self.drive.add('registry.ollama.ai/library/qwen3/4b', twin)
        self.assertLessEqual({'qwen3:14b', 'qwen3:4b'}, set(self.names()))

    def test_damaged_and_incomplete_models_do_not_hide_the_rest(self):
        short = self.drive.manifest([MIXED])
        (self.drive.root / 'blobs' / short['layers'][0]['digest'].replace(':', '-')).write_bytes(MIXED[:60])
        self.drive.add('registry.ollama.ai/library/short/1b', short)
        self.drive.add('registry.ollama.ai/library/cut/1b', self.drive.manifest([DENSE[:80]]))
        self.drive.add('registry.ollama.ai/library/escape/1b', {'config': {}, 'layers': [{'mediaType': IMAGE + 'model', 'digest': '../../x', 'size': 1}]})
        (self.drive.root / 'manifests/registry.ollama.ai/library/qwen3/bad').write_text('{')
        self.assertEqual(set(self.names()), {'qwen3:8b'})

    def test_second_copy_is_listed_once_and_new_models_appear(self):
        other = Drive(self.temp / 'argos-archive')
        other.add('registry.ollama.ai/library/qwen3/8b', other.manifest([DENSE]))
        self.archive.drives.append(other.path)
        self.assertEqual(self.names()['qwen3:8b']['drives'], ['argos-models', 'argos-archive'])
        other.add('registry.ollama.ai/library/qwen3/1b', other.manifest([DENSE]))
        self.assertIn('qwen3:1b', self.names())

    def test_missing_drive_has_a_plain_message(self):
        self.archive.drives = [self.temp / 'gone']
        with self.assertRaisesRegex(ma.ModelError, 'not connected'):
            self.archive.scan()

    def test_latest_scores_speed_and_assistants(self):
        logs = self.drive.path / 'logs'
        (logs / 'standard-a').mkdir(parents=True)
        row = {'suite': 'argos-hard-math-3mode', 'model': 'ollama/qwen3:8b', 'pass': 3, 'partial': 1, 'attempts': 9, 'critical': 1, 'recorded': '2026-12-01'}
        (logs / 'suite-ledger.jsonl').write_text('\n'.join(['junk', json.dumps(row), json.dumps({**row, 'pass': 5, 'recorded': '2026-12-02'})]))
        (logs / 'standard-a/r.json').write_text(json.dumps({
            'kind': 'ability', 'suite': 'standard', 'state': 'completed', 'model': 'qwen3:8b', 'created': '2026-12-03',
            'summary': {'correct': 60, 'total': 70}, 'items': [{'measurement': {'raw': {'eval_count': 50, 'eval_duration': 10 ** 9}}}]}))
        state = self.temp / 'home/.config/argos-live/state.json'
        state.parent.mkdir(parents=True)
        state.write_text('{"model": "qwen3:8b"}')
        model, = self.archive.overview()['models']
        self.assertEqual([(t['test'], t['passed'], t['total'], t['dangerous']) for t in model['tests']],
                         [('General ability', 60, 70, 0), ('Hard math', 5, 9, 1)])
        self.assertEqual((model['speed'], model['used_by']), (50.0, ['Argos']))
        self.assertNotIn('store', model)


class RunCase(ModelCase):
    def setUp(self):
        super().setUp()
        Program.started = []
        graphics = {'graphics': None, 'memory': None}
        for patch in (mock.patch.object(ma, 'check_runtime'), mock.patch.object(ma.subprocess, 'Popen', Program),
                      mock.patch.object(self.archive, 'machine', lambda: graphics)):
            patch.start()
            self.addCleanup(patch.stop)
        # Stop the model before its program stand-in is taken away.
        self.addCleanup(self.archive.runner.stop)
        self.runner = self.archive.runner

    def settle(self, phase):
        for _ in range(200):
            if self.runner.status()['phase'] == phase:
                return self.runner.status()
            time.sleep(0.03)
        self.fail(f'Never became {phase}: {self.runner.status()}')


class UseTests(RunCase):
    def test_use_chat_and_stop(self):
        self.assertEqual(self.runner.use('qwen3:8b')['phase'], 'loading')
        self.assertEqual(self.settle('ready')['model'], 'qwen3:8b')
        program, = Program.started
        self.assertEqual(program.env['OLLAMA_HOST'], f'127.0.0.1:{self.runner.port}')
        self.assertEqual((program.env['OLLAMA_MODELS'], program.env['OLLAMA_NOPRUNE']), (str(self.drive.root), '1'))
        ask = {'model': 'qwen3:8b', 'messages': [{'role': 'user', 'content': 'How?'}], 'think': True}
        pieces = list(self.runner.chat(ask))
        self.assertEqual(pieces[0], {'thinking': 'Hmm. '})
        self.assertEqual(''.join(p.get('text', '') for p in pieces), 'Draw water from the **well**.')
        self.assertEqual(pieces[-1], {'done': True, 'words': 3, 'speed': 30.0, 'cut': False})
        self.assertIn('qwen3:8b', self.runner.load_times())
        self.assertEqual(self.runner.stop()['phase'], 'idle')
        self.assertEqual(program.code, 0)
        with self.assertRaisesRegex(ma.ModelError, 'not loaded'):
            self.runner.chat(ask)
        self.assertEqual(self.neighbour.asked, [])  # The assistant's own server is only ever looked at.

    def test_busy_graphics_card_asks_first(self):
        self.neighbour.loaded[:] = ['qwen3.8:27b']
        with self.assertRaises(ma.ModelError) as caught:
            self.runner.use('qwen3:8b')
        self.assertEqual((caught.exception.status, caught.exception.extra),
                         (409, {'busy': [{'who': 'The Argos assistant', 'model': 'qwen3.8:27b'}]}))
        self.assertEqual(Program.started, [])
        self.runner.use('qwen3:8b', force=True)
        self.settle('ready')

    def test_a_model_that_will_not_load_says_why(self):
        started = ma.Runner.start_server

        def start(runner, store):
            started(runner, store)
            runner.process.server.refuse = 'not enough memory'
        with mock.patch.object(ma.Runner, 'start_server', start):
            self.runner.use('qwen3:8b')
            self.assertIn('not enough memory', self.settle('failed')['error'])
        self.assertEqual(Program.started[0].code, 0)

    def test_stop_while_loading_wins(self):
        started = ma.Runner.start_server

        def start(runner, store):
            started(runner, store)
            runner.process.server.gate.clear()
        with mock.patch.object(ma.Runner, 'start_server', start):
            self.runner.use('qwen3:8b')
            for _ in range(200):
                if Program.started and Program.started[0].server.asked:
                    break
                time.sleep(0.02)
            self.runner.stop()
            Program.started[0].server.gate.set()
            time.sleep(0.3)
        self.assertEqual(self.runner.status(), {'phase': 'idle', 'model': None})

    def test_idle_unload_and_crash_are_noticed(self):
        self.runner.use('qwen3:8b')
        self.settle('ready')
        Program.started[0].server.loaded.clear()
        self.assertEqual(self.runner.status(), {'phase': 'idle', 'model': None, 'resting': 'qwen3:8b'})
        self.runner.use('qwen3:8b')
        self.settle('ready')
        Program.started[-1].code = 1
        self.assertEqual(self.runner.status()['phase'], 'failed')
        Program.started[-1].terminate()

    def test_foreign_server_on_the_port_is_left_alone(self):
        other = stand_in(self.runner.port)
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        self.runner.use('qwen3:8b')
        self.assertIn('already using port', self.settle('failed')['error'])
        self.assertEqual((Program.started, other.asked), ([], []))

    def test_refused_requests(self):
        self.drive.add('registry.ollama.ai/library/nomic-embed-text/v1.5', self.drive.manifest([SEARCH], 'F16'))
        for name, status in (('nothing:1b', 404), (None, 404), ('nomic-embed-text:v1.5', 400)):
            with self.subTest(name), self.assertRaises(ma.ModelError) as caught:
                self.runner.use(name)
            self.assertEqual(caught.exception.status, status)
        good = {'role': 'user', 'content': 'x'}
        for messages in (None, [], [{'role': 'system', 'content': 'x'}], [{'role': 'assistant', 'content': 'x'}], [{**good, 'content': 3}],
                         [{**good, 'content': 'x' * 60_001}], [good] * 81):
            with self.subTest(str(messages)[:40]), self.assertRaisesRegex(ma.ModelError, 'cannot be sent'):
                self.runner.chat({'model': 'qwen3:8b', 'messages': messages})


class WebTests(RunCase):
    """The same archive through the library's own web server."""

    def setUp(self):
        super().setUp()
        root = self.temp / 'books'
        (root / 'core').mkdir(parents=True)
        (root / 'core/INDEX.json').write_text('[]')
        self.app, self.pages = lib.make_servers(lib.Library([root], self.temp / 'state', ('127.0.0.1', 9)), 0, 0, models=self.archive)
        for server in (self.app, self.pages):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        self.origin = f'http://127.0.0.1:{self.app.server_address[1]}'

    def call(self, path, body=None, origin=None):
        connection = HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=20)
        self.addCleanup(connection.close)
        headers = {'Origin': origin or self.origin, 'Content-Type': 'application/json'}
        connection.request('GET' if body is None else 'POST', path, None if body is None else json.dumps(body), {} if body is None else headers)
        response = connection.getresponse()
        return response.status, response.read()

    def test_whole_visit(self):
        status, page = self.call('/models')
        self.assertEqual(status, 200)
        self.assertNotIn(b'style="', page)
        status, body = self.call('/api/models')
        self.assertEqual((status, json.loads(body)['models'][0]['name']), (200, 'qwen3:8b'))
        self.assertEqual(self.call('/api/models/use', {'model': 'qwen3:8b'})[0], 200)
        self.settle('ready')
        status, body = self.call('/api/models/chat', {'model': 'qwen3:8b', 'messages': [{'role': 'user', 'content': 'How?'}]})
        lines = [json.loads(line) for line in body.splitlines()]
        self.assertEqual((status, lines[0], lines[-1]['done']), (200, {'text': 'Draw '}, True))
        self.assertEqual(json.loads(self.call('/api/models/stop', {})[1])['phase'], 'idle')

    def test_other_sites_cannot_use_models(self):
        book_pages = f'http://127.0.0.1:{self.pages.server_address[1]}'
        for origin in (book_pages, 'https://example.com'):
            for path in ('use', 'stop', 'chat'):
                self.assertEqual(self.call(f'/api/models/{path}', {'model': 'qwen3:8b'}, origin)[0], 403)
        self.assertEqual(Program.started, [])

    def test_busy_reply_names_the_other_model(self):
        self.neighbour.loaded[:] = ['qwen3.8:27b']
        status, body = self.call('/api/models/use', {'model': 'qwen3:8b'})
        self.assertEqual((status, json.loads(body)['busy'][0]['model']), (409, 'qwen3.8:27b'))


if __name__ == '__main__':
    unittest.main()

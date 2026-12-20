"""Offline tests for the read-only Model Arena viewer."""
from http.client import HTTPConnection
import importlib.util
import json
import re
from pathlib import Path
import sys
import tempfile
import threading
import unittest

VIEWER_PATH = Path(__file__).resolve().parents[1] / 'scripts/model-arena/phone-server.py'
sys.dont_write_bytecode = True
_SPEC = importlib.util.spec_from_file_location('model_arena_phone_server', VIEWER_PATH)
viewer = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(viewer)


class ModelArenaViewerTests(unittest.TestCase):
    def start_viewer(self, logs_dir, reviewed_path=None):
        server = viewer.make_server(logs=logs_dir, port=0, reviewed_path=reviewed_path)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        return server

    def request(self, server, method, path, body=None, headers=None):
        conn = HTTPConnection(*server.server_address, timeout=10)
        self.addCleanup(conn.close)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        return response, response.read()

    def test_defaults_and_loopback_bind(self):
        self.assertEqual(viewer.DEFAULT_LOGS, Path('/mnt/argos-models/logs/fair-20261219'))
        self.assertEqual(viewer.DEFAULT_PORT, 8787)
        with tempfile.TemporaryDirectory() as tmp:
            server = self.start_viewer(Path(tmp) / 'missing', Path(tmp) / 'reviewed.json')
            self.assertEqual(server.server_address[0], '127.0.0.1')

    def test_index_and_snapshot_under_both_path_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / 'logs'
            run_dir = logs / 'fair-b50'
            run_dir.mkdir(parents=True)
            (run_dir / 'results.json').write_text(json.dumps({
                'run_id': 'fair-b50-sample',
                'records': [
                    {'model': 'qwen4'},
                    {'model_override': 'muse'},
                    {'model': 'qwen4'},
                ],
            }), encoding='utf-8')
            (run_dir / 'auto.jsonl').write_text(
                json.dumps({'outcome': 'pass'}) + '\n' + json.dumps({'outcome': 'fail'}) + '\n',
                encoding='utf-8',
            )
            reviewed_file = root / 'reviewed.json'
            reviewed_data = {'broad-50': {'q4': {'pass': 2, 'total': 2, 'median': 1.5}}}
            reviewed_file.write_text(json.dumps(reviewed_data), encoding='utf-8')

            server = self.start_viewer(logs, reviewed_file)
            for path in ('/', '/index.html', '/model-arena/', '/model-arena/index.html'):
                with self.subTest(path=path):
                    res, body = self.request(server, 'GET', path)
                    self.assertEqual(res.status, 200)
                    self.assertIn('text/html', res.getheader('Content-Type'))
                    self.assertEqual(res.getheader('Cache-Control'), 'no-store')
                    self.assertIn(b"fetch(SNAPSHOT,", body)
                    self.assertNotIn(b"fetch('/api/snapshot'", body)
                    self.assertNotIn(b"fetch('api/snapshot'", body)

            # The page builds its data address from its own path, because the relay strips
            # /model-arena and a page opened without the final slash would otherwise miss it.
            js = re.search(rb"const SNAPSHOT=location\.pathname\.replace\(/(.+?)/,''\)\+'/api/snapshot';", body)
            self.assertIsNotNone(js)
            pattern = re.compile(js.group(1).decode().replace('\\/', '/'))
            for page, expected in (('/model-arena', '/model-arena/api/snapshot'),
                                   ('/model-arena/', '/model-arena/api/snapshot'),
                                   ('/model-arena/index.html', '/model-arena/api/snapshot'),
                                   ('/', '/api/snapshot'), ('/index.html', '/api/snapshot')):
                with self.subTest(page=page):
                    self.assertEqual(pattern.sub('', page, count=1) + '/api/snapshot', expected)

            for path in ('/api/snapshot', '/model-arena/api/snapshot'):
                with self.subTest(path=path):
                    res, body = self.request(server, 'GET', path)
                    self.assertEqual(res.status, 200)
                    self.assertEqual(res.getheader('Content-Type'), 'application/json')
                    payload = json.loads(body)
                    self.assertIsNone(payload['error'])
                    self.assertEqual(payload['reviewed'], reviewed_data)
                    self.assertTrue(payload['checked'])
                    by_file = {row['file']: row for row in payload['live']}
                    self.assertEqual(by_file['results.json']['models'], {'qwen4': 2, 'muse': 1})
                    self.assertEqual(by_file['auto.jsonl']['auto_pass'], 1)
                    self.assertEqual(by_file['auto.jsonl']['records'], 2)

    def test_bare_mount_path_redirects_to_trailing_slash(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = self.start_viewer(Path(tmp) / 'logs', Path(tmp) / 'reviewed.json')
            for path, location in (('/model-arena', '/model-arena/'), ('/model-arena?x=1', '/model-arena/?x=1')):
                with self.subTest(path=path):
                    res, _ = self.request(server, 'GET', path)
                    self.assertEqual((res.status, res.getheader('Location')), (308, location))

    def test_unknown_paths_return_404(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = self.start_viewer(Path(tmp) / 'logs', Path(tmp) / 'reviewed.json')
            for path in ('/missing', '/model-arena/missing', '/model-arena-other/', '/reviewed.json',
                         '/api/other', '/model-arena/api/other'):
                with self.subTest(path=path):
                    res, _ = self.request(server, 'GET', path)
                    self.assertEqual(res.status, 404)

    def test_post_and_write_methods_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = self.start_viewer(Path(tmp) / 'logs', Path(tmp) / 'reviewed.json')
            for method in ('POST', 'PUT', 'DELETE', 'PATCH'):
                for path in ('/api/snapshot', '/model-arena/api/snapshot', '/'):
                    with self.subTest(method=method, path=path):
                        res, _ = self.request(server, method, path, body='{}',
                                              headers={'Content-Type': 'application/json'})
                        self.assertEqual(res.status, 405)
                        self.assertEqual(res.getheader('Allow'), 'GET')

    def test_missing_logs_folder_reports_existing_error_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = self.start_viewer(root / 'does-not-exist', root / 'reviewed.json')
            for path in ('/api/snapshot', '/model-arena/api/snapshot'):
                with self.subTest(path=path):
                    res, body = self.request(server, 'GET', path)
                    self.assertEqual(res.status, 200)
                    payload = json.loads(body)
                    self.assertEqual(payload['live'], [])
                    self.assertEqual(payload['reviewed'], {})
                    self.assertEqual(payload['error'], 'Evaluation logs unavailable')


if __name__ == '__main__':
    unittest.main()

import json
import re
import sys
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web import server, workspace


class WorkspaceTests(unittest.TestCase):
    def test_local_dashboard(self):
        with server.DashboardServer(port=0) as app:
            thread = threading.Thread(target=app.serve_forever, daemon=True)
            thread.start()
            try:
                for path in ['/home', '/home.js', '/arena', '/arena.js', '/workspace.js', '/workspace.css', '/api/activity', '/api/arena']:
                    for allowed in (False, True):
                        conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                        conn.request('GET', path, headers={'X-Argos-Token': app.token} if allowed else {})
                        response = conn.getresponse()
                        raw = response.read()
                        conn.close()
                        self.assertEqual(response.status, 200 if allowed else 403, path)
                        if allowed and path in ('/home', '/arena'):
                            self.assertIn(app.token.encode(), raw)
                            self.assertNotIn(b'__SESSION_TOKEN__', raw)
                        if allowed and path == '/api/activity':
                            body = json.loads(raw)
                            self.assertIn('runs', body)
                            self.assertIn('arena', body)
                            self.assertIn('activeExperiment', body)
                        if allowed and path == '/api/arena':
                            body = json.loads(raw)
                            self.assertIn('runs', body)
                            self.assertIn('summary', body)
                            self.assertNotIn('plan', body)
            finally:
                app.shutdown()
                thread.join()

    def test_every_desktop_menu_link_opens(self):
        """The menu shipped once with a Practice link that had no page behind it."""
        script = (server.ASSETS / 'workspace.js').read_text(encoding='utf-8')
        links = set(re.findall(r"desktop: '([^'#]+)", script))
        self.assertIn('/practice', links)
        with server.DashboardServer(port=0) as app:
            thread = threading.Thread(target=app.serve_forever, daemon=True)
            thread.start()
            try:
                def get(path, headers):
                    conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                    conn.request('GET', path, headers=headers)
                    response = conn.getresponse()
                    raw = response.read()
                    conn.close()
                    return response.status, raw

                pages = set(links)
                for page in sorted(links):
                    self.assertEqual(get(page, {})[0], 403, page)
                    status, raw = get(page, {'X-Argos-Token': app.token})
                    self.assertEqual(status, 200, page)
                    self.assertNotIn(b'__SESSION_TOKEN__', raw)
                    # Each page's own scripts and styles must be served too.
                    pages |= set(re.findall(r'(?:src|href)="(/[\w./-]+\.(?:js|css))', raw.decode()))
                for asset in sorted(pages - links):
                    self.assertEqual(get(asset, {'X-Argos-Token': app.token})[0], 200, asset)
            finally:
                app.shutdown()
                thread.join()

    def test_review_identity_and_separate_assistant(self):
        row = dict(id='x', model='test', status='complete', updated='2026-01-01')
        review = dict(run_id='x', model='test', review_kind='human', partial=0,
                      fail=0, critical_failures=0, **{'pass': 2})
        app = SimpleNamespace(startup=SimpleNamespace(snapshot=lambda: dict(model='assistant', gateway_ready=True)))
        with patch.object(workspace.activity, 'snapshot', return_value={'runs': [row]}), patch.object(
                workspace.practice_view, 'snapshot', return_value={'runs': [review, dict(review, run_id='other', model='wrong')]}), patch.object(
                workspace.arena_view, 'snapshot', return_value={'summary': {'state': 'idle', 'schedule_retired': True}, 'checked': 1, 'available': True}), patch.object(
                workspace, 'active_proposal', return_value={'phase': 'idle', 'has_proposal': False}):
            result = workspace.snapshot(app, lambda _: {'activity': {'title': 'Active', 'model': 'next',
                                                                     'current': {'answer': 'secret'}}})
        self.assertTrue(result['assistantReady'])
        self.assertEqual(result['assistant'], 'assistant')
        self.assertEqual(result['runs'][0]['model'], 'next')
        self.assertIn('2 passed', result['runs'][1]['score'])
        self.assertEqual(result['arena']['summary']['state'], 'idle')
        self.assertFalse(result['activeExperiment']['has_proposal'])
        self.assertNotIn('wrong', str(result))
        self.assertNotIn('secret', str(result))

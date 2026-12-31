import json
import re
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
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
                for path in ['/home', '/home.js', '/arena', '/arena.js', '/atlas', '/atlas.js', '/atlas.css', '/workspace.js', '/workspace.css', '/api/activity', '/api/arena']:
                    for allowed in (False, True):
                        conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                        conn.request('GET', path, headers={'X-Argos-Token': app.token} if allowed else {})
                        response = conn.getresponse()
                        raw = response.read()
                        conn.close()
                        self.assertEqual(response.status, 200 if allowed else 403, path)
                        if allowed and path in ('/home', '/arena', '/atlas'):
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
                with patch('argoslive.web.atlas.inventory', return_value={'mounted': False}) as load:
                    conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                    conn.request('GET', '/api/atlas')
                    response = conn.getresponse()
                    response.read()
                    conn.close()
                    self.assertEqual(response.status, 403)
                    load.assert_not_called()
                    conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                    conn.request('GET', '/api/atlas', headers={'X-Argos-Token': app.token})
                    response = conn.getresponse()
                    raw = response.read()
                    conn.close()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.loads(raw), {'mounted': False})
                    load.assert_called_once_with(app.archive.root)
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
                    # Library goes on to Argos Library, or to the archive page without it.
                    self.assertEqual(status, 302 if page == '/library' else 200, page)
                    self.assertNotIn(b'__SESSION_TOKEN__', raw)
                    # Each page's own scripts and styles must be served too.
                    pages |= set(re.findall(r'(?:src|href)="(/[\w./-]+\.(?:js|css))', raw.decode()))
                for asset in sorted(pages - links):
                    self.assertEqual(get(asset, {'X-Argos-Token': app.token})[0], 200, asset)
            finally:
                app.shutdown()
                thread.join()

    def test_every_phone_menu_link_opens(self):
        """Every phone menu link and its scripts/styles open under phone_workspace and require Tailscale login."""
        from argoslive.web import phone_workspace, remote_monitor
        script = (server.ASSETS / 'workspace.js').read_text(encoding='utf-8')
        links = set(re.findall(r"phone: '([^'#]+)", script))
        self.assertTrue({'/', '/play', '/models', '/watch', '/arena', '/evolution', '/tests', '/atlas', '/practice', '/controls'} <= links)
        # Argos Library and Model Arena answer under their own Tailscale Serve mounts, not this server.
        links.discard('/library/')
        links.discard('/model-arena/')
        store = SimpleNamespace(list=lambda: {'runs': []})
        monitor = remote_monitor.RemoteMonitorServer(
            proctor_campaign=None, store=store, port=0, allowed_login='owner@example.test')
        phone_workspace.install(monitor)
        thread = threading.Thread(target=monitor.serve_forever, daemon=True)
        thread.start()
        try:
            headers = {'Tailscale-User-Login': 'owner@example.test', 'X-Forwarded-Proto': 'https'}
            missing_login = {'X-Forwarded-Proto': 'https'}

            def get(path, req_headers):
                conn = HTTPConnection('127.0.0.1', monitor.server_port, timeout=5)
                conn.request('GET', path, headers=req_headers)
                response = conn.getresponse()
                raw = response.read()
                conn.close()
                return response.status, raw

            pages = set(links)
            for page in sorted(links):
                self.assertEqual(get(page, {})[0], 403, page)
                self.assertEqual(get(page, missing_login)[0], 403, page)
                status, raw = get(page, headers)
                self.assertEqual(status, 200, page)
                self.assertIn(b'data-watch-only', raw, page)
                self.assertNotIn(b'__SESSION_TOKEN__', raw, page)
                # Each page's own scripts and styles must be served too.
                pages |= set(re.findall(r'(?:src|href)="(/[\w./-]+\.(?:js|css))', raw.decode()))
            assets = pages - links
            self.assertTrue({'/atlas.js', '/atlas.css', '/workspace.js', '/workspace.css',
                             '/practice.js', '/practice.css', '/evolution.js', '/evolution.css',
                             '/monitor.js', '/monitor.css', '/tests.js', '/tests.css',
                             '/controls.js', '/controls.css'} <= assets)
            for asset in sorted(assets):
                self.assertEqual(get(asset, missing_login)[0], 403, asset)
                self.assertEqual(get(asset, headers)[0], 200, asset)
            with patch('argoslive.web.atlas.inventory', return_value={'mounted': False}) as load:
                self.assertEqual(get('/api/atlas', missing_login)[0], 403)
                load.assert_not_called()
                status, raw = get('/api/atlas', headers)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw), {'mounted': False})
                load.assert_called_once_with()
        finally:
            monitor.shutdown()
            thread.join(timeout=3)
            monitor.server_close()

    def test_phone_menu_opens_the_library_and_model_arena_by_relative_paths(self):
        """The phone reaches Argos Library and Model Arena on the same address, so the links name no host."""
        script = (server.ASSETS / 'workspace.js').read_text(encoding='utf-8')
        books = re.search(r"books: \{ desktop: '([^']*)', phone: '([^']*)', label: '([^']*)'", script)
        self.assertIsNotNone(books)
        self.assertEqual(books.groups(), ('/library', '/library/', 'Library'))
        self.assertEqual(re.search(r'const tabs = \[([^\]]*)\]', script)[1], "'home', 'play', 'models', 'books'")
        model_arena = re.search(r"modelArena: \{ desktop: (\w+), phone: '([^']*)', label: '([^']*)'", script)
        self.assertIsNotNone(model_arena)
        self.assertEqual(model_arena.groups(), ('null', '/model-arena/', 'Model Arena'))
        # Models lists every advanced page, and leaves out ones without a route here.
        models = (server.ASSETS / 'models.js').read_text(encoding='utf-8')
        advanced = set(re.findall(r"^    \['(\w+)',", models, re.M))
        routes = set(re.findall(r'^    (\w+): \{ desktop:', script, re.M))
        self.assertEqual(routes - advanced, {'home', 'play', 'faceoff', 'tuneup', 'models', 'modelLab', 'books', 'settings', 'chat'})
        self.assertIn("argos.route('faceoff')", (server.ASSETS / 'play.js').read_text(encoding='utf-8'))
        self.assertIn("argos.route('tuneup')", models)
        self.assertIn('if (!route', models)
        # Only one menu entry is called Library.
        self.assertEqual(re.findall(r"label: 'Library'", script), ["label: 'Library'"])
        nav = (server.ASSETS / 'navigation.js').read_text(encoding='utf-8')
        phone_pages = re.search(r'const pages = watchOnly \? (\[.*?\]\]) :', nav)[1]
        self.assertIn("['Library', '/library/']", phone_pages)
        self.assertIn("['Model Arena', '/model-arena/']", phone_pages)
        desktop_pages = nav[nav.index(phone_pages) + len(phone_pages):nav.index('const url')]
        self.assertNotIn('/library/', desktop_pages)
        self.assertNotIn('/model-arena/', desktop_pages)
        for link in ('/library/', books[2], '/model-arena/', model_arena[2]):
            self.assertTrue(link.startswith('/') and not link.startswith('//'))
            self.assertNotIn(':', link)

    def test_activity_names_the_model_that_answers_chat(self):
        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / '.openclaw/openclaw.json'
            config.parent.mkdir()
            app = SimpleNamespace(owner_home=Path(home),
                                  startup=SimpleNamespace(snapshot=lambda: dict(model='test:1b', gateway_ready=True)))
            for roster, expected in (
                    ({'defaults': {'model': {'primary': 'ollama/test:1b'}},
                      'list': [{'id': 'main', 'model': 'ollama-archive/chat:30b'}]}, 'chat:30b'),
                    ({'defaults': {'model': {'primary': 'ollama/hf.co/a/b:q4'}}, 'entries': {'main': {}}}, 'hf.co/a/b:q4'),
                    ({'defaults': {}}, 'test:1b')):
                config.write_text(json.dumps({'agents': roster}), encoding='utf-8')
                result = workspace.snapshot(app, lambda _: {})
                self.assertEqual((result['assistant'], result['testModel']), (expected, 'test:1b'))
        # The phone view has no startup controller and must not guess.
        self.assertIsNone(workspace.snapshot(SimpleNamespace(), lambda _: {})['assistant'])

    def test_pages_using_the_test_lab_styles_opt_in_to_them(self):
        for page in sorted(server.ASSETS.glob('*.html')):
            text = page.read_text(encoding='utf-8')
            head = text.split('<body', 1)[0]
            if '/tests.css' in head:
                self.assertRegex(text, r'<body[^>]*class="[^"]*hp-tests-page', page.name)

    def test_a_running_campaign_reports_its_run_and_time_left_without_content(self):
        campaign = dict(active=True, measurement_suite='long-jobs', evaluation_limit=6, elapsed_seconds=6900, progress=dict(
            current={'question': 'secret'}, campaign_steps=[dict(tool='edit', step_status='changed')],
            evaluation_runs=[dict(round_number=3, completed=24, total=24), dict(round_number=4, completed=6, total=24, items=['secret'])]))
        now = workspace.campaign_now(campaign)
        # 3.25 of 6 runs took 6,900 s, so the other 2.75 should take about 5,838 s.
        self.assertEqual(now, dict(suite='long-jobs', run=4, runs=6, completed=6, total=24, changed=True, seconds_left=5838))
        self.assertIsNone(workspace.campaign_now(dict(campaign, active=False)))
        self.assertIsNone(workspace.campaign_now({}))
        # Too early for an honest estimate, and records that say nothing.
        early = dict(campaign, progress=dict(evaluation_runs=[dict(round_number=1, completed=2, total=24)]))
        self.assertIsNone(workspace.campaign_now(early)['seconds_left'])
        self.assertFalse(workspace.campaign_now(early)['changed'])
        for odd in (None, [], {'evaluation_runs': [None], 'campaign_steps': 'x'}, {'evaluation_runs': [dict(round_number=9, completed=1, total=24)]}):
            self.assertIsNone(workspace.campaign_now(dict(campaign, progress=odd))['seconds_left'])

    def test_a_campaign_testing_a_change_raises_no_false_alarm(self):
        quiet = dict(experiment_id='exp-now', title='Instruction change', state='stale', verdict=None, keep_check=None,
                     restore_verified=None, last_event_at=datetime.now(timezone.utc).isoformat())

        def evolution_snapshot(home, *, include_rehearsals, experimenting):
            return {'experiments': [quiet | {'state': 'running' if experimenting else 'stale'}], 'corrupt_lines': 0}

        def problems(active, step):
            campaign = dict(active=active, recovery_required=active, progress=dict(campaign_steps=[dict(tool='edit', step_status=step)]))
            app = SimpleNamespace(owner_home=Path('no-such-home'), startup=None,
                                  proctor_campaign=SimpleNamespace(snapshot=lambda: campaign))
            with patch.object(workspace.activity, 'snapshot', return_value={'runs': []}), patch.object(
                    workspace.evolution, 'snapshot', side_effect=evolution_snapshot):
                self.assertEqual(workspace.experimenting(app), active and step == 'changed')
                return workspace.snapshot(app, lambda _: {})['health']['count']
        self.assertEqual(problems(True, 'changed'), 0)
        # The campaign ended without a result, or never changed anything: the stopped experiment still shows.
        self.assertEqual(problems(False, 'changed'), 1)
        self.assertEqual(problems(True, 'rejected'), 1)

        def broken():
            raise OSError('unreadable')
        self.assertFalse(workspace.experimenting(SimpleNamespace(proctor_campaign=SimpleNamespace(snapshot=broken))))
        self.assertFalse(workspace.experimenting(SimpleNamespace(proctor_campaign=None)))

    def test_measured_tries_leave_out_rehearsals_and_skipped_proposals(self):
        def item(at, verdict='restored', check=True, **more):
            return dict(experiment_id=at, last_event_at=at, verdict=verdict, keep_check={'x': 1} if check else None, **more)
        items = [item('2026-12-30'), item('2026-12-28', 'kept'), item('2026-12-24', check=False),
                 item('2026-12-31', verdict=None), item('2026-12-20', synthetic_rehearsal=True)]
        app = SimpleNamespace(owner_home=Path('no-such-home'), startup=None, proctor_campaign=None)
        with patch.object(workspace.activity, 'snapshot', return_value={'runs': []}), patch.object(
                workspace.evolution, 'snapshot', return_value={'experiments': items}), patch.object(workspace.health, 'check', return_value={}):
            summary = workspace.snapshot(app, lambda _: {})['evolution']
        self.assertEqual((summary['measured'], summary['kept'], summary['since']), (2, 1, '2026-12-28'))

    def test_review_identity_and_separate_assistant(self):
        row = dict(id='x', model='test', status='complete', updated='2026-01-01')
        review = dict(run_id='x', model='test', review_kind='human', partial=0,
                      fail=0, critical_failures=0, **{'pass': 2})
        app = SimpleNamespace(owner_home=Path('no-such-home'),
                              startup=SimpleNamespace(snapshot=lambda: dict(model='assistant', gateway_ready=True)))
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

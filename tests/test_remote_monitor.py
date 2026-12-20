import json
import sys
import unittest
import threading
import tempfile
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.web.remote_monitor import (tailscale_login, RemoteMonitorServer, evaluation_settings,
                                          watch_payload, _activity_snapshot)
from argoslive.web.telemetry import _hwmon_temperatures


class TailscaleIdentityTests(unittest.TestCase):
    def test_uses_status_profile_when_available(self):
        status = {'BackendState': 'Running', 'Self': {'UserProfile': {'LoginName': 'owner@example.test'}}}
        with patch('argoslive.web.remote_monitor.shutil.which', return_value='/usr/bin/tailscale'), \
             patch('argoslive.web.remote_monitor.subprocess.run', return_value=type('Result', (), {
                 'stdout': json.dumps(status), 'stderr': '', 'returncode': 0})()):
            self.assertEqual(tailscale_login(), 'owner@example.test')

    def test_resolves_missing_status_profile_with_whois(self):
        status = {'BackendState': 'Running', 'Self': {'TailscaleIPs': ['100.64.0.1']}}
        whois = {'UserProfile': {'LoginName': 'owner@example.test'}}
        results = [
            type('Result', (), {'stdout': json.dumps(status), 'stderr': '', 'returncode': 0})(),
            type('Result', (), {'stdout': json.dumps(whois), 'stderr': '', 'returncode': 0})(),
        ]
        with patch('argoslive.web.remote_monitor.shutil.which', return_value='/usr/bin/tailscale'), \
             patch('argoslive.web.remote_monitor.subprocess.run', side_effect=results) as run:
            self.assertEqual(tailscale_login(), 'owner@example.test')
        self.assertEqual(run.call_args_list[1].args[0],
                         ['/usr/bin/tailscale', 'whois', '--json', '100.64.0.1'])

    def test_fails_closed_when_tailscale_is_not_running(self):
        status = {'BackendState': 'NeedsLogin', 'Self': {'TailscaleIPs': ['100.64.0.1']}}
        with patch('argoslive.web.remote_monitor.shutil.which', return_value='/usr/bin/tailscale'), \
             patch('argoslive.web.remote_monitor.subprocess.run', return_value=type('Result', (), {
                 'stdout': json.dumps(status), 'stderr': '', 'returncode': 0})()) as run:
            self.assertIsNone(tailscale_login())
        run.assert_called_once()


class MonitorProjectionTests(unittest.TestCase):
    @staticmethod
    def controller(snapshot):
        return type('Controller', (), {'snapshot': lambda self: snapshot})()

    def test_watch_payload_shows_running_score_results_and_scoped_bests_only(self):
        class Store:
            def load(self, run_id):
                return {'id': run_id, 'suite_version': 'ability/challenge/v1', 'slice_name': 'quick',
                        'summary': {'correct': 8, 'total': 10}, 'created': '2026-11-30T12:00:00Z',
                        'items': [{'question': 'private best prompt', 'output': 'private best answer'}],
                        'settings': {'apiKey': 'must stay private'}}

        campaign = {'active': True, 'phase': 'campaign', 'measurement_suite': 'challenge',
                    'model': 'fixture-model', 'elapsed_seconds': 73,
                    'progress': {'stage': 'evaluation-question', 'current': {
                        'run_id': 'a' * 32, 'item_id': 'challenge-04', 'category': 'numeric',
                        'state': 'thinking', 'question': 'private live question', 'answer': 'private answer'},
                        'evaluation_runs': [{'completed': 3, 'total': 5, 'correct': 2,
                            'scored_total': 3, 'pass_streak': 1, 'miss_streak': 0,
                            'items': [{'score': 1}, {'score': 0}, {'score': 1}]}]}}
        rounds = [{'run_id': 'b' * 32, 'suite_version': 'ability/challenge/v1',
                   'state': 'completed', 'complete': True, 'correct': 8, 'scored_total': 10,
                   'model': 'fixture-model', 'created': '2026-11-30T12:00:00Z'}]
        server = type('Server', (), {})()
        server.proctor_campaign = self.controller(campaign)
        server.auto_climb = None
        server.lap_controller = type('Lap', (), {'home': Path('fixture-home'),
            'snapshot': lambda self: {'state': 'idle'}})()
        server.queue_controller = self.controller({'state': 'idle'})
        server.store = Store()
        server.watch_cache_lock = threading.Lock()
        server.watch_cache = None
        with patch('argoslive.proctor_match.recent', return_value=rounds), \
             patch('argoslive.shakedown.personal_best.best_run_ids', return_value={'b' * 32}):
            payload = watch_payload(server)
        self.assertFalse(payload['recovery_required'])
        server.proctor_campaign = None
        server.lap_controller = self.controller({'state': 'failed', 'recovery_required': True})
        recovered = watch_payload(server)
        self.assertTrue(recovered['recovery_required'])
        self.assertIsNone(recovered['activity'])
        self.assertEqual(payload['activity']['kind'], 'campaign')
        self.assertEqual(payload['activity']['model'], 'fixture-model')
        self.assertEqual(payload['activity']['current'], {
            'item_id': 'challenge-04', 'category': 'numeric', 'state': 'thinking'})
        self.assertEqual((payload['activity']['correct'], payload['activity']['scored_total']), (2, 3))
        self.assertEqual(payload['activity']['pass_streak'], 1)
        self.assertTrue(payload['recent_results'][0]['personal_best'])
        self.assertEqual(payload['personal_bests'][0]['slice_name'], 'quick')
        serialized = json.dumps(payload)
        for private in ('private live question', 'private answer', 'private best prompt',
                        'private best answer', 'must stay private'):
            self.assertNotIn(private, serialized)

    def test_history_filters_build_order_and_partial_runs_in_one_listing(self):
        from argoslive.web.remote_monitor import _history, _prior_scores
        def run(n):
            return dict(id=str(n), model='model', created=f'{n:02}', manifest_digest='private',
                        suite_version='v1', coverage=dict(complete=True, completed=2, total=2),
                        items=[dict(item_id='a', score=1), dict(item_id='b', score=n % 2)])
        records = [run(n) for n in range(19)]
        records[12]['manifest_digest'] = 'different'
        records[13]['items'].reverse()
        records[14]['coverage']['complete'] = False
        records[15]['model'] = 'other'
        records[16]['items'][0]['score'] = None
        last = records[17]
        last['items'].pop()
        last['coverage'].update(complete=False, completed=1)

        class Store:
            calls = 0

            def list(self):
                self.calls += 1
                return {'runs': [dict(id=r['id'], kind='ability', state='completed', suite_version='v1')
                                 for r in reversed(records)]}

            def load(self, ident):
                return records[int(ident)]

        store = Store()
        history = _history(store, {'v1', 'v2'})
        self.assertEqual(store.calls, 1)
        self.assertEqual(history['v2'], [])
        self.assertEqual(_prior_scores(last, history['v1']), [1, 2] * 5)
        self.assertEqual(_prior_scores(dict(last, manifest_digest=None), history['v1']), [])

    def test_skill_examples_keep_partial_coverage_and_exclude_other_laps(self):
        from argoslive.web.remote_monitor import skill_profile, exam_summary
        runs = {'a': dict(id='a', model='local', lap_id='lap', coverage=dict(completed=1,total=40),
                          suite_version='argos-openclaw-ability/challenge/1.3.1',
                          items=[dict(item_id='calc-01',score=1,output='private')]),
                'b': dict(id='b', model='local', lap_id='other',
                          suite_version='argos-openclaw-ability/standard/1.0.0',
                          items=[dict(item_id='math-01',score=1)])}
        store = type('Store', (), {'load': staticmethod(runs.get)})()
        profile = skill_profile(store, [dict(run_id='a',complete=False), dict(run_id='b',complete=True)])
        self.assertEqual(len(profile['skills']), 1)
        skill = profile['skills'][0]
        self.assertEqual((skill['correct'],skill['answered'],skill['total'],skill['partial']), (1,1,5,True))
        self.assertNotIn('private', json.dumps(profile))
        server = type('Server', (), {})()
        server.exam_room = self.controller({'practice': [], 'sealed': [
            dict(state='COMPLETED',form='Reasoning',disclaimer='Raw only',answer='private',
                 sections=[dict(name='Patterns',correct=4,total=7,question='private')])]})
        result = exam_summary(server)
        self.assertEqual(result[0]['sections'][0]['correct'], 4)
        self.assertNotIn('private', json.dumps(result))

    def test_best_completed_round_uses_matching_prefix_and_excludes_current(self):
        from argoslive.web.remote_monitor import _benchmark
        history = [('old','01','first',['a','b','c'],[1,0,0],None),
                   ('winner','02','best',['a','b','c'],[0,1,1],None),
                   ('different','03','other',['b','a','c'],[1,1,1],None),
                   ('current','04','live',['a','b','c'],[1,1,1],None)]
        self.assertEqual(_benchmark(history, 'current', ['a'], 3),
                         dict(model='best', correct=2, total=3, matched=0, count=1, runs=2))
        self.assertEqual(_benchmark(history, 'current', ['a'], 3, model='best')['other']['model'], 'first')
        self.assertIsNone(_benchmark(history, 'current', ['a'], 2))
        self.assertIsNone(_benchmark(history, 'current', ['a','c'], 3))

    def test_watch_projection_supports_auto_climb_lap_and_queue(self):
        idle = {'state': 'idle'}
        auto = {'active': True, 'phase': 'evaluation', 'session_started_at': '2026-11-30T11:59:00Z',
                'active_model': {'model': 'fixture-model'}, 'receipts': [
                    {'passed': True, 'reply': {'text': 'private reply'}}, {'passed': False}],
                'progress': {'label': 'practice baseline', 'done': 2, 'total': 5,
                             'current': {'id': 'task-03', 'kind': 'format', 'question': 'private question'}}}
        server = type('Server', (), {})()
        server.proctor_campaign = self.controller({'active': False})
        server.auto_climb = self.controller(auto)
        server.lap_controller = self.controller(idle)
        server.queue_controller = self.controller(idle)
        activity, conflicts = _activity_snapshot(server)
        self.assertEqual(conflicts, [])
        self.assertEqual(activity['kind'], 'auto-climb')
        self.assertEqual((activity['correct'], activity['scored_total']), (1, 2))
        self.assertEqual(activity['miss_streak'], 1)
        self.assertEqual(activity['current']['state'], 'thinking')
        self.assertNotIn('private', json.dumps(activity))

        server.auto_climb = None
        server.lap_controller = self.controller({'state': 'running', 'stage': 'ability:quick',
            'started_at': '2026-11-30T11:59:00Z', 'progress': {'completed': 4, 'total': 10,
                'correct': 3, 'scored_total': 4, 'pass_streak': 2, 'miss_streak': 0,
                'current_item_id': 'quick-05', 'current_category': 'numeric', 'current_state': 'asking'}})
        activity, conflicts = _activity_snapshot(server)
        self.assertEqual(conflicts, [])
        self.assertEqual(activity['kind'], 'lap')
        self.assertEqual(activity['current']['state'], 'asking')
        self.assertEqual(activity['pass_streak'], 2)

        server.lap_controller = self.controller(idle)
        server.queue_controller = self.controller({'state': 'running', 'position': 1,
            'entries': [{'state': 'running'}], 'active_entry': 0,
            'started_at': '2026-11-30T11:59:00Z', 'active_progress': {'stage': 'speed',
                'completed': 3, 'total': 12, 'correct': 2, 'scored_total': 2,
                'pass_streak': 2, 'miss_streak': 0}})
        activity, conflicts = _activity_snapshot(server)
        self.assertEqual(conflicts, [])
        self.assertEqual(activity['kind'], 'queue')
        self.assertIsNone(activity['correct'])
        self.assertIsNone(activity['pass_streak'])

    def test_watch_projection_withholds_metrics_when_workload_sources_conflict(self):
        server = type('Server', (), {})()
        server.proctor_campaign = self.controller({'active': True, 'phase': 'campaign'})
        server.auto_climb = self.controller({'active': True, 'phase': 'evaluation'})
        server.lap_controller = self.controller({'state': 'idle'})
        server.queue_controller = self.controller({'state': 'idle'})
        activity, conflicts = _activity_snapshot(server)
        self.assertIsNone(activity)
        self.assertEqual([row['label'] for row in conflicts], ['Campaign', 'Auto Climb'])

    def test_evaluation_settings_only_returns_recorded_nonsecret_controls(self):
        class Store:
            def load(self, identifier):
                return {'id': identifier, 'suite_version': 'suite/1', 'model': 'model',
                        'settings': {'execution_path': 'openclaw embedded; ephemeral state; tools denied; v2',
                                     'model': {'metadata': {'contextWindow': 32768, 'maxTokens': 4096}},
                                     'configured_generation': {'model_params': {'temperature': 0, 'think': True,
                                         'stop': ['secret'], 'apiKey': 'secret'},
                                         'defaults': {'thinkingDefault': 'off'}}},
                        'prompt_fingerprint': {'secret': 'never expose'}}
        result = evaluation_settings(Store(), 'run')
        self.assertEqual(result['context_window'], 32768)
        self.assertEqual(result['configured_generation']['model_params'], {'temperature': 0, 'think': True})
        self.assertEqual(result['configured_generation']['defaults']['thinkingDefault'], 'off')
        self.assertNotIn('secret', json.dumps(result))
        self.assertIsNone(evaluation_settings(None, 'run'))

    def test_hwmon_reports_labelled_cpu_and_nvme_sensors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for number, name, label, value in ((0, 'k10temp', 'Tctl', '69625'),
                                                (1, 'nvme', 'Composite', '54850'),
                                                (2, 'iwlwifi', 'Tctl', '47000')):
                device = root / f'hwmon{number}'
                device.mkdir()
                (device / 'name').write_text(name)
                (device / 'temp1_label').write_text(label)
                (device / 'temp1_input').write_text(value)
            cpu, nvme = _hwmon_temperatures(root)
            self.assertEqual(cpu, [{'sensor': 'k10temp Tctl', 'temperature_c': 69.6}])
            self.assertEqual(nvme, [{'sensor': 'nvme Composite', 'temperature_c': 54.9}])

    def test_private_monitor_exposes_only_selected_activity_and_speed_fields(self):
        class Campaign:
            def snapshot(self):
                return {'active': True, 'progress': {'campaign_steps': [
                    {'tool': 'edit', 'step_status': 'rejected', 'secret': 'never expose'}],
                    'current': {}, 'evaluation_runs': []}}
        class Startup:
            def snapshot(self):
                return {'phase': 'ready', 'model': 'local', 'metrics': {
                    'generation_tokens_per_second': 12.5, 'time_to_first_token_seconds': 2.0,
                    'secret': 'never expose'}}
        class Store:
            def list(self):
                return {'runs': []}
        server = RemoteMonitorServer(proctor_campaign=Campaign(), startup=Startup(), store=Store(),
                                     port=0, allowed_login='owner@example.test')
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        with self.assertRaises(HTTPError) as denied:
            urlopen(base + '/api/telemetry', timeout=3)
        self.assertEqual(denied.exception.code, 403)
        denied.exception.close()
        headers = {'Tailscale-User-Login': 'owner@example.test', 'X-Forwarded-Proto': 'https'}
        for path in ('/', '/atlas', '/atlas.js', '/atlas.css', '/tests', '/tests.js', '/tests.css', '/navigation.css', '/navigation.js', '/api/tests'):
            with self.assertRaises(HTTPError) as rejected:
                urlopen(base + path, timeout=3)
            self.assertEqual(rejected.exception.code, 403)
            rejected.exception.close()
            with urlopen(Request(base + path, headers=headers), timeout=3) as response:
                body = response.read()
                if path in ('/', '/tests', '/atlas'):
                    self.assertIn(b'data-watch-only', body)
                    self.assertNotIn(b'__SESSION_TOKEN__', body)
        with patch('argoslive.web.atlas.inventory', return_value={'mounted': False}) as load:
            with self.assertRaises(HTTPError) as denied:
                urlopen(base + '/api/atlas', timeout=3)
            self.assertEqual(denied.exception.code, 403)
            denied.exception.close()
            load.assert_not_called()
            with urlopen(Request(base + '/api/atlas', headers=headers), timeout=3) as response:
                self.assertEqual(json.load(response), {'mounted': False})
        for path in ('/api/assistant/chat','/api/shakedown/lap/start','/archive'):
            with self.assertRaises(HTTPError) as rejected:
                urlopen(Request(base + path, headers=headers), timeout=3)
            self.assertEqual(rejected.exception.code, 404)
            rejected.exception.close()
        with self.assertRaises(HTTPError) as rejected:
            urlopen(Request(base + '/api/shakedown/lap/start', data=b'', headers=headers), timeout=3)
        self.assertEqual(rejected.exception.code, 405)
        rejected.exception.close()
        with patch('argoslive.web.remote_monitor.telemetry.snapshot', return_value={'schema': 'sample'}):
            with urlopen(Request(base + '/api/telemetry', headers=headers), timeout=3) as response:
                data = json.load(response)
        self.assertEqual(data['assistant']['generation_tokens_per_second'], 12.5)
        self.assertNotIn('secret', data['assistant'])
        with urlopen(Request(base + '/api/monitor/campaign', headers=headers), timeout=3) as response:
            data = json.load(response)
        self.assertEqual(data['steps'][0]['step_status'], 'rejected')
        self.assertNotIn('secret', data['steps'][0])
        with patch('argoslive.shakedown.personal_best.best_run_ids', return_value=set()):
            with urlopen(Request(base + '/api/monitor/watch', headers=headers), timeout=3) as response:
                data = json.load(response)
        self.assertEqual(data['schema'], 'argos-monitor-watch/1')
        self.assertEqual(data['activity']['kind'], 'campaign')
        self.assertNotIn('secret', json.dumps(data))


if __name__ == '__main__':
    unittest.main()

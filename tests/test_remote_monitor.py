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
        for path in ('/', '/atlas', '/atlas.js', '/atlas.css', '/tests', '/tests.js', '/tests.css', '/navigation.css', '/navigation.js', '/api/tests', '/api/score-history'):
            with self.assertRaises(HTTPError) as rejected:
                urlopen(base + path, timeout=3)
            self.assertEqual(rejected.exception.code, 403)
            rejected.exception.close()
            with urlopen(Request(base + path, headers=headers), timeout=3) as response:
                body = response.read()
                if path in ('/', '/tests', '/atlas'):
                    self.assertIn(b'data-watch-only', body)
                    self.assertNotIn(b'__SESSION_TOKEN__', body)
                if path == '/api/score-history':
                    payload = json.loads(body)
                    self.assertEqual(payload['schema'], 'argos-score-history/1')
                    self.assertEqual(payload['lines'], [])
        with self.assertRaises(HTTPError) as rejected:
            urlopen(Request(base + '/api/score-history?model=x', headers=headers), timeout=3)
        self.assertEqual(rejected.exception.code, 400)
        rejected.exception.close()
        with self.assertRaises(HTTPError) as rejected:
            urlopen(Request(base + '/api/score-history', data=b'', headers=headers), timeout=3)
        self.assertEqual(rejected.exception.code, 405)
        rejected.exception.close()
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

    def test_pass7_missed_items_heldout_redaction_run_detail_and_comparison(self):
        from argoslive.web.remote_monitor import run_detail_payload, _history_and_comparison
        from argoslive import bench_openclaw
        _, mb_items, *_ = bench_openclaw.suite_content('mission-budget')
        practice_item = next(i for i in mb_items if i.get('scorer', {}).get('partition') == 'practice')
        heldout_item = next(i for i in mb_items if i.get('scorer', {}).get('partition') == 'heldout')

        # 1. Live campaign missed_items redacts heldout IDs (even via manifest) and strips prompts/answers.
        campaign = {'active': True, 'phase': 'campaign', 'measurement_suite': 'mission-budget',
                    'model': 'qwen3.8:27b', 'elapsed_seconds': 50,
                    'progress': {'stage': 'evaluation-question',
                                 'current': {'item_id': heldout_item['id'], 'category': 'json', 'state': 'thinking'},
                                 'evaluation_runs': [{
                                     'suite_version': 'argos-openclaw-ability/mission-budget/1.0.1',
                                     'completed': 4, 'total': 30, 'correct': 1, 'scored_total': 4,
                                     'items': [
                                         {'item_id': practice_item['id'], 'category': 'json', 'partition': 'practice',
                                          'score': 0, 'outcome': 'wrong_answer', 'question': 'SECRET_Q', 'answer': 'SECRET_A'},
                                         {'item_id': heldout_item['id'], 'category': 'json',
                                          'score': 0, 'outcome': 'format_error', 'question': 'HELDOUT_SECRET'},
                                         {'item_id': 'raw sentence with spaces', 'category': 'json', 'score': 0},
                                         {'item_id': 'bad-bool', 'category': 'json', 'score': False},
                                     ]}]}}
        server = type('Server', (), {})()
        server.proctor_campaign = self.controller(campaign)
        server.auto_climb = None
        server.lap_controller = self.controller({'state': 'idle'})
        server.queue_controller = self.controller({'state': 'idle'})
        activity, _ = _activity_snapshot(server)
        self.assertTrue(activity['missed_items_evidenced'])
        self.assertEqual(activity['missed_items'], [{'item_id': practice_item['id'], 'category': 'json', 'outcome': 'wrong_answer'}])
        self.assertEqual(activity['heldout_missed_count'], 1)
        self.assertEqual(activity['missed_items_omitted'], 1)
        self.assertNotIn('item_id', activity['current'])
        self.assertEqual(activity['current']['partition'], 'heldout')
        serialized = json.dumps(activity)
        for hidden in ('SECRET_Q', 'SECRET_A', 'HELDOUT_SECRET', heldout_item['id'], 'raw sentence'):
            self.assertNotIn(hidden, serialized)

        # 2. Live auto-climb projects missed receipts without reply/question/checks.
        server.proctor_campaign = None
        server.auto_climb = self.controller({
            'active': True, 'phase': 'evaluation', 'session_started_at': '2026-11-30T11:59:00Z',
            'active_model': {'model': 'qwen4:35b'},
            'receipts': [{'id': 'task-01', 'kind': 'format', 'passed': False,
                          'question': 'SECRET_TASK', 'checks': {'secret_check': False},
                          'reply': {'text': 'SECRET_REPLY', 'session_id': 'priv-sess'}},
                         {'id': 'task-02', 'kind': 'format', 'passed': True}],
            'progress': {'label': 'baseline', 'done': 2, 'total': 4},
        })
        ac, _ = _activity_snapshot(server)
        self.assertEqual(ac['missed_items'], [{'item_id': 'task-01', 'category': 'format'}])
        self.assertNotIn('SECRET', json.dumps(ac))
        self.assertNotIn('priv-sess', json.dumps(ac))

        # 3. Lap/queue omit missed_items (never invent per-question misses).
        server.auto_climb = None
        server.lap_controller = self.controller({'state': 'running', 'stage': 'ability:quick',
            'progress': {'completed': 3, 'total': 10, 'correct': 1, 'scored_total': 3}})
        lap_act, _ = _activity_snapshot(server)
        self.assertNotIn('missed_items', lap_act)

        # 4. Comparison + run_detail_payload validate matching complete sets, redact heldout IDs,
        # reject non-ability runs and bad IDs, and flag settings/instructions safely.
        def mk_run(rid, model, created, items, *, complete=True, digest='sha256:model-a', suite_sha='s1', temp=0, inst='a' * 64, kind='ability'):
            return {
                'id': rid, 'kind': kind, 'state': 'completed' if complete else 'cancelled',
                'suite': 'openclaw-mission-budget',
                'suite_version': 'argos-openclaw-ability/mission-budget/1.0.1',
                'model': model, 'created': created, 'manifest_digest': digest,
                'coverage': {'complete': complete, 'completed': len(items), 'total': len(items)},
                'settings': {'suite_sha256': suite_sha,
                             'configured_generation': {'model_params': {'temperature': temp, 'apiKey': 'SECRET_KEY'}}},
                'prompt_fingerprint': {'workspace_agents_sha256': inst},
                'items': items,
            }

        items_a = [
            {'item_id': practice_item['id'], 'category': 'json', 'partition': 'practice',
             'score': 0, 'outcome': 'wrong_answer', 'question': 'PRIV_Q', 'output': 'PRIV_A'},
            {'item_id': heldout_item['id'], 'category': 'json', 'partition': 'heldout',
             'score': 0, 'outcome': 'format_error', 'question': 'PRIV_HO'},
        ]
        items_b = [
            {'item_id': practice_item['id'], 'category': 'json', 'partition': 'practice',
             'score': 0, 'outcome': 'format_error'},
            {'item_id': heldout_item['id'], 'category': 'json', 'partition': 'heldout',
             'score': 0, 'outcome': 'wrong_answer'},
        ]
        items_diff_cat = [
            {'item_id': practice_item['id'], 'category': 'numeric', 'partition': 'practice', 'score': 1},
            {'item_id': heldout_item['id'], 'category': 'json', 'partition': 'heldout', 'score': 1},
        ]
        items_diff_part = [
            {'item_id': practice_item['id'], 'category': 'json', 'partition': 'heldout', 'score': 1},
            {'item_id': heldout_item['id'], 'category': 'json', 'partition': 'heldout', 'score': 1},
        ]
        runs = {
            # Distinct model manifest_digest values MUST still compare when suite_sha256/items/partitions/categories match.
            '1' * 32: mk_run('1' * 32, 'qwen3.8:27b', '2026-12-23T10:00:00Z', items_a, digest='sha256:qwen38', suite_sha='suite-101', temp=0, inst='a' * 64),
            '2' * 32: mk_run('2' * 32, 'qwen4:35b', '2026-12-23T11:00:00Z', items_b, digest='sha256:qwen4', suite_sha='suite-101', temp=0.6, inst='b' * 64),
            '3' * 32: mk_run('3' * 32, 'partial-model', '2026-12-23T12:00:00Z', items_a, complete=False, digest='sha256:p', suite_sha='suite-101'),
            '4' * 32: mk_run('4' * 32, 'diff-suite-sha', '2026-12-23T12:05:00Z', items_a, digest='sha256:d', suite_sha='suite-OTHER'),
            '5' * 32: mk_run('5' * 32, 'non-ability', '2026-12-23T12:10:00Z', items_a, kind='owner_recovery', suite_sha='suite-101'),
            '6' * 32: mk_run('6' * 32, 'diff-category', '2026-12-23T12:15:00Z', items_diff_cat, digest='sha256:c', suite_sha='suite-101'),
            '7' * 32: mk_run('7' * 32, 'diff-partition', '2026-12-23T12:20:00Z', items_diff_part, digest='sha256:pt', suite_sha='suite-101'),
        }

        class Store:
            def list(self):
                return {'runs': [{'id': k, 'kind': v['kind'], 'state': v['state'], 'suite_version': v['suite_version']}
                                 for k, v in runs.items()]}

            def load(self, rid):
                if rid not in runs:
                    raise ValueError('not found')
                return runs[rid]

        store = Store()
        detail = run_detail_payload(store, '1' * 32)
        self.assertEqual(detail['missed_count'], 2)
        self.assertEqual(detail['heldout_missed_count'], 1)
        self.assertEqual(detail['missed_items'], [{'item_id': practice_item['id'], 'category': 'json', 'outcome': 'wrong_answer'}])
        self.assertNotIn(heldout_item['id'], json.dumps(detail))
        self.assertNotIn('PRIV_', json.dumps(detail))
        self.assertNotIn('SECRET_KEY', json.dumps(detail))
        with self.assertRaises(ValueError):
            run_detail_payload(store, '5' * 32)
        with self.assertRaises(ValueError):
            run_detail_payload(store, '../escape')

        _rows, comparison = _history_and_comparison(store, set(), include_comparison=True)
        self.assertEqual(len(comparison['groups']), 1)
        group = comparison['groups'][0]
        self.assertEqual([r['model'] for r in group['runs']], ['qwen4:35b', 'qwen3.8:27b'])
        self.assertEqual(group['item_ids'], [practice_item['id'], ''])
        self.assertEqual(group['item_partitions'], ['practice', 'heldout'])
        self.assertEqual(group['runs'][0]['outcomes'], 'fw')
        self.assertEqual(group['runs'][1]['outcomes'], 'wf')
        self.assertNotEqual(group['runs'][0]['settings_tag'], group['runs'][1]['settings_tag'])
        self.assertNotEqual(group['runs'][0]['instructions_tag'], group['runs'][1]['instructions_tag'])
        comp_json = json.dumps(comparison)
        for leak in (heldout_item['id'], 'PRIV_', 'SECRET_KEY', 'a' * 64, 'b' * 64):
            self.assertNotIn(leak, comp_json)

        # HTTP auth check on /api/monitor/run/<id> via RemoteMonitorServer.
        http_server = RemoteMonitorServer(proctor_campaign=None, store=store, port=0, allowed_login='owner@example.test')
        worker = threading.Thread(target=http_server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(http_server.shutdown)
        base = f'http://127.0.0.1:{http_server.server_port}'
        headers = {'Tailscale-User-Login': 'owner@example.test', 'X-Forwarded-Proto': 'https'}
        with self.assertRaises(HTTPError) as denied:
            urlopen(base + '/api/monitor/run/' + '1' * 32, timeout=3)
        self.assertEqual(denied.exception.code, 403)
        denied.exception.close()
        with urlopen(Request(base + '/api/monitor/run/' + '1' * 32, headers=headers), timeout=3) as resp:
            body = json.load(resp)
        self.assertEqual(body['schema'], 'argos-monitor-run/1')
        self.assertNotIn(heldout_item['id'], json.dumps(body))
        with self.assertRaises(HTTPError) as rejected:
            urlopen(Request(base + '/api/monitor/run/' + '5' * 32, headers=headers), timeout=3)
        self.assertEqual(rejected.exception.code, 404)
        rejected.exception.close()

    def test_comparison_keeps_up_to_12_recent_distinct_model_suites_by_newest_timestamp(self):
        from argoslive.web.remote_monitor import _history_and_comparison, MAX_COMPARE_SUITES
        self.assertEqual(MAX_COMPARE_SUITES, 12)
        suite_specs = [
            ('quick', '2026-12-23T12:00:00Z'),
            ('standard', '2026-12-23T11:00:00Z'),
            ('challenge', '2026-12-23T10:00:00Z'),
            ('mission-ops', '2026-12-23T09:00:00Z'),
            ('mission-budget', '2026-12-23T08:00:00Z'),
            ('documents-long', '2026-12-23T07:00:00Z'),
            ('coding', '2026-12-23T06:00:00Z'),
            ('tool-schema', '2026-12-22T12:00:00Z'),
            ('tool-plan', '2026-12-22T11:00:00Z'),
            ('tool-sequence', '2026-12-22T10:00:00Z'),
            ('documents-short', '2026-12-22T09:00:00Z'),
            ('older-3model', '2026-12-21T08:00:00Z'),
            ('cutoff-13th', '2026-12-20T08:00:00Z'),
        ]
        runs = {}
        idx = 0
        for name, stamp in suite_specs:
            models = ['m1', 'm2', 'm3'] if name == 'older-3model' else ['qwen3.8:27b', 'qwen4:35b']
            for offset, model in enumerate(models):
                idx += 1
                rid = f'{idx:032x}'
                created = stamp if offset == 0 else stamp[:-1] + '.5Z'
                runs[rid] = {
                    'id': rid, 'kind': 'ability', 'state': 'completed',
                    'suite': f'openclaw-{name}',
                    'suite_version': f'argos-openclaw-ability/{name}/1.0.0',
                    'model': model, 'created': created,
                    'manifest_digest': f'sha256:{model}',
                    'coverage': {'complete': True, 'completed': 2, 'total': 2},
                    'settings': {'suite_sha256': f'sha-{name}'},
                    'items': [
                        {'item_id': f'{name}-01', 'category': 'json', 'score': 1},
                        {'item_id': f'{name}-02', 'category': 'json', 'score': offset % 2},
                    ],
                }
        # Add one recent same-model-only suite: must rank AFTER all distinct-model suites.
        for offset in (0, 1):
            idx += 1
            rid = f'{idx:032x}'
            runs[rid] = {
                'id': rid, 'kind': 'ability', 'state': 'completed',
                'suite': 'openclaw-same-model-only',
                'suite_version': 'argos-openclaw-ability/same-model-only/1.0.0',
                'model': 'qwen4:35b', 'created': f'2026-12-23T13:0{offset}:00Z',
                'manifest_digest': 'sha256:qwen4',
                'coverage': {'complete': True, 'completed': 2, 'total': 2},
                'settings': {'suite_sha256': 'sha-same'},
                'items': [
                    {'item_id': 'same-01', 'category': 'json', 'score': 1},
                    {'item_id': 'same-02', 'category': 'json', 'score': offset},
                ],
            }

        class Store:
            def list(self):
                return {'runs': [{'id': k, 'kind': v['kind'], 'state': v['state'], 'suite_version': v['suite_version']}
                                 for k, v in runs.items()]}

            def load(self, rid):
                return runs[rid]

        _rows, comparison = _history_and_comparison(Store(), set(), include_comparison=True)
        got = [g['suite'].removeprefix('openclaw-') for g in comparison['groups']]
        self.assertEqual(len(got), 12)
        self.assertEqual(got[:7], ['quick', 'standard', 'challenge', 'mission-ops', 'mission-budget', 'documents-long', 'coding'])
        self.assertEqual(got[-1], 'older-3model')
        self.assertNotIn('cutoff-13th', got)
        self.assertNotIn('same-model-only', got)


if __name__ == '__main__':
    unittest.main()

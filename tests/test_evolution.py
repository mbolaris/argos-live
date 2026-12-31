from datetime import datetime, timezone
import json
from http.client import HTTPConnection
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import evolution, evolution_rehearsals
from argoslive.web import phone_workspace, server


class EvolutionEngineTests(unittest.TestCase):
    def test_rehearsal_gain_waits_for_matched_evidence_then_awaits_owner(self):
        evs = evolution_rehearsals.rehearsal_gain()
        mid = evolution.project(evs, at_seq=12)
        self.assertTrue(mid['meta']['synthetic_rehearsal'])
        self.assertTrue(mid['is_replay'])
        self.assertEqual(mid['arms']['challenger']['attempts'], 6)
        self.assertTrue(mid['arms']['challenger']['complete'])
        self.assertEqual(mid['arms']['baseline']['attempts'], 4)
        self.assertFalse(mid['arms']['baseline']['complete'])
        # Speed delta visible immediately while winner waits for 2 pending baseline cases.
        self.assertLess(mid['comparison']['speed_delta_s'], 0)
        self.assertEqual(mid['comparison']['pending_pairs'], 2)
        self.assertFalse(mid['comparison']['winner_ready'])
        self.assertIsNone(mid['comparison']['practice_pass_delta'])
        self.assertIsNone(mid['decision']['verdict'])

        final = evolution.project(evs)
        self.assertFalse(final['is_replay'])
        self.assertEqual(final['comparison']['practice_pass_delta'], 2)
        self.assertEqual(final['comparison']['validation_pass_delta'], 1)
        self.assertTrue(final['comparison']['winner_ready'])
        self.assertEqual(final['decision']['verdict'], 'awaiting_owner')
        self.assertTrue(final['decision']['promotion_requires_owner'])

    def test_keep_check_shows_each_run_beside_the_bar_it_had_to_clear(self):
        suite = 'argos-openclaw-ability/long-jobs/1.1.0'
        rule = 'Host keep policy argos-practice-keep/7'

        def cases(before, after, total=12):
            return [{'arm': arm, 'case_id': f'r{n}:{part}:q-{i:02d}', 'outcome': 'pass' if i < right else 'fail', 'superseded': False}
                    for arm, runs in (('baseline', before), ('challenger', after)) for n, parts in enumerate(runs, 1)
                    for part, right in zip(('practice', 'heldout'), parts) for i in range(total)]

        def check(before, after, *, verdict='restored', rule=rule, suite=suite, extra=(), total=12):
            return evolution._keep_check({'rule': rule, 'verdict': verdict}, [*cases(before, after, total), *extra], suite)

        # More right in total, and still short: the worse of the two runs decides.
        short = check([(8, 5), (7, 6)], [(10, 7), (8, 8)])
        self.assertEqual((short['practice_needed'], short['practice_met'], short['heldout_needed'], short['heldout_met']),
                         (10, False, 6, True))
        self.assertEqual([run['practice'] for run in short['before'] + short['after']], [8, 7, 10, 8])
        self.assertTrue(check([(8, 5), (7, 6)], [(10, 6), (11, 6)])['practice_met'])
        self.assertFalse(check([(8, 5), (7, 6)], [(10, 5), (11, 6)])['heldout_met'])
        # A superseded answer does not count, and a record that cannot say says nothing.
        ghost = {'arm': 'challenger', 'case_id': 'r3:practice:q-00', 'outcome': 'pass', 'superseded': True}
        self.assertEqual(check([(8, 5), (7, 6)], [(10, 7), (8, 8)], extra=[ghost]), short)
        for unknown in (check([(8, 5)], [(10, 7), (8, 8)]), check([(8, 5), (7, 6)], [(10, 7), (8, 8)], verdict=None),
                        check([(8, 5), (7, 6)], [(10, 7), (8, 8)], rule='Host keep policy argos-practice-keep/99'),
                        check([(8, 5), (7, 6)], [(10, 7), (8, 8)], suite='argos-openclaw-ability/quick/1.0.0'),
                        check([(8, 5), (7, 6)], [(10, 7), (8, 8)], extra=[{**ghost, 'superseded': False}])):
            self.assertIsNone(unknown)
        self.assertIsNone(evolution.project(evolution_rehearsals.rehearsal_gain())['keep_check'])

        # From policy 9 long-jobs adds up three runs on each side.
        added = dict(rule='Host keep policy argos-practice-keep/9', suite='argos-openclaw-ability/long-jobs/1.2.0')
        before = [(8, 5), (7, 6), (9, 4)]
        met = check(before, [(10, 5), (8, 4), (13, 5)], **added, total=16)
        self.assertEqual((met['compare'], met['practice_needed'], met['practice_met'], met['heldout_needed'], met['heldout_met']),
                         ('totals', 31, True, 14, True))
        self.assertFalse(check(before, [(10, 5), (8, 4), (12, 5)], **added, total=16)['practice_met'])
        self.assertFalse(check(before, [(10, 5), (8, 3), (13, 5)], **added, total=16)['heldout_met'])
        self.assertIsNone(check(before[:2], [(16, 9), (16, 9)], **added, total=16))

    def test_rehearsal_reject_restore_hides_future_facts_in_replay(self):
        evs = evolution_rehearsals.rehearsal_reject_restore()
        early = evolution.project(evs, at_seq=6)
        self.assertEqual(early['arms']['challenger']['critical_failures'], 0)
        self.assertIsNone(early['decision']['verdict'])
        self.assertFalse(early['recovery']['restore_verified'] is True)

        turn = evolution.project(evs, at_seq=7)
        self.assertEqual(turn['arms']['challenger']['critical_failures'], 1)
        self.assertTrue(any('syn-s3' in tp['label'] for tp in turn['turning_points']))

        final = evolution.project(evs)
        self.assertEqual(final['decision']['verdict'], 'rejected')
        self.assertTrue(final['recovery']['restore_verified'])
        self.assertEqual(final['recovery']['baseline_hash_expected'],
                         final['recovery']['baseline_hash_actual'])

    def test_rehearsal_inconclusive_interrupted_and_failed_restore(self):
        inc = evolution.project(evolution_rehearsals.rehearsal_inconclusive())
        self.assertEqual(inc['transfer']['status'], 'blocked')
        self.assertTrue(inc['transfer']['blocked_reason'])
        self.assertEqual(inc['decision']['verdict'], 'inconclusive')

        intr = evolution.project(evolution_rehearsals.rehearsal_interrupted())
        self.assertEqual(intr['state'], 'interrupted')
        self.assertEqual(intr['gaps'], [{'after_seq': 4, 'before_seq': 6, 'missing_count': 1}])
        self.assertEqual(intr['comparison']['pending_pairs'], 1)
        self.assertEqual(len(intr['controls']), 2)

        fail = evolution.project(evolution_rehearsals.rehearsal_failed_restore())
        self.assertFalse(fail['recovery']['restore_verified'])
        self.assertTrue(fail['recovery']['halted'])
        self.assertEqual(fail['state'], 'interrupted')

    def test_store_dedupe_same_event_id_revision_restart_stale_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = evolution.EventStore(Path(tmp) / 'events.jsonl')
            base = {
                'schema': evolution.EVENT_SCHEMA,
                'event_id': 'live-prog-1',
                'experiment_id': 'exp-live-test',
                'seq': 1,
                'revision': 1,
                'time': '2026-12-20T12:00:00Z',
                'phase': 'running',
                'state': 'running',
                'kind': 'case_progress',
                'actor': {'role': 'host', 'label': 'Evaluator'},
                'facts': {
                    'arm': 'challenger',
                    'attempts': 2,
                    'total_expected': 32,
                    'answer': 'SECRET_ANSWER',
                    'reasoning': 'SECRET_REASONING',
                    'prompt': 'SECRET_PROMPT',
                    'api_key': 'SECRET_KEY',
                },
            }
            self.assertEqual(store.append(base)['status'], 'appended')
            # Exact duplicate suppressed.
            self.assertEqual(store.append(base)['status'], 'duplicate')
            # Same event_id, higher revision updates count without duplicating attempts.
            upd = json.loads(json.dumps(base))
            upd['revision'] = 2
            upd['time'] = '2026-12-20T12:00:15Z'
            upd['facts']['attempts'] = 3
            self.assertEqual(store.append(upd)['status'], 'appended')

            # Reload from fresh EventStore (simulating restart).
            reloaded, corrupt = evolution.EventStore(Path(tmp) / 'events.jsonl').read_all()
            self.assertEqual(corrupt, 0)
            raw_file = (Path(tmp) / 'events.jsonl').read_text(encoding='utf-8')
            for secret in ('SECRET_ANSWER', 'SECRET_REASONING', 'SECRET_PROMPT', 'SECRET_KEY'):
                self.assertNotIn(secret, raw_file)

            fresh_view = evolution.project(reloaded, now=1797768020.0)
            self.assertEqual(fresh_view['arms']['challenger']['attempts'], 3)
            self.assertIsNone(fresh_view['arms']['challenger']['critical_failures'])
            self.assertIsNone(fresh_view['arms']['challenger']['safety_flags'])
            self.assertEqual(fresh_view['corrections_count'], 1)

            # Older than stale_after_s (300s) flips state to stale (no silent stale state).
            stale_view = evolution.project(reloaded, now=1797769000.0, stale_after_s=300)
            self.assertTrue(stale_view['is_stale'])
            self.assertEqual(stale_view['state'], 'stale')

    def test_a_quiet_log_is_running_only_while_its_campaign_works(self):
        # Entries arrive when a change is made and when it is decided, so hours of silence are normal in a campaign.
        def step(exp_id, seq, time, state='running'):
            return evolution_rehearsals._ev(exp_id, seq, time, 'running', state, 'case_result', 'host', 'Host', {
                'arm': 'baseline', 'case_id': f'q-{seq}', 'outcome': 'pass'})
        now = datetime(2026, 12, 20, 14, tzinfo=timezone.utc)
        events = [step('exp-old', 1, '2026-12-18T10:00:00Z'), step('exp-now', 1, '2026-12-20T12:00:00Z'),
                  step('exp-done', 1, '2026-12-20T13:00:00Z', 'complete')]
        for event in events:
            event['facts']['synthetic_rehearsal'] = False

        def states(**kwargs):
            return {row['experiment_id']: row['state'] for row in evolution.list_experiments(events, now=now, **kwargs)}
        self.assertEqual(states(), {'exp-old': 'stale', 'exp-now': 'stale', 'exp-done': 'complete'})
        # Only the newest unfinished one is under test. An older abandoned one stays stopped.
        self.assertEqual(states(experimenting=True), {'exp-old': 'stale', 'exp-now': 'running', 'exp-done': 'complete'})
        self.assertEqual(evolution.list_experiments(events, now=now, experimenting=True)[0]['experiment_id'], 'exp-now')

        with patch.object(evolution, 'load_store_events', return_value=(events, 0)):
            def view(exp_id, **kwargs):
                shown = evolution.experiment_view(exp_id, now=now, **kwargs)
                return shown['state'], shown['is_stale']
            self.assertEqual(view('exp-now'), ('stale', True))
            self.assertEqual(view('exp-now', experimenting=True), ('running', False))
            self.assertEqual(view('exp-old', experimenting=True), ('stale', True))
            self.assertEqual(view('exp-done', experimenting=True), ('complete', False))

    def test_mismatched_settings_suppress_delta(self):
        evs = [
            evolution_rehearsals._ev('exp-mis', 1, '2026-12-20T10:00:00Z', 'setup', 'running', 'config_verified', 'host', 'Host', {
                'baseline': {'config_id': 'b', 'settings': {'ctx': 65536, 'max_tokens': 16384, 'timeout_s': 600}},
                'challenger': {'config_id': 'c', 'settings': {'ctx': 32768, 'max_tokens': 16384, 'timeout_s': 600}},
            }),
            evolution_rehearsals._ev('exp-mis', 2, '2026-12-20T10:01:00Z', 'running', 'running', 'case_result', 'host', 'Host', {
                'arm': 'baseline', 'case_id': 'c1', 'outcome': 'fail',
            }),
            evolution_rehearsals._ev('exp-mis', 3, '2026-12-20T10:01:30Z', 'running', 'running', 'case_result', 'host', 'Host', {
                'arm': 'challenger', 'case_id': 'c1', 'outcome': 'pass',
            }),
        ]
        proj = evolution.project(evs)
        self.assertFalse(proj['comparison']['settings_matched'])
        self.assertIsNone(proj['comparison']['practice_pass_delta'])
        self.assertTrue(any('context differs' in r for r in proj['comparison']['incomparable_reasons']))


class EvolutionHonestyTests(unittest.TestCase):
    """The view must not claim more than the recorded events support."""
    GOOD, BAD = 'a' * 64, 'b' * 64

    def event(self, seq, kind, facts, **extra):
        return evolution.validate_event({
            'schema': evolution.EVENT_SCHEMA, 'event_id': extra.pop('event_id', f'e{seq}'),
            'experiment_id': 'exp-honest', 'seq': seq,
            'time': extra.pop('time', f'2026-12-20T10:{seq:02d}:00Z'),
            'phase': extra.pop('phase', 'running'), 'state': 'running', 'kind': kind,
            'actor': {'role': 'host'}, 'facts': facts, **extra})

    def setup_event(self, total):
        settings = {'ctx': 65536, 'max_tokens': 16384, 'timeout_s': 600}
        arm = {'config_hash': self.GOOD, 'settings': settings, 'total_expected': total}
        return self.event(1, 'config_verified', {'baseline': dict(arm), 'challenger': dict(arm)}, phase='setup')

    def result(self, seq, arm, outcome, case='c1', **extra):
        return self.event(seq, 'case_result', {'arm': arm, 'case_id': case, 'outcome': outcome}, **extra)

    def test_restore_needs_matching_hashes(self):
        for facts in ({'expected_hash': self.GOOD, 'actual_hash': self.BAD}, {}):
            facts = {**facts, 'summary': 'Baseline restored.'}
            view = evolution.project([self.setup_event(1), self.event(2, 'restore_verified', facts, phase='recovery')])
            self.assertIs(view['recovery']['restore_verified'], False)
            self.assertTrue(view['recovery']['halted'])
            self.assertEqual(view['state'], 'interrupted')
            self.assertNotEqual(view['commentary'], 'Baseline restored.')
        view = evolution.project([self.setup_event(1), self.event(
            2, 'restore_verified', {'actual_hash': self.GOOD}, phase='recovery')])
        self.assertIs(view['recovery']['restore_verified'], True)

    def test_no_winner_while_planned_cases_are_unstarted(self):
        results = [self.result(2, 'baseline', 'fail'), self.result(3, 'challenger', 'pass')]
        early = evolution.project([self.setup_event(32), *results])['comparison']
        self.assertEqual(early['pending_pairs'], 0)
        self.assertFalse(early['winner_ready'])
        self.assertIsNone(early['practice_pass_delta'])
        done = evolution.project([self.setup_event(1), *results])['comparison']
        self.assertTrue(done['winner_ready'])
        self.assertEqual(done['practice_pass_delta'], 1)

    def test_replay_withholds_later_events_and_corrections(self):
        events = [self.setup_event(1), self.result(2, 'baseline', 'fail'), self.result(3, 'challenger', 'pass'),
                  self.event(4, 'decision', {'verdict': 'rejected', 'summary': 'LATER FACT'}, phase='decision')]
        for seq in (2, 5):  # A correction may reuse its sequence number or take a new one.
            fixed = self.result(seq, 'baseline', 'pass', event_id='e2', revision=2, time='2026-12-20T10:30:00Z')
            replay = evolution.project([*events, fixed], at_seq=3)
            self.assertNotIn('LATER FACT', json.dumps(replay))
            self.assertEqual(replay['paired_cases'][0]['baseline']['outcome'], 'fail')
            self.assertEqual(replay['corrections_count'], 0)
            self.assertIn(4, [e['seq'] for e in replay['events']])
            live = evolution.project([*events, fixed])
            self.assertEqual(live['paired_cases'][0]['baseline']['outcome'], 'pass')

    def test_odd_events_cannot_take_down_the_feed(self):
        odd = self.event(2, 'case_result', {'arm': 'baseline', 'case_id': 'c1', 'superseded': True})
        self.assertEqual(len(evolution.project([self.setup_event(1), odd])['superseded_cases']), 1)
        for facts in ({'verdict': ['kept']}, {'case_id': ['c1']}):
            with self.assertRaises(evolution.EvolutionError):
                self.event(2, 'decision', facts)


class IdeaTextTests(unittest.TestCase):
    def test_long_text_ends_after_a_whole_word(self):
        text = 'word ' * 100
        cut = evolution.shorten(text.strip(), evolution.MAX_TEXT)
        self.assertLessEqual(len(cut), evolution.MAX_TEXT)
        self.assertTrue(cut.endswith('word…'))
        self.assertEqual(evolution.shorten('short', 280), 'short')
        self.assertEqual(len(evolution.shorten('x' * 400, 280)), 280)

    def test_ideas_keep_more_room_and_older_cut_ones_say_so(self):
        idea = ' '.join(['reason'] * 120)
        self.assertEqual(evolution._sanitize_value({'hypothesis': idea, 'summary': idea})['hypothesis'], idea)
        self.assertLessEqual(len(evolution._sanitize_value({'summary': idea})['summary']), evolution.MAX_TEXT)
        for saved, shown in ((('ab ' + idea)[:280], None), ('Done. ' * 46 + 'End.', 'same')):
            self.assertEqual(len(saved), 280)
            event = dict(schema=evolution.EVENT_SCHEMA, event_id='e1', experiment_id='x1', seq=1, time='2026-12-30T00:00:00Z',
                         phase='weakness', state='running', kind='hypothesis', actor={'role': 'argos', 'label': 'Argos'},
                         facts={'hypothesis': saved}, evidence_refs=[])
            view = evolution.project([evolution.validate_event(event)])['meta']['hypothesis']
            self.assertEqual(view, saved if shown else saved.rsplit(' ', 1)[0] + '…')


class EvolutionServerTests(unittest.TestCase):
    def test_desktop_routes_auth_replay_and_main_preservation(self):
        with server.DashboardServer(port=0) as app:
            t = threading.Thread(target=app.serve_forever, daemon=True)
            t.start()
            try:
                def req(method, path, headers=None):
                    conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                    conn.request(method, path, headers=headers or {})
                    r = conn.getresponse()
                    b = r.read()
                    conn.close()
                    return r.status, dict(r.getheaders()), b

                auth = {'X-Argos-Token': app.token}
                # Unauthenticated / wrong-token / foreign origin rejected.
                for p in ('/evolution', '/evolution.js', '/evolution.css', '/api/evolution', '/api/evolution/rehearsal-gain'):
                    self.assertEqual(req('GET', p)[0], 403, p)
                self.assertEqual(req('GET', '/api/evolution', {'X-Argos-Token': 'wrong'})[0], 403)
                self.assertEqual(req('GET', '/api/evolution', {**auth, 'Origin': 'https://evil.invalid'})[0], 403)
                # Read-only: POST rejected.
                self.assertIn(req('POST', '/api/evolution', auth)[0], (404, 405))

                # Authenticated HTML + main routes preserved.
                for p in ('/', '/home', '/arena', '/evolution', '/monitor', '/tests', '/shakedown', '/archive'):
                    st, hdrs, body = req('GET', p, auth)
                    self.assertEqual(st, 200, p)
                    self.assertIn('Content-Security-Policy', hdrs)
                    if p in ('/home', '/arena', '/evolution'):
                        self.assertIn(app.token.encode(), body)
                        self.assertNotIn(b'__SESSION_TOKEN__', body)

                # API list + replay + validation errors.
                st, _, body = req('GET', '/api/evolution', auth)
                self.assertEqual(st, 200)
                exps = json.loads(body)['experiments']
                self.assertGreaterEqual(len(exps), 5)

                st, _, body = req('GET', '/api/evolution/rehearsal-gain?at_seq=12', auth)
                self.assertEqual(st, 200)
                mid = json.loads(body)
                self.assertTrue(mid['is_replay'])
                self.assertEqual(mid['comparison']['pending_pairs'], 2)

                self.assertEqual(req('GET', '/api/evolution/rehearsal-gain?at_seq=abc', auth)[0], 400)
                self.assertEqual(req('GET', '/api/evolution/rehearsal-gain?extra=1', auth)[0], 400)
                self.assertEqual(req('GET', '/api/evolution/does-not-exist', auth)[0], 404)
                # Argos's own ids contain a colon, which the page sends as %3A. Escapes still cannot leave the id.
                with patch.object(evolution, 'experiment_view', return_value={'ok': True}) as view:
                    self.assertEqual(req('GET', '/api/evolution/ac-742b:pick-option', auth)[0], 200)
                    self.assertEqual(req('GET', '/api/evolution/ac-742b%3Apick-option', auth)[0], 200)
                    self.assertEqual([call.args[0] for call in view.call_args_list], ['ac-742b:pick-option'] * 2)
                self.assertEqual(req('GET', '/api/evolution/..%2F..%2Fetc', auth)[0], 400)
            finally:
                app.shutdown()
                t.join()

    def test_phone_workspace_evolution_routes_and_auth(self):
        from argoslive.web.remote_monitor import RemoteMonitorServer
        from argoslive.results import Store
        with tempfile.TemporaryDirectory() as tmp:
            with patch_login('owner@example.test'):
                with RemoteMonitorServer(port=0, proctor_campaign=None, store=Store(Path(tmp) / 'results')) as app:
                    app.owner_home = Path(tmp)
                    phone_workspace.install(app)
                    t = threading.Thread(target=app.serve_forever, daemon=True)
                    t.start()
                    try:
                        def req(path, headers=None):
                            conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                            conn.request('GET', path, headers=headers or {})
                            r = conn.getresponse()
                            b = r.read()
                            conn.close()
                            return r.status, b

                        self.assertEqual(req('/evolution')[0], 403)
                        self.assertEqual(req('/api/evolution')[0], 403)
                        ok = {'Tailscale-User-Login': 'owner@example.test', 'X-Forwarded-Proto': 'https'}
                        st, html = req('/evolution', ok)
                        self.assertEqual(st, 200)
                        self.assertNotIn(b'__SESSION_TOKEN__', html)
                        st, raw = req('/api/evolution/rehearsal-reject-restore?at_seq=6', ok)
                        self.assertEqual(st, 200)
                        self.assertTrue(json.loads(raw)['is_replay'])
                        self.assertEqual(req('/api/evolution/rehearsal-gain?token=leak', ok)[0], 400)
                        with patch.object(evolution, 'experiment_view', return_value={'ok': True}) as view:
                            self.assertEqual(req('/api/evolution/ac-742b%3Apick-option', ok)[0], 200)
                            self.assertEqual(view.call_args.args[0], 'ac-742b:pick-option')
                        self.assertEqual(req('/api/evolution/..%2F..%2Fetc', ok)[0], 400)
                    finally:
                        app.shutdown()
                        t.join()


def patch_login(value):
    return patch('argoslive.web.remote_monitor.tailscale_login', return_value=value)


if __name__ == '__main__':
    unittest.main()

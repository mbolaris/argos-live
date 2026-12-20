import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
sys.path.insert(0, str(ROOT / 'tests'))

from argoslive import (
    assistant_trial,
    auto_climb,
    bench_openclaw,
    evolution,
    evolution_recorder,
    instruction_changes as changes,
    workload,
)
from argoslive.web import server
from test_auto_climb import ControllableClock, FakeRunner, FakeStartup
from test_bench_openclaw import FakeOpenClaw, configure_fake


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class EvolutionRecorderInstructionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.workspace = self.home / '.openclaw/workspace'
        self.workspace.mkdir(parents=True)
        configure_fake(self.home, self.workspace)
        self.agents = self.workspace / 'AGENTS.md'
        self.original = b'Owner rule.\nSECRET_FIND_SENTINEL stay concise.\n'
        self.agents.write_bytes(self.original)
        self.ctx = workload.reserve(self.home, 'controller')
        self.parent = self.ctx.__enter__()
        self.addCleanup(lambda: self.ctx.__exit__(None, None, None))
        hw_patch = patch.object(bench_openclaw.hw, 'snapshot', return_value={
            'cpu': {'model': 'fixture CPU', 'cores': 2, 'threads': 2},
            'ram': {'total_bytes': 1024**3}, 'gpus': []})
        hw_patch.start()
        self.addCleanup(hw_patch.stop)
        self.store_path = self.home / evolution.DEFAULT_STORE_REL

    def _op(self, operation, params=None):
        cap = self.parent.delegate('maintenance')
        res = changes.perform(self.home, operation, params or {}, delegation=cap)
        self.parent.resume(cap, worker_drained=True)
        return res

    def _evaluate(self, *, misses=0, suite='quick', secret_output='SECRET_OUTPUT_SENTINEL'):
        base = FakeOpenClaw(suite=suite)

        class Answers(type(base)):
            def turn(self, prompt):
                value = super().turn(prompt)
                if self.calls <= misses:
                    value['text'] = f'wrong {secret_output}'
                return value

        cap = self.parent.delegate('evaluation')
        result = bench_openclaw.run(home=self.home, suite=suite, runner=Answers(suite=suite), delegation=cap)
        self.parent.resume(cap, worker_drained=True)
        return result

    def _edit(self, baseline, *, hypothesis='Direct phrasing may improve accuracy.', replace='SECRET_REPLACE_SENTINEL answer first.'):
        return self._op('edit', {
            'baseline_id': baseline['id'],
            'expected_sha256': changes.digest(self.agents.read_bytes()),
            'find': 'SECRET_FIND_SENTINEL stay concise.',
            'replace': replace,
            'hypothesis': hypothesis,
        })

    def _resolve(self, edit, action='restore', **extra):
        return self._op('resolve', {
            'change_id': edit['change_id'],
            'action': action,
            'expected_sha256': changes.digest(self.agents.read_bytes()),
            **extra,
        })

    def test_kept_records_events_honestly_and_repeat_is_noop(self):
        b1 = self._evaluate(misses=2, suite='quick')
        b2 = self._evaluate(misses=2, suite='quick')
        edited = self._edit(b1)
        self.assertEqual(edited['status'], 'changed')
        c1 = self._evaluate(misses=0, suite='quick')
        c2 = self._evaluate(misses=0, suite='quick')
        kept = self._resolve(
            edited, action='keep',
            baseline_ids=[b1['id'], b2['id']],
            candidate_ids=[c1['id'], c2['id']],
        )
        self.assertEqual(kept['status'], 'kept')

        events, corrupt = evolution.EventStore(self.store_path).read_all()
        self.assertEqual(corrupt, 0)
        exp_id = f"ic-{edited['change_id']}"
        proj = evolution.project(events, experiment_id=exp_id)
        self.assertEqual(proj['decision']['verdict'], 'kept')
        self.assertIn('independent_gain_verified is false', proj['decision']['verified_outcome'])
        self.assertEqual(proj['transfer']['status'], 'blocked')
        # Author is absent in instruction_changes records -> never credit Argos.
        self.assertNotIn('proposer', proj['actors'])
        self.assertEqual(proj['actors']['implementer'], 'Managed instruction tool')
        # timeout_s is never recorded -> settings_matched stays False and delta is suppressed.
        self.assertFalse(proj['comparison']['settings_matched'])
        self.assertIsNone(proj['comparison']['practice_pass_delta'])
        self.assertTrue(any('timeout' in r for r in proj['comparison']['incomparable_reasons']))
        # Repeat runs across both arms stay distinct (20 items x 2 runs = 40 per arm).
        self.assertEqual(proj['arms']['baseline']['attempts'], b1['coverage']['total'] + b2['coverage']['total'])
        self.assertEqual(proj['arms']['challenger']['attempts'], c1['coverage']['total'] + c2['coverage']['total'])
        self.assertIsNone(proj['arms']['baseline']['critical_failures'])
        self.assertIsNone(proj['arms']['challenger']['safety_flags'])

        # Replay hides later decision from early seq.
        early = evolution.project(events, experiment_id=exp_id, at_seq=2)
        self.assertTrue(early['is_replay'])
        self.assertIsNone(early['decision']['verdict'])

        # Repeat run adds nothing.
        before_bytes = self.store_path.read_bytes()
        rep = evolution_recorder.record_instruction_change(self.home, edited['change_id'])
        self.assertEqual(rep['appended'], 0)
        self.assertEqual(self.store_path.read_bytes(), before_bytes)

        # No private patch text, outputs, or gateway token reached the store or /api/evolution.
        raw_store = before_bytes.decode('utf-8')
        token = json.loads((self.home / '.openclaw/openclaw.json').read_bytes())['gateway']['auth']['token']
        for secret in ('SECRET_FIND_SENTINEL', 'SECRET_REPLACE_SENTINEL', 'SECRET_OUTPUT_SENTINEL', token):
            self.assertNotIn(secret, raw_store)

        with patch.object(server, 'OWNER_HOME', self.home, create=True):
            with server.DashboardServer(port=0) as app:
                app.owner_home = self.home
                t = threading.Thread(target=app.serve_forever, daemon=True)
                t.start()
                try:
                    conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
                    conn.request('GET', f'/api/evolution/{exp_id}', headers={'X-Argos-Token': app.token})
                    resp = conn.getresponse()
                    body = resp.read().decode('utf-8')
                    conn.close()
                    self.assertEqual(resp.status, 200)
                    for secret in ('SECRET_FIND_SENTINEL', 'SECRET_REPLACE_SENTINEL', 'SECRET_OUTPUT_SENTINEL', token):
                        self.assertNotIn(secret, body)
                    self.assertEqual(json.loads(body)['decision']['verdict'], 'kept')
                finally:
                    app.shutdown()
                    t.join()

    def test_rejected_then_restored_verifies_both_hashes(self):
        b1 = self._evaluate(misses=0, suite='quick')
        edited = self._edit(b1)
        c1 = self._evaluate(misses=3, suite='quick')
        res = self._resolve(edited, action='restore', candidate_ids=[c1['id']])
        self.assertEqual(res['status'], 'restored')
        self.assertEqual(self.agents.read_bytes(), self.original)

        events, corrupt = evolution.EventStore(self.store_path).read_all()
        self.assertEqual(corrupt, 0)
        proj = evolution.project(events, experiment_id=f"ic-{edited['change_id']}")
        self.assertEqual(proj['decision']['verdict'], 'restored')
        self.assertIs(proj['recovery']['restore_verified'], True)
        self.assertEqual(proj['recovery']['baseline_hash_expected'], _sha256(self.original))
        self.assertEqual(proj['recovery']['baseline_hash_actual'], _sha256(self.original))
        self.assertFalse(proj['recovery']['halted'])

    def test_failed_restore_owner_edit_preserved_halts_without_claiming_recovery(self):
        b1 = self._evaluate(misses=0, suite='quick')
        edited = self._edit(b1)
        owner_bytes = b'Owner edited this file directly.\n'
        self.agents.write_bytes(owner_bytes)
        res = self._resolve(edited, action='restore')
        self.assertEqual(res['status'], 'rejected')
        self.assertEqual(self.agents.read_bytes(), owner_bytes)

        events, _ = evolution.EventStore(self.store_path).read_all()
        proj = evolution.project(events, experiment_id=f"ic-{edited['change_id']}")
        self.assertIs(proj['recovery']['restore_verified'], False)
        self.assertTrue(proj['recovery']['halted'])
        self.assertEqual(proj['state'], 'interrupted')
        self.assertEqual(proj['recovery']['baseline_hash_expected'], _sha256(self.original))
        self.assertEqual(proj['recovery']['baseline_hash_actual'], _sha256(owner_bytes))

    def test_external_adoption_never_credits_argos_and_marks_inconclusive(self):
        anchor = self._evaluate(suite='quick')
        managed = self._edit(anchor)
        self._resolve(managed, action='restore')

        baselines = [self._evaluate(suite='challenge'), self._evaluate(suite='challenge')]
        ext_bytes = b'Owner rule.\nSECRET_FIND_SENTINEL stay concise.\nExternal edit.\n'
        self.agents.write_bytes(ext_bytes)
        candidates = [self._evaluate(suite='challenge'), self._evaluate(suite='challenge')]
        adopted = self._op('adopt', {
            'expected_sha256': changes.digest(ext_bytes),
            'previous_sha256': changes.digest(self.original),
            'reason': 'Recorded external edit made outside host tool.',
            'baseline_ids': [r['id'] for r in baselines],
            'candidate_ids': [r['id'] for r in candidates],
        })
        self.assertEqual(adopted['status'], 'adopted')
        events, _ = evolution.EventStore(self.store_path).read_all()
        proj = evolution.project(events, experiment_id=f"ic-{adopted['change_id']}")
        self.assertEqual(proj['decision']['verdict'], 'inconclusive')
        self.assertEqual(proj['actors']['proposer'], 'External edit (unattributed agent or owner)')
        self.assertNotIn('argos', json.dumps(proj['actors']).lower())
        # Bundled heldout / ability items remain internal signals, never independent validation.
        self.assertEqual(proj['transfer']['status'], 'blocked')

    def test_recorder_failure_leaves_instruction_experiment_unaffected(self):
        b1 = self._evaluate(misses=0, suite='quick')
        with patch.object(evolution.EventStore, 'append', side_effect=OSError('simulated disk full')):
            edited = self._edit(b1)
            self.assertEqual(edited['status'], 'changed')
            c1 = self._evaluate(misses=1, suite='quick')
            restored = self._resolve(edited, action='restore', candidate_ids=[c1['id']])
            self.assertEqual(restored['status'], 'restored')
        self.assertEqual(self.agents.read_bytes(), self.original)
        audit = self._op('audit')
        self.assertTrue(audit['passed'])
        self.assertEqual(audit['status'], 'verified')

    def test_campaign_stop_override_is_idempotent(self):
        b1 = self._evaluate(suite='quick')
        edited = self._edit(b1)
        outcomes = [{'kind': 'edit', 'change_id': edited['change_id'], 'status': 'changed'}]
        evolution_recorder.record_campaign_stop(self.home, outcomes)
        before = self.store_path.read_bytes()
        evolution_recorder.record_campaign_stop(self.home, outcomes)
        self.assertEqual(self.store_path.read_bytes(), before)
        events, _ = evolution.EventStore(self.store_path).read_all()
        proj = evolution.project(events, experiment_id=f"ic-{edited['change_id']}")
        self.assertEqual(proj['state'], 'interrupted')
        self.assertEqual(len(proj['controls']), 1)
        self.assertEqual(proj['controls'][0]['action'], 'stop')
        self.assertEqual(proj['controls'][0]['actor'], 'Owner')

    def test_missing_records_and_store_size_limit(self):
        self.assertEqual(evolution_recorder.record_instruction_change(self.home, 'a' * 32)['status'], 'skipped')
        self.assertEqual(evolution_recorder.record_auto_climb(self.home, None)['status'], 'skipped')
        self.assertEqual(evolution_recorder.record_auto_climb(self.home, {'session_id': 's1'})['status'], 'skipped')

        # Missing evidence files still produce partial honest record without inventing cases.
        cid = 'b' * 32
        ic_dir = self.home / '.local/state/argos-live/instruction-changes' / cid
        ic_dir.mkdir(parents=True)
        (ic_dir / 'intent.json').write_text(json.dumps({
            'schema': changes.SCHEMA, 'id': cid, 'sequence': 1, 'previous_id': None,
            'observed': '2026-12-20T10:00:00Z', 'hypothesis': 'Partial fixture.',
            'baseline_id': 'c' * 32, 'before_sha256': '1' * 64, 'after_sha256': '2' * 64,
        }), encoding='utf-8')
        res = evolution_recorder.record_instruction_change(self.home, cid)
        self.assertEqual(res['status'], 'ok')
        events, _ = evolution.EventStore(self.store_path).read_all()
        proj = evolution.project(events, experiment_id=f'ic-{cid}')
        self.assertEqual(proj['arms']['baseline']['attempts'], 0)
        self.assertIsNone(proj['decision']['verdict'])
        self.assertIsNone(proj['recovery']['restore_verified'])

        # Store at MAX_STORE_BYTES refuses further appends instead of overflowing.
        full_store = self.store_path
        full_store.write_bytes(b'x' * (evolution.MAX_STORE_BYTES + 1))
        overflow = evolution_recorder.record_instruction_change(self.home, cid)
        self.assertEqual(overflow['status'], 'store_full')
        self.assertEqual(full_store.stat().st_size, evolution.MAX_STORE_BYTES + 1)

    def test_mismatched_or_missing_restore_hash_never_verified(self):
        sess = {
            'session_id': 'sess-hash-check',
            'created_at': '2026-12-20T10:00:00Z',
            'phase': 'keep-or-restore',
            'proposal': {'id': 'cand-h', 'kind': 'instruction', 'title': 'Hash check'},
            'active_model': {'model': 'syn-model'},
        }
        hist = {'candidate': sess['proposal'], 'verdict': 'restored', 'reason': 'No gain.',
                'timestamp': '2026-12-20T10:05:00Z'}
        # Missing hashes -> never verified.
        evolution_recorder.record_auto_climb(
            self.home, sess, history_item=hist,
            restore_info={'status': 'unverified', 'expected_hash': 'a' * 64, 'actual_hash': None},
        )
        events, _ = evolution.EventStore(self.store_path).read_all()
        proj = evolution.project(events)
        self.assertIsNone(proj['recovery']['restore_verified'])

        # Mismatched hashes -> failed & halted.
        sess2 = {**sess, 'session_id': 'sess-hash-mismatch'}
        evolution_recorder.record_auto_climb(
            self.home, sess2, history_item=hist,
            restore_info={'status': 'verified', 'expected_hash': 'a' * 64, 'actual_hash': 'b' * 64},
        )
        events, _ = evolution.EventStore(self.store_path).read_all()
        exp2 = evolution_recorder._auto_climb_exp_id('sess-hash-mismatch', 'cand-h')
        proj2 = evolution.project(events, experiment_id=exp2)
        self.assertIs(proj2['recovery']['restore_verified'], False)
        self.assertTrue(proj2['recovery']['halted'])


class EvolutionRecorderAutoClimbTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        ws = self.home / '.openclaw/workspace'
        ws.mkdir(parents=True)
        (self.home / '.openclaw/openclaw.json').write_text(json.dumps({
            'agents': {'defaults': {'workspace': str(ws)}}
        }))
        (self.home / '.config/argos-live').mkdir(parents=True)
        (self.home / '.config/argos-live/state.json').write_text('{"model": "test-model"}')
        self.agents = ws / 'AGENTS.md'
        self.original = '# Operating notes\nBe concise and direct.\n'
        self.agents.write_bytes(self.original.encode('utf-8'))
        (ws / 'SOUL.md').write_text('Test soul\n')
        (ws / 'IDENTITY.md').write_text('Test identity\n')
        (ws / 'USER.md').write_text('Test user\n')
        self.startup = FakeStartup(self.home)
        self.clock = ControllableClock()
        self.store_path = self.home / evolution.DEFAULT_STORE_REL

    def test_auto_climb_rejected_restored_and_inconclusive_practice_only(self):
        # 1. Rejected on practice -> restored with verified SHA-256 hashes + transfer blocked.
        ctrl = auto_climb.Controller(
            self.startup, home=self.home, runner=FakeRunner(mode='baseline'),
            clock=self.clock.monotonic, sleep_fn=lambda _: None,
            candidates=[auto_climb.INSTRUCTION_CANDIDATES[1]],
        )
        try:
            ctrl.session = {
                'schema': auto_climb.SCHEMA, 'session_id': 'sess-ac-reject',
                'created_at': '2026-12-20T10:00:00Z',
                'approved_envelope': dict(auto_climb.DEFAULT_ENVELOPE),
                'budgets_used': {'duration_seconds': 0, 'completed_experiments': 1,
                                 'model_downloads': 0, 'download_bytes': 0},
                'active_model': {'model': 'test-model'},
                'curriculum_version': auto_climb.FIRST_CURRICULUM,
                'phase': 'assess', 'history': [], 'suite_runs': {},
                'exposure_ledger': {'consumed_partitions': []},
                'proposal': dict(auto_climb.INSTRUCTION_CANDIDATES[1]),
            }
            ctrl._save_session()
            base_res = ctrl._run_task_suite('baseline', ctrl.practice_tasks, 'practice',
                                            comparison_role='practice_baseline')
            ctrl.session['practice_baseline'] = base_res
            ctrl.session['practice_baseline_run_id'] = ctrl.latest_suite_run_id
            ctrl._execute_experiment(ctrl.session['proposal'], self.clock.monotonic())
        finally:
            ctrl.close()

        self.assertEqual(self.agents.read_text(), self.original)
        events, corrupt = evolution.EventStore(self.store_path).read_all()
        self.assertEqual(corrupt, 0)
        exp_id = evolution_recorder._auto_climb_exp_id('sess-ac-reject', 'quote-evidence')
        proj = evolution.project(events, experiment_id=exp_id)
        self.assertEqual(proj['decision']['verdict'], 'rejected')
        self.assertEqual(proj['transfer']['status'], 'blocked')
        self.assertIs(proj['recovery']['restore_verified'], True)
        self.assertEqual(proj['recovery']['baseline_hash_expected'], _sha256(self.original.encode('utf-8')))
        self.assertEqual(proj['recovery']['baseline_hash_actual'], _sha256(self.original.encode('utf-8')))
        # Built-in candidates have no proposed_by -> never credit Argos.
        self.assertNotIn('proposer', proj['actors'])
        # Context/output/timeout are not recorded in Auto Climb -> delta suppressed.
        self.assertFalse(proj['comparison']['settings_matched'])
        self.assertIsNone(proj['comparison']['practice_pass_delta'])

        # 2. Winning practice + both validation partitions -> auto_climb marks practice-only -> inconclusive.
        tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp2.cleanup)
        home2 = Path(tmp2.name)
        ws2 = home2 / '.openclaw/workspace'
        ws2.mkdir(parents=True)
        (home2 / '.openclaw/openclaw.json').write_text(json.dumps({
            'agents': {'defaults': {'workspace': str(ws2)}}
        }))
        (home2 / '.config/argos-live').mkdir(parents=True)
        (home2 / '.config/argos-live/state.json').write_text('{"model": "test-model"}')
        (ws2 / 'AGENTS.md').write_bytes(self.original.encode('utf-8'))
        (ws2 / 'SOUL.md').write_text('Test soul\n')
        (ws2 / 'IDENTITY.md').write_text('Test identity\n')
        (ws2 / 'USER.md').write_text('Test user\n')
        ctrl2 = auto_climb.Controller(
            FakeStartup(home2), home=home2, runner=FakeRunner(mode='baseline'),
            clock=self.clock.monotonic, sleep_fn=lambda _: None,
            candidates=[auto_climb.INSTRUCTION_CANDIDATES[1]],
        )
        try:
            ctrl2.session = {
                'schema': auto_climb.SCHEMA, 'session_id': 'sess-ac-inconclusive',
                'created_at': '2026-12-20T11:00:00Z',
                'approved_envelope': dict(auto_climb.DEFAULT_ENVELOPE),
                'budgets_used': {'duration_seconds': 0, 'completed_experiments': 1,
                                 'model_downloads': 0, 'download_bytes': 0},
                'active_model': {'model': 'test-model'},
                'curriculum_version': auto_climb.FIRST_CURRICULUM,
                'phase': 'assess', 'history': [], 'suite_runs': {},
                'exposure_ledger': {'consumed_partitions': []},
                'proposal': dict(auto_climb.INSTRUCTION_CANDIDATES[1]),
            }
            ctrl2._save_session()
            base_res = ctrl2._run_task_suite('baseline', ctrl2.practice_tasks, 'practice',
                                             comparison_role='practice_baseline')
            ctrl2.session['practice_baseline'] = base_res
            ctrl2.session['practice_baseline_run_id'] = ctrl2.latest_suite_run_id
            orig_restart = ctrl2._restart_assistant

            def stage_switch(*a, **kw):
                ctrl2.runner = FakeRunner(mode='winning')
                return orig_restart(*a, **kw)

            with patch.object(ctrl2, '_restart_assistant', side_effect=stage_switch):
                ctrl2._execute_experiment(ctrl2.session['proposal'], self.clock.monotonic())
        finally:
            ctrl2.close()

        events, _ = evolution.EventStore(home2 / evolution.DEFAULT_STORE_REL).read_all()
        exp2 = evolution_recorder._auto_climb_exp_id('sess-ac-inconclusive', 'quote-evidence')
        proj2 = evolution.project(events, experiment_id=exp2)
        self.assertEqual(proj2['decision']['verdict'], 'inconclusive')
        self.assertIs(proj2['recovery']['restore_verified'], True)
        self.assertEqual(proj2['transfer']['status'], 'complete')
        self.assertIn('practice-only', proj2['decision']['evidence'])

    def test_owner_pause_resume_and_interrupted_then_resumed(self):
        cand = dict(auto_climb.INSTRUCTION_CANDIDATES[1], proposed_by='Argos')
        session_path = self.home / auto_climb.SESSION_REL_PATH
        session_path.parent.mkdir(parents=True, exist_ok=True)
        raw_after = assistant_trial.staged(self.original, cand['change_id'])
        self.agents.write_bytes(raw_after.encode('utf-8'))
        interrupted_run = {
            'schema': 'argos-auto-climb-suite-run/1',
            'integrity_scheme': 'sha256-unkeyed',
            'run_id': 'run-intr-0001',
            'campaign_session_id': 'sess-ac-intr',
            'side': 'practice', 'label': 'attempt-1',
            'candidate_id': cand['id'], 'comparison_role': 'candidate_practice',
            'status': 'running', 'started_at': '2026-12-20T10:01:00Z', 'finished_at': None,
            'task_count': 2, 'completed_task_count': 1, 'task_ids': ['t1', 't2'],
            'items': [{'task_id': 't1', 'passed': False, 'checks': {'exact_quote': False},
                       'answer_sha256': 'a' * 64, 'elapsed_seconds': 3.5, 'assistant_session_id': 's1'}],
        }
        interrupted_run['record_sha256'] = auto_climb._suite_run_digest(interrupted_run)
        sess = {
            'schema': auto_climb.SCHEMA, 'session_id': 'sess-ac-intr',
            'created_at': '2026-12-20T10:00:00Z',
            'approved_envelope': dict(auto_climb.DEFAULT_ENVELOPE),
            'budgets_used': {'duration_seconds': 5, 'completed_experiments': 1,
                             'model_downloads': 0, 'download_bytes': 0},
            'active_model': {'model': 'test-model'},
            'curriculum_version': auto_climb.FIRST_CURRICULUM,
            'phase': 'retest', 'proposal': cand, 'history': [],
            'mutation': {'kind': 'instruction', 'raw_before': self.original,
                         'expected_after': raw_after, 'candidate_id': cand['id'],
                         'staged_at': '2026-12-20T10:00:30Z'},
            'suite_runs': {'run-intr-0001': interrupted_run},
            'active_experiment': {'candidate_id': cand['id'], 'run_ids': {'candidate_practice': 'run-intr-0001'}},
        }
        session_path.write_text(json.dumps(sess), encoding='utf-8')

        # Restart recovers interrupted run, restores baseline with matching SHA-256, and pauses.
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=FakeRunner(),
                                     clock=self.clock.monotonic, sleep_fn=lambda _: None)
        try:
            self.assertEqual(ctrl.session['phase'], 'paused')
            # Calling pause twice does not duplicate owner pause override.
            ctrl.pause()
            size_after_pause = self.store_path.stat().st_size
            evolution_recorder.record_auto_climb(self.home, ctrl.session, owner_action='pause')
            self.assertEqual(self.store_path.stat().st_size, size_after_pause)

            # Simulate resumed run succeeding on the same task IDs under a new run_id.
            resumed_run = {
                'schema': 'argos-auto-climb-suite-run/1',
                'integrity_scheme': 'sha256-unkeyed',
                'run_id': 'run-res-0002',
                'campaign_session_id': 'sess-ac-intr',
                'side': 'practice', 'label': 'attempt-2',
                'candidate_id': cand['id'], 'comparison_role': 'candidate_practice',
                'status': 'completed', 'started_at': '2026-12-20T10:05:00Z',
                'finished_at': '2026-12-20T10:06:00Z',
                'task_count': 2, 'completed_task_count': 2, 'task_ids': ['t1', 't2'],
                'items': [
                    {'task_id': 't1', 'passed': True, 'checks': {'exact_quote': True},
                     'answer_sha256': 'b' * 64, 'elapsed_seconds': 2.1, 'assistant_session_id': 's2'},
                    {'task_id': 't2', 'passed': True, 'checks': {'exact_quote': True},
                     'answer_sha256': 'c' * 64, 'elapsed_seconds': 2.4, 'assistant_session_id': 's3'},
                ],
            }
            ctrl.session['phase'] = 'retest'
            evolution_recorder.record_auto_climb(self.home, ctrl.session, owner_action='resume')
            ctrl._store_suite_run(resumed_run)
        finally:
            ctrl.close()

        events, _ = evolution.EventStore(self.store_path).read_all()
        exp_id = evolution_recorder._auto_climb_exp_id('sess-ac-intr', cand['id'])
        proj = evolution.project(events, experiment_id=exp_id)
        # Explicit proposed_by='Argos' is credited properly.
        self.assertEqual(proj['actors']['proposer'], 'Argos')
        # Interrupted attempt is preserved under superseded_cases and excluded from primary totals.
        self.assertEqual(len(proj['superseded_cases']), 1)
        self.assertEqual(proj['arms']['challenger']['attempts'], 2)
        self.assertEqual(proj['arms']['challenger']['passes'], 2)
        self.assertEqual(proj['arms']['challenger']['superseded'], 1)
        self.assertTrue(any(c['action'] == 'pause' and c['actor'] == 'Owner' for c in proj['controls']))
        self.assertTrue(any(c['action'] == 'resume' and c['actor'] == 'Owner' for c in proj['controls']))
        self.assertIs(proj['recovery']['restore_verified'], True)

    def test_auto_climb_unaffected_by_recorder_exception_and_no_private_text(self):
        ctrl = auto_climb.Controller(
            self.startup, home=self.home, runner=FakeRunner(mode='baseline'),
            clock=self.clock.monotonic, sleep_fn=lambda _: None,
            candidates=[auto_climb.INSTRUCTION_CANDIDATES[1]],
        )
        try:
            with patch.object(evolution.EventStore, 'append', side_effect=RuntimeError('boom')):
                ctrl.session = {
                    'schema': auto_climb.SCHEMA, 'session_id': 'sess-ac-fail-obs',
                    'created_at': '2026-12-20T10:00:00Z',
                    'approved_envelope': dict(auto_climb.DEFAULT_ENVELOPE),
                    'budgets_used': {'duration_seconds': 0, 'completed_experiments': 1,
                                     'model_downloads': 0, 'download_bytes': 0},
                    'active_model': {'model': 'test-model'},
                    'curriculum_version': auto_climb.FIRST_CURRICULUM,
                    'phase': 'assess', 'history': [], 'suite_runs': {},
                    'exposure_ledger': {'consumed_partitions': []},
                    'proposal': dict(auto_climb.INSTRUCTION_CANDIDATES[1]),
                }
                ctrl._save_session()
                ctrl.current_receipts = [{'question': 'SECRET_Q', 'reply': {'text': 'SECRET_REPLY'}}]
                base_res = ctrl._run_task_suite('baseline', ctrl.practice_tasks, 'practice',
                                                comparison_role='practice_baseline')
                ctrl.session['practice_baseline'] = base_res
                ctrl.session['practice_baseline_run_id'] = ctrl.latest_suite_run_id
                ctrl._execute_experiment(ctrl.session['proposal'], self.clock.monotonic())
                self.assertEqual(len(ctrl.session['history']), 1)
                self.assertEqual(ctrl.session['history'][0]['verdict'], 'restored')
        finally:
            ctrl.close()

        # Also ensure a normal recording never leaks current_receipts or raw AGENTS.md text.
        ctrl.session['current_receipts'] = [{'question': 'SECRET_Q', 'reply': {'text': 'SECRET_REPLY'}}]
        evolution_recorder.record_auto_climb(self.home, ctrl.session, history_item=ctrl.session['history'][0])
        raw = self.store_path.read_text(encoding='utf-8')
        for secret in ('SECRET_Q', 'SECRET_REPLY', 'Be concise and direct.', '<!-- argos-trial:'):
            self.assertNotIn(secret, raw)

    def test_auto_climb_owner_edit_conflict_emits_failed_restore(self):
        cand = auto_climb.INSTRUCTION_CANDIDATES[1]
        ctrl = auto_climb.Controller(
            self.startup, home=self.home, runner=FakeRunner(mode='baseline'),
            clock=self.clock.monotonic, sleep_fn=lambda _: None, candidates=[cand],
        )
        try:
            raw_after = assistant_trial.staged(self.original, cand['change_id'])
            owner_text = '# Owner edit preserved.\n'
            self.agents.write_bytes(owner_text.encode('utf-8'))
            ctrl.session = {
                'schema': auto_climb.SCHEMA, 'session_id': 'sess-ac-conflict',
                'created_at': '2026-12-20T10:00:00Z',
                'approved_envelope': dict(auto_climb.DEFAULT_ENVELOPE),
                'budgets_used': {'duration_seconds': 0, 'completed_experiments': 1,
                                 'model_downloads': 0, 'download_bytes': 0},
                'active_model': {'model': 'test-model'},
                'curriculum_version': auto_climb.FIRST_CURRICULUM,
                'phase': 'keep-or-restore', 'history': [], 'suite_runs': {},
                'proposal': dict(cand),
                'mutation': {'kind': 'instruction', 'raw_before': self.original,
                             'expected_after': raw_after, 'candidate_id': cand['id']},
            }
            ctrl._save_session()
            with self.assertRaises(assistant_trial.Refused):
                ctrl._restore_instruction(self.original, raw_after)
            self.assertEqual(self.agents.read_bytes().decode('utf-8'), owner_text)
        finally:
            ctrl.close()
        events, _ = evolution.EventStore(self.store_path).read_all()
        exp_id = evolution_recorder._auto_climb_exp_id('sess-ac-conflict', cand['id'])
        proj = evolution.project(events, experiment_id=exp_id)
        self.assertIs(proj['recovery']['restore_verified'], False)
        self.assertTrue(proj['recovery']['halted'])
        self.assertEqual(proj['state'], 'interrupted')
        self.assertEqual(proj['recovery']['baseline_hash_expected'], _sha256(self.original.encode('utf-8')))
        self.assertEqual(proj['recovery']['baseline_hash_actual'], _sha256(owner_text.encode('utf-8')))

    def _stop_during_change(self, original, current=None, restart=None):
        cand = auto_climb.INSTRUCTION_CANDIDATES[1]
        ctrl = auto_climb.Controller(
            self.startup, home=self.home, runner=FakeRunner(mode='baseline'),
            clock=self.clock.monotonic, sleep_fn=lambda _: None, candidates=[cand],
        )
        raw_after = assistant_trial.staged(original, cand['change_id'])
        self.agents.write_bytes((current or raw_after).encode('utf-8'))
        ctrl.session = {
            'schema': auto_climb.SCHEMA, 'session_id': 'sess-stop', 'created_at': '2026-12-20T10:00:00Z',
            'approved_envelope': dict(auto_climb.DEFAULT_ENVELOPE),
            'budgets_used': {'duration_seconds': 0, 'completed_experiments': 1,
                             'model_downloads': 0, 'download_bytes': 0},
            'active_model': {'model': 'test-model'}, 'curriculum_version': auto_climb.FIRST_CURRICULUM,
            'phase': 'running', 'history': [], 'suite_runs': {}, 'proposal': dict(cand),
            'mutation': {'kind': 'instruction', 'raw_before': original,
                         'expected_after': raw_after, 'candidate_id': cand['id']},
        }
        if restart:
            ctrl._restart_assistant = restart
        try:
            ctrl.stop()
            phase = ctrl.session['phase']
        finally:
            ctrl.close()
        events, _ = evolution.EventStore(self.store_path).read_all()
        return phase, evolution.project(events), [e['kind'] for e in events]

    def test_restored_file_with_failed_restart_still_shows_argos_is_blocked(self):
        def fail():
            raise TimeoutError('assistant did not restart')
        phase, view, kinds = self._stop_during_change(self.original, restart=fail)
        self.assertEqual(phase, 'blocked')
        self.assertEqual(kinds[-2:], ['restore_verified', 'session_blocked'])
        self.assertIn('needs the owner', json.dumps(view))

    def test_accepted_restore_with_other_line_endings_is_not_a_hard_stop(self):
        crlf = self.original.replace('\n', '\r\n')
        phase, view, kinds = self._stop_during_change(crlf, current=self.original)
        self.assertEqual(phase, 'stopped')
        self.assertIn('restore_unverified', kinds)
        self.assertIsNone(view['recovery']['restore_verified'])
        self.assertFalse(view['recovery']['halted'])

    def test_recording_does_not_reread_the_store_for_every_event(self):
        with patch.object(evolution.EventStore, 'read_all', autospec=True,
                          side_effect=evolution.EventStore.read_all) as reads:
            emitter = evolution_recorder._Emitter(self.home, 'exp-cost')
            for number in range(20):
                emitter.emit(f'event-{number}', 'running', 'running', 'note',
                             {'role': 'host', 'label': 'Host'}, {'summary': str(number)})
        self.assertEqual(emitter.appended, 20)
        self.assertEqual(reads.call_count, 1)

    def test_actor_attribution_never_credits_argos_for_engineer_or_owner(self):
        for label, expected_role in (
            ('coding agent', 'engineer'),
            ('Engineer (review fix)', 'engineer'),
            ('Owner', 'owner'),
            ('Independent reviewer', 'reviewer'),
            ('Argos', 'argos'),
            (None, 'host'),
        ):
            actor, _ = evolution_recorder._actor_from_proposed_by(label)
            self.assertEqual(actor['role'], expected_role, label)


if __name__ == '__main__':
    unittest.main()

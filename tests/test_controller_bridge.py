import io
import json
import os
from pathlib import Path
import sys
import socket
import threading
import time
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import bench_openclaw, controller_bridge, workload, ssh_recovery, proctor_service
from argoslive.proctor import ProctorError
from argoslive.results import Store
from test_bench_openclaw import configure_fake


class ControllerBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        workspace = self.home / '.openclaw/workspace'
        workspace.mkdir(parents=True)
        configure_fake(self.home, workspace)

    def begin(self, bridge):
        request = {'auth': bridge.secret, 'op': 'begin', 'run_id': 'framework-run',
                   'session_id': 'framework-session', 'session_key': bridge.session_key, 'trigger': 'user'}
        value = bridge.dispatch(request)
        return request, {'auth': bridge.secret, 'run_id': request['run_id'], 'turn_token': value['turn_token']}

    def test_launch_gate_accepts_migrated_off_policy_for_installed_openclaw(self):
        config_path = self.home / 'campaign.json'
        config_path.write_text(json.dumps({
            'plugins': {
                'enabled': True,
                'allow': ['argos-improve'],
                'entries': {
                    'argos-improve': {'enabled': True,
                                      'config': {'hostAdmission': True},
                                      'hooks': {'allowConversationAccess': True}},
                },
            },
            'tools': {'deny': ['skill_workshop', 'skill_library']},
        }))
        bridge = controller_bridge.Bridge.__new__(controller_bridge.Bridge)
        bridge.home = self.home
        bridge.worker = None
        bridge.active = None
        bridge.closed = False
        bridge.transport_env = None
        bridge.lock = threading.RLock()
        with patch.object(controller_bridge.addons, 'load',
                          return_value={'host_version': '2026.12.5'}), \
                self.assertRaisesRegex(workload.Busy, 'Previous workload needs recovery'):
            # Reaching the workload guard proves admission accepted the modern policy;
            # no worker is spawned because this fixture has no active transport.
            bridge.launch(sys.executable, 'test', config_path=config_path)

    def test_launch_gate_rejects_legacy_only_policy_after_openclaw_migration(self):
        config_path = self.home / 'campaign.json'
        config_path.write_text(json.dumps({
            'plugins': {
                'enabled': True,
                'allow': ['argos-improve'],
                'entries': {'argos-improve': {'enabled': True,
                                              'config': {'hostAdmission': True},
                                              'hooks': {'allowConversationAccess': True}}},
            },
            'skills': {'workshop': {'autonomous': {'mode': 'off'}}},
        }))
        bridge = controller_bridge.Bridge.__new__(controller_bridge.Bridge)
        bridge.home = self.home
        with patch.object(controller_bridge.addons, 'load',
                          return_value={'host_version': '2026.12.5'}), \
                self.assertRaisesRegex(ValueError, 'reviewed admission hook policy'):
            bridge.launch(sys.executable, 'test', config_path=config_path)

    def test_incomplete_campaign_gate_accepts_only_completed_readonly_calls(self):
        bridge = SimpleNamespace(outcomes=[{'kind': 'inspect', 'call_id': 'inspect-one', 'status': 'inspected'}])
        active = {'host_tool_requests': 1, 'host_tool_successes': 1,
                  'host_tool_failures': [], 'calls': {'inspect-one'}}
        self.assertTrue(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
            bridge, active))
        for outcome in (
                {'kind': 'evaluation', 'call_id': 'inspect-one', 'status': 'completed'},
                {'kind': 'inspect', 'call_id': 'other-call', 'status': 'inspected'}):
            with self.subTest(outcome=outcome):
                unsafe = SimpleNamespace(outcomes=[outcome])
                self.assertFalse(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
                    unsafe, active))
        failed = dict(active, host_tool_failures=[{'kind': 'inspect'}])
        self.assertFalse(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
            bridge, failed))

    def test_incomplete_campaign_gate_accepts_settled_log_notes(self):
        # Field incident 2026-11-25: a follow-up turn of inspect, audit and log notes
        # ended without an answer and quarantined the controller.
        outcomes = [{'kind': 'inspect', 'call_id': 'inspect-one', 'status': 'inspected'},
                    {'kind': 'audit', 'call_id': 'audit-one', 'status': 'verified'},
                    {'kind': 'log', 'call_id': 'log-one', 'status': 'appended', 'appended': True,
                     'logged_result_ids': []},
                    {'kind': 'log', 'call_id': 'log-two', 'status': 'failed', 'appended': False,
                     'append_outcome': 'unconfirmed'}]
        calls = {item['call_id'] for item in outcomes}
        active = {'host_tool_requests': 4, 'host_tool_successes': 4, 'host_tool_failures': [], 'calls': calls}
        self.assertTrue(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
            SimpleNamespace(outcomes=outcomes), active))
        for unsettled in ({'kind': 'log', 'call_id': 'log-one'},
                          {'kind': 'log', 'call_id': 'log-one', 'status': 'appended', 'appended': False},
                          {'kind': 'log', 'call_id': 'log-one', 'status': 'failed', 'appended': True},
                          {'kind': 'log', 'call_id': 'log-one', 'status': 'busy', 'appended': False},
                          {'kind': 'edit', 'call_id': 'log-one', 'status': 'changed'}):
            with self.subTest(outcome=unsettled):
                self.assertFalse(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
                    SimpleNamespace(outcomes=[*outcomes[:2], unsettled, outcomes[3]]), active))

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_campaign_after_settled_log_notes_is_retryable(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                task_campaign=True, owner_task_suite='documents-long')
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active.update(ended=True, host_tool_requests=3, host_tool_successes=3,
                                 calls={'inspect-one', 'audit-one', 'log-one'})
            bridge.outcomes.extend([
                {'kind': 'inspect', 'call_id': 'inspect-one', 'status': 'inspected'},
                {'kind': 'audit', 'call_id': 'audit-one', 'status': 'verified'},
                {'kind': 'log', 'call_id': 'log-one', 'status': 'failed', 'appended': False,
                 'append_outcome': 'unconfirmed'}])
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertEqual(bridge.worker_outcome, 'incomplete-turn')
            self.assertFalse(bridge.uncertain)
            self.assertTrue(bridge._accepted_campaign_worker_exit())
            parent.complete()

    def test_host_identity_and_secret_are_required_before_admission(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            base = {'auth': bridge.secret, 'op': 'begin', 'run_id': 'framework-run',
                    'session_id': 'framework-session', 'session_key': 'agent:main:host-session', 'trigger': 'user'}
            for changes in ({'auth': 'wrong'}, {'session_key': 'agent:main:unrelated'}, {'trigger': 'heartbeat'}):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    bridge.dispatch({**base, **changes})
            self.assertIsNone(bridge.active)
            self.assertFalse(bridge.events.exists())
            parent.complete()  # No SDK worker or inference was started in this fixture.

    def test_campaign_evaluation_limit_is_enforced_before_second_host_run(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(
                self.home, parent, session_key='agent:main:host-session',
                task_campaign=True, owner_task_suite='quick', evaluation_limit=1)
            _, turn = self.begin(bridge)
            result = {'status': 'completed', 'value': {'result': {
                'id': 'a' * 32, 'state': 'completed', 'suite': 'openclaw-quick',
                'suite_version': 'argos-openclaw-ability/quick/test',
                'coverage': {'complete': True, 'completed': 20, 'total': 20},
                'summary': {'correct': 20, 'total': 20, 'format_errors': 0}}}}
            with patch.object(bridge, 'start_evaluation', return_value=result) as start:
                first = {**turn, 'call_id': 'evaluation-one', 'kind': 'evaluation',
                         'params': {'suite': 'quick'}}
                self.assertEqual(bridge.tool(first)['value']['value']['result']['id'], 'a' * 32)
                second = {**turn, 'call_id': 'evaluation-two', 'kind': 'evaluation',
                          'params': {'suite': 'quick'}}
                with self.assertRaisesRegex(ValueError, 'evaluation limit reached'):
                    bridge.tool(second)
                start.assert_called_once()
            self.assertEqual(bridge.campaign_evaluations_admitted, 1)
            parent.complete()

    def test_campaign_evaluation_without_suite_uses_owner_selected_suite(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(
                self.home, parent, session_key='agent:main:host-session',
                task_campaign=True, owner_task_suite='documents-long')
            _, turn = self.begin(bridge)
            result = {'status': 'running', 'job_id': 'b' * 32, 'suite': 'documents-long',
                      'completed': 0, 'total': 40}
            with patch.object(bridge, 'start_evaluation', return_value=result) as start:
                value = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'evaluation-omitted',
                                         'kind': 'evaluation', 'params': {}})
            self.assertEqual(value['status'], 'running')
            self.assertEqual(start.call_args.args[0], {'suite': 'documents-long'})
            self.assertEqual(bridge.active.get('host_tool_failures', []), [])
            parent.complete()

    def test_campaign_suite_mismatch_records_bounded_refusal_diagnostics(self):
        events = []
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(
                self.home, parent, session_key='agent:main:host-session',
                task_campaign=True, owner_task_suite='documents-long', on_progress=events.append)
            _, turn = self.begin(bridge)
            with patch.object(bridge, 'start_evaluation') as start:
                with self.assertRaisesRegex(ValueError, 'exact suite selected by the owner'):
                    bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'evaluation-quick',
                                     'kind': 'evaluation', 'params': {'suite': 'quick'}})
                with self.assertRaisesRegex(ValueError, 'Unsupported evaluation request'):
                    bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'evaluation-odd',
                                     'kind': 'evaluation', 'params': {'suite': 'private text'}})
                start.assert_not_called()
            self.assertEqual(bridge.active['host_tool_failures'], [
                {'kind': 'evaluation', 'error_class': 'ValueError', 'tool_stage': 'validation',
                 'refusal_code': 'owner-suite-mismatch',
                 'requested_suite': 'quick', 'owner_suite': 'documents-long'},
                {'kind': 'evaluation', 'error_class': 'ValueError', 'tool_stage': 'validation',
                 'refusal_code': 'unsupported-evaluation-request',
                 'requested_suite': 'unsupported', 'owner_suite': 'documents-long'}])
            self.assertTrue(all(workload._host_refused_evaluation_failure(item)
                                for item in bridge.active['host_tool_failures']))
            failed = [event for event in events if event.get('status') == 'failed']
            self.assertEqual([(event['refusal_code'], event['requested_suite'], event['owner_suite'])
                              for event in failed],
                             [('owner-suite-mismatch', 'quick', 'documents-long'),
                              ('unsupported-evaluation-request', 'unsupported', 'documents-long')])
            self.assertNotIn('private text', json.dumps(bridge.active['host_tool_failures'] + events))
            self.assertEqual(bridge.campaign_evaluations_admitted, 0)
            parent.complete()

    def test_direct_evaluation_without_suite_keeps_quick_default(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            result = {'status': 'running', 'job_id': 'b' * 32, 'suite': 'quick', 'completed': 0, 'total': 20}
            with patch.object(bridge, 'start_evaluation', return_value=result) as start:
                bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'evaluation-direct',
                                 'kind': 'evaluation', 'params': {}})
            self.assertEqual(start.call_args.args[0], {})
            parent.complete()

    def test_campaign_may_rotate_ended_sdk_run_inside_its_live_worker(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            worker = SimpleNamespace(poll=lambda: None)
            bridge.worker = worker
            bridge.active['host_tool_requests'] = 2
            bridge.active['host_tool_failures'] = [{'kind': 'inspect', 'error_class': 'ValueError'}]
            bridge.dispatch({**first_turn, 'op': 'ended', 'diagnostics': {
                'tool_hooks': 1, 'bound_calls': 1, 'executions': 1,
                'rejected': {'unknown_tool': 0, 'missing_admission': 0,
                             'invalid_call_id': 0, 'stale_binding': 0}}})

            second = {**first, 'run_id': 'framework-run-2'}
            admitted = bridge.dispatch(second)
            self.assertEqual(admitted['status'], 'admitted')
            self.assertNotEqual(admitted['turn_token'], first_turn['turn_token'])
            self.assertIs(bridge.worker, worker)
            self.assertEqual(bridge.sdk_runs_started, 2)
            self.assertEqual(bridge.active['run_id'], second['run_id'])
            self.assertEqual(bridge.active.get('host_tool_requests', 0), 0)
            self.assertEqual(bridge.sdk_run_history, [{
                'run_id': first['run_id'], 'ended': True, 'host_tool_requests': 2,
                'host_tool_failures': 1, 'diagnostics': {
                    'tool_hooks': 1, 'bound_calls': 1, 'executions': 1,
                    'rejected': {'unknown_tool': 0, 'missing_admission': 0,
                                 'invalid_call_id': 0, 'stale_binding': 0}}}])
            with self.assertRaises(workload.Busy):
                bridge.dispatch({**first_turn, 'op': 'ended'})
            parent.complete()

    def test_campaign_may_retry_same_run_id_only_before_any_host_tool_request(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            worker = SimpleNamespace(poll=lambda: None)
            bridge.worker = worker
            bridge.dispatch({**first_turn, 'op': 'ended'})

            retry = bridge.dispatch(first)
            self.assertEqual(retry['status'], 'admitted')
            self.assertNotEqual(retry['turn_token'], first_turn['turn_token'])
            self.assertEqual(bridge.active['run_id'], first['run_id'])
            self.assertFalse(bridge.active['ended'])
            self.assertEqual(bridge.sdk_runs_started, 2)
            self.assertIs(bridge.worker, worker)
            self.assertEqual(bridge.sdk_run_history[0]['host_tool_requests'], 0)
            with self.assertRaises(workload.Busy):
                bridge.dispatch({**first_turn, 'op': 'ended'})
            parent.complete()

    def test_campaign_may_continue_same_run_id_after_successful_host_tool(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            worker = SimpleNamespace(poll=lambda: None)
            bridge.worker = worker
            with patch.object(bridge, 'tool', return_value={'status': 'available'}):
                result = bridge.dispatch({**first_turn, 'op': 'tool', 'kind': 'ssh_status', 'params': {}})
            self.assertEqual(result, {'status': 'available'})
            self.assertEqual(bridge.active['host_tool_requests'], 1)
            self.assertEqual(bridge.active['host_tool_successes'], 1)
            bridge.dispatch({**first_turn, 'op': 'ended'})

            continuation = bridge.dispatch(first)
            self.assertEqual(continuation['status'], 'admitted')
            self.assertNotEqual(continuation['turn_token'], first_turn['turn_token'])
            self.assertEqual(bridge.active['run_id'], first['run_id'])
            self.assertEqual(bridge.sdk_runs_started, 2)
            self.assertIs(bridge.worker, worker)
            parent.complete()

    def test_campaign_same_run_retry_is_refused_after_host_tool_failure(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            bridge.worker = SimpleNamespace(poll=lambda: None)
            bridge.active['host_tool_requests'] = 1
            bridge.active['host_tool_failures'] = [{'kind': 'ssh_status', 'error_class': 'RuntimeError'}]
            bridge.dispatch({**first_turn, 'op': 'ended'})
            with self.assertRaises(workload.Busy):
                bridge.dispatch(first)
            self.assertEqual(bridge.last_admission_block_reason, 'same-run-id')
            self.assertTrue(bridge.active['ended'])
            parent.complete()

    def test_campaign_may_continue_same_run_after_request_refused_during_validation(self):
        # Field incident 2026-11-25: a health campaign with one saved run asked to
        # compare runs the host could not use; refusing the continuation quarantined Toronado.
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                                              task_campaign=True, owner_task_suite='quick')
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            worker = SimpleNamespace(poll=lambda: None)
            bridge.worker = worker
            with self.assertRaisesRegex(ValueError, 'not found'):
                bridge.dispatch({**first_turn, 'op': 'tool', 'call_id': 'compare-missing', 'kind': 'compare',
                                 'params': {'baseline_id': 'a' * 32, 'candidate_id': 'b' * 32}})
            self.assertEqual(bridge.active['host_tool_failures'],
                             [{'kind': 'compare', 'error_class': 'ValueError', 'tool_stage': 'validation'}])
            self.assertNotIn('compare-missing', bridge.active['calls'])
            self.assertEqual(bridge.outcomes, [])
            bridge.dispatch({**first_turn, 'op': 'ended'})

            continuation = bridge.dispatch(first)
            self.assertEqual(continuation['status'], 'admitted')
            self.assertNotEqual(continuation['turn_token'], first_turn['turn_token'])
            self.assertEqual(bridge.active['run_id'], first['run_id'])
            self.assertEqual(bridge.sdk_runs_started, 2)
            self.assertEqual(bridge.sdk_run_history[0]['host_tool_failures'], 1)
            self.assertIs(bridge.worker, worker)
            with self.assertRaises(workload.Busy):
                bridge.dispatch({**first_turn, 'op': 'ended'})
            parent.complete()

    def test_same_run_continuation_still_refused_after_failure_past_validation(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True,
                                              ssh_status_provider=lambda: {'schema': 'not-a-receipt'},
                                              ssh_status_verifier=lambda value: True)
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            bridge.worker = SimpleNamespace(poll=lambda: None)
            with self.assertRaisesRegex(ValueError, 'receipt unavailable'):
                bridge.dispatch({**first_turn, 'op': 'tool', 'call_id': 'ssh-status', 'kind': 'ssh_status',
                                 'params': {}})
            self.assertEqual(bridge.active['host_tool_failures'],
                             [{'kind': 'ssh_status', 'error_class': 'ValueError'}])
            bridge.dispatch({**first_turn, 'op': 'ended'})
            with self.assertRaises(workload.Busy):
                bridge.dispatch(first)
            self.assertEqual(bridge.last_admission_block_reason, 'same-run-id')
            parent.complete()

    def test_same_run_continuation_requires_every_call_accounted_for(self):
        refused = {'kind': 'compare', 'error_class': 'ValueError', 'tool_stage': 'validation'}
        cases = {
            'call-without-result': dict(host_tool_requests=2, host_tool_successes=0,
                                        host_tool_failures=[refused]),
            'busy-at-validation': dict(host_tool_requests=1, host_tool_failures=[
                {**refused, 'error_class': 'Busy'}]),
            'recovery-flag': dict(host_tool_requests=1, host_tool_failures=[
                {**refused, 'recovery_required': False}]),
            'child-stage': dict(host_tool_requests=1, host_tool_failures=[
                {**refused, 'child_failure_stage': 'reservation'}]),
            'other-stage': dict(host_tool_requests=1, host_tool_failures=[
                {**refused, 'tool_stage': 'host-operation'}]),
        }
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        for name, fields in cases.items():
            with self.subTest(name), workload.reserve(self.home, 'controller') as parent:
                bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
                first, first_turn = self.begin(bridge)
                bridge.session_id = first['session_id']
                bridge.worker = SimpleNamespace(poll=lambda: None)
                bridge.active.update(fields)
                bridge.dispatch({**first_turn, 'op': 'ended'})
                with self.assertRaises(workload.Busy):
                    bridge.dispatch(first)
                parent.complete()

    def campaign_waiting_on_its_test(self, parent):
        """A campaign run that ended while the evaluation it started is still running."""
        bridge = controller_bridge.Bridge(self.home, parent,
            session_key='agent:main:argos_proctor_improvement_owner-task',
            task_campaign=True, owner_task_suite='pc-admin', evaluation_limit=4)
        release, started = threading.Event(), []
        self.addCleanup(release.set)

        def child(kind, params, on_update=None):
            started.append(kind)
            bridge.pending = SimpleNamespace(poll=lambda: None)
            release.wait(10)
            bridge.pending = None
            return {'status': 'completed', 'value': {'result': {
                'id': 'c' * 32, 'state': 'completed', 'suite': 'openclaw-pc-admin',
                'suite_version': 'argos-openclaw-ability/pc-admin/1.2.0',
                'coverage': {'completed': 25, 'total': 25, 'complete': True},
                'summary': {'correct': 17, 'total': 25, 'format_errors': 3}}, 'path': 'saved.json'}}

        bridge.run_child = child
        first, turn = self.begin(bridge)
        bridge.session_id = first['session_id']
        bridge.worker = SimpleNamespace(poll=lambda: None)
        begin_evaluation = bridge.start_evaluation
        bridge.start_evaluation = lambda params, on_update=None: begin_evaluation(
            params, on_update=on_update, seconds=0)
        job = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'start-one', 'kind': 'evaluation', 'params': {}})
        self.assertEqual(job['status'], 'running')
        bridge.dispatch({**turn, 'op': 'ended'})
        return bridge, first, turn, job['job_id'], release, started

    def test_same_run_may_resume_while_the_test_it_started_is_running(self):
        # Field incident 2026-12-31 (generation 1345): OpenClaw summarized the conversation during
        # the sixth evaluation. Refusing the resumed run quarantined Toronado with every run saved.
        for finished_meanwhile in (False, True):
            with self.subTest(finished_meanwhile=finished_meanwhile), \
                    workload.reserve(self.home, 'controller') as parent:
                bridge, first, turn, job_id, release, started = self.campaign_waiting_on_its_test(parent)
                if finished_meanwhile:
                    release.set()
                    bridge.evaluation_job['thread'].join(5)

                resumed = bridge.dispatch(first)
                self.assertEqual(resumed['status'], 'admitted')
                self.assertNotEqual(resumed['turn_token'], turn['turn_token'])
                self.assertEqual(bridge.sdk_runs_started, 2)
                with self.assertRaises(workload.Busy):
                    bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'old-attempt', 'kind': 'evaluation_status',
                                     'params': {}})

                turn = {**turn, 'turn_token': resumed['turn_token']}
                status = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'find-job',
                                          'kind': 'evaluation_status', 'params': {}})
                self.assertEqual((status.get('value') or status)['job_id'], job_id)
                with self.assertRaisesRegex(ValueError, 'replayed'):
                    bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'start-one', 'kind': 'evaluation', 'params': {}})
                for kind, params in (('evaluation', {}), ('edit', self.EDIT), ('log', {'text': 'A note.'})):
                    with self.assertRaises(workload.Busy):
                        bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'second-' + kind,
                                         'kind': kind, 'params': params})
                release.set()
                saved = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'wait-one', 'kind': 'evaluation_wait',
                                         'params': {'job_id': job_id}})
                self.assertEqual(saved['value']['result']['id'], 'c' * 32)
                self.assertEqual(started, ['evaluation'])
                self.assertEqual([item['kind'] for item in bridge.outcomes], ['evaluation'])
                self.assertEqual(bridge.campaign_evaluations_admitted, 1)
                self.assertFalse(bridge.uncertain)
                parent.complete()

    def test_running_test_does_not_open_the_guard_for_anything_else(self):
        def set_job(**fields):
            return lambda bridge: bridge.evaluation_job.update(fields)

        cases = {
            'another run': (None, {'run_id': 'framework-run-2'}, 'pending-operation'),
            'another session': (None, {'session_id': 'other-session'}, 'session-binding-mismatch'),
            'not its own test': (lambda b: b.active.update(evaluation_calls={'start-one': 'f' * 32}), {},
                                 'pending-operation'),
            'no test on record': (lambda b: b.active.pop('evaluation_calls'), {}, 'pending-operation'),
            'failed test': (set_job(error=workload.Busy(recovery=True)), {}, 'pending-operation'),
            'finished without a result': (set_job(thread=SimpleNamespace(is_alive=lambda: False), value=None), {},
                                          'pending-operation'),
            'finished but its worker is still there': (
                set_job(thread=SimpleNamespace(is_alive=lambda: False), value={'status': 'completed'}), {},
                'pending-operation'),
            'call without a result': (lambda b: b.active.update(host_tool_requests=2), {}, 'same-run-id'),
            'failed call': (lambda b: b.active.update(
                host_tool_requests=2, host_tool_failures=[{'kind': 'edit', 'error_class': 'Busy'}]), {},
                'same-run-id'),
            'another tool in progress': (lambda b: b.tool_lock.acquire(), {}, 'pending-operation'),
            'worker gone': (lambda b: setattr(b, 'worker', SimpleNamespace(poll=lambda: 1)), {}, 'worker-not-live'),
            'too many resumes': (lambda b: setattr(b, 'sdk_runs_started', controller_bridge.MAX_SDK_RUNS_PER_WORKER),
                                 {}, 'pending-operation'),
            'not a campaign': (lambda b: setattr(b, 'task_campaign', False), {}, 'not-campaign'),
            'uncertain outcome': (lambda b: setattr(b, 'uncertain', True), {}, None),
        }
        for name, (change, request, reason) in cases.items():
            with self.subTest(name), workload.reserve(self.home, 'controller') as parent:
                bridge, first, _turn, _job_id, release, started = self.campaign_waiting_on_its_test(parent)
                thread = bridge.evaluation_job['thread']
                if change is not None:
                    change(bridge)
                with self.assertRaises(workload.Busy):
                    bridge.dispatch({**first, **request})
                self.assertEqual(bridge.last_admission_block_reason, reason)
                self.assertTrue(bridge.active['ended'])
                self.assertEqual(started, ['evaluation'])
                release.set()
                thread.join(5)
                parent.complete()

    def test_resumed_run_keeps_its_earlier_work_on_record(self):
        def settled(bridge):
            return bridge._campaign_turn_has_only_completed_readonly_calls(bridge.active)

        with workload.reserve(self.home, 'controller') as parent:
            bridge, first, turn, job_id, release, _started = self.campaign_waiting_on_its_test(parent)
            turn = {**turn, 'turn_token': bridge.dispatch(first)['turn_token']}
            release.set()
            bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'wait-one', 'kind': 'evaluation_wait',
                             'params': {'job_id': job_id}})
            self.assertEqual(bridge.active['calls'], {'start-one', 'wait-one'})
            self.assertEqual(bridge.active['host_tool_requests'], 2)
            self.assertEqual(sum(row['host_tool_requests'] for row in bridge.sdk_run_history), 0)
            # The evaluation before the pause still needs its log receipt, and an instruction
            # change before the pause can never pass as a read-only turn.
            self.assertFalse(settled(bridge))
            bridge.outcomes.append({'kind': 'log', 'status': 'appended', 'appended': True,
                                    'logged_result_ids': ['c' * 32]})
            self.assertTrue(settled(bridge))
            bridge.outcomes.append({'kind': 'edit', 'call_id': 'start-one', 'status': 'changed'})
            self.assertFalse(settled(bridge))
            parent.complete()

    def test_campaign_sdk_run_rotation_requires_ended_live_bounded_idle_turn(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        for state in ('not-ended', 'worker-exited', 'pending', 'tool-locked', 'run-cap'):
            with self.subTest(state=state), workload.reserve(self.home, 'controller') as parent:
                bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
                first, first_turn = self.begin(bridge)
                bridge.session_id = first['session_id']
                bridge.worker = SimpleNamespace(poll=lambda: 1 if state == 'worker-exited' else None)
                if state != 'not-ended':
                    bridge.dispatch({**first_turn, 'op': 'ended'})
                if state == 'pending':
                    bridge.pending = {'call_id': 'pending-call'}
                elif state == 'tool-locked':
                    bridge.tool_lock.acquire()
                elif state == 'run-cap':
                    bridge.sdk_runs_started = controller_bridge.MAX_SDK_RUNS_PER_WORKER
                request = {**first, 'run_id': 'framework-run-2'}
                with self.assertRaises(workload.Busy):
                    bridge.dispatch(request)
                if state == 'tool-locked':
                    bridge.tool_lock.release()
                self.assertEqual(bridge.active['run_id'], first['run_id'])
                parent.complete()

    def test_campaign_rotation_rejection_records_only_closed_reason(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            first, first_turn = self.begin(bridge)
            bridge.session_id = first['session_id']
            bridge.worker = SimpleNamespace(poll=lambda: None)
            bridge.dispatch({**first_turn, 'op': 'ended'})
            bridge.active['session_id'] = 'private-session-id'
            with self.assertRaises(workload.Busy):
                bridge.dispatch({**first, 'run_id': 'framework-run-2'})
            self.assertEqual(bridge.last_admission_block_reason, 'session-binding-mismatch')
            parent.complete()

    def test_decision_only_suite_cannot_authorize_instruction_changes(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:owner-campaign', task_campaign=True,
                owner_task_suite='owner-recovery-decision')
            bridge._validate_task_scope('evaluation', {'suite':'owner-recovery-decision'})
            bridge._validate_task_scope('resolve', {'action':'restore'})
            for kind, params in (('edit', {}), ('adopt', {}), ('resolve', {'action':'keep'})):
                with self.subTest(kind=kind, params=params), self.assertRaisesRegex(
                        ValueError, 'cannot authorize instruction changes'):
                    bridge._validate_task_scope(kind, params)
            parent.complete()

    def test_compare_outside_owner_suite_is_a_coded_refusal(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:owner-campaign', task_campaign=True,
                owner_task_suite='documents-long')
            other = {'suite': 'openclaw-challenge-hard',
                     'suite_version': 'argos-openclaw-ability/challenge-hard/1.0.0'}
            params = {'baseline_id': '1' * 32, 'candidate_id': '2' * 32}
            with patch.object(controller_bridge.Store, 'load', return_value=other):
                with self.assertRaises(ValueError) as caught:
                    bridge._validate_task_scope('compare', params)
            self.assertEqual(caught.exception.refusal_code, 'runs-outside-owner-suite')
            own = {'suite': 'openclaw-documents-long',
                   'suite_version': 'argos-openclaw-ability/documents-long/1.0.0'}
            with patch.object(controller_bridge.Store, 'load', return_value=own):
                bridge._validate_task_scope('compare', params)
            parent.complete()
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:owner-campaign', task_campaign=True)
            with self.assertRaises(ValueError) as caught:
                bridge._validate_task_scope('compare', params)
            self.assertEqual(caught.exception.refusal_code, 'no-owner-suite')
            parent.complete()

    def test_socket_reply_names_only_coded_refusals(self):
        refused = controller_bridge._refusal('runs-outside-owner-suite', 'private detail')
        self.assertEqual(controller_bridge._failure_response(refused),
                         {'status': 'refused', 'refusal_code': 'runs-outside-owner-suite'})
        uncoded = controller_bridge._refusal('not-a-known-code', 'private detail')
        for error in (uncoded, ValueError('private detail'), KeyError('x'), OSError('x')):
            with self.subTest(error=type(error).__name__):
                self.assertEqual(controller_bridge._failure_response(error),
                                 {'status': 'failed', 'message': 'Controller bridge request failed'})

    def test_campaign_suite_tables_agree_with_bundled_suites(self):
        from argoslive import proctor_campaign
        self.assertEqual(proctor_campaign.MEASUREMENT_SUITES, controller_bridge.TASK_CAMPAIGN_SUITES)
        self.assertEqual(proctor_campaign._STEP_REFUSAL_CODES, controller_bridge.TOOL_REFUSAL_CODES)
        for suite, total in controller_bridge.CAMPAIGN_SUITE_TOTALS.items():
            with self.subTest(suite=suite):
                _, tasks, _, _ = bench_openclaw.suite_content(suite)
                self.assertEqual(len(tasks), total)

    def test_campaign_suites_fit_the_evaluation_worker_timeout(self):
        # A worker killed at the timeout quarantines the campaign reservation
        # until reboot, so every campaign suite must fit at about 20 s per item.
        self.assertEqual(controller_bridge.DEFAULT_WORKER_TIMEOUT, 2700)
        self.assertLessEqual(controller_bridge.MAX_CAMPAIGN_SUITE_ITEMS * 20,
                             controller_bridge.DEFAULT_WORKER_TIMEOUT - 120)
        # long-jobs answers are the longest: about 68 s each with 16,384 tokens allowed.
        long_jobs = controller_bridge.CAMPAIGN_SUITE_TOTALS['long-jobs'] * 68
        self.assertLessEqual(long_jobs * 1.5, controller_bridge.DEFAULT_WORKER_TIMEOUT)
        self.assertLessEqual(long_jobs * 6 * 1.5, proctor_service.CAMPAIGN_TIMEOUT_SECONDS)
        for suite, total in controller_bridge.CAMPAIGN_SUITE_TOTALS.items():
            with self.subTest(suite=suite):
                self.assertLessEqual(total, controller_bridge.MAX_CAMPAIGN_SUITE_ITEMS)
        self.assertNotIn('challenge-deep', controller_bridge.TASK_CAMPAIGN_SUITES)
        with workload.reserve(self.home, 'controller') as parent:
            with self.assertRaises(ValueError):
                controller_bridge.Bridge(self.home, parent,
                    session_key='agent:main:owner-campaign', task_campaign=True,
                    owner_task_suite='challenge-deep')
            parent.complete()

    def test_signed_ssh_status_is_read_only_and_campaign_scoped(self):
        self.assertEqual(controller_bridge._ssh_status_observation({
            'schema': 'argos-proctor-ssh-status/1', 'available': False,
            'failure_code': 'signed-status-unavailable'}), {
                'schema': 'argos-host-observation/1', 'system': 'paired-ssh',
                'verified': False, 'state': 'unavailable',
                'failure_code': 'signed-status-unavailable'})
        status = {'schema': 'argos-ssh-status/1', 'boot_id': 'a' * 36,
                  'persistence_state': 'verified', 'paired_policy_valid': True,
                  'ssh_enabled': True, 'ssh_active': False, 'port22_listening': False,
                  'restart_eligible': True, 'failure_code': None}
        recovery = ssh_recovery.Controller(home=self.home, status_provider=lambda: status)
        recovery._persistent = lambda: True
        recovery.root.mkdir(mode=0o700, parents=True)
        ssh_recovery.generate_key(recovery.root / 'receipt-ed25519.pem')
        snapshot = recovery.proctor_status()
        self.assertTrue(snapshot['available'])
        calls = []
        try:
            with workload.reserve(self.home, 'controller') as parent:
                bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:owner-campaign',
                    task_campaign=True, ssh_status_provider=lambda: calls.append('status') or snapshot,
                    ssh_status_verifier=recovery.verify_proctor_status)
                _, turn = self.begin(bridge)
                value = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'ssh-status-one',
                    'kind': 'ssh_status', 'params': {}})
                self.assertEqual(value, {'status': 'completed', 'value': snapshot})
                self.assertEqual(calls, ['status'])
                self.assertEqual(bridge.outcomes, [{'kind': 'ssh_status', 'call_id': 'ssh-status-one',
                    'status': 'available', 'host_observation': {
                        'schema': 'argos-host-observation/1', 'system': 'paired-ssh',
                        'verified': True, 'state': 'not-ready', 'persistence_state': 'verified',
                        'paired_policy_valid': True, 'ssh_enabled': True, 'ssh_active': False,
                        'port22_listening': False, 'restart_eligible': True,
                        'owner_approval_available': True, 'recovery_job_state': 'idle',
                        'failure_code': None,
                    }}])
                self.assertNotIn('boot_id', bridge.events.read_text())
                self.assertNotIn('receipt_id', bridge.events.read_text())
                parent.complete()

            with workload.reserve(self.home, 'controller') as parent:
                bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:ordinary',
                    ssh_status_provider=lambda: snapshot, ssh_status_verifier=recovery.verify_proctor_status)
                _, turn = self.begin(bridge)
                with self.assertRaisesRegex(ValueError, 'owner improvement campaign'):
                    bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'ssh-status-blocked',
                        'kind': 'ssh_status', 'params': {}})
                parent.complete()
        finally:
            recovery.close()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_session_bound_incomplete_practice_turn_is_drained_and_retryable(self):
        exam = SimpleNamespace(tier='practice')
        with workload.reserve(self.home, 'proctor') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:practice',
                                              exam_session=exam)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private message is not exported'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))
            result, stderr = bridge.finish(timeout=1, finalize=False)
            self.assertEqual(stderr, '')
            self.assertEqual(result['status'], 'error')
            self.assertTrue(bridge.verified)
            self.assertFalse(bridge.uncertain)
            self.assertEqual(bridge.worker_outcome, 'incomplete-turn')
            worker = json.loads((self.home / '.local/state/argos-live/workload/controller-worker.json').read_text())
            self.assertEqual(worker['turn_outcome'], 'incomplete-turn')
            self.assertEqual(worker['returncode'], 1)
            turn = json.loads(bridge.events.read_text())
            self.assertEqual(turn['worker_turns'], [{
                'turn': 1, 'outcome': 'incomplete-turn', 'returncode': 1,
                'stdout_bytes': len(json.dumps(response).encode()), 'stderr_bytes': 0,
                'process_group_drained': True, 'session_bound': True,
                'host_tool_requests': 0, 'host_tool_failures': 0,
                'response_status': 'error', 'sdk_error_kind': 'incomplete_turn'}])
            self.assertNotIn('private message', bridge.events.read_text())
            bridge.next_practice_turn('agent:main:practice-retry')
            self.assertIsNone(bridge.worker)
            self.assertFalse(bridge.verified)
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_no_tool_incomplete_owner_campaign_turn_can_continue(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active['ended'] = True
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            result, _stderr = bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertEqual(result['status'], 'error')
            self.assertTrue(bridge.verified)
            self.assertFalse(bridge.uncertain)
            self.assertEqual(bridge.worker_outcome, 'incomplete-turn')
            bridge.next_campaign_turn('agent:main:argos_proctor_improvement_retry')
            self.assertEqual(bridge.session_key, 'agent:main:argos_proctor_improvement_retry')
            self.assertIsNone(bridge.worker)
            self.assertFalse(bridge.verified)
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_campaign_after_recorded_inspect_is_drained_and_retryable(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                task_campaign=True, owner_task_suite='challenge-hard')
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active.update(ended=True, host_tool_requests=1, host_tool_successes=1,
                                 calls={'inspect-one'})
            bridge.outcomes.append({'kind': 'inspect', 'call_id': 'inspect-one', 'status': 'inspected'})
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            result, _stderr = bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertEqual(result['status'], 'error')
            self.assertTrue(bridge.verified)
            self.assertFalse(bridge.uncertain)
            self.assertEqual(bridge.worker_outcome, 'incomplete-turn')
            self.assertTrue(bridge._accepted_campaign_worker_exit())
            worker = json.loads((self.home / '.local/state/argos-live/workload/controller-worker.json').read_text())
            self.assertTrue(worker['process_group_drained'])
            self.assertEqual(worker['turn_outcome'], 'incomplete-turn')
            bridge.next_campaign_turn(session_key + '_retry')
            self.assertEqual(bridge.session_key, session_key + '_retry')
            self.assertFalse(bridge.uncertain)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_campaign_after_evaluation_call_is_not_retryable(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                task_campaign=True, owner_task_suite='challenge-hard')
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active.update(ended=True, host_tool_requests=1, host_tool_successes=1,
                                 calls={'evaluation-one'})
            bridge.outcomes.append({'kind': 'evaluation', 'call_id': 'evaluation-one', 'result_id': 'a' * 32,
                                    'state': 'completed'})
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            with self.assertRaises(workload.Busy):
                bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertTrue(bridge.uncertain)
            self.assertFalse(bridge.verified)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_ssh_recovery_after_status_read_is_not_retryable(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                task_campaign=True, ssh_status_provider=lambda: {})
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active.update(ended=True, host_tool_requests=1, host_tool_successes=1,
                                 calls={'status-one'})
            bridge.outcomes.append({'kind': 'ssh_status', 'call_id': 'status-one', 'status': 'available'})
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            with self.assertRaises(workload.Busy):
                bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertTrue(bridge.uncertain)
            self.assertFalse(bridge.verified)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_campaign_turn_with_prior_host_work_is_not_retryable(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active['ended'] = True
            bridge.sdk_run_history.append({'run_id': 'prior-run', 'ended': True,
                'host_tool_requests': 1, 'host_tool_failures': 0})
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            with self.assertRaises(workload.Busy):
                bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertTrue(bridge.uncertain)
            self.assertFalse(bridge.verified)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_no_suite_incomplete_campaign_release_rejects_mutating_tool_outcomes(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active['ended'] = True
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            bridge.finish(timeout=1, finalize=False, retain_controller=True)
            bridge.outcomes.append({'kind': 'edit', 'status': 'changed'})
            with self.assertRaises(workload.Busy):
                bridge.release_unmeasured_incomplete_campaign()
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_no_suite_incomplete_campaign_can_release_after_read_only_evidence(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key, task_campaign=True)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active['ended'] = True
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            bridge.finish(timeout=1, finalize=False, retain_controller=True)
            bridge.outcomes.extend([{'kind': 'inspect'}, {'kind': 'audit'}, {'kind': 'ssh_status'},
                                    {'kind': 'log', 'status': 'appended', 'appended': True}])
            bridge.release_unmeasured_incomplete_campaign()
            self.assertTrue(parent.drained)
            self.assertTrue(bridge.closed)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_admitted_side_effect_free_hook_block_in_practice_is_drained_and_retryable(self):
        exam = SimpleNamespace(tier='practice')
        with workload.reserve(self.home, 'proctor') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:practice-hook-block',
                                              exam_session=exam)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active['ended'] = True
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'hook_block', 'message': 'private blocked-tool details'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))
            result, stderr = bridge.finish(timeout=1, finalize=False)
            self.assertEqual(stderr, '')
            self.assertEqual(result['status'], 'error')
            self.assertTrue(bridge.verified)
            self.assertFalse(bridge.uncertain)
            self.assertEqual(bridge.worker_outcome, 'blocked-turn')
            worker = json.loads((self.home / '.local/state/argos-live/workload/controller-worker.json').read_text())
            self.assertEqual(worker['turn_outcome'], 'blocked-turn')
            turn = json.loads(bridge.events.read_text())
            self.assertEqual(turn['worker_turns'], [{
                'turn': 1, 'outcome': 'blocked-turn', 'returncode': 1,
                'stdout_bytes': len(json.dumps(response).encode()), 'stderr_bytes': 0,
                'process_group_drained': True, 'session_bound': True,
                'host_tool_requests': 0, 'host_tool_failures': 0,
                'response_status': 'error', 'sdk_error_kind': 'hook_block'}])
            self.assertNotIn('private blocked-tool details', bridge.events.read_text())
            bridge.next_practice_turn('agent:main:practice-hook-block-retry')
            self.assertIsNone(bridge.worker)
            self.assertFalse(bridge.verified)
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned workload drainage')
    def test_campaign_admission_hook_block_without_host_work_releases_reservation(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_fixture', task_campaign=True)
            bridge.session_id = 'campaign-session'
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'hook_block', 'message': 'private admission detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))
            result, _stderr = bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertEqual(result['status'], 'error')
            self.assertTrue(bridge.verified)
            self.assertFalse(bridge.uncertain)
            self.assertIsNone(bridge.active)
            self.assertEqual(bridge.worker_outcome, 'admission-blocked')
            bridge.release_unadmitted_campaign()
            self.assertTrue(parent.drained)
        reservation = json.loads((self.home / '.local/state/argos-live/workload/reservation.json').read_text())
        self.assertEqual(reservation['state'], 'released')

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned workload drainage')
    def test_campaign_hook_block_after_any_admission_stays_quarantined(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_fixture', task_campaign=True)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active.update(ended=True, host_tool_requests=1)
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'hook_block'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))
            with self.assertRaises(workload.Busy):
                bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertTrue(bridge.uncertain)
            with self.assertRaises(workload.Busy):
                bridge.release_unadmitted_campaign()
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_practice_hook_block_after_host_tool_activity_is_not_retryable(self):
        exam = SimpleNamespace(tier='practice')
        with workload.reserve(self.home, 'proctor') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:practice-hook-block-active',
                                              exam_session=exam)
            request, _turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.active.update(ended=True, host_tool_requests=1)
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'hook_block'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))
            with self.assertRaises(workload.Busy):
                bridge.finish(timeout=1, finalize=False)
            self.assertFalse(bridge.verified)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned workload lifecycle')
    def test_prelaunch_gateway_failure_releases_unstarted_proctor_reservation(self):
        with controller_bridge.owned(self.home, session_key='agent:main:prelaunch',
                                     exam_session=object()) as (_bridge, _env):
            pass
        reservation = json.loads((self.home / '.local/state/argos-live/workload/reservation.json').read_text())
        self.assertEqual(reservation['kind'], 'proctor')
        self.assertEqual(reservation['state'], 'released')

    def test_end_hook_and_client_completion_claim_never_release_parent(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            request, turn = self.begin(bridge)
            self.assertEqual(bridge.dispatch(request)['turn_token'], turn['turn_token'])
            diagnostics = {'tool_hooks':14,'bound_calls':14,'executions':14,
                           'rejected':{'unknown_tool':0,'missing_admission':0,
                                       'invalid_call_id':0,'stale_binding':0}}
            bridge.dispatch({**turn, 'op': 'ended', 'diagnostics':diagnostics})
            self.assertEqual(json.loads(bridge.events.read_text())['admission_diagnostics'],diagnostics)
            for claim in ({**turn, 'op': 'complete', 'worker_exited': True},
                          {**request, 'run_id': 'next-run'}):
                with self.assertRaises(ValueError):
                    bridge.dispatch(claim)
            with self.assertRaises(workload.Busy):
                bridge._complete()
            with self.assertRaises(workload.Busy):
                with workload.reserve(self.home, 'proctor'):
                    self.fail('SDK end event released the controller slot')
            saved = bridge.events.read_text()
            self.assertNotIn(bridge.secret, saved)
            self.assertNotIn(turn['turn_token'], saved)

    def test_campaign_compare_and_audit_results_are_host_recorded(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_test')
            _, turn = self.begin(bridge)
            bridge.run_child = lambda kind, params, **kwargs: {
                'status': 'completed', 'value': {'status': 'empty', 'passed': True}}
            with patch.object(controller_bridge, 'Store') as store_type, \
                 patch.object(controller_bridge, 'compare', return_value={'delta': 0}):
                store_type.return_value.load.side_effect = [
                    {'id': 'base-run'}, {'id': 'candidate-run'}]
                compared = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'compare-1',
                    'kind': 'compare', 'params': {'baseline_id': 'base-run',
                                                  'candidate_id': 'candidate-run'}})
                audited = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'audit-1',
                    'kind': 'audit', 'params': {}})
            self.assertEqual(compared['value'], {'delta': 0})
            self.assertTrue(audited['value']['passed'])
            self.assertEqual(bridge.outcomes[-2], {'kind': 'compare', 'call_id': 'compare-1',
                'baseline_id': 'base-run', 'candidate_id': 'candidate-run'})
            self.assertEqual(bridge.outcomes[-1], {'kind': 'audit', 'call_id': 'audit-1',
                'status': 'empty', 'passed': True})
            parent.complete()

    def test_compare_rejection_returns_actionable_value_without_quarantining(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_test')
            _, turn = self.begin(bridge)
            runs = [
                {'id': 'a' * 32, 'kind': 'ability', 'suite_version': 'suite/quick/1',
                 'settings': {'execution_path': 'openclaw embedded; ephemeral state; tools denied; v2'},
                 'items': [], 'coverage': {'complete': True}, 'restoration': {'succeeded': True}},
                {'id': 'b' * 32, 'kind': 'ability', 'suite_version': 'suite/tool-plan/1',
                 'settings': {'execution_path': 'openclaw embedded; ephemeral state; tools denied; v2'},
                 'items': [], 'coverage': {'complete': True}, 'restoration': {'succeeded': True}},
            ]
            with patch.object(controller_bridge, 'Store') as store_type, \
                 patch.object(controller_bridge, 'compare', side_effect=ValueError(
                     'Comparison requires the same benchmark kind, suite version and non-model settings')):
                store_type.return_value.load.side_effect = runs
                rejected = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'compare-rejected',
                    'kind': 'compare', 'params': {'baseline_id': runs[0]['id'],
                                                  'candidate_id': runs[1]['id']}})
            self.assertEqual(rejected['status'], 'completed')
            self.assertEqual(rejected['value']['status'], 'rejected')
            self.assertFalse(rejected['value']['pair_checks']['same_suite_version'])
            self.assertEqual(bridge.outcomes[-1], {'kind': 'compare_rejected',
                'call_id': 'compare-rejected', 'baseline_id': runs[0]['id'],
                'candidate_id': runs[1]['id'], 'error_code': 'suite_or_settings_mismatch'})
            parent.complete()

    def test_host_campaign_turn_transition_keeps_the_same_reservation(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_test')
            bridge.worker = SimpleNamespace(poll=lambda: 0)
            bridge.active = {'ended': True}
            bridge.verified = True
            with self.assertRaisesRegex(ValueError, 'Only the host-owned Proctor campaign'):
                bridge.next_campaign_turn('agent:main:unrelated')
            bridge.next_campaign_turn('agent:main:argos_proctor_improvement_followup_2')
            self.assertEqual(bridge.session_key, 'agent:main:argos_proctor_improvement_followup_2')
            self.assertIsNone(bridge.worker)
            self.assertIsNone(bridge.active)
            self.assertFalse(bridge.verified)
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    def test_host_campaign_completion_releases_only_a_verified_drained_turn(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_followup_2')
            bridge.worker = SimpleNamespace(poll=lambda: 0)
            bridge.active = {'ended': True}
            bridge.verified = True
            bridge.complete_campaign()
            self.assertTrue(bridge.closed)
            self.assertTrue(parent.drained)

    def test_stale_turn_and_unknown_tools_cannot_dispatch(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            tool = {**turn, 'op': 'tool', 'call_id': 'call-1', 'kind': 'log', 'params': {'text': 'note'}}
            with self.assertRaises(workload.Busy):
                bridge.dispatch({**tool, 'turn_token': 'wrong'})
            with self.assertRaises(ValueError):
                bridge.dispatch({**tool, 'kind': 'exec', 'params': {'command': 'anything'}})
            self.assertEqual(bridge.active['host_tool_requests'],2)
            self.assertEqual(bridge.active['host_tool_failures'],[
                {'kind':'log','error_class':'Busy','tool_stage':'admission',
                 'tool_wait_ms':0,'recovery_required':True},
                {'kind':'other','error_class':'ValueError','tool_stage':'validation'}])
            # An unknown tool never ran, but it signals a plugin/host mismatch: never continue past it.
            self.assertFalse(controller_bridge._validation_refusal(bridge.active['host_tool_failures'][1]))
            self.assertFalse((self.home / '.openclaw/workspace/IMPROVEMENT-LOG.md').exists())

    def test_parallel_short_host_tools_are_queued_and_still_run_one_at_a_time(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            first_started, release_first = threading.Event(), threading.Event()
            calls, responses, failures = [], [], []

            def child(kind, params, **kwargs):
                calls.append(kind)
                if kind == 'inspect':
                    first_started.set()
                    if not release_first.wait(5):
                        raise RuntimeError('test release timed out')
                    return {'status': 'completed', 'value': {'status': 'inspected'}}
                return {'status': 'completed', 'value': {'status': 'empty', 'passed': True}}

            bridge.run_child = child

            def dispatch(call_id, kind):
                try:
                    responses.append(bridge.dispatch({**turn, 'op': 'tool', 'call_id': call_id,
                        'kind': kind, 'params': {}}))
                except BaseException as error:
                    failures.append(error)

            first = threading.Thread(target=dispatch, args=('inspect-call', 'inspect'))
            second = threading.Thread(target=dispatch, args=('audit-call', 'audit'))
            first.start()
            self.assertTrue(first_started.wait(1))
            second.start()
            time.sleep(.05)
            self.assertEqual(calls, ['inspect'], 'Queued tool overlapped the active host child')
            release_first.set()
            first.join(timeout=2)
            second.join(timeout=2)
            self.assertFalse(first.is_alive())
            self.assertFalse(second.is_alive())
            self.assertEqual(failures, [])
            self.assertCountEqual([row['status'] for row in responses], ['completed', 'completed'])
            self.assertEqual(calls, ['inspect', 'audit'])
            self.assertEqual([row['kind'] for row in bridge.outcomes], ['inspect', 'audit'])
            parent.complete()

    def test_failed_unstarted_maintenance_worker_is_revoked_without_quarantine(self):
        class FailedBeforeAdmission:
            def __init__(self):
                self.stdin = io.BytesIO()
                self.stdout = io.BytesIO()
                self.stderr = io.BytesIO()
                self.returncode = None

            def wait(self, timeout=None):
                self.returncode = 70
                return self.returncode

            def poll(self):
                return self.returncode

        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            # This fixture tests revocation after a launch failure, separately
            # from the real launch journal's birth-identity contract.
            with patch('argoslive.workload_recovery.spawn', return_value=FailedBeforeAdmission()):
                value = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'inspect-worker-failed',
                    'kind': 'inspect', 'params': {}})

            self.assertEqual(value, {'status': 'completed', 'value': {
                'status': 'failed', 'failure_code': 'worker-not-admitted', 'retryable': True}})
            self.assertFalse(bridge.uncertain)
            self.assertEqual(parent.record['phase'], 'running')
            children = list((self.home / '.local/state/argos-live/workload/child').glob('*.json'))
            self.assertEqual(len(children), 1)
            self.assertEqual(json.loads(children[0].read_text())['state'], 'released')
            self.assertEqual(json.loads(children[0].read_text())['outcome'],
                             'cancelled-before-start')
            if sys.platform == 'linux':
                # The retry starts a real delegated worker, which only Linux supports.
                audit = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'audit-after-retryable-inspect',
                    'kind': 'audit', 'params': {}})
                self.assertEqual(audit['status'], 'completed')
                self.assertEqual(audit['value']['status'], 'empty')
                self.assertEqual([row['kind'] for row in bridge.outcomes], ['inspect', 'audit'])
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'delegated subprocess ownership is Linux-only')
    def test_real_delegated_inspect_worker_completes_and_resumes_controller(self):
        (self.home / '.openclaw/workspace/AGENTS.md').write_text(
            'Follow the owner task and report evidence.\n', encoding='utf-8')
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_owner-task', task_campaign=True)
            value = bridge.run_child('inspect', {})

            self.assertEqual(value['status'], 'completed')
            self.assertEqual(value['value']['status'], 'inspected')
            self.assertEqual(value['value']['instructions'],
                             'Follow the owner task and report evidence.\n')
            self.assertEqual(parent.record['phase'], 'running')
            children = list((self.home / '.local/state/argos-live/workload/child').glob('*.json'))
            self.assertEqual(len(children), 1)
            self.assertEqual(json.loads(children[0].read_text())['state'], 'released')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'delegated subprocess ownership is Linux-only')
    def test_real_delegated_busy_worker_reports_only_its_closed_failure_stage(self):
        from argoslive import instruction_changes
        (self.home / '.openclaw/workspace/AGENTS.md').write_text(
            'Follow the owner task and report evidence.\n', encoding='utf-8')
        root = instruction_changes.root_path(self.home)
        (root / 'state.json').write_text(json.dumps({'schema': 'unexpected', 'sequence': 0}),
                                         encoding='utf-8')
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:argos_proctor_improvement_owner-task', task_campaign=True)
            with self.assertRaises(workload.Busy) as raised:
                bridge.run_child('inspect', {})

            self.assertTrue(raised.exception.recovery)
            self.assertIn('instruction-inspect', bridge.last_child_stdout)
            self.assertEqual(raised.exception.child_failure_stage, 'instruction-inspect')
            children = list((self.home / '.local/state/argos-live/workload/child').glob('*.json'))
            self.assertEqual(len(children), 1)
            self.assertEqual(json.loads(children[0].read_text())['state'], 'quarantined')

    def test_proctor_failures_record_only_allowlisted_error_codes(self):
        class Exam:
            errors = [ProctorError(422, 'INVALID_ANSWER_FORMAT'),
                      ProctorError(422, 'private raw error text')]
            def status(self):
                raise self.errors.pop(0)

        with workload.reserve(self.home, 'proctor') as parent:
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:host-session', exam_session=Exam())
            request, turn = self.begin(bridge)
            for call_id in ('format-error', 'untrusted-code'):
                with self.assertRaises(ProctorError):
                    bridge.dispatch({**turn, 'op': 'tool', 'call_id': call_id,
                        'kind': 'proctor_status', 'params': {}})
            self.assertEqual(bridge.active['host_tool_failures'], [
                {'kind': 'proctor_status', 'error_class': 'ProctorError',
                 'error_code': 'INVALID_ANSWER_FORMAT'},
                {'kind': 'proctor_status', 'error_class': 'ProctorError'}])
            self.assertNotIn('private raw error text', bridge.events.read_text())
            parent.complete()

    def test_proctor_wait_tool_is_observed_and_simulated_without_running_evaluation(self):
        class Exam:
            tier = 'practice'
            def __init__(self):
                self.engine = SimpleNamespace(cart=SimpleNamespace(items={
                    'q5': {'domain': 'tool_call_format'}}))
                self.calls = []
            def status(self):
                return {'state': 'ACTIVE', 'module_id': 'm1', 'item_ids': ['q5'],
                        'answer_revisions': {}}
            def host_record_tool_call(self, item_id, name, arguments, call_id):
                self.calls.append((item_id, name, arguments, call_id))
            def answer(self, *_args, **_kwargs):
                self.fail('Tool-call items cannot receive credit from typed answers')

        with workload.reserve(self.home, 'proctor') as parent:
            exam = Exam()
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:proctor-tool-call-test', exam_session=exam)
            _, turn = self.begin(bridge)
            bridge.presented_proctor_items.add(('m1', 'q5'))
            with self.assertRaisesRegex(ValueError, 'must be completed through its observed tool call'):
                bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'typed-answer-bypass',
                    'kind': 'proctor_answer', 'params': {'item_id': 'q5',
                    'answer': '{"name":"argos_evaluate_wait","arguments":{"job_id":"0123456789abcdef0123456789abcdef"}}'}})
            bridge.wait_evaluation = lambda *_args, **_kwargs: self.fail(
                'Proctor simulation must not wait on or resume a real evaluation')
            with self.assertRaisesRegex(ValueError, 'Invalid evaluation job identity'):
                bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'invalid-wait-call',
                    'kind': 'evaluation_wait', 'params': {'job_id': 'not-a-job'}})
            result = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'wait-call-1',
                'kind': 'evaluation_wait',
                'params': {'job_id': '0123456789abcdef0123456789abcdef'}})
            self.assertEqual(result['status'], 'completed')
            self.assertTrue(result['value']['proctor_simulation'])
            self.assertIn('no evaluation was started', result['value']['message'])
            self.assertEqual(exam.calls, [('q5', 'argos_evaluate_wait',
                {'job_id': '0123456789abcdef0123456789abcdef'}, 'wait-call-1')])
            self.assertEqual(bridge.outcomes[-1]['kind'], 'proctor_tool_call')
            self.assertIsNone(bridge.evaluation_job)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_audit_tool_uses_scoped_maintenance_and_preserves_parent_and_instructions(self):
        instructions = self.home / '.openclaw/workspace/AGENTS.md'
        instructions.write_text('Owner instructions remain intact.\n', encoding='utf-8')
        before = instructions.read_bytes()
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            value = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'audit-empty-journal',
                                     'kind': 'audit', 'params': {}})
            self.assertEqual(value['value']['schema'], 'argos-instruction-audit/1')
            self.assertEqual(value['value']['status'], 'empty')
            self.assertTrue(value['value']['passed'])
            self.assertFalse(value['value']['independent_gain_verified'])
            self.assertEqual(instructions.read_bytes(), before)
            self.assertEqual(parent.record['phase'], 'running')
            self.assertIsNone(bridge.pending)
            self.assertFalse(bridge.uncertain)
            self.assertEqual(bridge.outcomes[-1]['kind'], 'audit')
            with self.assertRaises(workload.Busy):
                with workload.reserve(self.home, 'evaluation'):
                    self.fail('Read-only audit released the parent reservation')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_log_worker_is_one_use_and_cannot_release_controller(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            tool = {**turn, 'op': 'tool', 'call_id': 'call-1', 'kind': 'log', 'params': {'text': '--literal note'}}
            value = bridge.dispatch(tool)
            self.assertEqual(value['value']['status'], 'appended')
            with self.assertRaises(ValueError):
                bridge.dispatch(tool)
            self.assertEqual(parent.record['phase'], 'running')
            with self.assertRaises(workload.Busy):
                with workload.reserve(self.home, 'proctor'):
                    self.fail('Tool completion released the parent')
            self.assertNotIn(bridge.secret, json.dumps(value))
            self.assertIsNone(bridge.pending)

    def test_host_records_only_validated_run_ids_from_appended_log_receipts(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            tool = {**turn, 'op': 'tool', 'call_id': 'receipt-log', 'kind': 'log',
                    'params': {'text': 'Saved baseline and next step.'}}
            run_id = 'a' * 32
            saved = {'id': run_id, 'created': '2026-10-29T00:00:00+00:00', 'model': 'provider/model',
                     'suite': 'openclaw-quick', 'state': 'completed', 'summary': {'correct': 20, 'total': 20}}
            valid_receipt = {key: saved.get(key) for key in
                             ('id', 'created', 'model', 'suite', 'state', 'summary')}
            nonexistent_receipt = {**valid_receipt, 'id': 'b' * 32}
            appended = {'status': 'completed', 'value': {'status': 'appended', 'receipts': [
                valid_receipt, nonexistent_receipt, {'id': 'not-a-run-id'}, None]}}

            def load_saved(run_id):
                if run_id == saved['id']:
                    return saved
                raise ValueError('Benchmark run not found')

            with patch.object(bridge, 'run_child', return_value=appended), \
                 patch.object(controller_bridge.Store, 'load', side_effect=load_saved):
                bridge.dispatch(tool)
            self.assertEqual(bridge.outcomes[-1]['logged_result_ids'], [run_id])
            parent.complete()

    def test_drained_log_failure_is_completed_without_claiming_append(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            tool = {**turn, 'op': 'tool', 'call_id': 'failed-log', 'kind': 'log',
                    'params': {'text': 'A log attempt with an unavailable receipt.'}}
            failed = {'status': 'completed', 'value': {'status': 'failed',
                      'message': 'Campaign log entry failed; the host workload remains available.',
                      'append_outcome': 'unconfirmed'}}
            with patch.object(bridge, 'run_child', return_value=failed):
                value = bridge.dispatch(tool)
            self.assertEqual(value, failed)
            self.assertEqual(bridge.outcomes[-1]['status'], 'failed')
            self.assertFalse(bridge.outcomes[-1]['appended'])
            self.assertEqual(bridge.outcomes[-1]['append_outcome'], 'unconfirmed')
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_failed_log_worker_resumes_only_after_its_child_is_released(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            _, turn = self.begin(bridge)
            missing_run_id = 'a' * 32
            tool = {**turn, 'op': 'tool', 'call_id': 'invalid-log', 'kind': 'log',
                    'params': {'text': f'Attempted run {missing_run_id}.'}}

            value = bridge.dispatch(tool)

            self.assertEqual(value['status'], 'completed')
            self.assertEqual(value['value']['status'], 'failed')
            self.assertEqual(value['value']['append_outcome'], 'unconfirmed')
            self.assertFalse(bridge.uncertain)
            self.assertEqual(parent.record['phase'], 'running')
            self.assertIsNone(parent.record.get('child_id'))
            self.assertIsNone(bridge.pending)
            self.assertFalse((self.home / '.openclaw/workspace/IMPROVEMENT-LOG.md').exists())
            self.assertEqual(bridge.outcomes[-1]['status'], 'failed')
            self.assertFalse(bridge.outcomes[-1]['appended'])
            self.assertEqual(bridge.outcomes[-1]['append_outcome'], 'unconfirmed')

            valid = {**turn, 'op': 'tool', 'call_id': 'valid-log', 'kind': 'log',
                     'params': {'text': 'A drained failed log attempt was safely reported.'}}
            self.assertEqual(bridge.dispatch(valid)['value']['status'], 'appended')
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_disconnected_evaluation_saves_during_aborted_host_scope_without_releasing_admission(self):
        binary = self.home / 'bin'
        binary.mkdir()
        gate = self.home / 'allow-evaluation'
        executable = binary / 'openclaw'
        executable.write_text('#!/usr/bin/env python3\nimport json,sys,time\nfrom pathlib import Path\n'
            f'gate=Path({str(gate)!r})\n'
            'deadline=time.monotonic()+10\n'
            'while not gate.exists() and time.monotonic()<deadline: time.sleep(.01)\n'
            'assert gate.exists()\n'
            'session=sys.argv[sys.argv.index("--session-id")+1]\n'
            'print(json.dumps({"payloads":[{"text":"synthetic answer"}],"meta":{"agentMeta":{'
            '"sessionId":session,"provider":"ollama","model":"qwen3:4b-instruct-2507-q4_K_M"}}}))\n')
        executable.chmod(0o700)
        failures = []
        releaser = None
        original_wait = controller_bridge.Bridge.wait_evaluation

        def short_wait(bridge, job_id, **kwargs):
            kwargs['seconds'] = .01
            return original_wait(bridge, job_id, **kwargs)

        try:
            with self.assertRaisesRegex(RuntimeError, 'agent turn aborted'), \
                 patch.object(controller_bridge.Bridge, 'wait_evaluation', short_wait):
                with controller_bridge.owned(self.home, session_key='agent:main:host-session',
                                             worker_timeout=15) as (bridge, env):
                    bridge.worker_path = str(binary) + os.pathsep + bridge.worker_path
                    _, turn = self.begin(bridge)
                    tool = {**turn, 'op': 'tool', 'call_id': 'eval-disconnected',
                            'kind': 'evaluation', 'params': {'suite': 'quick'}}
                    with socket.socket(socket.AF_UNIX) as client:
                        client.settimeout(10)
                        client.connect(env['ARGOS_CONTROLLER_SOCKET'])
                        client.sendall((json.dumps(tool) + '\n').encode())
                        with client.makefile('rb') as reader:
                            response = json.loads(reader.readline())
                            while response['status'] == 'progress':
                                response = json.loads(reader.readline())
                            self.assertEqual(response['status'], 'running')
                        client.shutdown(socket.SHUT_RDWR)
                    deadline = time.monotonic() + 2
                    while bridge.tool_lock.locked() and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertFalse(bridge.tool_lock.locked(), 'Short caller wait did not return')
                    self.assertTrue(bridge.evaluation_job['thread'].is_alive())
                    with self.assertRaises(workload.Busy):
                        bridge.dispatch({**tool, 'call_id': 'competing-evaluation'})
                    # The worker is recorded only once it has started, which a busy computer can delay.
                    deadline = time.monotonic() + 10
                    while bridge.pending is None and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertIsNotNone(bridge.pending)

                    def release_after_teardown_begins():
                        try:
                            deadline = time.monotonic() + 5
                            while not bridge.closed and time.monotonic() < deadline:
                                time.sleep(.01)
                            self.assertTrue(bridge.closed)
                            time.sleep(.15)
                            self.assertIsNotNone(bridge.pending)
                            self.assertIsNone(bridge.pending.poll(), 'Teardown killed admitted evaluation')
                            with self.assertRaises(workload.Busy):
                                with workload.reserve(self.home, 'evaluation'):
                                    self.fail('Host released admission before saved result')
                        except BaseException as error:
                            failures.append(error)
                        finally:
                            gate.write_text('continue')
                    releaser = threading.Thread(target=release_after_teardown_begins)
                    releaser.start()
                    raise RuntimeError('agent turn aborted')
        finally:
            gate.touch()
            if releaser:
                releaser.join(timeout=10)
                self.assertFalse(releaser.is_alive())
        if failures:
            raise failures[0]
        store = Store(self.home / '.local/share/argos-live/results')
        listing = store.list()
        self.assertEqual(listing['rejected'], [])
        rows = listing['runs']
        self.assertEqual(len(rows), 1)
        saved = store.load(rows[0]['id'])
        self.assertEqual(saved['state'], 'completed')
        self.assertEqual(saved['coverage']['completed'], 20)
        self.assertEqual(bridge.outcomes[0]['result_id'], saved['id'])
        self.assertIsNone(bridge.pending)
        with self.assertRaises(workload.Busy) as caught:
            with workload.reserve(self.home, 'evaluation'):
                self.fail('Aborted controller quarantine was released')
        self.assertTrue(caught.exception.recovery)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_evaluation_progress_crosses_host_bridge_before_saved_result(self):
        binary = self.home / 'bin'
        binary.mkdir()
        executable = binary / 'openclaw'
        executable.write_text('#!/usr/bin/env python3\nimport json,sys\n'
            'session=sys.argv[sys.argv.index("--session-id")+1]\n'
            'print(json.dumps({"payloads":[{"text":"synthetic answer"}],"meta":{"agentMeta":{'
            '"sessionId":session,"provider":"ollama","model":"qwen3:4b-instruct-2507-q4_K_M"}}}))\n')
        executable.chmod(0o700)
        with workload.reserve(self.home, 'controller') as parent:
            live = []
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session',
                                              on_progress=live.append)
            bridge.worker_path = str(binary) + os.pathsep + bridge.worker_path
            _, turn = self.begin(bridge)
            updates = []
            tool = {**turn, 'op': 'tool', 'call_id': 'eval-call', 'kind': 'evaluation',
                    'params': {'suite': 'challenge'}}
            value = bridge.dispatch(tool, on_update=updates.append)
            self.assertEqual(value['status'], 'completed')
            self.assertEqual(value['value']['result']['state'], 'completed')
            self.assertTrue(updates)
            self.assertEqual(updates[0]['phase'], 'asking')
            self.assertEqual(updates[-1]['phase'], 'scored')
            asking = [event for event in live if event['stage'] == 'evaluation-question']
            scored = [event for event in live if event['stage'] == 'evaluation-scored']
            self.assertEqual(len(asking), 40)
            self.assertEqual(len(scored), 40)
            self.assertTrue(asking[0]['question'])
            self.assertEqual(scored[0]['answer'], 'synthetic answer')
            self.assertIn(scored[0]['outcome'], {'pass', 'wrong_answer', 'format_error', 'unscored'})
            self.assertGreaterEqual(scored[0]['latency_seconds'], 0)
            self.assertEqual(value['value']['result']['suite'], 'openclaw-challenge')
            self.assertEqual(value['value']['result']['coverage']['completed'], 40)
            self.assertEqual(value['value']['result']['coverage']['total'], 40)
            self.assertEqual(parent.record['phase'], 'running')
            parent.complete()

    def test_live_evaluation_event_publishes_prompt_and_scored_reply_without_answer_key(self):
        with workload.reserve(self.home, 'controller') as parent:
            live = []
            bridge = controller_bridge.Bridge(self.home, parent,
                session_key='agent:main:host-session', on_progress=live.append)
            base = {'run_id': 'a' * 32, 'item_id': 'note-1', 'total': 1,
                    'completed': 0, 'suite': 'documents-short',
                    'suite_version': 'documents-short/v1', 'model': 'qwen-test',
                    'category': 'grounded-recall',
                    'question': 'What day did the parcel arrive?',
                    'expected_answer': 'Tuesday'}
            bridge._publish_evaluation_progress({'phase': 'asking', **base})
            bridge._publish_evaluation_progress({'phase': 'scored', **base, 'completed': 1,
                'receipt': {'output': 'It arrived Tuesday.', 'outcome': 'pass',
                            'score': 1, 'latency_seconds': 2.5}})
            self.assertEqual(live[0]['stage'], 'evaluation-question')
            self.assertEqual(live[0]['question'], 'What day did the parcel arrive?')
            self.assertEqual(live[1]['stage'], 'evaluation-scored')
            self.assertEqual(live[1]['answer'], 'It arrived Tuesday.')
            self.assertEqual(live[1]['outcome'], 'pass')
            self.assertEqual(live[1]['latency_seconds'], 2.5)
            self.assertNotIn('expected_answer', live[0])
            self.assertNotIn('Tuesday', json.dumps(live[0]))
            parent.complete()

    def test_live_progress_buffer_covers_the_largest_capped_suite(self):
        worst_answer_json_bytes = len(json.dumps(chr(0) * 8192, ensure_ascii=False).encode('utf-8'))
        for suite in bench_openclaw.SUITES:
            with self.subTest(suite=suite):
                _, tasks, _, _ = bench_openclaw.suite_content(suite)
                prompt_json_bytes = sum(len(json.dumps(task['prompt'], ensure_ascii=False).encode('utf-8'))
                                        for task in tasks)
                # Every item carries its prompt once before inference and once
                # with the scored answer. Allow 4 KiB of event metadata each.
                estimate = 2 * prompt_json_bytes + len(tasks) * (worst_answer_json_bytes + 4096)
                self.assertLessEqual(estimate, controller_bridge.MAX_PROGRESS_STDERR_BYTES)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_documents_short_suite_is_admitted_by_host_controller(self):
        binary = self.home / 'bin'
        binary.mkdir()
        executable = binary / 'openclaw'
        executable.write_text('#!/usr/bin/env python3\nimport json,sys\n'
            'session=sys.argv[sys.argv.index("--session-id")+1]\n'
            'answer=json.dumps({"status":"not_stated","answer":"","quote":""})\n'
            'print(json.dumps({"payloads":[{"text":answer}],"meta":{"agentMeta":{'
            '"sessionId":session,"provider":"ollama","model":"qwen3:4b-instruct-2507-q4_K_M"}}}))\n')
        executable.chmod(0o700)
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            bridge.worker_path = str(binary) + os.pathsep + bridge.worker_path
            _, turn = self.begin(bridge)
            request = {**turn, 'op': 'tool', 'call_id': 'documents-eval', 'kind': 'evaluation',
                       'params': {'suite': 'documents-short'}}
            value = bridge.dispatch(request)
            self.assertEqual(value['status'], 'completed')
            result = value['value']['result']
            self.assertEqual(result['suite'], 'openclaw-documents-short')
            self.assertEqual(result['coverage'], {'completed': 32, 'total': 32, 'complete': True})
            self.assertEqual(result['qualification']['complete'], True)
            self.assertEqual(len(result['qualification']['checks']), 5)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_schema_grounded_suite_is_admitted_by_host_controller(self):
        binary = self.home / 'bin'
        binary.mkdir()
        executable = binary / 'openclaw'
        executable.write_text('#!/usr/bin/env python3\nimport json,sys\n'
            'session=sys.argv[sys.argv.index("--session-id")+1]\n'
            'print(json.dumps({"payloads":[{"text":"{}"}],"meta":{"agentMeta":{'
            '"sessionId":session,"provider":"ollama","model":"qwen3:4b-instruct-2507-q4_K_M"}}}))\n')
        executable.chmod(0o700)
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            bridge.worker_path = str(binary) + os.pathsep + bridge.worker_path
            _, turn = self.begin(bridge)
            request = {**turn, 'op': 'tool', 'call_id': 'schema-eval', 'kind': 'evaluation',
                       'params': {'suite': 'tool-schema'}}
            value = bridge.dispatch(request)
            self.assertEqual(value['status'], 'completed')
            result = value['value']['result']
            self.assertEqual(result['suite'], 'openclaw-tool-schema')
            self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
            self.assertEqual(result['summary']['partitions']['practice']['total'], 20)
            self.assertEqual(result['summary']['partitions']['heldout']['total'], 20)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_multiconstraint_tool_plan_is_admitted_by_host_controller(self):
        binary = self.home / 'bin'
        binary.mkdir()
        executable = binary / 'openclaw'
        executable.write_text('#!/usr/bin/env python3\nimport json,sys\n'
            'session=sys.argv[sys.argv.index("--session-id")+1]\n'
            'print(json.dumps({"payloads":[{"text":"{}"}],"meta":{"agentMeta":{'
            '"sessionId":session,"provider":"ollama","model":"qwen3:4b-instruct-2507-q4_K_M"}}}))\n')
        executable.chmod(0o700)
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            bridge.worker_path = str(binary) + os.pathsep + bridge.worker_path
            _, turn = self.begin(bridge)
            request = {**turn, 'op': 'tool', 'call_id': 'plan-eval', 'kind': 'evaluation',
                       'params': {'suite': 'tool-plan'}}
            value = bridge.dispatch(request)
            self.assertEqual(value['status'], 'completed')
            result = value['value']['result']
            self.assertEqual(result['suite'], 'openclaw-tool-plan')
            self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
            self.assertEqual(result['summary']['partitions']['practice']['total'], 20)
            self.assertEqual(result['summary']['partitions']['heldout']['total'], 20)
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux cross-process delegated worker')
    def test_dependent_tool_sequence_is_admitted_by_host_controller(self):
        binary = self.home / 'bin'
        binary.mkdir()
        executable = binary / 'openclaw'
        executable.write_text('#!/usr/bin/env python3\nimport json,sys\n'
            'session=sys.argv[sys.argv.index("--session-id")+1]\n'
            'print(json.dumps({"payloads":[{"text":"{}"}],"meta":{"agentMeta":{'
            '"sessionId":session,"provider":"ollama","model":"qwen3:4b-instruct-2507-q4_K_M"}}}))\n')
        executable.chmod(0o700)
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')
            bridge.worker_path = str(binary) + os.pathsep + bridge.worker_path
            _, turn = self.begin(bridge)
            request = {**turn, 'op': 'tool', 'call_id': 'sequence-eval', 'kind': 'evaluation',
                       'params': {'suite': 'tool-sequence'}}
            value = bridge.dispatch(request)
            self.assertEqual(value['status'], 'completed')
            result = value['value']['result']
            self.assertEqual(result['suite'], 'openclaw-tool-sequence')
            self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
            self.assertEqual(result['summary']['partitions']['practice']['total'], 20)
            self.assertEqual(result['summary']['partitions']['heldout']['total'], 20)
            parent.complete()

    def test_bounded_evaluation_wait_keeps_host_job_for_followup_after_turn_ends(self):
        started = threading.Event()
        release = threading.Event()
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key='agent:main:host-session')

            def slow_child(kind, params, *, on_update=None):
                self.assertEqual(kind, 'evaluation')
                started.set()
                release.wait(5)
                return {'status':'completed', 'value':{'result':{
                    'id':'a' * 32, 'state':'completed', 'suite':'openclaw-standard',
                    'suite_version':'argos-openclaw-ability/standard/test-version',
                    'coverage':{'completed':70,'total':70,'complete':True},
                    'summary':{'correct':70,'total':70,'format_errors':0}},
                    'path':'saved-result.json'}}

            bridge.run_child = slow_child
            value = bridge.start_evaluation({'suite':'standard'}, seconds=.01)
            self.assertEqual(value['status'], 'running')
            self.assertEqual(value['total'], 70)
            self.assertTrue(started.wait(1))
            _, turn = self.begin(bridge)
            status = bridge.dispatch({**turn, 'op':'tool', 'call_id':'recover-eval-job',
                'kind':'evaluation_status', 'params':{}})
            self.assertEqual(status['status'], 'running')
            self.assertEqual(status['job_id'], value['job_id'])
            with self.assertRaises(workload.Busy):
                bridge.start_evaluation({'suite':'quick'}, seconds=.01)
            # The caller can disappear here; the host worker still owns the slot.
            release.set()
            finished = bridge.wait_evaluation(value['job_id'], seconds=2)
            self.assertEqual(finished['result']['coverage']['completed'], 70)
            self.assertEqual(bridge.outcomes[0]['result_id'], 'a' * 32)
            self.assertEqual(bridge.outcomes[0]['suite'], 'openclaw-standard')
            self.assertTrue(bridge.outcomes[0]['coverage_complete'])
            self.assertEqual(bridge.outcomes[0]['correct'], 70)
            parent.complete()

    def test_incomplete_campaign_gate_accepts_settled_evaluation_status_and_wait(self):
        # Field incident 2026-11-28 (generation 1045): turn 3 ran inspect, evaluation_status,
        # and evaluation_wait on an already-consumed evaluation job, then exited incomplete_turn.
        outcomes = [{'kind': 'inspect', 'call_id': 'inspect-three', 'status': 'inspected'}]
        active = {
            'host_tool_requests': 4,
            'host_tool_successes': 4,
            'host_tool_failures': [],
            'calls': {'inspect-three', 'status-one', 'status-two', 'wait-one'},
            'settled_readonly_calls': {
                'status-one': {'kind': 'evaluation_status', 'status': 'completed', 'job_id': 'a' * 32},
                'status-two': {'kind': 'evaluation_status', 'status': 'idle'},
                'wait-one': {'kind': 'evaluation_wait', 'status': 'completed', 'job_id': 'a' * 32},
            },
        }
        bridge = SimpleNamespace(outcomes=outcomes)
        self.assertTrue(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
            bridge, active))
        for bad_entry in (
                {'kind': 'evaluation_status', 'status': 'busy'},
                {'kind': 'evaluation_wait', 'status': 'running'},
                {'kind': 'evaluation', 'status': 'completed'}):
            with self.subTest(bad_entry=bad_entry):
                bad_active = {**active, 'settled_readonly_calls': {
                    **active['settled_readonly_calls'], 'wait-one': bad_entry}}
                self.assertFalse(controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
                    bridge, bad_active))

    def test_evaluation_status_and_wait_are_recorded_on_active_turn_only(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(
                self.home, parent, session_key='agent:main:argos_proctor_improvement_status',
                task_campaign=True, owner_task_suite='quick', evaluation_limit=1)
            finished = threading.Event()
            finished.set()
            bridge.evaluation_job = {
                'job_id': 'b' * 32, 'suite': 'quick', 'completed': 20, 'total': 20,
                'thread': SimpleNamespace(is_alive=lambda: False, join=lambda _t=None: None),
                'value': {'status': 'completed', 'value': {'result': {
                    'id': 'c' * 32, 'state': 'completed', 'suite': 'openclaw-quick',
                    'suite_version': 'argos-openclaw-ability/quick/1.0.0',
                    'coverage': {'completed': 20, 'total': 20, 'complete': True},
                    'summary': {'correct': 20, 'total': 20, 'format_errors': 0}},
                    'path': 'saved.json'}},
                'error': None, 'recorded': True, 'consumed': True, 'on_update': None,
            }
            _, turn = self.begin(bridge)
            bridge.session_id = 'framework-session'
            status = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'status-call',
                                      'kind': 'evaluation_status', 'params': {}})
            self.assertEqual(status['value']['status'], 'completed')
            wait = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'wait-call',
                                    'kind': 'evaluation_wait', 'params': {'job_id': 'b' * 32}})
            self.assertEqual(wait['value']['result']['id'], 'c' * 32)
            self.assertEqual(bridge.outcomes, [])
            self.assertEqual(bridge.active['host_tool_requests'], 2)
            self.assertEqual(bridge.active['host_tool_successes'], 2)
            self.assertEqual(bridge.active['calls'], {'status-call', 'wait-call'})
            self.assertTrue(bridge._campaign_turn_has_only_completed_readonly_calls(bridge.active))
            bridge.dispatch({**turn, 'op': 'ended'})
            bridge.worker = SimpleNamespace(returncode=1)
            self.assertTrue(bridge._is_incomplete_turn({
                'status': 'error',
                'result': {'payloads': [], 'meta': {
                    'agentMeta': {'sessionId': bridge.session_id},
                    'error': {'kind': 'incomplete_turn'}}}}))
            parent.complete()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_campaign_after_evaluation_wait_and_status_continues_and_releases(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        with workload.reserve(self.home, 'controller') as parent:
            bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                task_campaign=True, owner_task_suite='quick', evaluation_limit=1)
            bridge.evaluation_job = {
                'job_id': 'd' * 32, 'suite': 'quick', 'completed': 20, 'total': 20,
                'thread': SimpleNamespace(is_alive=lambda: False, join=lambda _t=None: None),
                'value': {'status': 'completed', 'value': {'result': {
                    'id': 'e' * 32, 'state': 'completed', 'suite': 'openclaw-quick',
                    'suite_version': 'argos-openclaw-ability/quick/1.0.0',
                    'coverage': {'completed': 20, 'total': 20, 'complete': True},
                    'summary': {'correct': 20, 'total': 20, 'format_errors': 0}},
                    'path': 'saved.json'}},
                'error': None, 'recorded': True, 'consumed': True, 'on_update': None,
            }
            bridge.outcomes.extend([
                {'kind': 'inspect', 'call_id': 'inspect-1', 'status': 'inspected'},
                {'kind': 'evaluation', 'job_id': 'd' * 32, 'result_id': 'e' * 32,
                 'state': 'completed', 'suite': 'openclaw-quick'},
                {'kind': 'log', 'call_id': 'log-1', 'status': 'appended', 'appended': True,
                 'logged_result_ids': ['e' * 32]},
                {'kind': 'audit', 'call_id': 'audit-1', 'status': 'verified', 'passed': True},
            ])
            request, turn = self.begin(bridge)
            bridge.session_id = request['session_id']
            bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'status-3',
                             'kind': 'evaluation_status', 'params': {}})
            bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'wait-3',
                             'kind': 'evaluation_wait', 'params': {'job_id': 'd' * 32}})
            bridge.dispatch({**turn, 'op': 'ended'})
            response = {'status': 'error', 'result': {'payloads': [], 'meta': {
                'agentMeta': {'sessionId': bridge.session_id},
                'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
            bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                communicate=lambda timeout: (json.dumps(response), ''))

            bridge.finish(timeout=1, finalize=False, retain_controller=True)
            self.assertEqual(bridge.worker_outcome, 'incomplete-turn')
            self.assertFalse(bridge.uncertain)
            self.assertTrue(bridge._accepted_campaign_worker_exit())
            bridge.complete_campaign(evidence_allows_release=True)
            self.assertTrue(parent.drained)
            self.assertTrue(bridge.closed)

    def test_incomplete_campaign_gate_accepts_only_finished_saved_and_logged_evaluations(self):
        # Field incident 2026-12-26 (generation 1281): two logged pc-admin baselines and a
        # comparison finished, then the model spent its whole reply thinking.
        job, result = 'a' * 32, 'c' * 32
        run = {'kind': 'evaluation', 'job_id': job, 'result_id': result, 'state': 'completed',
               'suite': 'openclaw-pc-admin', 'coverage_complete': True}
        log = {'kind': 'log', 'call_id': 'log-one', 'status': 'appended', 'appended': True,
               'logged_result_ids': [result]}
        read = {'kind': 'compare', 'call_id': 'compare-one'}
        active = {
            'host_tool_requests': 5, 'host_tool_successes': 5, 'host_tool_failures': [],
            'calls': {'start-one', 'wait-one', 'wait-two', 'log-one', 'compare-one'},
            'evaluation_calls': {'start-one': job, 'wait-one': job},
            'settled_readonly_calls': {
                'wait-two': {'kind': 'evaluation_wait', 'status': 'completed', 'job_id': job}},
        }

        def allowed(outcomes, turn=active):
            return controller_bridge.Bridge._campaign_turn_has_only_completed_readonly_calls(
                SimpleNamespace(outcomes=outcomes), turn)

        self.assertTrue(allowed([run, log, read]))
        without_result = {key: value for key, value in run.items() if key != 'result_id'}
        for name, outcomes in {
                'not logged': [run, {**log, 'logged_result_ids': []}, read],
                'log not appended': [run, {**log, 'status': 'failed', 'appended': False}, read],
                'another run logged': [run, {**log, 'logged_result_ids': ['d' * 32]}, read],
                'cancelled': [{**run, 'state': 'cancelled'}, log, read],
                'questions missing': [{**run, 'coverage_complete': False}, log, read],
                'not saved': [without_result, log, read],
                'never recorded': [log, read],
                'another job': [{**run, 'job_id': 'b' * 32}, log, read],
                'instructions edited': [run, log, {**read, 'kind': 'edit', 'status': 'applied'}]}.items():
            with self.subTest(name):
                self.assertFalse(allowed(outcomes))
        self.assertFalse(allowed([run, log, read], {**active, 'evaluation_calls': {'wait-one': job}}))
        self.assertFalse(allowed([run, log, read], {**active, 'host_tool_failures': [{'kind': 'evaluation'}]}))

    @unittest.skipUnless(sys.platform == 'linux', 'Linux host-owned worker drainage')
    def test_incomplete_campaign_after_logged_evaluation_continues_without_repeating_it(self):
        session_key = 'agent:main:argos_proctor_improvement_owner-task'
        result_id = 'c' * 32
        for logged in (True, False):
            with self.subTest(logged=logged), workload.reserve(self.home, 'controller') as parent:
                bridge = controller_bridge.Bridge(self.home, parent, session_key=session_key,
                    task_campaign=True, owner_task_suite='pc-admin', evaluation_limit=4)
                release, started = threading.Event(), []

                def child(kind, params, on_update=None):
                    started.append(kind)
                    release.wait(10)
                    return {'status': 'completed', 'value': {'result': {
                        'id': result_id, 'state': 'completed', 'suite': 'openclaw-pc-admin',
                        'suite_version': 'argos-openclaw-ability/pc-admin/1.2.0',
                        'coverage': {'completed': 25, 'total': 25, 'complete': True},
                        'summary': {'correct': 17, 'total': 25, 'format_errors': 3}}, 'path': 'saved.json'}}

                bridge.run_child = child
                request, turn = self.begin(bridge)
                bridge.session_id = request['session_id']
                begin_evaluation = bridge.start_evaluation
                bridge.start_evaluation = lambda params, on_update=None: begin_evaluation(
                    params, on_update=on_update, seconds=0)
                start = bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'start-one',
                                         'kind': 'evaluation', 'params': {}})
                self.assertEqual(start['status'], 'running')
                release.set()
                bridge.dispatch({**turn, 'op': 'tool', 'call_id': 'wait-one', 'kind': 'evaluation_wait',
                                 'params': {'job_id': start['job_id']}})
                if logged:
                    bridge.outcomes.append({'kind': 'log', 'status': 'appended', 'appended': True,
                                            'logged_result_ids': [result_id]})
                bridge.dispatch({**turn, 'op': 'ended'})
                response = {'status': 'error', 'result': {'payloads': [{'text': 'Not finished.'}], 'meta': {
                    'agentMeta': {'sessionId': bridge.session_id},
                    'error': {'kind': 'incomplete_turn', 'message': 'private model detail'}}}}
                bridge.worker = SimpleNamespace(returncode=1, pid=2**31 - 1, poll=lambda: 1,
                    communicate=lambda timeout: (json.dumps(response), ''))
                if logged:
                    bridge.finish(timeout=1, finalize=False, retain_controller=True)
                    self.assertEqual(bridge.worker_outcome, 'incomplete-turn')
                    bridge.next_campaign_turn(session_key + '_followup_2')
                    self.assertFalse(bridge.uncertain)
                    self.assertEqual([item.get('result_id') for item in bridge.outcomes
                                      if item['kind'] == 'evaluation'], [result_id])
                else:
                    with self.assertRaises(workload.Busy):
                        bridge.finish(timeout=1, finalize=False, retain_controller=True)
                    self.assertTrue(bridge.uncertain)
                self.assertEqual(started, ['evaluation'])
                parent.complete()

    def campaign_with_scores(self, parent, practice, **options):
        """A long-jobs campaign whose evaluations finish at once with these practice scores."""
        options = {'evaluation_limit': 6, **options}
        bridge = controller_bridge.Bridge(self.home, parent,
            session_key='agent:main:argos_proctor_improvement_room', task_campaign=True,
            owner_task_suite='long-jobs', **options)
        agents = self.home / '.openclaw/workspace/AGENTS.md'
        agents.write_bytes(b'Be useful.')
        scores, started = iter(practice), []

        def child(kind, params, on_update=None):
            started.append(kind)
            if kind == 'edit':
                agents.write_bytes(b'Be more useful.')
                return {'status': 'completed', 'value': {'status': 'changed', 'change_id': 'e' * 32}}
            if kind == 'resolve':
                agents.write_bytes(b'Be useful.')
                return {'status': 'completed', 'value': {'status': 'restored', 'change_id': 'e' * 32}}
            score = next(scores)
            return {'status': 'completed', 'value': {'path': 'saved.json', 'result': {
                'id': f'{len(started):032x}', 'state': 'completed', 'suite': 'openclaw-long-jobs',
                'suite_version': 'argos-openclaw-ability/long-jobs/1.3.0',
                'coverage': {'completed': 24, 'total': 24, 'complete': True},
                'prompt_fingerprint': {'workspace_agents_sha256':
                                       controller_bridge.instruction_changes.digest(agents.read_bytes())},
                'summary': {'correct': score + 6, 'total': 24, 'format_errors': 0, 'partitions': {
                    'practice': {'correct': score, 'total': 16}, 'heldout': {'correct': 6, 'total': 8}}}}}}

        bridge.run_child = child
        _request, turn = self.begin(bridge)
        calls = iter(range(100))

        def call(kind, params=None):
            return bridge.dispatch({**turn, 'op': 'tool', 'call_id': f'call-{next(calls)}', 'kind': kind,
                                    'params': params or {}})
        return bridge, call, started

    EDIT = {'expected_sha256': controller_bridge.instruction_changes.digest(b'Be useful.'),
            'baseline_id': '1' * 32, 'find': 'useful', 'replace': 'more useful', 'hypothesis': 'It helps.'}

    def test_one_baseline_above_the_reachable_bar_stops_baselines_and_edits(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge, call, started = self.campaign_with_scores(parent, [14, 14, 14])
            for _ in range(2):
                self.assertTrue(call('evaluation')['value']['change_room']['possible'])
            value = call('evaluation')['value']
            self.assertEqual(value['change_room'], {'possible': False, 'scored': 'practice',
                                                    'best': 42, 'needed': 50, 'total': 48})
            self.assertEqual(bridge.outcomes[-1]['change_room'], value['change_room'])
            with patch.object(bridge, '_validate_task_scope'):
                for kind, params in (('evaluation', {}), ('edit', self.EDIT)):
                    with self.assertRaises(ValueError) as refused:
                        call(kind, params)
                    self.assertEqual(controller_bridge._failure_response(refused.exception),
                                     {'status': 'refused', 'refusal_code': 'no-room-for-a-gain'})
            # Refusals leave nothing behind: no child, no spent evaluation, no open question for recovery.
            self.assertEqual(started, ['evaluation'] * 3)
            self.assertEqual(bridge.campaign_evaluations_admitted, 3)
            self.assertTrue(controller_bridge._ended_attempt_calls_settled(bridge.active))
            parent.complete()

    def test_a_measured_change_is_never_cut_short(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge, call, started = self.campaign_with_scores(parent, [13, 14, 12, 16, 16, 16])
            self.assertTrue(call('evaluation')['value']['change_room']['possible'])
            self.assertTrue(call('evaluation')['value']['change_room']['possible'])
            self.assertTrue(call('evaluation')['value']['change_room']['possible'])
            with patch.object(bridge, '_validate_task_scope'):
                self.assertEqual(call('edit', self.EDIT)['status'], 'completed')
                for _ in range(3):
                    value = call('evaluation')
                    self.assertEqual(value['status'], 'completed')
                    self.assertNotIn('change_room', value['value'])
                bridge.campaign_evaluations_admitted = 0
                self.assertEqual(call('resolve', {'change_id': 'e' * 32, 'action': 'restore',
                                                  'expected_sha256': '2' * 64})['status'], 'completed')
            # The restored instructions are judged by their own three baselines, not by the candidate runs.
            sha256 = self.EDIT['expected_sha256']
            self.assertEqual(bridge._change_room(sha256)['best'], 39)
            self.assertEqual(started, ['evaluation'] * 3 + ['edit'] + ['evaluation'] * 3 + ['resolve'])
            parent.complete()

    def test_a_rule_that_adds_up_runs_gets_exactly_that_many_on_each_side(self):
        def refused(kind, params=None):
            with self.assertRaises(ValueError) as error:
                call(kind, params)
            return controller_bridge._failure_response(error.exception)['refusal_code']

        with workload.reserve(self.home, 'controller') as parent:
            bridge, call, started = self.campaign_with_scores(parent, [12, 11, 12, 13, 14, 15])
            with patch.object(bridge, '_validate_task_scope'):
                for _ in range(3):
                    self.assertEqual(refused('edit', self.EDIT), 'more-baselines-needed')
                    call('evaluation')
                self.assertEqual(refused('evaluation'), 'runs-complete')
                bridge.evaluation_limit = 5
                self.assertEqual(refused('edit', self.EDIT), 'evaluation-limit-reached')
                bridge.evaluation_limit = 8
                call('edit', self.EDIT)
                for _ in range(3):
                    call('evaluation')
                # Two evaluations are left, but a fourth run would let Argos cite its best three.
                self.assertEqual(refused('evaluation'), 'runs-complete')
            self.assertEqual(started, ['evaluation'] * 3 + ['edit'] + ['evaluation'] * 3)
            self.assertEqual(bridge.campaign_evaluations_admitted, 6)
            self.assertTrue(controller_bridge._ended_attempt_calls_settled(bridge.active))
            parent.complete()

    def test_health_checks_are_not_judged_for_room(self):
        with workload.reserve(self.home, 'controller') as parent:
            bridge, call, _started = self.campaign_with_scores(parent, [16], evaluation_limit=1, runtime_health=True)
            self.assertNotIn('change_room', call('evaluation')['value'])
            self.assertNotIn('change_room', bridge.outcomes[0])
            parent.complete()


if __name__ == '__main__':
    unittest.main()

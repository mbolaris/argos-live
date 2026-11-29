import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import workload_recovery as recovery, workload_status, workload
from argoslive.pull_jobs import read_json, write_json, worker_lock, WorkerBusy
from argoslive.results import Store
from test_results import ability_result

BOOT = '11111111-1111-4111-8111-111111111111'


class Host:
    def __init__(self):
        self.table = {}
        self.healthy = True
        self.gpu_value = {'memory': {'returncode': 0, 'output': '100\n'},
                          'compute': {'returncode': 0, 'output': ''}}
        self.terminated = False

    def processes(self): return self.table
    def stop_services(self, home): pass
    def gpu(self): return self.gpu_value
    def health(self, home): return self.healthy
    def terminate(self, targets): self.terminated = True


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.root = self.home / '.local/state/argos-live/workload'
        self.root.mkdir(parents=True)
        self.record = {'id': 'a'*32, 'generation': 9, 'kind': 'controller',
                       'process_tracking': 'journaled-launches/1',
                       'state': 'quarantined', 'pid': 99999,
                       'worker_identity': {'boot_id': BOOT, 'start_ticks': '1'}}
        write_json(self.root / 'reservation.json', self.record)
        self.host = Host()
        self.boot = patch.object(workload, 'current_boot_id', return_value=BOOT)
        self.boot.start()
        self.addCleanup(self.boot.stop)

    def reset(self): return recovery.soft_reset(self.home, host=self.host)

    def test_success_preserves_snapshot_and_is_idempotent(self):
        value = self.reset()
        self.assertEqual(value['status'], 'ready')
        self.assertEqual(value['gates'], {'process': True, 'gpu': True, 'lock_health': True})
        self.assertEqual(read_json(Path(value['snapshot']))['reservation'], self.record)
        self.assertEqual(read_json(self.root / 'reservation.json')['state'], 'released')
        self.assertEqual(self.reset()['status'], 'already_ready')
        self.assertEqual(read_json(self.root / 'soft-reset-counter.json')['consecutive'], 1)

    def test_gpu_timeout_compute_and_memory_fail_closed(self):
        for value in ({'memory': {'error': 'unavailable-or-timeout'}},
                      {'memory': {'returncode': 0, 'output': '300'}, 'compute': {'returncode': 0, 'output': ''}},
                      {'memory': {'returncode': 0, 'output': '100'}, 'compute': {'returncode': 0, 'output': '123'}}):
            with self.subTest(value=value):
                write_json(self.root / 'reservation.json', self.record)
                write_json(self.root / 'soft-reset-counter.json', {'consecutive': 0})
                self.host.gpu_value = value
                result = self.reset()
                self.assertEqual(result['failed_gate'], 'gpu')
                self.assertEqual(read_json(self.root / 'reservation.json')['quarantine_level'], 'hard_quarantine')
                self.assertEqual(self.reset()['failed_gate'], 'reboot-required')

    def test_health_failure_does_not_release(self):
        self.host.healthy = False
        self.assertEqual(self.reset()['failed_gate'], 'lock_health')
        self.assertEqual(read_json(self.root / 'reservation.json')['state'], 'quarantined')

    def test_legacy_reservation_without_complete_tracking_cannot_soft_reset(self):
        self.record.pop('process_tracking')
        write_json(self.root / 'reservation.json', self.record)
        self.assertEqual(self.reset()['reason'], 'legacy-process-provenance-unverified')
        self.assertFalse(self.host.terminated)

    def test_unresolved_launch_keeps_unknown_children_quarantined(self):
        (self.root / 'launches').mkdir()
        write_json(self.root / 'launches/intent.json',
                   {'parent_id': self.record['id'], 'generation': 9, 'state': 'prepared'})
        self.assertEqual(self.reset()['reason'], 'unresolved-process-launch')
        self.assertFalse(self.host.terminated)

    def test_spawn_journals_before_creation_and_registers_birth(self):
        owner_pid = os.getpid()
        self.record.update(state='active', pid=owner_pid)
        write_json(self.root / 'reservation.json', self.record)
        table = {owner_pid: dict(pid=owner_pid, ppid=1, start_ticks='1')}
        process = Mock(pid=123)
        def create(*args, **kwargs):
            intents = list((self.root / 'launches').glob('*.json'))
            self.assertEqual(len(intents), 1)
            self.assertEqual(read_json(intents[0])['state'], 'prepared')
            return process
        with patch.object(recovery, 'process_table', return_value=table), patch.object(
                workload, 'worker_identity', return_value={'boot_id': BOOT, 'start_ticks': '2'}), patch.object(
                recovery.subprocess, 'Popen', side_effect=create):
            self.assertIs(recovery.spawn(self.home, 'evaluation-turn', ['fake']), process)
        saved = read_json(next((self.root / 'launches').glob('*.json')))
        self.assertEqual(saved['state'], 'registered')
        self.assertEqual(saved['worker_identity']['start_ticks'], '2')

    def test_registration_failure_retains_unresolved_intent(self):
        owner_pid = os.getpid()
        self.record.update(state='active', pid=owner_pid)
        write_json(self.root / 'reservation.json', self.record)
        table = {owner_pid: dict(pid=owner_pid, ppid=1, start_ticks='1')}
        process = Mock(pid=123)
        with patch.object(recovery, 'process_table', return_value=table), patch.object(
                recovery.subprocess, 'Popen', return_value=process), patch.object(
                recovery, 'register_process', side_effect=ValueError('registration-failed')), patch.object(
                workload, '_process_group_drained', return_value=False):
            with self.assertRaises(ValueError):
                recovery.spawn(self.home, 'evaluation-turn', ['fake'])
        saved = read_json(next((self.root / 'launches').glob('*.json')))
        self.assertEqual(saved['state'], 'prepared')
        process.terminate.assert_called_once()

    def test_fast_worker_may_settle_only_after_reaping_and_group_drainage(self):
        self.record.update(state='active', pid=os.getpid())
        write_json(self.root / 'reservation.json', self.record)
        table = {os.getpid(): dict(pid=os.getpid(), ppid=1, start_ticks='1')}
        process = Mock(pid=123, returncode=0)
        process.poll.return_value = 0
        with patch.object(recovery, 'process_table', return_value=table), patch.object(
                recovery.subprocess, 'Popen', return_value=process), patch.object(
                recovery, 'register_process', side_effect=ValueError('exited')), patch.object(
                workload, '_process_group_drained', return_value=True):
            self.assertIs(recovery.spawn(self.home, 'evaluation-turn', ['fake']), process)
        intent = read_json(next((self.root / 'launches').glob('*.json')))
        self.assertEqual(intent['state'], 'exited-drained')
        process.terminate.assert_not_called()

    def test_warm_owned_service_is_stopped_before_gpu_gate(self):
        self.host.gpu_value['compute']['output'] = '123'
        self.host.gpu_value['memory']['output'] = '20000'
        def stop(home):
            self.host.gpu_value = {'memory': {'returncode': 0, 'output': '100'},
                                   'compute': {'returncode': 0, 'output': ''}}
        self.host.stop_services = stop
        result = self.reset()
        self.assertEqual(result['status'], 'ready')
        self.assertEqual(read_json(Path(result['snapshot']))['gpu']['memory']['output'], '20000')

    def test_failed_owned_service_stop_escalates_without_killing_unknown_processes(self):
        def stop(home): raise ValueError('owned-service-stop-timeout')
        self.host.stop_services = stop
        result = self.reset()
        self.assertEqual(result['reason'], 'owned-service-stop-timeout')
        self.assertFalse(self.host.terminated)

    def test_verified_reboot_uses_existing_admission_without_another_reset(self):
        self.record['worker_identity']['boot_id'] = '22222222-2222-4222-8222-222222222222'
        write_json(self.root / 'reservation.json', self.record)
        self.assertEqual(self.reset()['status'], 'reboot_recovery_pending')
        self.assertFalse(self.host.terminated)
        self.assertEqual(read_json(self.root / 'reservation.json'), self.record)

    def test_hard_quarantine_uses_reset_boot_not_old_owner_boot(self):
        self.record.update(quarantine_level='hard_quarantine', quarantine_boot_id=BOOT)
        self.record['worker_identity']['boot_id'] = '22222222-2222-4222-8222-222222222222'
        write_json(self.root / 'reservation.json', self.record)
        self.assertEqual(self.reset()['status'], 'hard_quarantined')
        with self.assertRaises(workload.Busy):
            with workload.reserve(self.home, 'maintenance'):
                self.fail('hard quarantine was bypassed')

    def test_unfinished_controller_cannot_reset_attempt_budget(self):
        run = ability_result()
        Store(self.home / '.local/share/argos-live/results').save(run)
        write_json(self.root / 'soft-reset-counter.json', {'consecutive': 2})
        turn = {'parent_id': self.record['id'], 'generation': 9, 'ended': False, 'uncertain': False,
                'tools': [{'kind': 'evaluation', 'state': 'completed', 'result_id': run['id']},
                          {'kind': 'audit', 'passed': True, 'status': 'verified'}]}
        write_json(self.root / 'controller-turn.json', turn)
        recovery.successful_controller(self.home, self.record)
        self.assertEqual(read_json(self.root / 'soft-reset-counter.json')['consecutive'], 2)
        turn['ended'] = True
        write_json(self.root / 'controller-turn.json', turn)
        recovery.successful_controller(self.home, self.record)
        self.assertEqual(read_json(self.root / 'soft-reset-counter.json')['consecutive'], 2)
        self.record['state'] = 'released'
        recovery.successful_controller(self.home, self.record)
        self.assertEqual(read_json(self.root / 'soft-reset-counter.json')['consecutive'], 0)

    def test_cap_is_durable_and_successful_evaluation_resets_it(self):
        write_json(self.root / 'soft-reset-counter.json', {'consecutive': 2})
        result = self.reset()
        self.assertEqual(result['reason'], 'consecutive-reset-limit')
        self.assertFalse(self.host.terminated)
        run = ability_result()
        Store(self.home / '.local/share/argos-live/results').save(run)
        recovery.successful_evaluation(self.home, run['id'])
        self.assertEqual(read_json(self.root / 'soft-reset-counter.json')['consecutive'], 0)

    def test_exclusion_is_not_unlinked_or_stolen(self):
        with worker_lock(self.root):
            with self.assertRaises(WorkerBusy): self.reset()
        self.assertFalse(self.host.terminated)

    def test_snapshot_failure_precedes_mutation(self):
        with patch.object(recovery, 'write_json', side_effect=OSError('disk-full')):
            with self.assertRaises(OSError): self.reset()
        self.assertFalse(self.host.terminated)
        self.assertEqual(read_json(self.root / 'reservation.json'), self.record)

    def test_registration_is_bound_to_active_owner_ancestry(self):
        owner_pid = os.getpid()
        self.record.update(state='active', pid=owner_pid)
        write_json(self.root / 'reservation.json', self.record)
        table = {owner_pid: dict(pid=owner_pid, ppid=1, start_ticks='1')}
        with patch.object(recovery, 'process_table', return_value=table), patch.object(
                workload, 'worker_identity', return_value={'boot_id': BOOT, 'start_ticks': '2'}):
            recovery.register_process(self.home, 123, 'owned-service')
        row = read_json(self.root / 'processes/9-123-2.json')
        self.assertEqual(row['parent_id'], self.record['id'])
        self.assertEqual(row['worker_identity']['start_ticks'], '2')

    def test_unrelated_service_is_not_registered_as_campaign_child(self):
        self.record.update(state='active', pid=99999)
        write_json(self.root / 'reservation.json', self.record)
        table = {99999: dict(pid=99999, ppid=1, start_ticks='1'),
                 os.getpid(): dict(pid=os.getpid(), ppid=1, start_ticks='2')}
        with patch.object(recovery, 'process_table', return_value=table):
            recovery.register_process(self.home, 123, 'owned-service')
        self.assertFalse((self.root / 'processes').exists())

    def test_pid_reuse_never_authorizes_kill(self):
        row = dict(pid=123, ppid=1, session=123, group=123, start_ticks='2', state='S', uid=0)
        records = [{'pid': 123, 'worker_identity': {'boot_id': BOOT, 'start_ticks': '1'}}]
        self.assertEqual(recovery.targets_for(records, {123: row}, BOOT), {})

    def test_stuck_worker_fails_process_gate(self):
        worker = {'parent_id': self.record['id'], 'generation': 9, 'pid': 123,
                  'worker_identity': {'boot_id': BOOT, 'start_ticks': '2'}}
        write_json(self.root / 'controller-worker.json', worker)
        with patch.object(recovery.os, 'getuid', return_value=1000, create=True):
            self.host.table = {123: dict(pid=123, ppid=1, session=123, group=123,
                                        start_ticks='2', state='S', uid=1000)}
            value = self.reset()
        self.assertEqual(value['failed_gate'], 'process')
        self.assertEqual(value['status'], 'hard_quarantined')

    def test_old_session_members_without_birth_proof_are_not_killed(self):
        write_json(self.root / 'controller-worker.json',
                   {'parent_id': self.record['id'], 'generation': 9, 'pid': 123})
        self.host.table = {124: dict(pid=124, ppid=1, session=123, group=123,
                                    start_ticks='2', state='S', uid=1000)}
        with patch.object(recovery.os, 'getuid', return_value=1000, create=True):
            value = self.reset()
        self.assertEqual(value['reason'], 'unproven-orphan-process-group')

    def test_new_detached_process_during_teardown_blocks_release(self):
        def escaping_worker(targets):
            self.host.table = {456: dict(pid=456, ppid=1, session=456, group=456,
                                        start_ticks='10', state='S', uid=1000)}
        self.host.terminate = escaping_worker
        with patch.object(recovery.os, 'getuid', return_value=1000, create=True):
            value = self.reset()
        self.assertEqual(value['reason'], 'unproven-new-process-after-teardown')
        self.assertEqual(value['status'], 'hard_quarantined')

    def test_same_boot_hard_quarantine_cannot_use_evidence_recovery(self):
        self.record['quarantine_level'] = 'hard_quarantine'
        self.assertFalse(workload._recover_evidence_complete_controller(self.root, self.record, BOOT))

    def test_gpu_after_health_must_also_be_idle(self):
        def dirty_health(home):
            self.host.gpu_value['compute']['output'] = '456'
            return True
        self.host.health = dirty_health
        self.assertEqual(self.reset()['reason'], 'gpu-not-idle-after-health')

    def test_termination_crash_leaves_durable_hard_marker(self):
        def crash(targets): raise KeyboardInterrupt()
        self.host.terminate = crash
        with self.assertRaises(KeyboardInterrupt): self.reset()
        self.assertEqual(read_json(self.root / 'reservation.json')['quarantine_level'], 'hard_quarantine')

    @unittest.skipUnless(sys.platform == 'linux', 'Linux process identity and signals')
    def test_real_process_drains_before_reservation_is_released(self):
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
                                 start_new_session=True)
        def cleanup():
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
        self.addCleanup(cleanup)
        identity = workload.worker_identity(child.pid)
        identity['boot_id'] = BOOT
        write_json(self.root / 'controller-worker.json',
                   {'parent_id': self.record['id'], 'generation': 9, 'pid': child.pid,
                    'worker_identity': identity})
        host = recovery.LinuxHost()
        host.gpu = self.host.gpu
        host.health = self.host.health
        value = recovery.soft_reset(self.home, host=host)
        self.assertEqual(value['status'], 'ready')
        self.assertIsNotNone(child.poll())

    def test_saved_evaluation_survives_controller_failure_and_reset(self):
        run = ability_result()
        path = Store(self.home / '.local/share/argos-live/results').save(run)
        before = path.read_bytes()
        result = {'status': 'incomplete', 'failure_code': 'campaign-invalid-state',
                  'campaign': {'saved_evaluation_ids': [run['id']], 'audit_status': 'verified'}}
        value = workload_status.phases(self.home, self.record, result)
        self.assertEqual(value['phase_status'], 'eval_passed_controller_incomplete')
        self.assertEqual(value['reservation_status'], 'soft_quarantined')
        self.reset()
        self.assertEqual(path.read_bytes(), before)
        result['campaign']['audit_status'] = 'failed'
        self.assertEqual(workload_status.phases(self.home, self.record, result)['evaluation_status'], 'saved_unverified')

    def test_live_evidence_is_visible_before_controller_returns(self):
        run = ability_result()
        Store(self.home / '.local/share/argos-live/results').save(run)
        write_json(self.root / 'controller-turn.json', {'parent_id': self.record['id'],
            'generation': 9, 'tools': [
                {'kind': 'evaluation', 'state': 'completed', 'result_id': run['id']},
                {'kind': 'audit', 'status': 'verified', 'passed': True}]})
        value = workload_status.phases(self.home, self.record, active=True)
        self.assertEqual(value['evaluation_status'], 'completed_verified')
        self.assertEqual(value['controller_status'], 'running')
        other = dict(self.record, generation=10)
        self.assertEqual(workload_status.phases(self.home, other)['evaluation_status'], 'not_run')


if __name__ == '__main__': unittest.main()

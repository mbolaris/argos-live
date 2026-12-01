import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import recovery_gpu as gpu, workload, workload_recovery as recovery
from argoslive.pull_jobs import read_json, write_json

A = 'GPU-11111111-1111-4111-8111-111111111111'
B = 'GPU-22222222-2222-4222-8222-222222222222'
BOOT = '11111111-1111-4111-8111-111111111111'


def evidence():
    processes = [{'pid': 10, 'type': 'G', 'used_mib': 297},
                 {'pid': 20, 'type': 'G', 'used_mib': 4},
                 {'pid': 30, 'type': 'G', 'used_mib': 658}]
    return {'memory': {'returncode': 0, 'output': A + ', 974\n'},
            'compute': {'returncode': 0, 'output': ''},
            'detail': {'returncode': 0, 'gpus': [{'uuid': A, 'used_mib': 974, 'processes': processes}]}}


def table():
    return {pid: {'pid': pid, 'uid': 0 if pid == 10 else 1000,
                  'start_ticks': str(pid * 10), 'state': 'S', 'ppid': 1, 'session': pid, 'group': pid}
            for pid in (10, 20, 30)}


class GpuEvidenceTests(unittest.TestCase):
    def check(self, value=None, **overrides):
        options = {'baseline': evidence(), 'before': table(), 'current': table(), 'owner_uid': 1000}
        options.update(overrides)
        return gpu.verify(evidence() if value is None else value, **options)

    def test_observed_graphics_footprint_passes_with_small_unexplained_residual(self):
        result = self.check()
        self.assertTrue(result['passed'])
        self.assertEqual(result['gpus'][0]['graphics_mib'], 959)
        self.assertEqual(result['gpus'][0]['residual_mib'], 15)
        self.assertEqual(result['residual_limit_mib'], 256)
        self.assertEqual(result['graphics_limit_mib'], 1536)

    def test_birth_context_and_owner_must_all_match(self):
        for edit in ('reused', 'missing', 'new', 'foreign', 'zombie', 'context', 'baseline', 'topology', 'malformed_birth', 'wrong_pid', 'no_state'):
            before, current, baseline = table(), table(), evidence()
            if edit == 'malformed_birth': before[30]['start_ticks'] = current[30]['start_ticks'] = 'unknown'
            if edit == 'wrong_pid': current[30]['pid'] = 99
            if edit == 'no_state': current[30].pop('state')
            if edit == 'reused': current[30]['start_ticks'] = '999'
            if edit == 'missing': current.pop(30)
            if edit == 'new': before.pop(30)
            if edit == 'foreign': before[30]['uid'] = current[30]['uid'] = 1234
            if edit == 'zombie': current[30]['state'] = 'Z'
            if edit == 'context': baseline['detail']['gpus'][0]['processes'][2]['type'] = 'C+G'
            if edit == 'baseline': baseline.pop('detail')
            if edit == 'topology': baseline['detail']['gpus'][0]['uuid'] = B
            with self.subTest(edit=edit):
                self.assertFalse(self.check(before=before, current=current, baseline=baseline)['passed'])

    def test_non_graphics_compute_query_failure_and_unknown_memory_fail(self):
        for kind in ('C', 'C+G', 'M', 'M+C', 'M+C+G', 'O', 'unknown'):
            value = evidence(); value['detail']['gpus'][0]['processes'][0]['type'] = kind
            with self.subTest(kind=kind): self.assertFalse(self.check(value)['passed'])
        for edit in ('compute', 'query', 'residual', 'cap', 'overcount', 'detail', 'uuid', 'duplicate', 'boolean'):
            value = evidence()
            if edit == 'compute': value['compute']['output'] = '999\n'
            if edit == 'query': value['compute']['returncode'] = 1
            if edit == 'residual': value['memory']['output'] = A + ', 1300\n'
            if edit == 'cap':
                value['memory']['output'] = A + ', 2016\n'
                value['detail']['gpus'][0]['used_mib'] = 2016
                value['detail']['gpus'][0]['processes'][2]['used_mib'] = 1700
            if edit == 'overcount': value['detail']['gpus'][0]['used_mib'] = 900
            if edit == 'detail': value['detail']['returncode'] = 1
            if edit == 'uuid': value['detail']['gpus'][0]['uuid'] = B
            if edit == 'duplicate': value['detail']['gpus'][0]['processes'].append(value['detail']['gpus'][0]['processes'][0])
            if edit == 'boolean': value['detail']['gpus'][0]['used_mib'] = True
            with self.subTest(edit=edit): self.assertFalse(self.check(value)['passed'])

    def test_multi_gpu_accounting_is_per_uuid_not_aggregate(self):
        value = evidence()
        value['memory']['output'] += B + ', 80\n'
        value['detail']['gpus'].append({'uuid': B, 'used_mib': 80, 'processes': []})
        baseline = copy.deepcopy(value)
        self.assertTrue(self.check(value, baseline=baseline)['passed'])
        value['memory']['output'] = A + ', 974\n' + B + ', 300\n'
        value['detail']['gpus'][1]['used_mib'] = 300
        self.assertFalse(self.check(value, baseline=baseline)['passed'])

    def test_numeric_legacy_headless_gate_is_retained_without_graphics_credit(self):
        value = {'memory': {'returncode': 0, 'output': '100\n'}, 'compute': {'returncode': 0, 'output': ''}}
        self.assertTrue(recovery.gpu_idle(value))
        value['memory']['output'] = '300\n'
        self.assertFalse(recovery.gpu_idle(value))
        value['memory']['output'] = '100\n'; value['detail'] = {'returncode': 1}
        self.assertFalse(recovery.gpu_idle(value))

    def test_fixed_graphics_and_residual_boundaries(self):
        value = evidence()
        value['detail']['gpus'][0]['processes'][2]['used_mib'] = 1235
        value['memory']['output'] = A + ', 1792\n'
        value['detail']['gpus'][0]['used_mib'] = 1792
        self.assertTrue(self.check(value)['passed'])  # 1536 graphics + 256 residual
        value['memory']['output'] = A + ', 1793\n'
        self.assertFalse(self.check(value)['passed'])
        value['memory']['output'] = A + ', 1792\n'
        value['detail']['gpus'][0]['processes'][2]['used_mib'] = 1236
        self.assertFalse(self.check(value)['passed'])

    def test_linux_gpu_queries_are_bounded_and_xml_names_are_not_retained(self):
        xml = f'''<nvidia_smi_log><gpu><uuid>{A}</uuid><fb_memory_usage><used>100 MiB</used></fb_memory_usage>
        <processes/></gpu></nvidia_smi_log>'''.encode()
        replies = [subprocess.CompletedProcess([], 0, A + ', 100\n', ''),
                   subprocess.CompletedProcess([], 0, '', ''), subprocess.CompletedProcess([], 0, xml, b'')]
        with patch.object(recovery.subprocess, 'run', side_effect=replies) as run:
            value = recovery.LinuxHost().gpu()
        self.assertTrue(recovery.gpu_idle(value))
        self.assertIn('--query-gpu=uuid,memory.used', run.call_args_list[0].args[0])
        self.assertEqual(run.call_args_list[-1].args[0], ['nvidia-smi', '-q', '-x'])
        self.assertTrue(all(call.kwargs['timeout'] == 10 for call in run.call_args_list))
        replies[-1] = subprocess.CompletedProcess([], 0, b'invalid XML', b'private stderr')
        with patch.object(recovery.subprocess, 'run', side_effect=replies):
            value = recovery.LinuxHost().gpu()
        self.assertFalse(recovery.gpu_idle(value))
        self.assertNotIn('private', repr(value))

    def test_xml_copies_no_process_names_and_rejects_ambiguous_evidence(self):
        xml = f'''<?xml version="1.0"?><!DOCTYPE nvidia_smi_log SYSTEM "nvsmi_device_v12.dtd">
        <nvidia_smi_log><gpu><uuid>{A}</uuid><fb_memory_usage><used>974 MiB</used></fb_memory_usage>
        <processes><process_info><pid>10</pid><type>G</type><process_name>private-name</process_name>
        <used_memory>297 MiB</used_memory></process_info></processes></gpu></nvidia_smi_log>'''
        result = gpu.parse_xml(xml.encode())
        self.assertEqual(result[0]['processes'], [{'pid': 10, 'type': 'G', 'used_mib': 297}])
        self.assertNotIn('private-name', repr(result))
        for broken in (b'not xml', xml.replace('297 MiB', 'N/A').encode(),
                       xml.replace('<pid>10', '<pid>N/A').encode(),
                       xml.replace('<type>G', '<type>unknown').encode(),
                       xml.replace('<processes>', '<processes>Unidentified processes found').encode(),
                       xml.replace('<processes>', '<processes><unknown/>').encode(),
                       xml.replace('<uuid>'+A, '<uuid>unknown').encode(),
                       b'<!ENTITY secret "x">', b'x' * (1024**2 + 1)):
            with self.subTest(broken=broken[:30]), self.assertRaises(ValueError): gpu.parse_xml(broken)


class GraphicsResetTests(unittest.TestCase):
    def test_reset_preserves_desktop_and_rechecks_gpu_after_health(self):
        for changed_after_health in (False, True, 'birth'):
            with self.subTest(changed_after_health=changed_after_health), tempfile.TemporaryDirectory() as temp:
                home = Path(temp); root = home / '.local/state/argos-live/workload'; root.mkdir(parents=True)
                record = {'id': 'a'*32, 'generation': 9, 'kind': 'evaluation', 'state': 'quarantined',
                          'process_tracking': 'journaled-launches/1', 'pid': 99999,
                          'worker_identity': {'boot_id': BOOT, 'start_ticks': '1'}}
                write_json(root / 'reservation.json', record)
                class Host:
                    stopped = False
                    healthy = False
                    def processes(inner):
                        value=table()
                        if inner.healthy and changed_after_health=='birth': value[30]['start_ticks']='999'
                        return value
                    def gpu(inner):
                        value = evidence()
                        if not inner.stopped: value['compute']['output'] = '999\n'
                        if inner.healthy and changed_after_health is True: value['compute']['output'] = '999\n'
                        return value
                    def stop_services(inner, unused): inner.stopped = True
                    def terminate(inner, targets): self.assertEqual(targets, {})
                    def health(inner, unused): inner.healthy = True; return True
                with patch.object(workload, 'current_boot_id', return_value=BOOT), patch.object(os, 'getuid', return_value=1000, create=True):
                    result = recovery.soft_reset(home, host=Host())
                if changed_after_health:
                    self.assertEqual(result['status'], 'hard_quarantined')
                    self.assertEqual(result['failed_gate'], 'gpu')
                else:
                    self.assertEqual(result['status'], 'ready')
                    self.assertTrue(result['gpu_verification']['passed'])
                    self.assertTrue(result['gpu_after_health_verification']['passed'])
                    self.assertEqual(read_json(root / 'reservation.json')['state'], 'released')
                self.assertTrue(Path(result['snapshot']).is_file())


if __name__ == '__main__':
    unittest.main()

from contextlib import contextmanager
import copy
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import auto_setup, startup
from argoslive.web.server import DashboardServer
from argoslive.ollama import Client as NativeClient


class Client:
    def __init__(self, gate=None):
        self.gate = gate
        self.generations = 0
    def generate(self, model, prompt, **options):
        NativeClient._cancel(options['cancel'])
        self.generations += 1
        if self.gate:
            while not self.gate.wait(0.01):
                NativeClient._cancel(options['cancel'])
        return {'text': 'Hello public fixture', 'time_to_first_token_seconds': .25,
            'elapsed_seconds': .5, 'final': {'eval_count': 4, 'eval_duration': 1000000000}}
    def ps(self):
        return {'models': [{'name': 'qwen3:0.6b', 'size': 123, 'size_vram': 0}]}
    def unload(self, model):
        pass


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.calls = []
        self.client = Client()

    @contextmanager
    def backend(self, target, **options):
        self.calls.append('backend-start')
        try:
            yield self.client
        finally:
            self.calls.append('backend-stop')

    @contextmanager
    def gateway(self, home, **options):
        self.calls.append('gateway-start')
        try:
            yield 'http://127.0.0.1:18789'
        finally:
            self.calls.append('gateway-stop')

    def controller(self, **options):
        defaults = {'configure': lambda home, **kw: self.calls.append('setup'),
            'resolve_source': lambda home: (home / 'read-only-image', 'qwen3:0.6b'),
            'backend': self.backend, 'gateway': self.gateway, 'ready': lambda origin: True,
            'conversation': lambda path, **kw: 'http://127.0.0.1:18789/chat#token=fictional'}
        value = startup.Controller(self.home, **dict(defaults, **options))
        self.addCleanup(value.close)
        return value

    def wait(self, controller, phase, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if controller.snapshot()['phase'] == phase:
                return
            time.sleep(.01)
        self.fail('Startup did not reach ' + phase + ': ' + json.dumps(controller.snapshot()))

    def test_transient_probe_failure_recovers_without_restarting_services(self):
        probes = iter((False, True))
        recovered = threading.Event()
        def ready(origin):
            result = next(probes, True)
            if result:
                recovered.set()
            return result
        value = self.controller(ready=ready)
        value.start()
        self.wait(value, 'ready')
        self.wait(value, 'reconnecting')
        self.assertFalse(value.snapshot()['auto_open_chat'])
        with self.assertRaises(ValueError):
            value.claim_chat()
        self.assertNotIn('gateway-stop', self.calls)
        self.assertTrue(recovered.wait(5))
        self.wait(value, 'ready')
        self.assertEqual(self.calls.count('gateway-start'), 1)
        value.close()
        self.assertEqual(self.calls[-2:], ['gateway-stop', 'backend-stop'])

    def test_live_gateway_is_not_killed_during_reserved_workload(self):
        probes = threading.Event()
        calls = []
        def alive(origin):
            calls.append(origin)
            if len(calls) >= 3: probes.set()
            return True
        value = self.controller(ready=lambda origin: False, alive=alive)
        value.lab_active = True
        value.start(_reserved=True)
        self.assertTrue(probes.wait(9))
        self.assertEqual(value.snapshot()['phase'], 'reconnecting')
        self.assertNotIn('gateway-stop', self.calls)
        value.ready = lambda origin: True
        self.wait(value, 'ready')
        value.close()
        self.assertEqual(self.calls[-2:], ['gateway-stop', 'backend-stop'])

    def test_owned_listener_survives_slow_http_only_during_workload(self):
        from argoslive.owned_gateway import OwnedOrigin
        process = unittest.mock.Mock()
        process.poll.return_value = None
        origin = OwnedOrigin('http://127.0.0.1:18789', process, 123, 18789)
        probes = threading.Event()
        count = []
        def alive(url):
            count.append(url)
            if len(count) >= 3: probes.set()
            return False
        @contextmanager
        def gateway(home, cancel=None):
            self.calls.append('gateway-start')
            try: yield origin
            finally: self.calls.append('gateway-stop')
        with patch('argoslive.owned_gateway.group_owns_port', return_value=True):
            value = self.controller(ready=lambda url: False, alive=alive, gateway=gateway)
            value.lab_active = True
            value.start(_reserved=True)
            self.assertTrue(probes.wait(9))
            self.assertNotIn('gateway-stop', self.calls)
            # An owned listener cannot mask sustained failure outside a trial.
            value.lab_active = False
            self.wait(value, 'failed', timeout=10)
            value.close()
            self.assertIn('gateway-stop', self.calls)

    def test_sustained_probe_failure_releases_owned_services(self):
        value = self.controller(ready=lambda origin: False)
        value.start()
        self.wait(value, 'failed', timeout=10)
        self.assertEqual(self.calls[-2:], ['gateway-stop', 'backend-stop'])
        self.assertEqual(value.snapshot()['failure']['stage'], 'reconnecting')
        self.assertFalse(value.snapshot()['auto_open_chat'])

    def test_stop_during_probe_recovery_releases_services_promptly(self):
        value = self.controller(ready=lambda origin: False)
        value.start()
        self.wait(value, 'reconnecting')
        value.close()
        self.wait(value, 'stopped')
        self.assertEqual(self.calls[-2:], ['gateway-stop', 'backend-stop'])
        self.assertIsNone(value.snapshot()['failure'])

    def test_stop_during_failure_threshold_probe_is_clean_handoff(self):
        value = None
        probes = 0
        def ready(origin):
            nonlocal probes
            probes += 1
            if probes == 3:
                value.stop()
            return False
        value = self.controller(ready=ready)
        value.start()
        self.wait(value, 'stopped', timeout=10)
        self.assertEqual(probes, 3)
        self.assertIsNone(value.snapshot()['failure'])
        self.assertEqual(self.calls[-2:], ['gateway-stop', 'backend-stop'])

    def test_one_worker_measured_reply_once_handoff_and_ordered_owned_cleanup(self):
        value = self.controller()
        value.start()
        self.wait(value, 'ready')
        for _ in range(3):
            value.start()
        report = value.snapshot()
        self.assertTrue(report['model_reply_verified'])
        self.assertEqual(report['metrics']['generation_tokens_per_second'], 4)
        self.assertEqual(report['metrics']['backend']['mode'], 'CPU')
        self.assertTrue(report['auto_open_chat'])
        self.assertNotIn('Hello', json.dumps(report))
        self.assertEqual(value.claim_chat(), 'http://127.0.0.1:18789/chat#token=fictional')
        self.assertFalse(value.snapshot()['auto_open_chat'])
        with self.assertRaises(ValueError):
            value.claim_chat()
        value.close()
        self.wait(value, 'stopped')
        self.assertEqual(self.calls, ['setup', 'backend-start', 'gateway-start', 'gateway-stop', 'backend-stop'])
        self.assertEqual(self.client.generations, 1)

    def test_stop_during_warmup_never_starts_gateway_and_releases_backend(self):
        self.client = Client(threading.Event())
        value = self.controller()
        value.start()
        self.wait(value, 'first-reply')
        value.close()
        self.wait(value, 'stopped')
        self.assertNotIn('gateway-start', self.calls)
        self.assertEqual(self.calls[-1], 'backend-stop')
        self.assertFalse(value.snapshot()['model_reply_verified'])

    def test_complete_auto_setup_progress_can_reach_gateway(self):
        def configure(home, progress):
            for phase in ('verify-starter', 'select-storage', 'write-configuration', 'configured'):
                progress({'phase': phase})
        value = self.controller(configure=configure)
        value.start()
        self.wait(value, 'ready')
        value.close()

    def test_stop_releases_backend_while_first_response_is_blocked(self):
        entered, released = threading.Event(), threading.Event()
        class BlockedClient(Client):
            def generate(self, *args, **options):
                entered.set()
                if not released.wait(5): raise AssertionError('Owned backend was not released')
                raise OSError('Public fixture socket closed by backend cleanup')
        self.client = BlockedClient()
        @contextmanager
        def backend(target, **options):
            try: yield self.client
            finally:
                self.calls.append('backend-stop')
                released.set()
        value = self.controller(backend=backend)
        value.start()
        self.assertTrue(entered.wait(5))
        value.close()
        self.assertEqual(value.snapshot()['phase'], 'stopped')
        self.assertIsNone(value.snapshot()['failure'])
        self.assertFalse(value.worker.is_alive())
        self.assertFalse(value.reply_worker.is_alive())
        self.assertEqual(self.calls, ['setup', 'backend-stop'])
        self.wait(value, 'stopped')

    def test_failure_keeps_owner_files_and_public_error_omits_details(self):
        owner = self.home / 'owner-config'
        owner.write_bytes(b'owner bytes')
        def failed(home, **options):
            raise ValueError('fictional-private-token-and-path')
        value = self.controller(configure=failed)
        value.start()
        self.wait(value, 'failed')
        value.close()
        report = value.snapshot()
        self.assertTrue(report['can_start'])
        self.assertNotIn('fictional-private', json.dumps(report))
        self.assertEqual(owner.read_bytes(), b'owner bytes')
        self.assertEqual(self.calls, [])

    def test_managed_source_requires_current_identity_and_retains_reviewed_policy(self):
        state = {'model': 'qwen3:0.6b', 'model_source': 'managed', 'storage': str(self.home / 'models')}
        config = auto_setup.conversation_config(state['model'], self.home / 'workspace')
        original = copy.deepcopy(config)
        with patch('argoslive.startup.read_json', side_effect=[state, config]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            target, tag = startup.source(self.home)
        self.assertEqual(target, self.home / 'models')
        self.assertEqual(tag, state['model'])
        verify.assert_called_once()
        self.assertEqual(config, original)
        self.assertTrue(set(auto_setup.PROCTOR_READONLY_TOOLS).issubset(
            config['tools']['alsoAllow']))
        filesystem_allowed = copy.deepcopy(config)
        filesystem_allowed['tools']['profile'] = 'minimal'
        filesystem_allowed['tools'].pop('exec')
        filesystem_allowed['tools']['alsoAllow'] = ['group:fs', 'argos_evaluate', 'argos_compare']
        filesystem_allowed['tools']['deny'] = ['gateway', 'group:runtime', 'group:web', 'browser']
        with patch('argoslive.startup.read_json', side_effect=[state, filesystem_allowed]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            startup.source(self.home)
        verify.assert_called_once()
        # Profiles written before OpenClaw 2026.12.14 use the older equivalent form.
        legacy_exec = copy.deepcopy(config)
        legacy_exec['tools']['exec'] = {'host': 'gateway', 'security': 'full', 'ask': 'off'}
        with patch('argoslive.startup.read_json', side_effect=[state, legacy_exec]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            startup.source(self.home)
        verify.assert_called_once()
        partial_readonly = copy.deepcopy(config)
        partial_readonly['tools']['alsoAllow'].remove('argos_ssh_status')
        with patch('argoslive.startup.read_json', side_effect=[state, partial_readonly]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            startup.source(self.home)
        verify.assert_called_once()
        for exec_policy in ({'host': 'gateway', 'mode': 'auto'}, {'host': 'node', 'mode': 'full'}):
            other = copy.deepcopy(config)
            other['tools']['exec'] = exec_policy
            with patch('argoslive.startup.read_json', side_effect=[state, other]), \
                    patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                    patch('argoslive.startup.model_verify.verify') as verify:
                with self.subTest(exec=exec_policy), self.assertRaises(ValueError):
                    startup.source(self.home)
        no_filesystem = copy.deepcopy(filesystem_allowed)
        no_filesystem['tools']['alsoAllow'] = []
        with patch('argoslive.startup.read_json', side_effect=[state, no_filesystem]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            with self.assertRaises(ValueError):
                startup.source(self.home)
        verify.assert_not_called()
        unexpected_tool = copy.deepcopy(config)
        unexpected_tool['tools']['alsoAllow'].append('browser')
        with patch('argoslive.startup.read_json', side_effect=[state, unexpected_tool]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            with self.assertRaises(ValueError):
                startup.source(self.home)
        verify.assert_not_called()
        unknown_proctor_tool = copy.deepcopy(config)
        unknown_proctor_tool['tools']['alsoAllow'].append('argos_unknown_admin')
        with patch('argoslive.startup.read_json', side_effect=[state, unknown_proctor_tool]), \
                patch('argoslive.startup.storage.validate_configured', return_value=self.home / 'models'), \
                patch('argoslive.startup.model_verify.verify') as verify:
            with self.assertRaises(ValueError):
                startup.source(self.home)
        verify.assert_not_called()
        for change in ('policy', 'shell', 'provider', 'channels', 'source', 'elevated', 'exec'):
            proposed = copy.deepcopy(config)
            altered = copy.deepcopy(state)
            if change == 'policy': proposed['tools']['profile'] = 'messaging'
            if change == 'shell': proposed['commands']['bash'] = True
            if change == 'provider': proposed['models']['providers']['ollama']['baseUrl'] = 'http://remote.invalid'
            if change == 'channels': proposed['channels'] = {'fixture': {'enabled': True}}
            if change == 'source': altered['model_source'] = 'unknown'
            if change == 'elevated': proposed['tools']['elevated']['enabled'] = True
            if change == 'exec': proposed['tools']['exec']['host'] = 'node'
            with patch('argoslive.startup.read_json', side_effect=[altered, proposed]), \
                    patch('argoslive.startup.storage.validate_configured', return_value=target), \
                    patch('argoslive.startup.model_verify.verify') as verify:
                with self.subTest(change=change), self.assertRaises(ValueError): startup.source(self.home)
                verify.assert_not_called()

    def test_managed_source_can_return_identity_only_after_full_blob_verification(self):
        state = {'model': 'qwen3:0.6b', 'model_source': 'managed', 'storage': str(self.home / 'models')}
        config = auto_setup.conversation_config(state['model'], self.home / 'workspace')
        target = self.home / 'models'
        identity = {'schema': 'argos-verified-model/1', 'tag': state['model'],
                    'sha256': 'a' * 64, 'artifacts': [{'digest': 'sha256:' + 'b' * 64}],
                    'verified_bytes': 123}
        with patch('argoslive.startup.read_json', side_effect=[state, config]), \
                patch('argoslive.startup.storage.validate_configured', return_value=target), \
                patch('argoslive.startup.model_verify.verify', return_value=identity) as verify:
            selected_root, selected_tag, selected_identity = startup.source(
                self.home, include_model_identity=True)
        self.assertEqual((selected_root, selected_tag, selected_identity), (target, state['model'], identity))
        self.assertTrue(verify.call_args.kwargs['include_identity'])


class StartupHTTPTests(unittest.TestCase):
    def test_only_authenticated_same_origin_empty_post_can_control_owned_startup(self):
        class Fixture:
            calls = 0
            def snapshot(self): return {'schema': 'argos-startup/1', 'phase': 'idle'}
            def start(self): self.calls += 1; return self.snapshot()
            stop = start
            def claim_chat(self): raise ValueError('fictional-private-details')
        fixture = Fixture()
        with DashboardServer(port=0, startup=fixture) as server:
            worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
            worker.start()
            def request(method, headers=None, body=None, path='/api/startup/start'):
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                try:
                    connection.request(method, path, body=body, headers=headers or {})
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()
            try:
                auth = {'X-Argos-Token': server.token, 'Origin': server.origin}
                self.assertEqual(request('POST')[0], 403)
                self.assertEqual(request('POST', path='/api/startup/start?token=' + server.token)[0], 403)
                self.assertEqual(request('POST', dict(auth, Origin='https://foreign.invalid'))[0], 403)
                self.assertEqual(request('POST', auth, b'{}')[0], 400)
                self.assertEqual(request('PUT', auth)[0], 405)
                self.assertEqual(request('DELETE', auth)[0], 405)
                self.assertEqual(fixture.calls, 0)
                self.assertEqual(request('POST', auth)[0], 200)
                self.assertEqual(fixture.calls, 1)
                code, body = request('POST', auth, path='/api/startup/chat')
                self.assertEqual(code, 409)
                self.assertNotIn(b'fictional-private', body)
            finally:
                server.shutdown()
                worker.join(timeout=5)

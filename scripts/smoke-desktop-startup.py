#!/usr/bin/env python3
"""Hosted managed startup/reopen/stop acceptance with actual pinned local services."""
import argparse
from contextlib import contextmanager
import json
import os
import signal
import runpy
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import auto_setup, starter, storage
from argoslive.desktop import reconnect, serve, session_url
from argoslive.ollama import NoRedirect
from argoslive.owned_gateway import owned as gateway_owned
from argoslive import owned_gateway as gateway_runtime
from argoslive.owned_ollama import owned as backend_owned, owns_port
from argoslive.startup import Controller


def run(cli, ollama, seed):
    scratch = storage.safe_local(Path(os.environ.get('RUNNER_TEMP', '/missing')).absolute())
    seed = storage.safe_local(seed.absolute())
    if (sys.platform != 'linux' or os.environ.get('GITHUB_ACTIONS') != 'true' or
            os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted' or os.geteuid() == 0 or
            scratch not in seed.parents):
        raise ValueError('Desktop smoke requires an unprivileged hosted public fixture')
    identity = starter.read_only(seed)
    with tempfile.TemporaryDirectory(prefix='argos-desktop-smoke-', dir=scratch) as temp:
        home = Path(temp)
        root = home / '.local/state/argos-live'
        root.mkdir(parents=True, mode=0o700)
        selected = home / 'managed-models'
        probe_path = home / 'native-request-metrics.json'
        request_log_path = home / 'native-request-metrics.jsonl'
        capture_final_chat = False
        @contextmanager
        def observed_gateway(target, **options):
            original_environment = gateway_runtime.environment
            def fixture_environment(owned_home, config):
                env = original_environment(owned_home, config)
                env.update(NODE_OPTIONS='--import=' + (ROOT / 'scripts/native-chat-request-probe.mjs').as_uri(),
                    ARGOS_NATIVE_OPENCLAW_ENTRY=str(cli.resolve()))
                if capture_final_chat:
                    env['ARGOS_NATIVE_REQUEST_LOG'] = str(request_log_path)
                else:
                    env['ARGOS_NATIVE_REQUEST_REPORT'] = str(probe_path)
                return env
            # Only this disposable fixture's owned gateway receives the probe.
            with patch.object(gateway_runtime, 'environment', fixture_environment):
                with gateway_owned(target, executable=cli, **options) as origin:
                    yield origin
        def configure(home, **options):
            result = auto_setup.configure(home, planner=lambda required: {'path': str(selected),
                'kind': 'disk', 'encrypted': None}, verify_seed=lambda: starter.read_only(seed),
                probe_persistence=lambda: {'active': False, 'encrypted': None}, **options)
            if result['status'] == 'created':
                # Same bounded CPU greeting as smoke-native-chat; retain all
                # shipped tools and deadlines. Production budgets are unchanged.
                path = home / '.openclaw/openclaw.json'
                config = json.loads(path.read_text())
                config['models']['providers']['ollama']['models'][0]['maxTokens'] = 32
                config['models']['providers']['ollama']['models'][0]['params'] = {'num_predict': 32}
                path.write_text(json.dumps(config))
            return result
        controller = Controller(home, configure=configure,
            backend=lambda target, **options: backend_owned(target, executable=ollama, **options),
            gateway=observed_gateway)
        stop = threading.Event()
        errors = []
        def launch():
            try:
                serve(home, root, controller=controller, stop=stop, no_browser=True)
            except Exception:
                errors.append('Managed desktop fixture failed')
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with patch.object(starter, 'ROOT', seed):
            thread = threading.Thread(target=launch, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 360
                while not (root / 'desktop-session.json').exists():
                    if errors or time.monotonic() >= deadline:
                        raise ValueError('Managed desktop descriptor was not published')
                    time.sleep(.1)
                origin, token = session_url(json.loads((root / 'desktop-session.json').read_text()))
                def request(path, method='GET', body=None):
                    headers = {'X-Argos-Token': token, 'Origin': origin}
                    if body is not None:
                        headers['Content-Type'] = 'application/json'
                    req = Request(origin + path, data=json.dumps(body).encode() if body is not None else b'' if method == 'POST' else None,
                        method=method, headers=headers)
                    with opener.open(req, timeout=5) as response:
                        raw = response.read(65537)
                    if len(raw) > 65536:
                        raise ValueError('Managed desktop response exceeds the bound')
                    return json.loads(raw)
                while True:
                    report = request('/api/startup')
                    if report['phase'] == 'ready': break
                    if report['phase'] == 'failed' or errors or time.monotonic() >= deadline:
                        raise ValueError('Managed desktop did not reach native readiness: ' + json.dumps(report.get('failure')))
                    time.sleep(.5)
                if not report['model_reply_verified']:
                    raise ValueError('Managed desktop model CPU reply was not established')
                # Ollama can report a few hundred MB of size_vram for a model that ran entirely
                # on its CPU backend (AMX runners). Accept CPU placement then only on the same
                # owned-backend log proof the native chat smoke uses.
                native_checks = runpy.run_path(str(ROOT / 'scripts/smoke-native-chat.py'))
                backend_facts = native_checks['backend_facts'](root / '.argos-daemon-lease/ollama.log')
                cpu_evidence = native_checks['cpu_evidence'](
                    {'mode': report['metrics']['backend']['mode']}, backend_facts)
                if cpu_evidence is None:
                    raise ValueError('Managed desktop model CPU reply was not established: ' + json.dumps(
                        {'mode': report['metrics']['backend']['mode'], **backend_facts}))
                original = (home / '.openclaw/openclaw.json').read_bytes()
                worker = controller.worker
                for _ in range(3): request('/api/startup/start', 'POST')
                if controller.worker is not worker:
                    raise ValueError('Repeated start replaced the active managed worker')
                opened = []
                reconnect(home, browser=opened.append)
                if len(opened) != 1 or controller.worker is not worker:
                    raise ValueError('Desktop reopen did not reuse the verified session')
                chat = urlsplit(request('/api/startup/chat', 'POST')['url'])
                if chat.hostname != '127.0.0.1' or chat.path != '/chat' or not chat.fragment.startswith('token='):
                    raise ValueError('Managed chat handoff did not use local token authentication')
                try:
                    request('/api/startup/chat', 'POST')
                except HTTPError as error:
                    if error.code != 409: raise
                else:
                    raise ValueError('Automatic chat handoff was claimed twice')
                request('/api/lab/start', 'POST')
                lab_deadline = time.monotonic() + 900
                while True:
                    lab_report = request('/api/lab')
                    if not lab_report['active']: break
                    if time.monotonic() >= lab_deadline:
                        raise ValueError('Native model lab exceeded its batch bound')
                    time.sleep(.5)
                if (lab_report['phase'] != 'completed' or len(lab_report['runs']) != 2
                        or not lab_report['resume_requested']):
                    raise ValueError('Native model lab did not save both results and request restart')
                for run_id in lab_report['runs']:
                    result = request('/api/benchmarks/run/' + run_id)
                    if not result['restoration']['succeeded']:
                        raise ValueError('Native benchmark resource restoration failed')
                    if result['kind'] == 'ability' and not result['coverage']['complete']:
                        raise ValueError('Native quick ability coverage incomplete')
                    if result['kind'] == 'speed' and not result['prompts'][0]['runs']:
                        raise ValueError('Native speed measurements missing')
                restart_deadline = time.monotonic() + 360
                while request('/api/startup')['phase'] != 'ready':
                    if time.monotonic() >= restart_deadline:
                        raise ValueError('Native assistant did not return after model lab cleanup')
                    time.sleep(.5)
                request('/api/models/select', 'POST', {'tag': starter.TAG})
                switch_deadline = time.monotonic() + 360
                while True:
                    switched = request('/api/models/selection')
                    if not switched['active']:
                        if switched['phase'] != 'completed':
                            raise ValueError('Native verified selection did not complete')
                        break
                    if time.monotonic() >= switch_deadline:
                        raise ValueError('Native verified selection exceeded test budget')
                    time.sleep(.5)
                if request('/api/startup')['phase'] != 'ready':
                    raise ValueError('Selected native OpenClaw assistant is not ready')
                native = runpy.run_path(str(ROOT / 'scripts/smoke-native-chat.py'))

                # Isolate the final chat's wire budget from earlier warmup and
                # model-lab traffic. A fresh owned gateway gets an append-only
                # per-process log; its summaries are verified after shutdown.
                request('/api/startup/stop', 'POST')
                first_worker = controller.worker
                first_worker.join(timeout=30)
                if controller.snapshot()['phase'] != 'stopped' or first_worker.is_alive():
                    raise ValueError('Managed service did not stop before final-chat capture')
                capture_final_chat = True
                request_log_path.write_text('', encoding='utf-8')
                request_log_path.chmod(0o600)
                request('/api/startup/start', 'POST')
                restart_deadline = time.monotonic() + 360
                while True:
                    restarted = request('/api/startup')
                    if restarted['phase'] == 'ready':
                        break
                    if restarted['phase'] == 'failed' or errors or time.monotonic() >= restart_deadline:
                        raise ValueError('Managed desktop did not return for final-chat capture: ' +
                                         json.dumps(restarted.get('failure')))
                    time.sleep(.5)
                chat_env = native['child_environment'](home)
                chat_env['ARGOS_NATIVE_REQUEST_LOG'] = str(request_log_path)
                # The pinned host rejects --local when this owned gateway runs.
                # Exercise the live gateway's agent path, not a competing embedded host.
                native['summary'](native['command'](cli, ['agent', '--agent', 'main', '--message',
                    'Say hello in one short sentence. Do not use any tools.', '--thinking', 'off',
                    # Cold hosted CPU prefill of the shipped tool/instruction
                    # context exceeded 180s in 39546761909 and 39549567573.
                    # Keep a bounded fixture budget; the 32-token wire limit
                    # and real reply checks remain required.
                    '--timeout', '300', '--json'], chat_env, timeout=360))
                request('/api/startup/stop', 'POST')
                controller.worker.join(timeout=30)
                if controller.snapshot()['phase'] != 'stopped' or controller.worker.is_alive():
                    raise ValueError('Managed service shutdown did not finish')
                wire_request = native['request_metrics'](chat_env)
                native['verify_request_budget'](wire_request)
                if (home / '.openclaw/openclaw.json').read_bytes() != original:
                    raise ValueError('Managed controls changed owner configuration')
                if any(path.is_file() and path.name != '.argos-storage-id' for path in selected.rglob('*')):
                    raise ValueError('Managed startup copied model weights')
                entered = threading.Event()
                listener = []
                @contextmanager
                def blocked_backend(target, **options):
                    with backend_owned(target, executable=ollama, **options) as client:
                        # Pause only the listener validated by this fresh owned
                        # lease. A pidfd anchors the signal against PID reuse.
                        candidates = []
                        for path in Path('/proc').iterdir():
                            try:
                                if (path.name.isdigit() and path.stat().st_uid == os.geteuid()
                                        and owns_port(int(path.name), 11434)):
                                    candidates.append(int(path.name))
                            except (FileNotFoundError, ProcessLookupError):
                                continue
                        if len(candidates) != 1:
                            raise ValueError('Fixture-owned listener is not unique')
                        pid = candidates[0]
                        descriptor = os.pidfd_open(pid)
                        try:
                            if not owns_port(pid, 11434):
                                raise ValueError('Fixture-owned listener changed')
                            signal.pidfd_send_signal(descriptor, signal.SIGSTOP)
                            listener.append(pid)
                            original_open = client._open
                            def waiting_open(*args, **kwargs):
                                entered.set()
                                return original_open(*args, **kwargs)
                            client._open = waiting_open
                            yield client
                        finally:
                            os.close(descriptor)
                def unexpected_gateway(*args, **kwargs):
                    raise ValueError('Stopped warmup reached gateway startup')
                blocked = Controller(home, configure=configure, backend=blocked_backend,
                    gateway=unexpected_gateway)
                try:
                    blocked.start()
                    if not entered.wait(180) or blocked.snapshot()['phase'] != 'first-reply':
                        raise ValueError('Native blocked warmup was not established')
                    time.sleep(.2)
                    if not blocked.reply_worker.is_alive():
                        raise ValueError('Native warmup did not remain blocked')
                    began_stop = time.monotonic()
                    blocked.stop()
                    blocked.worker.join(timeout=30)
                    if blocked.reply_worker is not None:
                        blocked.reply_worker.join(timeout=5)
                    stopped = blocked.snapshot()
                    if (time.monotonic() - began_stop > 30 or stopped['phase'] != 'stopped'
                            or stopped['active'] or stopped['failure'] is not None
                            or not listener or owns_port(listener[0], 11434)):
                        raise ValueError('Native blocked warmup did not stop and clean up')
                    if (home / '.openclaw/openclaw.json').read_bytes() != original:
                        raise ValueError('Blocked warmup changed owner configuration')
                finally:
                    blocked.close()
            finally:
                stop.set()
                thread.join(timeout=30)
            if thread.is_alive() or errors or (root / 'desktop-session.json').exists():
                raise ValueError('Managed desktop session did not clean up')
    if starter.verify(seed) != identity:
        raise ValueError('Managed desktop altered immutable model weights')
    return {'schema': 'argos-desktop-startup-smoke/1', 'automatic_setup': True,
        'native_gateway': True, 'local_cpu_reply': True, 'reused_worker': True,
        'verified_session_reopen': True, 'once_only_chat_handoff': True, 'stop_cleanup': True,
        'blocked_warmup_stop_verified': True,
        'native_model_lab_completed': True, 'model_lab_assistant_resumed': True,
        'native_verified_model_selection': True,
        'native_openclaw_gateway_reply_after_starter_reselection': True,
        'gateway_reply_deadline_seconds': 300,
        'wire_request': wire_request, 'cpu_evidence': cpu_evidence,
        'configuration_unchanged': True, 'weights_copied': False, 'startup_metrics': report['metrics'],
        'browser_conversation_verified': False, 'physical_acceptance': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--openclaw', type=Path, required=True)
    parser.add_argument('--ollama', type=Path, required=True)
    parser.add_argument('--seed', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.openclaw.absolute(), args.ollama.absolute(), args.seed), indent=2))

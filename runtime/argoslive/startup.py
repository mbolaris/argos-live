"""Desktop-owned startup progress and controls; no imported policy or credentials."""
import copy
from pathlib import Path
import threading
import time
import traceback

from . import auto_setup, catalog, evaluation_context, model_context, model_verify, starter, storage
from .bench_speed import measurement
from .owned_gateway import OwnedOrigin, owned as gateway_owned, private_log
from .starter import backend_owned
from .web.status import chat_url, gateway_alive, gateway_ready, read_json

PHASES = {'idle': 'Start your local assistant.', 'setup': 'Preparing your workspace…',
    'verify-starter': 'Checking the bundled model…', 'select-storage': 'Choosing space for future models…',
    'write-configuration': 'Saving your local workspace…', 'verify-model': 'Verifying selected model files…',
    'configured': 'Your workspace is configured.',
    'model-service': 'Starting local inference…', 'first-reply': 'Warming up the local model…',
    'gateway': 'Starting your assistant…', 'ready': 'Your local assistant is ready.',
    'reconnecting': 'The assistant is busy or temporarily unavailable. Checking the connection…',
    'stopping': 'Stopping your assistant…', 'stopped': 'Your assistant is stopped.',
    'failed': 'Startup needs attention. Check the private startup diagnostics, then retry.'}


def source(home, *, include_model_identity=False):
    state = read_json(storage.safe_local(home / '.config/argos-live/state.json'))
    selected = storage.validate_configured(state)
    config = read_json(storage.safe_local(home / '.openclaw/openclaw.json'))
    model = state.get('model')
    provider = config.get('models', {}).get('providers', {}).get('ollama', {})
    primary = config.get('agents', {}).get('defaults', {}).get('model', {}).get('primary')
    tools = config.get('tools', {})
    allowed = set()
    for field in ('allow', 'alsoAllow'):
        values = tools.get(field)
        if isinstance(values, list):
            allowed.update(value for value in values if isinstance(value, str))
    denied = set(tools.get('deny', [])) if isinstance(tools.get('deny'), list) else set()
    reviewed_tools = {'group:fs', 'argos_evaluate', 'argos_compare'}
    legacy_policy = (tools.get('profile') == 'minimal' and
                     {'gateway', 'group:runtime', 'group:web', 'browser'} <= denied and
                     'group:fs' not in denied and allowed == reviewed_tools)
    improvement_base = {'group:fs', 'group:runtime', 'web_fetch', 'argos_evaluate', 'argos_compare'}
    improvement_job_tools = improvement_base | {'argos_evaluate_wait', 'argos_evaluate_status'}
    readonly_proctor_tools = {'argos_inspect', 'argos_audit_instructions', 'argos_ssh_status'}
    reviewed_improvement_policies = [
        frozenset(improvement_base),
        frozenset(improvement_base | {'argos_log'}),
        frozenset(improvement_job_tools),
        frozenset(improvement_job_tools | {'argos_log'}),
    ]
    reviewed_improvement_policies.extend(
        policy | proctor_subset
        for policy in tuple(reviewed_improvement_policies)
        for proctor_subset in (
            set(),
            {'argos_inspect'},
            {'argos_audit_instructions'},
            {'argos_ssh_status'},
            {'argos_inspect', 'argos_audit_instructions'},
            {'argos_inspect', 'argos_ssh_status'},
            {'argos_audit_instructions', 'argos_ssh_status'},
            readonly_proctor_tools,
        )
    )
    improvement_policy = (tools.get('profile') == 'minimal' and denied == {'gateway', 'browser'} and
                          allowed in reviewed_improvement_policies and
                          # Older profiles use security=full/ask=off; OpenClaw normalizes it to mode=full.
                          tools.get('exec') in ({'host': 'gateway', 'security': 'full', 'ask': 'off'},
                                                {'host': 'gateway', 'mode': 'full'}))
    if (not isinstance(provider, dict) or provider.get('baseUrl') != 'http://127.0.0.1:11434' or
            provider.get('api') != 'ollama' or primary != 'ollama/' + str(model) or
            not isinstance(tools.get('deny'), list) or not (legacy_policy or improvement_policy) or
            tools.get('elevated', {}).get('enabled') is not False or
            config.get('commands', {}).get('bash') is not False or
            config.get('commands', {}).get('restart') is not False or config.get('channels')):
        raise ValueError('Automatic startup requires the reviewed local improvement-agent tool policy')
    entry = next((item for item in catalog.load()['models'] if item['tag'] == model), None)
    if entry is None:
        raise ValueError('Selected model is not resolved to the reviewed public catalog')
    kind = state.get('model_source', 'managed')
    if kind == 'bundled':
        if model != starter.TAG:
            raise ValueError('Unsupported bundled model')
        verified = starter.read_only(starter.ROOT, include_model_identity=include_model_identity)
        target = starter.ROOT
        identity = verified.get('model_identity')
    elif kind == 'managed':
        verified = model_verify.verify(selected, entry, include_identity=include_model_identity)
        target = selected
        identity = verified if include_model_identity else None
    else:
        raise ValueError('Unrecognized inference source')
    if include_model_identity:
        if not isinstance(identity, dict):
            raise ValueError('Selected model verification did not produce an identity receipt')
        return target, model, identity
    return target, model


class Controller:
    def __init__(self, home=None, *, configure=auto_setup.configure, resolve_source=source,
                 backend=backend_owned, gateway=gateway_owned, ready=gateway_ready,
                 conversation=chat_url, clock=time.monotonic, auto_open_chat=True, alive=gateway_alive):
        self.home = storage.safe_local(Path.home() if home is None else Path(home))
        self.configure, self.resolve_source = configure, resolve_source
        self.backend, self.gateway, self.ready, self.conversation = backend, gateway, ready, conversation
        self.alive = alive
        self.clock = clock
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.worker = None
        self.reply_worker = None
        self.phase = 'idle'
        self.started = None
        self.metrics = None
        self.model = None
        self.context_tokens = model_context.DEFAULT_CONTEXT_TOKENS
        self.auto_open_chat = auto_open_chat
        self.chat_claimed = False
        self.origin = None
        self.failure = None
        self.lab_active = False

    def transition(self, phase):
        if phase not in PHASES:
            raise ValueError('Unknown startup phase')
        with self.lock:
            if self.stop_event.is_set() and phase not in ('stopped', 'failed'):
                return
            self.phase = phase

    def snapshot(self):
        with self.lock:
            worker_active = self.worker is not None and self.worker.is_alive()
            active = worker_active or (self.reply_worker is not None and self.reply_worker.is_alive())
            return {'schema': 'argos-startup/1', 'managed': True, 'phase': self.phase, 'message': PHASES[self.phase],
                'active': active, 'can_start': not active and not self.lab_active,
                'can_stop': worker_active and not self.stop_event.is_set(),
                'elapsed_seconds': max(0, self.clock() - self.started) if self.started is not None else None,
                'model': self.model, 'model_reply_verified': self.metrics is not None,
                'metrics': copy.deepcopy(self.metrics), 'gateway_ready': self.phase == 'ready',
                'failure': copy.deepcopy(self.failure),
                'auto_open_chat': self.phase == 'ready' and self.auto_open_chat and not self.chat_claimed}

    def start(self, *, _reserved=False):
        with self.lock:
            if self.lab_active and not _reserved:
                raise ValueError('Model lab owns the assistant resources')
            if self.snapshot()['active']:
                return self.snapshot()
            self.stop_event.clear()
            self.phase, self.started = 'setup', self.clock()
            self.model, self.metrics, self.origin = None, None, None
            self.failure = None
            self.chat_claimed = False
            self.worker = threading.Thread(target=self.run, daemon=True, name='argos-startup')
            self.worker.start()
            return self.snapshot()

    def stop(self):
        with self.lock:
            if self.worker is not None and self.worker.is_alive():
                self.stop_event.set()
                self.phase = 'stopping'
            return self.snapshot()

    def claim_chat(self):
        with self.lock:
            if self.phase != 'ready' or self.chat_claimed or self.stop_event.is_set():
                raise ValueError('Automatic conversation handoff is unavailable')
            url = self.conversation(self.home / '.openclaw/openclaw.json',
                ready=lambda origin: origin == self.origin and self.ready(origin))
            self.chat_claimed = True
            return url

    def interrupted(self):
        if self.stop_event.is_set():
            raise ValueError('Startup stopped')

    def warmup(self, client, model):
        # A cold read-only Live source can initialize slowly. Keep a bounded
        # read budget while allowing Stop to release the owned backend even
        # when urllib is waiting for response headers or the first token.
        completed = threading.Event()
        result = {}
        def generate():
            try:
                result['reply'] = client.generate(model, 'Say hello in one short sentence.',
                    options={'num_ctx': self.context_tokens, 'num_predict': 16, 'temperature': 0, 'seed': 1},
                    think=False, keep_alive='5m', cancel=self.stop_event)
            except Exception as error:
                result['error'] = error
            finally:
                completed.set()
        self.reply_worker = threading.Thread(target=generate, daemon=True, name='argos-warmup')
        self.reply_worker.start()
        while not completed.wait(.1):
            self.interrupted()
        self.interrupted()
        if 'error' in result:
            raise result['error']
        return result['reply']

    def run(self):
        try:
            self.configure(self.home, progress=lambda event: self.transition(event['phase']))
            self.interrupted()
            self.transition('verify-model')
            target, model = self.resolve_source(self.home)
            self.interrupted()
            with self.lock:
                self.model = model
            # Load the model at its configured context: OpenClaw caps its window at what Ollama reports.
            self.context_tokens = model_context.configured_context_tokens(self.home / '.openclaw/openclaw.json', model)
            root = storage.safe_local(self.home / '.local/state/argos-live')
            root.mkdir(parents=True, mode=0o700, exist_ok=True)
            self.transition('model-service')
            with self.backend(target, port=11434, context_tokens=self.context_tokens, lease_store=root,
                              cancel=self.stop_event.is_set) as client:
                self.interrupted()
                self.transition('first-reply')
                client.timeout = 600
                try:
                    reply = self.warmup(client, model)
                finally:
                    # The cold prefill budget does not extend ps/unload calls.
                    client.timeout = 30
                if (not reply.get('text', '').strip() or
                        type(reply.get('final', {}).get('eval_count')) is not int or reply['final']['eval_count'] <= 0):
                    raise ValueError('Selected model did not produce a measured reply')
                value = measurement(reply, client.ps().get('models', []), model)
                with self.lock:
                    self.metrics = value
                evaluation_context.free_card_for_chat(self.home, client)
                self.interrupted()
                self.transition('gateway')
                with self.gateway(self.home, cancel=self.stop_event.is_set) as origin:
                    self.interrupted()
                    with self.lock:
                        self.origin = origin
                    self.transition('ready')
                    missed_probes = 0
                    while not self.stop_event.wait(2):
                        if not self.ready(origin):
                            # A Lab/owner stop can arrive while the bounded
                            # readiness request is in flight. Do not turn that
                            # intentional handoff into a failed assistant.
                            if self.stop_event.is_set():
                                break
                            # Readiness is not liveness. A bounded owner workload
                            # may temporarily make readiness unavailable; do not
                            # kill its still-live gateway and abort its answer.
                            workload_alive = self.lab_active and (self.alive(origin) or
                                (isinstance(origin, OwnedOrigin) and origin.owned_alive()))
                            missed_probes = 0 if workload_alive else missed_probes + 1
                            self.transition('reconnecting')
                            try:
                                root = storage.safe_local(self.home / '.local/state/argos-live')
                                root.mkdir(mode=0o700, parents=True, exist_ok=True)
                                with private_log(root / 'gateway-probes.log') as log:
                                    log.write(f'Readiness failed; active-workload-live={bool(workload_alive)}\n'.encode())
                            except (OSError, ValueError):
                                pass
                            if missed_probes >= 3:
                                raise ValueError('Owned gateway stopped responding')
                        else:
                            missed_probes = 0
                            self.transition('ready')
                # Native group/backend cleanup remains inside ownership contexts.
                client.unload(model)
            self.transition('stopped')
        except Exception as error:
            with self.lock:
                frame = traceback.extract_tb(error.__traceback__)[-1]
                self.failure = (None if self.stop_event.is_set() else
                    {'stage': self.phase, 'category': type(error).__name__,
                     'module': Path(frame.filename).name, 'line': frame.lineno})
            self.transition('stopped' if self.stop_event.is_set() else 'failed')
            if not self.stop_event.is_set():
                try:
                    root = storage.safe_local(self.home / '.local/state/argos-live')
                    root.mkdir(parents=True, mode=0o700, exist_ok=True)
                    with private_log(root / 'startup.log') as log:
                        log.write(traceback.format_exc().encode()[-65536:])
                except (OSError, ValueError):
                    pass

    def close(self):
        self.stop()
        if self.worker is not None:
            self.worker.join(timeout=5)
        if self.reply_worker is not None:
            self.reply_worker.join(timeout=1)

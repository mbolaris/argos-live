"""Short-lived, locally approved controls for the private monitor."""
import secrets
import subprocess
import threading
import time

from argoslive.ollama import Client


def approve(code):
    message = (f'Argos phone request    {code}\n\n'
               'Compare this number with your phone. Approve only your own request.\n'
               'Allows local model chat and Shakedown laps for 30 minutes.\n'
               'Expires in 60 seconds. Close to deny.')
    result = subprocess.run(['/usr/bin/xmessage', '-center', '-title', 'Argos phone pairing',
                             '-buttons', 'Deny:1,Approve:42', '-default', 'Deny',
                             '-timeout', '60', message], timeout=65)
    return result.returncode == 42


class Controls:
    def __init__(self, startup, start_lap, busy, prompt=approve, clock=time.monotonic):
        self.startup = startup
        self.start_lap = start_lap
        self.busy = busy
        self.prompt = prompt
        self.clock = clock
        self.lock = threading.Lock()
        self.work = threading.Lock()
        self.next_request = 0
        self.key = None
        self.expires = 0
        self.pending = False

    def request(self):
        with self.lock:
            now = self.clock()
            if now < self.next_request or (self.pending and now < self.expires):
                return 429, {'error': 'Wait a minute before requesting another code.'}
            self.next_request = now + 60
            key = secrets.token_urlsafe(32)
            code = f'{secrets.randbelow(1000000):06d}'
            self.key, self.expires, self.pending = key, now + 60, True
            threading.Thread(target=self._confirm, args=(key, code), daemon=True).start()
            return 202, {'key': key, 'code': code}

    def _confirm(self, key, code):
        try:
            accepted = self.prompt(code)
        except (OSError, subprocess.SubprocessError):
            accepted = False
        with self.lock:
            if key != self.key:
                return
            self.pending = False
            if accepted and self.clock() < self.expires:
                self.expires = self.clock() + 1800
            else:
                self.key = None

    def handle(self, action, key, body):
        if action == 'pair' and body == {}:
            return self.request()
        with self.lock:
            if not self.key or not secrets.compare_digest(self.key, key) or self.clock() >= self.expires:
                return 403, {'error': 'Pair again on the desktop.'}
            if action == 'disconnect':
                self.key = None
                self.pending = False
                return 200, {'state': 'closed'}
            if action == 'status':
                return 200, {'state': 'pending' if self.pending else 'ready',
                             'seconds': int(self.expires - self.clock())}
            if self.pending:
                return 403, {'error': 'Desktop approval required.'}
        if not self.work.acquire(blocking=False):
            return 409, {'error': 'A phone action is already running.'}
        try:
            if self.busy():
                return 409, {'error': 'An evaluation is active. Check Live feed.'}
            if action == 'lap' and set(body) == {'size'} and body['size'] in ('quick', 'standard', 'full'):
                self.start_lap(body['size'])
                return 202, {'state': 'started'}
            if action == 'chat' and set(body) == {'messages'}:
                messages = body['messages']
                if (isinstance(messages, list) and 1 <= len(messages) <= 9 and len(messages) % 2
                        and all(isinstance(m, dict) and set(m) == {'role', 'content'}
                                and m['role'] == ('assistant' if i % 2 else 'user')
                                and isinstance(m['content'], str) and 0 < len(m['content']) <= 4096
                                for i, m in enumerate(messages))):
                    state = self.startup.snapshot()
                    model = state.get('model')
                    if state.get('phase') != 'ready' or not model or 'cloud' in model.lower():
                        return 409, {'error': 'Start a local model on the desktop first.'}
                    client = Client(timeout=120)
                    info = client.show(model)
                    if info.get('remote_host') or info.get('remote_model') or not info.get('model_info'):
                        return 409, {'error': 'A local model is required.'}
                    reply = client.chat(model, messages, think=False,
                                        options={'num_predict': 512, 'num_ctx': 8192})
                    return 200, {'model': model, 'answer': reply['text'][:4096],
                                 'limited': reply['final'].get('done_reason') == 'length'}
            return 400, {'error': 'Unsupported phone request.'}
        finally:
            self.work.release()

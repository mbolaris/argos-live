"""Exercise the OpenClaw chat UI in a private Firefox profile in the VM."""
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import tempfile
import time
import uuid


class Marionette:
    def __init__(self, sock):
        self.sock = sock
        self.stream = sock.makefile('rb')
        self.sequence = 0
        if self.receive().get('marionetteProtocol') != 3:
            raise ValueError('Unsupported Firefox automation protocol')

    def receive(self):
        length = bytearray()
        while True:
            char = self.stream.read(1)
            if char == b':':
                break
            if not char or not char.isdigit() or len(length) >= 8:
                raise ValueError('Invalid Firefox automation frame')
            length.extend(char)
        size = int(length)
        if size > 8 * 1024 * 1024:
            raise ValueError('Firefox automation frame too large')
        raw = self.stream.read(size)
        if len(raw) != size:
            raise ValueError('Incomplete Firefox automation frame')
        return json.loads(raw)

    def command(self, name, params=None):
        self.sequence += 1
        raw = json.dumps([0, self.sequence, name, params or {}]).encode()
        self.sock.sendall(str(len(raw)).encode() + b':' + raw)
        kind, sequence, error, result = self.receive()
        if kind != 1 or sequence != self.sequence or error:
            raise ValueError('Firefox automation command failed: ' + name)
        return result

    def script(self, script):
        return self.command('WebDriver:ExecuteScript', {
            'script': script, 'args': [], 'newSandbox': True, 'sandbox': 'default',
            'line': 1, 'filename': 'argos-browser-check'})['value']


# The first full agent prompt is about 12,800 tokens; reading it on a hosted CPU
# took 280 and 289 seconds on December 22, 2026.
CHAT_REPLY_SECONDS = 600


def model_timings(home=None, temporary=None):
    """Return only numbers from the owned Ollama log, newest last; never prompt text."""
    # The image's seed model keeps its lease, and so its log, in a temporary directory.
    logs = [*(Path(home or Path.home()) / '.local/state/argos-live').rglob('ollama.log'),
            *Path(temporary or tempfile.gettempdir()).glob('argos-starter-*/**/ollama.log')]
    logs.sort(key=lambda path: path.stat().st_mtime)
    if not logs:
        return None
    with logs[-1].open('rb') as stream:
        stream.seek(0, os.SEEK_END)
        stream.seek(max(0, stream.tell() - 512 * 1024))
        tail = stream.read().decode('utf-8', 'replace')
    done = re.findall(r'prompt eval time =\s*([\d.]+) ms /\s*(\d+) tokens', tail)
    progress = re.findall(r'prompt processing, n_tokens =\s*(\d+), progress = ([\d.]+)', tail)
    return {'prompts': [{'seconds': round(float(ms) / 1000, 1), 'tokens': int(count)}
                        for ms, count in done[-6:]],
            'latest_progress': {'tokens': int(progress[-1][0]), 'fraction': float(progress[-1][1])}
            if progress else None}


def report_chat(driver, started, rendered):
    """Say whether a missing reply is slow, wrong or absent, without any chat text."""
    try:
        page = driver.script('''const n = q => document.querySelectorAll(q).length;
            return {user_groups: n('.chat-group.user'), assistant_groups: n('.chat-group.assistant'),
                assistant_characters: Array.from(document.querySelectorAll('.chat-group.assistant .chat-bubble'))
                    .reduce((t, e) => t + e.innerText.length, 0)};''')
    except (OSError, ValueError):
        page = None
    try:
        timings = model_timings()
    except OSError:
        timings = None
    print('ARGOS_C3_BROWSER_CHAT ' + json.dumps({'rendered': rendered,
        'elapsed_seconds': round(time.monotonic() - started, 1), 'page': page,
        'model_timings': timings}), flush=True)


def browser_chat_check(url):
    # The temporary browser has no owner profile and receives the token over
    # Marionette, keeping it out of process arguments and test output.
    with tempfile.TemporaryDirectory(prefix='argos-chat-browser-') as directory:
        profile = Path(directory)
        profile.chmod(0o700)
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1', 0))
            port = reserve.getsockname()[1]
        (profile / 'user.js').write_text(
            f'user_pref("marionette.port", {port});\n'
            'user_pref("app.update.auto", false);\n'
            'user_pref("datareporting.policy.dataSubmissionEnabled", false);\n')
        env = dict(os.environ, MOZ_HEADLESS='1')
        env.pop('MOZ_DISABLE_CONTENT_SANDBOX', None)
        process = subprocess.Popen(['firefox-esr', '--headless', '--no-remote', '--marionette',
                                    '--profile', str(profile)], env=env, start_new_session=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        sock = None
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    sock = socket.create_connection(('127.0.0.1', port), timeout=15)
                    break
                except OSError:
                    time.sleep(1)
            if sock is None:
                raise ValueError('Private Firefox automation did not start')
            sock.settimeout(180)
            driver = Marionette(sock)
            driver.command('WebDriver:NewSession', {'capabilities': {}})
            driver.command('WebDriver:Navigate', {'url': url})
            selector = 'textarea[enterkeyhint="enter"]'
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if driver.script('return Array.from(document.querySelectorAll(' + json.dumps(selector) +
                                 ')).some(e => !e.disabled && e.getBoundingClientRect().width > 0)'):
                    break
                time.sleep(2)
            else:
                raise ValueError('Firefox chat composer did not become available')
            element = driver.command('WebDriver:FindElement', {'using': 'css selector', 'value': selector})
            element_id = element['value']['element-6066-11e4-a52e-4f735466cecf']
            marker = 'ARGOS_BROWSER_OK_' + uuid.uuid4().hex[:12]
            driver.command('WebDriver:ElementSendKeys', {
                'id': element_id, 'text': 'Reply with exactly ' + marker + '\ue007'})
            # Require the unique marker inside a rendered assistant bubble.
            started = time.monotonic()
            next_report = started + 120
            while time.monotonic() < started + CHAT_REPLY_SECONDS:
                rendered = driver.script('return Array.from(document.querySelectorAll(".chat-group.assistant .chat-bubble"))'
                                       '.some(e => e.innerText.includes(' + json.dumps(marker) + '))')
                if rendered:
                    report_chat(driver, started, True)
                    driver.command('WebDriver:DeleteSession')
                    return True
                if time.monotonic() >= next_report:
                    report_chat(driver, started, False)
                    next_report += 120
                time.sleep(3)
            report_chat(driver, started, False)
            raise ValueError('Firefox chat did not render an assistant reply')
        finally:
            if sock is not None:
                sock.close()
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=10)

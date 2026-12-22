import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('browser_check', ROOT / 'scripts/qemu-browser-chat-check.py')
browser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(browser)


def frame(value):
    raw = json.dumps(value).encode()
    return str(len(raw)).encode() + b':' + raw


class SocketFixture:
    def __init__(self, data):
        self.stream = io.BytesIO(data)
        self.sent = []

    def makefile(self, mode):
        return self.stream

    def sendall(self, data):
        self.sent.append(data)


class BrowserProtocolTests(unittest.TestCase):
    def test_command_and_script(self):
        sock = SocketFixture(frame({'marionetteProtocol': 3}) + frame([1, 1, None, {'value': True}]))
        driver = browser.Marionette(sock)
        self.assertTrue(driver.script('return true'))
        size, body = sock.sent[0].split(b':', 1)
        self.assertEqual(int(size), len(body))
        self.assertEqual(json.loads(body)[:3], [0, 1, 'WebDriver:ExecuteScript'])

    def test_rejects_invalid_protocol_and_error(self):
        with self.assertRaises(ValueError):
            browser.Marionette(SocketFixture(frame({'marionetteProtocol': 2})))
        sock = SocketFixture(frame({'marionetteProtocol': 3}) + frame([1, 1, {'error': 'failure'}, None]))
        with self.assertRaisesRegex(ValueError, 'command failed'):
            browser.Marionette(sock).command('WebDriver:NewSession')

    def test_model_timings_are_numbers_only(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as temporary:
            self.assertIsNone(browser.model_timings(home, temporary))
            log = Path(temporary) / 'argos-starter-x/.argos-daemon-lease/ollama.log'
            log.parent.mkdir(parents=True)
            log.write_text('private prompt text\n'
                           'slot print_timing: id 0 | task 0 | prompt processing, n_tokens =  512, progress = 0.25, t = 3 s\n'
                           'slot print_timing: id 0 | task 0 | prompt eval time =  12500.00 ms /  2048 tokens (x)\n')
            self.assertEqual(browser.model_timings(home, temporary), {
                'prompts': [{'seconds': 12.5, 'tokens': 2048}],
                'latest_progress': {'tokens': 512, 'fraction': 0.25}})

    def test_rejects_truncated_frame(self):
        with self.assertRaises(ValueError):
            browser.Marionette(SocketFixture(b'20:{}'))

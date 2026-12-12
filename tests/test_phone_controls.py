"""Exercise the phone boundary without real inference or desktop prompts."""
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web.phone import Controls
from argoslive.web.remote_monitor import RemoteMonitorServer


class PhoneTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.start = Mock()
        self.button = threading.Event()
        self.startup = Mock()
        self.startup.snapshot.return_value = {'model': 'local', 'phase': 'ready'}
        self.controls = Controls(self.startup, self.start, lambda: False,
                                 lambda code: self.button.wait(3), lambda: self.now)
        self.addCleanup(self.button.set)

    def approved(self):
        key = self.controls.request()[1]['key']
        self.button.set()
        for _ in range(100):
            if not self.controls.pending:
                break
            time.sleep(.01)
        self.assertEqual(self.controls.handle('status', key, {})[1]['state'], 'ready')
        return key

    def test_approval_expiry_and_disconnect(self):
        c = self.controls
        key = c.request()[1]['key']
        self.assertEqual(c.handle('lap', key, {'size':'quick'})[0], 403)
        self.assertEqual(c.request()[0], 429)
        c.handle('disconnect', key, {})
        self.now += 61
        key = self.approved()
        self.assertEqual(c.handle('lap', 'wrong', {'size':'quick'})[0], 403)
        self.assertEqual(c.handle('lap', key, {'size':'custom'})[0], 400)
        self.assertEqual(c.handle('lap', key, {'size':'quick'})[0], 202)
        self.start.assert_called_once_with('quick')
        self.now += 1801
        self.assertEqual(c.handle('lap', key, {'size':'quick'})[0], 403)
        key = self.approved()
        c.handle('disconnect', key, {})
        self.assertEqual(c.handle('chat', key, {})[0], 403)

    def test_denial(self):
        self.controls.prompt = lambda code: False
        key = self.controls.request()[1]['key']
        for _ in range(100):
            if not self.controls.pending:
                break
            time.sleep(.01)
        self.assertIsNone(self.controls.key)
        self.assertEqual(self.controls.handle('lap', key, {'size':'quick'})[0], 403)

    @patch('argoslive.web.phone.Client')
    def test_chat_scoped_to_ready_local_model(self, client):
        key = self.approved()
        payload = {'messages':[{'role':'user','content':'Hello'}]}
        c = self.controls
        self.assertEqual(c.handle('chat', key, dict(payload, model='other'))[0], 400)
        client.return_value.show.return_value = {'remote_host':'remote'}
        self.assertEqual(c.handle('chat', key, payload)[0], 409)
        client.return_value.chat.assert_not_called()
        client.return_value.show.return_value = {'model_info':{'name':'local'}}
        client.return_value.chat.return_value = {'text':'Hello', 'final':{}}
        self.assertEqual(c.handle('chat', key, payload)[1]['answer'], 'Hello')
        c.busy = lambda: True
        self.assertEqual(c.handle('lap', key, {'size':'quick'})[0], 409)

    def test_identity_origin_and_body_required(self):
        with RemoteMonitorServer(proctor_campaign=None, store=None, port=0, allowed_login='owner') as server:
            server.controls = self.controls
            threading.Thread(target=server.serve_forever, daemon=True).start()
            host = '127.0.0.1:' + str(server.server_port)
            headers = {'Tailscale-User-Login':'owner','X-Forwarded-Proto':'https','Origin':'https://'+host,
                       'Content-Type':'application/json','X-Argos-Phone':'1'}
            url = 'http://' + host + '/api/phone/pair'
            try:
                for field in headers:
                    with self.assertRaises(HTTPError) as exc:
                        urlopen(Request(url, b'', {**headers,field:'wrong'}), timeout=3)
                    self.assertEqual(exc.exception.code, 403)
                    exc.exception.close()
                with urlopen(Request(url,b'{}',headers),timeout=3) as resp:
                    self.assertEqual(len(json.load(resp)['code']), 6)
            finally:
                server.shutdown()

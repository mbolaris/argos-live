"""Exercise the actual owner probe on disposable CI ports, never Toronado."""
import errno
from pathlib import Path
import socket
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/hands-off'))
from backend_socket import probe_backend_port, setup_failure_fields


class FailureEvidenceTests(unittest.TestCase):
    def test_errno_and_phase_survive_without_private_exception_data(self):
        error = OSError(errno.EADDRINUSE, 'private credential', '/private/file')
        self.assertEqual(setup_failure_fields(error, 'start-backend'), {
            'setup_phase': 'start-backend', 'error_type': 'OSError',
            'os_errno': errno.EADDRINUSE})
        fields = setup_failure_fields(ValueError('private credential'), '/private/phase')
        self.assertEqual(fields, {'setup_phase': 'unknown', 'error_type': 'setup-error',
                                  'os_errno': None})
        self.assertNotIn('private', repr(fields))

    def test_invalid_port_is_rejected_before_socket_creation(self):
        for port in (-1, 65536, True, '11434', None):
            with self.subTest(port=port), self.assertRaises(ValueError):
                probe_backend_port(port)


@unittest.skipUnless(sys.platform == 'linux', 'requires Linux TCP TIME_WAIT semantics')
class BackendPortTests(unittest.TestCase):
    def listener(self):
        server = socket.socket()
        self.addCleanup(server.close)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(('127.0.0.1', 0))
        server.listen(1)
        return server

    def test_probe_cannot_share_or_replace_a_live_listener(self):
        server = self.listener()
        address = server.getsockname()
        with self.assertRaises(OSError) as error:
            probe_backend_port(address[1])
        self.assertEqual(error.exception.errno, errno.EADDRINUSE)
        # The refused probe must leave the original listener usable.
        with socket.create_connection(address, timeout=2) as client:
            connection, _ = server.accept()
            connection.close()
            self.assertEqual(client.recv(1), b'')

    def test_time_wait_reproduces_old_failure_then_correct_probe_succeeds(self):
        server = self.listener()
        address = server.getsockname()
        with socket.create_connection(address, timeout=2) as client:
            connection, _ = server.accept()
            # Server closes first, leaving its endpoint in TIME_WAIT.
            connection.close()
            self.assertEqual(client.recv(1), b'')
        server.close()
        with socket.socket() as old_probe:
            with self.assertRaises(OSError) as error:
                old_probe.bind(address)
            self.assertEqual(error.exception.errno, errno.EADDRINUSE)
        self.assertEqual(probe_backend_port(address[1]), address[1])
        # A probe must release its socket rather than leave a listener behind.
        with socket.socket() as successor:
            successor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            successor.bind(address)
            successor.listen(1)

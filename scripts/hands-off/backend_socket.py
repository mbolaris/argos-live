"""Owner-side backend setup checks; never starts or adopts a service.

Remote operator scripts may embed these reviewed, standalone functions.
No runtime pin, workload state, recovery counter or listening socket is changed.
"""
import socket


def probe_backend_port(port):
    """Allow stopped TCP TIME_WAIT while refusing an occupied loopback port."""
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError('invalid-backend-port')
    with socket.socket() as probe:
        # Matches the installed owned_ollama startup check. Never set
        # SO_REUSEPORT: a live listener must continue to exclude this probe.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('127.0.0.1', port))
        return probe.getsockname()[1]


def setup_failure_fields(error, phase):
    """Bounded categories only; never include exception text, paths or CLI data."""
    phases = {'stop-original', 'check-gateway', 'start-backend', 'run-item',
              'check-gpu', 'drain-backend', 'verify-protected-state'}
    number = getattr(error, 'errno', None)
    return {'setup_phase': phase if phase in phases else 'unknown',
            'error_type': 'OSError' if isinstance(error, OSError) else 'setup-error',
            'os_errno': number if type(number) is int and 0 < number <= 65535 else None}

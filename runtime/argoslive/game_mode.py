"""Game mode: keep the graphics card free while the owner plays.

While it is on, no evaluation, exam or campaign may start, and any model that
gets loaded is unloaded again once it has finished answering. A test that is
already running is left to finish first. A restart turns Game mode off, so a
forgotten switch cannot hold tests for good.
"""
from datetime import datetime, timezone
from pathlib import Path
import threading
import time

from . import storage, workload
from .ollama import Client, OllamaError
from .pull_jobs import read_json, write_json

SAVED = '.local/state/argos-live/game-mode.json'
MESSAGE = 'Game mode is on, so nothing that needs the graphics card can start. Turn it off on the Home page first.'
CHECK_SECONDS = 5
# Windows cannot replace a file while another thread is reading it.
FILE_LOCK = threading.Lock()


def on(home):
    try:
        with FILE_LOCK:
            value = read_json(storage.safe_local(Path(home) / SAVED))
    except (OSError, ValueError):
        return False
    return value.get('on') is True and value.get('boot_id') == workload.current_boot_id()


def hold(home, cancel=None, seconds=1):
    """Wait between the steps of a longer run until the owner has finished playing."""
    while on(home) and not (cancel is not None and cancel.is_set()):
        time.sleep(seconds)


class GameMode:
    """The switch, and the thread that keeps models off the graphics card while it is on."""

    def __init__(self, home, *, client=None, busy=lambda: False, seconds=CHECK_SECONDS):
        self.home, self.busy, self.seconds = Path(home), busy, seconds
        self.client = client or Client(timeout=10)
        self.lock = threading.Lock()
        self.keeper = None
        self.wake = threading.Event()
        self.phase = 'off'
        if on(self.home):  # The dashboard restarted during a game.
            self._keep()

    def snapshot(self):
        with self.lock:
            return {'on': self.phase != 'off', 'phase': self.phase}

    def switch(self, value):
        if not isinstance(value, bool):
            raise ValueError('Game mode is either on or off')
        path = storage.safe_local(self.home / SAVED)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Saved before looking for running tests. A test takes the workload lock and then
        # reads this, so either it sees Game mode or Game mode sees the test.
        with FILE_LOCK:
            write_json(path, {'on': value, 'boot_id': workload.current_boot_id(),
                              'since': datetime.now(timezone.utc).isoformat(timespec='seconds')})
        if value:
            self._keep()
        else:
            with self.lock:
                self.phase = 'off'
        self.wake.set()
        return self.snapshot()

    def _keep(self):
        with self.lock:
            if self.phase == 'off':
                self.phase = 'clearing'
            if self.keeper is None or not self.keeper.is_alive():
                self.keeper = threading.Thread(target=self._run, daemon=True, name='argos-game-mode')
                self.keeper.start()

    def _run(self):
        while True:
            self.wake.clear()
            phase = self._clear() if on(self.home) else 'off'
            with self.lock:
                # Switching off and on again during a check must not lose the keeper.
                if not on(self.home):
                    self.phase, self.keeper = 'off', None
                    return
                self.phase = phase if phase != 'off' else 'clearing'
            self.wake.wait(self.seconds)

    def _clear(self):
        """waiting: a test still needs the card. clearing: a model is leaving. free: none is loaded."""
        try:
            if workload.held(self.home) or self.busy():
                return 'waiting'
            loaded = [row.get('name') or row.get('model') for row in self.client.ps().get('models') or []]
            for name in loaded:
                # Ollama lets a model finish the answer it is writing before it unloads.
                self.client.unload(name)
            return 'clearing' if loaded else 'free'
        except (OllamaError, OSError, ValueError, TypeError, AttributeError):
            return 'unknown'

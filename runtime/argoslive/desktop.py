"""Single-instance desktop dashboard with questionless local assistant startup."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .owned_gateway import private_log
from .owned_ollama import owns_port
from .pull_jobs import worker_lock
from .storage import safe_local
from .startup import Controller
from .lab import Controller as LabController
from .model_controls import Controller as ModelController
from .results import Store
from . import auto_climb, command_center, proctor_campaign
from .web.server import DashboardServer
from .web.remote_monitor import RemoteMonitorServer
from .web.benchmarks import View as BenchmarkView
from .shakedown.scorecard import View as ShakedownView
from .shakedown.controller import LapController
from .shakedown.queue import QueueController
from .web import models as model_view, status as status_view
from .web.status import read_json
from .ollama import NoRedirect


def process_identity(pid):
    raw = Path(f'/proc/{pid}/stat').read_text()
    return raw[raw.rfind(')') + 2:].split()[19]


def session_url(value):
    if not isinstance(value, dict) or value.get('schema') != 'argos-desktop-session/1':
        raise ValueError('Desktop session metadata needs review')
    url = urlsplit(value.get('url', ''))
    tokens = parse_qs(url.query, max_num_fields=2)
    token = tokens.get('token', [])
    if (url.scheme != 'http' or url.hostname != '127.0.0.1' or url.username or url.password or
            url.path != '/' or url.fragment or not url.port or list(tokens) != ['token'] or len(token) != 1 or
            not re.fullmatch(r'[A-Za-z0-9_-]{40,64}', token[0])):
        raise ValueError('Desktop session endpoint is invalid')
    return f'http://127.0.0.1:{url.port}', token[0]


def dashboard_url(url, view=None):
    """Build a known dashboard view URL without changing its session token."""
    if view is None:
        origin, token = session_url({'schema': 'argos-desktop-session/1', 'url': url})
        return f'{origin}/home?token={quote(token)}'
    if view != 'lab':
        raise ValueError('Unknown desktop view')
    origin, token = session_url({'schema': 'argos-desktop-session/1', 'url': url})
    return f'{origin}/?token={quote(token)}&view=lab#benchmarks-title'


def open_browser(url):
    browser = next((path for name in ('firefox-esr', 'firefox')
                    if (path := shutil.which(name))), None)
    if browser:
        command = [browser, '--new-window', url]
    else:
        opener = shutil.which('xdg-open')
        if not opener:
            raise ValueError('A desktop browser is unavailable')
        command = [opener, url]
    # Reconnects can request a different dashboard view while the default
    # Mission Control window remains open. Make that navigation visible instead
    # of relying on Firefox to replace or foreground an existing kiosk tab.
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reconnect(home, *, browser=open_browser, view=None):
    path = safe_local(home / '.local/state/argos-live/desktop-session.json')
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
        raise ValueError('Desktop session metadata must be owner-only')
    value = read_json(path)
    origin, token = session_url(value)
    pid = value.get('pid')
    if (type(pid) is not int or pid <= 0 or
            Path(f'/proc/{pid}').stat().st_uid != os.getuid() or
            process_identity(pid) != value.get('process_start') or not owns_port(pid, urlsplit(origin).port)):
        raise ValueError('Desktop session is unavailable; no service is adopted')
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(Request(origin + '/api/startup', headers={'X-Argos-Token': token}), timeout=3) as response:
        raw = response.read(65537)
    if len(raw) > 65536 or json.loads(raw).get('schema') != 'argos-startup/1':
        raise ValueError('Desktop session did not establish its identity')
    browser(dashboard_url(value['url'], view))


def start_first_model(home, controller, downloads, selection, stop):
    """Record that model selection awaits an owner-task need; never auto-upgrade on fit alone."""
    from . import first_model
    try:
        first_model.run(home, controller, downloads, selection, stop)
    except Exception:  # noqa: BLE001 - the owner can still choose a model from the dashboard
        pass


def serve(home, root, *, port=0, browser=open_browser, no_browser=False, controller=None, stop=None, view=None):
    from .model_selection import Controller as Selection, restore
    from . import assistant_trial, storage_view
    restore(home)
    # An unfinished assistant trial is reverted byte-exactly; one awaiting a decision stays.
    if assistant_trial.recover(home) == 'needs-review':
        raise ValueError('Assistant trial recovery needs review; no automatic startup')
    try:
        # Record retained reboot markers once per boot; failures stay visible as unknown.
        storage_view.record_reboot_evidence(home)
    except (OSError, ValueError, TypeError):
        pass
    controller = controller or Controller(home)
    stop = stop or threading.Event()
    path = safe_local(root / 'desktop-session.json')
    if path.exists():
        # A stale generated descriptor can be replaced, but never an owner file.
        session_url(read_json(path))
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
            raise ValueError('Existing desktop session metadata needs review')
    results = Store(home / '.local/share/argos-live/results')
    lab = LabController(controller, store=results)
    downloads = ModelController(controller, store=results)
    selection = Selection(controller, store=results)
    trial = assistant_trial.Controller(controller, home=home)
    auto_climb_controller = auto_climb.Controller(controller, home=home, selection=selection, downloads=downloads)
    from . import ssh_recovery
    ssh_recovery_controller = ssh_recovery.Controller(home=home)
    proctor_campaign_controller = proctor_campaign.Controller(
        controller, home=home, ssh_recovery=ssh_recovery_controller)
    storage_controller = storage_view.Controller(controller, home=home)
    command = command_center.Controller(home, results, lab=lab, storage=storage_controller)
    shakedown_view = ShakedownView(results, home=home)
    lap_controller = LapController(home)
    queue_controller = QueueController(home, results)
    # A separate loopback listener offers a private monitor. It
    # checks the identity headers added by Tailscale Serve and never shares the
    # operator dashboard's session token or mutation routes.
    try:
        remote_monitor = RemoteMonitorServer(proctor_campaign=proctor_campaign_controller,
                                             store=results, startup=controller,
                                             auto_climb=auto_climb_controller,
                                             lap_controller=lap_controller,
                                             queue_controller=queue_controller)
    except OSError:
        # A monitor port conflict must not prevent the local assistant from starting.
        remote_monitor = None
    with DashboardServer(port=port, startup=controller, lab=lab, downloads=downloads, selection=selection,
            storage=storage_controller, command=command, assistant_trial=trial, auto_climb=auto_climb_controller,
            proctor_campaign=proctor_campaign_controller,
            ssh_recovery=ssh_recovery_controller,
            benchmarks=BenchmarkView(results), shakedown=shakedown_view,
            lap_controller=lap_controller, queue_controller=queue_controller,
            models_provider=lambda: model_view.snapshot(home),
            status_provider=lambda: status_view.snapshot(home)) as server:
        if remote_monitor:
            from .web.phone import Controls
            from .web.remote_monitor import _activity_snapshot

            def start_phone_lap(size):
                if server.game_mode.snapshot()['on']:
                    raise ValueError('Game mode is on')
                with server.shakedown_lock:
                    worker = queue_controller.worker
                    if worker and worker.is_alive():
                        raise ValueError('Queue active')
                    lap_controller.start(size, None)

            remote_monitor.exam_room = server.exam_room
            remote_monitor.game_mode = server.game_mode
            remote_monitor.controls = Controls(controller, start_phone_lap,
                                                lambda: any(_activity_snapshot(remote_monitor)))
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
        monitor_worker = (threading.Thread(target=remote_monitor.serve_forever,
                           kwargs={'poll_interval': .2}, daemon=True, name='argos-remote-monitor')
                          if remote_monitor is not None else None)
        raw = (json.dumps({'schema': 'argos-desktop-session/1', 'pid': os.getpid(),
            'process_start': process_identity(os.getpid()), 'url': server.url}) + '\n').encode()
        temporary = safe_local(root / '.desktop-session-new')
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            inode = path.stat().st_ino
            worker.start()
            if monitor_worker is not None:
                monitor_worker.start()
            if not no_browser:
                browser(dashboard_url(server.url, view))
            controller.start()
            threading.Thread(target=start_first_model, args=(home, controller, downloads, selection, stop),
                             daemon=True, name='argos-first-model').start()
            stop.wait()
        finally:
            temporary.unlink(missing_ok=True)
            proctor_campaign_controller.close()
            ssh_recovery_controller.close()
            auto_climb_controller.close()
            trial.close()
            selection.close()
            downloads.close()
            lab.close()
            controller.close()
            if worker.is_alive():
                server.shutdown()
                worker.join(timeout=5)
            if monitor_worker is not None and monitor_worker.is_alive():
                remote_monitor.shutdown()
                monitor_worker.join(timeout=5)
            if remote_monitor is not None:
                remote_monitor.server_close()
            if path.exists() and path.stat().st_ino == locals().get('inode') and path.read_bytes() == raw:
                path.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=0, help='Loopback dashboard port; default chooses a free port')
    parser.add_argument('--no-browser', action='store_true', help='Run managed services without opening a browser')
    parser.add_argument('--model-lab', action='store_true',
                        help='Open the model lab without automatically handing off to chat')
    args = parser.parse_args(argv)
    if sys.platform != 'linux':
        raise ValueError('The managed desktop launcher requires Linux')
    home = safe_local(Path.home())
    root = safe_local(home / '.local/state/argos-live')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lease = safe_local(root / '.desktop-lease')
    lease.mkdir(mode=0o700, exist_ok=True)
    for path in (root, lease):
        if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
            raise ValueError('Desktop runtime directories must be owner-only')
    lock = worker_lock(lease)
    try:
        lock.__enter__()
    except ValueError:
        reconnect(home, browser=(lambda url: None) if args.no_browser else open_browser,
                  view='lab' if args.model_lab else None)
        return 0
    stop = threading.Event()
    prior = {sig: signal.signal(sig, lambda *args: stop.set()) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        # Mission Control is the default destination. The owner chooses when to
        # open the conversation using its explicit Talk to Argos action.
        controller = Controller(home, auto_open_chat=False)
        serve(home, root, port=args.port, no_browser=args.no_browser, stop=stop,
              controller=controller, view='lab' if args.model_lab else None)
    except Exception:
        # Native private logs explain failures; never print a tokenized URL.
        import traceback
        with private_log(root / 'startup.log') as log:
            log.write(traceback.format_exc().encode()[-65536:])
        raise ValueError('Desktop startup failed; inspect private startup.log') from None
    finally:
        for sig, handler in prior.items():
            signal.signal(sig, handler)
        lock.__exit__(None, None, None)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

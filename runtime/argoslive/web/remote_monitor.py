"""Private monitor with optional desktop-approved controls for Tailscale Serve."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from argoslive.web import telemetry, test_view

ASSETS = Path(__file__).with_name('static')
PORT = 8766


def evaluation_settings(store, run_id):
    """Project recorded evaluation controls, never prompts or configuration secrets."""
    try:
        run = store.load(run_id)
        settings = run.get('settings') or {}
        model = settings.get('model') or {}
        metadata = model.get('metadata') or {}
        generation = settings.get('configured_generation') or {}
        scopes = {}
        allowed = {'temperature', 'topP', 'maxTokens', 'seed', 'num_ctx', 'num_predict', 'think', 'thinking',
                   'contextTokens', 'thinkingDefault', 'top_k', 'top_p', 'min_p'}
        for name in ('defaults', 'default_params', 'model_params', 'agent_params', 'agent_model_params', 'provider_model_params'):
            values = generation.get(name)
            if not isinstance(values, dict):
                continue
            safe = {}
            for key, value in values.items():
                if key not in allowed:
                    continue
                if type(value) is bool or type(value) in (int, float) and math.isfinite(value):
                    safe[key] = value
                elif key in ('think', 'thinking', 'thinkingDefault') and value in ('off', 'none', 'disabled', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'adaptive', 'ultra'):
                    safe[key] = value
            if safe:
                scopes[name] = safe
        return {'run_id': run.get('id'), 'suite_version': run.get('suite_version'), 'model': run.get('model'),
                'context_window': metadata.get('contextWindow') if type(metadata.get('contextWindow')) is int else None,
                'max_tokens': metadata.get('maxTokens') if type(metadata.get('maxTokens')) is int else None,
                'execution_path': 'isolated; tools denied' if settings.get('execution_path') == 'openclaw embedded; ephemeral state; tools denied; v2' else 'see run record',
                'configured_generation': scopes}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def _elapsed_from_stamp(value):
    if not isinstance(value, str):
        return None
    try:
        started = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        return max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
    except (ValueError, OverflowError):
        return None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _label(value, limit=120):
    return value[:limit] if isinstance(value, str) else ''


def _activity_snapshot(server):
    """Return a secret-free projection of the one currently active workload."""
    activities = []
    campaign = server.proctor_campaign.snapshot() if server.proctor_campaign else {}
    if campaign.get('active') is True:
        progress = campaign.get('progress') if isinstance(campaign.get('progress'), dict) else {}
        runs = progress.get('evaluation_runs') if isinstance(progress.get('evaluation_runs'), list) else []
        run = runs[-1] if runs and isinstance(runs[-1], dict) else {}
        current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
        items = run.get('items') if isinstance(run.get('items'), list) else []
        scores = [item.get('score') for item in items
                  if isinstance(item, dict) and type(item.get('score')) is int and item['score'] in (0, 1)]
        activities.append({
            'kind': 'campaign', 'label': 'Campaign',
            'title': ' · '.join(value for value in (_label(campaign.get('measurement_suite')),
                                                    _label(campaign.get('model'))) if value) or 'Campaign',
            'state': _label(campaign.get('phase')) or 'running',
            'stage': _label(progress.get('stage')),
            'elapsed_seconds': _count(campaign.get('elapsed_seconds')),
            'completed': _count(run.get('completed')),
            'total': _count(run.get('total')),
            'correct': _count(run.get('correct')) if _count(run.get('scored_total')) is not None else
                       sum(scores),
            'scored_total': _count(run.get('scored_total')) if _count(run.get('scored_total')) is not None
                            else len(scores),
            'pass_streak': _count(run.get('pass_streak')) if _count(run.get('pass_streak')) is not None
                           else _streaks(scores)[0],
            'miss_streak': _count(run.get('miss_streak')) if _count(run.get('miss_streak')) is not None
                           else _streaks(scores)[1],
            'current': {key: _label(current.get(key), 128) for key in ('item_id', 'category', 'state')
                        if isinstance(current.get(key), str)},
        })

    auto_climb = server.auto_climb.snapshot() if server.auto_climb else {}
    if auto_climb.get('active') is True:
        progress = auto_climb.get('progress') if isinstance(auto_climb.get('progress'), dict) else {}
        current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
        receipt_rows = auto_climb.get('receipts') if isinstance(auto_climb.get('receipts'), list) else []
        receipts = [item for item in receipt_rows if isinstance(item, dict)]
        scores = [1 if item.get('passed') is True else 0 for item in receipts
                  if type(item.get('passed')) is bool]
        active_model = auto_climb.get('active_model') if isinstance(auto_climb.get('active_model'), dict) else {}
        label = _label(progress.get('label')) or _label(progress.get('side')) or 'Experiment'
        current_projection = {key: _label(current.get(source), limit) for key, source, limit in
                             (('item_id', 'id', 128), ('category', 'kind', 80))
                             if isinstance(current.get(source), str)}
        if current_projection:
            latest = progress.get('latest') if isinstance(progress.get('latest'), dict) else {}
            current_projection['state'] = 'scored' if latest.get('id') == current.get('id') else 'thinking'
        activities.append({
            'kind': 'auto-climb', 'label': 'Auto Climb',
            'title': ' · '.join(value for value in (label, _label(active_model.get('model'))) if value),
            'state': _label(auto_climb.get('phase')) or 'running',
            'stage': _label(auto_climb.get('phase')),
            'elapsed_seconds': _elapsed_from_stamp(auto_climb.get('session_started_at')),
            'completed': _count(progress.get('done')),
            'total': _count(progress.get('total')),
            'correct': sum(scores), 'scored_total': len(scores),
            'pass_streak': _streaks(scores)[0], 'miss_streak': _streaks(scores)[1],
            'current': current_projection,
        })

    lap_controller = server.lap_controller
    lap = lap_controller.snapshot() if lap_controller else {}
    if lap.get('state') in ('running', 'cancelling'):
        progress = lap.get('progress') if isinstance(lap.get('progress'), dict) else {}
        stage = _label(lap.get('stage'))
        scoring = not stage.startswith('speed:')
        activities.append({
            'kind': 'lap', 'label': 'Shakedown lap',
            'title': stage.replace(':', ' · ') or 'Shakedown lap',
            'state': _label(lap.get('state')),
            'stage': stage,
            'elapsed_seconds': _elapsed_from_stamp(lap.get('started_at')),
            'completed': _count(progress.get('completed')),
            'total': _count(progress.get('total')),
            'correct': _count(progress.get('correct')) if scoring else None,
            'scored_total': _count(progress.get('scored_total')),
            'pass_streak': _count(progress.get('pass_streak')) if scoring else None,
            'miss_streak': _count(progress.get('miss_streak')) if scoring else None,
            'current': {key: _label(progress.get(source), limit) for key, source, limit in
                        (('item_id', 'current_item_id', 128), ('category', 'current_category', 80),
                         ('state', 'current_state', 32))
                        if isinstance(progress.get(source), str)},
        })

    queue_controller = server.queue_controller
    queue = queue_controller.snapshot() if queue_controller else {}
    if queue.get('state') == 'running':
        entries = queue.get('entries') if isinstance(queue.get('entries'), list) else []
        progress = queue.get('active_progress') if isinstance(queue.get('active_progress'), dict) else {}
        position = _count(queue.get('position')) or 0
        current_queue_step = _label(progress.get('suite') or progress.get('stage'))
        scoring = progress.get('stage') != 'speed'
        queue_title = (f'Lap {position} of {len(entries)}' if position else 'Preparing queue')
        if current_queue_step:
            queue_title += ' · ' + current_queue_step
        activities.append({
            'kind': 'queue', 'label': 'Shakedown queue',
            'title': queue_title,
            'state': 'running', 'stage': _label(progress.get('stage')),
            'elapsed_seconds': _elapsed_from_stamp(queue.get('started_at')),
            'completed': _count(progress.get('completed')),
            'total': _count(progress.get('total')),
            'correct': _count(progress.get('correct')) if scoring else None,
            'scored_total': _count(progress.get('scored_total')),
            'pass_streak': _count(progress.get('pass_streak')) if scoring else None,
            'miss_streak': _count(progress.get('miss_streak')) if scoring else None,
            'current': {key: _label(progress.get(source), limit) for key, source, limit in
                        (('item_id', 'current_item_id', 128), ('category', 'current_category', 80),
                         ('state', 'current_state', 32))
                        if isinstance(progress.get(source), str)},
        })
    if len(activities) == 1:
        return activities[0], []
    if len(activities) > 1:
        return None, [{'kind': item['kind'], 'label': item['label']} for item in activities]
    return None, []


def _streaks(scores):
    passed = missed = 0
    for score in reversed(scores):
        if score == 1 and missed == 0:
            passed += 1
        elif score == 0 and passed == 0:
            missed += 1
        else:
            break
    return passed, missed


def watch_payload(server):
    activity, concurrent = _activity_snapshot(server)
    store = getattr(server, 'store', None)
    if store is None:
        store = server.benchmarks.store
    with server.watch_cache_lock:
        cached = server.watch_cache
        if cached is not None and time.monotonic() - cached['at'] < 10:
            recent, bests = cached['recent'], cached['bests']
        else:
            from argoslive import proctor_match
            from argoslive.shakedown.personal_best import best_run_ids
            recent = proctor_match.recent(store, limit=5)
            home = server.lap_controller.home if server.lap_controller else Path.home()
            try:
                best_ids = best_run_ids(home)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                best_ids = set()
            for row in recent:
                row['personal_best'] = row.get('run_id') in best_ids
            bests = []
            for run_id in best_ids:
                try:
                    run = store.load(run_id)
                    summary = run.get('summary') if isinstance(run.get('summary'), dict) else {}
                    bests.append({'suite_version': _label(run.get('suite_version'), 160),
                                  'slice_name': _label(run.get('slice_name'), 32),
                                  'correct': _count(summary.get('correct')),
                                  'total': _count(summary.get('total')),
                                  'created': _label(run.get('created'), 64)})
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    continue
            bests.sort(key=lambda row: row['created'], reverse=True)
            recent, bests = recent[:5], bests[:5]
            server.watch_cache = {'at': time.monotonic(), 'recent': recent, 'bests': bests}
    return {'schema': 'argos-monitor-watch/1', 'activity': activity,
            'concurrent': concurrent, 'recent_results': recent, 'personal_bests': bests}


def tailscale_login():
    """Return the local Tailnet account identity, or None when unavailable."""
    executable = shutil.which('tailscale')
    if not executable:
        return None
    try:
        result = subprocess.run([executable, 'status', '--json'], capture_output=True,
                                text=True, timeout=4, check=True)
        value = json.loads(result.stdout)
        if value.get('BackendState') != 'Running':
            return None
        profile = (value.get('Self') or {}).get('UserProfile') or {}
        login = profile.get('LoginName')
        if isinstance(login, str) and login and len(login) <= 254:
            return login
        # Newer Tailscale status JSON can omit Self.UserProfile even while the
        # node is authenticated. Resolve the local node through whois instead
        # of failing closed with a permanent None identity.
        addresses = (value.get('Self') or {}).get('TailscaleIPs') or value.get('TailscaleIPs') or []
        for address in addresses:
            if not isinstance(address, str) or not address:
                continue
            whois = subprocess.run([executable, 'whois', '--json', address],
                                   capture_output=True, text=True, timeout=4, check=True)
            identity = json.loads(whois.stdout)
            profile = identity.get('UserProfile') or {}
            login = profile.get('LoginName')
            if isinstance(login, str) and login and len(login) <= 254:
                return login
        return None
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        return None


class RemoteMonitorServer(ThreadingHTTPServer):
    """Private activity projections and separately authorized phone controls."""
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, *, proctor_campaign, store, startup=None, auto_climb=None,
                 lap_controller=None, queue_controller=None, host='127.0.0.1', port=PORT,
                 allowed_login=None):
        if host != '127.0.0.1' or type(port) is not int or not 0 <= port <= 65535:
            raise ValueError('Remote monitor must bind to loopback')
        self.proctor_campaign = proctor_campaign
        self.startup = startup
        self.auto_climb = auto_climb
        self.lap_controller = lap_controller
        self.queue_controller = queue_controller
        self.store = store
        self.watch_cache_lock = threading.Lock()
        self.watch_cache = None
        # Fail closed until Tailscale is installed, authenticated, and the account
        # identity can be established. The listener remains loopback-only.
        self.controls = None
        self.allowed_login = allowed_login if allowed_login is not None else tailscale_login()
        super().__init__((host, port), RemoteMonitorHandler)


class RemoteMonitorHandler(BaseHTTPRequestHandler):
    server_version = 'ArgosReadOnlyMonitor'
    routes = {
        '/controls': ('controls.html', 'text/html; charset=utf-8'),
        '/controls.css': ('controls.css', 'text/css; charset=utf-8'),
        '/controls.js': ('controls.js', 'text/javascript; charset=utf-8'),
        '/navigation.js': ('navigation.js', 'text/javascript; charset=utf-8'),
        '/navigation.css': ('navigation.css', 'text/css; charset=utf-8'),
        '/tests': ('tests.html', 'text/html; charset=utf-8'),
        '/tests.css': ('tests.css', 'text/css; charset=utf-8'),
        '/tests.js': ('tests.js', 'text/javascript; charset=utf-8'),
        '/': ('monitor.html', 'text/html; charset=utf-8'),
        '/monitor.js': ('monitor.js', 'text/javascript; charset=utf-8'),
        '/monitor.css': ('monitor.css', 'text/css; charset=utf-8'),
        '/favicon.svg': ('favicon.svg', 'image/svg+xml'),
    }

    def log_message(self, *_args):
        # Do not retain health or campaign request details.
        pass

    def reply(self, status, body, content_type='application/json; charset=utf-8'):
        if isinstance(body, dict):
            body = json.dumps(body, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        if self.command != 'HEAD':
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def authorized(self):
        allowed = self.server.allowed_login
        supplied = self.headers.get_all('Tailscale-User-Login') or []
        if (not allowed or len(supplied) != 1 or supplied[0] != allowed or
                self.client_address[0] not in ('127.0.0.1', '::1') or
                self.headers.get('X-Forwarded-Proto') != 'https'):
            self.reply(403, {'error': 'Private monitor access required'})
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        parsed = urlsplit(self.path)
        if parsed.scheme or parsed.netloc or parsed.fragment:
            self.reply(400, {'error': 'Invalid request target'})
            return
        path = parsed.path
        if path in self.routes:
            filename, mime = self.routes[path]
            try:
                body = (ASSETS / filename).read_bytes()
            except OSError:
                self.reply(503, {'error': 'Monitor page unavailable'})
                return
            if path in ('/', '/tests'):
                body = body.replace(b'__SESSION_TOKEN__', b'').replace(b'<body>', b'<body data-watch-only>')
            self.reply(200, body, mime)
            return
        if parsed.query:
            self.reply(400, {'error': 'Unexpected monitor query'})
            return
        if path == '/api/tests':
            try:
                data = test_view.snapshot()
                for row in data['rows']:
                    for report in row:
                        if report:
                            report['file'] = 'Private monitor'
                self.reply(200, data)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Test reports unavailable'})
            return
        if path == '/api/telemetry':
            sample = telemetry.snapshot()
            try:
                state = self.server.startup.snapshot() if self.server.startup else {}
                metrics = state.get('metrics') or {}
                sample['assistant'] = {'phase': state.get('phase'), 'model': state.get('model'),
                    'generation_tokens_per_second': metrics.get('generation_tokens_per_second'),
                    'time_to_first_token_seconds': metrics.get('time_to_first_token_seconds')}
            except (OSError, ValueError, TypeError, AttributeError):
                sample['assistant'] = None
            self.reply(200, sample)
            return
        if path == '/api/monitor/campaign':
            try:
                state = (self.server.proctor_campaign.snapshot()
                         if self.server.proctor_campaign else {})
                progress = state.get('progress') if isinstance(state.get('progress'), dict) else {}
                current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
                result = state.get('result') if isinstance(state.get('result'), dict) else {}
                campaign = result.get('campaign') if isinstance(result.get('campaign'), dict) else {}
                runs = progress.get('evaluation_runs') if isinstance(progress.get('evaluation_runs'), list) else []
                latest_run = next((row.get('run_id') for row in reversed(runs) if isinstance(row, dict) and isinstance(row.get('run_id'), str)), None)
                fields = ('run_id', 'suite', 'suite_version', 'model', 'completed', 'total',
                          'correct', 'format_errors', 'no_answers', 'wrong_answers', 'run_state')
                payload = {
                    'schema': 'argos-monitor-campaign/1', 'available': bool(self.server.proctor_campaign),
                    'active': state.get('active'), 'phase': state.get('phase'),
                    'elapsed_seconds': state.get('elapsed_seconds'), 'model': state.get('model'),
                    'measurement_suite': state.get('measurement_suite'),
                    'assistant_ready': state.get('assistant_ready'),
                    'failure_code': state.get('failure_code'), 'failure_stage': state.get('failure_stage'),
                    'progress': {key: progress.get(key) for key in
                                 ('stage', 'turn', 'total', 'saved_evaluation_count', 'audit_status', 'current_elapsed_seconds')},
                    'steps': [{key: step.get(key) for key in ('tool', 'status', 'step_status', 'resolution', 'passed')}
                              for step in progress.get('campaign_steps', [])[-12:] if isinstance(step, dict)],
                    'recorded_settings': evaluation_settings(self.server.store, latest_run) if latest_run else None,
                    'current': {key: current.get(key) for key in ('run_id', 'item_id', 'category', 'state')},
                    'evaluation_runs': [{key: row.get(key) for key in fields if key in row}
                                        for row in progress.get('evaluation_runs', [])
                                        if isinstance(row, dict)],
                    'result': {key: result.get(key) for key in ('status', 'failure_code')},
                    'result_campaign': {key: campaign.get(key) for key in
                                        ('outcome', 'audit_status', 'saved_evaluation_ids', 'missing')},
                }
                self.reply(200, payload)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Campaign status unavailable'})
            return
        if path == '/api/monitor/watch':
            try:
                self.reply(200, watch_payload(self.server))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Live activity feed unavailable'})
            return
        if path == '/api/monitor/results':
            try:
                from argoslive import proctor_match
                fields = ('run_id', 'created', 'suite', 'suite_version', 'state',
                          'complete', 'correct', 'scored_total', 'partitions', 'model', 'median_latency_seconds')
                rounds = [{key: row.get(key) for key in fields}
                          for row in proctor_match.recent(self.server.store, limit=6)]
                for row in rounds:
                    row['recorded_settings'] = evaluation_settings(self.server.store, row.get('run_id'))
                self.reply(200, {'schema': 'argos-monitor-results/1', 'rounds': rounds})
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Saved results unavailable'})
            return
        self.reply(404, {'error': 'Unknown read-only monitor route'})

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        controls = self.server.controls
        if not controls or not self.path.startswith('/api/phone/'):
            self.reply(405, {'error': 'Action unavailable'})
            return
        if not self.authorized():
            return
        host = self.headers.get('Host', '')
        if (not host or self.headers.get_all('Origin') != ['https://' + host]
                or self.headers.get_all('X-Argos-Phone') != ['1']
                or self.headers.get_all('Content-Type') != ['application/json']
                or self.headers.get('Transfer-Encoding') is not None):
            self.reply(403, {'error': 'Private same-origin request required'})
            return
        try:
            lengths = self.headers.get_all('Content-Length') or []
            if len(lengths) != 1 or not 1 <= int(lengths[0]) <= 32768:
                raise ValueError
            self.connection.settimeout(5)
            body = json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(body, dict):
                raise ValueError
            action = self.path.removeprefix('/api/phone/')
            code, result = controls.handle(action, self.headers.get('X-Phone-Key', ''), body)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, RecursionError):
            code, result = 409, {'error': 'Action unavailable. Check the desktop and Live feed.'}
        self.reply(code, result)

    def reject_write(self):
        self.reply(405, {'error': 'Action unavailable'})

    do_PUT = reject_write
    do_PATCH = reject_write
    do_DELETE = reject_write
    do_OPTIONS = reject_write

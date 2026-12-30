"""Loopback dashboard foundation. No model/configuration mutation endpoints."""
import argparse
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import ProxyHandler, build_opener

from argoslive import addons, evolution, game_mode
from argoslive.evaluation_context import chat_has_own_model, chat_model
from argoslive.ability import object_pairs
from argoslive.web import status as live_status
from argoslive.web import telemetry as live_telemetry
from argoslive.web import arena_view, faceoff, improve, models, play, practice_view, suite_scores, test_view, tuneup, workspace
from argoslive.web.archive import ArchiveView
from argoslive.web.benchmarks import View as BenchmarkView
from argoslive.shakedown.scorecard import View as ShakedownView
from argoslive.shakedown.controller import LapController
from argoslive.shakedown.queue import QueueController
from argoslive.shakedown.export import Exporter as ShakedownExporter
from argoslive.shakedown import packs as benchmark_packs
from argoslive.proctor.exam_room import View as ProctorExamRoomView

ASSETS = Path(__file__).with_name('static')
FILES = {**workspace.ASSETS, '/': ('index.html', 'text/html; charset=utf-8'),
         '/settings': ('index.html', 'text/html; charset=utf-8'),
         '/improve': ('index.html', 'text/html; charset=utf-8'),
         '/faceoff': ('faceoff.html', 'text/html; charset=utf-8'),
         '/faceoff.js': ('faceoff.js', 'text/javascript; charset=utf-8'),
         '/tuneup': ('tuneup.html', 'text/html; charset=utf-8'),
         '/tuneup.js': ('tuneup.js', 'text/javascript; charset=utf-8'),
         '/navigation.js': ('navigation.js', 'text/javascript; charset=utf-8'),
         '/navigation.css': ('navigation.css', 'text/css; charset=utf-8'),
         '/tests': ('tests.html', 'text/html; charset=utf-8'),
         '/tests.js': ('tests.js', 'text/javascript; charset=utf-8'),
         '/tests.css': ('tests.css', 'text/css; charset=utf-8'),
         '/practice': ('practice.html', 'text/html; charset=utf-8'),
         '/practice.js': ('practice.js', 'text/javascript; charset=utf-8'),
         '/practice.css': ('practice.css', 'text/css; charset=utf-8'),
         '/suite-scores.js': ('suite-scores.js', 'text/javascript; charset=utf-8'),
         '/archive.css': ('archive.css', 'text/css; charset=utf-8'),
         '/archive.js': ('archive.js', 'text/javascript; charset=utf-8'),
         '/archive': ('archive.html', 'text/html; charset=utf-8'),
         '/archive.html': ('archive.html', 'text/html; charset=utf-8'),
         '/favicon.svg': ('favicon.svg', 'image/svg+xml'),
         '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
         '/style.css': ('style.css', 'text/css; charset=utf-8'),
         '/match.js': ('match.js', 'text/javascript; charset=utf-8'),
         '/match.css': ('match.css', 'text/css; charset=utf-8'),
         '/monitor': ('monitor.html', 'text/html; charset=utf-8'),
         '/atlas': ('atlas.html', 'text/html; charset=utf-8'),
         '/atlas.js': ('atlas.js', 'text/javascript; charset=utf-8'),
         '/atlas.css': ('atlas.css', 'text/css; charset=utf-8'),
         '/monitor.js': ('monitor.js', 'text/javascript; charset=utf-8'),
         '/monitor.css': ('monitor.css', 'text/css; charset=utf-8'),
         '/shakedown': ('shakedown.html', 'text/html; charset=utf-8'),
         '/shakedown.js': ('shakedown.js', 'text/javascript; charset=utf-8'),
         '/shakedown.css': ('shakedown.css', 'text/css; charset=utf-8'),
         '/prototype': ('prototype.html', 'text/html; charset=utf-8'),
         '/prototype.html': ('prototype.html', 'text/html; charset=utf-8'),
         '/prototype.js': ('prototype.js', 'text/javascript; charset=utf-8'),
         '/prototype.css': ('prototype.css', 'text/css; charset=utf-8')}


LIBRARY = 'http://127.0.0.1:8090/'
# Buttons that put a model to work. Game mode turns them away with a reason.
NEEDS_THE_CARD = frozenset((
    '/api/faceoff/start', '/api/tuneup/start', '/api/models/select', '/api/proctor-campaign/start',
    '/api/shakedown/lap/start', '/api/shakedown/queue/start', '/api/assistant-trial/start',
    '/api/lab/start', '/api/lab/start-documents', '/api/lab/task',
    '/api/auto-climb/start', '/api/auto-climb/resume', '/api/auto-climb/try-now', '/api/auto-climb/start-harder-practice'))


def library_answers(url=LIBRARY):
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=1.5) as response:
            return b'<title>Argos Library</title>' in response.read(4096)
    except (OSError, ValueError, HTTPException):
        return False


class DashboardServer(ThreadingHTTPServer):
    request_queue_size = 64  # The default of 5 turns pages away when several open at once.
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, host='127.0.0.1', port=8765, *, status_provider=live_status.snapshot,
                 chat_provider=None, models_provider=models.snapshot, benchmarks=None, startup=None, lab=None, downloads=None, selection=None, storage=None, command=None, assistant_trial=None, auto_climb=None, proctor_campaign=None, ssh_recovery=None, shakedown=None, lap_controller=None, queue_controller=None, pack_downloads=None, exam_room=None, archive=None):
        # Explicit IPv4 loopback prevents wildcard, DNS and LAN binding surprises.
        if host != '127.0.0.1':
            raise ValueError('Dashboard bind must be 127.0.0.1')
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError('Invalid dashboard port')
        self.token = secrets.token_urlsafe(32)
        self.startup = startup
        self.lab = lab
        self.downloads = downloads
        self.selection = selection
        self.assistant_trial = assistant_trial
        self.archive = archive or ArchiveView()
        self.auto_climb = auto_climb
        self.proctor_campaign = proctor_campaign
        self.ssh_recovery = ssh_recovery
        self.storage = storage
        self.command = command
        self.status_provider = status_provider
        self.models_provider = models_provider
        self.benchmarks = benchmarks or BenchmarkView()
        owner_home = (proctor_campaign.home if proctor_campaign and hasattr(proctor_campaign, 'home') else
                      shakedown.home if shakedown and hasattr(shakedown, 'home') else
                      exam_room.home if exam_room and hasattr(exam_room, 'home') else Path.home())
        self.owner_home = owner_home
        # Both load models onto the one graphics card, so only one of them runs at a time.
        working = lambda game: game.worker is not None and game.worker.is_alive()
        self.face_off = faceoff.FaceOff(owner_home, busy=lambda: working(self.tune_up))
        self.tune_up = tuneup.TuneUp(owner_home, busy=lambda: working(self.face_off))
        self.game_mode = game_mode.GameMode(owner_home, busy=lambda: (
            working(self.face_off) or working(self.tune_up) or getattr(startup, 'lab_active', False) is True))
        self.shakedown = shakedown or ShakedownView(self.benchmarks.store, home=owner_home)
        self.exam_room = exam_room or ProctorExamRoomView(owner_home)
        self.lap_controller = lap_controller or LapController(owner_home)
        self.queue_controller = queue_controller or QueueController(owner_home, self.shakedown.store)
        self.shakedown_exporter = ShakedownExporter(self.shakedown.store, self.shakedown, home=owner_home)
        self.shakedown_lock = threading.RLock()
        self.watch_cache_lock = threading.Lock()
        self.watch_cache = None
        self.pack_downloads = pack_downloads or benchmark_packs.Downloads(owner_home)
        self.chat_provider = chat_provider or (lambda: live_status.chat_url(Path.home() / '.openclaw/openclaw.json'))
        super().__init__((host, port), Handler)

    @property
    def origin(self):
        return f'http://127.0.0.1:{self.server_port}'

    @property
    def url(self):
        return self.origin + '/?token=' + quote(self.token)


class Handler(BaseHTTPRequestHandler):
    server_version = 'ArgosDashboard'

    def log_message(self, *args):
        # Default access logging would expose the session token in request URLs.
        pass

    def reply(self, status, body, content_type='application/json; charset=utf-8', *, head=False, download=None):
        if isinstance(body, dict):
            body = json.dumps(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        if download:
            self.send_header('Content-Disposition', 'attachment; filename="' + download + '"')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Connection', 'close')
        try:
            self.end_headers()
            self.close_connection = True
            if not head and self.command != 'HEAD':
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def authorized(self, *, mutation=False):
        expected_host = f'127.0.0.1:{self.server.server_port}'
        if self.headers.get_all('Host') != [expected_host]:
            self.reply(403, {'error': 'Invalid dashboard host'})
            return False
        origins = self.headers.get_all('Origin') or []
        if origins and origins != [self.server.origin]:
            self.reply(403, {'error': 'Cross-origin request rejected'})
            return False
        try:
            parsed = urlsplit(self.path)
            if parsed.scheme or parsed.netloc:
                raise ValueError('Absolute request target')
            query = parse_qs(parsed.query, max_num_fields=20)
        except ValueError:
            self.reply(400, {'error': 'Invalid request target'})
            return False
        tokens = self.headers.get_all('X-Argos-Token')
        # POSTs must carry a header token. A query alone cannot authorize mutation.
        if not tokens and not mutation:
            tokens = query.get('token')
        token = tokens[0] if tokens and len(tokens) == 1 else ''
        if not secrets.compare_digest(token.encode('utf-8'), self.server.token.encode('ascii')):
            self.reply(403, {'error': 'Session token required'})
            return False
        return True

    def do_GET(self, *, head=False):
        if not self.authorized():
            return
        path = urlsplit(self.path).path
        if path == '/library':
            # Argos Library is its own program and may not be installed here.
            target = LIBRARY if library_answers() else '/archive?token=' + quote(self.server.token)
            self.send_response(302)
            for name, value in (('Location', target), ('Content-Length', '0'), ('Cache-Control', 'no-store'),
                                ('Referrer-Policy', 'no-referrer'), ('Connection', 'close')):
                self.send_header(name, value)
            self.end_headers()
            self.close_connection = True
            return
        if path == '/api/play':
            try:
                self.reply(200, play.snapshot(self.server.owner_home), head=head)
            except (OSError, ValueError, TypeError, KeyError):
                self.reply(503, {'error': 'Puzzles unavailable'}, head=head)
            return
        if path == '/api/game-mode':
            self.reply(200, self.server.game_mode.snapshot(), head=head)
            return
        if path == '/api/tuneup':
            self.reply(200, self.server.tune_up.snapshot(), head=head)
            return
        if path == '/api/faceoff':
            self.reply(200, self.server.face_off.snapshot(), head=head)
            return
        if path == '/api/atlas':
            from .atlas import inventory
            try:
                self.reply(200, inventory(self.server.archive.root), head=head)
            except (OSError, ValueError, AttributeError):
                self.reply(503, {'error': 'Inventory unavailable'}, head=head)
            return
        if path == '/api/arena':
            try:
                self.reply(200, arena_view.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError):
                self.reply(503, {'error': 'Arena data unavailable'}, head=head)
            return
        if path == '/api/activity':
            try:
                self.reply(200, workspace.snapshot(self.server), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Activity unavailable'}, head=head)
            return
        if path == '/api/practice':
            try:
                self.reply(200, practice_view.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError):
                self.reply(503, {'error': 'Practice ledger unavailable'}, head=head)
            return
        if path == '/api/practice/live':
            try:
                self.reply(200, practice_view.live(), head=head)
            except (OSError, ValueError, TypeError, KeyError):
                self.reply(503, {'error': 'Live practice status unavailable'}, head=head)
            return
        if path == '/api/evolution' or path.startswith('/api/evolution/'):
            try:
                query = parse_qs(urlsplit(self.path).query, max_num_fields=4)
                if set(query) - {'token', 'at_seq'}:
                    self.reply(400, {'error': 'Unknown evolution parameter'}, head=head)
                    return
                if path == '/api/evolution':
                    self.reply(200, evolution.snapshot(self.server.owner_home, include_rehearsals=True), head=head)
                else:
                    # Argos's own experiment ids contain a colon, which browsers send as %3A.
                    exp_id = unquote(path.removeprefix('/api/evolution/'))
                    raw_seq = query.get('at_seq', [None])[0]
                    at_seq = None
                    if raw_seq is not None:
                        if not raw_seq.isdigit() or int(raw_seq) < 1:
                            self.reply(400, {'error': 'Invalid at_seq parameter'}, head=head)
                            return
                        at_seq = int(raw_seq)
                    view = evolution.experiment_view(exp_id, home=self.server.owner_home,
                                                     include_rehearsals=True, at_seq=at_seq)
                    if view is None:
                        self.reply(404, {'error': 'Experiment not found'}, head=head)
                    else:
                        self.reply(200, view, head=head)
            except evolution.EvolutionError as exc:
                self.reply(400, {'error': str(exc)}, head=head)
            except (OSError, ValueError, TypeError, KeyError):
                self.reply(503, {'error': 'Evolution history unavailable'}, head=head)
            return
        if path == '/api/tests':
            try:
                self.reply(200, test_view.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Test reports unavailable'}, head=head)
            return
        if path == '/api/suite-scores':
            try:
                self.reply(200, suite_scores.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Evaluation scores unavailable'}, head=head)
            return
        if path == '/api/archive/status':
            try:
                self.reply(200, self.server.archive.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Archive status unavailable'}, head=head)
            return
        elif path == '/api/archive/search':
            try:
                query = parse_qs(urlsplit(self.path).query, max_num_fields=20).get('q', [''])[0]
                self.reply(200, self.server.archive.search(query), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Core search unavailable'}, head=head)
            return
        elif path == '/api/archive/article':
            try:
                article_path = parse_qs(urlsplit(self.path).query, max_num_fields=20).get('path', [''])[0]
                self.reply(200, self.server.archive.article(article_path), head=head)
            except ValueError:
                self.reply(404, {'error': 'Curated article not found'}, head=head)
            except (OSError, UnicodeError, TypeError, KeyError, AttributeError, RuntimeError):
                self.reply(503, {'error': 'Curated article unavailable'}, head=head)
            return
        export_match = re.fullmatch(r'/api/shakedown/exports/([0-9a-f]{32})\.(json|svg|png)', path)
        if export_match:
            try:
                file_path = self.server.shakedown_exporter.file(*export_match.groups())
                mime = {'json': 'application/json; charset=utf-8',
                        'svg': 'image/svg+xml; charset=utf-8', 'png': 'image/png'}[export_match.group(2)]
                self.reply(200, file_path.read_bytes(), mime, head=head, download=file_path.name)
            except (OSError, ValueError):
                self.reply(404, {'error': 'Shakedown export not found'}, head=head)
            return
        if path == '/api/proctor-campaign':
            self.reply(200, self.server.proctor_campaign.snapshot() if self.server.proctor_campaign else {'available': False}, head=head)
            return
        if path.startswith('/api/proctor-match/'):
            # Read-only replay and comparison of saved rounds. Projections exclude
            # answer keys, scorer rules, session IDs and hardware details.
            from argoslive import proctor_match
            from argoslive.proctor_campaign import Refused
            campaign = self.server.proctor_campaign
            home = campaign.home if campaign else Path.home()
            store = self.server.benchmarks.store
            try:
                if path == '/api/proctor-match/recent':
                    self.reply(200, {'schema': proctor_match.SCHEMA, 'rounds': proctor_match.recent(store),
                                     'campaigns': campaign.history() if campaign else []}, head=head)
                elif path.startswith('/api/proctor-match/run/'):
                    self.reply(200, proctor_match.match(home, store, path.removeprefix('/api/proctor-match/run/')),
                               head=head)
                elif path.startswith('/api/proctor-match/campaign/') and campaign:
                    self.reply(200, campaign.record(path.removeprefix('/api/proctor-match/campaign/')), head=head)
                else:
                    self.reply(404, {'error': 'Unknown match route'}, head=head)
            except Refused as exc:
                self.reply(404, {'error': str(exc)}, head=head)
            except ValueError as exc:
                self.reply(404, {'error': str(exc) if str(exc) in (
                    'Benchmark run not found', 'A match replay is available for saved ability evaluations')
                    else 'Saved round unavailable'}, head=head)
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(409, {'error': 'Saved round unavailable'}, head=head)
            return
        if path == '/api/ssh-recovery':
            if not self.server.ssh_recovery:
                self.reply(200, {'available': False}, head=head)
            else:
                try:
                    self.reply(200, self.server.ssh_recovery.snapshot(), head=head)
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    self.reply(503, {'error': 'Paired SSH status unavailable'}, head=head)
            return
        if path == '/api/auto-climb':
            self.reply(200, self.server.auto_climb.snapshot() if self.server.auto_climb else {'available': False}, head=head)
            return
        if path == '/api/assistant-trial':
            self.reply(200, self.server.assistant_trial.snapshot() if self.server.assistant_trial else {'available': False}, head=head)
            return
        if path == '/api/headroom':
            # Read-only: built from saved runs, runs no model and changes nothing.
            try:
                if set(parse_qs(urlsplit(self.path).query, max_num_fields=2)) - {'token'}:
                    raise ValueError('Unknown headroom parameter')
                from argoslive import headroom
                self.reply(200, headroom.report(self.server.benchmarks.store, home=self.server.owner_home),
                           head=head)
            except ValueError as exc:
                self.reply(400, {'error': str(exc) if str(exc) == 'Unknown headroom parameter'
                                 else 'Headroom report unavailable'}, head=head)
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Headroom report unavailable'}, head=head)
            return
        if path == '/api/score-history':
            # Read-only: built from saved runs, runs no model and changes nothing.
            try:
                if set(parse_qs(urlsplit(self.path).query, max_num_fields=2)) - {'token'}:
                    self.reply(400, {'error': 'Unknown score history parameter'}, head=head)
                    return
                from argoslive import score_history
                self.reply(200, score_history.report(self.server.benchmarks.store), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Score history unavailable'}, head=head)
            return
        if path == '/api/score-history/compare':
            from argoslive import score_history
            self.reply(*score_history.compare_reply(self.server.benchmarks.store, urlsplit(self.path).query), head=head)
            return
        if path == '/api/shakedown/scorecard':
            try:
                query = parse_qs(urlsplit(self.path).query, max_num_fields=5)
                if set(query) - {'token', 'loadouts'}:
                    raise ValueError('Unknown scorecard parameter')
                pinned = []
                for group in query.get('loadouts', []):
                    pinned.extend(value for value in group.split(',') if value)
                if len(pinned) > 4 or any(len(value) != 24 or
                        any(char not in '0123456789abcdef' for char in value) for value in pinned):
                    raise ValueError('Choose up to four valid loadout IDs')
                self.reply(200, self.server.shakedown.scorecard(pinned), head=head)
            except ValueError as exc:
                self.reply(400, {'error': str(exc)}, head=head)
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Scorecard unavailable'}, head=head)
            return
        if path == '/api/shakedown/exam-room':
            try:
                query = parse_qs(urlsplit(self.path).query, max_num_fields=2)
            except ValueError:
                self.reply(400, {'error': 'Invalid exam room request'}, head=head)
                return
            if set(query) - {'token'}:
                self.reply(400, {'error': 'Unknown exam room parameter'}, head=head)
                return
            try:
                self.reply(200, self.server.exam_room.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error):
                self.reply(503, {'error': 'Exam room unavailable'}, head=head)
            return
        if path == '/api/shakedown/comparison':
            try:
                query = parse_qs(urlsplit(self.path).query, max_num_fields=3)
                if set(query) - {'token', 'previous'} or len(query.get('previous', [])) > 1:
                    raise ValueError('Unknown comparison parameter')
                previous = query.get('previous', [None])[0]
                if previous is not None and (len(previous) != 24 or
                        any(char not in '0123456789abcdef' for char in previous)):
                    raise ValueError('Choose a valid earlier loadout ID')
                self.reply(200, self.server.shakedown.comparison(previous), head=head)
            except ValueError as exc:
                self.reply(400, {'error': str(exc)}, head=head)
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Build comparison unavailable'}, head=head)
            return
        if path == '/api/shakedown/lap':
            try:
                self.reply(200, self.server.lap_controller.snapshot(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Shakedown lap status unavailable'}, head=head)
            return
        if path == '/api/shakedown/queue':
            self.reply(200, self.server.queue_controller.snapshot(), head=head)
            return
        if path == '/api/shakedown/packs':
            # Reads only local manifests and files; it works offline.
            try:
                downloads = self.server.pack_downloads
                self.reply(200, {'available': True, 'packs': downloads.overview(),
                                 'reviews': {value['pack']: downloads.review(value['pack'])
                                             for value in downloads.overview()},
                                 'download': downloads.snapshot()}, head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Benchmark packs unavailable'}, head=head)
            return
        if path == '/api/shakedown/queue/choices':
            try:
                self.reply(200, {'available': True, 'entries': self.server.queue_controller.choices()}, head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Saved build choices unavailable'}, head=head)
            return
        if path == '/api/models/selection':
            self.reply(200, self.server.selection.snapshot() if self.server.selection else {'available': False}, head=head)
        elif path == '/api/models/control':
            self.reply(200, self.server.downloads.snapshot() if self.server.downloads else {'available': False}, head=head)
        elif path == '/api/storage':
            if not self.server.storage:
                self.reply(200, {'available': False}, head=head)
            else:
                try:
                    self.reply(200, self.server.storage.snapshot(), head=head)
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    self.reply(503, {'error': 'Storage evidence unavailable'}, head=head)
        elif path == '/api/command-center':
            if not self.server.command:
                self.reply(200, {'available': False}, head=head)
            else:
                try:
                    self.reply(200, self.server.command.snapshot(), head=head)
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    self.reply(503, {'error': 'Command center unavailable'}, head=head)
        elif path == '/api/skill-map':
            if not self.server.command:
                self.reply(200, {'available': False}, head=head)
            else:
                try:
                    self.reply(200, self.server.command.skill_map() or {'available': False}, head=head)
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    self.reply(503, {'error': 'Skill map unavailable'}, head=head)
        elif path == '/api/lab':
            self.reply(200, self.server.lab.snapshot() if self.server.lab else {'available': False}, head=head)
        elif path == '/api/lab/recipes':
            from argoslive import recipe as recipe_mod
            selected = self.server.lab.snapshot().get('selected_recipe') if self.server.lab else None
            self.reply(200, {
                'presets': recipe_mod.list_presets(),
                'selected': selected,
            }, head=head)
        elif path == '/api/lab/events':
            if not self.server.lab:
                self.reply(200, {'available': False}, head=head)
            else:
                try:
                    query = parse_qs(urlsplit(self.path).query, max_num_fields=20)
                    after_str = query.get('after', ['0'])[0]
                    after = int(after_str) if after_str.isdigit() else 0
                    run_id = query.get('run', [None])[0]
                    if run_id is not None and (not isinstance(run_id, str) or len(run_id) > 64 or not run_id.isalnum()):
                        run_id = None
                    self.reply(200, self.server.lab.events_after(after, run_id=run_id), head=head)
                except (ValueError, OSError, TypeError):
                    self.reply(400, {'error': 'Invalid event parameters'}, head=head)
        elif path == '/api/improve':
            self.reply(200, improve.snapshot(self.server.startup.home if self.server.startup else None), head=head)
        elif path == '/api/startup':
            self.reply(200, {**self.server.startup.snapshot(), 'chat_model': chat_model(self.server.owner_home),
                             'chat_has_own_model': chat_has_own_model(self.server.owner_home)}
                       if self.server.startup else {'schema': 'argos-startup/1', 'managed': False}, head=head)
        elif path == '/api/benchmarks' or path.startswith('/api/benchmarks/'):
            try:
                if path == '/api/benchmarks':
                    self.reply(200, self.server.benchmarks.listing(), head=head)
                elif path in ('/api/benchmarks/compare', '/api/benchmarks/compare.csv'):
                    ids = parse_qs(urlsplit(self.path).query, max_num_fields=20).get('run', [])
                    if path.endswith('.csv'):
                        self.reply(200, self.server.benchmarks.csv(ids).encode('utf-8'),
                                   'text/csv; charset=utf-8', head=head, download='argos-comparison.csv')
                    else:
                        self.reply(200, self.server.benchmarks.comparison(ids), head=head)
                elif path == '/api/benchmarks/experiment':
                    query = parse_qs(urlsplit(self.path).query, max_num_fields=20)
                    b_id = query.get('baseline', [None])[0]
                    c_id = query.get('candidate', [None])[0]
                    intervention = query.get('intervention', [None])[0]
                    if not b_id or not c_id:
                        self.reply(400, {'error': 'Baseline and candidate run IDs required'}, head=head)
                    else:
                        self.reply(200, self.server.benchmarks.experiment_comparison(
                            b_id, c_id, allowed_intervention=intervention), head=head)
                elif path.startswith('/api/benchmarks/replay/'):
                    self.reply(200, self.server.benchmarks.replay(path.removeprefix('/api/benchmarks/replay/')), head=head)
                elif path.startswith('/api/benchmarks/run/'):
                    run_id = path.removeprefix('/api/benchmarks/run/')
                    value = self.server.benchmarks.load(run_id)
                    self.reply(200, value, head=head, download='argos-' + value['id'] + '.json')
                else:
                    self.reply(404, {'error': 'Unknown benchmark route'}, head=head)
            except ValueError as exc:
                self.reply(409, {'error': str(exc)}, head=head)
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(409, {'error': 'Runs unavailable or not comparable. Select complete runs with matching suites and settings.'}, head=head)
        elif path == '/api/status':
            try:
                self.reply(200, self.server.status_provider(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Live status unavailable'}, head=head)
        elif path == '/api/telemetry':
            try:
                sample = live_telemetry.snapshot()
                try:
                    state = self.server.startup.snapshot() if self.server.startup else {}
                    metrics = state.get('metrics') or {}
                    sample['assistant'] = {'phase': state.get('phase'), 'model': state.get('model'),
                        'chat_model': chat_model(self.server.owner_home) or state.get('model'),
                        'generation_tokens_per_second': metrics.get('generation_tokens_per_second'),
                        'time_to_first_token_seconds': metrics.get('time_to_first_token_seconds')}
                except (OSError, ValueError, TypeError, AttributeError):
                    sample['assistant'] = None
                self.reply(200, sample, head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Live telemetry unavailable'}, head=head)
        elif path == '/api/monitor/watch':
            try:
                from .remote_monitor import watch_payload
                self.reply(200, watch_payload(self.server), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Live activity feed unavailable'}, head=head)
        elif path == '/api/monitor/campaign':
            try:
                state = self.server.proctor_campaign.snapshot() if self.server.proctor_campaign else {}
                progress = state.get('progress') if isinstance(state.get('progress'), dict) else {}
                current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
                result = state.get('result') if isinstance(state.get('result'), dict) else {}
                result_campaign = result.get('campaign') if isinstance(result.get('campaign'), dict) else {}
                evaluations = progress.get('evaluation_runs') if isinstance(progress.get('evaluation_runs'), list) else []
                fields = ('run_id', 'suite', 'suite_version', 'model', 'completed', 'total', 'correct',
                          'format_errors', 'no_answers', 'wrong_answers', 'run_state')
                payload = {'schema': 'argos-monitor-campaign/1', 'available': bool(self.server.proctor_campaign),
                           'active': state.get('active'), 'phase': state.get('phase'),
                           'elapsed_seconds': state.get('elapsed_seconds'), 'model': state.get('model'),
                           'measurement_suite': state.get('measurement_suite'),
                           'assistant_ready': state.get('assistant_ready'),
                           'failure_code': state.get('failure_code'), 'failure_stage': state.get('failure_stage'),
                           'progress': {key: progress.get(key) for key in ('stage', 'turn', 'total',
                               'saved_evaluation_count', 'audit_status')},
                           'current': {key: current.get(key) for key in ('run_id', 'item_id', 'category', 'state')},
                           'evaluation_runs': [{key: row.get(key) for key in fields if key in row}
                                               for row in evaluations if isinstance(row, dict)],
                           'result': {key: result.get(key) for key in ('status', 'failure_code')},
                           'result_campaign': {key: result_campaign.get(key) for key in
                                               ('outcome', 'audit_status', 'saved_evaluation_ids', 'missing')}}
                self.reply(200, payload, head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Campaign status unavailable'}, head=head)
        elif path.startswith('/api/monitor/run/'):
            try:
                from .remote_monitor import run_detail_payload
                self.reply(200, run_detail_payload(
                    self.server.benchmarks.store, path.removeprefix('/api/monitor/run/')), head=head)
            except ValueError:
                self.reply(404, {'error': 'Saved ability run unavailable'}, head=head)
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Saved run details unavailable'}, head=head)
        elif path == '/api/monitor/results':
            try:
                from argoslive import proctor_match
                fields = ('run_id', 'created', 'suite', 'suite_version', 'state', 'complete', 'correct', 'scored_total')
                rounds = [{key: row.get(key) for key in fields}
                          for row in proctor_match.recent(self.server.benchmarks.store, limit=6)]
                self.reply(200, {'schema': 'argos-monitor-results/1', 'rounds': rounds}, head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Saved results unavailable'}, head=head)
        elif path == '/api/models':
            try:
                self.reply(200, self.server.models_provider(), head=head)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Model inventory unavailable'}, head=head)
        elif path == '/api/assistant/chat':
            try:
                url = self.server.chat_provider()
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(409, {'error': 'Assistant chat is not ready'}, head=head)
            else:
                self.reply(200, {'url': url}, head=head)
        elif path == '/api/capabilities':
            try:
                result = addons.inventory(addons.load())
            except (OSError, ValueError, TypeError, KeyError):
                self.reply(503, {'error': 'Capability inventory unavailable'}, head=head)
            else:
                self.reply(200, result, head=head)
        elif path in FILES:
            filename, mime = FILES[path]
            # index.html holds several pages. Each address shows only its own part.
            view = {'/settings': b'settings', '/improve': b'improve'}.get(path)
            if path == '/':
                wanted = parse_qs(urlsplit(self.path).query, max_num_fields=20).get('view', [''])[0]
                # Guided missions is retired; its browser checks still open it by name until its code is removed.
                view = b'lab' if wanted == 'lab' else None
                if wanted not in ('lab', 'missions'):
                    filename, mime = FILES['/home']
            try:
                body = (ASSETS / filename).read_bytes()
                if view:
                    body = body.replace(b'<body', b'<body data-view="' + view + b'"', 1).replace(
                        b'id="workbench"', b'id="workbench" open', 1)
                if view in (b'settings', b'improve'):
                    # The file's own title stays for the main address: the image's start-up check looks for it.
                    title = {b'settings': b'Settings', b'improve': b'Self-improvement'}[view]
                    body = body.replace('<title>Mission control ·'.encode(), b'<title>' + title + ' ·'.encode(), 1).replace(
                        b'</head>', b'  <link rel="stylesheet" href="/places.css?token=__SESSION_TOKEN__">\n</head>', 1)
                if path in ('/', '/settings', '/improve', '/home', '/play', '/faceoff', '/tuneup', '/models', '/deck', '/arena', '/evolution', '/tests', '/atlas', '/practice', '/archive', '/archive.html', '/prototype', '/prototype.html', '/shakedown', '/monitor'):
                    body = body.replace(b'__SESSION_TOKEN__', quote(self.server.token).encode('ascii'))
                    body = body.replace(b'/navigation.js', b'/workspace.js').replace(b'/navigation.css', b'/workspace.css')
            except OSError:
                self.reply(503, {'error': 'Dashboard asset unavailable'}, head=head)
            else:
                self.reply(200, body, mime, head=head)
        else:
            self.reply(404, {'error': 'Unknown dashboard route'}, head=head)

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_POST(self):
        if not self.authorized(mutation=True):
            return
        path = urlsplit(self.path).path
        if path in NEEDS_THE_CARD and self.server.game_mode.snapshot()['on']:
            length = self.headers.get('Content-Length') or ''
            if length.isdigit():  # Closing with the request unread can lose the reply.
                self.connection.settimeout(3)
                try:
                    self.rfile.read(min(int(length), 65536))
                except OSError:
                    pass
            self.reply(409, {'error': game_mode.MESSAGE})
            return
        if path == '/api/play':
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if (self.headers.get('Transfer-Encoding') is not None or len(lengths) != 1 or not lengths[0].isdigit()
                        or not 1 <= int(lengths[0]) <= 200 or self.headers.get('Content-Type') != 'application/json'):
                    raise ValueError('A puzzle result is required')
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) != {'task', 'solved', 'hint'}:
                    raise ValueError('A puzzle result is required')
                self.reply(200, {'progress': play.record(self.server.owner_home, **body)})
            except (ValueError, TypeError):
                self.reply(400, {'error': 'A puzzle result is required'})
            except OSError:
                self.reply(503, {'error': 'Puzzle progress could not be saved'})
            return
        game, tune = self.server.face_off, self.server.tune_up
        actions = {'/api/faceoff/start': ({'question', 'models'}, lambda body: game.start(**body)),
                   '/api/faceoff/vote': ({'round', 'pick'}, lambda body: game.vote(body['round'], body['pick'])),
                   '/api/faceoff/stop': (set(), lambda _body: game.stop()),
                   '/api/tuneup/start': ({'model', 'dial', 'choice'}, lambda body: tune.start(**body)),
                   '/api/tuneup/keep': ({'job'}, lambda body: tune.keep(body['job'])),
                   '/api/tuneup/undo': (set(), lambda _body: tune.undo()),
                   '/api/tuneup/stop': (set(), lambda _body: tune.stop()),
                   '/api/game-mode': ({'on'}, lambda body: self.server.game_mode.switch(body['on']))}
        if path in actions:
            fields, act = actions[path]
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if (self.headers.get('Transfer-Encoding') is not None or len(lengths) != 1 or not lengths[0].isdigit()
                        or not 1 <= int(lengths[0]) <= 16384 or self.headers.get('Content-Type') != 'application/json'):
                    raise ValueError('A valid request is required')
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) != fields:
                    raise ValueError('A valid request is required')
                current = act(body)
                self.reply(200, current if path == '/api/game-mode' else
                           tune.snapshot() if path.startswith('/api/tuneup/') else
                           {'round': current, **faceoff.history(game.home)})
            except faceoff.Refused as error:
                self.reply(409, {'error': str(error)})
            except (ValueError, TypeError):
                self.reply(400, {'error': 'A valid request is required'})
            except OSError:
                self.reply(503, {'error': 'That could not be saved. Try again.'})
            return
        if path in ('/api/shakedown/queue/start', '/api/shakedown/queue/cancel'):
            try:
                if path.endswith('/start'):
                    lengths = self.headers.get_all('Content-Length')
                    if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                            or len(lengths[0]) > 4 or not lengths[0].isdigit()
                            or not 1 <= int(lengths[0]) <= 4096
                            or self.headers.get('Content-Type') != 'application/json'):
                        self.reply(400, {'error': 'A bounded Shakedown queue is required'})
                        return
                    self.connection.settimeout(3)
                    body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if (not isinstance(body, dict) or set(body) != {'entries'} or
                            not isinstance(body['entries'], list) or len(body['entries']) > 12):
                        self.reply(400, {'error': 'Provide between one and twelve queue entries'})
                        return
                    with self.server.shakedown_lock:
                        lap_worker = self.server.lap_controller.worker
                        if lap_worker is not None and lap_worker.is_alive():
                            raise ValueError('A Shakedown lap is already running')
                        response = self.server.queue_controller.start(body['entries'])
                else:
                    if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                        self.reply(400, {'error': 'An empty request is required'})
                        return
                    response = self.server.queue_controller.cancel()
                self.reply(202, response)
            except (ValueError, OSError, UnicodeError, TypeError, KeyError, AttributeError) as exc:
                message = str(exc) if isinstance(exc, ValueError) else 'Shakedown queue unavailable'
                self.reply(409, {'error': message})
            return
        if path in ('/api/shakedown/packs/download', '/api/shakedown/packs/cancel'):
            try:
                if path.endswith('/download'):
                    lengths = self.headers.get_all('Content-Length')
                    if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                            or len(lengths[0]) > 4 or not lengths[0].isdigit()
                            or not 1 <= int(lengths[0]) <= 4096
                            or self.headers.get('Content-Type') != 'application/json'):
                        self.reply(400, {'error': 'A bounded pack confirmation is required'})
                        return
                    self.connection.settimeout(3)
                    body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if (not isinstance(body, dict) or set(body) != {'pack', 'confirmation'} or
                            not isinstance(body['pack'], str) or not isinstance(body['confirmation'], dict)):
                        self.reply(400, {'error': 'Name the pack and confirm its licence record'})
                        return
                    # Only the owner's explicit, matching confirmation starts the one network call.
                    response = self.server.pack_downloads.start(body['pack'], body['confirmation'])
                else:
                    if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                        self.reply(400, {'error': 'An empty request is required'})
                        return
                    response = self.server.pack_downloads.cancel()
                self.reply(202, response)
            except benchmark_packs.PackError as exc:
                self.reply(409, {'error': str(exc)})
            except (ValueError, OSError, UnicodeError, TypeError, KeyError, AttributeError):
                self.reply(409, {'error': 'Benchmark pack download could not be started or cancelled'})
            return
        if path == '/api/shakedown/export':
            try:
                lengths = self.headers.get_all('Content-Length')
                if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                        or lengths[0] != '2' or self.headers.get('Content-Type') != 'application/json'):
                    self.reply(400, {'error': 'A bounded export request is required'})
                    return
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(2), object_pairs_hook=object_pairs)
                if body != {}:
                    self.reply(400, {'error': 'Export requests do not accept content'})
                    return
                response = self.server.shakedown_exporter.create()
                self.reply(201, response)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Shakedown export could not be saved'})
            return
        if path in ('/api/shakedown/lap/start', '/api/shakedown/lap/cancel'):
            try:
                if path.endswith('/start'):
                    lengths = self.headers.get_all('Content-Length')
                    if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                            or len(lengths[0]) > 4 or not lengths[0].isdigit()
                            or not 1 <= int(lengths[0]) <= 1024
                            or self.headers.get('Content-Type') != 'application/json'):
                        self.reply(400, {'error': 'A bounded lap selection is required'})
                        return
                    self.connection.settimeout(3)
                    body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if (not isinstance(body, dict) or set(body) - {'size', 'suites'} or
                            body.get('size', 'quick') not in ('quick', 'standard', 'full') or
                            ('suites' in body and (not isinstance(body['suites'], list) or len(body['suites']) > 6))):
                        self.reply(400, {'error': 'Choose a supported lap size and ability forms'})
                        return
                    with self.server.shakedown_lock:
                        queue_worker = self.server.queue_controller.worker
                        if queue_worker is not None and queue_worker.is_alive():
                            raise ValueError('A Shakedown queue is already running')
                        response = self.server.lap_controller.start(
                            body.get('size', 'quick'), body.get('suites'))
                    self.reply(202, response)
                else:
                    if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                        self.reply(400, {'error': 'An empty request is required'})
                        return
                    self.reply(202, self.server.lap_controller.cancel())
            except (ValueError, OSError, UnicodeError, TypeError, KeyError):
                self.reply(409, {'error': 'Shakedown lap could not be started or cancelled'})
            return
        if path == '/api/ssh-recovery/start' and self.server.ssh_recovery:
            lengths = self.headers.get_all('Content-Length')
            if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                    or len(lengths[0]) > 5 or not lengths[0].isdigit() or
                    not 1 <= int(lengths[0]) <= 2048 or
                    self.headers.get('Content-Type') != 'application/json'):
                self.reply(400, {'error': 'A bounded SSH approval is required'})
                return
            try:
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) != {'receipt_id', 'boot_id'}:
                    raise ValueError('Invalid SSH approval')
                result = self.server.ssh_recovery.restart(body['receipt_id'], body['boot_id'])
                if self.server.proctor_campaign:
                    # An accepted approval during a campaign is an owner step the watch counts.
                    self.server.proctor_campaign.note_owner_action('ssh-recovery-approval')
                self.reply(202, result)
            except (ValueError, OSError, UnicodeError, TypeError, KeyError):
                self.reply(409, {'error': 'SSH is not eligible for the requested safe start'})
            return
        if self.command == 'POST' and self.server.proctor_campaign and path in (
                '/api/proctor-campaign/start', '/api/proctor-campaign/recover',
                '/api/proctor-campaign/stop'):
            try:
                if path.endswith('/start'):
                    lengths = self.headers.get_all('Content-Length')
                    if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                            or len(lengths[0]) > 5 or not lengths[0].isdigit() or
                            not 1 <= int(lengths[0]) <= 10000 or
                            self.headers.get('Content-Type') != 'application/json'):
                        self.reply(400, {'error': 'A bounded task and success measure are required'})
                        return
                    body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if (not isinstance(body, dict) or
                            set(body) - {'owner_task', 'success_criteria', 'measurement_suite', 'evaluation_limit', 'runtime_health'} or
                            not {'owner_task', 'success_criteria'} <= set(body)):
                        self.reply(400, {'error': 'Provide owner_task, success_criteria, and optional measurement_suite'})
                        return
                    response = self.server.proctor_campaign.start(
                        body['owner_task'], body['success_criteria'], body.get('measurement_suite'),
                        body.get('evaluation_limit', 8), body.get('runtime_health', False))
                elif path.endswith('/recover'):
                    if self.headers.get('Transfer-Encoding') is not None:
                        self.reply(400, {'error': 'An empty request is required'})
                        return
                    lengths = self.headers.get_all('Content-Length')
                    if lengths in (None, ['0']):
                        body = {}
                    elif (len(lengths) != 1 or len(lengths[0]) > 4 or not lengths[0].isdigit() or
                          not 1 <= int(lengths[0]) <= 128 or
                          self.headers.get('Content-Type') != 'application/json'):
                        self.reply(400, {'error': 'A bounded saved watch ID is required'})
                        return
                    else:
                        body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if not isinstance(body, dict) or set(body) - {'watch_id'}:
                        self.reply(400, {'error': 'Provide only an optional saved watch_id'})
                        return
                    response = self.server.proctor_campaign.recover(body.get('watch_id'))
                else:
                    if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                        self.reply(400, {'error': 'An empty request is required'})
                        return
                    response = self.server.proctor_campaign.stop()
                self.reply(200, response)
            except (ValueError, OSError) as exc:
                from argoslive.proctor_campaign import Refused
                self.reply(409, {'error': str(exc) if isinstance(exc, Refused) else 'Proctor campaign unavailable'})
            return
        if self.command == 'POST' and ((self.server.downloads and path == '/api/models/download') or
                                      (self.server.selection and path == '/api/models/select')):
            lengths = self.headers.get_all('Content-Length')
            if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                    or len(lengths[0]) > 3 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 512
                    or self.headers.get('Content-Type') != 'application/json'):
                self.reply(400, {'error': 'A bounded JSON model choice is required'})
                return
            try:
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) not in ({'tag'}, {'job'}):
                    raise ValueError('Unknown model choice')
                if path == '/api/models/select' and set(body) != {'tag'}:
                    raise ValueError('Selection requires an exact tag')
                controller = self.server.selection if path == '/api/models/select' else self.server.downloads
                self.reply(200, controller.start(**body))
            except (ValueError, OSError, UnicodeError, TypeError):
                self.reply(409, {'error': 'Model action unavailable; check the catalog, storage and active jobs'})
            return
        if self.command == 'POST' and self.server.command and path == '/api/command-center/seen':
            if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                self.reply(400, {'error': 'An empty request is required'})
                return
            try:
                self.reply(200, self.server.command.seen())
            except (ValueError, OSError):
                self.reply(409, {'error': 'Journal unavailable'})
            return
        if self.command == 'POST' and path in ('/api/command-center/quiet', '/api/lab/task', '/api/lab/task-verdict') and (
                self.server.command if path != '/api/lab/task' else self.server.lab):
            limit, keys = {'/api/command-center/quiet': (64, {'quiet'}), '/api/lab/task-verdict': (64, {'verdict'}),
                           '/api/lab/task': (16384, {'document', 'question'})}[path]
            lengths = self.headers.get_all('Content-Length')
            if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                    or len(lengths[0]) > 5 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= limit
                    or self.headers.get('Content-Type') != 'application/json'):
                self.reply(400, {'error': 'A bounded JSON request is required'})
                return
            try:
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) != keys:
                    raise ValueError('Unexpected fields')
                if path == '/api/command-center/quiet':
                    self.reply(200, self.server.command.quiet(body['quiet']))
                elif path == '/api/lab/task-verdict':
                    self.reply(200, self.server.command.verdict(body['verdict']))
                else:
                    self.reply(200, self.server.lab.start_task(body['document'], body['question']))
            except (ValueError, OSError, UnicodeError, TypeError, KeyError):
                self.reply(409, {'error': 'That action is unavailable right now'})
            return
        if self.command == 'POST' and self.server.storage and path == '/api/storage/choose':
            lengths = self.headers.get_all('Content-Length')
            if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                    or len(lengths[0]) > 3 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 256
                    or self.headers.get('Content-Type') != 'application/json'):
                self.reply(400, {'error': 'A bounded JSON storage choice is required'})
                return
            try:
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) != {'candidate'}:
                    raise ValueError('Unknown storage choice')
                self.reply(200, self.server.storage.choose(body['candidate']))
            except (ValueError, OSError, UnicodeError, TypeError, KeyError):
                self.reply(409, {'error': 'Storage choice unavailable. Refresh, then choose an eligible empty location.'})
            return
        if self.command == 'POST' and self.server.storage and path == '/api/storage/reboot-check':
            if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                self.reply(400, {'error': 'An empty request is required'})
                return
            try:
                self.reply(200, self.server.storage.reboot_check())
            except (ValueError, OSError, TypeError, KeyError):
                self.reply(409, {'error': 'Reboot check unavailable; configured storage needs attention'})
            return
        if self.command == 'POST' and self.server.assistant_trial and path in (
                '/api/assistant-trial/start', '/api/assistant-trial/keep', '/api/assistant-trial/restore', '/api/assistant-trial/cancel'):
            trial = self.server.assistant_trial
            if path == '/api/assistant-trial/start':
                lengths = self.headers.get_all('Content-Length')
                if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                        or len(lengths[0]) > 3 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 512
                        or self.headers.get('Content-Type') != 'application/json'):
                    self.reply(400, {'error': 'GO requires the reviewed improvement plan shown on screen'})
                    return
                try:
                    self.connection.settimeout(3)
                    body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if (not isinstance(body, dict) or set(body) != {'changes'} or not isinstance(body['changes'], list)
                            or not 1 <= len(body['changes']) <= 3 or any(not isinstance(item, str) for item in body['changes'])
                            or len(body['changes']) != len(set(body['changes']))):
                        raise ValueError('Unexpected approved plan')
                except (ValueError, OSError, UnicodeError, TypeError):
                    self.reply(400, {'error': 'GO requires a valid reviewed improvement plan'})
                    return
                try:
                    self.reply(200, trial.start(body['changes']))
                except (ValueError, OSError) as exc:
                    from argoslive.assistant_trial import Refused
                    self.reply(409, {'error': str(exc) if isinstance(exc, Refused) else 'Assistant trial unavailable'})
                return
            if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                self.reply(400, {'error': 'An empty request is required'})
                return
            try:
                action = {'start': trial.start, 'keep': trial.keep, 'restore': trial.restore,
                          'cancel': trial.cancel}[path.rsplit('/', 1)[1]]
                self.reply(200, action())
            except (ValueError, OSError) as exc:
                from argoslive.assistant_trial import Refused
                # Only fixed owner-facing reasons are shown; never private paths.
                self.reply(409, {'error': str(exc) if isinstance(exc, Refused) else 'Assistant trial unavailable'})
            return
        if self.command == 'POST' and self.server.auto_climb and path.startswith('/api/auto-climb/'):
            auto = self.server.auto_climb
            action_name = path.removeprefix('/api/auto-climb/')
            from argoslive.auto_climb import Refused
            if action_name in ('pause', 'resume', 'stop', 'undo'):
                if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                    self.reply(400, {'error': 'An empty request is required'})
                    return
                try:
                    fn = getattr(auto, action_name)
                    self.reply(200, fn())
                except (ValueError, OSError) as exc:
                    self.reply(409, {'error': str(exc) if isinstance(exc, Refused) else 'Action unavailable'})
                return
            if action_name == 'start-harder-practice':
                if self.headers.get('Transfer-Encoding') is not None:
                    self.reply(400, {'error': 'Chunked encoding is not supported'})
                    return
                lengths = self.headers.get_all('Content-Length')
                envelope = None
                if lengths not in (None, ['0']):
                    if (len(lengths) != 1 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 1024
                            or self.headers.get('Content-Type') != 'application/json'):
                        self.reply(400, {'error': 'A bounded JSON request is required'})
                        return
                    try:
                        self.connection.settimeout(3)
                        body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                        if not isinstance(body, dict) or set(body) - {'envelope'}:
                            raise ValueError('Unexpected fields')
                        envelope = body.get('envelope')
                    except (ValueError, OSError, UnicodeError, TypeError):
                        self.reply(400, {'error': 'Invalid harder practice request'})
                        return
                try:
                    self.reply(200, auto.start_harder_practice(envelope))
                except (ValueError, OSError) as exc:
                    self.reply(409, {'error': str(exc) if isinstance(exc, Refused) else 'Action unavailable'})
                return
            if action_name in ('start', 'try-now', 'skip'):
                lengths = self.headers.get_all('Content-Length')
                body = {}
                if lengths and len(lengths) == 1 and lengths[0].isdigit() and int(lengths[0]) > 0:
                    try:
                        self.connection.settimeout(3)
                        body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    except (ValueError, OSError):
                        pass
                try:
                    if action_name == 'start':
                        self.reply(200, auto.start(body.get('envelope') if isinstance(body, dict) else None))
                    elif action_name == 'try-now':
                        self.reply(200, auto.try_now(body.get('action_id') if isinstance(body, dict) else None))
                    elif action_name == 'skip':
                        self.reply(200, auto.skip(body.get('action_id') if isinstance(body, dict) else None))
                except (ValueError, OSError) as exc:
                    self.reply(409, {'error': str(exc) if isinstance(exc, Refused) else 'Action unavailable'})
                return
        if self.command == 'POST' and self.server.selection and path == '/api/models/select-cancel':
            if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                self.reply(400, {'error': 'An empty request is required'})
            else:
                self.reply(200, self.server.selection.cancel())
            return
        if self.command == 'POST' and self.server.selection and path in ('/api/models/restore', '/api/models/keep'):
            if self.headers.get('Transfer-Encoding') is not None or self.headers.get_all('Content-Length') not in (None, ['0']):
                self.reply(400, {'error': 'An empty request is required'})
                return
            try:
                if path == '/api/models/restore':
                    self.reply(200, self.server.selection.restore_previous())
                else:
                    self.reply(200, {'kept': self.server.selection.keep_current()})
            except (ValueError, OSError) as exc:
                self.reply(409, {'error': str(exc) or 'Model restoration action unavailable'})
            return
        if self.command == 'POST' and self.server.downloads and path in ('/api/models/pause', '/api/models/cancel'):
            if (self.headers.get('Transfer-Encoding') is not None or
                    self.headers.get_all('Content-Length') not in (None, ['0'])):
                self.reply(400, {'error': 'Model controls require an empty body'})
                return
            try:
                self.reply(200, self.server.downloads.cancel(path.rsplit('/', 1)[1]))
            except (ValueError, OSError):
                self.reply(409, {'error': 'Model control unavailable'})
            return
        if self.command == 'POST' and self.server.lab and path in ('/api/lab/recipe/select', '/api/lab/recipe/restore'):
            lengths = self.headers.get_all('Content-Length')
            if path == '/api/lab/recipe/restore':
                if (self.headers.get('Transfer-Encoding') is not None or
                        lengths not in (None, ['0'])):
                    self.reply(400, {'error': 'Restore requires an empty body'})
                    return
                try:
                    self.reply(200, self.server.lab.restore_recipe())
                except (ValueError, OSError):
                    self.reply(409, {'error': 'Cannot restore recipe while trial is active'})
                return
            if (self.headers.get('Transfer-Encoding') is not None or lengths is None or len(lengths) != 1
                    or len(lengths[0]) > 3 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 512
                    or self.headers.get('Content-Type') != 'application/json'):
                self.reply(400, {'error': 'A bounded JSON recipe choice is required'})
                return
            try:
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                if not isinstance(body, dict) or set(body) not in ({'preset'}, {'recipe'}):
                    raise ValueError('Unknown recipe fields')
                preset = body.get('preset') or body.get('recipe')
            except (ValueError, OSError, UnicodeError, TypeError):
                self.reply(400, {'error': 'Invalid recipe request'})
                return
            try:
                self.reply(200, self.server.lab.select_recipe(preset))
            except (ValueError, OSError):
                self.reply(409, {'error': 'Recipe choice unavailable or invalid preset'})
            return
        if self.command == 'POST' and self.server.lab and path in ('/api/lab/start', '/api/lab/start-documents', '/api/lab/cancel'):
            lengths = self.headers.get_all('Content-Length')
            if path == '/api/lab/cancel':
                if (self.headers.get('Transfer-Encoding') is not None or
                        lengths not in (None, ['0'])):
                    self.reply(400, {'error': 'Cancel requires an empty body'})
                    return
                try:
                    self.reply(200, self.server.lab.cancel())
                except (ValueError, OSError):
                    self.reply(409, {'error': 'Model lab cancel unavailable'})
                return

            recipe = None
            if self.headers.get('Transfer-Encoding') is not None:
                self.reply(400, {'error': 'Chunked encoding is not supported'})
                return
            if lengths not in (None, ['0']):
                if (len(lengths) != 1 or len(lengths[0]) > 4 or not lengths[0].isdigit()
                        or not 1 <= int(lengths[0]) <= 2048
                        or self.headers.get('Content-Type') != 'application/json'):
                    self.reply(400, {'error': 'A bounded JSON request is required'})
                    return
                try:
                    self.connection.settimeout(3)
                    body = json.loads(self.rfile.read(int(lengths[0])), object_pairs_hook=object_pairs)
                    if not isinstance(body, dict) or set(body) - {'recipe'}:
                        raise ValueError('Unexpected fields')
                    recipe = body.get('recipe')
                except (ValueError, OSError, UnicodeError, TypeError):
                    self.reply(400, {'error': 'Invalid JSON request'})
                    return

            try:
                method = getattr(self.server.lab, path.rsplit('/', 1)[1].replace('-', '_'))
                self.reply(200, method(recipe=recipe) if recipe is not None else method())
            except (ValueError, OSError):
                self.reply(409, {'error': 'Model lab action unavailable'})
            return
        if self.command == 'POST' and self.server.startup and path in ('/api/startup/start', '/api/startup/stop', '/api/startup/chat'):
            # These controls have no user-supplied configuration or command body.
            if (self.headers.get('Transfer-Encoding') is not None or
                    self.headers.get_all('Content-Length') not in (None, ['0'])):
                self.reply(400, {'error': 'Startup controls require an empty body'})
                return
            try:
                if path == '/api/startup/chat':
                    value = {'url': self.server.startup.claim_chat()}
                else:
                    value = getattr(self.server.startup, path.rsplit('/', 1)[1])()
                self.reply(200, value)
            except (OSError, ValueError):
                self.reply(409, {'error': 'Startup action is unavailable'})
            return
        self.reply(405, {'error': 'Dashboard action is unavailable'})

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_OPTIONS = do_POST


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    with DashboardServer(args.host, args.port) as server:
        # A URL is printed only to the launching desktop user's terminal, never
        # to HTTP access logs or a persistent file. Automatic launch is W2/O2.
        print('Open this local dashboard URL: ' + server.url, flush=True)
        try:
            server.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

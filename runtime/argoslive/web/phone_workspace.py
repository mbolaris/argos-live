"""Add Mission Control to the standalone private monitor before serve_forever."""
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from argoslive import evolution
from argoslive.web import arena_view, play, practice_view, workspace


def install(server):
    from argoslive.web.remote_monitor import ASSETS, RemoteMonitorHandler, watch_payload

    class WorkspaceHandler(RemoteMonitorHandler):
        routes = {**RemoteMonitorHandler.routes, **workspace.ASSETS,
                  '/watch': RemoteMonitorHandler.routes['/'],
                  '/': workspace.ASSETS['/home'],
                  '/practice': ('practice.html', 'text/html; charset=utf-8'),
                  '/practice.js': ('practice.js', 'text/javascript; charset=utf-8'),
                  '/practice.css': ('practice.css', 'text/css; charset=utf-8')}

        def do_GET(self):
            parsed = urlsplit(self.path)
            path = parsed.path
            if parsed.scheme or parsed.netloc or parsed.fragment:
                return super().do_GET()
            if path in self.routes and self.routes[path][0].endswith('.html'):
                if not self.authorized():
                    return
                filename, mime = self.routes[path]
                try:
                    body = (ASSETS / filename).read_bytes()
                except OSError:
                    return self.reply(503, {'error': 'Page unavailable'})
                body = body.replace(b'?token=__SESSION_TOKEN__', b'').replace(b'__SESSION_TOKEN__', b'')
                # Pages may put a class on <body>, so match the tag rather than its exact text.
                body = re.sub(rb'<body(?![^>]*data-watch-only)', b'<body data-watch-only', body, count=1)
                body = body.replace(b'/navigation.js', b'/workspace.js').replace(b'/navigation.css', b'/workspace.css')
                body = body.replace(b'href="/">Live feed', b'href="/watch">Live feed')
                return self.reply(200, body, mime)
            if path not in ('/api/activity', '/api/play', '/api/practice', '/api/practice/live', '/api/arena', '/api/evolution') and not path.startswith('/api/evolution/'):
                return super().do_GET()
            if not self.authorized():
                return
            try:
                query = parse_qs(parsed.query, max_num_fields=4)
            except ValueError:
                return self.reply(400, {'error': 'Invalid monitor query'})
            if path.startswith('/api/evolution/') or path == '/api/evolution':
                if set(query) - {'at_seq'}:
                    return self.reply(400, {'error': 'Unexpected monitor query'})
                try:
                    owner_home = getattr(self.server, 'owner_home', None)
                    if path == '/api/evolution':
                        return self.reply(200, evolution.snapshot(
                            owner_home, include_rehearsals=True, experimenting=workspace.experimenting(self.server)))
                    exp_id = unquote(path.removeprefix('/api/evolution/'))
                    raw_seq = query.get('at_seq', [None])[0]
                    at_seq = None
                    if raw_seq is not None:
                        if not raw_seq.isdigit() or int(raw_seq) < 1:
                            return self.reply(400, {'error': 'Invalid at_seq parameter'})
                        at_seq = int(raw_seq)
                    view = evolution.experiment_view(exp_id, home=owner_home, include_rehearsals=True, at_seq=at_seq,
                                                     experimenting=workspace.experimenting(self.server))
                    if view is None:
                        return self.reply(404, {'error': 'Experiment not found'})
                    return self.reply(200, view)
                except evolution.EvolutionError as exc:
                    return self.reply(400, {'error': str(exc)})
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    return self.reply(503, {'error': 'Evolution history unavailable'})
            if parsed.query:
                return self.reply(400, {'error': 'Unexpected monitor query'})
            try:
                if path == '/api/arena':
                    result = arena_view.snapshot()
                elif path == '/api/activity':
                    result = workspace.snapshot(self.server, watch_payload)
                elif path == '/api/play':
                    result = play.snapshot(getattr(self.server, 'owner_home', None) or Path.home())
                elif path == '/api/practice':
                    result = practice_view.snapshot()
                else:
                    result = practice_view.live()
                    for row in result['runs']:
                        for step in row['steps'] + [row['current']]:
                            if step and step.get('error'):
                                step['error'] = 'Step failed'
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return self.reply(503, {'error': 'Activity unavailable'})
            return self.reply(200, result)

    server.RequestHandlerClass = WorkspaceHandler

"""Read-only Model Arena viewer for Toronado. Bind only to loopback."""
import argparse
import json
import pathlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_LOGS = pathlib.Path("/mnt/argos-models/logs/fair-20261219")
DEFAULT_PORT = 8787
DEFAULT_BASE = "/model-arena"
MAX_REFUSED_BODY = 20_000


class ArenaViewer:
    def __init__(self, logs=DEFAULT_LOGS, reviewed_path=None, base=DEFAULT_BASE):
        self.logs = pathlib.Path(logs)
        self.reviewed_path = pathlib.Path(reviewed_path) if reviewed_path is not None else HERE / "reviewed.json"
        self.base = (base or "").rstrip("/")
        self._lock = threading.Lock()
        self._cache = None
        self._cached_at = 0

    def snapshot(self):
        with self._lock:
            if self._cache is not None and time.time() - self._cached_at < 20:
                return self._cache
            live = []
            for f in self.logs.glob("fair-*/*json"):
                try:
                    if f.is_symlink() or f.stat().st_size > 16_000_000:
                        continue
                    d = json.loads(f.read_text(encoding="utf-8"))
                    records = d.get("records")
                    if not isinstance(records, list):
                        continue
                    counts = {}
                    for r in records:
                        model = r.get("model_override") or r.get("model") or d.get("model")
                        if not model and len(d.get("models", [])) == 1:
                            model = d["models"][0]
                        if model:
                            counts[model] = counts.get(model, 0) + 1
                    live.append({"run": d.get("run_id", f.parent.name), "file": f.name,
                                 "records": len(records), "models": counts, "updated": f.stat().st_mtime})
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
            for f in self.logs.glob("fair-*/*.jsonl"):
                try:
                    if f.is_symlink() or f.stat().st_size > 16_000_000:
                        continue
                    n = passed = 0
                    for line in f.read_text(encoding="utf-8").splitlines():
                        try:
                            row = json.loads(line)
                        except ValueError:
                            continue
                        n += 1
                        passed += row.get("outcome") == "pass"
                    live.append({"run": f.parent.name, "file": f.name, "records": n,
                                 "models": {f.name: n}, "auto_pass": passed, "updated": f.stat().st_mtime})
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
            try:
                reviewed = json.loads(self.reviewed_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                reviewed = {}
            self._cache = {
                "live": live,
                "reviewed": reviewed,
                "checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "error": None if self.logs.is_dir() else "Evaluation logs unavailable",
            }
            self._cached_at = time.time()
            return self._cache


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _local_path(self, path):
        base = self.server.viewer.base
        if base and path.startswith(base + "/"):
            return path[len(base):]
        return path

    def do_GET(self):
        parts = urlsplit(self.path)
        base = self.server.viewer.base
        if base and parts.path == base:
            # Relative URLs (api/snapshot) only resolve under the trailing slash.
            location = base + "/" + (f"?{parts.query}" if parts.query else "")
            self.send_response(308)
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path = self._local_path(parts.path)
        if path in ("/", "/index.html"):
            body = (HERE / "index.html").read_bytes()
            content_type = "text/html; charset=utf-8"
        elif path == "/api/snapshot":
            body = json.dumps(self.server.viewer.snapshot()).encode("utf-8")
            content_type = "application/json"
        else:
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            payload = b'{"error":"Not found"}'
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refuse_method(self):
        self.close_connection = True
        length = self.headers.get("Content-Length") or ""
        if length.isdigit():
            try:
                self.rfile.read(min(int(length), MAX_REFUSED_BODY))
            except OSError:
                return
        self.send_response(405)
        self.send_header("Allow", "GET")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_POST = do_PUT = do_DELETE = do_PATCH = _refuse_method

    def log_message(self, *args):
        pass


def make_server(logs=DEFAULT_LOGS, port=DEFAULT_PORT, reviewed_path=None, base=DEFAULT_BASE):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.viewer = ArenaViewer(logs=logs, reviewed_path=reviewed_path, base=base)
    return server


def main():
    parser = argparse.ArgumentParser(description="Read-only Model Arena viewer on 127.0.0.1.")
    parser.add_argument("--logs", default=str(DEFAULT_LOGS), help="folder holding fair-* evaluation logs")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="loopback port to listen on")
    options = parser.parse_args()
    server = make_server(logs=options.logs, port=options.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Serve Argos Library on loopback for scripts/smoke-library-browser.mjs.

Reuses the stand-in books and invented Markdown guides from
tests/test_archive_library.py — no real archive drive, real guides, place names,
or maps are ever read.
"""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT / 'runtime')]
import test_archive_library as fixture  # noqa: E402


def main():
    class Case(fixture.LocalGuideTests):
        def runTest(self):
            pass

    Case.setUpClass()
    case = Case()
    case.setUp()
    # Emit loopback app port so smoke-library-browser.mjs drives the real server.
    app_port = Case.app.server_address[1]
    pages_port = Case.pages.server_address[1]
    print(json.dumps({'app': app_port, 'pages': pages_port}), flush=True)
    try:
        for line in sys.stdin:
            if line.strip() == 'quit':
                break
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        case.doCleanups()
        Case.doClassCleanups()


if __name__ == '__main__':
    main()

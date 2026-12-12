"""Offline archive browsing stays local, attributable, and read-only."""
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web.archive import ArchiveView
from argoslive.web.server import DashboardServer


class ArchivePageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        guide = self.root / 'core/guides/emergency-water.md'
        guide.parent.mkdir(parents=True)
        guide.write_text(
            '# Emergency drinking water\n\nUse a clean container.\n',
            encoding='utf-8',
        )
        (self.root / 'core/INDEX.json').write_text(json.dumps([{
            'path': 'core/guides/emergency-water.md',
            'title': 'Emergency drinking water',
            'tags': ['water', 'sanitation'],
            'summary': 'Safe water storage and handling.',
            'source': 'WHO field guide',
            'license': 'CC BY-NC-SA 3.0',
        }]), encoding='utf-8')
        self.view = ArchiveView(self.root)
        self.server = DashboardServer(port=0, archive=self.view)
        self.worker = threading.Thread(
            target=self.server.serve_forever,
            kwargs={'poll_interval': 0.01},
            daemon=True,
        )
        self.worker.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.worker.join(timeout=5)
        self.server.server_close()

    def get(self, route, *, token=True):
        connection = http.client.HTTPConnection(
            '127.0.0.1', self.server.server_port, timeout=5)
        try:
            separator = '&' if '?' in route else '?'
            suffix = (separator + 'token=' + quote(self.server.token)) if token else ''
            connection.request('GET', route + suffix)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_human_page_assets_are_local_and_authenticated(self):
        for path, marker in (
            ('/archive', b'Offline Knowledge Archive'),
            ('/archive.css', b'archive-shell'),
            ('/archive.js', b'/api/archive/search'),
        ):
            with self.subTest(path=path):
                status, headers, body = self.get(path)
                self.assertEqual(status, 200)
                self.assertIn(marker, body)
                self.assertEqual(headers['Cache-Control'], 'no-store')
                self.assertNotIn(b'__SESSION_TOKEN__', body)
        self.assertEqual(self.get('/archive', token=False)[0], 403)

    def test_core_search_and_article_keep_source_and_license_visible(self):
        status, _, body = self.get('/api/archive/search?q=water')
        self.assertEqual(status, 200)
        results = json.loads(body)['results']
        self.assertEqual(results[0]['title'], 'Emergency drinking water')
        self.assertEqual(results[0]['source'], 'WHO field guide')
        self.assertEqual(results[0]['license'], 'CC BY-NC-SA 3.0')

        status, _, body = self.get(
            '/api/archive/article?path=core%2Fguides%2Femergency-water.md')
        self.assertEqual(status, 200)
        article = json.loads(body)
        self.assertIn('Use a clean container', article['content'])
        self.assertEqual(article['source'], 'WHO field guide')
        self.assertEqual(article['license'], 'CC BY-NC-SA 3.0')

    def test_article_route_rejects_unindexed_and_traversal_paths(self):
        for path in ('core/missing.md', '../outside.md', 'core/../outside.md'):
            with self.subTest(path=path):
                status, _, _ = self.get('/api/archive/article?path=' + quote(path, safe=''))
                self.assertEqual(status, 404)

    def test_snapshot_reports_unmounted_archive_without_claiming_ready(self):
        value = self.view.snapshot()
        self.assertFalse(value['mounted'])
        self.assertFalse(value['available'])
        self.assertEqual(value['core_count'], 1)
        self.assertFalse(value['kiwix'])


if __name__ == '__main__':
    unittest.main()

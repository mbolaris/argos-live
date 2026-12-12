"""Read-only views over the separately mounted offline reference archive."""
import json
import os
from pathlib import Path
import re
import socket


class ArchiveView:
    """Expose the curated index and Markdown files without arbitrary file access."""

    def __init__(self, root=None, *, kiwix_host='127.0.0.1', kiwix_port=8080):
        self.root = Path(root or os.environ.get('ARGOS_ARCHIVE_ROOT', '/mnt/argos-archive'))
        self.kiwix_host = kiwix_host
        self.kiwix_port = kiwix_port

    def _index(self):
        path = self.root / 'core/INDEX.json'
        value = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(value, list):
            raise ValueError('Core index must be a JSON list')
        return [entry for entry in value if isinstance(entry, dict)
                and isinstance(entry.get('path'), str)
                and entry['path'].startswith('core/')
                and Path(entry['path']).suffix.lower() == '.md']

    def _kiwix_online(self):
        try:
            with socket.create_connection((self.kiwix_host, self.kiwix_port), timeout=0.3):
                return True
        except OSError:
            return False

    def snapshot(self):
        mounted = self.root.is_mount()
        present = self.root.is_dir()
        entries = []
        index_error = False
        if present:
            try:
                entries = self._index()
            except (OSError, UnicodeError, ValueError, TypeError):
                index_error = True
        zim_dir = self.root / 'zim'
        try:
            zim_count = sum(1 for path in zim_dir.rglob('*.zim') if path.is_file()) if zim_dir.is_dir() else 0
        except OSError:
            zim_count = 0
        final_vectors = self.root / 'vectors/offline-zim-vectors.sqlite'
        building_vectors = self.root / 'vectors/offline-zim-vectors.sqlite.building'
        if final_vectors.is_file():
            vector_state = 'ready'
        elif building_vectors.is_file():
            vector_state = 'building'
        else:
            vector_state = 'not present'
        return {
            'available': mounted and not index_error,
            'mounted': mounted,
            'index_error': index_error,
            'core_count': len(entries),
            'zim_count': zim_count,
            'vectors': vector_state,
            'kiwix': self._kiwix_online(),
            'archive_path': str(self.root) if present else None,
        }

    @staticmethod
    def _text(value):
        if isinstance(value, (list, tuple)):
            return ' '.join(str(item) for item in value if item is not None)
        return str(value or '')

    def search(self, query, *, limit=30):
        query = ' '.join(str(query or '').split())[:180]
        if not query:
            return {'available': True, 'query': '', 'results': []}
        try:
            entries = self._index()
        except (OSError, UnicodeError, ValueError, TypeError):
            return {'available': False, 'query': query, 'results': []}
        terms = list(dict.fromkeys(re.findall(r"[\w'-]+", query.casefold())))
        ranked = []
        for entry in entries:
            title = self._text(entry.get('title'))
            tags = self._text(entry.get('tags'))
            summary = self._text(entry.get('summary'))
            path = self._text(entry.get('path'))
            fields = (title.casefold(), tags.casefold(), summary.casefold(), path.casefold())
            score = 0
            matched = 0
            for term in terms:
                term_score = (8 if term in fields[0] else 0) + (5 if term in fields[1] else 0)
                term_score += (3 if term in fields[2] else 0) + (2 if term in fields[3] else 0)
                score += term_score
                matched += term_score > 0
            if score:
                ranked.append((matched, score, title.casefold(), {
                    'path': path,
                    'title': title or Path(path).stem.replace('_', ' '),
                    'tags': entry.get('tags', []),
                    'summary': summary,
                    'source': self._text(entry.get('source')),
                    'license': self._text(entry.get('license')),
                }))
        ranked.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return {'available': True, 'query': query, 'results': [item[3] for item in ranked[:limit]]}

    def article(self, relative_path):
        if not isinstance(relative_path, str) or len(relative_path) > 512:
            raise ValueError('Invalid article path')
        entries = self._index()
        entry = next((item for item in entries if item.get('path') == relative_path), None)
        if entry is None or not relative_path.startswith('core/') or Path(relative_path).suffix.lower() != '.md':
            raise ValueError('Article is not listed in the curated core index')
        core_root = (self.root / 'core').resolve(strict=True)
        article_path = (self.root / relative_path).resolve(strict=True)
        if core_root not in article_path.parents or not article_path.is_file():
            raise ValueError('Article path is outside the curated core library')
        with article_path.open('rb') as stream:
            raw = stream.read(160001)
        truncated = len(raw) > 160000
        content = raw[:160000].decode('utf-8', errors='replace')
        return {
            'path': relative_path,
            'title': self._text(entry.get('title')) or article_path.stem.replace('_', ' '),
            'summary': self._text(entry.get('summary')),
            'source': self._text(entry.get('source')),
            'license': self._text(entry.get('license')),
            'content': content,
            'truncated': truncated,
        }

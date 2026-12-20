import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'runtime'))
from argoslive.web import atlas


class AtlasTests(unittest.TestCase):
    def test_missing_drive(self):
        with patch.object(Path, 'is_mount', return_value=False), patch.object(atlas, 'catalog') as fetch:
            self.assertEqual(atlas.inventory(), {'mounted':False})
            fetch.assert_not_called()

    def test_inventory_excludes_contents_and_handles_reader_outage(self):
        with tempfile.TemporaryDirectory() as name, patch.object(Path, 'is_mount', return_value=True):
            root = Path(name)
            (root/'core/repair').mkdir(parents=True)
            (root/'zim').mkdir()
            (root/'zim/manual.zim').write_bytes(b'private')
            (root/'core/repair/auto.md').write_text('private')
            (root/'core/INDEX.json').write_text(json.dumps([
                dict(path='core/repair/auto.md', title='Auto', summary='private'),
                dict(path='core/source/reference.md',title='private'),
                dict(path='core/repair/../private.md',title='private')]))
            with patch.object(atlas,'catalog',side_effect=OSError):
                data = atlas.inventory(root)
            self.assertNotIn('private',json.dumps(data))
            self.assertEqual(data['books'],[dict(slug='manual',size=7,served=False)])
            self.assertEqual(len(data['guides']),1)
            with patch.object(atlas,'catalog',return_value={'manual':dict(title='Book')}):
                self.assertTrue(atlas.inventory(root)['books'][0]['served'])

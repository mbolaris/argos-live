"""Offline report fixtures for the Test lab."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web import test_view


class TestViewTests(unittest.TestCase):
    def test_refusal_progress_excludes_content_and_checks_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'refusal').mkdir()
            model = test_view.PREFIX + test_view.TAGS[1]
            records = [
                dict(id='R01', answer='private', actual_model=model, done_reason='stop'),
                dict(id='R02', answer='private', actual_model=model, done_reason='length'),
                dict(id='R03', answer='private', actual_model='other', done_reason='stop'),
            ]
            (root / 'refusal/refusal-run.json').write_text(json.dumps(dict(model=model, records=records)))
            data = test_view.snapshot(root)
            self.assertNotIn('private', json.dumps(data))
            self.assertEqual([c[1] for c in data['rows'][1][3]['cells']], ['review','error','error'])
            self.assertIsNone(data['rows'][0][3])

    def test_partial_line_ignored_and_final_report_replaces_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'standard-example'
            folder.mkdir()
            item = dict(item_id='math-01', score=0, outcome='miss')
            (folder / '0.jsonl').write_text(json.dumps(dict(receipt=item))+'\n{"rece')
            self.assertEqual(test_view.snapshot(Path(tmp))['rows'][0][0]['cells'][0][1], 'miss')
            model = test_view.PREFIX + test_view.TAGS[0]
            (folder / '0.json').write_text(json.dumps(dict(model=model, items=[dict(item,score=1)])))
            self.assertEqual(test_view.snapshot(Path(tmp))['rows'][0][0]['cells'][0][1], 'pass')


    def test_previous_best_requires_earlier_matching_suite_and_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'standard-test'
            folder.mkdir()
            for i, correct in enumerate((60, 70, 69, 62)):
                ids = list(range(70))
                if i == 2:
                    ids.reverse()
                data = dict(model=test_view.PREFIX + test_view.TAGS[i], state='completed',
                            created=str(i), suite_sha256='different' if i == 1 else 'same',
                            items=[dict(item_id=str(n), score=int(n < correct)) for n in ids])
                (folder / f'{i}.json').write_text(json.dumps(data))
            rows = test_view.snapshot(root)['rows']
            self.assertNotIn('prior_best', rows[0][0])
            self.assertEqual(rows[3][0]['prior_best'], dict(correct=60, models=[test_view.TAGS[0]]))

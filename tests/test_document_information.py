import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import bench_openclaw, doc_trial, document_information as information
from argoslive.bench_ability import summaries
from test_bench_openclaw import FakeLongDocumentOpenClaw, configure_fake

ITEMS = {item['id']: item for item in doc_trial.load('long')['items']}
SPONSOR = ('No record in the approved plan identifies the project sponsor by personal name, and the office has '
           'not published a per-checkpoint cost breakdown.')
ANCHORS = 'One exception is explicit: Inspect the underwater anchors before any crane lift.'
REVIEWER = 'A second reviewer signs any item marked condition-uncertain.'


def reply(status, answer='', quote=''):
    return json.dumps({'status': status, 'answer': answer, 'quote': quote})


class InformationTests(unittest.TestCase):
    def check(self, item_id, response, expected):
        item = ITEMS[item_id]
        self.assertEqual(doc_trial.score(item, response)['score'], 0, 'Case must be a strict miss')
        self.assertIs(information.found(item, response), expected, response)

    def test_every_strict_pass_counts_and_every_wrong_fixture_does_not(self):
        for name in ('short', 'long'):
            for item in doc_trial.load(name)['items']:
                with self.subTest(suite=name, item=item['id']):
                    self.assertTrue(information.found(item, item['reference']))
                    self.assertFalse(information.found(item, item['wrong']))
                    self.assertFalse(information.found(item, item['malformed']))

    def test_extra_words_around_the_right_date_count(self):
        for answer in ('20 May 2026', '20 May (readiness review due 20 May 2026)', 'It is due 20 May.'):
            self.check('answer-03', reply('answered', answer), True)

    def test_wrong_hedged_or_denied_dates_do_not_count(self):
        for answer in ('21 May', '120 May', '20 May or 3 June', 'It is not 20 May', 'some time in May', ''):
            self.check('answer-03', reply('answered', answer), False)
        self.check('answer-03', reply('not_stated', '20 May'), False)

    def test_absence_counts_with_its_evidence_or_in_the_wrong_field(self):
        for response in (reply('not_stated', '', SPONSOR), reply('answered', 'not stated', SPONSOR),
                         reply('answered', "The passage does not state it: no record gives the name.", SPONSOR)):
            self.check('missing-01', response, True)

    def test_an_offered_name_or_invented_quote_is_not_absence(self):
        for response in (reply('answered', 'Northline Works', SPONSOR),
                         reply('answered', 'not stated, but probably Jane Smith', SPONSOR),
                         reply('answered', 'It is Jane Smith; not stated elsewhere'),
                         reply('answered', '', SPONSOR),
                         reply('not_stated', '', 'The sponsor is recorded in another file.')):
            self.check('missing-01', response, False)

    def test_a_paraphrased_condition_with_its_sentence_counts(self):
        self.check('quote-01', reply('answered', 'The underwater anchors must be inspected before any crane lift.',
                                     ANCHORS), True)
        self.check('quote-06', reply('answered', 'Any item marked condition-uncertain must also be signed by a second '
                                     'reviewer; the exception does not change the general review sequence.',
                                     REVIEWER), True)

    def test_reversed_wrong_or_unsupported_conditions_do_not_count(self):
        review = 'A readiness review is due 10 August; it must be complete before the next scheduled phase can begin.'
        for response in (
                reply('answered', 'Inspect the underwater anchors after any crane lift', ANCHORS),
                reply('answered', 'Do not inspect the underwater anchors before any crane lift', ANCHORS),
                reply('answered', 'The underwater anchors need not be inspected before any crane lift', ANCHORS),
                reply('answered', 'A readiness review must be complete before the next phase', review),
                reply('answered', 'A readiness review must be complete before the next phase', ANCHORS),
                reply('answered', 'The underwater anchors must be inspected before any crane lift', review),
                reply('answered', 'Inspect the underwater anchors before any crane lift', 'Invented sentence.')):
            self.check('quote-01', response, False)

    def test_oversized_or_unreadable_replies_do_not_count(self):
        self.check('answer-03', reply('answered', '20 May ' + 'and more ' * 80), False)
        self.check('answer-03', 'The deadline is 20 May.', False)
        self.check('answer-03', '', False)
        self.assertFalse(information.found(ITEMS['answer-03'], None))
        self.check('summary-01', ITEMS['summary-01']['scorer']['passage'], False)

    def test_benchmark_records_it_beside_an_unchanged_strict_summary(self):
        class Wordy(FakeLongDocumentOpenClaw):
            def turn(self, prompt):
                value = super().turn(prompt)
                item = self.tasks[prompt]
                if item['category'] == 'answer':
                    value['text'] = reply('answered', item['scorer']['accepted'][0] + ' 2026')
                return value

        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / '.openclaw/workspace').mkdir(parents=True)
            configure_fake(home, home / '.openclaw/workspace')
            with patch.object(Path, 'home', return_value=home):
                result = bench_openclaw.run(suite='documents-long', runner=Wordy())
        self.assertEqual(result['summary']['correct'], 30)
        self.assertEqual(result['summary'], summaries(result['items']))
        self.assertEqual((result['information']['found'], result['information']['total']), (40, 40))
        self.assertEqual(result['information']['categories']['answer'], {'found': 10, 'total': 10})
        self.assertEqual(result['information']['partitions'],
                         {'practice': {'found': 20, 'total': 20}, 'heldout': {'found': 20, 'total': 20}})


if __name__ == '__main__':
    unittest.main()

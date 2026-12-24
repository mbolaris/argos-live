"""Offline tests for per-task turn diagnostics. All data is synthetic."""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

RUNTIME_DIR = Path(__file__).resolve().parent.parent / 'runtime'
if str(RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(RUNTIME_DIR))

from argoslive import turn_diagnostics as td

KEYS = {'task_id', 'outcome', 'calls', 'last_tokens', 'total_tokens', 'retries', 'reason',
        'recovery_ms', 'elapsed_seconds', 'exhausted'}
CANARY = 'PRIVATE-CANARY'


def generation(last=100, total=250, turns=2):
    return {'last_output_tokens': last, 'total_output_tokens': total, 'assistant_turns': turns}


def empty_usage(session='sess-1', last=4096, total=8184, turns=2):
    return {'session_id': session, 'provider': 'ollama', 'model': 'qwen3.8:27b', 'output_tokens': last,
            'total_output_tokens': total, 'assistant_turns': turns, 'incomplete_turn': True,
            'no_visible_reply': True, 'replay_invalid': True}


def recovery(retries=1, reason='reasoning_only', recovery_ms=500):
    return {'retries': retries, 'reason': reason, 'recovery_ms': recovery_ms}


def item(**changes):
    return {'task_id': 'ex-ar-01', 'parse_status': 'ok', 'passed': True, 'elapsed_seconds': 12.5,
            'assistant_session_id': 'sess-1', 'generation_usage': generation(), **changes}


def empty_item(**changes):
    value = item(parse_status='empty_response', passed=False, empty_turn_usage=empty_usage())
    del value['generation_usage']
    return {**value, **changes}


def without(value, *names):
    return {key: entry for key, entry in value.items() if key not in names}


class TurnDiagnosticsTests(unittest.TestCase):
    def row(self, value):
        rows = td.summarize([value])
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), KEYS)
        self.assertIsNone(rows[0]['exhausted'])
        return rows[0]

    def assert_usage(self, value, expected):
        row = self.row(value)
        self.assertEqual((row['calls'], row['last_tokens'], row['total_tokens']), expected)

    def assert_recovery(self, value, expected):
        row = self.row(value)
        self.assertEqual((row['retries'], row['reason'], row['recovery_ms']), expected)

    def test_outcomes_and_task_order(self):
        rows = td.summarize([
            item(task_id='ex-rp-02'),
            item(task_id='ex-ar-01', passed=False),
            item(task_id='ex-md-03', passed='yes'),
            empty_item(task_id='ex-ar-09'),
            *(item(task_id=f'ex-md-1{n}', parse_status=status, passed=False)
              for n, status in enumerate(('invalid_json', 'multiple_json_blocks', 'json_not_object'))),
        ])
        self.assertEqual([(row['task_id'], row['outcome']) for row in rows], [
            ('ex-rp-02', 'exact'), ('ex-ar-01', 'incorrect'), ('ex-md-03', 'incorrect'), ('ex-ar-09', 'empty'),
            ('ex-md-10', 'malformed'), ('ex-md-11', 'malformed'), ('ex-md-12', 'malformed')])
        self.assertEqual(td.summarize([]), [])

    def test_contradictory_pass_never_becomes_exact(self):
        self.assertEqual(self.row(empty_item(passed=True))['outcome'], 'empty')
        self.assertEqual(self.row(item(parse_status='invalid_json'))['outcome'], 'malformed')

    def test_reported_usage(self):
        self.assert_usage(item(), (2, 100, 250))
        self.assert_usage(item(parse_status='invalid_json', passed=False), (2, 100, 250))
        self.assert_usage(empty_item(), (2, 4096, 8184))

    def test_absent_invalid_or_conflicting_usage_is_unknown(self):
        unknown = (None, None, None)
        cases = {
            'absent': without(item(), 'generation_usage'),
            'null': item(generation_usage=None),
            'last over total': item(generation_usage=generation(last=300)),
            'zero turns': item(generation_usage=generation(turns=0)),
            'bool turns': item(generation_usage=generation(turns=True)),
            'extra key': item(generation_usage={**generation(), 'raw': CANARY}),
            'both kinds': item(empty_turn_usage=empty_usage()),
            'conflict key present but null': item(empty_turn_usage=None),
            'empty absent': without(empty_item(), 'empty_turn_usage'),
            'empty with both kinds': empty_item(generation_usage=generation()),
            'empty with only generation': without(empty_item(generation_usage=generation()), 'empty_turn_usage'),
            'other session': empty_item(assistant_session_id='sess-2'),
            'no session': without(empty_item(), 'assistant_session_id'),
            'session not text': empty_item(assistant_session_id=['sess-1']),
            'other provider': empty_item(empty_turn_usage={**empty_usage(), 'provider': 'remote'}),
        }
        for name, value in cases.items():
            with self.subTest(name):
                self.assert_usage(value, unknown)
                self.assert_recovery({**value, 'recovery': recovery()}, unknown)

    def test_nothing_is_inferred_from_calls_tokens_or_time(self):
        for value in (item(generation_usage=generation(4096, 12288, 3)), empty_item(),
                      empty_item(empty_turn_usage=empty_usage(last=4096, total=4096, turns=1)),
                      item(exhausted=True, budget_exhaustion={'limit_tokens': 4096})):
            self.assert_recovery(value, (None, None, None))

    def test_valid_recovery_is_credited(self):
        for reason in ('reasoning_only', 'empty_response'):
            self.assert_recovery(empty_item(recovery=recovery(reason=reason)), (1, reason, 500))
        self.assert_recovery(item(recovery=recovery(2, 'mixed'), generation_usage=generation(turns=3)),
                             (2, 'mixed', 500))
        self.assert_recovery(item(recovery=recovery(recovery_ms=0)), (1, 'reasoning_only', 0))

    def test_recovery_must_fit_the_reported_turn(self):
        unknown = (None, None, None)
        self.assert_recovery(item(recovery=recovery(2)), unknown)
        self.assert_recovery(item(recovery=recovery(), generation_usage=generation(turns=1)), unknown)
        self.assert_recovery(item(recovery=recovery(recovery_ms=12500)), (1, 'reasoning_only', 12500))
        self.assert_recovery(item(recovery=recovery(recovery_ms=12501)), unknown)
        # 1.13 * 1000 is just below 1130 in floating point.
        self.assert_recovery(item(elapsed_seconds=1.13, recovery=recovery(recovery_ms=1130)),
                             (1, 'reasoning_only', 1130))
        # Timing cannot be checked without elapsed time; a record without timing still can be used.
        no_clock = without(item(), 'elapsed_seconds')
        self.assert_recovery({**no_clock, 'recovery': recovery()}, unknown)
        self.assert_recovery({**no_clock, 'recovery': recovery(recovery_ms=None)}, (1, 'reasoning_only', None))

    def test_valid_recovery_shape(self):
        for value in (recovery(), recovery(3, 'mixed', None), recovery(1, 'empty_response', 0)):
            self.assertIs(td.valid_recovery(value), True)
        bad = [None, [], 'text', {}, without(recovery(), 'recovery_ms'), {**recovery(), 'raw': CANARY},
               recovery(0), recovery(-1), recovery(True), recovery(1.0), recovery('1'), recovery(None),
               recovery(reason=None), recovery(reason='other'), recovery(reason=['mixed']), recovery(1, 'mixed'),
               recovery(recovery_ms=-1), recovery(recovery_ms=True), recovery(recovery_ms=1.5),
               recovery(recovery_ms=float('nan'))]
        for value in bad:
            with self.subTest(repr(value)):
                self.assertIs(td.valid_recovery(value), False)
                self.assert_recovery(item(recovery=value), (None, None, None))

    def test_elapsed_validation(self):
        for value in (0, 3, 12.5, td.MAX_ELAPSED_SECONDS):
            self.assertEqual(self.row(item(elapsed_seconds=value))['elapsed_seconds'], value)
        for value in (None, -1, True, '3', float('nan'), float('inf'), 10 ** 400, [3]):
            self.assertIsNone(self.row(item(elapsed_seconds=value))['elapsed_seconds'])

    def test_unidentifiable_items_are_omitted(self):
        bad_ids = (None, 7, '', ['ex-ar-01'], 'has space', '../' + CANARY, CANARY + '\n', 'x' * 65)
        bad_statuses = (None, 'ok ', 'not_scored', ['ok'], {})
        values = [None, 'text', 3, [], {}, *(item(task_id=value) for value in bad_ids),
                  *(item(parse_status=value) for value in bad_statuses)]
        self.assertEqual(td.summarize(values), [])
        self.assertEqual([row['task_id'] for row in td.summarize([*values, item(task_id='ex-rp-07')])], ['ex-rp-07'])

    def test_private_content_is_not_copied_and_input_is_unchanged(self):
        private = {'output': CANARY, 'raw_reply': CANARY, 'prompt': CANARY, 'checks': {CANARY: True},
                   'answer_sha256': CANARY, 'stderr': CANARY}
        session = CANARY.lower()
        values = [item(**private, recovery=recovery()), item(**private, recovery={**recovery(), 'reason': CANARY}),
                  empty_item(**private, assistant_session_id=session, empty_turn_usage=empty_usage(session)),
                  item(**private, generation_usage={'text': CANARY}, elapsed_seconds=CANARY)]
        before = copy.deepcopy(values)
        rows = td.summarize(values)
        self.assertEqual(len(rows), 4)
        self.assertNotIn(CANARY.lower(), json.dumps(rows, allow_nan=False).lower())
        self.assertEqual(values, before)

    def test_import_does_not_load_harder_practice(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from argoslive import turn_diagnostics; "
                "print('argoslive.harder_practice' in sys.modules, 'argoslive.auto_climb' in sys.modules)")
        done = subprocess.run([sys.executable, '-B', '-c', code, str(RUNTIME_DIR)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, 'False False'), done.stderr)

    def test_python_311_syntax(self):
        for path in (RUNTIME_DIR / 'argoslive/turn_diagnostics.py', Path(__file__)):
            ast.parse(path.read_text(encoding='utf-8'), feature_version=(3, 11))


if __name__ == '__main__':
    unittest.main()

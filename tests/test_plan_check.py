"""Checks for the finite-stock planner, using small made-up inventories."""
import importlib.util
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/offline_archive/plan_check.py'
SPEC = importlib.util.spec_from_file_location('plan_check', SCRIPT)
planner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(planner)


def example():
    # Tea is only offered in the first slot; one cup of each is in stock.
    spec = {'stock': {'tea': 1, 'soup': 1}, 'needs': ['warm', 'warm'],
            'options': {'tea': {'for': 'warm', 'use': {'tea': 1}, 'last': 1},
                        'soup': {'for': 'warm', 'use': {'soup': 1}}}}
    return spec, {'schedule': ['tea', 'soup'], 'left': {'tea': 0, 'soup': 0}}


class PlanTests(unittest.TestCase):
    def test_a_correct_plan_passes(self):
        result = planner.check(*example())
        self.assertTrue(result['valid'] and result['fully_covered'])

    def test_window_stock_and_balance_errors_are_reported(self):
        spec, answer = example()
        answer['schedule'] = ['soup', 'tea']
        self.assertEqual(len(planner.check(spec, answer)['errors']), 1)
        answer['schedule'] = ['soup', 'soup']
        self.assertFalse(planner.check(spec, answer)['valid'])
        spec, answer = example()
        answer['left']['tea'] = 1
        self.assertFalse(planner.check(spec, answer)['valid'])

    def test_an_unavoidable_gap_is_valid_but_an_avoidable_one_is_not(self):
        spec, answer = example()
        answer.update(schedule=['tea', None], left={'tea': 0, 'soup': 1})
        self.assertFalse(planner.check(spec, answer)['valid'])
        spec['stock']['soup'] = answer['left']['soup'] = 0
        result = planner.check(spec, answer)
        self.assertEqual((result['valid'], result['fully_covered'], result['gaps']), (True, False, [2]))

    def test_bad_input_is_never_valid(self):
        spec, answer = example()
        for text in ('{}', 'nonsense', '[]', '{"schedule":[],"schedule":[]}',
                     json.dumps(dict(answer, schedule=['cocoa', 'soup']))):
            self.assertFalse(planner.assess(spec, text)['valid'])
        for cost in ({'fuel': 1}, {'tea': -1}, {'tea': True}, {'tea': 1.5}):
            spec, _ = example()
            spec['options']['tea']['use'] = cost
            with self.assertRaises(ValueError):
                planner.solve(spec)

    def test_solver_matches_trying_every_plan(self):
        for stock, last, limit in itertools.product(range(4), range(1, 4), range(4)):
            spec = {'stock': {'p': stock, 'q': limit}, 'needs': ['a'] * 3,
                    'options': {'p': {'for': 'a', 'use': {'p': 1}, 'last': last},
                                'q': {'for': 'a', 'use': {'q': 1}, 'first': 2}}}
            best = min(row.count(None) for row in itertools.product(['p', 'q', None], repeat=3)
                       if row.count('p') <= stock and row.count('q') <= limit
                       and row[0] != 'q' and 'p' not in row[last:])
            gaps, plan = planner.solve(spec)
            self.assertEqual(gaps, best)
            self.assertTrue(planner.check(spec, plan)['valid'])

    def test_command_exit_code(self):
        spec, answer = example()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'scenario.json'
            path.write_text(json.dumps(spec), encoding='utf-8')
            codes = [subprocess.run([sys.executable, str(SCRIPT), str(path)], input=text, text=True,
                                    capture_output=True).returncode for text in (json.dumps(answer), 'bad')]
        self.assertEqual(codes, [0, 1])


if __name__ == '__main__':
    unittest.main()

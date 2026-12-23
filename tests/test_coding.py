"""The coding suite: expected values, sandboxed scoring and refusal without a sandbox."""
import contextlib
import io
import importlib.util
from itertools import combinations, permutations
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'runtime'), str(ROOT / 'tests')]
from argoslive import bench_openclaw, code_sandbox, coding
from argoslive.assistant_trial import TrialTurnError
from argoslive.evaluation_jobs import Jobs
from test_bench_openclaw import configure_fake


# Written separately from scripts/build-coding-suite.py, mostly by brute force.
def coverage_gaps(shifts, start, end):
    # Every boundary is a whole hour, so check the window hour by hour.
    free = [hour for hour in range(start, end) if not any(a <= hour < b for a, b in shifts)]
    gaps = []
    for hour in free:
        if gaps and gaps[-1][1] == hour:
            gaps[-1][1] += 1
        else:
            gaps.append([hour, hour + 1])
    return gaps


def share_out(total, weights):
    units, left = [], []
    for position, weight in enumerate(weights):
        share, rest = divmod(total * weight, sum(weights))
        units.append(share)
        left.append((rest, -position))
    for _ in range(total - sum(units)):
        best = max(left)
        left.remove(best)
        units[-best[1]] += 1
    return units


def busiest_window(times, width):
    counts = [(len([x for x in times if x in range(t, t + width)]), -t) for t in times]
    return [-max(counts)[1], max(counts)[0]] if counts else []


def standings(points):
    totals = sorted(points.values(), reverse=True)
    return sorted([totals.index(value) + 1, name] for name, value in points.items())


def days_of_water(stock, daily, reserve):
    days = 0
    while stock - sum(daily[i % len(daily)] for i in range(days + 1)) >= reserve:
        days += 1
    return days


def latest_readings(records):
    names = sorted({record[0] for record in records})
    return [max((r[1], i, r) for i, r in enumerate(records) if r[0] == name)[2] for name in names]


def smooth(values):
    padded = [None, *values, None]
    groups = [[v for v in padded[i:i + 3] if v is not None] for i in range(len(values))]
    return [sum(group) // len(group) for group in groups]


def first_at_least(values, target):
    return len([value for value in values if value < target])


def tank_totals(text):
    times = {f'{h:02d}:{m:02d}' for h in range(24) for m in range(60)}
    totals = {}
    for line in text.split('\n'):
        parts = line.split()
        if (len(parts) == 3 and parts[0] in times and parts[1].isalpha()
                and parts[2][0] in '+-' and parts[2][1:].isdigit()):
            totals.setdefault(parts[1], []).append(int(parts[2]))
    return {tank: sum(changes) for tank, changes in totals.items()}


def expand_boxes(text):
    found = []
    for part in text.replace(' ', '').split(','):
        first, dash, last = part.partition('-')
        if first:
            low, high = sorted((int(first), int(last if dash else first)))
            found += [n for n in range(low, high + 1) if n not in found]
    return sorted(found)


def duration_seconds(text):
    total, allowed, digits = 0, 'hms', ''
    for character in text:
        if character in '0123456789':
            digits += character
        elif digits and character in allowed:
            total += int(digits) * {'h': 3600, 'm': 60, 's': 1}[character]
            allowed, digits = allowed[allowed.index(character) + 1:], ''
        else:
            return -1
    return total if text and not digits else -1


def split_fields(line):
    return next(csv.reader([line]), None) or ['']


def fewest_trips(loads, capacity):
    def pairs(left):
        if len(left) < 2:
            return 0
        rest = left[1:]
        return max([pairs(rest)] + [1 + pairs(rest[:i] + rest[i + 1:])
                                    for i in range(len(rest)) if left[0] + rest[i] <= capacity])
    return len(loads) - pairs(loads)


def work_order(jobs, needs):
    # Permutations of sorted names come in alphabetical order, so the first valid one is wanted.
    for order in permutations(sorted(jobs)):
        if all(order.index(earlier) < order.index(job) for job, earlier in needs):
            return list(order)
    return []


def best_load(items, limit):
    if len(items) <= 12:
        return max(sum(v for _, v in chosen) for size in range(len(items) + 1)
                   for chosen in combinations(items, size) if sum(w for w, _ in chosen) <= limit)
    reachable = {0: 0}
    for weight, value in items:
        for used, worth in list(reachable.items()):
            if used + weight <= limit:
                reachable[used + weight] = max(reachable.get(used + weight, 0), worth + value)
    return max(reachable.values())


def quickest_route(roads, start, goal):
    best = {start: 0}
    for _ in range(len(roads) + 1):
        for a, b, minutes in roads + [[b, a, m] for a, b, m in roads]:
            if a in best:
                best[b] = min(best.get(b, best[a] + minutes), best[a] + minutes)
    return best.get(goal, -1)


def trusted_run(program, *, timeout=3.0, cancel=None):
    """Stand-in for the sandbox. Only for fixtures written in this repository."""
    done = subprocess.run([sys.executable, '-I', '-c', program], capture_output=True, text=True, timeout=60)
    return {'state': 'completed' if done.returncode == 0 else 'error', 'returncode': done.returncode,
            'stdout': done.stdout, 'stderr': done.stderr, 'elapsed_seconds': 0}


@contextlib.contextmanager
def trusted_sandbox():
    with patch.object(code_sandbox, 'run', trusted_run), patch.object(code_sandbox, 'available', lambda: True):
        yield


class FakeOpenClaw:
    def __init__(self, field='reference'):
        self.answers = {item['prompt']: item[field] for item in coding.load()['items']}

    def turn(self, prompt):
        return {'text': self.answers[prompt], 'elapsed_seconds': .1, 'session_id': 'coding-session',
                'provider': 'ollama', 'model': 'ollama/qwen3.8:27b'}


class CodingSuiteTests(unittest.TestCase):
    def setUp(self):
        self.data = coding.load()
        self.item = self.data['items'][0]

    def test_generator_matches_the_packaged_suite(self):
        spec = importlib.util.spec_from_file_location('build_coding', ROOT / 'scripts/build-coding-suite.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.build(), self.data)

    def test_every_expected_value_has_a_second_solution(self):
        for item in self.data['items']:
            rule = item['scorer']
            for case in rule['cases']:
                with self.subTest(item=item['id'], args=case['args']):
                    value = globals()[rule['function']](*json.loads(json.dumps(case['args'])))
                    self.assertTrue(coding.same(json.loads(json.dumps(value)), case['expected']), value)

    def test_fixtures_score_as_pass_wrong_and_malformed(self):
        with trusted_sandbox():
            for item in self.data['items']:
                with self.subTest(item=item['id']):
                    passed = coding.score(item, item['reference'])
                    self.assertEqual((passed['outcome'], passed['score']), ('pass', 1))
                    self.assertEqual(passed['cases_passed'], passed['cases_total'])
                    wrong = coding.score(item, item['wrong'])
                    self.assertEqual((wrong['outcome'], wrong['failure_reason']), ('wrong_answer', 'failed-cases'))
                    self.assertLess(wrong['cases_passed'], wrong['cases_total'])
                    self.assertEqual(coding.score(item, item['malformed'])['outcome'], 'format_error')

    def test_unreadable_replies_never_reach_the_sandbox(self):
        code = 'def coverage_gaps(shifts, start, end):\n    return []\n'
        replies = ['', '   ', None, 'def other():\n    pass', 'def coverage_gaps(:', '\ud800',
                   f'```\n{code}```\n```\n{code}```', f'```python\n{code}', code + '#' + 'x' * 13000,
                   'x = ' + '(' * 5000]
        with patch.object(code_sandbox, 'run') as run:
            for reply in replies:
                self.assertEqual(coding.score(self.item, reply)['outcome'], 'format_error', repr(reply)[:60])
            run.assert_not_called()

    def test_prose_around_one_code_block_is_accepted(self):
        with trusted_sandbox():
            reply = 'Here it is:\n\n' + self.item['reference'] + '\n\nIt sorts first.'
            self.assertEqual(coding.score(self.item, reply)['outcome'], 'pass')

    def test_expected_values_never_enter_the_sandbox(self):
        for item in self.data['items']:
            sent = coding.program('pass', item['scorer']['function'], item['scorer']['cases'])
            self.assertNotIn('expected', sent)
        cases = [{'args': [1], 'expected': 'secret-answer'}]
        self.assertNotIn('secret-answer', coding.program('pass', 'f', cases))

    def test_results_are_compared_by_type(self):
        self.assertTrue(coding.same([1, 'a'], [1, 'a']))
        for value, expected in [(True, 1), (1.0, 1), ([1], [1, 2]), (None, 0), ({'a': 1}, {'b': 1})]:
            self.assertFalse(coding.same(value, expected))

    def test_bad_sandbox_output_is_a_crash_only_while_the_sandbox_works(self):
        for state, stdout, reason in [('timeout', '', 'timeout'), ('error', '', 'crashed'),
                                      ('completed', '{"rows": null}', 'crashed'), ('completed', '[]', 'crashed'),
                                      ('completed', '{"rows": [{"value": 1}]}', 'crashed')]:
            reply = {'state': state, 'stdout': stdout}
            with patch.object(code_sandbox, 'run', return_value=reply), \
                 patch.object(code_sandbox, 'available', return_value=True):
                self.assertEqual(coding.score(self.item, self.item['reference'])['failure_reason'], reason)
        with patch.object(code_sandbox, 'run', return_value={'state': 'error', 'stdout': ''}), \
             patch.object(code_sandbox, 'available', return_value=False):
            with self.assertRaises(code_sandbox.Unavailable):
                coding.score(self.item, self.item['reference'])

    def test_changed_suites_are_rejected(self):
        changes = [lambda d: d['items'].pop(), lambda d: d['items'][0].update(id='implement-02'),
                   lambda d: d['items'][0]['scorer'].update(partition='heldout'),
                   lambda d: d['items'][0]['scorer'].update(function='Bad Name'),
                   lambda d: d['items'][0].update(malformed=d['items'][0]['reference']),
                   lambda d: d['items'][0]['scorer']['cases'][0].pop('expected'),
                   lambda d: d.update(calibration_status='calibrated')]
        for change in changes:
            data = coding.load()
            change(data)
            with self.assertRaises(ValueError):
                coding.validate(data)


class CodingRunnerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        configure_fake(self.home, self.home / '.openclaw/workspace')

    def test_run_reports_partitions_and_redacts_heldout_prompts(self):
        events = []
        with trusted_sandbox():
            result = bench_openclaw._run(
                suite='coding', home=self.home, runner=FakeOpenClaw(), progress=events.append)
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/coding/1.0.0')
        self.assertEqual(result['summary']['correct'], 16)
        self.assertEqual({k: v['total'] for k, v in result['summary']['partitions'].items()},
                         {'practice': 8, 'heldout': 8})
        self.assertEqual({k: v['total'] for k, v in result['summary']['categories'].items()},
                         {name: 4 for name in coding.CATEGORIES})
        self.assertEqual(result['calibration_status'], 'uncalibrated')
        self.assertEqual(result['omitted_categories'], [])
        heldout = {i['id'] for i in coding.load()['items'] if i['scorer']['partition'] == 'heldout'}
        for event in events:
            self.assertEqual(event.get('question_redacted'), event['item_id'] in heldout)

    def test_a_silent_answer_keeps_its_partition(self):
        silent = next(i for i in coding.load()['items'] if i['id'] == 'parse-04')

        class Silent(FakeOpenClaw):
            def turn(self, prompt):
                if prompt == silent['prompt']:
                    raise TrialTurnError('empty-reply')
                return super().turn(prompt)

        with trusted_sandbox():
            result = bench_openclaw._run(suite='coding', home=self.home, runner=Silent())
        item = next(i for i in result['items'] if i['item_id'] == 'parse-04')
        self.assertEqual((item['no_reply'], item['category'], item['partition']), (True, 'parse', 'heldout'))
        self.assertEqual({k: (v['correct'], v['total']) for k, v in result['summary']['partitions'].items()},
                         {'practice': (8, 8), 'heldout': (7, 8)})

    def test_no_sandbox_means_no_model_work_and_no_fallback(self):
        runner = FakeOpenClaw()
        with patch.object(code_sandbox, 'available', return_value=False), \
             patch.object(runner, 'turn') as turn, patch.object(bench_openclaw, 'reserve') as reserve:
            with self.assertRaises(code_sandbox.Unavailable):
                bench_openclaw._run(suite='coding', runner=runner)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(bench_openclaw.main(['--suite', 'coding', '--json']), 69)
            turn.assert_not_called()
            reserve.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())['status'], 'unavailable')
        with patch.object(code_sandbox, 'available', return_value=False):
            with self.assertRaises(code_sandbox.Unavailable):
                Jobs(self.home).start('coding')

    def test_losing_the_sandbox_mid_run_stops_without_scoring(self):
        with patch.object(code_sandbox, 'available', return_value=True), \
             patch.object(coding, 'score', side_effect=code_sandbox.Unavailable('gone')):
            result = bench_openclaw._run(suite='coding', home=self.home, runner=FakeOpenClaw())
        self.assertEqual((result['state'], result['failure_code'], result['items']),
                         ('failed', 'code-sandbox-unavailable', []))
        self.assertEqual(TrialTurnError('code-sandbox-unavailable').code, 'code-sandbox-unavailable')

    def test_other_suites_do_not_need_the_sandbox(self):
        with patch.object(code_sandbox, 'available', side_effect=AssertionError('probed')):
            bench_openclaw.require_sandbox('quick')


@unittest.skipUnless(sys.platform == 'linux', 'Actual sandbox requires Linux')
class LinuxCodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not code_sandbox.available():
            if os.environ.get('ARGOS_SANDBOX_REQUIRED') == '1':
                raise RuntimeError('Required actual Linux sandbox probe failed')
            raise unittest.SkipTest('bubblewrap/isolation unavailable')
        cls.items = coding.load()['items']

    def test_all_fixtures_in_the_real_sandbox(self):
        for item in self.items:
            with self.subTest(item=item['id']):
                self.assertEqual(coding.score(item, item['reference'])['outcome'], 'pass')
                self.assertEqual(coding.score(item, item['wrong'])['outcome'], 'wrong_answer')

    def test_hostile_answers_are_contained(self):
        head = 'def coverage_gaps(shifts, start, end):\n    '
        for body, reason in [('while True: pass', 'timeout'), ('import os; os._exit(0)', 'crashed'),
                             ('raise SystemExit', 'failed-cases'), ('return "x" * 9000', 'crashed'),
                             ('return open("/etc/passwd").read()', 'failed-cases'),
                             ('import os; os.write(1, b\'{"rows": []}\\n\'); os._exit(0)', 'crashed'),
                             ('import socket; return socket.socket()', 'failed-cases')]:
            with self.subTest(body=body):
                result = coding.score(self.items[0], head + body)
                self.assertEqual(result['outcome'], 'wrong_answer')
                self.assertIn(result['failure_reason'], (reason, 'crashed'))


if __name__ == '__main__':
    unittest.main()

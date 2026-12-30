"""long-jobs and pc-admin: every answer is worked out again from the question text alone.

The solvers here share no code with scripts/build-worked-suites.py, so a mistake in a
question maker, or a question that leaves its answer open, fails this test.
"""
from collections import Counter
from functools import lru_cache
import importlib.util
from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import ability, controller_bridge, instruction_changes, proctor_campaign

FAMILIES = {'long-jobs': ('queue', 'recover', 'shelf'),
            'pc-admin': ('storage', 'access', 'network', 'backup', 'incident')}


def ints(pattern, text):
    return [tuple(int(x) if x.isdigit() else x for x in (m if isinstance(m, tuple) else (m,))) for m in re.findall(pattern, text, re.M)]


def solve_dossier(text):
    last = int(re.search(r'On the evening of day (\d+)', text)[1])
    begin = ints(r'(\w+) began day 1 with (\d+) litres and uses (\d+) litres a day', text)
    notes = {n: [day, body] for n, day, body in ints(r'^Note (\d+) \(day (\d+)\): (.*)$', text)}
    for number, value in ints(r'in note (\d+) should be (\d+)', text):
        notes[number][1] = re.sub(r'\d+(?= litres)', str(value), notes[number][1])
    found = {}
    for site, opening, daily in begin:
        rates, moves, counts = [(1, daily)], [], [(0, opening)]
        for day, body in notes.values():
            if m := re.fullmatch(rf'Recount at {site}: (\d+) litres\.', body):
                counts.append((day, int(m[1])))
            elif m := re.fullmatch(rf'Delivery to {site}: (\d+) litres\.', body):
                moves.append((day, int(m[1])))
            elif m := re.fullmatch(r'(\d+) litres moved from (\w+) to (\w+)\.', body):
                moves += [(day, int(m[1]) * sign) for place, sign in ((m[2], -1), (m[3], 1)) if place == site]
            elif m := re.fullmatch(rf'{site} now uses (\d+) litres a day, starting today\.', body):
                rates.append((day, int(m[1])))
        since, level = max(counts)
        rate = lambda day: max(r for r in rates if r[0] <= day)[1]
        level += sum(n for day, n in moves if day > since) - sum(rate(day) for day in range(since + 1, last + 1))
        found[site] = (level // rate(last), level)
    low = min(v[0] for v in found.values())
    (site,) = [s for s, v in found.items() if v[0] == low]
    return dict(site=site, litres=found[site][1], full_days=low)


def solve_plan(text):
    limits = ints(r'(\d+) hours(?: of work)? and (\d+) units', text)
    jobs = {k: v for k, *v in ints(r'^([A-Z]): (\d+) hours, (\d+) battery, worth (\d+)$', text)}
    needs = ints(r'([A-Z]) may only be done if ([A-Z]) is done', text)
    fits = lambda chosen, day: all(sum(jobs[k][i] for k in chosen) <= limits[day][i] for i in (0, 1))
    options = []
    for n in range(len(jobs) + 1):
        for first in combinations(jobs, n):
            if not fits(first, 0) or any(k in first and other not in first for k, other in needs):
                continue
            rest = [k for k in jobs if k not in first]
            for m in range(len(rest) + 1):
                for second in combinations(rest, m):
                    if fits(second, 1) and not any(k in second and other not in first + second for k, other in needs):
                        options.append((sum(jobs[k][2] for k in first + second), ','.join(first), ','.join(second)))
    best = max(options)[0]
    ((worth, one, two),) = [o for o in options if o[0] == best]
    return dict(worth=worth, day1=one, day2=two)


def solve_recover(text):
    steps = {}
    for number, minutes, undo, results, spare in ints(r'^(\d+)\. \w+: (\d+) min, undo (\d+) min, main tool results in order: ([a-z, ]+)\. (.*)$', text):
        steps[number] = dict(minutes=minutes, undo=undo, queue=results.split(', '), spare=(re.findall(r'Spare tool: (\w+)', spare) or [None])[0])
    saves = [int(n) for n in re.findall(r'just before step (\d+)', text)]
    spent, calls, failures, done, step = [], 0, 0, [], 1
    pairs, again = 'Two busy answers in a row' in text, 'takes 2 minutes less than' in text
    seen = set()
    while step in steps:
        s, timeouts, won, heard = steps[step], 0, False, ''
        while timeouts < 2 and not won:
            answer = s['queue'].pop(0)
            calls += 1
            won = answer == 'ok'
            heard += answer[0]
            # Pairs of busy answers are counted inside each unbroken stretch of them.
            timeouts = heard.count('t') + (sum(len(run) // 2 for run in re.findall('b+', heard)) if pairs else 0)
            spent.append({'ok': s['minutes'], 'timeout': 10, 'busy': 5}[answer])
        if not won and s['spare']:
            calls += 1
            won = s['spare'] == 'ok'
            spent.append(2 * s['minutes'] if won else 10)
        if won:
            spent.append(-2 if again and step in seen else 0)
            seen.add(step)
            done.append(step)
            step += 1
            continue
        failures += 1
        back = max([n for n in saves if n <= step] or [1])
        spent += [steps[n]['undo'] for n in done if n >= back]
        done = [n for n in done if n < back]
        if failures == (3 if 'At the third failure' in text else 2):
            return dict(state='stopped', steps_done=len(done), minutes=sum(spent), calls=calls)
        step = back
    return dict(state='finished', steps_done=len(done), minutes=sum(spent), calls=calls)


def solve_repair(text):
    code = {n: body.strip() for n, body in ints(r'^ ?(\d+) (.*)$', text)}
    weight = json.loads(re.search(r'weight = (\{.*\})', text)[1].replace("'", '"'))
    get = lambda pattern: [int(x) if x.isdigit() else x for x in re.search(pattern, text).groups()]
    (skip,), (_, cap) = get(r'Rows of kind (\w+) are ignored'), get(r'amount above (\d+) counts as (\d+)')
    (long,), (line, fee) = get(r'run length is (\d+) or more'), get(r'total is (\d+) or more before the row is added, (\d+) is taken')
    every, bonus = get(r'After every (\d+)th counted row, (\d+) is added')
    wanted = {f"if kind == '{skip}': continue", f'amount = min(amount, {cap})', 'run = run + 1 if kind == last else 1',
              f'if run >= {long}: amount = amount // 2', f'if total >= {line}: total = total - {fee}',
              'total = total + amount * weight[kind]', f'if count % {every} == 0: total = total + {bonus}',
              'def settle(rows):', 'total = count = run = 0', 'last = None', 'for kind, amount in rows:', 'count = count + 1',
              'last = kind', 'return total'}
    (wrong,) = [n for n, body in code.items() if body not in wanted and not body.startswith('weight =')]
    total, run, previous = 0, 0, None
    rows = [r for r in ints(r'\((\w+), (\d+)\)', text.split('Input rows:')[1]) if r[0] != skip]
    for count, (kind, amount) in enumerate(rows, 1):
        run = run + 1 if kind == previous else 1
        previous = kind
        amount = cap if amount > cap else amount
        if run >= long:
            amount = amount // 2
        total -= fee if total >= line else 0
        total += amount * weight[kind] + (bonus if count % every == 0 else 0)
    return dict(line=wrong, result=total)


def solve_queue(text):
    jobs = {k: (at, long, rank, 'press' in more) for k, at, long, rank, more in
            ints(r'^(\w): arrives at minute (\d+), (\d+) minutes of work, priority (\d)(.*)$', text)}
    patience = int(re.search(r'arrived (\d+) or more', text)[1])
    shut, back = map(int, re.search(r'closed from minute (\d+) until minute (\d+)', text).groups())
    need, on, ends, line, out, breaks = {k: j[1] for k, j in jobs.items()}, {}, {}, set(), [], 0
    # Nothing can change between arrivals, finishes and bench 2 opening again, so only those minutes are visited.
    clock = -1
    while len(out) < len(jobs):
        clock = min([t for t in [*(j[0] for j in jobs.values()), back, *ends.values()] if t > clock])
        for bench in [b for b in on if ends[b] == clock]:
            out.append(on.pop(bench))
            del ends[bench]
        line |= {k for k, j in jobs.items() if j[0] == clock}
        benches = [b for b in (1, 2) if b == 1 or not shut <= clock < back]
        for bench in benches:
            held = [jobs[k][3] for k in on.values()]
            choice = sorted((max(1, jobs[k][2] - (clock - jobs[k][0] >= patience)), jobs[k][0], k) for k in line if not (jobs[k][3] and any(held)))
            if bench not in on and choice:
                on[bench] = choice[0][2]
                ends[bench] = clock + need[on[bench]]
                line.remove(on[bench])
        for k in [k for k in line if jobs[k][0] == clock and jobs[k][2] == 1]:
            least = sorted((jobs[on[b]][2], b) for b in benches if b in on and jobs[on[b]][2] != 1)
            if least:
                bench = least[-1][1]
                need[on[bench]] = ends[bench] - clock + 5
                line = line - {k} | {on[bench]}
                on[bench], ends[bench] = k, clock + need[k]
                breaks += 1
    return dict(order=','.join(out), minute=clock, interruptions=breaks)


def solve_shelf(text):
    row = re.search(r'positions 1 to 12: ([A-Z ]+)', text)[1].replace(' ', '')
    rows, fronts = [''], 0
    for number, line in ints(r'^(\d+)\. (.*)$', text):
        assert number == len(rows)
        rows.append(row)
        nums = [int(n) for n in re.findall(r'\d+', line)]
        names = re.findall(r'\b[A-Z]\b', line)
        if 'trade places' in line:
            row = row.translate(str.maketrans(''.join(names), ''.join(names[::-1])))
        elif 'just right of' in line:
            row = row.replace(names[0], '').replace(names[1], names[1] + names[0])
        elif line.startswith('turn round'):
            row = row[:nums[0] - 1] + ''.join(reversed(row[nums[0] - 1:nums[1]])) + row[nums[1]:]
        elif line.startswith('if '):
            rest, left = row.replace(names[2], ''), bool(re.search(f'{names[0]}.*{names[1]}', row))
            row, fronts = names[2] + rest if left else rest + names[2], fronts + left
        elif line.startswith('the box at'):
            box = row[nums[0] - 1]
            rest = row.replace(box, '')
            row = rest[:nums[1] - 1] + box + rest[nums[1] - 1:]
        else:
            row = rows[int(re.fullmatch(r'put the row back as it was just before step (\d+)', line)[1])]
    return dict(order=row, fronts=fronts)


def solve_storage(text):
    now, before, health = re.split(r'\n\n', text)[:3]
    drives = {s: dict(letter=l, size=size, used=used, role=role) for l, s, size, used, role in
              ints(r'^(sd\w)  serial (\w+)  (\d+) GB  (\d+) GB used  (\w+)$', now)}
    old = dict(ints(r'^(sd\w)  (\w+)$', before))
    for letter, pending, wear in ints(r'^/dev/(sd\w): pending sectors (\d+), wear used (\d+)%$', health):
        drives[old[letter]].update(pending=pending, wear=wear)
    data = {s: d for s, d in drives.items() if d['role'] == 'data'}
    room = {s: d['size'] - d['used'] for s, d in data.items() if d['pending'] == 0 and d['wear'] < 90}
    moves = []
    for bad in sorted((s for s in data if data[s]['pending']), key=lambda s: data[s]['pending'], reverse=True):
        able = {s: n for s, n in room.items() if n >= data[bad]['used'] + 50}
        target = min(able, key=able.get)
        assert list(able.values()).count(able[target]) == 1
        room[target] -= data[bad]['used']
        moves.append((bad, target))
    return dict(moves=','.join('>'.join(m) for m in moves), last_target=data[moves[-1][1]]['letter'],
                free_total=sum(n for s, n in room.items() if s in {m[1] for m in moves}))


def members(text):
    return {p: set(g.split(' and ')) for p, g in re.findall(r'(\w+) is in (\w+(?: and \w+)?)', text)}


def solve_linux(text):
    who = members(text)
    nodes = re.findall(r'^([d-][rwxsStT-]{9})  (\w+)  (\w+)  (\S+)$', text, re.M)
    *folders, file = nodes

    def may(person, node, letter):
        mode, owner, group, _ = node
        part = mode[1:4] if person == owner else mode[4:7] if group in who[person] else mode[7:10]
        return letter in part.replace('s', 'x').replace('t', 'x')
    inside = [p for p in who if all(may(p, f, 'x') for f in folders)]
    sticky = folders[-1][0][9] in 'tT'
    pick = lambda test: ','.join(sorted(p for p in inside if test(p)))
    return dict(read=pick(lambda p: may(p, file, 'r')), write=pick(lambda p: may(p, file, 'w')),
                delete=pick(lambda p: may(p, folders[-1], 'w') and (not sticky or p in (file[1], folders[-1][1]))))


def solve_windows(text):
    who, (own, share) = members(text), text.split('Entries on the share:')
    local = [(h, a, w, set(r.split(', '))) for h, a, w, r in re.findall(r'^- (explicit|inherited) (allow|deny) (\w+): (.*)$', own, re.M)]
    over = [(a, w, set(r.split(', '))) for a, w, r in re.findall(r'^- (allow|deny) (\w+): (.*)$', share, re.M)]

    def may(person, right):
        names = who[person] | {person}
        votes = {(h, a) for h, a, w, r in local if w in names and right in r}
        level = 'explicit' if any(h == 'explicit' for h, _ in votes) else 'inherited'
        remote = {a for a, w, r in over if w in names and right in r}
        return (level, 'allow') in votes and (level, 'deny') not in votes and remote == {'allow'}
    return {r: ','.join(sorted(p for p in who if may(p, r))) for r in ('read', 'write', 'delete')}


def solve_access(text):
    return solve_linux(text) if text.startswith('A Linux') else solve_windows(text)


def number(address):
    a, b, c, d = map(int, address.split('.'))
    return a << 24 | b << 16 | c << 8 | d


def within(address, net):
    if net == 'anywhere':
        return True
    base, bits = net.split('/')
    return number(address) >> 32 - int(bits) == number(base) >> 32 - int(bits) if int(bits) else True


def solve_network(text):
    routes = [(net, link, metric) for net, link, metric in ints(r'^([\d.]+/\d+) via (\w+) metric (\d+)$', text)]
    rules = re.findall(r'^\d+\. (allow|deny) (\w+) from (\S+) to (\S+) (any port|ports? [\d-]+)$', text, re.M)
    out = {}
    for name, proto, src, dst, port in re.findall(r'^(P\d+): (\w+) from (\S+) to (\S+) port (\d+)$', text, re.M):
        verdict = 'deny'
        for act, p, s, d, ports in rules:
            span = [int(x) for x in re.findall(r'\d+', ports)] or [0, 65535]
            if p in (proto, 'any') and within(src, s) and within(dst, d) and span[0] <= int(port) <= span[-1]:
                verdict = act
                break
        ranked = sorted((-int(net.split('/')[1]), metric, link) for net, link, metric in routes if within(dst, net))
        out[name] = ranked[0][2] if verdict == 'allow' else 'blocked'
    return out


def solve_backup(text):
    sets = ints(r'^(\w\d\d) (full|differential|incremental) (\d+) GB$', text)
    names = [s[0] for s in sets]
    checks = text.split('Checks found that ')[1].split('. A damaged')[0]
    lost = set(re.findall(r'\b\w\d\d\b', checks))
    bad = names.index(re.search(r'files when (\w+) was made', text)[1])

    @lru_cache(None)
    def path(i):
        """Sets needed for set i, or None if one is unusable."""
        name, kind, _ = sets[i]
        if name in lost:
            return None
        if kind == 'full':
            return (i,)
        above = i - 1 if kind == 'incremental' else max(j for j in range(i) if sets[j][1] == 'full')
        return None if path(above) is None else path(above) + (i,)
    able = [i for i in range(bad) if path(i)]
    recent = int(re.search(r'Keep the (\d+) newest good sets', text)[1])
    weekly = {i // 7: i for i in able}  # later sets of a week replace earlier ones
    stay = set().union(*(path(i) for i in [*able[-recent:], *weekly.values()]))
    return dict(newest=names[able[-1]], good=len(able), kept=len(stay), kept_gigabytes=sum(sets[i][2] for i in stay))


def solve_incident(text):
    seconds = lambda t: sum(int(x) * y for x, y in zip(t.split(':'), (3600, 60, 1)))
    rows = re.findall(r'^(\w+) on (\w+), needs ([\w, ]+), takes (\d+) s to start$', text, re.M)
    needs = {s: set() if n == 'nothing' else set(n.split(', ')) for s, _, n, _ in rows}
    takes = {s: int(t) for s, _, _, t in rows}
    ahead = {h: int(n or 0) * (-1 if way == 'behind' else 1) for h, n, way in
             re.findall(r'(\w+) is (?:right|(\d+) seconds (ahead|behind))', text.split('Clocks: ')[1].split('\n')[0])}
    down = {}
    for clock, host, service, state in re.findall(r'^([\d:]{8}) (\w+) (\w+): (failed|running again)$', text, re.M):
        if state == 'failed':
            down[service] = seconds(clock) - ahead[host]
        else:
            del down[service]
    cause = min(down, key=down.get)
    affected, grown = {cause}, True
    while grown:
        more = {s for s, n in needs.items() if n & affected} - affected
        affected |= more
        grown = bool(more)
    assert affected == set(down)
    order = []
    while len(order) < len(affected):
        order.append(sorted(s for s in affected - set(order) if not needs[s] & (affected - set(order)))[0])
    begin = seconds(re.search(r'At ([\d:]{8}) true time', text)[1])
    return dict(cause=cause, restart_order=','.join(order), outage_seconds=begin + sum(takes[s] for s in order) - down[cause])


SOLVERS = {name.removeprefix('solve_'): solver for name, solver in globals().items() if name.startswith('solve_')}


def generator():
    spec = importlib.util.spec_from_file_location('build_worked_suites', ROOT / 'scripts/build-worked-suites.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WorkedSuiteTests(unittest.TestCase):
    def test_every_saved_answer_follows_from_its_question(self):
        for suite in FAMILIES:
            for item in ability.load(suite)['items']:
                with self.subTest(item=item['id']):
                    self.assertEqual(SOLVERS[item['category']](item['prompt']), item['scorer']['expected'])

    def test_the_makers_agree_with_the_solvers_on_fresh_questions(self):
        maker = generator()
        for suite, families in FAMILIES.items():
            for family in families:
                for level in sorted({*((20, 30, 60) if family == 'shelf' else (1, 5, 9)), *maker.LEVELS[family]}):
                    for number in range(1, 9):
                        item = maker.make(suite, family, number, ('practice', 'heldout')[number % 2], level, 'check')
                        with self.subTest(item=item['id'], level=level):
                            self.assertLessEqual(len(item['prompt']), 4096)
                            self.assertEqual(SOLVERS[family](item['prompt']), item['scorer']['expected'])

    def test_earlier_versions_stay_loadable_and_correct(self):
        for suite, version in (('long-jobs', '1.0.0'), ('long-jobs', '1.1.0'), ('pc-admin', '1.0.0')):
            old = ability.load(suite, version=version)
            self.assertEqual((old['version'], ability.load(suite)['version']), (version, {'long-jobs': '1.3.0', 'pc-admin': '1.2.0'}[suite]))
            self.assertFalse({i['prompt'] for i in old['items']} & {i['prompt'] for i in ability.load(suite)['items']})
            early = ('dossier', 'plan', 'recover', 'repair') if suite == 'long-jobs' else FAMILIES[suite]
            self.assertEqual({i['category'] for i in old['items']}, set(early))
            for item in old['items']:
                with self.subTest(item=item['id']):
                    self.assertEqual(SOLVERS[item['category']](item['prompt']), item['scorer']['expected'])

    def test_long_jobs_keeps_half_of_the_last_version_unchanged(self):
        old, new = (ability.load('long-jobs', version=version)['items'] for version in ('1.2.0', '1.3.0'))
        for item in old:
            self.assertEqual(SOLVERS[item['category']](item['prompt']), item['scorer']['expected'])
        self.assertEqual(Counter((i['category'], i['scorer']['partition']) for i in old),
                         {(f, p): n for f in ('queue', 'recover') for p, n in (('practice', 8), ('heldout', 4))})
        kept = [i for i in new if i['category'] != 'shelf']
        self.assertEqual(len(kept), 12)
        for item in kept:
            self.assertIn(item, old)

    def test_the_shorter_pc_admin_only_drops_the_last_held_out_questions(self):
        longer = ability.load('pc-admin', version='1.1.0')
        self.assertEqual(len(longer['items']), 30)
        self.assertEqual(ability.load('pc-admin')['items'], [i for i in longer['items'] if not i['id'].endswith('-06')])

    def test_campaigns_know_both_suites_and_only_keep_on_the_resized_version(self):
        for suite in FAMILIES:
            data = ability.load(suite)
            self.assertEqual(controller_bridge.CAMPAIGN_SUITE_TOTALS[suite], len(data['items']))
            self.assertIn(suite, proctor_campaign.MEASUREMENT_SUITES)
            rules = instruction_changes.POLICY['partition_keep_rules']
            self.assertIn(f"argos-openclaw-ability/{suite}/{data['version']}", rules)
            self.assertEqual(sum(key.startswith(f'argos-openclaw-ability/{suite}/') for key in rules), 1)

    def test_saved_files_match_the_generator(self):
        done = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/build-worked-suites.py'), '--check'], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_halves_are_balanced_and_use_different_names(self):
        for suite, families in FAMILIES.items():
            items = ability.load(suite)['items']
            self.assertEqual(Counter((i['category'], i['scorer']['partition']) for i in items),
                             {(f, p): n for f in families for p, n in zip(('practice', 'heldout'), ability.LONG_JOBS_COUNTS.get(f, (3, 2)))})
            self.assertEqual(len({i['prompt'] for i in items}), len(items))
        names = generator().NAMES
        for pool in ('sites', 'people', 'groups', 'hosts', 'services', 'kinds', 'tools', 'links'):
            self.assertFalse(set(names['practice'][pool]) & set(names['heldout'][pool]), pool)

    def test_questions_name_every_answer_key_and_score_as_intended(self):
        for suite in FAMILIES:
            for item in ability.load(suite)['items']:
                for key in item['scorer']['expected']:
                    self.assertIn(f'"{key}"', item['prompt'])
                self.assertEqual([ability.score(item, item[k])['outcome'] for k in ('reference', 'wrong', 'malformed')],
                                 ['pass', 'wrong_answer', 'format_error'])

    def test_shown_work_is_allowed_and_the_last_object_decides(self):
        item = ability.load('pc-admin')['items'][0]
        for reply, outcome in (('I tried ' + item['wrong'] + ' first.\n```json\n' + item['reference'] + '\n```', 'pass'),
                               (item['reference'] + '\nNo, it is ' + item['wrong'], 'wrong_answer'),
                               ('Rows {a} and {b}: ' + item['reference'] + ' Done.', 'pass'), ('{' * 200, 'format_error'), ('', 'format_error')):
            self.assertEqual(ability.score(item, reply)['outcome'], outcome, reply[:60])
        strict = next(i for i in ability.load('mission-ops')['items'] if i['scorer']['kind'] == 'json')
        self.assertEqual(ability.score(strict, 'Shown work. ' + strict['reference'])['outcome'], 'format_error')


if __name__ == '__main__':
    unittest.main()

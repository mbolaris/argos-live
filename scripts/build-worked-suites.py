"""Write the long-jobs and pc-admin tests. A program makes every question and works out its answer.

    py -3 scripts/build-worked-suites.py            write both suites
    py -3 scripts/build-worked-suites.py --check    fail if the saved files differ

The same seed always gives the same question. tests/test_worked_suites.py solves every
saved question again from its text alone, with code that shares nothing with this file.
"""
import argparse
import ipaddress
from itertools import product
import json
from pathlib import Path
import random

OUT = Path(__file__).resolve().parents[1] / 'runtime/argoslive/data/ability'
VERSIONS = {'long-jobs': '1.1.0', 'pc-admin': '1.2.0'}
# pc-admin 1.2.0 is 1.1.0 without the last held-out question of each type, so both keep this seed.
SEED = '1.1.0'
# Practice and held-out questions use different names, so a remembered name helps nobody.
NAMES = {
    'practice': dict(
        sites='Alder Birch Cedar Dogwood Elm Fir Gorse Hazel'.split(), people='ana bo cal dee eli fay gus hana'.split(),
        groups='staff media ops guests'.split(), hosts='atlas borea ceres'.split(),
        services='api auth cache db dns feed gate mail'.split(), kinds='flow heat lamp pump'.split(),
        tools='pack seal load brief launch track report stow'.split(), nets=('10', '172.20'), links='eth0 eth1 tun0 wlan0'.split(),
        folder='/srv/shared', share='Projects', prefix='B'),
    'heldout': dict(
        sites='Quartz Rhyolite Schist Talc Umber Vesta Wolfram Zircon'.split(), people='ravi sol tess uma vic wes xan yuri'.split(),
        groups='crew audio admin visitors'.split(), hosts='mimas naiad oberon'.split(),
        services='index jobs kiosk login map notes proxy queue'.split(), kinds='belt coil drum fan'.split(),
        tools='scan clean weld cool test paint label ship'.split(), nets=('10', '192.168'), links='en1 en2 vpn0 br0'.split(),
        folder='/data/common', share='Records', prefix='S')}


def keys(**wanted):
    return ' You may show your work. End with one JSON object with exactly these keys: ' + ', '.join(f'"{k}" ({v})' for k, v in wanted.items()) + '.'


# ---- long-jobs -------------------------------------------------------------------------------

def dossier(rng, level, names):
    """Combine scattered, corrected notes about several sites."""
    while True:
        last, sites = 8 + level, rng.sample(names['sites'], min(8, 3 + level // 2))
        use = {s: rng.randint(14, 39) for s in sites}
        start = {s: rng.randint(330, 620) for s in sites}
        events = []
        for s in sites:
            events.append(dict(site=s, day=rng.randint(2, last - 2), kind='recount', n=rng.randint(180, 420)))
            events.append(dict(site=s, day=rng.randint(1, last), kind='delivery', n=rng.randint(40, 160)))
        for _ in range(1 + level // 2):
            a, b = rng.sample(sites, 2)
            events.append(dict(site=a, to=b, day=rng.randint(2, last), kind='transfer', n=rng.randint(40, 90)))
        changed = rng.sample(sites, 1 + level // 3)
        for s in changed:
            events.append(dict(site=s, day=rng.randint(3, last - 1), kind='use', n=rng.randint(14, 45)))
        rng.shuffle(events)
        for i, e in enumerate(events, 1):
            e['id'] = i
        fixes = {e['id']: e['n'] + rng.choice((-30, -20, 20, 30)) for e in
                 rng.sample([e for e in events if e['kind'] != 'use'], 2 + level // 3)}
        if len({(e['site'], e['day']) for e in events if e['kind'] == 'recount'} &
               {(e['site'], e['day']) for e in events if e['kind'] != 'recount'}):
            continue
        stock, daily, ok = dict(start), dict(use), True
        for day in range(1, last + 1):
            today = [e | {'n': fixes.get(e['id'], e['n'])} for e in events if e['day'] == day]
            for e in today:
                if e['kind'] == 'use':
                    daily[e['site']] = e['n']
            for e in today:
                if e['kind'] == 'delivery':
                    stock[e['site']] += e['n']
                elif e['kind'] == 'transfer':
                    stock[e['site']] -= e['n']
                    stock[e['to']] += e['n']
            for s in sites:
                stock[s] -= daily[s]
            for e in today:
                if e['kind'] == 'recount':
                    stock[e['site']] = e['n']
            ok = ok and min(stock.values()) >= 0
        days = {s: stock[s] // daily[s] for s in sites}
        order = sorted(days.values())
        if ok and order[0] < order[1]:
            break
    say = {'recount': 'Recount at {site}: {n} litres.', 'delivery': 'Delivery to {site}: {n} litres.',
           'transfer': '{n} litres moved from {site} to {to}.', 'use': '{site} now uses {n} litres a day, starting today.'}
    lines = [f"Note {e['id']} (day {e['day']}): " + say[e['kind']].format(**e) for e in events]
    lines += [f'Note {len(events) + i} (day {last}): Correction. The number of litres in note {k} should be {v}.'
              for i, (k, v) in enumerate(fixes.items(), 1)]
    worst = min(days, key=days.get)
    text = ('Water notes from several sites, in no particular order.\n'
            + ' '.join(f'{s} began day 1 with {start[s]} litres and uses {use[s]} litres a day.' for s in sites) + '\n'
            + '\n'.join(lines)
            + '\nHow to read them: every site uses its daily amount on every day, day 1 included. Deliveries and transfers happen '
              "during the day. A recount is made in the evening, after that day's use, and replaces everything known about that "
              'site until then. A correction only changes the number in the note it names; that note keeps its own day.\n'
            f'On the evening of day {last}, which site has the fewest full days of water left, counting litres left divided by its '
            'daily use at that time and rounded down?')
    return (text + keys(site='the site name', litres='integer, litres left there that evening', full_days='integer'),
            dict(site=worst, litres=stock[worst], full_days=days[worst]))


def plan(rng, level, names):
    """Choose jobs for two days under time and battery limits."""
    count = 4 + level // 3
    labels = 'ABCDEFGHIJKL'[:count]
    while True:
        jobs = {k: dict(h=rng.randint(2, 7), p=rng.randint(5, 30), v=rng.randint(10, 60)) for k in labels}
        needs = {}
        for k in rng.sample(labels[1:], 1 + level // 3):
            needs[k] = rng.choice(labels[:labels.index(k)])
        hours = [rng.randint(8, 11) for _ in range(2)]
        power = [rng.randint(35, 50) for _ in range(2)]
        best = []
        for days in product((0, 1, 2), repeat=count):
            at = dict(zip(labels, days))
            if any(at[k] and not 0 < at[n] <= at[k] for k, n in needs.items()):
                continue
            if any(sum(jobs[k]['h'] for k in labels if at[k] == d) > hours[d - 1] or
                   sum(jobs[k]['p'] for k in labels if at[k] == d) > power[d - 1] for d in (1, 2)):
                continue
            best.append((sum(jobs[k]['v'] for k in labels if at[k]), at))
        best.sort(key=lambda row: -row[0])
        if best[0][0] > best[1][0]:
            break
    value, at = best[0]
    text = (f'One crew has two days. Day 1 allows {hours[0]} hours of work and {power[0]} units of battery. Day 2 allows {hours[1]} '
            f'hours and {power[1]} units. Nothing left over carries to the next day.\nJobs:\n'
            + '\n'.join(f"{k}: {j['h']} hours, {j['p']} battery, worth {j['v']}" for k, j in jobs.items()) + '\n'
            + ' '.join(f'{k} may only be done if {n} is done on the same day or an earlier day.' for k, n in sorted(needs.items()))
            + '\nEach job is done once, whole and on one day, or not at all. Find the plan with the highest total worth. There is exactly one.')
    chosen = lambda d: ','.join(k for k in labels if at[k] == d)
    return (text + keys(worth='integer', day1='job letters in alphabetical order, joined by commas with no spaces, or an empty string',
                        day2='the same for day 2'), dict(worth=value, day1=chosen(1), day2=chosen(2)))


def recover(rng, level, names):
    """Follow a runbook while tools fail."""
    while True:
        steps = [dict(name=n, minutes=rng.randint(3, 12), undo=rng.randint(1, 6)) for n in rng.sample(names['tools'], min(8, 5 + level // 2))]
        for s in steps:
            s['results'] = [rng.choices(('ok', 'timeout', 'busy'), (3, 3 + level // 4, 2))[0] for _ in range(6 + level // 2)]
            s['spare'] = rng.choice((None, 'ok', 'ok', 'timeout'))
        saves = sorted(rng.sample(range(1, len(steps)), 1 + level // 4))
        clock, calls, done, restarts, i, log = 0, 0, [], 0, 0, {s['name']: 0 for s in steps}
        stopped = False
        while i < len(steps):
            s, late, result = steps[i], 0, None
            while True:
                if log[s['name']] >= len(s['results']):
                    result = 'short'
                    break
                got = s['results'][log[s['name']]]
                log[s['name']] += 1
                calls += 1
                if got == 'ok':
                    clock += s['minutes']
                    result = 'ok'
                    break
                if got == 'busy':
                    clock += 5
                    continue
                clock += 10
                late += 1
                if late == 2:
                    result = 'late'
                    break
            if result == 'short':
                break
            if result == 'late' and s['spare']:
                calls += 1
                clock += 2 * s['minutes'] if s['spare'] == 'ok' else 10
                result = s['spare']
            if result == 'ok':
                done.append(i)
                i += 1
                continue
            floor = max([x for x in saves if x <= i], default=0)
            while done and done[-1] >= floor:
                clock += steps[done.pop()]['undo']
            restarts += 1
            if restarts == 2:
                stopped = True
                break
            i = floor
        if result != 'short' and restarts >= 1 + (level > 5) and calls >= 8 + level:
            break
    table = '\n'.join(f"{n}. {s['name']}: {s['minutes']} min, undo {s['undo']} min, main tool results in order: {', '.join(s['results'])}. "
                      + (f"Spare tool: {s['spare']}." if s['spare'] else 'No spare tool.') for n, s in enumerate(steps, 1))
    text = (f'A runbook has {len(steps)} steps, done in order. Each step lists what its main tool answers on its first call, second call and so on. '
            'The list keeps its place if the step is run again later.\n' + table + '\nRules:\n'
            '- ok: the step is done and takes its listed minutes.\n- busy: costs 5 minutes, then call the same tool again.\n'
            '- timeout: costs 10 minutes. After the first timeout in a try of the step, call the tool again. The second timeout ends that try.\n'
            '- When a try ends that way, call the spare tool once if there is one. If it answers ok, the step is done and takes twice its '
            'listed minutes. If it answers timeout, that costs 10 minutes and the step has failed. A step with no spare tool fails at once. '
            'A spare tool gives the same answer every time.\n'
            f"- There is a save point just before step {' and just before step '.join(str(x + 1) for x in saves)}.\n"
            '- When a step fails, undo the finished steps back to the latest save point that is at or before the failed step, newest first, each costing its undo '
            'minutes. With no such save point, undo all finished steps. Then carry on from there. At the second failure of the whole run, undo in the '
            'same way and then stop for good.\nWork out how the run ends.')
    return (text + keys(state='"finished" if every step was done, otherwise "stopped"', steps_done='integer, steps still done at the end',
                        minutes='integer, total minutes', calls='integer, calls to main and spare tools together'),
            dict(state='stopped' if stopped else 'finished', steps_done=len(done), minutes=clock, calls=calls))


def repair(rng, level, names):
    """Find the line that breaks the rules, then say what the fixed program returns."""
    kinds = names['kinds']
    while True:
        skip, weights = rng.choice(kinds), {k: rng.randint(2, 5) for k in kinds}
        cap, long, line, fee, every, bonus = (rng.randint(12, 18), rng.randint(2, 3), rng.randint(60, 120), rng.randint(5, 25),
                                              rng.randint(3, 5), rng.randint(10, 40))
        rules = [
            (f'Rows of kind {skip} are ignored completely.', f"if kind == '{skip}': continue", None),
            (f'An amount above {cap} counts as {cap}.', f'amount = min(amount, {cap})', f'amount = max(amount, {cap})'),
            ('The run length is 1 for a row whose kind differs from the kind of the row counted before it, and otherwise 1 more than before.',
             'run = run + 1 if kind == last else 1', 'run = run + 1 if kind == last else 0'),
            (f'When the run length is {long} or more, the amount is halved, rounded down.', f'if run >= {long}: amount = amount // 2',
             f'if run > {long}: amount = amount // 2'),
            (f'If the total is {line} or more before the row is added, {fee} is taken off the total first.',
             f'if total >= {line}: total = total - {fee}', f'if total >= {line}: total = total + {fee}'),
            ('The amount times the weight of its kind is added to the total.', 'total = total + amount * weight[kind]',
             'total = total + amount + weight[kind]'),
            (f'After every {every}th counted row, {bonus} is added to the total.', f'if count % {every} == 0: total = total + {bonus}',
             f'if count % {every} == 1: total = total + {bonus}')]
        broken = rng.randrange(1, len(rules))
        rows = [(rng.choice(kinds), rng.randint(3, 25)) for _ in range(6 + 2 * level)]

        def source(bad):
            body = [rules[0][1], 'count = count + 1']
            for i, (_, good, wrong) in enumerate(rules[1:], 1):
                body.append(wrong if i == bad else good)
                if i == 3:
                    body.append('last = kind')
            return ['def settle(rows):', f'    weight = {weights!r}', '    total = count = run = 0', '    last = None',
                    '    for kind, amount in rows:', *('        ' + x for x in body), '    return total']

        def run(lines):
            space = {}
            exec('\n'.join(lines), space)
            return space['settle'](rows)
        shown, right = source(broken), source(None)
        good = run(right)
        # Every rule has to matter on these rows, so guessing a line cannot be saved by luck.
        if all(run(source(i)) != good for i in range(1, len(rules))):
            break
    at = next(i for i, (a, b) in enumerate(zip(shown, right), 1) if a != b)
    text = ('This program should follow the rules below, which are applied to each row from top to bottom. Exactly one line breaks a rule.\n'
            + '\n'.join(f'{i:2} {x}' for i, x in enumerate(shown, 1)) + '\nRules:\n' + '\n'.join('- ' + r[0] for r in rules)
            + '\nThe weights, the starting values, and the lines that count rows and remember the last kind are correct.\nInput rows: '
            + ', '.join(f'({k}, {n})' for k, n in rows) + '\nFind the wrong line. Then work out what the program returns for these rows once that line is fixed.')
    return text + keys(line='integer, the line number shown at the left', result='integer, returned by the fixed program'), dict(line=at, result=good)


# ---- pc-admin --------------------------------------------------------------------------------

def serial(rng):
    return ''.join(rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ') for _ in range(2)) + str(rng.randint(10000, 99999))


def storage(rng, level, names):
    """Match drives by serial after their letters changed, then empty the failing ones in turn."""
    while True:
        count = min(12, 6 + level // 2)
        drives = [dict(serial=serial(rng), size=rng.choice((500, 750, 1000, 2000)), pending=0, wear=rng.randint(3, 70),
                       role=rng.choice(('data', 'data', 'data', 'windows'))) for _ in range(count)]
        drives[0]['role'] = 'boot'
        for d in drives:
            d['used'] = d['size'] * rng.randint(15, 75) // 100
        for d, n in zip(rng.sample(drives[1:], 2 + level // 3), rng.sample(range(1, 60), 2 + level // 3)):
            d['pending'] = n
        for d in rng.sample(drives[1:], 1 + level // 4):
            d['wear'] = rng.randint(90, 99)
        letters = 'abcdefghijkl'[:count]
        for d, a, b in zip(drives, rng.sample(letters, count), rng.sample(letters, count)):
            d['now'], d['before'] = 'sd' + a, 'sd' + b
        retire = sorted((d for d in drives if d['role'] == 'data' and d['pending']), key=lambda d: -d['pending'])
        safe = [d for d in drives if d['role'] == 'data' and not d['pending'] and d['wear'] < 90]
        free, moves = {d['serial']: d['size'] - d['used'] for d in safe}, []
        for bad in retire:
            fits = sorted((n, s) for s, n in free.items() if n - bad['used'] >= 50)
            if not fits or len(fits) > 1 and fits[0][0] == fits[1][0]:
                moves.append(None)
                break
            free[fits[0][1]] -= bad['used']
            moves.append(f"{bad['serial']}>{fits[0][1]}")
        if len({d['serial'] for d in drives}) == count and len(moves) >= 1 + level // 4 and None not in moves:
            break
    today = '\n'.join(f"{d['now']}  serial {d['serial']}  {d['size']} GB  {d['used']} GB used  {d['role']}" for d in sorted(drives, key=lambda d: d['now']))
    listing = '\n'.join(f"{d['before']}  {d['serial']}" for d in sorted(drives, key=lambda d: d['before']))
    health = '\n'.join(f"/dev/{d['before']}: pending sectors {d['pending']}, wear used {d['wear']}%" for d in sorted(drives, key=lambda d: d['serial'][::-1]))
    text = (f'Drives in one computer now:\n{today}\n\nThe health report was made before a restart that changed the drive letters. The letters then were:\n'
            f'{listing}\n\nHealth report from before the restart:\n{health}\n\n'
            'Rules: work only with drives whose role is data; never touch boot or windows drives. Retire every data drive that has pending sectors, one at a '
            'time, the most pending sectors first. Copy everything on it to one data drive that has no pending sectors, has less than 90% wear used, and '
            'will still have at least 50 GB free afterwards. If several qualify, use the one with the least free space at that moment, counting '
            'what was already copied. In what order is each drive copied, and to where?')
    return (text + keys(moves='from>to pairs of serial numbers in the order done, such as "AB12345>CD67890", joined by commas with no spaces',
                        last_target='the letter now, such as "sda", of the drive that receives the last copy',
                        free_total='integer GB, free space left on all drives that received a copy, added together'),
            dict(moves=','.join(moves), last_target=next(d['now'] for d in drives if d['serial'] == moves[-1].split('>')[1]),
                 free_total=sum(free[s] for s in {m.split('>')[1] for m in moves})))


def _names_that(people, test):
    return ','.join(p for p in people if test(p))


def linux(rng, level, names):
    """Ordinary file permissions along a path."""
    people = sorted(rng.sample(names['people'], min(8, 4 + level // 2)))
    groups = names['groups']
    while True:
        member = {p: sorted(rng.sample(groups, rng.randint(1, 2))) for p in people}
        parts = [names['folder'], names['folder'] + '/' + rng.choice(('plans', 'photos')), None][:2 + (level >= 2)]
        if len(parts) == 3:
            parts[2] = parts[1] + '/' + rng.choice(('current', 'drafts'))
        dirs = [dict(path=p, owner=rng.choice(people), group=rng.choice(groups), mode=rng.choice((0o755, 0o750, 0o770, 0o775, 0o710, 0o751))) for p in parts]
        dirs[-1]['mode'] = rng.choice((0o770, 0o775, 0o1777, 0o1770, 0o3775, 0o750, 0o730))
        file = dict(path=parts[-1] + '/list.txt', owner=rng.choice(people), group=rng.choice(groups), mode=rng.choice((0o640, 0o664, 0o460, 0o604, 0o066, 0o646, 0o060)))

        def bits(p, node):
            shift = 6 if node['owner'] == p else 3 if node['group'] in member[p] else 0
            return node['mode'] >> shift & 7
        reach = {p: all(bits(p, d) & 1 for d in dirs) for p in people}
        read = _names_that(people, lambda p: reach[p] and bits(p, file) & 4)
        write = _names_that(people, lambda p: reach[p] and bits(p, file) & 2)
        gone = _names_that(people, lambda p: reach[p] and bits(p, dirs[-1]) & 2 and
                           (not dirs[-1]['mode'] & 0o1000 or p in (file['owner'], dirs[-1]['owner'])))
        if len({read, write, gone}) == 3 and read and gone and all(len(x.split(',')) < len(people) for x in (read, write, gone)):
            break

    def show(mode, kind):
        out = ''.join(c if mode >> 8 - i & 1 else '-' for i, c in enumerate('rwxrwxrwx'))
        if mode & 0o2000:
            out = out[:5] + ('s' if mode & 0o010 else 'S') + out[6:]
        if mode & 0o1000:
            out = out[:8] + ('t' if mode & 1 else 'T')
        return kind + out
    rows = '\n'.join(f"{show(n['mode'], k)}  {n['owner']}  {n['group']}  {n['path']}" for n, k in [*((d, 'd') for d in dirs), (file, '-')])
    text = ('A Linux computer. Nobody here is root, there are no extra access lists, and the folders above the first one shown let everyone through.\n'
            'Mode, owner, group, path:\n' + rows + '\nGroups: ' + '; '.join(f"{p} is in {' and '.join(member[p])}" for p in people)
            + f".\nWho can read the contents of list.txt, who can write to it in place, and who can delete it?")
    return text, dict(read=read, write=write, delete=gone)


def windows(rng, level, names):
    """NTFS entries seen through a network share."""
    people = sorted(rng.sample(names['people'], min(8, 4 + level // 2)))
    groups = names['groups']
    while True:
        member = {p: sorted(rng.sample(groups, rng.randint(1, 2))) for p in people}
        entries = []
        for how in ('inherited', 'explicit'):
            for _ in range(3 + level // 2):
                entries.append((how, rng.choice(('allow', 'allow', 'deny')), rng.choice(groups + people[:2]), rng.sample(('read', 'write', 'delete'), rng.randint(1, 3))))
        share = [('allow', g, rng.sample(('read', 'write', 'delete'), rng.randint(2, 3))) for g in rng.sample(groups, 3)]
        share.append(('deny', rng.choice(groups), [rng.choice(('write', 'delete'))]))
        rank = {('explicit', 'deny'): 0, ('explicit', 'allow'): 1, ('inherited', 'deny'): 2, ('inherited', 'allow'): 3}

        def can(p, what):
            who = {p, *member[p]}
            local = next((e[1] for e in sorted(entries, key=lambda e: rank[e[:2]]) if e[2] in who and what in e[3]), 'deny')
            over = [e[0] for e in share if e[1] in who and what in e[2]]
            return local == 'allow' and 'allow' in over and 'deny' not in over
        got = {w: _names_that(people, lambda p: can(p, w)) for w in ('read', 'write', 'delete')}
        if len(set(got.values())) == 3 and sum(map(bool, got.values())) >= 2 and len({tuple(e[:3]) for e in entries}) == len(entries):
            break
    rng.shuffle(entries)
    order = ('read', 'write', 'delete')
    listed = lambda what: ', '.join(w for w in order if w in what)
    text = (f"A Windows folder is opened over the network through the share {names['share']}. Entries on the folder itself (NTFS), in no particular order:\n"
            + '\n'.join(f'- {how} {act} {who}: {listed(what)}' for how, act, who, what in entries)
            + '\nEntries on the share:\n' + '\n'.join(f'- {act} {who}: {listed(what)}' for act, who, what in share)
            + '\nGroups: ' + '; '.join(f"{p} is in {' and '.join(member[p])}" for p in people)
            + '.\nWindows applies its normal order of explicit and inherited entries. Nobody owns the folder or is an administrator, and rights on the parent folder '
              'do not matter here. Who ends up able to read, to write and to delete over the network?')
    return text, got


def access(rng, level, names, number):
    text, answer = (linux if (number - 1) % HALF % 2 == 0 else windows)(rng, level, names)
    say = 'names in alphabetical order, joined by commas with no spaces, or an empty string'
    return text + keys(read=say, write='the same', delete='the same'), answer


def network(rng, level, names):
    """Longest matching route, then the first matching firewall rule."""
    small, wide = names['nets']
    while True:
        a, b = rng.randint(1, 200), rng.randint(0, 7) * 32
        block = ipaddress.ip_network(f'{small}.{a}.{b}.0/19') if small == '10' else None
        subs = list(block.subnets(new_prefix=22))
        fine = rng.choice(list(subs[1].subnets(new_prefix=26)))
        other = ipaddress.ip_network(f"{wide}.{'0.0/14' if wide.startswith('172') else '0.0/16'}", strict=False)
        links = names['links']
        routes = [(block, links[0], 100), (subs[1], links[1], 50), (fine, links[2], 200), (subs[1], links[3], 20), (other, links[3], 100),
                  (ipaddress.ip_network('0.0.0.0/0'), links[0], 10)]
        inside = [n for n in (fine, subs[1], subs[2], block, other)]
        pick = lambda net: str(net[rng.randrange(1, min(net.num_addresses - 1, 60000))])
        ports = (22, 53, 80, 443, 3389, 8090)
        homes = [ipaddress.ip_network(f'{small}.{a}.{b}.0/25'), ipaddress.ip_network(f'{small}.{a}.{b}.128/25')]
        rules = []
        for _ in range(5 + level):
            low = rng.choice(ports)
            rules.append((rng.choice(('allow', 'allow', 'deny')), rng.choice(('tcp', 'tcp', 'udp', 'any')), rng.choice([*homes, None]),
                          rng.choice([*inside, None]), rng.choice((None, (low, low), (1, 1023), (low, low)))))
        packets = [(rng.choice(('tcp', 'tcp', 'udp')), pick(rng.choice(homes)), pick(rng.choice(inside)), rng.choice(ports)) for _ in range(3 + level)]

        def verdict(packet):
            proto, src, dst, port = packet
            src, dst = map(ipaddress.ip_address, (src, dst))
            for act, p, s, d, r in rules:
                if p in ('any', proto) and (s is None or src in s) and (d is None or dst in d) and (r is None or r[0] <= port <= r[1]):
                    if act == 'deny':
                        return 'blocked'
                    break
            else:
                return 'blocked'
            return max((r for r in routes if dst in r[0]), key=lambda r: (r[0].prefixlen, -r[2]))[1]
        got = [verdict(p) for p in packets]
        if len(set(got)) >= min(3, len(got)) and got.count('blocked') <= len(got) // 2:
            break
    shown = list(routes)
    rng.shuffle(shown)
    text = ('A small router. Routes:\n' + '\n'.join(f'{n} via {link} metric {m}' for n, link, m in shown)
            + '\nFirewall rules, checked from the top; the first match decides, and a packet that matches none is blocked:\n'
            + '\n'.join(f"{i}. {act} {p} from {s or 'anywhere'} to {d or 'anywhere'} " + ('any port' if r is None else f'port {r[0]}' if r[0] == r[1] else f'ports {r[0]}-{r[1]}')
                        for i, (act, p, s, d, r) in enumerate(rules, 1))
            + '\nThe most specific route wins; between equally specific routes the lowest metric wins.\nPackets:\n'
            + '\n'.join(f'P{i}: {p} from {s} to {d} port {port}' for i, (p, s, d, port) in enumerate(packets, 1))
            + '\nFor each packet, which link does it leave by, or is it blocked?')
    return text + keys(**{f'P{i}': 'link name or "blocked"' for i in range(1, len(got) + 1)}), {f'P{i}': g for i, g in enumerate(got, 1)}


def backup(rng, level, names):
    """Find the newest state that can really be restored."""
    count = 9 + 2 * level
    while True:
        sets, parts = [], names['prefix']
        for i in range(1, count + 1):
            kind = 'full' if i == 1 else rng.choices(('full', 'differential', 'incremental'), (1, 3, 6))[0]
            sets.append(dict(id=f'{parts}{i:02}', kind=kind, gb={'full': rng.randint(400, 700), 'differential': rng.randint(60, 220),
                                                                'incremental': rng.randint(5, 40)}[kind]))
        damaged = set(rng.sample(range(1, count), 2 + level // 3))
        attack = rng.randint(count - 2 - level // 2, count - 1)
        missing = {rng.randrange(1, count)} - damaged

        def chain(i):
            out = [i]
            while sets[i]['kind'] != 'full':
                i = max(j for j in range(i) if sets[j]['kind'] == 'full' or sets[out[-1]]['kind'] == 'incremental')
                out.append(i)
            return out[::-1]
        good = [i for i in range(attack) if not set(chain(i)) & (damaged | missing)]
        if good and good[-1] < attack - 1 and len(chain(good[-1])) >= 3:
            break
    recent = 2 + level // 6
    keep = set(good[-recent:]) | {max(i for i in good if i // 7 == week) for week in {i // 7 for i in good}}
    kept = {j for i in keep for j in chain(i)}
    text = ('Backup sets, one made each day, oldest first. The first was made on a Monday:\n' + '\n'.join(f"{s['id']} {s['kind']} {s['gb']} GB" for s in sets)
            + '\nA full set stands alone. A differential holds every change since the latest full set before it. An incremental holds the changes since the set '
              'just before it, whatever kind that was. Restoring a set needs that set and everything it depends on, all the way back to a full set.\n'
            + f"Checks found that {' and '.join(sets[i]['id'] for i in sorted(damaged))} are damaged"
            + (f" and that {sets[min(missing)]['id']} was deleted" if missing else '') + '. A damaged or deleted set cannot be used at all. '
            f"Ransomware had already scrambled the files when {sets[attack]['id']} was made, so that set and all later ones hold bad data.\n"
            f'Call a set good if it can be restored to a clean state. Now make room. Keep the {recent} newest good sets and, for each week from Monday to Sunday '
            'that has a good set, the newest good set of that week. Also keep every set those need. Everything else will be deleted. What stays?')
    return (text + keys(newest='set name of the newest good set', good='integer, how many sets are good', kept='integer, how many sets are kept',
                        kept_gigabytes='integer, total size of the kept sets'),
            dict(newest=sets[good[-1]]['id'], good=len(good), kept=len(kept), kept_gigabytes=sum(sets[i]['gb'] for i in kept)))


def incident(rng, level, names):
    """Find what failed first across clocks that disagree, then restart in order."""
    while True:
        services = sorted(rng.sample(names['services'], 6 + min(level // 2, 2)))
        order = rng.sample(services, len(services))
        needs = {s: sorted(rng.sample(order[:i], min(i, rng.choice((1, 1, 2))))) if i else [] for i, s in enumerate(order)}
        host = {s: rng.choice(names['hosts']) for s in services}
        skew = dict(zip(names['hosts'], rng.sample((-140, -85, -40, 0, 55, 95, 170), 3)))
        boot = {s: rng.randint(10, 75) for s in services}
        root = rng.choice(order[:3])
        hit = {root}
        for s in order:  # each service comes after everything it needs
            if hit & set(needs[s]):
                hit.add(s)
        if not 3 + level // 3 <= len(hit) < len(services):
            continue
        base = rng.randint(9, 20) * 3600 + rng.randint(0, 2400)
        true = {root: base}
        for s in order:
            if s in hit and s != root:
                true[s] = max([true[n] for n in needs[s] if n in true] or [base]) + rng.randint(8, 50)
        blip = rng.choice([s for s in services if s not in hit])
        blip_at = base - rng.randint(60, 300)
        shown = {s: t + skew[host[s]] for s, t in true.items()}
        if min(shown, key=shown.get) == root:
            continue
        begin = max(true.values()) + rng.randint(200, 900)
        left, up, sequence, clock = set(hit), set(services) - hit, [], begin
        while left:
            nxt = min(s for s in left if set(needs[s]) <= up)
            sequence.append(nxt)
            clock += boot[nxt]
            left.remove(nxt)
            up.add(nxt)
        break
    hms = lambda t: f'{t // 3600:02}:{t % 3600 // 60:02}:{t % 60:02}'
    log = [(shown[s], f'{hms(shown[s])} {host[s]} {s}: failed') for s in order if s in hit]
    log += [(blip_at + skew[host[blip]], f'{hms(blip_at + skew[host[blip]])} {host[blip]} {blip}: failed'),
            (blip_at + 20 + skew[host[blip]], f'{hms(blip_at + 20 + skew[host[blip]])} {host[blip]} {blip}: running again')]
    clocks = lambda n: 'is right' if n == 0 else f"is {abs(n)} seconds {'ahead' if n > 0 else 'behind'}"
    text = ('Services and what each needs directly:\n' + '\n'.join(f"{s} on {host[s]}, needs {', '.join(needs[s]) or 'nothing'}, takes {boot[s]} s to start" for s in services)
            + '\nClocks: ' + '; '.join(f'{h} {clocks(skew[h])}' for h in names['hosts']) + '.\nCombined log, using each computer\'s own clock:\n'
            + '\n'.join(x for _, x in sorted(log))
            + f'\nOne service that is still down failed first by true time and brought the others down. At {hms(begin)} true time you start fixing it: restart that service and '
              'everything that needs it, directly or indirectly. Restart one at a time, with no gaps. A service may start only when everything it needs is running. '
              'When more than one may start, take the alphabetically first. How long was the outage, from the true time of the first of these failures until the last restarted service was running?')
    return (text + keys(cause='service name', restart_order='service names joined by commas with no spaces', outage_seconds='integer'),
            dict(cause=root, restart_order=','.join(sequence), outage_seconds=clock - true[root]))


SUITES = {'long-jobs': dict(dossier=dossier, plan=plan, recover=recover, repair=repair),
          'pc-admin': dict(storage=storage, access=access, network=network, backup=backup, incident=incident)}
# Set on 2026-12-26 from separate trial questions on qwen3.8:27b with 8,192-token answers. Larger
# dossier, plan, repair and network questions mostly run out of tokens instead of being answered
# wrongly, so those stay small. The levels are used in turn within each half.
LEVELS = dict(dossier=(6, 9), plan=(3,), recover=(12,), repair=(9, 12), storage=(16,), access=(9,), network=(4,), backup=(16,), incident=(12,))
# A campaign gave one run 30 minutes and four runs two hours when these sizes were set (45 minutes
# and three hours since 2026-12-27), and these questions take about a minute each. All 30 pc-admin questions took 1,799 and 1,821 seconds.
HALF = 3
HELD_OUT = {'long-jobs': 3, 'pc-admin': 2}


def make(suite, family, number, partition, level, seed=SEED):
    rng = random.Random(f'argos/{suite}/{seed}/{family}/{level}/{partition}/{number}')
    maker = SUITES[suite][family]
    prompt, answer = maker(rng, level, NAMES[partition], number) if family == 'access' else maker(rng, level, NAMES[partition])
    wrong = dict(answer)
    first = next(iter(wrong))
    wrong[first] = wrong[first] + 1 if type(wrong[first]) is int else wrong[first] + 'x'
    dump = lambda value: json.dumps(value, separators=(',', ':'))
    return dict(id=f'{family}-{number:02}', category=family, prompt=prompt, scorer=dict(kind='json', reply='last-object', partition=partition, expected=answer),
                reference=dump(answer), wrong=dump(wrong), malformed='The answer is ' + str(next(iter(answer.values()))))


def build(suite):
    items = [make(suite, family, number, 'practice' if number <= HALF else 'heldout', LEVELS[family][(number - 1) % HALF % len(LEVELS[family])])
             for number in range(1, HALF + HELD_OUT[suite] + 1) for family in SUITES[suite]]
    return dict(schema='argos-ability-suite/1', suite=suite, version=VERSIONS[suite], license='MIT', source='original-argos-live',
                omitted_categories=['code-execution'], items=items)


def encoded(suite):
    return (json.dumps(build(suite), indent=1, ensure_ascii=False) + '\n').encode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--check', action='store_true')
    check = parser.parse_args().check
    for name in SUITES:
        path = OUT / (name + '.json')
        if check and path.read_bytes().replace(b'\r\n', b'\n') != encoded(name):
            raise SystemExit(f'{path.name} does not match its generator')
        if not check:
            path.write_bytes(encoded(name))

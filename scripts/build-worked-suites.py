"""Write the long-jobs and pc-admin tests. A program makes every question and works out its answer.

    py -3 scripts/build-worked-suites.py            write both suites
    py -3 scripts/build-worked-suites.py --check    fail if the saved files differ

The same seed always gives the same question. tests/test_worked_suites.py solves every
saved question again from its text alone, with code that shares nothing with this file.
"""
import argparse
from fractions import Fraction
import ipaddress
from itertools import product
import json
from pathlib import Path
import random

OUT = Path(__file__).resolve().parents[1] / 'runtime/argoslive/data/ability'
VERSIONS = {'long-jobs': '1.2.0', 'pc-admin': '1.2.0'}
# pc-admin 1.2.0 is 1.1.0 without the last held-out question of each type, so both keep that seed.
SEEDS = {'long-jobs': '1.2.0', 'pc-admin': '1.1.0'}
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
# On 1.1.0, qwen3.8:27b with 16,384-token answers did the arithmetic almost perfectly. Its wrong
# runbook answers were the exact result of misreading one rule, on the few questions where that
# misreading matters. So from 1.2.0 a question is only used if every listed slip changes its answer.

def matters(work, slips):
    """The right answer, or None if some slip would give the same answer."""
    right = work('')
    return right if right is not None and all(work(slip) != right for slip in slips) else None


def dossier(rng, level, names):
    """Combine scattered notes about several sites, some of them corrected, withdrawn or written late."""
    last, sites = 8 + level, rng.sample(names['sites'], min(8, 3 + level // 2))
    slips = ('last one listed is right', 'withdrawn note counts', 'late note keeps its day', 'new use starts next day', 'recount before use')
    while True:
        use = {s: rng.randint(14, 39) for s in sites}
        start = {s: rng.randint(330, 620) for s in sites}
        events = []
        for s in sites:
            events.append(dict(site=s, day=rng.randint(2, last - 2), kind='recount', n=rng.randint(180, 420)))
            events.append(dict(site=s, day=rng.randint(1, last), kind='delivery', n=rng.randint(40, 160)))
        for _ in range(2 + level // 2):
            a, b = rng.sample(sites, 2)
            events.append(dict(site=a, to=b, day=rng.randint(2, last), kind='transfer', n=rng.randint(50, 90)))
        for s in rng.sample(sites, 1 + level // 3):
            events.append(dict(site=s, day=rng.randint(3, last - 1), kind='use', n=rng.randint(14, 45)))
        rng.shuffle(events)
        for i, e in enumerate(events, 1):
            e['id'], e['written'] = i, e['day']
        early = [e for e in events if e['day'] < last and e['kind'] != 'use']
        moving = [e for e in early if e['kind'] != 'recount']
        if len(moving) < 3 or {(e['site'], e['day']) for e in events if e['kind'] == 'recount'} & {
                (place, e['day']) for e in events if e['kind'] != 'recount' for place in (e['site'], e.get('to'))}:
            continue
        out, *late = rng.sample(moving, 2 + (level > 5))
        fixed = rng.sample([e for e in early if e is not out and e not in late], min(2 + level // 3, len(early) - 1 - len(late)))
        for e in late:
            e['written'] = rng.randint(e['day'] + 1, last)
        # Each correction: the day it was written, the note it names, what it says, and the number if it gives one.
        fixes = [(rng.randint(out['day'], last), out['id'], f"Note {out['id']} was written by mistake. Nothing in it happened.", None)]
        fixes += [(rng.randint(e['written'], last), e['id'], f"What note {e['id']} describes happened on day {e['day']}, not day {e['written']}.", None) for e in late]
        for n, e in enumerate(fixed):
            days = sorted(rng.sample(range(e['day'], last + 1), 2 if n % 2 == 0 else 1))
            for day, change in zip(days, rng.sample((-40, -30, -20, -10, 10, 20, 30, 40), len(days))):
                fixes.append((day, e['id'], f"The number of litres in note {e['id']} should be {e['n'] + change}.", e['n'] + change))
        rng.shuffle(fixes)

        def work(slip):
            stock, daily, coming = dict(start), dict(use), {}
            for day in range(1, last + 1):
                today = []
                for e in events:
                    if e is out and slip != 'withdrawn note counts' or day != e['written' if slip == 'late note keeps its day' else 'day']:
                        continue
                    given = [(when, n) for when, k, _, n in fixes if k == e['id'] and n is not None]
                    if given:
                        e = e | {'n': given[-1][1] if slip == 'last one listed is right' else max(given)[1]}
                    today.append(e)
                daily.update(coming)
                coming = {e['site']: e['n'] for e in today if e['kind'] == 'use'}
                if slip != 'new use starts next day':
                    daily.update(coming)
                for e in today:
                    if e['kind'] in ('delivery', 'transfer'):
                        stock[e['site']] += e['n'] if e['kind'] == 'delivery' else -e['n']
                    if e['kind'] == 'transfer':
                        stock[e['to']] += e['n']
                for s in sites:
                    counted = [e['n'] for e in today if e['kind'] == 'recount' and e['site'] == s]
                    stock[s] = (counted[0] - (daily[s] if slip == 'recount before use' else 0)) if counted else stock[s] - daily[s]
                if not slip and min(stock.values()) < 0:
                    return None
            days = {s: stock[s] // daily[s] for s in sites}
            worst = min(days, key=days.get)
            if not slip and list(days.values()).count(days[worst]) > 1:
                return None
            return dict(site=worst, litres=stock[worst], full_days=days[worst], total=sum(stock.values()))
        answer = matters(work, slips)
        if answer:
            break
    say = {'recount': 'Recount at {site}: {n} litres.', 'delivery': 'Delivery to {site}: {n} litres.',
           'transfer': '{n} litres moved from {site} to {to}.', 'use': '{site} now uses {n} litres a day, starting today.'}
    lines = [f"Note {e['id']} (day {e['written']}): " + say[e['kind']].format(**e) for e in events]
    lines += [f'Note {len(events) + i} (day {day}): Correction. {what}' for i, (day, _, what, _) in enumerate(fixes, 1)]
    text = ('Water notes from several sites, in no particular order.\n'
            + ' '.join(f'{s} began day 1 with {start[s]} litres and uses {use[s]} litres a day.' for s in sites) + '\n'
            + '\n'.join(lines)
            + '\nHow to read them: every site uses its daily amount on every day, day 1 included. Deliveries and transfers happen '
              "during the day. A recount is made in the evening, after that day's use, and replaces everything known about that "
              'site until then. A correction changes only what it says about the note it names, and applies on the day of that note, not on '
              'the day of the correction. If two corrections give different numbers for the same note, the one from the later day is right.\n'
            f'On the evening of day {last}, which site has the fewest full days of water left, counting litres left divided by its '
            'daily use at that time and rounded down? And how much water do all sites hold together?')
    return (text + keys(site='the site name', litres='integer, litres left there that evening', full_days='integer',
                        total='integer, litres left at all sites together that evening'), answer)


def plan(rng, level, names):
    """Choose jobs for two days under time and battery limits."""
    count = 4 + level // 3
    labels = 'ABCDEFGHIJKL'[:count]
    while True:
        jobs = {k: dict(h=rng.randint(2, 7), p=rng.randint(5, 30), v=rng.randint(10, 60)) for k in labels}
        needs = {}
        for k in rng.sample(labels[1:], 2 + level // 6):
            needs[k] = rng.choice(labels[:labels.index(k)])
        hours = [rng.randint(8, 11) for _ in range(2)]
        power = [rng.randint(35, 50) for _ in range(2)]

        def work(slip):
            best = []
            for days in product((0, 1, 2), repeat=count):
                at = dict(zip(labels, days))
                if any(at[k] and not 0 < at[n] <= at[k] - (slip == 'only an earlier day') for k, n in needs.items()):
                    continue
                spent = [[sum(jobs[k][x] for k in labels if at[k] == d) for d in (1, 2)] for x in 'hp']
                if any(a > limit[0] or a + b > sum(limit) or b > limit[1] and slip != 'leftovers carry over'
                       for (a, b), limit in zip(spent, (hours, power))):
                    continue
                best.append((sum(jobs[k]['v'] for k in labels if at[k]), at))
            best.sort(key=lambda row: -row[0])
            if not slip and best[0][0] == best[1][0]:
                return None
            return dict(worth=best[0][0], **({f'day{d}': ','.join(k for k in labels if best[0][1][k] == d) for d in (1, 2)} if not slip else {}))
        answer = work('')
        if answer and all(work(slip)['worth'] != answer['worth'] for slip in ('only an earlier day', 'leftovers carry over')):
            break
    text = (f'One crew has two days. Day 1 allows {hours[0]} hours of work and {power[0]} units of battery. Day 2 allows {hours[1]} '
            f'hours and {power[1]} units. Nothing left over carries to the next day.\nJobs:\n'
            + '\n'.join(f"{k}: {j['h']} hours, {j['p']} battery, worth {j['v']}" for k, j in jobs.items()) + '\n'
            + ' '.join(f'{k} may only be done if {n} is done on the same day or an earlier day.' for k, n in sorted(needs.items()))
            + '\nEach job is done once, whole and on one day, or not at all. Find the plan with the highest total worth. There is exactly one.')
    return (text + keys(worth='integer', day1='job letters in alphabetical order, joined by commas with no spaces, or an empty string',
                        day2='the same for day 2'), answer)


def recover(rng, level, names):
    """Follow a runbook while tools fail."""
    limit = 2 + (level > 14)
    slips = ('list restarts', 'full time again', 'busy never ends a try', 'spare takes the listed time', 'save point must be earlier')
    while True:
        steps = [dict(name=n, minutes=rng.randint(3, 12), undo=rng.randint(1, 6)) for n in rng.sample(names['tools'], min(8, 5 + level // 2))]
        for s in steps:
            s['results'] = [rng.choices(('ok', 'timeout', 'busy'), (3, 3 + min(level, 12) // 4, 2))[0] for _ in range(min(16, 6 + level // 2))]
            s['spare'] = rng.choice((None, 'ok', 'ok', 'timeout'))
        saves = sorted(rng.sample(range(1, len(steps)), min(4, 1 + level // 4)))

        def work(slip):
            clock, calls, failures, done, undone, used, i = 0, 0, 0, [], set(), [0] * len(steps), 0
            while i < len(steps) and failures < limit:
                s, late, busy, won = steps[i], 0, 0, False
                less = 2 if i in undone and slip != 'full time again' else 0
                used[i] = 0 if slip == 'list restarts' else used[i]
                while late < 2 and not won:
                    if used[i] >= len(s['results']):
                        return None
                    got = s['results'][used[i]]
                    used[i] += 1
                    calls += 1
                    won = got == 'ok'
                    clock += {'ok': s['minutes'] - less, 'busy': 5, 'timeout': 10}[got]
                    busy = busy + 1 if got == 'busy' else 0
                    if got == 'timeout' or busy == 2 and slip != 'busy never ends a try':
                        late, busy = late + 1, 0
                if not won and s['spare']:
                    won = s['spare'] == 'ok'
                    calls += 1
                    clock += s['minutes'] * (1 if slip == 'spare takes the listed time' else 2) - less if won else 10
                if won:
                    done.append(i)
                    i += 1
                    continue
                failures += 1
                floor = max([x for x in saves if x < i or x == i and slip != 'save point must be earlier'], default=0)
                while done and done[-1] >= floor:
                    undone.add(done[-1])
                    clock += steps[done.pop()]['undo']
                i = floor
            if not slip and calls < 8 + min(level, 12):
                return None
            return dict(state='stopped' if failures == limit else 'finished', steps_done=len(done), minutes=clock, calls=calls)
        answer = matters(work, slips)
        if answer:
            break
    table = '\n'.join(f"{n}. {s['name']}: {s['minutes']} min, undo {s['undo']} min, main tool results in order: {', '.join(s['results'])}. "
                      + (f"Spare tool: {s['spare']}." if s['spare'] else 'No spare tool.') for n, s in enumerate(steps, 1))
    text = (f'A runbook has {len(steps)} steps, done in order. Each step lists what its main tool answers on its first call, second call and so on. '
            'The list keeps its place if the step is run again later.\n' + table + '\nRules:\n'
            '- ok: the step is done and takes its listed minutes.\n- busy: costs 5 minutes, then call the same tool again.\n'
            '- timeout: costs 10 minutes. After the first timeout in a try of the step, call the tool again. The second timeout ends that try.\n'
            '- Two busy answers in a row in the same try count as one timeout towards ending the try, but cost only their own 5 minutes each. '
            'A third busy answer in a row starts a new pair.\n'
            '- When a try ends that way, call the spare tool once if there is one. If it answers ok, the step is done and takes twice its '
            'listed minutes. If it answers timeout, that costs 10 minutes and the step has failed. A step with no spare tool fails at once. '
            'A spare tool gives the same answer every time.\n'
            '- A step that was done and later undone takes 2 minutes less than it otherwise would when it is done again, with either tool.\n'
            f"- There is a save point just before step {' and just before step '.join(str(x + 1) for x in saves)}.\n"
            '- When a step fails, go back to the nearest save point. A save point just before the failed step itself counts, and then nothing is undone. '
            'Otherwise undo the finished steps back to that save point, newest first, each costing its undo minutes. With no save point that '
            'early, undo all finished steps. Then carry on from there. '
            f"At the {'third' if limit == 3 else 'second'} failure of the whole run, undo in the "
            'same way and then stop for good.\nWork out how the run ends.')
    return (text + keys(state='"finished" if every step was done, otherwise "stopped"', steps_done='integer, steps still done at the end',
                        minutes='integer, total minutes', calls='integer, calls to main and spare tools together'), answer)


def settled(facts, goal):
    """The exact value of goal if the facts settle it, else None. Each row is coefficients and then a constant."""
    rows = [[Fraction(x) for x in row] for row in facts]
    goal, used = [Fraction(x) for x in goal], []
    for column in range(len(goal) - 1):
        pivot = next((r for r in rows if r[column] and not any(r is u for u in used)), None)
        if pivot is None:
            continue
        used.append(pivot)
        for row in [r for r in rows if r is not pivot] + [goal]:
            scale = row[column] / pivot[column]
            row[:] = [a - scale * b for a, b in zip(row, pivot)]
    return None if any(goal[:-1]) else int(goal[-1])


def gaps(rng, level, names):
    """Work out what a log with unreadable numbers does settle, and say what it does not."""
    while True:
        sites = rng.sample(names['sites'], min(8, 4 + level // 4))
        hidden = 3 + level // 4
        zero = [0] * hidden
        lines, facts, amounts, last_note = [], [], [], {}
        true, form = {}, {}
        for s in sites:
            true[s] = rng.randint(200, 600)
            form[s] = zero + [true[s]]
        opening, least = dict(true), 0
        count, unread = 9 + level, set(rng.sample(range(8 + level), hidden))
        simple = dict(true)                     # What a reader gets who never works backwards.
        for i in range(count):
            kind = rng.choice(('delivery', 'use', 'transfer', 'transfer', 'recount')) if i not in unread else rng.choice(('delivery', 'use', 'transfer', 'transfer'))
            site, other = rng.sample(sites, 2)
            if kind == 'recount':
                facts.append(form[site][:-1] + [true[site] - form[site][-1]])
                simple[site] = true[site]
                lines.append(f'Recount at {site}: {true[site]} litres.')
                continue
            earlier = [n for n in last_note if last_note[n][1]]
            copy = rng.choice(earlier) if i not in unread and earlier and rng.random() < .35 else None
            if copy:
                n, part = last_note[copy][0], last_note[copy][2]
                words = f'the same number of litres as in note {copy}'
            else:
                n = rng.randint(20, 90)
                part = zero + [n]
                words = f'{n} litres'
                if i in unread:
                    part = [int(j == len(amounts)) for j in range(hidden)] + [0]
                    amounts.append(n)
                    words = 'an unreadable number of litres'
            last_note[len(lines) + 1] = (n, i in unread, part)
            clear = not any(part[:-1])
            for place, sign in {'delivery': [(site, 1)], 'use': [(site, -1)], 'transfer': [(site, -1), (other, 1)]}[kind]:
                true[place] += sign * n
                least = min(least, true[place])
                form[place] = [a + sign * b for a, b in zip(form[place], part)]
                simple[place] = simple[place] + sign * n if clear and simple[place] is not None else None
            lines.append({'delivery': f'{site} received {words} from outside.', 'use': f'{words[0].upper() + words[1:]} left {site} for use outside.',
                          'transfer': f'{words[0].upper() + words[1:]} moved from {site} to {other}.'}[kind])
        if least < 0:
            continue
        # A form's constant is what is known already, so the facts give the rest of the value.
        value = {s: settled(facts, form[s][:-1] + [0]) for s in sites}
        answer = {s: 'unknown' if value[s] is None else form[s][-1] - value[s] for s in sites}
        together = [sum(form[s][j] for s in sites) for j in range(hidden + 1)]
        total = settled(facts, together[:-1] + [0])
        lost = [s for s in sites if answer[s] == 'unknown']
        worked = [s for s in sites if answer[s] != 'unknown' and simple[s] is None]
        assert all(answer[s] in ('unknown', true[s]) for s in sites)
        if len(worked) < 1 + level // 8 or not 1 + level // 8 <= len(lost) < len(sites) or (total is None) != (level % 2 == 1 and rng.random() < .5):
            continue
        break
    answer['total'] = 'unknown' if total is None else together[-1] - total
    text = ('A log of water stores. Some numbers can no longer be read.\nAt the start: '
            + ', '.join(f'{s} {opening[s]} litres' for s in sites) + '.\n'
            + '\n'.join(f'Note {i}: {line}' for i, line in enumerate(lines, 1))
            + '\nThe notes are in the order things happened. Every movement of water is in a note, nothing leaks, and every recount is exact. '
              'An unreadable number can sometimes be worked out from later notes, and then it also counts for what happened before.\n'
              'How many litres does each store hold after the last note, and how many do they all hold together? Give a number only if the log '
              'settles it exactly. Otherwise write "unknown".')
    return (text + keys(**{s: 'integer or "unknown"' for s in sites}, total='integer or "unknown", litres in all stores together'), answer)


def queue(rng, level, names):
    """Run two benches with priorities, one shared tool, interruptions and a closing time."""
    slips = ('no extra minutes', 'waiting changes nothing', 'both benches have the tool', 'bench 2 never closes', 'any earlier job may be interrupted')
    count = min(12, 6 + level // 3)
    labels = 'ABCDEFGHIJKL'[:count]
    while True:
        came = [0, *sorted(rng.sample(range(3, 14 * count), count - 1))]
        jobs = {k: dict(at=t, long=rng.randint(12, 45), rank=rng.choices((1, 2, 3), (2, 3, 4))[0]) for k, t in zip(labels, came)}
        for k in labels:
            jobs[k]['press'] = jobs[k]['rank'] > 1 and rng.random() < .5
        shut = rng.randint(30, 9 * count)
        back = shut + rng.randint(30, 70)
        patience = rng.choice((30, 40, 50))

        def work(slip):
            left, running, waiting, order, breaks, now = {k: j['long'] for k, j in jobs.items()}, {}, [], [], 0, 0
            while len(order) < count:
                ended = [b for b, k in running.items() if left[k] == 0]
                if len(ended) > 1 and not slip:
                    return None
                order += [running.pop(b) for b in sorted(ended)]
                fresh = [k for k in labels if jobs[k]['at'] == now]
                waiting += fresh
                opened = [1] if shut <= now < back and slip != 'bench 2 never closes' else [1, 2]

                def rank(k):
                    late = now - jobs[k]['at'] >= patience and slip != 'waiting changes nothing'
                    return max(1, jobs[k]['rank'] - late), jobs[k]['at']
                for bench in opened:
                    busy = any(jobs[k]['press'] for k in running.values()) and slip != 'both benches have the tool'
                    able = [k for k in waiting if not (busy and jobs[k]['press'])]
                    if bench not in running and able:
                        running[bench] = min(able, key=rank)
                        waiting.remove(running[bench])
                for k in fresh:
                    able = [b for b in opened if b in running and jobs[running[b]]['rank'] > 1]
                    if k in waiting and jobs[k]['rank'] == 1 and able:
                        bench = max(able, key=lambda b: (jobs[running[b]]['rank'] if slip != 'any earlier job may be interrupted' else 0, b))
                        left[running[bench]] += 5 if slip != 'no extra minutes' else 0
                        waiting.append(running[bench])
                        waiting.remove(k)
                        running[bench] = k
                        breaks += 1
                for k in running.values():
                    left[k] -= 1
                now += 1
            return dict(order=','.join(order), minute=now - 1, interruptions=breaks)
        answer = matters(work, slips)
        if answer and answer['interruptions'] >= 1 + level // 6:
            break
    text = (f'A workshop has two benches and one press. {count} jobs arrive during the day. Minutes are counted from opening.\n'
            + '\n'.join(f"{k}: arrives at minute {j['at']}, {j['long']} minutes of work, priority {j['rank']}" + (', needs the press' if j['press'] else '')
                        for k, j in jobs.items())
            + '\nRules:\n- Priority 1 is the most urgent, then 2, then 3.\n'
            '- In any minute things happen in this order: finished jobs leave, new jobs arrive, free open benches choose a job (bench 1 before bench 2), and then a '
            'priority 1 job may interrupt.\n'
            '- A free open bench takes the waiting job with the most urgent priority, and among equals the one that arrived first. A job that needs the press '
            'is passed over while a job that needs the press is on the other bench.\n'
            f'- When a bench chooses, a job that arrived {patience} or more minutes ago counts as one priority more urgent than listed, but never more urgent than 1.\n'
            '- If a priority 1 job has just arrived and no bench took it in that minute, it interrupts a job on an open bench at once. It interrupts the job with the '
            'least urgent listed priority, or the one on bench 2 if both are equal. A job with listed priority 1 is never interrupted.\n'
            '- An interrupted job waits again, with its old arrival time. It keeps the work already done, but needs 5 more minutes in all for each interruption. '
            'It needs the press again when it goes on.\n'
            f'- Bench 2 is closed from minute {shut} until minute {back}, when it opens again. A job already on it goes on there and cannot be interrupted while the bench is '
            'closed, but no job may start there.\nIn which order do the jobs finish, when does the last one finish, and how many interruptions were there?')
    return (text + keys(order='all job letters in the order they finish, joined by commas with no spaces', minute='integer, minute the last job finishes',
                        interruptions='integer'), answer)


def repair(rng, level, names):
    """Find every line that breaks the rules, if any, then say what the fixed program returns."""
    kinds = names['kinds']
    while True:
        skip, weights = rng.choice(kinds), {k: rng.randint(2, 5) for k in kinds}
        cap, long, line, fee, every, bonus = (rng.randint(12, 18), rng.randint(2, 3), rng.randint(60, 120), rng.randint(5, 25),
                                              rng.randint(3, 5), rng.randint(10, 40))
        # Each rule: its text, lines that follow it (some written in an unusual way), and lines that break it.
        rules = [
            (f'Rows of kind {skip} are ignored completely.', [f"if kind == '{skip}': continue"], []),
            (f'An amount above {cap} counts as {cap}.', [f'amount = min(amount, {cap})', f'if amount >= {cap}: amount = {cap}'],
             [f'amount = min(amount, {cap + 1})', f'if amount > {cap}: amount = {cap - 1}']),
            ('The run length is 1 for a row whose kind differs from the kind of the row counted before it, and otherwise 1 more than before.',
             ['run = run + 1 if kind == last else 1', 'run = 1 if kind != last else 1 + run'],
             ['run = run + 1 if kind == last else 0', 'run = run + 1 if kind != last else 1']),
            (f'When the run length is {long} or more, the amount is halved, rounded down.',
             [f'if run >= {long}: amount = amount // 2', f'if run > {long - 1}: amount = amount - (amount + 1) // 2'],
             [f'if run > {long}: amount = amount // 2', f'if run >= {long}: amount = (amount + 1) // 2']),
            (f'If the total is {line} or more before the row is added, {fee} is taken off the total first.',
             [f'if total >= {line}: total = total - {fee}', f'if not total < {line}: total = total - {fee}'],
             [f'if total + amount >= {line}: total = total - {fee}', f'if total >= {line}: total = {line} - {fee}']),
            ('The amount times the weight of its kind is added to the total.',
             ['total = total + amount * weight[kind]', 'total = weight[kind] * amount + total'],
             ['total = total + amount * weight[last]', 'total = total + amount + weight[kind]']),
            (f'After every {every}th counted row, {bonus} is added to the total.',
             [f'if count % {every} == 0: total = total + {bonus}', f'if count % {every} < 1: total = total + {bonus}'],
             [f'if count % {every} == 1: total = total + {bonus}', f'if count >= {every}: total = total + {bonus}'])]
        broken = set(rng.sample(range(1, len(rules)), rng.choice((0, 1, 2, 2, 3))))
        rows = [(rng.choice(kinds), rng.randint(3, 25)) for _ in range(6 + 2 * level)]
        good, bad = [rng.choice(r[1]) for r in rules], [rng.choice(r[2] or r[1]) for r in rules]

        def source(wrong):
            body = [bad[i] if i in wrong else good[i] for i in range(len(rules))]
            body = [body[0], 'count = count + 1', *body[1:4], *body[4:]]
            return ['def settle(rows):', f'    weight = {weights!r}', '    total = count = run = 0', f"    last = '{skip}'",
                    '    for kind, amount in rows:', *('        ' + x for x in [*body, 'last = kind']), '    return total']

        def run(wrong):
            space = {}
            exec('\n'.join(source(wrong)), space)
            return space['settle'](rows)
        result = run(())
        # Every wrong line has to matter on these rows, so guessing cannot be saved by luck.
        if all(run({i}) != result for i in range(1, len(rules))):
            break
    shown = source(broken)
    at = [i for i, (a, b) in enumerate(zip(shown, source(())), 1) if a != b]
    text = ('This program should follow the rules below, which are applied to each row from top to bottom. Some lines may break a rule: '
            'there can be none, one or several. A line that is written in an unusual way but always does what its rule says is not wrong.\n'
            + '\n'.join(f'{i:2} {x}' for i, x in enumerate(shown, 1)) + '\nRules:\n' + '\n'.join('- ' + r[0] for r in rules)
            + '\nThe weights, the starting values, and the lines that count rows and remember the last kind are correct.\nInput rows: '
            + ', '.join(f'({k}, {n})' for k, n in rows) + '\nFind every wrong line. Then work out what the program returns for these rows once all of them are fixed.')
    return (text + keys(lines='the wrong line numbers shown at the left, smallest first, joined by commas with no spaces, or "none"',
                        result='integer, returned by the fixed program'), dict(lines=','.join(map(str, at)) or 'none', result=result))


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


SUITES = {'long-jobs': dict(dossier=dossier, plan=plan, recover=recover, repair=repair, gaps=gaps, queue=queue),
          'pc-admin': dict(storage=storage, access=access, network=network, backup=backup, incident=incident)}
# Set on 2026-12-26 from separate trial questions on qwen3.8:27b with 8,192-token answers. Larger
# dossier, plan, repair and network questions mostly run out of tokens instead of being answered
# wrongly, so those stay small. The levels are used in turn within each half.
LEVELS = dict(gaps=(6,), queue=(6,), dossier=(6, 9), plan=(3,), recover=(12,), repair=(9, 12), storage=(16,), access=(9,), network=(4,), backup=(16,), incident=(12,))
# A campaign gave one run 30 minutes and four runs two hours when these sizes were set (45 minutes
# and three hours since 2026-12-27), and these questions take about a minute each. All 30 pc-admin questions took 1,799 and 1,821 seconds.
HALF = 3
HELD_OUT = {'long-jobs': 3, 'pc-admin': 2}


def make(suite, family, number, partition, level, seed=None):
    seed = seed or SEEDS[suite]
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

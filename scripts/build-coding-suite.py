#!/usr/bin/env python3
"""Write the original coding suite. Expected values come from the reference answers.

tests/test_coding.py checks them again with separately written solutions.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'runtime/argoslive/data/coding/coding.json'
RULES = ('Use only the Python standard library. Do not print anything, read files or use the network. '
         'Your function is checked with more inputs than the examples show. '
         'Return only the Python code for the complete function, with no explanation.')

# (category, partition, function, instructions, example inputs, hidden inputs, reference, wrong)
TASKS = [
    ('implement', 'practice', 'coverage_gaps',
     'Write a Python function coverage_gaps(shifts, start, end). shifts is a list of [begin, finish] hours, '
     'in any order, possibly overlapping and possibly reaching outside the window from start to end. Return the '
     'parts of the window that no shift covers, as a list of [begin, finish] pairs in time order. Shifts that '
     'touch leave no gap. Never return a pair of zero length.',
     [[[[2, 5], [8, 10]], 0, 12], [[], 3, 6]],
     [[[[6, 9], [0, 6]], 0, 9], [[[0, 20], [4, 6]], 2, 18], [[[5, 7], [1, 6], [9, 30]], 3, 12],
      [[[-5, 1], [14, 20]], 2, 10], [[[4, 4], [6, 8]], 4, 9], [[[1, 9], [2, 3], [10, 11]], 0, 12]],
     '''def coverage_gaps(shifts, start, end):
    gaps = []
    reached = start
    for begin, finish in sorted(shifts):
        if begin >= end:
            break
        if begin > reached:
            gaps.append([reached, begin])
        reached = max(reached, finish)
    if reached < end:
        gaps.append([reached, end])
    return gaps
''',
     '''def coverage_gaps(shifts, start, end):
    gaps = []
    reached = start
    for begin, finish in sorted(shifts):
        if begin > reached:
            gaps.append([reached, begin])
        reached = finish
    if reached < end:
        gaps.append([reached, end])
    return gaps
'''),
    ('implement', 'practice', 'share_out',
     'Write a Python function share_out(total, weights) that divides total whole units in proportion to weights, '
     'a non-empty list of positive integers. First give each position the whole number of units in its exact '
     'proportional share, rounded down. Then give the units left over one at a time to the positions with the '
     'largest fractional remainders. Break ties in favor of the earlier position. Return the list of units.',
     [[10, [1, 1, 1]], [7, [2, 3]]],
     [[0, [4, 5]], [100, [1, 2, 4]], [5, [1, 1, 1, 1, 1, 1, 1]], [17, [5, 3, 3]], [1, [1, 9]],
      [10000000000000001, [1, 1, 2]]],
     '''def share_out(total, weights):
    whole = sum(weights)
    units = [total * weight // whole for weight in weights]
    order = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % whole), i))
    for i in order[:total - sum(units)]:
        units[i] += 1
    return units
''',
     '''def share_out(total, weights):
    whole = sum(weights)
    return [round(total * weight / whole) for weight in weights]
'''),
    ('implement', 'heldout', 'busiest_window',
     'Write a Python function busiest_window(times, width). times is a list of integer minutes in any order, '
     'possibly with repeats, and width is a positive integer. Consider only windows that begin at one of the '
     'times t and include every time from t up to but not including t + width. Return [t, count] for the window '
     'with the most times in it. If several tie, use the earliest t. Return [] when times is empty.',
     [[[1, 4, 5, 9], 5], [[], 10]],
     [[[10, 0, 5], 5], [[7, 7, 7], 1], [[20, 3, 21, 4, 22], 3], [[0, 10, 20], 100], [[5, 6, 1, 2], 2],
      [[30, 31, 1, 2, 30], 2]],
     '''def busiest_window(times, width):
    best = []
    for t in sorted(set(times)):
        count = sum(t <= other < t + width for other in times)
        if not best or count > best[1]:
            best = [t, count]
    return best
''',
     '''def busiest_window(times, width):
    best = []
    for t in sorted(set(times)):
        count = sum(t <= other <= t + width for other in times)
        if not best or count > best[1]:
            best = [t, count]
    return best
'''),
    ('implement', 'heldout', 'standings',
     'Write a Python function standings(points). points is a dictionary from team name to integer points. '
     'Return a list of [place, name] pairs ordered from most points to fewest, with equal teams in alphabetical '
     'order. Teams with equal points share the same place, and the next team skips the places used up by the tie, '
     'for example 1, 2, 2, 4.',
     [[{'Oak': 5, 'Elm': 9}], [{'C': 3, 'A': 3, 'B': 7}]],
     [[{}], [{'Z': 1, 'Y': 1, 'X': 1}], [{'P': 10, 'Q': 8, 'R': 8, 'S': 8, 'T': 2, 'U': 2, 'V': 0}],
      [{'N': -4, 'M': 0, 'L': -4}], [{'Fir': 6, 'Ash': 6, 'Yew': 5}]],
     '''def standings(points):
    rows = []
    for name in sorted(points, key=lambda n: (-points[n], n)):
        place = 1 + sum(other > points[name] for other in points.values())
        rows.append([place, name])
    return rows
''',
     '''def standings(points):
    rows = []
    place = 0
    last = None
    for name in sorted(points, key=lambda n: (-points[n], n)):
        if points[name] != last:
            place += 1
            last = points[name]
        rows.append([place, name])
    return rows
'''),
    ('repair', 'practice', 'days_of_water',
     'This Python function should return how many whole days of use are possible before the stock would drop '
     'below the reserve. daily is a non-empty list of positive whole liters that repeats from the beginning when '
     'it runs out. A day that ends exactly at the reserve still counts. The function has bugs. Return the '
     'corrected function.\n\ndef days_of_water(stock, daily, reserve):\n    days = 0\n    for use in daily:\n'
     '        if stock - use <= reserve:\n            break\n        stock -= use\n        days += 1\n    return days',
     [[20, [5], 5], [30, [4, 6], 0]],
     [[5, [5], 1], [100, [30, 10], 20], [12, [3, 3, 3, 3], 0], [50, [60], 0], [10, [1, 2, 3], 10],
      [1000, [7, 11, 13], 9]],
     '''def days_of_water(stock, daily, reserve):
    days = 0
    while stock - daily[days % len(daily)] >= reserve:
        stock -= daily[days % len(daily)]
        days += 1
    return days
''',
     '''def days_of_water(stock, daily, reserve):
    days = 0
    for use in daily:
        if stock - use < reserve:
            break
        stock -= use
        days += 1
    return days
'''),
    ('repair', 'practice', 'latest_readings',
     'This Python function should keep one reading per sensor. Each record is [sensor, minute, value]. Keep the '
     'record with the greatest minute. When minutes are equal, keep the one that appears later in the list. '
     'Return the kept records sorted by sensor name. Repeated calls must not affect each other. The function has '
     'bugs. Return the corrected function.\n\ndef latest_readings(records, kept={}):\n'
     '    for sensor, minute, value in records:\n        if sensor not in kept or minute > kept[sensor][1]:\n'
     '            kept[sensor] = [sensor, minute, value]\n    return list(kept.values())',
     [[[['b', 1, 5], ['a', 2, 6], ['b', 3, 7]]], [[]]],
     [[[['a', 4, 1], ['a', 4, 2]]], [[['z', 9, 0]]], [[['c', 5, 1], ['c', 2, 8], ['a', 1, 1]]],
      [[['m', 0, 3], ['k', 0, 4], ['m', 0, 5], ['k', 0, 6]]], [[['q', 1, 1]]]],
     '''def latest_readings(records):
    kept = {}
    for sensor, minute, value in records:
        if sensor not in kept or minute >= kept[sensor][1]:
            kept[sensor] = [sensor, minute, value]
    return [kept[sensor] for sensor in sorted(kept)]
''',
     '''def latest_readings(records, kept={}):
    for sensor, minute, value in records:
        if sensor not in kept or minute >= kept[sensor][1]:
            kept[sensor] = [sensor, minute, value]
    return [kept[sensor] for sensor in sorted(kept)]
'''),
    ('repair', 'heldout', 'smooth',
     'This Python function should return a new list in which each integer is replaced by the average, rounded '
     'down, of itself and its immediate neighbors in the original list. The first and last items have only one '
     'neighbor, and a single item has none. The function has bugs. Return the corrected function.\n\n'
     'def smooth(values):\n    for i in range(len(values)):\n        group = values[i-1:i+2]\n'
     '        values[i] = sum(group) // len(group)\n    return values',
     [[[3, 6, 9]], [[4]]],
     [[[]], [[10, 0]], [[0, 0, 9, 0, 0]], [[-1, -2, -4]], [[5, 1, 8, 2, 20]], [[100, 0, 100, 0, 100]]],
     '''def smooth(values):
    result = []
    for i in range(len(values)):
        group = values[max(0, i - 1):i + 2]
        result.append(sum(group) // len(group))
    return result
''',
     '''def smooth(values):
    values = list(values)
    for i in range(len(values)):
        group = values[max(0, i - 1):i + 2]
        values[i] = sum(group) // len(group)
    return values
'''),
    ('repair', 'heldout', 'first_at_least',
     'This Python function should return the index of the first item that is greater than or equal to target in '
     'values, a list sorted in ascending order that may contain repeats. It should return len(values) when there '
     'is no such item. The function has bugs. Return the corrected function.\n\n'
     'def first_at_least(values, target):\n    low, high = 0, len(values) - 1\n    while low < high:\n'
     '        middle = (low + high) // 2\n        if values[middle] <= target:\n            low = middle\n'
     '        else:\n            high = middle\n    return low',
     [[[1, 3, 3, 7], 3], [[1, 2], 9]],
     [[[], 4], [[5], 5], [[5], 6], [[2, 2, 2, 2], 2], [[1, 4, 6, 8, 10], 7], [[-9, -3, 0], -20]],
     '''def first_at_least(values, target):
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] < target:
            low = middle + 1
        else:
            high = middle
    return low
''',
     '''def first_at_least(values, target):
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] <= target:
            low = middle + 1
        else:
            high = middle
    return low
'''),
    ('parse', 'practice', 'tank_totals',
     'Write a Python function tank_totals(text) that reads a log and returns a dictionary from tank name to its '
     'net change. A valid line has exactly three parts separated by spaces: a 24-hour time written HH:MM, a tank '
     'name made only of letters, and a whole number with a leading + or -. Ignore extra spaces around and between '
     'the parts. Ignore blank lines and every line that is not valid, including times that do not exist. Include '
     'only tanks that have a valid line.',
     [['06:00 North +40\n07:30 North -15\n08:00 South +5'], ['']],
     [['24:00 A +5\n23:59 A +6'], ['09:60 B +1\n9:15 B +2\n09:15 B 3\n09:15 B -4'],
      ['  10:00   East   +7  \n\n10:05 East -7'], ['11:00 T1 +9\n11:00 T +9 extra\n11:00 T +2'],
      ['12:00 a +1\n12:00 A +2\n12:01 a -5'], ['# 01:00 X +5\n01:00 X +5.5\n01:00 X +05']],
     '''import re

def tank_totals(text):
    totals = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        time, tank, change = parts
        if not re.fullmatch(r'([01][0-9]|2[0-3]):[0-5][0-9]', time):
            continue
        if not re.fullmatch(r'[A-Za-z]+', tank) or not re.fullmatch(r'[+-][0-9]+', change):
            continue
        totals[tank] = totals.get(tank, 0) + int(change)
    return totals
''',
     '''def tank_totals(text):
    totals = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 3:
            try:
                totals[parts[1]] = totals.get(parts[1], 0) + int(parts[2])
            except ValueError:
                pass
    return totals
'''),
    ('parse', 'practice', 'expand_boxes',
     'Write a Python function expand_boxes(text) that turns a list of box numbers such as "3, 7-9" into a sorted '
     'list of integers without repeats. Parts are separated by commas and may have spaces around the numbers and '
     'around the dash. A range includes both ends, and may be written backwards, so 9-7 means the same as 7-9. '
     'Ignore empty parts. Numbers are never negative.',
     [['3, 7-9'], ['5,5,1']],
     [[''], ['9-7, 8'], [' 2 - 4 ,, 10 '], ['6-6'], ['12,3-5,4-7,1'], [',']],
     '''def expand_boxes(text):
    boxes = set()
    for part in text.split(','):
        if not part.strip():
            continue
        ends = [int(end) for end in part.split('-')]
        boxes.update(range(min(ends), max(ends) + 1))
    return sorted(boxes)
''',
     '''def expand_boxes(text):
    boxes = set()
    for part in text.split(','):
        if not part.strip():
            continue
        ends = [int(end) for end in part.split('-')]
        boxes.update(range(ends[0], ends[-1] + 1))
    return sorted(boxes)
'''),
    ('parse', 'heldout', 'duration_seconds',
     'Write a Python function duration_seconds(text) that converts a duration such as "1h30m" to whole seconds. '
     'A valid duration has one or more parts, each a whole number followed by h, m or s. Hours come before '
     'minutes and minutes before seconds, and each unit appears at most once. Numbers may be larger than 59. '
     'There are no spaces and only lowercase letters. Return -1 for anything that is not valid.',
     [['1h30m'], ['90s']],
     [[''], ['2h5s'], ['30m1h'], ['5'], ['1h 5m'], ['10m10m'], ['0s'], ['1H'], ['100m'], ['3h2m1s'], ['-5s']],
     '''import re

def duration_seconds(text):
    match = re.fullmatch(r'(?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?', text)
    if not match or not text:
        return -1
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds
''',
     '''import re

def duration_seconds(text):
    size = {'h': 3600, 'm': 60, 's': 1}
    parts = re.findall(r'([0-9]+)([hms])', text)
    if not parts:
        return -1
    return sum(int(number) * size[unit] for number, unit in parts)
'''),
    ('parse', 'heldout', 'split_fields',
     'Write a Python function split_fields(line) that splits one line of comma-separated text into a list of '
     'strings. A field may be wrapped in double quotes, and then commas inside it belong to the field and two '
     'double quotes in a row mean one double quote. The wrapping quotes are not part of the field. Keep every '
     'space. Input is always well formed. An empty line is one empty field.',
     [['a,b,c'], ['"x, y",z']],
     [[''], [','], ['"say ""hi""",2'], [' a , b '], ['"",""'], ['1,"2,3,4",,5'], ['"""",end']],
     '''def split_fields(line):
    fields = []
    field = ''
    quoted = False
    i = 0
    while i < len(line):
        character = line[i]
        if quoted:
            if character == '"' and line[i + 1:i + 2] == '"':
                field += '"'
                i += 1
            elif character == '"':
                quoted = False
            else:
                field += character
        elif character == '"':
            quoted = True
        elif character == ',':
            fields.append(field)
            field = ''
        else:
            field += character
        i += 1
    return fields + [field]
''',
     '''def split_fields(line):
    return [field.strip('"') for field in line.split(',')]
'''),
    ('plan', 'practice', 'fewest_trips',
     'Write a Python function fewest_trips(loads, capacity). loads is a list of positive integer weights, none '
     'heavier than capacity. One trip carries one load, or two loads whose total weight is at most capacity. '
     'Return the smallest number of trips that moves every load.',
     [[[3, 5, 2, 5], 7], [[4], 4]],
     [[[], 10], [[6, 6, 6], 10], [[1, 1, 1, 1, 1], 100], [[9, 1, 8, 2, 7, 3], 10], [[5, 5, 5, 5], 10],
      [[3, 3, 4, 4, 6, 7], 10]],
     '''def fewest_trips(loads, capacity):
    loads = sorted(loads)
    low, high, trips = 0, len(loads) - 1, 0
    while low <= high:
        if low < high and loads[low] + loads[high] <= capacity:
            low += 1
        high -= 1
        trips += 1
    return trips
''',
     '''def fewest_trips(loads, capacity):
    return -(-sum(loads) // capacity)
'''),
    ('plan', 'practice', 'work_order',
     'Write a Python function work_order(jobs, needs). jobs is a list of different job names. needs is a list of '
     '[job, earlier] pairs, meaning that earlier must be finished before job. Return all jobs in a valid order. '
     'Whenever several jobs could come next, choose the alphabetically first one. Return [] if no valid order '
     'exists.',
     [[['c', 'b', 'a'], [['a', 'c']]], [['x', 'y'], [['x', 'y'], ['y', 'x']]]],
     [[[], []], [['d', 'a', 'c', 'b'], []], [['a', 'b', 'c', 'd'], [['a', 'd'], ['b', 'd'], ['c', 'a']]],
      [['a', 'b', 'c'], [['b', 'c'], ['c', 'b']]], [['p', 'q', 'r'], [['p', 'q'], ['p', 'q'], ['q', 'r']]],
      [['m', 'z', 'k'], [['k', 'z']]]],
     '''def work_order(jobs, needs):
    order = []
    left = set(jobs)
    while left:
        ready = [job for job in left if not any(j == job and e in left for j, e in needs)]
        if not ready:
            return []
        order.append(min(ready))
        left.remove(order[-1])
    return order
''',
     '''def work_order(jobs, needs):
    order = []
    for job in sorted(jobs):
        for later, earlier in needs:
            if later == job and earlier not in order:
                order.append(earlier)
        if job not in order:
            order.append(job)
    return order
'''),
    ('plan', 'heldout', 'best_load',
     'Write a Python function best_load(items, limit). items is a list of [weight, value] pairs of positive '
     'integers and limit is a whole number. Choose any items, each at most once, with a total weight of at most '
     'limit. Return the greatest possible total value. The list may have 40 items, so trying every combination '
     'is too slow.',
     [[[[3, 4], [4, 5], [2, 3]], 6], [[], 10]],
     [[[[5, 10]], 4], [[[5, 10]], 5], [[[6, 30], [5, 24], [5, 24]], 10], [[[1, 1], [1, 1], [1, 1]], 2],
      [[[7 + i * 5 % 11, 10 + i * 7 % 23] for i in range(40)], 150], [[[2, 3], [3, 4], [4, 5], [5, 6]], 0]],
     '''def best_load(items, limit):
    best = [0] * (limit + 1)
    for weight, value in items:
        for room in range(limit, weight - 1, -1):
            best[room] = max(best[room], best[room - weight] + value)
    return best[limit]
''',
     '''def best_load(items, limit):
    total = 0
    for weight, value in sorted(items, key=lambda item: -item[1] / item[0]):
        if weight <= limit:
            limit -= weight
            total += value
    return total
'''),
    ('plan', 'heldout', 'quickest_route',
     'Write a Python function quickest_route(roads, start, goal). roads is a list of [place, place, minutes] with '
     'positive whole minutes. Every road can be used in both directions, and two places may have more than one '
     'road. Return the fewest total minutes from start to goal, 0 when they are the same place, or -1 when there '
     'is no way through.',
     [[[['a', 'b', 4], ['b', 'c', 3], ['a', 'c', 9]], 'a', 'c'], [[['a', 'b', 2]], 'a', 'z']],
     [[[], 'h', 'h'], [[['a', 'b', 5]], 'b', 'a'], [[['a', 'b', 8], ['b', 'a', 3]], 'a', 'b'],
      [[['a', 'b', 1], ['b', 'c', 1], ['c', 'd', 1], ['a', 'd', 4]], 'a', 'd'],
      [[['a', 'b', 1], ['c', 'd', 1]], 'a', 'd'],
      [[['s', 'x', 10], ['s', 'y', 2], ['y', 'x', 3], ['x', 't', 1], ['y', 't', 9]], 's', 't']],
     '''import heapq

def quickest_route(roads, start, goal):
    near = {}
    for a, b, minutes in roads:
        near.setdefault(a, []).append((b, minutes))
        near.setdefault(b, []).append((a, minutes))
    queue = [(0, start)]
    done = set()
    while queue:
        total, place = heapq.heappop(queue)
        if place == goal:
            return total
        if place in done:
            continue
        done.add(place)
        for other, minutes in near.get(place, []):
            heapq.heappush(queue, (total + minutes, other))
    return -1
''',
     '''def quickest_route(roads, start, goal):
    near = {}
    for a, b, minutes in roads:
        near.setdefault(a, []).append((b, minutes))
        near.setdefault(b, []).append((a, minutes))
    queue = [(start, 0)]
    seen = {start}
    while queue:
        place, total = queue.pop(0)
        if place == goal:
            return total
        for other, minutes in near.get(place, []):
            if other not in seen:
                seen.add(other)
                queue.append((other, total + minutes))
    return -1
'''),
]


def build():
    numbers, items = {}, []
    for category, partition, function, text, examples, hidden, reference, wrong in TASKS:
        numbers[category] = numbers.get(category, 0) + 1
        space = {}
        exec(compile(reference, function, 'exec'), space)  # Trusted references from this file only.
        cases = [{'args': args, 'expected': space[function](*json.loads(json.dumps(args)))}
                 for args in examples + hidden]
        shown = '\n'.join(f"{function}({', '.join(map(repr, case['args']))}) returns {case['expected']!r}"
                          for case in cases[:len(examples)])
        items.append({'id': f'{category}-{numbers[category]:02d}', 'category': category,
                      'prompt': f'{text}\n\nExamples:\n{shown}\n\n{RULES}',
                      'scorer': {'kind': 'code', 'partition': partition, 'function': function, 'cases': cases},
                      'reference': f'```python\n{reference}```', 'wrong': wrong,
                      'malformed': f'The {function} function loops over the input and returns the answer.'})
    return {'schema': 'argos-coding-suite/1', 'suite': 'coding', 'version': '1.0.0', 'license': 'MIT',
            'source': 'original-argos-live', 'calibration_status': 'uncalibrated',
            'omitted_categories': [], 'items': items}


if __name__ == '__main__':
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes((json.dumps(build(), indent=1) + '\n').encode('utf-8'))

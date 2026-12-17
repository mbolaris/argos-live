"""Offline finite-stock planner. All quantities use whole units supplied by the caller."""
import json
from functools import lru_cache


def parse(text):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('duplicate field')
        return obj
    text = text.strip()
    if text.startswith('```json') and text.endswith('```'):
        text = text[7:-3]
    return json.loads(text, object_pairs_hook=unique)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(spec):
    require(type(spec) is dict and set(spec) == {'stock', 'options', 'needs'}, 'expected stock, options, needs')
    stock, options, needs = spec['stock'], spec['options'], spec['needs']
    require(type(stock) is dict and 0 < len(stock) <= 32, 'invalid stock')
    require(type(options) is dict and 0 < len(options) <= 24, 'invalid options')
    require(type(needs) is list and 0 < len(needs) <= 40, 'invalid needs')
    for name in [*stock, *options, *needs]:
        require(type(name) is str and name and len(name) <= 64, 'invalid name')
    for value in stock.values():
        require(type(value) is int and value >= 0, 'use nonnegative integer stock')
    for opt in options.values():
        require(type(opt) is dict and {'for', 'use'} <= opt.keys() <= {'for', 'use', 'last', 'first'}, 'bad option')
        require(opt['for'] in needs, 'unknown need')
        a, b = opt.get('first', 1), opt.get('last', len(needs))
        require(type(a) is int and type(b) is int and 1 <= a <= b <= len(needs), 'invalid time window')
        costs = opt['use']
        require(type(costs) is dict and costs.keys() <= stock.keys(), 'unknown resource')
        require(all(type(v) is int and v > 0 for v in costs.values()), 'use positive integer costs')


def eligible(opt, i, need):
    return opt['for'] == need and opt.get('first', 1) <= i <= opt.get('last', 40)


def solve(spec):
    """Independent bounded search. Never declare infeasibility on budget exhaustion."""
    validate(spec)
    stock, needs = spec['stock'], spec['needs']
    choices = [[(name, tuple(opt['use'].get(k, 0) for k in stock))
                for name, opt in spec['options'].items() if eligible(opt, i, need)]
               for i, need in enumerate(needs, 1)]
    decisions = {}

    @lru_cache(maxsize=None)
    def visit(i, left):
        if visit.cache_info().misses > 50000:
            raise ValueError('search limit exceeded, feasibility unknown')
        if i == len(needs):
            return 0
        best = len(needs) - i + 1
        for name, costs in choices[i]:
            rest = tuple(a-b for a, b in zip(left, costs))
            if min(rest) >= 0:
                gap = visit(i+1, rest)
                if gap < best:
                    best = gap
                    decisions[i, left] = (name, rest)
                if best == 0:
                    return 0
        skip = 1 + visit(i+1, left)
        if skip < best:
            decisions[i, left] = (None, left)
        return min(best, skip)

    left = tuple(stock.values())
    schedule = []
    try:
        minimum = visit(0, left)
        for i in range(len(needs)):
            name, left = decisions[i, left]
            schedule.append(name)
        return minimum, dict(schedule=schedule, left=dict(zip(stock, left)))
    finally:
        visit.cache_clear()


def minimum_gap(spec):
    return solve(spec)[0]


def check(spec, answer):
    validate(spec)
    require(type(answer) is dict and set(answer) == {'schedule', 'left'}, 'expected schedule and left')
    schedule, claimed = answer['schedule'], answer['left']
    require(type(schedule) is list and len(schedule) == len(spec['needs']), 'one choice per slot required')
    left = dict(spec['stock'])
    require(type(claimed) is dict and claimed.keys() == left.keys() and
            all(type(v) is int for v in claimed.values()), 'report every stock balance as an integer')
    errors, gaps = [], []
    for i, (need, key) in enumerate(zip(spec['needs'], schedule), 1):
        if key is None:
            gaps.append(i)
            continue
        require(type(key) is str and key in spec['options'], f'unknown choice at slot {i}')
        option = spec['options'][key]
        if not eligible(option, i, need):
            errors.append(f'slot {i}: {key} outside window or wrong need')
        for name, cost in option['use'].items():
            left[name] -= cost
            if left[name] < 0:
                errors.append(f'slot {i}: {name} short by {-left[name]}')
    for name, actual in left.items():
        if actual != claimed[name]:
            errors.append(f'{name}: reported {claimed[name]}, computed {actual}')
    minimum = minimum_gap(spec)
    if len(gaps) != minimum:
        errors.append(f'{len(gaps)} gaps reported, minimum {minimum}')
    return dict(valid=not errors, fully_covered=not errors and not gaps,
                gaps=gaps, minimum_gap=minimum, left=left, errors=errors)


def assess(spec, text):
    try:
        return check(spec, parse(text))
    except (ValueError, RecursionError) as error:
        return dict(valid=False, fully_covered=False, errors=[str(error)])


if __name__ == '__main__':
    import sys
    from pathlib import Path
    result = assess(parse(Path(sys.argv[1]).read_text(encoding='utf8')), sys.stdin.read())
    print(json.dumps(result))
    raise SystemExit(0 if result['valid'] else 1)

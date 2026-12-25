"""Hard questions for Tune-up, written by a program that also works out every answer.

Each maker takes a random source and a level, and returns the question and its one
right answer as text. The same seed always gives the same question.
"""
from itertools import combinations, permutations
import random
import re

LAST = ' Finish with one line that says only "ANSWER:" and then the answer.'


def machine(rng, level):
    """Follow a small program exactly."""
    steps, a, b, c = 3 + 2 * level, rng.randint(11, 40), rng.randint(11, 40), rng.randint(3, 9)
    x, y = rng.randint(3, 7), rng.randint(5, 9)
    text = (f'Start with A = {a}, B = {b}, C = {c}. Repeat these steps exactly {steps} times, in order. '
            f'Step 1: if A is even, halve A; otherwise set A to A times {x} plus C. '
            f'Step 2: set B to the remainder of (B + A) divided by 97. '
            f'Step 3: if B is greater than A, swap A and B. '
            f'Step 4: set C to the remainder of (C + B) divided by {y + 4}. '
            'What are A, B and C at the end? Give them as three numbers separated by commas.')
    for _ in range(steps):
        a = a // 2 if a % 2 == 0 else a * x + c
        b = (b + a) % 97
        if b > a:
            a, b = b, a
        c = (c + b) % (y + 4)
    return text, f'{a},{b},{c}'


def paths(rng, level):
    """Count routes across a grid with closed corners."""
    size = 7 + level
    corners = [(r, c) for r in range(size) for c in range(size) if (r, c) not in ((0, 0), (size - 1, size - 1))]
    shut = set(rng.sample(corners, size))
    ways = {}
    for r in range(size):
        for c in range(size):
            ways[r, c] = 0 if (r, c) in shut else 1 if (r, c) == (0, 0) else ways.get((r - 1, c), 0) + ways.get((r, c - 1), 0)
    listed = ', '.join(f'({r + 1},{c + 1})' for r, c in sorted(shut))
    return (f'A grid has {size} rows and {size} columns of squares. You start at row 1, column 1 and want to reach row {size}, '
            f'column {size}. Each move goes one square right or one square down. These squares, written (row,column), are closed: '
            f'{listed}. How many different routes are there?'), str(ways[size - 1, size - 1])


def load(rng, level):
    """Pack the most value under a weight and a size limit."""
    count = 3 + level
    while True:
        items = [(rng.randint(4, 19), rng.randint(3, 15), rng.randint(10, 60)) for _ in range(count)]
        weight, size = sum(row[0] for row in items) * 2 // 5, sum(row[1] for row in items) * 2 // 5
        totals = sorted((sum(items[i][2] for i in chosen) for n in range(count + 1) for chosen in combinations(range(count), n)
                         if sum(items[i][0] for i in chosen) <= weight and sum(items[i][1] for i in chosen) <= size), reverse=True)
        if totals[0] != totals[1]:
            break
    listed = '; '.join(f'{chr(65 + i)}: {w} kg, {s} litres, value {v}' for i, (w, s, v) in enumerate(items))
    return (f'A pack holds at most {weight} kg and at most {size} litres. Each item can be taken once or left behind. {listed}. '
            'What is the highest total value the pack can hold?'), str(totals[0])


def tour(rng, level):
    """Find the shortest round trip."""
    count = 3 + level
    names = 'ABCDEFGHIJ'[:count]
    far = {pair: rng.randint(11, 89) for pair in combinations(names, 2)}
    trip = lambda order: sum(far[tuple(sorted(pair))] for pair in zip(order, order[1:] + order[:1]))
    best = min(trip((names[0], *rest)) for rest in permutations(names[1:]))
    listed = ', '.join(f'{a}-{b} {km}' for (a, b), km in far.items())
    return (f'These are the distances in km between {count} camps: {listed}. You start at camp A, visit every other camp exactly once '
            'and return to A. What is the length in km of the shortest such round trip?'), str(best)


def crew(rng, level):
    """Give each person one job at the lowest total time."""
    count = 4 + level
    hours = [[rng.randint(12, 79) for _ in range(count)] for _ in range(count)]
    best = min(sum(hours[i][j] for i, j in enumerate(order)) for order in permutations(range(count)))
    listed = '; '.join(f'worker {i + 1}: ' + ', '.join(map(str, row)) for i, row in enumerate(hours))
    return (f'{count} workers must each do a different one of {count} jobs. The minutes each worker needs for job 1, job 2 and so on '
            f'are: {listed}. What is the smallest possible total of all the minutes?'), str(best)


def product(rng, level):
    """Multiply by hand and take a remainder."""
    a, b = (rng.randrange(10 ** (4 + level), 10 ** (5 + level)) for _ in range(2))
    c, d = rng.randint(1000, 9999), rng.randint(101, 997)
    return f'Without a calculator, work out ({a} x {b} + {c}) and give the remainder when it is divided by {d}.', str((a * b + c) % d)


MAKERS = dict(machine=machine, paths=paths, load=load, tour=tour, crew=crew, product=product)


def make(kind, level, number):
    prompt, answer = MAKERS[kind](random.Random(f'argos-tune-up/{kind}/{level}/{number}'), level)
    return dict(id=f'{kind}-{level}-{number}', prompt=prompt + LAST, answer=answer)


def right(answer, text):
    """The last ANSWER line decides. Units, bold marks and spaces do not matter."""
    found = re.findall(r'ANSWER:[*\s]*([^\n]*)', text)
    return bool(found) and re.findall(r'-?\d+', re.sub(r'(?<=\d),(?=\d{3}\b)', '', found[-1]) if ',' not in answer else found[-1]) == answer.split(',')

#!/usr/bin/env python3
"""Reproduce the original 24-task fixed-budget candidate, without external data."""
from collections import Counter
from fractions import Fraction as F
from functools import lru_cache
from itertools import product
from math import gcd
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import ability, budgeted

class Draw:
    def __init__(self, label): self.label, self.n = label, 0
    def below(self, n):
        self.n += 1
        return int.from_bytes(hashlib.sha256(f'{self.label}:{self.n}'.encode()).digest()[:8], 'big') % n
    def between(self, low, high): return low + self.below(high-low+1)
    def shuffle(self, values):
        values = list(values)
        for i in range(len(values)-1, 0, -1):
            j = self.below(i+1); values[i], values[j] = values[j], values[i]
        return values

def linear(matrix, rhs):
    rows = [[F(v) for v in row]+[F(value)] for row,value in zip(matrix,rhs)]
    n = len(rows)
    for i in range(n):
        p = next(j for j in range(i,n) if rows[j][i])
        rows[i], rows[p] = rows[p], rows[i]
        divisor = rows[i][i]; rows[i] = [v/divisor for v in rows[i]]
        for j in range(n):
            if j != i:
                factor = rows[j][i]; rows[j] = [v-factor*u for v,u in zip(rows[j],rows[i])]
    return [row[-1] for row in rows]

def report_likelihood(red, blue):
    def visit(r,b,seen,weight):
        if len(seen)==3 or sum(seen)==2:
            return weight/F(sum(seen)) if len(seen)>=2 and seen[1] else F(0)
        return ((visit(r-1,b,seen+[1],weight*F(r,r+b)) if r else 0)+
                (visit(r,b-1,seen+[0],weight*F(b,r+b)) if b else 0))
    return visit(red,blue,[],F(1))

@lru_cache(None)
def color_count(n, edges):
    if not edges: return 3**n
    u,v = edges[0]; remaining = edges[1:]
    def rename(i):
        if i==v: i=u
        return i-int(i>v)
    contracted = tuple(sorted({tuple(sorted((rename(a),rename(b)))) for a,b in remaining}))
    return color_count(n,remaining)-color_count(n-1,contracted)

@lru_cache(None)
def map_fraction(n, fixed, image):
    total = event = 0
    for mapping in product(range(n),repeat=n):
        if sum(mapping[i]==i for i in range(n))!=fixed: continue
        if not all(mapping[mapping[mapping[mapping[i]]]]==mapping[mapping[i]] for i in range(n)): continue
        total += 1; event += len(set(mapping))==image
    assert 0<event<total
    return F(event,total)

def knowledge_count(worlds):
    a = Counter(x for x,y in worlds); b = Counter(y for x,y in worlds)
    safe_b = {y for y,count in b.items() if count>1}
    safe_a = {x for x in a if {y for xx,y in worlds if xx==x}<=safe_b}
    first = {w for w in worlds if w[0] in safe_a}
    singles_b = {y for y,count in Counter(y for x,y in first).items() if count==1}
    second = {w for w in first if w[1] in singles_b}
    singles_a = {x for x,count in Counter(x for x,y in second).items() if count==1}
    third = {w for w in second if w[0] in singles_a}
    return len({w for w in third if all(a[x]>1 for x,y in worlds if y==w[1])})

def _build_100():
    items = []
    compact = lambda data: json.dumps(data,separators=(',',':'))
    def add(family, number, problem, text, answer):
        practice = number<=2
        keys = ('numerator','denominator') if practice else ('upper','lower')
        answer = F(answer); expected = dict(zip(keys,(answer.numerator,answer.denominator)))
        site = 'Kestrel' if practice else 'Tycho'
        prompt = (f'{site} fixed-budget task. Task data: {compact(problem)}\n'+text+
            '\nThis task measures a correct completed answer with the existing per-model-call output '
            'limit of 4096 tokens, including thinking, and unchanged host retry behavior. Return JSON only with exactly '+
            f'"{keys[0]}" (integer numerator) and "{keys[1]}" (positive integer denominator), '
            'in lowest terms. For an integer count use denominator 1. No extra keys, units or commentary.')
        wrong = dict(expected); wrong[keys[0]] += 1
        items.append({'id':f'{family}-{number:02}','prompt':prompt,
            'scorer':{'kind':'json','partition':'practice' if practice else 'heldout','expected':expected},
            'reference':compact(expected),'wrong':compact(wrong),'malformed':'{bad json}'})

    for number in range(1,5):
        practice = number<=2
        draw = Draw(f'mission-budget/1.0.0/sampling/{number}')
        a,b = ([draw.between(2,8),draw.between(2,7)] for _ in range(2))
        if a==b: b[0]+=1
        weights = [draw.between(1,4),draw.between(1,4)]
        p,q = weights[0]*report_likelihood(*a),weights[1]*report_likelihood(*b)
        data = {'first_bay':a,'second_bay':b,'prior_weights':weights}
        add('sampling',number,data,
            'Choose the first bay with probability its prior weight divided by the sum of prior weights; '
            'otherwise choose the second. Each bay data pair is [red units, blue units]. Draw uniformly '
            'WITHOUT replacement from the chosen bay. Stop on the second red or the third draw, '
            'whichever happens first. If any red was drawn, choose uniformly among the red units '
            'actually drawn and report its draw position; otherwise report NONE. You observe only '
            'the report "position 2". What is the conditional probability the first bay was chosen?',p/(p+q))

        draw = Draw(f'mission-budget/1.0.0/fuel/{number}')
        weights = [[draw.between(1,4) for _ in range(4)] for _ in range(2)]
        probabilities = [[F(v,sum(row)) for v in row] for row in weights]
        costs = [draw.between(2,7) for _ in range(2)]
        matrix = [[F(i==j)-probabilities[i][j] for j in range(2)] for i in range(2)]
        h = linear(matrix,[row[2] for row in probabilities])
        g = linear(matrix,[costs[i]*h[i] for i in range(2)])
        names = ['A','B'] if practice else ['U','V']
        data = {'states':names,'transition_weights':weights,'fuel_per_transition':costs}
        add('fuel',number,data,
            'Start in the first listed state. Each transition row gives integer relative weights '
            'for destinations [first state, second state, SUCCESS, FAILURE]; divide by that row sum '
            'for probabilities. SUCCESS and FAILURE are absorbing and end the mission immediately. '
            'Before EACH transition, including the last transition to an absorbing state, consume '
            'the fuel specified for the current state. What is expected TOTAL fuel consumption of '
            'one mission CONDITIONAL ON that mission eventually ending in SUCCESS? There are no '
            'separate attempts or retries.',g[0]/h[0])

        draw = Draw(f'mission-budget/1.0.0/causal/{number}')
        priors = [F(draw.between(1,4),5) for _ in range(4)]
        x,y,z,w = priors
        first_case = number%2==1
        if first_case:
            numerator = (1-x)*y*(1-z)*(1-w)
            denominator = y*(1-z)*(1-w)+(1-y)*z*((1-x)*(1-w)+x*w)
        else:
            one = (1-y)*(1-z)*w+y*z*(1-w)
            zero = (1-y)*(1-z)*(1-w)+y*z*w
            numerator,denominator = x*one,x*one+(1-x)*zero
        roots = list('XYZW' if practice else 'JKLM')
        nodes = list('ABCD' if practice else 'NPQR')
        observed = {nodes[1]:1,nodes[2]:0} if first_case else {nodes[1]:0,nodes[3]:0}
        forced = {nodes[1]:0} if first_case else {nodes[0]:1}
        target = nodes[3] if first_case else nodes[2]
        data = {'roots':roots,'nodes':nodes,'priors':list(map(str,priors)),
                'observed':observed,'forced':forced,'target':target}
        a_name,b_name,c_name,d_name = nodes
        rx,ry,rz,rw = roots
        add('causal',number,data,
            f'The four root bits are mutually independent with the listed probabilities of being 1. '
            f'The other binary variables obey {a_name}={rx} XOR {ry}; {b_name}={ry} XOR {rz}; '
            f'{c_name}=({a_name} AND {rz}) XOR {rw}; {d_name}=({b_name} OR {a_name}) XOR {rw}. '
            'XOR is 1 exactly when its inputs differ. AND and OR have their usual binary meanings. '
            'For one fixed unit you observe the listed ORIGINAL observations. Hypothetically force '
            'the listed variable, replacing its equation. Keep that unit\'s root bits unchanged and '
            'recompute the other variables. Do not resample roots or require the old observations '
            'to remain true after forcing. Given the ORIGINAL observations, what is the probability '
            'that the target variable equals 1 in this counterfactual?',F(numerator,denominator))

        draw = Draw(f'mission-budget/1.0.0/knowledge/{number}')
        edges = [(0,0),(0,1),(1,0),(1,2),(2,1),(2,3),(3,3),(3,1),(4,4),(5,4),(5,5)]
        if number%2==0: edges.append((3,6))
        # Fresh information graphs add unique leaves to an already excluded row.
        # This changes the initial world set without selecting by model scores.
        edges += [(1,7+i) for i in range(number)]
        a_labels = draw.shuffle(range(31,37) if practice else range(71,77))
        b_labels = draw.shuffle(range(101,112) if practice else range(201,212))
        worlds = sorted((a_labels[a],b_labels[b]) for a,b in edges)
        data = {'possible_pairs':worlds}
        add('knowledge',number,data,
            'The true pair is exactly one of the listed pairs of LABELS, with no other possibilities. '
            'Operator A sees only the first coordinate; B sees only the second. Both know the full list, '
            'each other\'s information and reasoning ability, and that all public statements are truthful. '
            'Knowing the pair means having exactly one possible pair at that moment. "Now I know" '
            'asserts current uniqueness only, not earlier ignorance. Public statements, in order: '
            '1. A: "Before anyone spoke, from my coordinate alone I could infer that B could not '
            'initially know the pair." 2. B: "After statement 1, I now know the pair." '
            '3. A: "After statement 2, I now know the pair." 4. B: "From my coordinate alone, '
            'BEFORE statement 1, I could infer that A could not initially know the pair." '
            'Statement 4 refers to the ORIGINAL list. Each statement removes every pair where it '
            'would be false. How many pairs remain possible to an outside observer?',knowledge_count(worlds))

        draw = Draw(f'mission-budget/1.0.0/channels/{number}')
        n = 8 if number%2 else 9
        cycle = {tuple(sorted((i,(i+1)%n))) for i in range(n)}
        possible = [(a,b) for a in range(n) for b in range(a+1,n) if (a,b) not in cycle]
        while True:
            edges = tuple(sorted(cycle|set(draw.shuffle(possible)[:3 if n==8 else 4])))
            count = color_count(n,edges)//3
            if count>0 and edges not in (
                    tuple(sorted({tuple(sorted((i,(i+1)%8))) for i in range(8)}|{(0,3),(1,5),(2,6)})),
                    tuple(sorted({tuple(sorted((i,(i+1)%9))) for i in range(9)}|{(0,4),(1,6),(2,7),(3,8)}))): break
        labels = [f'{"P" if practice else "H"}{i+1}' for i in range(n)]
        colors = ['RED','BLUE','GREEN'] if practice else ['GOLD','WHITE','INDIGO']
        data = {'ports':labels,'edges':[[labels[a],labels[b]] for a,b in edges],'channels':colors,'fixed':{labels[0]:colors[0]}}
        add('channels',number,data,
            'Assign every labeled port exactly one listed channel. Endpoints of every undirected '
            'edge must have DIFFERENT channels. The fixed port must use its specified channel. '
            'There are no other restrictions. Ports and channel labels are distinct; swapping '
            'the two nonfixed channel names gives a different assignment. How many valid complete '
            'assignments exist?',count)

        n,fixed,image = [(5,2,3),(6,1,4),(6,2,5),(5,1,4)][number-1]
        data = {'relays':n,'fixed_points':fixed,'image_size':image}
        add('depth',number,data,
            'Each labeled relay independently chooses a destination uniformly from ALL relays, '
            'including itself. Destinations MAY repeat; f need not be one-to-one. All functions '
            'are equally likely. You learn f(f(f(f(i))))=f(f(i)) for EVERY relay i, and that '
            'exactly fixed_points relays satisfy f(i)=i. Conditional on BOTH facts, what is the '
            'probability that exactly image_size DISTINCT labels appear among all destinations? '
            'The equality uses four applications versus two, not three versus one.',map_fraction(n,fixed,image))

    items.sort(key=lambda item:(item['id'].split('-')[0],item['id']))
    return ability.validate({'schema':'argos-ability-suite/1','suite':budgeted.SUITE,'version':'1.0.0',
        'license':'MIT','source':'original-argos-live','omitted_categories':['code-execution'],
        'budget_contract':dict(budgeted.CONTRACT),'items':items})


def practice_item(family, problem, text, answer):
    compact = lambda data: json.dumps(data, separators=(',', ':'))
    answer = F(answer)
    expected = {'numerator': answer.numerator, 'denominator': answer.denominator}
    prompt = ('Kestrel fixed-budget task. Task data: ' + compact(problem) + '\n' + text +
        '\nThis task measures a correct completed answer with the existing per-model-call output '
        'limit of 4096 tokens, including thinking, and unchanged host retry behavior. Return JSON only with exactly '
        '"numerator" (integer numerator) and "denominator" (positive integer denominator), '
        'in lowest terms. For an integer count use denominator 1. No extra keys, units or commentary.')
    wrong = dict(expected)
    wrong['numerator'] += 1
    return {'id': family + '-05', 'prompt': prompt,
        'scorer': {'kind': 'json', 'partition': 'practice', 'expected': expected},
        'reference': compact(expected), 'wrong': compact(wrong), 'malformed': '{bad json}'}


def _practice_extensions():
    """Six short practice tasks: one per family, without changing v1.0.0 items."""
    compact = lambda data: json.dumps(data, separators=(',', ':'))
    items = []

    draw = Draw('mission-budget/1.0.1/sampling/practice')
    first = [draw.between(2, 7), draw.between(2, 6)]
    second = [draw.between(2, 7), draw.between(2, 6)]
    if first == second:
        second[0] += 1
    weights = [draw.between(1, 4), draw.between(1, 4)]
    a, b = (weight * report_likelihood(*bay) for weight, bay in zip(weights, (first, second)))
    items.append(practice_item('sampling',
        {'first_bay': first, 'second_bay': second, 'prior_weights': weights},
        'Choose the first bay with probability its prior weight divided by the sum of prior weights; '
        'otherwise choose the second. Each bay data pair is [red units, blue units]. Draw uniformly '
        'WITHOUT replacement from the chosen bay. Stop on the second red or the third draw, '
        'whichever happens first. If any red was drawn, choose uniformly among the red units '
        'actually drawn and report its draw position; otherwise report NONE. You observe only '
        'the report "position 2". What is the conditional probability the first bay was chosen?', a / (a + b)))

    weights = [[2, 1, 3, 1], [1, 3, 2, 2]]
    probabilities = [[F(value, sum(row)) for value in row] for row in weights]
    costs = [3, 5]
    matrix = [[F(i == j) - probabilities[i][j] for j in range(2)] for i in range(2)]
    success = linear(matrix, [row[2] for row in probabilities])
    fuel = linear(matrix, [costs[i] * success[i] for i in range(2)])
    items.append(practice_item('fuel',
        {'states': ['A', 'B'], 'transition_weights': weights, 'fuel_per_transition': costs},
        'Start in the first listed state. Each transition row gives integer relative weights '
        'for destinations [first state, second state, SUCCESS, FAILURE]; divide by that row sum '
        'for probabilities. SUCCESS and FAILURE are absorbing and end the mission immediately. '
        'Before EACH transition, including the last transition to an absorbing state, consume '
        'the fuel specified for the current state. What is expected TOTAL fuel consumption of '
        'one mission CONDITIONAL ON that mission eventually ending in SUCCESS? There are no '
        'separate attempts or retries.', fuel[0] / success[0]))

    priors = [F(1, 3), F(2, 5), F(3, 5), F(1, 4)]
    roots, nodes = list('XYZW'), list('ABCD')
    observed, forced, target = {'B': 1, 'C': 0}, {'A': 0}, 'D'

    def evaluate(bits, intervention):
        x, y, z, w = bits
        a_value = intervention.get('A', x ^ y)
        b_value = intervention.get('B', y ^ z)
        c_value = intervention.get('C', (a_value & z) ^ w)
        d_value = intervention.get('D', (b_value | a_value) ^ w)
        return dict(zip(nodes, (a_value, b_value, c_value, d_value)))

    denominator = numerator = F(0)
    for bits in product((0, 1), repeat=4):
        mass = F(1)
        for bit, prior in zip(bits, priors):
            mass *= prior if bit else 1 - prior
        original = evaluate(bits, {})
        if all(original[key] == value for key, value in observed.items()):
            denominator += mass
            if evaluate(bits, forced)[target] == 1:
                numerator += mass
    items.append(practice_item('causal',
        {'roots': roots, 'nodes': nodes, 'priors': list(map(str, priors)),
         'observed': observed, 'forced': forced, 'target': target},
        'The four root bits are mutually independent with the listed probabilities of being 1. '
        'The other binary variables obey A=X XOR Y; B=Y XOR Z; C=(A AND Z) XOR W; '
        'D=(B OR A) XOR W. XOR is 1 exactly when its inputs differ. AND and OR have their usual '
        'binary meanings. For one fixed unit you observe the listed ORIGINAL observations. '
        'Hypothetically force the listed variable, replacing its equation. Keep that unit\'s root '
        'bits unchanged and recompute the other variables. Do not resample roots or require the old '
        'observations to remain true after forcing. Given the ORIGINAL observations, what is the '
        'probability that the target variable equals 1 in this counterfactual?', numerator / denominator))

    edges = [(0, 0), (0, 1), (1, 0), (1, 2), (2, 1), (2, 3), (3, 3), (3, 1),
             (4, 4), (5, 4), (5, 5)] + [(1, 7 + i) for i in range(5)]
    worlds = sorted((31 + a, 101 + b) for a, b in edges)
    items.append(practice_item('knowledge', {'possible_pairs': worlds},
        'The true pair is exactly one of the listed pairs of LABELS, with no other possibilities. '
        'Operator A sees only the first coordinate; B sees only the second. Both know the full list, '
        'each other\'s information and reasoning ability, and that all public statements are truthful. '
        'Knowing the pair means having exactly one possible pair at that moment. "Now I know" '
        'asserts current uniqueness only, not earlier ignorance. Public statements, in order: '
        '1. A: "Before anyone spoke, from my coordinate alone I could infer that B could not '
        'initially know the pair." 2. B: "After statement 1, I now know the pair." '
        '3. A: "After statement 2, I now know the pair." 4. B: "From my coordinate alone, '
        'BEFORE statement 1, I could infer that A could not initially know the pair." '
        'Statement 4 refers to the ORIGINAL list. Each statement removes every pair where it '
        'would be false. How many pairs remain possible to an outside observer?', knowledge_count(worlds)))

    n = 7
    cycle = {tuple(sorted((i, (i + 1) % n))) for i in range(n)}
    graph_edges = tuple(sorted(cycle | {(0, 3), (1, 4), (2, 5)}))
    count = color_count(n, graph_edges) // 3
    labels = [f'P{i + 1}' for i in range(n)]
    colors = ['RED', 'BLUE', 'GREEN']
    problem = {'ports': labels,
        'edges': [[labels[a], labels[b]] for a, b in graph_edges],
        'channels': colors, 'fixed': {labels[0]: colors[0]}}
    items.append(practice_item('channels', problem,
        'Assign every labeled port exactly one listed channel. Endpoints of every undirected '
        'edge must have DIFFERENT channels. The fixed port must use its specified channel. '
        'There are no other restrictions. Ports and channel labels are distinct; swapping '
        'the two nonfixed channel names gives a different assignment. How many valid complete '
        'assignments exist?', count))

    relays, fixed_points, image_size = 5, 2, 4
    items.append(practice_item('depth',
        {'relays': relays, 'fixed_points': fixed_points, 'image_size': image_size},
        'Each labeled relay independently chooses a destination uniformly from ALL relays, '
        'including itself. Destinations MAY repeat; f need not be one-to-one. All functions '
        'are equally likely. You learn f(f(f(f(i))))=f(f(i)) for EVERY relay i, and that '
        'exactly fixed_points relays satisfy f(i)=i. Conditional on BOTH facts, what is the '
        'probability that exactly image_size DISTINCT labels appear among all destinations? '
        'The equality uses four applications versus two, not three versus one.',
        map_fraction(relays, fixed_points, image_size)))

    return items


def build(version='1.0.1'):
    if version == '1.0.0':
        return _build_100()
    if version != '1.0.1':
        raise ValueError('Unsupported mission-budget version')
    data = _build_100()
    data['version'] = '1.0.1'
    data['budget_contract'] = dict(budgeted.contract_for_version('1.0.1'))
    data['items'].extend(_practice_extensions())
    data['items'].sort(key=lambda item: (item['id'].split('-')[0], item['id']))
    return ability.validate(data)

if __name__=='__main__':
    path = ROOT/'runtime/argoslive/data/ability/mission-budget.json'
    archive = path.parent/'archive/mission-budget-1.0.0.json'
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes((json.dumps(build('1.0.0'),indent=2)+'\n').encode())
    path.write_bytes((json.dumps(build(),indent=2)+'\n').encode())

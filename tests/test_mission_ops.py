"""mission-ops: every expected answer is re-derived from the prompt text alone.

The solvers here share no code with the generator, so a generator bug that makes an
expected answer wrong, or a prompt that leaves the answer ambiguous, fails this test.
"""
from collections import Counter
import copy
import json
import hashlib
import itertools
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import ability

FRACTIONS = {'third': 3, 'quarter': 4, 'fifth': 5}


def solve_ledger(prompt):
    level = int(re.search(r'Start: (\d+) (?:kg|L)\.', prompt).group(1))
    reserve = int(re.search(r'A reserve of (\d+) ', prompt).group(1))
    entries = re.findall(r'^E(\d+): (.*)$', prompt, re.M)
    corrected = {int(number): int(amount) for number, amount in
                 re.findall(r'Correction: E(\d+) actually used (\d+) ', prompt)}
    for number, text in entries:
        number = int(number)
        if text.startswith(('CANCELLED', 'Correction')):
            continue
        if match := re.search(r'uses (\d+)% of the amount on hand', text):
            level -= level * int(match.group(1)) // 100
        elif match := re.search(r'sends out one (third|quarter|fifth) of the amount on hand', text):
            level -= level // FRACTIONS[match.group(1)]
        elif match := re.fullmatch(r'Resupply adds (\d+)\.(\d\d) (?:t|kL) \(1 (?:t|kL) = 1000 (?:kg|L)\)\.', text):
            level += int(match.group(1)) * 1000 + int(match.group(2)) * 10
        elif match := re.fullmatch(r'\w+ uses (\d+) (?:kg|L)\.', text):
            level -= corrected.get(number, int(match.group(1)))
        else:
            raise AssertionError('unparsed ledger entry: ' + text)
        assert level > 0
    return str(level - reserve)


def solve_gonogo(prompt):
    if 'Scheduling data:' in prompt:
        return solve_schedule(prompt)
    order = re.search(r'Authority order, highest first: (.*?)\. For each', prompt).group(1).split(' > ')
    rank = {source.lower(): position for position, source in enumerate(order)}
    facts = {}
    for _, source, time, text in re.findall(r'^\((\d+)\) (.+?) (\d\d:\d\d): (.*)$', prompt, re.M):
        if match := re.fullmatch(r'calibration offset (\d+) \S+\.', text):
            fact, value = 'offset', int(match.group(1))
        elif match := re.search(r'raises the .+ limit by (\d+) ', text):
            fact, value = 'waiver', int(match.group(1))
        elif match := re.fullmatch(r'.+ limit (\d+) \S+\.', text):
            fact, value = 'limit', int(match.group(1))
        elif match := re.fullmatch(r'measured .+ (\d+) \S+\.', text):
            fact, value = 'measured', int(match.group(1))
        elif match := re.fullmatch(r'.+ signature (received|not received)\.', text):
            fact, value = 'signature', match.group(1) == 'received'
        else:
            raise AssertionError('unparsed record: ' + text)
        facts.setdefault(fact, []).append((rank[source.lower()], time, value))

    def resolve(fact):
        records = facts.get(fact, [])
        if not records:
            return None
        top = min(record[0] for record in records)
        return max(record for record in records if record[0] == top)[2]

    limit, measured = resolve('limit'), resolve('measured')
    if 'Subtract the resolved calibration offset' in prompt:
        measured -= resolve('offset')
    waiver, signed = resolve('waiver'), resolve('signature')
    effective = limit + waiver if waiver is not None and signed else limit
    decision = 'GO' if measured <= effective else 'NO-GO'
    options = re.findall(r'([ABCD]): (GO|NO-GO), measured (\d+) \S+, effective limit (\d+) \S+\.', prompt)
    assert len(options) == 4
    holding = [letter for letter, said, m, e in options
               if (said, int(m), int(e)) == (decision, measured, effective)]
    assert len(holding) == 1, holding
    return holding[0]


def solve_replay(prompt):
    if 'Frame data:' in prompt:
        return solve_frames(prompt)
    state = json.loads(re.search(r'Initial state: (\{.*\})\n', prompt).group(1))
    events = json.loads(re.search(r'Events \(listed in no particular order\): (\[.*\])\n', prompt).group(1))
    rejected_key = re.search(r'"(\w+)" \(the rejected event IDs in time order\)', prompt).group(1)
    applied_key = re.search(r'"(\w+)" \(the integer count of applied events\)', prompt).group(1)
    flips = {'on': 'off', 'off': 'on', 'open': 'closed', 'closed': 'open'}
    rejected, applied = [], 0
    for event in sorted(events, key=lambda event: event['t']):
        if event['auth'] is not True or ('requires' in event and state[event['target']] != event['requires']):
            rejected.append(event['id'])
            continue
        state[event['target']] = event['value'] if event['action'] == 'set' else flips[state[event['target']]]
        applied += 1
    return dict(state, **{rejected_key: rejected, applied_key: applied})


def manifest_sums(prompt):
    rows = json.loads(prompt.split('\n', 1)[0].split(': ', 1)[1])
    rule = re.search(r'whose (\w+) is "verified", whose (\w+) is day (\d+) or later, and whose (\w+) is not '
                     r'"([^"]+)"\. For each (\w+), add up (?:net quantity \()?([a-z_]+)', prompt)
    status, day, cutoff, item, excluded, group, qty = rule.groups()
    sums, counts = Counter(), Counter()
    net = re.search(r'net quantity \(\w+ minus (\w+)\)', prompt)
    for row in rows:
        if row[status] == 'verified' and row[day] >= int(cutoff) and row[item] != excluded:
            sums[row[group]] += row[qty] - (row[net.group(1)] if net else 0)
            counts[row[group]] += 1
    return sums, counts


def solve_manifest(prompt):
    if 'Cargo data:' in prompt:
        return solve_allocation(prompt)
    keys = re.search(r'exactly these keys: "(\w+)" \(the name\), "(\w+)" \(that integer sum\) and "(\w+)"',
                     prompt).groups()
    sums, counts = manifest_sums(prompt)
    top = max(sums.values())
    winner = sorted(name for name, total in sums.items() if total == top)[0]
    return dict(zip(keys, (winner, top, counts[winner])))


def solve_procedure(prompt):
    tools = {tool['name']: tool for tool in json.loads(
        re.search(r'Available tool schemas: (\{.*\})\n', prompt).group(1))['tools']}
    readings = dict((name, int(value)) for name, value in
                    re.findall(r'([A-Z]{2}-\d) = (\d+) ', re.search(r'Current readings: (.*)\.\n', prompt).group(1)))
    read = re.search(r'1\. Call (\w+) once for each of (.*), in that order\.', prompt)
    enabled = None
    if 'Adjustments:' in prompt:
        for name, offset in re.findall(r'([A-Z]{2}-\d) = (-?\d+) ',
                                      re.search(r'Adjustments: (.*)\.\n', prompt).group(1)):
            readings[name] += int(offset)
        enabled = re.search(r'Enabled loops: (.*)\.\n', prompt).group(1).split(', ')
    act = re.search(r'call (\w+) for every one whose reading is strictly (greater|less) than (\d+) \S+, '
                    r'with (\w+) "([^"]+)"', prompt)
    ticket = re.search(r'call (\w+) with (\w+) "([^"]+)" and (\w+) equal to 1 plus', prompt)
    notify = re.search(r'Then call (\w+) with (\w+) "([^"]+)" if \w+ is 3, otherwise "([^"]+)", and (\w+) '
                       r'"(\w+)-<\w+>-(\w+)"', prompt)
    fallback = re.search(r'skip \w+ and call \w+ with \w+ "([^"]+)" and \w+ "NONE"', prompt)
    read_name, loops = read.group(1), read.group(2).split(', ')
    act_name, relation, threshold, cause_key, cause = act.groups()
    read_key, = tools[read_name]['arguments']
    loop_key, = [key for key in tools[act_name]['arguments'] if key != cause_key]
    steps = [{'name': read_name, 'arguments': {read_key: loop}} for loop in loops]
    chosen = [loop for loop in loops if (enabled is None or loop in enabled) and
              (readings[loop] > int(threshold) if relation == 'greater' else readings[loop] < int(threshold))]
    steps += [{'name': act_name, 'arguments': {loop_key: loop, cause_key: cause}} for loop in chosen]
    notify_name, who_key, high, low, ref_key, ref_prefix, ref_suffix = notify.groups()
    if chosen:
        ticket_name, system_key, system, level_key = ticket.groups()
        level = min(3, 1 + len(chosen))
        steps.append({'name': ticket_name, 'arguments': {system_key: system, level_key: level}})
        steps.append({'name': notify_name, 'arguments': {who_key: high if level == 3 else low,
                                                         ref_key: f'{ref_prefix}-{level}-{ref_suffix}'}})
    else:
        steps.append({'name': notify_name, 'arguments': {who_key: fallback.group(1), ref_key: 'NONE'}})
    return {'steps': steps}


def embedded(prompt, label):
    return json.loads(prompt.split(label + ': ', 1)[1].split('\n', 1)[0])


def solve_schedule(prompt):
    data = embedded(prompt, 'Scheduling data')
    ranked = []
    for letter, order in data['options'].items():
        self_positions = {job: i for i, job in enumerate(order)}
        if any(self_positions[a] >= self_positions[b] for a,b in data['precedence']):
            continue
        completions = [0]
        for previous, job in zip(['START', *order], order):
            details = data['jobs'][job]
            table = (data['heated'] if 'heated' in data and completions[-1] >= details['cutover']
                     else data['setup'])
            completions.append(max(completions[-1] + table[previous][job], details['release']) + details['duration'])
            if completions[-1] > details['deadline']:
                break
        else:
            ranked.append((completions[-1], order, letter))
    assert ranked
    return min(ranked)[2]


def solve_frames(prompt):
    data = embedded(prompt, 'Frame data')
    values = data['initial'].copy()
    accepted = 0
    for frame in data['frames']:
        after = values.copy()
        if data.get('arbitration'):
            rules = [rule for _,rule in sorted(enumerate(frame),key=lambda pair:(pair[1]['priority'],pair[0]))]
        else:
            assert len({row['target'] for row in frame}) == len(frame)
            rules = frame
        written = set()
        for rule in rules:
            if rule['target'] in written:continue
            if values[rule['guard']] >= rule['minimum']:
                after[rule['target']] = sum((rule['a'] * values[rule['source']],
                                            rule['b'] * values[rule['target']], rule['c'])) % data['modulus']
                accepted += 1
                written.add(rule['target'])
        values = after
    keys = re.findall(r'"([a-z_0-9]+)"', prompt.split('exactly these keys: ', 1)[1].split('. The first six', 1)[0])
    assert keys[:6] == list(data['initial']) and len(keys) == 8
    values[keys[6]] = accepted
    values[keys[7]] = sum(map(len, data['frames'])) - accepted
    return values


def solve_allocation(prompt):
    data = embedded(prompt, 'Cargo data')
    rows = [row for row in data['rows'] if row['verified']]
    feasible = []
    resources = [key for key in ('mass','energy','volume') if key in data['limits']]
    for count in ([data['choose']] if 'choose' in data else range(len(rows)+1)):
        for group in itertools.combinations(rows, count):
            totals = [sum(row[key] for row in group) for key in resources]
            if all(value <= data['limits'][key] for key,value in zip(resources,totals)):
                feasible.append((-sum(row['benefit'] for row in group), *totals,
                                 sorted(row['id'] for row in group)))
    value,*totals,names = min(feasible)
    keys = re.findall(r'"([a-z]+)" \(', prompt.split('exactly these keys: ',1)[1])
    assert len(keys) == len(resources)+2
    return dict(zip(keys,(','.join(names),-value,*totals)))


SOLVERS = {'ledger': solve_ledger, 'gonogo': solve_gonogo, 'replay': solve_replay,
           'manifest': solve_manifest, 'procedure': solve_procedure}


class MissionOpsTests(unittest.TestCase):
    def setUp(self):
        self.data = ability.load('mission-ops')

    def test_every_expected_answer_follows_from_the_prompt_alone(self):
        for item in self.data['items']:
            family = item['id'].split('-')[0]
            with self.subTest(item=item['id']):
                self.assertEqual(SOLVERS[family](item['prompt']), item['scorer']['expected'])

    def test_original_version_is_preserved_and_still_independently_solvable(self):
        path = ability.DATA / 'archive/mission-ops-1.0.0.json'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         '0c8bba67066316f1d5d0f5b6808eb4e7443747a16d343c90ebca45d5b68d3915')
        for item in ability.load('mission-ops', version='1.0.0')['items']:
            self.assertEqual(SOLVERS[item['id'].split('-')[0]](item['prompt']), item['scorer']['expected'])
        path = ability.DATA / 'archive/mission-ops-1.0.1.json'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         'fc431081172828999c4a7829288f1ad2f79247a4ddacc818f5d5e37dee635dc7')
        for item in ability.load('mission-ops', version='1.0.1')['items']:
            self.assertEqual(SOLVERS[item['id'].split('-')[0]](item['prompt']), item['scorer']['expected'])
        path = ability.DATA / 'archive/mission-ops-1.0.2.json'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         'dbb1fcd4ece2e6d36055f5d6292065096f7136d1d6a668cafc4c72f7dd16e6ab')
        for item in ability.load('mission-ops',version='1.0.2')['items']:
            self.assertEqual(SOLVERS[item['id'].split('-')[0]](item['prompt']),item['scorer']['expected'])

    def test_control_items_are_fixed_by_id_and_unchanged(self):
        previous = {item['id']:item for item in ability.load('mission-ops',version='1.0.1')['items']}
        controls = [item for item in self.data['items'] if item['id'].startswith(('ledger','procedure'))]
        self.assertEqual(len(controls),16)
        for item in controls:
            self.assertIn(int(item['id'].rsplit('-',1)[1]),(1,2,3,4,7,8,9,10))
            self.assertEqual(item,previous[item['id']])

    def test_allocation_requires_combinations_not_greedy_benefit(self):
        for item in self.data['items']:
            if not item['id'].startswith('manifest'):
                continue
            data = embedded(item['prompt'],'Cargo data')
            totals = dict.fromkeys(data['limits'],0)
            value,count = 0,0
            for row in sorted(data['rows'],key=lambda row:(-row['benefit'],row['id'])):
                if (row['verified'] and count<data.get('choose',len(data['rows'])) and
                        all(totals[key]+row[key]<=limit for key,limit in data['limits'].items())):
                    for key in totals:totals[key]+=row[key]
                    value += row['benefit'];count += 1
            best = solve_allocation(item['prompt'])
            self.assertTrue(count != data.get('choose',count) or value<best.get('benefit',best.get('utility')))

    def test_schedule_direction_precedence_and_tie_rules_have_concrete_answers(self):
        payload = {'jobs':{key:{'duration':1,'release':0,'deadline':20} for key in 'AB'},
                   'setup':{'START':{'A':0,'B':0},'A':{'A':0,'B':5},'B':{'A':0,'B':0}},
                   'precedence':[], 'options':{'A':['A','B'],'B':['B','A']}}
        def solve(): return solve_schedule('Scheduling data: '+json.dumps(payload)+'\n')
        self.assertEqual(solve(),'B')
        payload['precedence'] = [['A','B']]
        self.assertEqual(solve(),'A')
        payload['precedence'] = []
        payload['setup']['A']['B'] = 0
        payload['options'] = {'A':['B','A'],'B':['A','B']}
        self.assertEqual(solve(),'B')

    def test_frames_use_one_snapshot_not_previous_updates(self):
        payload = {'initial':{'a':2,'b':3,'c':0,'d':0,'e':0,'f':0},'modulus':17,
                   'frames':[[{'target':'a','source':'b','a':1,'b':1,'c':0,'guard':'b','minimum':1},
                              {'target':'b','source':'a','a':1,'b':0,'c':0,'guard':'a','minimum':1}]]}
        prompt = 'Frame data: '+json.dumps(payload)+'\nexactly these keys: '+', '.join(
            '"'+key+'"' for key in (*payload['initial'],'applied','rejected'))+'. The first six'
        self.assertEqual(solve_frames(prompt),{'a':5,'b':2,'c':0,'d':0,'e':0,'f':0,'applied':2,'rejected':0})

    def test_schedule_cutover_is_inclusive_and_chosen_before_release_wait(self):
        data={'jobs':{'A':{'duration':1,'release':10,'deadline':100,'cutover':5},
                      'B':{'duration':5,'release':0,'deadline':100,'cutover':20}},
              'setup':{name:{'A':0,'B':0} for name in ('START','A','B')},
              'heated':{'START':{'A':30,'B':0},'A':{'A':0,'B':0},'B':{'A':20,'B':0}},
              'precedence':[],'options':{'A':['A','B'],'B':['B','A']}}
        # A then B: choose cold before waiting, finish 11 then 16.
        # B then A: B finishes exactly at cutover 5; heated setup gives 26.
        self.assertEqual(solve_schedule('Scheduling data: '+json.dumps(data)+'\n'),'A')
        del data['heated']
        self.assertEqual(solve_schedule('Scheduling data: '+json.dumps(data)+'\n'),'B')

    def test_arbitration_filters_guards_then_priority_then_list_order(self):
        def update(target,source,c,priority,guard='c',minimum=0):
            return {'target':target,'source':source,'a':1,'b':0,'c':c,
                    'priority':priority,'guard':guard,'minimum':minimum}
        data={'initial':{'a':2,'b':3,'c':0,'d':0,'e':0,'f':0},'modulus':17,'arbitration':True,
              'frames':[[update('a','b',0,2),update('a','a',4,1),update('a','b',8,1),
                         update('b','a',0,3),update('a','b',12,0,minimum=1)]]}
        prompt='Frame data: '+json.dumps(data)+'\nexactly these keys: '+', '.join(
            '"'+key+'"' for key in (*data['initial'],'applied','rejected'))+'. The first six'
        self.assertEqual(solve_frames(prompt),{'a':6,'b':2,'c':0,'d':0,'e':0,'f':0,'applied':2,'rejected':3})

    def test_allocation_obeys_exact_cardinality_and_third_resource(self):
        data={'rows':[{'id':name,'mass':1,'energy':1,'volume':volume,'benefit':benefit,'verified':True}
                      for name,volume,benefit in [('A',10,10),('B',1,9),('C',1,8),('D',1,7)]],
              'limits':{'mass':4,'energy':4,'volume':3},'choose':3}
        prompt='Cargo data: '+json.dumps(data)+'\nexactly these keys: '+', '.join(
            '"'+key+'" (value)' for key in ('chosen','benefit','mass','energy','volume'))
        self.assertEqual(solve_allocation(prompt),{'chosen':'B,C,D','benefit':24,'mass':3,'energy':3,'volume':3})

    def test_cutover_changes_selected_option_in_every_new_schedule(self):
        for item in self.data['items']:
            if not item['id'].startswith('gonogo'):continue
            data=embedded(item['prompt'],'Scheduling data')
            del data['heated']
            cold=solve_schedule('Scheduling data: '+json.dumps(data)+'\n')
            self.assertNotEqual(cold,item['scorer']['expected'])

    def test_allocation_ties_prefer_mass_then_energy_then_ids(self):
        payload = {'rows':[{'id':key,'mass':mass,'energy':energy,'benefit':3,'verified':True}
                           for key,mass,energy in [('A',2,2),('B',1,3),('C',1,2),('D',1,2)]],
                   'limits':{'mass':3,'energy':3}}
        prompt = 'Cargo data: '+json.dumps(payload)+'\nexactly these keys: '+', '.join(
            '"'+key+'" (value)' for key in ('chosen','benefit','mass','energy'))
        self.assertEqual(solve_allocation(prompt),{'chosen':'C','benefit':3,'mass':1,'energy':2})

    def test_wrong_cargo_cardinality_is_an_answer_error_not_a_hidden_format_rule(self):
        for item in self.data['items']:
            if item['id'].startswith('manifest'):
                changed = dict(item['scorer']['expected'])
                chosen_key = 'chosen' if item['scorer']['partition'] == 'practice' else 'selected'
                changed[chosen_key] = changed[chosen_key].split(',')[0]
                self.assertEqual(ability.score(item,json.dumps(changed))['outcome'],'wrong_answer')

    def test_v101_rules_change_answers_in_both_partitions(self):
        for partition in ('practice', 'heldout'):
            changed = Counter()
            for item in ability.load('mission-ops',version='1.0.1')['items']:
                if item['scorer']['partition'] != partition:
                    continue
                family = item['id'].split('-')[0]
                prompt, expected = item['prompt'], item['scorer']['expected']
                if family == 'ledger':
                    self.assertEqual(len(re.findall(r'^E\d+:', prompt, re.M)), 13)
                    self.assertEqual(prompt.count('% of the amount'), 3)
                elif family == 'gonogo':
                    self.assertEqual(prompt.count('calibration offset '), 4)  # three records plus instruction
                    raw = prompt.replace('Subtract the resolved calibration offset', 'Ignore calibration offset')
                    # The options encode corrected readings, so ignoring offset
                    # may select a distractor or leave no matching option.
                    try:
                        changed[family] += solve_gonogo(raw) != expected
                    except AssertionError:
                        changed[family] += 1
                elif family == 'replay':
                    events = json.loads(re.search(r'Events \(listed in no particular order\): (\[.*\])\n', prompt).group(1))
                    self.assertEqual(len(events), 20)
                    self.assertEqual(sum('requires' in row for row in events), 10)
                    without_guards = [{k:v for k,v in event.items() if k != 'requires'} for event in events]
                    raw = prompt.replace(json.dumps(events, separators=(',', ':')), json.dumps(without_guards, separators=(',', ':')))
                    changed[family] += solve_replay(raw) != expected
                elif family == 'manifest':
                    rows = json.loads(prompt.split('\n', 1)[0].split(': ', 1)[1])
                    self.assertEqual(len(rows), 24)
                    raw = re.sub(r'net quantity \((\w+) minus \w+\)', r'\1', prompt)
                    changed[family] += solve_manifest(raw) != expected
                else:
                    raw = re.sub(r'Adjustments: .*?\.\nEnabled loops: .*?\.\n', '', prompt)
                    changed[family] += solve_procedure(raw) != expected
            self.assertEqual(changed['gonogo'], 6)
            self.assertEqual(changed['manifest'], 6)
            self.assertGreaterEqual(changed['replay'], 4)
            self.assertGreaterEqual(changed['procedure'], 3)

    def test_families_are_balanced_and_fit_the_campaign_limit(self):
        self.assertEqual(self.data['version'], '1.0.3')
        self.assertEqual(len(self.data['items']), 40)
        counts = Counter((item['id'].split('-')[0], item['scorer']['partition']) for item in self.data['items'])
        self.assertEqual(set(counts.values()), {4})
        self.assertEqual(len(counts), 10)
        choices = Counter(item['scorer']['expected'] for item in self.data['items']
                          if item['scorer']['kind'] == 'choice')
        self.assertLessEqual(max(choices.values()) - min(choices.values()), 1)

    def test_hard_parts_are_present_in_every_partition(self):
        for partition in ('practice', 'heldout'):
            items = [item for item in self.data['items'] if item['scorer']['partition'] == partition]
            ledger = [item['prompt'] for item in items if item['id'].startswith('ledger')]
            self.assertTrue(all('CANCELLED' in p and 'Correction:' in p for p in ledger))
            procedures = [item['scorer']['expected']['steps'] for item in items if item['id'].startswith('procedure')]
            self.assertEqual(Counter(len(steps) for steps in procedures), {4: 1, 6: 1, 7: 1, 8: 1})
            for item in items:
                if item['id'].startswith('manifest'):
                    payload = embedded(item['prompt'], 'Cargo data')
                    self.assertEqual(len(payload['rows']), 8)
                    self.assertEqual(sum(row['verified'] for row in payload['rows']), 6)
                    self.assertEqual(payload['choose'],3)
                    self.assertEqual(set(payload['limits']),{'mass','energy','volume'})
                    self.assertEqual(len(list(itertools.combinations([row for row in payload['rows'] if row['verified']],3))),20)
                if item['id'].startswith('replay'):
                    payload = embedded(item['prompt'], 'Frame data')
                    self.assertEqual(len(payload['frames']), 4)
                    self.assertEqual(set(map(len,payload['frames'])), {3})
                    self.assertTrue(payload['arbitration'])

    def test_practice_and_heldout_share_no_vocabulary(self):
        def words(partition):
            return {word for item in self.data['items'] if item['scorer']['partition'] == partition
                    for word in re.findall(r'[a-z]+_[a-z0-9_]+', item['prompt'])}
        self.assertFalse(words('practice') & words('heldout'))
        sites = {partition: {item['prompt'].split(' ', 1)[0] for item in self.data['items']
                             if item['scorer']['partition'] == partition and not item['id'].startswith(('gonogo', 'procedure'))}
                 for partition in ('practice', 'heldout')}
        self.assertEqual(sites, {'practice': {'Kestrel'}, 'heldout': {'Tycho'}})

    def test_validator_rejects_unstated_keys_and_unbalanced_families(self):
        missing_key = copy.deepcopy(self.data)
        replay = next(item for item in missing_key['items'] if item['id'] == 'replay-01')
        replay['prompt'] = replay['prompt'].replace('"applied"', 'applied')
        with self.assertRaisesRegex(ValueError, 'name every output key'):
            ability.validate(missing_key)
        moved = copy.deepcopy(self.data)
        next(item for item in moved['items'] if item['id'] == 'ledger-01')['scorer']['partition'] = 'heldout'
        with self.assertRaisesRegex(ValueError, 'family or partition'):
            ability.validate(moved)
        unstated = copy.deepcopy(self.data)
        procedure = next(item for item in unstated['items'] if item['id'] == 'procedure-01')
        procedure['prompt'] = procedure['prompt'].replace('"name" and "arguments"', 'a name and arguments')
        with self.assertRaisesRegex(ValueError, 'state the step shape'):
            ability.validate(unstated)


if __name__ == '__main__':
    unittest.main()

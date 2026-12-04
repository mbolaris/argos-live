"""Mission-budget references are re-derived from prompt data by exact methods."""
from collections import Counter
from fractions import Fraction as F
from itertools import permutations,product
from pathlib import Path
import copy,json,sys,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
from argoslive import ability,budgeted

def payload(item):
    return json.loads(item['prompt'].split('Task data: ',1)[1].split('\n',1)[0])

def sampling(data):
    likelihoods=[]
    for red,blue in (data['first_bay'],data['second_bay']):
        total=F(0);n=red+blue
        for draws in permutations(range(n),3):
            colors=[int(label<red) for label in draws]
            if colors[:2]==[1,1]:colors=colors[:2]
            if colors[1]:total+=F(1,sum(colors))
        likelihoods.append(total/(n*(n-1)*(n-2)))
    a,b=(weight*value for weight,value in zip(data['prior_weights'],likelihoods))
    return a/(a+b)

def fuel(data):
    probabilities=[[F(v,sum(row)) for v in row] for row in data['transition_weights']]
    a,b=1-probabilities[0][0],-probabilities[0][1]
    c,d=-probabilities[1][0],1-probabilities[1][1]
    s,t=probabilities[0][2],probabilities[1][2]
    h=[(s*d-b*t)/(a*d-b*c),(a*t-c*s)/(a*d-b*c)]
    q=[[probabilities[i][j]*h[j]/h[i] for j in range(2)] for i in range(2)]
    a,b,c,d=1-q[0][0],-q[0][1],-q[1][0],1-q[1][1]
    ca,cb=data['fuel_per_transition']
    return (ca*d-b*cb)/(a*d-b*c)

def causal(data):
    priors=list(map(F,data['priors']));nodes=data['nodes']
    def evaluate(bits,forced):
        x,y,z,w=bits
        a=forced.get(nodes[0],x^y);b=forced.get(nodes[1],y^z)
        c=forced.get(nodes[2],(a&z)^w);d=forced.get(nodes[3],(b|a)^w)
        return dict(zip(nodes,(a,b,c,d)))
    total=event=F(0)
    for bits in product((0,1),repeat=4):
        probability=F(1)
        for bit,p in zip(bits,priors):probability*=p if bit else 1-p
        original=evaluate(bits,{})
        if not all(original[key]==value for key,value in data['observed'].items()):continue
        total+=probability
        if evaluate(bits,data['forced'])[data['target']]:event+=probability
    return event/total

def knowledge(data):
    original={tuple(row) for row in data['possible_pairs']}
    first={w for w in original if all(sum(t[1]==v[1] for t in original)>1
        for v in original if v[0]==w[0])}
    second={w for w in first if sum(v[1]==w[1] for v in first)==1}
    third={w for w in second if sum(v[0]==w[0] for v in second)==1}
    fourth={w for w in third if all(sum(t[0]==v[0] for t in original)>1
        for v in original if v[1]==w[1])}
    return F(len(fourth))

def channels(data):
    ports=data['ports'];fixed=data['fixed']
    edges=[(ports.index(a),ports.index(b)) for a,b in data['edges']]
    count=0
    for colors in product(range(3),repeat=len(ports)):
        if any(colors[ports.index(port)]!=data['channels'].index(color) for port,color in fixed.items()):continue
        if all(colors[a]!=colors[b] for a,b in edges):count+=1
    return F(count)

def depth(data):
    n=data['relays'];total=event=0
    for mapping in product(range(n),repeat=n):
        if sum(mapping[i]==i for i in range(n))!=data['fixed_points']:continue
        valid=True
        for start in range(n):
            seen={};node=start
            while node not in seen:
                seen[node]=len(seen);node=mapping[node]
            if seen[node]>2 or len(seen)-seen[node] not in (1,2):valid=False;break
        if valid:
            total+=1;event+=len(set(mapping))==data['image_size']
    return F(event,total)

SOLVERS={'sampling':sampling,'fuel':fuel,'causal':causal,'knowledge':knowledge,'channels':channels,'depth':depth}

class MissionBudgetTests(unittest.TestCase):
    def setUp(self):self.data=ability.load('mission-budget')

    def test_all_references_follow_from_prompt_data(self):
        for version in ('1.0.0', '1.0.1'):
            for item in ability.load('mission-budget', version=version)['items']:
                with self.subTest(version=version,item=item['id']):
                    expected=item['scorer']['expected'];keys=list(expected)
                    self.assertEqual(SOLVERS[item['id'].split('-')[0]](payload(item)),
                        F(expected[keys[0]],expected[keys[1]]))

    def test_fixed_contract_and_balanced_partitions(self):
        expected_counts={'1.0.0':(24,2,2),'1.0.1':(30,3,2)}
        for version,(total,practice_per_family,heldout_per_family) in expected_counts.items():
            data=ability.load('mission-budget',version=version)
            self.assertEqual(len(data['items']),total)
            self.assertEqual(data['budget_contract'],budgeted.contract_for_version(version))
            counts=Counter((item['id'].split('-')[0],item['scorer']['partition']) for item in data['items'])
            self.assertEqual(len(counts),12)
            self.assertEqual({key:value for key,value in counts.items() if key[1]=='practice'},
                {(family,'practice'):practice_per_family for family in SOLVERS})
            self.assertEqual({key:value for key,value in counts.items() if key[1]=='heldout'},
                {(family,'heldout'):heldout_per_family for family in SOLVERS})
            for item in data['items']:
                keys=set(item['scorer']['expected'])
                self.assertEqual(keys,{'numerator','denominator'} if item['scorer']['partition']=='practice' else {'upper','lower'})
                self.assertIn('4096',item['prompt'])

    def test_expanded_version_retains_the_complete_original_form(self):
        original=ability.load('mission-budget',version='1.0.0')
        expanded=ability.load('mission-budget',version='1.0.1')
        current={item['id']:item for item in expanded['items']}
        for item in original['items']:
            self.assertEqual(current[item['id']],item)
        self.assertEqual({item['id'] for item in expanded['items']}-
                         {item['id'] for item in original['items']},
                         {family+'-05' for family in SOLVERS})

    def test_validator_rejects_changed_budget_partition_or_unstated_keys(self):
        for edit in ('budget','partition','key'):
            data=copy.deepcopy(self.data)
            if edit=='budget':data['budget_contract']['output_tokens']=8192
            elif edit=='partition':data['items'][0]['scorer']['partition']='heldout'
            else:data['items'][0]['prompt']=data['items'][0]['prompt'].replace('"numerator"','numerator')
            with self.subTest(edit=edit),self.assertRaises(ValueError):ability.validate(data)

    def test_fresh_relay_parameters_and_channel_graphs(self):
        for item in self.data['items']:
            data=payload(item)
            if item['id'].startswith('depth'):
                self.assertNotIn((data['relays'],data['fixed_points'],data['image_size']),((5,1,3),(6,2,4)))
            if item['id'].startswith('channels'):
                self.assertEqual(len(data['ports']),len(set(data['ports'])))
                self.assertEqual(len(data['edges']),len(set(tuple(sorted(row)) for row in data['edges'])))

if __name__=='__main__':unittest.main()

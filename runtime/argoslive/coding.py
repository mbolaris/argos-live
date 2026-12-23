"""Original coding tasks scored by running the answer inside the code sandbox.

The sandbox receives the submitted source and the test inputs. Expected values
stay on the host, so a submission cannot read or forge them. There is no fallback:
without the sandbox the suite does not run, and a submission is never executed
by this process.
"""
import ast
import json
from pathlib import Path
import re
import warnings

from . import ability, code_sandbox

DATA = Path(__file__).with_name('data') / 'coding' / 'coding.json'
SUITE = 'coding'
CATEGORIES = ('implement', 'repair', 'parse', 'plan')
ITEMS = 16
SUBMISSION_LIMIT = 12288
CASES_LIMIT = 8192
TIMEOUT = 5.0
NAME = r'[a-z][a-z0-9_]{0,63}'

HARNESS = '''import io, json, os, sys
job = json.loads(%s)
sys.stdout = sys.stderr = io.StringIO()
rows = []
try:
    space = {'__name__': 'submission'}
    exec(compile(job['source'], 'submission', 'exec'), space)
    function = space[job['function']]
except BaseException as error:
    rows = None
else:
    for arguments in job['cases']:
        try:
            value = function(*arguments)
            json.dumps(value, allow_nan=False)
            rows.append({'value': value})
        except BaseException as error:
            rows.append({'error': True})
os.write(1, ('\\n' + json.dumps({'rows': rows}) + '\\n').encode())
'''


def submission(response, function):
    """Return the Python source of a reply, or raise ValueError when it has none."""
    text = response.strip()
    if '```' in text:
        blocks = re.findall(r'^```[^\n`]*\n(.*?)^```', text + '\n', re.S | re.M)
        if len(blocks) != 1 or text.count('```') != 2:
            raise ValueError('Expected one code block')
        text = blocks[0]
    if not text.strip() or len(text.encode('utf-8')) > SUBMISSION_LIMIT:
        raise ValueError('Expected a bounded Python function')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        tree = ast.parse(text)
    if not any(isinstance(node, ast.FunctionDef) and node.name == function for node in tree.body):
        raise ValueError('The requested function is missing')
    return text


def program(source, function, cases):
    """Build the sandboxed program. It contains inputs and never expected values."""
    job = {'source': source, 'function': function, 'cases': [case['args'] for case in cases]}
    return HARNESS % repr(json.dumps(job, ensure_ascii=False))


def same(value, expected):
    """Compare JSON values without treating true as 1 or 1.0 as 1."""
    return ability.shape(value, expected) and value == expected


def execute(source, function, cases):
    """Run one submission. Returns (cases passed, reason for a failure or None)."""
    outcome = code_sandbox.run(program(source, function, cases), timeout=TIMEOUT)
    if outcome['state'] == 'timeout':
        return 0, 'timeout'
    try:
        rows = json.loads(outcome['stdout'].strip().splitlines()[-1])['rows']
    except (ValueError, IndexError, KeyError, TypeError, RecursionError):
        # A broken sandbox must not look like a wrong answer.
        if not code_sandbox.available():
            raise code_sandbox.Unavailable('Code sandbox stopped working') from None
        return 0, 'crashed'
    if not isinstance(rows, list) or len(rows) != len(cases):
        return 0, 'crashed'
    passed = sum(isinstance(row, dict) and set(row) == {'value'} and same(row['value'], case['expected'])
                 for row, case in zip(rows, cases))
    return passed, None if passed == len(cases) else 'failed-cases'


def score(item, response):
    result = {'item_id': item['id'], 'score': 0, 'outcome': 'format_error',
              'format_valid': False, 'tool_execution_verified': False}
    rule = item['scorer']
    if not isinstance(response, str):
        return result
    try:
        source = submission(response, rule['function'])
    except (ValueError, SyntaxError, RecursionError, MemoryError):
        return result
    passed, reason = execute(source, rule['function'], rule['cases'])
    result.update(score=int(reason is None), format_valid=True,
                  outcome='pass' if reason is None else 'wrong_answer',
                  cases_passed=passed, cases_total=len(rule['cases']))
    if reason is not None:
        result['failure_reason'] = reason
    return result


def validate(data):
    """Check the static contract. The tests execute the reference answers."""
    if (not isinstance(data, dict) or data.get('schema') != 'argos-coding-suite/1'
            or data.get('suite') != SUITE or not isinstance(data.get('version'), str)
            or not re.fullmatch(r'\d+\.\d+\.\d+', data['version'])
            or data.get('license') != 'MIT' or data.get('source') != 'original-argos-live'
            or data.get('calibration_status') != 'uncalibrated' or data.get('omitted_categories') != []
            or not isinstance(data.get('items'), list) or len(data['items']) != ITEMS):
        raise ValueError('Invalid coding suite')
    seen, functions, balance = set(), set(), {}
    for item in data['items']:
        rule = item.get('scorer') if isinstance(item, dict) else None
        if (not isinstance(rule, dict) or item.get('category') not in CATEGORIES
                or not re.fullmatch(item['category'] + r'-\d{2}', item.get('id', '')) or item['id'] in seen
                or not isinstance(item.get('prompt'), str) or not 1 <= len(item['prompt']) <= 4096
                or rule.get('kind') != 'code' or rule.get('partition') not in ('practice', 'heldout')
                or not isinstance(rule.get('function'), str) or not re.fullmatch(NAME, rule['function'])
                or rule['function'] in functions or not isinstance(rule.get('cases'), list)
                or not 5 <= len(rule['cases']) <= 16
                or len(json.dumps(rule['cases']).encode('utf-8')) > CASES_LIMIT):
            raise ValueError('Invalid coding item')
        for case in rule['cases']:
            if not isinstance(case, dict) or set(case) != {'args', 'expected'} or not isinstance(case['args'], list):
                raise ValueError('Invalid coding case')
        for field in ('reference', 'wrong'):
            submission(item[field], rule['function'])
        try:
            submission(item['malformed'], rule['function'])
        except (ValueError, SyntaxError):
            pass
        else:
            raise ValueError('Malformed fixture is readable code')
        seen.add(item['id'])
        functions.add(rule['function'])
        key = (item['category'], rule['partition'])
        balance[key] = balance.get(key, 0) + 1
    if len(balance) != len(CATEGORIES) * 2 or set(balance.values()) != {ITEMS // (len(CATEGORIES) * 2)}:
        raise ValueError('Coding categories must be balanced across partitions')
    return data


def load():
    raw = DATA.read_bytes()
    if len(raw) > 1024 * 1024:
        raise ValueError('Coding suite exceeds metadata limit')
    return validate(ability.decode(raw))

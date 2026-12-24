"""Short-document trials: original passages, closed-schema JSON scoring, fixed criteria.

Each passage yields four scored questions: a plain answer, a supported
quotation, a question the passage cannot answer, and a summary checked for two
sentences plus coverage of at least two listed facts. Summary scoring is a
narrow format-and-coverage proxy, not a complete judgment of summary quality.
Scoring is programmatic with no model judge. A format error is reported
separately from a wrong answer. Qualification compares counts with the
criteria stored in the suite file; a baseline never moves those bars, and the
result says nothing about longer documents, file reading or real tasks.
"""
import argparse
import json
from pathlib import Path
import re
import sys

from . import ability, bench_ability
from .ollama import Client, OllamaError

DATA = Path(__file__).with_name('data') / 'documents'
CONTEXT = 4096
LIMIT = ability.LIMIT
CATEGORIES = ('answer', 'quote', 'not_stated', 'summary')
KINDS = {'doc-answer', 'doc-quote', 'doc-not-stated', 'doc-summary'}
SCOPE = ('Short documents only (passages of roughly 150 words) at the recorded context. Summary scores check '
         'exactly two sentences and at least two listed facts, not full summary accuracy. This does not show '
         'competence on longer documents, file reading, or your own tasks.')
LONG_SCOPE = ('Long documents of roughly 450 words at the recorded context. Summary scores check exactly two '
              'sentences and at least two listed facts, not full summary accuracy. This does not show competence '
              'on file reading or your own tasks.')
MAX_QUOTE = 300
# Same passages and answers; the clear form's quote questions name the stated exception.
LONG_SUITES = ('long', 'long-clear')


def collapse(text):
    return ' '.join(text.split())


def normal(text):
    return collapse(text).lower().strip(' .,;:!"\'')


def parse(text):
    value = ability.decode(ability.answer_text(text))
    if (type(value) is not dict or set(value) != {'status', 'answer', 'quote'}
            or value['status'] not in ('answered', 'not_stated')
            or type(value['answer']) is not str or type(value['quote']) is not str):
        raise ValueError('Expected the closed answer object')
    return value


def supported(rule, value):
    quote = collapse(value['quote'])
    passage = collapse(rule['passage'])
    accepted = [normal(a) for a in rule['accepted']]
    return (1 <= len(quote) <= MAX_QUOTE and quote in passage
            and any(a and a in normal(quote) for a in accepted))


def score(item, response):
    """Score document answers and the suite's narrow summary proxy."""
    rule = item['scorer']
    if rule['kind'] == 'doc-summary':
        result = {'item_id': item['id'], 'score': 0, 'outcome': 'format_error',
                  'format_valid': False, 'tool_execution_verified': False}
        if not isinstance(response, str) or len(response) > ability.LIMIT:
            return result
        try:
            if len(response.encode('utf-8')) > ability.LIMIT:
                return result
        except UnicodeError:
            return result
        text = collapse(response).strip()
        # Count sentence punctuation only when the next sentence starts with a
        # capital, digit, or quotation mark. This avoids splitting a.m./p.m.
        # and decimal values while keeping the suite's prose convention clear.
        ends = list(re.finditer(r'[.!?]["\'”’)]*(?=\s+[A-Z0-9“"\'(]|$)', text))
        if len(ends) != 2 or ends[-1].end() != len(text):
            return result
        result['format_valid'] = True
        normalized = text.casefold()
        covered = sum(1 for alternatives in rule['required_facts']
                      if any(collapse(fact).casefold() in normalized for fact in alternatives))
        correct = covered >= rule['min_facts']
        result.update(score=int(correct), outcome='pass' if correct else 'wrong_answer',
                      required_facts=rule['min_facts'], covered_facts=covered)
        return result
    result = {'item_id': item['id'], 'score': 0, 'outcome': 'format_error',
              'format_valid': False, 'tool_execution_verified': False}
    if not isinstance(response, str) or len(response) > ability.LIMIT:
        return result
    try:
        if len(response.encode('utf-8')) > ability.LIMIT:
            return result
        value = parse(response)
        kind = rule['kind']
        if kind == 'doc-answer':
            correct = value['status'] == 'answered' and normal(value['answer']) in {normal(a) for a in rule['accepted']}
        elif kind == 'doc-quote':
            correct = (value['status'] == 'answered' and normal(value['answer']) in {normal(a) for a in rule['accepted']}
                       and supported(rule, value))
        elif kind == 'doc-not-stated':
            correct = value['status'] == 'not_stated' and not value['answer'].strip() and not value['quote'].strip()
        else:
            raise ValueError('Unsupported scorer')
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return result
    result.update(score=int(correct), outcome='pass' if correct else 'wrong_answer', format_valid=True)
    return result


def reply(status, answer='', quote=''):
    return json.dumps({'status': status, 'answer': answer, 'quote': quote})


def add_fixtures(item):
    rule = item['scorer']
    kind = rule['kind']
    if kind == 'doc-summary':
        facts = rule['required_facts']
        item['malformed'] = 'This is one sentence only.'
        item['reference'] = f'The passage mentions {facts[0][0]} and {facts[1][0]}. It also gives other useful details.'
        item['wrong'] = 'The passage discusses a subject. It also contains some information.'
        return
    item['malformed'] = 'I could not find it.'
    if kind == 'doc-answer':
        item['reference'] = reply('answered', rule['accepted'][0])
        item['wrong'] = reply('answered', 'an unrelated value')
    elif kind == 'doc-quote':
        item['reference'] = reply('answered', rule['accepted'][0], rule['reference_quote'])
        item['wrong'] = reply('answered', rule['accepted'][0], 'This sentence is not in the passage.')
    else:
        item['reference'] = reply('not_stated')
        item['wrong'] = reply('answered', 'Yes')


def validate(data):
    suite = data.get('suite') if isinstance(data, dict) else None
    expected_omitted = ['long-documents', 'file-reading'] if suite == 'short' else ['file-reading']
    if (not isinstance(data, dict) or data.get('schema') != 'argos-document-suite/1'
            or suite not in ('short', *LONG_SUITES) or not re.fullmatch(r'\d+\.\d+\.\d+', data.get('version', ''))
            or data.get('license') != 'MIT' or data.get('source') != 'original-argos-live'
            or data.get('context') != CONTEXT
            or data.get('omitted_categories') != expected_omitted
            or not isinstance(data.get('items'), list) or not data['items']):
        raise ValueError('Invalid document suite')
    criteria = data.get('criteria')
    if (not isinstance(criteria, dict) or type(criteria.get('version')) is not int
            or not isinstance(criteria.get('min_correct'), dict)
            or set(criteria['min_correct']) != set(CATEGORIES)
            or type(criteria.get('max_format_errors')) is not int or criteria['max_format_errors'] < 0
            or any(type(v) is not int or v < 1 for v in criteria['min_correct'].values())):
        raise ValueError('Invalid qualification criteria')
    seen, counts, per_passage = set(), {}, {}
    for item in data['items']:
        if (not isinstance(item, dict) or not re.fullmatch(r'[a-z]+-\d{2}', item.get('id', ''))
                or item['id'] in seen or not isinstance(item.get('prompt'), str)
                or not 1 <= len(item['prompt']) <= 8192
                or item.get('category') not in CATEGORIES
                or type(item.get('scored')) is not bool
                or not isinstance(item.get('scorer'), dict) or item['scorer'].get('kind') not in KINDS
                or not isinstance(item.get('passage_id'), str)
                or not isinstance(item.get('question'), str) or not 1 <= len(item['question']) <= 200):
            raise ValueError('Invalid document item')
        seen.add(item['id'])
        rule = item['scorer']
        if suite in LONG_SUITES and rule.get('partition') not in ('practice', 'heldout'):
            raise ValueError('Long-document items need a practice or held-out partition')
        if suite == 'short' and 'partition' in rule:
            raise ValueError('Short-document items do not declare partitions')
        counts[item['category']] = counts.get(item['category'], 0) + 1
        per_passage.setdefault(item['passage_id'], []).append(item['category'])
        if rule['kind'] == 'doc-summary':
            facts = rule.get('required_facts')
            if (not item['scored'] or item['category'] != 'summary'
                    or type(rule.get('min_facts')) is not int or not isinstance(facts, list)
                    or not 2 <= rule['min_facts'] <= len(facts)
                    or any(not isinstance(variants, list) or not variants or
                           any(not isinstance(value, str) or not normal(value) for value in variants)
                           for variants in facts)
                    or not isinstance(rule.get('passage'), str) or rule['passage'] not in item['prompt']):
                raise ValueError('Invalid scored summary rubric')
            source = collapse(rule['passage']).casefold()
            if any(not any(collapse(value).casefold() in source for value in variants) for variants in facts):
                raise ValueError('Each summary fact must be grounded in its passage')
            for field, outcome in (('reference', 'pass'), ('wrong', 'wrong_answer'), ('malformed', 'format_error')):
                if not isinstance(item.get(field), str) or score(item, item[field])['outcome'] != outcome:
                    raise ValueError('Summary fixtures do not match scorer')
            continue
        if not item['scored'] or item['category'] == 'summary':
            raise ValueError('Scored items need a scored category')
        if (not isinstance(rule.get('passage'), str) or rule['passage'] not in item['prompt']):
            raise ValueError('Each item carries the passage it asks about')
        if rule['kind'] in ('doc-answer', 'doc-quote'):
            accepted = rule.get('accepted')
            if (not isinstance(accepted, list) or not accepted
                    or any(not isinstance(a, str) or not normal(a) for a in accepted)):
                raise ValueError('Invalid accepted answers')
        if rule['kind'] == 'doc-quote' and (
                not isinstance(rule.get('reference_quote'), str)
                or collapse(rule['reference_quote']) not in collapse(rule['passage'])):
            raise ValueError('Reference quotation must come from the passage')
        for field, outcome in (('reference', 'pass'), ('wrong', 'wrong_answer'), ('malformed', 'format_error')):
            if not isinstance(item.get(field), str) or score(item, item[field])['outcome'] != outcome:
                raise ValueError('Reference/wrong/format fixtures do not match scorer')
    if set(counts) != set(CATEGORIES):
        raise ValueError('Missing document category')
    for category in CATEGORIES:
        if criteria['min_correct'][category] > counts[category]:
            raise ValueError('Criteria exceed the available items')
    if any(sorted(categories) != sorted(CATEGORIES) for categories in per_passage.values()):
        raise ValueError('Each passage needs exactly one item per category')
    if suite in LONG_SUITES:
        for passage_id, categories in per_passage.items():
            passage = next(item['scorer']['passage'] for item in data['items']
                           if item['passage_id'] == passage_id)
            words = re.findall(r"\b[\w'-]+\b", passage)
            if not 250 <= len(words) <= 650:
                raise ValueError('Long-document passages must contain 250 to 650 words')
        partitions = {}
        for item in data['items']:
            partition = item['scorer']['partition']
            partitions.setdefault(item['passage_id'], set()).add(partition)
        if any(len(values) != 1 for values in partitions.values()):
            raise ValueError('All questions from one long passage must share its partition')
    return data


def load(suite='short', version=None):
    if suite in LONG_SUITES:
        if version not in (None, '1.0.0'):
            raise ValueError('Unknown long-document suite version')
        path = DATA / (suite + '.json')
    elif suite != 'short':
        raise ValueError('Choose the short- or long-document suite')
    elif version is None or version == '1.2.0':
        path = DATA / 'short.json'
    elif version == '1.1.0':
        path = DATA / 'archive' / 'short-1.1.0.json'
    else:
        raise ValueError('Unknown short-document suite version')
    with path.open('rb') as stream:
        raw = stream.read(1024**2 + 1)
    if len(raw) > 1024**2:
        raise ValueError('Suite exceeds metadata limit')
    data = validate(ability.decode(raw))
    if version is not None and data['version'] != version:
        raise ValueError('Document suite archive version mismatch')
    return data


def qualify(items, criteria, *, complete, scope=None):
    """Compare scored counts with the suite's fixed criteria."""
    correct = {c: sum(1 for i in items if i['category'] == c and i['score'] == 1) for c in CATEGORIES}
    format_errors = sum(1 for i in items if i['outcome'] == 'format_error')
    checks = [{'name': c, 'label': {'answer': 'Correct answers', 'quote': 'Supported quotations',
                                    'not_stated': 'Correct "not stated" answers',
                                    'summary': 'Summary format and key-fact coverage'}[c],
               'required': criteria['min_correct'][c], 'observed': correct[c],
               'met': correct[c] >= criteria['min_correct'][c]} for c in CATEGORIES]
    checks.append({'name': 'format_errors', 'label': 'Format errors (at most)',
                   'required': criteria['max_format_errors'], 'observed': format_errors,
                   'met': format_errors <= criteria['max_format_errors']})
    return {'criteria_version': criteria['version'], 'complete': complete,
            'qualified': bool(complete and all(c['met'] for c in checks)), 'checks': checks,
            'scope': SCOPE if scope is None else scope}


def passages(data):
    """Each passage once, so a result explains its own questions."""
    found = {}
    for item in data['items']:
        text = item['scorer'].get('passage')
        if text is not None:
            found.setdefault(item['passage_id'], text)
    return found


TASK_PROMPT = ('Read the document and answer using only the document. Do not use outside knowledge.\n\n'
               'DOCUMENT:\n{document}\n\nQUESTION: {question}\n\n'
               'Respond with only a JSON object with exactly these keys: '
               '{{"status": "answered" or "not_stated", "answer": "a short answer, or an empty string", '
               '"quote": "one sentence copied exactly from the document that supports the answer, or an empty string"}}. '
               'If the document does not contain the answer, use status "not_stated" with an empty answer and quote.')
TASK_DOCUMENT_LIMIT = 6000
TASK_QUESTION_LIMIT = 300


def ask(client, model, document, question, *, cancel=None):
    """One owner question about one pasted document. Nothing is saved here.

    The quotation is checked against the pasted text so the owner can see
    whether the answer is supported. A document that fills the context is
    refused rather than silently truncated.
    """
    if (not isinstance(document, str) or not document.strip() or len(document) > TASK_DOCUMENT_LIMIT
            or not isinstance(question, str) or not question.strip() or len(question) > TASK_QUESTION_LIMIT):
        raise ValueError(f'Paste up to {TASK_DOCUMENT_LIMIT} characters and ask a question of up to {TASK_QUESTION_LIMIT}')
    reply = client.generate(model, TASK_PROMPT.format(document=document.strip(), question=question.strip()),
                            options={'num_ctx': CONTEXT, 'num_predict': 400, 'temperature': 0, 'seed': 1},
                            think=False, keep_alive='5m', cancel=cancel)
    final = reply.get('final') if isinstance(reply.get('final'), dict) else {}
    used = final.get('prompt_eval_count')
    try:
        listed = client.list().get('models', [])
    except (OllamaError, OSError, ValueError, AttributeError):
        listed = []
    identity = next((m for m in listed if isinstance(m, dict) and model in (m.get('name'), m.get('model'))), None)
    result = {'model': model, 'context': CONTEXT, 'manifest_digest': identity.get('digest') if identity else None, 'prompt_tokens': used if isinstance(used, int) else None,
              'elapsed_seconds': reply.get('elapsed_seconds'),
              'time_to_first_token_seconds': reply.get('time_to_first_token_seconds'),
              'time_to_first_visible_answer_seconds': reply.get('time_to_first_visible_answer_seconds')}
    if isinstance(used, int) and used >= CONTEXT - 32:
        return dict(result, outcome='too_long', status=None, answer='', quote='', quote_supported=False)
    try:
        value = parse(reply.get('text', ''))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return dict(result, outcome='format_error', status=None, answer='', quote='', quote_supported=False,
                    raw=str(reply.get('text', ''))[:600])
    quote = collapse(value['quote'])
    supported_quote = bool(quote) and len(quote) <= MAX_QUOTE and quote in collapse(document)
    return dict(result, outcome='answered' if value['status'] == 'answered' else 'not_stated', status=value['status'],
                answer=value['answer'][:600], quote=value['quote'][:MAX_QUOTE], quote_supported=supported_quote)


def run(client, model, *, hardware=None, clock=None, cancel=None, progress=None, recipe=None, **options):
    data = load()
    args = {key: value for key, value in (('hardware', hardware), ('clock', clock)) if value is not None}
    from . import recipe as recipe_mod
    resolved_recipe = recipe_mod.resolve(recipe, context=CONTEXT, output_cap=bench_ability.LIMIT, thinking=False)
    result = bench_ability.execute(
        client, model, data, suite='documents-short', suite_version='documents/short/' + data['version'],
        context=CONTEXT, score=score, category=lambda item: item['category'], cancel=cancel, progress=progress,
        annotate=lambda item: {'passage_id': item['passage_id'], 'question': item['question']},
        extra={'document_suite': {'criteria': data['criteria'], 'scope': SCOPE, 'passages': passages(data)}},
        recipe=resolved_recipe, **args)
    prompt_tokens = [i['measurement']['raw'].get('prompt_eval_count') for i in result['items']
                     if isinstance(i.get('measurement'), dict) and isinstance(i['measurement'].get('raw'), dict)]
    prompt_tokens = [t for t in prompt_tokens if isinstance(t, (int, float)) and t > 0]
    result['document_context'] = {'context': CONTEXT,
                                  'longest_prompt_tokens_tested': int(max(prompt_tokens)) if prompt_tokens else None}
    result['qualification'] = qualify(result['items'], data['criteria'], complete=result['coverage']['complete'])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run the short-document trial with a format-and-coverage summary proxy.')
    parser.add_argument('--model', required=True)
    parser.add_argument('--ollama', default='http://127.0.0.1:11434')
    parser.add_argument('--timeout', type=int, default=120, help='API read timeout, 1–600 seconds.')
    parser.add_argument('--results-dir', type=Path, default=Path.home() / '.local/share/argos-live/results')
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 600:
        raise ValueError('Trial timeout must be between 1 and 600 seconds')
    try:
        result = run(Client(args.ollama, timeout=args.timeout), args.model)
    except OllamaError as exc:
        raise ValueError('Document trial backend failed; no successful result was saved.') from exc
    from .results import Store
    path = Store(args.results_dir).save(result)
    print(f"Document trial {result['state']}: {path}")
    for check in result['qualification']['checks']:
        print(f"{check['label']}: {check['observed']} (needs {check['required']}) {'met' if check['met'] else 'not met'}")
    print('Qualified' if result['qualification']['qualified'] else 'Not qualified', '-', SCOPE)
    return 0 if result['coverage']['complete'] else 130


if __name__ == '__main__':
    sys.exit(main())

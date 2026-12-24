"""A second reading of document answers: did the reply hold the right information?

The suite's own score asks for exact wording and exact JSON fields. This one asks
only whether the needed fact is there, so extra words such as a year do not hide a
correct answer. It never replaces the strict score, and keep decisions, campaigns
and qualification do not use it. Rules are fixed text checks with no model judge.
They can still misread an unusual paraphrase, so treat the count as a guide.
"""
import re

from . import ability, doc_trial

VERSION = 1
NOTE = ('Counts replies that hold the right information even when the wording or format is not exact. '
        'It is a guide beside the strict score and never decides whether a change is kept.')
MAX_ANSWER = 400      # Longer replies could pass by listing everything in the passage.
MAX_SUMMARY = 1500
WORD = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*")
MONTHS = 'january|february|march|april|may|june|july|august|september|october|november|december'
DATE = re.compile(r'\b(\d{1,2}) (' + MONTHS + r')\b')
NEGATIONS = {'not', 'no', 'never', 'cannot', 'without', 'neither', 'nor'}
# Swapping one of these reverses a condition, so a paraphrase has to keep them.
ORDER = {'before', 'after', 'until', 'only', 'during'}
SMALL = {'a', 'an', 'the', 'is', 'are', 'be', 'as', 'any', 'that', 'with', 'of', 'to', 'in', 'on', 'and', 'or'}
ABSENT = re.compile(
    r'^(?:it is |this is )?(?:not (?:stated|given|provided|specified|named|identified|recorded|mentioned|in the)\b'
    r'|(?:the )?(?:passage|document|plan|text) (?:does not|doesn.t|never) '
    r'(?:state|say|give|name|identify|provide|mention|specify|record|contain|include)\b'
    r'|no (?:record|name|personal name|sponsor)\b)', re.I)


def words(text):
    text = re.sub(r"n[’']t\b", ' not', text.lower())
    return WORD.findall(re.sub(r"[’']s\b", '', text))


def contains(sequence, wanted):
    size = len(wanted)
    return next((i for i in range(len(sequence) - size + 1) if sequence[i:i + size] == wanted), None)


def _answer(rule, answer):
    said, wanted = words(answer), words(rule['accepted'][0])
    place = contains(said, wanted)
    if place is None or NEGATIONS & set(said[max(0, place - 3):place]):
        return False
    # Naming a second date is hedging, not finding the date.
    return set(DATE.findall(' '.join(said))) <= set(DATE.findall(' '.join(wanted)))


def _condition(rule, answer, quote):
    wanted_text = rule['accepted'][0]
    if (not 1 <= len(quote) <= doc_trial.MAX_QUOTE or quote not in doc_trial.collapse(rule['passage'])
            or doc_trial.normal(wanted_text) not in doc_trial.normal(quote)):
        return False
    said, wanted = words(answer), words(wanted_text)
    place = contains(said, wanted)
    if place is not None:
        return not NEGATIONS & set(said[max(0, place - 3):place])
    # A paraphrase is judged on its first clause; later remarks are not the condition.
    said = words(re.split(r'[;(—]', answer, maxsplit=1)[0])
    if (ORDER & set(wanted)) - set(said) or (NEGATIONS & set(said)) - set(wanted):
        return False
    content = [word for word in wanted if word not in SMALL | NEGATIONS]
    # Compare word beginnings so "inspect" matches "inspected".
    held = sum(any(other[:5] == word[:5] for other in said) for word in content)
    return held >= 0.7 * len(content)


def _absent(rule, status, answer, quote):
    if quote and quote not in doc_trial.collapse(rule['passage']):
        return False
    if not answer:
        return status == 'not_stated'
    if not ABSENT.match(answer):
        return False
    # A capital inside a sentence means the reply offered a name after all.
    return not re.search(r'(?<![.!?:])\s["“\'(]?[A-Z]', answer)


def found(item, response):
    """True when the reply holds the information the question asked for."""
    if doc_trial.score(item, response)['score'] == 1:
        return True
    rule = item['scorer']
    if not isinstance(response, str) or len(response) > ability.LIMIT:
        return False
    if rule['kind'] == 'doc-summary':
        text = doc_trial.collapse(response).casefold()
        covered = sum(any(doc_trial.collapse(fact).casefold() in text for fact in alternatives)
                      for alternatives in rule['required_facts'])
        return len(text) <= MAX_SUMMARY and covered >= rule['min_facts']
    try:
        value = doc_trial.parse(response)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return False
    answer, quote = doc_trial.collapse(value['answer']), doc_trial.collapse(value['quote'])
    if len(answer) > MAX_ANSWER:
        return False
    if rule['kind'] == 'doc-not-stated':
        return _absent(rule, value['status'], answer, quote)
    if value['status'] != 'answered' or not answer:
        return False
    if rule['kind'] == 'doc-quote':
        return _condition(rule, answer, quote)
    return _answer(rule, answer)


def summarize(tasks, items):
    """Count information found, overall and by category and partition, from saved replies."""
    rules = {task['id']: task for task in tasks}
    result = {'version': VERSION, 'found': 0, 'total': 0, 'categories': {}, 'partitions': {}, 'note': NOTE}
    for item in items:
        task = rules[item['item_id']]
        hit = int(found(task, item.get('output') or ''))
        groups = [result, result['categories'].setdefault(task['category'], {'found': 0, 'total': 0})]
        partition = task['scorer'].get('partition')
        if partition:
            groups.append(result['partitions'].setdefault(partition, {'found': 0, 'total': 0}))
        for group in groups:
            group['found'] += hit
            group['total'] += 1
    return result

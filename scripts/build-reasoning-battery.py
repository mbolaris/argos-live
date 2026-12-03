#!/usr/bin/env python3
"""Build the original, uncalibrated text-only reasoning battery."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'runtime/argoslive/data'
CARTRIDGE_ID = 'reasoning-battery'
VERSION = '1.0.0'
FORM_IDS = {'practice': 'reasoning-practice-v1', 'sealed': 'reasoning-heldout-v1'}
PREFIXES = {'practice': 'reasoning-practice-', 'sealed': 'reasoning-heldout-'}
SECTION_ORDER = ('patterns', 'series', 'relations')
SECTION_LABELS = {
    'patterns': 'Patterns and grids',
    'series': 'Sequences',
    'relations': 'Analogies and spatial rules',
}
SECTION_TIMES = {'patterns': 8 * 60_000, 'series': 8 * 60_000, 'relations': 8 * 60_000}
LETTERS = 'ABCD'


def question(prompt, choices, answer, skill, console, family, code, rule):
    return {'prompt': prompt, 'choices': choices, 'answer': answer, 'skill': skill,
            'console': console, 'family': family, 'code': code, 'rule': rule}


FORMS = {
    'practice': {
        'patterns': [
            question('Complete the grid. Each row follows the same rule.\n2 | 4 | 6\n3 | 6 | 9\n4 | 8 | ?',
                     ['10', '11', '12', '14'], 2, 'row multiplication', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'In each row, the second value is twice the first and the third is three times the first.'),
            question('Complete the grid. In each row, the last number is the sum of the first two.\n1 | 4 | 5\n2 | 6 | 8\n3 | 7 | ?',
                     ['9', '10', '11', '12'], 1, 'row composition', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'The third cell equals the sum of the first and second cells in its row.'),
            question('Each row is “first symbol, both symbols, second symbol.”\n● | ●▲ | ▲\n■ | ■★ | ★\n◆ | ◆⬡ | ?',
                     ['◆', '⬡', '★', '■'], 1, 'symbol composition', 'logic', 'matrix-pattern',
                     'logic.surface-match', 'The right cell is the second symbol from the middle cell.'),
            question('Complete the letter grid. Read each row from left to right.\nA | B | C\nB | C | D\nC | D | ?',
                     ['D', 'E', 'F', 'G'], 1, 'two-axis progression', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'Each row advances one letter per cell, and each new row starts one letter later.'),
            question('In each row, the outline symbol is between two matching filled symbols.\n▲ | △ | ▲\n■ | □ | ■\n◆ | ◇ | ?',
                     ['◇', '◆', '⬡', '□'], 1, 'symbol-position rule', 'logic', 'matrix-pattern',
                     'logic.surface-match', 'The first and third cells in each row match and are filled.'),
            question('A pointer turns one quarter-turn clockwise at each step. Complete the row.\n↑ | → | ↓\n← | ↑ | →\n↓ | ← | ?',
                     ['←', '↑', '→', '↓'], 1, 'clockwise rotation', 'logic', 'matrix-pattern',
                     'logic.direction-flip', 'Turning the west-pointing arrow one quarter-turn clockwise gives north.'),
            question('In each row, the third cell combines the first two symbols.\n○ | + | ○+\n□ | × | □×\n◇ | − | ?',
                     ['◇+', '◇×', '◇−', '−◇'], 2, 'ordered symbol combination', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'Keep the first symbol first and append the operation shown in the second cell.'),
        ],
        'series': [
            question('What number comes next? 2, 5, 11, 23, ?', ['45', '46', '47', '48'], 2,
                     'multiply then add', 'arithmetic', 'symbol-series', 'sequence.step-confused',
                     'Each term is twice the previous term plus one.'),
            question('What number comes next? 4, 7, 13, 22, ?', ['31', '33', '34', '36'], 2,
                     'increasing differences', 'arithmetic', 'symbol-series', 'sequence.step-confused',
                     'The differences are 3, 6, 9, then 12.'),
            question('What number comes next? 1, 1, 2, 3, 5, ?', ['7', '8', '9', '10'], 1,
                     'sum of prior terms', 'arithmetic', 'symbol-series', 'sequence.period-missed',
                     'Each term after the first two is the sum of the two terms immediately before it.'),
            question('What number comes next? 3, 8, 5, 10, 7, 12, ?', ['8', '9', '14', '15'], 1,
                     'alternating differences', 'arithmetic', 'symbol-series', 'sequence.period-missed',
                     'Odd positions rise by two; even positions are five greater than the preceding odd-position term.'),
            question('What letter comes next? C, F, J, O, ?', ['T', 'U', 'V', 'W'], 1,
                     'increasing alphabet steps', 'arithmetic', 'symbol-series', 'sequence.offset-confused',
                     'The alphabet steps increase by one: plus three, plus four, plus five, then plus six.'),
            question('What number comes next? 2, 6, 12, 20, 30, ?', ['36', '40', '42', '48'], 2,
                     'consecutive products', 'arithmetic', 'symbol-series', 'sequence.step-confused',
                     'The terms are consecutive products 1×2, 2×3, 3×4, 4×5, 5×6, then 6×7.'),
            question('What number comes next? 1, 4, 2, 8, 3, 12, 4, ?', ['14', '15', '16', '20'], 2,
                     'interleaved sequences', 'arithmetic', 'symbol-series', 'sequence.period-missed',
                     'Odd positions count upward from one; each even-position term is four times the preceding term.'),
        ],
        'relations': [
            question('Thermometer is to temperature as barometer is to ___.',
                     ['wind direction', 'air pressure', 'rainfall amount', 'temperature change'], 1,
                     'instrument and measurement', 'reading', 'verbal-analogy', 'reading.attribute-match',
                     'A thermometer measures temperature; a barometer measures air pressure.'),
            question('Author is to novel as composer is to ___.',
                     ['concert hall', 'instrument', 'symphony', 'audience'], 2,
                     'creator and work', 'reading', 'verbal-analogy', 'reading.relation-reversed',
                     'An author creates a novel; a composer creates a symphony.'),
            question('Foal is to horse as calf is to ___.',
                     ['cow', 'stable', 'milk', 'herd'], 0,
                     'young animal and adult', 'reading', 'verbal-analogy', 'reading.attribute-match',
                     'A foal is a young horse; a calf is a young cow.'),
            question('A marker points northeast. Rotate it 90 degrees clockwise, then 180 degrees. Which way does it point?',
                     ['northwest', 'northeast', 'southeast', 'southwest'], 0,
                     'composed rotation', 'logic', 'matrix-pattern', 'logic.direction-flip',
                     'Northeast rotated clockwise becomes southeast; a further half-turn gives northwest.'),
            question('A token faces north. Turn it 90 degrees counterclockwise, then 180 degrees clockwise. Which direction does it face?',
                     ['east', 'south', 'west', 'north'], 0,
                     'ordered turns', 'logic', 'matrix-pattern', 'logic.direction-flip',
                     'North turns to west, then the half-turn points it east.'),
            question('A token is at position 2 in a row of 5. Reflect the row left to right, then shift the token one position left. Where is it?',
                     ['position 1', 'position 2', 'position 3', 'position 4'], 2,
                     'reflection and shift', 'logic', 'matrix-pattern', 'logic.rule-partial',
                     'Reflection maps position 2 to position 4 in a five-position row; the left shift then moves it to position 3.'),
        ],
    },
    'sealed': {
        'patterns': [
            question('Complete the grid. Each row follows the same rule.\n3 | 6 | 9\n4 | 8 | 12\n5 | 10 | ?',
                     ['13', '14', '15', '16'], 2, 'row multiplication', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'In each row, the second value is twice the first and the third is three times the first.'),
            question('In each row, the final value is the difference between the first two values.\n9 | 4 | 5\n12 | 7 | 5\n15 | 8 | ?',
                     ['5', '6', '7', '8'], 2, 'row composition', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'The third cell equals the first cell minus the second cell in its row.'),
            question('Each row is “first symbol, both symbols, second symbol.”\n★ | ★□ | □\n▲ | ▲○ | ○\n⬡ | ⬡◆ | ?',
                     ['⬡', '◆', '○', '▲'], 1, 'symbol composition', 'logic', 'matrix-pattern',
                     'logic.surface-match', 'The right cell is the second symbol from the middle cell.'),
            question('Complete the letter grid. Read each row from left to right.\nD | F | H\nE | G | I\nF | H | ?',
                     ['I', 'J', 'K', 'L'], 1, 'two-axis progression', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'Each row advances two letters per cell, and each new row starts one letter later.'),
            question('In each row, the outline symbol is between two matching filled symbols.\n● | ○ | ●\n▲ | △ | ▲\n■ | □ | ?',
                     ['□', '■', '◆', '○'], 1, 'symbol-position rule', 'logic', 'matrix-pattern',
                     'logic.surface-match', 'The first and third cells in each row match and are filled.'),
            question('A pointer turns one quarter-turn counterclockwise at each step. Complete the row.\n↑ | ← | ↓\n→ | ↑ | ←\n↓ | → | ?',
                     ['↑', '→', '↓', '←'], 0, 'counterclockwise rotation', 'logic', 'matrix-pattern',
                     'logic.direction-flip', 'Turning the east-pointing arrow one quarter-turn counterclockwise gives north.'),
            question('In each row, the third cell combines the first two symbols in order.\nA | 1 | A1\nB | 2 | B2\nC | 3 | ?',
                     ['3C', 'C3', 'C2', 'B3'], 1, 'ordered symbol combination', 'logic', 'matrix-pattern',
                     'logic.rule-partial', 'Keep the first symbol first, then append the second symbol.'),
        ],
        'series': [
            question('What number comes next? 1, 4, 10, 22, ?', ['34', '40', '44', '46'], 3,
                     'multiply then add', 'arithmetic', 'symbol-series', 'sequence.step-confused',
                     'Each term is twice the previous term plus two.'),
            question('What number comes next? 5, 9, 16, 26, ?', ['36', '37', '39', '41'], 2,
                     'increasing differences', 'arithmetic', 'symbol-series', 'sequence.step-confused',
                     'The differences are 4, 7, 10, then 13.'),
            question('What number comes next? 2, 3, 5, 8, 13, ?', ['18', '20', '21', '22'], 2,
                     'sum of prior terms', 'arithmetic', 'symbol-series', 'sequence.period-missed',
                     'Each term after the first two is the sum of the two terms immediately before it.'),
            question('What number comes next? 4, 11, 6, 13, 8, 15, ?', ['9', '10', '16', '17'], 1,
                     'alternating differences', 'arithmetic', 'symbol-series', 'sequence.period-missed',
                     'Odd positions rise by two; even positions are seven greater than the preceding odd-position term.'),
            question('What letter comes next? B, E, I, N, ?', ['S', 'T', 'U', 'V'], 1,
                     'increasing alphabet steps', 'arithmetic', 'symbol-series', 'sequence.offset-confused',
                     'The alphabet steps increase by one: plus three, plus four, plus five, then plus six.'),
            question('What number comes next? 3, 8, 15, 24, 35, ?', ['42', '46', '48', '49'], 3,
                     'consecutive products', 'arithmetic', 'symbol-series', 'sequence.step-confused',
                     'The terms are consecutive products 1×3, 2×4, 3×5, 4×6, 5×7, then 6×8.'),
            question('What number comes next? 2, 10, 3, 15, 4, 20, 5, ?', ['22', '24', '25', '30'], 2,
                     'interleaved sequences', 'arithmetic', 'symbol-series', 'sequence.period-missed',
                     'Odd positions count upward from two; each even-position term is five times the preceding term.'),
        ],
        'relations': [
            question('Compass is to direction as clock is to ___.',
                     ['distance', 'time', 'weather', 'speed'], 1,
                     'instrument and measurement', 'reading', 'verbal-analogy', 'reading.attribute-match',
                     'A compass indicates direction; a clock indicates time.'),
            question('Blueprint is to building as recipe is to ___.',
                     ['kitchen', 'ingredient', 'meal', 'cook'], 2,
                     'plan and result', 'reading', 'verbal-analogy', 'reading.relation-reversed',
                     'A blueprint guides construction of a building; a recipe guides preparation of a meal.'),
            question('Sapling is to tree as hatchling is to ___.',
                     ['nest', 'bird', 'egg', 'feather'], 1,
                     'young organism and adult', 'reading', 'verbal-analogy', 'reading.attribute-match',
                     'A sapling is a young tree; a hatchling is a young bird.'),
            question('A marker points southwest. Rotate it 180 degrees, then 90 degrees clockwise. Which way does it point?',
                     ['northwest', 'northeast', 'southeast', 'southwest'], 2,
                     'composed rotation', 'logic', 'matrix-pattern', 'logic.direction-flip',
                     'Southwest rotated by a half-turn becomes northeast; a clockwise quarter-turn gives southeast.'),
            question('A token faces east. Turn it 90 degrees clockwise, then 180 degrees counterclockwise. Which direction does it face?',
                     ['north', 'east', 'south', 'west'], 0,
                     'ordered turns', 'logic', 'matrix-pattern', 'logic.direction-flip',
                     'East turns to south; the counterclockwise half-turn then points north.'),
            question('A token is at position 4 in a row of 5. Reflect the row left to right, then shift the token one position right. Where is it?',
                     ['position 2', 'position 3', 'position 4', 'position 5'], 1,
                     'reflection and shift', 'logic', 'matrix-pattern', 'logic.rule-partial',
                     'Reflection maps position 4 to position 2 in a five-position row; the right shift then moves it to position 3.'),
        ],
    },
}


def build():
    definition = {
        'manifest': {
            'cartridge_id': CARTRIDGE_ID,
            'version': VERSION,
            'title': 'Reasoning battery (IQ-test style)',
            'content_origin': 'argos_original',
            'calibration_status': 'uncalibrated',
            'start_window_ms': 60_000,
            'abort_on_timeout': False,
            'modelled_on': ('Original matrix-pattern, series, analogy and spatial-rule questions using text or simple '
                            'symbol notation, divided into three timed sections; no images are used.'),
            'disclaimer': ('Original Argos reasoning battery only. It is not an IQ test and is not calibrated to '
                           'human norms. It reports correct counts by section only; no IQ score or percentile is '
                           'available.'),
        },
        'forms': [],
    }
    cards = []
    seen_prompts = set()
    for partition in ('practice', 'sealed'):
        prefix = PREFIXES[partition]
        form_id = FORM_IDS[partition]
        modules = []
        ordinal = 0
        for section in SECTION_ORDER:
            ordinal += 1
            source_items = FORMS[partition][section]
            if len(source_items) != {'patterns': 7, 'series': 7, 'relations': 6}[section]:
                raise ValueError(f'Wrong authored item count in {partition}/{section}')
            items = []
            for index, source in enumerate(source_items, 1):
                normalized = ' '.join(source['prompt'].casefold().split())
                if normalized in seen_prompts:
                    raise ValueError('Repeated prompt across the practice and sealed banks')
                seen_prompts.add(normalized)
                item_id = f'{prefix}{section}-{index:02d}'
                correct = LETTERS[source['answer']]
                choices = {LETTERS[i]: value for i, value in enumerate(source['choices'])}
                items.append({'item_id': item_id, 'position': index, 'domain': section,
                              'prompt': source['prompt'], 'response_type': 'mcq_single',
                              'choices': choices, 'correct': correct})
                wrong = {}
                for letter, value in choices.items():
                    if letter != correct:
                        wrong[letter] = {
                            'code': source['code'],
                            'why': f"{source['rule']} This choice is '{value}', not '{choices[correct]}'.",
                        }
                cards.append({'item_id': item_id, 'partition': partition, 'section': section,
                              'skill': source['skill'], 'console': source['console'],
                              'family': source['family'], 'correct_reason': source['rule'],
                              'wrong_options': wrong})
            module_id = f'{prefix.rstrip("-")}_{section}'
            next_module = (f'{prefix.rstrip("-")}_{SECTION_ORDER[ordinal]}'
                           if ordinal < len(SECTION_ORDER) else None)
            modules.append({'module_id': module_id, 'ordinal': ordinal,
                            'duration_ms': SECTION_TIMES[section], 'break_ms': 0,
                            'aids': [], 'items': items,
                            'routes': [{'minimum': 0, 'maximum': len(items),
                                        'next_module_id': next_module}]})
        definition['forms'].append({'form_id': form_id,
                                    'entry_module_id': f'{prefix.rstrip("-")}_{SECTION_ORDER[0]}',
                                    'modules': modules})
    sidecar = {'schema': 'argos-proctor-exam-sidecar/1', 'cartridge_id': CARTRIDGE_ID,
               'version': VERSION,
               'review_method': ('Second-pass key audit: solve every question independently, check the key against '
                                 'the stated rule, and review every distractor rationale item by item.'),
               'cards': cards}
    return definition, sidecar


def main():
    definition, sidecar = build()
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / 'proctor-reasoning-battery.json').write_text(
        json.dumps(definition, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    (DATA / 'proctor-reasoning-battery-sidecar.json').write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print('Built 2 original reasoning forms, each with 20 banked items in three timed sections.')


if __name__ == '__main__':
    main()

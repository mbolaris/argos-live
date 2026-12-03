"""Owner-facing, read-only projection of durable Proctor sessions."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sqlite3

from . import exam_forms, reasoning_forms
from .cartridge import Cartridge, correct_answer
from .engine import clock_ns
from ..shakedown import taxonomy


SCHEMA = 'argos.proctor.exam-room.v1'
EMPTY_DISCLAIMER = 'Original practice material. Results are uncalibrated raw counts only.'
VISIBLE_STATES = ('READY', 'ACTIVE', 'BREAK', 'COMPLETED', 'TIMED_OUT')
TERMINAL_STATES = {'COMPLETED', 'TIMED_OUT'}


class View:
    """Project active work and recent raw results without exposing keys or identities."""

    def __init__(self, home, *, clock=clock_ns):
        self.root = Path(home) / '.local/state/argos-live/proctor'
        self.home = Path(home)
        self.state_path = self.root / 'state.sqlite3'
        self.clock = clock
        self._cartridges = {}
        sat_sidecar = exam_forms.load()['sidecar']
        reasoning_forms.load()  # Validate the sidecar before using its taxonomy projection.
        reasoning_sidecar = json.loads(reasoning_forms.SIDECAR.read_text(encoding='utf-8'))
        self._sidecars = {'college-admission-style': sat_sidecar,
                          'reasoning-battery': reasoning_sidecar}
        self._cards = {cartridge_id: {card['item_id']: card for card in sidecar['cards']}
                       for cartridge_id, sidecar in self._sidecars.items()}

    def _cartridge(self, digest):
        if digest in self._cartridges:
            return self._cartridges[digest]
        directory = self.root / 'cartridges'
        direct = directory / (digest + '.sqlite3')
        paths = [direct] if direct.is_file() else list(directory.glob('*.sqlite3'))[:32]
        for path in paths:
            if path.is_symlink() or not path.is_file():
                continue
            try:
                cartridge = Cartridge(path)
            except (OSError, ValueError, sqlite3.Error):
                continue
            if cartridge.digest == digest:
                self._cartridges[digest] = cartridge
                return cartridge
        return None

    def _section_name(self, value):
        return ' '.join(part.capitalize() for part in value.replace('-', '_').split('_'))

    @staticmethod
    def _disclaimer(cart):
        text = cart.manifest.get('disclaimer') or EMPTY_DISCLAIMER
        text = re.sub(r'[^.]*\b(?:scaled score|percentiles?|pass/fail)\b[^.]*\.?', '', text,
                      flags=re.IGNORECASE)
        text = re.sub(r'\s+', ' ', text).strip(' .;')
        if 'uncalibrated' in text.casefold() and 'raw counts only' in text.casefold():
            return text
        return (text + ' ' if text else '') + 'Reports uncalibrated raw counts only.'

    def _snapshot_session(self, db, row):
        cart = self._cartridge(row['cartridge_digest'])
        if cart is None or row['form_id'] not in cart.forms:
            return None
        modules = db.execute('SELECT * FROM session_modules WHERE session_id=? ORDER BY rowid',
                             (row['session_id'],)).fetchall()
        module_rows = {module['module_id']: module for module in modules}
        answers = db.execute('SELECT module_id,item_id,answer,accepted_ns FROM answers '
                             'WHERE session_id=? ORDER BY accepted_ns DESC',
                             (row['session_id'],)).fetchall()
        answers_by_item = {answer['item_id']: answer for answer in answers}
        active = None
        break_card = None
        sections = []
        results = []
        miss_counts = Counter()
        sidecar = self._sidecars.get(cart.manifest['cartridge_id'])
        cards = (self._cards.get(cart.manifest['cartridge_id'], {})
                 if sidecar and sidecar['version'] == cart.manifest['version'] else {})
        partition_counts = defaultdict(lambda: defaultdict(lambda: {'correct': 0, 'total': 0}))

        if row['state'] in ('ACTIVE', 'BREAK') and row['active_module'] in cart.modules:
            module_id = row['active_module']
            module = cart.modules[module_id]
            module_state = module_rows.get(module_id)
            domain = module['items'][0]['domain']
            remaining = None
            if row['state'] == 'ACTIVE' and module_state and module_state['deadline_ns'] is not None:
                remaining = max(0, (module_state['deadline_ns'] - self.clock()) // 1_000_000)
            elif row['state'] == 'BREAK' and module_state and module_state['break_deadline_ns'] is not None:
                remaining = max(0, (module_state['break_deadline_ns'] - self.clock()) // 1_000_000)

            palette = []
            current_item = None
            for item in module['items']:
                answer = answers_by_item.get(item['item_id'])
                state = 'answered' if answer else 'unanswered'
                if not answer and current_item is None and row['state'] == 'ACTIVE':
                    current_item = item
                    state = 'current'
                palette.append({'position': item['position'], 'state': state})

            latest = None
            current_answers = [answer for answer in answers if answer['module_id'] == module_id]
            if current_answers:
                accepted = current_answers[0]
                item = cart.items.get(accepted['item_id'])
                if item:
                    latest = {'position': item['position'], 'section': self._section_name(item['domain']),
                              'question': item['prompt'], 'answer': accepted['answer'][:8192]}
            active = {'state': row['state'], 'form': cart.manifest['title'],
                      'section': self._section_name(domain), 'remaining_ms': remaining,
                      'palette': palette, 'current': self._public_item(current_item) if current_item else None,
                      'latest_answer': latest,
                      'notice': 'Section time has elapsed. Waiting for the next section.'
                      if row['state'] == 'ACTIVE' and remaining == 0 else None,
                      'disclaimer': self._disclaimer(cart)}

            previous = next((module_rows[m['module_id']] for m in reversed(modules)
                             if m['module_id'] != module_id and
                             module_rows[m['module_id']]['state'] in ('EXPIRED', 'SUBMITTED')), None)
            previous_id = next((m['module_id'] for m in reversed(modules)
                                if previous is not None and module_rows[m['module_id']] is previous), None)
            previous_domain = (cart.modules[previous_id]['items'][0]['domain']
                               if previous_id in cart.modules else None)
            crosses_section = bool(previous_domain and previous_domain != domain)
            if row['state'] == 'BREAK' or crosses_section:
                break_card = {'section': self._section_name(previous_domain) if previous_domain else 'Section',
                              'next_section': self._section_name(domain), 'timed_out': bool(previous and previous['state'] == 'EXPIRED'),
                              'remaining_ms': remaining if row['state'] == 'BREAK' else 0,
                              'starts_now': row['state'] == 'ACTIVE',
                              'disclaimer': self._disclaimer(cart)}

        for session_module in modules:
            module = cart.modules.get(session_module['module_id'])
            if not module or session_module['started_ns'] is None:
                continue
            for item in module['items']:
                card = cards.get(item['item_id'])
                partition = card['partition'] if card else ('practice' if row['tier'] == 'practice' else 'sealed')
                section = card['section'] if card else item['domain']
                bucket = partition_counts[partition][section]
                bucket['total'] += 1
                answer = answers_by_item.get(item['item_id'])
                if answer and correct_answer(item, answer['answer']):
                    bucket['correct'] += 1
                elif answer and card and row['state'] in TERMINAL_STATES:
                    wrong = card['wrong_options'].get(answer['answer'])
                    code = wrong['code'] if wrong else 'miss.unclassified'
                    code_entry = taxonomy.code(code)
                    console_id = code_entry['console']
                    console_label = taxonomy.console(console_id)['label'] if console_id else 'Unclassified'
                    miss_counts[(partition, console_id or 'unclassified', console_label, code,
                                 code_entry['label'])] += 1

        if row['state'] in TERMINAL_STATES:
            for partition in ('practice', 'sealed'):
                partition_sections = partition_counts.get(partition, {})
                if not partition_sections:
                    continue
                sections = [{'name': self._section_name(section), 'correct': value['correct'],
                             'total': value['total']}
                            for section, value in partition_sections.items()]
                total_misses = sum(count for key, count in miss_counts.items() if key[0] == partition)
                if total_misses:
                    top = max((entry for entry in miss_counts.items() if entry[0][0] == partition),
                              key=lambda entry: entry[1])
                    debrief = f"{total_misses} recorded misses; the largest grouping is {top[0][2]} ({top[1]})."
                else:
                    debrief = 'No recorded misses in the delivered sections.'
                results.append({'partition': partition, 'form': cart.manifest['title'],
                                'state': row['state'], 'sections': sections, 'debrief': debrief,
                                'disclaimer': self._disclaimer(cart)})

        return {'state': row['state'], 'created_ns': row['created_ns'], 'session_key': row['session_id'], 'active': active,
                'break': break_card, 'results': results,
                'misses': [{'partition': partition, 'console': console, 'console_label': console_label,
                            'code': code, 'code_label': code_label, 'count': count}
                           for (partition, console, console_label, code, code_label), count
                           in sorted(miss_counts.items()) if count]}

    @staticmethod
    def _public_item(item):
        if item is None:
            return None
        return {'position': item['position'], 'prompt': item['prompt'],
                'response_type': item['response_type'], 'choices': dict(item['choices'])}

    def snapshot(self):
        if not self.state_path.is_file():
            return {'schema': SCHEMA, 'available': True, 'active': None, 'break': None,
                    'practice': [], 'sealed': [], 'misses': [], 'disclaimer': EMPTY_DISCLAIMER}
        uri = self.state_path.resolve().as_uri() + '?mode=ro'
        db = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            placeholders = ','.join('?' for _ in VISIBLE_STATES)
            rows = db.execute(f'''SELECT * FROM sessions WHERE state IN ({placeholders})
                ORDER BY CASE state WHEN 'ACTIVE' THEN 0 WHEN 'BREAK' THEN 1
                                     WHEN 'READY' THEN 2 ELSE 3 END,
                         created_ns DESC LIMIT 24''', VISIBLE_STATES).fetchall()
            projected = [value for row in rows if (value := self._snapshot_session(db, row)) is not None]
        finally:
            db.close()
        active_session = next((session for session in projected if session['active']), None)
        break_session = next((session for session in projected if session['break']), None)
        active = active_session['active'] if active_session else None
        break_card = break_session['break'] if break_session else None
        if break_card and active_session and active_session['session_key'] != break_session['session_key']:
            break_card = dict(break_card, another_run=True)
        practice, sealed, misses = [], [], []
        for session in projected:
            for result in session['results']:
                (practice if result['partition'] == 'practice' else sealed).append(result)
            misses.extend(session['misses'])
        return {'schema': SCHEMA, 'available': True, 'active': active, 'break': break_card,
                'practice': practice[:8], 'sealed': sealed[:8], 'misses': misses[:64],
                'disclaimer': active['disclaimer'] if active else EMPTY_DISCLAIMER}

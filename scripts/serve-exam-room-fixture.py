#!/usr/bin/env python3
"""Serve Shakedown with a real Proctor state machine and scripted SAT-style sessions.

The fixture writes only to a disposable directory. It exercises durable answers,
section timeout, raw results and the owner dashboard; it never runs a model or
contacts a host machine.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))

from argoslive.proctor import Cartridge, Caller, Proctor, compile_cartridge, open_state
from argoslive.proctor.engine import digest
from argoslive.proctor.exam_room import View as ExamRoomView
from argoslive.proctor.exam_forms import DEFINITION
from argoslive.results import Store
from argoslive.web.benchmarks import View as BenchmarkView
from argoslive.web.server import DashboardServer
from argoslive.shakedown.scorecard import View as ShakedownView


class Clock:
    def __init__(self):
        self.value = 1_000_000_000_000

    def __call__(self):
        return self.value

    def advance(self, milliseconds):
        self.value += milliseconds * 1_000_000


class Signer:
    def sign(self, payload):
        return 'fixture-signature'


def prepare(home, port=0):
    clock = Clock()
    root = home / '.local/state/argos-live/proctor'
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != 'nt':
        os.chmod(root, 0o700)
    cartridges = root / 'cartridges'
    cartridges.mkdir(mode=0o700)
    definition = json.loads(DEFINITION.read_text(encoding='utf-8'))
    for form in definition['forms']:
        for module in form['modules']:
            module['duration_ms'] = 60_000
            module['break_ms'] = 60_000
    encoded = json.dumps(definition, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    filename = hashlib.sha256(encoded).hexdigest() + '.sqlite3'
    path = cartridges / filename
    compile_cartridge(definition, path)
    cart = Cartridge(path)
    db = open_state(root / 'state.sqlite3')
    caller_token = 'fixture-caller-secret'
    engine = Proctor(cart, db, callers={'fixture': Caller(digest(caller_token))},
                     token_secret=b'F' * 32, boot_id='fixture-boot', signer=Signer(), clock=clock)
    subject_base = {'subject_type': 'raw_model_driver', 'model_tag': 'Fixture model',
                    'model_digest': 'a' * 64, 'configuration': {'fixture': True}}
    policy = {'enforcement_level': 'declared', 'assistance_policy': 'closed_book'}
    operation = 0

    def key(prefix):
        nonlocal operation
        operation += 1
        return f'{prefix}-{operation}'

    def enroll(form_id, tier, lineage):
        return engine.enroll('fixture', caller_token, key('fixture-enroll'), form_id=form_id, tier=tier,
                             subject=dict(subject_base, lineage_id=lineage), policy=policy)

    def begin(enrolled):
        status = engine.status(enrolled['session_id'], enrolled['examinee_token'])
        module = status['module_id']
        engine.begin_module(enrolled['session_id'], enrolled['examinee_token'], module, key('fixture-begin'))
        return module

    def answer_item(enrolled, module_id, item, *, miss=False):
        answer = item['correct']
        if miss and item['response_type'] == 'mcq_single':
            answer = next(choice for choice in item['choices'] if choice != item['correct'])
        engine.record_answer(enrolled['session_id'], enrolled['examinee_token'], module_id,
                             item['item_id'], answer, 1, key('fixture-answer'))

    def complete(enrolled, first_miss=False):
        first = True
        while True:
            status = engine.status(enrolled['session_id'], enrolled['examinee_token'])
            if status['state'] == 'BREAK':
                clock.advance(60_001)
                engine.tick()
                status = engine.status(enrolled['session_id'], enrolled['examinee_token'])
            if status['state'] == 'READY':
                begin(enrolled)
                status = engine.status(enrolled['session_id'], enrolled['examinee_token'])
            if status['state'] in ('COMPLETED', 'TIMED_OUT'):
                return
            module_id = status['module_id']
            for item in cart.modules[module_id]['items']:
                answer_item(enrolled, module_id, item, miss=first_miss and first)
                first = False
            engine.submit_module(enrolled['session_id'], enrolled['examinee_token'],
                                 module_id, key('fixture-submit'))

    # Completed runs in two separate partitions, each with a reviewed miss.
    practice = enroll('sat-practice-v1', 'practice', 'fixture-practice-complete')
    begin(practice)
    complete(practice, first_miss=True)
    sealed = enroll('sat-sealed-v1', 'held_out', 'fixture-sealed-complete')
    begin(sealed)
    complete(sealed, first_miss=True)

    # Let one section expire. The next section has a timed break that remains visible.
    timed = enroll('sat-practice-v1', 'practice', 'fixture-timeout')
    begin(timed)
    clock.advance(60_001)
    engine.tick()

    # Keep the live run latest and stable across refresh, with question one answered.
    live = enroll('sat-practice-v1', 'practice', 'fixture-live')
    module_id = begin(live)
    answer_item(live, module_id, cart.modules[module_id]['items'][0])

    store = Store(home / '.local/share/argos-live/results')
    server = DashboardServer(port=port, benchmarks=BenchmarkView(store),
                             shakedown=ShakedownView(store, home=home),
                             exam_room=ExamRoomView(home, clock=clock))
    return server, db


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    temporary = tempfile.TemporaryDirectory(prefix='argos-exam-room-')
    server, db = prepare(Path(temporary.name), args.port)
    print(server.url, flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        db.close()
        temporary.cleanup()


if __name__ == '__main__':
    main()

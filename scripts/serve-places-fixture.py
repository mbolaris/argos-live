#!/usr/bin/env python3
"""Serve Home, Play and Models on loopback for scripts/smoke-places-browser.mjs.

It runs the real desktop and phone servers over an empty throwaway home folder. The
answers come from the public practice solver, so the check can play every puzzle.
"""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'runtime'), str(ROOT / 'scripts')]
from argoslive.web import faceoff, phone_workspace, tuneup, remote_monitor, server, workspace  # noqa: E402
from argoslive.ollama import Cancelled  # noqa: E402
from harder_pilot import extension_tasks, extension_verify  # noqa: E402


class Startup:
    def __init__(self, home):
        self.home = home

    def snapshot(self):
        return dict(phase='ready', gateway_ready=True, model='qwen3.8:27b', managed=True, active=True,
                    model_reply_verified=True, message='Ready')


class Models:
    """Two pretend models. The first of each round waits, so the check can see the names stay hidden."""
    def list(self):
        return {'models': [dict(name=name, size=18_000_000_000, digest=name) for name in ('chat-model:30b', 'qwen3.8:27b')]}

    def chat(self, model, messages, *, callback, cancel, **_options):
        for word in ('A ', 'fixture ', 'answer.'):
            time.sleep(.3)
            if cancel.is_set():
                raise Cancelled('stopped')
            callback({'message': {'content': word}})
        return {'text': 'A fixture answer.', 'final': {'done_reason': 'stop', 'eval_count': 30, 'eval_duration': 10**9}}


class TunedModels(Models):
    """Without thinking, this pretend model gets the first eight questions wrong."""
    def chat(self, model, messages, *, think, cancel, **_options):
        time.sleep(.03)
        if cancel.is_set():
            raise Cancelled('stopped')
        right = think or int(messages[0]['content']) >= 8
        return {'text': 'right' if right else 'wrong', 'final': {'done_reason': 'stop', 'eval_duration': 2 * 10**9 if think else 10**9}}


def answers():
    result = {}
    for name in dir(extension_tasks):
        group = getattr(extension_tasks, name)
        if isinstance(group, (list, tuple)) and group and isinstance(group[0], dict):
            for task in group:
                key = task.get('task_id') or task.get('id') or ''
                if key.startswith('ex-'):
                    result[key] = {field: sorted(value) if isinstance(value, (set, frozenset, list, tuple)) else value
                                   for field, value in extension_verify.expected_for_extension_task(task).items()}
    return result


def main():
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp)
        (home / '.openclaw').mkdir()
        (home / '.openclaw/openclaw.json').write_text(json.dumps({'agents': {
            'defaults': {'model': {'primary': 'ollama/qwen3.8:27b'}},
            'list': [{'id': 'main', 'model': {'primary': 'ollama/chat-model:30b'}}]},
            'models': {'providers': {'ollama': {'models': [{'id': 'chat-model:30b'}, {'id': 'qwen3.8:27b', 'reasoning': True}]}}}}),
            encoding='utf-8')
        startup = Startup(home)
        run = dict(id='fixture', title='argos-openclaw-ability/quick/1.0.0', model='ollama/qwen3.8:27b',
                   status='complete', completed=20, total=20, updated='2026-12-25T12:00:00Z', issues=0)
        workspace.activity.snapshot = lambda *args, **kwargs: {'runs': [run]}
        desktop = server.DashboardServer(port=0, startup=startup,
                                         chat_provider=lambda: 'http://127.0.0.1:18789/chat#token=fixture')
        desktop.owner_home = home
        desktop.face_off = faceoff.FaceOff(home, client=Models())
        desktop.tune_up = tuneup.TuneUp(home, client=TunedModels())
        tuneup.questions = lambda: [dict(id=str(n), prompt=str(n), right=lambda text: text == 'right') for n in range(20)]
        phone = remote_monitor.RemoteMonitorServer(proctor_campaign=None, port=0, startup=startup,
                                                   store=SimpleNamespace(list=lambda: {'runs': []}),
                                                   allowed_login='owner@example.test')
        phone.owner_home = home / 'phone'
        phone_workspace.install(phone)
        for item in (desktop, phone):
            threading.Thread(target=item.serve_forever, daemon=True).start()
        print(json.dumps(dict(desktop=desktop.server_port, phone=phone.server_port, token=desktop.token,
                              login='owner@example.test', answers=answers())), flush=True)
        sys.stdin.read()  # The check closes this pipe when it is done.


if __name__ == '__main__':
    main()

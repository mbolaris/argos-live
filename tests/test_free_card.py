"""Chat on another local model server needs the card back after a test."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
sys.path.insert(0, str(ROOT / 'tests'))
from argoslive import evaluation_context, workload
from argoslive.ollama import NotRunning
import test_startup


class Server:
    def __init__(self, names=('qwen3.8:27b',), error=None):
        self.names, self.error, self.unloaded = names, error, []

    def ps(self):
        if self.error:
            raise self.error
        return {'models': [{'name': name} for name in self.names]}

    def unload(self, model):
        self.unloaded.append(model)


def choose(home, model):
    path = Path(home) / '.openclaw/openclaw.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({'agents': {'defaults': {'model': {'primary': 'ollama/qwen3.8:27b'}},
                                           'list': [{'id': 'main', 'model': model}]}}), encoding='utf-8')


class FreeCardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def test_only_another_local_server_needs_the_card(self):
        for model, freed in (('ollama-archive/chat:30b', ['qwen3.8:27b']), ('llamacpp/chat', ['qwen3.8:27b']),
                             ('ollama/qwen3.8:27b', []), ('ollama/other:7b', []), ('remote/chat', [])):
            choose(self.home, model)
            server = Server()
            self.assertEqual(evaluation_context.free_card_for_chat(self.home, server), freed, model)
            self.assertEqual(server.unloaded, freed, model)

    def test_no_configuration_or_no_server_is_harmless(self):
        self.assertEqual(evaluation_context.free_card_for_chat(self.home, Server()), [])
        choose(self.home, 'ollama-archive/chat:30b')
        self.assertEqual(evaluation_context.free_card_for_chat(self.home, Server(error=NotRunning('stopped'))), [])

    def test_a_finished_test_frees_the_card_before_the_next_can_start(self):
        choose(self.home, 'ollama-archive/chat:30b')
        held = []
        with patch.object(evaluation_context, 'free_card_for_chat',
                          side_effect=lambda home: held.append((home, workload.held(home)))) as free:
            for kind in ('evaluation', 'controller', 'proctor'):
                with workload.reserve(self.home, kind) as slot:
                    free.assert_not_called()
                    slot.complete()
                self.assertEqual(held, [(self.home, True)], kind)
                free.reset_mock()
                held.clear()
            with workload.reserve(self.home, 'log') as slot:
                slot.complete()
            free.assert_not_called()
            # Work that may still be running keeps its model.
            with workload.reserve(self.home, 'evaluation'):
                pass
            free.assert_not_called()


class StartupFreesCardTests(test_startup.StartupTests):
    def test_the_greeting_does_not_keep_the_card_from_chat(self):
        choose(self.home, 'ollama-archive/chat:30b')
        server = Server(('qwen3:0.6b',))
        self.client.unload = server.unload
        controller = self.controller()
        controller.start()
        self.wait(controller, 'ready')
        self.assertEqual(server.unloaded, ['qwen3:0.6b'])
        self.assertTrue(controller.snapshot()['model_reply_verified'])


def load_tests(loader, tests, pattern):
    # Only the new case: test_startup runs its own.
    suite = loader.loadTestsFromTestCase(FreeCardTests)
    suite.addTest(StartupFreesCardTests('test_the_greeting_does_not_keep_the_card_from_chat'))
    return suite


if __name__ == '__main__':
    unittest.main()

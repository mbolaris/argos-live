"""Offline tests for the model runtime probe. No Ollama is contacted."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/offline_archive/probe-model-runtime.py'
SPEC = importlib.util.spec_from_file_location('probe_model_runtime', SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class ProbeTests(unittest.TestCase):
    def run_probe(self, output, trial):
        arguments = ['probe', '--target', 'lab=test:1b', '--conditions', 'cold,warm', '--output', str(output)]
        with mock.patch.multiple(probe, gpu_used=lambda: (1, 2), meminfo=lambda: {'MemTotal': 3}, trial=trial,
                                 identity=lambda gateway, model: {'gateway': gateway, 'model': model},
                                 unload_everything=mock.Mock()) as _, \
                mock.patch('sys.argv', arguments), contextlib.redirect_stdout(io.StringIO()):
            probe.main()

    def test_only_loopback_gateways(self):
        self.assertTrue(all(url.startswith('http://127.0.0.1:') for url in probe.GATEWAYS.values()))

    def test_a_failed_trial_stays_in_the_report(self):
        def trial(gateway, model, condition, num_ctx):
            if condition == 'warm':
                raise TimeoutError('too slow')
            return {'condition': condition, 'load_s': 1.0}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'report.json'
            self.run_probe(output, trial)
            target, = json.loads(output.read_text())['targets']
        self.assertEqual(target['identity'], {'gateway': 'lab', 'model': 'test:1b'})
        self.assertEqual(target['trials'], [{'condition': 'cold', 'load_s': 1.0},
                                            {'condition': 'warm', 'error': 'TimeoutError: too slow'}])

    def test_an_earlier_report_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'report.json'
            output.write_text('keep')
            trial = mock.Mock()
            with self.assertRaises(SystemExit):
                self.run_probe(output, trial)
            self.assertEqual((output.read_text(), trial.called), ('keep', False))


if __name__ == '__main__':
    unittest.main()

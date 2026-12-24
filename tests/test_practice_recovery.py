"""Check the projection from CLI observations to operator-only public practice history."""
import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.practice_recovery import RecoveryObserver, reasoning_length_stop
from test_harder_token_diagnostics import (
    DiagnosticOpenClawRunner, MODEL_TAG, DIGEST_A, TrialTurnError, auto_climb,
    _empty_usage, _wait_until, _wait_worker_done,
)

EVENT = ('[agent/embedded] reasoning-only assistant turn detected: runId=run sessionId=s1 '
         'provider=ollama/qwen3.8:27b — retrying 1/2 with visible-answer continuation\n').encode()


class ObserveTest(unittest.TestCase):
    def test_timing_is_observed_not_assumed(self):
        o = RecoveryObserver('s1', MODEL_TAG)
        self.assertIsNone(o.finish(EVENT, 9)['recovery_ms'])
        o.observe(EVENT, 8)
        o.observe(EVENT, 9)
        self.assertEqual(o.finish(EVENT, 10), dict(retries=1, reason='reasoning_only', recovery_ms=2000))
        self.assertIsNone(o.finish(EVENT + EVENT, 10))
        self.assertEqual(o.finish(EVENT + EVENT.replace(b'1/2', b'2/2'), 10)['retries'], 2)
        empty = EVENT.replace(b'reasoning-only assistant turn', b'empty response').replace(
            b'1/2', b'1/1').replace(' —'.encode(), ' stopReason=stop —'.encode())
        self.assertEqual(o.finish(EVENT + empty, 10)['reason'], 'mixed')

    def test_unrelated_or_untrusted_messages(self):
        o = RecoveryObserver('s1', MODEL_TAG)
        for line in (EVENT.replace(b's1', b's11'), EVENT.replace(b'27b', b'7b'),
                     b'quoted ' + EVENT, EVENT[:50], EVENT.replace(b'1/2', b'2/2'),
                     b'x' * (1024**2) + EVENT, b''):
            self.assertIsNone(o.finish(line, 10))

    def test_length_requires_explicit_reasoning_only_receipt(self):
        terminal = dict(version=1, lastMessageRole='assistant', finalTextState='reasoning_only',
                        lastAssistantStopReason='length')
        meta = dict(agentTerminal=terminal, finalAssistantVisibleText='',
                    agentMeta=dict(sessionId='s1', provider='ollama', model=MODEL_TAG))
        def wire():
            return json.dumps(dict(meta=meta)).encode()
        self.assertTrue(reasoning_length_stop(wire(), 's1', MODEL_TAG))
        self.assertFalse(reasoning_length_stop(wire(), 'other', MODEL_TAG))
        self.assertFalse(reasoning_length_stop(wire(), 's1', 'other'))
        terminal['lastAssistantStopReason'] = 'stop'
        self.assertFalse(reasoning_length_stop(wire(), 's1', MODEL_TAG))
        self.assertFalse(reasoning_length_stop(b'{}', 's1', MODEL_TAG))


class RetryRunner(DiagnosticOpenClawRunner):
    def turn(self, *args, **kwargs):
        try:
            return super().turn(*args, **kwargs)
        except TrialTurnError as exc:
            if exc.code != 'empty-reply':
                raise
            usage = _empty_usage('s1', 4096, 8184)
            usage['assistant_turns'] = 2
            self.practice_recovery = ('s1', RecoveryObserver('s1', MODEL_TAG).finish(EVENT, 5), True)
            raise TrialTurnError('empty-reply', usage=usage) from None


class IntegrationTest(unittest.TestCase):
    def test_history_keeps_recovery_out_of_strategy_prompt(self):
        from test_harder_token_diagnostics import HarderTokenDiagnosticsTests
        fixture = HarderTokenDiagnosticsTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        home, startup = fixture._new_env()
        runner = RetryRunner(home, fixture.fixture, fixture.answers)
        ctrl = auto_climb.Controller(startup, home=home, runner=runner, sleep_fn=lambda _: None)
        self.addCleanup(ctrl.close)
        ctrl._live_model_digest = lambda _tag: DIGEST_A
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()['phase'] == 'countdown')
        snap = ctrl.snapshot()
        data = snap['harder_practice']['baseline_summary']['overall']['turn_diagnostics']
        self.assertEqual(len(data), 30)
        self.assertEqual(data[0]['total_tokens'], 8184)
        self.assertIs(data[0]['exhausted'], True)
        self.assertEqual(data[0]['reason'], 'reasoning_only')
        self.assertIsNone(data[1]['reason'])
        self.assertNotIn('turn_diagnostics', runner.choice_prompts[0])
        self.assertNotIn('reasoning_only', runner.choice_prompts[0])
        ctrl.try_now(snap['countdown']['action_id'])
        _wait_until(lambda: ctrl.snapshot()['phase'] == 'options-exhausted')
        _wait_worker_done(ctrl)
        cmp = ctrl.snapshot()['history'][-1]['comparison']
        self.assertEqual(data, cmp['baseline']['overall']['turn_diagnostics'])
        self.assertEqual(len(cmp['retest']['overall']['turn_diagnostics']), 30)

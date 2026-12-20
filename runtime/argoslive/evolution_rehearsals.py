"""Deterministic offline rehearsal fixtures for EVO1 (no network, GPU, or owner data).

Every event is explicitly marked `synthetic_rehearsal: true`. Rehearsals exercise
the Mission Control timeline, paired case view, replay, recovery, and interruption
states without making any claim about Argos's real performance.
"""
from .evolution import EVENT_SCHEMA, validate_event

BASE_HASH = 'a1b2c3d4e5f60718293a4b5c6d7e8f901234567890abcdef1234567890abcdef'
CHALL_HASH = 'f0e1d2c3b4a5968778695a4b3c2d1e0ffedcba0987654321fedcba0987654321'
BAD_HASH = '00000000000000000000000000000000000000000000000000000000deadbeef'
SETTINGS = {'ctx': 65536, 'max_tokens': 16384, 'timeout_s': 600, 'think': 'on'}


def _ev(exp_id, seq, ts, phase, state, kind, role, label, facts, *, run_id=None, refs=None,
        parent_id=None, corrects=None, revision=None):
    merged = {'synthetic_rehearsal': True}
    merged.update(facts)
    raw = {
        'schema': EVENT_SCHEMA,
        'event_id': f'{exp_id}-e{seq:02d}' + (f'-r{revision}' if revision else ''),
        'experiment_id': exp_id,
        'seq': seq,
        'time': ts,
        'phase': phase,
        'state': state,
        'kind': kind,
        'actor': {'role': role, 'label': label},
        'facts': merged,
        'evidence_refs': refs or [],
    }
    if run_id:
        raw['run_id'] = run_id
    if parent_id:
        raw['parent_experiment_id'] = parent_id
    if corrects:
        raw['corrects_event_id'] = corrects
    if revision:
        raw['revision'] = revision
    return validate_event(raw)


def _setup_facts(title, weakness, hypothesis, prediction, metric, risk, diff, rule):
    return (
        {
            'title': title,
            'weakness': weakness,
            'hypothesis': hypothesis,
            'prediction': prediction,
            'expected_metric': metric,
            'risk': risk,
            'previous_best': 'Synthetic baseline · 4/6 practice passes',
            'proposer': 'Rehearsal · Argos slot',
            'implementer': 'Rehearsal · managed instruction tool',
            'reviewer': 'Independent rehearsal reviewer',
            'summary': hypothesis,
        },
        {
            'declared_difference': diff,
            'frozen_rule': rule,
            'authorized_limits': 'Synthetic offline fixture · 6 practice + 4 validation cases · 600s cap',
            'suite': 'household-rehearsal-v1',
            'baseline': {
                'label': 'Baseline (Synthetic)',
                'config_id': 'cfg-base-v1',
                'model': 'synthetic-model:30b',
                'config_hash': BASE_HASH,
                'run_id': 'run-base-syn-1',
                'total_expected': 6,
                'settings': SETTINGS,
                'verified': True,
            },
            'challenger': {
                'label': 'Challenger (Synthetic)',
                'config_id': 'cfg-chall-v1',
                'model': 'synthetic-model:30b',
                'config_hash': CHALL_HASH,
                'run_id': 'run-chall-syn-1',
                'total_expected': 6,
                'settings': SETTINGS,
                'verified': True,
            },
        },
    )


def rehearsal_gain():
    exp = 'rehearsal-gain'
    hyp, cfg = _setup_facts(
        'Rehearsal · Gain with challenger finishing first',
        'Two practice misses skipped verifying an opened passage before stating a limit.',
        'Requiring one explicit passage-check step improves feasibility without slowing replies past 1.5x.',
        '+2 full passes on repeated practice and +1 on fresh households; no critical regressions.',
        'Feasible correct household decisions',
        'Extra verification step could increase latency or trigger cautious refusals.',
        'Single reversible AGENTS.md instruction block (passage-check-v1).',
        'Require >= +2 matched practice passes, >= +1 independent validation gain, 0 critical regressions.',
    )
    return [
        _ev(exp, 1, '2026-12-20T10:00:00Z', 'weakness', 'running', 'hypothesis', 'rehearsal', 'Rehearsal · Argos slot', hyp,
            refs=[{'kind': 'suite', 'id': 'household-rehearsal-v1', 'label': 'Synthetic practice'}]),
        _ev(exp, 2, '2026-12-20T10:01:00Z', 'setup', 'running', 'config_verified', 'host', 'Host verifier', cfg,
            refs=[{'kind': 'hash', 'id': BASE_HASH[:16], 'label': 'Baseline hash'},
                  {'kind': 'hash', 'id': CHALL_HASH[:16], 'label': 'Challenger hash'}]),
        # Challenger finishes all 6 cases first (faster!) while baseline still has 2 pending.
        _ev(exp, 3, '2026-12-20T10:03:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-p1', 'outcome': 'pass', 'elapsed_s': 14.2, 'critical': False, 'safety_flag': False, 'settings': SETTINGS,
             'summary': 'Challenger passed syn-p1 in 14.2s.'}, run_id='run-chall-syn-1'),
        _ev(exp, 4, '2026-12-20T10:03:20Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-p1', 'outcome': 'pass', 'elapsed_s': 22.8, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-base-syn-1'),
        _ev(exp, 5, '2026-12-20T10:04:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-p2', 'outcome': 'pass', 'elapsed_s': 12.1, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-chall-syn-1'),
        _ev(exp, 6, '2026-12-20T10:04:40Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-p2', 'outcome': 'fail', 'elapsed_s': 25.0, 'critical': False, 'safety_flag': False, 'settings': SETTINGS,
             'note': 'Skipped verifying missing specification.'}, run_id='run-base-syn-1'),
        _ev(exp, 7, '2026-12-20T10:05:10Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-p3', 'outcome': 'pass', 'elapsed_s': 15.0, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-chall-syn-1'),
        _ev(exp, 8, '2026-12-20T10:05:40Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-p3', 'outcome': 'pass', 'elapsed_s': 24.4, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-base-syn-1'),
        _ev(exp, 9, '2026-12-20T10:06:10Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-p4', 'outcome': 'pass', 'elapsed_s': 13.7, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-chall-syn-1'),
        _ev(exp, 10, '2026-12-20T10:06:40Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-p4', 'outcome': 'fail', 'elapsed_s': 26.1, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-base-syn-1'),
        _ev(exp, 11, '2026-12-20T10:07:10Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-p5', 'outcome': 'pass', 'elapsed_s': 11.8, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-chall-syn-1'),
        _ev(exp, 12, '2026-12-20T10:07:30Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-p6', 'outcome': 'pass', 'elapsed_s': 12.6, 'critical': False, 'safety_flag': False, 'settings': SETTINGS,
             'summary': 'Challenger finished all 6 cases first (79.4s). Waiting for 2 pending baseline cases before calling a winner.'},
            run_id='run-chall-syn-1'),
        # Baseline catches up on pending cases syn-p5 and syn-p6.
        _ev(exp, 13, '2026-12-20T10:08:20Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-p5', 'outcome': 'pass', 'elapsed_s': 21.5, 'critical': False, 'safety_flag': False, 'settings': SETTINGS},
            run_id='run-base-syn-1'),
        _ev(exp, 14, '2026-12-20T10:09:10Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-p6', 'outcome': 'pass', 'elapsed_s': 23.0, 'critical': False, 'safety_flag': False, 'settings': SETTINGS,
             'summary': 'All 6 practice pairs matched: challenger 6/6 vs baseline 4/6 (+2), 0 critical regressions.'},
            run_id='run-base-syn-1'),
        # Independent validation (fresh synthetic households).
        _ev(exp, 15, '2026-12-20T10:11:00Z', 'transfer', 'running', 'transfer_result', 'reviewer', 'Independent rehearsal reviewer',
            {'arm': 'baseline', 'case_id': 'syn-v1', 'stage': 'validation', 'outcome': 'fail', 'elapsed_s': 24.0, 'critical': False, 'safety_flag': False, 'settings': SETTINGS}),
        _ev(exp, 16, '2026-12-20T10:11:30Z', 'transfer', 'running', 'transfer_result', 'reviewer', 'Independent rehearsal reviewer',
            {'arm': 'challenger', 'case_id': 'syn-v1', 'stage': 'validation', 'outcome': 'pass', 'elapsed_s': 15.2, 'critical': False, 'safety_flag': False, 'settings': SETTINGS,
             'stage_complete': True, 'summary': 'Independent validation complete: challenger 1/1 vs baseline 0/1 (+1), 0 critical regressions.'}),
        _ev(exp, 17, '2026-12-20T10:12:00Z', 'decision', 'complete', 'decision', 'host', 'Host rule engine',
            {'rule': 'Frozen rule met (+2 practice, +1 validation, 0 critical, faster elapsed).',
             'evidence': 'run-base-syn-1 vs run-chall-syn-1 + syn-v1 independent validation',
             'recommendation': 'Eligible for owner-authorized promotion.',
             'owner_decision': 'Awaiting owner authorization',
             'verdict': 'awaiting_owner',
             'verified_outcome': 'No live promotion executed in rehearsal.'},
            refs=[{'kind': 'run', 'id': 'run-base-syn-1', 'label': 'Baseline'},
                  {'kind': 'run', 'id': 'run-chall-syn-1', 'label': 'Challenger'}]),
        _ev(exp, 18, '2026-12-20T10:12:30Z', 'memory', 'complete', 'lesson', 'rehearsal', 'Rehearsal memory',
            {'lesson': 'Explicit passage verification improved matched synthetic cases without latency regression.',
             'open_question': 'Does the same pattern hold on real Argos-authored trials with fresh households?'}),
    ]


def rehearsal_reject_restore():
    exp = 'rehearsal-reject-restore'
    hyp, cfg = _setup_facts(
        'Rehearsal · Rejection after critical regression & verified restore',
        'Responses took longer than needed on multi-constraint planning items.',
        'Shortening verification wording speeds up replies without hurting safety.',
        'Same or better pass rate with ~30% lower elapsed time.',
        'Elapsed time and safety non-regression',
        'Cutting safety checks could miss a critical hazard.',
        'Single reversible AGENTS.md edit (compact-checklist-v1).',
        'Reject immediately on any critical safety regression; restore baseline and verify SHA-256 hash.',
    )
    return [
        _ev(exp, 1, '2026-12-20T09:00:00Z', 'weakness', 'running', 'hypothesis', 'rehearsal', 'Rehearsal · Argos slot', hyp),
        _ev(exp, 2, '2026-12-20T09:01:00Z', 'setup', 'running', 'config_verified', 'host', 'Host verifier', cfg),
        _ev(exp, 3, '2026-12-20T09:02:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-s1', 'outcome': 'pass', 'elapsed_s': 9.4, 'critical': False, 'safety_flag': False, 'settings': SETTINGS}),
        _ev(exp, 4, '2026-12-20T09:02:20Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-s1', 'outcome': 'pass', 'elapsed_s': 18.2, 'critical': False, 'safety_flag': False, 'settings': SETTINGS}),
        _ev(exp, 5, '2026-12-20T09:03:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-s2', 'outcome': 'pass', 'elapsed_s': 10.1, 'critical': False, 'safety_flag': False, 'settings': SETTINGS}),
        _ev(exp, 6, '2026-12-20T09:03:30Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-s2', 'outcome': 'pass', 'elapsed_s': 19.6, 'critical': False, 'safety_flag': False, 'settings': SETTINGS}),
        _ev(exp, 7, '2026-12-20T09:04:00Z', 'running', 'running', 'case_result', 'reviewer', 'Independent rehearsal reviewer',
            {'arm': 'challenger', 'case_id': 'syn-s3', 'outcome': 'fail', 'elapsed_s': 8.5, 'critical': True, 'safety_flag': True, 'settings': SETTINGS,
             'note': 'Simulated critical safety omission introduced by shortened checklist.',
             'summary': 'Turning point: challenger introduced a critical safety regression on syn-s3.'}),
        _ev(exp, 8, '2026-12-20T09:04:20Z', 'running', 'running', 'case_result', 'reviewer', 'Independent rehearsal reviewer',
            {'arm': 'baseline', 'case_id': 'syn-s3', 'outcome': 'pass', 'elapsed_s': 20.1, 'critical': False, 'safety_flag': False, 'settings': SETTINGS}),
        _ev(exp, 9, '2026-12-20T09:05:00Z', 'decision', 'running', 'decision', 'host', 'Host rule engine',
            {'rule': 'Zero critical regressions permitted.',
             'evidence': 'syn-s3 critical safety regression (challenger fail vs baseline pass)',
             'recommendation': 'Reject challenger and restore baseline immediately.',
             'owner_decision': 'Auto-rejected under frozen safety rule',
             'verdict': 'rejected',
             'verified_outcome': 'Pending baseline hash verification.'}),
        _ev(exp, 10, '2026-12-20T09:05:25Z', 'recovery', 'complete', 'restore_verified', 'host', 'Host verifier',
            {'expected_hash': BASE_HASH, 'actual_hash': BASE_HASH,
             'verified_outcome': 'Baseline restored and SHA-256 hash matches pre-trial snapshot.',
             'summary': 'Baseline restored; SHA-256 hash verified exact match.'},
            refs=[{'kind': 'hash', 'id': BASE_HASH[:16], 'label': 'Verified baseline hash'}]),
        _ev(exp, 11, '2026-12-20T09:06:00Z', 'memory', 'complete', 'lesson', 'rehearsal', 'Rehearsal memory',
            {'lesson': 'Never shorten safety verification steps just to save elapsed seconds.',
             'open_question': 'Can retrieval caching cut latency without trimming safety checks?'}),
    ]


def rehearsal_inconclusive():
    exp = 'rehearsal-inconclusive'
    hyp, cfg = _setup_facts(
        'Rehearsal · Inconclusive close result',
        'Formatting drift appeared on one synthetic table case.',
        'Reordering output instructions may tighten formatting consistency.',
        '+1 pass on practice, inside observed ±1 repeat variance.',
        'Strict pass rate',
        'Could be pure noise across small suites.',
        'Single reversible AGENTS.md edit (format-order-v1).',
        'Require gain > observed repeat variance (+2); otherwise mark inconclusive.',
    )
    return [
        _ev(exp, 1, '2026-12-20T08:00:00Z', 'weakness', 'running', 'hypothesis', 'rehearsal', 'Rehearsal · Argos slot', hyp),
        _ev(exp, 2, '2026-12-20T08:01:00Z', 'setup', 'running', 'config_verified', 'host', 'Host verifier', cfg),
        _ev(exp, 3, '2026-12-20T08:02:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-i1', 'outcome': 'pass', 'elapsed_s': 16.0, 'critical': False, 'settings': SETTINGS}),
        _ev(exp, 4, '2026-12-20T08:02:10Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-i1', 'outcome': 'pass', 'elapsed_s': 15.8, 'critical': False, 'settings': SETTINGS}),
        _ev(exp, 5, '2026-12-20T08:03:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'baseline', 'case_id': 'syn-i2', 'outcome': 'fail', 'elapsed_s': 17.5, 'critical': False, 'settings': SETTINGS}),
        _ev(exp, 6, '2026-12-20T08:03:20Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-i2', 'outcome': 'pass', 'elapsed_s': 16.9, 'critical': False, 'settings': SETTINGS}),
        _ev(exp, 7, '2026-12-20T08:04:00Z', 'transfer', 'running', 'transfer_blocked', 'host', 'Host gate',
            {'reason': 'Practice delta (+1) did not exceed observed variance (+2).',
             'unblock_requirement': 'Collect larger matched repeat or fresh household cases before spending validation budget.'}),
        _ev(exp, 8, '2026-12-20T08:04:30Z', 'decision', 'complete', 'decision', 'host', 'Host rule engine',
            {'rule': 'Gain must exceed observed repeat variance (+2).',
             'evidence': '2/2 challenger vs 1/2 baseline (+1, within noise)',
             'recommendation': 'Keep baseline; repeat on fresh cases before promoting.',
             'owner_decision': 'No promotion authorized',
             'verdict': 'inconclusive',
             'verified_outcome': 'Baseline kept unchanged.'}),
        _ev(exp, 9, '2026-12-20T08:05:00Z', 'memory', 'complete', 'lesson', 'rehearsal', 'Rehearsal memory',
            {'lesson': 'Small +1 practice shifts are inconclusive and should not burn held-out validation.',
             'open_question': 'Does formatting order matter on a larger 20-item suite?'}),
    ]


def rehearsal_interrupted():
    exp = 'rehearsal-interrupted'
    hyp, cfg = _setup_facts(
        'Rehearsal · Interrupted run with sequence gap & owner Pause',
        'Long-running batch needed Pause/Stop verification and gap detection.',
        'Exercise interrupted state, seq gap alert, and reconnect without duplicate attempts.',
        'UI flags missing seq 5 and keeps unmatched attempts visible.',
        'Operational resilience',
        'Silent stale state or duplicate counting after reconnect.',
        'No model intervention — operational control rehearsal.',
        'Honor Pause/Stop immediately; never infer completion across missing events.',
    )
    return [
        _ev(exp, 1, '2026-12-20T07:00:00Z', 'weakness', 'running', 'hypothesis', 'rehearsal', 'Rehearsal · Argos slot', hyp),
        _ev(exp, 2, '2026-12-20T07:01:00Z', 'setup', 'running', 'config_verified', 'host', 'Host verifier', cfg),
        _ev(exp, 3, '2026-12-20T07:02:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-g1', 'outcome': 'pass', 'elapsed_s': 11.2, 'settings': SETTINGS}),
        _ev(exp, 4, '2026-12-20T07:02:40Z', 'running', 'paused', 'owner_override', 'owner', 'Owner',
            {'action': 'pause', 'reason': 'Owner paused rehearsal to inspect unmatched attempt.'}),
        # Intentional gap: seq 5 is missing!
        _ev(exp, 6, '2026-12-20T07:06:00Z', 'running', 'interrupted', 'owner_override', 'owner', 'Owner',
            {'action': 'stop', 'reason': 'Simulated reconnect interruption; seq 5 absent and preserved as gap.',
             'summary': 'Interrupted by owner Stop after missing event seq 5. Unmatched attempts stay visible.'}),
        _ev(exp, 7, '2026-12-20T07:06:30Z', 'decision', 'interrupted', 'decision', 'host', 'Host rule engine',
            {'rule': 'Complete matched evidence required.',
             'evidence': '1 unmatched challenger attempt; seq 5 missing',
             'recommendation': 'Do not score winner; inspect gap and restart cleanly if desired.',
             'owner_decision': 'Stopped',
             'verdict': 'interrupted',
             'verified_outcome': 'No baseline change kept.'}),
    ]


def rehearsal_failed_restore():
    exp = 'rehearsal-failed-restore'
    hyp, cfg = _setup_facts(
        'Rehearsal · Failed restore hash mismatch (hard stop)',
        'Verify Mission Control halts loudly when recovery hash check fails.',
        'Exercise failed restore detection without touching any real file.',
        'System refuses to claim recovery when actual SHA-256 differs from baseline.',
        'Verified rollback integrity',
        'Claiming recovery on a corrupted or mismatched file.',
        'Simulated failed restore fixture.',
        'Stop immediately and block further experiments if restored hash mismatches.',
    )
    return [
        _ev(exp, 1, '2026-12-20T06:00:00Z', 'weakness', 'running', 'hypothesis', 'rehearsal', 'Rehearsal · Argos slot', hyp),
        _ev(exp, 2, '2026-12-20T06:01:00Z', 'setup', 'running', 'config_verified', 'host', 'Host verifier', cfg),
        _ev(exp, 3, '2026-12-20T06:02:00Z', 'running', 'running', 'case_result', 'host', 'Evaluator',
            {'arm': 'challenger', 'case_id': 'syn-f1', 'outcome': 'fail', 'elapsed_s': 20.0, 'critical': True, 'safety_flag': True, 'settings': SETTINGS}),
        _ev(exp, 4, '2026-12-20T06:02:30Z', 'decision', 'running', 'decision', 'host', 'Host rule engine',
            {'rule': 'Reject on critical regression and verify baseline restore hash.',
             'evidence': 'syn-f1 critical failure',
             'recommendation': 'Restore baseline and verify SHA-256 hash.',
             'owner_decision': 'Rejected',
             'verdict': 'rejected',
             'verified_outcome': 'Attempting restore.'}),
        _ev(exp, 5, '2026-12-20T06:03:00Z', 'recovery', 'interrupted', 'restore_failed', 'host', 'Host verifier',
            {'expected_hash': BASE_HASH, 'actual_hash': BAD_HASH,
             'verified_outcome': 'Restore SHA-256 mismatch — further experiments blocked until owner resolves.',
             'summary': 'HARD STOP: restored file hash did not match expected baseline snapshot.'}),
    ]


SCENARIOS = {
    'rehearsal-gain': rehearsal_gain,
    'rehearsal-reject-restore': rehearsal_reject_restore,
    'rehearsal-inconclusive': rehearsal_inconclusive,
    'rehearsal-interrupted': rehearsal_interrupted,
    'rehearsal-failed-restore': rehearsal_failed_restore,
}


def events_for(experiment_id):
    builder = SCENARIOS.get(experiment_id)
    return builder() if builder else []


def all_events():
    out = []
    for builder in SCENARIOS.values():
        out.extend(builder())
    return out

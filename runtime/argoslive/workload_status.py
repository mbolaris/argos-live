"""Independent evaluation evidence and controller lifecycle presentation."""
from pathlib import Path
from .results import Store
from .workload_recovery import level
from .pull_jobs import read_json


def phases(home, reservation, result=None, *, active=False):
    result = result if isinstance(result, dict) else {}
    campaign = result.get('campaign') if isinstance(result.get('campaign'), dict) else {}
    # Publish saved evidence while the controller is still running, and recover
    # its display after a host restart without depending on a final SDK reply.
    if not campaign.get('saved_evaluation_ids'):
        try:
            turn = read_json(Path(home) / '.local/state/argos-live/workload/controller-turn.json')
            if (turn.get('parent_id'), turn.get('generation')) == (reservation.get('id'), reservation.get('generation')):
                tools = turn.get('tools') or []
                evaluations = [(i, row['result_id']) for i, row in enumerate(tools)
                               if row.get('kind') == 'evaluation' and row.get('state') == 'completed'
                               and isinstance(row.get('result_id'), str)]
                audited = bool(evaluations) and any(i > evaluations[-1][0] and
                    row.get('kind') == 'audit' and row.get('status') == 'verified' and
                    row.get('passed') is True for i, row in enumerate(tools))
                campaign = {'saved_evaluation_ids': [row[1] for row in evaluations],
                            'audit_status': 'verified' if audited else 'pending'}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
    ids = campaign.get('saved_evaluation_ids')
    ids = ids if isinstance(ids, list) else []
    verified, incomplete, invalid = [], [], []
    store = Store(Path(home) / '.local/share/argos-live/results')
    for run_id in ids[:32]:
        try:
            run = store.load(run_id)
            if run.get('state') == 'completed' and run.get('coverage', {}).get('complete') is True:
                verified.append(run_id)
            else:
                incomplete.append(run_id)
        except (OSError, ValueError, TypeError):
            invalid.append(run_id)
    audited = campaign.get('audit_status') == 'verified'
    evaluation = ('completed_verified' if verified and audited and not invalid and not incomplete else
                  'saved_unverified' if verified else 'eval_failed' if incomplete or invalid else 'not_run')
    controller = ('running' if active else 'controller_timeout' if
                  str(result.get('failure_code') or '').endswith('-timeout') else
                  'incomplete' if result.get('status') == 'incomplete' or level(reservation) else
                  'completed' if result.get('status') == 'completed' else 'idle')
    quarantine = level(reservation)
    state = ('eval_passed_controller_incomplete' if evaluation == 'completed_verified' and
             controller in ('incomplete', 'controller_timeout') else controller)
    return {'evaluation_status': evaluation, 'verified_evaluation_ids': verified if audited else [],
            'controller_status': controller, 'phase_status': state,
            'reservation_status': {'soft_quarantine': 'soft_quarantined',
                                   'hard_quarantine': 'hard_quarantined'}.get(quarantine,
                                      reservation.get('state', 'released')),
            'quarantine_level': quarantine}

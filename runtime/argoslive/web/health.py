"""What needs the owner's attention, in one short list shared by every page.

Read-only. Each item names one failure and the page that shows it. Old trouble
does not keep the light on: a run problem clears when the same kind of run later
finishes, and after a week. A failed restore stays until a newer experiment
finishes cleanly, because the assistant's settings may not be what they were.
"""
from datetime import datetime, timedelta, timezone

RECENT = timedelta(days=7)
LIMIT = 8


def _when(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _family(row):
    # "Model comparison · challenge" and "Model comparison" are the same runner at different steps.
    return str(row.get('title') or '').split(' · ', 1)[0].strip().lower()


def _runs(rows, now):
    dated = [(row, _when(row.get('updated'))) for row in rows]
    finished = {}
    for row, when in dated:
        if when and row.get('status') == 'complete':
            finished[_family(row)] = max(when, finished.get(_family(row), when))
    for row, when in dated:
        if row.get('status') not in ('stale', 'incomplete') or not when or now - when > RECENT:
            continue
        if finished.get(_family(row), when) > when:
            continue
        done, total = row.get('completed'), row.get('total')
        progress = f' It got through {done} of {total}.' if total and done is not None else ''
        yield dict(kind='run', view='watch', when=row.get('updated'),
                   title='A test run stopped before it finished', name=str(row.get('title') or '')[:80],
                   detail=('The run stopped reporting.' if row['status'] == 'stale'
                           else 'The run ended early.') + progress)


def _experiments(experiments, now):
    live = [(row, _when(row.get('last_event_at'))) for row in experiments if not row.get('synthetic_rehearsal')]
    settled = [when for row, when in live if when and row.get('state') == 'complete' and
               row.get('verdict') != 'restore_failed' and row.get('restore_verified') is not False]
    for row, when in live:
        unrestored = row.get('verdict') == 'restore_failed' or row.get('restore_verified') is False
        stopped = row.get('state') in ('interrupted', 'stale') or row.get('verdict') == 'interrupted'
        if not unrestored and not stopped or when and any(other > when for other in settled):
            continue
        if not unrestored and (not when or now - when > RECENT):
            continue
        yield dict(kind='experiment', view='evolution', when=row.get('last_event_at'),
                   title='An experiment could not put the settings back' if unrestored
                         else 'An experiment stopped before it finished',
                   name=str(row.get('title') or '')[:80],
                   detail='Check that the assistant still has the settings you expect.' if unrestored
                          else 'It has no result, so nothing should be read into it.')


def check(*, startup=None, campaign=None, rows=(), evolution=None, gaps=(), now=None):
    """Return {state, items}: 'attention' if anything failed, 'unknown' if a check could not run, else 'ok'."""
    now = now or datetime.now(timezone.utc)
    items = []
    if (startup or {}).get('phase') == 'failed':
        items.append(dict(kind='assistant', view='settings', when=None, name='',
                          title='The assistant did not start', detail='Open Settings to see why and try again.'))
    campaign = campaign or {}
    # recovery_required is also true while another test simply runs, so it needs a stopped campaign and no live run.
    # A test started outside this app has no row, but its reservation names a process that is still alive.
    busy = campaign.get('active') is True or campaign.get('workload_running') is True or any(row.get('status') == 'running' for row in rows)
    if (campaign.get('phase') == 'recovery-failed' or campaign.get('can_recover') is True or
            campaign.get('cross_boot_recovery_pending') is True or
            campaign.get('recovery_required') is True and not busy):
        items.append(dict(kind='campaign', view='selfImprove', when=None, name='',
                          title='A test round is stuck', detail='No new tests can start until it is recovered.'))
    elif campaign.get('phase') == 'failed':
        items.append(dict(kind='campaign', view='selfImprove', when=None, name='',
                          title='The last test round failed', detail='Argos is back on its usual model. Open it to see why.'))
    if evolution:
        items.extend(_experiments(evolution.get('experiments') or [], now))
        if evolution.get('corrupt_lines'):
            items.append(dict(kind='log', view='evolution', when=None, name='',
                              title='Part of the experiment log cannot be read',
                              detail='Some past experiments may be missing from the list.'))
    items.extend(_runs(rows, now))
    return dict(state='attention' if items else 'unknown' if gaps else 'ok',
                items=items[:LIMIT], count=len(items), unchecked=list(gaps))

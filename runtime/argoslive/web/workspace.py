"""Read-only Mission Control summary shared by the desktop and private monitor."""
from datetime import datetime, timezone
import socket
from argoslive.web.climb_history import active_proposal, timeline
from pathlib import Path

from argoslive import evaluation_context, evolution, game_mode
from argoslive.web import activity, arena_view, health, practice_view

ASSETS = {f'/{name}': (name, mime + '; charset=utf-8')
          for name, mime in (('workspace.js', 'text/javascript'), ('workspace.css', 'text/css'),
                             ('home.js', 'text/javascript'), ('places.css', 'text/css'),
                             ('play.js', 'text/javascript'), ('models.js', 'text/javascript'))}
# Home, Play and Models are the everyday places.
for _page in ('home', 'play', 'models'):
    ASSETS[f'/{_page}'] = (f'{_page}.html', 'text/html; charset=utf-8')
ASSETS['/deck'] = ASSETS['/home']  # The retired Flight deck. Old bookmarks open Home.
ASSETS.update({'/arena': ('arena.html', 'text/html; charset=utf-8'),
               '/arena.js': ('arena.js', 'text/javascript; charset=utf-8'),
               '/arena.css': ('arena.css', 'text/css; charset=utf-8'),
               '/evolution': ('evolution.html', 'text/html; charset=utf-8'),
               '/evolution.js': ('evolution.js', 'text/javascript; charset=utf-8'),
               '/evolution.css': ('evolution.css', 'text/css; charset=utf-8')})


def _reviews(rows, ledger):
    for row in rows:
        scores = []
        for review in ledger:
            if review['run_id'] != row['id']:
                continue
            scores.append(f"{review['model']} ({review['review_kind']}) · "
                          f"{review['pass']} passed, {review['partial']} partial, "
                          f"{review['fail']} failed, {review['critical_failures']} critical")
        if scores:
            row['score'] = ' / '.join(scores)


def _monitor(rows, monitor):
    for result in monitor.get('recent_results', [])[:5]:
        if not result.get('complete'):
            continue
        row = dict(id=result['run_id'], title=result['suite'], model=result['model'],
                   updated=result['created'], status='complete', issues=0,
                   completed=result.get('scored_total'), total=result.get('scored_total'))
        if result.get('scored_total') and result.get('correct') is not None:
            row['score'] = f"{result['correct']} of {result['scored_total']} correct"
            if result.get('personal_best'):
                row['score'] += ' · Personal best'
        rows.append(row)
    current = monitor.get('activity')
    if current or monitor.get('concurrent'):
        current = current or {}
        rows.append(dict(id=current.get('kind', 'concurrent'),
                         title=current.get('title') or current.get('label') or 'Multiple desktop evaluations',
                         model=current.get('model') or 'See Watch', status='running',
                         completed=current.get('completed'), total=current.get('total'),
                         updated=datetime.now(timezone.utc).isoformat(), issues=0))


def campaign_now(campaign):
    """How far a running campaign is, or None. Counts only: no question, answer or score."""
    if campaign.get('active') is not True:
        return None
    progress = campaign.get('progress') if isinstance(campaign.get('progress'), dict) else {}
    runs = progress.get('evaluation_runs') if isinstance(progress.get('evaluation_runs'), list) else []
    run = runs[-1] if runs and isinstance(runs[-1], dict) else {}
    steps = progress.get('campaign_steps') if isinstance(progress.get('campaign_steps'), list) else []

    def count(value):
        return value if type(value) is int and value >= 0 else None
    limit, number = count(campaign.get('evaluation_limit')), count(run.get('round_number'))
    done, total, elapsed = count(run.get('completed')), count(run.get('total')), count(campaign.get('elapsed_seconds'))
    left = None
    if limit and number and total and done is not None and elapsed and number <= limit and done <= total:
        share = (number - 1 + done / total) / limit
        if share >= .08:  # The first few questions say little about the pace.
            left = round(elapsed * (1 - share) / share)
    return dict(suite=campaign.get('measurement_suite'), run=number, runs=limit, completed=done, total=total,
                changed=any(isinstance(step, dict) and step.get('tool') == 'edit' and step.get('step_status') == 'changed'
                            for step in steps),
                seconds_left=left)


def experimenting(server):
    """True while a campaign is measuring a change it made. False when that cannot be read."""
    try:
        campaign = server.proctor_campaign.snapshot() if server.proctor_campaign else {}
        return (campaign_now(campaign) or {}).get('changed') is True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def snapshot(server, watch=None):
    rows = activity.snapshot()['runs']
    gaps = []
    try:
        _reviews(rows, practice_view.snapshot()['runs'])
    except (OSError, ValueError, TypeError, KeyError):
        gaps.append('Practice reviews unavailable.')
    try:
        if watch:
            _monitor(rows, watch(server))
        elif hasattr(server, 'benchmarks'):
            recent = []
            for run in server.benchmarks.listing()['runs'][:5]:
                if run['kind'] == 'ability':
                    recent.append(dict(run_id=run['id'], suite=run['suite_version'], model=run['model'],
                                       created=run['created'], complete=run['state'] in ('complete', 'completed'),
                                       scored_total=run['summary']['total'], correct=run['summary']['correct']))
            lab = server.lab.snapshot() if server.lab else {}
            arena = lab.get('arena') or {}
            current = dict(kind=lab.get('run_id') or 'lab', model=lab.get('model'), title='Desktop evaluation',
                           completed=arena.get('completed'), total=arena.get('total')) if lab.get('active') else None
            concurrent = []
            if current is None:
                from argoslive.web.remote_monitor import running_now  # Imported late: it also uses this module.
                current, concurrent = running_now(server)
            _monitor(rows, {'recent_results': recent, 'activity': current, 'concurrent': concurrent})
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError):
        gaps.append('Desktop results unavailable.')
    try:
        startup = server.startup.snapshot() if server.startup else {}
    except (OSError, ValueError, AttributeError):
        startup = {}
        gaps.append('Assistant status unavailable.')
    try:
        campaign = server.proctor_campaign.snapshot() if server.proctor_campaign else {}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        campaign = {}
    # Chat answers with the main assistant's model, which need not be the test model.
    test_model = startup.get('model')
    assistant = evaluation_context.chat_model(getattr(server, 'owner_home', None) or Path.home()) or test_model
    arena_data = None
    try:
        snap = arena_view.snapshot()
        arena_data = dict(summary=snap.get('summary'), checked=snap.get('checked'),
                          available=snap.get('available'))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        gaps.append('Arena summary unavailable.')
    evo_summary = evo_snap = None
    try:
        owner_home = getattr(server, 'owner_home', None)
        testing = (campaign_now(campaign) or {}).get('changed') is True
        evo_snap = evolution.snapshot(owner_home, include_rehearsals=True, experimenting=testing)
        exps = evo_snap.get('experiments') or []
        # Tries whose saved runs show both sides of the keep rule. A skipped proposal is not one.
        measured = [item for item in exps if not item.get('synthetic_rehearsal') and item.get('verdict') and item.get('keep_check')]
        evo_summary = dict(
            has_live_experiments=evo_snap.get('has_live_experiments', False),
            count=len(exps),
            corrupt_lines=evo_snap.get('corrupt_lines', 0),
            measured=len(measured),
            kept=sum(item['verdict'] == 'kept' for item in measured),
            since=min((item['last_event_at'] for item in measured if item.get('last_event_at')), default=None),
            latest=exps[0] if exps else None,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        gaps.append('Evolution summary unavailable.')
    attention = health.check(startup=startup, campaign=campaign, rows=rows, evolution=evo_snap, gaps=gaps)
    game = getattr(server, 'game_mode', None)
    playing = game.snapshot() if game else {'on': game_mode.on(getattr(server, 'owner_home', None) or Path.home())}
    rows.sort(key=lambda r: (r['status'] == 'running', r['updated'] or ''), reverse=True)
    if not rows:
        summary = 'No evaluation records found. Start a mission or check the archive mounts.'
    else:
        top = rows[0]
        summary = {
            'running': 'Evaluation in progress. Counts track work completed. Scores appear after grading.',
            'complete': 'Run finished. Open the activity details for recorded results.' if top.get('score')
                        else 'Run finished. No grade is linked to this record yet.',
            'stale': 'The runner stopped reporting. Check Practice before restarting a test.',
            'incomplete': 'The latest record is incomplete. Check Practice for the last reported step.',
        }.get(top['status'], 'Check the latest evaluation record.')
    return dict(host=socket.gethostname(), assistant=assistant, testModel=test_model,
                assistantReady=startup.get('gateway_ready') is True, runs=rows[:20],
                experiments=timeline(Path.home()),
                activeExperiment=active_proposal(Path.home()),
                arena=arena_data,
                evolution=evo_summary,
                campaign=campaign_now(campaign),
                health=attention,
                gameMode=playing,
                summary=' '.join([summary] + gaps))

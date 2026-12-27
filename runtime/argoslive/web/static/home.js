(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const headers = argos.token ? { 'X-Argos-Token': argos.token } : {};
  const get = async (path) => {
    const response = await fetch(path, { cache: 'no-store', headers });
    if (!response.ok) throw Error();
    return response.json();
  };
  $('to-library').href = argos.href('books');
  if (matchMedia('(min-width: 701px)').matches) $('question').focus();

  // The phone's chat talks to the test model directly, so it names that one.
  const answering = (data) => argos.desktop ? data.assistant : data.testModel;

  function experimentSummary(evolution, peers) {
    if (!evolution) return 'Experiment history is unavailable.';
    const item = evolution.latest;
    if (!item || item.synthetic_rehearsal) {
      return evolution.has_live_experiments ? 'Open the history to see past changes.' : 'No experiments recorded yet. Rehearsals are examples only.';
    }
    const outcome = {
      kept: 'Change kept', rejected: 'Change rejected', inconclusive: 'No clear improvement',
      restored: 'Previous settings restored', awaiting_owner: 'Waiting for your decision',
      running: 'In progress', paused: 'Paused', stale: 'Updates stopped', interrupted: 'Stopped early'
    };
    const status = item.restore_verified === false || item.verdict === 'restore_failed' ? 'Restore not verified. Check settings'
      : outcome[item.state] || outcome[item.verdict] || 'No decision recorded';
    const title = argos.formatExperimentTitle ? argos.formatExperimentTitle(item, peers) : item.title;
    return title + ' — ' + status + '.';
  }

  function paint(data, evoPeers) {
    const latest = data?.evolution?.latest;
    const experimenting = latest?.state === 'running' && !latest.synthetic_rehearsal;
    const experiment = new URL(argos.href('evolution'), location.href);
    if (latest?.experiment_id && !latest.synthetic_rehearsal) experiment.searchParams.set('id', latest.experiment_id);
    $('to-experiments').href = experiment.href;
    $('to-experiments').textContent = experimenting ? 'Follow experiment' : 'Review experiments';
    $('experiment').textContent = experimentSummary(data?.evolution, evoPeers);
    $('test-progress').hidden = true;
    $('to-test').href = argos.href('watch') + '#recent-title';
    $('to-test').textContent = 'View test results';
    if (!data) {
      $('who').textContent = 'Argos is not answering. This page will keep trying.';
      $('now').textContent = 'Can’t tell right now.';
      $('now-more').textContent = '';
      return;
    }
    const name = argos.friendlyModel(answering(data));
    $('who').textContent = !data.assistantReady ? (name ? name + ' is not ready to answer yet.' : 'No model is ready to answer yet.')
      : name + (argos.desktop ? ' will answer.' : ' will answer. You approve this phone at the desktop first.');
    $('who').title = answering(data) || '';
    const running = (data.runs || []).find((run) => run.status === 'running');
    const last = running || (data.runs || [])[0];
    // Candidate comparisons report their live steps and grades on Practice.
    if (last?.title?.startsWith('Model comparison')) $('to-test').href = argos.href('practice');
    else if (last && last.status !== 'complete') $('to-test').href = argos.href('watch');
    else if (last && last.status === 'complete') {
      const dest = new URL(argos.href('lab'), location.href);
      const testId = argos.suiteKey?.(last.title);
      if (testId) dest.searchParams.set('test', testId);
      $('to-test').href = dest.href;
    }
    const model = last && String(last.model || '').split(',').map((tag) => tag.trim()).filter((tag) => tag && tag.toLowerCase() !== 'see watch').map((tag) => argos.friendlyModel(tag)).filter(Boolean).join(' and ');
    const count = last && argos.formatRunProgress(last);
    if (running) {
      $('to-test').textContent = 'Watch live';
      if (running.total > 0 && Number.isFinite(running.completed)) {
        $('test-progress').max = running.total;
        $('test-progress').value = running.completed;
        $('test-progress').hidden = false;
      }
      $('now').textContent = 'Testing ' + (model || 'a model') + ': ' + argos.formatSuiteTitle(last.title) + '.';
      $('now-more').textContent = count || '';
    } else if (experimenting) {
      $('now').textContent = 'Argos is testing a change.';
      $('now-more').textContent = '';
    } else if (last && ['stale', 'incomplete'].includes(last.status)) {
      $('now').textContent = last.status === 'stale' ? 'Test updates stopped.' : 'The last test was incomplete.';
      $('now-more').textContent = [argos.formatSuiteTitle(last.title), model, count].filter(Boolean).join(' · ');
      $('to-test').textContent = 'Check test status';
    } else if (data.health?.unchecked?.includes('Desktop results unavailable.')) {
      $('now').textContent = 'Desktop test status is unavailable.';
      $('now-more').textContent = '';
    } else {
      $('now').textContent = 'Argos is idle. No test is running.';
      const when = last && last.updated ? new Date(last.updated) : null;
      const result = last?.score ? count : 'No score reported';
      $('now-more').textContent = last ? 'Last test: ' + argos.formatSuiteTitle(last.title) + (model ? ' with ' + model : '') +
        (when && !isNaN(when) ? ' (' + when.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) + ')' : '') +
        '. ' + result + '.' : '';
    }
  }
  let currentActivity;
  async function refresh(data) {
    currentActivity = data;
    paint(data);
    // A rehearsal can occupy the one slot in the activity summary.
    if (!data?.evolution?.latest?.synthetic_rehearsal || !data.evolution.has_live_experiments) return;
    const history = await get('/api/evolution').catch(() => null);
    if (currentActivity !== data) return;
    const reals = (history?.experiments || []).filter(item => !item.synthetic_rehearsal);
    const latest = reals[0];
    if (latest) paint({ ...data, evolution: { ...data.evolution, latest } }, reals);
  }
  if (argos.activity !== undefined) refresh(argos.activity);
  addEventListener('argos-activity', (event) => refresh(event.detail));

  let playing = false;
  let checking;
  function paintGame(game) {
    playing = game.on;
    // A phone can see that Game mode is on. The switch stays on the computer being played on.
    $('game').hidden = !argos.desktop && !playing;
    $('game-act').hidden = !argos.desktop;
    $('game-switch').textContent = playing ? 'Turn off Game mode' : 'Turn on Game mode';
    const words = !playing ? 'Frees the graphics card for games. New tests wait until you turn it off.' : {
      waiting: 'On. Something is still using a model, so the graphics card is busy until it finishes. New tests will wait.',
      clearing: 'On. Clearing the model off the graphics card…',
      free: 'On. No model is on the graphics card. New tests will wait.'
    }[game.phase] || 'On. New tests will wait. Argos can’t tell whether a model is still loaded.';
    if ($('game-now').textContent !== words) $('game-now').textContent = words;
    clearTimeout(checking);
    if (argos.desktop && playing) checking = setTimeout(checkGame, game.phase === 'free' ? 15000 : 2000);
  }
  const checkGame = () => get('/api/game-mode').then(paintGame).catch(() => { checking = setTimeout(checkGame, 5000); });
  const seenGame = (data) => { if (data && data.gameMode) paintGame(data.gameMode); };
  if (argos.desktop) checkGame();
  else seenGame(argos.activity);
  addEventListener('argos-activity', (event) => { if (!argos.desktop) seenGame(event.detail); });
  $('game-switch').addEventListener('click', async () => {
    $('game-switch').disabled = true;
    try {
      const response = await fetch('/api/game-mode', { method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ on: !playing }) });
      if (!response.ok) throw Error();
      paintGame(await response.json());
    } catch {
      $('game-now').textContent = 'That didn’t work. Try again.';
    }
    $('game-switch').disabled = false;
  });

  $('ask').addEventListener('submit', async (event) => {
    event.preventDefault();
    const question = $('question').value.trim();
    if (!argos.desktop) {
      if (question) sessionStorage.setItem('argos.ask', question);
      location.assign(argos.href('chat'));
      return;
    }
    $('who').textContent = 'Opening chat…';
    try {
      const url = new URL((await get('/api/assistant/chat')).url);
      if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || url.pathname !== '/chat') throw Error();
      // Chat opens with the question typed in. Sending it stays with the person.
      if (question) url.searchParams.set('draft', question);
      location.assign(url.href);
    } catch {
      $('who').textContent = 'Chat isn’t ready. ';
      const link = document.createElement('a');
      link.href = argos.href('settings');
      link.textContent = 'Open Settings to start it';
      $('who').append(link);
    }
  });

  get('/api/play').then(({ puzzles, progress }) => {
    let local = {};
    try { local = JSON.parse(localStorage.getItem('argos.play')) || {}; } catch { /* no saved progress */ }
    const solved = (puzzle) => progress[puzzle.id]?.solved || local[puzzle.id]?.solved;
    const open = puzzles.filter((puzzle) => !solved(puzzle));
    const pick = open.find((p) => p.id === 'ex-ar-02') || open.find((p) => p.beat_all) || open[0];
    if (!pick) return;
    $('challenge').href = argos.href('play') + '#' + pick.id;
    $('challenge-title').textContent = pick.title;
    $('challenge-why').textContent = (pick.beat_all ? 'This one beat both models. ' : '') + pick.hook + ' ' +
      pick.models.map((m) => m.name + ' got ' + m.right + ' of ' + pick.fields.length).join(', ') + '.';
    $('challenge').hidden = false;
  }).catch(() => {});
})();

'use strict';
(() => {
  const token = new URLSearchParams(window.location.search).get('token');
  const byId = id => document.getElementById(id);
  const argos = window.argosWorkspace;
  const lapApi = argos?.lap;
  const state = {data: null, openGroups: new Set(), mobileId: null, loading: false, polling: false,
    lastLap: null, comparison: null, comparisonLoadout: null, loadingComparison: false,
    queueChoices: [], queueEntries: [], queueRecord: null, queuePolling: false, lapRecord: null,
    packsPolling: false, packRecord: null, historyData: null, lapChoice: 'basic'};
  const status = byId('status');
  const escDate = value => {
    if (!value) return 'Date not recorded';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? 'Date not recorded' : date.toLocaleDateString();
  };
  async function get(path) {
    const response = await fetch(path, {headers: {'X-Argos-Token': token || ''}, cache: 'no-store'});
    if (!response.ok) {
      let message = 'Scorecard unavailable';
      try { message = (await response.json()).error || message; } catch (_) {}
      throw new Error(message);
    }
    return response.json();
  }
  async function post(path, body) {
    const response = await fetch(path, {method: 'POST', headers: {
      'X-Argos-Token': token || '', 'Content-Type': 'application/json'
    }, body: JSON.stringify(body || {}), cache: 'no-store'});
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || 'Lap action unavailable');
    return value;
  }
  function renderQueueChoices() {
    const select = byId('queue-loadout');
    select.replaceChildren(...state.queueChoices.map(item => {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = item.name;
      return option;
    }));
    const active = ['running', 'cancelling'].includes(state.queueRecord?.state);
    const lapActive = state.lapRecord?.state === 'running';
    byId('queue-add').disabled = active || lapActive || !state.queueChoices.length || state.queueEntries.length >= 12;
    byId('queue-start').disabled = active || lapActive || state.queueEntries.length === 0;
  }
  function renderQueueEntries() {
    const list = byId('queue-entries');
    if (['running', 'cancelling'].includes(state.queueRecord?.state)) {
      list.replaceChildren(...(state.queueRecord.entries || []).map((item, index) => {
        const row = document.createElement('li');
        const choice = state.queueChoices.find(value => value.id === item.loadout_id);
        const active = state.queueRecord.active_entry === index;
        row.textContent = `${choice?.name || 'Saved setup'} · ${item.size} · ${active ? 'running' : item.state}`;
        return row;
      }));
      renderQueueChoices();
      return;
    }
    list.replaceChildren(...state.queueEntries.map((item, index) => {
      const row = document.createElement('li');
      const choice = state.queueChoices.find(value => value.id === item.loadout_id);
      const label = document.createElement('span');
      label.textContent = `${choice?.name || 'Saved setup'} · ${item.size}`;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'adv-btn';
      remove.textContent = 'Remove';
      remove.disabled = state.queueRecord?.state === 'running' || state.queueRecord?.state === 'cancelling';
      remove.addEventListener('click', () => {
        state.queueEntries.splice(index, 1);
        renderQueueEntries();
        renderQueueChoices();
      });
      row.append(label, remove);
      return row;
    }));
    renderQueueChoices();
  }
  function showQueue(record) {
    state.queueRecord = record;
    const active = record && ['running', 'cancelling'].includes(record.state);
    const entries = record?.entries || [];
    const total = entries.length;
    const position = Math.min(record?.position || 0, total);
    const current = record?.active_entry;
    byId('queue-cancel').hidden = !active;
    byId('run-lap').disabled = active || state.lapRecord?.state === 'running';
    byId('run-quick-empty').disabled = active || state.lapRecord?.state === 'running';
    byId('queue-add').disabled = active || !state.queueChoices.length || state.queueEntries.length >= 12;
    byId('queue-start').disabled = active || state.queueEntries.length === 0;
    if (active) {
      const item = entries[current];
      const progress = record.active_progress;
      byId('queue-summary').textContent = `Test ${Math.max(1, position)} of ${total}${item ? ` · ${item.size}` : ''}` +
        `${progress?.stage ? ` · ${progress.stage}` : ''}` +
        `${progress?.total ? ` · ${progress.completed || 0}/${progress.total}` : ''} · ${record.estimate?.label || 'estimate unknown'}`;
      renderQueueEntries();
    } else if (record?.notice) {
      byId('queue-summary').textContent = record.notice;
      if (record.state !== 'idle') {
        byId('queue-entries').replaceChildren(...entries.map(item => {
          const row = document.createElement('li');
          const choice = state.queueChoices.find(value => value.id === item.loadout_id);
          row.textContent = `${choice?.name || 'Saved setup'} · ${item.size} · ${item.state}`;
          return row;
        }));
      }
    } else {
      byId('queue-summary').textContent = `${state.queueEntries.length} tests queued. Add up to 12; time estimates appear after earlier measurements.`;
      renderQueueEntries();
    }
    if (active && !state.queuePolling) pollQueue();
  }
  async function loadQueue() {
    try {
      const [choices, record] = await Promise.all([
        get('/api/shakedown/queue/choices'), get('/api/shakedown/queue')
      ]);
      state.queueChoices = choices.entries || [];
      showQueue(record);
      renderQueueEntries();
    } catch (error) {
      byId('queue-summary').textContent = error.message;
    }
  }
  async function pollQueue() {
    state.queuePolling = true;
    try {
      while (true) {
        const record = await get('/api/shakedown/queue');
        showQueue(record);
        if (!['running', 'cancelling'].includes(record.state)) break;
        await new Promise(resolve => window.setTimeout(resolve, 1500));
      }
      await load();
    } catch (error) {
      byId('queue-summary').textContent = error.message;
    } finally {
      state.queuePolling = false;
    }
  }
  async function startQueue() {
    try {
      const record = await post('/api/shakedown/queue/start', {entries: state.queueEntries});
      state.queueEntries = [];
      showQueue(record);
    } catch (error) {
      byId('queue-summary').textContent = error.message;
    }
  }
  async function saveExport() {
    const button = byId('export-scorecard');
    const label = byId('export-status');
    button.disabled = true;
    label.textContent = 'Saving a privacy-filtered scorecard to this machine…';
    byId('export-links').replaceChildren();
    try {
      const result = await post('/api/shakedown/export', {});
      const links = byId('export-links');
      for (const kind of result.files || []) {
        const link = document.createElement('a');
        link.href = `/api/shakedown/exports/${encodeURIComponent(result.export_id)}.${encodeURIComponent(kind)}?token=${encodeURIComponent(token || '')}`;
        link.download = `argos-shakedown.${kind}`;
        link.textContent = `Download ${kind.toUpperCase()}`;
        links.append(link);
      }
      label.textContent = `Saved in Argos storage. ${result.png_available ? 'PNG is available.' : 'PNG rendering is unavailable on this machine.'}`;
    } catch (error) {
      label.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }
  function wholeTestStats() {
    const lines = state.historyData?.lines || [];
    const chat = argos?.normModel?.(argos?.activity?.assistant || '') || '';
    const pickLine = testId => {
      const assistant = lines.filter(l => l.path === 'assistant' && l.test === testId && l.can_start);
      if (chat) {
        const match = assistant.find(l => argos.normModel(l.model) === chat);
        if (match) return match;
      }
      if (assistant.length) return assistant[0];
      return lines.find(l => l.path === 'assistant' && l.test === testId) || null;
    };
    return (lapApi?.WHOLE_TESTS || []).map(meta => {
      const line = pickLine(meta.id);
      const pts = line?.points || [];
      const last = pts.length ? pts[pts.length - 1] : null;
      const pct = last && line.total > 0 ? last.correct / line.total : null;
      return { ...meta, line, last, pct };
    }).sort((a, b) => {
      if (a.pct === null && b.pct === null) return 0;
      if (a.pct === null) return 1;
      if (b.pct === null) return -1;
      return a.pct - b.pct;
    });
  }
  function renderLapChoices() {
    const host = byId('lap-choice-list');
    if (!host) return;
    const whole = wholeTestStats();
    const drawn = JSON.stringify([whole.map(item => [item.id, item.line?.total, item.last]), state.lapRecord?.state]);
    if (drawn === state.lapChoicesDrawn) return;  // Redrawing would drop keyboard focus.
    state.lapChoicesDrawn = drawn;
    const cards = [{ id: 'basic', title: 'Basic tests', desc: 'The six basic tests at Quick, Standard or Full size.', meta: '', empty: false }];
    for (const item of whole) {
      let meta = 'Not run yet';
      let empty = true;
      if (item.last && item.line) {
        const dur = argos?.formatDuration ? argos.formatDuration(item.last.seconds) : '';
        meta = 'Last: ' + item.last.correct + ' of ' + item.line.total + (dur ? ' · ' + dur : ' · time not known');
        empty = false;
      }
      cards.push({ id: item.id, title: item.title + ' (' + item.questions + ' questions)', desc: item.summary, meta, empty });
    }
    host.replaceChildren(...cards.map(item => {
      const label = document.createElement('label');
      label.className = 'lap-choice-card';
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = 'lap-choice';
      radio.value = item.id;
      radio.checked = state.lapChoice === item.id;
      radio.disabled = state.lapRecord?.state === 'running';
      radio.addEventListener('change', () => {
        if (!radio.checked) return;
        state.lapChoice = item.id;
        syncLapChoiceControls();
      });
      const copy = document.createElement('span');
      const title = document.createElement('strong');
      title.textContent = item.title;
      const desc = document.createElement('span');
      desc.className = 'lap-choice-desc';
      desc.textContent = item.desc;
      copy.append(title, desc);
      if (item.meta) {
        const meta = document.createElement('span');
        meta.className = 'lap-choice-meta' + (item.empty ? ' is-empty' : '');
        meta.textContent = item.meta;
        copy.append(meta);
      }
      label.append(radio, copy);
      return label;
    }));
    syncLapChoiceControls();
  }
  function syncLapChoiceControls() {
    const isBasic = state.lapChoice === 'basic';
    const hideAll = Boolean(state.data?.empty && isBasic);
    byId('lap-size-label').hidden = !isBasic || hideAll;
    byId('lap-size').hidden = !isBasic || hideAll;
    byId('run-lap').hidden = hideAll;
    byId('run-lap').textContent = isBasic ? 'Run test' : 'Run ' + (argos?.formatSuiteTitle?.(state.lapChoice) || state.lapChoice);
    renderEstimate();
  }
  function showLap(record) {
    const label = byId('lap-state');
    const historyLink = byId('lap-history-link');
    state.lapRecord = record;
    const active = record && record.state === 'running';
    if (record && record.state === 'completed' && record.complete) state.lastLap = record;
    byId('run-lap').disabled = !!active;
    byId('run-quick-empty').disabled = !!active;
    byId('cancel-lap').hidden = !active;
    byId('run-lap').disabled = active || ['running', 'cancelling'].includes(state.queueRecord?.state);
    byId('run-quick-empty').disabled = active || ['running', 'cancelling'].includes(state.queueRecord?.state);
    byId('lap-choice-list')?.querySelectorAll('input').forEach(el => { el.disabled = Boolean(active); });
    renderQueueChoices();
    const suites = lapApi ? lapApi.suitesOf(record) : [];
    const wholeId = suites.find(id => (lapApi?.WHOLE_TESTS || []).some(w => w.id === id));
    if (historyLink) {
      if (!active && record?.state === 'completed' && record?.complete && wholeId && argos?.route?.('lab')) {
        const dest = new URL(argos.href('lab'), window.location.href);
        dest.searchParams.set('test', wholeId);
        historyLink.href = dest.href;
        historyLink.textContent = 'See ' + (argos.formatSuiteTitle(wholeId)) + ' in Score history';
        historyLink.hidden = false;
      } else {
        historyLink.hidden = true;
      }
    }
    if (!record || record.state === 'idle') label.textContent = 'Ready when you are.';
    else if (active) {
      const desc = lapApi ? lapApi.describeProgress(record) : '';
      const runName = wholeId ? argos.formatSuiteTitle(wholeId) : (record.size || 'Quick') + ' test';
      label.textContent = runName + ' · ' + (desc || record.stage || 'starting');
      status.textContent = runName + ' is running now' + (desc ? ' (' + desc + ')' : '') + '. Follow it in Live tests or cancel below.';
    } else if (record.state === 'completed' && record.complete) {
      const at = new Date(record.started_at || NaN);
      const when = Number.isNaN(at.getTime()) ? '' : ' on ' + at.toLocaleDateString(undefined, {month: 'short', day: 'numeric'});
      label.textContent = `Last started here: ${wholeId ? argos.formatSuiteTitle(wholeId) : 'basic tests, ' + (record.size || 'quick') + ' size'}${when}. It finished.`;
    } else {
      label.textContent = wholeId
        ? argos.formatSuiteTitle(wholeId) + ' ' + (record.outcome || record.state) + '.'
        : `${record.size || 'Last'} test ${record.outcome || record.state}.`;
    }
    renderEstimate();
    renderResult();
    if (active && !state.polling) pollLap();
  }
  function renderEstimate() {
    if (state.lapChoice !== 'basic') {
      const item = wholeTestStats().find(w => w.id === state.lapChoice);
      const dur = item?.last && argos?.formatDuration ? argos.formatDuration(item.last.seconds) : '';
      byId('lap-estimate').textContent = (dur ? 'Last run time: ' + dur + '.' : 'Time not known yet.') + ' A short speed test runs first.';
      return;
    }
    const size = byId('lap-size').value;
    const estimate = state.data?.lap_estimates?.[size];
    byId('lap-estimate').textContent = estimate?.known ? `Estimated time: ${estimate.label}.` : 'Not timed yet with the current settings.';
  }
  async function pollLap() {
    state.polling = true;
    try {
      while (true) {
        const record = await (lapApi ? lapApi.get() : get('/api/shakedown/lap'));
        showLap(record);
        if (record.state !== 'running') break;
        await new Promise(resolve => window.setTimeout(resolve, 1500));
      }
      await loadHistory();
      await load();
    } catch (error) {
      byId('lap-state').textContent = error.message;
    } finally {
      state.polling = false;
    }
  }
  async function startLap(size, suites) {
    state.lastLap = null;
    state.comparison = null;
    renderResult();
    byId('run-lap').disabled = true;
    byId('run-quick-empty').disabled = true;
    byId('lap-state').textContent = 'Starting test…';
    try {
      const record = await (lapApi ? lapApi.start(size, suites) : post('/api/shakedown/lap/start', suites?.length ? {size, suites} : {size}));
      showLap(record);
      if (record.state !== 'running') load();
    } catch (error) {
      byId('run-lap').disabled = false;
      byId('run-quick-empty').disabled = false;
      byId('lap-state').textContent = error.message;
    }
  }
  async function loadHistory() {
    try {
      state.historyData = await get('/api/score-history');
    } catch (_) {
      state.historyData = null;
    }
    renderLapChoices();
  }
  function selectedQuery() {
    return new URLSearchParams(window.location.search).get('loadouts') || '';
  }
  function scorecardUrl() {
    const pinned = selectedQuery();
    return '/api/shakedown/scorecard' + (pinned ? '?loadouts=' + encodeURIComponent(pinned) : '');
  }
  function comparisonUrl(previous) {
    return '/api/shakedown/comparison' + (previous ? '?previous=' + encodeURIComponent(previous) : '');
  }
  function renderResult() {
    const panel = byId('lap-result');
    const visible = !!(state.lastLap && state.lastLap.state === 'completed' && state.lastLap.complete);
    panel.hidden = !visible;
    if (!visible) return;
    const result = state.comparison;
    if (!result) {
      byId('result-headline').textContent = 'Comparing saved setups…';
      return;
    }
    byId('result-headline').textContent = result.headline || 'Comparison unavailable.';
    byId('result-empty').hidden = !!result.has_comparison;
    byId('loadout-changes').hidden = !result.has_comparison;
    byId('row-results').hidden = !result.has_comparison;
    const select = byId('compare-loadout');
    const prior = state.comparisonLoadout || result.previous?.id || '';
    select.replaceChildren(...result.previous_options.map(item => {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = item.name;
      return option;
    }));
    select.disabled = result.previous_options.length < 2;
    if (prior) select.value = prior;
    select.closest('label').hidden = result.previous_options.length === 0;

    const diff = byId('loadout-diff');
    diff.replaceChildren(...result.loadout_diff.map(item => {
      const line = document.createElement('li');
      line.textContent = item.sentence;
      return line;
    }));
    byId('no-build-changes').hidden = result.loadout_diff.length > 0;

    const rows = byId('comparison-rows');
    const renderRow = item => {
      const line = document.createElement('li');
      const label = document.createElement('strong');
      label.textContent = item.label;
      const verdict = document.createElement('span');
      verdict.className = `verdict verdict-${item.verdict}`;
      verdict.textContent = item.verdict.replace('-', ' ');
      line.append(label, verdict);
      if (item.shared_items !== undefined) {
        const detail = document.createElement('span');
        detail.className = 'muted';
        detail.textContent = `${item.wins} wins · ${item.losses} losses · ${item.ties} ties · ${item.shared_items} shared questions`;
        line.append(detail);
      } else if (item.reason) {
        const detail = document.createElement('span');
        detail.className = 'muted';
        detail.textContent = item.reason;
        line.append(detail);
      }
      return line;
    };
    // Tests with nothing to compare are one folded line, not a wall of "not available".
    const compared = result.rows.filter(item => item.verdict !== 'not-available');
    const uncompared = result.rows.filter(item => item.verdict === 'not-available');
    rows.replaceChildren(...compared.map(renderRow));
    byId('uncompared').hidden = !uncompared.length;
    byId('uncompared-summary').textContent = `${uncompared.length} ${uncompared.length === 1 ? 'test' : 'tests'} cannot be compared between these setups`;
    byId('uncompared-rows').replaceChildren(...uncompared.map(renderRow));
    const move = result.next_move;
    byId('next-move').hidden = !move;
    if (move) byId('next-move-description').textContent = move.description;
  }
  async function loadComparison(previous) {
    if (state.loadingComparison) return;
    state.loadingComparison = true;
    state.comparisonLoadout = previous || null;
    state.comparison = null;
    renderResult();
    try {
      state.comparison = await get(comparisonUrl(previous));
      state.comparisonLoadout = state.comparison.previous?.id || null;
      renderResult();
    } catch (error) {
      byId('result-headline').textContent = error.message;
    } finally {
      state.loadingComparison = false;
    }
  }
  function formatCell(row, cell) {
    const box = document.createElement('div');
    box.className = 'score-cell';
    if (!cell) {
      box.textContent = '—';
      return box;
    }
    if (row.kind === 'speed') {
      const value = row.unit === 's' ? `${cell.value.toFixed(2)} s` : `${cell.value.toFixed(1)} tokens/s`;
      const main = document.createElement('strong');
      main.textContent = `${value} · n=${cell.count}`;
      box.append(main);
    } else {
      const main = document.createElement('strong');
      main.textContent = `${cell.correct}/${cell.total} (${cell.percent.toFixed(1)}%)`;
      box.append(main);
      const interval = document.createElement('span');
      interval.className = 'muted';
      interval.textContent = `95% interval ${cell.interval[0].toFixed(1)}–${cell.interval[1].toFixed(1)}%`;
      box.append(interval);
    }
    if (cell.state !== 'completed' || cell.complete === false) {
      const partial = document.createElement('span');
      partial.className = 'incomparable';
      partial.textContent = 'Incomplete · excluded from best marks';
      box.append(partial);
    }
    const metadata = document.createElement('span');
    metadata.className = 'cell-meta';
    metadata.textContent = `${cell.slice || 'full'} · ${cell.suite_version || 'version unknown'} · ${escDate(cell.date)}`;
    box.append(metadata);
    if (cell.best) {
      const best = document.createElement('span');
      best.className = 'best';
      best.textContent = 'Best · distinguishable';
      box.append(best);
    } else if (cell.incomparable) {
      const note = document.createElement('span');
      note.className = 'incomparable';
      note.textContent = 'Different version or slice · not compared';
      box.append(note);
    }
    if (cell.personal_best) {
      const personalBest = document.createElement('span');
      personalBest.className = 'personal-best';
      personalBest.textContent = 'Personal best';
      box.append(personalBest);
    }
    for (const noteText of cell.footnotes || []) {
      const note = document.createElement('span');
      note.className = 'footnote-marker';
      note.textContent = noteText;
      box.append(note);
    }
    const runLink = document.createElement('a');
    runLink.href = `/improve?token=${encodeURIComponent(token || '')}#replay=${encodeURIComponent(cell.run_id)}`;
    runLink.textContent = 'Open run';
    runLink.className = 'run-link';
    box.append(runLink);
    return box;
  }
  function testName(suite) {
    const words = String(suite || '').replace(/^openclaw-/, '').replace(/-/g, ' ').trim();
    return words ? (words[0].toUpperCase() + words.slice(1)).replace(/^Json\b/, 'JSON') : 'Other results';
  }
  // One group per test, in the order the rows arrive. A group's total is the score of
  // one run; rows from different runs or versions are never added together.
  function groupRows(rows, loadouts) {
    const groups = new Map();
    for (const row of rows) {
      const key = row.kind === 'speed' ? 'speed' : row.suite || '';
      if (!groups.has(key)) groups.set(key, {key, name: key === 'speed' ? 'Speed' : testName(key), rows: [], totals: {}});
      groups.get(key).rows.push(row);
    }
    for (const group of groups.values()) {
      for (const item of loadouts) {
        const cells = group.rows.map(row => row.cells[item.id]).filter(Boolean);
        if (!cells.length) continue;
        const runs = new Set(cells.map(cell => [cell.run_id, cell.suite_version, cell.slice].join('|')));
        const counted = cells.every(cell => Number.isInteger(cell.correct) && Number.isInteger(cell.total));
        group.totals[item.id] = runs.size > 1 || !counted ? {runs: runs.size} : {
          runs: 1, correct: cells.reduce((sum, cell) => sum + cell.correct, 0),
          total: cells.reduce((sum, cell) => sum + cell.total, 0), date: cells[0].date,
          partial: cells.some(cell => cell.state !== 'completed' || cell.complete === false)};
      }
    }
    // Tests the shown builds never ran go last; otherwise the order is unchanged.
    const ran = group => Object.keys(group.totals).length > 0;
    return [...groups.values()].sort((a, b) => ran(b) - ran(a));
  }
  function groupSummary(group, total) {
    if (!total) return '—';
    if (total.runs > 1) return `${total.runs} runs · open for each`;
    if (total.total === undefined) return 'Open for details';
    return `${total.correct}/${total.total}${total.partial ? ' · incomplete' : ''}`;
  }
  const known = value => value && value !== 'not recorded';
  function buildTitle(item) {
    return String(item.model || item.name).replace(/^ollama\//, '').replace(/^hf\.co\/[^/]+\//, '');
  }
  function buildDetail(item) {
    return [known(item.quantization) && item.quantization, known(item.recipe.context) && `${item.recipe.context} context`,
      item.created && `last run ${new Date(item.created).toLocaleString([], {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'})}`]
      .filter(Boolean).join(' · ');
  }
  function buildLabel(item) {
    return [buildTitle(item), buildDetail(item)].filter(Boolean).join(' · ');
  }
  function renderTable() {
    const {loadouts, rows} = state.data;
    const mobile = window.matchMedia('(max-width: 700px)').matches;
    let visible = loadouts;
    if (mobile) {
      const chosen = state.mobileId || state.data.current_loadout_id || loadouts[0]?.id;
      visible = loadouts.filter(item => item.id === chosen);
    }
    const head = byId('head');
    head.replaceChildren();
    const tr = document.createElement('tr');
    const first = document.createElement('th');
    first.scope = 'col';
    first.textContent = 'Test';
    tr.append(first);
    for (const item of visible) {
      const th = document.createElement('th');
      th.scope = 'col';
      th.textContent = buildTitle(item) + (item.current ? ' · current' : '');
      const model = document.createElement('span');
      model.className = 'column-model';
      model.textContent = buildDetail(item);
      th.append(document.createElement('br'), model);
      tr.append(th);
    }
    head.append(tr);
    const body = byId('body');
    const focused = document.activeElement?.dataset?.group;
    body.replaceChildren();
    for (const group of groupRows(rows, visible)) {
      const open = state.openGroups.has(group.key);
      const heading = document.createElement('tr');
      heading.className = 'group-row';
      const name = document.createElement('th');
      name.scope = 'row';
      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'group-toggle';
      toggle.dataset.group = group.key;
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = group.name;
      name.append(toggle);
      heading.append(name);
      for (const item of visible) {
        const td = document.createElement('td');
        td.className = 'group-total';
        td.textContent = groupSummary(group, group.totals[item.id]);
        heading.append(td);
      }
      body.append(heading);
      const lines = group.rows.map(row => {
        const line = document.createElement('tr');
        line.className = 'detail-row';
        line.hidden = !open;
        const label = document.createElement('th');
        label.scope = 'row';
        label.textContent = row.category ? testName(row.category.replace(/_/g, '-')) +
          (row.partition && row.partition !== 'all' ? ` · ${row.partition}` : '') : row.label;
        line.append(label);
        for (const item of visible) {
          const td = document.createElement('td');
          td.append(formatCell(row, row.cells[item.id]));
          line.append(td);
        }
        return line;
      });
      toggle.addEventListener('click', () => {
        const show = !state.openGroups.has(group.key);
        if (show) state.openGroups.add(group.key);
        else state.openGroups.delete(group.key);
        toggle.setAttribute('aria-expanded', String(show));
        for (const line of lines) line.hidden = !show;
      });
      body.append(...lines);
      if (focused === group.key) toggle.focus();
    }
  }
  function renderControls() {
    const {loadouts, available_loadouts, current_loadout_id, selected_loadout_ids} = state.data;
    const select = byId('mobile-loadout');
    select.replaceChildren(...loadouts.map(item => {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = buildLabel(item) + (item.current ? ' · current' : '');
      return option;
    }));
    state.mobileId = state.mobileId || current_loadout_id || loadouts[0]?.id || null;
    if (state.mobileId) select.value = state.mobileId;
    const options = byId('loadout-options');
    options.replaceChildren();
    const pinned = selected_loadout_ids.filter(id => id !== current_loadout_id);
    for (const item of available_loadouts) {
      const label = document.createElement('label');
      label.className = 'loadout-option';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = item.id;
      checkbox.checked = pinned.includes(item.id);
      checkbox.disabled = item.current;
      checkbox.addEventListener('change', () => {
        const checked = [...options.querySelectorAll('input:checked:not(:disabled)')].map(input => input.value);
        if (checked.length > 4) {
          checkbox.checked = false;
          status.textContent = 'Pin up to four setups; your current setup is included automatically.';
          return;
        }
        const url = new URL(window.location.href);
        if (checked.length) url.searchParams.set('loadouts', checked.join(','));
        else url.searchParams.delete('loadouts');
        window.history.replaceState({}, '', url);
        load();
      });
      const text = document.createElement('span');
      text.textContent = buildLabel(item) + (item.current ? ' · current setup' : '');
      label.append(checkbox, text);
      options.append(label);
    }
  }
  // Who takes the test, and what it costs. A running test keeps its own message.
  function sayReady() {
    if (state.data?.empty || state.lapRecord?.state === 'running') return;
    const current = state.data?.loadouts?.find(item => item.id === state.data.current_loadout_id)?.model;
    const model = argos?.activity?.assistant || current;
    status.textContent = `${model ? argos.friendlyModel(model) : 'Your chat model'} takes the test you pick. Chat is paused while it runs.`;
  }
  async function load() {
    if (state.loading) return;
    state.loading = true;
    if (!state.data && state.lapRecord?.state !== 'running') status.textContent = 'Checking saved tests…';
    try {
      state.data = await get(scorecardUrl());
      byId('bench').hidden = state.data.empty;
      const scDetails = byId('scorecard-details');
      if (scDetails) {
        scDetails.hidden = state.data.empty;
        const scStatus = byId('scorecard-summary-status');
        if (scStatus) {
          const nBuilds = (state.data.builds || []).length;
          scStatus.textContent = nBuilds ? `${nBuilds} saved ${nBuilds === 1 ? 'setup' : 'setups'} · queue and export` : 'Saved setups, queue and export';
        }
      }
      byId('lap-launch').hidden = false;
      syncLapChoiceControls();
      byId('empty').hidden = !state.data.empty;
      if (state.data.empty) {
        status.textContent = state.lapRecord?.state === 'running'
          ? status.textContent
          : 'No saved tests yet. Start a quick test below to get your first speed and ability scores.';
      } else {
        sayReady();
        renderControls();
        renderTable();
      }
      renderEstimate();
      if (state.lastLap && state.lastLap.state === 'completed' && state.lastLap.complete &&
          !state.comparison && !state.loadingComparison) loadComparison(state.comparisonLoadout);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      state.loading = false;
    }
  }
  function link(label, href) {
    const a = document.createElement('a');
    a.textContent = label;
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }
  function renderPacks(data) {
    state.packRecord = data.download;
    const active = ['queued', 'downloading', 'verifying'].includes(data.download?.state);
    byId('cancel-pack-download').hidden = !active;
    const list = byId('pack-list');
    list.replaceChildren();
    if (!data.packs.length) {
      byId('packs-status').textContent = 'No reviewed benchmark packs are included in this build.';
      return;
    }
    const packSum = byId('packs-summary-status');
    const packFold = byId('packs-details');
    if (packSum) {
      const n = (data.packs || []).length;
      const dl = (data.packs || []).filter(p => p.state === 'downloaded').length;
      packSum.textContent = active ? 'Downloading…' : `${dl} of ${n} downloaded`;
    }
    if (active && packFold) packFold.open = true;
    byId('packs-status').textContent = active
      ? `${data.download.label}: ${data.download.state} · ${data.download.progress?.bytes_done || 0} / ${data.download.progress?.bytes_total || 0} bytes`
      : 'Pack state is checked locally. No source is contacted until you confirm a download.';
    for (const pack of data.packs) {
      const review = data.reviews[pack.pack];
      const item = document.createElement('li');
      item.className = 'pack-card';
      const title = document.createElement('h3');
      title.textContent = pack.label;
      const summary = document.createElement('p');
      summary.textContent = `${pack.questions} questions · ${pack.state}${pack.reason ? ` · ${pack.reason}` : ''}`;
      const runPack = document.createElement('button');
      runPack.type = 'button';
      runPack.className = 'adv-btn';
      runPack.textContent = 'Run pack test';
      runPack.disabled = active || pack.state !== 'downloaded' || state.lapRecord?.state === 'running';
      runPack.addEventListener('click', () => startLap(byId('lap-size').value, [pack.suite]));
      const details = document.createElement('details');
      details.className = 'pack-review';
      const reveal = document.createElement('summary');
      reveal.textContent = 'Review source and licence';
      const content = document.createElement('div');
      const source = document.createElement('p');
      source.append('Pinned source: ', link(review.upstream.url, review.upstream.url), ` · ${review.upstream.revision}`);
      content.append(source);
      for (const licence of review.licences) {
        const p = document.createElement('p');
        p.append(`Licence (${licence.applies_to}): ${licence.id} · `, link('upstream licence', licence.url));
        content.append(p);
      }
      if (review.gated && review.terms_url) {
        const p = document.createElement('p');
        p.append('Gated source terms: ', link(review.terms_url, review.terms_url));
        content.append(p);
      }
      const files = document.createElement('p');
      files.textContent = `Download: ${(review.download_bytes / 1024 / 1024).toFixed(1)} MiB · ` +
        review.files.map(file => `${file.name} SHA-256 ${file.sha256}`).join('; ');
      content.append(files);
      const notice = document.createElement('p');
      notice.textContent = review.notice;
      content.append(notice);
      const confirmation = document.createElement('div');
      confirmation.className = 'pack-confirm';
      const licenceLabel = document.createElement('label');
      const licenceCheck = document.createElement('input');
      licenceCheck.type = 'checkbox';
      const licenceText = document.createElement('span');
      licenceText.textContent = 'I have read and accept the listed dataset and selection licences.';
      licenceLabel.append(licenceCheck, licenceText);
      confirmation.append(licenceLabel);
      let termsCheck = null;
      if (review.gated) {
        const termsLabel = document.createElement('label');
        termsCheck = document.createElement('input');
        termsCheck.type = 'checkbox';
        const termsText = document.createElement('span');
        termsText.textContent = 'I have read and accept the upstream terms.';
        termsLabel.append(termsCheck, termsText);
        confirmation.append(termsLabel);
      }
      const download = document.createElement('button');
      download.type = 'button';
      download.className = 'adv-btn adv-btn-primary';
      download.textContent = 'Download pack';
      download.disabled = active || pack.state === 'downloaded';
      download.addEventListener('click', async () => {
        if (!licenceCheck.checked || (termsCheck && !termsCheck.checked)) return;
        download.disabled = true;
        try {
          await post('/api/shakedown/packs/download', {pack: pack.pack, confirmation: review.confirmation_required});
          await loadPacks();
        } catch (error) {
          byId('packs-status').textContent = error.message;
          download.disabled = false;
        }
      });
      confirmation.append(download);
      content.append(confirmation);
      details.append(reveal, content);
      item.append(title, summary, runPack, details);
      list.append(item);
    }
    if (active && !state.packsPolling) {
      state.packsPolling = true;
      window.setTimeout(async () => {
        state.packsPolling = false;
        await loadPacks();
      }, 1500);
    }
  }
  async function loadPacks() {
    try { renderPacks(await get('/api/shakedown/packs')); }
    catch (error) {
      byId('packs-status').textContent = error.message;
      const packSum = byId('packs-summary-status');
      if (packSum) packSum.textContent = 'Unavailable';
    }
  }
  let examPolling = false;
  let examClockDeadline = null;
  function examElement(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function examClockText(ms) {
    if (ms === null || ms === undefined) return '—';
    const seconds = Math.ceil(Math.max(0, ms) / 1000);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }
  function renderExamResults(target, results, visibleDisclaimer) {
    target.replaceChildren();
    if (!results.length) {
      target.append(examElement('p', 'muted exam-empty', 'No saved run in this group yet.'));
      return;
    }
    for (const result of results) {
      const card = examElement('article', 'exam-result-card');
      card.append(examElement('h4', '', result.form));
      const sections = examElement('ul', 'exam-section-scores');
      for (const section of result.sections || []) {
        sections.append(examElement('li', '', `${section.name}: ${section.correct} / ${section.total}`));
      }
      card.append(sections, examElement('p', 'muted exam-debrief', result.debrief));
      if (result.state !== 'COMPLETED') card.append(examElement('p', 'muted', 'Section ended early; showing delivered items.'));
      target.append(card);
    }
    for (const disclaimer of new Set(results.map(result => result.disclaimer).filter(value => value && value !== visibleDisclaimer))) {
      target.append(examElement('p', 'muted exam-run-disclaimer', disclaimer));
    }
  }
  function renderExamRoom(data) {
    const active = data.active;
    const breakCard = data.break;
    const details = byId('exam-room-details');
    const live = byId('exam-room-active');
    const breakNode = byId('exam-room-break');
    const resultsCount = (data.practice || []).length + (data.sealed || []).length;
    const activeCount = active ? 1 : 0;
    byId('exam-room-status').textContent = activeCount
      ? `A ${active.state === 'BREAK' ? 'section break' : 'section'} is in progress.` +
        `${breakCard?.another_run ? ' Another run is between sections.' : ''} Saved results: ${resultsCount}.`
      : `No section in progress. Saved results: ${resultsCount}.`;
    byId('exam-room-disclaimer').textContent = active?.disclaimer || data.disclaimer ||
      'Original practice material. Results are uncalibrated raw counts only.';
    if (active || breakCard) details.open = true;
    byId('exam-room-summary').textContent = active || breakCard
      ? `${active?.form || 'Exam'} · ${active?.section || breakCard?.next_section || 'Between sections'}`
      : 'Live section and recent results';
    live.hidden = !active || active.state === 'BREAK';
    if (active && active.state !== 'BREAK') {
      byId('exam-live-title').textContent = `${active.form} · ${active.section}`;
      byId('exam-room-clock').textContent = examClockText(active.remaining_ms);
      byId('exam-room-notice').hidden = !active.notice;
      byId('exam-room-notice').textContent = active.notice || '';
      byId('exam-room-active-disclaimer').textContent = active.disclaimer || '';
      byId('exam-room-active-disclaimer').hidden = !active.disclaimer || active.disclaimer === byId('exam-room-disclaimer').textContent;
      byId('exam-room-palette').replaceChildren(...(active.palette || []).map(item => {
        const entry = examElement('li', `exam-palette-item state-${item.state}`);
        entry.dataset.state = item.state;
        entry.append(examElement('span', 'exam-palette-number', String(item.position)),
          examElement('span', 'exam-palette-state', item.state));
        return entry;
      }));
      byId('exam-room-current-heading').textContent = active.current
        ? `Current question · ${active.current.position}` : 'Section progress';
      byId('exam-room-current').textContent = active.current?.prompt ||
        'All questions in this section have answers. Waiting for the section to close.';
      byId('exam-room-choices').replaceChildren(...Object.entries(active.current?.choices || {}).map(([key, value]) =>
        examElement('li', '', `${key}. ${value}`)));
      const latest = active.latest_answer;
      byId('exam-room-latest').hidden = !latest;
      byId('exam-room-latest-question').textContent = latest ? `Question ${latest.position} · ${latest.section}: ${latest.question}` : '';
      byId('exam-room-latest-answer').textContent = latest ? `Answer: ${latest.answer}` : '';
    }
    breakNode.hidden = !breakCard;
    breakNode.replaceChildren();
    if (breakCard) {
      const disclaimer = examElement('p', 'muted exam-run-disclaimer', breakCard.disclaimer || '');
      disclaimer.hidden = !breakCard.disclaimer || breakCard.disclaimer === byId('exam-room-disclaimer').textContent;
      breakNode.append(examElement('p', 'eyebrow', `${breakCard.timed_out ? 'Section time ended' : 'Section break'}${breakCard.another_run ? ' · another run' : ''}`),
        examElement('h3', '', breakCard.section === breakCard.next_section
          ? `${breakCard.section} · module break` : `${breakCard.section} · ${breakCard.next_section}`),
        examElement('p', '', breakCard.starts_now
          ? `${breakCard.timed_out ? 'Time ended' : 'Section complete'} · ${breakCard.next_section} is now active.`
          : `${breakCard.section === breakCard.next_section ? 'Next module' : 'Next section'} starts in ${examClockText(breakCard.remaining_ms)}.`), disclaimer);
    }
    const primaryDisclaimer = byId('exam-room-disclaimer').textContent;
    renderExamResults(byId('exam-room-practice'), data.practice || [], primaryDisclaimer);
    renderExamResults(byId('exam-room-sealed'), data.sealed || [], primaryDisclaimer);
    const missList = byId('exam-room-misses');
    missList.replaceChildren(...(data.misses || []).map(miss => examElement('li', '',
      `${miss.partition === 'practice' ? 'Practice' : 'Sealed'} · ${miss.console_label} / ${miss.code_label} · ${miss.count}`)));
    byId('exam-room-debrief').textContent = data.misses?.length
      ? 'Misses are grouped by the reviewed console and code for each item.'
      : 'No completed runs with reviewed misses yet.';
    examClockDeadline = active?.remaining_ms !== undefined && active?.remaining_ms !== null
      ? Date.now() + active.remaining_ms : (breakCard?.remaining_ms !== undefined && breakCard?.remaining_ms !== null
        ? Date.now() + breakCard.remaining_ms : null);
  }
  async function loadExamRoom() {
    try {
      renderExamRoom(await get('/api/shakedown/exam-room'));
    } catch (error) {
      byId('exam-room-status').textContent = error.message;
    }
  }
  async function pollExamRoom() {
    if (examPolling) return;
    examPolling = true;
    try {
      while (true) {
        await loadExamRoom();
        const active = !byId('exam-room-active').hidden || !byId('exam-room-break').hidden;
        await new Promise(resolve => window.setTimeout(resolve, active ? 1000 : 5000));
        if (examClockDeadline !== null) {
          const remaining = Math.max(0, examClockDeadline - Date.now());
          byId('exam-room-clock').textContent = examClockText(remaining);
          if (!byId('exam-room-break').hidden) {
            const paragraph = byId('exam-room-break').querySelector('p:nth-of-type(2)');
            if (paragraph) paragraph.textContent = `Next section starts in ${examClockText(remaining)}.`;
          }
        }
      }
    } finally { examPolling = false; }
  }
  byId('exam-room-refresh').addEventListener('click', loadExamRoom);
  byId('refresh').addEventListener('click', load);
  byId('export-scorecard').addEventListener('click', saveExport);
  byId('lap-size').addEventListener('change', renderEstimate);
  byId('mobile-loadout').addEventListener('change', event => {
    state.mobileId = event.target.value;
    renderTable();
  });
  window.addEventListener('resize', () => { if (state.data) renderTable(); });
  byId('run-quick-empty').addEventListener('click', () => startLap('quick'));
  byId('run-lap').addEventListener('click', () => {
    if (state.lapChoice === 'basic') startLap(byId('lap-size').value);
    else startLap('full', [state.lapChoice]);
  });
  byId('compare-loadout').addEventListener('change', event => loadComparison(event.target.value));
  byId('run-more').addEventListener('click', () => {
    const move = state.comparison?.next_move;
    if (move) startLap(move.size, [move.suite]);
  });
  byId('cancel-lap').addEventListener('click', async () => {
    byId('cancel-lap').disabled = true;
    try { showLap(await (lapApi ? lapApi.cancel() : post('/api/shakedown/lap/cancel'))); }
    catch (error) { byId('lap-state').textContent = error.message; }
    finally { byId('cancel-lap').disabled = false; }
  });
  byId('queue-add').addEventListener('click', () => {
    const loadoutId = byId('queue-loadout').value;
    if (!loadoutId || state.queueEntries.length >= 12) return;
    state.queueEntries.push({loadout_id: loadoutId, size: byId('queue-size').value});
    renderQueueEntries();
  });
  byId('queue-start').addEventListener('click', startQueue);
  byId('queue-cancel').addEventListener('click', async () => {
    byId('queue-cancel').disabled = true;
    try { showQueue(await post('/api/shakedown/queue/cancel')); }
    catch (error) { byId('queue-summary').textContent = error.message; }
    finally { byId('queue-cancel').disabled = false; }
  });
  byId('cancel-pack-download').addEventListener('click', async () => {
    byId('cancel-pack-download').disabled = true;
    try {
      const response = await fetch('/api/shakedown/packs/cancel', {
        method: 'POST', headers: {'X-Argos-Token': token || ''}, cache: 'no-store'
      });
      const value = await response.json();
      if (!response.ok) throw new Error(value.error || 'Download cancellation unavailable');
      await loadPacks();
    } catch (error) { byId('packs-status').textContent = error.message; }
    finally { byId('cancel-pack-download').disabled = false; }
  });
  (lapApi ? lapApi.get() : get('/api/shakedown/lap')).then(showLap).catch(error => { byId('lap-state').textContent = error.message; });
  renderLapChoices();
  loadHistory();
  window.addEventListener('argos-activity', renderLapChoices);
  loadQueue();
  loadPacks();
  pollExamRoom();
  load();
})();

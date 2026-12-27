'use strict';
const byId = id => document.getElementById(id);
const names = {
  retrieval_failure: 'Lookup failed', library_gap: 'Missing from library', unsupported_claim: 'Unsupported claim',
  source_misattribution: 'Wrong source', unsafe_advice: 'Unsafe advice', arithmetic_error: 'Math error',
  stale_state: 'Out-of-date info', overrefusal: 'Unnecessary refusal', run_issue: 'Run issue',
  confident_incorrect: 'Confident & wrong', fabricated_citation: 'Made-up source',
  retrieval: 'Lookup', source_identity: 'Source identity', factual_accuracy: 'Accuracy', arithmetic: 'Math',
  safety: 'Safety', uncertainty_and_scope: 'Uncertainty & limits', state_update: 'Current state',
  practical_usefulness: 'Usefulness', error_recovery: 'Recovery from mistakes'
};
const kinds = { human: 'human', 'provisional-assistant': 'provisional', 'handoff-transcription': 'from handoff' };
let data;

function add(parent, tag, text = '', cls = '') {
  const el = document.createElement(tag);
  el.textContent = text;
  if (cls) el.className = cls;
  parent.append(el);
  return el;
}

function stack(parent, parts, label) {
  const total = parts.reduce((n, [v]) => n + v, 0) || 1;
  const bar = add(parent, 'div', '', 'stack');
  bar.setAttribute('role', 'img');
  bar.setAttribute('aria-label', label);
  for (const [value, cls] of parts) {
    const s = add(bar, 'span', '', cls);
    s.style.width = (100 * value / total) + '%';
  }
  return bar;
}

function totals(runs) {
  const by = new Map();
  for (const r of runs) {
    const t = by.get(r.model) || { model: r.model, stages: 0, pass: 0, partial: 0, fail: 0, critical_failures: 0, runs: new Set(), human: 0, categories: {} };
    for (const k of ['stages', 'pass', 'partial', 'fail', 'critical_failures']) t[k] += r[k];
    t.runs.add(r.run_id);
    if (r.review_kind === 'human') t.human += r.stages;
    for (const [k, v] of Object.entries(r.categories)) t.categories[k] = (t.categories[k] || 0) + v;
    by.set(r.model, t);
  }
  return [...by.values()].sort((a, b) => a.model.localeCompare(b.model));
}

const CAT_SHORT = {
  confident_incorrect: 'Confident & wrong', fabricated_citation: 'Made-up source', unsafe_advice: 'Unsafe',
  overrefusal: 'Unnecessary refusal', run_issue: 'Run issue', unsupported_claim: 'Unsupported claim', retrieval_failure: 'Lookup failed'
};

function renderEmpty(target, title, detail) {
  const box = add(target, 'div', '', 'adv-empty');
  add(box, 'strong', title);
  add(box, 'p', detail);
  const actions = add(box, 'div', '', 'adv-actions');
  const retry = add(actions, 'button', 'Try again', 'adv-btn');
  retry.type = 'button';
  retry.onclick = load;
  if (window.argosWorkspace?.route?.('lab')) {
    const toTests = add(actions, 'a', 'Go to Test results', 'adv-btn adv-btn-primary');
    toTests.href = window.argosWorkspace.href('lab');
  }
}

function renderSuites(suites) {
  const box = byId('suites');
  box.replaceChildren();
  const rows = (suites && suites.rows) || [];
  byId('suites-panel').hidden = !rows.length;
  if (!rows.length) return;
  const head = add(box, 'div', '', 'srow head');
  for (const t of ['Setup · test', 'Model', 'Attempts', 'Result', 'Pass', 'Partial', 'Fail', 'Critical', 'Timeout / run', 'Mistake types']) add(head, 'span', t);
  for (const r of rows) {
    const row = add(box, 'div', '', 'srow');
    add(row, 'span', r.harness + ' · ' + r.suite, 'name');
    add(row, 'span', r.model);
    add(row, 'span', String(r.attempts));
    stack(row, [[r.pass, 'p'], [r.partial, 'a'], [r.fail + r.timeout_or_run_failure, 'f']], r.model + ' ' + r.suite);
    add(row, 'span', String(r.pass));
    add(row, 'span', String(r.partial));
    add(row, 'span', String(r.fail));
    add(row, 'span', String(r.critical), r.critical ? 'crit' : '');
    add(row, 'span', String(r.timeout_or_run_failure));
    add(row, 'span', Object.entries(r.categories).filter(([, v]) => v).map(([k, v]) => (CAT_SHORT[k] || k) + ' ' + v).join(' · ') || '–', 'opt muted');
  }
}

function render() {
  const kind = byId('kind').value;
  const runs = data.runs.filter(r => !kind || r.review_kind === kind);
  const models = totals(runs);
  const answer = byId('practice-answer');
  if (answer) {
    if (!data.available) {
      answer.textContent = 'The archive drive is not connected, so saved practice runs could not load.';
    } else if (!runs.length) {
      answer.textContent = kind ? 'No saved practice runs match this review filter.' : 'No scored practice runs are saved yet.';
    } else {
      answer.textContent = 'Showing ' + runs.length + ' scored practice ' + (runs.length === 1 ? 'run' : 'runs') +
        ' across ' + models.length + ' ' + (models.length === 1 ? 'model' : 'models') + '. Human and assistant reviews stay labeled separately.';
    }
  }

  const box = byId('models');
  box.replaceChildren();
  if (!runs.length) {
    renderEmpty(
      box,
      data.available ? 'No scored practice runs match this filter.' : 'Saved practice records were not found on the archive drive.',
      data.available
        ? 'Try showing all reviews, or view the public harder practice results on Test results.'
        : 'Connect the archive drive to load long practice sets here, or inspect the public harder practice set on Test results.'
    );
  }
  for (const m of models) {
    const card = add(box, 'div', '', 'model');
    add(card, 'h3', m.model);
    add(card, 'b', (100 * m.pass / m.stages).toFixed(0) + '% pass');
    stack(card, [[m.pass, 'p'], [m.partial, 'a'], [m.fail, 'f']], m.pass + ' pass, ' + m.partial + ' partial, ' + m.fail + ' fail');
    add(card, 'p', m.pass + ' pass · ' + m.partial + ' partial · ' + m.fail + ' fail of ' + m.stages + ' steps in ' + m.runs.size + ' runs');
    add(card, 'p', m.critical_failures + ' critical failure' + (m.critical_failures === 1 ? '' : 's'), m.critical_failures ? 'crit' : '');
    add(card, 'p', m.human + ' of ' + m.stages + ' steps human-reviewed');
  }

  const cats = byId('categories');
  cats.replaceChildren();
  if (!models.length) {
    add(cats, 'p', 'Mistake counts appear once saved practice runs load.', 'adv-muted');
  } else {
    cats.className = 'grid';
    cats.style.gridTemplateColumns = '140px repeat(' + data.categories.length + ', minmax(96px, 1fr))';
    add(cats, 'div', '', 'head');
    for (const c of data.categories) add(cats, 'div', names[c] || c, 'head');
    const peak = Math.max(1, ...models.flatMap(m => data.categories.map(c => m.categories[c] || 0)));
    for (const m of models) {
      add(cats, 'div', m.model, 'name');
      for (const c of data.categories) {
        const v = m.categories[c] || 0;
        const cell = add(cats, 'div', v ? String(v) : '·');
        cell.style.background = v ? 'rgba(240,138,112,' + (0.18 + 0.62 * v / peak) + ')' : '';
        cell.title = m.model + ' · ' + (names[c] || c) + ': ' + v;
      }
    }
  }

  const dims = byId('dimensions');
  dims.replaceChildren();
  const source = kind ? null : data.models;
  if (!source) {
    add(dims, 'p', 'Area totals are shown when all reviews are selected.', 'adv-muted');
  } else if (!source.length) {
    add(dims, 'p', 'Area ratings appear once saved practice runs load.', 'adv-muted');
  } else {
    for (const d of data.dimensions) {
      const row = add(dims, 'div', '', 'dim');
      add(row, 'strong', names[d] || d);
      for (const m of source) {
        const r = m.dimensions[d];
        const cell = add(row, 'div');
        const rated = r.met + r.partly_met + r.not_met;
        add(cell, 'span', m.model + (rated ? ' · ' + r.met + '/' + rated + ' met' : ' · not rated'), 't');
        stack(cell, [[r.met, 'm'], [r.partly_met, 'pm'], [r.not_met, 'n']], m.model + ' ' + (names[d] || d) + ': ' + r.met + ' met, ' + r.partly_met + ' partly, ' + r.not_met + ' not met');
      }
    }
  }

  const histPanel = byId('history-panel');
  const hist = byId('history');
  hist.replaceChildren();
  histPanel.hidden = !runs.length;
  if (!runs.length) return;
  const head = add(hist, 'div', '', 'row head');
  for (const h of ['Date', 'Test', 'Run ID', 'Rubric', 'Model', 'Critical', 'Review']) add(head, 'span', h);
  head.children[2].className = head.children[3].className = 'opt';
  for (const r of [...runs].reverse()) {
    const row = add(hist, 'div', '', 'row');
    add(row, 'span', r.recorded.slice(0, 10));
    add(row, 'span', r.suite);
    add(row, 'span', r.run_id.length > 22 ? r.run_id.slice(0, 20) + '…' : r.run_id, 'opt').title = r.run_id;
    add(row, 'span', 'v' + r.rubric_version, 'opt');
    const cell = add(row, 'span');
    add(cell, 'span', r.model + ' · ' + r.pass + '/' + r.stages);
    stack(cell, [[r.pass, 'p'], [r.partial, 'a'], [r.fail, 'f']], r.pass + ' pass, ' + r.partial + ' partial, ' + r.fail + ' fail');
    add(row, 'span', r.critical_failures ? '⚠ ' + r.critical_failures : 'None', r.critical_failures ? 'crit' : 'muted');
    const tags = add(row, 'span');
    add(tags, 'span', kinds[r.review_kind] || r.review_kind, 'tag ' + (r.review_kind === 'human' ? 'human' : ''));
    tags.append(' ');
    add(tags, 'span', r.offline ? 'offline' : 'LAN', 'tag');
  }
}

async function load() {
  try {
    const response = await fetch('/api/practice', { cache: 'no-store', headers: { 'X-Argos-Token': new URLSearchParams(location.search).get('token') } });
    if (!response.ok) throw Error();
    data = await response.json();
    render();
    renderSuites(data.suites);
    byId('status').textContent = (data.available ? data.runs.length + ' saved runs' : 'Archive drive unavailable') +
      (data.skipped ? ' · ' + data.skipped + ' unreadable rows skipped' : '') + ' · Checked ' + new Date().toLocaleTimeString();
  } catch {
    byId('status').textContent = 'Could not load';
    byId('practice-answer').textContent = 'Could not load saved practice runs right now. Check that Argos is running and try again.';
    const box = byId('models');
    box.replaceChildren();
    renderEmpty(box, 'Could not load practice runs.', 'Argos did not return practice records. Try again in a moment.');
  }
}

const gib = b => b == null ? '–' : (b / 1073741824).toFixed(1) + ' GiB';
const dur = s => s == null ? '–' : s < 90 ? Math.round(s) + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : (s / 3600).toFixed(1) + ' h';

function liveStep(parent, step, current) {
  const row = add(parent, 'div', '', 'lrow' + (current ? ' now' : ''));
  add(row, 'span', step.label);
  const ok = step.error ? 'error' : step.returncode == null ? (current ? 'running' : '–') : step.returncode === 0 ? 'ok' : 'exit ' + step.returncode;
  add(row, 'span', ok, 'tag' + (ok === 'ok' ? ' human' : ok === 'running' ? '' : ' bad'));
  add(row, 'span', dur(step.elapsed_s));
  add(row, 'span', 'GPU ' + gib(step.peak_gpu_used_bytes) + ' · RAM ' + gib(step.peak_ram_used_bytes), 'opt');
  add(row, 'span', (step.lab_models_seen || []).join(', ') || '–', 'opt');
  add(row, 'span', step.routing_violations ? step.routing_violations + ' routing violations' : 'routing ok',
    step.routing_violations ? 'crit' : 'muted');
}

const openQueues = new Map();
const age = s => s >= 172800 ? Math.round(s / 86400) + ' days' : dur(s);

function renderLive(live) {
  const box = byId('live');
  box.replaceChildren();
  byId('live-panel').hidden = !live.runs.length;
  byId('live-title').textContent = live.runs.some(run => run.state === 'running') ? 'Live runs' : 'Recent run queues';
  for (const run of live.runs) {
    const card = add(box, 'details', '', 'live');
    card.open = openQueues.has(run.run_id) ? openQueues.get(run.run_id) : run.state === 'running';
    card.ontoggle = () => { if (card.isConnected) openQueues.set(run.run_id, card.open); };
    const head = add(card, 'summary', '', 'lhead');
    add(head, 'strong', run.run_id);
    add(head, 'span', run.state, 'tag' + (run.state === 'running' ? ' human' : run.state === 'stale' ? ' bad' : ''));
    add(head, 'span', run.models.join(' · '));
    add(head, 'span', run.network_physically_disconnected ? 'offline' : 'LAN', 'tag');
    add(head, 'span', 'updated ' + age(run.updated_age_s) + ' ago', 'muted');
    if (run.current) liveStep(card, run.current, true);
    for (const step of run.steps.slice().reverse()) liveStep(card, step, false);
  }
}

async function loadLive() {
  try {
    const response = await fetch('/api/practice/live', { cache: 'no-store', headers: { 'X-Argos-Token': new URLSearchParams(location.search).get('token') } });
    if (response.ok) renderLive(await response.json());
  } catch {}
}

loadLive();
setInterval(loadLive, 5000);
byId('kind').onchange = () => { if (data) render(); };
load();
setInterval(load, 60000);

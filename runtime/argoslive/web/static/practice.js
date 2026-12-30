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
const kinds = { human: 'A person', 'provisional-assistant': 'An assistant', 'handoff-transcription': 'Copied from notes' };
const setups = { 'lab-11436-direct': 'Model on its own', 'archive-11435-direct': 'Model on its own, archive server',
  'lab-11436-embedded': 'Through the assistant', 'archive-11435-gateway': 'Through the assistant, archive server' };
const states = { running: 'Running', complete: 'Finished', stopped: 'Stopped early', stale: 'Never finished', unknown: 'State not recorded' };
const many = (n, word, plural = word + 's') => n + ' ' + (n === 1 ? word : plural);
let data;

function modelParts(raw) {
  const text = String(raw || '').trim();
  if (!text) return { name: 'Model pending', tag: '' };
  if (!/[/:]/.test(text)) return { name: text, tag: '' };
  const friendly = window.argosWorkspace?.friendlyModel?.(text);
  if (!friendly || friendly === text) return { name: text, tag: '' };
  return { name: friendly, tag: text };
}

function appendModelHeading(parent, raw, tagName = 'h3') {
  const { name, tag } = modelParts(raw);
  if (!tag) {
    add(parent, tagName, name);
    return;
  }
  const wrap = add(parent, 'div', '', 'adv-model-stack');
  add(wrap, tagName, name);
  add(wrap, 'span', tag, 'adv-model-tag');
}

function setBadges(container, items) {
  if (!container) return;
  container.replaceChildren();
  for (const { text, tone } of items) {
    const el = add(container, 'span', text, 'adv-badge');
    if (tone) el.dataset.tone = tone;
  }
}

function displaySuiteTitle(raw) {
  const text = String(raw || '').trim();
  if (!text) return 'Recorded test';
  if (!text.includes('/') && !/^[a-z0-9]+[-_][a-z0-9_-]+$/i.test(text)) return text;
  return window.argosWorkspace?.formatSuiteTitle?.(text) || text;
}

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
    const t = by.get(r.model) || { model: r.model, stages: 0, pass: 0, partial: 0, fail: 0, critical_failures: 0, runs: new Set(), human: 0, took: {}, categories: {} };
    for (const k of ['stages', 'pass', 'partial', 'fail', 'critical_failures']) t[k] += r[k];
    t.runs.add(r.run_id);
    const scenario = r.suite + ' ' + r.suite_version + ' ' + r.rubric_version;
    t.took[scenario] = (t.took[scenario] || 0) + r.stages;
    if (r.review_kind === 'human') t.human += r.stages;
    for (const [k, v] of Object.entries(r.categories)) t.categories[k] = (t.categories[k] || 0) + v;
    by.set(r.model, t);
  }
  return [...by.values()].sort((a, b) => b.pass / b.stages - a.pass / a.stages || a.critical_failures - b.critical_failures || a.model.localeCompare(b.model));
}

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
  const rows = [...((suites && suites.rows) || [])];
  byId('suites-panel').hidden = !rows.length;
  if (!rows.length) return;
  const by = (a, b) => a.suite.localeCompare(b.suite) || a.harness.localeCompare(b.harness) || b.pass / (b.attempts || 1) - a.pass / (a.attempts || 1);
  const critical = rows.reduce((n, r) => n + (Number(r.critical) || 0), 0);
  setBadges(byId('suites-badge'), [{ text: many(rows.length, 'result') }, ...(critical ? [{ text: many(critical, 'critical failure'), tone: 'fail' }] : [])]);
  const head = add(box, 'div', '', 'srow head');
  for (const t of ['Test', 'Model', 'Passed', '', 'Partly', 'Failed', 'Critical', 'No answer', 'Mistakes']) add(head, 'span', t);
  for (const r of rows.sort(by)) {
    const row = add(box, 'div', '', 'srow');
    const name = add(row, 'span', displaySuiteTitle(r.suite), 'name');
    add(name, 'small', setups[r.harness] || r.harness);
    name.title = r.harness + ' · ' + r.suite;
    add(row, 'span', modelParts(r.model).name);
    add(row, 'span', r.pass + ' of ' + r.attempts);
    stack(row, [[r.pass, 'p'], [r.partial, 'a'], [r.fail + r.timeout_or_run_failure, 'f']], r.model + ' ' + r.suite);
    add(row, 'span', String(r.partial));
    add(row, 'span', String(r.fail));
    add(row, 'span', String(r.critical), r.critical ? 'crit' : '');
    add(row, 'span', String(r.timeout_or_run_failure));
    add(row, 'span', Object.entries(r.categories).filter(([, v]) => v).map(([k, v]) => (names[k] || k) + ' ' + v).join(' · ') || '–', 'opt muted');
  }
}

// Totals can be ranked only when every model answered the same steps of the same scenarios.
function headline(models) {
  if (!models.length) return '';
  const took = m => JSON.stringify(Object.entries(m.took).sort());
  const [best, next] = models;
  if (models.length === 1) return best.model + ' passed ' + best.pass + ' of ' + best.stages + ' steps.';
  if (!models.every(m => took(m) === took(best))) return 'These models answered different scenarios, so their totals cannot be ranked.';
  if (best.pass === next.pass) return models.filter(m => m.pass === best.pass).map(m => m.model).join(' and ') + ' tied, with ' + best.pass + ' of ' + best.stages + ' steps passed.';
  const safest = models.slice(1).every(m => m.critical_failures > best.critical_failures);
  return best.model + ' passed the most steps, ' + best.pass + ' of ' + best.stages + (safest ? ', with the fewest critical failures.' : '.');
}

function graded(models) {
  const steps = models.reduce((n, m) => n + m.stages, 0);
  const human = models.reduce((n, m) => n + m.human, 0);
  return !human ? 'No person has checked these grades.' : human === steps ? 'A person checked every grade.' : 'A person checked ' + human + ' of ' + steps + ' grades.';
}

function dates(runs) {
  const days = [...new Set(runs.map(r => r.recorded.slice(0, 10)))].sort();
  const say = day => { const at = new Date(day + 'T12:00:00'); return isNaN(at) ? day : at.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }); };
  return days.length ? say(days[0]) + (days.length > 1 ? ' to ' + say(days.at(-1)) : '') : '';
}

function renderScenarios(runs, order) {
  const host = byId('scenarios');
  const by = new Map();
  for (const r of runs) {
    const s = by.get(r.suite) || { suite: r.suite, runs: new Set(), pass: 0, stages: 0, models: new Map() };
    const m = s.models.get(r.model) || { pass: 0, partial: 0, fail: 0, stages: 0, critical_failures: 0 };
    for (const k of Object.keys(m)) m[k] += r[k];
    s.models.set(r.model, m);
    s.runs.add(r.run_id);
    s.pass += r.pass;
    s.stages += r.stages;
    by.set(r.suite, s);
  }
  byId('scenarios-panel').hidden = !by.size;
  host.replaceChildren();
  for (const s of [...by.values()].sort((a, b) => a.pass / a.stages - b.pass / b.stages || a.suite.localeCompare(b.suite))) {
    const card = add(host, 'article', '', 'scenario');
    add(card, 'h3', displaySuiteTitle(s.suite));
    if (s.runs.size > 1) add(card, 'p', many(s.runs.size, 'run') + ' added up', 'muted');
    for (const name of order.filter(name => s.models.has(name))) {
      const m = s.models.get(name);
      const row = add(card, 'div', '', 'scenario-row');
      add(row, 'span', modelParts(name).name);
      add(row, 'span', m.critical_failures ? m.critical_failures + ' critical' : '', 'crit');
      add(row, 'strong', m.pass + ' of ' + m.stages);
      stack(row, [[m.pass, 'p'], [m.partial, 'a'], [m.fail, 'f']], m.pass + ' passed, ' + m.partial + ' partly right, ' + m.fail + ' failed');
    }
  }
}

function render() {
  const select = byId('kind');
  const present = new Set(data.runs.map(r => r.review_kind));
  for (const option of select.options) option.hidden = Boolean(option.value) && !present.has(option.value);
  byId('review-filter').hidden = present.size < 2;
  if (select.value && !present.has(select.value)) select.value = '';
  const kind = select.value;
  const runs = data.runs.filter(r => !kind || r.review_kind === kind);
  const models = totals(runs);
  byId('practice-answer').textContent = !data.available ? 'The archive drive is not connected, so saved practice runs could not load.'
    : !runs.length ? 'No scored practice runs are saved yet.' : headline(models) + ' ' + graded(models);

  const box = byId('models');
  box.replaceChildren();
  byId('legend').hidden = !runs.length;
  if (!runs.length) {
    renderEmpty(
      box,
      data.available ? 'No scored practice runs yet.' : 'Saved practice records were not found on the archive drive.',
      data.available
        ? 'The public harder practice results are on Test results.'
        : 'Connect the archive drive to load long practice sets here, or open the public harder practice set on Test results.'
    );
  }
  for (const m of models) {
    const card = add(box, 'div', '', 'model');
    appendModelHeading(card, m.model, 'h2');
    add(card, 'b', (100 * m.pass / m.stages).toFixed(0) + '% passed');
    stack(card, [[m.pass, 'p'], [m.partial, 'a'], [m.fail, 'f']], m.pass + ' passed, ' + m.partial + ' partly right, ' + m.fail + ' failed');
    add(card, 'p', 'Of ' + m.stages + ' steps: ' + m.pass + ' passed, ' + m.partial + ' partly right, ' + m.fail + ' failed');
    add(card, 'p', m.critical_failures ? many(m.critical_failures, 'critical failure') : 'No critical failures', m.critical_failures ? 'crit' : '');
  }
  renderScenarios(runs, models.map(m => m.model));

  const totalTags = models.reduce((n, m) => n + data.categories.reduce((s, c) => s + (m.categories[c] || 0), 0), 0);
  byId('categories-note').textContent = models.length ? many(totalTags, 'mistake') + ' labeled' : '';

  const cats = byId('categories');
  cats.replaceChildren();
  // Only kinds of mistake that happened, most common first.
  const seen = data.categories.map(c => [c, models.reduce((n, m) => n + (m.categories[c] || 0), 0)]).filter(([, n]) => n).sort((a, b) => b[1] - a[1]).map(([c]) => c);
  cats.className = '';
  cats.style.gridTemplateColumns = '';
  if (!seen.length) {
    add(cats, 'p', models.length ? 'No mistakes were labeled.' : 'Mistake counts appear once saved practice runs load.', 'adv-muted');
  } else {
    cats.className = 'grid';
    cats.style.gridTemplateColumns = 'minmax(130px, 1.4fr) repeat(' + models.length + ', minmax(72px, 1fr))';
    add(cats, 'div', '', 'head');
    for (const m of models) add(cats, 'div', modelParts(m.model).name, 'head');
    const peak = Math.max(1, ...models.flatMap(m => seen.map(c => m.categories[c] || 0)));
    for (const c of seen) {
      add(cats, 'div', names[c] || c, 'name');
      for (const m of models) {
        const v = m.categories[c] || 0;
        const cell = add(cats, 'div', v ? String(v) : '0', v ? '' : 'none');
        cell.style.background = v ? 'rgba(240,138,112,' + (0.18 + 0.42 * v / peak) + ')' : '';
        cell.title = m.model + ' · ' + (names[c] || c) + ': ' + v;
      }
    }
  }

  const dims = byId('dimensions');
  dims.replaceChildren();
  const source = kind ? null : data.models;
  if (!source) {
    add(dims, 'p', 'Area grades are shown only when "Graded by" is set to Anyone.', 'adv-muted');
  } else if (!source.length) {
    add(dims, 'p', 'Area grades appear once saved practice runs load.', 'adv-muted');
  } else {
    for (const d of data.dimensions) {
      const row = add(dims, 'div', '', 'dim');
      add(row, 'strong', names[d] || d);
      for (const m of models.map(({ model }) => source.find(s => s.model === model)).filter(Boolean)) {
        const r = m.dimensions[d];
        const cell = add(row, 'div');
        const rated = r.met + r.partly_met + r.not_met;
        add(cell, 'span', modelParts(m.model).name + (rated ? ' · ' + r.met + ' of ' + rated + ' met' : ' · not graded'), 't');
        stack(cell, [[r.met, 'm'], [r.partly_met, 'pm'], [r.not_met, 'n']], m.model + ' ' + (names[d] || d) + ': ' + r.met + ' met, ' + r.partly_met + ' partly, ' + r.not_met + ' not met');
      }
    }
  }

  const hist = byId('history');
  hist.replaceChildren();
  byId('history-panel').hidden = !runs.length;
  if (!runs.length) return;
  byId('history-note').textContent = many(runs.length, 'result');
  const head = add(hist, 'div', '', 'row head');
  for (const h of ['Date', 'Scenario', 'Run ID', 'Guide', 'Model', 'Critical', 'Graded by']) add(head, 'span', h);
  head.children[2].className = head.children[3].className = 'opt';
  for (const r of [...runs].sort((a, b) => b.recorded.localeCompare(a.recorded))) {
    const row = add(hist, 'div', '', 'row');
    add(row, 'span', r.recorded.slice(0, 10));
    add(row, 'span', displaySuiteTitle(r.suite));
    add(row, 'span', r.run_id.length > 22 ? r.run_id.slice(0, 20) + '…' : r.run_id, 'opt').title = r.run_id;
    add(row, 'span', 'v' + r.rubric_version, 'opt');
    const cell = add(row, 'span');
    add(cell, 'span', modelParts(r.model).name + ' · ' + r.pass + ' of ' + r.stages);
    stack(cell, [[r.pass, 'p'], [r.partial, 'a'], [r.fail, 'f']], r.pass + ' passed, ' + r.partial + ' partly right, ' + r.fail + ' failed');
    add(row, 'span', r.critical_failures ? String(r.critical_failures) : 'None', r.critical_failures ? 'crit' : 'muted');
    const tags = add(row, 'span', '', 'tags');
    add(tags, 'span', kinds[r.review_kind] || r.review_kind, 'tag ' + (r.review_kind === 'human' ? 'human' : ''));
    if (r.offline) { tags.append(' '); add(tags, 'span', 'Offline', 'tag'); }
  }
}

async function load() {
  try {
    const response = await fetch('/api/practice', { cache: 'no-store', headers: { 'X-Argos-Token': new URLSearchParams(location.search).get('token') } });
    if (!response.ok) throw Error();
    data = await response.json();
    render();
    renderSuites(data.suites);
    byId('status').textContent = [data.runs.length && many(new Set(data.runs.map(r => r.suite)).size, 'scenario') + ', ' + dates(data.runs),
      data.skipped && many(data.skipped, 'unreadable record') + ' skipped', 'Checked ' + new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })].filter(Boolean).join(' · ');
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
  const failed = Boolean(step.error) || (step.returncode != null && step.returncode !== 0);
  const said = add(row, 'span', failed ? 'Failed' : step.returncode === 0 ? 'Finished' : current ? 'Running' : 'Not recorded', 'tag' + (failed ? ' bad' : step.returncode === 0 ? ' human' : ''));
  if (failed) said.title = step.error || 'Exit code ' + step.returncode;
  add(row, 'span', dur(step.elapsed_s));
  add(row, 'span', 'GPU ' + gib(step.peak_gpu_used_bytes) + ' · RAM ' + gib(step.peak_ram_used_bytes), 'opt');
  add(row, 'span', (step.lab_models_seen || []).join(', ') || '–', 'opt');
  add(row, 'span', step.routing_violations ? many(step.routing_violations, 'wrong-server warning') : '',
    step.routing_violations ? 'crit' : 'muted');
}

const openQueues = new Map();
const age = s => s >= 172800 ? Math.round(s / 86400) + ' days' : dur(s);

function buildLiveQueue(target, run) {
  const card = add(target, 'details', '', 'live');
  card.open = openQueues.has(run.run_id) ? openQueues.get(run.run_id) : run.state === 'running';
  card.ontoggle = () => { if (card.isConnected) openQueues.set(run.run_id, card.open); };
  const head = add(card, 'summary', '', 'lhead');
  add(head, 'strong', run.run_id);
  add(head, 'span', states[run.state] || run.state, 'tag' + (run.state === 'running' ? ' human' : run.state === 'stale' ? ' bad' : ''));
  add(head, 'span', (run.models || []).map(m => modelParts(m).name).join(' · '));
  if (run.network_physically_disconnected) add(head, 'span', 'Offline', 'tag');
  add(head, 'span', 'updated ' + age(run.updated_age_s) + ' ago', 'muted');
  if (run.current) liveStep(card, run.current, true);
  for (const step of (run.steps || []).slice().reverse()) liveStep(card, step, false);
}

function renderLive(live) {
  const runs = (Array.isArray(live.runs) ? [...live.runs] : []).sort((a, b) => (a.updated_age_s ?? 0) - (b.updated_age_s ?? 0));
  const running = runs.filter(r => r.state === 'running');
  const past = runs.filter(r => r.state !== 'running');
  for (const [panel, target, list] of [['live-panel', 'live', running], ['queues-panel', 'queues', past]]) {
    byId(panel).hidden = !list.length;
    byId(target).replaceChildren();
    for (const run of list) buildLiveQueue(byId(target), run);
  }
  byId('queues-note').textContent = past.length ? many(past.length, 'queue') + ', newest ' + age(past[0].updated_age_s) + ' ago' : '';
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

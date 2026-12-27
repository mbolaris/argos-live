(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const DIALS = {
    thinking: { title: 'Thinking', about: 'Work the problem out before answering. Slower, and usually better on hard questions.',
      say: (value) => value ? 'On' : 'Off' },
    room: { title: 'Room to answer', about: 'The most it can write, thinking included. Too little cuts answers off.',
      say: (value) => value.toLocaleString() + ' tokens' },
    variety: { title: 'Variety', about: 'How freely it picks its words. Low is steady, high is more surprising. This is its temperature.',
      say: (value) => value === null ? 'Model’s own' : String(value) }
  };
  let data = null, chosen = null, shown = '', timer = 0, tickTimer = 0;
  let lastAnnounced = { id: '', phase: '', side: '' };
  let returnFocus = null; // { model, dial } when coming back from a verdict via "Try another <setting>"
  let olderPastOpen = false;
  const START_KEY = 'argos-tuneup-start';
  const initParams = new URLSearchParams(location.search);
  const linkModel = (initParams.get('model') || '').trim();
  const linkDial = (initParams.get('dial') || '').trim();
  const norm = (raw) => argos.normModel ? argos.normModel(raw) : String(raw || '').replace(/^ollama\//i, '').trim();
  let appliedLink = false;

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function button(className, text, press) {
    const node = make('button', className, text);
    node.type = 'button';
    node.addEventListener('click', press);
    return node;
  }
  const label = (tag) => argos.friendlyModel(tag) + (tag.includes(':') ? ' (' + tag.split(':').pop() + ')' : '');
  const saySetting = (dial, settings) => {
    if (!settings || !(dial in settings)) return dial === 'thinking' ? 'model decides for itself' : 'model decides';
    return DIALS[dial].say(settings[dial]).toLowerCase();
  };
  const change = (row) => DIALS[row.dial].title.toLowerCase() + ' ' + DIALS[row.dial].say(row.was).toLowerCase() + ' → ' + DIALS[row.dial].say(row.now).toLowerCase();
  const minutes = (seconds) => { const m = Math.max(1, Math.round(seconds / 60)); return m + (m === 1 ? ' minute' : ' minutes'); };
  const minuteAdj = (seconds) => Math.max(1, Math.round(seconds / 60)) + '-minute';
  function fmtElapsed(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60), r = s % 60;
    return m + ':' + String(r).padStart(2, '0');
  }
  function fmtEta(sec) {
    if (sec < 60) return 'under a minute';
    return minutes(sec);
  }
  function readStartRecord(jobId) {
    try {
      const raw = window.sessionStorage.getItem(START_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && parsed.id === jobId ? parsed : null;
    } catch { return null; }
  }
  function ensureStartRecord(job) {
    const existing = readStartRecord(job.id);
    if (existing) return existing;
    const rec = { id: job.id, at: Date.now(), full: job.before.length === 0 && job.after.length === 0 };
    try { window.sessionStorage.setItem(START_KEY, JSON.stringify(rec)); } catch {}
    return rec;
  }
  function clearStartRecord() {
    try { window.sessionStorage.removeItem(START_KEY); } catch {}
  }
  function announce(text) {
    const el = $('announce');
    if (el && text) el.textContent = text;
  }
  function announceJobTransition(job) {
    const prev = lastAnnounced;
    if (prev.id === job.id && prev.phase === job.phase && prev.side === job.side) return;
    if (job.phase === 'testing') {
      if (prev.id !== job.id || prev.phase !== 'testing') {
        const sideLabel = job.side === 'before' ? 'as it is' : 'with your change';
        announce('Test started for ' + label(job.model) + ': ' + change(job) + '. Asking ' + sideLabel +
          (job.reused ? '. As it is came from an earlier test.' : '.'));
      } else if (prev.side !== job.side) {
        announce('First side finished. Now asking ' + (job.side === 'before' ? 'as it is' : 'with your change') + '.');
      }
    } else if (job.phase === 'done') {
      const vWord = job.verdict ? verdictWord(job.verdict.call) : '';
      announce('Test finished. ' + (vWord ? vWord + '. ' : '') +
        (job.verdict ? job.verdict.after + ' of ' + job.verdict.total + ' with your change, ' + job.verdict.before + ' without.' : ''));
    } else if (job.phase === 'failed') {
      announce('Test stopped or failed. ' + (job.problem || ''));
    }
    lastAnnounced = { id: job.id, phase: job.phase, side: job.side };
  }
  function stopTick() {
    if (tickTimer) { clearInterval(tickTimer); tickTimer = 0; }
  }
  function paintLiveMeta(job) {
    const live = $('job-live');
    if (!live || job.phase !== 'testing') { if (live) live.hidden = true; stopTick(); return; }
    live.hidden = false;
    const activeMarks = job.side === 'before' ? job.before : job.after;
    const qNum = Math.min(job.total, activeMarks.length + 1);
    const sideName = job.side === 'before' ? 'As it is' : 'With your change';
    $('live-side').textContent = 'Asking: ' + sideName;
    $('live-q').textContent = 'Question ' + qNum + ' of ' + job.total;
    const doneSteps = (job.reused ? 0 : job.before.length) + job.after.length;
    const totalSteps = job.reused ? job.total : job.total * 2;
    const prog = $('job-progress');
    prog.max = Math.max(1, totalSteps);
    prog.value = Math.min(totalSteps, doneSteps);
    const rec = ensureStartRecord(job);
    const elapsedSec = (Date.now() - rec.at) / 1000;
    const model = data && data.models ? data.models.find((row) => row.tag === job.model) : null;
    const remaining = Math.max(0, totalSteps - doneSteps);
    const timeLabel = rec.full ? 'Elapsed ' + fmtElapsed(elapsedSec) : 'On this page ' + fmtElapsed(elapsedSec);
    let leftText;
    if (model && model.seconds && model.seconds > 0 && job.total > 0) {
      const leftSec = Math.max(0, Math.round(remaining * (model.seconds / job.total)));
      leftText = remaining === 0 ? 'finishing up' : 'about ' + fmtEta(leftSec) + ' left';
    } else {
      leftText = 'time left is not known yet';
    }
    $('live-time').textContent = timeLabel + ' · ' + leftText;
    const notes = [];
    if (job.reused) notes.push('As it is was taken from an earlier test, so only your change is running.');
    if (model && model.seconds && model.seconds > 0) notes.push('Time estimate uses an earlier ' + minuteAdj(model.seconds) + ' run of this model.');
    else notes.push('There is no earlier run of this model to base a time estimate on.');
    $('live-note').textContent = notes.join(' ');
    if (!tickTimer) {
      tickTimer = setInterval(() => {
        if (data && data.job && data.job.phase === 'testing') paintLiveMeta(data.job);
        else stopTick();
      }, 1000);
    }
  }
  const VERDICT_WORDS = { better: 'Better', worse: 'Worse', close: 'Too close to call' };
  const VERDICT_TONES = { better: 'pass', worse: 'fail', close: 'warn' };
  const verdictWord = (call) => VERDICT_WORDS[call] || '';
  function formatDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const sameYear = d.getFullYear() === new Date().getFullYear();
    return d.toLocaleDateString(undefined, sameYear ? { month: 'short', day: 'numeric' } : { month: 'short', day: 'numeric', year: 'numeric' });
  }
  const presentPastFor = (model) => (model.past || []).find((row) => row.present === true) || null;
  const choicePastFor = (model, dial, value) => (model.past || []).find((row) =>
    row.dial === dial && row.settings && (dial in row.settings) && row.settings[dial] === value) || null;
  function presentSummary(model) {
    const parts = [];
    for (const dial of Object.keys(DIALS)) {
      parts.push(DIALS[dial].title + ': ' + saySetting(dial, model.now));
    }
    return parts.join(' · ');
  }
  function paintPresent(model) {
    const el = $('present');
    if (!el || !model) return;
    const now = presentPastFor(model);
    const when = now ? formatDate(now.when) : '';
    const score = now
      ? now.right + ' of ' + now.total + (now.cut > 0 ? ' (' + now.cut + ' cut off)' : '') + (when ? ' · ' + when : '')
      : 'Not tested yet';
    el.replaceChildren(
      make('span', 'tu-present-label', 'Present setup'),
      make('span', 'tu-present-settings', presentSummary(model)),
      make('span', now ? 'tu-present-score' : 'tu-present-score is-untested', score)
    );
  }
  function trouble(text) { $('trouble').textContent = text || ''; $('trouble').hidden = !text; }

  async function call(action, body) {
    const response = await fetch('/api/tuneup' + (action ? '/' + action : ''), { cache: 'no-store',
      method: action ? 'POST' : 'GET', headers: { 'X-Argos-Token': argos.token, ...(action ? { 'Content-Type': 'application/json' } : {}) },
      body: action ? JSON.stringify(body) : undefined });
    const value = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(value.error || 'Argos is not answering. Try again in a moment.');
    return value;
  }
  async function act(action, body, after) {
    const buttons = document.querySelectorAll('main button');
    buttons.forEach((node) => { node.disabled = true; });
    try { data = await call(action, body); trouble(''); (after || paint)(); }
    catch (error) { trouble(error.message); }
    buttons.forEach((node) => { node.disabled = false; });
    paintChoice();
  }

  function paintChoice() {
    const model = data && data.models.find((row) => row.tag === $('model').value);
    if (!model) return;
    paintPresent(model);
    const presentEntry = presentPastFor(model);
    for (const node of $('dials').querySelectorAll('button')) {
      const { dial, value } = node.choice;
      const now = model.now[dial] === value;
      const picked = Boolean(chosen && chosen.dial === dial && chosen.value === value);
      const past = !now ? choicePastFor(model, dial, value) : null;
      node.disabled = now;
      node.classList.toggle('is-now', now);
      node.classList.toggle('is-tried', Boolean(past));
      node.classList.toggle('on', picked);
      node.setAttribute('aria-pressed', String(picked));
      node.replaceChildren();
      const head = make('span', 'tu-choice-head');
      head.append(make('span', 'tu-choice-val', DIALS[dial].say(value) + (now ? ' (now)' : '')));
      if (now) {
        const badge = make('span', 'adv-badge tu-choice-badge', 'In use now');
        badge.dataset.tone = 'pass';
        head.append(badge);
        const when = presentEntry ? formatDate(presentEntry.when) : '';
        const meta = presentEntry
          ? presentEntry.right + ' of ' + presentEntry.total + (when ? ' · ' + when : '')
          : 'Not tested yet';
        node.append(head, make('span', 'tu-choice-meta', meta));
      } else if (past) {
        const when = formatDate(past.when);
        if (past.verdict && verdictWord(past.verdict.call)) {
          const vWord = verdictWord(past.verdict.call);
          const badge = make('span', 'adv-badge tu-choice-badge', vWord);
          badge.dataset.tone = VERDICT_TONES[past.verdict.call] || 'info';
          head.append(badge);
          const diff = past.right - past.verdict.before;
          const delta = diff === 0 ? 'same score as now' : Math.abs(diff) + (diff > 0 ? ' more than now' : ' fewer than now');
          node.append(head, make('span', 'tu-choice-meta',
            past.right + ' of ' + past.total + ', ' + delta + '. ' + vWord + '.' + (when ? ' ' + when + '.' : '')));
        } else {
          const badge = make('span', 'adv-badge tu-choice-badge', 'Tried');
          head.append(badge);
          node.append(head, make('span', 'tu-choice-meta',
            past.right + ' of ' + past.total + (when ? ' · ' + when : '') + '. Present setup needs a test first.'));
        }
      } else {
        head.append(make('span', 'tu-choice-untested', 'Not tried'));
        node.append(head);
      }
    }
    const chosenPast = chosen ? choicePastFor(model, chosen.dial, chosen.value) : null;
    const goBtn = $('setup').querySelector('.go');
    goBtn.disabled = !chosen;
    goBtn.textContent = chosenPast ? 'Test this change again' : 'Test this change';
    $('cost').textContent = (chosen ? 'One change picked: ' + change({ dial: chosen.dial, was: model.now[chosen.dial], now: chosen.value }) + '. ' : 'Pick one change. ') +
      (model.seconds ? 'The last run of these ' + data.questions + ' questions took this model about ' + minutes(model.seconds) + '.'
        : 'The first test of a model asks ' + data.questions + ' questions twice, so give it 10 to 30 minutes.') +
      (presentEntry && !chosenPast ? ' The present setup is already tested, so only the new choice runs.' : '') +
      (model.full ? ' It already gets ' + model.right + ' of ' + data.questions + ' right, so this test can show worse, faster or slower, but not better.' : '') +
      ' Chat will be slower while it runs.';
  }
  function pastDiffParts(model, entry) {
    const parts = [];
    for (const d of entry.differs || []) {
      if (!DIALS[d]) continue;
      parts.push(DIALS[d].title.toLowerCase() + ' ' + saySetting(d, model.now) + ' → ' + saySetting(d, entry.settings));
    }
    if (entry.context !== model.context) {
      const wasCtx = typeof model.context === 'number' ? model.context.toLocaleString() : 'unknown';
      const gotCtx = typeof entry.context === 'number' ? entry.context.toLocaleString() : 'unknown';
      parts.push('context ' + wasCtx + ' → ' + gotCtx + ' tokens');
    }
    return parts;
  }
  function buildPastRow(model, entry) {
    const row = make('div', 'tu-past-row' + (entry.present ? ' is-present' : ''));
    const whatCell = make('div', 'tu-past-what');
    const parts = pastDiffParts(model, entry);
    if (entry.present) {
      whatCell.append(make('span', 'tu-past-title', 'Present setup'));
      whatCell.append(make('span', 'tu-past-note', presentSummary(model)));
    } else if (parts.length === 1) {
      whatCell.append(make('span', 'tu-past-title', parts[0]));
      if (!entry.verdict) {
        whatCell.append(make('span', 'tu-past-note',
          entry.dial ? 'Present setup needs a test first.' : 'Different context — not a comparison of one change.'));
      }
    } else if (parts.length >= 2) {
      whatCell.append(make('span', 'tu-past-title', parts.join(' · ')));
      whatCell.append(make('span', 'tu-past-note is-multi', 'More than one difference — not a comparison of one change.'));
    } else {
      whatCell.append(make('span', 'tu-past-title', 'Earlier setup'));
    }
    const scoreText = entry.right + ' of ' + entry.total + (entry.cut > 0 ? ' · ' + entry.cut + ' cut off' : '');
    const scoreCell = make('span', 'tu-past-score', scoreText);
    const vCell = make('span', 'tu-past-verdict');
    if (entry.present) {
      const b = make('span', 'adv-badge', 'In use now');
      b.dataset.tone = 'pass';
      vCell.append(b);
    } else if (entry.verdict && verdictWord(entry.verdict.call)) {
      const b = make('span', 'adv-badge', verdictWord(entry.verdict.call));
      b.dataset.tone = VERDICT_TONES[entry.verdict.call] || 'info';
      vCell.append(b);
    } else {
      const dash = make('span', 'tu-past-none', '—');
      dash.title = 'No single-change verdict';
      vCell.append(dash);
    }
    const timeCell = make('span', 'tu-past-time', fmtSeconds(entry.seconds) || '—');
    const dateCell = make('span', 'tu-past-date', formatDate(entry.when) || '—');
    row.append(whatCell, scoreCell, vCell, timeCell, dateCell);
    return row;
  }
  function paintPast(model) {
    const sec = $('past-section');
    if (!sec || !model) return;
    const raw = Array.isArray(model.past) ? model.past : [];
    // Sort newest first when dates are present while keeping server order on ties or missing dates.
    const sorted = raw.map((entry, idx) => ({ entry, idx, ms: Date.parse(entry.when || '') })).sort((a, b) => {
      const aOk = Number.isFinite(a.ms), bOk = Number.isFinite(b.ms);
      if (aOk && bOk && a.ms !== b.ms) return b.ms - a.ms;
      return a.idx - b.idx;
    }).map((item) => item.entry);
    sec.hidden = false;
    $('past-count').textContent = sorted.length === 0 ? '0 saved setups'
      : sorted.length === 1 ? '1 saved setup' : sorted.length + ' saved setups';
    const emptyEl = $('past-empty');
    const listEl = $('past-list');
    const fold = $('past-older-fold');
    const olderEl = $('past-older-list');
    emptyEl.hidden = sorted.length > 0;
    listEl.hidden = sorted.length === 0;
    listEl.replaceChildren();
    olderEl.replaceChildren();
    if (!sorted.length) { fold.hidden = true; return; }
    const headRow = () => {
      const h = make('div', 'tu-past-row tu-past-cols');
      h.append(make('span', '', 'Difference from now'), make('span', '', 'Score'),
        make('span', '', 'Verdict'), make('span', '', 'Time'), make('span', '', 'Date'));
      return h;
    };
    listEl.append(headRow());
    for (const entry of sorted.slice(0, 5)) listEl.append(buildPastRow(model, entry));
    const tail = sorted.slice(5);
    fold.hidden = !tail.length;
    if (tail.length) {
      $('past-older-title').textContent = tail.length + ' older ' + (tail.length === 1 ? 'setup' : 'setups');
      if (fold.open !== olderPastOpen) {
        fold.dataset.syncing = '1';
        fold.open = olderPastOpen;
      }
      for (const entry of tail) olderEl.append(buildPastRow(model, entry));
    }
  }
  function paintDials() {
    chosen = null;
    const model = data.models.find((row) => row.tag === $('model').value);
    $('dials').replaceChildren(...Object.keys(DIALS).map((dial) => {
      const box = make('fieldset');
      box.dataset.dial = dial;
      box.append(make('legend', '', DIALS[dial].title), make('p', '', DIALS[dial].about));
      if (!(dial in model.now)) { box.append(make('p', 'pending', 'This model decides that for itself.')); return box; }
      const row = make('div', 'chips');
      if (!data.dials[dial].includes(model.now[dial])) row.append(make('span', 'pending is-now-note', 'Now: ' + DIALS[dial].say(model.now[dial])));
      // Room beyond the model's context could never be used, except when it is already set that way.
      for (const value of data.dials[dial].filter((one) => dial !== 'room' || one <= model.context || one === model.now.room)) {
        const node = button('', '', () => {
          chosen = { dial, value };
          for (const fs of $('dials').querySelectorAll('.is-linked')) { fs.classList.remove('is-linked'); delete fs.dataset.linked; }
          paintChoice();
        });
        node.choice = { dial, value };
        row.append(node);
      }
      box.append(row);
      return box;
    }));
    paintChoice();
    paintPast(model);
  }
  function paintSetup() {
    $('job').hidden = true;
    $('verdict-facts').hidden = true;
    $('verdict-caveat').hidden = true;
    $('diff-legend').hidden = true;
    shown = '';
    if (data.offline) { trouble('The model server is not answering. Start the assistant in Settings, then reload this page.'); return; }
    if (!data.models.length) { trouble('No models are installed yet.'); return; }
    const requestedModel = returnFocus ? returnFocus.model : (!appliedLink ? linkModel : '');
    const requestedDial = returnFocus ? returnFocus.dial : (!appliedLink ? linkDial : '');
    const linkedMatch = requestedModel
      ? data.models.find((model) => model.tag === requestedModel || norm(model.tag) === norm(requestedModel))
      : null;
    const before = (linkedMatch && linkedMatch.tag) || $('model').value || data.chat;
    $('model').replaceChildren(...data.models.map((model) => {
      const option = make('option', '', label(model.tag) + (model.size > 24e9 ? ', bigger than the graphics card, so slow' : ''));
      option.value = model.tag;
      return option;
    }));
    $('model').value = data.models.some((model) => model.tag === before) ? before : data.models[0].tag;
    $('setup').hidden = false;
    paintDials();
    if (!appliedLink || returnFocus) {
      appliedLink = true;
      returnFocus = null;
      if (requestedDial && Object.prototype.hasOwnProperty.call(DIALS, requestedDial)) {
        const target = $('dials').querySelector('fieldset[data-dial="' + requestedDial + '"]');
        if (target) {
          target.classList.add('is-linked');
          target.dataset.linked = 'true';
          target.scrollIntoView({ block: 'nearest' });
        }
      }
    }
  }

  function sideRow(name, marks, total, asking) {
    const row = make('div', 'side tu-side');
    const head = make('div', 'tu-side-head');
    const right = marks.filter(Boolean).length;
    head.append(make('h3', '', name), make('p', 'count', marks.length ? right + ' right of ' + marks.length : asking ? 'Starting…' : 'Waiting'));
    const dots = make('div', 'marks tu-marks');
    dots.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < total; i++) {
      const mark = marks[i];
      const cell = make('i', mark === undefined ? (asking && i === marks.length ? 'asking' : '') : mark ? 'hit' : 'miss',
        mark === undefined ? (asking && i === marks.length ? '•' : '') : mark ? '✓' : '✗');
      cell.title = 'Question ' + (i + 1) + ': ' + (mark === undefined ? (asking && i === marks.length ? 'asking now' : 'waiting') : mark ? 'right' : 'missed');
      dots.append(cell);
    }
    row.append(head, dots);
    return row;
  }
  function numberRow(total) {
    const row = make('div', 'tu-qnums');
    row.setAttribute('aria-hidden', 'true');
    row.append(make('span', 'tu-qnums-pad', 'Question'));
    const grid = make('div', 'tu-qnums-grid');
    for (let i = 0; i < total; i++) grid.append(make('span', '', String(i + 1)));
    row.append(grid);
    return row;
  }
  function sameSettings(a, b) {
    if (!a || !b) return false;
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    for (const k of keys) {
      if ((k in a) !== (k in b)) return false;
      if (a[k] !== b[k]) return false;
    }
    return true;
  }
  function findSetupPast(model, settings) {
    if (!model || !settings) return null;
    return (model.past || []).find((row) => row.context === model.context && sameSettings(row.settings, settings)) || null;
  }
  function diffRow(before, after, total) {
    const row = make('div', 'side tu-side tu-diff-row');
    const head = make('div', 'tu-side-head');
    head.append(make('h3', '', 'Difference'), make('p', 'count', 'Fixed or broke'));
    const dots = make('div', 'marks tu-marks tu-diff-marks');
    dots.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < total; i++) {
      const b = before[i], a = after[i];
      let cls = '', sym = '', word = '', tip = 'no change';
      if (!b && a) { cls = 'fixed'; sym = '▲'; word = 'Fixed'; tip = 'fixed'; }
      else if (b && !a) { cls = 'broke'; sym = '▼'; word = 'Broke'; tip = 'broke'; }
      else if (b && a) { cls = 'same-hit'; sym = '✓'; word = 'Same'; tip = 'both right'; }
      else { cls = 'same-miss'; sym = '·'; word = 'Miss'; tip = 'both missed'; }
      const cell = make('i', cls);
      cell.append(make('span', 'tu-cell-sym', sym), make('span', 'tu-cell-word', word));
      cell.title = 'Question ' + (i + 1) + ': ' + tip;
      dots.append(cell);
    }
    row.append(head, dots);
    return row;
  }
  function fmtSeconds(sec) {
    if (typeof sec !== 'number' || !Number.isFinite(sec) || sec <= 0) return '';
    if (sec < 60) return Math.round(sec) + ' s';
    const m = Math.floor(sec / 60), s = Math.round(sec % 60);
    return s ? m + 'm ' + s + 's' : m + 'm';
  }
  function cutInfoForJob(job) {
    const model = data && data.models ? data.models.find((row) => row.tag === job.model) : null;
    if (!model) return null;
    const base = { ...model.now };
    if (job.kept) base[job.dial] = job.was;
    const target = { ...base, [job.dial]: job.now };
    const beforeEntry = findSetupPast(model, base);
    const afterEntry = findSetupPast(model, target);
    const bCut = beforeEntry && typeof beforeEntry.cut === 'number' ? beforeEntry.cut : null;
    const aCut = afterEntry && typeof afterEntry.cut === 'number' ? afterEntry.cut : null;
    if (bCut === null && aCut === null) return null;
    return { before: bCut, after: aCut };
  }
  function paintVerdictFacts(job) {
    const dl = $('verdict-facts');
    if (!dl) return;
    dl.replaceChildren();
    const v = job.verdict;
    const addFact = (term, val, tone) => {
      const box = make('div', 'tu-fact');
      if (tone) box.dataset.tone = tone;
      box.append(make('dt', '', term), make('dd', '', val));
      dl.append(box);
    };
    const secB = v.seconds && v.seconds[0] ? ' · ' + fmtSeconds(v.seconds[0]) : '';
    const secA = v.seconds && v.seconds[1] ? ' · ' + fmtSeconds(v.seconds[1]) : '';
    addFact('As it is' + (job.reused ? ' (earlier test)' : ''), v.before + ' of ' + v.total + secB);
    addFact('With your change', v.after + ' of ' + v.total + secA);
    addFact('Fixed / broke', v.gained || v.lost
      ? '▲ ' + v.gained + ' fixed · ▼ ' + v.lost + ' broke'
      : 'None changed',
      v.gained > v.lost ? 'pass' : v.lost > v.gained ? 'fail' : '');
    const speedVal = v.speed && v.speed >= 1.25 ? v.speed.toFixed(1) + '× faster'
      : v.speed && v.speed <= 0.8 ? (1 / v.speed).toFixed(1) + '× slower'
        : v.speed ? 'About the same speed' : 'Speed not recorded';
    addFact('Speed', speedVal);
    const cuts = cutInfoForJob(job);
    if (cuts) {
      const bStr = cuts.before === null ? 'unknown' : String(cuts.before);
      const aStr = cuts.after === null ? 'unknown' : String(cuts.after);
      addFact('Cut off (out of room)', bStr + ' before → ' + aStr + ' after',
        (cuts.after || 0) > (cuts.before || 0) ? 'warn' : '');
    }
    dl.hidden = false;
  }
  function reasons(job) {
    const v = job.verdict, parts = [];
    parts.push('It got ' + v.after + ' of ' + v.total + ' right with your change and ' + v.before + ' without it.');
    if (v.gained || v.lost) parts.push('Your change fixed ' + v.gained + ' and broke ' + v.lost + '.');
    else parts.push('Every question came out the same.');
    if (v.call === 'close') {
      parts.push(v.full
        ? 'It misses so few of these questions that this test can’t show an improvement, only that it got worse or changed speed.'
        : 'A gap that small can happen by chance on a single 20-question run. To settle it, check it on a longer test in Test results or run another comparison.');
    }
    if (v.speed && v.speed >= 1.25) parts.push('It was ' + v.speed.toFixed(1) + ' times as fast.');
    else if (v.speed && v.speed <= 0.8) parts.push('It took ' + (1 / v.speed).toFixed(1) + ' times as long.');
    return parts.join(' ');
  }
  function diffLegendText(before, after, total) {
    const fixed = [], broke = [];
    for (let i = 0; i < total; i++) {
      if (!before[i] && after[i]) fixed.push(i + 1);
      else if (before[i] && !after[i]) broke.push(i + 1);
    }
    const bits = ['▲ Fixed (' + fixed.length + ')' + (fixed.length ? ': Q' + fixed.join(', Q') : ''),
      '▼ Broke (' + broke.length + ')' + (broke.length ? ': Q' + broke.join(', Q') : ''),
      '✓ Both right', '· Both missed'];
    return bits.join(' · ');
  }
  function returnToSetup(targetModel, targetDial) {
    returnFocus = targetModel ? { model: targetModel, dial: targetDial || '' } : null;
    load(true);
  }
  function paintJob(job) {
    $('setup').hidden = true;
    $('job').hidden = false;
    $('what').textContent = label(job.model) + ': ' + change(job);
    const testing = job.phase === 'testing';
    const done = job.phase === 'done' && Boolean(job.verdict);
    paintLiveMeta(job);
    announceJobTransition(job);
    const matrix = make('div', 'tu-matrix');
    matrix.append(
      numberRow(job.total),
      sideRow('As it is' + (job.reused ? ' (from an earlier test)' : ''), job.before, job.total, testing && job.side === 'before'),
      sideRow('With your change', job.after, job.total, testing && job.side === 'after')
    );
    if (done) matrix.append(diffRow(job.before, job.after, job.total));
    $('sides').replaceChildren(matrix);
    const legendEl = $('diff-legend');
    if (legendEl) {
      legendEl.hidden = !done;
      legendEl.textContent = done ? diffLegendText(job.before, job.after, job.total) : '';
    }
    const key = [job.id, job.phase, job.kept].join();
    if (key === shown) return;
    shown = key;
    const again = (text, className) => button(className, text, () => returnToSetup('', ''));
    const sameDial = (className) => button(className, 'Try another ' + DIALS[job.dial].title.toLowerCase(),
      () => returnToSetup(job.model, job.dial));
    $('why').textContent = '';
    $('verdict-facts').hidden = true;
    $('verdict-caveat').hidden = true;
    $('job-top-act').replaceChildren();
    $('job').dataset.call = job.verdict ? job.verdict.call : '';
    if (testing) {
      $('says').textContent = 'Testing. You can leave this page and come back.';
      $('job-top-act').replaceChildren(button('quiet tu-stop-btn', 'Stop', () => act('stop', {})));
      $('act').replaceChildren();
      return;
    }
    clearStartRecord();
    stopTick();
    if (job.phase === 'failed') {
      $('says').textContent = job.problem;
      $('act').replaceChildren(again('Try another change', 'go'), sameDial('quiet'));
      return;
    }
    $('says').textContent = (verdictWord(job.verdict.call) || 'Finished') + '.';
    $('why').textContent = reasons(job);
    paintVerdictFacts(job);
    const caveats = ['These are ' + job.verdict.total + ' questions with one try each, so treat this as one comparison, not a final answer.'];
    if (norm(job.model) === norm(data.tested)) {
      caveats.push(job.kept
        ? 'Argos’s own tests use this setting too, so new scores won’t match old ones.'
        : 'If you keep it, Argos’s own tests use it too, so new scores won’t match old ones.');
    }
    const caveatEl = $('verdict-caveat');
    caveatEl.textContent = caveats.join(' ');
    caveatEl.hidden = false;
    if (job.kept) {
      $('why').textContent += ' You kept this change.';
      const actions = [sameDial('go'), again('Try another change', 'quiet')];
      if (norm(job.model) === norm(data.chat) && argos.route && argos.route('lab')) {
        const link = make('a', 'quiet tu-action-link', 'Check it on a longer test');
        link.href = argos.href('lab');
        actions.push(link);
      }
      $('act').replaceChildren(...actions);
      return;
    }
    const good = job.verdict.call === 'better';
    $('act').replaceChildren(
      button(good ? 'go' : 'quiet', 'Keep this change', () => act('keep', { job: job.id })),
      again('Leave it as it was', good ? 'quiet' : 'go'),
      sameDial('quiet')
    );
  }

  function paint() {
    $('kept').hidden = !data.kept;
    if (data.kept) $('kept').firstElementChild.textContent = 'You kept a change to ' + label(data.kept.model) + ': ' + change(data.kept) + '.';
    if (data.job) paintJob(data.job);
    else { stopTick(); $('job-live').hidden = true; paintSetup(); }
  }
  async function load(choosing = false) {
    clearTimeout(timer);
    try {
      data = await call('');
      trouble('');
      const job = data.job;
      if (choosing && !(job && job.phase === 'testing') || (!shown && job && (job.phase === 'failed' || job.kept))) { data.job = null; paint(); return; }
      paint();
      if (job && job.phase === 'testing') timer = setTimeout(load, 1500);
    } catch (error) {
      const running = data && data.job && data.job.phase === 'testing';
      trouble(running
        ? 'Could not refresh right now. Showing the last update from Tune-up. Trying again…'
        : error.message);
      timer = setTimeout(load, 4000);
    }
  }

  $('model').addEventListener('change', () => { olderPastOpen = false; paintDials(); });
  $('past-older-fold').addEventListener('toggle', (event) => {
    if (event.target.dataset.syncing) { delete event.target.dataset.syncing; return; }
    olderPastOpen = event.target.open;
  });
  $('kept').querySelector('button').addEventListener('click', () => act('undo', {}, () => load(true)));
  $('setup').addEventListener('submit', (event) => {
    event.preventDefault();
    if (chosen) act('start', { model: $('model').value, dial: chosen.dial, choice: chosen.value }, () => { load(); $('what').focus(); });
  });
  load();
})();

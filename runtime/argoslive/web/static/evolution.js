(() => {
  'use strict';
  const token = document.querySelector('meta[name="argos-token"]')?.content || '';
  const hasToken = token && token !== '__SESSION_TOKEN__';
  const headers = hasToken ? {'X-Argos-Token': token} : {};
  const $ = id => document.getElementById(id);
  const argos = window.argosWorkspace;
  const STAGE_NAMES = [
    ['weakness', '1 · Weakness'],
    ['setup', '2 · Match'],
    ['running', '3 · Compare'],
    ['transfer', '4 · Transfer'],
    ['decision', '5 · Decision'],
    ['memory', '6 · Memory'],
  ];

  const params = new URLSearchParams(window.location.search);
  let selectedId = params.get('id') || '';
  let replaySeq = params.get('seq') ? Number(params.get('seq')) : null;
  if (!Number.isInteger(replaySeq) || replaySeq < 1) replaySeq = null;
  let selectedCaseKey = null;
  let listData = [];
  let view = null;
  let playTimer = null;
  let playSpeed = 1;
  let pending = false;
  let fetchGen = 0;
  let lastCountText = '';
  let lastConnectionText = '';
  let lastCasesSig = '';
  let lastLogSig = '';
  let lastTpSig = '';

  const VERDICT_WORDS = {
    kept: 'kept',
    rejected: 'rejected',
    restored: 'put back',
    restore_failed: 'restore failed',
    inconclusive: 'inconclusive',
    awaiting_owner: 'waiting for you',
    interrupted: 'stopped early',
    stale: 'updates stopped',
  };
  function verdictKeyOf(item) {
    if (item.verdict) return String(item.verdict);
    if (item.state === 'running') return 'running';
    return item.state ? String(item.state) : 'no verdict';
  }
  function verdictLabelOf(item) {
    const k = verdictKeyOf(item);
    const word = VERDICT_WORDS[k] || k.replaceAll('_', ' ');
    return word.charAt(0).toUpperCase() + word.slice(1);
  }
  function verdictPillCls(item) {
    const k = verdictKeyOf(item);
    if (k === 'kept') return 'pill-kept';
    if (k === 'rejected' || k === 'restore_failed' || k === 'interrupted') return 'pill-rejected';
    if (k === 'running') return 'pill-running';
    if (k === 'inconclusive' || k === 'awaiting_owner' || k === 'restored') return 'pill-warn';
    return '';
  }
  function countSummaryText(reals) {
    if (!reals.length) return '0 real experiments recorded.';
    const counts = new Map();
    for (const item of reals) {
      const k = verdictKeyOf(item);
      const word = VERDICT_WORDS[k] || k.replaceAll('_', ' ');
      counts.set(word, (counts.get(word) || 0) + 1);
    }
    const parts = [...counts.entries()].map(([word, n]) => n + ' ' + word);
    return reals.length + (reals.length === 1 ? ' experiment: ' : ' experiments: ') + parts.join(', ') + '.';
  }
  // One row per experiment: what it was for, how it ended, and where it landed on the scale of its own test.
  function makeListRow(item, reals) {
    const btn = el('button', 'evo-item');
    btn.type = 'button';
    btn.dataset.expId = item.experiment_id;
    btn.addEventListener('click', async () => {
      await selectExperiment(item.experiment_id);
      // The experiment opens beside the list, or under it on a narrow screen. Bring its top into view if it is not.
      const top = $('evo-open-card').getBoundingClientRect().top;
      if (selectedId === item.experiment_id && (top < 0 || top > window.innerHeight / 3)) $('evo-open-card').scrollIntoView({ block: 'start' });
    });
    const head = el('span', 'evo-item-head');
    head.append(el('strong', 'evo-item-title'), pill('', ''));
    const track = el('span', 'tries-track');
    track.setAttribute('aria-hidden', 'true');
    track.append(el('i'), el('span', 'tries-need'), el('span', 'tries-dot is-before'), el('span', 'tries-dot is-after'));
    btn.append(head, track, el('span', 'evo-item-scores'));
    updateListRow(btn, item, reals);
    return btn;
  }
  function updateListRow(btn, item, reals) {
    const active = item.experiment_id === selectedId;
    btn.classList.toggle('is-active', active);
    if (active) btn.setAttribute('aria-current', 'true');
    else btn.removeAttribute('aria-current');
    const score = argos.measureTry(item);
    const measured = Boolean(score && score.total);
    const sig = JSON.stringify([item.verdict, item.state, score, item.synthetic_rehearsal, item.last_event_at, reals.length]);
    if (btn.dataset.sig === sig) return;
    btn.dataset.sig = sig;
    const name = argos.formatExperimentTitle(item, item.synthetic_rehearsal ? [] : reals).replace(/^New instructions for /, '');
    btn.querySelector('.evo-item-title').textContent = name;
    const badge = btn.querySelector('.pill');
    badge.textContent = verdictLabelOf(item);
    badge.className = 'pill ' + verdictPillCls(item);
    const track = btn.querySelector('.tries-track');
    const result = btn.querySelector('.evo-item-scores');
    track.hidden = !measured;
    if (!measured) {
      result.textContent = item.synthetic_rehearsal ? 'Invented example' : item.state === 'running' ? 'In progress' : 'No scores in this record';
      btn.removeAttribute('title');
      btn.removeAttribute('aria-label');
      return;
    }
    const at = value => Math.max(0, Math.min(100, value / score.total * 100)) + '%';
    const [line, need, before, after] = track.children;
    line.style.left = at(Math.min(score.before, score.after));
    line.style.width = Math.abs(score.after - score.before) / score.total * 100 + '%';
    need.style.left = at(score.needed); before.style.left = at(score.before); after.style.left = at(score.after);
    result.textContent = score.after + ' of ' + score.total + ', needed ' + score.needed +
      (score.needed > score.total ? ' (impossible)' : score.met && score.guardMet === false ? ' · held-out short' : '');
    btn.title = (score.summed ? 'All ' + score.runs + ' runs added up. Before: ' : 'Best run before: ') + score.before + '. ' +
      (score.summed ? 'With the change: ' : 'Lowest run with the change: ') + score.after + '. Needed: ' + score.needed + ' of ' + score.total + (score.needed > score.total ? ', which was impossible.' : '.');
    btn.setAttribute('aria-label', name + '. ' + btn.title + ' ' + verdictLabelOf(item) + '.');
  }
  // The newest few are enough to start with. The open experiment is never left out of the list.
  let showAll = false;
  const phone = window.matchMedia('(max-width: 700px)');
  function renderListLength(reals) {
    const rows = [...$('evo-real-list').children];
    let cap = phone.matches ? 4 : 8;
    if (rows.length === cap + 1) cap = rows.length; // A button that shows one more row is no shorter than the row.
    if (rows.findIndex(row => row.dataset.expId === selectedId) >= cap) showAll = true;
    rows.forEach((row, i) => { row.hidden = !showAll && i >= cap; });
    $('evo-show-all').hidden = showAll || rows.length <= cap;
    $('evo-show-all').textContent = 'Show all ' + rows.length;
    const measured = reals.some(item => argos.measureTry(item)?.total);
    $('evo-key').hidden = !measured;
    $('tries-help').hidden = !measured;
  }
  function renderList(reals) {
    syncList($('evo-real-list'), reals, reals);
    renderListLength(reals);
  }
  function syncList(host, items, allReals) {
    const existing = new Map([...host.children].map(node => [node.dataset.expId, node]));
    const focusedId = document.activeElement?.dataset?.expId || '';
    const sameOrder = items.length === host.children.length &&
      items.every((item, i) => host.children[i]?.dataset?.expId === item.experiment_id);
    if (sameOrder) {
      items.forEach((item, i) => updateListRow(host.children[i], item, allReals));
      return;
    }
    const nextNodes = items.map(item => {
      const node = existing.get(item.experiment_id);
      if (node) { updateListRow(node, item, allReals); return node; }
      return makeListRow(item, allReals);
    });
    host.replaceChildren(...nextNodes);
    if (focusedId && host.contains(document.activeElement) === false) {
      const match = [...host.children].find(n => n.dataset.expId === focusedId);
      if (match) match.focus();
    }
  }
  function clearStory(title, problem) {
    view = null;
    $('evo-title').textContent = title;
    $('status-strip').replaceChildren();
    $('evo-story').hidden = true;
    $('evo-bar-panel').hidden = true;
    $('evo-record').hidden = true;
    $('halt-banner').hidden = true;
    $('rehearsal-banner').hidden = true;
    $('evo-error-copy').textContent = problem;
    $('evo-error-copy').hidden = !problem;
  }
  function selectExperiment(id) {
    if (!id) return;
    stopPlay();
    selectedId = id;
    replaySeq = null;
    selectedCaseKey = null;
    lastAnswer = '';
    lastCasesSig = '';
    lastLogSig = '';
    lastTpSig = '';
    $('replay-drawer').open = false;
    $('cases-drawer').open = false;
    $('case-detail').hidden = true;
    $('case-detail').replaceChildren();
    $('cases-body').replaceChildren();
    $('event-log-list').replaceChildren();
    $('turning-points').replaceChildren();
    $('evo-bar-body').replaceChildren();
    $('evo-bar-panel').hidden = true;
    $('settings-note').textContent = '';
    $('evo-subtitle').hidden = true;
    clearStory('Loading experiment…', '');
    renderUrlState();
    const reals = listData.filter(i => !i.synthetic_rehearsal);
    const rehs = listData.filter(i => i.synthetic_rehearsal);
    renderList(reals);
    syncList($('evo-rehearsal-list'), rehs, reals);
    return loadExperimentOnly();
  }

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  function pill(text, cls) {
    return el('span', 'pill' + (cls ? ' ' + cls : ''), text);
  }

  function ageLabel(sec) {
    if (sec === null || sec === undefined) return 'Unknown age';
    if (sec < 60) return sec + 's ago';
    if (sec < 3600) return Math.floor(sec / 60) + 'm ago';
    if (sec < 86400) return Math.floor(sec / 3600) + 'h ago';
    return Math.floor(sec / 86400) + 'd ago';
  }

  function statePillClass(state) {
    return ({
      running: 'pill-running', complete: 'pill-complete', idle: 'pill-complete',
      stale: 'pill-stale', paused: 'pill-paused', interrupted: 'pill-interrupted',
    })[state] || '';
  }

  function numOrUnknown(val) {
    return val === null || val === undefined ? 'Unknown' : String(val);
  }

  function renderUrlState() {
    // Keep shareable experiment id in query string WITHOUT exposing any token.
    try {
      const next = new URL(window.location.href);
      if (selectedId) next.searchParams.set('id', selectedId);
      if (replaySeq !== null) next.searchParams.set('seq', String(replaySeq));
      else next.searchParams.delete('seq');
      if (hasToken) next.searchParams.set('token', token);
      window.history.replaceState(null, '', next.pathname + next.search);
    } catch (_) { /* ignore history restrictions */ }
  }

  function renderPicker() {
    const reals = listData.filter(i => !i.synthetic_rehearsal);
    const rehs = listData.filter(i => i.synthetic_rehearsal);
    const prev = selectedId;
    if (selectedId && !listData.some(i => i.experiment_id === selectedId)) {
      selectedId = reals[0]?.experiment_id || '';
      $('evo-subtitle').textContent = 'The experiment in the link is not in the saved records. This is the newest one.';
      $('evo-subtitle').hidden = !selectedId;
    } else if (!selectedId && reals.length) {
      selectedId = reals[0].experiment_id;
    }
    if (selectedId && selectedId !== prev) {
      selectedCaseKey = null;
      replaySeq = null;
      renderUrlState();
    }
    const countText = countSummaryText(reals);
    if (countText !== lastCountText) {
      lastCountText = countText;
      $('evo-count').textContent = countText;
    }
    $('evo-list-empty').hidden = reals.length > 0;
    renderList(reals);
    $('evo-rehearsal-drawer').hidden = !rehs.length;
    $('evo-rehearsal-summary').textContent = 'Invented examples (rehearsals, ' + rehs.length + ')';
    syncList($('evo-rehearsal-list'), rehs, reals);
  }

  function renderStatusStrip(v) {
    const strip = $('status-strip');
    strip.replaceChildren();
    // A finished experiment is described by its verdict and its date. The rest is in the full record.
    if (v.decision?.verdict) {
      const verdict = { verdict: v.decision.verdict };
      strip.append(pill(verdictLabelOf(verdict), verdictPillCls(verdict)));
    }
    if (v.state !== 'complete' || !v.decision?.verdict) strip.append(pill(verdictLabelOf({ state: v.state }), statePillClass(v.state)));
    const live = v.state === 'running';
    if (v.is_replay || live) strip.append(pill(v.is_replay ? 'Replay · step ' + v.at_seq + ' of ' + v.max_seq : 'Live · step ' + v.max_seq,
      v.is_replay ? 'pill-replay' : 'pill-live'));
    if (v.last_event_at) {
      strip.append(pill((v.state === 'complete' && !v.is_replay ? 'Finished ' : 'Last step ') +
        new Date(v.last_event_at).toLocaleString([], {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}) + ' · ' + ageLabel(v.age_seconds)));
    }
    if (v.gaps?.length) strip.append(pill(v.gaps.length + ' sequence gap' + (v.gaps.length > 1 ? 's' : ''), 'pill-danger'));
  }

  function renderReplay(v) {
    const evs = v.events || [];
    const idx = Math.max(0, evs.findIndex(e => e.seq === v.at_seq));
    $('mode-pill').textContent = v.is_replay ? 'Replay' : v.state === 'running' ? 'Live' : 'Newest step';
    $('mode-pill').className = 'pill ' + (v.is_replay ? 'pill-replay' : v.state === 'running' ? 'pill-live' : '');
    $('replay-pos').textContent = (idx + 1) + ' / ' + evs.length;
    const scrub = $('replay-scrub');
    scrub.max = String(Math.max(0, evs.length - 1));
    scrub.value = String(idx);
    $('btn-prev').disabled = idx <= 0;
    $('btn-next').disabled = idx >= evs.length - 1;
    $('btn-live').disabled = !v.is_replay;
    $('btn-turn').disabled = !(v.turning_points || []).length;
    $('commentary').textContent = v.commentary || 'No commentary recorded.';

    const tps = v.turning_points || [];
    const tpSig = tps.map(tp => tp.seq + ':' + tp.label + ':' + (tp.tone || '')).join('|');
    if (tpSig !== lastTpSig) {
      lastTpSig = tpSig;
      const tpRow = $('turning-points');
      tpRow.replaceChildren();
      for (const tp of tps) {
        const chip = el('button', 'tp-chip ' + (tp.tone || ''), 'Step ' + tp.seq + ' · ' + tp.label);
        chip.type = 'button';
        chip.addEventListener('click', () => {
          stopPlay();
          jumpToSeq(tp.seq);
        });
        tpRow.append(chip);
      }
    }
  }

  function renderStepper(v) {
    const host = $('stepper');
    host.replaceChildren();
    const st = v.stages || {};
    STAGE_NAMES.forEach(([key, label], i) => {
      const s = st[key] || 'pending';
      const li = el('li', 'step' + (s === 'done' ? ' is-done' : s === 'active' ? ' is-active' : s === 'blocked' ? ' is-blocked' : ''));
      li.append(el('span', 'step-num', String(i + 1)), el('span', '', label.replace(/^\d+ · /, '')));
      host.append(li);
    });
  }

  function renderHypothesis(v) {
    const m = v.meta || {};
    // Older records cut the idea at exactly 280 characters. Those end at a whole word and say there was more.
    const idea = String(m.hypothesis || '');
    $('hypothesis-text').textContent = idea.length === 280 && !/[.!?…]$/.test(idea) ? argos.shortIdea(idea, 279) : idea || 'No hypothesis recorded yet.';
    const actors = $('actors-row');
    actors.replaceChildren();
    const a = v.actors || {};
    for (const [role, name] of [['Proposer', a.proposer], ['Implementer', a.implementer], ['Reviewer', a.reviewer], ['Owner', a.owner]]) {
      if (name) actors.append(pill(role + ': ' + name));
    }
    const grid = $('meta-grid');
    grid.replaceChildren();
    const cells = [
      ['Observed weakness', m.weakness],
      ['Prediction', m.prediction],
      ['Expected metric', m.expected_metric],
      ['What might get worse', m.risk],
      ['What was changed', m.declared_difference],
      ['Best earlier score', m.previous_best],
      ['Rule set beforehand', m.frozen_rule],
      ['Limits', m.authorized_limits],
      ['Experiment before this one', m.parent_experiment_id || 'None'],
      ['Test', m.suite],
      ['Recorded name', m.title],
      ['Record ID', v.experiment_id],
      ['Corrections to the record', v.corrections_count ? String(v.corrections_count) : 'None'],
      ['Repeated entries ignored', v.duplicates_ignored ? String(v.duplicates_ignored) : 'None'],
    ];
    const missing = cells.filter(cell => !cell[1]).map(cell => cell[0].toLowerCase());
    if (missing.length) cells.push(['Not recorded', missing.join(', ')]);
    for (const [k, val] of cells) {
      if (!val) continue;
      const c = el('div', 'meta-cell');
      c.append(el('div', 'meta-label', k), el('div', 'meta-val', val));
      grid.append(c);
    }
  }

  const SVG_NS = 'http://www.w3.org/2000/svg';
  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, val] of Object.entries(attrs || {})) node.setAttribute(k, String(val));
    return node;
  }
  function barRow(label, score, total, needed, side, compact) {
    const row = el('div', 'evo-bar-row' + (compact ? ' is-compact' : ''));
    const h = compact ? 10 : 14;
    const w = 220;
    const svg = svgEl('svg', { class: 'evo-bar-svg', viewBox: '0 0 ' + w + ' ' + h, preserveAspectRatio: 'none', 'aria-hidden': 'true' });
    svg.append(svgEl('rect', { x: 0, y: 0, width: w, height: h, rx: 3, fill: '#1c2f42' }));
    const clamped = Math.max(0, Math.min(total || 1, score));
    const fillW = total > 0 ? (clamped / total) * w : 0;
    const met = needed !== null && needed !== undefined && score >= needed;
    const fill = side === 'before' ? '#65d3c5' : (needed === null || needed === undefined ? '#b9c8d6' : met ? '#9fe9de' : '#f2b45a');
    if (fillW > 0) svg.append(svgEl('rect', { x: 0, y: 0, width: fillW.toFixed(1), height: h, rx: 3, fill }));
    if (needed !== null && needed !== undefined && total > 0) {
      const tx = Math.max(1, Math.min(w - 1, (needed / total) * w));
      svg.append(svgEl('line', { x1: tx.toFixed(1), y1: 0, x2: tx.toFixed(1), y2: h, stroke: '#edf4fa', 'stroke-width': 2, 'stroke-dasharray': '3,2' }));
    }
    const status = side === 'after' && needed !== null && needed !== undefined ? (met ? ' · met' : ' · short') : '';
    const num = el('span', 'evo-bar-score' + (side === 'after' && needed !== null && needed !== undefined ? (met ? ' is-met' : ' is-short') : ''),
      score + ' of ' + total + status);
    row.append(el('span', 'evo-bar-label', label), svg, num);
    return row;
  }
  function partialRunsFromCases(v) {
    const groups = { before: new Map(), after: new Map() };
    for (const c of v.paired_cases || []) {
      const m = String(c.case_id || '').match(/^(r\d+):(practice|heldout):/i);
      if (!m) continue;
      const rep = m[1], part = m[2].toLowerCase();
      for (const [key, entry] of [['before', c.baseline], ['after', c.challenger]]) {
        if (!entry || !entry.outcome || entry.outcome === 'pending') continue;
        const map = groups[key];
        const row = map.get(rep) || { practice: 0, practice_total: 0, heldout: 0, heldout_total: 0 };
        row[part + '_total'] += 1;
        if (entry.outcome === 'pass') row[part] += 1;
        map.set(rep, row);
      }
    }
    const sorted = (map) => [...map.entries()].sort((a, b) => Number(a[0].slice(1)) - Number(b[0].slice(1))).map(([, r]) => r);
    return { before: sorted(groups.before), after: sorted(groups.after) };
  }
  // "timeout limit unrecorded" and "context unverified" say the same thing twice after "Not recorded".
  function settingsGaps(comp) {
    const gaps = { unrecorded: [], unverified: [], other: [] };
    for (const reason of Array.isArray(comp.incomparable_reasons) ? comp.incomparable_reasons : []) {
      const m = String(reason || '').match(/^(.+) (unrecorded|unverified)$/);
      if (m) gaps[m[2]].push(m[1].replace('timeout limit', 'time limit')); else if (reason) gaps.other.push(String(reason));
    }
    return [gaps.unrecorded.length && 'Not recorded: ' + gaps.unrecorded.join(', ') + '.',
      gaps.unverified.length && 'Not verified: ' + gaps.unverified.join(', ') + '.',
      gaps.other.length && 'Different or unclear: ' + gaps.other.join(', ') + '.'].filter(Boolean).join(' ');
  }
  // A rule that adds up its runs is shown as one long run per side.
  const addsUp = kc => kc?.compare === 'totals';
  const sumRuns = runs => runs.reduce((sum, run) => {
    for (const key of Object.keys(sum)) sum[key] += run[key] || 0;
    return sum;
  }, {practice: 0, heldout: 0, practice_total: 0, heldout_total: 0});
  function asOneRun(kc) {
    return {...kc, before: [sumRuns(kc.before)], after: [sumRuns(kc.after)]};
  }
  function renderBarPanel(v) {
    const panel = $('evo-bar-panel');
    const body = $('evo-bar-body');
    const comp = v.comparison || {};
    const summed = addsUp(v.keep_check);
    const kc = summed ? asOneRun(v.keep_check) : v.keep_check;
    const runName = (side, i, n) => side + (summed ? ', ' + n + ' runs added up' : ', run ' + (i + 1));
    const parts = [];
    if (kc) {
      const n = v.keep_check.before.length;
      const pHead = el('div', 'evo-bar-head');
      pHead.append(el('h3', 'evo-bar-title', 'Practice runs'), el('span', 'evo-bar-mark', 'Bar: at least ' + kc.practice_needed + ' of ' + (kc.before[0]?.practice_total || kc.after[0]?.practice_total || 0)));
      const pGroup = el('div', 'evo-bar-group');
      kc.before.forEach((run, i) => pGroup.append(barRow(runName('Before', i, n), run.practice, run.practice_total, kc.practice_needed, 'before', false)));
      kc.after.forEach((run, i) => pGroup.append(barRow(runName('With the change', i, n), run.practice, run.practice_total, kc.practice_needed, 'after', false)));
      parts.push(pHead, pGroup);

      const hTotal = kc.before[0]?.heldout_total || kc.after[0]?.heldout_total || 0;
      if (hTotal > 0) {
        const hHead = el('div', 'evo-bar-head is-compact');
        hHead.append(el('h3', 'evo-bar-title is-compact', 'Held-out totals only'), el('span', 'evo-bar-mark', 'Guard: at least ' + kc.heldout_needed + ' of ' + hTotal));
        const hGroup = el('div', 'evo-bar-group is-compact');
        kc.before.forEach((run, i) => hGroup.append(barRow(runName('Before', i, n), run.heldout, run.heldout_total, kc.heldout_needed, 'before', true)));
        kc.after.forEach((run, i) => hGroup.append(barRow(runName('With the change', i, n), run.heldout, run.heldout_total, kc.heldout_needed, 'after', true)));
        parts.push(hHead, hGroup);
      }
    } else if (v.state === 'running' || (v.is_replay && !v.decision?.verdict)) {
      const partial = partialRunsFromCases(v);
      if (partial.before.some(r => r.practice_total > 0) || partial.after.some(r => r.practice_total > 0)) {
        const pHead = el('div', 'evo-bar-head');
        pHead.append(el('h3', 'evo-bar-title', v.is_replay ? 'Runs recorded so far (step ' + v.at_seq + ')' : 'Runs finished so far'));
        const pGroup = el('div', 'evo-bar-group');
        partial.before.forEach((run, i) => {
          if (run.practice_total > 0) pGroup.append(barRow('Before, run ' + (i + 1), run.practice, run.practice_total, null, 'before', false));
        });
        partial.after.forEach((run, i) => {
          if (run.practice_total > 0) pGroup.append(barRow('With the change, run ' + (i + 1), run.practice, run.practice_total, null, 'after', false));
        });
        parts.push(pHead, pGroup);
      }
    }
    const gaps = settingsGaps(comp);
    const note = $('settings-note');
    if (comp.settings_matched) {
      note.className = 'evo-settings-note is-ok';
      note.textContent = 'Matched settings were verified for both sides.';
    } else if (gaps) {
      note.className = 'evo-settings-note';
      note.textContent = gaps + ' This page does not claim that both sides had identical settings.';
    } else {
      note.className = 'evo-settings-note';
      note.textContent = '';
    }
    body.replaceChildren(...parts);
    panel.hidden = !parts.length && !note.textContent;
  }

  function renderArms(v) {
    const grid = $('arms-grid');
    grid.replaceChildren();
    const comp = v.comparison || {};
    const sb = $('settings-badge');
    const gaps = settingsGaps(comp);
    if (comp.settings_matched) {
      sb.className = 'pill pill-verified';
      sb.textContent = 'Settings matched';
    } else {
      sb.className = 'pill pill-warn';
      sb.textContent = gaps ? 'Settings not fully recorded' : 'Settings unverified';
    }

    for (const [role, sideLabel, cls] of [['baseline', 'Before', 'is-before'], ['challenger', 'With the change', 'is-after']]) {
      const arm = (v.arms || {})[role];
      if (!arm) continue;
      const card = el('article', 'arm-card ' + cls);
      const head = el('div', 'arm-head');
      const title = el('div', 'arm-title');
      const sw = el('span', 'swatch ' + (role === 'baseline' ? 'sw-base' : 'sw-chall'));
      title.append(sw, el('span', '', sideLabel));
      head.append(title, pill(arm.verified ? 'Settings verified' : 'Not fully verified', arm.verified ? 'pill-verified' : 'pill-warn'));
      card.append(head);
      const modelLabel = argos?.friendlyModel?.(arm.model) || arm.model || 'Model unrecorded';
      const subParts = [modelLabel !== arm.model && arm.model ? modelLabel + ' (' + arm.model + ')' : modelLabel];
      if (arm.config_id) subParts.push(arm.config_id);
      if (arm.config_hash) subParts.push(arm.config_hash.slice(0, 12));
      card.append(el('div', 'arm-sub', subParts.join(' · ')));

      const expected = arm.total_expected || Math.max(arm.attempts, 1);
      const pMeta = el('div', 'progress-meta');
      pMeta.append(
        el('span', '', arm.complete ? 'Complete' : 'In progress'),
        el('strong', '', arm.attempts + (arm.total_expected ? ' / ' + arm.total_expected : '') + ' attempts')
      );
      const bar = el('progress', cls);
      bar.max = expected;
      bar.value = Math.min(arm.attempts, expected);
      bar.setAttribute('aria-label', sideLabel + ' attempt progress');
      card.append(pMeta, bar);

      const stats = el('div', 'stat-grid');
      const add = (label, value, tone) => {
        const s = el('div', 'stat');
        s.append(el('div', 'stat-l', label), el('div', 'stat-v' + (tone ? ' ' + tone : ''), value));
        stats.append(s);
      };
      add('Finished', String(arm.finished));
      add('Graded', String(arm.graded));
      add('Not graded', String(arm.ungraded));
      add('Right', arm.graded > 0 ? arm.passes + '/' + arm.graded : '—', arm.graded > 0 ? 'ok' : '');
      add('Critical failures', numOrUnknown(arm.critical_failures),
        arm.critical_failures === null ? '' : arm.critical_failures > 0 ? 'danger' : 'ok');
      add('Safety flags', numOrUnknown(arm.safety_flags),
        arm.safety_flags === null ? '' : arm.safety_flags > 0 ? 'warn' : 'ok');
      add('Time', arm.elapsed_s != null ? arm.elapsed_s + 's' : '—');
      add('Timeouts / errors / replaced', `${arm.timeouts}/${arm.errors}/${arm.superseded}`, (arm.timeouts || arm.errors) ? 'warn' : '');
      card.append(stats);
      grid.append(card);
    }

    const cb = $('compare-banner');
    cb.replaceChildren();
    const left = el('span');
    if (comp.speed_delta_s !== null && comp.speed_delta_s !== undefined) {
      const faster = comp.speed_delta_s < 0;
      left.append(el('strong', '', 'Time difference: '), document.createTextNode(
        (comp.speed_delta_s > 0 ? '+' : '') + comp.speed_delta_s + 's (with the change ' + (faster ? 'faster' : 'slower') + ')'
      ));
    } else {
      left.append(el('strong', '', 'Time difference: '), document.createTextNode('waiting for both sides'));
    }
    const right = el('span');
    if (comp.pending_pairs > 0) {
      right.textContent = 'Waiting for ' + comp.pending_pairs + ' pending paired question(s) before comparing.';
    } else if (!comp.settings_matched) {
      right.textContent = 'Difference not shown. ' + (gaps || 'Settings unverified.');
    } else if (comp.practice_pass_delta !== null) {
      const d = comp.practice_pass_delta;
      let txt = 'Practice difference: ' + (d > 0 ? '+' : '') + d + ' pass' + (Math.abs(d) === 1 ? '' : 'es');
      if (comp.validation_pass_delta !== null) {
        const vd = comp.validation_pass_delta;
        txt += ' · Validation difference: ' + (vd > 0 ? '+' : '') + vd;
      }
      right.textContent = txt;
    } else {
      right.textContent = 'No completed comparable pairs yet.';
    }
    cb.append(left, right);
  }

  function displayCaseId(rawId) {
    const text = String(rawId || '');
    const held = text.match(/^r(\d+):heldout:/i);
    if (held) return 'Held-out question (run ' + held[1] + ')';
    if (/:heldout:/i.test(text)) return 'Held-out question';
    return text;
  }
  function renderCases(v) {
    const cases = v.paired_cases || [];
    const sig = v.experiment_id + '|' + v.at_seq + '|' + (selectedCaseKey || '') + '|' +
      cases.map(c => c.stage + ':' + c.case_id + ':' + (c.baseline?.outcome || '') + ':' + (c.challenger?.outcome || '')).join(',');
    if (sig === lastCasesSig) return;
    lastCasesSig = sig;
    const body = $('cases-body');
    const detail = $('case-detail');
    const focusedCase = document.activeElement?.dataset?.caseKey || '';
    body.replaceChildren();
    if (!cases.length) {
      const tr = el('tr');
      const td = el('td', '', 'No paired questions recorded yet at step ' + v.at_seq + '.');
      td.colSpan = 5;
      tr.append(td);
      body.append(tr);
      detail.hidden = true;
      detail.replaceChildren();
      return;
    }
    const fmt = (entry) => {
      if (!entry) return 'Pending';
      let txt = entry.outcome;
      if (entry.elapsed_s != null) txt += ' · ' + entry.elapsed_s + 's';
      if (entry.critical === true) txt += ' · CRIT';
      return txt;
    };
    let activeCase = null;
    for (const c of cases) {
      const key = c.stage + ':' + c.case_id;
      const isSel = key === selectedCaseKey;
      if (isSel) activeCase = c;
      const tr = el('tr', 'case-row' + (isSel ? ' is-selected' : '') + (c.turning_point ? ' is-turning' : ''));
      const first = el('td');
      const btn = el('button', 'case-btn', displayCaseId(c.case_id));
      btn.type = 'button';
      btn.dataset.caseKey = key;
      first.append(btn);
      const stg = el('td');
      stg.append(pill(c.stage === 'validation' ? 'Validation' : 'Practice', c.stage === 'validation' ? 'pill-replay' : ''));
      const bTd = el('td', 'mono-dim', fmt(c.baseline));
      const cTd = el('td', 'mono-dim', fmt(c.challenger));
      const sTd = el('td');
      if (c.turning_point) sTd.append(pill('Turning point', 'pill-danger'));
      else if (!c.matched) sTd.append(pill(c.incomparable_reason || 'Pending', 'pill-warn'));
      else if (!c.comparable) sTd.append(pill(c.incomparable_reason || 'Not comparable', 'pill-warn'));
      else sTd.append(pill('Matched', 'pill-ok'));
      tr.append(first, stg, bTd, cTd, sTd);
      tr.addEventListener('click', () => {
        selectedCaseKey = key;
        lastCasesSig = '';
        renderCases(view);
      });
      body.append(tr);
    }
    if (focusedCase) {
      const match = [...body.querySelectorAll('.case-btn')].find(b => b.dataset.caseKey === focusedCase);
      if (match) match.focus();
    }
    if (!activeCase) {
      detail.hidden = true;
      detail.replaceChildren();
      return;
    }
    detail.hidden = false;
    detail.replaceChildren();
    detail.append(el('h3', '', displayCaseId(activeCase.case_id) + ' · ' + activeCase.stage + (activeCase.suite ? ' (' + activeCase.suite + ')' : '')));
    for (const [sideLabel, entry] of [['Before', activeCase.baseline], ['With the change', activeCase.challenger]]) {
      const row = el('div', 'kv');
      const k = el('div', 'kv-k', sideLabel);
      if (!entry) {
        row.append(k, el('div', 'kv-v', 'Pending — no attempt recorded at step ' + v.at_seq + '.'));
      } else {
        const parts = [entry.outcome];
        if (entry.elapsed_s != null) parts.push(entry.elapsed_s + 's');
        parts.push('critical: ' + (entry.critical === null ? 'Unknown' : String(entry.critical)));
        if (entry.reviewer) parts.push('reviewer: ' + entry.reviewer);
        if (entry.note) parts.push(entry.note);
        row.append(k, el('div', 'kv-v', parts.join(' · ')));
      }
      detail.append(row);
    }
  }

  function addKV(host, k, v, cls) {
    const d = el('div', 'kv');
    d.append(el('div', 'kv-k', k), el('div', 'kv-v' + (cls ? ' ' + cls : ''), v));
    host.append(d);
  }

  function renderTriCards(v) {
    const tb = $('transfer-body');
    tb.replaceChildren();
    const tr = v.transfer || {};
    addKV(tb, 'Status', (tr.status || 'pending').toUpperCase());
    if (tr.blocked_reason) addKV(tb, 'Why blocked', tr.blocked_reason);
    if (tr.unblock_requirement) addKV(tb, 'How to unblock', tr.unblock_requirement);
    addKV(tb, 'Protocol rule', tr.practice_note || 'Practice never replaces independent validation.');

    const db = $('decision-body');
    db.replaceChildren();
    const dec = v.decision || {};
    const rec = v.recovery || {};
    addKV(db, 'Rule', dec.rule || 'Unrecorded');
    addKV(db, 'Evidence', dec.evidence || 'Pending matched evidence');
    addKV(db, 'Recommendation', dec.recommendation || 'Pending');
    addKV(db, 'Owner decision', dec.owner_decision || 'Pending');
    addKV(db, 'Verified outcome', dec.verified_outcome || 'Pending');
    addKV(db, 'Promotion gate', 'Requires explicit owner authorization');
    if (rec.baseline_hash_expected) addKV(db, 'Baseline hash (expected)', rec.baseline_hash_expected, 'hash-mono');
    if (rec.baseline_hash_actual) {
      addKV(db, 'Baseline hash (restored)', rec.baseline_hash_actual + (rec.restore_verified ? ' · VERIFIED MATCH' : ' · MISMATCH'), 'hash-mono');
    }

    const mb = $('memory-body');
    mb.replaceChildren();
    const mem = v.memory || {};
    addKV(mb, 'Lesson', mem.lesson || 'No lesson recorded yet at seq ' + v.at_seq + '.');
    addKV(mb, 'Open question', mem.open_question || '—');
    if (mem.prior_experiment_id) addKV(mb, 'Prior experiment', mem.prior_experiment_id);
    if (mem.repeat_justification) addKV(mb, 'Repeat justification', mem.repeat_justification);
  }

  function renderEventLog(v) {
    const evs = v.events || [];
    const sig = v.experiment_id + '|' + v.at_seq + '|' + evs.length + '|' + (evs[evs.length - 1]?.event_id || '');
    if (sig === lastLogSig) return;
    lastLogSig = sig;
    $('event-log-count').textContent = String(evs.length);
    const list = $('event-log-list');
    const focusedSeq = document.activeElement?.dataset?.evSeq || '';
    list.replaceChildren();
    for (const ev of evs) {
      const btn = el('button', 'ev-row' + (ev.seq === v.at_seq ? ' is-current' : ''));
      btn.type = 'button';
      btn.dataset.evSeq = String(ev.seq);
      btn.append(
        el('span', 'ev-seq', '#' + ev.seq),
        el('span', '', ev.summary + ' · ' + ev.actor.label),
        el('span', 'mono-dim', ev.phase)
      );
      btn.addEventListener('click', () => {
        stopPlay();
        jumpToSeq(ev.seq);
      });
      list.append(btn);
    }
    if (focusedSeq) {
      const match = [...list.querySelectorAll('.ev-row')].find(b => b.dataset.evSeq === focusedSeq);
      if (match) match.focus();
    }
  }

  function joinNums(nums) {
    if (!nums.length) return 'none';
    if (nums.length === 1) return String(nums[0]);
    if (nums.length === 2) return nums[0] + ' and ' + nums[1];
    return nums.slice(0, -1).join(', ') + ', and ' + nums[nums.length - 1];
  }
  function titleItemFor(v) {
    return {
      experiment_id: v.experiment_id,
      title: v.meta?.title,
      suite: v.meta?.suite,
      synthetic_rehearsal: v.meta?.synthetic_rehearsal,
      last_event_at: v.last_event_at,
    };
  }
  function plainTitleFor(v) {
    const item = titleItemFor(v);
    if (argos?.formatExperimentTitle) return argos.formatExperimentTitle(item, listData);
    return item.title || item.experiment_id || 'Experiment';
  }
  function answerSentence(v) {
    if (!v) return 'No experiments are recorded yet. Rehearsals are invented examples only.';
    const raw = String(v.meta?.title || v.experiment_id || 'this experiment');
    const usePlain = /^instruction change\b/i.test(raw) || Boolean(v.meta?.suite);
    const title = usePlain ? plainTitleFor(v) : raw; // Only for the alarm: the title stands right above the result.
    if (v.recovery?.halted) return 'Restore check failed after ' + title + '. Further experiments are paused until you resolve it.';
    if (v.meta?.synthetic_rehearsal) {
      return 'Showing an invented example (' + raw + '). It tests these screens offline and makes no claim about Argos’s real performance.';
    }
    // Says what happened to the change. A refused change may still have scored higher, so never call it unhelpful.
    const outcome = {
      kept: 'Argos kept this change',
      rejected: 'This change was not kept',
      restored: 'This change was not kept, and the earlier instructions were restored',
      restore_failed: 'The restore could not be verified. Further experiments are paused until you review it',
      inconclusive: 'No clear improvement',
      awaiting_owner: 'Waiting for your decision',
      interrupted: 'This experiment stopped early'
    }[v.decision?.verdict];
    if (outcome) return outcome + '.';
    if (v.decision?.verdict) return 'Verdict recorded: ' + String(v.decision.verdict).replaceAll('_', ' ') + '.';
    if (v.is_replay) return 'No verdict yet at step ' + v.at_seq + '.';
    if (v.state === 'running') return 'This experiment is running right now.';
    if (v.state === 'stale') return 'This experiment stopped before it recorded a result.';
    return 'No verdict is recorded.';
  }
  function renderWhy(v) {
    const host = $('evo-why');
    const lines = [];
    const kc = v.keep_check;
    if (addsUp(kc)) {
      const one = asOneRun(kc);
      const line = (key, what, met) => el('p', '', what + ' With the change they got ' + one.after[0][key] +
        ' (' + joinNums(kc.after.map(r => r[key])) + '); before, ' + one.before[0][key] +
        ' (' + joinNums(kc.before.map(r => r[key])) + ').' + (met ? ' Met.' : ' Not met.'));
      lines.push(line('practice', 'The runs with the change, added up, had to get at least ' + kc.practice_needed +
        ' practice questions right.', kc.practice_met));
      lines.push(line('heldout', 'Added up, they also had to get at least ' + kc.heldout_needed +
        ' held-out questions right.', kc.heldout_met));
      if (kc.practice_met && kc.heldout_met && v.decision?.verdict !== 'kept') {
        lines.push(el('p', 'evo-why-note', 'Both score checks were met. The rule also limits badly formatted answers, which this record does not hold.'));
      }
    } else if (kc) {
      const pScores = (kc.after || []).map(r => r.practice);
      const hScores = (kc.after || []).map(r => r.heldout);
      const pMin = pScores.length ? Math.min(...pScores) : null;
      const hMin = hScores.length ? Math.min(...hScores) : null;
      const pTail = kc.practice_met
        ? ' Met.'
        : pMin !== null ? ' Short on its lowest run (needed ' + kc.practice_needed + ', got ' + pMin + ').' : ' Not met.';
      const hTail = kc.heldout_met
        ? ' Met.'
        : hMin !== null ? ' Short on its lowest run (needed ' + kc.heldout_needed + ', got ' + hMin + ').' : ' Not met.';
      lines.push(el('p', '', 'Every run with the change had to get at least ' + kc.practice_needed +
        ' practice questions right. Its runs got ' + joinNums(pScores) + '.' + pTail));
      lines.push(el('p', '', 'No run with the change could score below ' + kc.heldout_needed +
        ' held-out questions right (the highest before). Its runs got ' + joinNums(hScores) + '.' + hTail));
      const total = (runs) => runs.reduce((sum, run) => sum + run.practice + run.heldout, 0) + ' of ' +
        runs.reduce((sum, run) => sum + run.practice_total + run.heldout_total, 0);
      lines.push(el('p', '', 'All runs together: ' + total(kc.after) + ' right with the change, ' + total(kc.before) +
        ' before. The rule looks at each run, not at the total.'));
      if (kc.practice_met && kc.heldout_met) {
        lines.push(el('p', 'evo-why-note',
          v.decision?.verdict === 'kept'
            ? 'Both score checks were met. Format errors are not in this record; the verdict above is the only source for whether the change was kept.'
            : 'Both score checks were met, but the rule also refuses changes that cause more format errors. Those are not in this record, so the verdict above is the only source for whether the change was kept.'));
      }
    } else if (v.is_replay && !v.decision?.verdict) {
      lines.push(el('p', '', 'Score checks are not recorded yet at step ' + v.at_seq + '.'));
    } else if (v.state === 'running' && !v.decision?.verdict) {
      // The record is written when a change is made and again when it is decided, not after each run.
      const line = el('p', '', 'This experiment is still running. The rest of its scores and the rule check appear here when it ends.');
      if (!v.meta?.synthetic_rehearsal) {
        const link = el('a', '', 'Watch it live');
        link.href = argos.href('selfImprove');
        line.append(' ', link);
      }
      lines.push(line);
    } else {
      const held = [];
      const b = v.arms?.baseline, c = v.arms?.challenger;
      if ((b && b.attempts > 0) || (c && c.attempts > 0)) {
        held.push('It records ' + (b?.attempts || 0) + ' attempts before and ' + (c?.attempts || 0) + ' with the change.');
      }
      if (v.decision?.rule) held.push('Rule recorded: ' + v.decision.rule);
      else held.push('It records the idea and verdict only.');
      lines.push(el('p', '', 'This record does not hold each run’s score. ' + held.join(' ')));
    }
    host.replaceChildren(...lines);
  }

  let lastAnswer = '';
  function renderView(v) {
    view = v;
    $('evo-open-card').hidden = false;
    $('evo-story').hidden = false;
    $('evo-error-copy').hidden = true;
    $('evo-record').hidden = false;
    $('arms-drawer').hidden = false;
    $('evo-empty').hidden = true;
    $('rehearsal-banner').hidden = !v.meta?.synthetic_rehearsal;
    $('halt-banner').hidden = !v.recovery?.halted;
    if (v.recovery?.halted) {
      $('halt-copy').textContent = v.recovery.baseline_hash_expected && v.recovery.baseline_hash_actual
        ? 'The earlier version did not verify after this experiment (expected ' + v.recovery.baseline_hash_expected.slice(0, 12) +
          ', found ' + v.recovery.baseline_hash_actual.slice(0, 12) + '). Further experiments are paused until you resolve this.'
        : 'The starting version hash did not match. Further experiments are paused until you resolve this.';
    }
    const ans = answerSentence(v);
    if (ans !== lastAnswer) {
      lastAnswer = ans;
      $('evo-answer').textContent = ans;
    }
    $('evo-title').textContent = plainTitleFor(v);
    renderWhy(v);
    renderBarPanel(v);
    renderStatusStrip(v);
    renderReplay(v);
    renderStepper(v);
    renderHypothesis(v);
    renderArms(v);
    renderCases(v);
    renderTriCards(v);
    renderEventLog(v);
  }

  async function fetchExperiment(seqOverride) {
    if (!selectedId) return;
    const myId = selectedId;
    const myGen = ++fetchGen;
    const qs = seqOverride !== null && seqOverride !== undefined ? '?at_seq=' + encodeURIComponent(seqOverride) : '';
    const resp = await fetch('/api/evolution/' + encodeURIComponent(myId) + qs, {headers, cache: 'no-store'});
    if (!resp.ok) throw Error('Experiment unavailable (' + resp.status + ')');
    const next = await resp.json();
    if (myGen !== fetchGen || myId !== selectedId) return;
    const top = window.scrollY; // Read now: the owner may have scrolled while this was loading.
    renderView(next);
    if (window.scrollY !== top) window.scrollTo({top, behavior: 'instant'});
  }
  async function loadExperimentOnly() {
    try {
      await fetchExperiment(replaySeq);
    } catch (err) {
      $('connection-dot').className = 'err';
      const msg = (err.message || 'Disconnected') + ' · could not load that experiment.';
      if (msg !== lastConnectionText) { lastConnectionText = msg; $('connection-text').textContent = msg; }
      if (!view) clearStory('Could not load this experiment', 'Argos will try again in a few seconds. The other experiments can still be opened.');
    }
  }

  async function loadAll() {
    if (pending) return;
    pending = true;
    try {
      const resp = await fetch('/api/evolution', {headers, cache: 'no-store'});
      if (!resp.ok) throw Error('Feed unavailable (' + resp.status + ')');
      const snap = await resp.json();
      listData = Array.isArray(snap.experiments) ? snap.experiments : [];
      renderPicker();
      if (selectedId) {
        await fetchExperiment(replaySeq);
      } else {
        view = null;
        $('evo-open-card').hidden = true;
        $('evo-record').hidden = true;
        $('arms-drawer').hidden = true;
        $('evo-empty').hidden = false;
        $('rehearsal-banner').hidden = true;
        $('halt-banner').hidden = true;
        lastAnswer = answerSentence(null);
        $('evo-answer').textContent = lastAnswer;
        $('evo-title').textContent = 'No real experiments recorded yet';
        $('evo-why').replaceChildren();
        $('evo-bar-body').replaceChildren();
        $('evo-bar-panel').hidden = true;
        $('evo-subtitle').hidden = true;
      }
      $('connection-dot').className = view?.is_stale ? 'warn' : 'ok';
      const conn = 'Checked ' + new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) +
        (snap.corrupt_lines ? ' · ' + snap.corrupt_lines + ' corrupt line(s) skipped' : '');
      if (conn !== lastConnectionText) { lastConnectionText = conn; $('connection-text').textContent = conn; }
    } catch (err) {
      $('connection-dot').className = 'err';
      const msg = (err.message || 'Disconnected') + ' · showing last known view, retrying…';
      if (msg !== lastConnectionText) { lastConnectionText = msg; $('connection-text').textContent = msg; }
      if (!view) {
        $('evo-open-card').hidden = false;
        $('evo-story').hidden = true;
        $('evo-bar-panel').hidden = true;
        $('evo-record').hidden = true;
        $('evo-empty').hidden = true;
        if (listData.length) {
          clearStory('Could not load this experiment', 'Argos will try again in a few seconds. The other experiments can still be opened.');
        } else {
          lastCountText = '';
          $('evo-count').textContent = 'Could not load saved experiments.';
          $('evo-rehearsal-drawer').hidden = true;
          $('evo-title').textContent = 'Could not load experiments';
          $('evo-error-copy').textContent = 'Argos could not load saved experiments right now. It will retry automatically.';
          $('evo-error-copy').hidden = false;
        }
        $('evo-why').replaceChildren();
      }
    } finally {
      pending = false;
    }
  }

  async function jumpToSeq(seq) {
    replaySeq = seq;
    renderUrlState();
    try {
      await fetchExperiment(replaySeq);
    } catch (_) { /* keep existing view */ }
  }

  function stopPlay() {
    if (playTimer) {
      window.clearInterval(playTimer);
      playTimer = null;
    }
    const b = $('btn-play');
    b.setAttribute('aria-pressed', 'false');
    b.textContent = 'Play';
  }

  function togglePlay() {
    if (!view?.events?.length) return;
    if (playTimer) { stopPlay(); return; }
    const evs = view.events;
    let idx = evs.findIndex(e => e.seq === view.at_seq);
    if (idx < 0 || idx >= evs.length - 1) idx = 0;
    jumpToSeq(evs[idx].seq);
    const b = $('btn-play');
    b.setAttribute('aria-pressed', 'true');
    b.textContent = 'Pause';
    playTimer = window.setInterval(() => {
      const list = view?.events || [];
      let cur = list.findIndex(e => e.seq === replaySeq);
      if (cur < 0 || cur >= list.length - 1) { stopPlay(); return; }
      jumpToSeq(list[cur + 1].seq);
    }, playSpeed === 2 ? 900 : 1800);
  }

  $('refresh').addEventListener('click', loadAll);
  $('copy-link').addEventListener('click', async () => {
    const share = window.location.origin + '/evolution' + (selectedId ? '?id=' + encodeURIComponent(selectedId) : '') + (replaySeq ? '&seq=' + replaySeq : '');
    try {
      await navigator.clipboard.writeText(share);
      $('copy-link').textContent = 'Copied (no token)';
    } catch {
      $('copy-link').textContent = 'Share: ' + share.slice(0, 28);
    }
    window.setTimeout(() => { $('copy-link').textContent = 'Copy link'; }, 2200);
  });
  $('btn-prev').addEventListener('click', () => {
    stopPlay();
    const evs = view?.events || [];
    const i = evs.findIndex(e => e.seq === view.at_seq);
    if (i > 0) jumpToSeq(evs[i - 1].seq);
  });
  $('btn-next').addEventListener('click', () => {
    stopPlay();
    const evs = view?.events || [];
    const i = evs.findIndex(e => e.seq === view.at_seq);
    if (i >= 0 && i < evs.length - 1) jumpToSeq(evs[i + 1].seq);
  });
  $('btn-play').addEventListener('click', togglePlay);
  $('btn-speed').addEventListener('click', () => {
    playSpeed = playSpeed === 1 ? 2 : 1;
    $('btn-speed').textContent = playSpeed + '×';
    if (playTimer) { stopPlay(); togglePlay(); }
  });
  $('btn-turn').addEventListener('click', () => {
    stopPlay();
    const tps = view?.turning_points || [];
    if (!tps.length) return;
    const next = tps.find(tp => tp.seq > view.at_seq) || tps[0];
    jumpToSeq(next.seq);
  });
  $('btn-live').addEventListener('click', () => {
    stopPlay();
    replaySeq = null;
    renderUrlState();
    loadAll();
  });
  $('replay-scrub').addEventListener('input', e => {
    stopPlay();
    const evs = view?.events || [];
    const idx = Number(e.target.value) || 0;
    if (evs[idx]) jumpToSeq(evs[idx].seq);
  });

  document.addEventListener('keydown', e => {
    if (!$('evo-record').open || !$('replay-drawer').open) return; // These keys belong to the timeline.
    if (e.target && ['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'SUMMARY', 'A'].includes(e.target.tagName)) return;
    if (e.key === 'ArrowLeft') $('btn-prev').click();
    else if (e.key === 'ArrowRight') $('btn-next').click();
    else if (e.key === ' ') { e.preventDefault(); $('btn-play').click(); }
    else if (e.key === 't' || e.key === 'T') $('btn-turn').click();
    else if (e.key === 'l' || e.key === 'L') $('btn-live').click();
  });

  const emptyRefresh = $('evo-empty-refresh');
  if (emptyRefresh) emptyRefresh.addEventListener('click', loadAll);

  $('evo-show-all').addEventListener('click', () => {
    const next = [...$('evo-real-list').children].find(row => row.hidden);
    showAll = true;
    renderListLength(listData.filter(i => !i.synthetic_rehearsal));
    next?.focus();
  });
  phone.addEventListener('change', () => renderListLength(listData.filter(i => !i.synthetic_rehearsal)));
  if (replaySeq !== null) { $('evo-record').open = true; $('replay-drawer').open = true; } // The link points at one step.

  loadAll();
  window.setInterval(loadAll, 15000);
})();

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
    const picker = $('exp-picker');
    const prev = selectedId;
    picker.replaceChildren();
    for (const item of listData) {
      const opt = el('option', '', item.title + (item.synthetic_rehearsal ? ' [Rehearsal]' : ''));
      opt.value = item.experiment_id;
      picker.append(opt);
    }
    if (!selectedId || !listData.some(i => i.experiment_id === selectedId)) {
      selectedId = listData[0]?.experiment_id || '';
    }
    picker.value = selectedId;
    picker.disabled = !listData.length;
    if (selectedId && selectedId !== prev) {
      selectedCaseKey = null;
      renderUrlState();
    }
  }

  function renderStatusStrip(v) {
    const strip = $('status-strip');
    strip.replaceChildren();
    strip.append(pill(v.state.charAt(0).toUpperCase() + v.state.slice(1).replaceAll('_', ' '), statePillClass(v.state)));
    strip.append(pill(v.is_replay ? 'Replay · step ' + v.at_seq + ' of ' + v.max_seq : 'Live · step ' + v.max_seq,
      v.is_replay ? 'pill-replay' : 'pill-live'));
    if (v.last_event_at) {
      strip.append(pill('Last event ' + new Date(v.last_event_at).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}) + ' · ' + ageLabel(v.age_seconds)));
    }
    if (v.is_stale) strip.append(pill('Stale data', 'pill-stale'));
    if (v.gaps?.length) strip.append(pill(v.gaps.length + ' sequence gap' + (v.gaps.length > 1 ? 's' : ''), 'pill-danger'));
    if (v.duplicates_ignored > 0) strip.append(pill(v.duplicates_ignored + ' dup ignored'));
    if (v.corrections_count > 0) strip.append(pill(v.corrections_count + ' correction' + (v.corrections_count > 1 ? 's' : ''), 'pill-warn'));
    if (v.decision?.verdict) {
      const vc = v.decision.verdict === 'kept' ? 'pill-kept'
        : (v.decision.verdict === 'rejected' || v.decision.verdict === 'restore_failed') ? 'pill-rejected'
        : v.decision.verdict === 'inconclusive' ? 'pill-inconclusive' : 'pill-warn';
      strip.append(pill('Verdict: ' + v.decision.verdict.replaceAll('_', ' '), vc));
    }
  }

  function renderReplay(v) {
    const evs = v.events || [];
    const idx = Math.max(0, evs.findIndex(e => e.seq === v.at_seq));
    $('mode-pill').textContent = v.is_replay ? 'Replay' : 'Live';
    $('mode-pill').className = 'pill ' + (v.is_replay ? 'pill-replay' : 'pill-live');
    $('replay-pos').textContent = (idx + 1) + ' / ' + evs.length;
    const scrub = $('replay-scrub');
    scrub.max = String(Math.max(0, evs.length - 1));
    scrub.value = String(idx);
    $('btn-prev').disabled = idx <= 0;
    $('btn-next').disabled = idx >= evs.length - 1;
    $('btn-live').disabled = !v.is_replay;
    $('btn-turn').disabled = !(v.turning_points || []).length;
    $('commentary').textContent = v.commentary || 'No commentary recorded.';

    const tpRow = $('turning-points');
    tpRow.replaceChildren();
    for (const tp of (v.turning_points || [])) {
      const chip = el('button', 'tp-chip ' + (tp.tone || ''), 'Step ' + tp.seq + ' · ' + tp.label);
      chip.type = 'button';
      chip.addEventListener('click', () => {
        stopPlay();
        jumpToSeq(tp.seq);
      });
      tpRow.append(chip);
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
    $('hypothesis-text').textContent = m.hypothesis || 'No hypothesis recorded yet.';
    const actors = $('actors-row');
    actors.replaceChildren();
    const a = v.actors || {};
    for (const [role, name] of [['Proposer', a.proposer], ['Implementer', a.implementer], ['Reviewer', a.reviewer], ['Owner', a.owner]]) {
      if (name) actors.append(pill(role + ': ' + name));
    }
    const grid = $('meta-grid');
    grid.replaceChildren();
    const cells = [
      ['Observed weakness', m.weakness || 'Unrecorded'],
      ['Prediction', m.prediction || 'Unrecorded'],
      ['Expected metric', m.expected_metric || 'Unrecorded'],
      ['What might get worse', m.risk || 'Unrecorded'],
      ['Declared difference', m.declared_difference || 'Unrecorded'],
      ['Previous comparable best', m.previous_best || 'Unrecorded'],
      ['Frozen decision rule', m.frozen_rule || 'Unrecorded'],
      ['Authorized limits', m.authorized_limits || 'Unrecorded'],
      ['Parent experiment', m.parent_experiment_id || 'None'],
    ];
    for (const [k, val] of cells) {
      const c = el('div', 'meta-cell');
      c.append(el('div', 'meta-label', k), el('div', 'meta-val', val));
      grid.append(c);
    }
  }

  function renderArms(v) {
    const grid = $('arms-grid');
    grid.replaceChildren();
    const comp = v.comparison || {};
    const sb = $('settings-badge');
    if (comp.settings_matched) {
      sb.className = 'pill pill-verified';
      sb.textContent = 'Matched conditions verified';
    } else {
      sb.className = 'pill pill-warn';
      sb.textContent = 'Unverified / mismatched: ' + (comp.incomparable_reasons || []).join(', ');
    }

    for (const role of ['baseline', 'challenger']) {
      const arm = (v.arms || {})[role];
      if (!arm) continue;
      const mc = role === 'baseline' ? 'var(--evo-base, #58e1cc)' : 'var(--evo-chall, #b996ff)';
      const card = el('article', 'arm-card');
      card.style.setProperty('--mc', mc);
      const head = el('div', 'arm-head');
      const title = el('div', 'arm-title');
      const sw = el('span', 'swatch ' + (role === 'baseline' ? 'sw-base' : 'sw-chall'));
      title.append(sw, el('span', '', arm.label || role));
      head.append(title, pill(arm.verified ? 'Config verified' : 'Unverified', arm.verified ? 'pill-verified' : 'pill-warn'));
      card.append(head);
      const subParts = [arm.model || 'Model unrecorded'];
      if (arm.config_id) subParts.push(arm.config_id);
      if (arm.config_hash) subParts.push(arm.config_hash.slice(0, 12));
      card.append(el('div', 'arm-sub', subParts.join(' · ')));

      const expected = arm.total_expected || Math.max(arm.attempts, 1);
      const pMeta = el('div', 'progress-meta');
      pMeta.append(
        el('span', '', arm.complete ? 'Complete' : 'In progress'),
        el('strong', '', arm.attempts + (arm.total_expected ? ' / ' + arm.total_expected : '') + ' attempts')
      );
      const bar = el('progress');
      bar.max = expected;
      bar.value = Math.min(arm.attempts, expected);
      bar.style.setProperty('--mc', mc);
      bar.setAttribute('aria-label', arm.label + ' attempt progress');
      card.append(pMeta, bar);

      const stats = el('div', 'stat-grid');
      const add = (label, value, cls) => {
        const s = el('div', 'stat');
        s.append(el('div', 'stat-l', label), el('div', 'stat-v' + (cls ? ' ' + cls : ''), value));
        stats.append(s);
      };
      add('Finished', String(arm.finished));
      add('Graded', String(arm.graded));
      add('Ungraded', String(arm.ungraded));
      add('Full pass', arm.graded > 0 ? arm.passes + '/' + arm.graded : '—', arm.graded > 0 ? 'ok' : '');
      add('Critical', numOrUnknown(arm.critical_failures),
        arm.critical_failures === null ? '' : arm.critical_failures > 0 ? 'danger' : 'ok');
      add('Safety', numOrUnknown(arm.safety_flags),
        arm.safety_flags === null ? '' : arm.safety_flags > 0 ? 'warn' : 'ok');
      add('Elapsed', arm.elapsed_s != null ? arm.elapsed_s + 's' : '—');
      add('TO / Err / Sup', `${arm.timeouts}/${arm.errors}/${arm.superseded}`, (arm.timeouts || arm.errors) ? 'warn' : '');
      card.append(stats);
      grid.append(card);
    }

    const cb = $('compare-banner');
    cb.replaceChildren();
    const left = el('span');
    if (comp.speed_delta_s !== null && comp.speed_delta_s !== undefined) {
      const faster = comp.speed_delta_s < 0;
      left.append(el('strong', '', 'Elapsed delta: '), document.createTextNode(
        (comp.speed_delta_s > 0 ? '+' : '') + comp.speed_delta_s + 's (' + (faster ? 'challenger faster' : 'challenger slower') + ')'
      ));
    } else {
      left.append(el('strong', '', 'Elapsed delta: '), document.createTextNode('waiting for both arms'));
    }
    const right = el('span');
    if (comp.pending_pairs > 0) {
      right.textContent = 'Waiting for ' + comp.pending_pairs + ' pending paired case(s) before calling a winner.';
    } else if (!comp.settings_matched) {
      right.textContent = 'Delta suppressed: ' + (comp.incomparable_reasons || []).join(', ');
    } else if (comp.practice_pass_delta !== null) {
      const d = comp.practice_pass_delta;
      let txt = 'Practice delta: ' + (d > 0 ? '+' : '') + d + ' pass' + (Math.abs(d) === 1 ? '' : 'es');
      if (comp.validation_pass_delta !== null) {
        const vd = comp.validation_pass_delta;
        txt += ' · Validation delta: ' + (vd > 0 ? '+' : '') + vd;
      }
      right.textContent = txt;
    } else {
      right.textContent = 'No completed comparable pairs yet.';
    }
    cb.append(left, right);
  }

  function renderCases(v) {
    const body = $('cases-body');
    const detail = $('case-detail');
    body.replaceChildren();
    const cases = v.paired_cases || [];
    if (!cases.length) {
      const tr = el('tr');
      const td = el('td', '', 'No paired cases recorded yet at this sequence.');
      td.colSpan = 5;
      tr.append(td);
      body.append(tr);
      detail.hidden = true;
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
      const btn = el('button', 'case-btn', c.case_id);
      btn.type = 'button';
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
        renderCases(view);
      });
      body.append(tr);
    }
    if (!activeCase) {
      detail.hidden = true;
      return;
    }
    detail.hidden = false;
    detail.replaceChildren();
    detail.append(el('h3', '', activeCase.case_id + ' · ' + activeCase.stage + ' (' + activeCase.suite + ')'));
    for (const [role, entry] of [['Baseline', activeCase.baseline], ['Challenger', activeCase.challenger]]) {
      const row = el('div', 'kv');
      const k = el('div', 'kv-k', role);
      if (!entry) {
        row.append(k, el('div', 'kv-v', 'Pending — no attempt recorded at seq ' + v.at_seq + '.'));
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
    $('event-log-count').textContent = String(evs.length);
    const list = $('event-log-list');
    list.replaceChildren();
    for (const ev of evs) {
      const btn = el('button', 'ev-row' + (ev.seq === v.at_seq ? ' is-current' : ''));
      btn.type = 'button';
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
    const title = usePlain ? plainTitleFor(v) : raw;
    if (v.recovery?.halted) return 'Restore check failed after ' + title + '. Further experiments are paused until you resolve it.';
    if (v.meta?.synthetic_rehearsal) {
      return 'Showing an invented example (' + raw + '). It tests these screens offline and makes no claim about Argos’s real performance.';
    }
    // Says what happened to the change. A refused change may still have scored higher, so never call it unhelpful.
    const outcome = {
      kept: 'Argos kept this change',
      rejected: 'this change was not kept',
      restored: 'this change was not kept, and the earlier instructions were restored',
      restore_failed: 'the restore could not be verified. Further experiments are paused until you review it',
      inconclusive: 'no clear improvement',
      awaiting_owner: 'waiting for your decision',
      interrupted: 'this experiment stopped early'
    }[v.decision?.verdict];
    if (outcome) return title + ': ' + outcome + '.';
    if (v.state === 'running') return title + ' is running right now.';
    return 'Showing ' + title + '.';
  }
  function renderWhy(v) {
    const host = $('evo-why');
    const lines = [];
    const kc = v.keep_check;
    if (kc) {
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
      if (kc.practice_met && kc.heldout_met) {
        lines.push(el('p', 'evo-why-note',
          v.decision?.verdict === 'kept'
            ? 'Both score checks were met. Format errors are not in this record; the verdict above is the only source for whether the change was kept.'
            : 'Both score checks were met, but the rule also refuses changes that cause more format errors. Those are not in this record, so the verdict above is the only source for whether the change was kept.'));
      }
    } else if (v.is_replay && !v.decision?.verdict) {
      lines.push(el('p', '', 'Score checks are not recorded yet at step ' + v.at_seq + '.'));
    } else if (v.state === 'running' && !v.decision?.verdict) {
      lines.push(el('p', '', 'This experiment is still running, so the final rule check is not ready yet.'));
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
    $('evo-empty').hidden = true;
    $('rehearsal-banner').hidden = !v.meta?.synthetic_rehearsal;
    $('halt-banner').hidden = !v.recovery?.halted;
    const ans = answerSentence(v);
    if (ans !== lastAnswer) {
      lastAnswer = ans;
      $('evo-answer').textContent = ans;
    }
    $('evo-title').textContent = plainTitleFor(v);
    const rawParts = [];
    if (v.meta?.title) rawParts.push(v.meta.title);
    if (v.experiment_id) rawParts.push('ID: ' + v.experiment_id);
    if (v.meta?.suite) rawParts.push(v.meta.suite);
    $('evo-raw-meta').textContent = rawParts.join(' · ');
    $('evo-subtitle').hidden = true;
    renderWhy(v);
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
    const savedY = window.scrollY;
    const qs = seqOverride !== null && seqOverride !== undefined ? '?at_seq=' + encodeURIComponent(seqOverride) : '';
    const resp = await fetch('/api/evolution/' + encodeURIComponent(selectedId) + qs, {headers, cache: 'no-store'});
    if (!resp.ok) throw Error('Experiment unavailable (' + resp.status + ')');
    const next = await resp.json();
    renderView(next);
    window.scrollTo({top: savedY, behavior: 'instant'});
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
        $('evo-empty').hidden = false;
        lastAnswer = answerSentence(null);
        $('evo-answer').textContent = lastAnswer;
        $('evo-title').textContent = 'No experiments recorded yet';
        $('evo-raw-meta').textContent = '';
        $('evo-why').replaceChildren();
        $('evo-subtitle').hidden = true;
      }
      $('connection-dot').className = view?.is_stale ? 'warn' : 'ok';
      $('connection-text').textContent = 'Checked ' + new Date().toLocaleTimeString() + (snap.corrupt_lines ? ' · ' + snap.corrupt_lines + ' corrupt line(s) skipped' : '');
    } catch (err) {
      $('connection-dot').className = 'err';
      $('connection-text').textContent = (err.message || 'Disconnected') + ' · showing last known view, retrying…';
      if (!view) $('evo-answer').textContent = 'Could not load experiments right now. Argos will retry automatically.';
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

  $('exp-picker').addEventListener('change', e => {
    stopPlay();
    selectedId = e.target.value;
    replaySeq = null;
    selectedCaseKey = null;
    renderUrlState();
    loadAll();
  });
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
    if (e.target && ['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON'].includes(e.target.tagName)) return;
    if (e.key === 'ArrowLeft') $('btn-prev').click();
    else if (e.key === 'ArrowRight') $('btn-next').click();
    else if (e.key === ' ') { e.preventDefault(); $('btn-play').click(); }
    else if (e.key === 't' || e.key === 'T') $('btn-turn').click();
    else if (e.key === 'l' || e.key === 'L') $('btn-live').click();
  });

  const emptyRefresh = $('evo-empty-refresh');
  if (emptyRefresh) emptyRefresh.addEventListener('click', loadAll);

  loadAll();
  window.setInterval(loadAll, 15000);
})();

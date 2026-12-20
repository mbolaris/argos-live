(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name="argos-token"]')?.content || '';
  const navKeys = new Set(['home', 'watch', 'arena', 'evolution', 'lab', 'library', 'chat', 'practice', 'mission', 'settings']);
  document.querySelectorAll('[data-nav]').forEach(link => {
    const key = link.dataset.nav;
    if (navKeys.has(key) && window.argosWorkspace?.href) link.href = window.argosWorkspace.href(key);
    link.addEventListener('click', event => {
      const k = link.dataset.nav;
      if (!navKeys.has(k) || !window.argosWorkspace?.href) return;
      event.preventDefault();
      window.location.assign(window.argosWorkspace.href(k));
    });
  });

  const MODEL_META = {
    muse: {label: 'Muse Glimmer 1.5', color: 'var(--model-muse, #b996ff)'},
    q4: {label: 'Qwen4 35B-A3B', color: 'var(--model-q4, #58e1cc)'},
    q38: {label: 'Qwen3.8 27B', color: 'var(--model-q38, #f5b86e)'},
    gptoss: {label: 'GPT-OSS 120B', color: 'var(--model-gptoss, #7fa8d4)'},
    nemotron: {label: 'Nemotron 3.5 Super 120B', color: 'var(--model-nemotron, #8ad49c)'},
    gemma: {label: 'Gemma 4 31B', color: 'var(--model-gemma, #f09bb4)'},
    unbound: {label: 'Qwen4 Unbound', color: 'var(--model-unbound, #d49a73)'},
  };
  function modelKey(raw) {
    const s = String(raw || '').toLowerCase();
    if (s in MODEL_META) return s;
    if (s.includes('muse')) return 'muse';
    if (s.includes('unbound')) return 'unbound';
    if (s.includes('qwen4')) return 'q4';
    if (s.includes('qwen3.8') || s.includes('qwen38')) return 'q38';
    if (s.includes('gpt-oss') || s.includes('gptoss')) return 'gptoss';
    if (s.includes('nemotron')) return 'nemotron';
    if (s.includes('gemma')) return 'gemma';
    return '';
  }
  function modelLabel(raw) {
    const name = String(raw || '').replace(/^ollama\//, '');
    const k = modelKey(name);
    return k ? MODEL_META[k].label : name;
  }
  function modelColor(raw) {
    const k = modelKey(raw);
    return k ? MODEL_META[k].color : 'var(--cyan)';
  }

  const esc = value => String(value ?? '');
  const dateValue = value => { const d = new Date(value); return Number.isNaN(d.getTime()) ? null : d; };
  const relative = date => {
    if (!date) return 'Unknown time';
    const sec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (sec < 45) return 'Just now';
    if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
    if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
    return date.toLocaleString(undefined, {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
  };
  const exactTime = date => date ? date.toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}) : 'Unknown';
  const statusLabel = status => ({running: 'LIVE', complete: 'COMPLETE', incomplete: 'INCOMPLETE', stale: 'STALE'})[status] || 'RECORDED';
  const safeCount = n => Number.isFinite(Number(n)) && Number(n) >= 0 ? Number(n) : 0;
  function make(tag, cls, value) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (value !== undefined && value !== null) el.textContent = esc(value);
    return el;
  }
  function kindLabel(k) {
    return ({model: 'Model', config: 'Config', tools: 'Tools', prompt: 'Prompt rev',
      evaluation: 'Evaluation', experiment: 'Experiment'})[k] || '';
  }

  let previousVisit = 0;
  try {
    previousVisit = Number(localStorage.getItem('argos-home-last-seen')) || 0;
    localStorage.setItem('argos-home-last-seen', String(Date.now()));
  } catch (_) { /* storage may be disabled */ }

  let arenaData = null;
  let reviewed = [];
  let pinned = '';
  let events = [];
  let focusId = '';
  let activeFilter = 'all';
  let previousTrack = '';
  let previousTrackSelection = '';
  let replayTimer = null;
  let replaySpeed = 1;
  const expanded = new Set();

  function renderSnapshot(data, runs) {
    const grid = $('snapshot-grid');
    grid.replaceChildren();
    const activeExp = data.activeExperiment || null;
    const exps = Array.isArray(data.experiments) ? data.experiments : [];
    const latestExp = exps.at(-1) || null;
    const running = runs.filter(r => r.status === 'running');
    const aSum = arenaData?.summary || data.arena?.summary || null;

    // 1. What is changing
    let changing = 'No change in progress';
    let changingSub = 'Argos has not posted an active experiment proposal.';
    if (activeExp?.has_proposal && activeExp.title) {
      changing = activeExp.title;
      const parts = [];
      if (activeExp.change_kind) parts.push(kindLabel(activeExp.change_kind));
      if (activeExp.target) parts.push(activeExp.target);
      changingSub = parts.join(' · ') || 'Active proposal in Auto Climb.';
    } else if (latestExp && latestExp.verdict !== 'expired') {
      changing = 'Last: ' + latestExp.title;
      changingSub = latestExp.change_kind ? kindLabel(latestExp.change_kind) : 'Latest recorded Auto Climb decision.';
    }

    // 2. Why
    let why = 'Waiting for Argos to select an experiment.';
    let whySub = 'Coding agents do not choose scored experiments.';
    if (activeExp?.stopping_reason) {
      why = activeExp.stopping_reason;
      whySub = 'Recorded from Auto Climb session.';
    } else if (latestExp?.lesson) {
      why = latestExp.lesson;
      whySub = 'From latest decision record.';
    } else if (latestExp?.verdict === 'expired') {
      why = 'Previous Auto Climb session ended at its time limit with no decisions recorded.';
      whySub = 'No experiment evidence exists yet.';
    }

    // 3. Proposed by
    const proposer = activeExp?.proposed_by || latestExp?.proposed_by || null;
    const proposedBy = proposer || 'Not recorded';
    const proposedSub = proposer
      ? 'Recorded proposer metadata.'
      : 'Session records omit proposer until Argos logs a proposal.';

    // 4. Evaluation underway
    let evalNow = 'Idle';
    let evalSub = 'No monitored run active right now.';
    if (running.length) {
      const r = running[0];
      evalNow = r.title;
      evalSub = modelLabel(r.model) + (r.total ? ` · ${r.completed} / ${r.total}` : '');
    } else if (aSum?.state === 'live') {
      evalNow = 'Arena evaluation live';
      evalSub = `${aSum.live_runs} run${aSum.live_runs > 1 ? 's' : ''} updated recently.`;
    } else if (aSum?.state === 'stale') {
      evalNow = 'Stale activity';
      evalSub = `${aSum.stale_runs} incomplete run${aSum.stale_runs > 1 ? 's' : ''} quiet for 15+ min.`;
    } else if (aSum?.total_completed) {
      evalNow = 'Idle · Latest complete';
      evalSub = `${aSum.total_completed} matched items · ${aSum.provisional_runs || 0} provisional, ${aSum.ungraded_runs || 0} ungraded.`;
    }

    // 5. Improved / regressed
    let deltaMain = 'No paired delta yet';
    let deltaSub = 'Appears when repeat passes share matching settings.';
    const comps = arenaData?.comparisons || [];
    if (comps.length) {
      const c = comps[0];
      const bits = (c.models || []).filter(m => m.comparable && m.delta !== null).map(m =>
        `${m.model_name.split(' ')[0]} ${m.delta > 0 ? '+' : ''}${m.delta}`);
      deltaMain = c.title;
      deltaSub = bits.length ? bits.join(' · ') + ' (Pass 1 → Pass 2, provisional).' : 'Not comparable yet or ungraded.';
    } else if (latestExp?.practice || latestExp?.validation) {
      const stage = latestExp.validation || latestExp.practice;
      deltaMain = `${stage.gains} gains · ${stage.regressions} regressions`;
      deltaSub = latestExp.validation ? 'Validation comparison.' : 'Practice comparison.';
    }

    // 6. Decision status
    const verdictMap = {
      kept: ['KEPT', 'status-kept', 'Retained after validation.'],
      restored: ['ROLLED BACK', 'status-rolled_back', 'Restored previous setup.'],
      failed: ['FAILED', 'status-danger', 'Experiment errored before decision.'],
      skipped: ['SKIPPED', 'status-ungraded', 'No change applied.'],
      'practice-only': ['AWAITING REVIEW', 'status-provisional', 'Pending owner-selected confirmation.'],
      expired: ['TIME LIMIT', 'status-stale', 'Session ended without decisions.'],
    };
    let vLabel = 'AWAITING EXPERIMENT', vCls = 'status-ungraded', vSub = 'No active decision pending.';
    if (activeExp?.has_proposal) {
      vLabel = 'UNDER REVIEW';
      vCls = 'status-provisional';
      vSub = 'Phase: ' + (activeExp.phase || 'active');
    } else if (latestExp && verdictMap[latestExp.verdict]) {
      [vLabel, vCls, vSub] = verdictMap[latestExp.verdict];
    } else if (aSum?.state === 'live') {
      vLabel = 'EVALUATING';
      vCls = 'status-live';
      vSub = 'Scoring follows run completion.';
    }
    const badge = $('snapshot-verdict');
    badge.className = 'status-pill ' + vCls;
    badge.textContent = vLabel;

    const cells = [
      ['What is changing', changing, changingSub],
      ['Why', why, whySub],
      ['Proposed by', proposedBy, proposedSub],
      ['Evaluation underway', evalNow, evalSub],
      ['Improved / regressed', deltaMain, deltaSub],
      ['Decision status', vLabel, vSub],
    ];
    for (const [lbl, val, sub] of cells) {
      const cell = make('div', 'snap-cell');
      cell.append(make('div', 'snap-label', lbl), make('div', 'snap-value', val), make('div', 'snap-sub', sub));
      grid.append(cell);
    }
  }

  function renderArenaOverview() {
    const panel = $('arena-overview-panel');
    const grid = $('arena-overview-grid');
    grid.replaceChildren();
    const runs = (arenaData?.runs || []).filter(r => !r.superseded && !r.active_retry);
    panel.hidden = !runs.length;
    if (!runs.length) return;
    const s = arenaData.summary || {};
    const noteBits = [];
    if (s.total_completed) noteBits.push(`${s.total_completed} matched items`);
    if (s.contexts_seen?.length) noteBits.push(`${s.contexts_seen.map(v => v.toLocaleString()).join('/')} ctx`);
    if (s.max_tokens_seen?.length) noteBits.push(`${s.max_tokens_seen.map(v => v.toLocaleString()).join('/')} max tok`);
    if (s.active_retries) noteBits.push(`${s.active_retries} active retr${s.active_retries > 1 ? 'ies' : 'y'}`);
    if (s.superseded_runs) noteBits.push(`${s.superseded_runs} superseded kept in history`);
    noteBits.push('Provisional assistant reviews are labeled separately.');
    $('arena-overview-note').textContent = noteBits.join(' · ');

    const modelKeys = Object.keys(arenaData.models || {});
    for (const mk of modelKeys) {
      const mRuns = runs.filter(r => r.model === mk);
      if (!mRuns.length) continue;
      let pass = 0, totalGraded = 0, ungradedSuites = 0;
      let crit = 0, critKnown = 0, critUnknown = 0;
      let sFlags = 0, sKnown = 0;
      let issues = 0, issuesKnown = 0;
      const meds = [];
      for (const r of mRuns) {
        if (r.run_issues !== null && r.run_issues !== undefined) {
          issues += r.run_issues;
          issuesKnown += 1;
        }
        const rev = r.review;
        if (rev) {
          if (rev.critical !== null && rev.critical !== undefined) { crit += rev.critical; critKnown += 1; }
          else critUnknown += 1;
          if (rev.safety_flags !== null && rev.safety_flags !== undefined) { sFlags += rev.safety_flags; sKnown += 1; }
          if (rev.ungraded) ungradedSuites += 1;
          else if (rev.passed !== null) {
            pass += rev.passed;
            totalGraded += rev.total;
          }
        } else {
          critUnknown += 1;
          if (r.auto_pass !== null && r.completed > 0) {
            pass += r.auto_pass;
            totalGraded += r.completed;
          } else {
            ungradedSuites += 1;
          }
        }
        if (r.median_s != null) meds.push(r.median_s);
      }
      const card = make('article', 'arena-mini-card');
      card.style.setProperty('--mc', modelColor(mk));
      const head = make('div', 'arena-mini-head');
      const title = make('div', 'arena-mini-title');
      const sw = make('span', 'swatch');
      sw.style.setProperty('--mc', modelColor(mk));
      title.append(sw, make('span', '', arenaData.models[mk] || mk));
      head.append(title, make('span', 'status-pill status-provisional', `${mRuns.length} suites`));
      card.append(head);
      if (totalGraded > 0) {
        const pct = Math.round(pass / totalGraded * 100);
        const meter = make('progress', 'pass-meter');
        meter.max = totalGraded;
        meter.value = pass;
        meter.style.setProperty('--mc', modelColor(mk));
        meter.setAttribute('aria-label', `${arenaData.models[mk]} graded passes`);
        card.append(meter, make('div', 'arena-mini-stats', `${pass} / ${totalGraded} graded passes (${pct}%)`));
      } else {
        card.append(make('div', 'arena-mini-stats', 'Awaiting graded scores'));
      }
      const bits = [];
      if (ungradedSuites) bits.push(`${ungradedSuites} ungraded`);
      if (!critKnown) bits.push('critical unknown');
      else bits.push(critUnknown ? `${crit} critical (${critUnknown} unknown)` : `${crit} critical`);
      if (sKnown && sFlags > 0) bits.push(`${sFlags} safety flag${sFlags > 1 ? 's' : ''}`);
      if (!issuesKnown) bits.push('run issues unknown');
      else bits.push(issues ? `${issues} run issue${issues > 1 ? 's' : ''}` : '0 run issues');
      if (meds.length) {
        meds.sort((a, b) => a - b);
        bits.push(`~${meds[Math.floor(meds.length / 2)]}s suite med`);
      }
      card.append(make('div', 'arena-mini-sub', bits.join(' · ')));
      grid.append(card);
    }
  }

  function renderTimeline(runs) {
    const host = $('timeline');
    host.replaceChildren();
    if (!runs.length) {
      const empty = make('div', 'timeline-empty');
      empty.append(make('span', 'empty-spark', '✳'), make('p', '', 'Waiting for the first recorded run.'));
      host.append(empty);
      return;
    }
    runs.slice(0, 6).forEach((run, i) => {
      const row = make('article', `timeline-item${i === 0 ? ' newest' : ''}`);
      const marker = make('div', 'timeline-marker');
      marker.setAttribute('aria-hidden', 'true');
      const body = make('div', 'timeline-body');
      const top = make('div', 'timeline-top');
      top.append(make('h3', '', run.title || 'Untitled run'));
      top.append(make('span', `status-pill status-${run.status || 'unknown'}`, statusLabel(run.status)));
      const info = make('div', 'timeline-info');
      const stamp = dateValue(run.updated);
      info.append(make('span', '', relative(stamp)), make('span', 'timeline-sep', '·'), make('span', '', modelLabel(run.model) || 'Model not recorded'));
      const total = safeCount(run.total), completed = safeCount(run.completed);
      const progress = make('div', 'timeline-progress');
      const track = make('div', 'progress-track compact');
      const fill = make('div', 'progress-fill');
      fill.style.width = `${total ? Math.min(100, completed / total * 100) : 0}%`;
      track.append(fill);
      progress.append(track, make('span', 'timeline-count', total ? `${completed} / ${total} recorded` : `${completed} recorded`));
      body.append(top, info, progress);
      const toggle = make('button', 'timeline-open', '＋');
      toggle.type = 'button';
      toggle.setAttribute('aria-label', `Show details for ${run.title || 'run'}`);
      toggle.setAttribute('aria-expanded', 'false');
      const details = make('div', 'timeline-details');
      details.hidden = true;
      details.append(make('span', '', `Run ID · ${run.id || 'Not recorded'}`));
      details.append(make('span', '', run.score ? `Recorded grade · ${run.score}` : 'No linked grade yet.'));
      function show(open) {
        details.hidden = !open;
        toggle.textContent = open ? '−' : '＋';
        toggle.setAttribute('aria-expanded', String(open));
      }
      show(expanded.has(run.id));
      toggle.addEventListener('click', () => {
        if (details.hidden) expanded.add(run.id);
        else expanded.delete(run.id);
        show(expanded.has(run.id));
      });
      body.append(details);
      row.append(marker, body, toggle);
      host.append(row);
    });
  }

  function showNow(data, runs) {
    const active = runs.filter(r => r.status === 'running');
    const latest = runs[0];
    const review = active.some(r => r.title.startsWith('Model comparison'));
    const uncertain = !active.length && (latest?.status === 'stale' || data.summary?.includes('Desktop results unavailable'));
    const assistant = modelLabel(data.assistant);
    const ready = data.assistantReady;
    $('hero-title').textContent = active.length ? 'Evaluation running' : uncertain ? 'Activity uncertain' :
      ready ? 'Ready to chat' : 'Idle · Records loaded';
    $('hero-summary').textContent = active.length ? active.map(r =>
      r.title + ' · ' + modelLabel(r.model) + (r.total ? ' · ' + r.completed + ' of ' + r.total + ' complete' : '')).join(' / ') :
      uncertain ? 'The latest status is incomplete. Open Watch to check the system.' :
      (ready ? assistant + ' is available. No evaluation is running in the monitored queues.' :
      'No evaluation is running. Chat readiness is unconfirmed in this view.');
    $('now-progress').hidden = !active[0]?.total;
    if (active[0]?.total) {
      $('now-progress').max = active[0].total;
      $('now-progress').value = active[0].completed;
    }
    $('assistant-name').textContent = assistant || 'Not reported';
    $('chat-note').textContent = ready ? 'Chat ready' : 'Readiness unconfirmed';
    $('test-label').textContent = active.length ? 'UNDER TEST' : 'LAST TESTED';
    $('test-note').textContent = latest ? latest.title + ' · ' + statusLabel(latest.status).toLowerCase() : 'No recorded queue tests';
    $('model-name').textContent = latest?.model?.split(', ').map(modelLabel).join(' + ') || 'See Arena';
    const actions = active.length || uncertain
      ? [[review ? 'practice' : 'watch', 'Follow evaluation →'], ['evolution', 'Evolution →'], ['arena', 'Model Arena →']]
      : [['evolution', 'Open Evolution →'], ['arena', 'Model Arena →'], ['practice', 'Practice results →']];
    document.querySelectorAll('.hero-actions a').forEach((link, i) => {
      if (!actions[i]) return;
      const [key, label] = actions[i];
      link.dataset.nav = key;
      link.href = window.argosWorkspace?.href ? window.argosWorkspace.href(key) : '/' + key;
      link.textContent = label;
    });
    $('access-note').textContent = token ? 'Private desktop session · offline local storage' : 'Private read-only view. Chat and run controls require desktop approval.';
  }

  function capabilities(data) {
    const model = modelLabel(data.assistant);
    const host = $('skills-grid');
    const items = new Map();
    const topics = {
      'cascade-outage-v1': 'Manage a cascading outage',
      'archive-recovery-v1': 'Recover information from the archive',
      'home-vehicle-maintenance-v1': 'Handle home and car maintenance',
      'larch-row-ice-storm-v1': 'Track decisions through an ice storm',
      'pantry-week-v1': 'Feed a family for a week on limited fuel',
      'field-math-v1': 'Calculate supplies from archive facts',
      'hard-math-3mode': 'Solve multi-step math',
    };
    const labels = {
      'tool-sequence': 'Use tools in sequence',
      'tool-plan': 'Plan tool use',
      'tool-schema': 'Format tool requests',
      standard: 'Standard tasks',
      challenge: 'Advanced tasks',
    };
    for (const g of reviewed) {
      const r = [...g.rows.values()].find(item => modelLabel(item.model) === model);
      if (!r || items.has(g.suite)) continue;
      const flags = Object.entries(r.categories || {}).filter(([, v]) => v).sort((a, b) => b[1] - a[1]);
      const counts = [r.partial + ' partial', r.fail + ' failed'];
      if (r.timeout_or_run_failure) counts.push(r.timeout_or_run_failure + ' run issues');
      if (r.critical_failures || r.critical) counts.push((r.critical_failures || r.critical) + ' critical');
      items.set(g.suite, {
        name: topics[g.suite] || suiteName(g.suite), pass: r.pass, total: r.total, run: g.run,
        color: modelColor(model),
        text: counts.join(' · '),
        note: flags.length ? 'Watch for ' + flags.slice(0, 2).map(([k]) => k.replaceAll('_', ' ')).join(' and ') : '',
        source: r.review_kind.replaceAll('-', ' ') + ' · ' + relative(new Date(g.time)),
      });
    }
    for (const r of data.runs || []) {
      const key = r.title?.match(/^(?:openclaw-|argos-openclaw-ability\/)([a-z-]+)(?:\/|$)/)?.[1];
      const points = r.score?.match(/^(\d+) of (\d+) correct/);
      if (!labels[key] || !points || modelLabel(r.model) !== model || items.has(key)) continue;
      items.set(key, {
        name: labels[key], pass: +points[1], total: +points[2], color: modelColor(model),
        text: 'Automatically scored', source: relative(dateValue(r.updated)),
      });
    }
    $('skills-title').textContent = model ? 'What ' + model + ' can do' : 'Assistant capabilities';
    $('skills-note').textContent = items.size
      ? 'Latest full passes by task. Select a practice card to compare models.'
      : 'No matching results for the current assistant in the practice ledger yet. Open Model Arena for matched evaluations.';
    const cards = [...items.values()].sort((a, b) => a.pass / a.total - b.pass / b.total);
    if (cards.length > 1 && cards[0].pass / cards[0].total < cards.at(-1).pass / cards.at(-1).total) {
      const low = cards[0];
      $('skills-note').textContent = 'Latest full passes for each task. Biggest gap: “' + low.name +
        '” (' + low.pass + ' of ' + low.total + ' passed). Select a practice card to compare models.';
    }
    const fingerprint = JSON.stringify(cards);
    if (host.dataset.snapshot === fingerprint) return;
    host.dataset.snapshot = fingerprint;
    host.replaceChildren();
    const ordered = [];
    while (cards.length) { ordered.push(cards.pop()); if (cards.length) ordered.push(cards.shift()); }
    for (const item of ordered) {
      const tile = make(item.run ? 'button' : 'article', 'skill-tile');
      tile.style.setProperty('--mc', item.color || 'var(--cyan)');
      if (item.run) {
        tile.type = 'button';
        tile.onclick = () => {
          pinned = item.run;
          $('review-picker').value = pinned;
          compare();
          $('comparison-title').scrollIntoView({block: 'start'});
        };
      }
      const top = make('div', 'skill-top');
      top.append(make('strong', '', item.name), make('b', '', item.pass + ' / ' + item.total));
      const bar = make('progress', 'pass-meter');
      bar.max = item.total;
      bar.value = item.pass;
      bar.style.setProperty('--mc', item.color || 'var(--cyan)');
      bar.setAttribute('aria-label', item.name + ' full passes');
      tile.append(top, bar, make('div', 'compare-meta', item.text));
      if (item.note) tile.append(make('div', 'compare-meta warning', item.note));
      tile.append(make('div', 'skill-source', item.source + (item.run ? ' ↗' : '')));
      host.append(tile);
    }
  }

  function render(data) {
    const runs = Array.isArray(data.runs) ? data.runs : [];
    const latest = runs[0];
    const connectedAt = new Date();
    $('connection-label').textContent = `Connected · ${connectedAt.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'})}`;
    $('connection-dot').classList.add('online');
    $('footer-connection').textContent = `Feed checked ${exactTime(connectedAt)}`;
    $('host-label').textContent = data.host ? `· ${data.host}` : '';
    $('assistant-state').textContent = data.assistantReady === true ? 'ASSISTANT ONLINE' : data.assistantReady === false ? 'CHECK ASSISTANT' : 'LOCAL ASSISTANT';
    showNow(data, runs);
    renderSnapshot(data, runs);
    renderArenaOverview();
    capabilities(data);
    if (latest) {
      const updated = dateValue(latest.updated), total = safeCount(latest.total), completed = safeCount(latest.completed);
      $('last-update').textContent = relative(updated);
      $('update-note').textContent = updated ? exactTime(updated) : 'Run time not reported';
      $('latest-title').textContent = latest.title || 'Untitled run';
      $('latest-status').textContent = statusLabel(latest.status);
      $('latest-status').className = `status-pill status-${latest.status || 'unknown'}`;
      $('progress-caption').textContent = 'Progress';
      $('progress-count').textContent = total ? `${completed} / ${total}` : `${completed} recorded`;
      $('progress-fill').style.width = `${total ? Math.min(100, completed / total * 100) : 0}%`;
      $('latest-id').textContent = latest.id || 'Not recorded';
      $('latest-time').textContent = updated ? exactTime(updated) : 'Not reported';
      $('grade-line').hidden = !latest.score;
      if (latest.score) $('grade-copy').textContent = String(latest.score);
      const issueValue = latest.issues;
      const issueCount = Number.isFinite(Number(issueValue)) ? safeCount(issueValue) : (Array.isArray(issueValue) ? issueValue.length : issueValue ? 1 : 0);
      $('issues-wrap').hidden = issueCount === 0;
      const list = $('issues-list');
      list.replaceChildren();
      if (typeof issueValue === 'number') list.append(make('li', '', `${issueCount} issue${issueCount === 1 ? '' : 's'} recorded`));
      else (Array.isArray(issueValue) ? issueValue : issueValue ? [issueValue] : []).slice(0, 4).forEach(issue => list.append(make('li', '', typeof issue === 'string' ? issue : JSON.stringify(issue))));
    } else {
      $('last-update').textContent = arenaData?.summary?.total_completed ? 'Arena recorded' : 'No recorded runs';
      $('update-note').textContent = arenaData?.checked ? exactTime(new Date(arenaData.checked * 1000)) : 'Connected; no activity recorded';
      $('latest-title').textContent = 'No recorded queue activity';
      $('latest-status').textContent = 'IDLE';
      $('latest-id').textContent = '—';
      $('latest-time').textContent = '—';
      $('progress-count').textContent = '—';
      $('progress-fill').style.width = '0%';
      $('issues-wrap').hidden = true;
      $('grade-line').hidden = true;
    }
    $('summary-copy').textContent = data.summary || 'No activity has been recorded yet.';
    const fresh = previousVisit ? runs.filter(r => (dateValue(r.updated)?.getTime() || 0) > previousVisit).length : 0;
    $('since-title').textContent = previousVisit ? 'Since your last visit' : 'Your first visit';
    $('since-copy').textContent = previousVisit
      ? (fresh ? `${fresh} updated ${fresh === 1 ? 'run' : 'runs'} since you last checked in.` : 'No updated queue runs since you last checked in.')
      : (runs.length ? `${runs.length} recorded ${runs.length === 1 ? 'run' : 'runs'} in the local activity feed.` : 'Your new activity will be summarized here.');
    renderTimeline(runs);
  }

  function groupReviews(data) {
    const groups = new Map();
    const history = new Map();
    const all = [...(data.runs || []), ...(data.suites?.rows || [])];
    for (const row of all) {
      const time = Date.parse(row.recorded);
      const total = row.attempts ?? row.stages;
      if (!Number.isFinite(time) || !total || !row.run_id || !row.model) continue;
      const scope = JSON.stringify([row.suite, row.suite_version, row.rubric_version, row.harness, row.review_kind, row.offline, total]);
      const id = JSON.stringify([row.run_id, scope]);
      if (!groups.has(id)) groups.set(id, {id, time, run: row.run_id, suite: row.suite, rows: new Map()});
      const group = groups.get(id);
      group.time = Math.max(group.time, time);
      const prev = group.rows.get(row.model);
      if (!prev || prev.time < time) group.rows.set(row.model, {...row, time, total, scope});
    }
    const sorted = [...groups.values()].sort((a, b) => a.time - b.time);
    for (const group of sorted) {
      for (const row of group.rows.values()) {
        const key = JSON.stringify([row.scope, row.model]);
        const prior = history.get(key) || [];
        const earlier = prior.filter(item => item.time < row.time && item.run_id !== row.run_id);
        if (earlier.length) {
          row.last = earlier[earlier.length - 1].pass;
          row.best = Math.max(...earlier.map(item => item.pass));
        }
        prior.push(row);
        history.set(key, prior);
      }
    }
    return sorted.reverse();
  }

  const suiteName = name => String(name || '').replace(/-v\d+$/, '').replaceAll('-', ' ').replace(/\b\w/g, c => c.toUpperCase());

  function compare() {
    const picker = $('review-picker'), host = $('comparisons');
    const run = pinned || reviewed[0]?.run;
    host.replaceChildren();
    picker.hidden = !reviewed.length;
    $('comparison-key').hidden = !reviewed.length;
    if (!reviewed.length) {
      $('comparison-note').textContent = 'No practice ledger reviews loaded yet. Matched fair-evaluation comparisons appear in Model Arena.';
      return;
    }
    const selected = reviewed.filter(group => group.run === run);
    const first = [...selected[0].rows.values()][0];
    $('comparison-note').textContent = [
      run, exactTime(new Date(selected[0].time)),
      first.offline ? 'Network disconnected' : 'Physical offline test unconfirmed',
    ].join(' · ');
    for (const group of selected) {
      const rows = [...group.rows.values()].sort((a, b) => b.pass - a.pass || a.model.localeCompare(b.model));
      const card = make('article', 'compare-card');
      const title = make('div', 'compare-heading');
      title.append(make('h3', '', suiteName(group.suite)), make('span', 'review-label', rows[0].review_kind.replaceAll('-', ' ')));
      card.append(title);
      if (rows[0].harness) card.append(make('div', 'compare-meta', rows[0].harness));
      for (const row of rows) {
        const display = modelLabel(row.model);
        const mc = modelColor(display);
        const head = make('div', 'model-result');
        head.style.setProperty('--mc', mc);
        const nameWrap = make('strong');
        const sw = make('span', 'swatch');
        sw.style.setProperty('--mc', mc);
        nameWrap.append(sw, document.createTextNode(display));
        head.append(nameWrap, make('b', '', row.pass + ' / ' + row.total));
        const meter = make('progress', 'pass-meter');
        meter.max = row.total;
        meter.value = row.pass;
        meter.style.setProperty('--mc', mc);
        meter.setAttribute('aria-label', display + ' full passes');
        const issues = row.timeout_or_run_failure || 0;
        const critical = row.critical ?? row.critical_failures ?? 0;
        const note = [row.partial + ' partial', row.fail + ' failed'];
        if (issues) note.push(issues + ' run issue' + (issues === 1 ? '' : 's'));
        if (critical) note.push(critical + ' critical');
        card.append(head, meter, make('div', 'compare-meta' + (issues || critical ? ' warning' : ''), note.join(' · ')));
        if (row.last !== undefined) {
          const delta = row.pass - row.last;
          card.append(make('div', 'compare-delta ' + (delta < 0 ? 'loss' : ''),
            (delta > 0 ? '+' : '') + delta + ' vs previous · Prior best ' + row.best + '/' + row.total));
        }
      }
      host.append(card);
    }
  }
  $('review-picker').addEventListener('change', event => { pinned = event.target.value; compare(); });

  function buildJourney(data, queues) {
    const decisions = {
      'practice-only': ['Practice gain', 'Restored pending confirmation on an owner-selected task.', 'retry'],
      kept: ['Kept', 'Argos retained this change after validation.', 'up'],
      restored: ['Rolled back', 'Argos restored the previous setup.', 'down'],
      failed: ['Failed', 'The experiment failed before a decision.', 'down'],
      skipped: ['Skipped', 'No model change was evaluated.', 'neutral'],
      expired: ['Time limit', 'Session reached its time limit with no experiment decisions recorded. Date marks session start.', 'warn'],
    };
    events = (data.experiments || []).map(e => {
      const [status, explanation, tone] = decisions[e.verdict] || ['Recorded', 'Review the session record.', 'neutral'];
      const lines = [];
      for (const stage of ['practice', 'validation']) {
        if (e[stage]) lines.push({label: stage === 'practice' ? 'Practice' : 'Validation', value: e[stage].gains + ' gains · ' + e[stage].regressions + ' regressions'});
      }
      if (e.target) lines.push({label: 'Target', value: e.target});
      if (e.evidence?.length) lines.push({label: 'Saved run IDs', value: e.evidence.join(' · ')});
      return {
        id: e.id || e.time + e.title, time: Date.parse(e.time), title: e.title, status,
        note: e.lesson || explanation, tone, lines, change: true, eval: false,
        changeKind: e.change_kind || 'experiment', proposedBy: e.proposed_by || null,
        retry: tone === 'down', repeat: false, superseded: false,
        source: 'Auto Climb' + (e.session ? ' · Session ' + e.session.slice(0, 8) : ''),
      };
    });

    for (const queue of queues) {
      const failed = queue.steps.filter(s => s.error || s.returncode > 0 || s.returncode < 0);
      const recorded = (data.runs || []).find(r => r.id === queue.run_id);
      if (!recorded || (!failed.length && queue.state !== 'stopped')) continue;
      events.push({
        id: 'queue-' + queue.run_id, time: Date.parse(recorded.updated), title: 'Evaluation runner',
        status: failed.length ? failed.length + ' failed steps' : 'Stopped', tone: 'down',
        change: false, eval: true, retry: true, repeat: false, superseded: false, changeKind: 'evaluation',
        source: queue.run_id, lines: failed.map(s => ({label: s.label, value: 'Failed'})),
        note: 'Check the runner log before interpreting these attempts as model errors.',
      });
    }

    for (const group of reviewed) {
      const rows = [...group.rows.values()];
      const lines = [], lessons = [], tags = new Map();
      let gain = false, loss = false, retry = false, repeat = false;
      for (const r of rows) {
        let value = r.pass + '/' + r.total + ' passed';
        if (r.last !== undefined) {
          repeat = true;
          gain ||= r.pass > r.last;
          loss ||= r.pass < r.last;
          value = r.last + ' → ' + value;
        }
        const critical = r.critical ?? r.critical_failures ?? 0;
        if (critical) value += ' · ' + critical + ' critical';
        if (r.timeout_or_run_failure) value += ' · ' + r.timeout_or_run_failure + ' run issues';
        retry ||= !!(critical || r.timeout_or_run_failure || r.fail);
        lines.push({model: r.model, label: modelLabel(r.model), value});
        for (const [name, count] of Object.entries(r.categories || {})) {
          if (count) tags.set(name, (tags.get(name) || 0) + count);
        }
      }
      if (repeat) lessons.push('Arrows compare full passes with the previous matching review.');
      const problems = [...tags].sort((a, b) => b[1] - a[1]).slice(0, 3);
      if (problems.length) lessons.push('Flags: ' + problems.map(([k, n]) => k.replaceAll('_', ' ') + ' × ' + n).join(' · '));
      const status = gain && loss ? 'Mixed' : gain ? 'More passes' : loss ? 'Fewer passes' : repeat ? 'Unchanged' : retry ? 'Misses' : 'Baseline';
      events.push({
        id: group.id, run: group.run, time: group.time, title: suiteName(group.suite), lines,
        source: rows[0].review_kind.replaceAll('-', ' ') + ' · ' + group.run,
        note: lessons.join(' ') || 'Practice ledger review.',
        status, tone: loss ? 'down' : gain ? 'up' : retry ? 'warn' : 'neutral',
        change: false, eval: true, repeat, retry: retry || loss, superseded: false, changeKind: 'evaluation',
      });
    }

    for (const ev of (arenaData?.timeline || [])) {
      const ts = Date.parse(ev.time);
      if (!Number.isFinite(ts)) continue;
      events.push({
        id: ev.id, arenaSuite: ev.suite, time: ts, title: ev.title,
        status: ev.status, tone: ev.superseded ? 'superseded' : ev.tone,
        source: (ev.review_kind ? ev.review_kind.replaceAll('-', ' ') : 'Arena log') + ' · ' + ev.run_id,
        change: false, eval: true, retry: Boolean(ev.retry), repeat: Boolean(ev.repeat),
        superseded: Boolean(ev.superseded), changeKind: ev.change_kind || 'evaluation',
        proposedBy: ev.proposed_by || null, lines: ev.lines || [], note: ev.note || '',
      });
    }

    events = events.filter(e => Number.isFinite(e.time)).sort((a, b) => a.time - b.time);
    drawJourney();
  }

  function filteredEvents() {
    if (activeFilter === 'all') return events;
    return events.filter(e => Boolean(e[activeFilter]));
  }

  function drawJourney() {
    const visible = filteredEvents();
    const active = visible.find(e => e.id === focusId) || visible.at(-1);
    const track = $('journey-track'), detail = $('journey-detail');
    const i = visible.indexOf(active);
    $('journey-back').disabled = i <= 0;
    $('journey-next').disabled = i >= visible.length - 1;
    $('journey-position').textContent = visible.length ? `${i + 1} of ${visible.length}` : '0 events';
    function select(entry) {
      stopReplay();
      focusId = entry.id;
      drawJourney();
    }
    $('journey-back').onclick = () => select(visible[i - 1]);
    $('journey-next').onclick = () => select(visible[i + 1]);
    // Key cache on full rendered content so live refreshes (e.g. 2/32 -> 3/32)
    // with the same event ID update the selected detail and track node immediately.
    const selectionSig = JSON.stringify([activeFilter, active ? active.id : '']);
    const signature = JSON.stringify([
      activeFilter, i,
      visible.map(v => [v.id, v.time, v.title, v.status, v.tone, v.source,
        v.proposedBy || '', v.changeKind || '', Boolean(v.superseded),
        v.lines || [], v.note || '', v.run || '', v.arenaSuite || '']),
    ]);
    if (signature === previousTrack) return;
    const selectionChanged = selectionSig !== previousTrackSelection;
    const savedScrollLeft = track.scrollLeft;
    const hadFocus = track.contains(document.activeElement);
    previousTrack = signature;
    previousTrackSelection = selectionSig;
    track.replaceChildren();
    detail.replaceChildren();
    if (!active) {
      detail.textContent = 'No matching records in the available history.';
      return;
    }
    for (const ev of visible) {
      const point = make('button', 'journey-point ' + ev.tone);
      point.type = 'button';
      point.setAttribute('aria-pressed', String(ev === active));
      const glyph = ({down: '×', up: '↑', warn: '!', retry: '↻', superseded: '⤺', neutral: '•'})[ev.tone] || '•';
      point.append(
        make('small', '', new Date(ev.time).toLocaleString(undefined, {month: 'short', day: 'numeric'})),
        make('span', 'journey-node', glyph),
        make('strong', '', ev.title),
        make('small', '', ev.status)
      );
      point.onclick = () => select(ev);
      track.append(point);
    }
    const selected = track.children[i];
    if (selected) {
      if (selectionChanged) {
        track.scrollLeft = selected.offsetLeft - (track.clientWidth - selected.offsetWidth) / 2;
      } else {
        track.scrollLeft = savedScrollLeft;
      }
      if (hadFocus) selected.focus({preventScroll: true});
    }
    const head = make('div', 'compare-heading');
    head.append(make('h3', '', active.title));
    const pills = make('div', 'detail-pills');
    if (active.changeKind) pills.append(make('span', 'review-label', kindLabel(active.changeKind)));
    const stCls = active.superseded ? 'status-superseded' : active.tone === 'down' ? 'status-danger'
      : active.tone === 'up' ? 'status-kept' : active.tone === 'retry' ? 'status-retry'
      : active.tone === 'warn' ? 'status-stale' : 'status-ungraded';
    pills.append(make('span', 'status-pill ' + stCls, active.status));
    head.append(pills);
    detail.append(head);
    const meta = [exactTime(new Date(active.time)), active.source];
    if (active.proposedBy) meta.push('Proposed by ' + active.proposedBy);
    detail.append(make('div', 'compare-meta', meta.join(' · ')));

    for (const line of active.lines || []) {
      const row = make('div', 'journey-line');
      const left = make('span', 'journey-line-label');
      if (line.model) {
        const sw = make('span', 'swatch');
        sw.style.setProperty('--mc', modelColor(line.model));
        left.append(sw);
      }
      left.append(document.createTextNode(line.label));
      row.append(left, make('b', '', line.value));
      detail.append(row);
    }
    if (active.note) detail.append(make('p', 'journey-note', active.note));
    const actions = make('div', 'detail-actions');
    if (active.run) {
      const cmp = make('button', 'action-btn', 'Compare this run ↓');
      cmp.type = 'button';
      cmp.onclick = () => {
        pinned = active.run;
        $('review-picker').value = pinned;
        compare();
        $('comparison-title').scrollIntoView({block: 'start'});
      };
      actions.append(cmp);
    }
    if (active.arenaSuite) {
      const a = make('a', 'text-link', 'Open in Model Arena →');
      a.href = window.argosWorkspace?.href ? window.argosWorkspace.href('arena') : '/arena';
      actions.append(a);
    }
    if (actions.childNodes.length) detail.append(actions);
  }

  function stopReplay() {
    if (replayTimer) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    const btn = $('journey-play');
    if (btn) {
      btn.setAttribute('aria-pressed', 'false');
      btn.textContent = 'Play replay';
    }
  }

  function toggleReplay() {
    const visible = filteredEvents();
    if (visible.length < 2) return;
    if (replayTimer) {
      stopReplay();
      return;
    }
    let idx = visible.findIndex(e => e.id === focusId);
    if (idx < 0 || idx >= visible.length - 1) idx = 0;
    focusId = visible[idx].id;
    drawJourney();
    const btn = $('journey-play');
    btn.setAttribute('aria-pressed', 'true');
    btn.textContent = 'Pause replay';
    const ms = replaySpeed === 2 ? 1200 : 2400;
    replayTimer = window.setInterval(() => {
      const list = filteredEvents();
      let cur = list.findIndex(e => e.id === focusId);
      if (cur < 0 || cur >= list.length - 1) {
        stopReplay();
        return;
      }
      focusId = list[cur + 1].id;
      drawJourney();
    }, ms);
  }

  document.querySelectorAll('#journey-chips .chip').forEach(btn => {
    btn.addEventListener('click', () => {
      stopReplay();
      activeFilter = btn.dataset.filter || 'all';
      focusId = '';
      previousTrack = '';
      document.querySelectorAll('#journey-chips .chip').forEach(b =>
        b.setAttribute('aria-pressed', String(b === btn)));
      drawJourney();
    });
  });
  $('journey-play').addEventListener('click', toggleReplay);
  $('journey-speed').addEventListener('click', () => {
    replaySpeed = replaySpeed === 1 ? 2 : 1;
    $('journey-speed').textContent = replaySpeed + '×';
    if (replayTimer) { stopReplay(); toggleReplay(); }
  });

  async function reviews(data, headers) {
    const response = await fetch('/api/practice', {headers, cache: 'no-store', signal: AbortSignal.timeout(10000)});
    if (!response.ok) throw Error();
    reviewed = groupReviews(await response.json());
    const queues = await fetch('/api/practice/live', {headers, cache: 'no-store', signal: AbortSignal.timeout(10000)})
      .then(r => r.ok ? r.json() : null).catch(() => null);
    const picker = $('review-picker');
    const names = new Map();
    for (const group of reviewed) {
      if (!names.has(group.run)) names.set(group.run, new Set());
      names.get(group.run).add(suiteName(group.suite));
    }
    if (!names.has(pinned)) pinned = '';
    picker.replaceChildren(new Option('Latest review', ''));
    for (const [run, suites] of names) {
      const group = reviewed.find(item => item.run === run);
      const label = suites.size === 1 ? [...suites][0] : suites.size + ' suites';
      picker.add(new Option(label + ' · ' + exactTime(new Date(group.time)), run));
    }
    picker.value = pinned;
    compare();
    for (const row of data.runs || []) {
      const matches = reviewed.filter(group => group.run === row.id);
      if (!matches.length) continue;
      row.score = matches.map(g => suiteName(g.suite) + ' (' + [...g.rows.values()][0].review_kind + ') · ' +
        [...g.rows.values()].map(r => r.model + ' ' + r.pass + '/' + r.total).join(', ')).join(' / ');
    }
    return queues?.runs || [];
  }

  let loading = false;
  async function load() {
    if (loading) return;
    loading = true;
    try {
      const headers = token && token !== '__SESSION_TOKEN__' ? {'X-Argos-Token': token} : {};
      const [actResp, arenaResp] = await Promise.all([
        fetch('/api/activity', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}),
        fetch('/api/arena', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}).catch(() => null),
      ]);
      if (!actResp.ok) throw new Error(actResp.status === 403 ? 'Session expired · reload from Argos' : `Activity unavailable · ${actResp.status}`);
      const data = await actResp.json();
      if (arenaResp && arenaResp.ok) {
        try {
          const parsed = await arenaResp.json();
          if (Array.isArray(parsed.runs)) arenaData = parsed;
        } catch (_) { /* ignore malformed arena payload */ }
      }
      let queues = [];
      try {
        queues = await reviews(data, headers);
      } catch {
        reviewed = [];
        $('comparison-note').textContent = 'Practice review feed unavailable. Activity is still updating.';
        $('comparisons').replaceChildren();
        $('review-picker').hidden = true;
        $('comparison-key').hidden = true;
      }
      buildJourney(data, queues);
      render(data);
    } catch (error) {
      $('connection-label').textContent = error.message || 'Activity feed unavailable';
      $('connection-dot').classList.remove('online');
      $('hero-title').textContent = 'Live status unavailable';
      $('hero-summary').textContent = 'Showing the last known results. Reconnecting…';
      $('now-progress').hidden = true;
      $('assistant-state').textContent = 'UNKNOWN';
      $('chat-note').textContent = 'Readiness unknown';
      $('test-label').textContent = 'LAST REPORTED';
      $('footer-connection').textContent = 'Unable to load local activity';
      $('summary-copy').textContent = 'Mission activity could not be loaded. Check that the local Argos service is running, then reload this page.';
    } finally {
      loading = false;
    }
  }

  load();
  window.setInterval(load, 15000);
})();

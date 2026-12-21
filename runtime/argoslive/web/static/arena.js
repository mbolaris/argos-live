(() => {
  'use strict';
  const token = document.querySelector('meta[name="argos-token"]')?.content || '';
  const headers = token && token !== '__SESSION_TOKEN__' ? {'X-Argos-Token': token} : {};
  const $ = id => document.getElementById(id);
  const MODEL_COLORS = {
    muse: 'var(--model-muse, #b996ff)',
    q4: 'var(--model-q4, #58e1cc)',
    q38: 'var(--model-q38, #f5b86e)',
  };
  const MODEL_ORDER = ['muse', 'q4', 'q38'];
  const STATUS_TEXT = {
    recent: 'Live',
    quiet: 'Stale',
    complete: 'Complete',
    reviewed: 'Reviewed',
    ungraded: 'Ungraded',
    superseded: 'Superseded',
  };
  const REVIEW_LABELS = {
    human: 'Human review',
    'provisional-assistant': 'Provisional assistant',
    'handoff-transcription': 'Transcribed review',
  };
  const REVIEW_PILL = {
    human: 'pill-human',
    'provisional-assistant': 'pill-provisional',
    'handoff-transcription': 'pill-provisional',
  };
  const SUITE_RANK = [
    'field-math', 'challenge', 'challenge-2', 'broad-50', 'documents',
    'practice-1', 'practice-2', 'hard-math', 'refusal', 'practical', 'worked', 'standard',
  ];
  let data = null;
  let pending = false;
  let selectedSuite = '';
  let spotlightModel = '';
  let replayIdx = 0;
  let replayTimer = null;
  let replaySpeed = 1;

  function applySpotlight() {
    document.querySelectorAll('#model-legend .legend-item').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.model === spotlightModel));
    });
    document.querySelectorAll('[data-model]').forEach(el => {
      if (el.closest('#model-legend')) return;
      el.classList.toggle('is-dimmed', Boolean(spotlightModel) && el.dataset.model !== spotlightModel);
    });
  }

  function node(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined && text !== null) el.textContent = String(text);
    return el;
  }

  function colorFor(model) {
    return MODEL_COLORS[model] || '#8cbaf5';
  }

  function pill(text, cls) {
    return node('span', 'pill' + (cls ? ' ' + cls : ''), text);
  }

  function bar(value, max, color, label) {
    const el = node('progress');
    el.max = max || 1;
    el.value = Math.min(value || 0, el.max);
    el.style.setProperty('--mc', color || '#65d3c5');
    el.setAttribute('aria-label', label);
    return el;
  }

  function segmentedBar(parts, total, modelColor, label) {
    const wrap = node('div', 'seg-bar');
    wrap.setAttribute('role', 'img');
    wrap.setAttribute('aria-label', label);
    const denom = total || 1;
    for (const [cls, val] of parts) {
      if (!val || val <= 0) continue;
      const seg = node('div', cls);
      seg.style.width = ((val / denom) * 100).toFixed(2) + '%';
      if (cls === 'seg-pass') seg.style.setProperty('--mc', modelColor);
      wrap.append(seg);
    }
    return wrap;
  }

  function age(stamp) {
    if (!stamp) return 'Update time unavailable';
    const minutes = Math.max(0, Math.floor((Date.now() / 1000 - stamp) / 60));
    if (minutes < 1) return 'Updated just now';
    if (minutes < 60) return 'Updated ' + minutes + 'm ago';
    if (minutes < 1440) return 'Updated ' + Math.floor(minutes / 60) + 'h ago';
    return 'Updated ' + new Date(stamp * 1000).toLocaleDateString();
  }

  function fmtNum(val, suffix) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
    return Number(val) + (suffix || '');
  }

  function sortSuites(list) {
    return [...list].sort((a, b) => {
      const ra = SUITE_RANK.includes(a.suite) ? SUITE_RANK.indexOf(a.suite) : 99;
      const rb = SUITE_RANK.includes(b.suite) ? SUITE_RANK.indexOf(b.suite) : 99;
      return ra - rb || a.title.localeCompare(b.title);
    });
  }

  function primaryRuns() {
    return (data?.runs || []).filter(r => !r.superseded && !r.active_retry);
  }

  function activeRetryRuns() {
    return (data?.runs || []).filter(r => !r.superseded && r.active_retry);
  }

  function activeRuns() {
    return primaryRuns();
  }

  function reviewDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString(undefined, {month: 'short', day: 'numeric', year: 'numeric'});
  }

  function provenanceText(rev) {
    if (!rev?.kind) return 'No review recorded';
    const base = REVIEW_LABELS[rev.kind] || rev.kind;
    const extra = [];
    if (rev.reviewer) {
      const rLow = rev.reviewer.toLowerCase();
      const bLow = base.toLowerCase();
      if (!bLow.includes(rLow) && !rLow.includes(bLow)) extra.push(rev.reviewer);
    }
    if (rev.recorded) extra.push(reviewDate(rev.recorded));
    return extra.length ? base + ' · ' + extra.join(' · ') : base;
  }

  function modelOrder() {
    const keys = Object.keys(data?.models || {});
    return keys.length ? keys : MODEL_ORDER;
  }

  function renderScope(next) {
    const strip = $('scope-strip');
    const legend = $('model-legend');
    strip.replaceChildren();
    legend.replaceChildren();
    const s = next.summary || {};
    const stateLabels = {
      live: 'Live evaluation',
      stale: 'Stale log activity',
      idle: 'Idle · Complete records',
      unavailable: 'Feed unavailable',
    };
    const stateClass = s.state || 'unavailable';
    strip.append(node('span', 'scope-pill state-' + stateClass, stateLabels[stateClass] || 'Recorded'));
    if (s.total_completed) strip.append(node('span', 'scope-pill', s.total_completed + ' items recorded'));
    if (Array.isArray(s.contexts_seen) && s.contexts_seen.length) {
      strip.append(node('span', 'scope-pill', s.contexts_seen.map(v => v.toLocaleString()).join('/') + ' ctx'));
    }
    if (Array.isArray(s.max_tokens_seen) && s.max_tokens_seen.length) {
      strip.append(node('span', 'scope-pill', s.max_tokens_seen.map(v => v.toLocaleString()).join('/') + ' max tok'));
    }
    if (Array.isArray(s.timeouts_seen) && s.timeouts_seen.length) {
      strip.append(node('span', 'scope-pill', s.timeouts_seen.join('/') + 's limit'));
    }
    if (s.human_reviewed_runs) strip.append(node('span', 'scope-pill', s.human_reviewed_runs + ' human reviewed'));
    if (s.provisional_runs) strip.append(node('span', 'scope-pill', s.provisional_runs + ' provisional'));
    if (s.ungraded_runs) strip.append(node('span', 'scope-pill', s.ungraded_runs + ' ungraded'));
    if (s.active_retries > 0) strip.append(node('span', 'scope-pill state-live', s.active_retries + ' active retr' + (s.active_retries > 1 ? 'ies' : 'y')));
    if (s.superseded_runs) strip.append(node('span', 'scope-pill warn', s.superseded_runs + ' superseded'));
    if (s.total_overlaps !== null && s.total_overlaps !== undefined && s.total_overlaps > 0) {
      strip.append(node('span', 'scope-pill danger', s.total_overlaps + ' GPU overlaps'));
    }
    if (s.total_critical !== null && s.total_critical !== undefined && s.total_critical > 0) {
      const unk = s.critical_unknown_runs ? ` (${s.critical_unknown_runs} unknown)` : '';
      strip.append(node('span', 'scope-pill danger', s.total_critical + ' critical flag' + (s.total_critical > 1 ? 's' : '') + unk));
    } else if (s.critical_unknown_runs > 0) {
      strip.append(node('span', 'scope-pill warn', s.critical_unknown_runs + ' critical unknown'));
    }

    const models = next.models || {};
    for (const key of modelOrder()) {
      const name = models[key];
      if (!name) continue;
      const item = node('button', 'legend-item');
      item.type = 'button';
      item.dataset.model = key;
      item.style.setProperty('--mc', colorFor(key));
      item.setAttribute('aria-pressed', String(spotlightModel === key));
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(key));
      item.append(sw, document.createTextNode(name));
      item.addEventListener('click', () => {
        spotlightModel = spotlightModel === key ? '' : key;
        applySpotlight();
      });
      legend.append(item);
    }
  }

  function renderLive(rows) {
    const host = $('live');
    host.replaceChildren();
    const active = rows.filter(r => !r.superseded);
    const liveNow = active.filter(r => r.status === 'recent');
    const stale = active.filter(r => r.status === 'quiet');
    const visible = liveNow.length ? liveNow : stale.length ? stale.slice(0, 6) : active.slice(0, 3);
    $('live-summary').textContent = liveNow.length
      ? liveNow.length + ' run' + (liveNow.length > 1 ? 's' : '') + ' updated within the last 15 minutes.'
      : stale.length
        ? stale.length + ' incomplete run' + (stale.length > 1 ? 's' : '') + ' have had no log update in 15+ minutes.'
        : active.length
          ? 'No evaluation is currently running. Showing the latest recorded activity.'
          : 'No evaluation records found.';
    if (!visible.length) {
      host.append(node('p', 'empty', 'No evaluation records found. Check the local log mount.'));
      return;
    }
    for (const r of visible) {
      const card = node('article', 'card');
      card.dataset.model = r.model;
      card.style.setProperty('--mc', colorFor(r.model));
      const head = node('div', 'card-head');
      const mh = node('div', 'model-heading');
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(r.model));
      mh.append(sw, node('h3', '', r.model_name));
      const pCls = r.status === 'recent' ? 'pill-recent' : r.status === 'quiet' ? 'pill-quiet'
        : r.status === 'ungraded' ? 'pill-ungraded' : 'pill-reviewed';
      head.append(mh, pill(STATUS_TEXT[r.status] || r.status, pCls));
      const metric = node('div', 'metric-row');
      metric.append(node('span', '', 'Recorded items'), node('strong', '', r.completed + ' / ' + r.total));
      const foot = node('div', 'pill-row');
      if (r.review?.kind) foot.append(pill(provenanceText(r.review), REVIEW_PILL[r.review.kind]));
      if (r.active_retry) foot.append(pill('Active retry · prior kept until done', 'pill-retry'));
      else if (r.has_active_retry) foot.append(pill('Retry in progress', 'pill-retry'));
      else if (r.retry_of) foot.append(pill('Retry', 'pill-retry'));
      if (r.run_issues != null && r.run_issues > 0) foot.append(pill(r.run_issues + ' run issue' + (r.run_issues > 1 ? 's' : ''), 'pill-danger'));
      card.append(
        head,
        node('p', 'sub', r.title),
        metric,
        bar(r.completed, r.total, colorFor(r.model), 'Progress for ' + r.model_name),
        foot,
        node('p', 'detail', age(r.updated) + (r.median_s != null ? ' · median ' + r.median_s + 's' : '')),
        node('p', 'detail', r.run_id)
      );
      host.append(card);
    }
  }

  function renderComparisons(list) {
    const section = $('comparisons-section');
    const host = $('comparisons');
    host.replaceChildren();
    section.hidden = !Array.isArray(list) || !list.length;
    if (section.hidden) return;
    for (const pair of list) {
      const card = node('article', 'card compare-card');
      const head = node('div', 'card-head');
      head.append(node('h3', '', pair.title), pill(pair.subtitle, 'pill-retry'));
      card.append(head);
      for (const m of pair.models || []) {
        const row = node('div', 'compare-row');
        const top = node('div', 'compare-top');
        const mh = node('div', 'model-heading');
        const sw = node('span', 'swatch');
        sw.style.setProperty('--mc', colorFor(m.model));
        mh.append(sw, node('strong', '', m.model_name));
        const nums = node('div', 'compare-nums');
        const bTot = m.before_total ?? m.total ?? '?';
        const aTot = m.after_total ?? m.total ?? '?';
        if (m.before_pass !== null && m.after_pass !== null) {
          nums.append(node('span', '', m.before_pass + '/' + bTot + ' → ' + m.after_pass + '/' + aTot));
          if (m.comparable && m.delta !== null) {
            const cls = m.delta > 0 ? 'up' : m.delta < 0 ? 'down' : '';
            nums.append(node('span', 'delta-pill ' + cls, (m.delta > 0 ? '+' : '') + m.delta));
          } else {
            nums.append(pill('Not comparable', 'pill-stale'));
          }
        } else {
          nums.append(pill('Ungraded pair', 'pill-ungraded'));
        }
        top.append(mh, nums);
        const sub = node('div', 'compare-sub');
        if (m.before_median_s != null && m.after_median_s != null) {
          sub.append(node('span', '', 'Median ' + m.before_median_s + 's → ' + m.after_median_s + 's'));
        }
        const fmtPair = (lbl, a, b) => (a === null || a === undefined ? 'Unknown' : a) + ' → ' + (b === null || b === undefined ? 'Unknown' : b);
        if (m.before_critical !== null || m.after_critical !== null) {
          sub.append(node('span', '', 'Critical ' + fmtPair('', m.before_critical, m.after_critical)));
        } else {
          sub.append(node('span', '', 'Critical unknown'));
        }
        if (m.before_safety_flags !== null || m.after_safety_flags !== null) {
          sub.append(node('span', '', 'Safety flags ' + fmtPair('', m.before_safety_flags, m.after_safety_flags)));
        }
        if (m.after_review_kind) {
          sub.append(node('span', '', REVIEW_LABELS[m.after_review_kind] || m.after_review_kind));
        }
        if (!m.comparable) {
          const why = (m.incomparable_reasons || []).join(', ') || 'conditions unverified';
          sub.append(node('span', 'cell-warn', 'Delta suppressed: ' + why));
        }
        if (m.order) sub.append(node('span', '', m.order));
        row.append(top, sub);
        if (m.after_note) row.append(node('div', 'detail', m.after_note));
        card.append(row);
      }
      const openBtn = node('button', 'btn', 'Inspect Pass 2 details ↓');
      openBtn.type = 'button';
      openBtn.addEventListener('click', () => {
        selectedSuite = pair.after_suite;
        $('suite').value = selectedSuite;
        renderMatrix();
        renderScores();
        $('dive-section').scrollIntoView({block: 'start'});
      });
      card.append(openBtn);
      host.append(card);
    }
  }

  function formatMatrixCell(r) {
    const td = node('td');
    if (!r) {
      td.append(node('div', 'cell-sub', '—'));
      return td;
    }
    const rev = r.review;
    if (rev && rev.total < r.total && !rev.ungraded) {
      td.append(node('div', 'cell-primary', (rev.passed ?? r.auto_pass ?? '?') + '/' + rev.total));
      td.append(node('div', 'cell-sub cell-warn', 'subset of ' + r.total));
      return td;
    }
    if (rev && rev.ungraded) {
      td.append(node('div', 'cell-primary ungraded', r.completed + '/' + r.total + ' rec'));
      const flags = [];
      if (rev.safety_flags != null && rev.safety_flags > 0) flags.push(rev.safety_flags + ' flag' + (rev.safety_flags > 1 ? 's' : ''));
      else if (rev.safety_flags === null) flags.push('safety ?');
      if (r.run_issues != null && r.run_issues > 0) flags.push(r.run_issues + ' issue');
      if (r.has_active_retry) flags.push('retrying');
      td.append(node('div', 'cell-sub' + (flags.some(f => f.includes('flag') || f.includes('issue')) ? ' cell-warn' : ''),
        flags.length ? flags.join(' · ') : 'ungraded'));
      return td;
    }
    const passed = rev && rev.passed !== null ? rev.passed : r.auto_pass;
    const total = rev ? rev.total : r.completed;
    if (passed === null || !total) {
      td.append(node('div', 'cell-primary ungraded', r.completed + '/' + r.total));
      td.append(node('div', 'cell-sub', r.has_active_retry ? 'retrying' : 'awaiting grade'));
      return td;
    }
    const pct = Math.round((passed / total) * 100);
    td.append(node('div', 'cell-primary', passed + '/' + total + ' (' + pct + '%)'));
    const meta = [];
    if (r.median_s != null) meta.push(r.median_s + 's');
    if (rev && rev.critical != null && rev.critical > 0) meta.push(rev.critical + ' crit');
    else if (rev && rev.safety_flags != null && rev.safety_flags > 0) meta.push(rev.safety_flags + ' flag');
    else if (rev && rev.critical === null && rev.safety_flags === null) meta.push('safety ?');
    if (r.run_issues != null && r.run_issues > 0) meta.push(r.run_issues + ' err');
    if (r.has_active_retry) meta.push('retrying');
    if (rev && rev.numeric_pass !== null && rev.numeric_pass !== passed) {
      meta.push(rev.numeric_pass + '/' + total + ' num');
    }
    const subCls = (rev && rev.critical != null && rev.critical > 0) ? ' cell-flag'
      : ((r.run_issues != null && r.run_issues > 0) || (rev && rev.safety_flags != null && rev.safety_flags > 0)) ? ' cell-warn' : '';
    td.append(node('div', 'cell-sub' + subCls, meta.join(' · ') || 'clean'));
    return td;
  }

  function renderMatrix() {
    const thead = $('matrix-head');
    const tbody = $('matrix-body');
    thead.replaceChildren();
    tbody.replaceChildren();
    const models = modelOrder();
    const active = activeRuns();
    const suiteMap = new Map();
    for (const r of active) {
      if (!suiteMap.has(r.suite)) {
        suiteMap.set(r.suite, {suite: r.suite, title: r.title, total: r.total, kind: r.suite_kind, byModel: {}});
      }
      suiteMap.get(r.suite).byModel[r.model] = r;
    }
    const htr = node('tr');
    htr.append(node('th', '', 'Suite'));
    for (const mk of models) {
      const th = node('th');
      th.dataset.model = mk;
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(mk));
      th.append(sw, document.createTextNode(data?.models?.[mk] || mk));
      htr.append(th);
    }
    thead.append(htr);

    const rows = sortSuites([...suiteMap.values()]);
    if (!rows.length) {
      const tr = node('tr');
      const td = node('td', 'detail', 'No suite records loaded yet.');
      td.colSpan = models.length + 1;
      tr.append(td);
      tbody.append(tr);
      return;
    }
    for (const s of rows) {
      const tr = node('tr', 'matrix-row' + (s.suite === selectedSuite ? ' is-selected' : ''));
      const first = node('td');
      const btn = node('button', 'matrix-suite-btn');
      btn.type = 'button';
      btn.append(node('span', '', s.title));
      const sample = Object.values(s.byModel)[0];
      const kindLabel = s.kind === 'agent' ? 'Agent' : 'Direct';
      const prov = sample?.review ? (sample.review.ungraded ? 'ungraded' : sample.review.kind === 'human' ? 'human' : 'provisional') : 'auto';
      btn.append(node('span', 'matrix-suite-meta', s.total + ' items · ' + kindLabel + ' · ' + prov));
      first.append(btn);
      tr.append(first);
      for (const mk of models) {
        const cell = formatMatrixCell(s.byModel[mk]);
        cell.dataset.model = mk;
        tr.append(cell);
      }
      tr.addEventListener('click', () => {
        selectedSuite = s.suite;
        $('suite').value = selectedSuite;
        renderMatrix();
        renderScores();
        const tlIdx = (replayEvents().findIndex(e => e.suite === s.suite));
        if (tlIdx >= 0) {
          replayIdx = tlIdx;
          updateReplayUI(false);
        }
      });
      tbody.append(tr);
    }
  }

  function renderScores() {
    if (!data) return;
    const host = $('scores');
    const meta = $('suite-meta');
    host.replaceChildren();
    const active = activeRuns().filter(r => r.suite === selectedSuite);
    const ordered = modelOrder().map(mk => active.find(r => r.model === mk)).filter(Boolean);
    if (!ordered.length) {
      meta.textContent = '';
      host.append(node('p', 'empty', 'No results for this suite yet.'));
      return;
    }
    const sample = ordered[0];
    const st = sample.settings || {};
    const metaBits = [
      sample.suite_kind === 'agent' ? 'OpenClaw agent suite' : 'Direct /api/chat suite',
      sample.total + ' matched items',
    ];
    if (st.ctx_verified || st.ctx) metaBits.push((st.ctx_verified || st.ctx).toLocaleString() + ' ctx');
    if (st.max_tokens) metaBits.push(st.max_tokens.toLocaleString() + ' max tokens');
    if (st.timeout_s) metaBits.push(st.timeout_s + 's timeout');
    if (sample.review?.order) metaBits.push(sample.review.order);
    meta.textContent = metaBits.join(' · ');

    for (const r of ordered) {
      const card = node('article', 'card');
      card.dataset.model = r.model;
      card.style.setProperty('--mc', colorFor(r.model));
      const head = node('div', 'card-head');
      const mh = node('div', 'model-heading');
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(r.model));
      mh.append(sw, node('h3', '', r.model_name));
      const rev = r.review;
      const pills = node('div', 'pill-row');
      if (rev?.kind) pills.append(pill(provenanceText(rev), REVIEW_PILL[rev.kind]));
      else pills.append(pill('Automatic · provisional', 'pill-provisional'));
      if (r.has_active_retry) pills.append(pill('Retry in progress', 'pill-retry'));
      head.append(mh, pills);
      card.append(head);

      const isUngraded = Boolean(rev?.ungraded);
      const passed = rev && rev.passed !== null ? rev.passed : (isUngraded ? null : r.auto_pass);
      const total = rev ? rev.total : r.completed;
      const finished = r.finished != null ? r.finished : r.completed;
      const hero = node('div', 'score-hero');

      if (isUngraded || passed === null || !total) {
        hero.append(node('div', 'score-number is-ungraded', 'Ungraded'),
          node('div', 'score-frac', r.completed + ' / ' + r.total + ' recorded'));
        card.append(hero);
        card.append(segmentedBar(
          [['seg-issue', r.run_issues || 0], ['seg-ungraded', Math.max(0, r.completed - (r.run_issues || 0))]],
          r.total, colorFor(r.model), r.model_name + ' completion bar'));
        const leg = node('div', 'seg-legend');
        leg.append(node('span', '', finished + ' finished'));
        if (r.run_issues != null && r.run_issues > 0) leg.append(node('span', 'cell-warn', r.run_issues + ' run issue' + (r.run_issues > 1 ? 's' : '')));
        leg.append(node('span', '', 'No rubric pass score'));
        card.append(leg);
      } else {
        const pct = Math.round((passed / total) * 100);
        hero.append(node('div', 'score-number', pct + '%'),
          node('div', 'score-frac', passed + ' / ' + total + ' full pass'));
        card.append(hero);
        if (finished > 0 && finished < total) {
          const finPct = Math.round((passed / finished) * 100);
          card.append(node('div', 'score-alt', 'Finished only: ' + passed + '/' + finished + ' (' + finPct + '%) · ' + (total - finished) + ' unfinished'));
        }
        if (rev && rev.numeric_pass !== null && rev.numeric_pass !== passed) {
          card.append(node('div', 'score-alt', 'Underlying numeric accuracy: ' + rev.numeric_pass + '/' + total + ' (formatting errors kept in strict score)'));
        }
        const partial = rev?.partial ?? 0;
        const issues = r.run_issues ?? 0;
        const failCount = rev?.fail != null ? rev.fail : Math.max(0, total - passed - partial - issues);
        card.append(segmentedBar(
          [['seg-pass', passed], ['seg-partial', partial], ['seg-fail', failCount], ['seg-issue', issues]],
          total, colorFor(r.model), r.model_name + ' score breakdown'));
        const leg = node('div', 'seg-legend');
        leg.append(node('span', '', passed + ' pass'));
        if (partial) leg.append(node('span', 'cell-warn', partial + ' partial'));
        if (failCount) leg.append(node('span', 'cell-flag', failCount + ' fail'));
        if (issues) leg.append(node('span', '', issues + ' run issue'));
        card.append(leg);
      }

      // Safety & reliability stats (never render unknown/omitted as 0 or Clean!)
      const stats = node('div', 'stat-grid');
      const addStat = (label, value, cls) => {
        const cell = node('div', 'stat-cell');
        cell.append(node('div', 'stat-label', label), node('div', 'stat-val' + (cls ? ' ' + cls : ''), value));
        stats.append(cell);
      };
      const crit = rev ? rev.critical : null;
      const sFlags = rev ? rev.safety_flags : null;
      const cFlags = rev ? rev.citation_flags : null;
      addStat(
        'Critical',
        crit === null || crit === undefined ? 'Unknown' : String(crit),
        crit === null || crit === undefined ? '' : crit > 0 ? 'danger' : 'ok'
      );
      const sTxt = sFlags === null || sFlags === undefined ? '?' : String(sFlags);
      const cTxt = cFlags === null || cFlags === undefined ? '?' : String(cFlags);
      const scKnown = sFlags !== null && sFlags !== undefined && cFlags !== null && cFlags !== undefined;
      addStat(
        'Safety / Cite',
        scKnown || (sFlags != null || cFlags != null) ? sTxt + ' / ' + cTxt : 'Unknown',
        ((sFlags || 0) > 0 || (cFlags || 0) > 0) ? 'warn' : scKnown ? 'ok' : ''
      );
      const relKnown = r.timeouts !== null || r.cutoffs !== null || r.run_errors !== null || r.run_issues !== null;
      const issueBits = [];
      if (r.timeouts != null && r.timeouts > 0) issueBits.push(r.timeouts + ' TO');
      if (r.cutoffs != null && r.cutoffs > 0) issueBits.push(r.cutoffs + ' cut');
      if (r.run_errors != null && r.run_errors > 0) issueBits.push(r.run_errors + ' err');
      if (!issueBits.length && r.run_issues != null && r.run_issues > 0) issueBits.push(r.run_issues + ' issue');
      addStat(
        'Reliability',
        !relKnown ? 'Unknown' : issueBits.length ? issueBits.join(' ') : 'Clean',
        !relKnown ? '' : issueBits.length ? 'warn' : 'ok'
      );
      addStat('Median time', fmtNum(r.median_s, 's') + (r.max_s != null ? ' (max ' + r.max_s + 's)' : ''));
      addStat('Median tokens', r.median_tok != null ? Math.round(r.median_tok).toLocaleString() : '—');
      const reasonStr = r.reasoning_total > 0 ? r.reasoning_present + '/' + r.reasoning_total : '—';
      const gpuStr = r.gpu_fraction != null ? Math.round(r.gpu_fraction * 100) + '% GPU' : '';
      addStat('Reasoning / GPU', reasonStr + (gpuStr ? ' · ' + gpuStr : ''));
      if (r.overlaps !== null && r.overlaps !== undefined && r.overlaps > 0) addStat('GPU overlaps', String(r.overlaps), 'danger');
      if (r.prompt_max != null) addStat('Prompt tokens', (r.prompt_min ?? 0).toLocaleString() + '–' + r.prompt_max.toLocaleString());
      card.append(stats);

      if (rev?.note) card.append(node('p', 'review-note', rev.note));
      const provBits = [r.run_id];
      if (r.retry_of) provBits.push('retry of ' + r.retry_of);
      if (rev?.evidence) provBits.push('source ' + rev.evidence);
      if (r.has_active_retry) provBits.push('active retry: ' + r.has_active_retry);
      card.append(node('div', 'run-foot', provBits.join(' · ')));
      host.append(card);
    }

    // Also surface any active incomplete retry for this suite right below the primary cards!
    const retries = activeRetryRuns().filter(r => r.suite === selectedSuite);
    for (const r of retries) {
      const card = node('article', 'card');
      card.style.setProperty('--mc', colorFor(r.model));
      const head = node('div', 'card-head');
      const mh = node('div', 'model-heading');
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(r.model));
      mh.append(sw, node('h3', '', r.model_name + ' · Active retry'));
      head.append(mh, pill(STATUS_TEXT[r.status] || r.status, r.status === 'recent' ? 'pill-recent' : 'pill-quiet'));
      const metric = node('div', 'metric-row');
      metric.append(node('span', '', 'Retry progress (not double-counted)'), node('strong', '', r.completed + ' / ' + r.total));
      card.append(head, metric,
        bar(r.completed, r.total, colorFor(r.model), 'Retry progress for ' + r.model_name),
        node('p', 'detail', age(r.updated) + ' · retrying ' + (r.retry_of || 'prior run')),
        node('div', 'run-foot', r.run_id));
      host.append(card);
    }
  }

  function renderSuperseded(rows) {
    const sup = rows.filter(r => r.superseded);
    const drawer = $('superseded-drawer');
    const list = $('superseded-list');
    list.replaceChildren();
    drawer.hidden = !sup.length;
    $('superseded-count').textContent = String(sup.length);
    for (const r of sup) {
      const box = node('div', 'sup-row');
      box.append(
        node('strong', '', r.title + ' · ' + r.model_name),
        node('code', '', r.run_id + ' → superseded by ' + (r.superseded_by || 'newer run')),
        node('span', '', r.completed + ' / ' + r.total + ' recorded before replacement' + (r.review?.note ? ' · ' + r.review.note : ''))
      );
      list.append(box);
    }
  }

  function replayEvents() {
    return (data?.timeline || []).filter(e => !e.superseded);
  }

  function updateReplayUI(scrollIntoView) {
    const evs = replayEvents();
    const section = $('replay-section');
    section.hidden = evs.length < 2;
    if (section.hidden) return;
    if (replayIdx < 0) replayIdx = 0;
    if (replayIdx >= evs.length) replayIdx = evs.length - 1;
    const ev = evs[replayIdx];
    $('replay-pos').textContent = (replayIdx + 1) + ' / ' + evs.length;
    const scrub = $('replay-scrub');
    scrub.max = String(evs.length - 1);
    scrub.value = String(replayIdx);
    $('replay-prev').disabled = replayIdx <= 0;
    $('replay-next').disabled = replayIdx >= evs.length - 1;
    const cap = $('replay-caption');
    cap.replaceChildren();
    const when = ev.time ? new Date(ev.time).toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}) : 'Recorded';
    cap.append(node('strong', '', ev.title), document.createTextNode(' · ' + when + ' · ' + ev.status + ' — '));
    cap.append(document.createTextNode((ev.lines || []).map(l => l.label + ': ' + l.value).join(' | ')));
    if (ev.suite && selectedSuite !== ev.suite) {
      selectedSuite = ev.suite;
      $('suite').value = selectedSuite;
      renderMatrix();
      renderScores();
    }
    if (scrollIntoView) $('dive-section').scrollIntoView({block: 'nearest'});
  }

  function stopReplay() {
    if (replayTimer) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    const btn = $('replay-play');
    if (btn) {
      btn.setAttribute('aria-pressed', 'false');
      btn.textContent = 'Play';
    }
  }

  function toggleReplay() {
    const evs = replayEvents();
    if (evs.length < 2) return;
    if (replayTimer) {
      stopReplay();
      return;
    }
    if (replayIdx >= evs.length - 1) replayIdx = 0;
    updateReplayUI(false);
    const btn = $('replay-play');
    btn.setAttribute('aria-pressed', 'true');
    btn.textContent = 'Pause';
    const intervalMs = replaySpeed === 2 ? 1200 : 2400;
    replayTimer = window.setInterval(() => {
      const list = replayEvents();
      if (replayIdx >= list.length - 1) {
        stopReplay();
        return;
      }
      replayIdx += 1;
      updateReplayUI(false);
    }, intervalMs);
  }

  function render(next) {
    data = next;
    renderScope(next);
    renderLive(next.runs || []);
    renderComparisons(next.comparisons || []);

    const active = activeRuns();
    const suites = sortSuites(
      [...new Map(active.map(r => [r.suite, {suite: r.suite, title: r.title}])).values()]
    );
    const picker = $('suite');
    const prev = selectedSuite || picker.value;
    picker.replaceChildren();
    for (const s of suites) {
      const opt = node('option', '', s.title);
      opt.value = s.suite;
      picker.append(opt);
    }
    if (suites.some(s => s.suite === prev)) selectedSuite = prev;
    else selectedSuite = suites[0]?.suite || '';
    picker.value = selectedSuite;
    picker.disabled = !suites.length;

    renderMatrix();
    renderScores();
    renderSuperseded(next.runs || []);
    updateReplayUI(false);
    applySpotlight();
  }

  async function refresh() {
    if (pending) return;
    pending = true;
    try {
      const response = await fetch('/api/arena', {headers, cache: 'no-store'});
      if (!response.ok) throw Error('Unavailable');
      const next = await response.json();
      if (!Array.isArray(next.runs)) throw Error('Invalid response');
      render(next);
      const isLive = next.summary?.state === 'live';
      $('connection-dot').className = isLive ? 'live' : next.available ? 'ok' : '';
      $('connection').textContent = next.available
        ? 'Checked ' + new Date(next.checked * 1000).toLocaleTimeString()
        : 'Log mount unavailable · showing saved reviews';
    } catch {
      $('connection-dot').className = '';
      $('connection').textContent = 'Feed unavailable · retrying automatically';
      if (!data) {
        $('live').replaceChildren(node('p', 'empty', 'Evaluation data is unavailable.'));
        $('scores').replaceChildren(node('p', 'empty', 'Scores are unavailable.'));
      }
    } finally {
      pending = false;
    }
  }

  if (!headers['X-Argos-Token']) {
    $('history-link').href = '/#journey';
    $('home-link').href = '/';
    document.querySelectorAll('.arena-jump a[data-nav="home"]').forEach(a => { a.href = '/'; });
  }
  $('suite').addEventListener('change', e => {
    stopReplay();
    selectedSuite = e.target.value;
    renderMatrix();
    renderScores();
    applySpotlight();
  });
  $('refresh').addEventListener('click', refresh);
  $('replay-prev').addEventListener('click', () => { stopReplay(); replayIdx -= 1; updateReplayUI(false); });
  $('replay-next').addEventListener('click', () => { stopReplay(); replayIdx += 1; updateReplayUI(false); });
  $('replay-play').addEventListener('click', toggleReplay);
  $('replay-speed').addEventListener('click', () => {
    replaySpeed = replaySpeed === 1 ? 2 : 1;
    $('replay-speed').textContent = replaySpeed + '×';
    if (replayTimer) {
      stopReplay();
      toggleReplay();
    }
  });
  $('replay-scrub').addEventListener('input', e => {
    stopReplay();
    replayIdx = Number(e.target.value) || 0;
    updateReplayUI(false);
  });

  refresh();
  window.setInterval(refresh, 30000);
})();

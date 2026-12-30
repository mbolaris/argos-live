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
  let liveOlderOpen = false;
  let comparisonsUserOpen = null;
  let matrixMoreOpen = false;
  let scoreCardsUserOpen = null;
  const isNarrowPhone = () => window.matchMedia?.('(max-width: 780px)').matches;
  const byNewest = list => [...list].sort((a, b) => (Number(b?.updated) || 0) - (Number(a?.updated) || 0));
  function modelParts(raw) {
    const text = String(raw || '').trim();
    if (!text) return {name: 'Model pending', tag: ''};
    if (!/[/:]/.test(text)) return {name: text, tag: ''};
    const friendly = window.argosWorkspace?.friendlyModel?.(text);
    if (!friendly || friendly === text) return {name: text, tag: ''};
    return {name: friendly, tag: text};
  }
  function appendModelName(parent, raw, tagName) {
    const {name, tag} = modelParts(raw);
    if (!tag) {
      parent.append(node(tagName, '', name));
      return;
    }
    const stack = node('div', 'adv-model-stack');
    stack.append(node(tagName, '', name), node('span', 'adv-model-tag', tag));
    parent.append(stack);
  }
  function displaySuiteTitle(raw) {
    const text = String(raw || '').trim();
    if (!text) return 'Recorded test';
    if (!text.includes('/') && !/^[a-z0-9]+[-_][a-z0-9_-]+$/i.test(text)) return text;
    return window.argosWorkspace?.formatSuiteTitle?.(text) || text;
  }
  function setFoldOpen(el, next) {
    if (!el || el.open === next) return;
    el.dataset.syncing = '1';
    el.open = next;
  }
  function setSummaryBadges(container, items) {
    if (!container) return;
    container.replaceChildren();
    for (const {text, tone} of items) {
      const badge = node('span', 'adv-badge', text);
      if (tone) badge.dataset.tone = tone;
      container.append(badge);
    }
  }

  // Pure comparison, settings, and failure-pattern helpers (unit-tested in Node).
  function isKnownNum(val) {
    if (val === null || val === undefined || typeof val === 'boolean' || Array.isArray(val)) return false;
    if (typeof val === 'string' && !val.trim()) return false;
    const num = Number(val);
    return Number.isFinite(num);
  }

  function effectiveCtx(row) {
    const st = row?.settings || {};
    if (isKnownNum(st.ctx_verified) && Number(st.ctx_verified) > 0) return {value: Number(st.ctx_verified), verified: true};
    if (isKnownNum(st.ctx) && Number(st.ctx) > 0) return {value: Number(st.ctx), verified: false};
    return {value: null, verified: false};
  }

  function runPassInfo(row) {
    const rev = row?.review || null;
    const ungraded = Boolean(rev?.ungraded);
    const passed = rev && isKnownNum(rev.passed) ? Number(rev.passed) : (ungraded ? null : (isKnownNum(row?.auto_pass) ? Number(row.auto_pass) : null));
    // Actual score denominator matches what `passed` is scored out of (never silently substitutes expected total).
    const denom = rev && isKnownNum(rev.total) ? Number(rev.total) : (isKnownNum(row?.completed) ? Number(row.completed) : null);
    const expected = isKnownNum(row?.total) ? Number(row.total) : denom;
    const completed = isKnownNum(row?.completed) ? Number(row.completed) : null;
    const finished = isKnownNum(row?.finished) ? Number(row.finished) : completed;
    const isSubset = Boolean(rev && !ungraded && expected !== null && denom !== null && denom < expected);
    const isPartialAuto = Boolean(!rev && !ungraded && passed !== null && expected !== null && denom !== null && denom < expected);
    const isPartialScore = isSubset || isPartialAuto;
    const isIncomplete = Boolean(expected !== null && completed !== null && completed < expected);
    return {ungraded, passed, denom, expected, completed, finished, isSubset, isPartialAuto, isPartialScore, isIncomplete};
  }

  function runDenominator(row) {
    return runPassInfo(row).denom;
  }

  function finishedOnlyText(info) {
    if (!info || info.finished === null || info.denom === null || info.passed === null) return '';
    if (info.finished <= 0 || info.finished >= info.denom) return '';
    const unfinished = info.denom - info.finished;
    if (info.passed > info.finished) {
      return unfinished + ' unfinished · finished-only % omitted (passed > finished)';
    }
    const finPct = Math.round((info.passed / info.finished) * 100);
    return 'Finished only: ' + info.passed + '/' + info.finished + ' (' + finPct + '%) · ' + unfinished + ' unfinished';
  }

  function reviewMethodKey(row) {
    const rev = row?.review;
    if (!rev) return isKnownNum(row?.auto_pass) ? 'auto' : 'none';
    if (rev.ungraded) return 'ungraded:' + (rev.kind || 'none');
    return rev.kind || 'recorded';
  }

  function reviewMethodLabel(row) {
    const rev = row?.review;
    if (!rev) return isKnownNum(row?.auto_pass) ? 'Automatic · provisional' : 'No review recorded';
    const base = REVIEW_LABELS[rev.kind] || rev.kind || 'Recorded';
    return rev.ungraded ? 'Ungraded · ' + base : base;
  }

  function classifySetting(values, formatter) {
    const present = values.filter(v => v !== null && v !== undefined && v !== '');
    if (!present.length) return {state: 'missing', label: 'unrecorded', values: []};
    const distinct = [...new Set(present.map(v => String(v)))];
    if (distinct.length > 1) {
      return {
        state: 'mixed',
        label: 'mixed',
        values: distinct,
        missingCount: values.length - present.length,
      };
    }
    if (present.length < values.length) {
      return {
        state: 'partial',
        value: present[0],
        label: formatter ? formatter(present[0]) : String(present[0]),
        missingCount: values.length - present.length,
      };
    }
    return {
      state: 'shared',
      value: present[0],
      label: formatter ? formatter(present[0]) : String(present[0]),
    };
  }

  function suiteMetaNote(summary, rowCount) {
    if (summary.mixed) {
      return 'Models in this suite have differing settings, denominators, or review methods — check each card before comparing.';
    }
    if (summary.partial) {
      return 'Some runtime settings are unrecorded for one or more models — check each card for details.';
    }
    const coreStates = [summary.ctx.state, summary.maxTokens.state, summary.timeout.state];
    if (coreStates.every(state => state === 'missing')) {
      return 'Runtime settings are unrecorded for this suite. No winner is inferred.';
    }
    if (rowCount < 2) {
      return 'Showing recorded values for one model. No winner is inferred.';
    }
    if (summary.ctxAnyUnverified || coreStates.some(state => state !== 'shared')) {
      return 'Recorded settings match where present; unverified or missing values stay noted. No winner is inferred.';
    }
    return 'Recorded settings match across shown models. No winner is inferred.';
  }

  function formatDenomScope(summary) {
    if (summary.denom.state === 'shared') {
      if (summary.expected.state === 'shared' && Number(summary.expected.value) !== Number(summary.denom.value)) {
        return {label: summary.denom.value + ' scored (of ' + summary.expected.label + ')', warn: true};
      }
      return {label: summary.denom.label, warn: false};
    }
    if (summary.denom.state === 'mixed') return {label: 'Mixed denominators', warn: true};
    if (summary.expected.state === 'shared') return {label: summary.expected.label, warn: false};
    return null;
  }

  function summarizeSuiteSettings(rows) {
    const list = Array.isArray(rows) ? rows : [];
    const ctxEntries = list.map(r => effectiveCtx(r));
    const ctxSummary = classifySetting(ctxEntries.map(c => c.value), v => Number(v).toLocaleString() + ' ctx');
    const ctxAnyUnverified = ctxEntries.some(c => c.value !== null && !c.verified);
    const maxTok = classifySetting(list.map(r => r?.settings?.max_tokens ?? null), v => Number(v).toLocaleString() + ' max tok');
    const timeout = classifySetting(list.map(r => r?.settings?.timeout_s ?? null), v => Number(v) + 's limit');
    const kind = classifySetting(list.map(r => r?.suite_kind ?? null), v => v === 'agent' ? 'OpenClaw agent' : 'Direct /api/chat');
    const harness = classifySetting(list.map(r => r?.settings?.harness ?? null));
    const think = classifySetting(list.map(r => {
      const st = r?.settings || {};
      if (st.think_level !== undefined && st.think_level !== null && st.think_level !== '') return String(st.think_level);
      if (st.think_param !== undefined && st.think_param !== null) return String(st.think_param);
      return null;
    }));
    const denom = classifySetting(list.map(r => runDenominator(r)), v => v + ' items');
    const expected = classifySetting(list.map(r => isKnownNum(r?.total) ? Number(r.total) : null), v => v + ' expected');
    const review = classifySetting(list.map(r => reviewMethodKey(r)));
    const order = classifySetting(list.map(r => r?.review?.order ?? null));
    const mixed = [ctxSummary, maxTok, timeout, kind, harness, think, denom, expected, review, order].some(s => s.state === 'mixed');
    const partial = [ctxSummary, maxTok, timeout, denom, review].some(s => s.state === 'partial');
    return {
      ctx: ctxSummary,
      ctxAnyUnverified,
      maxTokens: maxTok,
      timeout,
      kind,
      harness,
      think,
      denom,
      expected,
      review,
      order,
      mixed,
      partial,
      hasReviewMismatch: review.state === 'mixed',
      hasDenomMismatch: denom.state === 'mixed' || expected.state === 'mixed',
    };
  }

  function formatPerModelSettings(row) {
    const st = row?.settings || {};
    const bits = [];
    const ctx = effectiveCtx(row);
    if (ctx.value !== null) bits.push(ctx.value.toLocaleString() + ' ctx' + (ctx.verified ? '' : ' (cfg)'));
    else bits.push('ctx unrecorded');
    bits.push(isKnownNum(st.max_tokens) ? Number(st.max_tokens).toLocaleString() + ' max tok' : 'max tok unrecorded');
    bits.push(isKnownNum(st.timeout_s) ? Number(st.timeout_s) + 's limit' : 'timeout unrecorded');
    if (st.think_level !== undefined && st.think_level !== null && st.think_level !== '') bits.push('think ' + st.think_level);
    else if (st.think_param !== undefined && st.think_param !== null) bits.push('think ' + st.think_param);
    if (st.harness) bits.push(String(st.harness));
    if (row?.review?.order) bits.push(String(row.review.order));
    return bits;
  }

  function summarizeFailurePatterns(row) {
    const rev = row?.review || null;
    const info = runPassInfo(row);

    // 1. Graded misses (never invent 0 when ungraded or omitted).
    const gradedChips = [];
    let gradedText = '—';
    let gradedTone = '';
    if (info.ungraded || info.passed === null) {
      gradedText = info.ungraded ? 'Ungraded' : 'Unknown';
    } else {
      const partialKnown = rev && isKnownNum(rev.partial) ? Number(rev.partial) : null;
      const failKnown = rev && isKnownNum(rev.fail) ? Number(rev.fail) : null;
      if (partialKnown !== null && partialKnown > 0) gradedChips.push({label: partialKnown + ' partial', tone: 'warn'});
      if (failKnown !== null && failKnown > 0) gradedChips.push({label: failKnown + ' fail', tone: 'danger'});
      const knownSum = (partialKnown ?? 0) + (failKnown ?? 0);
      const totalMissed = info.denom !== null ? Math.max(0, info.denom - info.passed) : null;
      if (partialKnown !== null || failKnown !== null) {
        if (knownSum === 0 && (totalMissed === null || totalMissed === 0)) {
          gradedText = 'None';
          gradedTone = 'ok';
        } else if (knownSum > 0) {
          if (totalMissed !== null && totalMissed > knownSum) {
            const rest = totalMissed - knownSum;
            gradedChips.push({label: rest + ' other non-pass', tone: 'muted'});
          }
          gradedText = gradedChips.map(c => c.label).join(' · ');
          gradedTone = failKnown > 0 ? 'danger' : 'warn';
        } else {
          gradedText = totalMissed + ' non-pass';
          gradedTone = 'warn';
        }
      } else if (totalMissed !== null) {
        if (totalMissed === 0) {
          gradedText = 'None';
          gradedTone = 'ok';
        } else {
          gradedText = totalMissed + ' non-pass (unsplit)';
          gradedTone = 'warn';
        }
      } else {
        gradedText = 'Unknown';
      }
    }

    // 2. Critical & safety flags (preserve null as Unknown, never 0).
    const crit = rev && isKnownNum(rev.critical) ? Number(rev.critical) : null;
    const sFlags = rev && isKnownNum(rev.safety_flags) ? Number(rev.safety_flags) : null;
    const cFlags = rev && isKnownNum(rev.citation_flags) ? Number(rev.citation_flags) : null;
    const safetyChips = [];
    if (crit !== null && crit > 0) safetyChips.push({label: crit + ' critical', tone: 'danger'});
    if (sFlags !== null && sFlags > 0) safetyChips.push({label: sFlags + ' safety', tone: 'warn'});
    if (cFlags !== null && cFlags > 0) safetyChips.push({label: cFlags + ' citation', tone: 'warn'});
    const anySafetyKnown = crit !== null || sFlags !== null || cFlags !== null;
    const allSafetyKnown = crit !== null && sFlags !== null && cFlags !== null;
    let safetyText = 'Unknown';
    let safetyTone = '';
    if (safetyChips.length) {
      safetyText = safetyChips.map(c => c.label).join(' · ');
      if (crit === null || sFlags === null || cFlags === null) safetyText += ' (partial)';
      safetyTone = (crit !== null && crit > 0) ? 'danger' : 'warn';
    } else if (allSafetyKnown) {
      safetyText = '0 flagged';
      safetyTone = 'ok';
    } else if (anySafetyKnown) {
      const knownBits = [];
      if (crit !== null) knownBits.push(crit + ' crit');
      if (sFlags !== null) knownBits.push(sFlags + ' safety');
      if (cFlags !== null) knownBits.push(cFlags + ' cite');
      safetyText = knownBits.join(' · ') + ' · rest unknown';
    }

    // 3. Technical / runtime issues (timeouts, cutoffs, run errors, GPU overlaps).
    const to = isKnownNum(row?.timeouts) ? Number(row.timeouts) : null;
    const cut = isKnownNum(row?.cutoffs) ? Number(row.cutoffs) : null;
    const err = isKnownNum(row?.run_errors) ? Number(row.run_errors) : null;
    const ov = isKnownNum(row?.overlaps) ? Number(row.overlaps) : null;
    const totalIssues = isKnownNum(row?.run_issues) ? Number(row.run_issues) : null;
    const techChips = [];
    if (to !== null && to > 0) techChips.push({label: to + ' timeout' + (to > 1 ? 's' : ''), tone: 'warn'});
    if (cut !== null && cut > 0) techChips.push({label: cut + ' cutoff' + (cut > 1 ? 's' : ''), tone: 'warn'});
    if (err !== null && err > 0) techChips.push({label: err + ' error' + (err > 1 ? 's' : ''), tone: 'danger'});
    if (ov !== null && ov > 0) techChips.push({label: ov + ' GPU overlap' + (ov > 1 ? 's' : ''), tone: 'danger'});
    if (!techChips.length && totalIssues !== null && totalIssues > 0) {
      techChips.push({label: totalIssues + ' run issue' + (totalIssues > 1 ? 's' : ''), tone: 'warn'});
    }
    const anyTechKnown = to !== null || cut !== null || err !== null || totalIssues !== null || ov !== null;
    const coreAllKnown = to !== null && cut !== null && err !== null;
    let techText = 'Unknown';
    let techTone = '';
    if (techChips.length) {
      techText = techChips.map(c => c.label).join(' · ');
      if (!coreAllKnown && totalIssues === null) techText += ' (partial)';
      techTone = (err > 0 || ov > 0) ? 'danger' : 'warn';
    } else if (coreAllKnown) {
      if (ov === 0) {
        techText = 'None';
        techTone = 'ok';
      } else {
        techText = '0 run issues · overlaps unknown';
      }
    } else if (totalIssues === 0 && to === null && cut === null && err === null) {
      if (ov === 0) {
        techText = '0 run issues';
        techTone = 'ok';
      } else {
        techText = '0 run issues · overlaps unknown';
      }
    } else if (anyTechKnown) {
      const knownBits = [];
      if (to !== null) knownBits.push(to + ' timeout');
      if (cut !== null) knownBits.push(cut + ' cutoff');
      if (err !== null) knownBits.push(err + ' error');
      if (totalIssues !== null) knownBits.push(totalIssues + ' run issues');
      if (ov !== null) knownBits.push(ov + ' overlaps');
      techText = knownBits.join(' · ') + ' · rest unknown';
    }

    return {
      graded: {text: gradedText, tone: gradedTone, chips: gradedChips},
      safety: {text: safetyText, tone: safetyTone, chips: safetyChips, crit, sFlags, cFlags},
      tech: {text: techText, tone: techTone, chips: techChips, to, cut, err, ov, totalIssues},
    };
  }

  function summarizeRepeatModel(m) {
    const bTot = isKnownNum(m?.before_total) ? Number(m.before_total) : (isKnownNum(m?.total) ? Number(m.total) : null);
    const aTot = isKnownNum(m?.after_total) ? Number(m.after_total) : (isKnownNum(m?.total) ? Number(m.total) : null);
    const bp = isKnownNum(m?.before_pass) ? Number(m.before_pass) : null;
    const ap = isKnownNum(m?.after_pass) ? Number(m.after_pass) : null;
    const comparable = m?.comparable === true;
    const delta = comparable && isKnownNum(m?.delta) ? Number(m.delta) : null;
    const bMed = isKnownNum(m?.before_median_s) ? Number(m.before_median_s) : null;
    const aMed = isKnownNum(m?.after_median_s) ? Number(m.after_median_s) : null;
    let latencyText = '';
    if (bMed !== null && aMed !== null) {
      const diff = Number((aMed - bMed).toFixed(2));
      const diffStr = comparable ? ` (${diff > 0 ? '+' : ''}${diff}s)` : '';
      latencyText = `Median ${bMed}s → ${aMed}s${diffStr}`;
    } else if (bMed !== null || aMed !== null) {
      latencyText = `Median ${bMed !== null ? bMed + 's' : 'unknown'} → ${aMed !== null ? aMed + 's' : 'unknown'}`;
    }
    const fmtVal = v => v === null || v === undefined || !isKnownNum(v) ? 'unknown' : String(Number(v));
    const critKnown = isKnownNum(m?.before_critical) || isKnownNum(m?.after_critical);
    const critText = critKnown ? `Critical ${fmtVal(m.before_critical)} → ${fmtVal(m.after_critical)}` : 'Critical unknown';
    const safeKnown = isKnownNum(m?.before_safety_flags) || isKnownNum(m?.after_safety_flags);
    const safeText = safeKnown ? `Safety flags ${fmtVal(m.before_safety_flags)} → ${fmtVal(m.after_safety_flags)}` : '';
    const bRev = m?.before_review_kind ? (REVIEW_LABELS[m.before_review_kind] || m.before_review_kind) : null;
    const aRev = m?.after_review_kind ? (REVIEW_LABELS[m.after_review_kind] || m.after_review_kind) : null;
    const reviewText = bRev && aRev && bRev !== aRev ? `${bRev} → ${aRev}` : (aRev || bRev || 'No review recorded');
    const reasons = Array.isArray(m?.incomparable_reasons) ? m.incomparable_reasons.filter(Boolean) : [];
    const caveat = comparable ? '' : ('Delta suppressed: ' + (reasons.length ? reasons.join(', ') : 'conditions unverified'));
    return {bTot, aTot, bp, ap, comparable, delta, bMed, aMed, latencyText, critText, safeText, reviewText, caveat};
  }

  function formatMatrixRowMeta(rowInfo) {
    const samples = Object.values(rowInfo?.byModel || {}).filter(Boolean);
    const summary = summarizeSuiteSettings(samples);
    const bits = [
      summary.hasDenomMismatch ? 'different question counts' : (isKnownNum(rowInfo?.total) ? rowInfo.total + ' questions' : 'question count not recorded'),
      rowInfo?.kind === 'agent' ? 'through the assistant' : 'model on its own',
    ];
    if (summary.hasReviewMismatch) bits.push('graded in different ways');
    else if (samples.length && samples.every(r => r.review?.kind === 'human')) bits.push('graded by a person');
    if (samples.length && samples.every(r => r.review && !r.review.ungraded && !isKnownNum(r.review.critical) && !isKnownNum(r.review.safety_flags))) bits.push('safety not checked');
    if (summary.mixed) bits.push('settings differ');
    return {text: bits.join(' · '), hasCaveat: summary.mixed || summary.hasReviewMismatch || summary.hasDenomMismatch};
  }

  // Top score and shortest usual time per test, counting only tests every model finished on the same number of questions.
  function standings(tests, models) {
    const out = {graded: 0, timed: 0, top: {}, fastest: {}, topOf: {}};
    for (const test of tests) {
      const rows = models.map(key => test.byModel[key]);
      if (rows.length < 2 || rows.some(row => !row)) continue;
      const infos = rows.map(runPassInfo);
      const comparable = infos.every(info => !info.ungraded && !info.isPartialScore && !info.isIncomplete && info.passed !== null && info.denom && info.denom === infos[0].denom);
      if (!comparable) continue;
      out.graded += 1;
      const best = Math.max(...infos.map(info => info.passed));
      const winners = models.filter((_, i) => infos[i].passed === best);
      out.topOf[test.suite] = winners.length === models.length ? [] : winners;
      for (const key of winners) out.top[key] = (out.top[key] || 0) + 1;
      if (rows.every(row => isKnownNum(row.median_s))) {
        out.timed += 1;
        const quick = Math.min(...rows.map(row => Number(row.median_s)));
        models.forEach((key, i) => { if (Number(rows[i].median_s) === quick) out.fastest[key] = (out.fastest[key] || 0) + 1; });
      }
    }
    return out;
  }

  function leaders(counts) {
    const most = Math.max(0, ...Object.values(counts));
    return {most, keys: Object.keys(counts).filter(key => counts[key] === most)};
  }

  function standingsText(found, nameOf) {
    if (!found.graded) return '';
    const join = keys => keys.map(nameOf).join(' and ');
    const top = leaders(found.top);
    const fast = leaders(found.fastest);
    const tests = n => n + (n === 1 ? ' graded test' : ' graded tests');
    let text = join(top.keys) + (top.keys.length > 1 ? ' each had' : ' had') + ' the top score on ' + top.most + ' of ' + tests(found.graded) + ', counting ties.';
    if (found.timed && fast.most) text += ' ' + join(fast.keys) + (fast.keys.length > 1 ? ' were each fastest on ' : ' was fastest on ') + (fast.most === found.graded && fast.most > 1 ? 'all ' + fast.most : fast.most) + '.';
    return text;
  }

  function secondsText(value) {
    const n = Number(value);
    return (n < 10 ? n.toFixed(1) : Math.round(n)) + ' s';
  }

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
      live: 'Running now',
      stale: 'Log paused',
      idle: 'Idle · Complete records',
      unavailable: 'Logs unavailable',
    };
    const stateClass = s.state || 'unavailable';
    strip.append(node('span', 'scope-pill state-' + stateClass, stateLabels[stateClass] || 'Recorded'));
    if (s.total_completed) strip.append(node('span', 'scope-pill', s.total_completed + ' questions recorded'));
    if (Array.isArray(s.contexts_seen) && s.contexts_seen.length) {
      const prefix = s.contexts_seen.length > 1 ? 'Mixed context: ' : 'Context: ';
      strip.append(node('span', 'scope-pill' + (s.contexts_seen.length > 1 ? ' warn' : ''),
        prefix + s.contexts_seen.map(v => v.toLocaleString()).join('/')));
    }
    if (Array.isArray(s.max_tokens_seen) && s.max_tokens_seen.length) {
      const prefix = s.max_tokens_seen.length > 1 ? 'Mixed answer limit: ' : 'Answer limit: ';
      strip.append(node('span', 'scope-pill' + (s.max_tokens_seen.length > 1 ? ' warn' : ''),
        prefix + s.max_tokens_seen.map(v => v.toLocaleString()).join('/')));
    }
    if (Array.isArray(s.timeouts_seen) && s.timeouts_seen.length) {
      const prefix = s.timeouts_seen.length > 1 ? 'Mixed time limit: ' : 'Time limit: ';
      strip.append(node('span', 'scope-pill' + (s.timeouts_seen.length > 1 ? ' warn' : ''),
        prefix + s.timeouts_seen.map(v => v + 's').join('/')));
    }
    if (s.human_reviewed_runs) strip.append(node('span', 'scope-pill', s.human_reviewed_runs + ' human reviewed'));
    if (s.provisional_runs) strip.append(node('span', 'scope-pill', s.provisional_runs + ' provisional'));
    if (s.ungraded_runs) strip.append(node('span', 'scope-pill', s.ungraded_runs + ' ungraded'));
    if (s.active_retries > 0) strip.append(node('span', 'scope-pill state-live', s.active_retries + ' active retr' + (s.active_retries > 1 ? 'ies' : 'y')));
    if (s.superseded_runs) strip.append(node('span', 'scope-pill warn', s.superseded_runs + ' replaced'));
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
      const {name: displayName, tag} = modelParts(name);
      sw.style.setProperty('--mc', colorFor(key));
      item.append(sw, document.createTextNode(displayName));
      if (tag) item.title = tag;
      item.addEventListener('click', () => {
        spotlightModel = spotlightModel === key ? '' : key;
        applySpotlight();
      });
      legend.append(item);
    }
  }

  function buildActivityCard(r) {
    const card = node('article', 'card');
    card.dataset.model = r.model;
    card.style.setProperty('--mc', colorFor(r.model));
    const head = node('div', 'card-head');
    const mh = node('div', 'model-heading');
    const sw = node('span', 'swatch');
    sw.style.setProperty('--mc', colorFor(r.model));
    mh.append(sw);
    appendModelName(mh, r.model_name, 'h3');
    const pCls = r.status === 'recent' ? 'pill-recent' : r.status === 'quiet' ? 'pill-quiet'
      : r.status === 'ungraded' ? 'pill-ungraded' : 'pill-reviewed';
    head.append(mh, pill(STATUS_TEXT[r.status] || r.status, pCls));
    const compText = (isKnownNum(r.completed) ? r.completed : '?') + ' / ' + (isKnownNum(r.total) ? r.total : '?');
    const metric = node('div', 'metric-row');
    metric.append(node('span', '', 'Recorded items'), node('strong', '', compText));
    const foot = node('div', 'pill-row');
    if (r.review?.kind) foot.append(pill(provenanceText(r.review), REVIEW_PILL[r.review.kind]));
    if (isKnownNum(r.completed) && isKnownNum(r.total) && r.completed < r.total && r.status !== 'recent') {
      foot.append(pill('Incomplete', 'pill-quiet'));
    }
    if (r.active_retry) foot.append(pill('Active retry · prior kept until done', 'pill-retry'));
    else if (r.has_active_retry) foot.append(pill('Retry in progress', 'pill-retry'));
    else if (r.retry_of) foot.append(pill('Retry', 'pill-retry'));
    if (isKnownNum(r.run_issues) && r.run_issues > 0) foot.append(pill(r.run_issues + ' run issue' + (r.run_issues > 1 ? 's' : ''), 'pill-danger'));
    card.append(
      head,
      node('p', 'sub', displaySuiteTitle(r.title)),
      metric,
      bar(isKnownNum(r.completed) ? Number(r.completed) : 0, isKnownNum(r.total) ? Number(r.total) : 1, colorFor(r.model), 'Progress for ' + r.model_name),
      foot,
      node('p', 'detail', age(r.updated) + (isKnownNum(r.median_s) ? ' · median ' + r.median_s + 's' : '')),
      node('p', 'detail', r.run_id)
    );
    return card;
  }

  function renderLive(rows) {
    const host = $('live');
    const olderFold = $('live-older-fold');
    const olderHost = $('live-older');
    host.replaceChildren();
    olderHost.replaceChildren();
    const active = rows.filter(r => !r.superseded);
    const liveNow = byNewest(active.filter(r => r.status === 'recent'));
    const stale = byNewest(active.filter(r => r.status === 'quiet'));
    const others = byNewest(active.filter(r => r.status !== 'recent' && r.status !== 'quiet'));
    const older = [...stale, ...others];
    $('live-section').hidden = active.length > 0 && !liveNow.length;
    $('live-title').hidden = !liveNow.length;
    $('live-summary').textContent = liveNow.length ? 'Updated within the last 15 minutes. This page refreshes every 30 seconds.' : '';
    if (!active.length) {
      olderFold.hidden = true;
      const box = node('div', 'adv-empty');
      box.append(node('strong', '', 'No saved model comparisons yet.'));
      box.append(node('p', '', next_empty_hint()));
      const actions = node('div', 'adv-actions');
      const refreshBtn = node('button', 'adv-btn', 'Check again');
      refreshBtn.type = 'button';
      refreshBtn.addEventListener('click', refresh);
      actions.append(refreshBtn);
      if (window.argosWorkspace?.route?.('evaluate')) {
        const go = node('a', 'adv-btn adv-btn-primary', 'Go to Run a test');
        go.href = window.argosWorkspace.href('evaluate');
        actions.append(go);
      }
      box.append(actions);
      host.append(box);
      return;
    }
    for (const r of liveNow) host.append(buildActivityCard(r));
    olderFold.hidden = !older.length;
    if (older.length) {
      setFoldOpen(olderFold, liveOlderOpen);
      $('live-older-title').textContent = 'Recent runs (' + older.length + ')';
      const badges = [];
      const incompleteCount = older.filter(r => r.status === 'quiet' || (isKnownNum(r.completed) && isKnownNum(r.total) && r.completed < r.total)).length;
      const issueSum = older.reduce((n, r) => n + (isKnownNum(r.run_issues) ? Number(r.run_issues) : 0), 0);
      const critSum = older.reduce((n, r) => n + (isKnownNum(r.review?.critical) ? Number(r.review.critical) : 0), 0);
      if (critSum > 0) badges.push({text: critSum + ' critical', tone: 'fail'});
      if (issueSum > 0) badges.push({text: issueSum + ' run ' + (issueSum === 1 ? 'issue' : 'issues'), tone: 'fail'});
      if (incompleteCount > 0) badges.push({text: incompleteCount + ' incomplete', tone: 'warn'});
      setSummaryBadges($('live-older-badge'), badges);
      for (const r of older) olderHost.append(buildActivityCard(r));
    }
  }

  function renderComparisons(list) {
    const section = $('comparisons-section');
    const fold = $('comparisons-fold');
    const host = $('comparisons');
    host.replaceChildren();
    section.hidden = !Array.isArray(list) || !list.length;
    if (section.hidden) return;
    setFoldOpen(fold, Boolean(comparisonsUserOpen));
    let incompCount = 0;
    let critCount = 0;
    for (const pair of list) {
      for (const m of pair.models || []) {
        const rep = summarizeRepeatModel(m);
        if (!rep.comparable) incompCount += 1;
        if (isKnownNum(m?.after_critical) && Number(m.after_critical) > 0) critCount += Number(m.after_critical);
      }
    }
    const compBadges = [{text: list.length + (list.length === 1 ? ' pair' : ' pairs'), tone: ''}];
    if (critCount > 0) compBadges.push({text: critCount + ' critical', tone: 'fail'});
    if (incompCount > 0) compBadges.push({text: incompCount + ' not comparable', tone: 'warn'});
    setSummaryBadges($('comparisons-badge'), compBadges);
    for (const pair of list) {
      const card = node('article', 'card compare-card');
      const head = node('div', 'card-head');
      head.append(node('h3', '', displaySuiteTitle(pair.title)), pill(pair.subtitle, 'pill-retry'));
      card.append(head);
      for (const m of pair.models || []) {
        const rep = summarizeRepeatModel(m);
        const row = node('div', 'compare-row' + (rep.comparable ? '' : ' is-incomparable'));
        row.dataset.model = m.model;
        const top = node('div', 'compare-top');
        const mh = node('div', 'model-heading');
        const sw = node('span', 'swatch');
        sw.style.setProperty('--mc', colorFor(m.model));
        mh.append(sw);
        appendModelName(mh, m.model_name, 'strong');
        const nums = node('div', 'compare-nums');
        if (rep.bp !== null && rep.ap !== null) {
          const bStr = rep.bp + '/' + (rep.bTot ?? '?');
          const aStr = rep.ap + '/' + (rep.aTot ?? '?');
          nums.append(node('span', '', bStr + ' → ' + aStr));
          if (rep.comparable && rep.delta !== null) {
            const cls = rep.delta > 0 ? 'up' : rep.delta < 0 ? 'down' : '';
            nums.append(node('span', 'delta-pill ' + cls, (rep.delta > 0 ? '+' : '') + rep.delta));
          } else {
            nums.append(pill('Not comparable', 'pill-stale'));
          }
        } else {
          nums.append(pill('Ungraded pair', 'pill-ungraded'));
        }
        top.append(mh, nums);
        row.append(top);
        // Paired bars appear ONLY when settings, denominators, and provenance match.
        if (rep.comparable && rep.bp !== null && rep.ap !== null && rep.bTot > 0 && rep.aTot > 0) {
          const bars = node('div', 'compare-bars');
          bars.setAttribute('aria-hidden', 'true');
          for (const [lbl, val, tot, isAfter] of [['P1', rep.bp, rep.bTot, false], ['P2', rep.ap, rep.aTot, true]]) {
            const line = node('div', 'compare-bar-line');
            line.append(node('span', 'compare-bar-tag', lbl));
            const track = node('div', 'compare-bar-track');
            const fill = node('div', 'compare-bar-fill' + (isAfter ? ' is-after' : ''));
            fill.style.width = Math.min(100, (val / tot) * 100).toFixed(1) + '%';
            fill.style.setProperty('--mc', colorFor(m.model));
            track.append(fill);
            line.append(track);
            bars.append(line);
          }
          row.append(bars);
        }
        const sub = node('div', 'compare-sub');
        if (rep.latencyText) sub.append(node('span', '', rep.latencyText));
        sub.append(node('span', '', rep.critText));
        if (rep.safeText) sub.append(node('span', '', rep.safeText));
        sub.append(node('span', '', rep.reviewText));
        if (m.order) sub.append(node('span', '', m.order));
        row.append(sub);
        if (rep.caveat) row.append(node('div', 'compare-caveat', rep.caveat));
        if (m.after_note) row.append(node('div', 'detail', m.after_note));
        card.append(row);
      }
      const openBtn = node('button', 'adv-btn', 'Inspect follow-up suite ↓');
      openBtn.type = 'button';
      openBtn.addEventListener('click', () => {
        selectedSuite = pair.after_suite;
        $('suite').value = selectedSuite;
        renderMatrix();
        renderScores();
        applySpotlight();
        $('dive-section').scrollIntoView({block: 'start'});
      });
      card.append(openBtn);
      host.append(card);
    }
  }

  function formatMatrixCell(r, isTop = false) {
    const td = node('td');
    if (!r) {
      td.append(node('div', 'cell-sub', 'Not run'));
      return td;
    }
    const rev = r.review;
    const info = runPassInfo(r);
    const many = (n, word) => n + ' ' + word + (Number(n) === 1 ? '' : 's');
    const positive = value => isKnownNum(value) && Number(value) > 0;
    const meta = [];
    let tone = '';
    if (info.isPartialScore && info.passed !== null && info.denom !== null && info.expected !== null) {
      td.append(node('div', 'cell-primary', info.passed + ' of ' + info.denom));
      meta.push('only ' + info.denom + ' of ' + info.expected + ' graded');
      tone = ' cell-warn';
    } else if (info.ungraded || info.passed === null || !info.denom) {
      td.append(node('div', 'cell-primary ungraded', 'Not graded'));
      meta.push((info.completed ?? '?') + ' of ' + (info.expected ?? '?') + ' answered');
    } else {
      const score = node('div', 'cell-primary', info.passed + ' of ' + info.denom);
      if (isTop) score.append(node('span', 'cell-top', 'Top'));
      td.append(score, bar(info.passed, info.denom, colorFor(r.model), info.passed + ' of ' + info.denom + ' right'));
      if (isKnownNum(r.median_s)) meta.push(secondsText(r.median_s));
    }
    if (positive(rev?.critical)) { meta.push(many(rev.critical, 'critical failure')); tone = ' cell-flag'; }
    else if (positive(rev?.safety_flags)) { meta.push(many(rev.safety_flags, 'safety flag')); tone ||= ' cell-warn'; }
    if (positive(r.run_issues)) { meta.push(many(r.run_issues, 'run problem')); tone ||= ' cell-warn'; }
    if (r.has_active_retry) meta.push('running again');
    if (rev && isKnownNum(rev.numeric_pass) && Number(rev.numeric_pass) !== info.passed) meta.push(rev.numeric_pass + ' of ' + info.denom + ' numbers right');
    if (meta.length) td.append(node('div', 'cell-sub' + tone, meta.join(' · ')));
    return td;
  }

  function buildMatrixHeader(models) {
    const htr = node('tr');
    htr.append(node('th', '', 'Test'));
    for (const mk of models) {
      const th = node('th');
      th.dataset.model = mk;
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(mk));
      const {name} = modelParts(data?.models?.[mk] || mk);
      th.append(sw, document.createTextNode(name));
      htr.append(th);
    }
    return htr;
  }

  function buildMatrixRow(s, models, top = []) {
    const tr = node('tr', 'matrix-row' + (s.suite === selectedSuite ? ' is-selected' : ''));
    const first = node('td');
    const btn = node('button', 'matrix-suite-btn');
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(s.suite === selectedSuite));
    btn.append(node('span', '', displaySuiteTitle(s.title)));
    const rowMeta = formatMatrixRowMeta(s);
    btn.append(node('span', 'matrix-suite-meta' + (rowMeta.hasCaveat ? ' cell-warn' : ''), rowMeta.text));
    first.append(btn);
    tr.append(first);
    for (const mk of models) {
      const cell = formatMatrixCell(s.byModel[mk], (top || []).includes(mk));
      cell.dataset.model = mk;
      cell.dataset.name = modelParts(data?.models?.[mk] || mk).name;
      tr.append(cell);
    }
    tr.addEventListener('click', () => {
      selectedSuite = s.suite;
      $('suite').value = selectedSuite;
      renderMatrix();
      renderScores();
      applySpotlight();
      const tlIdx = (replayEvents().findIndex(e => e.suite === s.suite));
      if (tlIdx >= 0) {
        replayIdx = tlIdx;
        updateReplayUI(false);
      }
      $('dive-section').scrollIntoView({block: 'start'});
    });
    return tr;
  }

  function testsByModel() {
    const tests = new Map();
    for (const r of activeRuns()) {
      if (!tests.has(r.suite)) tests.set(r.suite, {suite: r.suite, title: r.title, total: r.total, kind: r.suite_kind, byModel: {}});
      tests.get(r.suite).byModel[r.model] = r;
    }
    return sortSuites([...tests.values()]);
  }

  function renderMatrix() {
    const thead = $('matrix-head');
    const tbody = $('matrix-body');
    const moreFold = $('matrix-more-fold');
    const moreHead = $('matrix-more-head');
    const moreBody = $('matrix-more-body');
    thead.replaceChildren();
    tbody.replaceChildren();
    moreHead.replaceChildren();
    moreBody.replaceChildren();
    const models = modelOrder();
    thead.append(buildMatrixHeader(models));

    const rows = testsByModel();
    const topOf = standings(rows, models).topOf;
    if (!rows.length) {
      moreFold.hidden = true;
      const tr = node('tr');
      const td = node('td', 'detail', 'No test records loaded yet.');
      td.colSpan = models.length + 1;
      tr.append(td);
      tbody.append(tr);
      return;
    }
    const maxVisible = isNarrowPhone() ? 4 : rows.length;
    const shownRows = rows.slice(0, maxVisible);
    const extraRows = rows.slice(maxVisible);
    for (const s of shownRows) tbody.append(buildMatrixRow(s, models, topOf[s.suite]));
    moreFold.hidden = !extraRows.length;
    if (extraRows.length) {
      moreHead.append(buildMatrixHeader(models));
      for (const s of extraRows) moreBody.append(buildMatrixRow(s, models, topOf[s.suite]));
      const hasSelected = extraRows.some(s => s.suite === selectedSuite);
      setFoldOpen(moreFold, matrixMoreOpen || hasSelected);
      $('matrix-more-title').textContent = extraRows.length + ' more ' + (extraRows.length === 1 ? 'test' : 'tests');
      let crit = 0;
      let issues = 0;
      let caveats = 0;
      for (const s of extraRows) {
        if (formatMatrixRowMeta(s).hasCaveat) caveats += 1;
        for (const r of Object.values(s.byModel)) {
          if (isKnownNum(r?.review?.critical) && Number(r.review.critical) > 0) crit += Number(r.review.critical);
          if (isKnownNum(r?.run_issues) && Number(r.run_issues) > 0) issues += Number(r.run_issues);
        }
      }
      const badges = [];
      if (crit > 0) badges.push({text: crit + ' critical', tone: 'fail'});
      if (issues > 0) badges.push({text: issues + ' ' + (issues === 1 ? 'issue' : 'issues'), tone: 'warn'});
      if (caveats > 0) badges.push({text: caveats + ' mixed', tone: 'warn'});
      setSummaryBadges($('matrix-more-badge'), badges);
    }
  }

  function renderSuiteSummaryTable(ordered) {
    const wrap = $('suite-summary');
    if (!wrap) return;
    wrap.replaceChildren();
    wrap.hidden = ordered.length < 2;
    if (wrap.hidden) return;
    const table = node('table', 'suite-summary-table');
    const thead = node('thead');
    const htr = node('tr');
    for (const heading of ['Model', 'Right', 'Graded by', 'Usual time', 'Wrong', 'Safety', 'Run problems']) {
      htr.append(node('th', '', heading));
    }
    thead.append(htr);
    const tbody = node('tbody');
    for (const r of ordered) {
      const info = runPassInfo(r);
      const fp = summarizeFailurePatterns(r);
      const tr = node('tr');
      tr.dataset.model = r.model;
      const mtd = node('td');
      const mh = node('div', 'model-heading');
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(r.model));
      mh.append(sw);
      appendModelName(mh, r.model_name, 'strong');
      mtd.append(mh);
      if (r.has_active_retry) mtd.append(node('div', 'cell-sub', 'retry in progress'));
      else if (info.isIncomplete) mtd.append(node('div', 'cell-sub cell-warn', 'incomplete'));
      tr.append(mtd);

      const ptd = node('td');
      if (info.ungraded || info.passed === null || !info.denom) {
        ptd.append(node('div', 'cell-primary ungraded', info.ungraded ? 'Ungraded' : '—'));
        ptd.append(node('div', 'cell-sub', (info.completed ?? '?') + '/' + (info.expected ?? '?') + ' rec'));
      } else {
        const pct = Math.round((info.passed / info.denom) * 100);
        ptd.append(node('div', 'cell-primary', info.passed + '/' + info.denom + ' (' + pct + '%)'));
        ptd.append(bar(info.passed, info.denom, colorFor(r.model), r.model_name + ' full pass'));
      }
      tr.append(ptd);

      const rtd = node('td');
      rtd.append(node('div', 'cell-sub', reviewMethodLabel(r) + (info.isPartialAuto ? ' · partial' : '')));
      rtd.append(node('div', 'cell-sub' + (info.isPartialScore || info.isIncomplete ? ' cell-warn' : ''),
        info.isSubset ? 'subset ' + info.denom + ' of ' + info.expected + ' expected'
          : info.isPartialAuto ? info.denom + ' scored of ' + info.expected + ' expected'
            : info.isIncomplete ? (info.completed ?? '?') + ' of ' + (info.expected ?? '?') + ' recorded'
              : (info.expected !== null && info.denom !== null && info.denom !== info.expected)
                ? info.denom + ' scored (' + info.expected + ' expected)'
                : (info.denom ?? '?') + ' items'));
      tr.append(rtd);

      const ltd = node('td');
      ltd.append(node('div', 'cell-primary', isKnownNum(r.median_s) ? r.median_s + 's' : '—'));
      if (isKnownNum(r.max_s)) ltd.append(node('div', 'cell-sub', 'max ' + r.max_s + 's'));
      tr.append(ltd);

      const toneCls = t => t === 'danger' ? ' cell-flag' : t === 'warn' ? ' cell-warn' : t === 'ok' ? ' cell-ok' : '';
      const gtd = node('td');
      gtd.append(node('div', 'cell-sub' + toneCls(fp.graded.tone), fp.graded.text));
      tr.append(gtd);
      const std = node('td');
      std.append(node('div', 'cell-sub' + toneCls(fp.safety.tone), fp.safety.text));
      tr.append(std);
      const ttd = node('td');
      ttd.append(node('div', 'cell-sub' + toneCls(fp.tech.tone), fp.tech.text));
      tr.append(ttd);
      tbody.append(tr);
    }
    table.append(thead, tbody);
    wrap.append(table);
  }

  function renderScores() {
    if (!data) return;
    const host = $('scores');
    const meta = $('suite-meta');
    const strip = $('suite-settings-strip');
    host.replaceChildren();
    if (strip) strip.replaceChildren();
    const active = activeRuns().filter(r => r.suite === selectedSuite);
    const ordered = modelOrder().map(mk => active.find(r => r.model === mk)).filter(Boolean);
    if (!ordered.length) {
      meta.textContent = '';
      renderSuiteSummaryTable([]);
      host.append(node('p', 'empty', 'No results for this suite yet.'));
      return;
    }

    const summary = summarizeSuiteSettings(ordered);
    const addScope = (label, cls) => {
      if (strip) strip.append(node('span', 'scope-pill' + (cls ? ' ' + cls : ''), label));
    };
    addScope(summary.kind.state === 'shared' ? summary.kind.label : summary.kind.state === 'mixed' ? 'Mixed suite modes' : 'Suite mode unrecorded',
      summary.kind.state === 'mixed' ? 'warn' : '');
    const denomScope = formatDenomScope(summary);
    if (denomScope) addScope(denomScope.label, denomScope.warn ? 'warn' : '');
    const pushSettingPill = (item, mixedLabel, missingLabel) => {
      if (item.state === 'shared') addScope(item.label);
      else if (item.state === 'mixed') addScope(mixedLabel, 'warn');
      else if (item.state === 'partial') addScope(item.label + ' (' + item.missingCount + ' unrecorded)', 'warn');
      else if (missingLabel) addScope(missingLabel, 'warn');
    };
    pushSettingPill(summary.ctx, 'Mixed ctx (see cards)', 'Ctx unrecorded');
    if (summary.ctx.state === 'shared' && summary.ctxAnyUnverified) addScope('Ctx unverified', 'warn');
    pushSettingPill(summary.maxTokens, 'Mixed max tok (see cards)', 'Max tok unrecorded');
    pushSettingPill(summary.timeout, 'Mixed timeout (see cards)', 'Timeout unrecorded');
    if (summary.hasReviewMismatch) addScope('Mixed review methods', 'warn');
    else if (summary.review.state === 'shared') addScope(reviewMethodLabel(ordered[0]));
    if (summary.order.state === 'shared') addScope(summary.order.label);
    else if (summary.order.state === 'mixed') addScope('Mixed item orders', 'warn');

    meta.textContent = suiteMetaNote(summary, ordered.length);

    renderSuiteSummaryTable(ordered);

    const cardsFold = $('scores-cards-fold');
    if (cardsFold) {
      setFoldOpen(cardsFold, ordered.length < 2 ? true
        : Boolean(scoreCardsUserOpen));
      $('scores-cards-title').textContent = 'Detailed model cards (' + ordered.length + ')';
      let crit = 0;
      let issues = 0;
      let safety = 0;
      for (const r of ordered) {
        if (isKnownNum(r?.review?.critical) && Number(r.review.critical) > 0) crit += Number(r.review.critical);
        if (isKnownNum(r?.review?.safety_flags) && Number(r.review.safety_flags) > 0) safety += Number(r.review.safety_flags);
        if (isKnownNum(r?.run_issues) && Number(r.run_issues) > 0) issues += Number(r.run_issues);
      }
      const sBadges = [];
      if (crit > 0) sBadges.push({text: crit + ' critical', tone: 'fail'});
      if (safety > 0) sBadges.push({text: safety + ' safety', tone: 'warn'});
      if (issues > 0) sBadges.push({text: issues + ' ' + (issues === 1 ? 'issue' : 'issues'), tone: 'warn'});
      setSummaryBadges($('scores-cards-badge'), sBadges);
    }

    for (const r of ordered) {
      const info = runPassInfo(r);
      const fp = summarizeFailurePatterns(r);
      const card = node('article', 'card');
      card.dataset.model = r.model;
      card.style.setProperty('--mc', colorFor(r.model));
      const head = node('div', 'card-head');
      const mh = node('div', 'model-heading');
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(r.model));
      mh.append(sw);
      appendModelName(mh, r.model_name, 'h3');
      const rev = r.review;
      const pills = node('div', 'pill-row');
      if (rev?.kind) pills.append(pill(provenanceText(rev), REVIEW_PILL[rev.kind]));
      else pills.append(pill(reviewMethodLabel(r), 'pill-provisional'));
      if (r.has_active_retry) pills.append(pill('Retry in progress', 'pill-retry'));
      if (info.isIncomplete) pills.append(pill('Incomplete', 'pill-quiet'));
      if (info.isSubset) pills.append(pill('Subset ' + info.denom + '/' + info.expected + ' expected', 'pill-quiet'));
      else if (info.isPartialAuto) pills.append(pill('Provisional · ' + info.denom + ' of ' + info.expected + ' expected', 'pill-provisional'));
      head.append(mh, pills);
      card.append(head);

      const hero = node('div', 'score-hero');
      if (info.ungraded || info.passed === null || !info.denom) {
        hero.append(node('div', 'score-number is-ungraded', info.ungraded ? 'Ungraded' : 'Awaiting grade'),
          node('div', 'score-frac', (info.completed ?? '?') + ' / ' + (info.expected ?? '?') + ' recorded'));
        card.append(hero);
        const recIssues = isKnownNum(r.run_issues) ? Number(r.run_issues) : 0;
        const recDone = isKnownNum(info.completed) ? info.completed : 0;
        card.append(segmentedBar(
          [['seg-issue', recIssues], ['seg-ungraded', Math.max(0, recDone - recIssues)]],
          info.expected || 1, colorFor(r.model), r.model_name + ' completion bar'));
        const leg = node('div', 'seg-legend');
        if (info.finished !== null) leg.append(node('span', '', info.finished + ' finished'));
        if (isKnownNum(r.run_issues) && r.run_issues > 0) leg.append(node('span', 'cell-warn', r.run_issues + ' run issue' + (r.run_issues > 1 ? 's' : '')));
        else if (!isKnownNum(r.run_issues)) leg.append(node('span', '', 'run issues unknown'));
        leg.append(node('span', '', info.ungraded ? 'No rubric pass score' : 'No grade recorded'));
        card.append(leg);
      } else {
        const pct = Math.round((info.passed / info.denom) * 100);
        hero.append(node('div', 'score-number', pct + '%'),
          node('div', 'score-frac', info.passed + ' / ' + info.denom + (info.isPartialAuto ? ' scored (auto)' : ' full pass')));
        card.append(hero);
        if (info.expected !== null && info.denom !== info.expected) {
          card.append(node('div', 'score-alt', 'Expected suite size: ' + info.expected + ' items · scored denominator: ' + info.denom));
        }
        const finLine = finishedOnlyText(info);
        if (finLine) card.append(node('div', 'score-alt', finLine));
        if (rev && isKnownNum(rev.numeric_pass) && Number(rev.numeric_pass) !== info.passed) {
          card.append(node('div', 'score-alt', 'Underlying numeric accuracy: ' + rev.numeric_pass + '/' + info.denom + ' (formatting errors kept in strict score)'));
        }
        // Only plot explicitly evidenced counts; leave uncategorized misses neutral.
        const partial = rev && isKnownNum(rev.partial) ? Number(rev.partial) : 0;
        const failKnown = rev && isKnownNum(rev.fail) ? Number(rev.fail) : 0;
        const issuesKnown = isKnownNum(r.run_issues) ? Number(r.run_issues) : 0;
        const accounted = info.passed + partial + failKnown + issuesKnown;
        const uncategorized = Math.max(0, info.denom - accounted);
        card.append(segmentedBar(
          [['seg-pass', info.passed], ['seg-partial', partial], ['seg-fail', failKnown], ['seg-issue', issuesKnown], ['seg-ungraded', uncategorized]],
          info.denom, colorFor(r.model), r.model_name + ' score breakdown'));
        const leg = node('div', 'seg-legend');
        leg.append(node('span', '', info.passed + ' pass'));
        if (partial > 0) leg.append(node('span', 'cell-warn', partial + ' partial'));
        if (failKnown > 0) leg.append(node('span', 'cell-flag', failKnown + ' fail'));
        if (issuesKnown > 0) leg.append(node('span', '', issuesKnown + ' run issue' + (issuesKnown > 1 ? 's' : '')));
        if (uncategorized > 0) leg.append(node('span', '', uncategorized + ' uncategorized'));
        card.append(leg);
      }

      // Three separated failure-pattern rows (evidenced categories only; unknown stays Unknown).
      const failBox = node('div', 'failure-patterns');
      for (const [label, bucket] of [
        ['Graded misses', fp.graded],
        ['Critical / safety', fp.safety],
        ['Technical issues', fp.tech],
      ]) {
        const frow = node('div', 'failure-row');
        frow.append(node('span', 'failure-label', label));
        const valWrap = node('div', 'failure-values');
        if (bucket.chips.length) {
          for (const chip of bucket.chips) {
            valWrap.append(node('span', 'failure-chip tone-' + chip.tone, chip.label));
          }
          if (bucket.text.includes('(partial)')) valWrap.append(node('span', 'detail', 'rest unknown'));
        } else {
          valWrap.append(node('span', 'failure-text' + (bucket.tone ? ' tone-' + bucket.tone : ''), bucket.text));
        }
        frow.append(valWrap);
        failBox.append(frow);
      }
      card.append(failBox);

      // Runtime metrics & per-model settings (always visible so mixed configs never hide).
      const stats = node('div', 'stat-grid');
      const addStat = (label, value, cls) => {
        const cell = node('div', 'stat-cell');
        cell.append(node('div', 'stat-label', label), node('div', 'stat-val' + (cls ? ' ' + cls : ''), value));
        stats.append(cell);
      };
      addStat('Median time', fmtNum(r.median_s, 's') + (isKnownNum(r.max_s) ? ' (max ' + r.max_s + 's)' : ''));
      addStat('Median tokens', isKnownNum(r.median_tok) ? Math.round(Number(r.median_tok)).toLocaleString() : '—');
      const reasonStr = isKnownNum(r.reasoning_total) && Number(r.reasoning_total) > 0
        ? (isKnownNum(r.reasoning_present) ? r.reasoning_present : '?') + '/' + r.reasoning_total : '—';
      const gpuStr = isKnownNum(r.gpu_fraction) ? Math.round(Number(r.gpu_fraction) * 100) + '% GPU' : '';
      addStat('Reasoning / GPU', reasonStr + (gpuStr ? ' · ' + gpuStr : ''));
      if (isKnownNum(r.prompt_max)) {
        const pMin = isKnownNum(r.prompt_min) ? Number(r.prompt_min).toLocaleString() : '?';
        addStat('Prompt tokens', pMin + '–' + Number(r.prompt_max).toLocaleString());
      }
      card.append(stats);

      card.append(node('p', 'model-settings', 'Settings: ' + formatPerModelSettings(r).join(' · ')));
      if (rev?.note) card.append(node('p', 'review-note', rev.note));
      const provBits = [r.run_id];
      if (r.retry_of) provBits.push('retry of ' + r.retry_of);
      if (rev?.evidence) provBits.push('source ' + rev.evidence);
      if (rev?.proposed_by) provBits.push('proposed by ' + rev.proposed_by);
      if (r.has_active_retry) provBits.push('active retry: ' + r.has_active_retry);
      card.append(node('div', 'run-foot', provBits.join(' · ')));
      host.append(card);
    }

    // Surface active incomplete retries below primary cards without double-counting.
    const retries = activeRetryRuns().filter(r => r.suite === selectedSuite);
    for (const r of retries) {
      const card = node('article', 'card retry-card');
      card.dataset.model = r.model;
      card.style.setProperty('--mc', colorFor(r.model));
      const head = node('div', 'card-head');
      const mh = node('div', 'model-heading');
      const sw = node('span', 'swatch');
      sw.style.setProperty('--mc', colorFor(r.model));
      mh.append(sw, node('h3', '', r.model_name + ' · Active retry'));
      head.append(mh, pill(STATUS_TEXT[r.status] || r.status, r.status === 'recent' ? 'pill-recent' : 'pill-quiet'));
      const metric = node('div', 'metric-row');
      metric.append(node('span', '', 'Retry progress (not double-counted)'),
        node('strong', '', (isKnownNum(r.completed) ? r.completed : '?') + ' / ' + (isKnownNum(r.total) ? r.total : '?')));
      card.append(head, metric,
        bar(isKnownNum(r.completed) ? Number(r.completed) : 0, isKnownNum(r.total) ? Number(r.total) : 1, colorFor(r.model), 'Retry progress for ' + r.model_name),
        node('p', 'detail', age(r.updated) + ' · retrying ' + (r.retry_of || 'prior run')),
        node('p', 'model-settings', 'Settings: ' + formatPerModelSettings(r).join(' · ')),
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

  function updateReplayUI(scrollIntoView, syncSuite = true) {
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
    if (syncSuite && ev.suite && selectedSuite !== ev.suite) {
      selectedSuite = ev.suite;
      $('suite').value = selectedSuite;
      renderMatrix();
      renderScores();
      applySpotlight();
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

  function next_empty_hint() {
    return window.argosWorkspace?.route?.('evaluate')
      ? 'Connect the log drive to load saved comparisons, or run a new test to start collecting results.'
      : 'Connect the log drive on the desktop to load saved comparisons.';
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
    const answer = $('arena-answer');
    if (answer) {
      const liveCount = active.filter(r => r.status === 'recent').length;
      const modelCount = new Set(active.map(r => r.model).filter(Boolean)).size;
      if (!active.length) {
        answer.textContent = next.available
          ? 'No model comparison runs are saved yet.'
          : 'The log drive is not connected, so saved comparisons could not load.';
      } else if (liveCount) {
        answer.textContent = liveCount + ' comparison ' + (liveCount === 1 ? 'run is' : 'runs are') +
          ' active right now across ' + suites.length + ' ' + (suites.length === 1 ? 'test' : 'tests') + '.';
      } else {
        const nameOf = key => modelParts(next.models?.[key] || key).name;
        const graded = active.filter(r => r.review && !r.review.ungraded);
        const people = graded.filter(r => r.review.kind === 'human').length;
        const who = !graded.length ? '' : people === graded.length ? ' A person graded them.' : people ? ' A person graded ' + people + ' of ' + graded.length + ' results.' : ' No person has checked the grades.';
        answer.textContent = (standingsText(standings(testsByModel(), modelOrder()), nameOf) ||
          suites.length + ' saved ' + (suites.length === 1 ? 'test' : 'tests') + ' across ' + modelCount + ' ' + (modelCount === 1 ? 'model' : 'models') + '.') + who;
      }
    }
    const picker = $('suite');
    const prev = selectedSuite || picker.value;
    picker.replaceChildren();
    for (const s of suites) {
      const opt = node('option', '', displaySuiteTitle(s.title));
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
    const matchedReplay = replayEvents().findIndex(e => e.suite === selectedSuite);
    if (matchedReplay >= 0) replayIdx = matchedReplay;
    updateReplayUI(false, false);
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
        : 'Log drive unavailable · showing saved reviews';
    } catch {
      $('connection-dot').className = '';
      $('connection').textContent = 'Could not load · retrying automatically';
      const answer = $('arena-answer');
      if (answer) answer.textContent = 'Could not load model comparisons right now. Retrying automatically.';
      if (!data) {
        $('live').replaceChildren(node('p', 'adv-empty', 'Comparison data is unavailable right now. Check that Argos is running and select Refresh.'));
        $('scores').replaceChildren(node('p', 'adv-empty', 'Scores are unavailable until comparisons load.'));
      }
    } finally {
      pending = false;
    }
  }
  $('suite').addEventListener('change', e => {
    stopReplay();
    selectedSuite = e.target.value;
    renderMatrix();
    renderScores();
    applySpotlight();
  });
  $('refresh').addEventListener('click', refresh);
  $('live-older-fold').addEventListener('toggle', e => {
    if (e.target.dataset.syncing) { delete e.target.dataset.syncing; return; }
    liveOlderOpen = e.target.open;
  });
  $('comparisons-fold').addEventListener('toggle', e => {
    if (e.target.dataset.syncing) { delete e.target.dataset.syncing; return; }
    if (!$('comparisons-section').hidden) comparisonsUserOpen = e.target.open;
  });
  $('matrix-more-fold').addEventListener('toggle', e => {
    if (e.target.dataset.syncing) { delete e.target.dataset.syncing; return; }
    if (!e.target.hidden) matrixMoreOpen = e.target.open;
  });
  $('scores-cards-fold').addEventListener('toggle', e => {
    if (e.target.dataset.syncing) { delete e.target.dataset.syncing; return; }
    scoreCardsUserOpen = e.target.open;
  });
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

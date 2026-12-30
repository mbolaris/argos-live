'use strict';
const phone = document.body.hasAttribute('data-watch-only');
const token = phone ? '' : (new URLSearchParams(location.search).get('token') || '');
const history = [];
const safe = (value, limit = 256) => typeof value === 'string' ? value.replace(/[<>]/g, '').slice(0, limit) : '';
const safeId = (value, limit = 64, allowSpaces = false) => {
  if (typeof value !== 'string') return '';
  const cleaned = value.replace(/\s+/g, ' ').trim();
  if (!cleaned || cleaned.length > limit) return '';
  const pattern = allowSpaces ? /^[A-Za-z0-9_.:/\- ]+$/ : /^[A-Za-z0-9_.:/\-]+$/;
  if (!pattern.test(cleaned)) return '';
  if (allowSpaces && cleaned.split(' ').length > 3) return '';
  return cleaned;
};
const isCount = value => Number.isInteger(value) && value >= 0;
const fmtBytes = value => Number.isFinite(value) && value >= 0 ? `${(value / 1073741824).toFixed(1)} GiB` : '—';
const fmtTime = seconds => Number.isFinite(seconds) && seconds >= 0 ? `${Math.floor(seconds / 3600)}h ${Math.floor(seconds % 3600 / 60)}m` : '—';
const fmtElapsed = seconds => {
  if (!Number.isFinite(seconds) || seconds < 0) return '—';
  const hours = Math.floor(seconds / 3600), minutes = Math.floor(seconds % 3600 / 60);
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`
    : `${minutes}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
};
const byId = id => document.getElementById(id);

const clockScopes = {
  campaign: 'Full campaign clock (not this stage)',
  'auto-climb': 'Full session clock (not this stage)',
  lap: 'Full lap clock (not this stage)',
  queue: 'Full queue clock (not this stage)',
};

const blockedPhasePattern = /(?:^|[\s:_\-/])(paused?|waiting|wait|cancel(?:l?ing|l?ed)?|blocked|failed|recovery|stalled|stopp(?:ed|ing)|idle|held)(?:$|[\s:_\-/])/i;

function isSpeedActivity(activity) {
  const stage = typeof activity?.stage === 'string' ? activity.stage : '';
  return stage === 'speed' || stage.startsWith('speed:');
}

function progressUnit(activity) {
  return isSpeedActivity(activity) ? 'steps' : 'items';
}

function activityScopeKey(activity) {
  if (!activity || typeof activity !== 'object') return '';
  return [
    safe(activity.kind, 40),
    safe(activity.title, 160),
    safe(activity.stage, 120),
    safe(activity.model, 256),
    isCount(activity.total) ? activity.total : '',
  ].join('|');
}

function isBlockedPhase(activity) {
  const state = String(activity?.state || '');
  const stage = String(activity?.stage || '');
  return blockedPhasePattern.test(state) || blockedPhasePattern.test(stage);
}

function blockedReason(activity) {
  const text = `${activity?.state || ''} ${activity?.stage || ''}`.toLowerCase();
  if (/wait/.test(text)) return 'Waiting — pace will reset when active';
  if (/pause|held/.test(text)) return 'Paused — pace will reset when resumed';
  if (/cancel|stop/.test(text)) return 'Stopping — no estimate';
  return 'Paused — no estimate';
}

function formatApproxRange(lowSec, highSec) {
  if (!Number.isFinite(lowSec) || !Number.isFinite(highSec) || highSec <= 0) return null;
  if (highSec < 60) return 'Under ~1 min (est.)';
  const lowMin = Math.max(1, Math.floor(lowSec / 60));
  const highMin = Math.max(lowMin, Math.ceil(highSec / 60));
  if (lowMin === highMin) return `~${lowMin} min (est.)`;
  return `~${lowMin}–${highMin} min (est.)`;
}

// Conservative current-stage estimator. Never divides remote_monitor.py's full-workload
// elapsed_seconds by current-stage completed count.
function createEtaTracker() {
  return {
    scopeKey: '',
    samples: [],
    lastPollTs: 0,
    lastAdvanceTs: 0,
    lastElapsed: null,
    lastDone: null,
    stalled: false,
    hiddenStale: false,
  };
}

function resetEtaTracker(tracker) {
  tracker.scopeKey = '';
  tracker.samples = [];
  tracker.lastPollTs = 0;
  tracker.lastAdvanceTs = 0;
  tracker.lastElapsed = null;
  tracker.lastDone = null;
  tracker.stalled = false;
}

function markEtaHidden(tracker) {
  resetEtaTracker(tracker);
  tracker.hiddenStale = true;
}

function sampleMedianRate(samples) {
  const advances = [];
  for (let i = 1; i < samples.length; i++) {
    const dt = (samples[i].ts - samples[i - 1].ts) / 1000;
    const dd = samples[i].done - samples[i - 1].done;
    if (dt > 0 && dd > 0) advances.push(dt / dd);
  }
  if (!advances.length) return {advances, medianRate: null, minRate: null, maxRate: null};
  const sorted = [...advances].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const medianRate = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  return {advances, medianRate, minRate: sorted[0], maxRate: sorted[sorted.length - 1]};
}

function updateEtaTracker(tracker, activity, nowMs, {hasConflict = false, recovery = false, hiddenResume = false} = {}) {
  const clearWith = reason => {
    resetEtaTracker(tracker);
    tracker.hiddenStale = false;
    return {text: '—', note: reason};
  };
  const startFresh = (key, done, elapsed, note) => {
    tracker.scopeKey = key;
    tracker.samples = [{ts: nowMs, done}];
    tracker.lastPollTs = nowMs;
    tracker.lastAdvanceTs = nowMs;
    tracker.lastElapsed = elapsed;
    tracker.lastDone = done;
    tracker.stalled = false;
    tracker.hiddenStale = false;
    return {text: '—', note};
  };

  if (hasConflict) return clearWith('Paused during conflicting status');
  if (recovery) return clearWith('Waiting for lap recovery');
  if (!activity) return clearWith('');
  if (isBlockedPhase(activity)) return clearWith(blockedReason(activity));
  if (isSpeedActivity(activity)) return clearWith('Not estimated for speed steps');

  const done = isCount(activity.completed) ? activity.completed : null;
  const total = isCount(activity.total) && activity.total > 0 ? activity.total : null;
  const elapsed = Number.isFinite(activity.elapsed_seconds) && activity.elapsed_seconds >= 0 ? activity.elapsed_seconds : null;
  if (done === null || total === null) return clearWith('Waiting for item count and total');
  if (done >= total) return clearWith('Finishing this stage');
  if (total < 4) return clearWith('Too few items to estimate');

  const key = activityScopeKey(activity);
  if (hiddenResume || tracker.hiddenStale) {
    return startFresh(key, done, elapsed, 'Back in tab — learning this stage’s pace');
  }
  if (!tracker.scopeKey || tracker.scopeKey !== key) {
    return startFresh(key, done, elapsed, 'Learning this stage’s pace');
  }
  if (tracker.lastElapsed !== null && elapsed !== null && elapsed < tracker.lastElapsed) {
    return startFresh(key, done, elapsed, 'Timer reset — learning this stage’s pace');
  }
  const prevPollGap = nowMs - tracker.lastPollTs;
  if (prevPollGap > 20000 || prevPollGap < 0) {
    return startFresh(key, done, elapsed, 'Refreshed after a pause — relearning pace');
  }
  tracker.lastPollTs = nowMs;
  if (elapsed !== null) tracker.lastElapsed = elapsed;

  if (tracker.lastDone !== null && done < tracker.lastDone) {
    return startFresh(key, done, elapsed, 'Count reset — learning this stage’s pace');
  }

  // Handle stall recovery before recording any new sample so a stall gap can never
  // enter tracker.samples and poison subsequent estimates.
  const priorStats = sampleMedianRate(tracker.samples);
  const stallMs = Math.max(90000, (priorStats.medianRate || 0) * 3000);
  if (tracker.stalled) {
    if (done > (tracker.lastDone ?? done)) {
      return startFresh(key, done, elapsed, 'Progress resumed — learning this stage’s pace');
    }
    return {text: '—', note: 'No recent progress — estimate paused'};
  }
  if (nowMs - tracker.lastAdvanceTs > stallMs) {
    if (done > (tracker.lastDone ?? done)) {
      return startFresh(key, done, elapsed, 'Progress resumed — learning this stage’s pace');
    }
    tracker.samples = [];
    tracker.lastDone = done;
    tracker.stalled = true;
    return {text: '—', note: 'No recent progress — estimate paused'};
  }

  const last = tracker.samples[tracker.samples.length - 1];
  if (!last) {
    return startFresh(key, done, elapsed, 'Learning this stage’s pace');
  }
  if (done > last.done) {
    tracker.samples.push({ts: nowMs, done});
    if (tracker.samples.length > 10) tracker.samples.shift();
    tracker.lastAdvanceTs = nowMs;
    tracker.lastDone = done;
  }

  const {advances, medianRate, minRate, maxRate} = sampleMedianRate(tracker.samples);
  const spanSec = (tracker.samples[tracker.samples.length - 1].ts - tracker.samples[0].ts) / 1000;
  if (advances.length < 2 || spanSec < 15) {
    return {text: '—', note: 'Learning this stage’s pace'};
  }

  const totalDelta = tracker.samples[tracker.samples.length - 1].done - tracker.samples[0].done;
  const overallRate = totalDelta > 0 ? spanSec / totalDelta : medianRate;

  if (minRate > 0 && maxRate / minRate > 2.5) {
    return {text: '—', note: 'Pace varies too much to estimate'};
  }

  const remaining = total - done;
  const lowSec = remaining * Math.min(medianRate, overallRate);
  const highSec = remaining * Math.max(medianRate, overallRate, maxRate);
  const text = formatApproxRange(lowSec, highSec);
  return text
    ? {text, note: 'Current stage only · recent pace'}
    : {text: '—', note: 'Learning this stage’s pace'};
}

function formatScoreFields(activity) {
  const unit = progressUnit(activity);
  const done = isCount(activity?.completed) ? activity.completed : null;
  const total = isCount(activity?.total) && activity.total > 0 ? activity.total : null;
  const graded = isCount(activity?.scored_total) ? activity.scored_total : null;
  const correct = isCount(activity?.correct) ? activity.correct : null;

  const completedText = done === null
    ? 'Not reported'
    : (total !== null ? `${done} / ${total} ${unit}` : `${done} ${unit} (total n/a)`);
  const barText = total !== null && done !== null
    ? `${done} / ${total} ${unit}`
    : (done !== null ? `${done} ${unit} (total n/a)` : 'Not reported');

  if (isSpeedActivity(activity)) {
    return {
      unit, done, total, graded, correct, completedText, barText,
      gradedText: 'N/A (speed step)',
      correctText: 'No accuracy score',
    };
  }
  const gradedText = graded === null ? 'Not reported' : `${graded} graded`;
  let correctText = 'Not reported';
  if (graded === 0) correctText = 'No graded items yet';
  else if (graded !== null && correct !== null && correct <= graded) {
    correctText = `${correct} / ${graded} graded`;
  } else if (correct !== null && graded === null) {
    correctText = `${correct} (graded count n/a)`;
  }
  return {unit, done, total, graded, correct, completedText, barText, gradedText, correctText};
}

const missOutcomes = {
  wrong_answer: 'wrong answer',
  format_error: 'format error',
  unscored: 'unscored',
};
const outcomeCodeMap = {p: 'pass', w: 'wrong_answer', f: 'format_error', u: 'unscored'};
const outcomeToCode = {pass: 'p', wrong_answer: 'w', format_error: 'f', unscored: 'u'};
const outcomeLabel = code => ({p: 'pass', w: 'wrong answer', f: 'format error', u: 'unscored'})[code] || '';

function sanitizeMissedItems(rawItems, limit = 64) {
  if (!Array.isArray(rawItems)) return [];
  const seen = new Set();
  const out = [];
  for (const row of rawItems) {
    if (!row || typeof row !== 'object') continue;
    if (row.partition === 'heldout') continue;
    const itemId = safeId(row.item_id, 64, false);
    if (!itemId || seen.has(itemId)) continue;
    seen.add(itemId);
    const category = safeId(row.category, 40, true);
    const outcome = typeof row.outcome === 'string' && Object.hasOwn(missOutcomes, row.outcome) ? row.outcome : '';
    out.push({item_id: itemId, category, outcome});
    if (out.length >= limit) break;
  }
  return out;
}

function formatMissChip(entry) {
  const parts = [entry.item_id];
  if (entry.category) parts.push(entry.category);
  if (entry.outcome && Object.hasOwn(missOutcomes, entry.outcome)) parts.push(missOutcomes[entry.outcome]);
  return parts.join(' · ');
}

function flattenSafeSettings(settings) {
  if (!settings || typeof settings !== 'object') return null;
  const flat = {};
  if (Number.isInteger(settings.context_window)) flat['context window'] = String(settings.context_window);
  if (Number.isInteger(settings.max_tokens)) flat['max tokens'] = String(settings.max_tokens);
  const allowedKeys = new Set([
    'temperature', 'topP', 'maxTokens', 'seed', 'num_ctx', 'num_predict',
    'think', 'thinking', 'contextTokens', 'thinkingDefault', 'top_k', 'top_p', 'min_p',
  ]);
  const scopes = ['defaults', 'default_params', 'model_params', 'agent_params', 'agent_model_params', 'provider_model_params'];
  const gen = settings.configured_generation;
  if (gen && typeof gen === 'object' && !Array.isArray(gen)) {
    for (const scope of scopes) {
      const vals = gen[scope];
      if (!vals || typeof vals !== 'object' || Array.isArray(vals)) continue;
      for (const [key, value] of Object.entries(vals)) {
        if (!allowedKeys.has(key)) continue;
        if (typeof value === 'boolean' || (typeof value === 'number' && Number.isFinite(value)) ||
            (typeof value === 'string' && safeId(value, 24, false))) {
          flat[`${scope}.${key}`] = String(value);
        }
      }
    }
  }
  return Object.keys(flat).length ? flat : null;
}

function compareSettingsFlags(runA, runB) {
  const flatA = flattenSafeSettings(runA?.settings);
  const flatB = flattenSafeSettings(runB?.settings);
  const sTagA = typeof runA?.settings_tag === 'string' ? safeId(runA.settings_tag, 32, false) : '';
  const sTagB = typeof runB?.settings_tag === 'string' ? safeId(runB.settings_tag, 32, false) : '';
  const instA = typeof runA?.instructions_tag === 'string' ? safeId(runA.instructions_tag, 32, false) : '';
  const instB = typeof runB?.instructions_tag === 'string' ? safeId(runB.instructions_tag, 32, false) : '';
  const sTagDiff = Boolean(sTagA && sTagB && sTagA !== sTagB);
  const instDiff = Boolean(instA && instB && instA !== instB);
  const sTagUnknown = !sTagA || !sTagB;
  const instUnknown = !instA || !instB;
  if (!flatA || !flatB) {
    if (sTagDiff || instDiff) {
      const what = sTagDiff && instDiff ? 'Settings and instructions' : sTagDiff ? 'Settings' : 'Instructions';
      return {
        level: 'diff',
        text: `${what} differ between runs (full settings details incomplete).`,
      };
    }
    return {
      level: 'unknown',
      text: 'Settings incomplete — cannot confirm identical settings.',
    };
  }
  const diffs = [];
  const keys = [...new Set([...Object.keys(flatA), ...Object.keys(flatB)])].sort();
  for (const key of keys) {
    const valA = Object.hasOwn(flatA, key) ? flatA[key] : 'unset';
    const valB = Object.hasOwn(flatB, key) ? flatB[key] : 'unset';
    if (valA !== valB) diffs.push(`${key} (${valA} vs ${valB})`);
  }
  if (sTagDiff && !diffs.length) diffs.push('settings tag');
  if (instDiff) diffs.push('instructions');
  if (diffs.length) {
    const shown = diffs.slice(0, 6).join(', ');
    const more = diffs.length > 6 ? `, +${diffs.length - 6} more` : '';
    return {level: 'diff', text: `Settings differ: ${shown}${more}.`};
  }
  if (sTagUnknown || instUnknown) {
    return {level: 'unknown', text: 'Recorded settings match; settings tag or instructions could not be compared.'};
  }
  return {level: 'match', text: 'Recorded settings and instructions match.'};
}

function buildSectionStats(label, indices, itemIds, itemCats, scoresA, scoresB) {
  let correctA = 0, correctB = 0, sharedMiss = 0, uniqueA = 0, uniqueB = 0;
  for (const idx of indices) {
    const a = scoresA[idx] === '1' ? 1 : 0;
    const b = scoresB[idx] === '1' ? 1 : 0;
    correctA += a;
    correctB += b;
    if (a === 0 && b === 0) sharedMiss++;
    else if (a === 0 && b === 1) uniqueA++;
    else if (a === 1 && b === 0) uniqueB++;
  }
  return {
    label,
    total: indices.length,
    correctA,
    correctB,
    tied: correctA === correctB,
    sharedMiss,
    uniqueA,
    uniqueB,
  };
}

const MAX_COMPARE_SUITES = 12;

function sanitizeCompareData(raw) {
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.groups)) return null;
  const groups = [];
  for (const group of raw.groups) {
    if (!group || typeof group !== 'object') continue;
    const version = safe(group.suite_version, 160);
    const rawIds = Array.isArray(group.item_ids) ? group.item_ids : [];
    if (!version || !rawIds.length || rawIds.length > 200) continue;
    const parts = Array.isArray(group.item_partitions) && group.item_partitions.length === rawIds.length
      ? group.item_partitions.map(v => (v === 'heldout' || v === 'practice') ? v : '')
      : rawIds.map(() => '');
    const ids = [];
    const nonHeldoutSeen = new Set();
    let validIds = true;
    for (let i = 0; i < rawIds.length; i++) {
      if (parts[i] === 'heldout') {
        ids.push('');
        continue;
      }
      const cleaned = rawIds[i] === '' ? '' : safeId(rawIds[i], 64, false);
      if (rawIds[i] !== '' && !cleaned) { validIds = false; break; }
      if (cleaned && nonHeldoutSeen.has(cleaned)) { validIds = false; break; }
      if (cleaned) nonHeldoutSeen.add(cleaned);
      ids.push(cleaned);
    }
    if (!validIds) continue;
    const cats = Array.isArray(group.item_categories) && group.item_categories.length === ids.length
      ? group.item_categories.map(v => safeId(v, 40, true))
      : ids.map(() => '');
    const runs = [];
    const seenRunIds = new Set();
    for (const row of Array.isArray(group.runs) ? group.runs.slice(0, 12) : []) {
      if (!row || typeof row !== 'object') continue;
      const runId = safeId(row.run_id, 64, false);
      const model = safe(row.model, 256);
      const scores = typeof row.scores === 'string' ? row.scores : '';
      if (!runId || seenRunIds.has(runId) || !model || scores.length !== ids.length || !/^[01]+$/.test(scores)) continue;
      const outcomes = typeof row.outcomes === 'string' && row.outcomes.length === ids.length && /^[pwfu-]+$/.test(row.outcomes)
        ? row.outcomes
        : '-'.repeat(ids.length);
      seenRunIds.add(runId);
      const correct = [...scores].filter(ch => ch === '1').length;
      runs.push({
        run_id: runId,
        model,
        created: safe(row.created, 64),
        correct,
        scored_total: ids.length,
        scores,
        outcomes,
        settings_tag: typeof row.settings_tag === 'string' ? safeId(row.settings_tag, 32, false) : '',
        settings: row.settings && typeof row.settings === 'object' ? row.settings : null,
        instructions_tag: typeof row.instructions_tag === 'string' ? safeId(row.instructions_tag, 32, false) : '',
      });
    }
    if (runs.length < 2) continue;
    const skills = [];
    for (const skill of Array.isArray(group.skills) ? group.skills.slice(0, 16) : []) {
      if (!skill || typeof skill !== 'object') continue;
      const label = safe(skill.label, 120);
      const indices = Array.isArray(skill.indices)
        ? [...new Set(skill.indices.filter(idx => Number.isInteger(idx) && idx >= 0 && idx < ids.length))]
        : [];
      if (label && indices.length) skills.push({label, indices});
    }
    groups.push({
      id: safeId(group.id, 32, false) || version,
      suite: safe(group.suite, 80),
      suite_version: version,
      item_count: ids.length,
      item_ids: ids,
      item_categories: cats,
      item_partitions: parts,
      skills,
      runs,
      distinct_models: new Set(runs.map(r => r.model)).size,
      newest_created: runs.reduce((latest, r) => (r.created > latest ? r.created : latest), ''),
    });
  }
  groups.sort((a, b) => {
    const aMulti = a.distinct_models >= 2 ? 1 : 0;
    const bMulti = b.distinct_models >= 2 ? 1 : 0;
    if (aMulti !== bMulti) return bMulti - aMulti;
    const aTime = Date.parse(a.newest_created) || 0;
    const bTime = Date.parse(b.newest_created) || 0;
    if (aTime !== bTime) return bTime - aTime;
    if (a.newest_created !== b.newest_created) return b.newest_created.localeCompare(a.newest_created);
    return b.distinct_models - a.distinct_models;
  });
  return {groups: groups.slice(0, MAX_COMPARE_SUITES)};
}

function defaultComparePair(group) {
  if (!group || group.runs.length < 2) return ['', ''];
  const first = group.runs[0];
  const distinct = group.runs.find(r => r.model !== first.model);
  return [first.run_id, (distinct || group.runs[1]).run_id];
}

function countOutcomeCodes(outcomeStr) {
  const counts = {pass: 0, wrong_answer: 0, format_error: 0, unscored: 0};
  for (const ch of outcomeStr || '') {
    const key = outcomeCodeMap[ch];
    if (key) counts[key]++;
  }
  return counts;
}

function computePairComparison(group, runIdA, runIdB) {
  if (!group || !runIdA || !runIdB || runIdA === runIdB) return null;
  const runA = group.runs.find(r => r.run_id === runIdA);
  const runB = group.runs.find(r => r.run_id === runIdB);
  if (!runA || !runB) return null;
  const ids = group.item_ids;
  const cats = group.item_categories;
  const parts = Array.isArray(group.item_partitions) && group.item_partitions.length === ids.length
    ? group.item_partitions
    : ids.map(() => '');
  if (runA.scores.length !== ids.length || runB.scores.length !== ids.length) return null;
  const outA = runA.outcomes || '-'.repeat(ids.length);
  const outB = runB.outcomes || '-'.repeat(ids.length);

  let bothCorrect = 0;
  let sharedMissCount = 0;
  let uniqueMissCountA = 0;
  let uniqueMissCountB = 0;
  let heldoutSharedMissCount = 0;
  let heldoutUniqueMissCountA = 0;
  let heldoutUniqueMissCountB = 0;
  let differingOutcomeCount = 0;
  let sharedMissOutcomeDiffCount = 0;
  let heldoutSharedMissOutcomeDiffCount = 0;
  const sharedMisses = [];
  const uniqueMissesA = [];
  const uniqueMissesB = [];
  const sharedMissOutcomeDiffs = [];

  for (let i = 0; i < ids.length; i++) {
    const a = runA.scores[i] === '1';
    const b = runB.scores[i] === '1';
    const oA = outA[i];
    const oB = outB[i];
    const isHeldout = parts[i] === 'heldout' || !ids[i];
    const diffOutcome = oA !== '-' && oB !== '-' && oA !== oB;
    if (diffOutcome) differingOutcomeCount++;

    if (a && b) {
      bothCorrect++;
    } else if (!a && !b) {
      sharedMissCount++;
      if (diffOutcome) {
        sharedMissOutcomeDiffCount++;
        if (isHeldout) heldoutSharedMissOutcomeDiffCount++;
        else sharedMissOutcomeDiffs.push({item_id: ids[i], category: cats[i] || '', outcomeA: outcomeLabel(oA), outcomeB: outcomeLabel(oB)});
      }
      if (isHeldout) heldoutSharedMissCount++;
      else sharedMisses.push({item_id: ids[i], category: cats[i] || '', outcome: ''});
    } else if (!a && b) {
      uniqueMissCountA++;
      if (isHeldout) heldoutUniqueMissCountA++;
      else uniqueMissesA.push({item_id: ids[i], category: cats[i] || '', outcome: outcomeCodeMap[oA] || ''});
    } else {
      uniqueMissCountB++;
      if (isHeldout) heldoutUniqueMissCountB++;
      else uniqueMissesB.push({item_id: ids[i], category: cats[i] || '', outcome: outcomeCodeMap[oB] || ''});
    }
  }

  const partitionSections = [];
  for (const [key, label] of [['practice', 'Practice'], ['heldout', 'Held out']]) {
    const indices = [];
    for (let i = 0; i < ids.length; i++) if (parts[i] === key) indices.push(i);
    if (indices.length) partitionSections.push(buildSectionStats(label, indices, ids, cats, runA.scores, runB.scores));
  }
  const skillSections = group.skills.map(skill =>
    buildSectionStats(skill.label, skill.indices, ids, cats, runA.scores, runB.scores)
  );
  const catMap = new Map();
  for (let i = 0; i < ids.length; i++) {
    if (!cats[i]) continue;
    if (!catMap.has(cats[i])) catMap.set(cats[i], []);
    catMap.get(cats[i]).push(i);
  }
  const categorySections = [...catMap.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .slice(0, 16)
    .map(([cat, indices]) => buildSectionStats(cat, indices, ids, cats, runA.scores, runB.scores));

  return {
    total: ids.length,
    runA,
    runB,
    sameModel: runA.model === runB.model,
    correctA: runA.correct,
    correctB: runB.correct,
    bothCorrect,
    onlyACorrect: uniqueMissCountB,
    onlyBCorrect: uniqueMissCountA,
    bothMissed: sharedMissCount,
    hasHeldout: parts.includes('heldout'),
    tied: runA.correct === runB.correct,
    sharedMissCount,
    uniqueMissCountA,
    uniqueMissCountB,
    heldoutSharedMissCount,
    heldoutUniqueMissCountA,
    heldoutUniqueMissCountB,
    differingOutcomeCount,
    sharedMissOutcomeDiffCount,
    heldoutSharedMissOutcomeDiffCount,
    outcomesA: countOutcomeCodes(outA),
    outcomesB: countOutcomeCodes(outB),
    sharedMisses,
    uniqueMissesA,
    uniqueMissesB,
    sharedMissOutcomeDiffs,
    partitionSections,
    skillSections,
    categorySections,
    settingsFlag: compareSettingsFlags(runA, runB),
  };
}

function shortSettingsSummary(settings) {
  const flat = flattenSafeSettings(settings);
  if (!flat) return '';
  const bits = [];
  if (flat['context window']) bits.push(`ctx ${flat['context window']}`);
  for (const [k, v] of Object.entries(flat)) {
    if (k.endsWith('.temperature')) { bits.push(`temp ${v}`); break; }
  }
  if (!bits.length) {
    const first = Object.entries(flat)[0];
    if (first) bits.push(`${first[0].split('.').pop()} ${first[1]}`);
  }
  return bits.slice(0, 2).join(', ');
}

function compareRunTime(run) {
  const ms = Date.parse(run?.created || '');
  return Number.isFinite(ms) ? ms : 0;
}

function groupRunsBySeries(runs) {
  const list = Array.isArray(runs) ? [...runs] : [];
  list.sort((a, b) => compareRunTime(a) - compareRunTime(b) || String(a.created).localeCompare(String(b.created)));
  const matchedMap = new Map();
  const unknownRuns = [];
  for (const run of list) {
    const sTag = typeof run?.settings_tag === 'string' ? safeId(run.settings_tag, 32, false) : '';
    const iTag = typeof run?.instructions_tag === 'string' ? safeId(run.instructions_tag, 32, false) : '';
    if (sTag && iTag) {
      const key = `${sTag}|${iTag}`;
      if (!matchedMap.has(key)) matchedMap.set(key, []);
      matchedMap.get(key).push(run);
    } else {
      unknownRuns.push(run);
    }
  }
  const series = [];
  let idx = 1;
  for (const [key, sRuns] of matchedMap.entries()) {
    const latest = sRuns.at(-1);
    const previous = sRuns.length >= 2 ? sRuns.at(-2) : null;
    const vals = sRuns.map(r => r.correct);
    const desc = shortSettingsSummary(latest.settings);
    series.push({
      key: `matched:${key}`,
      status: 'matched',
      label: desc ? `Series ${idx} (${desc})` : `Series ${idx} (matched settings)`,
      runs: sRuns,
      latest,
      previous,
      delta: previous ? latest.correct - previous.correct : null,
      min: Math.min(...vals),
      max: Math.max(...vals),
      total: latest.scored_total,
    });
    idx++;
  }
  // Never pool runs with unknown settings/instructions into a matched trend series.
  for (const run of unknownRuns) {
    const desc = shortSettingsSummary(run.settings);
    series.push({
      key: `unknown:${run.run_id}`,
      status: 'unknown',
      label: desc ? `Unverified (${desc})` : 'Unverified settings/instructions',
      runs: [run],
      latest: run,
      previous: null,
      delta: null,
      min: null,
      max: null,
      total: run.scored_total,
    });
  }
  // Put the series containing the most recent run first.
  series.sort((a, b) => compareRunTime(b.latest) - compareRunTime(a.latest));
  return series;
}

function sectionScoresForRun(group, run) {
  const map = new Map();
  const useSkills = Array.isArray(group.skills) && group.skills.length > 0;
  if (useSkills) {
    for (const skill of group.skills) {
      let correct = 0;
      for (const i of skill.indices) if (run.scores[i] === '1') correct++;
      map.set(skill.label, {label: skill.label, correct, total: skill.indices.length, missed: skill.indices.length - correct, kind: 'skill'});
    }
    return [...map.values()];
  }
  for (let i = 0; i < group.item_ids.length; i++) {
    const cat = group.item_categories[i] || '';
    if (!cat) continue;
    if (!map.has(cat)) map.set(cat, {label: cat, correct: 0, total: 0, missed: 0, kind: 'category'});
    const b = map.get(cat);
    b.total++;
    if (run.scores[i] === '1') b.correct++;
    else b.missed++;
  }
  return [...map.values()].sort((a, b) => a.label.localeCompare(b.label));
}

function suiteDisplayName(group) {
  const verParts = String(group.suite_version || '').split('/').filter(Boolean);
  return group.suite ? group.suite.replace(/^openclaw-/, '') : (verParts.length >= 2 ? verParts.at(-2) : verParts[0] || 'Suite');
}

function computeCategoryDeltas(group, primarySeries) {
  if (!group || !primarySeries || primarySeries.status !== 'matched' || !Array.isArray(primarySeries.runs) || primarySeries.runs.length < 2) {
    return null;
  }
  const prevRun = primarySeries.previous || primarySeries.runs.at(-2);
  const latestRun = primarySeries.latest || primarySeries.runs.at(-1);
  if (!prevRun || !latestRun) return null;
  const prevSecs = sectionScoresForRun(group, prevRun);
  const latestSecs = sectionScoresForRun(group, latestRun);
  if (!latestSecs.length) return null;
  const prevByLabel = new Map(prevSecs.map(s => [s.label, s]));
  const changed = [];
  const unchanged = [];
  for (const cur of latestSecs) {
    const before = prevByLabel.get(cur.label);
    if (!before) continue;
    const delta = cur.correct - before.correct;
    const row = {label: cur.label, from: before.correct, to: cur.correct, total: cur.total, delta};
    if (delta !== 0) changed.push(row);
    else unchanged.push(row);
  }
  changed.sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta) || a.label.localeCompare(b.label));
  unchanged.sort((a, b) => a.label.localeCompare(b.label));
  const kind = latestSecs[0]?.kind === 'skill' ? 'skill' : 'category';
  const totalFrom = prevRun.correct;
  const totalTo = latestRun.correct;
  const totalDelta = totalTo - totalFrom;
  const totalText = `${totalFrom}→${totalTo}/${latestRun.scored_total} (${totalDelta >= 0 ? `+${totalDelta}` : totalDelta})`;
  const parts = [`Latest vs previous matched run: ${totalText}`];
  for (const c of changed) {
    parts.push(`${c.label} ${c.from}→${c.to} (${c.delta >= 0 ? `+${c.delta}` : c.delta})`);
  }
  if (unchanged.length) {
    parts.push(`${unchanged.map(u => u.label).join(', ')} unchanged`);
  }
  return {kind, totalFrom, totalTo, total: latestRun.scored_total, totalDelta, changed, unchanged, text: parts.join(' · ')};
}

function buildModelReportCard(compareData, requestedModel = '') {
  const groups = compareData?.groups || [];
  if (!groups.length) return {models: [], selectedModel: '', suites: [], recommendation: '', comparisonCaveat: '', settingsDiffCount: 0};
  const modelLatest = new Map();
  for (const g of groups) {
    for (const r of g.runs) {
      const t = compareRunTime(r);
      if (!modelLatest.has(r.model) || t > modelLatest.get(r.model)) modelLatest.set(r.model, t);
    }
  }
  const models = [...modelLatest.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([m]) => m);
  const selectedModel = models.includes(requestedModel) ? requestedModel : models[0];

  const suites = [];
  for (const g of groups) {
    const ownRuns = g.runs.filter(r => r.model === selectedModel);
    if (!ownRuns.length) continue;
    ownRuns.sort((a, b) => compareRunTime(b) - compareRunTime(a));
    const latestRun = ownRuns[0];
    const seriesList = groupRunsBySeries(ownRuns);
    const primarySeries = seriesList[0];
    const sections = sectionScoresForRun(g, latestRun);
    const kindWord = sections[0]?.kind === 'skill' ? 'skill' : 'category';
    const kindPlural = kindWord === 'skill' ? 'skills' : 'categories';
    const singleSection = sections.length === 1;
    const allSectionsTied = sections.length > 1
      && sections.every(s => Math.abs((s.correct / s.total) - (sections[0].correct / sections[0].total)) < 1e-9);
    const strength = (sections.length > 1 && !allSectionsTied)
      ? [...sections].sort((a, b) => (b.correct / b.total) - (a.correct / a.total) || b.correct - a.correct || a.label.localeCompare(b.label))[0]
      : null;
    const missedSections = sections.filter(s => s.missed > 0)
      .sort((a, b) => (b.missed / b.total) - (a.missed / a.total) || b.missed - a.missed || a.label.localeCompare(b.label));
    const maxMissRate = missedSections.length ? (missedSections[0].missed / missedSections[0].total) : 0;
    const weakestTied = missedSections.filter(s => Math.abs((s.missed / s.total) - maxMissRate) < 1e-9);
    const weakness = missedSections[0] || null;
    const otherRun = g.runs.find(r => r.model !== selectedModel);
    const settingsDiffOther = otherRun ? compareSettingsFlags(latestRun, otherRun).level === 'diff' : false;
    const settingsUnknownOther = otherRun ? compareSettingsFlags(latestRun, otherRun).level === 'unknown' : false;
    const comparisonCaveat = settingsDiffOther
      ? 'Cross-model caveat: settings or instructions differ from another model’s run in this suite — compare totals with caution.'
      : (settingsUnknownOther
        ? 'Cross-model caveat: settings or instructions are incomplete for at least one model’s run in this suite.'
        : '');
    const suiteName = suiteDisplayName(g);
    const explorer = buildFailureExplorer(g, selectedModel);
    const recurringPracticeCount = explorer.mode === 'series' ? explorer.recurring.length : 0;
    const recurringInWeaknessCount = (explorer.mode === 'series' && weakness?.kind === 'category' && weakestTied.length === 1)
      ? explorer.recurring.filter(i => i.category === weakness.label).length
      : 0;
    const categoryDeltas = computeCategoryDeltas(g, primarySeries);

    let sectionNote = '';
    if (singleSection) {
      const only = sections[0];
      sectionNote = `Single ${kindWord}: ${only.label} (${only.correct}/${only.total}${only.missed ? ` · ${only.missed} missed` : ''})`;
    } else if (allSectionsTied) {
      sectionNote = `All ${sections.length} ${kindPlural} tied at ${sections[0].correct}/${sections[0].total}${sections[0].missed ? ` (${sections[0].missed} missed each)` : ''}`;
    } else {
      const parts = [];
      if (strength) parts.push(`Highest: ${strength.label} (${strength.correct}/${strength.total})`);
      if (weakness && weakness.label !== strength?.label) {
        if (weakestTied.length > 1) {
          parts.push(`Most missed (tied): ${weakestTied.map(w => w.label).join(', ')} (${weakness.missed}/${weakness.total} missed)`);
        } else {
          parts.push(`Most missed: ${weakness.label} (${weakness.missed}/${weakness.total} missed)`);
        }
      }
      sectionNote = parts.join(' · ');
    }

    // Next action prioritizes model-specific actionable weaknesses; cross-model settings caveats stay separate.
    let rec;
    let recPriority = 0;
    if (primarySeries.status === 'matched' && primarySeries.runs.length >= 2 && (weakness || recurringPracticeCount > 0)) {
      recPriority = recurringPracticeCount > 0 ? 4 : 3;
      let recBit = '';
      if (recurringPracticeCount > 0) {
        if (weakness?.kind === 'category' && weakestTied.length === 1 && recurringInWeaknessCount > 0) {
          recBit = recurringInWeaknessCount === recurringPracticeCount
            ? `; ${recurringInWeaknessCount} recurring practice miss${recurringInWeaknessCount === 1 ? '' : 'es'} in ${weakness.label}`
            : `; ${recurringInWeaknessCount} recurring practice miss${recurringInWeaknessCount === 1 ? '' : 'es'} in ${weakness.label}, ${recurringPracticeCount} suite-wide`;
        } else {
          recBit = `; ${recurringPracticeCount} recurring practice miss${recurringPracticeCount === 1 ? '' : 'es'} suite-wide`;
        }
      }
      if (weakness && weakestTied.length === 1) {
        rec = `Review ${weakness.label} misses in ${suiteName} (${weakness.missed}/${weakness.total} missed in latest run${recBit}).`;
      } else if (recurringPracticeCount > 0) {
        rec = `Review ${recurringPracticeCount} recurring practice miss${recurringPracticeCount === 1 ? '' : 'es'} suite-wide in ${suiteName} across ${primarySeries.runs.length} matched runs.`;
      } else {
        rec = `Review ${suiteName} misses across ${weakestTied.map(w => w.label).join(', ')} (${weakness.missed}/${weakness.total} missed each).`;
      }
    } else if (weakness) {
      recPriority = 2;
      const sampleHint = primarySeries.status === 'unknown'
        ? '; settings unrecorded'
        : (primarySeries.runs.length < 2 ? '; 1 run in sample' : '');
      if (singleSection) {
        rec = `Review ${weakness.missed} ${weakness.label} miss${weakness.missed === 1 ? '' : 'es'} in ${suiteName}${sampleHint ? ` (${sampleHint.slice(2)})` : ''}.`;
      } else if (weakestTied.length === 1) {
        rec = `Review ${weakness.label} misses in ${suiteName} (${weakness.missed}/${weakness.total} missed${sampleHint}).`;
      } else {
        rec = `Review ${suiteName} misses across ${weakestTied.map(w => w.label).join(', ')} (${weakness.missed}/${weakness.total} missed each${sampleHint}).`;
      }
    } else if (latestRun.correct < latestRun.scored_total) {
      recPriority = 2;
      const missedTotal = latestRun.scored_total - latestRun.correct;
      rec = `Review ${missedTotal} missed item${missedTotal === 1 ? '' : 's'} in ${suiteName}.`;
    } else if (primarySeries.status === 'unknown') {
      recPriority = 1;
      rec = `Record full settings and instructions on ${suiteName} to track repeat trends.`;
    } else if (primarySeries.runs.length < 2) {
      recPriority = 1;
      rec = `Repeat ${suiteName} with the same settings to confirm ${latestRun.correct}/${latestRun.scored_total} (1 run in sample).`;
    } else {
      rec = `No misses in latest ${suiteName} run (${primarySeries.runs.length} matched runs).`;
    }

    suites.push({
      id: g.id,
      suiteName,
      suiteVersion: g.suite_version,
      itemCount: g.item_count,
      latestRun,
      runCount: ownRuns.length,
      seriesCount: seriesList.length,
      primarySeries,
      seriesList,
      sections,
      singleSection,
      allSectionsTied,
      strength,
      weakness,
      weakestTied,
      sectionNote,
      settingsDiffOther,
      settingsUnknownOther,
      comparisonCaveat,
      recurringPracticeCount,
      categoryDeltas,
      recPriority,
      recommendation: rec,
    });
  }
  const rankedForRec = [...suites].sort((a, b) =>
    b.recPriority - a.recPriority
    || b.recurringPracticeCount - a.recurringPracticeCount
    || ((b.weakness ? b.weakness.missed / b.weakness.total : 0) - (a.weakness ? a.weakness.missed / a.weakness.total : 0))
    || ((b.latestRun.scored_total - b.latestRun.correct) - (a.latestRun.scored_total - a.latestRun.correct))
  );
  const topRec = rankedForRec[0]?.recommendation || '';
  const settingsDiffCount = suites.filter(s => s.settingsDiffOther).length;
  const comparisonCaveat = settingsDiffCount
    ? `Cross-model settings differ in ${settingsDiffCount} of ${suites.length} suite${suites.length === 1 ? '' : 's'} — compare models with caution.`
    : '';
  return {models, selectedModel, suites, recommendation: topRec, comparisonCaveat, settingsDiffCount};
}

function normalizeOutcomeFilterKey(code) {
  if (code === 'w') return 'wrong_answer';
  if (code === 'f') return 'format_error';
  return 'unclassified';
}

function buildFailureExplorer(group, model, {category = 'all', outcome = 'all'} = {}) {
  const empty = {
    mode: 'empty',
    seriesNote: '',
    categories: [],
    recurring: [],
    changed: [],
    latestMisses: [],
    heldout: {recurring: 0, changed: 0, latest: 0},
    unknown: {recurring: 0, changed: 0, latest: 0},
    runCount: 0,
  };
  if (!group || !model) return empty;
  const ownRuns = group.runs.filter(r => r.model === model);
  if (!ownRuns.length) return empty;
  const seriesList = groupRunsBySeries(ownRuns);
  const primary = seriesList[0];
  const cats = [...new Set(group.item_categories.filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const useSeries = primary.status === 'matched' && primary.runs.length >= 2;
  const runs = useSeries ? primary.runs : [primary.latest];
  const n = runs.length;
  const recurring = [];
  const changed = [];
  const latestMisses = [];
  const heldout = {recurring: 0, changed: 0, latest: 0};
  const unknown = {recurring: 0, changed: 0, latest: 0};

  for (let i = 0; i < group.item_ids.length; i++) {
    const rawPart = Array.isArray(group.item_partitions) ? group.item_partitions[i] : '';
    const safeItemId = safeId(group.item_ids[i], 64, false);
    const isVerifiedPractice = rawPart === 'practice' && Boolean(safeItemId);
    const isHeldout = rawPart === 'heldout';
    const itemCat = group.item_categories[i] || '';
    const scores = runs.map(r => r.scores[i] === '1' ? 1 : 0);
    const missCount = scores.reduce((acc, s) => acc + (1 - s), 0);
    if (missCount === 0) continue;
    // Use latest miss outcome when available; otherwise most recent missed run's observed outcome.
    let obsCode = '-';
    for (let j = n - 1; j >= 0; j--) {
      if (scores[j] === 0) {
        obsCode = (runs[j].outcomes || '')[i] || '-';
        break;
      }
    }
    const obsKey = normalizeOutcomeFilterKey(obsCode);
    if (category !== 'all' && itemCat !== category) continue;
    if (outcome !== 'all' && obsKey !== outcome) continue;

    if (!isVerifiedPractice) {
      const bucket = isHeldout ? heldout : unknown;
      if (!useSeries) bucket.latest++;
      else if (missCount === n) bucket.recurring++;
      else bucket.changed++;
      continue;
    }

    const entry = {
      item_id: safeItemId,
      category: itemCat,
      outcomeKey: obsKey,
      outcomeText: obsKey === 'wrong_answer' ? 'wrong answer' : obsKey === 'format_error' ? 'format error' : 'unclassified',
      missCount,
      runCount: n,
      pattern: scores.map(s => (s ? '✓' : '×')).join(''),
      direction: (!useSeries || missCount === n) ? '' : (scores[0] === 1 && scores[n - 1] === 0 ? 'pass → miss' : (scores[0] === 0 && scores[n - 1] === 1 ? 'miss → pass' : 'varied')),
    };
    if (!useSeries) latestMisses.push(entry);
    else if (missCount === n) recurring.push(entry);
    else changed.push(entry);
  }

  let seriesNote;
  if (useSeries) {
    seriesNote = `${primary.label}: ${n} matched runs (oldest → newest). Up to 8 recent runs per suite.`;
  } else if (primary.status === 'unknown') {
    seriesNote = 'Settings or instructions are unknown for the latest run — showing single-run misses only (no repeat pooling).';
  } else {
    seriesNote = 'Only 1 matched run in this sample — showing single-run misses (no recurring/changed classification yet).';
  }
  return {mode: useSeries ? 'series' : 'single', seriesNote, categories: cats, recurring, changed, latestMisses, heldout, unknown, runCount: n};
}

function buildComparisonConfidence(pair, group) {
  if (!pair || !group) return null;
  const findSeries = run => groupRunsBySeries(group.runs.filter(r => r.model === run.model))
    .find(s => s.runs.some(r => r.run_id === run.run_id)) || null;
  const serA = findSeries(pair.runA);
  const serB = findSeries(pair.runB);
  const matchedA = serA && serA.status === 'matched' ? serA : null;
  const matchedB = serB && serB.status === 'matched' ? serB : null;
  const repA = matchedA ? matchedA.runs.length : 1;
  const repB = matchedB ? matchedB.runs.length : 1;
  const rangeText = s => s && s.runs.length >= 2 ? `${s.min}–${s.max}/${s.total}` : 'single run';
  let badge = 'Limited repeats';
  let overlapText = 'Too few matched repeat runs to check whether score ranges overlap.';
  if (repA >= 2 && repB >= 2) {
    const overlaps = matchedA.min <= matchedB.max && matchedB.min <= matchedA.max;
    if (overlaps) {
      badge = 'Ranges overlap';
      overlapText = `Observed ranges overlap (A: ${rangeText(matchedA)} across ${repA} runs, B: ${rangeText(matchedB)} across ${repB} runs).`;
    } else {
      badge = 'Ranges separated';
      overlapText = `Observed ranges do not overlap in these recent runs (A: ${rangeText(matchedA)} across ${repA} runs, B: ${rangeText(matchedB)} across ${repB} runs). Not a significance test.`;
    }
  } else {
    overlapText = `A: ${rangeText(matchedA)} (${repA} matched run${repA === 1 ? '' : 's'}) · B: ${rangeText(matchedB)} (${repB} matched run${repB === 1 ? '' : 's'}). Too few matched repeats to compare score ranges.`;
  }
  const extra = [];
  if (pair.settingsFlag.level === 'diff') extra.push('Settings or instructions differ between the selected runs.');
  else if (pair.settingsFlag.level === 'unknown') extra.push('Settings or instructions are incomplete; repeats cannot be pooled safely.');
  extra.push('Based on up to 8 recent runs per suite.');
  return {badge, text: [overlapText, ...extra].join(' ')};
}

function buildLegacyComparison(matchPayloads) {
  const byKey = new Map();
  for (const payload of Array.isArray(matchPayloads) ? matchPayloads : []) {
    const round = payload?.round;
    if (!round || typeof round !== 'object' || round.complete !== true || round.state !== 'completed') continue;
    const version = safe(round.suite_version, 160);
    const runId = safeId(round.run_id, 64, false);
    const model = safe(round.model, 256);
    const items = Array.isArray(round.items) ? round.items : [];
    if (!version || !runId || !model || !items.length || items.length > 200) continue;
    const matchIds = [];
    const exportedIds = [];
    const cats = [];
    const parts = [];
    let scoreStr = '';
    let outcomeStr = '';
    let valid = true;
    for (const item of items) {
      const rawId = safeId(item?.item_id, 64, false);
      const score = item?.score === 0 || item?.score === 1 ? item.score : null;
      if (!rawId || score === null) { valid = false; break; }
      const part = item?.partition === 'heldout' ? 'heldout' : (item?.partition === 'practice' ? 'practice' : '');
      matchIds.push(rawId);
      // Never retain heldout item IDs in client comparison state or DOM.
      exportedIds.push(part === 'heldout' ? '' : rawId);
      cats.push(safeId(item?.category, 40, true));
      parts.push(part);
      scoreStr += String(score);
      outcomeStr += Object.hasOwn(outcomeToCode, item?.outcome) ? outcomeToCode[item.outcome] : '-';
    }
    if (!valid || new Set(matchIds).size !== matchIds.length) continue;
    const key = `${version}|${matchIds.join(',')}|${parts.join(',')}|${cats.join(',')}`;
    if (!byKey.has(key)) {
      byKey.set(key, {
        id: `legacy-${byKey.size + 1}`,
        suite: safe(round.suite, 80),
        suite_version: version,
        item_count: matchIds.length,
        item_ids: exportedIds,
        item_categories: cats,
        item_partitions: parts,
        skills: [],
        runs: [],
      });
    }
    const group = byKey.get(key);
    if (!group.runs.some(r => r.run_id === runId)) {
      group.runs.push({
        run_id: runId,
        model,
        created: safe(round.created, 64),
        correct: [...scoreStr].filter(ch => ch === '1').length,
        scored_total: matchIds.length,
        scores: scoreStr,
        outcomes: outcomeStr,
        settings: null,
        instructions_tag: '',
      });
    }
  }
  return sanitizeCompareData({groups: [...byKey.values()]});
}

function extractRunMissDetail(payload, {legacy = false} = {}) {
  if (!payload || typeof payload !== 'object') return null;
  if (!legacy && payload.schema === 'argos-monitor-run/1') {
    const missedItems = sanitizeMissedItems(payload.missed_items, 200);
    const scoredTotal = isCount(payload.scored_total) ? payload.scored_total : null;
    const missedCount = isCount(payload.missed_count) ? payload.missed_count : null;
    const heldoutMissedCount = isCount(payload.heldout_missed_count) ? payload.heldout_missed_count : 0;
    const truncated = payload.missed_items_truncated === true;
    const omitted = isCount(payload.missed_items_omitted) ? payload.missed_items_omitted : 0;
    return {
      source: 'monitor',
      complete: payload.complete === true,
      scoredTotal,
      missedCount,
      heldoutMissedCount,
      missedItems,
      truncated,
      omitted,
    };
  }
  if (legacy && payload.schema === 'argos-proctor-match/1' && payload.round && Array.isArray(payload.round.items)) {
    const rawItems = payload.round.items;
    let scoredTotal = 0;
    let totalMisses = 0;
    let heldoutMissedCount = 0;
    const missedRaw = [];
    for (const item of rawItems) {
      if (!item || typeof item !== 'object') continue;
      if (item.score === 0 || item.score === 1) {
        scoredTotal++;
        if (item.score === 0) {
          totalMisses++;
          if (item.partition === 'heldout') heldoutMissedCount++;
          else missedRaw.push({item_id: item.item_id, category: item.category, outcome: item.outcome});
        }
      }
    }
    const missedItems = sanitizeMissedItems(missedRaw, 200);
    return {
      source: 'legacy',
      complete: payload.round.complete === true,
      scoredTotal,
      missedCount: totalMisses,
      heldoutMissedCount,
      missedItems,
      truncated: missedRaw.length > missedItems.length,
      omitted: Math.max(0, missedRaw.length - missedItems.length),
    };
  }
  return null;
}

// Summarize fields actually sent by /api/monitor/watch: aggregate graded/correct counts,
// evidenced individual misses (campaign/auto-climb), reported miss streak, and saved skill misses.
// Never infer individual misses from current item or streak.
function summarizeTroubleSpots(activity, profile = null) {
  if (!activity || isSpeedActivity(activity)) return {visible: false};
  const graded = isCount(activity.scored_total) && activity.scored_total > 0 ? activity.scored_total : null;
  const correct = isCount(activity.correct) ? activity.correct : null;
  const missedCount = graded !== null && correct !== null && correct <= graded ? graded - correct : null;
  const missStreak = isCount(activity.miss_streak) ? activity.miss_streak : null;

  const missedEvidenced = activity.missed_items_evidenced === true && Array.isArray(activity.missed_items);
  const missedItems = missedEvidenced ? sanitizeMissedItems(activity.missed_items, 64) : [];
  const heldoutMissedCount = missedEvidenced && isCount(activity.heldout_missed_count) ? activity.heldout_missed_count : 0;
  const reportedMissedTotal = missedEvidenced && isCount(activity.missed_items_total)
    ? Math.max(missedItems.length, activity.missed_items_total) : missedItems.length;
  const missedOmitted = missedEvidenced && isCount(activity.missed_items_omitted) ? activity.missed_items_omitted : 0;
  const missedPartial = missedEvidenced && (
    activity.missed_items_truncated === true
    || missedOmitted > 0
    || (missedCount !== null && reportedMissedTotal + heldoutMissedCount < missedCount)
  );

  const savedSkills = [];
  if (Array.isArray(profile?.skills)) {
    for (const skill of profile.skills) {
      if (!isCount(skill?.correct) || !isCount(skill?.answered) || skill.correct >= skill.answered) continue;
      const label = safe(skill.label, 120);
      if (!label) continue;
      savedSkills.push({
        label,
        missed: skill.answered - skill.correct,
        correct: skill.correct,
        answered: skill.answered,
        form: safe(skill.form, 40),
        partial: Boolean(skill.partial),
      });
    }
    savedSkills.sort((a, b) => b.missed - a.missed || a.label.localeCompare(b.label));
  }

  const profileModel = safe(profile?.model, 256);
  const activeModel = safe(activity.model, 256);
  const savedLabel = profileModel && profileModel !== activeModel
    ? `Last saved round · ${profileModel}`
    : 'Last saved round (not this run)';

  if (missedCount === null && !missedItems.length && (missStreak === null || missStreak === 0) && !savedSkills.length) {
    return {visible: false};
  }

  if (missedCount === 0 && !missedItems.length) {
    return {
      visible: true,
      state: 'clean',
      summary: `0 missed of ${graded} graded`,
      missedCount: 0,
      graded,
      missStreak,
      missedEvidenced,
      missedItems: [],
      missedPartial: false,
      note: 'No misses in graded items so far.',
      savedLabel: savedSkills.length ? savedLabel : '',
      savedSkills: savedSkills.slice(0, 6),
    };
  }

  if (missedCount > 0 || missedItems.length > 0 || heldoutMissedCount > 0) {
    const isLapOrQueue = activity.kind === 'lap' || activity.kind === 'queue';
    const noteParts = [];
    if (!missedEvidenced) {
      noteParts.push(isLapOrQueue
        ? 'Per-question misses are not reported live for this workload.'
        : 'Per-question misses are not included by this backend snapshot.');
    } else {
      if (heldoutMissedCount > 0) noteParts.push(`${heldoutMissedCount} heldout miss${heldoutMissedCount === 1 ? '' : 'es'} (IDs hidden).`);
      if (missedPartial) noteParts.push(`Showing ${missedItems.length} of ${missedCount ?? reportedMissedTotal} evidenced misses.`);
    }
    return {
      visible: true,
      state: 'misses',
      summary: missedCount !== null
        ? `${missedCount} missed of ${graded} graded`
        : `${reportedMissedTotal + heldoutMissedCount} missed reported`,
      missedCount,
      graded,
      missStreak,
      missedEvidenced,
      missedItems,
      heldoutMissedCount,
      missedPartial,
      note: noteParts.join(' '),
      savedLabel: savedSkills.length ? savedLabel : '',
      savedSkills: savedSkills.slice(0, 6),
    };
  }

  if (missStreak !== null && missStreak > 0) {
    return {
      visible: true,
      state: 'misses',
      summary: `Miss streak: ${missStreak} reported`,
      missedCount: null,
      graded,
      missStreak,
      missedEvidenced,
      missedItems: [],
      missedPartial: false,
      note: 'Aggregate graded count not reported yet.',
      savedLabel: savedSkills.length ? savedLabel : '',
      savedSkills: savedSkills.slice(0, 6),
    };
  }

  return {
    visible: true,
    state: 'clean',
    summary: 'No live graded count yet',
    missedCount: null,
    graded,
    missStreak,
    missedEvidenced,
    missedItems: [],
    missedPartial: false,
    note: '',
    savedLabel,
    savedSkills: savedSkills.slice(0, 6),
  };
}

async function api(path) {
  const auth = token ? `${path.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : '';
  const response = await fetch(`${path}${auth}`, {cache: 'no-store', signal: AbortSignal.timeout(12000)});
  if (!response.ok) throw new Error(`${response.status}`);
  return response.json();
}
function put(id, value) {
  const node = byId(id);
  if (node) node.textContent = value === null || value === undefined || value === '' ? '—' : String(value);
}
function updateChart() {
  const points = history.slice(-60);
  const path = (key, max, y0, height) => points.map((point, index) => {
    const value = point[key];
    if (!Number.isFinite(value)) return null;
    const x = 12 + index * (576 / Math.max(1, points.length - 1));
    const y = y0 + height * (1 - Math.min(max, value) / max);
    return `${index ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`;
  }).filter(Boolean).join(' ');
  byId('temp-line').setAttribute('d', path('temp', 100, 30, 30));
  byId('util-line').setAttribute('d', path('util', 100, 78, 24));
}
function formName(row) {
  const parts = safe(row.suite_version, 160).split('/');
  const name = parts.length >= 3 ? parts.at(-2) : safe(row.suite, 120).replace(/^openclaw-/, '') || parts[0];
  return window.argosWorkspace?.formatSuiteTitle?.(name) || name.replaceAll('-', ' ').replace(/^./, letter => letter.toUpperCase());
}
function overview(row, live, profile) {
  const ring = byId('coverage-ring');
  const summary = byId('round-summary');
  const saved = !live && profile && profile.model === row.model && profile.form === row.suite_version;
  const total = live ? row.total : saved ? profile.total : row.complete ? row.scored_total : null;
  const done = live ? row.completed : saved ? profile.completed : row.scored_total;
  const valid = !live && Number.isInteger(total) && total > 0 && Number.isInteger(done) && done >= 0 && done <= total;
  ring.toggleAttribute('hidden', !valid);
  if (valid) {
    const ratio = done / total * 100;
    byId('coverage-arc').setAttribute('stroke-dasharray', ratio + ' 100');
    ring.classList.toggle('partial', !row.complete);
    ring.setAttribute('aria-label', `${done} of ${total} items attempted`);
    put('ring-value', String(`${done}/${total}`).length > 7 ? `${Math.floor(ratio)}%` : `${done}/${total}`);
    put('ring-label', 'ATTEMPTED');
  }
  const formLabel = byId('form-label');
  formLabel.hidden = live;
  put('form-label', live ? '' : formName(row) || 'Saved evaluation');
  summary.replaceChildren();
  const hasValidScores = isCount(row.scored_total) && row.scored_total > 0 && isCount(row.correct) && row.correct <= row.scored_total;
  summary.hidden = live || !hasValidScores;
  if (summary.hidden) return;
  const values = [['Correct', row.correct], ['Missed', row.scored_total - row.correct]];
  if (valid && !row.complete) values.push(['Unattempted', total - done]);
  else if (Number.isFinite(row.median_latency_seconds)) values.push(['Median time', `${row.median_latency_seconds.toFixed(1)} s`]);
  for (const [label, value] of values) {
    const cell = document.createElement('div');
    const number = document.createElement('strong');
    number.textContent = value;
    cell.append(number, label);
    summary.append(cell);
  }
}
const machineLink = byId('machine-link');
if (machineLink) machineLink.addEventListener('click', () => { byId('machine').open = true; });
if (location.hash === '#machine') byId('machine').open = true;

function showDuel(row, live) {
  const bench = byId('benchmark');
  if (!bench) return;
  const best = live ? row?.prior_best : null;
  bench.hidden = !best;
  if (!best || !row) return;
  const plainModel = tag => window.argosWorkspace?.friendlyModel?.(tag) || safe(tag, 256);
  const delta = row.correct - best.matched;
  put('benchmark-name', `At this point in the best earlier run (${plainModel(best.model)}, ${best.correct} of ${best.total} at the end)`);
  for (const [id, name, value] of [['own', 'This run', row.correct], ['best', 'Best earlier', best.matched]]) {
    const bar = byId(`${id}-bar`);
    bar.max = best.count;
    bar.value = value;
    bar.setAttribute('aria-label', name);
    put(`${id}-count`, `${name} ${value}/${best.count}`);
  }
  const gap = delta ? `${Math.abs(delta)} ${delta > 0 ? 'ahead' : 'behind'}` : 'Tied';
  put('margin', `${gap} after ${best.count} matching ${best.count === 1 ? 'question' : 'questions'} · best of ${best.runs} earlier ${best.runs === 1 ? 'run' : 'runs'}`);
  byId('margin').classList.toggle('behind', delta < 0);
}

function fillMissList(ul, items, cssClass = '') {
  ul.replaceChildren();
  ul.className = cssClass ? `miss-chips ${cssClass}` : 'miss-chips';
  for (const entry of items) {
    const li = document.createElement('li');
    li.textContent = formatMissChip(entry);
    ul.append(li);
  }
}

function renderTroubleSpots(activity, profile) {
  const box = byId('trouble-spots');
  const info = summarizeTroubleSpots(activity, profile);
  // The score line already says how many were missed. Show this only when it can say which ones.
  const useful = info.visible && (info.missedItems.length > 0 || info.heldoutMissedCount > 0);
  box.hidden = !useful;
  if (!useful) return;
  box.dataset.state = info.state;
  put('trouble-summary', info.summary);
  const liveWrap = byId('trouble-live-misses');
  const liveList = byId('trouble-miss-list');
  const moreWrap = byId('trouble-miss-more');
  const moreList = byId('trouble-miss-more-list');
  liveWrap.hidden = !info.missedItems.length;
  if (info.missedItems.length) {
    const inline = info.missedItems.slice(0, 4);
    const overflow = info.missedItems.slice(4);
    fillMissList(liveList, inline);
    moreWrap.hidden = !overflow.length;
    if (overflow.length) {
      put('trouble-miss-more-summary', `Show ${overflow.length} more missed question${overflow.length === 1 ? '' : 's'}`);
      fillMissList(moreList, overflow);
    } else {
      moreWrap.open = false;
      moreList.replaceChildren();
    }
  } else {
    liveList.replaceChildren();
    moreWrap.hidden = true;
    moreWrap.open = false;
    moreList.replaceChildren();
  }
  const noteEl = byId('trouble-note');
  noteEl.hidden = !info.note;
  noteEl.textContent = info.note;
  const savedFold = byId('trouble-saved-fold');
  const savedList = byId('trouble-saved-skills');
  savedList.replaceChildren();
  if (savedFold) savedFold.hidden = !info.savedSkills.length;
  if (info.savedSkills.length) {
    put('trouble-saved-label', `${info.savedLabel} (${info.savedSkills.length} skill${info.savedSkills.length === 1 ? '' : 's'} with misses)`);
    for (const skill of info.savedSkills) {
      const li = document.createElement('li');
      const name = document.createElement('span');
      name.textContent = skill.label + (skill.partial ? ' (partial)' : '');
      const count = document.createElement('strong');
      count.textContent = `${skill.missed} missed (${skill.correct}/${skill.answered})`;
      li.append(name, count);
      savedList.append(li);
    }
  }
}

const etaTracker = createEtaTracker();
document.addEventListener('visibilitychange', () => {
  if (document.hidden) markEtaHidden(etaTracker);
});

const argos = window.argosWorkspace;
const KIND_META = {
  lap: { source: 'Started from Run a test', stopPath: '/api/shakedown/lap/cancel', clockScope: 'Includes the short speed test' },
  queue: { source: 'Started from Test queue', stopPath: '/api/shakedown/queue/cancel', clockScope: 'Full queue time' },
  campaign: { source: 'Started as a campaign', stopPath: '', clockScope: 'Full campaign time' },
  'auto-climb': { source: 'Started by Auto Climb', stopPath: '', clockScope: 'Full session time' },
  'command-run': { source: 'Started outside the app', stopPath: '', clockScope: 'This test’s clock' },
};
let watchHistory = null;
let watchHistoryLoaded = false;
let confirmingStop = false;
let stoppingRun = false;
let stopError = '';
let stopBarDrawn = '';
let lastWatchAnnounced = '';
let lastWatchPayload = null;
let lastActiveRun = null;
let endedNotice = null;
let resolvingEnded = false;

function formatDateLocal(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

function scoreHistoryHref(testKey) {
  if (!argos?.href) return '';
  const dest = new URL(argos.href('lab'), location.href);
  if (testKey) dest.searchParams.set('test', testKey);
  return dest.pathname + dest.search;
}

function renderEndedNotice() {
  const box = byId('watch-ended-box');
  const text = byId('watch-ended-text');
  const link = byId('watch-ended-link');
  const cmpLink = byId('watch-ended-compare');
  if (!box || !text || !link) return;
  box.hidden = !endedNotice;
  if (!endedNotice) return;
  box.dataset.tone = endedNotice.tone || 'warn';
  text.textContent = endedNotice.text;
  if (cmpLink) {
    if (endedNotice.compareBefore && endedNotice.compareAfter && argos?.route?.('lab')) {
      const dest = new URL(argos.href('lab'), location.href);
      if (endedNotice.testKey) dest.searchParams.set('test', endedNotice.testKey);
      dest.searchParams.set('before', endedNotice.compareBefore);
      dest.searchParams.set('after', endedNotice.compareAfter);
      cmpLink.href = dest.pathname + dest.search;
      cmpLink.hidden = false;
    } else {
      cmpLink.hidden = true;
    }
  }
  if (endedNotice.place && argos?.route?.(endedNotice.place)) {
    link.hidden = false;
    link.href = argos.href(endedNotice.place);
    link.textContent = 'See what was decided';
  } else if (endedNotice.testKey && argos?.route?.('lab')) {
    link.hidden = false;
    link.href = scoreHistoryHref(endedNotice.testKey);
    link.textContent = `See ${friendlySuiteText(endedNotice.testKey)} in Score history`;
  } else if (endedNotice.tone === 'done' && argos?.route?.('lab')) {
    link.hidden = false;
    link.href = scoreHistoryHref('');
    link.textContent = 'See Score history';
  } else {
    link.hidden = true;
  }
}

async function resolveEndedRun(ended, recentRows) {
  if (resolvingEnded || !ended) return;
  resolvingEnded = true;
  const testName = friendlySuiteText(ended.title || ended.kind);
  const candidateIds = new Set(ended.runIds || []);
  try {
    if (!phone && ended.kind === 'lap' && argos?.lap) {
      const rec = await argos.lap.get().catch(() => null);
      for (const step of rec?.steps || []) {
        if (step?.kind === 'ability' && step.run_id) candidateIds.add(String(step.run_id));
      }
    } else if (!phone && ended.kind === 'queue') {
      const q = await api('/api/shakedown/queue').catch(() => null);
      for (const entry of q?.entries || []) {
        for (const step of entry?.steps || []) {
          if (step?.kind === 'ability' && step.run_id) candidateIds.add(String(step.run_id));
        }
      }
    }
    await loadWatchHistory();
    const matches = [];
    for (const line of candidateIds.size ? watchHistory?.lines || [] : []) {
      (line.points || []).forEach((point, idx) => { if (point && candidateIds.has(point.run_id)) matches.push({ line, idx }); });
    }
    if (ended.kind === 'campaign' || ended.kind === 'auto-climb') {
      // These hold several runs, and their outcome is a decision, not one of the scores.
      endedNotice = { tone: 'done', text: `The ${ended.kind === 'campaign' ? 'campaign' : 'Auto Climb session'} on ${testName} ended.`, testKey: '', place: 'evolution' };
    } else if (matches.length > 1) {
      const each = matches.map(({ line, idx }) => `${friendlySuiteText(line.test)} ${line.points[idx].correct} of ${line.total}`);
      endedNotice = { tone: 'done', text: `Finished ${matches.length} tests: ${each.join(', ')}.`, testKey: '' };
    } else if (matches.length) {
      const { line, idx } = matches[0];
      const pts = line.points;
      const pt = pts[idx];
      const name = friendlySuiteText(line.test);
      let detail;
      if (pts.length === 1) {
        detail = `${name} — ${pt.correct} of ${line.total}, the first saved run.`;
      } else if (idx > 0) {
        const before = pts.slice(0, idx);
        const ordered = before.every(p => String(p.created || '') <= String(pt.created || ''));
        const bestBefore = Math.max(...before.map(p => Number(p.correct) || 0));
        detail = `${name} — ${pt.correct} of ${line.total}.${ordered ? ` The best run before it was ${bestBefore}.` : ''}`;
      } else {
        detail = `${name} — ${pt.correct} of ${line.total}.`;
      }
      endedNotice = {
        tone: 'done',
        text: `Finished: ${detail}`,
        testKey: line.test,
        compareBefore: idx > 0 ? pts[idx - 1].run_id : '',
        compareAfter: idx > 0 ? pt.run_id : '',
      };
    } else {
      const recentMatch = candidateIds.size
        ? (Array.isArray(recentRows) ? recentRows : []).find(r => r && candidateIds.has(r.run_id))
        : null;
      if (recentMatch && !recentMatch.complete) {
        const name = friendlySuiteText(recentMatch.suite_version || recentMatch.suite);
        const scored = isCount(recentMatch.correct) && isCount(recentMatch.scored_total) && recentMatch.scored_total > 0
          ? ` — ${recentMatch.correct} of ${recentMatch.scored_total} scored` : '';
        endedNotice = {
          tone: 'warn',
          text: `${name} ended without completing${scored}. Not added to Score history.`,
          testKey: argos?.suiteKey?.(recentMatch.suite_version || recentMatch.suite) || '',
        };
      } else if (recentMatch && recentMatch.complete) {
        const name = friendlySuiteText(recentMatch.suite_version || recentMatch.suite);
        const scored = isCount(recentMatch.correct) && isCount(recentMatch.scored_total) && recentMatch.scored_total > 0
          ? ` — ${recentMatch.correct} of ${recentMatch.scored_total}` : '';
        endedNotice = {
          tone: 'done',
          text: `Finished: ${name}${scored}.`,
          testKey: argos?.suiteKey?.(recentMatch.suite_version || recentMatch.suite) || '',
        };
      } else {
        endedNotice = {
          tone: 'warn',
          text: `${testName} ended. No saved result was found for this run.`,
          testKey: '',
        };
      }
    }
  } finally {
    resolvingEnded = false;
  }
  announceWatch(endedNotice.text);
  renderEndedNotice();
  if (endedNotice.testKey) {
    for (const id of ['watch-idle-text', 'watch-idle-history']) { const el = byId(id); if (el) el.hidden = true; }
  }
}

async function loadWatchHistory() {
  try {
    const data = await api('/api/score-history');
    if (data && Array.isArray(data.lines)) {
      watchHistory = data;
      watchHistoryLoaded = true;
    }
  } catch {
    watchHistoryLoaded = true;
  }
  return watchHistory;
}

function friendlyModelText(tag) {
  const clean = safe(tag, 256);
  if (!clean) return '';
  return argos?.friendlyModel?.(clean) || clean;
}

function friendlySuiteText(raw) {
  const clean = safe(raw, 160);
  if (!clean) return 'Test';
  return argos?.formatSuiteTitle?.(clean) || clean.replaceAll('-', ' ').replace(/^./, c => c.toUpperCase());
}

function formatRoughElapsed(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return 'Not reported';
  if (seconds < 60) return 'Under 1 min';
  const totalMin = Math.floor(seconds / 60);
  if (totalMin < 60) return `${totalMin} min`;
  const hours = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  return mins ? `${hours}h ${mins}m` : `${hours}h`;
}

function formatApproxLeft(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return 'Time left not known';
  if (seconds < 90) return 'About 1 minute';
  const mins = Math.round(seconds / 60);
  if (mins < 90) return mins === 1 ? 'About 1 minute' : `About ${mins} minutes`;
  const hours = Math.floor(mins / 60);
  const rem = mins % 60;
  const hWord = hours === 1 ? '1 hour' : `${hours} hours`;
  return rem ? `About ${hWord} ${rem} ${rem === 1 ? 'minute' : 'minutes'}` : `About ${hWord}`;
}

function activityTestKey(activity) {
  if (!activity) return '';
  const fromTitle = argos?.suiteKey?.(activity.title || '') || '';
  if (fromTitle) return fromTitle;
  const fromStage = argos?.suiteKey?.(activity.stage || '') || '';
  return fromStage;
}

function lastTimedRunFor(activity) {
  if (!watchHistory?.lines?.length || !activity?.model) return null;
  const testKey = activityTestKey(activity);
  const norm = argos?.normModel ? argos.normModel(activity.model) : String(activity.model).replace(/^ollama\//i, '').trim();
  if (!testKey || !norm) return null;
  const line = watchHistory.lines.find(l =>
    l.path === 'assistant'
    && String(l.test || '').toLowerCase() === testKey
    && (argos?.normModel ? argos.normModel(l.model) : String(l.model || '').replace(/^ollama\//i, '').trim()) === norm
  );
  if (!line?.points?.length) return null;
  for (let i = line.points.length - 1; i >= 0; i--) {
    const pt = line.points[i];
    if (Number.isFinite(pt?.seconds) && pt.seconds > 0) {
      return { line, point: pt, seconds: pt.seconds };
    }
  }
  return null;
}

let watchCampaign = null;

function computeLiveEta(activity, nowMs, { hasConflict = false, recovery = false } = {}) {
  const tracked = updateEtaTracker(etaTracker, hasConflict ? null : activity, nowMs, { hasConflict, recovery });
  if (hasConflict) return { text: 'No estimate', note: 'Paused during conflicting status' };
  if (recovery) return { text: 'No estimate', note: 'Waiting for recovery' };
  if (!activity) return { text: '—', note: '' };
  if (isBlockedPhase(activity)) return { text: 'No estimate', note: blockedReason(activity) };
  if (isSpeedActivity(activity)) return { text: 'No estimate', note: 'Short speed test runs first' };

  const done = isCount(activity.completed) ? activity.completed : null;
  const total = isCount(activity.total) && activity.total > 0 ? activity.total : null;
  const elapsed = Number.isFinite(activity.elapsed_seconds) && activity.elapsed_seconds >= 0 ? activity.elapsed_seconds : null;
  if (done === null || total === null) return { text: 'Time left not known', note: 'Waiting for question count' };
  if (done >= total) return { text: 'Finishing up', note: 'All questions sent' };

  const prior = lastTimedRunFor(activity);
  const singleTestClock = activity.kind === 'command-run' || activity.kind === 'lap';
  // The others hold several tests, so an estimate covers only the one being asked now.
  const scope = singleTestClock ? '' : 'This test only. ';

  if (done >= 5) {
    if (tracked.text && tracked.text !== '—') {
      const clean = tracked.text
        .replace(/^Under ~1 min.*/, 'About 1 minute')
        .replace(/^~(\d+) min \(est\.\)$/, (_, m) => m === '1' ? 'About 1 minute' : `About ${m} minutes`)
        .replace(/^~(\d+)–(\d+) min \(est\.\)$/, 'About $1–$2 minutes');
      return { text: clean, note: scope + 'From this run’s pace' };
    }
    if (singleTestClock && elapsed !== null && elapsed > 0) {
      const rem = (elapsed / done) * (total - done);
      return { text: formatApproxLeft(rem), note: 'From this run’s pace' };
    }
    if (prior) {
      const dur = argos?.formatDuration ? argos.formatDuration(prior.seconds) : formatApproxLeft(prior.seconds).toLowerCase();
      return { text: formatApproxLeft(prior.seconds), note: `${scope}Based on last run (${dur})` };
    }
    return { text: 'Time left not known', note: 'Learning this run’s pace' };
  }

  if (prior) {
    const dur = argos?.formatDuration ? argos.formatDuration(prior.seconds) : formatApproxLeft(prior.seconds).toLowerCase();
    if (singleTestClock && elapsed !== null && elapsed >= prior.seconds) {
      return { text: 'Longer than last run', note: `Last run took ${dur}` };
    }
    const rem = singleTestClock && elapsed !== null ? Math.max(60, prior.seconds - elapsed) : prior.seconds;
    return { text: formatApproxLeft(rem), note: `${scope}Based on last run (${dur})` };
  }
  return { text: 'Time left not known', note: 'No earlier timed run for this test and model' };
}

// Where a campaign is, from counts the host reports. Null when there is nothing true to say.
function campaignProgress(campaign) {
  if (!campaign || !isCount(campaign.run) || !isCount(campaign.runs) || campaign.run < 1 || campaign.run > campaign.runs) return null;
  const share = isCount(campaign.completed) && isCount(campaign.total) && campaign.total > 0
    ? Math.min(1, campaign.completed / campaign.total) : 0;
  const left = Number.isFinite(campaign.seconds_left) && campaign.seconds_left > 0
    ? `${formatApproxLeft(campaign.seconds_left)} left for the whole campaign. It can end sooner.` : '';
  return {
    line: `Run ${campaign.run} of up to ${campaign.runs}: ${campaign.changed ? 'testing a change Argos made to its own instructions' : 'measuring before Argos changes anything'}`,
    fills: Array.from({length: campaign.runs}, (_, i) => i + 1 < campaign.run ? 1 : i + 1 === campaign.run ? share : 0),
    left,
  };
}

function renderCampaign(activity) {
  const box = byId('campaign-now');
  const found = activity?.kind === 'campaign' ? campaignProgress(watchCampaign) : null;
  box.hidden = !found;
  if (!found) return;
  put('campaign-line', found.line);
  put('campaign-left', found.left);
  const track = byId('campaign-track');
  track.setAttribute('aria-label', found.line);
  track.replaceChildren(...found.fills.map((fill) => {
    const cell = document.createElement('span');
    cell.style.setProperty('--fill', `${Math.round(fill * 100)}%`);
    return cell;
  }));
}

// Shares of the answered questions, so the bar can show right and missed apart.
function answeredShares(scores) {
  const {done, graded, correct} = scores;
  if (!done || correct === null || graded === null || correct > graded || graded > done) return {right: 100, graded: 100};
  return {right: correct / done * 100, graded: graded / done * 100};
}

function earlierRunsText(activity, line) {
  const scores = (line?.points || []).map(p => p?.correct).filter(isCount);
  if (!scores.length || !isCount(line.total) || line.total !== activity?.total) return '';
  const low = Math.min(...scores), high = Math.max(...scores);
  const range = low === high ? `${low}` : `${low} to ${high}`;
  return scores.length === 1 ? `The run before this one finished with ${range} of ${line.total}.`
    : `The ${scores.length} runs before this one finished with ${range} of ${line.total}.`;
}

function announceWatch(text) {
  const el = byId('watch-live-announcer');
  if (!el || !text || text === lastWatchAnnounced) return;
  lastWatchAnnounced = text;
  el.textContent = text;
}

function renderStopBar(activity) {
  const bar = byId('watch-stop-bar');
  if (!bar) return;
  const meta = activity ? (KIND_META[activity.kind] || KIND_META['command-run']) : null;
  const canStop = Boolean(!phone && activity && meta?.stopPath && !/cancel/i.test(String(activity.state || '')));
  const key = JSON.stringify([activity?.kind || '', activity?.state || '', canStop, confirmingStop, stoppingRun, stopError]);
  if (key === stopBarDrawn) return;
  stopBarDrawn = key;
  const held = bar.contains(document.activeElement) ? document.activeElement.textContent : null;
  bar.replaceChildren();
  if (!activity) return;

  if (stopError) {
    const errEl = document.createElement('p');
    errEl.className = 'watch-stop-error';
    errEl.textContent = stopError;
    bar.append(errEl);
  }
  if (activity.kind === 'command-run') {
    const note = document.createElement('p');
    note.className = 'watch-stop-note';
    note.textContent = 'Started outside the app (for example, a baseline script). It can’t be stopped from here.';
    bar.append(note);
    return;
  }
  if (phone) {
    const note = document.createElement('p');
    note.className = 'watch-stop-note';
    note.textContent = `${meta.source}. You can’t stop tests from a phone.`;
    bar.append(note);
    return;
  }
  if (!meta.stopPath) {
    const note = document.createElement('p');
    note.className = 'watch-stop-note';
    note.textContent = `${meta.source}. It can’t be stopped from this page.`;
    if (activity.kind === 'campaign' && argos?.route?.('selfImprove')) {
      const link = document.createElement('a');
      link.href = argos.href('selfImprove');
      link.textContent = 'Open the campaign controls';
      note.append(' ', link);
    }
    bar.append(note);
    return;
  }
  if (/cancel/i.test(String(activity.state || ''))) {
    const note = document.createElement('p');
    note.className = 'watch-stop-note';
    note.textContent = 'Stopping the test…';
    bar.append(note);
    return;
  }
  if (!canStop) return;

  if (confirmingStop) {
    const box = document.createElement('div');
    box.className = 'watch-stop-confirm';
    const prompt = document.createElement('p');
    prompt.textContent = 'Stop this test? Progress so far will not be saved as a complete run.';
    const actions = document.createElement('div');
    actions.className = 'watch-stop-actions';
    const yes = document.createElement('button');
    yes.type = 'button';
    yes.className = 'adv-btn adv-btn-danger';
    yes.textContent = stoppingRun ? 'Stopping…' : 'Stop test';
    yes.disabled = stoppingRun;
    yes.addEventListener('click', () => handleStopRun(activity, meta.stopPath));
    const no = document.createElement('button');
    no.type = 'button';
    no.className = 'adv-btn';
    no.textContent = 'Keep running';
    no.disabled = stoppingRun;
    no.addEventListener('click', () => {
      confirmingStop = false;
      stopError = '';
      renderStopBar(activity);
    });
    actions.append(yes, no);
    box.append(prompt, actions);
    bar.append(box);
  } else {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'adv-btn adv-btn-danger';
    btn.textContent = 'Stop test';
    btn.addEventListener('click', () => {
      confirmingStop = true;
      stopError = '';
      renderStopBar(activity);
    });
    bar.append(btn);
  }
  if (held !== null) {
    const next = [...bar.querySelectorAll('button')].find(b => !b.disabled && b.textContent === held) || bar.querySelector('button:not(:disabled)');
    if (next) next.focus({ preventScroll: true });
  }
}

async function handleStopRun(activity, path) {
  if (stoppingRun || phone || !path) return;
  stoppingRun = true;
  stopError = '';
  renderStopBar(activity);
  try {
    const headers = token ? { 'X-Argos-Token': token } : {};
    const response = await fetch(path, { method: 'POST', headers, cache: 'no-store' });
    if (!response.ok) {
      let msg = 'Could not stop the test right now.';
      try {
        const body = await response.json();
        if (body?.error) msg = body.error;
      } catch {}
      throw new Error(msg);
    }
    confirmingStop = false;
    announceWatch('Stopping the test.');
    await refresh();
  } catch (err) {
    stopError = `${err?.message || 'Could not stop the test.'} Check status and try again.`;
    announceWatch(stopError);
  } finally {
    stoppingRun = false;
    renderStopBar(lastWatchPayload?.activity || null);
  }
}

function syncFoldEmpty(detailsId, emptyRowId, statusId, isEmpty, activeText, emptyText) {
  const details = byId(detailsId);
  const emptyRow = byId(emptyRowId);
  const statusEl = byId(statusId);
  if (statusEl) statusEl.textContent = isEmpty ? emptyText : activeText;
  if (details) {
    if (isEmpty) details.open = false;
    details.hidden = isEmpty;
  }
  if (emptyRow) emptyRow.hidden = !isEmpty;
}

function showWatch(data, nowMs = Date.now()) {
  lastWatchPayload = data;
  const activity = data?.activity || null;
  const conflicts = Array.isArray(data?.concurrent) ? data.concurrent : [];
  const alert = byId('concurrent-alert');
  const state = byId('watch-state');
  const recovery = data?.recovery_required === true && !activity && !conflicts.length;
  if (!activity) {
    confirmingStop = false;
    stopError = '';
    if (lastActiveRun && !conflicts.length) {
      const ended = lastActiveRun;
      lastActiveRun = null;
      resolveEndedRun(ended, data?.recent_results);
    }
  } else {
    endedNotice = null;
    const nextIds = new Set(lastActiveRun && lastActiveRun.kind === activity.kind && lastActiveRun.title === activity.title
      ? lastActiveRun.runIds : []);
    if (typeof activity.run_id === 'string' && activity.run_id.trim()) nextIds.add(activity.run_id.trim());
    lastActiveRun = { kind: activity.kind, title: activity.title || activity.label, model: activity.model || '', runIds: [...nextIds] };
  }
  renderEndedNotice();

  const activityState = String(activity?.state || '');
  const isCancelling = Boolean(activity && /cancel/i.test(activityState));
  const isWaiting = Boolean(activity && /(?:^|[\s:_\-/])wait(?:ing)?(?:$|[\s:_\-/])/i.test(activityState));
  const isPaused = Boolean(activity && /(?:^|[\s:_\-/])(?:paused?|held)(?:$|[\s:_\-/])/i.test(activityState));
  state.textContent = recovery ? 'Needs recovery' : conflicts.length ? 'Conflict'
    : isCancelling ? 'Stopping' : isWaiting ? 'Waiting' : isPaused ? 'Paused' : activity ? 'Running' : 'Idle';
  state.className = recovery || conflicts.length || isCancelling || isWaiting || isPaused ? 'adv-badge warning' : activity ? 'adv-badge active' : 'adv-badge';
  state.dataset.tone = recovery || conflicts.length || isCancelling || isWaiting || isPaused ? 'warn' : activity ? 'pass' : 'neutral';

  const answerEl = byId('monitor-answer');
  const idleRow = byId('watch-idle-row');
  const idleText = byId('watch-idle-text');
  const idleHistory = byId('watch-idle-history');
  const ctaLink = byId('monitor-cta-link');
  const canRunTest = Boolean(argos?.route?.('evaluate'));
  if (ctaLink && canRunTest) {
    ctaLink.href = argos.href('evaluate');
  }
  const latestSaved = Array.isArray(data?.recent_results) && data.recent_results.length ? data.recent_results[0] : null;
  const runHead = byId('watch-run-head');
  if (answerEl) {
    if (recovery) {
      answerEl.textContent = 'A previous test stopped early and needs recovery on the desktop before starting another.';
    } else if (conflicts.length) {
      answerEl.textContent = 'More than one test controller says it is active. Progress is hidden until that clears up.';
    } else if (activity) {
      const testName = friendlySuiteText(activity.title || activity.label);
      const who = friendlyModelText(activity.model) || 'A model';
      const meta = KIND_META[activity.kind] || KIND_META['command-run'];
      answerEl.textContent = `Testing ${who}: ${testName}. ${meta.source}.`;
    } else if (latestSaved) {
      answerEl.textContent = 'No test is running right now.';
    } else {
      answerEl.textContent = canRunTest
        ? 'No test is running and no saved results exist yet.'
        : 'No test is running right now.';
    }
  }
  const showIdle = !activity && !conflicts.length && !recovery;
  if (idleRow) idleRow.hidden = !showIdle;
  if (showIdle && idleText) {
    if (latestSaved) {
      const who = friendlyModelText(latestSaved.model) || 'a model';
      const what = friendlySuiteText(latestSaved.suite_version || latestSaved.suite);
      const score = isCount(latestSaved.correct) && isCount(latestSaved.scored_total) && latestSaved.scored_total > 0
        ? `${latestSaved.complete ? '' : 'partial '}${latestSaved.correct} of ${latestSaved.scored_total}` : '';
      const when = formatDateLocal(latestSaved.created);
      idleText.textContent = `Last result: ${what} with ${who}${score ? ` — ${score}` : ''}${when ? ` (${when})` : ''}.`;
      if (idleHistory && argos?.route?.('lab')) {
        idleHistory.hidden = false;
        idleHistory.href = scoreHistoryHref(argos?.suiteKey?.(latestSaved.suite_version || latestSaved.suite) || '');
      }
    } else {
      idleText.textContent = canRunTest
        ? 'No saved results yet. Start one on Run a test to follow it here.'
        : 'No saved results yet. Start a test on your desktop computer to follow it here.';
      if (idleHistory) idleHistory.hidden = true;
    }
    if (ctaLink) ctaLink.hidden = !canRunTest;
  }

  alert.hidden = !conflicts.length;
  alert.textContent = conflicts.length
    ? `More than one controller reports active: ${conflicts.map(row => safe(row.label, 80)).join(', ')}. Progress is withheld until the host state is clear.`
    : '';
  const lastLine = byId('watch-idle-text');
  if (lastLine) lastLine.hidden = Boolean(endedNotice?.testKey);  // The notice above already gives this result.
  if (idleHistory && endedNotice?.testKey) idleHistory.hidden = true;
  showDuel(conflicts.length ? null : activity, !!activity);
  byId('running-details').hidden = !activity;
  if (runHead) runHead.hidden = !activity && !conflicts.length && !recovery;
  byId('activity-stage').hidden = !activity && !conflicts.length && !recovery;
  put('watch-note', 'Prompts and answers stay on this computer.');

  const eta = computeLiveEta(conflicts.length ? null : activity, nowMs, {
    hasConflict: Boolean(conflicts.length),
    recovery,
  });

  if (!activity && !conflicts.length) {
    put('watch-source', recovery ? 'Needs attention' : '');
    put('activity-title', recovery ? 'A test needs recovery' : 'No test running right now');
    byId('activity-title').classList.toggle('blocked', recovery);
    byId('watch-raw-title').hidden = true;
    put('watch-model-name', '');
    byId('watch-model-tag').hidden = true;
    put('activity-stage', recovery
      ? 'Review the stopped test on the desktop before starting another.'
      : 'Nothing is running right now.');
    put('watch-question-line', '—');
    put('watch-score-line', '—');
    put('live-item', '—');
    put('live-clock', '—');
    put('live-clock-scope', '');
    put('live-eta', '—');
    put('live-eta-note', '');
    put('live-phase', recovery ? 'Blocked' : 'Idle');
    put('pass-streak', '—');
    put('miss-streak', '—');
    byId('trouble-spots').hidden = true;
    byId('watch-campaign-caveat').hidden = true;
    renderStopBar(null);
    const bar = byId('run-progress'); bar.max = 1; bar.value = 0; bar.removeAttribute('aria-valuetext');
  } else if (activity) {
    const scores = formatScoreFields(activity);
    const meta = KIND_META[activity.kind] || KIND_META['command-run'];
    const friendlyTest = friendlySuiteText(activity.title || activity.label);
    const rawTitle = safe(activity.title, 160);
    const friendlyModel = friendlyModelText(activity.model) || (activity.last_step_model ? `Last step · ${friendlyModelText(activity.last_step_model)}` : 'Model not reported');
    const rawModel = safe(activity.model || activity.last_step_model, 256);

    byId('activity-title').classList.remove('blocked');
    put('watch-source', meta.source);
    put('activity-title', friendlyTest);
    const rawTitleEl = byId('watch-raw-title');
    if (rawTitleEl) {
      const plain = (text) => text.toLowerCase().replace(/^ability\W+/, '').replace(/[^a-z0-9]+/g, ' ').trim();
      const key = argos?.suiteKey?.(rawTitle) || '';
      rawTitleEl.hidden = !rawTitle || plain(rawTitle) === plain(friendlyTest) || (Boolean(key) && friendlySuiteText(key) === friendlyTest);
      rawTitleEl.textContent = rawTitle;
    }
    put('watch-model-name', friendlyModel);
    const rawModelEl = byId('watch-model-tag');
    if (rawModelEl) {
      rawModelEl.hidden = !rawModel || rawModel === friendlyModel;
      rawModelEl.textContent = rawModel;
    }

    // The campaign strip and the question count already say this.
    const stageClean = safe(activity.stage === 'evaluation-question' ? '' : activity.stage, 120).replaceAll('-', ' ').replaceAll(':', ' · ').trim();
    const rawNorm = rawTitle.replaceAll('-', ' ').replaceAll(':', ' · ').trim().toLowerCase();
    const stageEl = byId('activity-stage');
    if (stageEl) {
      const showStage = Boolean(stageClean)
        && stageClean.toLowerCase() !== friendlyTest.toLowerCase()
        && !rawNorm.includes(stageClean.toLowerCase());
      stageEl.textContent = showStage ? stageClean : '';
      stageEl.hidden = !showStage;
    }

    renderCampaign(activity);
    const speed = isSpeedActivity(activity);
    let qLine;
    if (scores.done !== null && scores.total !== null) {
      const qNum = scores.done < scores.total ? scores.done + 1 : scores.total;
      if (speed) qLine = scores.done >= scores.total ? `${scores.total} of ${scores.total} steps done` : `Step ${qNum} of ${scores.total}`;
      else qLine = scores.done >= scores.total ? `${scores.total} of ${scores.total} done` : `Question ${qNum} of ${scores.total}`;
    } else if (scores.done !== null) {
      qLine = speed ? `Step ${scores.done}` : `${scores.done} answered`;
    } else {
      qLine = 'Progress not reported';
    }
    let sLine;
    if (speed) sLine = 'No score (speed test)';
    else if (scores.graded === 0) sLine = 'No graded answers yet';
    else if (scores.correct !== null) {
      const missed = scores.graded !== null && scores.graded >= scores.correct ? scores.graded - scores.correct : null;
      sLine = `${scores.correct} right` + (missed === null ? ' so far' : `, ${missed} missed`) + (scores.graded !== null && scores.done !== null && scores.graded < scores.done ? ` · ${scores.graded} graded` : '');
    } else {
      sLine = 'Score not reported';
    }

    put('watch-question-line', qLine);
    put('watch-score-line', sLine);
    put('live-clock', formatRoughElapsed(activity.elapsed_seconds));
    put('live-clock-scope', meta.clockScope || '');
    put('live-eta', eta.text);
    put('live-eta-note', eta.note);

    const current = activity.current || {};
    const curParts = current.partition === 'heldout'
      ? ['Held-out question', safeId(current.category, 40, true)].filter(Boolean)
      : [safeId(current.item_id, 64, false), safeId(current.category, 40, true)].filter(Boolean);
    const curState = safeId(current.state, 32, false);
    if (curParts.length === 1) curParts[0] = curParts[0].replace(/^[a-z](?=[a-z -]*$)/, c => c.toUpperCase());
    put('live-item', curParts.join(' · ') || (speed ? 'Speed check' : 'Between questions'));
    const stateLabel = safe(activity.state, 80).replaceAll('-', ' ') || 'running';
    const doing = { asking: 'Answering', thinking: 'Answering', scored: 'Scored', grading: 'Checking the answer' }[curState] || curState;
    put('live-phase', [stateLabel === 'running' && doing ? '' : stateLabel.replace(/^./, (c) => c.toUpperCase()), doing].filter(Boolean).join(' · '));
    put('pass-streak', isCount(activity.pass_streak) ? activity.pass_streak : '—');
    put('miss-streak', isCount(activity.miss_streak) ? activity.miss_streak : '—');
    byId('pass-streak-chip').hidden = !(activity.pass_streak >= 2);
    byId('miss-streak-chip').hidden = !(activity.miss_streak >= 2);
    const earlier = byId('benchmark').hidden && !speed ? earlierRunsText(activity, lastTimedRunFor(activity)?.line) : '';
    put('watch-earlier', earlier);
    byId('watch-earlier').hidden = !earlier;

    const bar = byId('run-progress');
    bar.max = scores.total || 1;
    bar.value = scores.total && scores.done !== null ? Math.min(scores.done, scores.total) : 0;
    bar.setAttribute('aria-valuetext', `${qLine}, ${sLine}`);
    const shares = speed ? {right: 100, graded: 100} : answeredShares(scores);
    bar.style.setProperty('--right', `${shares.right}%`);
    bar.style.setProperty('--graded', `${shares.graded}%`);

    const caveatEl = byId('watch-campaign-caveat');
    if (caveatEl) {
      if (activity.kind === 'campaign' || activity.kind === 'auto-climb') {
        caveatEl.hidden = false;
        caveatEl.textContent = activity.kind === 'campaign'
          ? 'Questions held out from practice (held-out questions) stay hidden during and after the run.'
          : 'Questions held out from practice (held-out questions) stay hidden.';
      } else {
        caveatEl.hidden = true;
      }
    }

    if (scores.done !== null && (scores.done === 0 || scores.done % 5 === 0 || scores.done === scores.total)) {
      announceWatch(`${friendlyTest}: ${qLine}, ${sLine}.`);
    }
    renderTroubleSpots(activity, data?.profile);
    renderStopBar(activity);
  } else {
    byId('activity-title').classList.add('blocked');
    put('watch-source', 'Conflict');
    put('activity-title', 'Multiple active tests reported');
    byId('watch-raw-title').hidden = true;
    put('watch-model-name', '');
    byId('watch-model-tag').hidden = true;
    put('activity-stage', 'Progress is hidden until only one test controller reports active.');
    byId('activity-stage').hidden = false;
    put('watch-question-line', '—');
    put('watch-score-line', '—');
    put('live-item', 'Withheld');
    put('live-clock', '—');
    put('live-clock-scope', '');
    put('live-eta', eta.text);
    put('live-eta-note', eta.note);
    put('live-phase', 'Needs review');
    put('pass-streak', '—');
    put('miss-streak', '—');
    byId('trouble-spots').hidden = true;
    byId('watch-campaign-caveat').hidden = true;
    renderStopBar(null);
    const bar = byId('run-progress'); bar.max = 1; bar.value = 0; bar.removeAttribute('aria-valuetext');
  }
  showSkills(data?.profile, data?.exams);
  showInsights(data?.comparison);
  showComparison(data?.comparison, data?.recent_results);
  showRecent(data?.recent_results);
  const recentFold = byId('recent-details');
  if (recentFold && !recentFold.dataset.userToggled) {
    recentFold.dataset.syncing = '1';
    recentFold.open = !activity;
  }
  const recentSum = byId('recent-summary-status');
  if (recentSum) {
    if (activity && latestSaved) {
      const sc = isCount(latestSaved.correct) && isCount(latestSaved.scored_total) && latestSaved.scored_total > 0
        ? ` ${latestSaved.correct}/${latestSaved.scored_total}` : '';
      recentSum.textContent = `Last: ${friendlySuiteText(latestSaved.suite_version || latestSaved.suite)}${sc}`;
    } else {
      recentSum.textContent = latestSaved ? 'Select a test for score history' : 'No saved results yet';
    }
  }
}

let insightsState = {signature: '', model: '', suiteId: '', failCategory: 'all', failOutcome: 'all', data: null};
const SERIES_COLORS = ['#63f5df', '#b2a6ff', '#f0ba73', '#8cc5ff', '#ff9db2'];
const SERIES_DASHES = ['', '6 4', '2 3', '8 3 2 3'];

function formatShortDate(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? 'Unknown' : d.toLocaleDateString(undefined, {month: 'short', day: 'numeric'});
}

function formatTrendPointLabels(runs) {
  const dayKey = d => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
  const dayCounts = new Map();
  for (const r of runs) {
    const d = new Date(r?.created || '');
    if (Number.isNaN(d.getTime())) continue;
    const k = dayKey(d);
    dayCounts.set(k, (dayCounts.get(k) || 0) + 1);
  }
  return runs.map(r => {
    const d = new Date(r?.created || '');
    if (Number.isNaN(d.getTime())) return 'Unknown';
    const datePart = d.toLocaleDateString(undefined, {month: 'short', day: 'numeric'});
    if ((dayCounts.get(dayKey(d)) || 0) > 1) {
      const timePart = d.toLocaleTimeString(undefined, {hour: 'numeric', minute: '2-digit'});
      return `${datePart}, ${timePart}`;
    }
    return datePart;
  });
}

function renderTrendChart(svgHost, legendHost, listHost, suiteEntry) {
  svgHost.replaceChildren();
  legendHost.replaceChildren();
  listHost.replaceChildren();
  const seriesList = suiteEntry.seriesList;
  const total = suiteEntry.itemCount || 1;
  const allPoints = seriesList.flatMap(s => s.runs.map((r, i) => ({
    run: r,
    series: s,
    delta: s.status === 'matched' && i > 0 ? r.correct - s.runs[i - 1].correct : null,
  })));
  allPoints.sort((a, b) => compareRunTime(a.run) - compareRunTime(b.run));
  const pointLabels = formatTrendPointLabels(allPoints.map(p => p.run));
  allPoints.forEach((p, idx) => { p.label = pointLabels[idx]; });

  const primary = seriesList[0];
  if (primary.status === 'matched' && primary.runs.length >= 2) {
    const dText = primary.delta >= 0 ? `+${primary.delta}` : `${primary.delta}`;
    put('trend-summary', `${primary.latest.correct}/${total} · Δ ${dText} · range ${primary.min}–${primary.max}`);
  } else if (primary.status === 'unknown') {
    put('trend-summary', `${primary.latest.correct}/${total} · unverified settings`);
  } else {
    put('trend-summary', `${primary.latest.correct}/${total} · single run`);
  }
  const hasMultiple = seriesList.length > 1;
  put('trend-note', hasMultiple
    ? `${seriesList.length} separate series shown (changed or unknown settings are never blended). Up to 8 recent runs per suite.`
    : (primary.status === 'matched'
      ? `${primary.label} · ${primary.runs.length} run${primary.runs.length === 1 ? '' : 's'} oldest → newest. Up to 8 recent runs per suite.`
      : 'Settings or instructions unknown — shown as separate point(s), no trend line pooled.'));

  const W = 360, H = 152, PL = 34, PR = 18, PT = 16, PB = 30;
  const pw = W - PL - PR, ph = H - PT - PB;
  const svgNS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('class', 'trend-svg');
  svg.setAttribute('role', 'img');
  const ariaPts = allPoints.map(p => `${p.label}: ${p.run.correct}/${total}`).join(', ');
  svg.setAttribute('aria-label', `${suiteEntry.suiteName} chronological scores for ${suiteEntry.latestRun.model}: ${ariaPts}`);

  const yFracs = total >= 2 ? [0, 0.5, 1] : [0, 1];
  for (const frac of yFracs) {
    const y = PT + ph * (1 - frac);
    const grid = document.createElementNS(svgNS, 'line');
    grid.setAttribute('x1', String(PL));
    grid.setAttribute('x2', String(W - PR));
    grid.setAttribute('y1', y.toFixed(1));
    grid.setAttribute('y2', y.toFixed(1));
    grid.setAttribute('class', 'trend-grid');
    svg.append(grid);
    const lbl = document.createElementNS(svgNS, 'text');
    lbl.setAttribute('x', String(PL - 7));
    lbl.setAttribute('y', (y + 4).toFixed(1));
    lbl.setAttribute('text-anchor', 'end');
    lbl.setAttribute('class', 'trend-axis');
    lbl.textContent = String(Math.round(total * frac));
    svg.append(lbl);
  }

  const indexOfRun = new Map(allPoints.map((p, idx) => [p.run.run_id, idx]));
  const xFor = idx => allPoints.length <= 1 ? PL + pw / 2 : PL + (idx / (allPoints.length - 1)) * pw;
  const yFor = val => PT + ph * (1 - Math.max(0, Math.min(total, val)) / total);

  seriesList.forEach((s, si) => {
    const color = s.status === 'unknown' ? '#f0ba73' : SERIES_COLORS[si % SERIES_COLORS.length];
    const dash = s.status === 'unknown' ? '2 3' : SERIES_DASHES[si % SERIES_DASHES.length];
    const chip = document.createElement('span');
    chip.className = 'trend-chip';
    const sw = document.createElement('i');
    sw.style.background = color;
    chip.append(sw, s.label);
    legendHost.append(chip);

    if (s.status === 'matched' && s.runs.length >= 2) {
      const d = s.runs.map((r, ri) => `${ri ? 'L' : 'M'}${xFor(indexOfRun.get(r.run_id)).toFixed(1)} ${yFor(r.correct).toFixed(1)}`).join(' ');
      const path = document.createElementNS(svgNS, 'path');
      path.setAttribute('d', d);
      path.setAttribute('class', 'trend-line');
      path.setAttribute('stroke', color);
      if (dash) path.setAttribute('stroke-dasharray', dash);
      svg.append(path);
    }
    for (const r of s.runs) {
      const cx = xFor(indexOfRun.get(r.run_id));
      const cy = yFor(r.correct);
      const dot = document.createElementNS(svgNS, 'circle');
      dot.setAttribute('cx', cx.toFixed(1));
      dot.setAttribute('cy', cy.toFixed(1));
      dot.setAttribute('r', '4.6');
      dot.setAttribute('fill', color);
      dot.setAttribute('stroke', '#070d15');
      dot.setAttribute('stroke-width', '1.4');
      svg.append(dot);
    }
  });
  if (allPoints.length) {
    const firstLbl = document.createElementNS(svgNS, 'text');
    firstLbl.setAttribute('x', String(allPoints.length === 1 ? (PL + pw / 2) : PL));
    firstLbl.setAttribute('y', String(H - 8));
    if (allPoints.length === 1) firstLbl.setAttribute('text-anchor', 'middle');
    firstLbl.setAttribute('class', 'trend-axis');
    firstLbl.textContent = allPoints[0].label;
    svg.append(firstLbl);
    if (allPoints.length > 1) {
      const lastLbl = document.createElementNS(svgNS, 'text');
      lastLbl.setAttribute('x', String(W - PR));
      lastLbl.setAttribute('y', String(H - 8));
      lastLbl.setAttribute('text-anchor', 'end');
      lastLbl.setAttribute('class', 'trend-axis');
      lastLbl.textContent = allPoints.at(-1).label;
      svg.append(lastLbl);
    }
  }
  svgHost.append(svg);
  legendHost.hidden = seriesList.length === 0;

  for (const pt of allPoints) {
    const li = document.createElement('li');
    const dateEl = document.createElement('span');
    dateEl.className = 't-date';
    dateEl.textContent = pt.label;
    const serEl = document.createElement('span');
    serEl.className = 't-series';
    serEl.textContent = pt.series.label;
    const scoreEl = document.createElement('span');
    scoreEl.className = 't-score';
    const dStr = pt.delta === null ? '' : (pt.delta >= 0 ? ` (+${pt.delta})` : ` (${pt.delta})`);
    scoreEl.textContent = `${pt.run.correct}/${total}${dStr}`;
    li.append(dateEl, serEl, scoreEl);
    listHost.append(li);
  }
}

function syncSelectOptions(selectEl, items) {
  const sameValues = selectEl.options.length === items.length
    && items.every((item, i) => selectEl.options[i].value === item.value);
  if (sameValues) {
    items.forEach((item, i) => {
      if (selectEl.options[i].textContent !== item.text) selectEl.options[i].textContent = item.text;
    });
    return;
  }
  selectEl.replaceChildren();
  for (const item of items) {
    const opt = document.createElement('option');
    opt.value = item.value;
    opt.textContent = item.text;
    selectEl.append(opt);
  }
}

function renderExplorer(group, model) {
  const catSel = byId('explorer-category');
  const outSel = byId('explorer-outcome');
  const resEl = byId('explorer-results');
  const cats = [...new Set((group?.item_categories || []).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const wantedCat = cats.includes(insightsState.failCategory) ? insightsState.failCategory : 'all';
  insightsState.failCategory = wantedCat;
  syncSelectOptions(catSel, [{value: 'all', text: 'All categories'}, ...cats.map(c => ({value: c, text: c}))]);
  catSel.value = wantedCat;
  outSel.value = insightsState.failOutcome;

  const data = buildFailureExplorer(group, model, {category: insightsState.failCategory, outcome: insightsState.failOutcome});
  put('explorer-note', data.seriesNote);
  const shownPractice = data.mode === 'series'
    ? data.recurring.length + data.changed.length
    : data.latestMisses.length;
  const shownHeldout = data.heldout.recurring + data.heldout.changed + data.heldout.latest;
  const shownUnknown = data.unknown.recurring + data.unknown.changed + data.unknown.latest;
  const summaryParts = [`${shownPractice} practice`];
  if (shownHeldout > 0) summaryParts.push(`${shownHeldout} heldout hidden`);
  if (shownUnknown > 0) summaryParts.push(`${shownUnknown} unverified partition hidden`);
  if (shownHeldout === 0 && shownUnknown === 0) summaryParts.push('0 heldout hidden');
  put('explorer-summary', summaryParts.join(' · '));
  resEl.replaceChildren();

  const hiddenAggregateNote = (heldCount, unkCount, singular, plural) => {
    const bits = [];
    if (heldCount > 0) bits.push(`${heldCount} heldout ${heldCount === 1 ? singular : plural} (IDs and text hidden).`);
    if (unkCount > 0) bits.push(`${unkCount} ${unkCount === 1 ? singular : plural} with unverified partition (IDs hidden).`);
    return bits.join(' ');
  };

  const appendGroup = (title, items, extraNote = '', chipClass = '') => {
    const box = document.createElement('div');
    box.className = 'explorer-group';
    const heading = document.createElement('strong');
    heading.textContent = title;
    box.append(heading);
    if (items.length) {
      const ul = document.createElement('ul');
      ul.className = chipClass ? `miss-chips ${chipClass}` : 'miss-chips';
      for (const item of items) {
        const li = document.createElement('li');
        const bits = [item.item_id];
        if (item.category) bits.push(item.category);
        bits.push(item.outcomeText);
        if (data.mode === 'series') bits.push(`${item.missCount}/${item.runCount} missed`);
        if (item.direction) bits.push(item.direction);
        li.textContent = bits.join(' · ');
        ul.append(li);
      }
      box.append(ul);
    } else if (!extraNote) {
      const empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'No matching practice misses.';
      box.append(empty);
    }
    if (extraNote) {
      const p = document.createElement('p');
      p.className = 'muted';
      p.textContent = extraNote;
      box.append(p);
    }
    resEl.append(box);
  };

  if (data.mode === 'series') {
    appendGroup(
      `Recurring misses (missed all ${data.runCount}/${data.runCount} matched runs)`,
      data.recurring,
      hiddenAggregateNote(data.heldout.recurring, data.unknown.recurring, 'recurring miss', 'recurring misses'),
      'shared',
    );
    appendGroup(
      `Changed items (passed and missed across ${data.runCount} matched runs)`,
      data.changed,
      hiddenAggregateNote(data.heldout.changed, data.unknown.changed, 'changed item', 'changed items'),
      '',
    );
  } else if (data.mode === 'single') {
    appendGroup(
      'Latest run misses (single run)',
      data.latestMisses,
      hiddenAggregateNote(data.heldout.latest, data.unknown.latest, 'miss', 'misses'),
      '',
    );
  } else {
    appendGroup('Missed items', [], 'No validated runs for this selection.');
  }
}

function renderInsightsSelection() {
  const parsed = insightsState.data;
  if (!parsed || !parsed.groups.length) return;
  const card = buildModelReportCard(parsed, insightsState.model);
  insightsState.model = card.selectedModel;

  const modelSel = byId('insights-model');
  syncSelectOptions(modelSel, card.models.map(m => {
    const f = friendlyModelText(m);
    return { value: m, text: f && f !== m ? `${f} (${m})` : m };
  }));
  modelSel.value = card.selectedModel;

  const suiteSel = byId('insights-suite');
  syncSelectOptions(suiteSel, card.suites.map(s => ({
    value: s.id,
    text: `${friendlySuiteText(s.suiteName)} · ${s.suiteVersion.split('/').at(-1)} · ${s.runCount} run${s.runCount === 1 ? '' : 's'}`,
  })));
  const suiteEntry = card.suites.find(s => s.id === insightsState.suiteId) || card.suites[0];
  if (!suiteEntry) return;
  insightsState.suiteId = suiteEntry.id;
  suiteSel.value = suiteEntry.id;

  put('insights-sample-note', `${card.suites.length} matched test${card.suites.length === 1 ? '' : 's'} in sample`);

  const selCard = byId('insights-selected-card');
  selCard.replaceChildren();
  const head = document.createElement('div');
  head.className = 'report-suite-head';
  const name = document.createElement('strong');
  name.textContent = friendlySuiteText(suiteEntry.suiteName);
  const score = document.createElement('span');
  score.className = 'report-suite-score';
  score.textContent = `${suiteEntry.latestRun.correct}/${suiteEntry.itemCount}`;
  head.append(name, score);
  const meta = document.createElement('p');
  meta.className = 'report-suite-meta';
  meta.textContent = `${suiteEntry.suiteVersion.split('/').at(-1)} · ${suiteEntry.runCount} run${suiteEntry.runCount === 1 ? '' : 's'} (${suiteEntry.seriesCount} series)`;
  selCard.append(head, meta);
  if (suiteEntry.sectionNote) {
    const sw = document.createElement('p');
    sw.className = 'report-suite-sw';
    sw.textContent = suiteEntry.sectionNote;
    selCard.append(sw);
  }
  const rec = document.createElement('p');
  rec.className = 'report-suite-rec';
  rec.textContent = `Next step: ${suiteEntry.recommendation}`;
  selCard.append(rec);

  const caveatEl = byId('insights-compare-caveat');
  const caveatText = suiteEntry.comparisonCaveat || card.comparisonCaveat;
  caveatEl.hidden = !caveatText;
  caveatEl.textContent = caveatText;

  const topRecEl = byId('insights-rec');
  const showTopRec = card.recommendation && card.recommendation !== suiteEntry.recommendation;
  topRecEl.hidden = !showTopRec;
  topRecEl.textContent = showTopRec ? `Top model action: ${card.recommendation}` : '';

  const otherWrap = byId('insights-other-wrap');
  const otherList = byId('insights-other-list');
  const others = card.suites.filter(s => s.id !== suiteEntry.id);
  otherWrap.hidden = !others.length;
  otherList.replaceChildren();
  if (others.length) {
    put('insights-other-summary', `Other tests (${others.length}) — tap to switch`);
    for (const s of others) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'other-suite-row';
      btn.dataset.suiteId = s.id;
      const oName = document.createElement('strong');
      oName.textContent = friendlySuiteText(s.suiteName);
      const oScore = document.createElement('span');
      oScore.className = 'other-score';
      oScore.textContent = `${s.latestRun.correct}/${s.itemCount}`;
      const oMeta = document.createElement('small');
      const bits = [`${s.suiteVersion.split('/').at(-1)}`, `${s.runCount} run${s.runCount === 1 ? '' : 's'}`];
      if (s.settingsDiffOther) bits.push('settings differ');
      oMeta.textContent = bits.join(' · ');
      btn.append(oName, oScore, oMeta);
      btn.addEventListener('click', () => {
        insightsState.suiteId = s.id;
        insightsState.failCategory = 'all';
        renderInsightsSelection();
        byId('insights-suite').focus({preventScroll: true});
      });
      otherList.append(btn);
    }
  }

  const deltaEl = byId('trend-cat-changes');
  const deltaEmpty = byId('trend-cat-empty');
  deltaEl.hidden = !suiteEntry.categoryDeltas;
  deltaEl.textContent = suiteEntry.categoryDeltas ? suiteEntry.categoryDeltas.text : '';
  if (deltaEmpty) deltaEmpty.hidden = Boolean(suiteEntry.categoryDeltas);

  const rawGroup = parsed.groups.find(g => g.id === suiteEntry.id);
  renderExplorer(rawGroup, card.selectedModel);
}

function showInsights(rawComparison) {
  const statusEl = byId('insights-status');
  const bodyEl = byId('insights-body');
  if (rawComparison === undefined || rawComparison === null) {
    insightsState.data = null;
    insightsState.signature = '';
    bodyEl.hidden = true;
    statusEl.hidden = false;
    statusEl.textContent = phone
      ? 'Additional test details require the updated monitor backend.'
      : 'Additional test metadata is not included by this backend.';
    syncFoldEmpty('insights-section', 'insights-empty-row', 'insights-summary-status', true, '', 'Unavailable on this backend');
    return;
  }
  const parsed = sanitizeCompareData(rawComparison);
  if (!parsed || !parsed.groups.length) {
    insightsState.data = null;
    insightsState.signature = '';
    bodyEl.hidden = true;
    statusEl.hidden = false;
    statusEl.textContent = 'No complete matching tests are available yet.';
    syncFoldEmpty('insights-section', 'insights-empty-row', 'insights-summary-status', true, '', 'No matching complete tests yet');
    return;
  }
  syncFoldEmpty('insights-section', 'insights-empty-row', 'insights-summary-status', false, `${parsed.groups.length} matching ${parsed.groups.length === 1 ? 'test' : 'tests'}`, 'No matching complete tests yet');
  const sig = JSON.stringify(parsed);
  if (sig === insightsState.signature && !bodyEl.hidden) return;
  insightsState.signature = sig;
  insightsState.data = parsed;
  statusEl.hidden = true;
  bodyEl.hidden = false;
  renderInsightsSelection();
}

byId('insights-model').addEventListener('change', event => {
  insightsState.model = event.target.value;
  renderInsightsSelection();
});
byId('insights-suite').addEventListener('change', event => {
  insightsState.suiteId = event.target.value;
  insightsState.failCategory = 'all';
  renderInsightsSelection();
});
byId('explorer-category').addEventListener('change', event => {
  insightsState.failCategory = event.target.value;
  const rawGroup = insightsState.data?.groups.find(g => g.id === insightsState.suiteId);
  renderExplorer(rawGroup, insightsState.model);
});
byId('explorer-outcome').addEventListener('change', event => {
  insightsState.failOutcome = event.target.value;
  const rawGroup = insightsState.data?.groups.find(g => g.id === insightsState.suiteId);
  renderExplorer(rawGroup, insightsState.model);
});

let compareState = {data: null, legacy: false, signature: '', groupId: '', runA: '', runB: ''};
let latestRecentRuns = [];

function compareGroupLabel(group) {
  const verParts = group.suite_version.split('/').filter(Boolean);
  const rawLabel = group.suite ? group.suite.replace(/^openclaw-/, '') : (verParts.length >= 2 ? verParts.at(-2) : verParts[0] || 'Suite');
  const suiteLabel = friendlySuiteText(rawLabel);
  const versionNum = verParts.length >= 2 ? verParts.at(-1) : '';
  return [suiteLabel, versionNum, `${group.item_count} matching items`].filter(Boolean).join(' · ');
}

function compareRunOptionLabel(run) {
  const dateText = formatDateLocal(run.created);
  const name = friendlyModelText(run.model) || run.model;
  return [name, `${run.correct}/${run.scored_total}`, dateText].filter(Boolean).join(' · ');
}

function renderComparePair() {
  const group = compareState.data?.groups.find(g => g.id === compareState.groupId);
  const resultsEl = byId('compare-results');
  const flagEl = byId('compare-settings-flag');
  const pairNote = byId('compare-pair-note');
  if (!group) {
    resultsEl.hidden = true;
    flagEl.hidden = true;
    pairNote.hidden = true;
    return;
  }
  const pair = computePairComparison(group, compareState.runA, compareState.runB);
  if (!pair) {
    resultsEl.hidden = true;
    flagEl.hidden = true;
    pairNote.hidden = false;
    pairNote.textContent = 'Select two different complete runs to compare.';
    return;
  }
  pairNote.hidden = !pair.sameModel;
  pairNote.textContent = pair.sameModel
    ? 'Same model selected on two different runs. Choose a second distinct model when available.'
    : '';
  flagEl.hidden = false;
  flagEl.dataset.level = pair.settingsFlag.level;
  flagEl.textContent = pair.settingsFlag.text;
  const conf = buildComparisonConfidence(pair, group);
  const confBox = byId('compare-confidence');
  confBox.hidden = !conf;
  if (conf) {
    put('compare-conf-badge', conf.badge);
    put('compare-conf-text', conf.text);
  }
  resultsEl.hidden = false;

  const summaryEl = byId('compare-summary');
  summaryEl.replaceChildren();
  const outcomeSummary = counts => [
    counts.wrong_answer ? `${counts.wrong_answer} wrong` : '',
    counts.format_error ? `${counts.format_error} format` : '',
    counts.unscored ? `${counts.unscored} unscored` : '',
  ].filter(Boolean).join(' · ') || 'No outcome tags';

  // A / B legend cards carrying exact model scores and full model tags once.
  const legend = document.createElement('div');
  legend.className = 'compare-legend';
  for (const [label, value, modelName, cls, swatchCls] of [
    ['Model A', `${pair.correctA} / ${pair.total}`, pair.runA.model, 'model-a', 'only-a'],
    ['Model B', `${pair.correctB} / ${pair.total}`, pair.runB.model, 'model-b', 'only-b'],
  ]) {
    const cell = document.createElement('div');
    cell.className = `compare-stat ${cls}`;
    const title = document.createElement('span');
    const swatch = document.createElement('i');
    swatch.className = `compare-swatch ${swatchCls}`;
    swatch.setAttribute('aria-hidden', 'true');
    title.append(swatch, label);
    const num = document.createElement('strong');
    num.textContent = value;
    const detail = document.createElement('small');
    const friendly = friendlyModelText(modelName);
    detail.textContent = friendly && friendly !== modelName ? `${friendly} (${modelName})` : modelName;
    cell.append(title, num, detail);
    legend.append(cell);
  }
  summaryEl.append(legend);

  // Primary four-way correctness breakdown (sums to total, including heldout).
  const splitCount = pair.onlyACorrect + pair.onlyBCorrect;
  const fourWay = document.createElement('div');
  fourWay.className = 'compare-four-way';
  const fourHead = document.createElement('div');
  fourHead.className = 'compare-four-head';
  const fourTitle = document.createElement('strong');
  fourTitle.textContent = `${splitCount} of ${pair.total} split correctness`;
  const fourTotal = document.createElement('span');
  fourTotal.textContent = pair.hasHeldout
    ? `Totals sum to ${pair.total} (incl. heldout)`
    : `Totals sum to ${pair.total}`;
  fourHead.append(fourTitle, fourTotal);

  const stack = document.createElement('div');
  stack.className = 'compare-stack';
  stack.setAttribute('role', 'img');
  stack.setAttribute(
    'aria-label',
    `Both correct ${pair.bothCorrect}, Only A correct ${pair.onlyACorrect}, Only B correct ${pair.onlyBCorrect}, Both missed ${pair.bothMissed}, out of ${pair.total} total items${pair.hasHeldout ? ' including heldout' : ''}`,
  );
  const quadEntries = [
    ['Both correct', pair.bothCorrect, 'both-correct'],
    ['Only A correct', pair.onlyACorrect, 'only-a'],
    ['Only B correct', pair.onlyBCorrect, 'only-b'],
    ['Both missed', pair.bothMissed, 'both-missed'],
  ];
  for (const [, count, cls] of quadEntries) {
    if (!count) continue;
    const seg = document.createElement('span');
    seg.className = `compare-seg ${cls}`;
    seg.style.flexGrow = String(count);
    stack.append(seg);
  }
  const quad = document.createElement('div');
  quad.className = 'compare-quad';
  for (const [label, count, cls] of quadEntries) {
    const cell = document.createElement('div');
    cell.className = `compare-quad-cell ${cls}`;
    const title = document.createElement('span');
    const swatch = document.createElement('i');
    swatch.className = `compare-swatch ${cls}`;
    swatch.setAttribute('aria-hidden', 'true');
    title.append(swatch, label);
    const num = document.createElement('strong');
    num.textContent = String(count);
    const sub = document.createElement('small');
    sub.textContent = `of ${pair.total}`;
    cell.append(title, num, sub);
    quad.append(cell);
  }
  fourWay.append(fourHead, stack, quad);
  summaryEl.append(fourWay);

  const breakdownEl = byId('compare-breakdown');
  breakdownEl.replaceChildren();
  const renderSectionGroup = (headingText, sections) => {
    if (!sections.length) return;
    const heading = document.createElement('p');
    heading.className = 'compare-group-heading';
    heading.textContent = headingText;
    breakdownEl.append(heading);
    for (const sec of sections) {
      const row = document.createElement('div');
      row.className = 'compare-row';
      const head = document.createElement('div');
      head.className = 'compare-row-head';
      const name = document.createElement('strong');
      name.textContent = sec.label;
      const badge = document.createElement('span');
      badge.className = sec.tied ? 'compare-badge tied' : 'compare-badge';
      badge.textContent = sec.tied
        ? `Tied ${sec.correctA}/${sec.total}`
        : `A ${sec.correctA} · B ${sec.correctB} / ${sec.total}`;
      head.append(name, badge);
      row.append(head);
      for (const [cls, who, modelName, val] of [
        ['model-a', 'A', pair.runA.model, sec.correctA],
        ['model-b', 'B', pair.runB.model, sec.correctB],
      ]) {
        const line = document.createElement('div');
        line.className = `compare-bar-line ${cls}`;
        const key = document.createElement('span');
        key.className = 'bar-key';
        key.textContent = who;
        const bar = document.createElement('progress');
        bar.max = sec.total;
        bar.value = val;
        bar.setAttribute('aria-label', `${sec.label}, ${who} ${modelName}, ${val} of ${sec.total} correct`);
        const score = document.createElement('strong');
        score.textContent = `${val}/${sec.total}`;
        line.append(key, bar, score);
        row.append(line);
      }
      breakdownEl.append(row);
    }
  };
  renderSectionGroup('By skill', pair.skillSections);
  renderSectionGroup('By partition', pair.partitionSections);
  renderSectionGroup('By category', pair.categorySections);

  const hasOutcomes = (pair.outcomesA.wrong_answer + pair.outcomesA.format_error + pair.outcomesA.unscored
    + pair.outcomesB.wrong_answer + pair.outcomesB.format_error + pair.outcomesB.unscored) > 0;
  if (hasOutcomes) {
    const outHeading = document.createElement('p');
    outHeading.className = 'compare-group-heading';
    outHeading.textContent = 'Miss outcome breakdown';
    breakdownEl.append(outHeading);
    const outRow = document.createElement('div');
    outRow.className = 'compare-row';
    for (const [who, counts] of [['A', pair.outcomesA], ['B', pair.outcomesB]]) {
      const line = document.createElement('small');
      line.className = 'muted';
      line.textContent = `${who}: ${outcomeSummary(counts)}`;
      outRow.append(line);
    }
    breakdownEl.append(outRow);
  }

  const missGroupsEl = byId('compare-miss-groups');
  missGroupsEl.replaceChildren();
  const missSets = [
    [`Both missed (${pair.bothMissed}${pair.heldoutSharedMissCount ? ` · ${pair.heldoutSharedMissCount} heldout hidden` : ''})`, pair.sharedMisses, 'shared', pair.heldoutSharedMissCount],
    [`Only B correct · A missed (${pair.onlyBCorrect}${pair.heldoutUniqueMissCountA ? ` · ${pair.heldoutUniqueMissCountA} heldout hidden` : ''})`, pair.uniqueMissesA, 'model-a', pair.heldoutUniqueMissCountA],
    [`Only A correct · B missed (${pair.onlyACorrect}${pair.heldoutUniqueMissCountB ? ` · ${pair.heldoutUniqueMissCountB} heldout hidden` : ''})`, pair.uniqueMissesB, 'model-b', pair.heldoutUniqueMissCountB],
  ];
  for (const [title, items, cls, hiddenCount] of missSets) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = title;
    details.append(summary);
    if (items.length) {
      const ul = document.createElement('ul');
      fillMissList(ul, items, cls);
      details.append(ul);
    } else if (!hiddenCount) {
      const empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'None in this matching set.';
      details.append(empty);
    }
    if (hiddenCount > 0) {
      const note = document.createElement('p');
      note.className = 'muted';
      note.textContent = `${hiddenCount} heldout item ID${hiddenCount === 1 ? '' : 's'} and text stay hidden.`;
      details.append(note);
    }
    missGroupsEl.append(details);
  }
  if (pair.sharedMissOutcomeDiffCount > 0) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = `Error-type differences on shared misses (${pair.sharedMissOutcomeDiffCount}${pair.heldoutSharedMissOutcomeDiffCount ? ` · ${pair.heldoutSharedMissOutcomeDiffCount} heldout hidden` : ''})`;
    details.append(summary);
    if (pair.sharedMissOutcomeDiffs.length) {
      const ul = document.createElement('ul');
      ul.className = 'miss-chips shared';
      for (const d of pair.sharedMissOutcomeDiffs) {
        const li = document.createElement('li');
        li.textContent = `${d.item_id}${d.category ? ` · ${d.category}` : ''} · A: ${d.outcomeA} / B: ${d.outcomeB}`;
        ul.append(li);
      }
      details.append(ul);
    }
    if (pair.heldoutSharedMissOutcomeDiffCount > 0) {
      const note = document.createElement('p');
      note.className = 'muted';
      note.textContent = `${pair.heldoutSharedMissOutcomeDiffCount} heldout shared miss${pair.heldoutSharedMissOutcomeDiffCount === 1 ? '' : 'es'} had different error types (IDs and text stay hidden).`;
      details.append(note);
    }
    missGroupsEl.append(details);
  }
}

function populateCompareRuns(group) {
  const selA = byId('compare-a');
  const selB = byId('compare-b');
  selA.replaceChildren();
  selB.replaceChildren();
  for (const run of group.runs) {
    const optA = document.createElement('option');
    optA.value = run.run_id;
    optA.textContent = compareRunOptionLabel(run);
    const optB = optA.cloneNode(true);
    selA.append(optA);
    selB.append(optB);
  }
  const [defA, defB] = defaultComparePair(group);
  const validA = group.runs.some(r => r.run_id === compareState.runA);
  const validB = group.runs.some(r => r.run_id === compareState.runB);
  compareState.runA = validA ? compareState.runA : defA;
  compareState.runB = validB ? compareState.runB : defB;
  selA.value = compareState.runA;
  selB.value = compareState.runB;
  put('compare-suite-caption', compareGroupLabel(group));
}

function showComparison(rawComparison, recentRows) {
  latestRecentRuns = Array.isArray(recentRows) ? recentRows : [];
  const statusEl = byId('compare-status');
  const bodyEl = byId('compare-body');
  const legacyBtn = byId('compare-load-legacy');

  if (rawComparison === undefined || rawComparison === null) {
    if (compareState.legacy && compareState.data?.groups.length) return;
    bodyEl.hidden = true;
    statusEl.hidden = false;
    if (phone || latestRecentRuns.length < 2) {
      legacyBtn.hidden = true;
      statusEl.textContent = phone
        ? 'Model comparison requires the updated monitor backend.'
        : 'Need at least two complete validated runs to compare models.';
      syncFoldEmpty('compare-section', 'compare-empty-row', 'compare-summary-status', true, '',
        phone ? 'Unavailable on this backend' : 'Need 2 matching complete runs');
    } else {
      legacyBtn.hidden = false;
      statusEl.textContent = 'Comparison metadata is not sent by this older backend. Load complete saved rounds on demand (checks up to 6 recent rounds).';
      syncFoldEmpty('compare-section', 'compare-empty-row', 'compare-summary-status', false, 'Load from saved runs', 'Need 2 matching complete runs');
    }
    return;
  }

  legacyBtn.hidden = true;
  compareState.legacy = false;
  const parsed = sanitizeCompareData(rawComparison);
  if (!parsed || !parsed.groups.length) {
    compareState.data = null;
    compareState.signature = '';
    bodyEl.hidden = true;
    statusEl.hidden = false;
    statusEl.textContent = 'Need at least two complete validated runs on the same suite version and item order to compare models.';
    syncFoldEmpty('compare-section', 'compare-empty-row', 'compare-summary-status', true, '', 'Need 2 matching complete runs');
    return;
  }
  syncFoldEmpty('compare-section', 'compare-empty-row', 'compare-summary-status', false, `${parsed.groups.length} matching ${parsed.groups.length === 1 ? 'test' : 'tests'}`, 'Need 2 matching complete runs');

  const sig = JSON.stringify(parsed);
  if (sig === compareState.signature && !bodyEl.hidden) return;
  compareState.signature = sig;
  compareState.data = parsed;
  statusEl.hidden = true;
  bodyEl.hidden = false;

  const suiteWrap = byId('compare-suite-wrap');
  const suiteSel = byId('compare-suite');
  suiteWrap.hidden = parsed.groups.length <= 1;
  suiteSel.replaceChildren();
  for (const group of parsed.groups) {
    const opt = document.createElement('option');
    opt.value = group.id;
    opt.textContent = compareGroupLabel(group);
    suiteSel.append(opt);
  }
  const hasPrevGroup = parsed.groups.some(g => g.id === compareState.groupId);
  if (!hasPrevGroup) {
    compareState.groupId = parsed.groups[0].id;
    compareState.runA = '';
    compareState.runB = '';
  }
  suiteSel.value = compareState.groupId;
  populateCompareRuns(parsed.groups.find(g => g.id === compareState.groupId));
  renderComparePair();
}

byId('compare-suite').addEventListener('change', event => {
  const group = compareState.data?.groups.find(g => g.id === event.target.value);
  if (!group) return;
  compareState.groupId = group.id;
  compareState.runA = '';
  compareState.runB = '';
  populateCompareRuns(group);
  renderComparePair();
});
byId('compare-a').addEventListener('change', event => {
  compareState.runA = event.target.value;
  renderComparePair();
});
byId('compare-b').addEventListener('change', event => {
  compareState.runB = event.target.value;
  renderComparePair();
});
byId('compare-load-legacy').addEventListener('click', async () => {
  if (phone) return;
  const btn = byId('compare-load-legacy');
  const statusEl = byId('compare-status');
  btn.disabled = true;
  statusEl.textContent = 'Loading complete saved rounds…';
  try {
    // Older desktop /api/monitor/watch only keeps 5 recent_results; /api/monitor/results
    // lists 6 rounds (without a model field), so fetch it first on demand.
    let candidateRows = latestRecentRuns;
    try {
      const resultsRes = await api('/api/monitor/results');
      if (resultsRes && Array.isArray(resultsRes.rounds) && resultsRes.rounds.length) {
        candidateRows = [...resultsRes.rounds, ...latestRecentRuns];
      }
    } catch {
      candidateRows = latestRecentRuns;
    }
    const ids = [...new Set(candidateRows
      .filter(r => r && r.complete === true)
      .map(r => safeId(r.run_id, 64, false))
      .filter(Boolean))].slice(0, 6);
    const settled = await Promise.allSettled(ids.map(id => api(`/api/proctor-match/run/${encodeURIComponent(id)}`)));
    const ok = settled.filter(s => s.status === 'fulfilled').map(s => s.value);
    const built = buildLegacyComparison(ok);
    if (!built || !built.groups.length) {
      btn.hidden = true;
      statusEl.textContent = 'No two complete saved rounds share the same suite version and item order.';
      return;
    }
    compareState.legacy = true;
    compareState.signature = '';
    compareState.data = built;
    btn.hidden = true;
    statusEl.hidden = true;
    byId('compare-body').hidden = false;
    const suiteSel = byId('compare-suite');
    byId('compare-suite-wrap').hidden = built.groups.length <= 1;
    suiteSel.replaceChildren();
    for (const group of built.groups) {
      const opt = document.createElement('option');
      opt.value = group.id;
      opt.textContent = compareGroupLabel(group);
      suiteSel.append(opt);
    }
    compareState.groupId = built.groups[0].id;
    compareState.runA = '';
    compareState.runB = '';
    suiteSel.value = compareState.groupId;
    populateCompareRuns(built.groups[0]);
    renderComparePair();
  } catch {
    statusEl.textContent = 'Saved rounds unavailable on this host.';
  } finally {
    btn.disabled = false;
  }
});

function showSkills(profile, exams) {
  const rawModel = safe(profile?.model, 256);
  const friendlyModel = friendlyModelText(rawModel);
  put('skill-model', friendlyModel || 'No model record available');
  const tagEl = byId('skill-model-tag');
  if (tagEl) {
    tagEl.hidden = !rawModel || rawModel === friendlyModel;
    tagEl.textContent = rawModel;
  }
  const rows = byId('skill-rows');
  rows.replaceChildren();
  const form = profile?.form ? friendlySuiteText(profile.form) : 'Saved test';
  put('coverage-note', profile ? `${form} · ${profile.complete ? 'complete' : 'incomplete'}` +
    (isCount(profile.total) && profile.total > 0 && isCount(profile.completed) ? ` · ${profile.completed}/${profile.total} answered` : '') +
    (profile.failure ? ` · ${safe(profile.failure, 64).replaceAll('-', ' ')}` : '') : 'Waiting for a saved evaluation.');
  const skillList = Array.isArray(profile?.skills) ? profile.skills : [];
  for (const skill of skillList) {
    const line = document.createElement('div');
    const label = document.createElement('span');
    label.textContent = skill.label;
    const score = document.createElement('strong');
    score.textContent = isCount(skill.correct) && isCount(skill.answered) ? `${skill.correct} / ${skill.answered}` : '—';
    const missed = isCount(skill.correct) && isCount(skill.answered) && skill.correct <= skill.answered ? skill.answered - skill.correct : null;
    const note = document.createElement('small');
    note.textContent = friendlySuiteText(skill.form) + (skill.partial ? ' · interrupted form' : '') +
      (missed > 0 ? ` · ${missed} missed` : '') +
      (isCount(skill.answered) && isCount(skill.total) && skill.answered < skill.total ? ` · ${skill.total - skill.answered} ungraded` : '');
    line.append(label, score, note);
    rows.append(line);
  }
  syncFoldEmpty('skills-section', 'skills-empty-row', 'skills-summary-status', !skillList.length, `${form} · ${skillList.length} ${skillList.length === 1 ? 'skill' : 'skills'}`, 'No saved skill examples yet');

  const target = byId('exam-counts');
  target.replaceChildren();
  const examList = Array.isArray(exams) ? exams : [];
  for (const exam of examList) {
    const heading = document.createElement('strong');
    heading.textContent = `${friendlySuiteText(exam.form)} · ${exam.partition}`;
    target.append(heading);
    for (const section of exam.sections) {
      const line = document.createElement('p');
      line.textContent = isCount(section.correct) && isCount(section.total)
        ? `${section.name} · ${section.correct} / ${section.total}`
        : `${section.name} · score unavailable`;
      target.append(line);
    }
    const info = document.createElement('small');
    info.textContent = exam.disclaimer;
    target.append(info);
  }
  syncFoldEmpty('exams-section', 'exams-empty-row', 'exams-summary-status', !examList.length, `${examList.length} ${examList.length === 1 ? 'exam record' : 'exam records'}`, 'No exam records yet');
}

const sheet = byId('run-sheet');
let recentSnapshot = '';
let openRuns = [];
let selectedRun = 0;
let lastSheetTrigger = null;
let sheetRequestSeq = 0;

function renderSheetMisses(detail) {
  const box = byId('sheet-misses');
  const list = byId('sheet-misses-list');
  const note = byId('sheet-misses-note');
  box.hidden = false;
  list.replaceChildren();
  if (!detail) {
    put('sheet-misses-summary', 'Unavailable');
    list.hidden = true;
    note.hidden = false;
    note.textContent = phone
      ? 'Question-level misses for saved runs require the updated monitor backend.'
      : 'Saved question-level miss details are unavailable for this run.';
    return;
  }
  if (detail.missedCount === 0 && !detail.missedItems.length) {
    put('sheet-misses-summary', detail.scoredTotal !== null ? `0 of ${detail.scoredTotal}` : '0 missed');
    list.hidden = true;
    note.hidden = false;
    note.textContent = detail.scoredTotal === 0
      ? 'No scored items recorded in this run.'
      : 'No missed items in the scored answers for this run.';
    return;
  }
  const summaryCount = detail.missedCount !== null
    ? (detail.scoredTotal !== null ? `${detail.missedCount} of ${detail.scoredTotal}` : `${detail.missedCount} missed`)
    : `${detail.missedItems.length} listed`;
  put('sheet-misses-summary', summaryCount);
  list.hidden = !detail.missedItems.length;
  if (detail.missedItems.length) fillMissList(list, detail.missedItems);
  const notes = [];
  if (!detail.complete) notes.push('Incomplete run — only scored answers are shown.');
  if (detail.heldoutMissedCount > 0) notes.push(`${detail.heldoutMissedCount} heldout miss${detail.heldoutMissedCount === 1 ? '' : 'es'} (IDs and text stay hidden).`);
  if (detail.truncated || detail.omitted > 0) notes.push(`Showing ${detail.missedItems.length} valid missed IDs (list truncated).`);
  if (detail.source === 'legacy') notes.push('Loaded from saved round record (older backend).');
  note.hidden = !notes.length;
  note.textContent = notes.join(' ');
}

async function loadSheetMisses(runId, seq) {
  const box = byId('sheet-misses');
  const list = byId('sheet-misses-list');
  const note = byId('sheet-misses-note');
  const safeRunId = safeId(runId, 64, false);
  box.hidden = false;
  list.replaceChildren();
  list.hidden = true;
  if (!safeRunId) {
    renderSheetMisses(null);
    return;
  }
  put('sheet-misses-summary', 'Loading…');
  note.hidden = false;
  note.textContent = 'Fetching missed question IDs on demand.';
  try {
    const data = await api(`/api/monitor/run/${encodeURIComponent(safeRunId)}`);
    if (seq !== sheetRequestSeq) return;
    const detail = extractRunMissDetail(data, {legacy: false});
    if (detail) {
      renderSheetMisses(detail);
      return;
    }
  } catch {
    if (seq !== sheetRequestSeq) return;
  }
  if (!phone) {
    try {
      const legacyData = await api(`/api/proctor-match/run/${encodeURIComponent(safeRunId)}`);
      if (seq !== sheetRequestSeq) return;
      renderSheetMisses(extractRunMissDetail(legacyData, {legacy: true}));
      return;
    } catch {
      if (seq !== sheetRequestSeq) return;
    }
  }
  renderSheetMisses(null);
}

function comparisonBar(label, model, correct, total, style) {
  const group = document.createElement('div');
  group.className = `comparison-row ${style}`;
  const name = document.createElement('strong');
  name.textContent = label;
  const count = document.createElement('span');
  count.textContent = `${correct} / ${total}`;
  const caption = document.createElement('small');
  caption.textContent = safe(model, 256);
  const bar = document.createElement('progress');
  bar.max = total;
  bar.value = correct;
  bar.setAttribute('aria-label', `${label} ${safe(model, 256)}, ${correct} of ${total} correct`);
  group.append(name, count, bar, caption);
  byId('sheet-chart').append(group);
}

function review(index) {
  selectedRun = index;
  const row = openRuns[index];
  const total = row.scored_total;
  const best = row.complete && row.prior_best?.total === total ? row.prior_best : null;
  const scored = isCount(total) && total > 0 && isCount(row.correct) && row.correct <= total;
  put('sheet-position', `SAVED RUN ${index + 1} OF ${openRuns.length}`);
  put('sheet-title', formName(row) || 'Ability run');
  const rawModel = safe(row.model, 256);
  const fModel = friendlyModelText(rawModel);
  put('sheet-model', fModel && fModel !== rawModel ? `${fModel} (${rawModel})` : (rawModel || 'Model unavailable'));
  put('sheet-meta', [row.complete ? 'Complete' : 'Partial', safe(row.suite_version, 160).split('/').at(-1),
    formatDateLocal(row.created)].filter(Boolean).join(' · '));
  byId('sheet-chart').replaceChildren();
  if (scored) comparisonBar(row.complete ? 'This run' : 'Scored so far', '', row.correct, total, 'own');
  let takeaway = row.complete ? 'No earlier matching run available.' :
    'Incomplete run. Only graded answers are shown. This run is excluded from comparisons.';
  if (best && scored) {
    comparisonBar('Previous best', best.model, best.correct, total, 'prior');
    const rival = best.other || (best.model !== row.model ? best : null);
    if (best.other) comparisonBar('Best other model', best.other.model, best.other.correct, total, 'rival');
    const gap = row.correct - best.correct;
    takeaway = gap === 0 ? 'Tied the previous best' : `${Math.abs(gap)} ${gap > 0 ? 'ahead of' : 'behind'} the previous best`;
    takeaway += ` across ${best.runs} earlier ${best.runs === 1 ? 'run' : 'runs'}.`;
    if (rival && rival !== best) {
      const delta = row.correct - rival.correct;
      takeaway += delta === 0 ? ' Also tied the best other model.' :
        ` ${Math.abs(delta)} ${delta > 0 ? 'more' : 'fewer'} correct than ${safe(rival.model, 256)}.`;
    }
  }
  for (const [key, label] of [['practice', 'Practice'], ['heldout', 'Held out']]) {
    const part = row.partitions?.[key];
    if (part?.total > 0 && isCount(part.correct)) comparisonBar(label, '', part.correct, part.total, 'partition');
  }
  put('sheet-takeaway', scored ? takeaway : 'No graded answers were recorded.');
  put('sheet-context', [Number.isFinite(row.median_latency_seconds) &&
    `Median response time ${row.median_latency_seconds.toFixed(1)} s.`,
  best && 'Same form version and question order. Settings may differ.'].filter(Boolean).join(' '));
  byId('sheet-newer').disabled = index === 0;
  byId('sheet-older').disabled = index === openRuns.length - 1;
  sheet.scrollTop = 0;
  const seq = ++sheetRequestSeq;
  loadSheetMisses(row.run_id, seq);
}

byId('sheet-newer').onclick = () => review(selectedRun - 1);
byId('sheet-older').onclick = () => review(selectedRun + 1);
sheet.addEventListener('close', () => {
  sheetRequestSeq++;
  openRuns = [];
  if (lastSheetTrigger && lastSheetTrigger.isConnected) lastSheetTrigger.focus();
  lastSheetTrigger = null;
});

function showRecent(rows) {
  const runs = Array.isArray(rows) ? rows.slice(0, 5) : [];
  const snapshot = JSON.stringify(runs);
  if (sheet.open || snapshot === recentSnapshot) return;
  recentSnapshot = snapshot;
  const list = byId('recent-results');
  list.replaceChildren();
  if (!runs.length) {
    const item = document.createElement('li');
    item.className = 'recent-empty';
    item.textContent = 'No saved results yet.';
    list.append(item);
    return;
  }
  for (const [index, row] of runs.entries()) {
    const item = document.createElement('li');
    const link = document.createElement('a');
    link.className = 'recent-link';
    const testKey = argos?.suiteKey?.(row.suite_version || row.suite) || '';
    link.href = scoreHistoryHref(testKey);
    const title = document.createElement('strong');
    title.textContent = formName(row) || 'Saved test';
    const score = document.createElement('span');
    score.className = row.complete ? 'recent-score' : 'recent-score interrupted';
    score.textContent = isCount(row.correct) && isCount(row.scored_total) && row.scored_total > 0
      ? `${row.complete ? '' : 'Partial '}${row.correct} of ${row.scored_total}` : safe(row.state || 'incomplete', 64);
    const detailBits = [
      friendlyModelText(row.model) || 'Model unavailable',
      formatDateLocal(row.created),
      row.personal_best && 'Best saved',
    ];
    if (row.complete && row.prior_best) {
      const delta = row.correct - row.prior_best.correct;
      detailBits.push(delta === 0 ? 'Same as the best before it' : `${Math.abs(delta)} ${delta > 0 ? 'above' : 'below'} the best before it`);
    }
    const detail = document.createElement('small');
    detail.textContent = detailBits.filter(Boolean).join(' · ');
    link.append(title, score, detail);
    const detailsBtn = document.createElement('button');
    detailsBtn.type = 'button';
    detailsBtn.className = 'recent-detail-btn';
    detailsBtn.setAttribute('aria-haspopup', 'dialog');
    detailsBtn.setAttribute('aria-label', `Details for ${formName(row) || 'saved test'}`);
    detailsBtn.textContent = 'Details';
    detailsBtn.addEventListener('click', () => {
      lastSheetTrigger = detailsBtn;
      openRuns = runs;
      review(index);
      sheet.showModal();
    });
    item.append(link, detailsBtn);
    list.append(item);
  }
}

function showTelemetry(t) {
  const hasAny = Boolean(
    (Array.isArray(t?.gpu) && t.gpu.length)
    || (Array.isArray(t?.cpu_temperature_sensors) && t.cpu_temperature_sensors.length)
    || (Array.isArray(t?.nvme_temperature_sensors) && t.nvme_temperature_sensors.length)
    || Number.isFinite(t?.memory?.available_bytes)
    || Number.isFinite(t?.root_disk?.free_bytes)
    || Number.isFinite(t?.uptime_seconds)
    || Number.isFinite(t?.assistant?.generation_tokens_per_second)
    || Number.isFinite(t?.cpu_load_1m)
  );
  syncFoldEmpty('machine', 'machine-empty-row', 'machine-summary-status', !hasAny, 'Graphics card, memory and disk', 'No hardware sensors reported');
  const gpu = Array.isArray(t.gpu) ? t.gpu[0] : null;
  put('gpu-name', gpu?.name || 'GPU metrics unavailable');
  put('gpu-temp', Number.isFinite(gpu?.temperature_c) ? `${gpu.temperature_c}` : '—');
  put('gpu-util', Number.isFinite(gpu?.utilization_percent) ? `${gpu.utilization_percent}` : '—');
  put('gpu-vram', Number.isFinite(gpu?.vram_used_mib) ? `${(gpu.vram_used_mib / 1024).toFixed(1)} GiB` : '—');
  put('gpu-vram-total', Number.isFinite(gpu?.vram_total_mib) ? `of ${(gpu.vram_total_mib / 1024).toFixed(1)} GiB` : 'VRAM');
  put('live-gpu', Number.isFinite(gpu?.temperature_c) ? `${gpu.temperature_c} °C` : '—');
  put('live-gpu-note', Number.isFinite(gpu?.utilization_percent) ? `${gpu.utilization_percent}% busy` : 'Not reported');
  put('gpu-power', Number.isFinite(gpu?.power_w) ? `${gpu.power_w}` : '—');
  put('gpu-power-limit', Number.isFinite(gpu?.power_limit_w) ? `of ${gpu.power_limit_w} W` : 'watts');
  const sensors = t.cpu_temperature_sensors;
  const cpu = Array.isArray(sensors) ? sensors[0] : null;
  put('cpu-temp', Number.isFinite(cpu?.temperature_c) ? `${cpu.temperature_c} °C` : 'Unavailable');
  put('cpu-sensor', cpu ? safe(cpu.sensor, 80) : 'No CPU temperature sensor reported');
  const drives = Array.isArray(t.nvme_temperature_sensors) ? t.nvme_temperature_sensors.filter(x => Number.isFinite(x.temperature_c)) : [];
  put('nvme-temp', drives.length ? `${Math.max(...drives.map(x => x.temperature_c)).toFixed(1)} °C` : '—');
  put('ram', fmtBytes(t.memory?.available_bytes)); put('ram-total', `of ${fmtBytes(t.memory?.total_bytes)}`);
  put('disk', fmtBytes(t.root_disk?.free_bytes)); put('disk-total', `of ${fmtBytes(t.root_disk?.total_bytes)}`);
  put('uptime', fmtTime(t.uptime_seconds));
  const assistant = t.assistant || {};
  put('token-rate', Number.isFinite(assistant.generation_tokens_per_second) ? assistant.generation_tokens_per_second.toFixed(1) : '—');
  put('first-token', Number.isFinite(assistant.time_to_first_token_seconds) ? assistant.time_to_first_token_seconds.toFixed(1) : '—');
  put('assistant-state', safe(assistant.phase || 'unknown', 64));
  const aModel = safe(assistant.chat_model || assistant.model || '', 256);
  put('assistant-model', aModel ? (friendlyModelText(aModel) !== aModel ? `${friendlyModelText(aModel)} (${aModel})` : aModel) : 'Model unavailable');
  const measured = assistant.chat_model && assistant.model && assistant.chat_model !== assistant.model ? ` · ${friendlyModelText(assistant.model)}` : '';
  put('token-rate-unit', 'tokens/s' + measured); put('first-token-unit', 'seconds' + measured);
  put('cpu-load', Number.isFinite(t.cpu_load_1m) ? t.cpu_load_1m.toFixed(2) : '—');
  history.push({temp: gpu?.temperature_c, util: gpu?.utilization_percent});
  if (history.length > 120) history.shift();
  updateChart();
}

async function refresh() {
  if (!watchHistoryLoaded) await loadWatchHistory();
  const [watch, telemetry] = await Promise.allSettled([api('/api/monitor/watch'), api('/api/telemetry')]);
  if (watch.status === 'fulfilled') {
    // Counts only. If they can't be read, the strip stays away rather than showing old progress.
    watchCampaign = watch.value?.activity?.kind === 'campaign'
      ? (await api('/api/activity').catch(() => null))?.campaign || null : null;
    showWatch(watch.value);
    put('updated', `Updated ${new Date().toLocaleTimeString()}`);
  } else {
    updateEtaTracker(etaTracker, null, Date.now());
    showDuel(null);
    byId('running-details').hidden = true;
    byId('watch-idle-row').hidden = true;
    byId('watch-ended-box').hidden = true;
    byId('trouble-spots').hidden = true;
    byId('concurrent-alert').hidden = true;
    byId('watch-run-head').hidden = false;
    byId('watch-campaign-caveat').hidden = true;
    renderStopBar(null);
    byId('insights-body').hidden = true;
    byId('insights-status').hidden = false;
    put('insights-status', 'Additional test details unavailable — retrying automatically.');
    syncFoldEmpty('insights-section', 'insights-empty-row', 'insights-summary-status', true, '', 'Unavailable right now — retrying');
    byId('compare-body').hidden = true;
    byId('compare-load-legacy').hidden = true;
    byId('compare-status').hidden = false;
    put('compare-status', 'Model comparison unavailable — retrying automatically.');
    syncFoldEmpty('compare-section', 'compare-empty-row', 'compare-summary-status', true, '', 'Unavailable right now — retrying');
    byId('watch-state').className = 'adv-badge warning';
    byId('watch-state').dataset.tone = 'warn';
    put('monitor-answer', 'Could not check live test status right now. Argos will retry automatically.');
    put('updated', 'Update unavailable');
    put('watch-state', 'Unavailable');
    put('watch-source', '');
    put('activity-title', 'Live feed unavailable');
    put('watch-model-name', '');
    byId('watch-model-tag').hidden = true;
    byId('watch-raw-title').hidden = true;
    put('activity-stage', 'The last snapshot may be stale; retrying automatically.');
    byId('activity-stage').hidden = false;
    put('watch-note', 'Saved results below may be out of date.');
  }
  showTelemetry(telemetry.status === 'fulfilled' ? telemetry.value : {});
  const failures = [watch, telemetry].filter(value => value.status === 'rejected').length;
  put('connection', failures === 0 ? 'Connected' : failures === 2 ? 'Connection lost' : 'Partial connection');
  byId('connection').className = failures ? 'bad' : 'ok';
}

const recentDetailsEl = byId('recent-details');
if (recentDetailsEl) {
  recentDetailsEl.addEventListener('toggle', () => {
    if (recentDetailsEl.dataset.syncing) { delete recentDetailsEl.dataset.syncing; return; }
    recentDetailsEl.dataset.userToggled = '1';
  });
}

async function pollFeed() {
  try {
    if (!document.hidden) await refresh();
  } finally {
    setTimeout(pollFeed, 5000);
  }
}
pollFeed();

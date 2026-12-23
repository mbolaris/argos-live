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

// Summarize only fields actually sent by remote_monitor.py watch: live aggregate
// graded/correct counts, reported miss streak, and last saved skill misses.
// Never infer individual missed items or categories.
function summarizeTroubleSpots(activity, profile = null) {
  if (!activity || isSpeedActivity(activity)) return {visible: false};
  const graded = isCount(activity.scored_total) && activity.scored_total > 0 ? activity.scored_total : null;
  const correct = isCount(activity.correct) ? activity.correct : null;
  const missedCount = graded !== null && correct !== null && correct <= graded ? graded - correct : null;
  const missStreak = isCount(activity.miss_streak) ? activity.miss_streak : null;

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

  if (missedCount === null && (missStreak === null || missStreak === 0) && !savedSkills.length) {
    return {visible: false};
  }

  if (missedCount === 0) {
    return {
      visible: true,
      state: 'clean',
      summary: `0 missed of ${graded} graded`,
      missedCount: 0,
      graded,
      missStreak,
      note: 'No misses in graded items so far.',
      savedLabel: savedSkills.length ? savedLabel : '',
      savedSkills: savedSkills.slice(0, 6),
    };
  }

  if (missedCount > 0) {
    return {
      visible: true,
      state: 'misses',
      summary: `${missedCount} missed of ${graded} graded`,
      missedCount,
      graded,
      missStreak,
      note: 'Individual missed items are not sent by this feed.',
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
  return name.replaceAll('-', ' ').replace(/^./, letter => letter.toUpperCase());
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
byId('machine-link').addEventListener('click', () => { byId('machine').open = true; });
if (location.hash === '#machine') byId('machine').open = true;

function showDuel(row, live, profile) {
  const panel = byId('duel');
  panel.hidden = !row;
  panel.classList.toggle('live-compact', Boolean(live && row));
  if (!row) {
    byId('unmatched').hidden = true;
    return;
  }
  overview(row, live, profile);
  put('model-role', live ? (row.model ? 'MODEL UNDER TEST' : 'CURRENT MODEL NOT REPORTED') : 'LAST SAVED ROUND');
  put('tested-model', safe(row.model, 256) || (row.last_step_model ? `Last lap step · ${safe(row.last_step_model, 256)}` : 'Model not reported'));
  const best = row.prior_best;
  byId('benchmark').hidden = !best;
  byId('unmatched').hidden = !!best;
  put('unmatched', live ? 'Waiting for comparable graded items.' :
    row.complete ? 'No earlier complete run with the same questions.' : 'Partial run · comparison withheld');
  if (!best) return;
  const delta = row.correct - best.matched;
  put('benchmark-name', `Previous best · ${safe(best.model, 256)} · ${best.correct}/${best.total} overall`);
  for (const [id, name, value] of [['own', 'This run', row.correct], ['best', 'Prior best', best.matched]]) {
    const bar = byId(`${id}-bar`);
    bar.max = best.count;
    bar.value = value;
    bar.setAttribute('aria-label', name);
    put(`${id}-count`, `${name} ${value}/${best.count}`);
  }
  const gap = delta ? `${Math.abs(delta)} ${delta > 0 ? 'ahead' : 'behind'}` : 'Tied';
  put('margin', `${gap} on the first ${best.count} matching questions · ${best.runs} earlier ${best.runs === 1 ? 'run' : 'runs'}`);
}

function renderTroubleSpots(activity, profile) {
  const box = byId('trouble-spots');
  const info = summarizeTroubleSpots(activity, profile);
  box.hidden = !info.visible;
  if (!info.visible) return;
  box.dataset.state = info.state;
  put('trouble-summary', info.summary);
  const noteEl = byId('trouble-note');
  noteEl.hidden = !info.note;
  noteEl.textContent = info.note;
  const savedBox = byId('trouble-saved');
  const savedList = byId('trouble-saved-skills');
  savedList.replaceChildren();
  savedBox.hidden = !info.savedSkills.length;
  if (info.savedSkills.length) {
    put('trouble-saved-label', info.savedLabel);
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

function showWatch(data, nowMs = Date.now()) {
  const activity = data?.activity || null;
  const conflicts = Array.isArray(data?.concurrent) ? data.concurrent : [];
  const alert = byId('concurrent-alert');
  const state = byId('watch-state');
  const recovery = data?.recovery_required === true && !activity && !conflicts.length;

  const activityState = String(activity?.state || '');
  const isCancelling = Boolean(activity && /cancel/i.test(activityState));
  const isWaiting = Boolean(activity && /(?:^|[\s:_\-/])wait(?:ing)?(?:$|[\s:_\-/])/i.test(activityState));
  const isPaused = Boolean(activity && /(?:^|[\s:_\-/])(?:paused?|held)(?:$|[\s:_\-/])/i.test(activityState));
  state.textContent = recovery ? 'Recovery' : conflicts.length ? 'Conflict'
    : isCancelling ? 'Cancelling' : isWaiting ? 'Waiting' : isPaused ? 'Paused' : activity ? 'Running' : 'None monitored';
  state.className = recovery || conflicts.length || isCancelling || isWaiting || isPaused ? 'pill warning' : activity ? 'pill active' : 'pill';

  alert.hidden = !conflicts.length;
  alert.textContent = conflicts.length
    ? `More than one controller reports active: ${conflicts.map(row => safe(row.label, 80)).join(', ')}. Progress is withheld until the host state is clear.`
    : '';
  showDuel(conflicts.length ? null : activity || data?.recent_results?.[0], !!activity, data?.profile);
  byId('running-details').hidden = !activity;
  byId('activity-title').classList.toggle('blocked', recovery);
  put('watch-note', 'Private feed · Updates every 5 seconds. Only Campaign, Auto Climb, Shakedown lap, and Shakedown queue are monitored here; prompts and answers stay on the host.');

  const eta = updateEtaTracker(etaTracker, conflicts.length ? null : activity, nowMs, {
    hasConflict: Boolean(conflicts.length),
    recovery,
  });

  if (!activity && !conflicts.length) {
    put('activity-title', recovery ? 'Shakedown lap needs recovery' : 'No monitored workload active');
    put('activity-stage', recovery
      ? 'Review the interrupted lap on the desktop before starting another.'
      : 'Other host jobs (CLI runs, chat, downloads, or Lab trials) are not reported here.');
    put('run-progress-label', 'Completed');
    put('run-count', '—');
    put('live-graded', '—');
    put('live-score', '—');
    put('live-item', '—');
    put('live-clock', '—');
    put('live-clock-scope', '');
    put('live-eta', '—');
    put('live-eta-note', '');
    put('live-phase', recovery ? 'Blocked' : 'None monitored');
    put('pass-streak', '—');
    put('miss-streak', '—');
    byId('trouble-spots').hidden = true;
    const bar = byId('run-progress'); bar.max = 1; bar.value = 0; bar.removeAttribute('aria-valuetext');
  } else if (activity) {
    const scores = formatScoreFields(activity);
    put('activity-title', `${safe(activity.label, 80)} · ${safe(activity.title, 160)}`);
    put('activity-stage', safe(activity.stage, 120).replaceAll('-', ' ') || safe(activity.state, 80));
    put('live-phase', safe(activity.state, 80).replaceAll('-', ' ') || '—');
    put('live-clock', fmtElapsed(activity.elapsed_seconds));
    put('live-clock-scope', clockScopes[activity.kind] || 'Reported workload clock');
    put('live-eta', eta.text);
    put('live-eta-note', eta.note);
    const current = activity.current || {};
    const curParts = [safeId(current.item_id, 64, false), safeId(current.category, 40, true), safeId(current.state, 32, false)].filter(Boolean);
    put('live-item', curParts.join(' · ') || 'Between items');
    put('live-graded', scores.gradedText);
    put('live-score', scores.correctText);
    put('pass-streak', isCount(activity.pass_streak) ? activity.pass_streak : '—');
    put('miss-streak', isCount(activity.miss_streak) ? activity.miss_streak : '—');
    put('run-progress-label', 'Completed');
    put('run-count', scores.barText);
    const bar = byId('run-progress');
    bar.max = scores.total || 1;
    bar.value = scores.total && scores.done !== null ? Math.min(scores.done, scores.total) : 0;
    bar.setAttribute('aria-valuetext', scores.completedText);
    renderTroubleSpots(activity, data?.profile);
  } else {
    put('activity-title', 'Multiple active workloads reported');
    put('activity-stage', 'The host reported concurrent activity.');
    put('run-progress-label', 'Completed');
    put('run-count', '—');
    put('live-graded', 'Withheld');
    put('live-score', 'Withheld');
    put('live-item', 'Withheld');
    put('live-clock', '—');
    put('live-clock-scope', '');
    put('live-eta', eta.text);
    put('live-eta-note', eta.note);
    put('live-phase', 'Needs review');
    put('pass-streak', '—');
    put('miss-streak', '—');
    byId('trouble-spots').hidden = true;
    const bar = byId('run-progress'); bar.max = 1; bar.value = 0; bar.removeAttribute('aria-valuetext');
  }
  showSkills(data?.profile, data?.exams);
  showRecent(data?.recent_results);
  showBests(data?.personal_bests);
}

function showPriorRounds(profile) {
  const panel = byId('prior-rounds');
  panel.replaceChildren();
  const scores = profile?.prior_scores || [];
  panel.hidden = !scores.length;
  if (panel.hidden) return;
  const total = profile.total;
  const heading = document.createElement('strong');
  heading.textContent = `Previous complete run · ${scores.at(-1)} / ${total}`;
  const bars = document.createElement('div');
  bars.className = 'score-history';
  scores.forEach((value, index) => {
    const column = document.createElement('div');
    const bar = document.createElement('progress');
    bar.max = total;
    bar.value = value;
    bar.setAttribute('aria-label', `Prior run ${index + 1} of ${scores.length}, ${value} of ${total} correct`);
    column.append(String(value), bar);
    bars.append(column);
  });
  const note = document.createElement('small');
  note.textContent = 'Same model build and form version · ' + (profile.complete ? 'matching question order' : 'matching attempted questions in order') +
    (scores.length > 1 ? ` · ${scores.length} prior runs, oldest to newest` : '');
  panel.append(heading, bars, note);
}

function showSkills(profile, exams) {
  showPriorRounds(profile);
  put('skill-model', safe(profile?.model, 256) || 'No model record available');
  const rows = byId('skill-rows');
  rows.replaceChildren();
  const name = safe(profile?.form, 160).split('/')[1] || 'Round';
  const form = name[0].toUpperCase() + name.slice(1);
  put('coverage-note', profile ? `${form} · ${profile.complete ? 'complete' : 'incomplete'}` +
    (isCount(profile.total) && profile.total > 0 && isCount(profile.completed) ? ` · ${profile.completed}/${profile.total} attempted` : '') +
    (profile.failure ? ` · ${safe(profile.failure, 64).replaceAll('-', ' ')}` : '') : 'Waiting for a saved evaluation.');
  for (const skill of profile?.skills || []) {
    const line = document.createElement('div');
    const label = document.createElement('span');
    label.textContent = skill.label;
    const score = document.createElement('strong');
    score.textContent = isCount(skill.correct) && isCount(skill.answered) ? `${skill.correct} / ${skill.answered}` : '—';
    const missed = isCount(skill.correct) && isCount(skill.answered) && skill.correct <= skill.answered ? skill.answered - skill.correct : null;
    const note = document.createElement('small');
    note.textContent = skill.form + (skill.partial ? ' · interrupted form' : '') +
      (missed > 0 ? ` · ${missed} missed` : '') +
      (isCount(skill.answered) && isCount(skill.total) && skill.answered < skill.total ? ` · ${skill.total - skill.answered} ungraded` : '');
    line.append(label, score, note);
    rows.append(line);
  }
  if (!rows.children.length) rows.textContent = 'No mapped skill examples in this run.';
  const target = byId('exam-counts');
  target.replaceChildren();
  for (const exam of exams || []) {
    const heading = document.createElement('strong');
    heading.textContent = `${exam.form} · ${exam.partition}`;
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
  if (!target.children.length) target.textContent = 'No completed exam sections available on this host.';
}

const sheet = byId('run-sheet');
let recentSnapshot = '';
let openRuns = [];
let selectedRun = 0;
let lastSheetTrigger = null;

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
  put('sheet-model', safe(row.model, 256) || 'Model unavailable');
  put('sheet-meta', [row.complete ? 'Complete' : 'Partial', safe(row.suite_version, 160).split('/').at(-1),
    row.created && new Date(row.created).toLocaleString()].filter(Boolean).join(' · '));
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
}

byId('sheet-newer').onclick = () => review(selectedRun - 1);
byId('sheet-older').onclick = () => review(selectedRun + 1);
sheet.addEventListener('close', () => {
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
    const item = document.createElement('li'); item.textContent = 'No saved ability results yet.'; list.append(item); return;
  }
  for (const [index, row] of runs.entries()) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.setAttribute('aria-haspopup', 'dialog');
    const title = document.createElement('strong');
    title.textContent = formName(row) || 'Ability run';
    const score = document.createElement('span');
    score.textContent = isCount(row.correct) && isCount(row.scored_total) && row.scored_total > 0
      ? `${row.complete ? '' : 'Partial '}${row.correct} / ${row.scored_total}` : safe(row.state || 'incomplete', 64);
    if (!row.complete) score.className = 'interrupted';
    const detail = document.createElement('small');
    detail.textContent = [safe(row.model, 256) || 'Model unavailable', row.created && new Date(row.created).toLocaleString(),
      row.personal_best && 'Personal best'].filter(Boolean).join(' · ');
    button.append(title, score, detail);
    if (row.complete && row.prior_best) {
      const line = document.createElement('small');
      const delta = row.correct - row.prior_best.correct;
      line.className = 'delta';
      line.textContent = `${delta === 0 ? 'Tied' : `${delta > 0 ? '+' : ''}${delta}`} vs previous best`;
      button.append(line);
    }
    button.onclick = () => {
      lastSheetTrigger = button;
      openRuns = runs;
      review(index);
      sheet.showModal();
    };
    item.append(button);
    list.append(item);
  }
}

function showBests(rows) {
  const list = byId('personal-bests'); list.replaceChildren();
  if (!Array.isArray(rows) || !rows.length) {
    const item = document.createElement('li'); item.textContent = 'No complete-lap personal bests recorded.'; list.append(item); return;
  }
  for (const row of rows.slice(0, 5)) {
    const item = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = `${formName(row) || 'Form'}${row.slice_name ? ` · ${safe(row.slice_name, 48)}` : ''}`;
    const score = document.createElement('span');
    score.textContent = isCount(row.correct) && isCount(row.total) ? `${row.correct} / ${row.total}` : 'Score unavailable';
    const model = document.createElement('small');
    model.textContent = [safe(row.model || 'Model unavailable', 256), safe(row.suite_version, 160).split('/').at(-1),
      row.created && new Date(row.created).toLocaleDateString()].filter(Boolean).join(' · ');
    item.append(title, score, model); list.append(item);
  }
}

function showTelemetry(t) {
  const gpu = Array.isArray(t.gpu) ? t.gpu[0] : null;
  put('gpu-name', gpu?.name || 'GPU metrics unavailable');
  put('gpu-temp', Number.isFinite(gpu?.temperature_c) ? `${gpu.temperature_c}` : '—');
  put('gpu-util', Number.isFinite(gpu?.utilization_percent) ? `${gpu.utilization_percent}` : '—');
  put('gpu-vram', Number.isFinite(gpu?.vram_used_mib) ? `${(gpu.vram_used_mib / 1024).toFixed(1)} GiB` : '—');
  put('gpu-vram-total', Number.isFinite(gpu?.vram_total_mib) ? `of ${(gpu.vram_total_mib / 1024).toFixed(1)} GiB` : 'VRAM');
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
  put('assistant-state', safe(assistant.phase || 'unknown', 64)); put('assistant-model', safe(assistant.model || 'Model unavailable', 256));
  put('cpu-load', Number.isFinite(t.cpu_load_1m) ? t.cpu_load_1m.toFixed(2) : '—');
  history.push({temp: gpu?.temperature_c, util: gpu?.utilization_percent});
  if (history.length > 120) history.shift();
  updateChart();
}

async function refresh() {
  const [watch, telemetry] = await Promise.allSettled([api('/api/monitor/watch'), api('/api/telemetry')]);
  if (watch.status === 'fulfilled') {
    showWatch(watch.value);
    put('updated', `Updated ${new Date().toLocaleTimeString()}`);
  } else {
    updateEtaTracker(etaTracker, null, Date.now());
    showDuel(null);
    byId('running-details').hidden = true;
    byId('trouble-spots').hidden = true;
    byId('concurrent-alert').hidden = true;
    byId('watch-state').className = 'pill warning';
    put('updated', 'Snapshot unavailable');
    put('watch-state', 'Unavailable');
    put('activity-title', 'Live feed unavailable');
    put('activity-stage', 'The last snapshot may be stale; retrying automatically.');
    put('watch-note', 'Saved results below may be out of date.');
  }
  showTelemetry(telemetry.status === 'fulfilled' ? telemetry.value : {});
  const failures = [watch, telemetry].filter(value => value.status === 'rejected').length;
  put('connection', failures === 0 ? 'Connected' : failures === 2 ? 'Connection lost' : 'Partial connection');
  byId('connection').className = failures ? 'bad' : 'ok';
}

async function pollFeed() {
  try {
    if (!document.hidden) await refresh();
  } finally {
    setTimeout(pollFeed, 5000);
  }
}
pollFeed();

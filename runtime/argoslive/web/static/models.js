(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const norm = (raw) => argos.normModel ? argos.normModel(raw) : String(raw || '').replace(/^ollama\//i, '').trim();
  const fmtInt = (n) => Number(n).toLocaleString();
  const authHeaders = () => (argos.desktop && argos.token ? { 'X-Argos-Token': argos.token } : {});
  const pageHref = (path) => {
    if (!argos.desktop || !argos.token) return path;
    const [base, hash] = path.split('#');
    const sep = base.includes('?') ? '&' : '?';
    return base + sep + 'token=' + encodeURIComponent(argos.token) + (hash ? '#' + hash : '');
  };
  const VERDICT_TEXT = {
    'every-run-higher': 'Every run after scored higher',
    'every-run-lower': 'Every run after scored lower',
    overlaps: 'Scores overlap',
    'too-few-runs': 'Too few runs to tell',
    first: 'First runs saved'
  };
  const VERDICT_TONE = {
    'every-run-higher': 'pass',
    'every-run-lower': 'fail',
    overlaps: '',
    'too-few-runs': 'warn',
    first: 'info'
  };
  const TUNEUP_DIALS = {
    thinking: { title: 'thinking', say: (v) => v ? 'on' : 'off' },
    room: { title: 'room to answer', say: (v) => fmtInt(v) + ' tokens' },
    variety: { title: 'variety', say: (v) => v === null ? 'model’s own' : String(v) }
  };
  const NEAR_TOP = 0.9;

  const settings = $('to-settings');
  settings.href = argos.href('settings');
  settings.textContent = argos.desktop ? 'Change models and settings' : 'Phone chat and controls';

  if (argos.route('tuneup')) {
    $('to-tuneup').firstChild.href = argos.href('tuneup');
    $('to-tuneup').hidden = false;
  }
  if (argos.route('lab')) {
    $('to-score-history').firstChild.href = argos.href('lab');
    $('to-score-history').hidden = false;
  }

  const groups = [
    ['test', 'Test a model'],
    ['results', 'Look at results and choose'],
    ['improve', 'How Argos improves itself']
  ];
  const groupItems = new Map(groups.map(([id]) => [id, []]));
  const tools = [
    ['evaluate', 'Pick a test and start it.', 'test'],
    ['watch', 'Follow a test question by question, with heat and memory.', 'test'],
    ['arena', 'See which model did better on each test.', 'results'],
    ['evolution', 'What Argos tried to improve, and whether it helped.', 'improve'],
    ['lab', 'Every saved score, question by question.', 'results'],
    ['practice', 'Long practice sets and their reviews.', 'test'],
    ['mission', 'Step-by-step training for a new setup.', 'test'],
    ['selfImprove', 'Let Argos test one change to itself.', 'improve'],
    ['library', argos.desktop ? 'Check the archive files Argos reads.' : 'Check what is on the archive drives.', 'improve'],
    ['modelArena', 'A read-only view of the model comparison.', 'results'],
    ['deck', 'The old home page: hardware and all recent runs.', 'results']
  ];
  for (const [key, about, group] of tools) {
    const route = argos.route(key);
    if (!route || (key === 'selfImprove' && !argos.desktop)) continue;
    groupItems.get(group).push({ key, label: route.label, about });
    if (key === 'arena' && argos.route('faceoff')) {
      groupItems.get('results').push({
        key: 'faceoff',
        label: argos.route('faceoff').label,
        about: 'Ask two models the same question and vote blind.'
      });
    }
  }
  const wideScreen = window.matchMedia('(min-width: 701px)');
  for (const [id, heading] of groups) {
    const items = groupItems.get(id);
    if (!items.length) continue;
    const fold = document.createElement('details');
    fold.className = 'm-group';
    fold.dataset.group = id;
    fold.open = wideScreen.matches;
    const summary = document.createElement('summary');
    summary.append(
      Object.assign(document.createElement('span'), { textContent: heading }),
      Object.assign(document.createElement('small'), { textContent: items.length + (items.length === 1 ? ' page' : ' pages') })
    );
    const list = document.createElement('div');
    list.className = 'm-group-links';
    for (const item of items) {
      const link = document.createElement('a');
      link.href = argos.href(item.key);
      link.append(
        Object.assign(document.createElement('b'), { textContent: item.label }),
        Object.assign(document.createElement('span'), { textContent: item.about })
      );
      list.append(link);
    }
    fold.append(summary, list);
    $('tools').append(fold);
  }

  let activity = argos.activity;
  let tuneupState = argos.desktop ? 'loading' : 'unavailable'; // 'loading' | 'ready' | 'offline' | 'error' | 'unavailable'
  let tuneupData = null;
  let historyState = 'loading'; // 'loading' | 'ready' | 'error'
  let historyData = null;
  let compareKey = '';
  let compareState = 'idle'; // 'idle' | 'loading' | 'ready' | 'error'
  let compareNoReply = null;
  let lastNextStepText = '';
  let evoKey = '';
  let evoState = 'idle'; // 'idle' | 'loading' | 'ready' | 'error'
  let evoMatch = null; // { experiment_id, title, by } | null

  function formatVal(value) {
    if (value === null || value === undefined) return 'not recorded';
    if (typeof value === 'boolean') return value ? 'on' : 'off';
    if (typeof value === 'number') return fmtInt(value);
    return String(value);
  }
  function formatChange(change) {
    const key = change && change.setting;
    const from = change && change.from;
    const to = change && change.to;
    if (key === 'answer_limit') return 'Answer limit ' + formatVal(from) + ' → ' + formatVal(to) + (to == null ? '' : ' tokens');
    if (key === 'context') return 'Context ' + formatVal(from) + ' → ' + formatVal(to) + (to == null ? '' : ' tokens');
    if (key === 'thinking') {
      if (from === false && to === true) return 'Thinking on';
      if (from === true && to === false) return 'Thinking off';
      return 'Thinking ' + formatVal(from) + ' → ' + formatVal(to);
    }
    if (key === 'temperature') return 'Temperature ' + formatVal(from) + ' → ' + formatVal(to);
    if (key === 'instructions') {
      if (from == null && to != null) return 'Instructions recorded';
      if (to == null) return 'Instructions not recorded';
      return 'New instructions';
    }
    if (key === 'model_build') return 'Different model file';
    if (key === 'other') return 'Other settings';
    return String(key || 'Setting') + ' ' + formatVal(from) + ' → ' + formatVal(to);
  }
  function formatKeptChange(kept) {
    const dial = TUNEUP_DIALS[kept.dial];
    const changeText = dial
      ? dial.title + ' ' + dial.say(kept.was) + ' → ' + dial.say(kept.now)
      : String(kept.dial || 'setting') + ' ' + String(kept.was) + ' → ' + String(kept.now);
    const name = argos.friendlyModel(kept.model) || kept.model;
    return 'Kept in Tune-up: ' + name + ' (' + changeText + ').';
  }

  function versionParts(v) {
    return String(v || '').split('.').map((part) => (/^\d+$/.test(part) ? Number(part) : part));
  }
  function compareVersions(a, b) {
    const pa = versionParts(a), pb = versionParts(b);
    const len = Math.max(pa.length, pb.length);
    for (let i = 0; i < len; i++) {
      const av = pa[i] ?? 0, bv = pb[i] ?? 0;
      if (typeof av === 'number' && typeof bv === 'number') {
        if (av !== bv) return av - bv;
      } else {
        const cmp = String(av).localeCompare(String(bv));
        if (cmp) return cmp;
      }
    }
    return 0;
  }
  function friendlyTest(name) {
    const formatted = argos.formatSuiteTitle ? argos.formatSuiteTitle(name) : '';
    if (formatted && formatted !== 'Recorded run') return formatted;
    return String(name || 'Test').replace(/[-_]+/g, ' ').replace(/^./, (c) => c.toUpperCase());
  }
  function pointsOrdered(line) {
    const pts = line && Array.isArray(line.points) ? line.points : [];
    if (pts.length <= 1) return true;
    const lastMs = timeValue(pts[pts.length - 1].created);
    return pts.slice(0, -1).every((pt) => timeValue(pt.created) <= lastMs);
  }
  function newestStretch(line) {
    const st = line && Array.isArray(line.stretches) ? line.stretches : [];
    return st.length ? st[st.length - 1] : null;
  }
  function currentLinesFor(chatTag) {
    if (!chatTag || !historyData || !Array.isArray(historyData.lines)) return [];
    const want = norm(chatTag);
    const modelLines = historyData.lines.filter((line) => norm(line.model) === want && Array.isArray(line.points) && line.points.length);
    if (!modelLines.length) return [];
    const latest = new Map();
    for (const line of modelLines) {
      if (line.path !== 'assistant') continue;
      const cur = latest.get(line.test);
      if (!cur || compareVersions(line.version, cur.version) > 0) latest.set(line.test, line);
    }
    if (!latest.size) {
      for (const line of modelLines) {
        const cur = latest.get(line.test);
        if (!cur || compareVersions(line.version, cur.version) > 0) latest.set(line.test, line);
      }
    }
    return [...latest.values()].sort((a, b) => {
      const am = timeValue(a.points[a.points.length - 1].created);
      const bm = timeValue(b.points[b.points.length - 1].created);
      return bm - am || a.test.localeCompare(b.test);
    });
  }
  function latestSetupChange(lines) {
    let best = null;
    for (const line of lines) {
      const st = line.stretches || [];
      if (st.length < 2) continue;
      const prev = st[st.length - 2], cur = st[st.length - 1];
      const prevPt = line.points[prev.last], curPt = line.points[cur.last];
      if (!prevPt || !curPt) continue;
      // A setup is as new as its first run: running an old one again does not make it the last change.
      const firstPt = line.points[cur.first] || curPt;
      const ms = timeValue(firstPt.created);
      if (!best || ms > best.ms || (ms === best.ms && line.test.localeCompare(best.line.test) < 0)) {
        best = { line, prev, cur, prevPt, curPt, firstPt, ms };
      }
    }
    return best;
  }
  function compareHref(change) {
    return pageHref('/tests?test=' + encodeURIComponent(change.line.test) +
      '&before=' + encodeURIComponent(change.prevPt.run_id) +
      '&after=' + encodeURIComponent(change.curPt.run_id));
  }
  // Opens the test with its "Run it again?" question showing. Nothing starts until that is answered.
  function againHref(line) {
    return pageHref('/tests?test=' + encodeURIComponent(line.test) + '&again=1');
  }
  function tuneupInfoFor(chatTag) {
    if (!argos.desktop || tuneupState !== 'ready' || !tuneupData || tuneupData.offline) return null;
    const model = (tuneupData.models || []).find((m) => norm(m.tag) === norm(chatTag));
    if (!model || !model.now) return null;
    const offered = ((tuneupData.dials && tuneupData.dials.room) || []).filter((v) => v <= model.context);
    const maxRoom = offered.length ? Math.max(...offered) : model.now.room;
    return { model, maxRoom };
  }
  // Settings that are different now from the ones a test's newest run used. Desktop only: phones have no settings feed.
  function movedSince(line, chatTag) {
    const info = tuneupInfoFor(chatTag);
    const setup = (newestStretch(line) || {}).setup;
    if (!info || !setup || line.path !== 'assistant') return [];
    const now = info.model.now;
    const pairs = [
      ['room', 'room to answer', setup.answer_limit, now.room, (v) => fmtInt(v) + ' tokens'],
      ['thinking', 'thinking', setup.thinking, now.thinking, (v) => v ? 'on' : 'off'],
      ['context', 'context', setup.context, info.model.context, (v) => fmtInt(v) + ' tokens'],
      ['variety', 'variety', setup.temperature, now.variety, String]
    ];
    // A value that was not recorded, or that the model decides for itself, cannot be compared.
    return pairs.filter(([, , was, is]) => was != null && is != null && was !== is)
      .map(([key, name, was, is, say]) => ({ key, name, was: say(was), is: say(is) }));
  }
  // Rebuild links only when what they say changed, so the 30-second refresh cannot take away keyboard focus.
  const drawn = new Map();
  function fill(host, key, build) {
    if (drawn.get(host) === key) return;
    drawn.set(host, key);
    const held = host.contains(document.activeElement) ? document.activeElement.textContent : null;
    host.replaceChildren(...build());
    if (held === null) return;
    const controls = [...host.querySelectorAll('a, button')];
    const next = controls.find((el) => el.textContent === held) || controls[0];
    if (next) next.focus();
  }
  function runningInfo() {
    const run = activity && Array.isArray(activity.runs) ? activity.runs.find((r) => r && r.status === 'running') : null;
    if (run) return { kind: 'run', run };
    if (argos.desktop && tuneupData && tuneupData.job && tuneupData.job.phase === 'testing') return { kind: 'tuneup', job: tuneupData.job };
    return null;
  }
  function maybeLoadCompare(chatTag, weak) {
    const first = weak[0];
    const stretch = first ? newestStretch(first) : null;
    const pts = first ? first.points : [];
    const wantKey = first && stretch && stretch.runs >= 2 && pts.length >= 2 && argos.desktop && !runningInfo()
      ? [norm(chatTag), pts[pts.length - 2].run_id, pts[pts.length - 1].run_id].join('|')
      : '';
    if (!wantKey) {
      compareKey = '';
      compareState = 'idle';
      compareNoReply = null;
      return;
    }
    if (wantKey === compareKey) return;
    compareKey = wantKey;
    compareState = 'loading';
    compareNoReply = null;
    const beforeId = pts[pts.length - 2].run_id;
    const afterId = pts[pts.length - 1].run_id;
    const url = '/api/score-history/compare?before=' + encodeURIComponent(beforeId) + '&after=' + encodeURIComponent(afterId);
    fetch(url, { cache: 'no-store', headers: authHeaders() })
      .then((res) => res.ok ? res.json() : Promise.reject(Error('Unavailable')))
      .then((body) => {
        if (compareKey !== wantKey) return;
        const val = body && body.after ? body.after.no_reply : null;
        compareNoReply = typeof val === 'number' && Number.isFinite(val) ? val : null;
        compareState = 'ready';
        paint();
      })
      .catch(() => {
        if (compareKey !== wantKey) return;
        compareNoReply = null;
        compareState = 'error';
        paint();
      });
  }
  function makeLinkBtn(text, href, primary) {
    const a = document.createElement('a');
    a.className = 'adv-btn' + (primary ? ' adv-btn-primary' : '');
    a.href = href;
    a.textContent = text;
    return a;
  }
  function makeActionBtn(text, onClick, primary) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'adv-btn' + (primary ? ' adv-btn-primary' : '');
    b.textContent = text;
    b.addEventListener('click', onClick);
    return b;
  }
  function chooseNextStep(chatTag, current, weak, lastChange) {
    // Rule 1: while a test is running, the next step is always to watch it.
    const live = runningInfo();
    if (live) {
      if (live.kind === 'run') {
        const name = live.run.title ? friendlyTest(live.run.title) : 'A test';
        return {
          rule: 'running',
          title: 'Watch the running test',
          why: name + ' is running right now.' + (historyState === 'error' ? ' Saved scores could not be loaded.' : ''),
          action: argos.route('watch') ? makeLinkBtn('Watch live', argos.href('watch'), true) : null
        };
      }
      return {
        rule: 'running-tuneup',
        title: 'Watch Tune-up',
        why: 'A Tune-up comparison is running right now.',
        action: argos.route('tuneup') ? makeLinkBtn('Open Tune-up', argos.href('tuneup'), true) : null
      };
    }
    // Rule 2: score history failed to load.
    if (historyState === 'error') {
      return {
        rule: 'feed-error',
        title: 'Saved scores could not be loaded',
        why: 'Score history is not answering right now, so a next step cannot be picked from past runs.',
        action: makeActionBtn('Try again', () => { historyState = 'loading'; paint(); loadHistory(); }, true)
      };
    }
    // Rule 3: Argos offline or no chat model selected.
    if (!chatTag) {
      if (activity === false) {
        return {
          rule: 'offline',
          title: 'Argos is not answering',
          why: 'Reload once Argos is back to check saved scores and pick a next step.',
          action: null
        };
      }
      return {
        rule: 'no-model',
        title: 'Choose a chat model',
        why: 'No model is selected to answer chat yet.',
        action: argos.route('settings')
          ? makeLinkBtn(argos.desktop ? 'Open Settings' : 'Open Phone controls', argos.href('settings'), true)
          : null
      };
    }
    if (historyState === 'loading') {
      return { rule: 'loading', title: 'Checking saved scores…', why: '', action: null };
    }
    // Rule 4: chat model has no saved tests yet.
    const modelName = argos.friendlyModel(chatTag) || chatTag;
    if (!current.length) {
      return {
        rule: 'no-scores',
        title: argos.desktop && argos.route('evaluate') ? 'Run a test on ' + modelName : 'No saved tests yet',
        why: argos.desktop && argos.route('evaluate')
          ? 'No completed tests are saved for this model yet, so there is nothing to compare.'
          : 'No completed tests are saved for this model yet. Start one from the desktop app to see where it is weak.',
        action: argos.desktop && argos.route('evaluate') ? makeLinkBtn('Run a test', argos.href('evaluate'), true) : null
      };
    }
    // Rule 5: a weak test was last run with other settings than the model has now, and can be run here.
    const stale = weak.find((line) => line.can_start && movedSince(line, chatTag).length);
    if (stale && argos.route('lab')) {
      const moved = movedSince(stale, chatTag);
      return {
        rule: 'settings-changed',
        title: 'Run ' + friendlyTest(stale.test) + ' again',
        why: 'Its newest run was made with other settings. Since then: ' +
          moved.map((m) => m.name + ' ' + m.was + ' → ' + m.is).join(', ') + '.',
        action: makeLinkBtn('Run it again', againHref(stale), true)
      };
    }
    const weakest = weak[0] || null;
    const stretch = weakest ? newestStretch(weakest) : null;
    // Rule 6: weakest test has only 1 run on its newest setup — too few to tell.
    if (weakest && stretch && stretch.runs === 1) {
      const testName = friendlyTest(weakest.test);
      const canRun = argos.desktop && Boolean(weakest.can_start) && Boolean(argos.route('lab'));
      return {
        rule: 'one-run',
        title: canRun ? 'Run ' + testName + ' again' : 'See score history for ' + testName,
        why: canRun
          ? 'Only 1 run with its newest setup is saved, which is too few to tell what it usually scores.'
          : 'Only 1 run with its newest setup is saved, which is too few to tell what it usually scores.' +
            (argos.desktop ? ' This test cannot be started from the app.' : ' Run it again from the desktop app.'),
        action: argos.route('lab')
          ? makeLinkBtn(canRun ? 'Run it again' : 'See score history', canRun ? againHref(weakest) : pageHref('/tests?test=' + encodeURIComponent(weakest.test)), true)
          : null
      };
    }
    const tuneupInfo = tuneupInfoFor(chatTag);
    // Rule 7: weakest test left 2+ questions unanswered and room to answer is below the max offered in Tune-up.
    if (weakest && tuneupInfo && 'room' in tuneupInfo.model.now &&
        compareNoReply !== null && compareNoReply >= 2 &&
        !movedSince(weakest, chatTag).some((m) => m.key === 'room') &&
        tuneupInfo.model.now.room < tuneupInfo.maxRoom) {
      const testName = friendlyTest(weakest.test);
      return {
        rule: 'unanswered-room',
        title: 'Try more room to answer in Tune-up',
        why: 'The newest ' + testName + ' run left ' + compareNoReply + ' questions unanswered, and room to answer is ' +
          fmtInt(tuneupInfo.model.now.room) + ' tokens (up to ' + fmtInt(tuneupInfo.maxRoom) + ' offered).',
        action: makeLinkBtn('Open Tune-up', pageHref('/tuneup?model=' + encodeURIComponent(chatTag) + '&dial=room'), true)
      };
    }
    // Wait briefly if the single compare fetch is still running on desktop before falling through from Rule 7 to Rule 8.
    if (weakest && tuneupInfo && compareState === 'loading') {
      return { rule: 'checking-compare', title: 'Checking the weakest test…', why: '', action: null };
    }
    // Rule 8: another weak test on desktop when Tune-up is available.
    if (weakest && tuneupInfo) {
      const last = weakest.points[weakest.points.length - 1];
      const testName = friendlyTest(weakest.test);
      return {
        rule: 'tuneup',
        title: 'Try one change in Tune-up',
        why: testName + ' scored ' + last.correct + ' of ' + weakest.total + ' on its ' +
          (pointsOrdered(weakest) ? 'newest' : 'last listed') + ' run. Tune-up tries one setting on its own questions and shows whether the score moves.',
        action: makeLinkBtn('Open Tune-up', pageHref('/tuneup?model=' + encodeURIComponent(chatTag)), true)
      };
    }
    // Rule 9: weak test when Tune-up is unavailable/offline or on phone.
    if (weakest && lastChange) {
      const verdict = (VERDICT_TEXT[lastChange.cur.verdict] || lastChange.cur.verdict || '').toLowerCase();
      const offlineNote = argos.desktop && tuneupState !== 'loading' ? 'Tune-up is unavailable right now. ' : '';
      return {
        rule: 'see-change',
        title: 'See what changed last',
        why: offlineNote + 'The newest setup change on ' + friendlyTest(lastChange.line.test) + ' reads: ' + verdict + '.',
        action: argos.route('lab') ? makeLinkBtn('See what changed', compareHref(lastChange), true) : null
      };
    }
    if (weakest) {
      const last = weakest.points[weakest.points.length - 1];
      const offlineNote = argos.desktop && tuneupState !== 'loading' ? 'Tune-up is unavailable right now. ' : '';
      return {
        rule: 'weak-history',
        title: 'See score history',
        why: offlineNote + friendlyTest(weakest.test) + ' scored ' + last.correct + ' of ' + weakest.total +
          ' on its ' + (pointsOrdered(weakest) ? 'newest' : 'last listed') + ' run.',
        action: argos.route('lab') ? makeLinkBtn('See score history', pageHref('/tests?test=' + encodeURIComponent(weakest.test)), true) : null
      };
    }
    // Rule 10: all current tests are near the top (90% or higher).
    if (lastChange) {
      return {
        rule: 'top-see-change',
        title: 'See what changed last',
        why: (current.length === 1 ? 'The current test is' : 'All ' + current.length + ' current tests are') +
          ' at 90% or higher. Review the newest setup change on ' + friendlyTest(lastChange.line.test) + '.',
        action: argos.route('lab') ? makeLinkBtn('See what changed', compareHref(lastChange), true) : null
      };
    }
    return {
      rule: 'top-history',
      title: 'See score history',
      why: (current.length === 1 ? 'The current test is' : 'All ' + current.length + ' current tests are') +
        ' at 90% or higher on their newest run.',
      action: argos.route('lab') ? makeLinkBtn('See score history', pageHref('/tests?test=' + encodeURIComponent(current[0].test)), true) : null
    };
  }
  function paintWeakSection(chatTag) {
    const current = currentLinesFor(chatTag);
    const allWeak = current
      .filter((line) => {
        const last = line.points[line.points.length - 1];
        return (last.correct / Math.max(1, line.total)) < NEAR_TOP;
      })
      .sort((a, b) => {
        const al = a.points[a.points.length - 1], bl = b.points[b.points.length - 1];
        const ap = al.correct / Math.max(1, a.total), bp = bl.correct / Math.max(1, b.total);
        return ap - bp || al.correct - bl.correct || timeValue(bl.created) - timeValue(al.created) || a.test.localeCompare(b.test);
      });
    const weak = allWeak.slice(0, 3);
    const nearTop = current.length - allWeak.length;
    const lastChange = latestSetupChange(current);

    maybeLoadCompare(chatTag, weak);

    const step = chooseNextStep(chatTag, current, weak, lastChange);
    $('next-step').dataset.rule = step.rule;
    const titleText = step.title;
    if (titleText !== lastNextStepText) {
      lastNextStepText = titleText;
      $('next-step-title').textContent = titleText;
    }
    $('next-step-why').textContent = step.why;
    $('next-step-why').hidden = !step.why;
    fill($('next-step-action'), step.action ? [step.rule, step.action.textContent, step.action.href].join('|') : '',
      () => step.action ? [step.action] : []);
    $('next-step-action').hidden = !step.action;

    const summary = $('weak-summary');
    const stateEl = $('weak-state');
    const list = $('weak-list');

    if (historyState === 'loading') {
      summary.textContent = '';
      stateEl.textContent = '';
      stateEl.hidden = true;
      fill(list, '', () => []);
      return;
    }
    if (historyState === 'error') {
      summary.textContent = '';
      stateEl.textContent = 'Score history could not be loaded right now.';
      stateEl.hidden = false;
      fill(list, '', () => []);
      return;
    }
    if (!chatTag || !current.length) {
      summary.textContent = '';
      stateEl.textContent = !chatTag
        ? 'Choose a chat model to see its weakest tests.'
        : 'No saved tests yet for ' + (argos.friendlyModel(chatTag) || chatTag) + '.';
      stateEl.hidden = false;
      fill(list, '', () => []);
      return;
    }

    if (!allWeak.length) {
      summary.textContent = current.length === 1
        ? 'The 1 current test is near the top (90% or higher).'
        : 'All ' + current.length + ' current tests are near the top (90% or higher).';
      stateEl.textContent = 'No current tests are below 90%.';
      stateEl.hidden = false;
      fill(list, '', () => []);
      return;
    }

    const extra = allWeak.length - weak.length;
    summary.textContent = nearTop + ' of ' + current.length + ' current ' + (current.length === 1 ? 'test is' : 'tests are') +
      ' near the top (90% or higher).' + (extra > 0 ? ' ' + extra + ' more below 90% in Test results.' : '');
    stateEl.hidden = true;
    stateEl.textContent = '';

    fill(list, JSON.stringify(weak.map((line) => [line.test, line.version, line.can_start, line.points[line.points.length - 1],
      newestStretch(line), movedSince(line, chatTag)])), () => weak.map((line) => {
      const card = document.createElement('article');
      card.className = 'm-weak-card';
      const head = document.createElement('div');
      head.className = 'm-weak-head';
      const title = document.createElement('h3');
      title.textContent = friendlyTest(line.test);
      head.append(title);
      if (line.path !== 'assistant') {
        const badge = Object.assign(document.createElement('span'), { className: 'adv-badge', textContent: 'Model-only' });
        head.append(badge);
      }
      const last = line.points[line.points.length - 1];
      const stretch = newestStretch(line);
      const score = Object.assign(document.createElement('p'), {
        className: 'm-weak-score',
        textContent: last.correct + ' of ' + line.total + ' ' + (pointsOrdered(line) ? 'newest' : 'last listed')
      });
      const rangeText = !stretch ? ''
        : stretch.runs === 1 ? '1 run with its newest setup'
          : (stretch.lowest === stretch.highest ? String(stretch.lowest) : stretch.lowest + '–' + stretch.highest) +
            ' of ' + line.total + ' over ' + stretch.runs + ' runs with its newest setup';
      const meta = Object.assign(document.createElement('p'), {
        className: 'm-weak-meta',
        textContent: rangeText + (line.version ? ' · v' + line.version : '')
      });
      const moved = movedSince(line, chatTag);
      const since = moved.length ? Object.assign(document.createElement('p'), {
        className: 'm-weak-meta m-weak-since',
        textContent: 'Changed since: ' + moved.map((m) => m.name + ' ' + m.was + ' → ' + m.is).join(', ')
      }) : null;
      const links = document.createElement('div');
      links.className = 'm-weak-links';
      if (argos.route('lab')) {
        const hist = document.createElement('a');
        hist.href = pageHref('/tests?test=' + encodeURIComponent(line.test));
        hist.textContent = 'See score history';
        links.append(hist);
        if (argos.desktop && line.can_start) {
          const again = document.createElement('a');
          again.href = againHref(line);
          again.textContent = 'Run it again';
          links.append(again);
        }
      }
      card.append(...[head, score, meta, since, links].filter(Boolean));
      return card;
    }));
  }
  // An experiment records its baseline runs too, and those say nothing about where a change came from. Only a
  // challenger run links one to this setup, and only its own hypothesis can say who proposed it.
  function maybeCheckEvolution(runIds) {
    const key = runIds.join('|');
    if (!key || !argos.route('evolution')) {
      evoKey = '';
      evoState = 'idle';
      evoMatch = null;
      return;
    }
    if (key === evoKey) return;
    evoKey = key;
    evoState = 'loading';
    evoMatch = null;
    (async () => {
      try {
        const res = await fetch('/api/evolution', { cache: 'no-store', headers: authHeaders() });
        const snap = await res.json().catch(() => null);
        if (evoKey !== key) return;
        if (!res.ok || !snap || !Array.isArray(snap.experiments)) throw Error('Unavailable');
        const allReals = snap.has_live_experiments
          ? snap.experiments.filter((exp) => exp && !exp.synthetic_rehearsal && exp.experiment_id)
          : [];
        const candidates = allReals.slice(0, 5);
        let found = null;
        for (const exp of candidates) {
          const vRes = await fetch('/api/evolution/' + encodeURIComponent(exp.experiment_id), { cache: 'no-store', headers: authHeaders() });
          const view = await vRes.json().catch(() => null);
          if (evoKey !== key) return;
          if (!vRes.ok || !view || !view.meta || view.meta.synthetic_rehearsal) continue;
          const events = Array.isArray(view.events) ? view.events : [];
          const tested = events.some((ev) => ev && Array.isArray(ev.evidence_refs) && ev.evidence_refs.some((ref) => ref &&
            ref.kind === 'run' && runIds.includes(ref.id) && String(ref.label || '').startsWith('challenger')));
          if (tested) {
            const idea = events.find((ev) => ev && ev.kind === 'hypothesis' && ev.actor);
            const titleItem = {
              experiment_id: exp.experiment_id,
              title: view.meta.title || exp.title,
              suite: view.meta.suite || exp.suite,
              last_event_at: view.last_event_at || exp.last_event_at,
              synthetic_rehearsal: false
            };
            const plainTitle = argos.formatExperimentTitle
              ? argos.formatExperimentTitle(titleItem, allReals)
              : (titleItem.title || 'Experiment');
            found = { experiment_id: exp.experiment_id, title: plainTitle, by: idea ? idea.actor.role : null };
            break;
          }
        }
        evoMatch = found;
        evoState = 'ready';
        paint();
      } catch {
        if (evoKey !== key) return;
        evoMatch = null;
        evoState = 'error';
        paint();
      }
    })();
  }
  function paintLastChange(chatTag, current, lastChange) {
    const emptyEl = $('last-change-empty');
    const bodyEl = $('last-change-body');
    const keptEl = $('kept-change');
    const kept = argos.desktop && tuneupData && tuneupData.kept ? tuneupData.kept : null;
    if (kept && argos.route('tuneup')) {
      keptEl.firstElementChild.textContent = formatKeptChange(kept);
      keptEl.querySelector('a').href = argos.href('tuneup');
      keptEl.hidden = false;
    } else {
      keptEl.hidden = true;
    }
    if (historyState === 'loading') {
      maybeCheckEvolution([]);
      emptyEl.textContent = 'Checking saved setup changes…';
      emptyEl.hidden = false;
      bodyEl.hidden = true;
      return;
    }
    if (historyState === 'error') {
      maybeCheckEvolution([]);
      emptyEl.textContent = 'Score history could not be loaded, so the last setup change could not be checked.';
      emptyEl.hidden = false;
      bodyEl.hidden = true;
      return;
    }
    if (!chatTag || !current.length || !lastChange) {
      maybeCheckEvolution([]);
      emptyEl.textContent = !chatTag
        ? 'Choose a chat model to see its last setup change.'
        : 'No setup changes recorded yet for this model’s current tests.';
      emptyEl.hidden = false;
      bodyEl.hidden = true;
      return;
    }
    emptyEl.hidden = true;
    bodyEl.hidden = false;
    maybeCheckEvolution(lastChange.line.points.slice(lastChange.cur.first, lastChange.cur.last + 1).map((pt) => pt.run_id));

    const when = formatDateShort(lastChange.firstPt.created);
    $('last-change-heading').textContent = friendlyTest(lastChange.line.test) + (when ? ' · ' + when : '');
    const changes = Array.isArray(lastChange.cur.changes) ? lastChange.cur.changes : [];
    $('last-change-changes').textContent = changes.length ? changes.map(formatChange).join(' · ') : 'Settings differed from the run before.';
    const verdictKey = lastChange.cur.verdict || '';
    const verdictEl = $('last-change-verdict');
    verdictEl.textContent = VERDICT_TEXT[verdictKey] || verdictKey || 'Not recorded';
    verdictEl.dataset.tone = VERDICT_TONE[verdictKey] || '';

    const whoEl = $('last-change-who');
    const linksEl = $('last-change-links');
    const links = [];
    if (argos.route('lab')) {
      const cmp = document.createElement('a');
      cmp.href = compareHref(lastChange);
      cmp.textContent = 'See what changed';
      links.push(cmp);
    }
    if (evoState === 'ready' && evoMatch) {
      const by = { argos: 'Argos', owner: 'the owner' }[evoMatch.by];
      whoEl.textContent = 'Tested in an experiment' + (by ? ' that ' + by + ' proposed: ' + evoMatch.title + '.'
        : ': ' + evoMatch.title + '. It does not record who proposed the change.');
      const evoLink = document.createElement('a');
      evoLink.href = pageHref('/evolution?id=' + encodeURIComponent(evoMatch.experiment_id));
      evoLink.textContent = 'Open the experiment';
      links.push(evoLink);
    } else if (evoState === 'error') {
      whoEl.textContent = 'Saved experiments could not be checked right now.';
    } else if (evoState === 'loading') {
      whoEl.textContent = 'Checking saved experiments…';
    } else {
      whoEl.textContent = 'Not recorded who made this change.';
    }
    fill(linksEl, links.map((link) => link.href).join('|'), () => links);
  }

  function formatDateShort(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString(undefined, { dateStyle: 'medium' });
  }
  function formatTokens(val) {
    return typeof val === 'number' && Number.isFinite(val) && val > 0 ? fmtInt(val) + ' tokens' : 'Not recorded';
  }
  function formatThinking(val, own) {
    if (own) return 'Model’s own';
    if (val === true) return 'On';
    if (val === false) return 'Off';
    return 'Not recorded';
  }
  function formatVariety(val) {
    if (val === null || val === undefined) return 'Model’s own';
    if (typeof val === 'number' && Number.isFinite(val)) return String(val);
    return 'Not recorded';
  }
  function timeValue(iso) {
    if (!iso) return 0;
    const ms = Date.parse(iso);
    return Number.isFinite(ms) ? ms : 0;
  }
  function newestAssistantRun(chatTag) {
    if (!chatTag || !historyData || !Array.isArray(historyData.lines)) return null;
    const want = norm(chatTag);
    let best = null;
    for (const line of historyData.lines) {
      if (line.path !== 'assistant' || norm(line.model) !== want) continue;
      for (const pt of line.points || []) {
        if (!pt || !pt.setup) continue;
        if (!best || timeValue(pt.created) > timeValue(best.created)) best = pt;
      }
    }
    return best;
  }
  function setSettingsRows(rows) {
    const dl = $('chat-settings');
    dl.replaceChildren(...rows.map(([term, val]) => {
      const wrap = document.createElement('div');
      wrap.append(Object.assign(document.createElement('dt'), { textContent: term }),
        Object.assign(document.createElement('dd'), { textContent: val }));
      return wrap;
    }));
    dl.hidden = !rows.length;
  }
  function paintSettings(chatTag) {
    const note = $('chat-settings-note');
    if (!chatTag) {
      note.textContent = activity === false ? 'Argos is not answering, so settings could not be checked.' : 'Choose a chat model to see its settings.';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    if (argos.desktop) {
      if (tuneupState === 'loading') {
        note.textContent = 'Checking present settings…';
        note.hidden = false;
        setSettingsRows([]);
        return;
      }
      if (tuneupState === 'ready' && tuneupData && !tuneupData.offline) {
        const model = (tuneupData.models || []).find((m) => norm(m.tag) === norm(chatTag));
        if (model && model.now) {
          const ownThink = !('thinking' in model.now);
          note.textContent = 'Present settings';
          note.hidden = false;
          setSettingsRows([
            ['Thinking', formatThinking(model.now.thinking, ownThink)],
            ['Room to answer', formatTokens(model.now.room)],
            ['Context', formatTokens(model.context)],
            ['Variety', formatVariety(model.now.variety)]
          ]);
          return;
        }
      }
      const lastRun = newestAssistantRun(chatTag);
      const reason = tuneupState === 'ready' && tuneupData && tuneupData.offline
        ? 'The model server is not answering.'
        : 'Present settings are unavailable right now.';
      if (lastRun) {
        const s = lastRun.setup || {};
        const when = formatDateShort(lastRun.created);
        note.textContent = reason + (when ? ' As of its last test, ' + when + '.' : ' From its last saved test.');
        note.hidden = false;
        setSettingsRows([
          ['Thinking', formatThinking(s.thinking, false)],
          ['Room to answer', formatTokens(s.answer_limit)],
          ['Context', formatTokens(s.context)],
          ['Variety', typeof s.temperature === 'number' ? String(s.temperature) : 'Not recorded']
        ]);
      } else {
        note.textContent = reason;
        note.hidden = false;
        setSettingsRows([]);
      }
      return;
    }
    // Phone: Tune-up settings feed does not exist here, so only report settings from the newest saved assistant run.
    if (historyState === 'loading') {
      note.textContent = 'Checking settings from saved tests…';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    if (historyState === 'error') {
      note.textContent = 'Saved tests could not be loaded right now, so settings from its last test are unavailable.';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    const lastRun = newestAssistantRun(chatTag);
    if (!lastRun) {
      note.textContent = 'No saved assistant tests yet for this model.';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    const s = lastRun.setup || {};
    const when = formatDateShort(lastRun.created);
    note.textContent = when ? 'As of its last test, ' + when + '.' : 'As of its last saved test.';
    note.hidden = false;
    setSettingsRows([
      ['Thinking', formatThinking(s.thinking, false)],
      ['Room to answer', formatTokens(s.answer_limit)],
      ['Context', formatTokens(s.context)],
      ['Variety', typeof s.temperature === 'number' ? String(s.temperature) : 'Not recorded']
    ]);
  }

  function paint() {
    const data = activity;
    const chatTag = data && data.assistant ? String(data.assistant) : '';
    const testTag = data && data.testModel ? String(data.testModel) : '';
    const sameModel = Boolean(chatTag && testTag && norm(chatTag) === norm(testTag));
    $('chat-model').textContent = !data ? 'Can’t tell right now' : argos.friendlyModel(chatTag) || 'None chosen';
    $('chat-tag').textContent = chatTag;
    $('test-same').hidden = !sameModel;
    $('test-slot').hidden = sameModel;
    document.querySelector('.m-hero-grid').classList.toggle('is-single', sameModel);
    if (!sameModel) {
      $('test-model').textContent = !data ? 'Can’t tell right now' : argos.friendlyModel(testTag) || 'None chosen';
      $('test-tag').textContent = testTag;
    }
    paintSettings(chatTag);

    const health = data && data.health;
    const items = health ? health.items : [];
    const ok = Boolean(data && health && !items.length && health.state !== 'unknown');
    $('health').dataset.state = ok ? 'ok' : items.length ? 'attention' : !data ? 'offline' : 'unknown';
    $('health-says').textContent = !data ? 'Argos is not answering, so nothing could be checked.'
      : !health ? 'This check is not available here yet.'
      : items.length ? (health.count === 1 ? 'One thing needs a look.' : health.count + ' things need a look.') +
        (health.unchecked.length ? ' Some checks could not run.' : '')
      : health.state === 'unknown' ? 'Nothing has failed that I can see, but some checks could not run: ' + health.unchecked.join(' ')
      : 'Yes. No failures waiting in the assistant, recent tests, or experiments.';
    $('health-items').hidden = !items.length;
    $('health-items').replaceChildren(...items.map((item) => {
      const row = document.createElement('li');
      const when = item.when ? new Date(item.when) : null;
      const line = document.createElement('p');
      line.textContent = [item.name, when && !isNaN(when) ? when.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '', item.detail]
        .filter(Boolean).map((part) => part.replace(/\.$/, '')).join('. ') + '.';
      const link = document.createElement('a');
      const route = argos.route(item.view) ? item.view : 'watch';
      link.href = argos.href(route);
      link.textContent = 'Open ' + argos.route(route).label;
      row.append(Object.assign(document.createElement('strong'), { textContent: item.title }), line, link);
      return row;
    }));
    paintWeakSection(chatTag);
    const current = currentLinesFor(chatTag);
    paintLastChange(chatTag, current, latestSetupChange(current));
  }

  async function loadTuneup() {
    if (!argos.desktop) return;
    try {
      const res = await fetch('/api/tuneup', { cache: 'no-store', headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body) throw Error('Unavailable');
      tuneupData = body;
      tuneupState = 'ready';
    } catch {
      tuneupData = null;
      tuneupState = 'error';
    }
    paint();
  }
  async function loadHistory() {
    try {
      const res = await fetch('/api/score-history', { cache: 'no-store', headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body || !Array.isArray(body.lines)) throw Error('Unavailable');
      historyData = body;
      historyState = 'ready';
    } catch {
      historyData = null;
      historyState = 'error';
    }
    paint();
  }

  if (argos.activity !== undefined) paint();
  // A run that started or ended since the last look means the saved scores may have moved.
  const runsKey = () => JSON.stringify(((activity && activity.runs) || []).map((run) => [run.run_id, run.title, run.status]));
  let seenRuns = argos.activity === undefined ? null : runsKey();
  addEventListener('argos-activity', (event) => {
    activity = event.detail;
    const now = runsKey();
    if (activity && (historyState === 'error' || (seenRuns !== null && now !== seenRuns))) loadHistory();
    if (activity) seenRuns = now;
    // Tune-up settings can be changed from another page, so they are read again each time.
    loadTuneup();
    paint();
  });
  const follow = () => { if (location.hash === '#health') $('health').focus(); };
  addEventListener('hashchange', follow);
  follow();
  loadTuneup();
  loadHistory();
})();

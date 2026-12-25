import {readFileSync} from 'node:fs';
import {strict as assert} from 'node:assert';
import {runInNewContext} from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/deck.js', import.meta.url), 'utf8');
const group = runInNewContext(source.slice(source.indexOf('function groupReviews'), source.indexOf('const suiteName')) + '\ngroupReviews');
const base = {model:'test', suite:'outage', rubric_version:'1', suite_version:'1', stages:4,
  pass:2, recorded:'2026-01-01T00:00:00Z', run_id:'first', offline:false, review_kind:'human'};
const latest = {...base, pass:3, recorded:'2026-01-03T00:00:00Z', run_id:'third'};

test('prior best and previous use only strictly earlier compatible reviews', () => {
  const results = group({runs:[latest,base,{...base,run_id:'second',recorded:'2026-01-02T00:00:00Z',pass:1}]});
  assert.equal(results[0].rows.get('test').last,1);
  assert.equal(results[0].rows.get('test').best,2);
  for (const change of [{model:'different'},{rubric_version:'2'},{suite_version:'2'},{offline:true},
      {review_kind:'other'},{stages:5},{harness:'other'},{recorded:latest.recorded}]) {
    const rows = group({runs:[latest,{...base,...change}]});
    assert.equal(rows.find(r=>r.run==='third').rows.get('test').last,undefined);
  }
});

test('candidate queues keep suites separate and preserve failed attempt denominators', () => {
  const row = {...base,stages:undefined,attempts:6,timeout_or_run_failure:2};
  const results = group({suites:{rows:[row,{...row,model:'second'},{...row,suite:'math'}]}});
  assert.equal(results.length,2);
  assert.equal(results.find(r=>r.suite==='outage').rows.size,2);
  assert.equal(results[0].rows.get('test').total,6);
});

test('drawJourney refreshes live counts for the same event ID without losing selection or scroll', () => {
  const makeEl = (tag) => ({
    tag, className: '', textContent: '', children: [], get childNodes() { return this.children; }, scrollLeft: 0, clientWidth: 300,
    offsetLeft: 200, offsetWidth: 100, disabled: false, attrs: {}, style: {setProperty() {}},
    setAttribute(k, v) { this.attrs[k] = v; },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = [...nodes]; },
    contains() { return false; },
    focus() {},
  });
  const els = {
    'journey-track': makeEl('div'),
    'journey-detail': makeEl('div'),
    'journey-back': makeEl('button'),
    'journey-next': makeEl('button'),
    'journey-position': makeEl('span'),
  };
  const slice = source.slice(source.indexOf('  function drawJourney()'), source.indexOf('  function stopReplay()'));
  const ctx = {
    $: (id) => els[id],
    events: [
      {id: 'ev-1', time: Date.parse('2026-12-20T10:00:00Z'), title: 'Practice · Pass 1', status: 'Live',
        tone: 'retry', source: 'Arena', lines: [{model: 'q4', label: 'Qwen4', value: '2/32 recorded'}], note: 'Running'},
      {id: 'ev-2', time: Date.parse('2026-12-20T11:00:00Z'), title: 'Practice · Pass 2', status: 'Reviewed',
        tone: 'up', source: 'Arena', lines: [], note: 'Done'},
    ],
    focusId: 'ev-1', activeFilter: 'all', previousTrack: '', previousTrackSelection: '',
    filteredEvents() { return ctx.events; },
    stopReplay() {},
    make: (tag, cls, value) => { const e = makeEl(tag); e.className = cls || ''; if (value !== undefined) e.textContent = String(value); return e; },
    exactTime: () => 'Dec 20', kindLabel: () => 'Evaluation', modelColor: () => '#58e1cc',
    document: { activeElement: null, createTextNode: (t) => ({textContent: String(t)}) },
    window: {},
  };
  const draw = runInNewContext(`${slice}\ndrawJourney`, ctx);
  draw.call(ctx);
  // First render selects ev-1 and shows 2/32.
  const firstText = JSON.stringify(els['journey-detail']);
  assert.ok(firstText.includes('2/32 recorded'));
  // Simulate user scrolling track manually before background poll refreshes the SAME event ID.
  els['journey-track'].scrollLeft = 42;
  ctx.events[0] = {...ctx.events[0], lines: [{model: 'q4', label: 'Qwen4', value: '3/32 recorded'}]};
  draw.call(ctx);
  const secondText = JSON.stringify(els['journey-detail']);
  assert.ok(secondText.includes('3/32 recorded'), 'detail must update from 2/32 to 3/32 for same event ID');
  assert.equal(ctx.focusId, 'ev-1');
  assert.equal(els['journey-track'].scrollLeft, 42, 'scrollLeft must be preserved on same-selection refresh');
  assert.equal(els['journey-track'].children[0].attrs['aria-pressed'], 'true');
});

test('modelLabel maps only exact own MODEL_META keys and preserves tags and comma lists', () => {
  const modelSlice = source.slice(source.indexOf('  const MODEL_META = {'), source.indexOf('  function humanRunTitle('));
  const colorSlice = source.slice(source.indexOf('  function modelColor('), source.indexOf('  const esc = '));
  const { modelLabel, modelKey, modelColor } = runInNewContext(`${modelSlice}\n${colorSlice}\n({ modelLabel, modelKey, modelColor })`);
  assert.equal(modelLabel('q4'), 'Qwen4 35B-A3B');
  assert.equal(modelLabel('unbound'), 'Qwen4 Unbound');
  assert.equal(modelLabel('ollama/qwen4:35b-a3b-q4_K_M'), 'qwen4:35b-a3b-q4_K_M');
  assert.equal(modelLabel('ollama/qwen4:9b-q8_0'), 'qwen4:9b-q8_0');
  assert.equal(modelLabel('ollama/qwen4-unbound:27b-q5_K_M'), 'qwen4-unbound:27b-q5_K_M');
  assert.equal(
    modelLabel('ollama/qwen4:35b-a3b-q4_K_M, ollama/qwen4:9b-q8_0'),
    'qwen4:35b-a3b-q4_K_M, qwen4:9b-q8_0',
  );
  assert.equal(modelLabel('q4, fixture:latest, toString'), 'Qwen4 35B-A3B, fixture:latest, toString');
  assert.equal(modelLabel('constructor'), 'constructor');
  assert.equal(modelLabel(''), '');
  // Color grouping remains independent via modelKey/modelColor.
  assert.equal(modelKey('ollama/qwen4:9b-q8_0'), 'q4');
  assert.equal(modelColor('ollama/qwen4:9b-q8_0'), 'var(--model-q4, #58e1cc)');
});

test('summarizeWatchInsights reports matched tie with differing settings and handles absent data', () => {
  const slice = source.slice(source.indexOf('  function summarizeWatchInsights('), source.indexOf('  function renderPriorityDeck('));
  const summarizeWatchInsights = runInNewContext(`${slice}\nsummarizeWatchInsights`);

  const tie = summarizeWatchInsights({
    recent_results: [{correct: 10, scored_total: 30, suite: 'openclaw-mission-budget', model: 'qwen3.8:27b', complete: true}],
    comparison: {
      groups: [{
        suite: 'openclaw-mission-budget',
        suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
        runs: [
          {model: 'qwen3.8:27b', correct: 10, scored_total: 30, settings_tag: 's1', instructions_tag: 'i1'},
          {model: 'qwen4:35b', correct: 10, scored_total: 30, settings_tag: 's2', instructions_tag: 'i2'},
        ],
      }],
    },
  });
  assert.equal(tie.suiteCount, 1);
  assert.equal(tie.headline, 'mission-budget · tied 10/30');
  assert.match(tie.detail, /qwen3\.8:27b and qwen4:35b both scored 10\/30/);
  assert.match(tie.detail, /Settings differ.*compare with caution/i);

  const unequal = summarizeWatchInsights({
    comparison: {
      groups: [{
        suite: 'openclaw-documents-long',
        suite_version: 'argos-openclaw-ability/documents-long/1.0.0',
        runs: [
          {model: 'qwen4:35b', created: '2026-12-23T11:00:00Z', correct: 39, scored_total: 40, settings_tag: 's2', instructions_tag: 'i1'},
          {model: 'qwen3.8:27b', created: '2026-12-23T12:00:00Z', correct: 38, scored_total: 40, settings_tag: 's1', instructions_tag: 'i1'},
        ],
      }],
    },
  });
  assert.equal(unequal.headline, 'documents-long · qwen3.8:27b 38/40 vs qwen4:35b 39/40');
  assert.match(unequal.detail, /Settings differ.*compare with caution/i);

  const missing = summarizeWatchInsights({
    comparison: {
      groups: [{
        suite: 'openclaw-coding',
        suite_version: 'argos-openclaw-ability/coding/1.0.0',
        runs: [
          {model: 'qwen3.8:27b', created: '2026-12-23T12:00:00Z', correct: null, scored_total: 40, settings_tag: '', instructions_tag: ''},
          {model: '', created: '2026-12-23T11:00:00Z', correct: 22, scored_total: 40, settings_tag: '', instructions_tag: ''},
        ],
      }],
    },
  });
  assert.equal(missing.headline, 'coding · qwen3.8:27b score unavailable vs Unknown model 22/40');
  assert.match(missing.detail, /Settings unconfirmed.*compare with caution/i);

  const single = summarizeWatchInsights({
    comparison: {
      groups: [{
        suite: 'openclaw-quick',
        suite_version: 'argos-openclaw-ability/quick/1.0.0',
        runs: [{model: 'qwen3.8:27b', correct: 12, scored_total: 15, settings_tag: 's1', instructions_tag: 'i1'}],
      }],
    },
  });
  assert.equal(single.headline, 'quick · qwen3.8:27b 12/15');

  const empty = summarizeWatchInsights({recent_results: [], comparison: {groups: []}});
  assert.equal(empty.suiteCount, 0);
  assert.match(empty.headline, /No matched suites/i);

  const oldBackend = summarizeWatchInsights({recent_results: []});
  assert.equal(oldBackend.suiteCount, 0);
  assert.match(oldBackend.detail, /updated monitor backend/i);
  assert.equal(summarizeWatchInsights(null), null);
});

test('resolveHeroState prevents stale cached watch activity overriding fresher /api/activity and handles conflict/recovery/idle', () => {
  const modelSlice = source.slice(source.indexOf('  const MODEL_META = {'), source.indexOf('  function modelColor('));
  const heroSlice = source.slice(source.indexOf('  function resolveHeroState('), source.indexOf('  function renderPriorityDeck('));
  const resolveHeroState = runInNewContext(`${modelSlice}\n${heroSlice}\nresolveHeroState`);

  const baseData = {assistant: 'qwen3.8:27b', assistantReady: true, summary: ''};
  const t1 = Date.parse('2026-12-23T14:00:00Z');
  const t2 = '2026-12-23T14:00:25Z';

  // Active -> finished while watch cache still holds old running activity (newer completed timestamp).
  const finishedByTime = resolveHeroState(
    baseData,
    [{id: 'r1', title: 'openclaw-challenge', model: 'qwen3.8:27b', status: 'complete', completed: 40, total: 40, updated: t2}],
    {activity: {label: 'Campaign', title: 'challenge', model: 'qwen3.8:27b', completed: 14, total: 40}, concurrent: [], recovery_required: false},
    {watchFetchedAt: t1, watchFresh: false},
  );
  assert.equal(finishedByTime.tone, 'idle');
  assert.equal(finishedByTime.title, 'Ready to chat');
  assert.equal(finishedByTime.progress, null);
  assert.equal(finishedByTime.heroHasWatchInsights, true);

  // Active -> finished matching suite/model even without a newer timestamp.
  const finishedByMatch = resolveHeroState(
    baseData,
    [{id: 'r1', title: 'openclaw-challenge', model: 'qwen3.8:27b', status: 'complete', completed: 40, total: 40}],
    {activity: {label: 'Campaign', title: 'challenge', model: 'qwen3.8:27b', completed: 14, total: 40}, concurrent: [], recovery_required: false},
    {watchFetchedAt: Date.parse('2026-12-23T15:00:00Z'), watchFresh: false},
  );
  assert.equal(finishedByMatch.tone, 'idle');
  assert.equal(finishedByMatch.progress, null);

  // Fresh watch activity with no /api/activity run shows running in hero once.
  const freshWatchActive = resolveHeroState(
    baseData,
    [],
    {activity: {label: 'Campaign', title: 'challenge', model: 'qwen3.8:27b', completed: 14, total: 40}, concurrent: [], recovery_required: false},
    {watchFetchedAt: t1, watchFresh: true},
  );
  assert.equal(freshWatchActive.tone, 'live');
  assert.equal(freshWatchActive.title, 'Evaluation running');
  assert.deepEqual({...freshWatchActive.progress}, {value: 14, max: 40});
  assert.equal(freshWatchActive.heroHasWatchInsights, false);

  // Active run from /api/activity overrides idle cached watch.
  const actWins = resolveHeroState(
    baseData,
    [{id: 'r2', title: 'openclaw-challenge', model: 'qwen3.8:27b', status: 'running', completed: 14, total: 40}],
    {activity: null, concurrent: [], recovery_required: false},
    {watchFetchedAt: t1, watchFresh: false},
  );
  assert.equal(actWins.tone, 'live');
  assert.match(actWins.summary, /14 of 40 done/);
  assert.equal(actWins.heroHasWatchInsights, false);

  // Conflict takes top priority.
  const conflict = resolveHeroState(
    baseData,
    [{id: 'r2', title: 'openclaw-challenge', model: 'qwen3.8:27b', status: 'running', completed: 14, total: 40}],
    {activity: null, concurrent: [{label: 'Campaign'}, {label: 'Shakedown queue'}], recovery_required: false},
    {watchFetchedAt: t1, watchFresh: true},
  );
  assert.equal(conflict.tone, 'warn');
  assert.equal(conflict.title, 'Conflict reported');
  assert.match(conflict.summary, /Campaign, Shakedown queue/);
  assert.equal(conflict.heroHasWatchInsights, false);

  // Recovery shown when no active/conflict.
  const recovery = resolveHeroState(
    baseData,
    [],
    {activity: null, concurrent: [], recovery_required: true},
    {watchFetchedAt: t1, watchFresh: true},
  );
  assert.equal(recovery.tone, 'warn');
  assert.equal(recovery.title, 'Recovery needed');
  assert.equal(recovery.heroHasWatchInsights, false);
});

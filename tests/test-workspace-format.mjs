import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/workspace.js', import.meta.url), 'utf8');
const helpersSlice = source.slice(source.indexOf('  function parseCount('), source.indexOf('  function withToken('));
const helpers = runInNewContext(`${helpersSlice}\n({ parseCount, formatModelLabel, formatSuiteTitle, formatRunStatus, formatRunScore, formatRunProgress, measureTry, shortIdea })`);

const activeSlice = source.slice(source.indexOf('  function activeKey()'), source.indexOf('  // Every page belongs to one of the four places.'));
function getActiveKey(pathname, hash, desktopMode, search = '') {
  return runInNewContext(`${activeSlice}\nactiveKey()`, {
    desktopMode,
    URLSearchParams,
    window: { location: { pathname, hash, search } },
  });
}

test('measureTry compares a change with the score its keep rule needed', () => {
  const run = (practice, total = 16) => ({ practice, practice_total: total });
  const totals = helpers.measureTry({ keep_check: { compare: 'totals', before: [10, 9, 11].map((n) => run(n)), after: [10, 9, 13].map((n) => run(n)),
    practice_needed: 38, practice_met: false, heldout_met: true } });
  assert.deepEqual({ ...totals }, { summed: true, runs: 3, needed: 38, met: false, guardMet: true, before: 30, after: 32, total: 48 });
  const single = helpers.measureTry({ keep_check: { before: [run(9, 12), run(8, 12)], after: [run(10, 12), run(8, 12)], practice_needed: 10, practice_met: false, heldout_met: true } });
  assert.deepEqual([single.before, single.after, single.total], [9, 8, 12]);
  for (const nothing of [null, {}, { keep_check: null }, { keep_check: { before: [], after: [] } }]) assert.equal(helpers.measureTry(nothing), null);
});

test('shortIdea cuts after a whole word', () => {
  assert.equal(helpers.shortIdea('  one   two  ', 20), 'one two');
  assert.equal(helpers.shortIdea('one two, three four', 10), 'one two…');
  assert.equal(helpers.shortIdea(null, 10), '');
});

test('formatSuiteTitle replaces raw suite identifiers with readable labels', () => {
  assert.equal(helpers.formatSuiteTitle('ability/quick/1.0.0'), 'Quick check');
  assert.equal(helpers.formatSuiteTitle('ability/standard/1.0.0'), 'Standard check');
  assert.equal(helpers.formatSuiteTitle('ability/full/1.0.0'), 'Full check');
  assert.equal(helpers.formatSuiteTitle('documents/1.0.0'), 'Short document check');
  assert.equal(helpers.formatSuiteTitle('argos-openclaw-ability/documents-long-clear/1.0.0'), 'Documents long clear');
  assert.equal(helpers.formatSuiteTitle('argos-openclaw-ability/quick/1.0.0'), 'Quick check');
  assert.equal(helpers.formatSuiteTitle('openclaw-owner-recovery-decision/1'), 'Owner recovery decision');
  assert.equal(helpers.formatSuiteTitle('Model comparison · field-math'), 'Model comparison · Field math');
  assert.equal(helpers.formatSuiteTitle('argos-larch-row-ice-storm-v1/1'), 'Larch row ice storm');
  assert.equal(helpers.formatSuiteTitle('Larch Row Ice Storm V1'), 'Larch Row Ice Storm');
  assert.equal(helpers.formatSuiteTitle('ability · long-jobs'), 'Long jobs');
  assert.equal(helpers.formatSuiteTitle('ability · pc-admin'), 'PC administrator');
  assert.equal(helpers.formatSuiteTitle('speed · speed'), 'Speed test');
  assert.equal(helpers.formatSuiteTitle('speed:short'), 'Speed test');
  assert.equal(helpers.formatSuiteTitle('Lap 1 of 3 · long-jobs'), 'Lap 1 of 3 · Long jobs');
  assert.equal(helpers.formatSuiteTitle('Lap 2 of 4 · speed'), 'Lap 2 of 4 · Speed test');
  assert.equal(helpers.formatSuiteTitle('Shakedown lap'), 'Test run');
  assert.equal(helpers.formatSuiteTitle('Shakedown queue'), 'Test queue');
  assert.equal(helpers.formatSuiteTitle('Preparing queue'), 'Preparing test queue');
  assert.equal(helpers.formatSuiteTitle(''), 'Recorded run');
});

test('formatModelLabel preserves real tags, sizes, quantization and unknown variants without guessing', () => {
  assert.equal(helpers.formatModelLabel('ollama/qwen4:35b-a3b-q4_K_M'), 'qwen4:35b-a3b-q4_K_M');
  assert.equal(helpers.formatModelLabel('ollama/qwen4:9b-q8_0'), 'qwen4:9b-q8_0');
  assert.notEqual(
    helpers.formatModelLabel('ollama/qwen4:35b-a3b-q4_K_M'),
    helpers.formatModelLabel('ollama/qwen4:9b-q8_0'),
  );
  assert.equal(helpers.formatModelLabel('ollama/qwen4-unbound:27b-q5_K_M'), 'qwen4-unbound:27b-q5_K_M');
  assert.equal(helpers.formatModelLabel('fixture:latest'), 'fixture:latest');
  assert.equal(helpers.formatModelLabel('vendor/custom-model:7b-iq4_xs'), 'vendor/custom-model:7b-iq4_xs');
  assert.equal(helpers.formatModelLabel('Unknown'), 'Model pending');
  assert.equal(helpers.formatModelLabel('model-a, ollama/gemma4:31b-q4_K_M'), 'model-a, gemma4:31b-q4_K_M');
});

test('formatRunProgress distinguishes completion from scored accuracy and avoids turning null into 0', () => {
  assert.equal(helpers.formatRunProgress({ status: 'complete', completed: 20, total: 20 }), '20/20 completed');
  assert.equal(helpers.formatRunProgress({ status: 'running', completed: 3, total: 8 }), '3/8 done');
  assert.equal(helpers.formatRunProgress({ status: 'running', completed: 0, total: 8 }), '0/8 done');
  assert.equal(helpers.formatRunProgress({ status: 'running', completed: null, total: 8 }), '');
  assert.equal(helpers.formatRunProgress({ status: 'running', completed: null, total: null }), '');
  assert.equal(helpers.formatRunProgress({ status: 'stale', completed: 4, total: 10 }), '4/10 recorded');
  assert.equal(helpers.parseCount(null), null);
  assert.equal(helpers.parseCount(undefined), null);
  assert.equal(helpers.parseCount(''), null);
  assert.equal(helpers.parseCount(false), null);
  assert.equal(helpers.parseCount(0), 0);
  assert.equal(
    helpers.formatRunProgress({ status: 'complete', completed: 20, total: 20, score: '18 of 20 correct · Personal best' }),
    '18 of 20 correct · Personal best',
  );
  assert.equal(
    helpers.formatRunScore('ollama/qwen3.8:27b-q4_K_M (human) · 2 passed, 0 partial, 0 failed, 0 critical'),
    'qwen3.8:27b-q4_K_M (human) · 2 passed, 0 partial, 0 failed, 0 critical',
  );
});

test('activeKey names each page, and the phone root is Home', () => {
  assert.equal(getActiveKey('/', '', true), 'home');
  assert.equal(getActiveKey('/', '#mission', true), 'home');
  assert.equal(getActiveKey('/', '', true, '?view=lab'), 'modelLab');
  assert.equal(getActiveKey('/', '', false, '?view=lab'), 'home');
  assert.equal(getActiveKey('/improve', '', true), 'selfImprove');
  assert.equal(getActiveKey('/settings', '', true), 'settings');
  assert.equal(getActiveKey('/home', '', true), 'home');
  assert.equal(getActiveKey('/home.html', '', true), 'home');
  assert.equal(getActiveKey('/deck', '', true), 'home');
  assert.equal(getActiveKey('/play', '', false), 'play');
  assert.equal(getActiveKey('/faceoff', '', true), 'faceoff');
  assert.equal(getActiveKey('/tuneup', '', true), 'tuneup');
  assert.equal(getActiveKey('/models', '', false), 'models');
  assert.equal(getActiveKey('/monitor', '', true), 'watch');
  assert.equal(getActiveKey('/', '', false), 'home');
  assert.equal(getActiveKey('/controls', '', false), 'settings');
  assert.equal(getActiveKey('/controls', '#message', false), 'chat');
});

test('old addresses inside the long page open the page that has that part now', () => {
  const slice = source.slice(source.indexOf('  function movedSection('), source.indexOf('  // Every page belongs to one of the four places.'));
  const movedSection = runInNewContext(`${slice}\nmovedSection`);
  assert.equal(movedSection('#improve-title'), '/improve#improve-title');
  assert.equal(movedSection('#replay=abc'), '/improve#replay=abc');
  assert.equal(movedSection('#benchmarks-title'), '/?view=lab#benchmarks-title');
  assert.equal(movedSection('#chat'), '/settings#assistant-status');
  assert.equal(movedSection('#models-title'), '/settings#models-title');
  for (const other of ['', '#mission', '#anything']) assert.equal(movedSection(other), '');
});

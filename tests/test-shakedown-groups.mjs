import {readFileSync} from 'node:fs';
import {strict as assert} from 'node:assert';
import {runInNewContext} from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/shakedown.js', import.meta.url), 'utf8');
const {groupRows, groupSummary, buildTitle, buildDetail} = runInNewContext(
  source.slice(source.indexOf('  function testName'), source.indexOf('  function renderTable')) +
  '\n({groupRows, groupSummary, buildTitle, buildDetail})');
const builds = [{id: 'a'}, {id: 'b'}];
const cell = (correct, total, extra = {}) => ({run_id: 'one', suite_version: 'v1', slice: 'full', correct, total,
  state: 'completed', complete: true, date: '2026-01-01T00:00:00Z', ...extra});
const row = (category, cells, extra = {}) => ({kind: 'ability', suite: 'openclaw-tool-plan', category, cells, ...extra});
const summary = (rows, id = 'a') => {
  const [group] = groupRows(rows, builds);
  return groupSummary(group, group.totals[id]);
};

test('rows of one test become one group with the score of its run', () => {
  const rows = [row('json', {a: cell(7, 8)}), row('choice', {a: cell(5, 8)}), row('json', {b: cell(1, 1)}, {suite: 'openclaw-coding'})];
  const groups = groupRows(rows, builds);
  assert.deepEqual([...groups.map(g => [g.name, g.rows.length].join(':'))], ['Tool plan:2', 'Coding:1']);
  assert.equal(summary(rows), '12/16');
  assert.equal(summary(rows, 'b'), '—');
});

test('tests a build never ran come after the ones it did', () => {
  const rows = [row('json', {b: cell(1, 1)}, {suite: 'openclaw-quick'}), row('json', {a: cell(1, 1)})];
  assert.equal(groupRows(rows, [{id: 'a'}]).map(g => g.name).join(), 'Tool plan,Quick');
  assert.equal(groupRows(rows, builds).map(g => g.name).join(), 'Quick,Tool plan');
});

test('different runs, versions or slices are never added into one score', () => {
  for (const change of [{run_id: 'two'}, {suite_version: 'v2'}, {slice: 'quick'}])
    assert.equal(summary([row('json', {a: cell(7, 8)}), row('choice', {a: cell(5, 8, change)})]), '2 runs · open for each');
});

test('an unfinished run is marked and speed rows are not counted as answers', () => {
  assert.equal(summary([row('json', {a: cell(3, 8, {complete: false})})]), '3/8 · incomplete');
  assert.equal(summary([row('', {a: {run_id: 'one', value: 40, count: 3, state: 'completed'}}, {kind: 'speed', suite: null})]), 'Open for details');
});

test('builds are named without repeating what was not recorded', () => {
  const item = {model: 'ollama/hf.co/unsloth/Example-GGUF:Q4', quantization: 'not recorded', recipe: {context: 'not recorded'}};
  assert.equal(buildTitle(item), 'Example-GGUF:Q4');
  assert.equal(buildDetail(item), '');
  assert.equal(buildDetail({...item, quantization: 'Q4', recipe: {context: 65536}}), 'Q4 · 65536 context');
});

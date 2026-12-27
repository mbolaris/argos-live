import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source = readFileSync(new URL('../runtime/argoslive/web/static/app.js', import.meta.url), 'utf8');
const start = source.indexOf('async function refreshModelControls()');
const end = source.indexOf("document.getElementById('download-dismiss')", start);
function inventoryHarness() {
  const elements = new Map();
  const pending = [];
  const context = vm.createContext({
    modelsRefreshGeneration: 0,
    catalogPreview: null, modelDestination: null, modelEncryption: null,
    downloadAvailable: false, downloadActive: false, selectionActive: false,
    api: () => new Promise((resolve, reject) => pending.push({resolve, reject})),
    document: {getElementById: id => {
      if (!elements.has(id)) elements.set(id, {children: [], replaceChildren() { this.children = []; }});
      return elements.get(id);
    }},
    card: (parent, title, text) => parent.children.push({title, text}),
    modelCard: (parent, rawTag, prefix, detail) =>
      parent.children.push({title: prefix ? `${prefix} · ${rawTag}` : rawTag, text: detail}),
    syncEmptyHeading: (listEl, emptyId) => {
      const emptyEl = elements.get(emptyId);
      if (emptyEl) emptyEl.hidden = Boolean(listEl && listEl.children.length > 0);
    },
    selectionButton: () => {},
    syncAssistantPanel: () => {},
  });
  vm.runInContext(source.slice(source.indexOf('async function refreshModels()'),
                              source.indexOf('async function refresh()')), context);
  const inventory = tag => ({catalog: [], installed: [], jobs: [],
    storage_state: 'not-configured', selected_source: 'bundled',
    bundled: {state: 'available', models: [{tag}]}});
  return {context, elements, pending, inventory};
}

for (const order of [[0, 1], [1, 0]]) {
  test(`overlapping model refreshes render one newest inventory (${order})`, async () => {
    const {context, elements, pending, inventory} = inventoryHarness();
    const runs = [context.refreshModels(), context.refreshModels()];
    for (const index of order) {
      pending[index].resolve(inventory(index ? 'new:model' : 'old:model'));
      await runs[index];
    }
    const cards = elements.get('bundled-models').children;
    assert.equal(cards.length, 1);
    assert.equal(cards[0].title, 'Bundled starter · new:model');
  });
}

test('an older inventory failure cannot erase newer cards or status', async () => {
  const {context, elements, pending, inventory} = inventoryHarness();
  const old = context.refreshModels(), latest = context.refreshModels();
  pending[1].resolve(inventory('new:model'));
  await latest;
  const status = elements.get('models-status').textContent;
  pending[0].reject(new Error('older request failed'));
  await old;
  assert.equal(elements.get('bundled-models').children.length, 1);
  assert.equal(elements.get('models-status').textContent, status);
});

test('a latest inventory failure clears stale cards and ignores late old success', async () => {
  const {context, elements, pending, inventory} = inventoryHarness();
  const initial = context.refreshModels();
  pending[0].resolve(inventory('initial:model'));
  await initial;
  const old = context.refreshModels(), latest = context.refreshModels();
  pending[2].reject(new Error('latest request failed'));
  await latest;
  pending[1].resolve(inventory('old:model'));
  await old;
  assert.equal(elements.get('bundled-models').children.length, 0);
  assert.match(elements.get('models-status').textContent, /inventory unavailable/);
});

for (const [phase, active] of [['completed', false], ['interrupted', false], ['downloading', true]]) {
  test(`download controls and status reflect ${phase}`, async () => {
    const elements = new Map();
    const context = vm.createContext({
      downloadRefreshing: false, lastDownloadPhase: null, downloadAvailable: false, downloadActive: false,
      api: async () => ({available: true, active, phase, model: 'reviewed:model'}),
      document: {getElementById: id => {
        if (!elements.has(id)) elements.set(id, {});
        return elements.get(id);
      }},
      refreshModels: async () => {}, byteSize: String, syncAssistantPanel: () => {},
    });
    vm.runInContext(source.slice(start, end), context);
    await context.refreshModelControls();
    assert.equal(elements.get('download-controls').hidden, false);
    assert.equal(elements.get('download-pause').hidden, !active);
    assert.equal(elements.get('download-cancel').hidden, !active);
    assert.equal(elements.get('download-pause').disabled, !active);
    assert.equal(elements.get('download-cancel').disabled, !active);
    const text = elements.get('download-status').textContent;
    if (phase === 'completed') {
      assert.match(text, /Downloaded and reply-tested/);
      assert.doesNotMatch(text, /interrupted|unchanged/);
    } else if (phase === 'interrupted') assert.match(text, /Backend interrupted/);
    else assert.match(text, /Downloading model artifacts/);
  });
}

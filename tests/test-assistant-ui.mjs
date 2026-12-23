import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/app.js', import.meta.url), 'utf8');
const slice = source.slice(
  source.indexOf('function modelSourceLabel('),
  source.indexOf('function syncAssistantPanel('),
);
const api = runInNewContext(`${slice}\n({ modelSourceLabel, deriveAssistantState, formatSelectionDialogContent })`);

test('deriveAssistantState distinguishes configured selection from verified running model and chat availability', () => {
  // Model is selected (managed), loaded in Ollama is empty, and chat_available is false -> never imply ready!
  const selectedOnly = api.deriveAssistantState({
    live: {assistant: 'stopped', chat_available: false, ollama: {loaded_models: []}},
    liveError: false,
    startup: {managed: true, phase: 'stopped', active: false, model_reply_verified: false, model: 'qwen4:9b-q8_0'},
    selection: {available: true, active: false, phase: 'completed', model: 'qwen4:9b-q8_0'},
    models: {selected_model: 'qwen4:9b-q8_0', selected_source: 'managed'},
    commandModel: null,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(selectedOnly.selectedTag, 'qwen4:9b-q8_0');
  assert.equal(selectedOnly.selectedSource, 'Downloaded (local storage)');
  assert.equal(selectedOnly.runningText, 'Stopped');
  assert.equal(selectedOnly.chatReady, false);
  assert.equal(selectedOnly.chatBadge, 'Chat stopped');
  assert.ok(!selectedOnly.assistantTitle.toLowerCase().includes('ready'));

  // Loaded model without warm-up verification is labeled loaded (reply not verified), not verified running.
  const loadedUnverified = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: [{name: 'qwen4:35b-a3b-q4_K_M'}]}},
    liveError: false,
    startup: {managed: false},
    selection: {available: true, active: false, phase: 'idle'},
    models: {selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    commandModel: null,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(loadedUnverified.selectedTag, 'qwen3:0.6b');
  assert.equal(loadedUnverified.selectedSource, 'Bundled (read-only image)');
  assert.equal(loadedUnverified.runningText, 'qwen4:35b-a3b-q4_K_M · loaded (reply not verified)');
  assert.equal(loadedUnverified.chatReady, true);
  assert.ok(loadedUnverified.guidance.includes('does not yet verify a model reply'));
});

test('deriveAssistantState handles busy switching, downloading, benchmarking, setup, and liveError truthfully', () => {
  const switching = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: [{name: 'qwen3:0.6b'}]}},
    liveError: false,
    startup: {managed: true, phase: 'ready', model_reply_verified: true, model: 'qwen3:0.6b'},
    selection: {available: true, active: true, phase: 'starting', model: 'qwen4:9b-q8_0'},
    models: {selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    commandModel: null, downloadActive: false, labActive: false,
  });
  assert.equal(switching.chatReady, false);
  assert.equal(switching.chatBadge, 'Chat paused · switching');
  assert.equal(switching.runningText, 'Paused while switching model');

  const downloading = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true}, liveError: false,
    startup: null, selection: null, models: null, commandModel: 'qwen3:0.6b',
    downloadActive: true, labActive: false,
  });
  assert.equal(downloading.chatReady, false);
  assert.equal(downloading.chatBadge, 'Chat paused · downloading');

  const benchmarking = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true}, liveError: false,
    startup: null, selection: null, models: null, commandModel: 'qwen3:0.6b',
    downloadActive: false, labActive: true,
  });
  assert.equal(benchmarking.chatReady, false);
  assert.equal(benchmarking.chatBadge, 'Chat paused · benchmark running');

  const setup = api.deriveAssistantState({
    live: {assistant: 'not-configured', chat_available: false}, liveError: false,
    startup: null, selection: null, models: null, commandModel: null,
    downloadActive: false, labActive: false,
  });
  assert.equal(setup.chatBadge, 'Chat setup needed');
  assert.equal(setup.selectedSource, 'None selected');

  const failed = api.deriveAssistantState({
    live: null, liveError: true,
    startup: {managed: true, phase: 'ready', model_reply_verified: true, model: 'qwen3:0.6b'},
    selection: null, models: {selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    commandModel: null, downloadActive: false, labActive: false,
  });
  assert.equal(failed.chatReady, false);
  assert.equal(failed.chatBadge, 'Chat status unavailable');
  assert.equal(failed.assistantTitle, 'Assistant status unavailable');
});

test('formatSelectionDialogContent keeps exact tags, sources, and advisory fit without inventing missing estimates', () => {
  const withFit = api.formatSelectionDialogContent({
    currentTag: 'qwen3:0.6b',
    currentSource: 'bundled',
    proposedTag: 'community/long-variant-name:35b-a3b-q4_K_M',
    proposedSource: 'managed',
    modelEntry: {cpu_fit: {status: 'tight'}, gpu_fit: {status: 'fits'}},
    isRestore: false,
  });
  assert.equal(withFit.currentTag, 'qwen3:0.6b');
  assert.equal(withFit.currentSource, 'Bundled (read-only image)');
  assert.equal(withFit.proposedTag, 'community/long-variant-name:35b-a3b-q4_K_M');
  assert.equal(withFit.proposedSource, 'Downloaded (local storage)');
  assert.equal(withFit.fitText, 'CPU: tight · GPU: fits (advisory estimates)');
  assert.equal(withFit.confirmLabel, 'Switch and test startup');

  const missingFit = api.formatSelectionDialogContent({
    currentTag: null,
    currentSource: null,
    proposedTag: 'custom/unlisted:14b-q8_0',
    proposedSource: null,
    modelEntry: null,
    isRestore: true,
  });
  assert.equal(missingFit.currentTag, 'None selected');
  assert.equal(missingFit.proposedSource, 'Source unconfirmed');
  assert.equal(missingFit.fitText, 'Unavailable for this tag (advisory unknown)');
  assert.equal(missingFit.confirmLabel, 'Restore and test startup');
});

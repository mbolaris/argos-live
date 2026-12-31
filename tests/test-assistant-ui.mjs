import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/app.js', import.meta.url), 'utf8');
const slice = source.slice(
  source.indexOf('function modelSourceLabel('),
  source.indexOf('function currentSelectionPending('),
);
const api = runInNewContext(`${slice}\n({ modelSourceLabel, deriveAssistantState, checkSelectionConfirmGuard, formatSelectionDialogContent })`);

test('deriveAssistantState uses only fresh /api/models evidence and never falls back to switch target or unrelated command', () => {
  // After rollback: selection.model still names the attempted switch target (qwen4:9b-q8_0),
  // while authoritative /api/models reports the rolled-back model (qwen3:0.6b, bundled).
  const rolledBack = api.deriveAssistantState({
    live: {assistant: 'stopped', chat_available: false, ollama: {loaded_models: []}},
    liveError: false,
    startup: {managed: true, phase: 'stopped', active: false, model_reply_verified: false, model: 'qwen4:9b-q8_0'},
    startupError: false,
    selection: {available: true, active: false, phase: 'rolled-back', model: 'qwen4:9b-q8_0', source: 'managed'},
    selectionError: false,
    selectionPending: false,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(rolledBack.selectedTag, 'qwen3:0.6b');
  assert.equal(rolledBack.selectedSource, 'Bundled (read-only image)');
  assert.equal(rolledBack.runningText, 'Stopped');
  assert.equal(rolledBack.chatReady, false);
  assert.equal(rolledBack.chatBadge, 'Chat stopped');
  assert.ok(!rolledBack.assistantTitle.toLowerCase().includes('ready'));

  // Missing /api/models evidence must not fall back to selection.model.
  const modelsUnavailable = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: []}},
    liveError: false,
    startup: {managed: false},
    startupError: false,
    selection: {available: true, active: false, phase: 'rolled-back', model: 'qwen4:9b-q8_0', source: 'managed'},
    selectionError: false,
    selectionPending: false,
    selectionActive: false,
    models: null,
    modelsError: true,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(modelsUnavailable.selectedTag, null);
  assert.equal(modelsUnavailable.selectedSource, 'Unavailable (model inventory check failed)');
  assert.equal(modelsUnavailable.hasWarning, true);
  assert.ok(!modelsUnavailable.selectedSummary.includes('qwen4:9b-q8_0'));

  // Storage needs-attention without selected_model must not report None selected.
  const storageAttention = api.deriveAssistantState({
    live: {assistant: 'not-configured', chat_available: false},
    liveError: false,
    startup: null,
    startupError: false,
    selection: {available: true, active: false, phase: 'idle', model: 'qwen4:9b-q8_0'},
    selectionError: false,
    selectionPending: false,
    selectionActive: false,
    models: {storage_state: 'needs-attention', selected_source: null},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(storageAttention.selectedTag, null);
  assert.equal(storageAttention.selectedSource, 'Unavailable (storage needs attention)');

  // Loaded model without warm-up verification is labeled loaded (reply not verified), not verified running.
  const loadedUnverified = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: [{name: 'qwen4:35b-a3b-q4_K_M'}]}},
    liveError: false,
    startup: {managed: false},
    startupError: false,
    selection: {available: true, active: false, phase: 'idle'},
    selectionError: false,
    selectionPending: false,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(loadedUnverified.selectedTag, 'qwen3:0.6b');
  assert.equal(loadedUnverified.selectedSource, 'Bundled (read-only image)');
  assert.equal(loadedUnverified.runningText, 'qwen4:35b-a3b-q4_K_M · loaded (reply not verified)');
  assert.equal(loadedUnverified.chatReady, true);
  assert.ok(loadedUnverified.guidance.includes('does not yet verify a model reply'));
});

test('deriveAssistantState names the model that answers chat, not the one that passed the warm-up', () => {
  const state = {
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: []}}, liveError: false,
    startup: {managed: true, phase: 'ready', model_reply_verified: true, model: 'qwen3.8:27b', chat_model: 'muse-glimmer:30b'},
    startupError: false, selection: {available: true, active: false, phase: 'idle'},
    selectionError: false, selectionPending: false, selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3.8:27b', selected_source: 'managed'},
    modelsError: false, downloadActive: false, labActive: false,
  };
  const split = api.deriveAssistantState(state);
  assert.equal(split.assistantTitle, 'Argos online · muse-glimmer:30b answers your chat');
  assert.ok(split.guidance.includes('qwen3.8:27b'));
  assert.ok(split.runningText.startsWith('muse-glimmer:30b answers chat'));
  const same = api.deriveAssistantState({...state, startup: {...state.startup, chat_model: 'qwen3.8:27b'}});
  assert.equal(same.assistantTitle, 'Argos online · qwen3.8:27b answered its first reply check');
  assert.equal(same.runningText, 'qwen3.8:27b · first reply checked');
});

test('deriveAssistantState invalidates warmup on startupError, blocks stale chat-ready on pending/errored switches, and avoids download pause inference', () => {
  // Stale startup warmup must not appear current when startupError is true.
  const staleStartup = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: [{name: 'qwen3:0.6b'}]}},
    liveError: false,
    startup: {managed: true, phase: 'ready', model_reply_verified: true, model: 'qwen3:0.6b'},
    startupError: true,
    selection: {available: true, active: false, phase: 'idle'},
    selectionError: false,
    selectionPending: false,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.ok(!staleStartup.runningText.includes('first reply checked'));
  assert.ok(staleStartup.runningText.includes('startup status unavailable'));
  assert.ok(!staleStartup.assistantTitle.includes('answered its first reply check'));
  assert.equal(staleStartup.hasWarning, true);

  // Pending switch (e.g. POST in flight or sessionStorage pending) prevents stale chat-ready.
  const pendingSwitch = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: [{name: 'qwen3:0.6b'}]}},
    liveError: false,
    startup: {managed: true, phase: 'ready', model_reply_verified: true, model: 'qwen3:0.6b'},
    startupError: false,
    selection: {available: true, active: false, phase: 'idle'},
    selectionError: false,
    selectionPending: true,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(pendingSwitch.chatReady, false);
  assert.equal(pendingSwitch.chatBadge, 'Chat paused · switching');

  // Pending verification after selection.phase === completed still pauses chat until verified.
  const verifyingSwitch = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true},
    liveError: false,
    startup: null,
    startupError: false,
    selection: {available: true, active: false, phase: 'completed'},
    selectionError: false,
    selectionPending: true,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen4:9b-q8_0', selected_source: 'managed'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(verifyingSwitch.chatReady, false);
  assert.equal(verifyingSwitch.chatBadge, 'Chat paused · verifying switch');

  // Failed selection poll while switch was active must keep chat paused.
  const erroredActiveSwitch = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true},
    liveError: false,
    startup: null,
    startupError: false,
    selection: null,
    selectionError: true,
    selectionPending: false,
    selectionActive: true,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(erroredActiveSwitch.chatReady, false);
  assert.equal(erroredActiveSwitch.chatBadge, 'Chat paused · switch status unavailable');
  assert.equal(erroredActiveSwitch.runningText, 'Switch status unavailable');

  // Failed selection poll while idle surfaces a warning without falsely claiming paused.
  const erroredIdleSelection = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true},
    liveError: false,
    startup: null,
    startupError: false,
    selection: null,
    selectionError: true,
    selectionPending: false,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: false,
    labActive: false,
  });
  assert.equal(erroredIdleSelection.chatReady, true);
  assert.equal(erroredIdleSelection.hasWarning, true);
  assert.ok(erroredIdleSelection.guidance.includes('Model switch status check failed'));

  // Active download must not fabricate "Chat paused · downloading" when live reports chat available.
  const activeDownloadLive = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true, ollama: {loaded_models: [{name: 'qwen3:0.6b'}]}},
    liveError: false,
    startup: null,
    startupError: false,
    selection: null,
    selectionError: false,
    selectionPending: false,
    selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    downloadActive: true,
    labActive: false,
  });
  assert.equal(activeDownloadLive.chatReady, true);
  assert.equal(activeDownloadLive.chatBadge, 'Chat ready · download active');
  assert.ok(!activeDownloadLive.runningText.includes('Paused while downloading'));
  assert.equal(activeDownloadLive.hasWarning, true);

  // Benchmarking, setup, and liveError remain truthful.
  const benchmarking = api.deriveAssistantState({
    live: {assistant: 'ready', chat_available: true}, liveError: false,
    startup: null, startupError: false, selection: null, selectionError: false,
    selectionPending: false, selectionActive: false, models: null, modelsError: false,
    downloadActive: false, labActive: true,
  });
  assert.equal(benchmarking.chatReady, false);
  assert.equal(benchmarking.chatBadge, 'Chat paused · benchmark running');

  const setup = api.deriveAssistantState({
    live: {assistant: 'not-configured', chat_available: false}, liveError: false,
    startup: null, startupError: false, selection: null, selectionError: false,
    selectionPending: false, selectionActive: false,
    models: {storage_state: 'not-configured', selected_source: null}, modelsError: false,
    downloadActive: false, labActive: false,
  });
  assert.equal(setup.chatBadge, 'Chat setup needed');
  assert.equal(setup.selectedSource, 'None selected');

  const failed = api.deriveAssistantState({
    live: null, liveError: true,
    startup: {managed: true, phase: 'ready', model_reply_verified: true, model: 'qwen3:0.6b'},
    startupError: false, selection: null, selectionError: false,
    selectionPending: false, selectionActive: false,
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false, downloadActive: false, labActive: false,
  });
  assert.equal(failed.chatReady, false);
  assert.equal(failed.chatBadge, 'Chat status unavailable');
  assert.equal(failed.assistantTitle, 'Assistant status unavailable');
});

test('checkSelectionConfirmGuard blocks stale dialog state when polling changes selection, availability, workloads, or status', () => {
  const base = {
    snapshot: {expectedCurrentTag: 'qwen3:0.6b', expectedCurrentSource: 'bundled', proposedTag: 'qwen3:4b', proposedSource: 'managed', isRestore: false},
    models: {storage_state: 'available', selected_model: 'qwen3:0.6b', selected_source: 'bundled'},
    modelsError: false,
    selectionAvailable: true,
    selectionActive: false,
    selectionError: false,
    selectionPending: false,
    downloadActive: false,
    downloadError: false,
    labActive: false,
    labError: false,
    liveError: false,
    startupError: false,
    submitting: false,
  };
  assert.deepEqual({...api.checkSelectionConfirmGuard(base)}, {allowed: true, reason: ''});
  assert.equal(api.checkSelectionConfirmGuard({...base, models: {...base.models, selected_model: 'qwen4:9b-q8_0'}}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, models: {...base.models, selected_source: 'managed'}}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, modelsError: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, models: {...base.models, storage_state: 'needs-attention'}}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, selectionAvailable: false}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, selectionError: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, selectionActive: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, selectionPending: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, downloadActive: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, downloadError: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, labActive: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, labError: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, liveError: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, startupError: true}).allowed, false);
  assert.equal(api.checkSelectionConfirmGuard({...base, submitting: true}).allowed, false);
});

test('formatSelectionDialogContent keeps exact tags, sources, unavailable state, and advisory fit without inventing missing estimates', () => {
  const withFit = api.formatSelectionDialogContent({
    currentTag: 'qwen3:0.6b',
    currentSource: 'bundled',
    currentUnavailable: false,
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
  assert.equal(withFit.lead, 'Local files are checked during the switch. No download starts.');
  assert.ok(!withFit.lead.toLowerCase().includes('verified local files'));
  assert.equal(withFit.confirmLabel, 'Switch and test startup');

  const missingFit = api.formatSelectionDialogContent({
    currentTag: null,
    currentSource: null,
    currentUnavailable: true,
    proposedTag: 'custom/unlisted:14b-q8_0',
    proposedSource: null,
    modelEntry: null,
    isRestore: true,
  });
  assert.equal(missingFit.currentTag, 'Unavailable');
  assert.equal(missingFit.currentSource, 'Model inventory unavailable');
  assert.equal(missingFit.proposedSource, 'Source unconfirmed');
  assert.equal(missingFit.fitText, 'Unavailable for this tag (advisory unknown)');
  assert.equal(missingFit.lead, 'Local files are checked during the restore. No download starts.');
  assert.ok(!missingFit.lead.toLowerCase().includes('verified local files'));
  assert.equal(missingFit.confirmLabel, 'Restore and test startup');
});

test('only a model change asked for here can move the page', () => {
  const reveal = runInNewContext(source.slice(source.indexOf('function shouldRevealModelProgress('), source.indexOf('async function refreshSelection(')) + '\nshouldRevealModelProgress');
  assert.equal(reveal(null, false), false);
  assert.equal(reveal({kind: 'switch'}, false), true);
  assert.equal(reveal({kind: 'switch'}, true), false);
});

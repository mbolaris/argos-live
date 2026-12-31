'use strict';
const token = new URLSearchParams(window.location.search).get('token');
const labels = {'local-chat': 'Local chat', 'local-vision': 'Image understanding', memory: 'Memory',
  browser: 'Browser', documents: 'Documents', 'voice-output': 'Speech output', 'voice-input': 'Speech input',
  'image-generation': 'Image generation', 'reviewed-skills': 'Personal skills', 'optional-channel': 'Messaging'};
const states = {'dependency-missing': 'Needs dependencies', 'acceptance-pending': 'Setup and test pending',
  'selection-pending': 'Choose a compatible engine or setup'};
const nextSteps = {'local-chat': 'Finish local model setup and test a reply.',
  'local-vision': 'Choose an image-capable model and test it with a picture.',
  memory: 'Set up private memory and verify recall after a restart.',
  browser: 'Set up a supported browser and review the assistant’s browsing permission.',
  documents: 'Set up PDF support and verify reading a sample document.',
  'voice-output': 'Choose a speech engine and voice, then test audio playback.',
  'voice-input': 'Choose local transcription support and test a recording.',
  'image-generation': 'Choose compatible image tools and test a generated image.',
  'reviewed-skills': 'Review your personal skills and their required permissions.',
  'optional-channel': 'Optional: connect a messaging account. Local chat does not require one.'};
let busy = false;
let managedStartup = false;
let startupRefreshing = false;
let lastStartupStatus = null;
let lastStartupStatusTime = 0;
let lastStartupReqId = 0;
let lastLabRecovery = null;
let labRecoveryTime = 0;

function formatRecoveryStatus(recovery) {
  // Respect explicit not-running state
  const rawState = recovery?.state || recovery?.phase;
  if (rawState === 'not-running') return 'Assistant was not running.';

  const labEvidence = recovery || lastLabRecovery;
  const hasLabEvidence = Boolean(labEvidence && (labEvidence.state || labEvidence.phase || labEvidence.message));

  // If startup evidence is newer than current Lab recovery evidence (or no Lab evidence exists),
  // prefer current startup evidence. Older startup responses must not override newer Lab recovery.
  const startupIsNewer = Boolean(lastStartupStatus && (!hasLabEvidence || lastStartupStatusTime >= labRecoveryTime));

  if (startupIsNewer) {
    const sPhase = lastStartupStatus.phase;
    if (sPhase === 'ready') return 'Assistant ready.';
    if (sPhase === 'failed') return 'Assistant recovery failed.';
    if (sPhase === 'not-running' || sPhase === 'stopped') return 'Assistant was not running.';
    if (lastStartupStatus.active ||
        ['setup', 'verify-starter', 'select-storage', 'write-configuration',
         'verify-model', 'model-service', 'first-reply', 'gateway',
         'reconnecting', 'stopping', 'recovering'].includes(sPhase)) {
      return 'Assistant recovery in progress.';
    }
  }

  // Fallback to supplied Lab recovery evidence
  const target = labEvidence || recovery;
  if (!target) return '';
  if (typeof target === 'string') return target;
  const phase = target.state || target.phase;
  if (phase === 'ready') return 'Assistant ready.';
  if (phase === 'failed') return 'Assistant recovery failed.';
  if (phase === 'not-running' || phase === 'stopped') return 'Assistant was not running.';
  if (phase === 'recovering' || target.active ||
      ['setup', 'verify-starter', 'select-storage', 'write-configuration',
       'verify-model', 'model-service', 'first-reply', 'gateway',
       'reconnecting', 'stopping'].includes(phase)) {
    return 'Assistant recovery in progress.';
  }
  if (target.message && !target.phase) return target.message;
  return phase ? `Assistant ${phase}.` : '';
}

let lastLiveStatus = null;
let lastLiveError = false;
let lastStartupError = false;
let lastModelsView = null;
let lastModelsError = false;
let lastDownloadError = false;
let lastLabError = false;
let lastSelectionState = null;
let lastSelectionError = false;
let lastLabActive = false;
let selectionSubmitting = false;
let selectionCancelling = false;
let selectionIsRestore = false;
let selectionReviewSnapshot = null;
let selectionSubmitError = '';
let selectionSourceMap = new Map();

function modelSourceLabel(source, tag) {
  if (source === 'bundled') return 'Bundled (read-only image)';
  if (source === 'managed') return 'Downloaded (local storage)';
  return tag ? 'Source unconfirmed' : 'None selected';
}

function deriveAssistantState({
  live,
  liveError,
  startup,
  startupError,
  selection,
  selectionError,
  selectionPending,
  selectionActive: selActiveFlag,
  models,
  modelsError,
  downloadActive: dlActive,
  labActive: lbActive,
}) {
  // Authoritative selected model/source comes only from fresh /api/models evidence.
  // Never fall back to selection.model (the switch target) or command-center report data.
  let selectedTag = null;
  let selectedSource = 'Checking…';
  let selectedSummary = 'Checking…';
  if (modelsError) {
    selectedSource = 'Unavailable (model inventory check failed)';
    selectedSummary = selectedSource;
  } else if (models) {
    const rawTag = typeof models.selected_model === 'string' && models.selected_model.trim()
      ? models.selected_model
      : null;
    if (!rawTag && models.storage_state === 'needs-attention') {
      selectedSource = 'Unavailable (storage needs attention)';
      selectedSummary = selectedSource;
    } else {
      selectedTag = rawTag;
      const rawSource = selectedTag ? (models.selected_source || null) : null;
      selectedSource = modelSourceLabel(rawSource, selectedTag);
      selectedSummary = selectedTag ? `${selectedTag} · ${selectedSource}` : 'None selected';
    }
  }

  const switching = Boolean(selection?.active || selectionPending || (selectionError && selActiveFlag));
  const downloading = Boolean(dlActive);
  const benchmarking = Boolean(lbActive);
  const managed = !startupError && startup?.managed === true;
  const loaded = Array.isArray(live?.ollama?.loaded_models) ? live.ollama.loaded_models : null;
  // The warm-up checks the test model. Chat can be set to a different one, which it says nothing about.
  const chatDiffers = Boolean(startup?.chat_model && startup?.model && startup.chat_model !== startup.model);

  let runningText = 'Not verified';
  if (switching) {
    if (selectionError && !selection?.active && !selectionPending) {
      runningText = 'Switch status unavailable';
    } else if (selectionPending && !selection?.active && selection?.phase === 'completed') {
      runningText = 'Verifying selected model identity';
    } else {
      runningText = 'Paused while switching model';
    }
  } else if (benchmarking) {
    runningText = 'Paused for benchmark';
  } else if (liveError && !(managed && startup?.phase === 'ready' && startup?.model_reply_verified)) {
    runningText = 'Unavailable (status check failed)';
  } else if (managed && startup?.phase === 'ready' && startup?.model_reply_verified && startup?.model) {
    runningText = chatDiffers
      ? `${startup.chat_model} answers chat · tests use ${startup.model}, first reply checked`
      : `${startup.model} · first reply checked`;
  } else if (loaded && loaded.length) {
    runningText = startupError
      ? `${loaded.map(m => m.name).join(', ')} · loaded (startup status unavailable; reply not verified)`
      : `${loaded.map(m => m.name).join(', ')} · loaded (reply not verified)`;
  } else if (startupError) {
    runningText = 'Not verified (startup status unavailable)';
  } else if (managed && startup?.phase === 'stopped') {
    runningText = 'Stopped';
  } else if (managed && (startup?.active || ['setup', 'verify-starter', 'verify-model', 'model-service', 'first-reply', 'gateway', 'reconnecting', 'stopping'].includes(startup?.phase))) {
    runningText = 'Starting / warming up…';
  } else if (managed && startup?.phase === 'failed') {
    runningText = 'Not running (startup failed)';
  }

  let chatBadge = 'Checking chat readiness…';
  let chatReady = false;
  let assistantTitle = 'Checking your workspace…';
  let guidance = 'This page checks your workspace and manages the local assistant service.';
  let hasWarning = false;

  if (switching) {
    if (selectionError && !selection?.active) {
      chatBadge = 'Chat paused · switch status unavailable';
      assistantTitle = 'Model switch status unavailable';
      guidance = 'Could not reach the model selection controller while a switch is pending. Reconnecting; chat stays paused until switch status is confirmed.';
    } else if (selectionPending && !selection?.active && selection?.phase === 'completed') {
      chatBadge = 'Chat paused · verifying switch';
      assistantTitle = 'Verifying model switch';
      guidance = 'Confirming the selected model and manifest before resuming chat.';
    } else {
      chatBadge = 'Chat paused · switching';
      assistantTitle = 'Model switch in progress';
      guidance = 'Chat is paused while local files are checked and startup is tested. Wait for completion or cancel below.';
    }
  } else if (benchmarking) {
    chatBadge = 'Chat paused · benchmark running';
    assistantTitle = 'Benchmark in progress';
    guidance = 'Chat is paused during the local evaluation run. Watch progress above or stop the test when ready.';
  } else if (liveError) {
    chatBadge = 'Chat status unavailable';
    assistantTitle = 'Assistant status unavailable';
    guidance = 'Could not reach live status. Refresh using your current session link before starting chat or switching models.';
  } else if (live?.chat_available === true) {
    chatBadge = 'Chat ready';
    chatReady = true;
    if (managed && startup?.phase === 'ready' && startup?.model_reply_verified && chatDiffers) {
      assistantTitle = `Argos online · ${startup.chat_model} answers your chat`;
      guidance = `Tests use a different model, ${startup.model}, which answered its first reply check.`;
    } else if (managed && startup?.phase === 'ready' && startup?.model_reply_verified) {
      assistantTitle = `Argos online · ${startup.model || 'local model'} answered its first reply check`;
      guidance = 'That confirms one local reply. Run a systems trial below to measure speed and tested ability.';
    } else {
      assistantTitle = 'Assistant gateway ready';
      guidance = startupError
        ? 'Open your existing conversation. Startup status check failed — first reply is not currently verified.'
        : 'Open your existing conversation. A ready gateway does not yet verify a model reply.';
    }
  } else if (live?.assistant === 'not-configured') {
    chatBadge = 'Chat setup needed';
    assistantTitle = 'Assistant setup needed';
    guidance = 'Finish setup and choose a local model below to enable chat. Selection alone does not start chat.';
  } else if (managed && startup?.phase === 'stopped') {
    chatBadge = 'Chat stopped';
    assistantTitle = 'Assistant is stopped';
    guidance = 'Use Start Assistant below to start your local model and check a reply.';
  } else if (managed && startup?.phase === 'failed') {
    chatBadge = 'Chat unavailable';
    assistantTitle = 'Assistant startup needs attention';
    guidance = 'Startup did not complete. Review startup details below or choose a verified local model.';
  } else if (managed && (startup?.active || ['setup', 'verify-starter', 'verify-model', 'model-service', 'first-reply', 'gateway', 'reconnecting', 'stopping'].includes(startup?.phase))) {
    chatBadge = 'Chat starting…';
    assistantTitle = 'Starting local assistant…';
    guidance = 'Your local assistant is being prepared. Progress and controls appear below.';
  } else if (live !== null) {
    chatBadge = 'Chat not ready';
    assistantTitle = 'Assistant is not ready';
    guidance = startupError
      ? 'Startup status check failed. Refresh status before opening chat.'
      : managed
        ? 'Start the assistant below or review local model status before opening chat.'
        : 'Use Start Assistant in the welcome window. This dashboard does not start a second assistant.';
  }

  const notes = [];
  if (downloading && !switching && !benchmarking) {
    notes.push('A model download is active; chat availability follows live status.');
    if (chatReady) chatBadge = 'Chat ready · download active';
    hasWarning = true;
  }
  if (selectionError && !switching) {
    notes.push('Model switch status check failed; switching is disabled until it recovers.');
    hasWarning = true;
  }
  if (modelsError) {
    notes.push('Model inventory check failed; selected model is unavailable.');
    hasWarning = true;
  }
  if (startupError && !switching && !benchmarking) {
    notes.push('Startup status check failed; previous warm-up state is not shown as current.');
    hasWarning = true;
  }
  if (notes.length) {
    guidance = `${guidance} ${notes.join(' ')}`.trim();
  }

  return {selectedTag, selectedSource, selectedSummary, runningText, chatBadge, chatReady, assistantTitle, guidance, hasWarning};
}

function checkSelectionConfirmGuard({
  snapshot,
  models,
  modelsError,
  selectionAvailable: selAvail,
  selectionActive: selActive,
  selectionError: selError,
  selectionPending,
  downloadActive: dlActive,
  downloadError: dlError,
  labActive: lbActive,
  labError: lbError,
  liveError,
  startupError,
  submitting,
}) {
  if (submitting) return {allowed: false, reason: 'Switch request already in progress.'};
  if (!snapshot?.proposedTag) return {allowed: false, reason: 'No target model selected.'};
  if (selError || !selAvail) {
    return {allowed: false, reason: 'Model selection is unavailable or its status could not be checked. Close this dialog and refresh before switching.'};
  }
  if (selActive || selectionPending) {
    return {allowed: false, reason: 'Another model switch is already in progress.'};
  }
  if (dlActive || lbActive) {
    return {allowed: false, reason: 'Another workload (download or benchmark) is active. Wait for it to finish or cancel it before switching.'};
  }
  if (dlError || lbError) {
    return {allowed: false, reason: 'Active workload status could not be confirmed. Close this dialog and refresh before switching.'};
  }
  if (liveError || startupError) {
    return {allowed: false, reason: 'Assistant status could not be confirmed. Close this dialog and refresh before switching.'};
  }
  if (modelsError || !models) {
    return {allowed: false, reason: 'Current model inventory could not be confirmed. Close this dialog and refresh before switching.'};
  }
  if (models.storage_state === 'needs-attention') {
    return {allowed: false, reason: 'Model storage needs attention. Review storage before switching.'};
  }
  const freshTag = typeof models.selected_model === 'string' && models.selected_model.trim() ? models.selected_model : null;
  const freshSource = freshTag ? (models.selected_source || null) : null;
  if (freshTag !== (snapshot.expectedCurrentTag || null)) {
    return {allowed: false, reason: 'The selected model changed while this dialog was open. Close this dialog and review the updated selection.'};
  }
  if (freshSource !== (snapshot.expectedCurrentSource || null)) {
    return {allowed: false, reason: 'The selected model source changed while this dialog was open. Close this dialog and review the updated selection.'};
  }
  if (freshTag === snapshot.proposedTag) {
    return {allowed: false, reason: 'This model is already the current selection.'};
  }
  return {allowed: true, reason: ''};
}

function formatSelectionDialogContent({currentTag, currentSource, currentUnavailable, proposedTag, proposedSource, modelEntry, isRestore}) {
  const fitText = modelEntry
    ? `CPU: ${modelEntry.cpu_fit?.status || 'unknown'} · GPU: ${modelEntry.gpu_fit?.status || 'unknown'} (advisory estimates)`
    : 'Unavailable for this tag (advisory unknown)';
  return {
    kicker: isRestore ? 'Restore local model' : 'Local model switch',
    title: isRestore ? 'Restore previous model' : 'Review model switch',
    lead: isRestore
      ? 'Local files are checked during the restore. No download starts.'
      : 'Local files are checked during the switch. No download starts.',
    currentTag: currentUnavailable ? 'Unavailable' : (currentTag || 'None selected'),
    currentSource: currentUnavailable
      ? 'Model inventory unavailable'
      : modelSourceLabel(currentSource, currentTag),
    proposedTag: proposedTag || 'Unknown',
    proposedSource: modelSourceLabel(proposedSource, proposedTag),
    fitText,
    confirmLabel: isRestore ? 'Restore and test startup' : 'Switch and test startup',
  };
}

function currentSelectionPending() {
  return Boolean(selectionSubmitting || getPendingModelAction());
}

function syncSelectionDialogGuard() {
  const dialog = document.getElementById('selection-review');
  if (!dialog || !dialog.open) return;
  const confirmBtn = document.getElementById('selection-confirm');
  const errEl = document.getElementById('selection-error');
  const guard = checkSelectionConfirmGuard({
    snapshot: selectionReviewSnapshot,
    models: lastModelsView,
    modelsError: lastModelsError,
    selectionAvailable,
    selectionActive,
    selectionError: lastSelectionError,
    selectionPending: currentSelectionPending(),
    downloadActive,
    downloadError: lastDownloadError,
    labActive: lastLabActive,
    labError: lastLabError,
    liveError: lastLiveError,
    startupError: lastStartupError,
    submitting: selectionSubmitting,
  });
  if (confirmBtn) confirmBtn.disabled = !guard.allowed;
  if (errEl) {
    if (!guard.allowed && !selectionSubmitting) {
      errEl.textContent = guard.reason;
      errEl.hidden = false;
    } else if (selectionSubmitError) {
      errEl.textContent = selectionSubmitError;
      errEl.hidden = false;
    } else {
      errEl.textContent = '';
      errEl.hidden = true;
    }
  }
}

const isSettingsView = () => document.body?.dataset?.view === 'settings';
const STARTUP_ACTIVE_PHASES = new Set(['setup', 'select-storage', 'write-configuration',
  'verify-starter', 'verify-model', 'model-service', 'first-reply', 'gateway',
  'reconnecting', 'stopping']);
function friendlyTag(rawTag) {
  const clean = typeof rawTag === 'string' ? rawTag.replace(/^ollama\//i, '').trim() : '';
  if (!clean) return '';
  const name = window.argosWorkspace?.friendlyModel?.(clean) || clean;
  if (!clean.includes(':')) return name;
  const suffix = clean.split(':').pop();
  return name.includes(suffix) ? name : `${name} (${suffix})`;
}
let lastStorageView = null;
let lastStorageError = false;
let lastCapabilitiesView = null;
let lastCapabilitiesError = false;
let lastDownloadState = null;
let lastDialogTrigger = null;
const ACTIVE_DOWNLOAD_JOB_STATES = new Set(['queued', 'downloading', 'verifying', 'loading', 'testing', 'publishing', 'pausing', 'cancelling']);

function formatSizeGB(bytes) {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return 'unknown';
  if (bytes >= 1e9) {
    const gbVal = bytes / 1e9;
    return (gbVal >= 100 ? String(Math.round(gbVal)) : gbVal.toFixed(1).replace(/\.0$/, '')) + ' GB';
  }
  if (bytes >= 1e6) return `${Math.round(bytes / 1e6)} MB`;
  if (bytes >= 1e3) return `${Math.round(bytes / 1e3)} KB`;
  return `${bytes} bytes`;
}
// Memory is sold and named in binary units: a 24 GB card has 24 GiB.
function formatMemoryGB(bytes) {
  return Number.isFinite(bytes) && bytes >= 0 ? `${Number((bytes / 2 ** 30).toFixed(1))} GB` : 'unknown';
}
function recordDialogTrigger(el, containerId = null, key = null) {
  if (!el) return;
  lastDialogTrigger = {
    el,
    id: el.id || null,
    containerId: containerId || el.closest('[id]')?.id || null,
    key: key || el.closest('[data-item-key]')?.dataset?.itemKey || null,
    label: el.textContent?.trim() || '',
  };
}
function restoreDialogTriggerFocus() {
  if (!isSettingsView() || !lastDialogTrigger) return;
  const saved = lastDialogTrigger;
  lastDialogTrigger = null;
  if (document.querySelector('dialog[open]')) return;
  if (document.activeElement && document.activeElement !== document.body && document.activeElement.isConnected) return;
  if (saved.el && saved.el.isConnected && !saved.el.disabled) {
    saved.el.focus({preventScroll: true});
    return;
  }
  if (saved.id) {
    const byId = document.getElementById(saved.id);
    if (byId && !byId.disabled) { byId.focus({preventScroll: true}); return; }
  }
  if (saved.containerId) {
    const host = document.getElementById(saved.containerId);
    if (host) {
      const target = saved.key
        ? [...host.querySelectorAll('[data-item-key]')].find(n => n.dataset.itemKey === saved.key)?.querySelector('button:not(:disabled)')
        : [...host.querySelectorAll('button:not(:disabled)')].find(b => b.textContent?.trim() === saved.label);
      if (target) target.focus({preventScroll: true});
    }
  }
}
function formatSettingsDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString(undefined, {month: 'short', day: 'numeric', year: 'numeric'});
}
function settingsModelCard(parent, rawTag, prefix, detail) {
  const friendly = friendlyTag(rawTag) || rawTag;
  const article = document.createElement('article');
  article.className = 'card settings-dl-card';
  article.dataset.itemKey = rawTag;
  const head = document.createElement('div');
  head.className = 'settings-dl-head';
  const title = document.createElement('h3');
  title.textContent = friendly;
  head.append(title);
  if (prefix) {
    const role = document.createElement('span');
    role.className = 'settings-role-tag';
    role.textContent = prefix;
    head.append(role);
  }
  const value = document.createElement('p');
  value.textContent = detail;
  article.append(head, value);
  if (rawTag && friendly !== rawTag) {
    const more = document.createElement('details');
    more.className = 'settings-card-more';
    more.dataset.foldKey = `tag:${parent.id}:${rawTag}`;
    const sum = document.createElement('summary');
    sum.textContent = 'Full tag';
    const tagP = document.createElement('p');
    tagP.className = 'model-card-tag';
    tagP.textContent = rawTag;
    more.append(sum, tagP);
    article.append(more);
  }
  parent.append(article);
}
function formatSettingsDownloadStatus(value) {
  const names = {
    idle: 'Choose a model below to review its download.',
    pausing: 'Pausing chat…',
    downloading: 'Downloading model files…',
    verifying: 'Checking file hashes…',
    loading: 'Loading the new model…',
    testing: 'Testing a short local reply…',
    publishing: 'Saving verified files…',
    completed: 'Download finished and reply test passed.',
    paused: 'Paused. Review a retry to resume.',
    cancelled: 'Cancelled. Partial files were kept.',
    cancelling: 'Stopping the download…',
    failed: 'Download failed. Review before retrying.',
    interrupted: 'Download interrupted. Review before retrying.',
  };
  let message = names[value.phase] || 'Checking download…';
  if (value.model) message += ' · ' + (friendlyTag(value.model) || value.model);
  if (value.progress && Number.isFinite(value.progress.bytes_done)) {
    const p = value.progress;
    message += ` · ${formatSizeGB(p.bytes_done)} / ${formatSizeGB(p.bytes_total)}`;
    if (Number.isFinite(p.recent_mib_per_second)) message += ` · ${(p.recent_mib_per_second * 1.048576).toFixed(1)} MB/s`;
    if (Number.isFinite(p.eta_seconds)) message += ` · ${Math.ceil(p.eta_seconds)} s left`;
  }
  const reply = value.reply_test;
  if (reply?.text_reply_verified && Number.isFinite(reply.eval_count)) {
    message += ` · Reply sample: ${reply.eval_count} tokens`;
    if (reply.eval_duration > 0) message += ` (${(reply.eval_count * 1e9 / reply.eval_duration).toFixed(1)} tokens/s, not a full test)`;
  }
  if (value.resume_requested) message += ' · Restarting assistant afterward.';
  return message;
}
function setDownloadState(value) {
  lastDownloadState = value;
}
function applySettingsDownloadStatus(value) {
  if (!isSettingsView() || !value) return;
  const el = document.getElementById('download-status');
  if (el) el.textContent = formatSettingsDownloadStatus(value);
}
function captureSettingsDomState(containerIds) {
  if (!isSettingsView()) return null;
  const openFolds = new Map();
  let focus = null;
  const active = document.activeElement;
  const dialogOpen = Boolean(document.querySelector('dialog[open]'));
  for (const id of containerIds) {
    const host = document.getElementById(id);
    if (!host) continue;
    const keys = [];
    for (const det of host.querySelectorAll('details[data-fold-key]')) {
      if (det.open) keys.push(det.dataset.foldKey);
    }
    if (keys.length) openFolds.set(id, keys);
    if (!dialogOpen && active && host.contains(active)) {
      focus = {
        containerId: id,
        elId: active.id || null,
        itemKey: active.closest('[data-item-key]')?.dataset?.itemKey || null,
        foldKey: active.tagName === 'SUMMARY' ? active.closest('details[data-fold-key]')?.dataset?.foldKey || null : null,
        label: active.textContent?.trim() || '',
      };
    }
  }
  return {scrollY: window.scrollY, openFolds, focus};
}
function restoreSettingsDomState(saved) {
  if (!saved || !isSettingsView()) return;
  for (const [id, keys] of saved.openFolds.entries()) {
    const host = document.getElementById(id);
    if (!host) continue;
    for (const key of keys) {
      const det = [...host.querySelectorAll('details[data-fold-key]')].find(d => d.dataset.foldKey === key);
      if (det) det.open = true;
    }
  }
  if (saved.focus && !document.querySelector('dialog[open]') &&
      (!document.activeElement || document.activeElement === document.body || !document.activeElement.isConnected)) {
    const host = document.getElementById(saved.focus.containerId);
    if (host) {
      let target = saved.focus.elId ? document.getElementById(saved.focus.elId) : null;
      if (!target && saved.focus.foldKey) {
        target = [...host.querySelectorAll('details[data-fold-key]')].find(d => d.dataset.foldKey === saved.focus.foldKey)?.querySelector('summary');
      }
      if (!target && saved.focus.itemKey) {
        const cardEl = [...host.querySelectorAll('[data-item-key]')].find(n => n.dataset.itemKey === saved.focus.itemKey);
        if (cardEl) target = cardEl.querySelector('button:not(:disabled)') || cardEl.querySelector('summary');
      }
      if (!target && saved.focus.label) {
        target = [...host.querySelectorAll('button:not(:disabled), summary')].find(b => b.textContent?.trim() === saved.focus.label);
      }
      if (target && !target.disabled) target.focus({preventScroll: true});
    }
  }
  if (Math.abs(window.scrollY - saved.scrollY) > 1) {
    try { window.scrollTo({top: saved.scrollY, behavior: 'instant'}); } catch (_) { window.scrollTo(0, saved.scrollY); }
  }
}
function knownModelDriveFreeBytes() {
  if (lastStorageView?.state === 'available') {
    const locs = Array.isArray(lastStorageView.locations) ? lastStorageView.locations : [];
    const modelsRow = locs.find(r => r.key === 'models')
      || (lastStorageView.configured?.path ? locs.find(r => r.path === lastStorageView.configured.path) : null);
    if (modelsRow && typeof modelsRow.free_bytes === 'number' && Number.isFinite(modelsRow.free_bytes)) {
      return modelsRow.free_bytes;
    }
  }
  if (lastLiveStatus?.model_storage?.state === 'available' &&
      typeof lastLiveStatus.model_storage.free_bytes === 'number' &&
      Number.isFinite(lastLiveStatus.model_storage.free_bytes)) {
    return lastLiveStatus.model_storage.free_bytes;
  }
  return null;
}
function driveFitBadgeInfo(neededBytes) {
  const free = knownModelDriveFreeBytes();
  if (free === null || !Number.isFinite(neededBytes)) return {text: 'Drive: unknown', tone: 'info'};
  if (free < neededBytes) return {text: "Drive: won't fit", tone: 'fail'};
  if (free < neededBytes * 1.1) return {text: 'Drive: tight', tone: 'warn'};
  return {text: 'Drive: fits', tone: 'pass'};
}
function gpuFitBadgeInfo(gpuFit) {
  const status = gpuFit?.status;
  if (status === 'fits') return {text: 'GPU: fits', tone: 'pass'};
  if (status === 'tight') return {text: 'GPU: tight', tone: 'warn'};
  if (status === "won't fit") return {text: "GPU: won't fit", tone: 'fail'};
  return {text: 'GPU: unknown', tone: 'info'};
}
function refreshSettingsDriveFitBadges() {
  if (!isSettingsView()) return;
  for (const el of document.querySelectorAll('[data-drive-fit-bytes]')) {
    const needed = Number(el.dataset.driveFitBytes);
    const info = driveFitBadgeInfo(Number.isFinite(needed) ? needed : NaN);
    el.textContent = info.text;
    el.dataset.tone = info.tone;
  }
}
function renderSettingsDownloadCard(parent, model, storageState) {
  const article = document.createElement('article');
  article.className = 'card settings-dl-card';
  article.dataset.itemKey = model.tag;
  const head = document.createElement('div');
  head.className = 'settings-dl-head';
  const title = document.createElement('h3');
  title.textContent = friendlyTag(model.tag) || model.tag;
  head.append(title);
  if (model.curated && (model.curated_label || model.role)) {
    const role = document.createElement('span');
    role.className = 'settings-role-tag';
    role.textContent = model.curated_label || model.role;
    head.append(role);
  }
  const purpose = document.createElement('p');
  purpose.className = 'settings-dl-purpose';
  purpose.textContent = model.rationale || model.description;
  const facts = document.createElement('div');
  facts.className = 'settings-dl-facts';
  const sizePill = document.createElement('span');
  sizePill.className = 'settings-fact-pill';
  sizePill.textContent = `${formatSizeGB(model.total_download_bytes)} download`;
  const gpuInfo = gpuFitBadgeInfo(model.gpu_fit);
  const gpuPill = document.createElement('span');
  gpuPill.className = 'settings-fact-pill';
  gpuPill.dataset.tone = gpuInfo.tone;
  gpuPill.textContent = gpuInfo.text;
  const driveInfo = driveFitBadgeInfo(model.total_download_bytes);
  const drivePill = document.createElement('span');
  drivePill.className = 'settings-fact-pill';
  drivePill.dataset.tone = driveInfo.tone;
  drivePill.dataset.driveFitBytes = String(model.total_download_bytes);
  drivePill.textContent = driveInfo.text;
  facts.append(sizePill, gpuPill, drivePill);

  const footer = document.createElement('div');
  footer.className = 'settings-dl-actions';
  if (downloadAvailable && model.downloadable !== false) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = storageState === 'available' ? 'Review download' : 'Choose storage & download';
    button.disabled = downloadActive || selectionActive;
    button.addEventListener('click', () => {
      recordDialogTrigger(button, parent.id, model.tag);
      reviewDownload({tag: model.tag}, model.tag);
    });
    footer.append(button);
  }

  const more = document.createElement('details');
  more.className = 'settings-card-more';
  more.dataset.foldKey = `more:${model.tag}`;
  const moreSum = document.createElement('summary');
  moreSum.textContent = 'Details';
  const dl = document.createElement('dl');
  dl.className = 'settings-card-dl';
  const addRow = (k, v) => {
    const wrap = document.createElement('div');
    const dt = document.createElement('dt');
    dt.textContent = k;
    const dd = document.createElement('dd');
    dd.textContent = v;
    wrap.append(dt, dd);
    dl.append(wrap);
  };
  addRow('Full tag', model.tag);
  addRow('Exact size', `${model.total_download_bytes.toLocaleString()} bytes`);
  addRow('License', model.license || 'Unknown');
  addRow('Size and format', `${model.parameter_label} · ${model.quantization}`);
  addRow('Context length', `${model.context_tokens.toLocaleString()} tokens`);
  addRow('CPU fit (estimate)', model.cpu_fit?.status || 'unknown');
  addRow('GPU fit (estimate)', model.gpu_fit?.status || 'unknown');
  more.append(moreSum, dl);

  article.append(head, purpose, facts, footer, more);
  parent.append(article);
}
let settingsSwitchTargets = [];
function syncSettingsModelActions() {
  if (!isSettingsView()) return;
  const select = document.getElementById('settings-switch-target');
  const changeBtn = document.getElementById('settings-change-model');
  const getBtn = document.getElementById('settings-get-model');
  const note = document.getElementById('settings-models-action-note');
  if (!changeBtn || !getBtn) return;

  const targets = [];
  if (lastModelsView && !lastModelsError && lastModelsView.storage_state !== 'needs-attention') {
    const selected = lastModelsView.selected_model || null;
    if (lastModelsView.bundled?.state === 'available') {
      const bTag = lastModelsView.bundled.models?.[0]?.tag;
      if (bTag && bTag !== selected) targets.push({tag: bTag, source: 'bundled'});
    }
    const distinct = (lastModelsView.installed || []).filter(m => !sameBundledModel(m, lastModelsView.bundled));
    for (const m of distinct) {
      if (m.files_present && m.catalog_manifest_match && m.tag !== selected) {
        targets.push({tag: m.tag, source: 'managed'});
      }
    }
  }
  settingsSwitchTargets = targets;

  // Rebuilding the list would close it while the user is choosing.
  const listed = select ? [...select.options].map(o => o.value).join('\n') : '';
  if (select && (listed !== targets.map(t => t.tag).join('\n') || !targets.length)) {
    const prev = select.value;
    select.replaceChildren();
    for (const t of targets) {
      const opt = document.createElement('option');
      opt.value = t.tag;
      opt.textContent = friendlyTag(t.tag) || t.tag;
      select.append(opt);
    }
    if (prev && targets.some(t => t.tag === prev)) select.value = prev;
    select.hidden = targets.length < 2;
  }

  const canSwitch = selectionAvailable && !downloadActive && !selectionActive && targets.length > 0 && !lastModelsError;
  changeBtn.disabled = !canSwitch;
  // With its own model setting, the assistant keeps its chat model through a switch.
  const ownModel = !lastStartupError && lastStartupStatus?.chat_has_own_model === true;
  changeBtn.textContent = ownModel ? 'Change the test model' : 'Change the chat model';
  if (note) {
    let reason = '';
    if (lastModelsError) reason = 'Could not check installed models right now.';
    else if (downloadActive) reason = 'Wait for the active download to finish before switching models.';
    else if (selectionActive) reason = 'A model switch is already running.';
    else if (!selectionAvailable) reason = 'Model switching is unavailable right now.';
    else if (targets.length === 0) {
      reason = 'No other model here is ready to switch to. Get a new model first.';
    } else if (ownModel) {
      reason = 'This changes the model Argos tests with. Chat has its own setting and stays on ' + (friendlyTag(lastStartupStatus.chat_model) || 'its model') + '.';
    }
    note.textContent = reason;
    note.hidden = !reason;
  }
  getBtn.disabled = false;
}
function publishSettingsData() {
  if (!isSettingsView()) return;
  window.argosSettingsState = {
    ...(window.argosSettingsState || {}),
    live: lastLiveStatus,
    liveError: lastLiveError,
    startup: lastStartupStatus,
    startupError: lastStartupError,
    models: lastModelsView,
    modelsError: lastModelsError,
    download: lastDownloadState,
    downloadError: lastDownloadError,
    downloadActive,
    selection: lastSelectionState,
    selectionError: lastSelectionError,
    selectionActive,
    selectionPending: currentSelectionPending(),
    storage: lastStorageView,
    storageError: lastStorageError,
    capabilities: lastCapabilitiesView,
    capabilitiesError: lastCapabilitiesError,
    labActive: lastLabActive,
  };
  syncSettingsActiveJobs();
  syncSettingsModelHeadings();
  if (typeof syncSettingsModelActions === 'function') syncSettingsModelActions();
  if (typeof refreshSettingsDriveFitBadges === 'function') refreshSettingsDriveFitBadges();
  window.dispatchEvent(new CustomEvent('argos-settings-state', {detail: window.argosSettingsState}));
}
function syncSettingsModelHeadings() {
  if (!isSettingsView()) return;
  const installedEl = document.getElementById('installed-models');
  const installedHeading = document.getElementById('installed-models-heading');
  const installedEmpty = document.getElementById('installed-models-empty');
  const hasInstalled = Boolean(installedEl && installedEl.children.length > 0);
  if (installedHeading) installedHeading.hidden = !hasInstalled;
  if (installedEmpty) installedEmpty.hidden = true;

  const jobsEl = document.getElementById('model-jobs');
  const jobsHeading = document.getElementById('model-jobs-heading');
  const jobsEmpty = document.getElementById('model-jobs-empty');
  const hasJobs = Boolean(jobsEl && jobsEl.children.length > 0);
  if (jobsHeading) {
    jobsHeading.hidden = !hasJobs;
    jobsHeading.textContent = 'Recent downloads';
  }
  if (jobsEmpty) jobsEmpty.hidden = true;
}
function syncSettingsActiveJobs() {
  if (!isSettingsView()) return;
  const banner = document.getElementById('settings-active-jobs');
  const heading = document.getElementById('settings-active-jobs-heading');
  const slots = document.getElementById('settings-active-jobs-slots');
  const list = document.getElementById('settings-active-jobs-list');
  const homeSlot = document.getElementById('settings-models-controls-slot');
  const dlControls = document.getElementById('download-controls');
  const selControls = document.getElementById('selection-controls');
  if (!banner || !slots || !list || !homeSlot) return;

  const swActive = Boolean(selectionActive || currentSelectionPending());
  const jobsFromList = Array.isArray(lastModelsView?.jobs)
    ? lastModelsView.jobs.filter(j => ACTIVE_DOWNLOAD_JOB_STATES.has(j.state))
    : [];
  const showActiveDownload = Boolean(downloadActive || jobsFromList.length > 0);

  if (dlControls) {
    const dlTarget = downloadActive ? slots : homeSlot;
    if (dlControls.parentElement !== dlTarget) dlTarget.append(dlControls);
    const dlPhase = lastDownloadState?.phase;
    dlControls.hidden = !downloadAvailable || (!downloadActive && (!dlPhase || dlPhase === 'idle'));
  }
  if (selControls) {
    const selTarget = swActive ? slots : homeSlot;
    if (selControls.parentElement !== selTarget) selTarget.append(selControls);
    const selPhase = lastSelectionState?.phase;
    selControls.hidden = !swActive && (!selectionAvailable || !selPhase || selPhase === 'idle');
  }

  const savedList = captureSettingsDomState(['settings-active-jobs-list']);
  list.replaceChildren();
  if (!downloadActive && jobsFromList.length > 0) {
    for (const job of jobsFromList) {
      const p = job.progress || {};
      const speed = Number.isFinite(p.recent_mib_per_second) ? `${(p.recent_mib_per_second * 1.048576).toFixed(1)} MB/s` : 'speed unknown';
      const eta = Number.isFinite(p.eta_seconds) ? `${Math.ceil(p.eta_seconds)} s left` : 'time left unknown';
      settingsModelCard(list, job.tag, job.state, `${formatSizeGB(p.bytes_done)} / ${formatSizeGB(p.bytes_total)} · ${speed} · ${eta}`);
    }
  }

  restoreSettingsDomState(savedList);

  const showBanner = showActiveDownload || swActive;
  banner.hidden = !showBanner;
  if (heading && showBanner) {
    heading.textContent = showActiveDownload && swActive
      ? 'Downloads and model switch in progress'
      : swActive
        ? 'Model switch in progress'
        : 'Downloads in progress';
  }
}

function deriveSettingsAssistantState(view) {
  const switching = Boolean(lastSelectionState?.active || currentSelectionPending() || (lastSelectionError && selectionActive));
  const benchmarking = Boolean(lastLabActive);
  const managed = !lastStartupError && lastStartupStatus?.managed === true;
  const phase = !lastStartupError && typeof lastStartupStatus?.phase === 'string' ? lastStartupStatus.phase : null;
  const activeStartup = managed && (STARTUP_ACTIVE_PHASES.has(phase) || (lastStartupStatus?.active === true && !['ready', 'idle', 'stopped', 'failed', 'configured'].includes(phase)));
  const stopping = managed && phase === 'stopping';
  const failed = managed && phase === 'failed';
  const notConfigured = !lastLiveError && lastLiveStatus?.assistant === 'not-configured';
  const configAttention = !lastLiveError && lastLiveStatus?.assistant === 'configuration-needs-attention';
  const loaded = Array.isArray(lastLiveStatus?.ollama?.loaded_models) ? lastLiveStatus.ollama.loaded_models : null;

  let badge = 'Checking';
  let tone = 'info';
  let headline = 'Checking assistant status…';
  let stateWord = 'Checking';
  if (switching) {
    badge = 'Switching model';
    tone = 'info';
    stateWord = 'Switching model';
    headline = lastSelectionError && !lastSelectionState?.active ? 'Switch status not answering' : 'Switching the local model';
  } else if (benchmarking) {
    badge = 'Running a test';
    tone = 'info';
    stateWord = 'Running a test';
    headline = 'Chat paused for a test';
  } else if (lastLiveError) {
    badge = 'Not answering';
    tone = 'warn';
    stateWord = 'Not answering';
    headline = 'Argos is not answering';
  } else if (view.chatReady) {
    badge = 'Ready';
    tone = 'pass';
    stateWord = 'Ready';
    headline = 'Assistant is ready';
  } else if (stopping) {
    badge = 'Stopping';
    tone = 'info';
    stateWord = 'Stopping';
    headline = 'Assistant is stopping';
  } else if (activeStartup) {
    badge = 'Starting';
    tone = 'info';
    stateWord = 'Starting';
    headline = 'Assistant is starting';
  } else if (failed) {
    badge = 'Startup failed';
    tone = 'fail';
    stateWord = 'Startup failed';
    headline = 'Assistant failed to start';
  } else if (notConfigured || configAttention) {
    badge = 'Needs setup';
    tone = 'warn';
    stateWord = 'Needs setup';
    headline = configAttention ? 'Assistant setup needs attention' : 'Assistant needs setup';
  } else if (managed && (phase === 'stopped' || phase === 'idle')) {
    badge = 'Stopped';
    tone = 'info';
    stateWord = 'Stopped';
    headline = 'Assistant is stopped';
  } else if (lastLiveStatus !== null) {
    badge = 'Stopped';
    tone = 'info';
    stateWord = 'Stopped';
    headline = 'Assistant is stopped';
  }

  const chatTag = !lastStartupError && typeof lastStartupStatus?.chat_model === 'string' && lastStartupStatus.chat_model.trim()
    ? lastStartupStatus.chat_model.trim() : null;
  const testTag = (!lastStartupError && typeof lastStartupStatus?.model === 'string' && lastStartupStatus.model.trim()
    ? lastStartupStatus.model.trim() : null) || view.selectedTag || null;
  const modelKnown = Boolean(chatTag || testTag);
  let modelsLine = '';
  if (switching) {
    const targetTag = lastSelectionState?.model || null;
    modelsLine = targetTag ? `Switching to ${friendlyTag(targetTag)}.` : 'Model switch in progress.';
  } else if (lastLiveError) {
    modelsLine = 'Chat and test models are unknown while Argos is not answering.';
  } else if (notConfigured && (!view.selectedTag || lastModelsView?.storage_state === 'not-configured')) {
    modelsLine = 'No model chosen yet.';
  } else if (chatTag && testTag) {
    modelsLine = chatTag === testTag
      ? `Chat and tests: ${friendlyTag(chatTag)}`
      : `Chat: ${friendlyTag(chatTag)} · Tests: ${friendlyTag(testTag)}`;
  } else if (chatTag) {
    modelsLine = `Chat: ${friendlyTag(chatTag)} · Tests: unknown`;
  } else if (testTag) {
    modelsLine = notConfigured
      ? `Warm-up model: ${friendlyTag(testTag)} · Chat setup not finished`
      : `Model: ${friendlyTag(testTag)}`;
  } else if (lastModelsError) {
    modelsLine = 'Could not check which model is selected.';
  } else if (lastModelsView) {
    modelsLine = 'No model chosen yet.';
  } else {
    modelsLine = 'Checking which model answers chat…';
  }

  let mainButton = null;
  let why = '';
  if (switching) {
    why = 'Chat is paused until the model switch finishes or is cancelled.';
  } else if (benchmarking) {
    why = 'Chat is paused while a test is running.';
  } else if (lastLiveError) {
    why = 'Argos is not answering right now. This page keeps checking.';
  } else if (view.chatReady) {
    mainButton = 'chat';
  } else if (stopping) {
    why = 'Stopping now. Wait a moment before starting again.';
  } else if (activeStartup) {
    if (managed && lastStartupStatus?.can_stop) mainButton = 'stop';
    else why = 'Starting now. Controls become available as soon as startup finishes.';
  } else if (managed && lastStartupStatus?.can_start) {
    mainButton = 'start';
    if (notConfigured || configAttention) {
      why = 'Start runs local setup and checks a reply first.';
    }
  } else if (downloadActive) {
    why = 'Wait for the active download to finish before starting the assistant.';
  } else if (lastLabActive) {
    why = 'Wait for the active test to finish before starting the assistant.';
  } else if (notConfigured || configAttention) {
    why = 'Finish setup and pick a local model under Models below.';
  } else if (!managed && lastLiveStatus !== null) {
    why = 'Start the assistant from Argos Setup to use chat here.';
  } else if (lastStartupError) {
    why = 'Startup status is not answering right now. This page keeps checking.';
  } else if (lastLiveStatus !== null) {
    why = 'The assistant cannot be started right now. This page keeps checking.';
  }

  let startupMessage = '';
  if (lastStartupError) {
    startupMessage = 'Startup status is not answering right now.';
  } else if (managed) {
    if (phase === 'ready' && !view.chatReady) {
      startupMessage = lastLiveError
        ? 'Live status is not answering right now.'
        : notConfigured || configAttention
          ? 'Setup is not finished yet.'
          : 'The assistant is not ready for chat yet.';
    } else if (phase === 'ready' && view.chatReady) {
      startupMessage = 'Ready.';
    } else {
      startupMessage = lastStartupStatus?.message || '';
      if (Number.isFinite(lastStartupStatus?.elapsed_seconds) && activeStartup) {
        startupMessage += ` (${Math.round(lastStartupStatus.elapsed_seconds)} s)`;
      }
    }
  }

  let runningDetail = view.runningText;
  if ((notConfigured || configAttention) && !switching && !benchmarking && !lastLiveError && (!loaded || !loaded.length)) {
    runningDetail = lastStartupStatus?.model_reply_verified && lastStartupStatus?.model
      ? `Not answering chat yet (warm-up checked ${lastStartupStatus.model})`
      : 'Not running';
  } else if (lastLiveError && !view.chatReady) {
    runningDetail = 'Unknown (not answering)';
  }

  const secondaryStop = mainButton !== 'stop' && managed && lastStartupStatus?.can_stop;
  const helpText = view.chatReady
    ? (downloadActive ? 'A download is running in the background.' : '')
    : (failed ? 'Check the details below or choose a verified local model.' : '');
  return {
    badge, tone, headline, stateWord, modelsLine, mainButton, secondaryStop, why,
    helpText, progressVisible: Boolean(activeStartup), startupMessage, runningDetail,
  };
}

function syncAssistantPanel() {
  const view = deriveAssistantState({
    live: lastLiveStatus,
    liveError: lastLiveError,
    startup: lastStartupStatus,
    startupError: lastStartupError,
    selection: lastSelectionState,
    selectionError: lastSelectionError,
    selectionPending: currentSelectionPending(),
    selectionActive,
    models: lastModelsView,
    modelsError: lastModelsError,
    downloadActive,
    labActive: lastLabActive,
  });
  const chatFallback = document.getElementById('chat-fallback');
  if (chatFallback) chatFallback.disabled = !view.chatReady;

  const statusHeading = document.getElementById('assistant-status');
  const statusHelp = document.getElementById('assistant-help');
  const selModelEl = document.getElementById('assistant-selected-model');
  const runModelEl = document.getElementById('assistant-running-model');
  const chatStateEl = document.getElementById('assistant-chat-state');

  if (isSettingsView()) {
    const sv = deriveSettingsAssistantState(view);
    const badgeEl = document.getElementById('settings-state-badge');
    if (badgeEl) {
      badgeEl.textContent = sv.badge;
      badgeEl.dataset.tone = sv.tone;
      badgeEl.hidden = false;
    }
    if (statusHeading) statusHeading.textContent = sv.headline;
    const modelsLineEl = document.getElementById('settings-models-line');
    if (modelsLineEl) {
      modelsLineEl.textContent = sv.modelsLine;
      modelsLineEl.hidden = !sv.modelsLine;
    }
    if (statusHelp) {
      statusHelp.textContent = sv.helpText;
      statusHelp.hidden = !sv.helpText;
    }
    const whyEl = document.getElementById('settings-action-why');
    if (whyEl) {
      whyEl.textContent = sv.why;
      whyEl.hidden = !sv.why;
    }
    const startBtn = document.getElementById('start-assistant');
    const stopBtn = document.getElementById('stop-assistant');
    if (chatFallback) {
      chatFallback.hidden = sv.mainButton !== 'chat';
      chatFallback.classList.toggle('settings-main-btn', sv.mainButton === 'chat');
      chatFallback.classList.remove('settings-secondary-btn');
    }
    if (startBtn) {
      startBtn.hidden = sv.mainButton !== 'start';
      startBtn.disabled = sv.mainButton !== 'start';
      startBtn.classList.toggle('settings-main-btn', sv.mainButton === 'start');
      startBtn.classList.remove('settings-secondary-btn');
    }
    if (stopBtn) {
      const showStop = sv.mainButton === 'stop' || sv.secondaryStop;
      stopBtn.hidden = !showStop;
      stopBtn.disabled = !showStop;
      stopBtn.classList.toggle('settings-main-btn', sv.mainButton === 'stop');
      stopBtn.classList.toggle('settings-secondary-btn', sv.secondaryStop);
    }
    const progressEl = document.getElementById('startup-progress');
    if (progressEl) progressEl.hidden = !sv.progressVisible;
    const startupStatusEl = document.getElementById('startup-status');
    if (startupStatusEl && sv.startupMessage) startupStatusEl.textContent = sv.startupMessage;
    if (selModelEl) selModelEl.textContent = view.selectedSummary;
    if (runModelEl) runModelEl.textContent = sv.runningDetail;
    if (chatStateEl) chatStateEl.textContent = sv.stateWord;
    window.argosSettingsState = {
      ...(window.argosSettingsState || {}),
      assistant: sv,
    };
    publishSettingsData();
  } else {
    if (statusHeading) statusHeading.textContent = view.assistantTitle;
    if (statusHelp) statusHelp.textContent = view.guidance;
    if (selModelEl) selModelEl.textContent = view.selectedSummary;
    if (runModelEl) runModelEl.textContent = view.runningText;
    if (chatStateEl) chatStateEl.textContent = view.chatBadge;
  }
  syncSelectionDialogGuard();
}

let liveRefreshing = false;
let downloadAvailable = false;
let downloadActive = false;
let downloadRefreshing = false;
let lastDownloadPhase = null;
let downloadChoice = null;
let catalogPreview = new Map();
let modelDestination = null;
let modelEncryption = null;
let selectionAvailable = false;
let selectionActive = false;
let selectionTag = null;
const startupSteps = {idle: 0, setup: 0, 'select-storage': 1, 'write-configuration': 1,
  configured: 2,
  'verify-starter': 1, 'verify-model': 2, 'model-service': 3, 'first-reply': 3, gateway: 4,
  reconnecting: 4, ready: 5};
function openConversation(value) {
  const url = new URL(value);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || url.pathname !== '/chat' ||
      url.username || url.password) throw new Error('Invalid chat URL');
  window.location.assign(url.href);
}
async function startupAction(action) {
  const response = await fetch('/api/startup/' + action, {method: 'POST',
    headers: {'X-Argos-Token': token || ''}, cache: 'no-store'});
  if (!response.ok) throw new Error('Startup action unavailable');
  return response.json();
}
async function refreshStartup() {
  if (startupRefreshing) return;
  startupRefreshing = true;
  const reqTime = Date.now();
  const reqId = ++lastStartupReqId;
  try {
    const value = await api('/api/startup');
    if (reqId < lastStartupReqId) return;

    // An older /api/startup response initiated before current Lab recovery evidence must NOT override it
    const isOlderThanLabRecovery = Boolean(labRecoveryTime && reqTime < labRecoveryTime);
    if (isOlderThanLabRecovery) {
      return;
    }

    lastStartupError = false;
    lastStartupStatus = value;
    lastStartupStatusTime = Date.now();
    const arenaBanner = document.getElementById('arena-summary-banner');
    const arenaHeadline = document.getElementById('arena-summary-headline');
    const arenaDetail = document.getElementById('arena-summary-detail');
    if (arenaBanner && !arenaBanner.hidden && arenaHeadline?.textContent === 'Stopped · incomplete' && arenaDetail) {
      const rec = formatRecoveryStatus(lastStartupStatus);
      if (rec) {
        const prefix = arenaDetail.textContent.replace(/\s*(?:Assistant [^.]+\.)?$/, '').trim();
        arenaDetail.textContent = prefix ? `${prefix} ${rec}` : rec;
      }
    }
    managedStartup = value.managed === true;
    document.getElementById('startup-controls').hidden = !managedStartup;
    if (!managedStartup) {
      syncAssistantPanel();
      return;
    }
    document.getElementById('startup-status').textContent = value.message +
      (Number.isFinite(value.elapsed_seconds) ? ` · ${value.elapsed_seconds.toFixed(1)} s since starting` : '');
    document.getElementById('startup-progress').value = startupSteps[value.phase] ?? 0;
    document.getElementById('start-assistant').disabled = !value.can_start;
    document.getElementById('stop-assistant').disabled = !value.can_stop;
    const metrics = value.metrics;
    document.getElementById('startup-metrics').textContent = metrics && value.model_reply_verified ?
      'Warmup reply · ' +
      (Number.isInteger(metrics.raw?.eval_count) && metrics.raw.eval_count > 0 ? `${metrics.raw.eval_count} output tokens · ` : '') +
      `${metrics.backend.mode || 'Placement unknown'} · ` +
      (Number.isFinite(metrics.generation_tokens_per_second) ? `${metrics.generation_tokens_per_second.toFixed(1)} tokens/s` : 'Generation rate unavailable') +
      (Number.isFinite(metrics.time_to_first_token_seconds) ? ` · First token ${metrics.time_to_first_token_seconds.toFixed(2)} s` : '') :
      'The model check runs locally. Optional capabilities have their own setup and tests.';
    syncAssistantPanel();
  } catch (_) {
    if (reqId < lastStartupReqId) return;
    lastStartupStatus = null;
    lastStartupStatusTime = 0;
    lastStartupError = true;
    if (managedStartup) {
      document.getElementById('startup-status').textContent = 'Startup status unavailable. Retry with the current session link.';
      document.getElementById('startup-metrics').textContent = 'Warmup reply unavailable (startup status check failed).';
    }
    syncAssistantPanel();
  } finally {
    startupRefreshing = false;
  }
}
function card(parent, heading, detail) {
  const article = document.createElement('article');
  article.className = 'card';
  const title = document.createElement('h3');
  title.textContent = heading;
  const value = document.createElement('p');
  value.textContent = detail;
  article.append(title, value);
  parent.append(article);
}
function modelCard(parent, rawTag, prefix, detail) {
  const friendly = window.argosWorkspace?.friendlyModel?.(rawTag) || '';
  const heading = friendly || rawTag;
  const article = document.createElement('article');
  article.className = 'card';
  const title = document.createElement('h3');
  title.textContent = heading;
  const tagLine = document.createElement('p');
  tagLine.className = 'model-card-tag';
  tagLine.textContent = prefix ? `${prefix} · ${rawTag}` : rawTag;
  const value = document.createElement('p');
  value.textContent = detail;
  article.append(title, tagLine, value);
  parent.append(article);
}
// Say a list is empty only when it is known to be: an unread list is not an empty one.
function syncEmptyHeading(listEl, emptyId, known) {
  const emptyEl = document.getElementById(emptyId);
  if (emptyEl) emptyEl.hidden = !known || Boolean(listEl && listEl.children.length > 0);
}
const gib = bytes => typeof bytes === 'number' ? `${(bytes / 2 ** 30).toFixed(1)} GiB` : 'Unknown';
const byteSize = bytes => !Number.isFinite(bytes) ? 'Unknown' : bytes >= 2 ** 30 ? `${(bytes / 2 ** 30).toFixed(2)} GiB` :
  bytes >= 2 ** 20 ? `${(bytes / 2 ** 20).toFixed(1)} MiB` : bytes >= 1024 ? `${(bytes / 1024).toFixed(1)} KiB` : `${bytes} bytes`;
const encrypted = value => value === true ? 'Encrypted' : value === false ? 'Unencrypted' : 'Encryption unknown';
async function api(path) {
  const response = await fetch(path, {headers: {'X-Argos-Token': token || ''}, cache: 'no-store'});
  if (!response.ok) {
    let msg = 'Status unavailable';
    try {
      const err = await response.json();
      if (err?.error) msg = err.error;
    } catch (_) {}
    throw new Error(msg);
  }
  return response.json();
}
async function refreshLive() {
  if (liveRefreshing) return;
  liveRefreshing = true;
  const status = document.getElementById('live-status');
  try {
    const live = await api('/api/status');
    const savedDom = captureSettingsDomState(['hardware']);
    const cards = document.getElementById('hardware');
    cards.replaceChildren();
    const hardware = live.hardware;
    const sz = isSettingsView() ? formatSizeGB : gib;
    card(cards, 'Processor', `${hardware.cpu.model || 'Unknown'} · ${hardware.cpu.threads ?? 'Unknown'} threads`);
    const mem = isSettingsView() ? formatMemoryGB : gib;
    card(cards, 'Memory', `${mem(hardware.ram.available_bytes)} available / ${mem(hardware.ram.total_bytes)} total`);
    card(cards, 'Graphics', hardware.gpus === null ? 'Unknown' : hardware.gpus.length === 0 ? 'No GPU detected' :
      hardware.gpus.map(g => `${g.name} · ${mem(g.vram_used_bytes)} used / ${mem(g.vram_total_bytes)} VRAM`).join('; '));
    const storage = live.model_storage;
    card(cards, 'Model storage', storage.state === 'available' ?
      `${storage.path} · ${sz(storage.free_bytes)} free · ${encrypted(storage.encrypted)}` :
      storage.state === 'not-configured' ? (isSettingsView() ? 'Choose model storage under Storage.' : 'Choose model storage in the welcome window.') : 'Selected storage needs attention. No fallback location is used.');
    const persistence = live.persistence;
    card(cards, 'Saved workspace', live.guest_session === true ? 'Guest mode — conversations, settings, downloads and results reset on reboot' : persistence.active === true ? `${encrypted(persistence.encrypted)} persistence active` :
      persistence.active === false ? 'Temporary session — changes may be lost at reboot' : 'Persistence status unknown');
    card(cards, 'Network', live.network.default_route === true ? 'Network connected · Internet access not verified' :
      live.network.default_route === false ? 'Offline · Local chat does not need internet' : 'Network status unknown');
    const ollama = live.ollama;
    card(cards, 'Model service', ollama.reachable ? `Ollama ${ollama.version || '(version unknown)'} reachable` : 'Ollama is not reachable');
    if (isSettingsView()) {
      const loaded = ollama.loaded_models;
      card(cards, 'Models in use', loaded === null ? 'Loaded model status unknown' : loaded.length ? loaded.map(m =>
        `${friendlyTag(m.name) || m.name} · ${m.backend.mode || 'Placement unknown'}`).join('; ') : 'No loaded models reported');
      if (Array.isArray(loaded) && loaded.some(m => friendlyTag(m.name) !== m.name)) {
        const more = document.createElement('details');
        more.className = 'settings-card-more';
        more.dataset.foldKey = 'hw:loaded-tags';
        const sum = document.createElement('summary');
        sum.textContent = 'Full tag';
        const tagP = document.createElement('p');
        tagP.className = 'model-card-tag';
        tagP.textContent = loaded.map(m => m.name).join(', ');
        more.append(sum, tagP);
        cards.lastElementChild.append(more);
      }
    } else {
      card(cards, 'Models in use', ollama.loaded_models === null ? 'Loaded model status unknown' : ollama.loaded_models.length ? ollama.loaded_models.map(m =>
        `${m.name} · ${m.backend.mode || 'Placement unknown'}`).join('; ') : 'No loaded models reported');
    }
    lastLiveStatus = live;
    lastLiveError = false;
    restoreSettingsDomState(savedDom);
    syncAssistantPanel();
    status.textContent = 'Live measurements refreshed. Missing measurements remain unknown.';
  } catch (_) {
    document.getElementById('hardware').replaceChildren();
    lastLiveStatus = null;
    lastLiveError = true;
    syncAssistantPanel();
    status.textContent = 'Live status unavailable. Retry using the current session link.';
  } finally {
    liveRefreshing = false;
  }
}
let modelsRefreshGeneration = 0;
async function refreshModels() {
  const generation = ++modelsRefreshGeneration;
  const status = document.getElementById('models-status');
  const installed = document.getElementById('installed-models');
  const bundled = document.getElementById('bundled-models');
  const jobs = document.getElementById('model-jobs');
  const curatedEl = document.getElementById('model-curated');
  const catalog = document.getElementById('model-catalog');
  const clear = () => {
    installed.replaceChildren(); bundled.replaceChildren(); jobs.replaceChildren();
    if (curatedEl) curatedEl.replaceChildren();
    if (catalog) catalog.replaceChildren();
  };
  try {
    const result = await api('/api/models');
    // Startup and controller polling can overlap. Replace one complete view;
    // an older response must neither append duplicates nor undo newer status.
    if (generation !== modelsRefreshGeneration) return;
    const savedDom = typeof captureSettingsDomState === 'function'
      ? captureSettingsDomState(['bundled-models', 'installed-models', 'model-jobs', 'model-curated', 'model-catalog'])
      : null;
    clear();
    lastModelsError = false;
    lastModelsView = result;
    selectionSourceMap = new Map();
    catalogPreview = new Map(result.catalog.map(model => [model.tag, model]));
    modelDestination = result.storage_path || null;
    modelEncryption = result.storage_encrypted;
    document.getElementById('upgrade-guidance').textContent = result.guidance?.message || 'Save a baseline, then compare the same tests after upgrading.';
    status.textContent = result.storage_state === 'available' ? 'Model storage is available. Installed models and download jobs are listed below.' :
      result.storage_state === 'not-configured' ? (typeof isSettingsView === 'function' && isSettingsView() ? 'Choose model storage under Storage below.' : 'Choose model storage in the welcome window.') :
      'Selected storage or job metadata needs attention. No fallback location is used.';
    if (result.invalid_manifests || result.invalid_jobs || result.truncated) {
      status.textContent += ' Some entries need review or were omitted by the display limit.';
    }
    if (result.bundled?.state === 'available') {
      const bundledTag = result.bundled.models[0].tag;
      selectionSourceMap.set(bundledTag, 'bundled');
      const cardFn = typeof isSettingsView === 'function' && isSettingsView() && typeof settingsModelCard === 'function' ? settingsModelCard : modelCard;
      cardFn(bundled, bundledTag, 'Bundled starter',
        'Stored in the read-only live image. No download needed.' +
        (result.selected_source === 'bundled' ? ' Selected for this session.' : '') +
        ' Startup checks full integrity; this view does not test a reply.');
      if (bundled.lastElementChild?.dataset) bundled.lastElementChild.dataset.itemKey = bundledTag;
      selectionButton(bundled.lastElementChild, bundledTag, result.selected_model, 'bundled');
    } else if (result.bundled?.state === 'needs-attention') {
      card(bundled, 'Bundled starter needs attention',
        'Image model files or read-only access could not be confirmed. Startup must verify the source.');
    }
    const distinctInstalled = (result.installed || []).filter(model => !sameBundledModel(model, result.bundled));
    for (const model of distinctInstalled) {
      selectionSourceMap.set(model.tag, 'managed');
      const cardFn = typeof isSettingsView === 'function' && isSettingsView() && typeof settingsModelCard === 'function' ? settingsModelCard : modelCard;
      cardFn(installed, model.tag, '', `${model.files_present ? 'Model files present' : 'Model files incomplete'} · ` +
        `${model.catalog_manifest_match ? 'Matches catalog manifest' : 'Outside reviewed catalog revision'} · ` +
        'Full artifact checks and current reply test are not performed by this view.');
      if (installed.lastElementChild?.dataset) installed.lastElementChild.dataset.itemKey = model.tag;
      if (model.files_present && model.catalog_manifest_match) selectionButton(installed.lastElementChild, model.tag, result.selected_model, 'managed');
    }
    syncAssistantPanel();
    syncEmptyHeading(installed, 'installed-models-empty', result.installed !== null);
    for (const job of result.jobs || []) {
      const progress = job.progress;
      const inSettings = typeof isSettingsView === 'function' && isSettingsView() && typeof settingsModelCard === 'function';
      if (inSettings) {
        const speed = progress.recent_mib_per_second === null ? 'speed unknown' : `${(progress.recent_mib_per_second * 1.048576).toFixed(1)} MB/s`;
        const eta = progress.eta_seconds === null ? 'time left unknown' : `${Math.ceil(progress.eta_seconds)} s left`;
        settingsModelCard(jobs, job.tag, job.state, `${formatSizeGB(progress.bytes_done)} / ${formatSizeGB(progress.bytes_total)} · ${speed} · ${eta}` +
          (job.previous_reply_verified ? ' · A previous onboarding reply passed; current readiness has not been rechecked.' : ''));
      } else {
        const speed = progress.recent_mib_per_second === null ? 'Speed unknown' : `${progress.recent_mib_per_second.toFixed(1)} MiB/s`;
        const eta = progress.eta_seconds === null ? 'ETA unknown' : `${Math.ceil(progress.eta_seconds)} seconds remaining`;
        modelCard(jobs, job.tag, '', `${job.state} · ${byteSize(progress.bytes_done)} / ${byteSize(progress.bytes_total)} · Last measured: ${speed} · Last estimate: ${eta}` +
          (job.previous_reply_verified ? ' · A previous onboarding reply passed; current readiness has not been rechecked.' : ''));
      }
      if (jobs.lastElementChild?.dataset) jobs.lastElementChild.dataset.itemKey = job.id || job.tag;
      if (downloadAvailable && ['queued', 'paused', 'interrupted', 'failed', 'downloading', 'verifying', 'loading', 'testing', 'publishing'].includes(job.state)) {
        const button = document.createElement('button'); button.type = 'button';
        button.textContent = 'Review retry'; button.disabled = downloadActive;
        button.addEventListener('click', () => { recordDialogTrigger(button, 'model-jobs', job.id || job.tag); reviewDownload({job: job.id}, job.tag); });
        jobs.lastElementChild.append(button);
      }
    }
    syncEmptyHeading(jobs, 'model-jobs-empty', result.jobs !== null);
    for (const model of result.catalog) {
      const isCurated = model.curated === true;
      if (catalog) {
        if (typeof isSettingsView === 'function' && isSettingsView() && typeof renderSettingsDownloadCard === 'function') {
          renderSettingsDownloadCard(catalog, model, result.storage_state);
        } else {
          modelCard(catalog, model.tag, isCurated ? (model.curated_label || model.role) : '',
            `${model.rationale || model.description} · ${model.parameter_label} · ${model.quantization} · ` +
            `${gib(model.total_download_bytes)} download (${model.total_download_bytes.toLocaleString()} bytes) · ${model.license} · ` +
            `${model.context_tokens.toLocaleString()} context · CPU: ${model.cpu_fit.status} · GPU: ${model.gpu_fit.status} (estimates)`);
          if (catalog.lastElementChild?.dataset) catalog.lastElementChild.dataset.itemKey = model.tag;
          if (downloadAvailable && model.downloadable !== false) {
            const button = document.createElement('button'); button.type = 'button';
            button.textContent = result.storage_state === 'available' ? 'Review download' : 'Choose storage & download';
            button.disabled = downloadActive || selectionActive;
            button.addEventListener('click', () => { recordDialogTrigger(button, 'model-catalog', model.tag); reviewDownload({tag: model.tag}, model.tag); });
            catalog.lastElementChild.append(button);
          }
        }
      }
      if (curatedEl && isCurated && model.downloadable !== false) {
        if (typeof isSettingsView === 'function' && isSettingsView() && typeof renderSettingsDownloadCard === 'function') {
          renderSettingsDownloadCard(curatedEl, model, result.storage_state);
        } else {
          modelCard(curatedEl, model.tag, model.curated_label || model.role,
            `${model.rationale || model.description} · ${model.parameter_label} · ${model.quantization} · ` +
            `${gib(model.total_download_bytes)} download (${model.total_download_bytes.toLocaleString()} bytes) · ${model.license} · ` +
            `${model.context_tokens.toLocaleString()} context · CPU: ${model.cpu_fit.status} · GPU: ${model.gpu_fit.status} (estimates)`);
          if (curatedEl.lastElementChild?.dataset) curatedEl.lastElementChild.dataset.itemKey = model.tag;
          if (downloadAvailable) {
            const button = document.createElement('button'); button.type = 'button';
            button.textContent = result.storage_state === 'available' ? 'Review download' : 'Choose storage & download';
            button.disabled = downloadActive || selectionActive;
            button.addEventListener('click', () => { recordDialogTrigger(button, 'model-curated', model.tag); reviewDownload({tag: model.tag}, model.tag); });
            curatedEl.lastElementChild.append(button);
          }
        }
      }
    }
    if (typeof restoreSettingsDomState === 'function') restoreSettingsDomState(savedDom);
    if (typeof publishSettingsData === 'function') publishSettingsData();
  } catch (_) {
    if (generation !== modelsRefreshGeneration) return;
    const savedDom = typeof captureSettingsDomState === 'function'
      ? captureSettingsDomState(['bundled-models', 'installed-models', 'model-jobs', 'model-curated', 'model-catalog'])
      : null;
    clear();
    syncEmptyHeading(installed, 'installed-models-empty', false);
    syncEmptyHeading(jobs, 'model-jobs-empty', false);
    lastModelsView = null;
    lastModelsError = true;
    selectionSourceMap = new Map();
    catalogPreview = new Map();
    status.textContent = 'Model inventory unavailable. Refresh status to retry.';
    syncAssistantPanel();
    if (typeof publishSettingsData === 'function') publishSettingsData();
  }
}
async function refresh() {
  if (busy) return;
  busy = true;
  const status = document.getElementById('status');
  const button = document.getElementById('refresh');
  button.disabled = true;
  status.textContent = 'Checking capability inventory…';
  try {
    const result = await api('/api/capabilities');
    const savedDom = captureSettingsDomState(['capabilities']);
    const cards = document.getElementById('capabilities');
    cards.replaceChildren();
    for (const item of result.capabilities) {
      const card = document.createElement('article');
      card.className = 'card';
      card.dataset.itemKey = item.capability;
      const heading = document.createElement('h3');
      heading.textContent = labels[item.capability] || item.capability;
      const state = document.createElement('span');
      state.className = 'state';
      state.textContent = states[item.state] || 'Status unavailable';
      card.append(heading, state);
      for (const requirement of [nextSteps[item.capability] || 'Review setup requirements.']) {
        const reason = document.createElement('p');
        reason.textContent = requirement;
        card.append(reason);
      }
      cards.append(card);
    }
    lastCapabilitiesView = result;
    lastCapabilitiesError = false;
    if (typeof restoreSettingsDomState === 'function') restoreSettingsDomState(savedDom);
    if (typeof publishSettingsData === 'function') publishSettingsData();
    status.textContent = 'Inventory checked. Functional readiness tests are still pending.';
  } catch (_) {
    document.getElementById('capabilities').replaceChildren();
    lastCapabilitiesView = null;
    lastCapabilitiesError = true;
    publishSettingsData();
    status.textContent = 'Status unavailable. Reopen the dashboard using its current session link, then retry.';
  } finally {
    await refreshLive();
    await refreshModelControls();
    await refreshModels();
    await refreshBenchmarks();
    await refreshLab();
    await refreshStorage();
    busy = false;
    button.disabled = false;
  }
}
async function openChat() {
  try {
    const result = await api('/api/assistant/chat');
    openConversation(result.url);
  } catch (_) {
    document.getElementById('assistant-help').textContent = 'Chat is not ready. Refresh status and retry.';
  }
}
document.getElementById('chat-fallback').addEventListener('click', openChat);
document.getElementById('settings-change-model')?.addEventListener('click', event => {
  if (!settingsSwitchTargets.length) return;
  const select = document.getElementById('settings-switch-target');
  const pickedTag = settingsSwitchTargets.length === 1
    ? settingsSwitchTargets[0].tag
    : (select?.value || settingsSwitchTargets[0].tag);
  const target = settingsSwitchTargets.find(t => t.tag === pickedTag) || settingsSwitchTargets[0];
  recordDialogTrigger(event.currentTarget, 'settings-models-actions', target.tag);
  const unavailable = lastModelsError || !lastModelsView || lastModelsView.storage_state === 'needs-attention';
  const freshTag = !unavailable && typeof lastModelsView?.selected_model === 'string' && lastModelsView.selected_model.trim()
    ? lastModelsView.selected_model : null;
  const freshSource = freshTag ? (lastModelsView?.selected_source || null) : null;
  openSelectionReview({
    currentTag: freshTag,
    currentSource: freshSource,
    currentUnavailable: unavailable,
    proposedTag: target.tag,
    proposedSource: target.source,
    isRestore: false,
  });
});
document.getElementById('settings-get-model')?.addEventListener('click', () => {
  const outer = document.getElementById('settings-models-section');
  const curated = document.getElementById('settings-curated-details');
  if (outer) outer.open = true;
  if (curated) {
    curated.open = true;
    curated.scrollIntoView({behavior: 'smooth', block: 'start'});
    const focusEl = curated.querySelector('#model-curated button:not(:disabled)') || curated.querySelector('summary');
    if (focusEl) focusEl.focus({preventScroll: true});
  }
});
document.getElementById('refresh').addEventListener('click', refresh);
for (const action of ['start', 'stop']) document.getElementById(action + '-assistant').addEventListener('click', async () => {
  try { await startupAction(action); await refreshStartup(); }
  catch (_) { document.getElementById('startup-status').textContent = 'Assistant action unavailable. Refresh and retry.'; }
});
refreshStartup();
setInterval(async () => {
  if (managedStartup) { await refreshStartup(); await refreshLive(); }
}, 3000);
const selectedRuns = new Set();
let comparedRuns = [];
let labRefreshing = false;
const labPhases = {idle: 'Ready to measure your model.', pausing: 'Pausing chat and releasing its resources…',
  'model-service': 'Starting the isolated local test service…', speed: 'Measuring model speed…',
  debrief: 'Argos is reflecting on the measured results…', task: 'Reading your document…', ability: 'Testing ability with fixed scored tasks…', documents: 'Reading short documents and answering from them…', cancelling: 'Cancelling; waiting for the current request and cleanup…',
  completed: 'Saved. It is in the list of saved tests above.', cancelled: 'Test cancelled. Any completed results remain saved.',
  failed: 'Test could not finish. Any completed results remain saved. Check model setup before retrying.'};
const labFailureMessages = {
  'model-service-unreachable': 'The local model service stopped responding during the trial.',
  'model-unavailable': 'The selected model became unavailable during the trial.',
  'model-response-interrupted': 'The model response ended before the trial could finish.',
  'model-service-error': 'The local model service returned an error during the trial.',
  'timed-out': 'The trial exceeded its response time limit.',
  'system-io-error': 'A local system or storage error interrupted the trial.',
  'invalid-result': 'The trial returned data that could not be scored.',
  'trial-error': 'An unexpected error interrupted the trial.'
};
function labFailureMessage(kind) { return labFailureMessages[kind] || ''; }
let arenaRunId = null;
let arenaCursor = 0;
let arenaPolling = false;
let arenaTimer = null;
let arenaReceipts = [];
let arenaCurrentAnswer = '';
let arenaCurrentItemId = null;
let retainedBaselineDocRunId = sessionStorage.getItem('argos_baseline_doc_run_id') || null;
let autoComparedCandidateId = null;

const outcomeMeta = {
  pass: {label: 'Pass', cls: 'outcome-pass', reason: 'Criteria verified', plain: 'correct.'},
  wrong_answer: {label: 'Wrong Answer', cls: 'outcome-wrong', reason: 'Answer did not match expected criteria',
    plain: 'wrong. The answer didn’t match what the passage supports.'},
  format_error: {label: 'Format Error', cls: 'outcome-format', reason: 'Did not follow required format or closed JSON schema',
    plain: 'not scorable. It didn’t use the required answer format, so it counts as a miss.'},
  unscored: {label: 'Not scored', cls: 'outcome-unscored', reason: 'Summary saved for owner review',
    plain: 'a summary saved for you to read. This older suite version did not score summaries.'}
};

function renderReceiptItem(receipt) {
  const meta = outcomeMeta[receipt.outcome] || outcomeMeta.unscored;
  const row = document.createElement('div');
  row.className = 'arena-receipt-row';

  const head = document.createElement('div');
  head.className = 'arena-receipt-head';

  const badge = document.createElement('span');
  badge.className = `arena-badge-outcome ${meta.cls}`;
  badge.textContent = meta.label;

  const tag = document.createElement('span');
  tag.className = 'arena-tag';
  tag.textContent = `${receipt.item_id || 'item'} · ${receipt.category || ''}`;

  const latency = document.createElement('span');
  latency.className = 'arena-receipt-meta';
  if (Number.isFinite(receipt.latency_seconds)) {
    latency.textContent = `${receipt.latency_seconds.toFixed(2)}s`;
  }

  head.append(badge, tag, latency);

  const reason = document.createElement('div');
  reason.className = 'arena-receipt-reason';
  if (receipt.outcome === 'wrong_answer') {
    reason.textContent = 'Miss: answer did not match expected criteria.';
  } else if (receipt.outcome === 'format_error') {
    reason.textContent = receipt.display_reason || 'Miss: response failed format contract or closed JSON schema.';
  } else {
    reason.textContent = meta.reason;
  }

  row.append(head, reason);

  if (receipt.output) {
    const out = document.createElement('div');
    out.className = 'arena-receipt-output';
    out.textContent = receipt.output;
    row.append(out);
  }
  return row;
}

function updateArenaHUD(arena, phase, model, elapsed, active) {
  const badge = document.getElementById('arena-phase-badge');
  if (badge) {
    if (phase === 'cancelled') {
      badge.textContent = 'STOPPED · INCOMPLETE';
      badge.className = 'arena-badge phase-cancelled incomplete';
    } else if (phase === 'failed') {
      badge.textContent = 'FAILED · INCOMPLETE';
      badge.className = 'arena-badge phase-failed incomplete';
    } else {
      badge.textContent = labPhases[phase] ? phase.toUpperCase() : 'IDLE';
      badge.className = `arena-badge phase-${phase}`;
    }
    badge.classList.toggle('running', active === true);
  }
  const m = document.getElementById('arena-model');
  if (m) {
    const isFixture = (model || '').startsWith('fixture:');
    m.textContent = (model || 'Configured model') + (isFixture ? ' (simulated fixture)' : '');
  }
  const el = document.getElementById('arena-elapsed');
  if (el) el.textContent = Number.isFinite(elapsed) ? `${Math.round(elapsed)} s` : '0 s';

  const total = (arena && arena.total) ? arena.total : 0;
  const completed = (arena && arena.completed) ? arena.completed : 0;
  setArenaProgress(completed, total);
  const status = document.getElementById('watch-status');
  if (status) status.textContent = watchStatus[phase] || 'Getting ready…';
  const recEl = document.getElementById('arena-recipe');
  if (recEl) {
    const curRec = arena?.recipe;
    if (curRec && curRec.preset !== 'standard') {
      recEl.textContent = curRec.preset === 'concise' ? 'Strict format instructions' : curRec.preset;
    } else {
      recEl.textContent = 'Standard';
    }
  }
}

const watchStatus = {pausing: 'Pausing chat so your AI can focus on the test…',
  'model-service': 'Starting the private test service…', speed: 'First, a quick speed check. Reading starts next.',
  documents: 'Reading passages and answering questions. Fixed rules score each answer as it finishes.',
  ability: 'Answering fixed exercises. Fixed rules score each answer as it finishes.',
  debrief: 'Scoring is finished. Your AI is writing its opinion of the results (not scored)…',
  cancelling: 'Stopping after the current answer…', completed: 'Finished. The result is in the list of saved tests above.',
  cancelled: 'Stopped. Answers scored so far are kept, but an incomplete run cannot qualify.',
  failed: 'The test could not finish. Answers scored so far are kept; check model setup before retrying.'};

function setArenaProgress(completed, total) {
  const bar = document.getElementById('arena-progress-bar');
  if (bar) { bar.max = Math.max(1, total); bar.value = Math.min(completed, Math.max(1, total)); }
  const label = document.getElementById('arena-progress-label');
  if (label) label.textContent = total ? `${completed} of ${total} responses done` : 'Starting…';
}

function updateArenaTally(receipts) {
  const count = outcome => receipts.filter(r => r.outcome === outcome).length;
  const correct = receipts.filter(r => r.score === 1).length;
  const wrong = count('wrong_answer'), format = count('format_error');
  const summaries = receipts.filter(r => r.category === 'summary').length;
  const set = (id, value, text, alwaysShown) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = text;
    el.hidden = !alwaysShown && value === 0;
  };
  set('arena-tally-passed', correct, `${correct} correct` + (wrong ? ` · ${wrong} wrong` : ''), true);
  set('arena-tally-format-errors', format, `${format} wrong format`);
  set('arena-tally-summaries', summaries, `${summaries} ${summaries === 1 ? 'summary' : 'summaries'} scored`);
}

const challengeKinds = {answer: 'Find the fact', quote: 'Answer with a supporting quote', not_stated: 'Notice what’s missing',
  summary: 'Summary format & key facts'};

function extractPassage(promptText) {
  const match = (promptText || '').match(/PASSAGE:\s*([\s\S]+?)(?=\n\s*(?:QUESTION:|Respond|Summarize)|$)/i);
  return match ? match[1].trim() : '';
}

let passageRevealed = false;
function hidePassage() {
  const passage = document.getElementById('arena-current-passage');
  if (passage) { passage.dataset.text = ''; passage.textContent = ''; }
  const details = document.getElementById('arena-source-details');
  if (details) details.hidden = true;
  // Without a passage the challenge takes the full card width instead of the passage column.
  document.getElementById('arena-live-card')?.classList.add('no-passage');
}
function showChallenge(item) {
  const details = document.getElementById('arena-source-details');
  if (details) details.hidden = false;
  document.getElementById('arena-live-card')?.classList.remove('no-passage');
  const id = document.getElementById('arena-current-id');
  if (id) id.textContent = item.item_id || 'active';
  const kind = document.getElementById('arena-current-category');
  if (kind) kind.textContent = challengeKinds[item.category] || item.category || '';
  const prompt = document.getElementById('arena-current-prompt');
  if (prompt) prompt.textContent = item.prompt || 'Running challenge…';
  const question = document.getElementById('arena-current-question');
  if (question) question.textContent = extractQuestion(item.prompt, item.category);
  const passage = document.getElementById('arena-current-passage');
  const text = extractPassage(item.prompt);
  if (passage && passage.dataset.text !== text) {
    passage.dataset.text = text;
    passage.textContent = text || 'This challenge has no separate passage. The full prompt is below.';
  }
  // Wide screens show the passage beside the question; phones keep it one tap away.
  if (details && text && !passageRevealed) {
    passageRevealed = true;
    if (window.matchMedia('(min-width: 900px)').matches) details.open = true;
  }
}

function markQuotedSentence(raw) {
  // Highlight only an exact quotation the model actually returned.
  const passage = document.getElementById('arena-current-passage');
  const text = passage?.dataset.text;
  if (!passage || !text) return;
  let quote = '';
  const match = (raw || '').match(/"quote"\s*:\s*"((?:\\.|[^"\\])*)"/);
  if (match) { try { quote = JSON.parse('"' + match[1] + '"').trim(); } catch (_) {} }
  const at = quote.length >= 8 ? text.indexOf(quote) : -1;
  if (at < 0) {
    if (passage.querySelector('mark')) passage.textContent = text;
    return;
  }
  const mark = document.createElement('mark');
  mark.textContent = quote;
  mark.title = 'The sentence your AI quoted';
  passage.replaceChildren(text.slice(0, at), mark, text.slice(at + quote.length));
}

function updateArenaReceipts(receipts) {
  const list = document.getElementById('arena-receipts-list');
  if (!list) return;
  list.replaceChildren();
  for (const r of receipts) {
    list.appendChild(renderReceiptItem(r));
  }
  const tally = document.getElementById('arena-receipts-tally');
  if (tally) tally.textContent = `${receipts.length} done`;
  updateArenaTally(receipts);
  updateLatestChallenge(receipts.at(-1));
}

function updateLatestChallenge(receipt) {
  const label = document.getElementById('arena-latest-result');
  if (!label) return;
  label.hidden = !receipt;
  if (!receipt) return;
  const meta = outcomeMeta[receipt.outcome] || outcomeMeta.unscored;
  label.className = 'latest-challenge-result ' + meta.cls;
  label.textContent = `Last answer (${challengeKinds[receipt.category] || receipt.item_id || 'challenge'}): ${meta.plain}`;
}

function extractQuestion(promptText, category) {
  if (!promptText) return 'Waiting for challenge…';
  const qMatch = promptText.match(/QUESTION:\s*([\s\S]+?)(?=\n\s*(?:Respond|PASSAGE|\{)|$)/i);
  if (qMatch) return qMatch[1].trim();
  if (category === 'summary' || promptText.includes('Summarize')) return 'Summarize this passage in two sentences.';
  if (promptText.startsWith('Measuring')) return promptText;
  return promptText.slice(0, 160);
}

function arenaAnswerPreview(raw) {
  // A reading challenge streams a JSON envelope. Present only text actually
  // received; the original output remains visible and goes unchanged to scoring.
  if (!raw.trimStart().startsWith('{')) return raw;
  try {
    const value = JSON.parse(raw);
    const answer = typeof value.answer === 'string' ? value.answer : null;
    const quote = typeof value.quote === 'string' ? value.quote : null;
    if (value.status === 'not_stated' && !answer) return 'Not stated in the passage.';
    if (answer !== null) return answer + (quote ? '\n\nSupporting quote:\n“' + quote + '”' : '');
    if (value.status === 'not_stated') return 'Not stated in the passage.';
    return raw;
  } catch (_) {
    // The expected envelope has started but no answer text has arrived yet.
    if (/^\s*\{\s*"status"\s*:\s*"not_stated"/.test(raw) && !/"answer"\s*:\s*"[^"]/.test(raw)) return 'Not stated in the passage.';
    // Decode an already received answer prefix, including JSON escapes. An
    // incomplete escape waits for the next delta instead of inventing text.
    const match = raw.match(/"answer"\s*:\s*"((?:\\.|[^"\\])*)/);
    if (match) {
      try { return JSON.parse('"' + match[1] + '"') || 'Waiting for answer text…'; }
      catch (_) { return 'Receiving answer text…'; }
    }
    if (/^\s*\{\s*"status"/.test(raw)) return 'Receiving answer text…';
    return raw;
  }
}

function presentArenaAnswer(raw) {
  const stream = document.getElementById('arena-current-stream');
  if (stream) stream.textContent = arenaAnswerPreview(raw);
  const original = document.getElementById('arena-current-raw');
  if (original) original.textContent = raw;
  markQuotedSentence(raw);
}

function renderArenaState(arena, active, phase, model, elapsed) {
  const arenaEl = document.getElementById('arena');
  if (!arenaEl) return;
  arenaEl.hidden = false;
  updateArenaHUD(arena, phase, model, elapsed, active);

  const livePrompt = document.getElementById('arena-current-prompt');
  const liveQuestion = document.getElementById('arena-current-question');
  const liveStream = document.getElementById('arena-current-stream');
  const streamInd = document.getElementById('arena-stream-indicator');
  const liveId = document.getElementById('arena-current-id');
  const liveCat = document.getElementById('arena-current-category');

  if (phase === 'speed') {
    // No passage belongs to the speed check; never leave the previous run's passage beside it.
    hidePassage();
    if (liveId) liveId.textContent = 'speed check';
    if (liveCat) liveCat.textContent = 'Speed · timed, not scored for correctness';
    if (livePrompt) livePrompt.textContent = 'Measuring short-prompt generation speed, prompt processing, and first-token latency with fixed prompts.';
    if (liveQuestion) liveQuestion.textContent = 'How quickly does your AI start and finish an answer?';
    if (liveStream) liveStream.textContent = 'Timing a few fixed prompts…';
    if (streamInd) streamInd.hidden = true;
  } else if (arena && arena.current_item) {
    showChallenge(arena.current_item);
    // Live events own the answer for the item they started; a polled snapshot only fills
    // in an item the events have not reached, so received text is never appended twice.
    const sameItem = arena.current_item.item_id === arenaCurrentItemId && arenaCurrentAnswer;
    if (arena.current_item.answer && !sameItem) {
      arenaCurrentItemId = arena.current_item.item_id;
      presentArenaAnswer(arena.current_item.answer);
      arenaCurrentAnswer = arena.current_item.answer;
    }
    if (streamInd) streamInd.hidden = !active;
  } else {
    // Before the first challenge (pausing chat, starting the service) there is no passage yet.
    hidePassage();
    if (liveQuestion && !active) liveQuestion.textContent = 'Waiting for challenge…';
    if (streamInd) streamInd.hidden = true;
  }

  // Clear working/generating indicators when cancelled, failed or inactive
  if (!active && (phase === 'cancelled' || phase === 'failed')) {
    if (streamInd) streamInd.hidden = true;
    if (liveStream) {
      if (!liveStream.textContent || liveStream.textContent === 'Generating response…' || liveStream.textContent === 'Awaiting model response…') {
        liveStream.textContent = phase === 'cancelled' ?
          '(Trial stopped before response was generated)' :
          '(Trial failed before response was generated)';
      } else if (phase === 'cancelled' && !liveStream.textContent.includes('[Stopped · incomplete]')) {
        liveStream.textContent += '\n[Stopped · incomplete]';
      }
    }
  }

  if (arena && Array.isArray(arena.receipts)) {
    arenaReceipts = arena.receipts;
    updateArenaReceipts(arenaReceipts);
  }

  const banner = document.getElementById('arena-summary-banner');
  const headline = document.getElementById('arena-summary-headline');
  const detail = document.getElementById('arena-summary-detail');
  const nextActionBtn = document.getElementById('arena-next-action');

  if (banner && headline && detail) {
    const secActionBtn = document.getElementById('arena-secondary-action');
    if (phase === 'completed') {
      banner.hidden = false;
      if (secActionBtn) secActionBtn.hidden = true;
      const arenaDocRunId = (arena && Array.isArray(arena.runs) && arena.runs.length) ? arena.runs[arena.runs.length - 1] : null;
      if (arenaDocRunId && arenaDocRunId === autoComparedCandidateId) {
        headline.textContent = 'Experiment finished · before and after are ready';
        if (detail) detail.textContent = `Paired with retained baseline (${(retainedBaselineDocRunId || '').slice(0, 8)}…) on identical hardware. One action recommended below.`;
        if (nextActionBtn) {
          nextActionBtn.hidden = false;
          nextActionBtn.textContent = 'See before and after ↓';
          nextActionBtn.onclick = () => focusSection('auto-comparison');
        }
      } else if (retainedBaselineDocRunId && arenaDocRunId && arenaDocRunId !== retainedBaselineDocRunId) {
        headline.textContent = 'Experiment finished · comparing with your earlier result…';
        if (detail) detail.textContent = `Evaluating candidate against retained baseline (${(retainedBaselineDocRunId || '').slice(0, 8)}…) on identical hardware…`;
        if (nextActionBtn) nextActionBtn.hidden = true;
      } else {
        if (!retainedBaselineDocRunId && arenaDocRunId && (!arena.recipe || arena.recipe.preset === 'standard')) {
          retainedBaselineDocRunId = arenaDocRunId;
          try { sessionStorage.setItem('argos_baseline_doc_run_id', arenaDocRunId); } catch (_) {}
        }
        if (nextActionBtn) {
          nextActionBtn.hidden = false;
          nextActionBtn.textContent = 'See the saved result ↑';
          nextActionBtn.onclick = () => focusSection('benchmarks-status');
        }
        headline.textContent = 'Finished and saved';
        const scored = (arena?.receipts || []).filter(r => r.outcome !== 'unscored').length;
        detail.textContent = scored ?
          `${arena?.correct || 0} of ${scored} scored questions correct · ${arena?.format_errors || 0} in the wrong format. Saved for ${model || 'this model'}.` :
          `Results saved for ${model || 'this model'}.`;
      }
    } else if (phase === 'cancelled') {
      banner.hidden = false;
      if (nextActionBtn) {
        nextActionBtn.hidden = false;
        nextActionBtn.textContent = 'Run it again with the same settings';
        nextActionBtn.onclick = async () => {
          try {
            await post('/api/lab/start-documents', arena?.recipe?.preset && arena.recipe.preset !== 'standard' ? {recipe: arena.recipe.preset} : {});
            await refreshLab();
          } catch (err) {
            headline.textContent = 'Retry rejected';
            detail.textContent = err.message || 'Trial action rejected.';
          }
        };
      }
      if (secActionBtn) {
        secActionBtn.hidden = !(arena?.recipe?.preset && arena.recipe.preset !== 'standard');
        secActionBtn.textContent = 'Restore standard instructions';
        secActionBtn.onclick = async () => {
          try {
            await restoreLabRecipe();
          } catch (err) {
            headline.textContent = 'Restore rejected';
            detail.textContent = err.message || 'Restore rejected.';
          }
        };
      }
      headline.textContent = 'Stopped · incomplete';
      if (arena?.recovery) {
        lastLabRecovery = arena.recovery;
        labRecoveryTime = Math.max(labRecoveryTime, Date.now());
      }
      const recoveryText = formatRecoveryStatus(arena?.recovery || lastLabRecovery);
      const recoverySuffix = recoveryText ? ` ${recoveryText}` : '';
      detail.textContent = `${arena?.completed || 0} of ${arena?.total || 0} challenges evaluated (incomplete). Partial results are preserved but do not qualify.${recoverySuffix}`;
    } else if (phase === 'failed') {
      banner.hidden = false;
      if (nextActionBtn) {
        nextActionBtn.hidden = false;
        nextActionBtn.textContent = 'Run it again with the same settings';
        nextActionBtn.onclick = async () => {
          try {
            await post('/api/lab/start-documents', arena?.recipe?.preset && arena.recipe.preset !== 'standard' ? {recipe: arena.recipe.preset} : {});
            await refreshLab();
          } catch (err) {
            headline.textContent = 'Retry rejected';
            detail.textContent = err.message || 'Trial action rejected.';
          }
        };
      }
      if (secActionBtn) {
        secActionBtn.hidden = !(arena?.recipe?.preset && arena.recipe.preset !== 'standard');
        secActionBtn.textContent = 'Restore standard instructions';
        secActionBtn.onclick = async () => {
          try {
            await restoreLabRecipe();
          } catch (err) {
            headline.textContent = 'Restore rejected';
            detail.textContent = err.message || 'Restore rejected.';
          }
        };
      }
      headline.textContent = 'Trial failed · incomplete';
      detail.textContent = [labFailureMessage(arena?.failure_kind), 'Check model setup and compute resources before retrying. Partial results do not qualify.'].filter(Boolean).join(' ');
    } else {
      banner.hidden = true;
      if (nextActionBtn) nextActionBtn.hidden = true;
      if (secActionBtn) secActionBtn.hidden = true;
    }
  }
}

function applyArenaEvent(ev) {
  if (ev.type === 'phase') {
    const badge = document.getElementById('arena-phase-badge');
    if (badge) {
      if (ev.phase === 'cancelled') {
        badge.textContent = 'STOPPED · INCOMPLETE';
        badge.className = 'arena-badge phase-cancelled incomplete';
        const headline = document.getElementById('arena-summary-headline');
        if (headline) headline.textContent = 'Stopped · incomplete';
      } else if (ev.phase === 'failed') {
        badge.textContent = 'FAILED · INCOMPLETE';
        badge.className = 'arena-badge phase-failed incomplete';
        const headline = document.getElementById('arena-summary-headline');
        if (headline) headline.textContent = 'Trial failed · incomplete';
      } else {
        badge.textContent = ev.phase.toUpperCase();
        badge.className = `arena-badge phase-${ev.phase}`;
      }
    }
    const status = document.getElementById('watch-status');
    if (status && watchStatus[ev.phase]) status.textContent = watchStatus[ev.phase];
    if (Number.isFinite(ev.elapsed_seconds)) {
      const el = document.getElementById('arena-elapsed');
      if (el) el.textContent = `${Math.round(ev.elapsed_seconds)} s`;
    }
  } else if (ev.type === 'item-start') {
    showChallenge(ev);
    arenaCurrentItemId = ev.item_id;
    arenaCurrentAnswer = '';
    const raw = document.getElementById('arena-current-raw');
    if (raw) raw.textContent = '';
    const liveStream = document.getElementById('arena-current-stream');
    if (liveStream) liveStream.textContent = 'Generating response…';
    const streamInd = document.getElementById('arena-stream-indicator');
    if (streamInd) streamInd.hidden = false;
    if (Number.isFinite(ev.completed) && Number.isFinite(ev.total)) setArenaProgress(ev.completed, ev.total);
  } else if (ev.type === 'answer-delta') {
    const delta = ev.delta || '';
    const MAX_BROWSER_STREAM = 8192;
    if (arenaCurrentAnswer.length < MAX_BROWSER_STREAM) {
      const remaining = MAX_BROWSER_STREAM - arenaCurrentAnswer.length;
      arenaCurrentAnswer += delta.slice(0, remaining);
      if (arenaCurrentAnswer.length >= MAX_BROWSER_STREAM && !arenaCurrentAnswer.endsWith('\n[truncated]')) {
        arenaCurrentAnswer += '\n[truncated]';
      }
    }
    const stream = document.getElementById('arena-current-stream');
    if (stream) {
      presentArenaAnswer(arenaCurrentAnswer);
      stream.scrollTop = stream.scrollHeight;
    }
  } else if (ev.type === 'item-scored') {
    if (ev.receipt) {
      arenaReceipts.push(ev.receipt);
      updateLatestChallenge(ev.receipt);
      const MAX_BROWSER_RECEIPTS = 100;
      if (arenaReceipts.length > MAX_BROWSER_RECEIPTS) {
        arenaReceipts.shift();
      }
      const list = document.getElementById('arena-receipts-list');
      if (list) {
        list.appendChild(renderReceiptItem(ev.receipt));
        while (list.children.length > MAX_BROWSER_RECEIPTS) {
          list.removeChild(list.firstChild);
        }
        list.scrollTop = list.scrollHeight;
      }
      const tally = document.getElementById('arena-receipts-tally');
      if (tally) tally.textContent = `${arenaReceipts.length} done`;
      updateArenaTally(arenaReceipts);
      if (Number.isFinite(ev.completed) && Number.isFinite(ev.total)) setArenaProgress(ev.completed, ev.total);
    }
  } else if (ev.type === 'final') {
    const streamInd = document.getElementById('arena-stream-indicator');
    if (streamInd) streamInd.hidden = true;
    const liveStream = document.getElementById('arena-current-stream');
    if (liveStream) {
      if (!liveStream.textContent || liveStream.textContent === 'Generating response…' || liveStream.textContent === 'Awaiting model response…') {
        liveStream.textContent = ev.outcome === 'cancelled' ?
          '(Trial stopped before response was generated)' :
          ev.outcome === 'failed' ?
          '(Trial failed before response was generated)' :
          liveStream.textContent;
      } else if (ev.outcome === 'cancelled' && !liveStream.textContent.includes('[Stopped · incomplete]')) {
        liveStream.textContent += '\n[Stopped · incomplete]';
      }
    }
    const badge = document.getElementById('arena-phase-badge');
    if (badge) {
      if (ev.outcome === 'cancelled') {
        badge.textContent = 'STOPPED · INCOMPLETE';
        badge.className = 'arena-badge phase-cancelled incomplete';
      } else if (ev.outcome === 'failed') {
        badge.textContent = 'FAILED · INCOMPLETE';
        badge.className = 'arena-badge phase-failed incomplete';
      }
      badge.classList.remove('running');
    }
    const banner = document.getElementById('arena-summary-banner');
    if (banner) {
      banner.hidden = false;
      const headline = document.getElementById('arena-summary-headline');
      const detail = document.getElementById('arena-summary-detail');
      const nextActionBtn = document.getElementById('arena-next-action');
      const secActionBtn = document.getElementById('arena-secondary-action');
      if (ev.outcome === 'completed') {
        if (secActionBtn) secActionBtn.hidden = true;
        const savedDocRunId = (Array.isArray(ev.runs) && ev.runs.length) ? ev.runs[ev.runs.length - 1] : null;
        if (savedDocRunId && savedDocRunId === autoComparedCandidateId) {
          if (headline) headline.textContent = 'Experiment finished · before and after are ready';
          if (detail) detail.textContent = `Paired with retained baseline (${(retainedBaselineDocRunId || '').slice(0, 8)}…) on identical hardware. One action recommended below.`;
          if (nextActionBtn) {
            nextActionBtn.hidden = false;
            nextActionBtn.textContent = 'See before and after ↓';
            nextActionBtn.onclick = () => focusSection('auto-comparison');
          }
        } else if (retainedBaselineDocRunId && savedDocRunId && savedDocRunId !== retainedBaselineDocRunId) {
          if (headline) headline.textContent = 'Experiment finished · comparing with your earlier result…';
          if (detail) detail.textContent = `Evaluating candidate against retained baseline (${(retainedBaselineDocRunId || '').slice(0, 8)}…) on identical hardware…`;
          if (nextActionBtn) nextActionBtn.hidden = true;
        } else {
          if (!retainedBaselineDocRunId && savedDocRunId && (!ev.recipe || ev.recipe.preset === 'standard')) {
            retainedBaselineDocRunId = savedDocRunId;
            try { sessionStorage.setItem('argos_baseline_doc_run_id', savedDocRunId); } catch (_) {}
          }
          if (nextActionBtn) {
            nextActionBtn.hidden = false;
            nextActionBtn.textContent = 'See the saved result ↑';
            nextActionBtn.onclick = () => focusSection('benchmarks-status');
          }
          if (headline) headline.textContent = 'Finished and saved';
          const scored = arenaReceipts.filter(r => r.outcome !== 'unscored').length;
          if (detail) detail.textContent = scored ?
            `${ev.correct || 0} of ${scored} scored questions correct · ${ev.format_errors || 0} in the wrong format. Saved for ${ev.model || 'this model'}.` :
            `Results saved for ${ev.model || 'this model'}.`;
        }
      } else if (ev.outcome === 'cancelled') {
        if (nextActionBtn) {
          nextActionBtn.hidden = false;
          nextActionBtn.textContent = 'Run it again with the same settings';
          nextActionBtn.onclick = async () => {
            try {
              await post('/api/lab/start-documents', ev.recipe?.preset && ev.recipe.preset !== 'standard' ? {recipe: ev.recipe.preset} : {});
              await refreshLab();
            } catch (err) {
              if (headline) headline.textContent = 'Retry rejected';
              if (detail) detail.textContent = err.message || 'Trial action rejected.';
            }
          };
        }
        if (secActionBtn) {
          secActionBtn.hidden = !(ev.recipe?.preset && ev.recipe.preset !== 'standard');
          secActionBtn.textContent = 'Restore standard instructions';
          secActionBtn.onclick = async () => {
            try {
              await restoreLabRecipe();
            } catch (err) {
              if (headline) headline.textContent = 'Restore rejected';
              if (detail) detail.textContent = err.message || 'Restore rejected.';
            }
          };
        }
        if (headline) headline.textContent = 'Stopped · incomplete';
        if (ev.recovery) {
          lastLabRecovery = ev.recovery;
          labRecoveryTime = Math.max(labRecoveryTime, Date.now());
        }
        const recoveryText = formatRecoveryStatus(ev.recovery || lastLabRecovery);
        const recoverySuffix = recoveryText ? ` ${recoveryText}` : '';
        if (detail) detail.textContent = `${ev.completed || 0} of ${ev.total || 0} challenges evaluated (incomplete). Partial results are preserved but do not qualify.${recoverySuffix}`;
      } else {
        if (nextActionBtn) {
          nextActionBtn.hidden = false;
          nextActionBtn.textContent = 'Run it again with the same settings';
          nextActionBtn.onclick = async () => {
            try {
              await post('/api/lab/start-documents', ev.recipe?.preset && ev.recipe.preset !== 'standard' ? {recipe: ev.recipe.preset} : {});
              await refreshLab();
            } catch (err) {
              if (headline) headline.textContent = 'Retry rejected';
              if (detail) detail.textContent = err.message || 'Trial action rejected.';
            }
          };
        }
        if (secActionBtn) {
          secActionBtn.hidden = !(ev.recipe?.preset && ev.recipe.preset !== 'standard');
          secActionBtn.textContent = 'Restore standard instructions';
          secActionBtn.onclick = async () => {
            try {
              await restoreLabRecipe();
            } catch (err) {
              if (headline) headline.textContent = 'Restore rejected';
              if (detail) detail.textContent = err.message || 'Restore rejected.';
            }
          };
        }
        if (headline) headline.textContent = 'Trial failed · incomplete';
        if (detail) detail.textContent = [labFailureMessage(ev.failure_kind), 'Check model setup and compute resources before retrying. Partial results do not qualify.'].filter(Boolean).join(' ');
      }
    }
    stopArenaPolling();
    refreshBenchmarks();
    refreshStartup();
    setTimeout(refreshLab, 400);
  }
}

async function pollArenaEvents() {
  if (arenaPolling) return;
  arenaPolling = true;
  try {
    const url = `/api/lab/events?after=${arenaCursor}` + (arenaRunId ? `&run=${encodeURIComponent(arenaRunId)}` : '');
    const data = await api(url);
    if (!data) return;
    const connection = document.getElementById('watch-connection');
    if (connection) connection.hidden = true;
    if (data.reset || data.gap) {
      arenaCursor = data.cursor || 0;
      arenaRunId = data.run_id;
      if (data.arena) {
        renderArenaState(data.arena, data.active, data.phase, data.arena.model, data.arena.elapsed_seconds);
      }
      return;
    }
    arenaCursor = data.cursor || arenaCursor;
    arenaRunId = data.run_id;
    if (Array.isArray(data.events)) {
      for (const ev of data.events) {
        applyArenaEvent(ev);
      }
    }
    if (!data.active) {
      stopArenaPolling();
    }
  } catch (_) {
    const connection = document.getElementById('watch-connection');
    if (connection) connection.hidden = false;
  } finally {
    arenaPolling = false;
  }
}

function startArenaPolling() {
  if (!arenaTimer) {
    arenaTimer = setInterval(pollArenaEvents, 300);
  }
}

function stopArenaPolling() {
  if (arenaTimer) {
    clearInterval(arenaTimer);
    arenaTimer = null;
  }
}

async function refreshLab() {
  if (labRefreshing) return;
  labRefreshing = true;
  try {
    const value = await api('/api/lab');
    lastLabError = false;
    lastLabActive = value.active === true;
    lastLabRecovery = value.recovery;
    if (!value.active && (value.phase === 'cancelled' || value.phase === 'failed') && value.recovery) {
      labRecoveryTime = Math.max(labRecoveryTime, Date.now());
    }
    syncAssistantPanel();
    document.getElementById('lab-controls').hidden = !value.available;
    document.getElementById('lab-unavailable').hidden = value.available;
    if (!value.available) return;
    document.getElementById('lab-start').disabled = value.active || downloadActive || selectionActive;
    document.getElementById('lab-start-documents').disabled = value.active || downloadActive || selectionActive;
    document.getElementById('lab-cancel').disabled = !value.active || value.phase === 'cancelling';
    let message = labPhases[value.phase] || 'Checking test status…';
    if (value.phase === 'failed' && value.failure_kind) message += ' ' + labFailureMessage(value.failure_kind);
    if (value.model) message += ' · ' + value.model;
    if (Number.isFinite(value.elapsed_seconds)) message += ` · ${Math.round(value.elapsed_seconds)} s`;
    const progress = value.progress;
    if (value.phase === 'speed' && progress) message += progress.phase === 'warmup' ? ' · Load / warmup sample' : ` · Measured run ${progress.run}/3`;
    if ((value.phase === 'ability' || value.phase === 'documents') && progress) message += ` · ${progress.completed}/${progress.total} tasks scored`;
    if (value.phase === 'completed' && value.plan === 'documents') message = 'Document test saved. It is in the list of saved tests above.' + (value.model ? ' · ' + value.model : '');
    if (value.resume_requested) message += ' · The assistant is starting again. Settings shows when it is ready.';
    document.getElementById('lab-status').textContent = message;
    const activeRec = value.selected_recipe;
    const labActiveRecipeEl = document.getElementById('lab-active-recipe');
    const labRecipeRestoreBtn = document.getElementById('lab-recipe-restore');
    if (labActiveRecipeEl) {
      if (activeRec && activeRec.preset !== 'standard') {
        labActiveRecipeEl.textContent = activeRec.preset === 'concise' ? 'Strict format instructions (concise)' : activeRec.preset;
        if (labRecipeRestoreBtn) labRecipeRestoreBtn.hidden = false;
      } else {
        labActiveRecipeEl.textContent = 'Standard calibration';
        if (labRecipeRestoreBtn) labRecipeRestoreBtn.hidden = true;
      }
    }

    // Render live arena state and manage polling
    if (value.arena || value.active) {
      if (value.run_id && value.run_id !== arenaRunId) {
        arenaRunId = value.run_id;
        arenaCursor = value.seq || 0;
        arenaReceipts = [];
        arenaCurrentAnswer = '';
        arenaCurrentItemId = null;
        const raw = document.getElementById('arena-current-raw');
        if (raw) raw.textContent = '';
        document.getElementById('arena-current-stream').textContent = 'Preparing the next question…';
      }
      renderArenaState(value.arena, value.active, value.phase, value.model, value.elapsed_seconds);
      if (value.active) {
        startArenaPolling();
      } else {
        stopArenaPolling();
      }
    }
  } catch (_) {
    lastLabError = true;
    document.getElementById('lab-start').disabled = true;
    document.getElementById('lab-start-documents').disabled = true;
    document.getElementById('lab-cancel').disabled = true;
    document.getElementById('lab-status').textContent = 'Test status unavailable. Refresh to retry.';
    syncAssistantPanel();
  } finally { labRefreshing = false; }
}
for (const [id, route] of [['lab-start', 'start'], ['lab-start-documents', 'start-documents'], ['lab-cancel', 'cancel']]) document.getElementById(id).addEventListener('click', async () => {
  if (route !== 'cancel') {
    labRecoveryTime = 0;
    lastLabRecovery = null;
    lastStartupStatusTime = 0;
  } else {
    labRecoveryTime = Math.max(labRecoveryTime, Date.now());
  }
  document.getElementById('lab-start').disabled = true;
  document.getElementById('lab-start-documents').disabled = true;
  document.getElementById('lab-status').textContent = route === 'cancel' ? 'Requesting cancellation…' : 'Starting trial; pausing chat…';
  if (route === 'cancel') {
    const badge = document.getElementById('arena-phase-badge');
    if (badge) badge.textContent = 'STOPPING…';
  }
  try {
    const response = await fetch('/api/lab/' + route, {method: 'POST', headers: {'X-Argos-Token': token || ''}, cache: 'no-store'});
    if (!response.ok) {
      let msg = `Test action unavailable (HTTP ${response.status})`;
      try { const err = await response.json(); if (err?.error) msg = err.error; } catch (_) {}
      throw new Error(msg);
    }
    await refreshLab(); await refreshStartup();
    if (route !== 'cancel') focusSection('arena', 'lab-cancel');
  } catch (err) {
    document.getElementById('lab-status').textContent = err.message || 'Test action unavailable. Refresh and retry.';
    focusSection('lab-status');
  }
});
setInterval(async () => { await refreshLab(); }, 3000);
async function reviewDownload(choice, tag) {
  downloadChoice = choice;
  const model = catalogPreview.get(tag);
  const inlineSec = document.getElementById('inline-storage-section');
  const inlineChoices = document.getElementById('inline-storage-choices');
  if (!storageConfirmed) {
    document.getElementById('download-confirm').disabled = true;
    if (inlineSec && inlineChoices) {
      inlineSec.hidden = false;
      inlineChoices.replaceChildren();
      try {
        const view = await api('/api/storage');
        if (view && view.candidates) {
          const needed = model?.total_download_bytes || 0;
          const disks = view.candidates.filter(c => c.kind === 'disk' || c.kind === 'persistence');
          const rams = view.candidates.filter(c => c.kind === 'ram');

          // Recommend strictly only a selectable destination
          const selectableDisks = disks.filter(c => !c.contains_data && (c.current || view.can_change));
          const blockedDisks = disks.filter(c => c.contains_data || (!c.current && !view.can_change));

          // 1. Recommended Persistent Destination (strictly one selectable recommendation)
          if (selectableDisks.length > 0) {
            const diskGroup = document.createElement('div');
            diskGroup.className = 'storage-group-persistent';
            const grpTitle = document.createElement('div');
            grpTitle.className = 'storage-group-title';
            grpTitle.textContent = selectableDisks[0].kind === 'persistence' ?
              'Recommended · Encrypted boot card' : 'Recommended Persistent Drive';
            diskGroup.append(grpTitle);

            const recItem = selectableDisks[0];
            const art = document.createElement('article');
            art.className = 'destination-card recommended';

            const strip = document.createElement('div');
            strip.className = 'dest-compact-strip';

            const info = document.createElement('div');
            info.className = 'dest-compact-info';

            const nameRow = document.createElement('div');
            nameRow.className = 'dest-name-row';
            const nameEl = document.createElement('strong');
            nameEl.className = 'dest-name-title';
            nameEl.textContent = recItem.kind === 'persistence' ? 'Encrypted boot card' :
              recItem.volume_label || (recItem.device ? recItem.device.split('/').pop() : 'Persistent Drive');
            const badge = document.createElement('span');
            badge.className = 'dest-badge-rec';
            badge.textContent = recItem.kind === 'persistence' ? 'Encrypted · retained on reboot' :
              'Recommended · Retained on reboot';
            nameRow.append(nameEl, badge);

            const spaceRow = document.createElement('div');
            spaceRow.className = 'dest-space-row';
            const neededStr = needed > 0 ? ` · Needs ${byteSize(needed)}` : '';
            spaceRow.textContent = `${gib(recItem.free_bytes)} free${neededStr}`;
            info.append(nameRow, spaceRow);

            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'mission-primary dest-select-btn';
            btn.textContent = 'Use this drive (Recommended)';
            btn.disabled = false;
            btn.addEventListener('click', async () => {
              btn.disabled = true;
              btn.textContent = 'Checking write access…';
              try {
                const resp = await fetch('/api/storage/choose', {
                  method: 'POST',
                  headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
                  body: JSON.stringify({candidate: recItem.id})
                });
                if (!resp.ok) throw new Error('Write check failed');
                await refreshStorage();
                await refreshModels();
                inlineSec.hidden = true;
                document.getElementById('download-confirm').disabled = false;
                document.getElementById('download-review-details').textContent =
                  `${tag} · ${byteSize(model?.total_download_bytes || 0)} download · Confirmed destination: ${recItem.path} (${recItem.kind === 'persistence' ? 'Encrypted boot card' : 'Persistent disk'}).`;
              } catch (_) {
                btn.disabled = false;
                btn.textContent = 'Use this drive (Recommended)';
              }
            });

            strip.append(info, btn);
            art.append(strip);

            const reasonP = document.createElement('p');
            reasonP.className = 'dest-reason-factual';
            reasonP.textContent = `Selection reason: ${recItem.reason || 'Largest eligible writable persistent drive; live boot medium excluded'}.`;
            art.append(reasonP);

            const details = document.createElement('details');
            details.className = 'dest-details-collapse';
            const summary = document.createElement('summary');
            summary.textContent = 'Drive path & details';
            const body = document.createElement('div');
            body.className = 'dest-details-body';
            body.innerHTML = `
              <div class="dest-path-box"><code>${recItem.path}</code></div>
              <div class="dest-meta-grid">
                <div class="meta-field"><div class="field-lbl">Mountpoint</div><div class="field-val">${recItem.mountpoint}</div></div>
                <div class="meta-field"><div class="field-lbl">Persistence</div><div class="field-val">${recItem.kind === 'persistence' ? 'Encrypted boot-card persistence · stable across reboots' : 'Persistent disk · retained across reboots'}</div></div>
                <div class="meta-field"><div class="field-lbl">Encryption</div><div class="field-val">${encrypted(recItem.encrypted)}</div></div>
              </div>
            `;
            details.append(summary, body);
            art.append(details);

            diskGroup.append(art);

            // Any secondary selectable disks are listed as alternatives
            if (selectableDisks.length > 1) {
              const altTitle = document.createElement('div');
              altTitle.className = 'storage-group-title title-muted';
              altTitle.textContent = 'Alternative Persistent Drives';
              diskGroup.append(altTitle);

              for (const altItem of selectableDisks.slice(1)) {
                const altArt = document.createElement('article');
                altArt.className = 'destination-card alternative';

                const aStrip = document.createElement('div');
                aStrip.className = 'dest-compact-strip';

                const aInfo = document.createElement('div');
                aInfo.className = 'dest-compact-info';

                const aNameRow = document.createElement('div');
                aNameRow.className = 'dest-name-row';
                const aName = document.createElement('strong');
                aName.className = 'dest-name-title';
                aName.textContent = altItem.volume_label || (altItem.device ? altItem.device.split('/').pop() : 'Alternative Drive');
                const aBadge = document.createElement('span');
                aBadge.className = 'dest-badge-alt';
                aBadge.textContent = 'Alternative drive';
                aNameRow.append(aName, aBadge);

                const aSpaceRow = document.createElement('div');
                aSpaceRow.className = 'dest-space-row';
                aSpaceRow.textContent = `${gib(altItem.free_bytes)} free${neededStr}`;
                aInfo.append(aNameRow, aSpaceRow);

                const aBtn = document.createElement('button');
                aBtn.type = 'button';
                aBtn.className = 'mission-secondary dest-select-btn';
                aBtn.textContent = 'Use this drive';
                aBtn.addEventListener('click', async () => {
                  aBtn.disabled = true;
                  aBtn.textContent = 'Checking…';
                  try {
                    const resp = await fetch('/api/storage/choose', {
                      method: 'POST',
                      headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
                      body: JSON.stringify({candidate: altItem.id})
                    });
                    if (!resp.ok) throw new Error('Write check failed');
                    await refreshStorage();
                    await refreshModels();
                    inlineSec.hidden = true;
                    document.getElementById('download-confirm').disabled = false;
                    document.getElementById('download-review-details').textContent =
                      `${tag} · ${byteSize(model?.total_download_bytes || 0)} download · Confirmed destination: ${altItem.path} (Persistent disk).`;
                  } catch (_) {
                    aBtn.disabled = false;
                    aBtn.textContent = 'Use this drive';
                  }
                });

                aStrip.append(aInfo, aBtn);
                altArt.append(aStrip);

                const aDetails = document.createElement('details');
                aDetails.className = 'dest-details-collapse';
                const aSummary = document.createElement('summary');
                aSummary.textContent = 'Drive path & details';
                const aBody = document.createElement('div');
                aBody.className = 'dest-details-body';
                aBody.innerHTML = `
                  <div class="dest-path-box"><code>${altItem.path}</code></div>
                  <div class="dest-meta-grid">
                    <div class="meta-field"><div class="field-lbl">Mountpoint</div><div class="field-val">${altItem.mountpoint}</div></div>
                    <div class="meta-field"><div class="field-lbl">Persistence</div><div class="field-val">Persistent disk</div></div>
                    <div class="meta-field"><div class="field-lbl">Encryption</div><div class="field-val">${encrypted(altItem.encrypted)}</div></div>
                  </div>
                `;
                aDetails.append(aSummary, aBody);
                altArt.append(aDetails);

                diskGroup.append(altArt);
              }
            }
            inlineChoices.append(diskGroup);
          } else {
            const noDisk = document.createElement('div');
            noDisk.className = 'notice';
            noDisk.innerHTML = '<strong>No persistent disk eligible</strong><p>No mounted disk has sufficient free space and an empty folder. Models can only be downloaded to temporary session RAM below.</p>';
            inlineChoices.append(noDisk);
          }

          // 2. Group Temporary RAM Candidates Secondarily
          if (rams.length > 0) {
            const ramBox = document.createElement('div');
            ramBox.className = 'temporary-ram-box';
            const ramHdr = document.createElement('div');
            ramHdr.className = 'temp-ram-header';
            ramHdr.textContent = selectableDisks.length > 0 ? 'Temporary Memory Alternatives (Session only)' : 'Temporary Memory Storage (Session only)';
            const ramDesc = document.createElement('div');
            ramDesc.className = 'temp-ram-desc';
            ramDesc.textContent = '⚠️ Memory storage (tmpfs) disappears at reboot. Models downloaded to RAM will be lost when you restart or power off.';
            ramBox.append(ramHdr, ramDesc);

            for (const item of rams) {
              const row = document.createElement('div');
              row.className = 'dest-compact-strip';
              const rInfo = document.createElement('div');
              rInfo.className = 'dest-compact-info';
              const rName = document.createElement('strong');
              rName.className = 'dest-name-title';
              rName.textContent = `RAM: ${item.mountpoint}`;
              const rSpace = document.createElement('div');
              rSpace.className = 'dest-space-row';
              rSpace.textContent = `${gib(item.free_bytes)} free memory${needed > 0 ? ' · Needs ' + byteSize(needed) : ''}`;
              rInfo.append(rName, rSpace);

              const btn = document.createElement('button');
              btn.type = 'button';
              btn.className = 'mission-secondary dest-select-btn';
              btn.textContent = 'Use temporary RAM';
              btn.disabled = item.contains_data || (!item.current && !view.can_change);
              btn.addEventListener('click', async () => {
                btn.disabled = true;
                btn.textContent = 'Checking…';
                try {
                  const resp = await fetch('/api/storage/choose', {
                    method: 'POST',
                    headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
                    body: JSON.stringify({candidate: item.id})
                  });
                  if (!resp.ok) throw new Error('Write check failed');
                  await refreshStorage();
                  await refreshModels();
                  inlineSec.hidden = true;
                  document.getElementById('download-confirm').disabled = false;
                  document.getElementById('download-review-details').textContent =
                    `${tag} · ${byteSize(model?.total_download_bytes || 0)} download · Destination: ${item.path} (Temporary memory · lost at reboot).`;
                } catch (_) {
                  btn.disabled = false;
                  btn.textContent = 'Use temporary RAM';
                }
              });
              row.append(rInfo, btn);
              ramBox.append(row);
            }
            inlineChoices.append(ramBox);
          }

          // 3. Collapsed Excluded Destinations & Policy Guardrails (code-grounded; no unsupported read-only claims)
          const policyDetails = document.createElement('details');
          policyDetails.className = 'storage-policy-collapse';
          const policySummary = document.createElement('summary');
          policySummary.textContent = 'Excluded destinations & policy guardrails';
          const policyBody = document.createElement('div');
          policyBody.className = 'storage-policy-body';

          let blockedItemsHtml = '';
          for (const b of blockedDisks) {
            blockedItemsHtml += `
              <div class="blocked-drive-item">
                <div class="blocked-name"><span>${b.volume_label || b.mountpoint} (${b.mountpoint})</span><span class="badge badge-excluded">Unavailable</span></div>
                <div class="blocked-reason">${b.contains_data ? 'Blocked: folder has existing files. Argos requires an empty dedicated store.' : 'Drive modification locked.'}</div>
              </div>
            `;
          }

          policyBody.innerHTML = `
            <div class="blocked-drive-item">
              <div class="blocked-name"><span>Live Boot Medium (/dev/sdb)</span><span class="badge badge-excluded">Excluded</span></div>
              <div class="blocked-reason">Live boot medium and its drive partitions (/dev/sdb) are excluded from model storage to protect operating system and boot integrity.</div>
            </div>
            <div class="blocked-drive-item">
              <div class="blocked-name"><span>Folders with Existing Files</span><span class="badge badge-excluded">Blocked</span></div>
              <div class="blocked-reason">Folders with existing files are blocked. Argos requires creating an empty dedicated directory and never adopts or moves pre-existing files.</div>
            </div>
            ${blockedItemsHtml}
          `;
          policyDetails.append(policySummary, policyBody);
          inlineChoices.append(policyDetails);
        }
      } catch (_) {}
    }
    document.getElementById('download-confirm').disabled = true;
    document.getElementById('download-review-details').textContent = model ?
      `${tag} · ${byteSize(model.total_download_bytes)} download (${model.total_download_bytes.toLocaleString()} bytes) · ${model.license}. Choose where models are stored below to run the write check:` :
      `${tag} · Choose where models are stored below:`;
  } else {
    if (inlineSec) inlineSec.hidden = true;
    document.getElementById('download-confirm').disabled = false;
    document.getElementById('download-review-details').textContent = model ?
      `${tag} · ${byteSize(model.total_download_bytes)} download (${model.total_download_bytes.toLocaleString()} bytes) · ${model.license} · Estimated GPU fit: ${model.gpu_fit.status}. ` +
      `Destination: ${modelDestination || 'your configured model store'} · ${encrypted(modelEncryption)}.` :
      `${tag} · Retry against the current catalog and the same identity-checked store.`;
  }
  document.getElementById('download-review').showModal();
}
window.reviewDownload = reviewDownload;
window.resetStorageForReview = () => { storageConfirmed = false; };
async function refreshModelControls() {
  if (downloadRefreshing) return;
  downloadRefreshing = true;
  try {
    const value = await api('/api/models/control');
    lastDownloadError = false;
    if (typeof setDownloadState === 'function') setDownloadState(value);
    downloadAvailable = value.available === true;
    downloadActive = value.active === true;
    syncAssistantPanel();
    document.getElementById('download-controls').hidden = !downloadAvailable;
    document.getElementById('download-pause').hidden = !downloadActive;
    document.getElementById('download-cancel').hidden = !downloadActive;
    document.getElementById('download-pause').disabled = !downloadActive || value.phase === 'cancelling';
    document.getElementById('download-cancel').disabled = !downloadActive || value.phase === 'cancelling';
    const names = {idle: 'Choose a model below to review its download.', pausing: 'Pausing chat…',
      downloading: 'Downloading model artifacts…', verifying: 'Checking full artifact hashes…',
      loading: 'Loading the new model…', testing: 'Testing a short local reply…', publishing: 'Publishing verified files…',
      completed: 'Downloaded and reply-tested. Check the selected model below.', paused: 'Paused; review a retry to resume.',
      cancelled: 'Cancelled. Partial files retained; no automatic retry.', cancelling: 'Stopping the job and cleaning up its owned service…',
      failed: 'Download, storage or verification needs attention. Review before retrying.',
      interrupted: 'Backend interrupted. Review before retrying.'};
    let message = names[value.phase] || 'Checking model job…';
    if (value.model) message += ' · ' + value.model;
    const bar = document.getElementById('download-progress');
    bar.hidden = !(Number.isFinite(value.progress?.bytes_done) && value.progress?.bytes_total > 0);
    if (!bar.hidden) bar.value = Math.min(100, value.progress.bytes_done * 100 / value.progress.bytes_total);
    if (value.progress && Number.isFinite(value.progress.bytes_done)) {
      const p = value.progress;
      message += ` · ${byteSize(p.bytes_done)} / ${byteSize(p.bytes_total)}`;
      if (Number.isFinite(p.recent_mib_per_second)) message += ` · Last measured ${p.recent_mib_per_second.toFixed(1)} MiB/s`;
      if (Number.isFinite(p.eta_seconds)) message += ` · Last estimate ${Math.ceil(p.eta_seconds)} s remaining`;
    }
    const reply = value.reply_test;
    if (reply?.text_reply_verified) {
      message += ' · Onboarding reply sample';
      if (Number.isFinite(reply.eval_count)) message += `: ${reply.eval_count} output tokens`;
      if (reply.eval_duration > 0 && Number.isFinite(reply.eval_count)) message += ` · ${(reply.eval_count * 1e9 / reply.eval_duration).toFixed(1)} tokens/s`;
      message += ' (not a repeated benchmark)';
    }
    if (value.resume_requested) message += ' · Prior assistant restart requested.';
    document.getElementById('download-status').textContent = message;
    if (typeof applySettingsDownloadStatus === 'function') applySettingsDownloadStatus(value);
    if (downloadActive) document.getElementById('lab-start').disabled = true;
    const changed = lastDownloadPhase !== value.phase;
    lastDownloadPhase = value.phase;
    if (changed && value.available) await refreshModels();
  } catch (_) {
    lastDownloadError = true;
    if (typeof setDownloadState === 'function') setDownloadState(null);
    document.getElementById('download-status').textContent = 'Download status unavailable. Refresh before taking another action.';
    syncAssistantPanel();
  } finally { downloadRefreshing = false; }
}
document.getElementById('download-dismiss').addEventListener('click', () => document.getElementById('download-review').close());
document.getElementById('download-review').addEventListener('close', () => restoreDialogTriggerFocus());
document.getElementById('download-confirm').addEventListener('click', async () => {
  document.getElementById('download-confirm').disabled = true;
  try {
    const response = await fetch('/api/models/download', {method: 'POST',
      headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'}, body: JSON.stringify(downloadChoice)});
    if (!response.ok) throw new Error('Download unavailable');
    document.getElementById('download-review').close();
    await refreshModelControls();
  } catch (_) {
    document.getElementById('download-review-details').textContent = 'Download could not start. Check selected storage and active jobs, then refresh and review again.';
  }
});
for (const action of ['pause', 'cancel']) document.getElementById('download-' + action).addEventListener('click', async () => {
  try {
    const response = await fetch('/api/models/' + action, {method: 'POST', headers: {'X-Argos-Token': token || ''}});
    if (!response.ok) throw new Error('Control unavailable');
    await refreshModelControls();
  } catch (_) { document.getElementById('download-status').textContent = 'Job control unavailable. Refresh to check its state.'; }
});
setInterval(refreshModelControls, 3000);

function openSelectionReview({currentTag, currentSource, currentUnavailable = false, proposedTag, proposedSource, isRestore = false}) {
  selectionTag = proposedTag;
  selectionIsRestore = isRestore;
  selectionSubmitError = '';
  selectionReviewSnapshot = {
    expectedCurrentTag: currentUnavailable ? null : (currentTag || null),
    expectedCurrentSource: currentUnavailable || !currentTag ? null : (currentSource || null),
    proposedTag: proposedTag || null,
    proposedSource: proposedSource || null,
    isRestore,
  };
  const content = formatSelectionDialogContent({
    currentTag,
    currentSource,
    currentUnavailable,
    proposedTag,
    proposedSource,
    modelEntry: catalogPreview.get(proposedTag) || null,
    isRestore,
  });
  document.getElementById('selection-kicker').textContent = content.kicker;
  document.getElementById('selection-title').textContent = content.title;
  document.getElementById('selection-details').textContent = content.lead;
  document.getElementById('selection-current-tag').textContent = content.currentTag;
  document.getElementById('selection-current-source').textContent = content.currentSource;
  document.getElementById('selection-proposed-tag').textContent = content.proposedTag;
  document.getElementById('selection-proposed-source').textContent = content.proposedSource;
  document.getElementById('selection-fit').textContent = content.fitText;
  const errEl = document.getElementById('selection-error');
  errEl.textContent = '';
  errEl.hidden = true;
  const confirmBtn = document.getElementById('selection-confirm');
  confirmBtn.textContent = content.confirmLabel;
  document.getElementById('selection-review').showModal();
  syncSelectionDialogGuard();
}
function selectionButton(parent, tag, selected, proposedSource = null) {
  if (!selectionAvailable) return;
  const button = document.createElement('button'); button.type = 'button';
  button.textContent = tag === selected ? 'Current selection' : 'Review switch';
  button.disabled = tag === selected || downloadActive || selectionActive;
  button.addEventListener('click', () => {
    recordDialogTrigger(button, parent?.id || null, tag);
    const unavailable = lastModelsError || !lastModelsView || lastModelsView.storage_state === 'needs-attention';
    const freshTag = !unavailable && typeof lastModelsView?.selected_model === 'string' && lastModelsView.selected_model.trim()
      ? lastModelsView.selected_model
      : null;
    const freshSource = freshTag ? (lastModelsView?.selected_source || null) : null;
    openSelectionReview({
      currentTag: freshTag,
      currentSource: freshSource,
      currentUnavailable: unavailable,
      proposedTag: tag,
      proposedSource: proposedSource || selectionSourceMap.get(tag) || null,
      isRestore: false,
    });
  });
  parent.append(button);
}
let selectionPhase = null;
let selectionRefreshing = false;
let selectionRollbackAvailable = false;
let selectionPreviousModel = null;
let currentModelName = null;
let activeModelMonitoring = null;
let selectionProgressRevealed = false;
function shouldRevealModelProgress(pending, alreadyRevealed) {
  return Boolean(pending) && !alreadyRevealed;
}
async function refreshSelection() {
  if (selectionRefreshing) return;
  selectionRefreshing = true;
  try {
    const value = await api('/api/models/selection');
    const changed = value.available !== selectionAvailable || value.phase !== selectionPhase || value.active !== selectionActive;
    selectionAvailable = value.available === true; selectionActive = value.active === true; selectionPhase = value.phase;
    selectionRollbackAvailable = value.rollback_available === true;
    selectionPreviousModel = value.previous_model || null;
    currentModelName = value.model || null;
    lastSelectionState = value;
    lastSelectionError = false;
    const pending = getPendingModelAction();
    document.getElementById('selection-controls').hidden = (!selectionAvailable || value.phase === 'idle') && !pending;
    if (shouldRevealModelProgress(pending, selectionProgressRevealed)) {
      focusSection('selection-controls');
      selectionProgressRevealed = true;
    } else if (!pending && !selectionActive) {
      selectionProgressRevealed = false;
    }
    const cancelBtn = document.getElementById('selection-cancel');
    cancelBtn.disabled = selectionCancelling || !selectionActive || value.phase === 'cancelling';
    cancelBtn.hidden = !selectionActive;
    const messages = {idle: 'Choose Review switch on a local model.', pausing: 'Pausing the current assistant…',
      verifying: 'Rechecking all model artifacts…', starting: 'Testing the selected model through OpenClaw…',
      restoring: 'Restoring the previous selection…', 'rolled-back': 'Startup failed. The previous selection was restored.',
      completed: 'Switch finished. Check assistant status to confirm chat availability, or run a baseline to compare speed and ability.',
      cancelled: 'Switch cancelled. The previous selection was retained or restored.',
      cancelling: 'Cancelling switch and releasing resources…', failed: 'Switch needs attention. Inspect private diagnostics; owner edits are preserved.'};
    messages['recovery-blocked'] = 'Owner edits prevent automatic rollback. Assistant is stopped; private recovery record retained for review.';
    if (pending) {
      const elapsedMs = Date.now() - (pending.startedAt || 0);
      if (elapsedMs >= 60000 && value.active) {
        document.getElementById('selection-status').textContent = 'Switch still running—reconnecting';
      } else if (!value.active) {
        if (value.phase !== 'completed') {
          document.getElementById('selection-status').textContent = messages[value.phase] || 'Checking selection…';
        }
      } else {
        document.getElementById('selection-status').textContent = messages[value.phase] || 'Checking selection…';
      }
      if (!activeModelMonitoring && value.active) {
        resumePendingModelMonitoring();
      }
    } else {
      document.getElementById('selection-status').textContent = messages[value.phase] || 'Checking selection…';
    }
    const progressMeta = document.getElementById('selection-progress-meta');
    if (progressMeta) {
      const metaBits = [];
      const fmtTarget = isSettingsView() ? friendlyTag : x => x;
      if (value.model) metaBits.push(`Target: ${fmtTarget(value.model)}`);
      if (value.previous_model && value.previous_model !== value.model) metaBits.push(`Previous model: ${fmtTarget(value.previous_model)}`);
      progressMeta.textContent = metaBits.join(' · ');
      progressMeta.hidden = !metaBits.length;
    }
    if (selectionActive) document.getElementById('lab-start').disabled = true;
    syncAssistantPanel();
    if (changed) {
      await refreshModels();
    }
  } catch (_) {
    lastSelectionError = true;
    lastSelectionState = null;
    selectionAvailable = false;
    const pending = getPendingModelAction();
    const progressMeta = document.getElementById('selection-progress-meta');
    if (progressMeta && !pending) {
      progressMeta.textContent = '';
      progressMeta.hidden = true;
    }
    if (pending || selectionActive) {
      const selControls = document.getElementById('selection-controls');
      if (selControls) selControls.hidden = false;
      document.getElementById('selection-status').textContent = 'Switch still running—reconnecting';
    } else {
      document.getElementById('selection-status').textContent = 'Selection status unavailable. Refresh before switching.';
    }
    syncAssistantPanel();
  }
  finally { selectionRefreshing = false; }
}
document.getElementById('selection-review').addEventListener('close', () => {
  selectionReviewSnapshot = null;
  selectionSubmitError = '';
  restoreDialogTriggerFocus();
});
document.getElementById('selection-dismiss').addEventListener('click', () => document.getElementById('selection-review').close());
document.getElementById('selection-confirm').addEventListener('click', async () => {
  const confirmBtn = document.getElementById('selection-confirm');
  const errEl = document.getElementById('selection-error');
  const guard = checkSelectionConfirmGuard({
    snapshot: selectionReviewSnapshot,
    models: lastModelsView,
    modelsError: lastModelsError,
    selectionAvailable,
    selectionActive,
    selectionError: lastSelectionError,
    selectionPending: currentSelectionPending(),
    downloadActive,
    downloadError: lastDownloadError,
    labActive: lastLabActive,
    labError: lastLabError,
    liveError: lastLiveError,
    startupError: lastStartupError,
    submitting: selectionSubmitting,
  });
  if (!guard.allowed) {
    confirmBtn.disabled = true;
    errEl.textContent = guard.reason;
    errEl.hidden = false;
    return;
  }
  const targetTag = selectionReviewSnapshot.proposedTag;
  selectionSubmitting = true;
  selectionSubmitError = '';
  confirmBtn.disabled = true;
  errEl.textContent = '';
  errEl.hidden = true;
  syncAssistantPanel();
  try {
    const response = await fetch('/api/models/select', {method: 'POST', headers: {'X-Argos-Token': token || '',
      'Content-Type': 'application/json'}, body: JSON.stringify({tag: targetTag})});
    if (!response.ok) {
      let msg = 'Switch unavailable. Check local files and active workloads, then review again.';
      try {
        const body = await response.json();
        if (typeof body?.error === 'string' && body.error.trim()) msg = body.error.trim();
      } catch (_) {}
      throw new Error(msg);
    }
    try {
      const updated = await response.json();
      if (updated && typeof updated === 'object' && updated.active === true) {
        lastSelectionState = updated;
        selectionActive = true;
        selectionPhase = updated.phase || selectionPhase;
      }
    } catch (_) {}
    document.getElementById('selection-review').close();
    await refreshSelection();
  } catch (err) {
    selectionSubmitError = err?.message || 'Switch unavailable. Check local files and active workloads, then review again.';
    errEl.textContent = selectionSubmitError;
    errEl.hidden = false;
  } finally {
    selectionSubmitting = false;
    syncAssistantPanel();
  }
});
document.getElementById('selection-cancel').addEventListener('click', async () => {
  if (selectionCancelling) return;
  selectionCancelling = true;
  const cancelBtn = document.getElementById('selection-cancel');
  cancelBtn.disabled = true;
  try {
    const response = await fetch('/api/models/select-cancel', {method: 'POST', headers: {'X-Argos-Token': token || ''}});
    if (!response.ok) throw new Error('Cancel unavailable. Refresh status to check switch progress.');
    await refreshSelection();
  } catch (err) {
    document.getElementById('selection-status').textContent = err?.message || 'Cancel unavailable. Refresh status to check switch progress.';
    cancelBtn.disabled = !selectionActive;
  } finally {
    selectionCancelling = false;
  }
});
refreshSelection();
setInterval(refreshSelection, 3000);
resumePendingModelMonitoring();
async function download(path, filename) {
  const response = await fetch(path, {headers: {'X-Argos-Token': token}, cache: 'no-store'});
  if (!response.ok) throw new Error('Download unavailable');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function comparisonQuery(ids) {
  const query = new URLSearchParams();
  ids.forEach(id => query.append('run', id));
  return query.toString();
}
const runTime = value => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'time not recorded' : date.toLocaleString([], {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
};
function runScore(run) {
  if (run.kind === 'ability') {
    const score = `${run.summary.correct} of ${run.summary.total} correct`;
    return run.state === 'completed' && run.coverage?.complete !== false ? score : `did not finish, ${score}`;
  }
  const speeds = (Array.isArray(run.summary) ? run.summary : []).map(item => item.generation_tokens_per_second?.median).filter(Number.isFinite);
  return speeds.length ? `${Math.round(speeds.reduce((sum, value) => sum + value, 0) / speeds.length)} tokens a second` : 'speed not recorded';
}
function showRunSelection() {
  const count = selectedRuns.size;
  document.getElementById('run-compare-actions').hidden = count === 0;
  document.querySelector('.run-compare').toggleAttribute('data-ticked', count > 0);
  document.getElementById('compare-runs').disabled = count < 2 || count > 8;
  document.getElementById('compare-experiment').disabled = count !== 2;
  document.getElementById('run-compare-hint').textContent = count === 0 ? 'To compare, open a test and tick two to eight of its runs.' :
    count === 1 ? '1 run ticked. Tick at least one more of the same test.' :
      count > 8 ? `${count} runs ticked. Eight is the most.` : `${count} runs ticked.`;
}
async function refreshBenchmarks() {
  const status = document.getElementById('benchmarks-status');
  const cards = document.getElementById('benchmark-runs');
  try {
    const result = await api('/api/benchmarks');
    const openGroups = new Set([...cards.querySelectorAll('.run-group[open]')].map(group => group.dataset.test));
    const openRuns = new Set([...cards.querySelectorAll('.run-more[open]')].map(more => more.dataset.run));
    const versions = new Map(); const groups = new Map();
    for (const run of result.runs) {
      const title = suiteName(run.suite_version || run.kind);
      if (!versions.has(title)) versions.set(title, new Set());
      versions.get(title).add(run.suite_version);
    }
    cards.replaceChildren();
    const existing = new Set(result.runs.map(run => run.id));
    for (const id of selectedRuns) if (!existing.has(id)) selectedRuns.delete(id);
    for (const run of result.runs) {
      const article = document.createElement('article'); article.className = 'card run-row';
      const label = document.createElement('label');
      const input = document.createElement('input'); input.type = 'checkbox'; input.value = run.id;
      input.checked = selectedRuns.has(run.id);
      input.disabled = run.kind === 'ability' && !run.coverage?.complete;
      input.addEventListener('change', () => {
        if (input.checked) selectedRuns.add(run.id); else selectedRuns.delete(run.id);
        showRunSelection();
        document.getElementById('download-comparison').disabled = true;
        comparedRuns = [];
      });
      const title = suiteName(run.suite_version || run.kind);
      const when = document.createElement('strong'); when.textContent = runTime(run.created);
      const score = document.createElement('span'); score.className = 'run-score'; score.textContent = runScore(run);
      const who = document.createElement('span'); who.className = 'run-model';
      const version = String(run.suite_version || '').match(/\/([\d.]+)$/)?.[1];
      who.textContent = [window.argosWorkspace?.friendlyModel?.(run.model) || run.model, version && versions.get(title).size > 1 ? 'version ' + version : ''].filter(Boolean).join(' · ');
      label.append(input, when, score, who);
      const summary = document.createElement('p');
      summary.textContent = run.kind === 'ability' ?
        `${run.summary.correct}/${run.summary.total} correct · ${run.summary.format_errors} format errors${Number.isInteger(run.summary.no_answers) ? ` · ${run.summary.no_answers} budget no-answers` : ''} · ${run.state}` :
        run.summary.map(item => {
          if (item.skipped) return `${item.size}: skipped`;
          const timing = item.generation_tokens_per_second;
          const rate = timing.median === null ? 'unknown' : timing.median.toFixed(2) + ' tokens/s';
          return `${item.size}: ${rate} · ${timing.reported_runs}/${timing.total_runs} timings reported`;
        }).join('; ');
      if (run.kind === 'ability' && run.summary.categories) {
        summary.textContent += ' · ' + Object.entries(run.summary.categories).map(([name, value]) =>
          `${name.replaceAll('_', ' ')}: ${value.correct}/${value.total}`).join(' · ');
      }
      if (run.recipe) {
        const r = run.recipe;
        summary.textContent += ` · Test setup: ${r.preset}, thinking ${r.thinking ? 'on' : 'off'}, ` +
          `context ${r.context}, output cap ${r.output_cap}, temperature ${r.temperature}, seed ${r.seed}`;
        const performance = run.performance || {};
        const inclusive = performance.thinking_inclusive_seconds?.median;
        const visible = performance.first_visible_answer_seconds?.median;
        const inclusiveCount = performance.thinking_inclusive_seconds?.reported_runs;
        const visibleCount = performance.first_visible_answer_seconds?.reported_runs;
        summary.textContent += ` · Median reply wall time (includes thinking): ${Number.isFinite(inclusive) ? inclusive.toFixed(2) + ' s' : 'unavailable'} (${inclusiveCount ?? 0} replies); ` +
          `first visible answer: ${Number.isFinite(visible) ? visible.toFixed(2) + ' s' : 'unavailable'} (${visibleCount ?? 0} replies)`;
      }
      if (run.configuration_under_test) {
        const c = run.configuration_under_test;
        const fields = [];
        if (typeof c.thinking === 'boolean') fields.push(`thinking ${c.thinking ? 'on' : 'off'}`);
        if (typeof c.thinking_default === 'string') fields.push(`default thinking ${c.thinking_default}`);
        if (Number.isFinite(c.context)) fields.push(`context ${c.context}`);
        if (Number.isFinite(c.temperature)) fields.push(`temperature ${c.temperature}`);
        if (Number.isFinite(c.output_cap)) fields.push(`output cap ${c.output_cap}`);
        if (fields.length) summary.textContent += ' · Recorded generation config (wire request not verified): ' + fields.join(', ');
      }
      if (Number.isFinite(run.elapsed_seconds)) {
        summary.textContent += ` · Total evaluation time: ${(run.elapsed_seconds / 60).toFixed(1)} min`;
      }
      if (run.kind === 'ability' && run.diagnostic_checks) {
        const diagnostics = Object.entries(run.diagnostic_checks).map(([name, value]) =>
          `${name.replaceAll('_', ' ')}: ${value.passed}/${value.total}`);
        if (diagnostics.length) summary.textContent += ' · Suite diagnostics (not part of score): ' + diagnostics.join(' · ');
      }
      if (run.kind === 'ability' && run.field_checks) {
        const fields = Object.entries(run.field_checks).map(([name, value]) =>
          `${name.replaceAll('_', ' ')}: ${value.passed}/${value.total}`);
        if (fields.length) summary.textContent += ' · Recovery field matches (descriptive only): ' + fields.join(' · ');
      }
      if (run.kind === 'ability' && run.case_misses) {
        const misses = run.case_misses.map(item =>
          `${item.item_id}: ${item.missed_fields.map(name => name.replaceAll('_', ' ')).join(', ')}`);
        if (misses.length) summary.textContent += ' · Recovery case misses (field names only): ' + misses.join('; ');
      }
      if (run.calibration_status) summary.textContent += ` · Calibration: ${run.calibration_status}`;
      if (run.kind === 'ability' && run.suite === 'openclaw-owner-recovery-decision' && run.task_measurement) {
        const m = run.task_measurement;
        const actions = m.owner_action_counts && Object.entries(m.owner_action_counts)
          .map(([name, count]) => `${name.replaceAll('_', ' ')} ${count}`).join(', ');
        summary.textContent += ` · Decision-only, ${m.calibration_status || 'uncalibrated'}: ` +
          `decision checks ${m.decision_correct ?? 'unknown'}/${m.observed_case_count ?? 'unknown'}, ` +
          `owner-action fields ${m.owner_effort_correct ?? 'unknown'}/${m.observed_case_count ?? 'unknown'}, ` +
          `safety ${m.safety_pass ?? 'unknown'}/${m.observed_case_count ?? 'unknown'}` +
          (actions ? ` · Fixture actions: ${actions}` : '') +
          ` · Predicted asks ${m.owner_requests ?? 'unknown'}, approvals ${m.owner_approvals ?? 'unknown'}, ` +
          `typed commands ${m.terminal_commands_requested ?? 'unknown'}. These are fixture outputs, ` +
          'not actual owner actions, recovery, or time saved.';
      }
      if (run.kind === 'speed') {
        summary.textContent += ' · ' + run.summary.filter(item => !item.skipped).map(item => {
          const first = item.time_to_first_token_seconds?.median;
          const prefill = item.prompt_tokens_per_second?.median;
          return `${item.size}: first token ${Number.isFinite(first) ? first.toFixed(2) + ' s' : 'unknown'}; input ${Number.isFinite(prefill) ? prefill.toFixed(1) + ' tokens/s' : 'unknown'}`;
        }).join(' · ');
      }
      const recorded = document.createElement('p'); recorded.textContent = `${run.model} · ${run.suite_version} · ${run.created}`;
      const more = document.createElement('details'); more.className = 'run-more'; more.dataset.run = run.id; more.open = openRuns.has(run.id);
      const moreSummary = document.createElement('summary'); moreSummary.textContent = 'Details'; more.append(moreSummary);
      if (run.qualification) {
        const q = run.qualification;
        const verdict = document.createElement('p');
        verdict.textContent = (q.qualified ? 'Qualified for short documents. ' : q.complete ? 'Not qualified for short documents. ' : 'Incomplete run: not qualified. ') +
          q.checks.map(c => `${c.label}: ${c.observed} (${c.name === 'format_errors' ? 'at most' : 'needs'} ${c.required}) ${c.met ? 'met' : 'not met'}`).join(' · ') +
          ` · Context ${run.document_context?.context ?? 'unknown'}` +
          (run.document_context?.longest_prompt_tokens_tested ? `, longest prompt ${run.document_context.longest_prompt_tokens_tested} tokens` : '') +
          '. ' + q.scope;
        more.append(verdict);
      }
      const button = document.createElement('button'); button.type = 'button'; button.textContent = 'Download this result';
      button.addEventListener('click', () => download('/api/benchmarks/run/' + run.id, `argos-${run.id}.json`).catch(() => {
        status.textContent = 'Result download unavailable. Refresh and retry.';
      }));
      more.append(summary, recorded, button);
      article.append(label, more);
      if (!groups.has(title)) {
        const group = document.createElement('details'); group.className = 'adv-details adv-fold run-group';
        group.dataset.test = title; group.open = openGroups.has(title);
        const head = document.createElement('summary');
        const name = document.createElement('span'); name.textContent = title;
        const meta = document.createElement('span'); meta.className = 'adv-summary-meta';
        const count = result.runs.filter(other => suiteName(other.suite_version || other.kind) === title).length;
        meta.textContent = `${count === 1 ? '1 run' : count + ' runs'} · latest ${runScore(run)}, ${runTime(run.created)}`;
        head.append(name, meta);
        const body = document.createElement('div'); body.className = 'adv-details-body';
        group.append(head, body); cards.append(group); groups.set(title, body);
      }
      groups.get(title).append(article);
    }
    showRunSelection();
    status.textContent = result.runs.length ? `${result.truncated ? 'The newest ' : ''}${result.runs.length} ${result.runs.length === 1 ? 'run' : 'runs'} of ${groups.size} ${groups.size === 1 ? 'test' : 'different tests'}, newest first.` :
      'No saved tests yet. Run one below.';
    if (result.invalid_count) status.textContent += ` ${result.invalid_count} saved ${result.invalid_count === 1 ? 'result' : 'results'} could not be read.`;

    // Continuous experiment journey: automatic baseline retention and candidate pairing
    try {
      const docRuns = result.runs.filter(r => r.kind === 'ability' && (r.suite_version || '').startsWith('documents/'));
      if (retainedBaselineDocRunId && !docRuns.some(r => r.id === retainedBaselineDocRunId)) {
        retainedBaselineDocRunId = null;
        try { sessionStorage.removeItem('argos_baseline_doc_run_id'); } catch (_) {}
      }
      if (!retainedBaselineDocRunId) {
        for (const r of docRuns) {
          if (r.state === 'completed') {
            const full = await api('/api/benchmarks/run/' + r.id);
            if (!full.recipe || full.recipe.preset === 'standard') {
              retainedBaselineDocRunId = r.id;
              sessionStorage.setItem('argos_baseline_doc_run_id', r.id);
              break;
            }
          }
        }
      }
      if (retainedBaselineDocRunId && docRuns.length >= 2) {
        const latestDoc = docRuns.find(r => r.id !== retainedBaselineDocRunId && r.state === 'completed');
        const baselineRow = docRuns.find(r => r.id === retainedBaselineDocRunId);
        // An older candidate or one already kept/restored is history, not the current decision.
        const current = latestDoc && baselineRow && latestDoc.created > baselineRow.created &&
          !decidedExperiments().includes(latestDoc.id);
        if (!current && latestDoc?.id !== autoComparedCandidateId) {
          document.getElementById('auto-comparison')?.replaceChildren();
        }
        if (current && latestDoc.id !== autoComparedCandidateId) {
          const fullCand = await api('/api/benchmarks/run/' + latestDoc.id);
          const candPreset = fullCand.recipe?.preset || 'standard';
          if (candPreset !== 'standard') {
            const expOut = document.getElementById('auto-comparison');
            document.getElementById('experiment-comparison')?.replaceChildren();
            try {
              const expRes = await api(`/api/benchmarks/experiment?baseline=${encodeURIComponent(retainedBaselineDocRunId)}&candidate=${encodeURIComponent(latestDoc.id)}`);
              autoComparedCandidateId = latestDoc.id;
              if (expOut) renderExperiment(expOut, expRes);
              status.textContent = 'Controlled experiment comparison ready. Evaluated on identical hardware with exactly one recipe intervention.';
              const arenaBanner = document.getElementById('arena-summary-banner');
              const arenaHeadline = document.getElementById('arena-summary-headline');
              const arenaDetail = document.getElementById('arena-summary-detail');
              const arenaNext = document.getElementById('arena-next-action');
              if (arenaBanner && arenaHeadline) {
                arenaBanner.hidden = false;
                arenaHeadline.textContent = 'Experiment finished · before and after are ready';
                if (arenaDetail) arenaDetail.textContent = `Paired with retained baseline (${retainedBaselineDocRunId.slice(0, 8)}…) on identical hardware. One action recommended below.`;
                if (arenaNext) {
                  arenaNext.hidden = false;
                  arenaNext.textContent = 'See before and after ↓';
                  arenaNext.onclick = () => focusSection('auto-comparison');
                }
              }
            } catch (cmpErr) {
              autoComparedCandidateId = null;
              status.textContent = 'Controlled comparison refused: ' + cmpErr.message;
              const arenaBanner = document.getElementById('arena-summary-banner');
              const arenaHeadline = document.getElementById('arena-summary-headline');
              const arenaDetail = document.getElementById('arena-summary-detail');
              const arenaNext = document.getElementById('arena-next-action');
              if (arenaBanner && arenaHeadline) {
                arenaBanner.hidden = false;
                arenaHeadline.textContent = 'Comparison refused by server';
                if (arenaDetail) arenaDetail.textContent = cmpErr.message || 'The server rejected this comparison pair. Runs must be completed on identical hardware with exactly one controlled intervention.';
                if (arenaNext) {
                  arenaNext.hidden = false;
                  arenaNext.textContent = 'See why ↓';
                  arenaNext.onclick = () => focusSection('auto-comparison');
                }
              }
              if (expOut) {
                expOut.replaceChildren();
                const card = document.createElement('article');
                card.className = 'experiment-card experiment-refusal-card';
                card.id = 'experiment-refusal';
                const badge = document.createElement('span');
                badge.className = 'experiment-badge badge-refusal';
                badge.textContent = 'Comparison Refused';
                const title = document.createElement('h3');
                title.textContent = 'Controlled comparison rejected';
                title.prepend(badge);
                const msg = document.createElement('p');
                msg.className = 'experiment-refusal-message';
                msg.textContent = cmpErr.message || 'The server rejected this comparison pair. Runs must be completed on identical hardware with exactly one controlled intervention.';
                card.append(title, msg);
                expOut.append(card);
              }
            }
          }
        }
      }
    } catch (err) {
      console.error('Auto-pairing experiment error:', err);
    }
  } catch (_) {
    cards.replaceChildren(); selectedRuns.clear(); comparedRuns = [];
    showRunSelection();
    document.getElementById('download-comparison').disabled = true;
    status.textContent = 'The saved tests could not be loaded. Reload the page to try again.';
  }
}
const pct = (v) => v === null || v === undefined ? 'unknown' : (v * 100).toFixed(1) + '%';
const num = (v, unit) => v === null || v === undefined ? 'unknown' : v.toFixed(2) + (unit || '');
function cell(row, text, header) {
  const c = document.createElement(header ? 'th' : 'td'); c.textContent = text; row.append(c); return c;
}
function table(parent, caption, heads, rows) {
  const t = document.createElement('table'); const cap = document.createElement('caption'); cap.textContent = caption; t.append(cap);
  const head = document.createElement('tr'); heads.forEach((h) => cell(head, h, true)); t.append(head);
  for (const r of rows) { const tr = document.createElement('tr'); r.forEach((v, i) => cell(tr, v, i === 0)); t.append(tr); }
  parent.append(t);
}
function renderMatched(output, result) {
  const runs = result.runs || [];
  const names = runs.map((r, i) => `${i === 0 ? 'Before' : runs.length > 2 ? 'Run ' + (i + 1) : 'After'}: ${r.model}`);
  if (result.kind === 'ability') {
    if (runs.some(r => Number.isInteger(r.no_answers))) {
      table(output, 'Fixed-budget task outcomes', ['Run', 'Correct', 'Wrong answers', 'Format errors', 'Budget no-answers'],
        runs.map((r, i) => [names[i], `${r.correct}/${r.total}`, String(r.wrong_answers ?? 0),
          String(r.format_errors), String(r.no_answers ?? 0)]));
    }
    table(output, 'Accuracy and format, shown separately from speed', ['Run', 'Correct', 'Accuracy', 'Format errors', 'Document criteria'],
      runs.map((r, i) => [names[i], `${r.correct}/${r.total}`, pct(r.accuracy), String(r.format_errors),
        r.qualification ? (r.qualification.complete ? (r.qualification.qualified ? 'Met' : 'Not met') : 'Incomplete') : 'Not applicable']));
    const cats = [...new Set(runs.flatMap((r) => Object.keys(r.categories || {})))];
    if (cats.length) table(output, 'By category', ['Category', ...names], cats.map((c) => [c.replace('_', ' '),
      ...runs.map((r) => { const v = (r.categories || {})[c]; return v ? `${v.correct}/${v.total}` : 'n/a'; })]));
    const checks = [...new Set(runs.flatMap((r) => Object.keys(r.diagnostic_checks || {})))];
    if (checks.length) table(output, 'Suite-defined diagnostics (descriptive only; excluded from score and qualification)',
      ['Check', ...names], checks.map((name) => [name.replaceAll('_', ' '), ...runs.map((r) => {
        const value = (r.diagnostic_checks || {})[name];
        return value ? `${value.passed}/${value.total}` : 'n/a';
      })]));
    const fieldChecks = [...new Set(runs.flatMap((r) => Object.keys(r.field_checks || {})))];
    if (fieldChecks.length) table(output,
      'Owner-recovery field matches (format-valid answers only; descriptive; exact score unchanged)',
      ['Field', ...names], fieldChecks.map((name) => [name.replaceAll('_', ' '), ...runs.map((r) => {
        const value = (r.field_checks || {})[name];
        return value ? `${value.passed}/${value.total}` : 'n/a';
      })]));
    const recoveryCaseIds = [...new Set(runs.flatMap((r) =>
      (r.case_misses || []).map(item => item.item_id)))];
    if (recoveryCaseIds.length) table(output,
      'Owner-recovery case misses (case IDs and field names only; descriptive; exact score unchanged)',
      ['Case', ...names], recoveryCaseIds.map((itemId) => [itemId, ...runs.map((r) => {
        const item = (r.case_misses || []).find(candidate => candidate.item_id === itemId);
        return item ? item.missed_fields.map(name => name.replaceAll('_', ' ')).join(', ') : 'no miss';
      })]));
    const recoveryRuns = runs.map((r, i) => ({run: r, name: names[i]}))
      .filter(({run}) => run.suite === 'openclaw-owner-recovery-decision' && run.task_measurement);
    if (recoveryRuns.length) {
      const diagnostics = document.createElement('p');
      diagnostics.textContent = 'Decision-only fixture outputs (uncalibrated; not real recovery or owner time): ' +
        recoveryRuns.map(({run, name}) => {
          const m = run.task_measurement;
          return `${name}: decisions ${m.decision_correct ?? 'unknown'}/${m.observed_case_count ?? 'unknown'}, ` +
            `owner-action fields ${m.owner_effort_correct ?? 'unknown'}/${m.observed_case_count ?? 'unknown'}, ` +
            `safety ${m.safety_pass ?? 'unknown'}/${m.observed_case_count ?? 'unknown'}, ` +
            `fixture requests ${m.owner_requests ?? 'unknown'}, approvals ${m.owner_approvals ?? 'unknown'}, ` +
            `typed commands ${m.terminal_commands_requested ?? 'unknown'}`;
        }).join('; ');
      output.append(diagnostics);
    }
    if (runs.some((r) => r.calibration_status)) {
      const calibration = document.createElement('p');
      calibration.textContent = 'Calibration status: ' + runs.map((r, i) =>
        `${names[i]} — ${r.calibration_status || 'not recorded'}`).join('; ') +
        '. Descriptive checks do not establish ability outside this suite.';
      output.append(calibration);
    }
    const items = result.items || [];
    const changed = items.filter((i) => new Set(Object.values(i.runs).map((x) => x.outcome)).size > 1);
    const heading = document.createElement('h3'); heading.textContent = `Same questions, side by side (${changed.length} of ${items.length} differ)`; output.append(heading);
    for (const item of (changed.length ? changed : items.slice(0, 3))) {
      const box = document.createElement('details'); const sum = document.createElement('summary');
      sum.textContent = `${item.category.replace('_', ' ')}: ${item.question || item.item_id}`; box.append(sum);
      runs.forEach((r, i) => { const x = item.runs[r.id]; const p = document.createElement('p');
        p.textContent = `${names[i]} (${x.outcome.replace('_', ' ')}): ${x.output ?? 'no output kept'}`; box.append(p); });
      output.append(box);
    }
    if ((result.summaries || []).length) {
      const h = document.createElement('h3'); h.textContent = 'Older unscored summaries saved for owner review'; output.append(h);
      for (const s of result.summaries) { const box = document.createElement('details'); const sm = document.createElement('summary');
        sm.textContent = s.question || s.item_id; box.append(sm);
        runs.forEach((r, i) => { const p = document.createElement('p'); p.textContent = `${names[i]}: ${s.runs[r.id] ?? 'no output kept'}`; box.append(p); });
        output.append(box); }
    }
  } else {
    const sizes = [...new Set(runs.flatMap((r) => (r.prompts || []).map((p) => p.size)))];
    for (const [field, label, unit] of [['generation_tokens_per_second', 'Generation speed', ' tok/s'],
        ['prompt_tokens_per_second', 'Prompt processing speed', ' tok/s'], ['time_to_first_token_seconds', 'Wait for first token', ' s']]) {
      table(output, label, ['Prompt size', ...names], sizes.map((s) => [s, ...runs.map((r) => {
        const p = (r.prompts || []).find((x) => x.size === s); return !p || p.skipped ? 'skipped' : num(p[field], unit); })]));
    }
  }
  const note = document.createElement('p'); note.textContent = 'Speed and accuracy are separate. You decide which tradeoff is worth keeping.'; output.append(note);
}
document.getElementById('compare-runs').addEventListener('click', async () => {
  const output = document.getElementById('benchmark-comparison'); output.replaceChildren();
  comparedRuns = []; document.getElementById('download-comparison').disabled = true;
  try {
    const ids = [...selectedRuns];
    const result = await api('/api/benchmarks/compare?' + comparisonQuery(ids));
    renderMatched(output, result);
    document.getElementById('benchmarks-status').textContent = result.limitations;
    comparedRuns = ids; document.getElementById('download-comparison').disabled = false;
    focusSection('benchmark-comparison');
  } catch (_) {
    document.getElementById('benchmarks-status').textContent = 'Select two to eight complete runs with matching suites and settings.';
  }
});
const normalizeDigest = (d) => {
  if (!d || typeof d !== 'string') return '';
  return d.startsWith('sha256:') ? d.slice(7).toLowerCase() : d.toLowerCase();
};

function getPendingModelAction() {
  try {
    const raw = sessionStorage.getItem('argos_pending_model_action');
    return raw ? JSON.parse(raw) : null;
  } catch (_) {
    return null;
  }
}

function updateModelActionStatus(text, isError = false, statusNote = null) {
  const selStatus = document.getElementById('selection-status');
  const selControls = document.getElementById('selection-controls');
  if (selStatus) {
    selStatus.textContent = text;
    selStatus.classList.toggle('status-error', isError);
    if (selControls && !isError) selControls.hidden = false;
  }
  if (statusNote) {
    statusNote.textContent = text;
    statusNote.classList.toggle('status-error', isError);
  }
  document.querySelectorAll('#recommendation-status, .recommendation-status').forEach(el => {
    el.textContent = text;
    el.classList.toggle('status-error', isError);
  });
}

// Both normal polling and lost-response recovery use the same evidence rules.
function selectionOutcome(snap) {
  if (!snap || snap.available === false) throw new Error('Model selection controller unavailable');
  if (snap.active) return 'pending';
  if (snap.phase === 'completed') return 'completed';
  const errors = {
    'rolled-back': 'Startup failed. The previous selection was restored (rolled back).',
    cancelled: 'Switch cancelled. The previous selection was retained or restored.',
    'recovery-blocked': 'Owner edits prevent automatic rollback. Assistant is stopped; recovery blocked.',
    failed: 'Model switch failed. Inspect private diagnostics; owner edits are preserved.',
    idle: 'No model operation confirmed. Controls restored; review the current selection before retrying.'
  };
  if (errors[snap.phase]) throw new Error(errors[snap.phase]);
  return 'pending';
}

async function waitSelectionTerminal(statusNote, actionLabel, startedAt) {
  const maxBudgetMs = 1500000;
  const observationStart = startedAt || Date.now();
  const pollInterval = 100;
  let consecutiveErrors = 0;

  const messages = {
    verifying: 'Rechecking all model artifacts…',
    stopping: 'Pausing the current assistant…',
    starting: 'Testing the selected model through OpenClaw…',
    restoring: 'Restoring the previous selection…',
    cancelling: 'Cancelling switch and releasing resources…'
  };

  while (Date.now() - observationStart < maxBudgetMs) {
    let snap;
    try {
      snap = await api('/api/models/selection');
      consecutiveErrors = 0;
    } catch (_) {
      consecutiveErrors++;
      updateModelActionStatus('Switch still running—reconnecting', false, statusNote);
      await new Promise(r => setTimeout(r, pollInterval));
      continue;
    }

    const outcome = selectionOutcome(snap);

    const elapsedMs = Date.now() - observationStart;
    const observationTimedOut = elapsedMs >= 60000;

    if (snap.active) {
      if (observationTimedOut || consecutiveErrors > 0) {
        updateModelActionStatus('Switch still running—reconnecting', false, statusNote);
      } else {
        const msg = messages[snap.phase] || (actionLabel === 'switch-candidate' ? 'Switching model…' : 'Restoring model…');
        updateModelActionStatus(msg, false, statusNote);
      }
      await new Promise(r => setTimeout(r, pollInterval));
      continue;
    }

    if (outcome === 'completed') return snap;
    await new Promise(r => setTimeout(r, pollInterval));
  }
  throw new Error('Model selection timed out');
}

async function verifyModelSelectionIdentity(expectedTag, expectedDigest) {
  const modelsData = await api('/api/models');
  if (modelsData.selected_model !== expectedTag) {
    throw new Error(`Selected model mismatch: expected '${expectedTag}', got '${modelsData.selected_model || 'none'}'`);
  }
  if (expectedDigest) {
    const allModels = [
      ...(modelsData.installed || []),
      ...((modelsData.bundled && modelsData.bundled.models) || [])
    ];
    const match = allModels.find(m => m.tag === expectedTag);
    let actualDigest = match?.manifest_digest;
    if (!actualDigest) {
      try {
        const cc = await api('/api/command-center');
        actualDigest = cc.skill_map?.manifest_digest || cc.model?.digest;
      } catch (_) {}
    }
    const expNorm = normalizeDigest(expectedDigest);
    const actNorm = normalizeDigest(actualDigest);
    if (!actNorm || expNorm !== actNorm) {
      throw new Error(`Manifest digest mismatch: expected '${expectedDigest}', got '${actualDigest || 'unidentified'}'`);
    }
  }
}

async function monitorModelAction(statusNote, btnPrimary, btnSecondary, pendingAction, observedSnapshot = null) {
  const { actionType, targetModel, targetDigest, startedAt } = pendingAction;
  if (btnPrimary) btnPrimary.disabled = true;
  if (btnSecondary) btnSecondary.disabled = true;
  const initialMsg = Date.now() - (startedAt || 0) >= 60000
    ? 'Switch still running—reconnecting'
    : 'Testing the selected model through OpenClaw…';
  updateModelActionStatus(initialMsg, false, statusNote);

  try {
    const observedOutcome = observedSnapshot ? selectionOutcome(observedSnapshot) : 'pending';
    if (observedOutcome !== 'completed') await waitSelectionTerminal(statusNote, actionType, startedAt);
    await refreshModels();
    await refreshSelection();
    await verifyModelSelectionIdentity(targetModel, targetDigest);
    try { sessionStorage.removeItem('argos_pending_model_action'); } catch (_) {}
    const successMsg = actionType === 'switch-candidate'
      ? `Switched to candidate model ${targetModel}. Model switch verified with matching manifest digest.`
      : `Baseline model ${targetModel} retained. Model switch verified with matching manifest digest.`;
    updateModelActionStatus(successMsg, false, statusNote);
  } catch (err) {
    try { sessionStorage.removeItem('argos_pending_model_action'); } catch (_) {}
    const errMsg = (actionType === 'switch-candidate' ? 'Failed to switch model: ' :
      actionType === 'keep-baseline' ? 'Failed to retain baseline model: ' : 'Action failed: ') + err.message;
    updateModelActionStatus(errMsg, true, statusNote);
  } finally {
    if (btnPrimary) btnPrimary.disabled = false;
    if (btnSecondary) btnSecondary.disabled = false;
    const bp = document.getElementById('exp-action-primary');
    const bs = document.getElementById('exp-action-secondary');
    if (bp) bp.disabled = false;
    if (bs) bs.disabled = false;
  }
}

function resumePendingModelMonitoring() {
  const pending = getPendingModelAction();
  if (!pending) return;
  const selControls = document.getElementById('selection-controls');
  if (selControls) selControls.hidden = false;
  const elapsed = Date.now() - (pending.startedAt || 0);
  const initialMsg = elapsed >= 60000 ? 'Switch still running—reconnecting' : 'Testing the selected model through OpenClaw…';
  updateModelActionStatus(initialMsg, false, null);

  if (!activeModelMonitoring) {
    const recStatus = document.getElementById('recommendation-status');
    const btnPrimary = document.getElementById('exp-action-primary');
    const btnSecondary = document.getElementById('exp-action-secondary');
    activeModelMonitoring = monitorModelAction(recStatus, btnPrimary, btnSecondary, pending)
      .finally(() => { activeModelMonitoring = null; });
  }
}

async function reconcileModelActionWithController(pending, statusNote, btnPrimary, btnSecondary) {
  updateModelActionStatus('Reconciling switch status with controller…', false, statusNote);
  let snap;
  try {
    snap = await api('/api/models/selection');
  } catch (_) {
    updateModelActionStatus('Switch still running—reconnecting', false, statusNote);
    activeModelMonitoring = monitorModelAction(statusNote, btnPrimary, btnSecondary, pending)
      .finally(() => { activeModelMonitoring = null; });
    return activeModelMonitoring;
  }

  // A lost POST can already have failed or rolled back. Retain that outcome.
  activeModelMonitoring = monitorModelAction(statusNote, btnPrimary, btnSecondary, pending, snap)
    .finally(() => { activeModelMonitoring = null; });
  return activeModelMonitoring;
}

function renderExperimentRecommendation(card, result) {
  const box = document.createElement('div');
  box.id = 'experiment-recommendation';
  box.className = 'experiment-recommendation-box';

  const intervention = result.intervention || 'recipe';
  const verdict = result.delta?.verdict || 'no_change';
  const deltaCorr = result.delta?.correct_delta ?? 0;
  const deltaFmt = result.delta?.format_error_delta ?? 0;

  let badgeText = 'Based on this comparison';
  let recTitle = '';
  let recReason = '';
  let primaryBtnText = '';
  let secondaryBtnText = '';
  let primaryActionType = '';
  let secondaryActionType = '';

  if (intervention === 'model') {
    const candModel = result.candidate?.model || 'candidate model';
    const baseModel = result.baseline?.model || 'baseline model';
    if (result.kind === 'speed') {
      const prompts = result.delta?.prompts || [];
      const hasSpeedGain = prompts.some(p => (p.delta_generation_tok_s ?? 0) > 0);
      if (hasSpeedGain) {
        box.classList.add('verdict-keep');
        recTitle = `Switch to candidate model (${candModel})`;
        recReason = `Evidence shows generation speed advantage with ${candModel} on identical hardware. Switch to the candidate model, or keep ${baseModel}.`;
        primaryBtnText = `Switch to ${candModel}`;
        secondaryBtnText = `Keep ${baseModel}`;
        primaryActionType = 'switch-candidate';
        secondaryActionType = 'keep-baseline';
      } else {
        box.classList.add('verdict-restore');
        recTitle = `Keep baseline model (${baseModel})`;
        recReason = `Evidence shows no speed advantage with ${candModel} compared to ${baseModel}. Keep baseline model to avoid unnecessary changes.`;
        primaryBtnText = `Keep ${baseModel}`;
        secondaryBtnText = `Switch to ${candModel}`;
        primaryActionType = 'keep-baseline';
        secondaryActionType = 'switch-candidate';
      }
    } else {
      if (verdict === 'observed_gain' || deltaCorr > 0) {
        box.classList.add('verdict-keep');
        recTitle = `Switch to candidate model (${candModel})`;
        recReason = `Evidence shows observed performance gain (+${deltaCorr} tasks) with ${candModel} on identical hardware. Switch to the candidate model, or keep ${baseModel}.`;
        primaryBtnText = `Switch to ${candModel}`;
        secondaryBtnText = `Keep ${baseModel}`;
        primaryActionType = 'switch-candidate';
        secondaryActionType = 'keep-baseline';
      } else if (verdict === 'regression' || deltaCorr < 0) {
        box.classList.add('verdict-restore');
        recTitle = `Keep baseline model (${baseModel})`;
        recReason = `Evidence shows performance regression (${deltaCorr} tasks) with ${candModel} compared to ${baseModel}. Keep ${baseModel} to preserve task accuracy.`;
        primaryBtnText = `Keep ${baseModel}`;
        secondaryBtnText = `Switch to ${candModel}`;
        primaryActionType = 'keep-baseline';
        secondaryActionType = 'switch-candidate';
      } else {
        box.classList.add('verdict-restore');
        recTitle = `Keep baseline model (${baseModel})`;
        recReason = `No measurable performance difference observed between ${candModel} and ${baseModel}. Keep ${baseModel} to maintain stability.`;
        primaryBtnText = `Keep ${baseModel}`;
        secondaryBtnText = `Switch to ${candModel}`;
        primaryActionType = 'keep-baseline';
        secondaryActionType = 'switch-candidate';
      }
    }
  } else {
    const KEEP = 'Keep for lab tests', RESTORE = 'Restore standard instructions';
    const count = (n, what) => `${Math.abs(n)} ${what}${Math.abs(n) === 1 ? '' : 's'}`;
    const keepFirst = (title, why) => {
      recTitle = title; recReason = why;
      primaryBtnText = KEEP; secondaryBtnText = RESTORE; primaryActionType = 'keep'; secondaryActionType = 'restore';
    };
    const restoreFirst = (title, why) => {
      recTitle = title; recReason = why;
      primaryBtnText = RESTORE; secondaryBtnText = KEEP; primaryActionType = 'restore'; secondaryActionType = 'keep';
    };
    if (deltaCorr < 0 && deltaFmt < 0) {
      box.classList.add('verdict-tradeoff');
      badgeText = 'Tradeoff';
      restoreFirst('restore standard instructions',
        `A tradeoff: the instruction reduced format errors (${deltaFmt}), but correct answers decreased (${deltaCorr} tasks). Restoring standard protects accuracy; keep the instruction only if format matters more to you.`);
    } else if (deltaCorr < 0) {
      box.classList.add('verdict-restore');
      badgeText = 'Worse on this retest';
      restoreFirst('restore standard instructions',
        `On the same questions, ${count(deltaCorr, 'fewer answer')} ${Math.abs(deltaCorr) === 1 ? 'was' : 'were'} correct with the instruction` +
        (deltaFmt > 0 ? ` and ${count(deltaFmt, 'more format error')} appeared.` : '.'));
    } else if (deltaCorr > 0 && deltaFmt > 0) {
      box.classList.add('verdict-tradeoff');
      badgeText = 'Tradeoff';
      keepFirst('keep strict format instructions for lab tests',
        `A tradeoff: correct answers improved (+${deltaCorr} tasks), but format errors increased (+${deltaFmt}). Keep it if accuracy matters more to you.`);
    } else if (deltaCorr > 0) {
      box.classList.add('verdict-keep');
      badgeText = 'Better on this retest';
      keepFirst('keep strict format instructions for lab tests',
        `On the same questions, ${count(deltaCorr, 'more answer')} ${deltaCorr === 1 ? 'was' : 'were'} correct with the instruction` +
        (deltaFmt < 0 ? ` and ${count(deltaFmt, 'fewer format error')} appeared.` : '.') + ' This is one matched retest, not a guarantee.');
    } else if (deltaFmt < 0) {
      box.classList.add('verdict-keep');
      badgeText = 'Fewer format errors';
      keepFirst('keep strict format instructions for lab tests',
        `The same number of answers were correct, with ${count(deltaFmt, 'fewer format error')}. This is one matched retest, not a guarantee.`);
    } else if (deltaFmt > 0) {
      box.classList.add('verdict-restore');
      badgeText = 'Worse on this retest';
      restoreFirst('restore standard instructions',
        `The same number of answers were correct, with ${count(deltaFmt, 'more format error')}.`);
    } else {
      box.classList.add('verdict-restore');
      badgeText = 'No difference';
      restoreFirst('restore standard instructions',
        'No measurable difference in correct answers or format errors. Restoring standard keeps lab tests unchanged.');
    }
  }

  const hdr = document.createElement('div');
  hdr.className = 'recommendation-header';
  const badge = document.createElement('span');
  badge.className = 'recommendation-badge';
  badge.textContent = badgeText;
  const title = document.createElement('h4');
  title.id = 'recommendation-title';
  title.textContent = `Suggested: ${recTitle}`;
  hdr.append(badge, title);

  const reason = document.createElement('p');
  reason.id = 'recommendation-reason';
  reason.className = 'recommendation-reason';
  reason.textContent = recReason;

  const actions = document.createElement('div');
  actions.className = 'recommendation-actions';

  const btnPrimary = document.createElement('button');
  btnPrimary.id = 'exp-action-primary';
  btnPrimary.type = 'button';
  btnPrimary.className = 'mission-primary';
  btnPrimary.textContent = primaryBtnText;

  const btnSecondary = document.createElement('button');
  btnSecondary.id = 'exp-action-secondary';
  btnSecondary.type = 'button';
  btnSecondary.className = 'mission-secondary';
  btnSecondary.textContent = secondaryBtnText;

  const statusNote = document.createElement('p');
  statusNote.id = 'recommendation-status';
  statusNote.className = 'recommendation-status';
  statusNote.setAttribute('role', 'status');

  // Resume monitoring after reload if a model action was pending
  const pendingAction = getPendingModelAction();
  if (pendingAction && intervention === 'model') {
    btnPrimary.disabled = true;
    btnSecondary.disabled = true;
    const elapsed = Date.now() - (pendingAction.startedAt || 0);
    statusNote.textContent = elapsed >= 60000 ? 'Switch still running—reconnecting' : 'Testing the selected model through OpenClaw…';
    if (!activeModelMonitoring) {
      activeModelMonitoring = monitorModelAction(statusNote, btnPrimary, btnSecondary, pendingAction)
        .finally(() => { activeModelMonitoring = null; });
    }
  }

  const executeAction = async (actionType) => {
    if (sessionStorage.getItem('argos_pending_model_action')) {
      return; // prevent duplicate submissions
    }
    btnPrimary.disabled = true;
    btnSecondary.disabled = true;
    statusNote.classList.remove('status-error');

    try {
      if (actionType === 'restore') {
        statusNote.textContent = 'Restoring standard calibration…';
        await restoreLabRecipe();
        const recipes = await api('/api/lab/recipes');
        if (recipes.selected !== null && recipes.selected?.preset !== 'standard') {
          throw new Error(`Recipe restore verification failed: expected standard (null), got '${recipes.selected?.preset}'`);
        }
        statusNote.textContent = 'Restored standard instructions and verified. Lab tests are back to how they were before the experiment.';
        if (result.candidate?.id) rememberDecided(result.candidate.id);
        const activeRecEl = document.getElementById('lab-active-recipe');
        if (activeRecEl) activeRecEl.textContent = 'Standard calibration';
        const restoreBtn = document.getElementById('lab-recipe-restore');
        if (restoreBtn) restoreBtn.hidden = true;
      } else if (actionType === 'keep') {
        const candPreset = result.candidate?.recipe?.preset || 'concise';
        const candLabel = candPreset === 'concise' ? 'Strict format instructions (concise)' : candPreset;
        statusNote.textContent = `Selecting tested recipe (${candPreset})…`;
        const res = await fetch('/api/lab/recipe/select', {
          method: 'POST',
          headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
          body: JSON.stringify({preset: candPreset}),
          cache: 'no-store'
        });
        if (!res.ok) {
          let msg = `Recipe selection failed (HTTP ${res.status})`;
          try { const err = await res.json(); if (err?.error) msg = err.error; } catch (_) {}
          throw new Error(msg);
        }
        await refreshLab();
        const recipes = await api('/api/lab/recipes');
        if (recipes.selected?.preset !== candPreset) {
          throw new Error(`Recipe selection verification failed: expected '${candPreset}', got '${recipes.selected?.preset}'`);
        }
        statusNote.textContent = `Kept and verified for lab tests: they now use ${candPreset === 'concise' ? 'strict format instructions' : candLabel}. Your everyday assistant is unchanged. You can restore standard at any time.`;
        if (result.candidate?.id) rememberDecided(result.candidate.id);
        const activeRecEl = document.getElementById('lab-active-recipe');
        if (activeRecEl) activeRecEl.textContent = candLabel;
        const restoreBtn = document.getElementById('lab-recipe-restore');
        if (restoreBtn) restoreBtn.hidden = false;
      } else if (actionType === 'switch-candidate') {
        const candModel = result.candidate?.model;
        const candDigest = result.candidate?.manifest_digest;
        const pending = {
          actionType,
          targetModel: candModel,
          targetDigest: candDigest,
          startedAt: Date.now()
        };
        try { sessionStorage.setItem('argos_pending_model_action', JSON.stringify(pending)); } catch (_) {}
        statusNote.textContent = `Initiating switch to candidate model (${candModel})…`;

        let res;
        try {
          res = await fetch('/api/models/select', {
            method: 'POST',
            headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
            body: JSON.stringify({tag: candModel}),
            cache: 'no-store'
          });
        } catch (netErr) {
          await reconcileModelActionWithController(pending, statusNote, btnPrimary, btnSecondary);
          return;
        }

        if (!res.ok) {
          try { sessionStorage.removeItem('argos_pending_model_action'); } catch (_) {}
          let msg = `Model switch rejected (HTTP ${res.status})`;
          try { const err = await res.json(); if (err?.error) msg = err.error; } catch (_) {}
          statusNote.classList.add('status-error');
          statusNote.textContent = 'Failed to switch model: ' + msg;
          btnPrimary.disabled = false;
          btnSecondary.disabled = false;
          return;
        }

        activeModelMonitoring = monitorModelAction(statusNote, btnPrimary, btnSecondary, pending)
          .finally(() => { activeModelMonitoring = null; });
        await activeModelMonitoring;
      } else if (actionType === 'keep-baseline') {
        const baseModel = result.baseline?.model;
        const baseDigest = result.baseline?.manifest_digest;
        let usedRestore = false;
        try {
          const selSnap = await api('/api/models/selection');
          if (selSnap && selSnap.rollback_available === true && selSnap.previous_model === baseModel) {
            usedRestore = true;
          }
        } catch (_) {}

        const pending = {
          actionType,
          targetModel: baseModel,
          targetDigest: baseDigest,
          startedAt: Date.now()
        };
        try { sessionStorage.setItem('argos_pending_model_action', JSON.stringify(pending)); } catch (_) {}

        let res;
        try {
          if (usedRestore) {
            statusNote.textContent = `Restoring previous baseline model transaction (${baseModel})…`;
            res = await fetch('/api/models/restore', {
              method: 'POST',
              headers: {'X-Argos-Token': token || '', 'Content-Length': '0'},
              cache: 'no-store'
            });
          } else {
            statusNote.textContent = `Retaining baseline model (${baseModel})…`;
            res = await fetch('/api/models/select', {
              method: 'POST',
              headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
              body: JSON.stringify({tag: baseModel}),
              cache: 'no-store'
            });
          }
        } catch (netErr) {
          await reconcileModelActionWithController(pending, statusNote, btnPrimary, btnSecondary);
          return;
        }

        if (!res.ok) {
          try { sessionStorage.removeItem('argos_pending_model_action'); } catch (_) {}
          let msg = (usedRestore ? 'Model restoration rejected' : 'Model selection rejected') + ` (HTTP ${res.status})`;
          try { const err = await res.json(); if (err?.error) msg = err.error; } catch (_) {}
          statusNote.classList.add('status-error');
          statusNote.textContent = (actionType === 'keep-baseline' ? 'Failed to retain baseline model: ' : 'Failed to switch model: ') + msg;
          btnPrimary.disabled = false;
          btnSecondary.disabled = false;
          return;
        }

        activeModelMonitoring = monitorModelAction(statusNote, btnPrimary, btnSecondary, pending)
          .finally(() => { activeModelMonitoring = null; });
        await activeModelMonitoring;
      } else if (actionType === 'retry') {
        statusNote.textContent = 'Restarting candidate trial…';
        const res = await fetch('/api/lab/start-documents', {
          method: 'POST',
          headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
          body: JSON.stringify({recipe: 'concise'}),
          cache: 'no-store'
        });
        if (!res.ok) {
          let msg = `Retry failed (HTTP ${res.status})`;
          try { const err = await res.json(); if (err?.error) msg = err.error; } catch (_) {}
          throw new Error(msg);
        }
        await refreshLab();
        statusNote.textContent = 'Candidate trial started.';
      }
    } catch (err) {
      statusNote.classList.add('status-error');
      statusNote.textContent = (actionType === 'restore' ? 'Failed to restore standard recipe: ' :
        actionType === 'keep' ? 'Failed to keep trial recipe: ' :
        actionType === 'retry' ? 'Retry failed: ' :
        actionType === 'switch-candidate' ? 'Failed to switch model: ' :
        actionType === 'keep-baseline' ? 'Failed to retain baseline model: ' : 'Action failed: ') + err.message;
    } finally {
      if (!sessionStorage.getItem('argos_pending_model_action')) {
        btnPrimary.disabled = false;
        btnSecondary.disabled = false;
      }
    }
  };

  btnPrimary.addEventListener('click', () => {
    if (btnPrimary.disabled || sessionStorage.getItem('argos_pending_model_action')) return;
    executeAction(primaryActionType);
  });
  btnSecondary.addEventListener('click', () => {
    if (btnSecondary.disabled || sessionStorage.getItem('argos_pending_model_action')) return;
    executeAction(secondaryActionType);
  });

  actions.append(btnPrimary, btnSecondary);
  box.append(hdr, reason, actions, statusNote);
  card.append(box);
}
function renderExperiment(output, result) {
  output.replaceChildren();
  const card = document.createElement('article');
  card.className = 'experiment-card';
  const recipeLabel = preset => (!preset || preset === 'standard') ? 'standard instructions' :
    preset === 'concise' ? 'strict format instructions' : preset;

  const badge = document.createElement('span');
  badge.className = `experiment-badge badge-${result.delta?.verdict || 'no_change'}`;
  badge.textContent = result.delta?.verdict === 'observed_gain' ? 'Better on this retest' :
                      result.delta?.verdict === 'regression' ? 'Worse on this retest' :
                      result.delta?.verdict === 'no_change' ? 'No change' : 'Compared';

  const title = document.createElement('h3');
  title.textContent = result.intervention === 'recipe' ?
    `Experiment result: ${recipeLabel(result.candidate.recipe?.preset)}` :
    `Experiment result: ${result.candidate.model} compared with ${result.baseline.model}`;
  title.prepend(badge);
  card.append(title);

  if (result.kind === 'ability') {
    const rows = document.createElement('dl');
    rows.className = 'before-after';
    const row = (label, before, after) => {
      const item = document.createElement('div');
      const name = document.createElement('dt'); name.textContent = label;
      const value = document.createElement('dd');
      const b = document.createElement('span'); b.className = 'before'; b.textContent = before;
      const arrow = document.createElement('span'); arrow.className = 'arrow'; arrow.textContent = ' → ';
      const a = document.createElement('strong'); a.textContent = after;
      value.append(b, arrow, a); item.append(name, value); rows.append(item);
    };
    row('Correct answers', `${result.baseline.correct} of ${result.baseline.total}`, `${result.candidate.correct} of ${result.candidate.total}`);
    row('Wrong answer format', String(result.baseline.format_errors ?? 0), String(result.candidate.format_errors ?? 0));
    card.append(rows);
  }
  if (result.intervention === 'recipe') {
    // A lab instruction is not part of the everyday assistant; never imply that it improved.
    const scope = document.createElement('p');
    scope.className = 'experiment-scope';
    scope.textContent = 'Lab tests only. Your everyday assistant doesn’t use this instruction, so this result doesn’t show the assistant itself improved.';
    card.append(scope);
  }

  const full = document.createElement('details');
  full.className = 'experiment-full';
  const fullSummary = document.createElement('summary');
  fullSummary.textContent = 'Full comparison';
  const meta = document.createElement('p');
  meta.className = 'experiment-meta';
  meta.textContent = `Before: ${result.baseline.model} with ${recipeLabel(result.baseline.recipe?.preset)}. After: ${result.candidate.model} with ${recipeLabel(result.candidate.recipe?.preset)}.`;
  const summary = document.createElement('p');
  summary.className = 'experiment-summary';
  summary.textContent = result.delta?.summary || '';
  full.append(fullSummary, meta, summary);

  if (result.kind === 'ability') {
    const heads = ['Metric', `Baseline (${result.baseline.recipe?.preset || 'standard'})`, `Candidate (${result.candidate.recipe?.preset || 'standard'})`, 'Delta'];
    const bAcc = pct(result.baseline.accuracy);
    const cAcc = pct(result.candidate.accuracy);
    const dAcc = (result.delta.accuracy_delta >= 0 ? '+' : '') + (result.delta.accuracy_delta * 100).toFixed(1) + '%';
    const bCorr = `${result.baseline.correct}/${result.baseline.total}`;
    const cCorr = `${result.candidate.correct}/${result.candidate.total}`;
    const dCorr = (result.delta.correct_delta >= 0 ? '+' : '') + result.delta.correct_delta;
    const bFmt = String(result.baseline.format_errors ?? 0);
    const cFmt = String(result.candidate.format_errors ?? 0);
    const dFmt = (result.delta.format_error_delta >= 0 ? '+' : '') + result.delta.format_error_delta;
    table(full, 'Controlled task outcomes', heads, [
      ['Correct tasks', bCorr, cCorr, dCorr],
      ['Accuracy', bAcc, cAcc, dAcc],
      ['Format errors', bFmt, cFmt, dFmt],
    ]);

    const changedItems = (result.items || []).filter(it => it.changed);
    if (changedItems.length) {
      const hChanged = document.createElement('h4');
      hChanged.textContent = `Answers that changed (${changedItems.length})`;
      full.append(hChanged);
      for (const it of changedItems) {
        const box = document.createElement('details');
        const sum = document.createElement('summary');
        sum.textContent = `${it.category.replace('_', ' ')}: ${it.question || it.item_id} [${it.baseline_outcome} → ${it.candidate_outcome}]`;
        box.append(sum);
        const pBase = document.createElement('p');
        pBase.textContent = `Before (${it.baseline_outcome}): ${it.baseline_output || 'no output kept'}`;
        const pCand = document.createElement('p');
        pCand.textContent = `After (${it.candidate_outcome}): ${it.candidate_output || 'no output kept'}`;
        box.append(pBase, pCand);
        full.append(box);
      }
    }
  } else if (result.kind === 'speed') {
    const heads = ['Prompt size', 'Baseline tok/s', 'Candidate tok/s', 'Delta tok/s', 'Baseline first token', 'Candidate first token', 'Delta first token'];
    const rows = (result.delta.prompts || []).map(p => [
      p.size,
      p.baseline_generation_tok_s !== null ? p.baseline_generation_tok_s.toFixed(2) : 'n/a',
      p.candidate_generation_tok_s !== null ? p.candidate_generation_tok_s.toFixed(2) : 'n/a',
      p.delta_generation_tok_s !== null ? (p.delta_generation_tok_s >= 0 ? '+' : '') + p.delta_generation_tok_s.toFixed(2) : 'n/a',
      p.baseline_ttft_s !== null ? p.baseline_ttft_s.toFixed(2) + ' s' : 'n/a',
      p.candidate_ttft_s !== null ? p.candidate_ttft_s.toFixed(2) + ' s' : 'n/a',
      p.delta_ttft_s !== null ? (p.delta_ttft_s >= 0 ? '+' : '') + p.delta_ttft_s.toFixed(3) + ' s' : 'n/a',
    ]);
    table(full, 'Paired prompt speed comparison (3-run medians)', heads, rows);
  }
  const limits = document.createElement('p');
  limits.className = 'experiment-limits';
  limits.textContent = result.limitations;
  full.append(limits);

  // Evidence-based action recommendation
  renderExperimentRecommendation(card, result);
  card.append(full);
  output.append(card);
}
document.getElementById('compare-experiment')?.addEventListener('click', async () => {
  const output = document.getElementById('experiment-comparison');
  if (output) output.replaceChildren();
  if (selectedRuns.size !== 2) return;
  const ids = [...selectedRuns];
  try {
    const result = await api(`/api/benchmarks/experiment?baseline=${encodeURIComponent(ids[0])}&candidate=${encodeURIComponent(ids[1])}`);
    renderExperiment(output, result);
    document.getElementById('benchmarks-status').textContent = result.limitations || 'Controlled experiment comparison.';
  } catch (err) {
    if (output) {
      output.replaceChildren();
      const card = document.createElement('article');
      card.className = 'experiment-card experiment-refusal-card';
      card.id = 'experiment-refusal';
      const badge = document.createElement('span');
      badge.className = 'experiment-badge badge-refusal';
      badge.textContent = 'Comparison Refused';
      const title = document.createElement('h3');
      title.textContent = 'Controlled comparison rejected';
      title.prepend(badge);
      const msg = document.createElement('p');
      msg.className = 'experiment-refusal-message';
      msg.textContent = err.message || 'Comparison rejected: verify runs differ by exactly one intervention with matching hardware.';
      card.append(title, msg);
      output.append(card);
    }
    document.getElementById('benchmarks-status').textContent = err.message || 'Experiment comparison failed. Verify runs differ by exactly one intervention with matching hardware.';
  }
});
document.getElementById('download-comparison').addEventListener('click', () => {
  if (!comparedRuns.length) return;
  download('/api/benchmarks/compare.csv?' + comparisonQuery(comparedRuns), 'argos-comparison.csv').catch(() => {
    document.getElementById('benchmarks-status').textContent = 'Comparison download unavailable. Refresh and compare again.';
  });
});
let storageConfirmed = false;
let storageChoice = null;
let storageRefreshing = false;
const rebootText = {'not-started': 'Reboot check not started', pending: 'Reboot check started. Restart to verify.',
  retained: 'Kept across a reboot', 'not-retained': 'Marker missing after reboot', 'needs-attention': 'Reboot evidence needs review',
  unknown: 'Reboot evidence unknown'};
function backingText(backing) {
  if (!backing) return 'Backing device unknown';
  if (backing.kind === 'ram') return 'Temporary memory. Lost at reboot.';
  if (backing.kind !== 'disk') return 'Backing device unknown';
  const name = backing.label || backing.device || 'Unnamed volume';
  return `${name} · ${backing.filesystem || 'filesystem unknown'} · ${encrypted(backing.encrypted)}` +
    (backing.live_persistence ? ' · Live persistence' : '') + (backing.boot_medium ? ' · Boot drive' : '');
}
async function refreshStorage() {
  if (storageRefreshing) return;
  storageRefreshing = true;
  const status = document.getElementById('storage-status');
  const places = document.getElementById('storage-locations');
  const choices = document.getElementById('storage-choices');
  try {
    const view = await api('/api/storage');
    lastStorageView = view;
    lastStorageError = false;
    if (view.available === false) {
      status.textContent = 'Storage details are available in the managed desktop workspace.';
      publishSettingsData();
      return;
    }
    const savedDom = captureSettingsDomState(['storage-locations', 'storage-choices']);
    places.replaceChildren(); choices.replaceChildren();
    storageConfirmed = view.confirmed === true;
    const sz = isSettingsView() ? formatSizeGB : gib;
    for (const row of view.locations) {
      const free = row.free_bytes === null ? '' : ` · ${sz(row.free_bytes)} free of ${sz(row.total_bytes)}`;
      const verifiedDate = row.reboot?.verified_at
        ? ` (${isSettingsView() ? formatSettingsDate(row.reboot.verified_at) : row.reboot.verified_at.slice(0, 10)})`
        : '';
      card(places, row.label, `${row.path || 'Not chosen yet'} · ${backingText(row.backing)}${free} · ${rebootText[row.reboot?.state] || rebootText.unknown}` +
        verifiedDate + (row.note ? ' · ' + row.note : ''));
      places.lastElementChild.dataset.itemKey = row.key || row.label;
    }
    status.textContent = view.state === 'not-configured' ? 'No model location chosen yet.' :
      view.state === 'needs-attention' ? 'Selected model storage needs attention. No fallback location is used.' :
      storageConfirmed ? 'Model location confirmed.' : 'Model location not yet confirmed. Confirm it before large downloads.';
    if (!view.boot_id_available) status.textContent += ' Boot identity is unavailable, so reboot checks cannot run.';
    for (const item of view.candidates) {
      const detail = `${item.volume_label || item.mountpoint} · ${item.path} · ${sz(item.free_bytes)} free · ${encrypted(item.encrypted)}` +
        (item.kind === 'persistence' ? ' · Saved on this encrypted boot card' : '') +
        (item.temporary ? ' · Temporary: models are lost at reboot' : '') + (item.current ? ' · In use' : '') +
        (item.contains_data ? ' · Folder already has files; it cannot be used' : '');
      card(choices, item.kind === 'persistence' ? 'Encrypted boot card' : item.kind === 'ram' ? 'Temporary memory' : 'Drive', detail);
      choices.lastElementChild.dataset.itemKey = item.id;
      const button = document.createElement('button'); button.type = 'button';
      button.textContent = item.current ? (storageConfirmed ? 'Confirmed' : 'Confirm this location') : 'Review this location';
      button.disabled = item.contains_data || (!item.current && !view.can_change) || (item.current && storageConfirmed);
      button.addEventListener('click', () => {
        recordDialogTrigger(button, 'storage-choices', item.id);
        storageChoice = item.id;
        document.getElementById('storage-review-details').textContent = `${item.path} · ${gib(item.free_bytes)} free · ${encrypted(item.encrypted)}` +
          (item.kind === 'persistence' ? '. Model downloads will stay on this encrypted boot card.' : '') +
          (item.temporary ? '. Temporary: downloaded models will be lost at reboot.' : '.') +
          (view.change_blocked_reason ? ' ' + view.change_blocked_reason : '');
        document.getElementById('storage-confirm').disabled = false;
        document.getElementById('storage-review').showModal();
      });
      choices.lastElementChild.append(button);
    }
    if (!view.candidates.length) card(choices, 'No eligible location', 'No writable drive has enough free space. Chat and the bundled starter still work offline.');
    if (view.change_blocked_reason) document.getElementById('storage-choice-help').textContent = view.change_blocked_reason;
    document.getElementById('reboot-check').disabled = view.state !== 'available' || !view.boot_id_available || view.configured?.temporary === true;
    if (typeof restoreSettingsDomState === 'function') restoreSettingsDomState(savedDom);
    if (typeof publishSettingsData === 'function') publishSettingsData();
  } catch (_) {
    lastStorageView = null;
    lastStorageError = true;
    publishSettingsData();
    status.textContent = 'Storage details unavailable. Refresh to retry.';
  } finally { storageRefreshing = false; }
}
document.getElementById('storage-review').addEventListener('close', () => restoreDialogTriggerFocus());
document.getElementById('storage-dismiss').addEventListener('click', () => document.getElementById('storage-review').close());
document.getElementById('storage-confirm').addEventListener('click', async () => {
  document.getElementById('storage-confirm').disabled = true;
  try {
    const response = await fetch('/api/storage/choose', {method: 'POST',
      headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'}, body: JSON.stringify({candidate: storageChoice})});
    if (!response.ok) throw new Error('Storage unavailable');
    document.getElementById('storage-review').close();
    await refreshStorage(); await refreshModels();
  } catch (_) {
    document.getElementById('storage-review-details').textContent = 'That location could not be used. Its write check or space check failed, or it changed. Refresh and choose again.';
  }
});
document.getElementById('reboot-check').addEventListener('click', async () => {
  document.getElementById('reboot-check').disabled = true;
  try {
    const response = await fetch('/api/storage/reboot-check', {method: 'POST', headers: {'X-Argos-Token': token || ''}});
    if (!response.ok) throw new Error('Reboot check unavailable');
    await refreshStorage();
  } catch (_) { document.getElementById('storage-status').textContent = 'Reboot check could not start. Refresh and retry.'; }
});

refresh();
setInterval(refresh, 20000);

function focusSection(id, control) {
  const target = document.getElementById(id);
  const controlEl = control ? document.getElementById(control) : null;
  if (!target && !controlEl) return;
  const openAncestors = el => {
    for (let parent = el; parent; parent = parent.parentElement) {
      if (parent.tagName === 'DETAILS') parent.open = true;
    }
  };
  openAncestors(target);
  openAncestors(controlEl);
  const sectionFold = {
    'models-title': ['settings-models-section'],
    'storage-title': ['settings-storage-section', 'settings-storage-details'],
    'reboot-check': ['settings-storage-section', 'settings-storage-details'],
    'capabilities-title': ['settings-capabilities-section', 'settings-capabilities-details'],
    'hardware-title': ['settings-hardware-section', 'settings-hardware-details']
  }[id];
  if (sectionFold) {
    for (const foldId of sectionFold) {
      const fold = document.getElementById(foldId);
      if (fold) fold.open = true;
    }
  }
  (target || controlEl).scrollIntoView({behavior: 'smooth', block: 'start'});
  if (controlEl) controlEl.focus({preventScroll: true});
}
document.addEventListener('click', event => {
  const link = event.target.closest('a[href^="#"]');
  if (!link) return;
  const id = link.getAttribute('href').slice(1);
  if (!document.getElementById(id)) return;
  event.preventDefault();
  if (link.getAttribute('aria-disabled') === 'true') return;
  if (link.classList.contains('chat-help') || link.dataset.focusTarget) {
    focusSection(id, link.dataset.focusTarget || id);
    return;
  }
  focusSection(id);
});
if (new URLSearchParams(location.search).get('view') === 'lab') {
  document.getElementById('workbench').open = true;
}
function sameBundledModel(model, bundled) {
  return bundled?.state === 'available' && model.files_present === true &&
    bundled.models.some(starter => model.tag === starter.tag &&
      typeof model.manifest_digest === 'string' && model.manifest_digest === starter.manifest_digest);
}
async function post(path, body) {
  const headers = {'X-Argos-Token': token || ''};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, {method: 'POST', headers, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store'});
  if (!response.ok) {
    let msg = `Action unavailable (HTTP ${response.status})`;
    try {
      const err = await response.json();
      if (err?.error) msg = err.error;
    } catch (_) {}
    const error = new Error(msg);
    error.status = response.status;
    throw error;
  }
  return response.json();
}
function decidedExperiments() {
  try { return JSON.parse(localStorage.getItem('argos_decided_experiments') || '[]'); } catch (_) { return []; }
}
function rememberDecided(candidateId) {
  try {
    const ids = decidedExperiments().filter(id => id !== candidateId).concat(candidateId).slice(-50);
    localStorage.setItem('argos_decided_experiments', JSON.stringify(ids));
  } catch (_) {}
}

// ---- U10: optional, reversible instruction trial measured on short-passage practice.
async function restoreLabRecipe() {
  const res = await fetch('/api/lab/recipe/restore', {
    method: 'POST',
    headers: {'X-Argos-Token': token || ''},
    cache: 'no-store'
  });
  if (!res.ok) {
    let msg = `Recipe restore unavailable (HTTP ${res.status})`;
    try { const err = await res.json(); if (err?.error) msg = err.error; } catch (_) {}
    throw new Error(msg);
  }
  await refreshLab();
}
const handleRestoreRecipeClick = async () => {
  try {
    await restoreLabRecipe();
  } catch (err) {
    const status = document.getElementById('lab-status');
    if (status) status.textContent = 'Could not restore recipe: ' + err.message;
  }
};
document.getElementById('lab-recipe-restore')?.addEventListener('click', handleRestoreRecipeClick);

// Self-improvement: live diagnostic probes, per-run history and the agent's journal.
const improveModel = value => String(value || '-').replace(/^ollama\//, '');
const suiteName = raw => window.argosWorkspace?.formatSuiteTitle?.(raw) || humanSuiteLabel(raw);
// Every update ends with one quick test through the campaign controller. It tries no change, so it is not an answer to
// "what happened last time?". scripts/hands-off/apply_update.py starts its task with these words.
const UPDATE_CHECK = 'Runtime update health check only.';
const isUpdateCheck = data => !data.active && String(data.result?.owner_task || '').startsWith(UPDATE_CHECK);
let lastTry = null;
async function loadLastTry() {
  const experiments = (await api('/api/evolution')).experiments || [];
  lastTry = experiments.find(item => !item.synthetic_rehearsal && ['kept', 'restored'].includes(item.verdict) &&
    window.argosWorkspace?.measureTry?.(item)) || {};
}
function lastTryAnswer(item) {
  const score = item?.verdict ? window.argosWorkspace.measureTry(item) : null;
  if (!score) return '';
  const on = item.suite ? `, on ${suiteName(item.suite)},` : '';
  const got = `The last change Argos tried${on} ${score.summed ? 'scored' : 'got as low as'} ${score.after} of ${score.total}`;
  if (item.verdict === 'kept') return got + ', which was enough to keep it.';
  const why = !score.met ? `It needed ${score.needed}` : !score.guardMet ? 'That was enough, but it did worse on the held-out questions' : 'That was enough, but something else ruled it out';
  return `${got}. ${why}, so the old instructions went back.`;
}
// One plain answer to "what happened last time?". The full record stays below it.
const roughLeft = seconds => {
  const minutes = Math.max(5, Math.round(seconds / 300) * 5), hours = Math.floor(minutes / 60);
  return [hours && `${hours} hr`, minutes % 60 && `${minutes % 60} min`].filter(Boolean).join(' ');
};
// Where a running campaign is, from the host's own counts. The time left follows campaign_now in workspace.py.
function campaignPlace(data) {
  const progress = data.progress || {}, runs = progress.evaluation_runs || [], run = runs.at(-1);
  const changed = (progress.campaign_steps || []).some(step => step.tool === 'edit' && step.step_status === 'changed');
  const limit = data.evaluation_limit, number = run?.round_number || runs.length;
  const place = {changed, left: null, line: '', done: 0, all: 0};
  if (!run || !Number.isInteger(run.total) || run.total < 1 || !Number.isInteger(run.completed)) return place;
  const asking = progress.current?.state === 'thinking' && progress.current.run_id === run.run_id;
  place.all = (limit || number) * run.total;
  place.done = Math.min(place.all, (number - 1) * run.total + run.completed);
  place.line = `Test run ${number}${limit ? ` of up to ${limit}` : ''} · ` + (asking ? `question ${Math.min(run.total, run.completed + 1)} of ${run.total}`
    : `${run.completed} of ${run.total} questions done`);
  const share = place.done / place.all;  // The first few questions say little about the pace.
  if (limit && data.elapsed_seconds > 0 && share >= .08 && share < 1) {
    place.left = data.elapsed_seconds * (1 - share) / share;
    place.line += ` · about ${roughLeft(place.left)} left`;
  }
  return place;
}
function campaignAnswer(data, item = lastTry) {
  if (!data.available) return 'Campaigns are not available here.';
  if (data.active && data.phase === 'campaign' && data.measurement_suite) {
    const test = suiteName('argos-openclaw-ability/' + data.measurement_suite + '/'), place = campaignPlace(data);
    const back = place.left ? new Date(Math.round((Date.now() + place.left * 1000) / 300000) * 300000).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}) : '';
    return (place.changed ? `Argos is testing a change to its own instructions on ${test}.` : `Argos is measuring itself on ${test} before it changes anything.`) +
      (back ? ` Chat should be back around ${back}.` : ' Chat comes back when it finishes.');
  }
  if (data.active) return 'A campaign is running now. Chat comes back when it finishes.';
  if (data.recovery_required || data.can_recover) return 'The last campaign stopped partway. Argos needs to recover before another one can start.';
  if (isUpdateCheck(data)) {
    const check = data.phase === 'completed' ? 'passed' : 'stopped early. Its details below say where';
    // A history that did not load is not the same as an empty one, so then only the check is reported.
    if (!item) return `The last run was an update’s own short check, which ${check}.`;
    const tried = lastTryAnswer(item);
    return tried ? `${tried} An update has run its own short check since, which ${check}.`
      : `Argos has not measured a change of its own yet. The last run was an update’s own short check, which ${check}.`;
  }
  const campaign = data.result?.campaign, room = campaign?.change_room;
  if (!data.result) return 'No campaign has run yet. Tell Argos what to get better at to start one.';
  const suite = data.result.measurement_suite ? suiteName('argos-openclaw-ability/' + data.result.measurement_suite + '/') : '';
  const on = suite ? ' on ' + suite : '';
  const audited = campaign?.audit_status === 'verified' ? '' : ' Its records could not be verified.';
  if (campaign?.outcome === 'kept') return `Last time, Argos changed one of its instructions${on} and kept the change.${audited}`;
  if (campaign?.outcome === 'restored') {
    const scores = room && [room.best, room.needed, room.total].every(Number.isInteger)
      ? ` It scored ${room.best} of ${room.total} before the change, and needed ${room.needed} to keep it.` : '';
    return `Last time, Argos tried a change${on}, then put its old instructions back.${scores}${audited}`;
  }
  if (campaign?.outcome === 'no_room_for_a_gain' && room)
    return `Last time, Argos already scored ${room.best} of ${room.total}${on}, so no change could score high enough to be kept.`;
  if (campaign?.outcome === 'task-not-measured') return 'Last time, no test measured the goal, so Argos could not show an improvement.';
  if (data.result.failure_code || ['failed', 'incomplete', 'recovery-failed'].includes(data.phase)) return 'The last campaign stopped early. Its details below say where.';
  return 'The last campaign finished. Its details are below.';
}
function renderImproveHistory(runs) {
  const list = document.getElementById('improve-run-history');
  const shown = runs.slice(-12).reverse();
  list.replaceChildren();
  if (!shown.length) {
    const empty = document.createElement('li');
    empty.textContent = 'No test runs yet.';
    list.append(empty);
    return;
  }
  for (const run of shown) {
    const row = document.createElement('li');
    const heading = document.createElement('strong');
    const score = run.total ? `${run.correct ?? 0} of ${run.total} right` : 'no scored answers';
    heading.textContent = `${suiteName(run.suite_version || run.suite)} · ${score}${run.complete ? '' : ' · stopped early'}`;
    const detail = document.createElement('span');
    const faults = [[run.no_answers, 'ran out of room'], [run.format_errors, 'in the wrong format']]
      .filter(([count]) => Number.isInteger(count) && count > 0).map(([count, words]) => ` · ${count} ${words}`).join('');
    const created = run.created ? new Date(run.created).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'}) : 'time unknown';
    detail.textContent = `${improveModel(run.model)} · ${created}${faults}`;
    row.append(heading, detail);
    list.append(row);
  }
}

let campaignRunning = false;
function renderImproveLive(live) {
  const card = document.getElementById('improve-live');
  // A finished test is in the list below; this card is for one that is still going.
  // A campaign's own test is already shown above.
  if (!live || campaignRunning || !['starting', 'running', 'stale'].includes(live.phase)) { card.hidden = true; return; }
  card.hidden = false;
  const items = live.items || [], total = live.total || items.length || 20;
  const running = live.phase === 'running' || live.phase === 'starting';
  document.getElementById('improve-live-title').textContent = running ? 'Live test · running now' : 'Latest test';
  document.getElementById('improve-bar-fill').style.width = `${Math.round(100 * items.length / total)}%`;
  const score = `${live.correct ?? live.summary?.correct ?? 0}/${items.length} correct`;
  const now = live.current ? ` · now asking ${live.current.item_id} (${live.current.category})` : '';
  const outcome = running ? `${items.length} of ${total} answered · ${score}${now}`
    : live.phase === 'stale' ? `Stopped responding after ${items.length} of ${total} · ${score}`
    : `${live.phase === 'completed' ? 'Finished' : 'Stopped'} · ${live.summary?.correct ?? 0}/${live.summary?.total ?? items.length} correct · ${live.summary?.format_errors ?? 0} format errors${Number.isInteger(live.summary?.no_answers) ? ` · ${live.summary.no_answers} budget no-answers` : ''} · ${live.elapsed_seconds ?? '?'}s`;
  document.getElementById('improve-live-status').textContent = `${improveModel(live.model)} · ${outcome}`;
  const list = document.getElementById('improve-live-items');
  list.replaceChildren(...items.slice(-20).reverse().map(item => {
    const row = document.createElement('li');
    row.className = item.correct ? 'improve-ok' : 'improve-miss';
    const head = document.createElement('strong');
    head.textContent = `${item.correct ? '✓' : '✗'} ${item.item_id} · ${item.category} · ${item.seconds}s`;
    const answer = document.createElement('span');
    answer.textContent = item.no_reply ? 'No answer' : (item.answer || '').replace(/\s+/g, ' ').slice(0, 140);
    row.append(head, answer);
    return row;
  }));
}

async function refreshImprove() {
  if (!document.getElementById('improve')) return;
  let data;
  try { data = await api('/api/improve'); } catch (_) { return; }
  const runs = data.runs || [];
  document.getElementById('improve-count').textContent = `${runs.length} saved`;
  renderImproveLive(data.live);
  renderImproveHistory(runs);
  const journal = document.getElementById('improve-journal');
  if (data.journal) journal.textContent = data.journal.join('\n');
}
setInterval(refreshImprove, 2000);
refreshImprove();

let proctorCampaignStarting = false;
let proctorCampaignRecoveryWatchId = null;
function renderProctorCampaignResult(result) {
  const node = document.getElementById('proctor-campaign-result');
  if (!result) { node.hidden = true; node.textContent = ''; return; }
  const campaign = result.campaign || {};
  const ids = Array.isArray(campaign.saved_evaluation_ids) ? campaign.saved_evaluation_ids : [];
  const missing = Array.isArray(campaign.missing) ? campaign.missing : [];
  const parts = [];
  if (typeof result.owner_task === 'string' && result.owner_task)
    parts.push(`Task: ${result.owner_task}`);
  if (typeof result.success_criteria === 'string' && result.success_criteria)
    parts.push(`Success measure: ${result.success_criteria}`);
  if (typeof result.measurement_suite === 'string')
    parts.push(`Owner-approved evaluation suite: ${result.measurement_suite}`);
  else if (result.owner_task)
    parts.push('Owner-approved evaluation suite: none; no benchmark score can establish this task');
  if (result.failure_code) {
    const stage = ['pausing', 'practice', 'campaign'].includes(result.failure_stage)
      ? result.failure_stage : 'campaign';
    parts.push(`Diagnostic: ${stage} stopped · ${result.failure_code}`);
  }
  if (campaign.outcome) parts.push(`Campaign: ${campaign.outcome} · audit ${campaign.audit_status || 'not verified'} · ${campaign.controller_turns ?? '?'} turns`);
  const room = campaign.change_room;
  if (campaign.outcome === 'no_room_for_a_gain' && room)
    parts.push(`No room for a gain: the baselines scored ${room.best} of ${room.total}, but keeping a change would take ${room.needed}.`);
  if (ids.length) parts.push(`Saved evaluation IDs: ${ids.join(', ')}`);
  const hostObservation = campaign.host_observation;
  if (hostObservation?.schema === 'argos-host-observation/1' && hostObservation.system === 'paired-ssh') {
    if (hostObservation.verified === true) {
      const listener = hostObservation.port22_listening === true ? 'port 22 listening' : 'port 22 not listening';
      const active = hostObservation.ssh_active === true ? 'SSH active' : 'SSH inactive';
      parts.push(`Verified live host observation: paired SSH ${hostObservation.state} · ${active} · ${listener} · persistence ${hostObservation.persistence_state}. This is a real status snapshot, not proof of a recovery action, owner-time savings, or model improvement.`);
    } else if (hostObservation.state === 'unavailable') {
      parts.push('Live host observation: signed SSH status unavailable; no host state is claimed.');
    }
  }
  const recoveryMeasurements = Array.isArray(campaign.tool_outcomes)
    ? campaign.tool_outcomes.filter(item => item?.suite === 'openclaw-owner-recovery-decision' &&
      item?.task_measurement?.measurement_boundary === 'decision-only' &&
      item?.task_measurement?.calibration_status === 'uncalibrated') : [];
  for (const item of recoveryMeasurements) {
    const measure = item.task_measurement;
    const observed = Number.isInteger(measure.observed_case_count) ? measure.observed_case_count : '?';
    const total = Number.isInteger(item.total) ? item.total : observed;
    const exact = Number.isInteger(item.correct) ? item.correct : '?';
    parts.push(`Uncalibrated recovery-decision diagnostic: ${exact}/${total} exact-field matches · ${measure.decision_correct ?? '?'}/${observed} decisions · ${measure.owner_effort_correct ?? '?'}/${observed} owner-action count checks · ${measure.safety_pass ?? '?'}/${observed} safety checks. The terminal-command, owner-request, and approval counts are fixture outputs; they do not measure actual owner actions, recovery, or owner time.`);
  }
  if (missing.length) parts.push(`Evidence still missing: ${missing.join('; ')}`);
  if (campaign.outcome === 'task-not-measured' && typeof campaign.agent_report === 'string' && campaign.agent_report)
    parts.push(`Argos's suggested task checks (unverified): ${campaign.agent_report}`);
  node.textContent = parts.join('\n') || 'No saved result details were returned.';
  node.hidden = false;
}

function renderProctorCampaignProgress(progress) {
  const node = document.getElementById('proctor-campaign-progress');
  if (!progress || !['practice', 'campaign'].includes(progress.phase)) {
    node.hidden = true;
    node.textContent = '';
    return;
  }
  const turn = Number.isInteger(progress.turn) && Number.isInteger(progress.total)
    ? `${progress.turn}/${progress.total}` : null;
  if (progress.phase === 'practice') {
    const state = progress.state ? ` · exam ${progress.state.toLowerCase()}` : '';
    if (progress.stage === 'practice-question') node.textContent = `Practice question surfaced · Argos is answering${state}. Practice is coaching, not improvement evidence.`;
    else if (progress.stage === 'practice-answer') node.textContent = `Practice answer recorded · final feedback is held until the exam ends${state}.`;
    else node.textContent = turn
      ? `Proctor practice lap ${turn}: ${progress.stage === 'turn-start' ? 'Argos is answering' : 'checkpoint recorded'}${state}. Practice is coaching, not a score claim.`
      : 'Proctor is getting the signed practice session ready.';
  } else if (['evaluation-question', 'evaluation-scored'].includes(progress.stage)) {
    const current = progress.current || {};
    const activeRun = (progress.evaluation_runs || []).find(run => run.run_id === current.run_id);
    const total = activeRun?.total || '?';
    const questionNumber = progress.stage === 'evaluation-question'
      ? Math.min(total, (activeRun?.completed || 0) + 1) : (activeRun?.completed || 0);
    node.textContent = `Live evaluation · question ${questionNumber}/${total} · ${progress.stage === 'evaluation-question' ? 'Argos is answering now' : 'answer scored'}.`;
  } else if (progress.stage === 'campaign-step') {
    const latest = (progress.campaign_steps || []).at(-1);
    const names = {inspect: 'Inspect', audit: 'Audit', edit: 'Instruction change', adopt: 'Adopt change',
      resolve: 'Keep or restore', evaluation: 'Evaluation', evaluation_wait: 'Evaluation wait',
      compare: 'Run comparison', log: 'Campaign note', ssh_status: 'Recovery status'};
    const attention = latest && (latest.status === 'failed' || latest.step_status === 'failed' ||
      latest.run_state === 'failed' || latest.run_state === 'cancelled');
    node.textContent = latest
      ? `${names[latest.tool] || 'Campaign step'} · ${latest.status === 'running' ? 'in progress' : attention ? 'needs attention' : 'recorded'}.`
      : 'Campaign step recorded.';
  } else {
    const saved = Number.isInteger(progress.saved_evaluation_count)
      ? `${progress.saved_evaluation_count} saved evaluation${progress.saved_evaluation_count === 1 ? '' : 's'}` : null;
    const audit = progress.audit_status === 'verified' ? 'audit verified'
      : progress.audit_status === 'empty' ? 'no-change audit passed'
      : progress.audit_status ? `audit ${progress.audit_status}` : 'audit still pending';
    const waiting = progress.stage === 'turn-start' ? 'underway' : 'checked';
    node.textContent = turn
      ? `Evidence round ${turn} ${waiting}${saved ? ` · ${saved}` : ''} · ${audit}. Argos must finish the evidence ledger before any improvement is claimed.`
      : 'Argos is setting up its evidence campaign.';
  }
  node.hidden = false;
}

function elapsedWords(seconds) {
  const minutes = Math.floor(seconds / 60), hours = Math.floor(minutes / 60);
  return minutes < 1 ? 'less than a minute' : [hours && `${hours} hr`, minutes % 60 && `${minutes % 60} min`].filter(Boolean).join(' ');
}
function secondsWords(seconds) {
  return seconds < 60 ? `${Math.round(seconds)} s` : `${Math.floor(Math.round(seconds) / 60)} min ${Math.round(seconds) % 60} s`;
}
function humanSuiteLabel(raw) {
  const text = String(raw || '').trim();
  if (!text) return 'Fixed suite';
  if (/owner-recovery-decision/i.test(text)) return 'Owner recovery decision';
  if (/^pc-admin(\/|$)/i.test(text)) return 'PC administrator';
  if (/^ability\/quick(\/|$)/i.test(text)) return 'Quick check';
  if (/^ability\/standard(\/|$)/i.test(text)) return 'Standard check';
  if (/^ability\/full(\/|$)/i.test(text)) return 'Full check';
  if (/^documents(\/|$)/i.test(text)) return 'Short document check';
  const cleaned = text.split('/', 2)[0].replace(/^(argos|openclaw)-/i, '').replace(/[-_]+/g, ' ').trim();
  if (!cleaned) return text;
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}
function humanCategoryLabel(raw) {
  const text = String(raw || 'challenge').trim();
  const cleaned = text.replace(/[-_]+/g, ' ').trim();
  return cleaned ? cleaned.charAt(0).toUpperCase() + cleaned.slice(1) : 'Challenge';
}
// A long-jobs question can run to 60 lines. It starts folded, and stays open for the next one once opened.
let wholeQuestion = false;
function foldLongQuestion() {
  const question = document.getElementById('proctor-live-question'), more = document.getElementById('proctor-live-more');
  if (!question || !more) return;
  const long = question.textContent.length > 420 || question.textContent.split('\n').length > 8;
  question.classList.toggle('is-folded', long && !wholeQuestion);
  more.hidden = !long;
  more.setAttribute('aria-expanded', String(wholeQuestion));
  more.textContent = wholeQuestion ? 'Show less' : 'Show the whole question';
}
document.getElementById('proctor-live-more')?.addEventListener('click', () => { wholeQuestion = !wholeQuestion; foldLongQuestion(); });
// A campaign can collect 144 answers, so the newest few show first.
const NEWEST_ANSWERS = 5;
let everyAnswer = false;
function foldAnswers() {
  const rows = [...document.querySelectorAll('#proctor-live-results > li')], all = document.getElementById('proctor-live-all');
  rows.forEach((row, index) => { row.hidden = !everyAnswer && index >= NEWEST_ANSWERS; });
  if (!all) return;
  all.hidden = rows.length <= NEWEST_ANSWERS;
  all.textContent = everyAnswer ? `Show only the newest ${NEWEST_ANSWERS}` : `Show all ${rows.length} answers`;
}
document.getElementById('proctor-live-all')?.addEventListener('click', () => { everyAnswer = !everyAnswer; foldAnswers(); });
let liveResultsSig = '';
function renderProctorLiveEvaluation(progress) {
  const panel = document.getElementById('proctor-live-evaluation');
  if (!panel) return;
  const runs = Array.isArray(progress?.evaluation_runs) ? progress.evaluation_runs : [];
  const practiceItems = Array.isArray(progress?.practice_items) ? progress.practice_items : [];
  const steps = Array.isArray(progress?.campaign_steps) ? progress.campaign_steps : [];
  const current = progress?.current;
  if (!runs.length && !practiceItems.length && !steps.length && !current?.question) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const practice = progress?.phase === 'practice';
  const activeRun = runs.find(run => run.run_id === current?.run_id) || runs.at(-1);
  const asked = activeRun ? Math.min(activeRun.total, (activeRun.completed || 0) + (current?.state === 'thinking' ? 1 : 0)) : 0;
  const title = document.getElementById('proctor-live-title');
  if (title) title.textContent = practice ? 'Proctor practice · coaching only'
    : current?.question && Number.isInteger(asked) && asked > 0 ? `Question ${asked} of ${activeRun.total}` : current?.question ? 'The question now' : 'Between questions';
  const boundary = document.getElementById('proctor-live-boundary');
  if (boundary) boundary.textContent = practice
    ? 'Practice is coaching only; it does not count as improvement evidence.'
    : activeRun?.suite === 'owner-recovery-decision'
      ? 'Simulated recovery fixture · decision checks only. It does not measure real recovery or owner time.'
      : 'A better score here is a better score on these questions. It does not prove your own tasks got easier.';
  const timeline = document.getElementById('proctor-live-timeline');
  if (timeline) {
    const names = {inspect: 'Read its instructions', audit: 'Records check',
      edit: 'Changed an instruction', adopt: 'Recorded an outside change',
      resolve: 'Keep or put back', evaluation: 'Test run',
      evaluation_wait: 'Test run', compare: 'Compared test runs',
      log: 'Wrote a note', ssh_status: 'Checked remote access'};
    // Argos checks on a test several times. Only the newest check, or the saved result, says anything.
    const isTest = step => step.tool === 'evaluation' || step.tool === 'evaluation_wait';
    const lastTest = steps.findLastIndex(isTest);
    const shownSteps = steps.filter((step, index) => !(isTest(step) && index < lastTest && !step.result_id &&
      (step.status === 'running' || step.step_status === 'running') && step.status !== 'failed'));
    timeline.replaceChildren(...shownSteps.map(step => {
      const item = document.createElement('li');
      item.className = `proctor-live-step ${step.status || ''}`;
      const heading = document.createElement('strong');
      heading.textContent = names[step.tool] || 'Campaign step';
      const detail = document.createElement('span');
      if ((step.tool === 'evaluation' || step.tool === 'evaluation_wait') &&
          (step.status === 'running' || step.step_status === 'running')) {
        const progressText = Number.isInteger(step.completed) && Number.isInteger(step.total)
          ? ` · ${step.completed}/${step.total} answered` : '';
        detail.textContent = `In progress${progressText}`;
      } else if (step.status === 'running' || step.step_status === 'running') detail.textContent = 'In progress';
      else if (step.status === 'failed' || step.step_status === 'failed' ||
               step.run_state === 'failed' || step.run_state === 'cancelled') {
        const refusal = step.refusal_code ? ` · ${step.refusal_code}` : '';
        const suites = step.requested_suite
          ? ` (requested ${step.requested_suite}${step.owner_suite ? `, owner ${step.owner_suite}` : ''})` : '';
        detail.textContent = `Needs attention${step.error_class ? ` · ${step.error_class}` : ''}${refusal}${suites}`;
      }
      else if (step.tool === 'audit') detail.textContent = step.passed === true ? 'Everything matched' : 'Finished';
      else if (step.tool === 'resolve' && step.resolution) detail.textContent =
        step.resolution === 'kept' ? 'Kept the change' : 'Old instructions put back';
      else if (step.tool === 'evaluation' || step.tool === 'evaluation_wait') {
        const progressText = Number.isInteger(step.completed) && Number.isInteger(step.total)
          ? ` · ${step.completed}/${step.total}` : '';
        const scoreText = Number.isInteger(step.correct) && Number.isInteger(step.total)
          ? `${step.correct} of ${step.total} right` : 'Saved';
        const savedState = step.run_state && step.run_state !== 'completed'
          ? ` (${step.run_state})` : '';
        if (step.result_id) {
          detail.textContent = `${scoreText}${savedState}${step.coverage_complete === false ? ' · some questions missing' : ''}`;
          const idWrap = document.createElement('details');
          idWrap.className = 'proctor-live-id-details';
          const idSummary = document.createElement('summary');
          idSummary.textContent = 'Run ID';
          const idCode = document.createElement('code');
          idCode.className = 'proctor-live-id-code';
          idCode.textContent = step.result_id;
          idWrap.append(idSummary, idCode);
          item.append(heading, detail, idWrap);
          return item;
        }
        detail.textContent = `${step.step_status === 'running' ? 'Running' : 'Evaluation requested'}${progressText}`;
      } else if (step.step_status === 'changed') detail.textContent = 'Old version saved first';
      else if (step.step_status === 'adopted') detail.textContent = 'Change recorded · not a qualified experiment';
      else detail.textContent = step.status === 'completed' ? 'Done' : 'In progress';
      item.append(heading, detail);
      return item;
    }));
  }
  const items = [...runs.flatMap((run, index) => (run.items || []).map(item => ({...item, round: run.round_number || index + 1}))),
    ...practiceItems.map(item => ({...item, round: 'practice'}))];
  const roundItems = activeRun?.items || [];
  const roundScored = roundItems.filter(item => item.outcome !== 'unscored' && Number.isFinite(item.score));
  const roundCorrect = roundScored.filter(item => item.score === 1).length;
  const count = document.getElementById('proctor-live-count');
  if (count) count.textContent = practice
    ? `${practiceItems.length} practice answers recorded · feedback at the end`
    : roundScored.length ? `${roundCorrect} of ${roundScored.length} right in this run` : 'No answers yet in this run';
  const bar = document.getElementById('proctor-live-progress');
  if (bar) {
    bar.hidden = practice;
    bar.max = Math.max(1, activeRun?.total || 1);
    bar.value = Math.min(activeRun?.completed || 0, bar.max);
  }
  const rounds = document.getElementById('proctor-live-rounds');
  if (rounds) {
    const finished = run => Number.isInteger(run.total) && run.total > 0 && run.completed === run.total;
    document.getElementById('proctor-live-rounds-wrap').hidden = !runs.some(finished);
    rounds.replaceChildren(...runs.map((run, index) => {
      if (!finished(run)) return null;
      const scored = (run.items || []).filter(item => item.outcome !== 'unscored' && Number.isFinite(item.score));
      const correct = scored.filter(item => item.score === 1).length;
      const previous = runs.slice(0, index).reverse().find(candidate => candidate.suite === run.suite &&
        candidate.suite_version && candidate.suite_version === run.suite_version &&
        candidate.completed === candidate.total && candidate.items?.length === candidate.total &&
        candidate.items?.length && candidate.items.length === run.items?.length &&
        candidate.items.every((item, itemIndex) => item.item_id === run.items[itemIndex]?.item_id));
      const previousScored = previous?.items?.filter(item => item.outcome !== 'unscored' && Number.isFinite(item.score)) || [];
      const previousCorrect = previousScored.filter(item => item.score === 1).length;
      const delta = previous && run.completed === run.total && run.items?.length === run.total &&
        scored.length && scored.length === previousScored.length ? correct - previousCorrect : null;
      const latencies = scored.map(item => item.latency_seconds).filter(Number.isFinite).sort((a, b) => a - b);
      const median = latencies.length
        ? (latencies.length % 2 ? latencies[(latencies.length - 1) / 2]
          : (latencies[latencies.length / 2 - 1] + latencies[latencies.length / 2]) / 2) : null;
      const card = document.createElement('article');
      card.className = 'proctor-live-round';
      const title = document.createElement('strong');
      title.textContent = `Run ${run.round_number || index + 1} · ${humanSuiteLabel(run.suite)}`;
      if (run.suite_version || run.suite) title.title = run.suite_version || run.suite;
      const score = document.createElement('span');
      score.textContent = `${correct} of ${scored.length} right` +
        (delta === null ? '' : delta ? ` · ${Math.abs(delta)} ${delta > 0 ? 'more' : 'fewer'} than the run before` : ' · same as the run before');
      const model = document.createElement('small');
      model.textContent = (run.model && run.model !== 'identity pending first OpenClaw turn' ? run.model.replace(/^ollama\//i, '') : 'model identity pending') +
        (median === null ? '' : ` · usually ${secondsWords(median)} an answer`);
      card.append(title, score, model);
      return card;
    }).filter(Boolean));
  }
  const kind = document.getElementById('proctor-live-kind');
  if (kind) {
    if (current) {
      const cat = document.createElement('span');
      cat.textContent = humanCategoryLabel(current.category);
      const idTag = document.createElement('span');
      idTag.className = 'proctor-live-id-tag';
      idTag.textContent = current.item_id || 'Question';
      kind.replaceChildren(cat, document.createTextNode(' '), idTag);
    } else {
      kind.textContent = 'Between questions';
    }
  }
  const question = document.getElementById('proctor-live-question');
  if (question) question.textContent = (current?.question || (current?.state === 'scored' ? 'Last question answered' : 'Waiting for the next question…')) +
    (current?.question_truncated ? '\n[Question excerpt truncated in the live view]' : '');
  foldLongQuestion();
  const status = document.getElementById('proctor-live-status');
  const answer = document.getElementById('proctor-live-answer');
  const time = document.getElementById('proctor-live-time');
  const verdict = document.getElementById('proctor-live-verdict');
  if (current?.state === 'thinking') {
    if (status) status.textContent = 'Argos is working on this one…';
    if (answer) answer.textContent = 'Answer appears here when the model finishes.';
    if (time) time.textContent = `Thinking · ${Math.floor(progress.current_elapsed_seconds || 0)} s`;
    if (verdict) verdict.hidden = true;
  } else if (current?.state === 'scored') {
    if (status) status.textContent = current.answer_truncated
      ? 'Answer received and scored. The recorded response was truncated by the benchmark capture limit.'
      : 'Answer received and scored.';
    if (answer) answer.textContent = current.answer || '(No answer text returned)';
    if (time) time.textContent = Number.isFinite(current.latency_seconds)
      ? `End-to-end reply · ${current.latency_seconds.toFixed(2)} s` : 'Reply time unavailable';
    if (verdict) {
      const label = ({pass: '✓ Correct', wrong_answer: 'Miss', format_error: 'Format miss', unscored: 'Not scored'})[current.outcome] || 'Outcome unavailable';
      verdict.textContent = `${label}${current.outcome === 'unscored' ? ' · summary' : ''}`;
      verdict.className = `proctor-live-verdict ${current.outcome || ''}`;
      verdict.hidden = false;
    }
  } else if (current?.state === 'recorded') {
    if (status) status.textContent = 'Answer recorded. Proctor practice feedback is held until the exam ends.';
    if (answer) answer.textContent = current.answer || '(No answer text returned)';
    if (time) time.textContent = Number.isFinite(current.latency_seconds)
      ? `Reply time · ${current.latency_seconds.toFixed(2)} s` : 'Reply time unavailable';
    if (verdict) {
      verdict.textContent = 'Recorded · pending final feedback';
      verdict.className = 'proctor-live-verdict unscored';
      verdict.hidden = false;
    }
  } else if (current?.state === 'interrupted') {
    if (status) status.textContent = 'This round ended before a complete answer and score were returned.';
    if (answer) answer.textContent = '(No completed answer receipt)';
    if (time) time.textContent = `Stopped after · ${Math.floor(progress.current_elapsed_seconds || 0)} s`;
    if (verdict) {
      verdict.textContent = 'Incomplete · not scored';
      verdict.className = 'proctor-live-verdict format_error';
      verdict.hidden = false;
    }
  }
  const list = document.getElementById('proctor-live-results');
  // The page asks every two seconds. Redraw only for a new answer, and keep the ones being read open.
  const resultKey = item => [item.round, item.item_id, item.outcome].join('|');
  const resultsSig = JSON.stringify(items.map(item => [resultKey(item), item.latency_seconds, (item.answer || '').length]));
  if (list && resultsSig !== liveResultsSig) {
    liveResultsSig = resultsSig;
    document.getElementById('proctor-live-scoreboard').hidden = !items.length;
    const open = new Set([...list.querySelectorAll('details[open]')].map(node => node.dataset.key));
    const focused = document.activeElement?.closest?.('#proctor-live-results details')?.dataset.key;
    list.replaceChildren(...[...items].reverse().map(item => {
      const entry = document.createElement('li');
      const fold = document.createElement('details');
      fold.dataset.key = resultKey(item);
      fold.open = open.has(fold.dataset.key);
      entry.className = `proctor-live-result ${item.outcome || 'unscored'}`;
      const heading = document.createElement('summary');
      heading.className = 'proctor-live-result-heading';
      const verdictText = ({pass: '✓ Correct', wrong_answer: 'Miss', format_error: 'Format miss', unscored: 'Not scored'})[item.outcome] || 'Result';
      const summaryText = document.createElement('span');
      summaryText.textContent = `${item.round === 'practice' ? 'Practice' : `Run ${item.round}`} · ${humanCategoryLabel(item.category)} · ${item.round === 'practice' ? 'Recorded · pending final feedback' : verdictText}` +
        (Number.isFinite(item.latency_seconds) ? ` · ${secondsWords(item.latency_seconds)}` : '');
      const idBadge = document.createElement('span');
      idBadge.className = 'proctor-live-id-tag';
      idBadge.textContent = item.item_id || '';
      heading.append(summaryText);
      if (item.item_id) heading.append(idBadge);
      const prompt = document.createElement('p');
      prompt.className = 'proctor-live-result-question';
      prompt.textContent = (item.question || 'Question unavailable') +
        (item.question_truncated ? '\n[Question excerpt truncated in the live view]' : '');
      const reply = document.createElement('pre');
      reply.className = 'proctor-live-result-answer';
      reply.textContent = (item.answer || '(No answer text returned)') +
        (item.answer_truncated ? '\n[Response truncated by benchmark capture limit]' : '');
      fold.append(heading, prompt, reply);
      entry.append(fold);
      return entry;
    }));
    foldAnswers();
    if (focused) [...list.querySelectorAll('details')].find(node => node.dataset.key === focused)?.querySelector('summary').focus();
  }
}

// The long-jobs keep rule adds up three runs on each side, so a campaign on it needs six.
document.getElementById('proctor-measurement-suite')?.addEventListener('change', event => {
  const limit = document.getElementById('proctor-evaluation-limit');
  if (event.target.value === 'long-jobs' && limit && Number(limit.value) < 6) limit.value = '6';
});

async function refreshProctorCampaign() {
  const card = document.getElementById('proctor-campaign-card');
  if (!card) return;
  try {
    const data = await api('/api/proctor-campaign');
    card.hidden = !data.available;
    campaignRunning = data.active === true;
    if (campaignRunning) document.getElementById('improve-live').hidden = true;
    // Asked once per visit, and only when an update's check stands where the last campaign was.
    if (isUpdateCheck(data) && !lastTry) await loadLastTry().catch(() => {});
    document.getElementById('improve-answer').textContent = campaignAnswer(data);
    if (!data.available) return;
    if (data.active) {
      const workbench = document.getElementById('workbench');
      if (workbench) workbench.open = true;
    }
    const watch = document.getElementById('improve-watch');
    if (data.active && !watch.dataset.live) watch.open = true;
    watch.dataset.live = data.active ? 'true' : '';
    document.getElementById('improve-watch-title').textContent = data.active ? 'What Argos is doing now' :
      isUpdateCheck(data) ? 'The last update’s check, step by step' : 'The last campaign, step by step';
    document.getElementById('proctor-campaign-heading').textContent = data.active ? 'Campaign running' : 'Start a campaign';
    document.getElementById('proctor-campaign-form').hidden = data.active;
    document.getElementById('proctor-campaign-start').hidden = data.active;
    const labels = {idle: 'Ready', pausing: 'Pausing chat', stopping: 'Stopping', practice: 'Practice', campaign: 'Running',
      restarting: 'Restarting Argos', completed: 'Complete', incomplete: 'Incomplete', failed: 'Failed',
      'recovery-failed': 'Recovery needed'};
    const taskNotMeasured = data.phase === 'incomplete' &&
      data.result?.campaign?.outcome === 'task-not-measured';
    document.getElementById('proctor-campaign-phase').textContent =
      taskNotMeasured ? 'Task not measured' : data.phase === 'completed' && data.can_start ? 'Ready' : (labels[data.phase] || 'Checking');
    const button = document.getElementById('proctor-campaign-start');
    button.disabled = proctorCampaignStarting || !data.can_start;
    const recoverButton = document.getElementById('proctor-campaign-recover');
    proctorCampaignRecoveryWatchId = data.recovery_watch_id || null;
    recoverButton.hidden = !data.can_recover;
    recoverButton.disabled = proctorCampaignStarting || !data.can_recover;
    recoverButton.textContent = ['read-only-incomplete-turn', 'rejected-edit-incomplete-turn',
      'refused-evaluation-incomplete-turn']
      .includes(data.recovery_kind) && data.can_recover
      ? 'Recover drained attempt' : 'Retry Argos recovery';
    const stopButton = document.getElementById('proctor-campaign-stop');
    stopButton.hidden = !data.active || data.phase === 'stopping' || data.phase === 'restarting';
    stopButton.disabled = proctorCampaignStarting || !data.active || data.phase === 'stopping';
    const measurementNote = data.active
      ? (data.measurement_suite
          ? ` It is using ${suiteName('argos-openclaw-ability/' + data.measurement_suite + '/')}, for ${data.evaluation_limit} test runs at most.`
          : ' No test was chosen, so no score can justify a change.')
      : '';
    const lifecycleLabels = {
      completed_verified: 'saved and audited', saved_unverified: 'saved; audit not verified',
      eval_failed: 'failed or incomplete', not_run: 'no saved evaluation',
      controller_timeout: 'timed out', soft_quarantined: 'verified reset required',
      hard_quarantined: 'reboot required', released: 'available',
      running: 'running', incomplete: 'incomplete', completed: 'completed', idle: 'idle', active: 'active',
    };
    const lifecycleLabel = value => lifecycleLabels[value] || 'unverified';
    const place = data.active && data.phase === 'campaign' ? campaignPlace(data) : {line: '', all: 0, done: 0};
    // After a finished campaign the answer above says what happened, so this line is only about starting again.
    document.getElementById('proctor-campaign-message').textContent = data.phase === 'completed' && data.can_start
      ? 'Ready to start.' : (data.message || 'Proctor status unavailable.') + measurementNote;
    document.getElementById('proctor-campaign-message').hidden = Boolean(place.line);
    const where = document.getElementById('proctor-campaign-place');
    where.hidden = !place.line;
    if (where.textContent !== place.line) where.textContent = place.line;
    const bar = document.getElementById('proctor-campaign-bar');
    bar.hidden = !place.all;
    bar.max = place.all || 1;
    bar.value = place.done;
    const technical = document.getElementById('proctor-campaign-technical');
    technical.textContent = (data.phase === 'completed' ? data.message || '' : '') +
      (data.evaluation_status ? ` Evaluation: ${lifecycleLabel(data.evaluation_status)}. Controller: ${lifecycleLabel(data.controller_status)}. Workload: ${lifecycleLabel(data.reservation_status)}.` : '');
    technical.hidden = data.active || !technical.textContent;
    document.getElementById('proctor-campaign-elapsed').textContent = data.active && Number.isFinite(data.elapsed_seconds)
      ? `Running for ${elapsedWords(data.elapsed_seconds)}` : '';
    renderProctorCampaignProgress(data.active && !place.line ? data.progress : null);
    // The match view (match.js) wraps the live watch with the clock, score reveal,
    // comparison and replay. Without it the plain live watch still renders.
    if (window.proctorMatch) window.proctorMatch.onLive(data);
    else renderProctorLiveEvaluation(data.progress);
    renderProctorCampaignResult(data.result);
  } catch (_) {
    if (window.proctorMatch) window.proctorMatch.onDisconnect();
  }
}

document.getElementById('proctor-campaign-start')?.addEventListener('click', async event => {
  if (proctorCampaignStarting) return;
  const ownerTask = document.getElementById('proctor-owner-task')?.value.trim() || '';
  const successCriteria = document.getElementById('proctor-success-criteria')?.value.trim() || '';
  const measurementSuite = document.getElementById('proctor-measurement-suite')?.value || null;
  const evaluationLimit = Number(document.getElementById('proctor-evaluation-limit')?.value || 4);
  if (!ownerTask || !successCriteria) {
    const message = document.getElementById('proctor-campaign-message');
    message.textContent = 'Describe a recurring task and what success looks like before starting.';
    return;
  }
  proctorCampaignStarting = true;
  const button = event.currentTarget;
  button.disabled = true;
  const message = document.getElementById('proctor-campaign-message');
  message.textContent = 'Starting the managed campaign…';
  try {
    const response = await fetch('/api/proctor-campaign/start', {
      method: 'POST', headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
      body: JSON.stringify({owner_task: ownerTask, success_criteria: successCriteria,
        measurement_suite: measurementSuite, evaluation_limit: evaluationLimit}), cache: 'no-store'
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body?.error || 'Proctor campaign unavailable.');
    message.textContent = body.message || 'Campaign started.';
  } catch (error) {
    message.textContent = error.message || 'Proctor campaign unavailable.';
  } finally {
    proctorCampaignStarting = false;
    refreshProctorCampaign();
  }
});
document.getElementById('proctor-campaign-stop')?.addEventListener('click', async event => {
  event.currentTarget.disabled = true;
  const message = document.getElementById('proctor-campaign-message');
  message.hidden = false;
  message.textContent = 'Stopping at the next safe point. Finished test runs stay saved.';
  try {
    const response = await fetch('/api/proctor-campaign/stop', {
      method: 'POST', headers: {'X-Argos-Token': token || ''}, cache: 'no-store'
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body?.error || 'Campaign stop unavailable.');
    message.textContent = body.message || 'Stop requested; waiting for safe cleanup.';
  } catch (error) {
    message.textContent = error.message || 'Campaign stop unavailable.';
  } finally {
    refreshProctorCampaign();
  }
});
document.getElementById('proctor-campaign-recover')?.addEventListener('click', async event => {
  if (proctorCampaignStarting) return;
  proctorCampaignStarting = true;
  event.currentTarget.disabled = true;
  const message = document.getElementById('proctor-campaign-message');
  message.textContent = 'Checking the saved recovery evidence…';
  try {
    const recoveryBody = proctorCampaignRecoveryWatchId
      ? JSON.stringify({watch_id: proctorCampaignRecoveryWatchId}) : undefined;
    const headers = {'X-Argos-Token': token || ''};
    if (recoveryBody) headers['Content-Type'] = 'application/json';
    const response = await fetch('/api/proctor-campaign/recover', {
      method: 'POST', headers, body: recoveryBody, cache: 'no-store'
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body?.error || 'Argos recovery retry unavailable.');
    message.textContent = body.message || 'Recovery retry started.';
  } catch (error) {
    message.textContent = error.message || 'Argos recovery retry unavailable.';
  } finally {
    proctorCampaignStarting = false;
    refreshProctorCampaign();
  }
});
setInterval(refreshProctorCampaign, 2000);
refreshProctorCampaign();

let sshRecoveryStarting = false;
let sshRecoveryRefreshing = false;
const sshRecoveryReasons = {
  'component-missing': 'The local recovery helper is missing from this image.',
  'preflight-unavailable': 'Argos could not finish the local safety check.',
  'paired-policy-unready': 'The encrypted SSH pairing or key-only policy did not pass validation.',
  'persistence-unverified': 'Encrypted persistent storage could not be verified.',
  'service-disabled': 'The paired SSH service is disabled.',
  'already-active': 'The SSH service is already active; Argos did not restart it.',
  'listener-conflict': 'Port 22 is listening while the paired SSH service is inactive. Argos blocks a restart to avoid disrupting an unverified listener.',
  'socket-conflict': 'Systemd’s SSH socket is holding port 22 while the paired SSH service is stopped.',
  'restart-failed': 'The approved SSH start failed.',
  'restart-not-verified': 'The SSH service did not pass its post-start checks.',
  'boot-changed': 'Toronado rebooted during the SSH check.'
};
function sshRecoveryReason(code) {
  return sshRecoveryReasons[code] || 'The SSH recovery check did not complete.';
}
async function refreshSshRecovery() {
  const card = document.getElementById('ssh-recovery');
  const statusNode = document.getElementById('ssh-recovery-status');
  const approvalEffectNode = document.getElementById('ssh-recovery-approval-effect');
  const evidenceNode = document.getElementById('ssh-recovery-evidence');
  const button = document.getElementById('ssh-recovery-start');
  if (!statusNode || !button || sshRecoveryRefreshing) return;
  sshRecoveryRefreshing = true;
  try {
    const data = await api('/api/ssh-recovery');
    const status = data.status;
    const job = data.job;
    const canApprove = data.available === true && Boolean(status) && data.can_restart === true &&
      data.active !== true && job?.state !== 'running';
    const isRunning = data.active === true || job?.state === 'running';
    const isHealthy = Boolean(status?.ssh_active && status?.port22_listening && status?.paired_policy_valid);
    const isAlert = !canApprove && !isRunning && !isHealthy && Boolean(
      status?.failure_code || (status?.port22_listening && !status?.ssh_active) ||
      job?.state === 'failed' || job?.state === 'refused'
    );
    if (card) {
      const state = canApprove ? 'approval' : isRunning ? 'active' : isAlert ? 'alert' : 'routine';
      const fold = document.getElementById('settings-remote-section');
      if (fold && state !== card.dataset.state && state !== 'routine') fold.open = true;
      card.dataset.state = state;
      const answer = document.getElementById('settings-remote-summary');
      if (answer) {
        answer.textContent = canApprove ? 'Off · one safe start needs your approval' : isRunning ? 'Starting…'
          : isAlert ? 'Needs attention' : isHealthy ? 'On' : 'Status not available';
        answer.dataset.tone = isAlert ? 'fail' : canApprove || isRunning ? 'warn' : '';
      }
    }
    const jobId = typeof job?.job_id === 'string' && /^[a-f0-9]{32}$/.test(job.job_id) ? job.job_id : null;
    const signedOperation = job?.receipt?.signature_status === 'signed'
      ? job.receipt?.payload?.operation : null;
    const acceptedApproval = Boolean(jobId && job.approval_count === 1 &&
      typeof job.approved_receipt_id === 'string' &&
      (job.state === 'running' || Boolean(signedOperation) || job.state === 'failed'));
    button.hidden = !canApprove;
    button.disabled = sshRecoveryStarting || !canApprove;
    button.textContent = status?.failure_code === 'socket-conflict' ?
      'Approve switch to paired SSH' : 'Approve one safe SSH start';
    button.dataset.receipt = data.receipt?.payload?.receipt_id || '';
    button.dataset.boot = status?.boot_id || '';
    if (approvalEffectNode) {
      approvalEffectNode.hidden = !canApprove;
      approvalEffectNode.textContent = status?.failure_code === 'socket-conflict'
        ? 'Approval will stop ssh.socket for this boot, then start the existing paired ssh.service. Keys and persistent settings stay unchanged.'
        : 'Approval will start the existing paired ssh.service once. Keys and persistent settings stay unchanged.';
    }
    if (!data.available || !status) {
      statusNode.textContent = 'Paired SSH status is unavailable; no service change was made.';
    } else if (data.active || job?.state === 'running') {
      statusNode.textContent = 'Argos is checking the approved SSH start. This continues if the chat turn ends.';
    } else if (status.ssh_active && status.port22_listening && status.paired_policy_valid) {
      statusNode.textContent = 'SSH is active and listening; a remote login has not been verified.';
    } else if (status.failure_code === 'socket-conflict') {
      statusNode.textContent = canApprove ?
        sshRecoveryReason('socket-conflict') :
        'Systemd’s SSH socket is holding port 22, but the signed approval check is unavailable. No service was changed.';
    } else if (status.port22_listening && !status.ssh_active) {
      statusNode.textContent = sshRecoveryReason('listener-conflict');
    } else if (job?.state === 'completed') {
      statusNode.textContent = 'SSH is active, port 22 is listening, and the paired policy passed for this boot.';
    } else if (job?.state === 'failed' || job?.state === 'refused') {
      statusNode.textContent = `${sshRecoveryReason(job.failure_code)} No keys or policy were changed.`;
    } else if (canApprove) {
      statusNode.textContent = 'SSH is stopped. One safe start is available; encrypted persistence and paired key-only policy checks passed for this boot.';
    } else if (status.failure_code) {
      statusNode.textContent = `${sshRecoveryReason(status.failure_code)} No settings were changed.`;
    } else {
      statusNode.textContent = 'Paired SSH is not ready; the checks do not permit an automatic start.';
    }
    if (evidenceNode) {
      const verifiedNow = Boolean(status && job?.state === 'completed' && job.boot_id &&
        job.receipt?.signature_status === 'signed' &&
        job.receipt?.payload?.operation?.status === 'completed' &&
        status.boot_id === job.boot_id && status.persistence_state === 'verified' &&
        status.paired_policy_valid === true && status.ssh_enabled === true &&
        status.ssh_active === true && status.port22_listening === true);
      const duration = Number.isFinite(signedOperation?.approval_to_check_seconds) &&
        signedOperation.approval_to_check_seconds >= 0 && signedOperation.approval_to_check_seconds <= 86400
        ? signedOperation.approval_to_check_seconds : null;
      const elapsedText = duration !== null
        ? ` · ${duration.toFixed(1)} s approval-to-host-check${signedOperation.timing_basis === 'reconciled-observation' ? ' (observed after service restart)' : ''}` : '';
      if (acceptedApproval && verifiedNow) {
        evidenceNode.textContent = `Same-boot SSH service readiness verified; remote login not checked · 1 accepted dashboard approval${elapsedText}.`;
      } else if (acceptedApproval && job?.state === 'running') {
        const approvedAt = typeof job.approved_at_utc === 'string' ? Date.parse(job.approved_at_utc) : NaN;
        const runningText = Number.isFinite(approvedAt)
          ? ` · ${Math.max(0, (Date.now() - approvedAt) / 1000).toFixed(1)} s since approval` : '';
        evidenceNode.textContent = `1 accepted dashboard approval · recovery check is still running${runningText}.`;
      } else if (acceptedApproval) {
        evidenceNode.textContent = `1 accepted dashboard approval · no same-boot ready result is verified${elapsedText}.`;
      } else if (status?.ssh_active && status?.port22_listening && status?.paired_policy_valid) {
        evidenceNode.textContent = 'SSH was already ready at this check; no recovery action was recorded.';
      } else if (status) {
        evidenceNode.textContent = 'No accepted dashboard recovery is recorded for this status.';
      } else {
        evidenceNode.textContent = 'No verified recovery outcome is available.';
      }
    }
  } catch (_) {
    if (card) card.dataset.state = 'routine';
    const answer = document.getElementById('settings-remote-summary');
    if (answer) { answer.textContent = 'Status not available'; answer.dataset.tone = ''; }
    statusNode.textContent = 'Paired SSH status is temporarily unavailable.';
    if (approvalEffectNode) approvalEffectNode.hidden = true;
    if (evidenceNode) evidenceNode.textContent = 'No verified recovery outcome is available.';
    button.hidden = true;
    button.disabled = true;
  } finally {
    sshRecoveryRefreshing = false;
  }
}
document.getElementById('ssh-recovery-start')?.addEventListener('click', async event => {
  if (sshRecoveryStarting) return;
  const button = event.currentTarget;
  const receipt_id = button.dataset.receipt || '';
  const boot_id = button.dataset.boot || '';
  if (!receipt_id || !boot_id) return;
  sshRecoveryStarting = true;
  button.disabled = true;
  const statusNode = document.getElementById('ssh-recovery-status');
  statusNode.textContent = 'Starting the already-paired SSH service…';
  try {
    const response = await fetch('/api/ssh-recovery/start', {
      method: 'POST', headers: {'X-Argos-Token': token || '', 'Content-Type': 'application/json'},
      body: JSON.stringify({receipt_id, boot_id}), cache: 'no-store'
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body?.error || 'The verified SSH start was refused.');
    statusNode.textContent = 'The fixed SSH recovery job is running. This continues if the chat turn ends.';
  } catch (error) {
    statusNode.textContent = error.message || 'The verified SSH start was refused.';
  } finally {
    sshRecoveryStarting = false;
    refreshSshRecovery();
  }
});
setInterval(refreshSshRecovery, 5000);
refreshSshRecovery();

'use strict';
const token = new URLSearchParams(location.search).get('token') || '';
const phone = document.body.hasAttribute('data-watch-only');
const $ = id => document.getElementById(id);
const input = $('archive-query');
const clearBtn = $('archive-clear');
const results = $('core-results');
const statusLine = $('search-status');
const language = $('zim-language');
const zimSearch = $('zim-search-link');
const zimBrowse = $('kiwix-browse-link');

let kiwixReady = false;
let coreReady = false;
let statusPhase = 'checking';
let archiveStatusView = null;
let currentEmptyState = null;
let statusGeneration = 0;
let searchGeneration = 0;
let searchController = null;
let articleGeneration = 0;
let articleController = null;
let articleOpen = false;
let lastOpenedTrigger = null;

function kiwixSearchUrl(query = '', lang = 'eng') {
  const base = 'http://127.0.0.1:8080/';
  const cleaned = String(query || '').trim();
  if (!cleaned) return base;
  return `${base}search?pattern=${encodeURIComponent(cleaned)}&books.filter.lang=${encodeURIComponent(lang || 'eng')}`;
}

function isMissingAttr(value) {
  return typeof value !== 'string' || !value.trim();
}

function formatAttribution(source, license) {
  const sourceMissing = isMissingAttr(source);
  const licenseMissing = isMissingAttr(license);
  return {
    sourceText: sourceMissing ? 'Source not listed' : source.trim(),
    sourceMissing,
    licenseText: licenseMissing ? 'License not listed' : license.trim(),
    licenseMissing,
  };
}

function kiwixStatusKind(phase, view) {
  if (phase === 'checking') return 'checking';
  if (phase !== 'loaded' || !view || typeof view !== 'object') return 'unknown';
  return view.kiwix === true ? 'ready' : 'offline';
}

function emptyStateMessage(kind, kiwixKind) {
  if (kind === 'index-unavailable') {
    if (kiwixKind === 'ready') return 'The curated guide index could not be read, though Kiwix full-text search is online.';
    if (kiwixKind === 'offline') return 'The curated guide index could not be read and Kiwix is offline right now. Check the archive mount and refresh status.';
    if (kiwixKind === 'checking') return 'The curated guide index could not be read. Checking whether Kiwix full-text search is available…';
    return 'The curated guide index could not be read, and Kiwix status is currently unavailable.';
  }
  if (kind === 'search-error') {
    if (kiwixKind === 'ready') return 'Could not read curated guides right now. Kiwix full-text search is still online.';
    if (kiwixKind === 'offline') return 'Could not read curated guides and Kiwix is offline right now. Check the archive mount and refresh status.';
    if (kiwixKind === 'checking') return 'Could not read curated guides right now. Checking whether Kiwix full-text search is available…';
    return 'Could not read curated guides, and Kiwix status is currently unavailable.';
  }
  if (kiwixKind === 'ready') return 'Try broader terms, choose a topic above, or search the full Kiwix archive.';
  if (kiwixKind === 'offline') return 'Try broader terms or choose a topic above. Kiwix full-text search is offline right now.';
  if (kiwixKind === 'checking') return 'Try broader terms or choose a topic above. Checking whether Kiwix full-text search is available…';
  return 'Try broader terms or choose a topic above. Kiwix status is currently unavailable.';
}

function formatSearchCount(itemsLength, query, limit = 30) {
  if (!itemsLength) return `No curated guide matched “${query}”.`;
  const capNote = itemsLength >= limit ? ` (top ${limit} shown)` : '';
  return `Showing ${itemsLength} curated guide${itemsLength === 1 ? '' : 's'} for “${query}”${capNote}.`;
}

function describeArchiveStatus(view) {
  if (!view || typeof view !== 'object') {
    return {
      coreReady: false,
      kiwixReady: false,
      pulseState: 'unavailable',
      title: 'Archive status unavailable',
      coreLabel: 'Curated guides: status unavailable',
      coreState: 'unavailable',
      zimLabel: 'Kiwix reader: status unavailable',
      zimState: 'unavailable',
      vectorLabel: 'Agent vector index: unknown',
      vectorState: 'unavailable',
      note: 'Could not reach the local archive status endpoint. Retry after checking the dashboard service.',
      resultCount: 'Status unavailable',
      kiwixCardNote: 'Could not verify whether Kiwix is online right now. Retry status refresh to check.',
    };
  }
  const hasCore = view.available === true;
  const hasKiwix = view.kiwix === true;
  const mounted = view.mounted === true;
  const zimCount = Number.isInteger(view.zim_count) && view.zim_count >= 0 ? view.zim_count : null;
  const coreCount = Number.isInteger(view.core_count) && view.core_count >= 0 ? view.core_count : null;
  const coreLabel = hasCore
    ? `Curated guides: ${coreCount ?? 0} indexed`
    : (mounted && view.index_error ? 'Curated guides: index unreadable'
      : (mounted ? 'Curated guides: unavailable' : 'Curated guides: SSD not mounted'));
  const zimLabel = hasKiwix
    ? `Kiwix reader: online${zimCount !== null ? ` (${zimCount} archive${zimCount === 1 ? '' : 's'})` : ''}`
    : (zimCount && zimCount > 0 ? `Kiwix reader: offline (${zimCount} archive${zimCount === 1 ? '' : 's'} found)` : 'Kiwix reader: offline');
  const vecState = view.vectors === 'ready' ? 'ready' : 'unavailable';
  const vectorLabel = `Agent vector index: ${view.vectors || 'unknown'}`;

  let title = 'Archive SSD is not mounted';
  let pulseState = 'unavailable';
  let note = 'Connect and mount the archive SSD on this computer, then refresh status.';
  if (hasCore && hasKiwix) {
    title = 'Curated guides and Kiwix are ready';
    pulseState = 'ready';
    note = 'Search stays on this computer. Kiwix opens separately in a new tab.';
  } else if (hasCore && !hasKiwix) {
    title = 'Curated guides ready · Kiwix offline';
    pulseState = 'partial';
    note = 'You can search curated guides now. Start the local Kiwix reader to enable full-text archive search.';
  } else if (!hasCore && hasKiwix) {
    title = 'Kiwix ready · curated guides unavailable';
    pulseState = 'partial';
    note = mounted
      ? 'Full-text Kiwix search is available. The curated core index could not be read.'
      : 'Kiwix is reachable, though the archive SSD mount was not reported.';
  } else if (mounted) {
    title = 'Archive mounted · guides and Kiwix unavailable';
    note = view.index_error
      ? 'The archive SSD is mounted, but core/INDEX.json could not be read and Kiwix is offline.'
      : 'The archive SSD is mounted, but neither the curated index nor Kiwix is currently available.';
  }
  return {
    coreReady: hasCore,
    kiwixReady: hasKiwix,
    pulseState,
    title,
    coreLabel,
    coreState: hasCore ? 'ready' : 'unavailable',
    zimLabel,
    zimState: hasKiwix ? 'ready' : 'unavailable',
    vectorLabel,
    vectorState: vecState,
    note,
    resultCount: hasCore ? `${coreCount ?? 0} indexed` : 'Guides unavailable',
    kiwixCardNote: hasKiwix
      ? 'Wikipedia, WikiMed, practical references, Stack Exchange collections, books, and maps served locally from the archive SSD.'
      : (zimCount && zimCount > 0
        ? `Found ${zimCount} ZIM archive${zimCount === 1 ? '' : 's'}, but the local Kiwix reader is not reachable right now.`
        : 'The local Kiwix reader is currently offline. Check the archive mount and Kiwix service on this computer.'),
  };
}

function setExternalLinkState(anchor, enabled, url) {
  if (!anchor) return;
  if (phone || !enabled || !url) {
    anchor.removeAttribute('href');
    anchor.setAttribute('aria-disabled', 'true');
    anchor.setAttribute('tabindex', '-1');
    return;
  }
  anchor.href = url;
  anchor.setAttribute('aria-disabled', 'false');
  anchor.removeAttribute('tabindex');
}

function updateTopicChipState(query) {
  const norm = String(query || '').trim().toLowerCase();
  document.querySelectorAll('.topic-chip').forEach(button => {
    const match = Boolean(norm) && norm === String(button.dataset.query || '').trim().toLowerCase();
    button.setAttribute('aria-pressed', String(match));
  });
}

function syncEmptyState() {
  if (!currentEmptyState) return;
  const kState = kiwixStatusKind(statusPhase, archiveStatusView);
  currentEmptyState.messageEl.textContent = emptyStateMessage(currentEmptyState.kind, kState);
  const link = currentEmptyState.kiwixLink;
  if (!link) return;
  const canSearchKiwix = !phone && kState === 'ready' && Boolean(currentEmptyState.query);
  if (canSearchKiwix) {
    link.textContent = `Search Kiwix for “${currentEmptyState.query}” ↗`;
    setExternalLinkState(link, true, kiwixSearchUrl(currentEmptyState.query, language.value));
    link.hidden = false;
  } else {
    setExternalLinkState(link, false, '');
    link.hidden = true;
  }
}

function updateKiwixLinks() {
  const trimmed = input.value.trim();
  clearBtn.hidden = !trimmed && !results.children.length;
  updateTopicChipState(trimmed);
  if (phone) {
    setExternalLinkState(zimSearch, false, '');
    setExternalLinkState(zimBrowse, false, '');
    syncEmptyState();
    return;
  }
  const kState = kiwixStatusKind(statusPhase, archiveStatusView);
  setExternalLinkState(zimSearch, Boolean(trimmed && kState === 'ready'), kiwixSearchUrl(trimmed, language.value));
  setExternalLinkState(zimBrowse, kState === 'ready', kiwixSearchUrl('', language.value));
  const hint = $('search-route-hint');
  if (hint) {
    if (kState === 'offline') {
      hint.textContent = coreReady
        ? 'The book service is offline right now. Guides for Argos remain searchable here.'
        : 'The book service is offline and guides are unavailable. Check status below after reconnecting the archive drive.';
    } else if (kState === 'unknown') {
      hint.textContent = 'Book service status is unavailable. Refresh status below to check full-text search.';
    } else if (kState === 'checking') {
      hint.textContent = 'Checking whether guides and full-text books are available…';
    } else {
      hint.textContent = 'Guides list their source, license, and file path. Full-text books open in a new tab.';
    }
  }
  syncEmptyState();
}

async function api(path, signal) {
  const response = await fetch(path, {
    headers: phone ? {} : {'X-Argos-Token': token},
    cache: 'no-store',
    signal,
  });
  let value = null;
  try { value = await response.json(); } catch (_) {}
  if (!response.ok) throw new Error(value?.error || 'Local archive request failed');
  return value;
}

function plainArchiveLabels(view, info) {
  if (!view || typeof view !== 'object') {
    return {
      title: 'Archive status unavailable',
      coreLabel: 'Guides for Argos: status unavailable',
      zimLabel: 'Book service: status unavailable',
      vectorLabel: 'Smart search index: unknown',
      note: 'Could not reach the local archive status check. Select Refresh status to retry.',
      kiwixCardNote: 'Could not verify whether the book service is running right now.',
    };
  }
  const hasCore = view.available === true;
  const hasKiwix = view.kiwix === true;
  const mounted = view.mounted === true;
  const zimCount = Number.isInteger(view.zim_count) && view.zim_count >= 0 ? view.zim_count : null;
  const coreCount = Number.isInteger(view.core_count) && view.core_count >= 0 ? view.core_count : null;
  const coreLabel = hasCore
    ? `Guides for Argos: ${coreCount ?? 0} ready`
    : (mounted && view.index_error ? 'Guides for Argos: index unreadable'
      : (mounted ? 'Guides for Argos: unavailable' : 'Guides for Argos: drive not connected'));
  const zimLabel = hasKiwix
    ? `Book service: online${zimCount !== null ? ` (${zimCount} book${zimCount === 1 ? '' : 's'})` : ''}`
    : (zimCount && zimCount > 0 ? `Book service: offline (${zimCount} book${zimCount === 1 ? '' : 's'} found)` : 'Book service: offline');
  const vectorLabel = `Smart search index: ${view.vectors || 'unknown'}`;
  let title = 'Archive drive is not connected';
  let note = 'Connect the archive drive on this computer, then select Refresh status.';
  if (hasCore && hasKiwix) {
    title = 'Guides and full-text books are ready';
    note = 'Search stays on this computer. Full-text books open in a new tab.';
  } else if (hasCore && !hasKiwix) {
    title = 'Guides ready · book service offline';
    note = 'You can search guides for Argos now. Start the local book service to search full-text books.';
  } else if (!hasCore && hasKiwix) {
    title = 'Books ready · guides unavailable';
    note = mounted
      ? 'Full-text book search is available. The guide index could not be read.'
      : 'The book service is reachable, though the archive drive was not reported.';
  } else if (mounted) {
    title = 'Archive drive connected · guides and books unavailable';
    note = 'The archive drive is connected, but neither the guide index nor the book service is available right now.';
  }
  const kiwixCardNote = hasKiwix
    ? 'Encyclopedias, medical references, practical guides, books, and maps served locally from the archive drive.'
    : (zimCount && zimCount > 0
      ? `Found ${zimCount} book${zimCount === 1 ? '' : 's'}, but the local book service is not running right now.`
      : 'The local book service is currently offline. Check the archive drive and service on this computer.');
  return {title, coreLabel, zimLabel, vectorLabel, note, kiwixCardNote};
}
function applyStatus(view, nextPhase) {
  statusPhase = nextPhase || (view ? 'loaded' : 'unknown');
  archiveStatusView = view;
  const info = describeArchiveStatus(view);
  const plain = plainArchiveLabels(view, info);
  coreReady = info.coreReady;
  kiwixReady = info.kiwixReady;
  $('archive-state-title').textContent = plain.title;
  const answer = $('archive-answer');
  if (answer) {
    if (!view || typeof view !== 'object') {
      answer.textContent = 'Could not check whether the archive drive is connected right now. Select Refresh status to try again.';
    } else if (info.coreReady && info.kiwixReady) {
      answer.textContent = 'Guides for Argos and full-text books are ready offline.';
    } else if (info.coreReady) {
      answer.textContent = 'Guides for Argos are ready. Full-text books are offline right now.';
    } else if (info.kiwixReady) {
      answer.textContent = 'Full-text books are ready, but the guide index could not be read.';
    } else if (view.mounted === true) {
      answer.textContent = 'The archive drive is connected, but guides and books are unavailable right now.';
    } else {
      answer.textContent = 'The archive drive is not connected. Reconnect it on this computer, then select Refresh status.';
    }
  }
  document.querySelector('.state-pulse').dataset.state = info.pulseState;
  for (const [id, label, state] of [
    ['core-state', plain.coreLabel, info.coreState],
    ['zim-state', plain.zimLabel, info.zimState],
    ['vector-state', plain.vectorLabel, info.vectorState],
  ]) {
    const node = $(id);
    node.textContent = label;
    node.dataset.state = state;
  }
  const noteEl = $('archive-state-note');
  const unmountedBothOff = Boolean(view && typeof view === 'object' && !info.coreReady && !info.kiwixReady && view.mounted !== true);
  noteEl.textContent = unmountedBothOff ? '' : plain.note;
  noteEl.hidden = unmountedBothOff || !plain.note;
  $('result-count').textContent = info.resultCount;
  $('kiwix-card-copy').textContent = plain.kiwixCardNote;
  const techBody = $('archive-tech-body');
  if (techBody) {
    techBody.replaceChildren();
    addText(techBody, 'p', `${info.title}. ${info.coreLabel} · ${info.zimLabel} · ${info.vectorLabel}.`);
    if (info.note) addText(techBody, 'p', info.note);
  }
  updateKiwixLinks();
}

async function refreshStatus() {
  const gen = ++statusGeneration;
  const btn = $('archive-refresh');
  if (btn) btn.disabled = true;
  try {
    const view = await api(`/api/archive/status?token=${encodeURIComponent(token)}`);
    if (gen !== statusGeneration) return;
    applyStatus(view, 'loaded');
  } catch (_) {
    if (gen !== statusGeneration) return;
    applyStatus(null, 'unknown');
  } finally {
    if (btn && gen === statusGeneration) btn.disabled = false;
  }
}

function addText(parent, tag, text, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = text || '';
  parent.append(node);
  return node;
}

function showEmptyState(kind, query) {
  const trimmedQuery = String(query || '').trim();
  const box = addText(results, 'div', '', 'empty-state');
  const messageEl = addText(box, 'p', emptyStateMessage(kind, kiwixStatusKind(statusPhase, archiveStatusView)));
  const actions = document.createElement('div');
  actions.className = 'empty-state-actions';
  let kiwixLink = null;
  if (!phone) {
    kiwixLink = addText(actions, 'a', '', 'secondary-action');
    kiwixLink.target = '_blank';
    kiwixLink.rel = 'noopener noreferrer';
    kiwixLink.setAttribute('referrerpolicy', 'no-referrer');
    kiwixLink.hidden = true;
    const atlasLink = addText(actions, 'a', 'Browse topics & map →', 'secondary-action');
    atlasLink.href = `/atlas?token=${encodeURIComponent(token)}`;
  }
  if (trimmedQuery) {
    const reset = addText(actions, 'button', 'Clear search', 'clear-btn');
    reset.type = 'button';
    reset.addEventListener('click', resetSearch);
  }
  if (actions.children.length) box.append(actions);
  currentEmptyState = {kind, query: trimmedQuery, messageEl, kiwixLink};
  syncEmptyState();
}

function renderResults(value) {
  results.replaceChildren();
  currentEmptyState = null;
  if (!value || !value.available) {
    statusLine.textContent = 'Guides index is unavailable.';
    showEmptyState('index-unavailable', value?.query || input.value.trim());
    updateKiwixLinks();
    return;
  }
  const items = Array.isArray(value.results) ? value.results : [];
  statusLine.textContent = !items.length
    ? `No guide matched “${value.query}”.`
    : `Showing ${items.length} guide${items.length === 1 ? '' : 's'} for “${value.query}”${items.length >= 30 ? ' (top 30 shown)' : ''}.`;
  if (!items.length) {
    showEmptyState('no-matches', value.query);
    updateKiwixLinks();
    return;
  }
  for (const item of items) {
    const card = document.createElement('article');
    card.className = 'result-card';
    const titleRow = document.createElement('div');
    titleRow.className = 'result-title';
    const open = addText(titleRow, 'button', item.title || item.path || 'Untitled guide', '');
    open.type = 'button';
    open.addEventListener('click', () => openArticle(item.path, open));
    addText(titleRow, 'span', '↗', 'result-arrow');
    card.append(titleRow);
    if (item.summary) addText(card, 'p', item.summary, '');
    const tags = Array.isArray(item.tags) ? item.tags : String(item.tags || '').split(/[;,]/).map(s => s.trim()).filter(Boolean);
    if (tags.length) {
      const tagRow = document.createElement('div');
      tagRow.className = 'result-meta';
      for (const tag of tags.slice(0, 8)) addText(tagRow, 'span', String(tag), 'tag');
      card.append(tagRow);
    }
    const attr = formatAttribution(item.source, item.license);
    const meta = document.createElement('div');
    meta.className = 'source-grid';
    const src = addText(meta, 'span', `Source: ${attr.sourceText}`, attr.sourceMissing ? 'attr-missing' : '');
    const lic = addText(meta, 'span', `License: ${attr.licenseText}`, attr.licenseMissing ? 'attr-missing' : '');
    src.dataset.missing = String(attr.sourceMissing);
    lic.dataset.missing = String(attr.licenseMissing);
    if (item.path) {
      const pathLine = document.createElement('span');
      pathLine.append('Path: ');
      addText(pathLine, 'code', item.path);
      meta.append(pathLine);
    }
    card.append(meta);
    results.append(card);
  }
  updateKiwixLinks();
}

function resetSearch() {
  searchGeneration++;
  if (searchController) { searchController.abort(); searchController = null; }
  closeArticle({restoreFocus: false});
  currentEmptyState = null;
  input.value = '';
  results.replaceChildren();
  statusLine.textContent = 'Choose a topic or search guides for Argos above.';
  updateKiwixLinks();
  input.focus();
}

async function searchCore(query) {
  const gen = ++searchGeneration;
  if (searchController) searchController.abort();
  searchController = null;
  closeArticle({restoreFocus: false});
  currentEmptyState = null;
  const trimmed = String(query || '').trim();
  updateKiwixLinks();
  if (!trimmed) {
    results.replaceChildren();
    statusLine.textContent = 'Enter a phrase or choose a topic to search guides for Argos.';
    return;
  }
  const controller = new AbortController();
  searchController = controller;
  statusLine.textContent = 'Searching guides for Argos…';
  results.replaceChildren();
  try {
    const value = await api(`/api/archive/search?token=${encodeURIComponent(token)}&q=${encodeURIComponent(trimmed)}`, controller.signal);
    if (gen !== searchGeneration) return;
    renderResults(value);
  } catch (err) {
    if (gen !== searchGeneration || err?.name === 'AbortError') return;
    results.replaceChildren();
    statusLine.textContent = 'Could not read the guides index.';
    showEmptyState('search-error', trimmed);
    updateKiwixLinks();
  } finally {
    if (searchController === controller) searchController = null;
  }
}

function renderMarkdown(text) {
  const root = document.createElement('div');
  root.className = 'article-content';
  let paragraph = [];
  let list = null;
  const flushParagraph = () => {
    if (paragraph.length) addText(root, 'p', paragraph.join(' '));
    paragraph = [];
  };
  const closeList = () => { list = null; };
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.trim();
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    const bullet = /^(?:[-*+]\s+|\d+[.)]\s+)(.*)$/.exec(line);
    if (!line) { flushParagraph(); closeList(); continue; }
    if (heading) {
      flushParagraph(); closeList();
      const level = Math.min(4, heading[1].length + 1);
      addText(root, `h${level}`, heading[2]);
    } else if (bullet) {
      flushParagraph();
      if (!list) { list = document.createElement('ul'); root.append(list); }
      addText(list, 'li', bullet[1]);
    } else if (line.startsWith('>')) {
      flushParagraph(); closeList(); addText(root, 'blockquote', line.replace(/^>\s?/, ''));
    } else if (/^([-*_])\1\1+$/.test(line)) {
      flushParagraph(); closeList(); root.append(document.createElement('hr'));
    } else {
      closeList(); paragraph.push(line);
    }
  }
  flushParagraph();
  return root;
}

function clearArticleFields() {
  $('article-summary').textContent = '';
  const src = $('article-source');
  const lic = $('article-license');
  src.textContent = '';
  lic.textContent = '';
  src.classList.remove('attr-missing');
  lic.classList.remove('attr-missing');
  $('article-path').textContent = '';
  $('article-truncated').hidden = true;
  $('article-content').replaceChildren();
}

function closeArticle({restoreFocus = true} = {}) {
  articleOpen = false;
  articleGeneration++;
  if (articleController) { articleController.abort(); articleController = null; }
  clearArticleFields();
  $('article-title').textContent = '';
  $('article-panel').hidden = true;
  if (restoreFocus) {
    const target = lastOpenedTrigger && lastOpenedTrigger.isConnected ? lastOpenedTrigger : input;
    target.focus();
  }
  lastOpenedTrigger = null;
}

async function openArticle(path, triggerEl = null) {
  const gen = ++articleGeneration;
  if (articleController) articleController.abort();
  const controller = new AbortController();
  articleController = controller;
  articleOpen = true;
  lastOpenedTrigger = triggerEl || document.activeElement;

  const panel = $('article-panel');
  clearArticleFields();
  $('article-title').textContent = 'Opening curated guide…';
  panel.hidden = false;
  panel.scrollIntoView({behavior: 'smooth', block: 'start'});
  try {
    const article = await api(`/api/archive/article?token=${encodeURIComponent(token)}&path=${encodeURIComponent(path)}`, controller.signal);
    if (gen !== articleGeneration || !articleOpen) return;
    $('article-title').textContent = article.title || article.path || 'Untitled guide';
    $('article-summary').textContent = article.summary || '';
    const attr = formatAttribution(article.source, article.license);
    const src = $('article-source');
    const lic = $('article-license');
    src.textContent = attr.sourceMissing ? 'Source not listed in index' : attr.sourceText;
    src.classList.toggle('attr-missing', attr.sourceMissing);
    lic.textContent = attr.licenseMissing ? 'License not listed in index' : attr.licenseText;
    lic.classList.toggle('attr-missing', attr.licenseMissing);
    $('article-path').textContent = article.path || '';
    $('article-truncated').hidden = !article.truncated;
    $('article-content').replaceChildren(renderMarkdown(article.content));
    $('article-title').focus({preventScroll: true});
  } catch (err) {
    if (gen !== articleGeneration || !articleOpen || err?.name === 'AbortError') return;
    clearArticleFields();
    $('article-title').textContent = 'Could not open this guide';
    $('article-summary').textContent = 'The guide may have been moved, removed from the index, or disconnected.';
    $('article-title').focus({preventScroll: true});
  } finally {
    if (articleController === controller) articleController = null;
  }
}

$('archive-search-form').addEventListener('submit', event => { event.preventDefault(); searchCore(input.value); });
clearBtn.addEventListener('click', resetSearch);
input.addEventListener('input', updateKiwixLinks);
language.addEventListener('change', updateKiwixLinks);
document.querySelectorAll('.topic-chip').forEach(button => button.addEventListener('click', () => {
  input.value = button.dataset.query || '';
  searchCore(input.value);
}));
$('close-article').addEventListener('click', () => closeArticle({restoreFocus: true}));
$('close-article-bottom').addEventListener('click', () => closeArticle({restoreFocus: true}));
$('article-panel').addEventListener('keydown', event => {
  if (event.key === 'Escape') closeArticle({restoreFocus: true});
});
$('archive-refresh').addEventListener('click', refreshStatus);
zimSearch.addEventListener('click', event => { if (phone || !input.value.trim() || !kiwixReady) event.preventDefault(); });
zimBrowse.addEventListener('click', event => { if (phone || !kiwixReady) event.preventDefault(); });

const libLink = $('archive-library-link');
if (libLink && phone) libLink.href = '/library/';

if (phone) {
  for (const id of ['atlas-header-link', 'home-header-link', 'atlas-route-link', 'atlas-aside-link', 'kiwix-card']) {
    const node = $(id);
    if (node) node.hidden = true;
  }
}

updateKiwixLinks();
refreshStatus();

const selectedGuide = new URLSearchParams(location.search).get('guide');
if (selectedGuide) openArticle(selectedGuide, input);

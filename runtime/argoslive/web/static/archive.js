const token = new URLSearchParams(location.search).get('token') || '';
const $ = id => document.getElementById(id);
const input = $('archive-query');
const results = $('core-results');
const statusLine = $('search-status');
const language = $('zim-language');
const zimSearch = $('zim-search-link');
const zimBrowse = $('kiwix-browse-link');
let kiwixReady = false;

async function api(path) {
  const response = await fetch(path, {headers: {'X-Argos-Token': token}, cache: 'no-store'});
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || 'Local archive request failed');
  return value;
}

function kiwixUrl(query = '') {
  const base = 'http://127.0.0.1:8080/';
  if (!query.trim()) return base;
  return `${base}search?pattern=${encodeURIComponent(query.trim())}&books.filter.lang=${encodeURIComponent(language.value)}`;
}

function updateKiwixLinks() {
  zimSearch.href = kiwixUrl(input.value);
  zimBrowse.href = kiwixUrl();
  zimSearch.setAttribute('aria-disabled', input.value.trim() && kiwixReady ? 'false' : 'true');
  zimBrowse.setAttribute('aria-disabled', kiwixReady ? 'false' : 'true');
}

function showStatus(view) {
  const title = $('archive-state-title');
  const pulse = document.querySelector('.state-pulse');
  kiwixReady = Boolean(view.kiwix);
  const facts = [
    [$('core-state'), view.available ? `${view.core_count} curated index entries` : (view.mounted ? 'Core index unavailable' : 'Core library unavailable'), view.available],
    [$('zim-state'), view.kiwix ? `${view.zim_count} Kiwix archives · ready` : 'Kiwix server unavailable', view.kiwix],
    [$('vector-state'), `Agent vector index ${view.vectors || 'unknown'}`, view.vectors === 'ready'],
  ];
  title.textContent = view.available ? (view.kiwix ? 'Archive is ready for browsing' : 'Core library is ready')
    : (view.mounted ? 'Archive mounted, core index unavailable' : 'Archive SSD is not mounted');
  pulse.dataset.state = view.available ? 'ready' : 'unavailable';
  for (const [node, label, ready] of facts) {
    node.textContent = label;
    node.dataset.state = ready ? 'ready' : 'unavailable';
  }
  $('archive-state-note').textContent = view.available
    ? 'Search stays on this computer. Kiwix opens from the local archive service.'
    : (view.mounted ? 'The SSD is mounted, but its core index could not be read. Check the archive files and refresh.'
      : 'Connect and mount the archive SSD on Toronado, then refresh this page.');
  $('result-count').textContent = view.available ? `${view.core_count} index entries` : 'Library offline';
  updateKiwixLinks();
}

function addText(parent, tag, text, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = text || '';
  parent.append(node);
  return node;
}

function renderResults(value) {
  results.replaceChildren();
  if (!value.available) {
    statusLine.textContent = 'The curated index is unavailable. Check that the archive SSD is mounted.';
    return;
  }
  const items = value.results || [];
  statusLine.textContent = items.length
    ? `${items.length} matching guide${items.length === 1 ? '' : 's'} for “${value.query}”.`
    : `No core guide matched “${value.query}”. Try a broader phrase or search the Kiwix collection.`;
  if (!items.length) {
    const empty = addText(results, 'div', '', 'empty-state');
    empty.textContent = 'No curated guide matched those words. Search the full Kiwix collection for Wikipedia, WikiMed, and the other archived references.';
    return;
  }
  for (const item of items) {
    const card = document.createElement('article');
    card.className = 'result-card';
    const titleRow = document.createElement('div');
    titleRow.className = 'result-title';
    const open = addText(titleRow, 'button', item.title, '');
    open.type = 'button';
    open.addEventListener('click', () => openArticle(item.path));
    addText(titleRow, 'span', '↗', 'result-arrow');
    card.append(titleRow);
    if (item.summary) addText(card, 'p', item.summary, '');
    const tags = Array.isArray(item.tags) ? item.tags : String(item.tags || '').split(/[;,]/).filter(Boolean);
    if (tags.length) {
      const tagRow = document.createElement('div');
      tagRow.className = 'result-meta';
      for (const tag of tags.slice(0, 8)) addText(tagRow, 'span', String(tag), 'tag');
      card.append(tagRow);
    }
    const provenance = [item.source, item.license].filter(Boolean).join(' · ');
    if (provenance) addText(card, 'p', provenance, 'source-line');
    results.append(card);
  }
}

async function searchCore(query) {
  query = query.trim();
  updateKiwixLinks();
  if (!query) {
    statusLine.textContent = 'Enter a phrase or choose a topic to search the curated core.';
    return;
  }
  statusLine.textContent = 'Searching the curated index…';
  results.replaceChildren();
  try {
    const value = await api(`/api/archive/search?token=${encodeURIComponent(token)}&q=${encodeURIComponent(query)}`);
    renderResults(value);
  } catch (_) {
    statusLine.textContent = 'Could not read the core index. Check the archive mount and refresh.';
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

async function openArticle(path) {
  const panel = $('article-panel');
  panel.hidden = false;
  $('article-title').textContent = 'Opening source…';
  panel.scrollIntoView({behavior: 'smooth', block: 'start'});
  try {
    const article = await api(`/api/archive/article?token=${encodeURIComponent(token)}&path=${encodeURIComponent(path)}`);
    $('article-title').textContent = article.title;
    $('article-summary').textContent = article.summary;
    $('article-source').textContent = article.source || 'See attribution in the source file';
    $('article-license').textContent = article.license || 'See source file';
    $('article-path').textContent = article.path;
    $('article-truncated').hidden = !article.truncated;
    const content = $('article-content');
    content.replaceChildren(renderMarkdown(article.content));
  } catch (_) {
    $('article-title').textContent = 'Could not open this source';
    $('article-summary').textContent = 'The file may have been moved or the archive may have been disconnected.';
    $('article-content').replaceChildren();
  }
}

$('archive-search-form').addEventListener('submit', event => { event.preventDefault(); searchCore(input.value); });
input.addEventListener('input', updateKiwixLinks);
language.addEventListener('change', updateKiwixLinks);
document.querySelectorAll('.topic-chip').forEach(button => button.addEventListener('click', () => {
  input.value = button.dataset.query || '';
  searchCore(input.value);
}));
$('close-article').addEventListener('click', () => { $('article-panel').hidden = true; });
zimSearch.addEventListener('click', event => { if (!input.value.trim() || !kiwixReady) event.preventDefault(); });
zimBrowse.addEventListener('click', event => { if (!kiwixReady) event.preventDefault(); });

updateKiwixLinks();
api(`/api/archive/status?token=${encodeURIComponent(token)}`).then(showStatus).catch(() => {
  $('archive-state-title').textContent = 'Archive status unavailable';
  $('archive-state-note').textContent = 'Refresh this page after checking the local archive service.';
});

const selectedGuide = new URLSearchParams(location.search).get('guide');
if (selectedGuide) openArticle(selectedGuide);

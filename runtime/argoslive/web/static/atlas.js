'use strict';
const el = id => document.getElementById(id);
const phone = document.body.hasAttribute('data-watch-only');
const token = phone ? '' : (new URLSearchParams(location.search).get('token') || '');
const groups = [
  ['Encyclopedias','#59e4d2',/^wikipedia_(?!en_medicine)/],
  ['Computing','#82aaff',/^stackoverflow/],
  ['Practical skills','#ffc27a',/^(wikihow|appropedia|energypedia|electronics|radio|energy|shelter)/],
  ['Languages','#c2a0ff',/^wiktionary/],
  ['Learning & books','#fa91bc',/^(wikibooks|wikisource|wikiversity|physics|chemistry)/],
  ['Maps & travel','#72d5ff',/^(maps|wikivoyage)/],
  ['Home & auto','#b6ea79',/^(ifixit|mechanics|diy|repair\/(home|auto))/],
  ['Health & food','#ff937e',/^(medicine|food|water|agriculture|repair\/emergency|wikipedia_en_medicine|gutenberg_en_lcc-[rs]|gardening|cooking)/],
  ['Other','#b4c6d9',/.*/]
];
const isFiniteNum = v => typeof v === 'number' && Number.isFinite(v) && v >= 0;
const gb = size => isFiniteNum(size) ? (size / 1e9).toFixed(1) : '—';
const amount = size => {
  if (!isFiniteNum(size)) return 'Unknown size';
  if (size === 0) return '0 MB';
  if (size < 1e6) return '< 1 MB';
  return size < 1e9 ? Math.round(size / 1e6) + ' MB' : gb(size) + ' GB';
};
const sum = rows => rows.reduce((n, row) => n + (isFiniteNum(row.size) ? row.size : 0), 0);

let topics = [];
let active = null;
let byTitle = false;
let sourceKind = 'all';
let inventory = null;
let loadGeneration = 0;

function node(tag, text, cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function svg(tag, attrs) {
  const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) n.setAttribute(key, value);
  return n;
}
function arc(radius, width, from, length, gap, color) {
  const pad = Math.min(length * 0.12, gap);
  const dash = Math.max(0, length - pad);
  return svg('circle', {
    r: radius, stroke: color, 'stroke-width': width, pathLength: 360,
    'stroke-dasharray': `${dash} 360`, transform: `rotate(${from - 90 + pad / 2})`,
  });
}
function bookTitle(item) {
  if (item.path) return item.title || item.path;
  const id = String(item.slug || '');
  if (id.startsWith('gutenberg_en_lcc-s_') || id.startsWith('gutenberg_en_lcc-r_')) {
    return id.includes('lcc-s') ? 'Gutenberg / Agriculture' : 'Gutenberg / Medicine';
  }
  if (id.startsWith('maps_')) return 'United States map';
  if (id.startsWith('wikihow')) return 'wikiHow';
  if (/^wiki(pedia|tionary)_/.test(id) && !id.includes('medicine')) {
    const code = id.split('_')[1];
    const lang = {en: 'English', es: 'Spanish', fr: 'French', ar: 'Arabic', hi: 'Hindi', zh: 'Chinese', de: 'German'};
    return (id.startsWith('wikipedia') ? 'Wikipedia' : 'Wiktionary') + ' / ' + (lang[code] || code);
  }
  return item.title || id || 'Untitled archive';
}
function countSummary(booksCount, guidesCount) {
  const parts = [];
  if (booksCount) parts.push(`${booksCount} ${booksCount === 1 ? 'book' : 'books'}`);
  if (guidesCount) parts.push(`${guidesCount} ${guidesCount === 1 ? 'guide' : 'guides'}`);
  return parts.length ? parts.join(' · ') : '0 items';
}
function formatBookMeta(item) {
  if (item.path) {
    const parts = item.path.split('/');
    return `${parts[1] || 'core'} guide · ${item.path}`;
  }
  const bits = [amount(item.size)];
  if (typeof item.articles === 'number' && Number.isFinite(item.articles) && item.articles > 0) {
    bits.push(`${item.articles.toLocaleString()} entries`);
  }
  const rev = String(item.slug || '').match(/\d{4}-\d{2}[a-z]?$/)?.[0];
  if (rev) bits.push(rev);
  bits.push(item.served ? 'In local reader' : 'Reader unavailable');
  return bits.join(' · ');
}
function filterAtlasRows(allTopics, {activeTopic = null, kind = 'all', query = ''} = {}) {
  const norm = String(query || '').toLowerCase().trim();
  const visibleTopics = allTopics.filter(t => !activeTopic || activeTopic === t);
  const scopeRows = visibleTopics.flatMap(t => t.items.map(item => ({item, t}))).filter(({item}) => {
    if (kind === 'guides') return Boolean(item.path);
    if (kind === 'books') return !item.path;
    return true;
  });
  const matched = scopeRows.filter(({item, t}) => {
    if (!norm) return true;
    return [bookTitle(item), item.slug, item.path, t.name].join(' ').toLowerCase().includes(norm);
  });
  matched.sort((a, b) => Number(!!b.item.path) - Number(!!a.item.path) || (b.item.size || 0) - (a.item.size || 0));
  return {rows: matched, scopeTotal: scopeRows.length};
}
function buildAtlasSummary(data) {
  const books = Array.isArray(data?.books) ? data.books : [];
  const guides = Array.isArray(data?.guides) ? data.guides : [];
  const served = books.filter(b => b.served).length;
  const totalBytes = sum(books);
  const indexed = typeof data?.indexed === 'number' && Number.isFinite(data.indexed) ? data.indexed : null;
  return {
    booksTotal: books.length,
    booksServed: served,
    guidesTotal: guides.length,
    totalBytes,
    indexed,
    booksStat: books.length ? `${served} of ${books.length} online` : 'None found',
    booksWarn: books.length > 0 && served === 0,
    guidesStat: `${guides.length} listed`,
    indexStat: indexed === null ? 'Unavailable' : `${indexed} files`,
    indexWarn: indexed === null,
    statusLine: `${served} of ${books.length} Kiwix books in local reader · ${guides.length} topic guides · ` +
      (indexed === null ? 'Core index unavailable' : `${indexed} core files indexed`),
  };
}
function resetFilters({focusTarget = true} = {}) {
  el('filter').value = '';
  sourceKind = 'all';
  for (const [id, key] of [['kind-all', 'all'], ['kind-guides', 'guides'], ['kind-books', 'books']]) {
    el(id).setAttribute('aria-pressed', String(sourceKind === key));
  }
  select(null);
  if (focusTarget) el('filter').focus();
}
function updateResetButton() {
  const hasFilter = Boolean(active || sourceKind !== 'all' || el('filter').value.trim());
  el('reset-filters').disabled = !hasFilter;
}
function list() {
  const query = el('filter').value.trim();
  const {rows, scopeTotal} = filterAtlasRows(topics, {activeTopic: active, kind: sourceKind, query});
  const booksShown = rows.filter(r => !r.item.path).length;
  const guidesShown = rows.filter(r => Boolean(r.item.path)).length;
  const scopeLabel = active?.name || 'All topics';
  const kindLabel = sourceKind === 'guides' ? ' · Guides only' : (sourceKind === 'books' ? ' · Kiwix only' : '');
  el('selection').textContent = scopeLabel;
  updateResetButton();
  if (rows.length) {
    const filterNote = query ? ` matching “${query}”` : '';
    el('matches').textContent = `Showing ${rows.length} of ${scopeTotal} titles (${countSummary(booksShown, guidesShown)})${kindLabel}${filterNote}. ` +
      (phone ? 'Read-only phone view — open books and guides on Toronado.' : 'Select a title to open it locally.');
  } else {
    el('matches').textContent = `No titles matched in ${scopeLabel}${kindLabel}${query ? ` for “${query}”` : ''}.`;
  }
  const target = el('shelves');
  target.replaceChildren();
  if (!rows.length) {
    const empty = node('div', '', 'empty-state');
    empty.append(node('p', 'Try clearing your filter, switching source type, or selecting All topics.'));
    const btn = node('button', 'Reset filters');
    btn.type = 'button';
    btn.onclick = () => resetFilters({focusTarget: true});
    empty.append(btn);
    target.append(empty);
    return;
  }
  for (const {item, t} of rows) {
    const canLink = !phone && Boolean(item.path || item.served);
    const card = node(canLink ? 'a' : 'article', '', 'entry');
    card.style.setProperty('--color', t.color);
    if (canLink) {
      if (item.path) {
        card.href = '/archive?' + new URLSearchParams({token, guide: item.path});
      } else {
        card.href = 'http://127.0.0.1:8080/content/' + encodeURIComponent(item.slug) + '/';
        card.target = '_blank';
        card.rel = 'noopener noreferrer';
        card.setAttribute('referrerpolicy', 'no-referrer');
      }
    }
    card.append(
      node('small', `${t.name.toUpperCase()} / ${item.path ? 'CORE' : 'KIWIX'}`),
      node('strong', bookTitle(item)),
      node('span', formatBookMeta(item), (!item.path && !item.served) ? 'unavailable-note' : ''),
    );
    target.append(card);
  }
}
function select(topic) {
  active = topic;
  const items = (topic ? [topic] : topics).flatMap(t => t.items);
  const booksCount = items.filter(i => i.slug).length;
  const guidesCount = items.length - booksCount;
  el('size').textContent = byTitle ? String(items.length) : gb(sum(items));
  el('measure').textContent = byTitle ? 'TITLES' : 'GB';
  el('count').textContent = countSummary(booksCount, guidesCount).toUpperCase();
  el('unit').textContent = topic ? topic.name.toUpperCase() : (byTitle ? 'LIBRARY' : 'ALL KIWIX');
  el('all').setAttribute('aria-pressed', String(!topic));
  for (const t of topics) {
    t.button.setAttribute('aria-pressed', String(t === topic));
    t.ring.classList.toggle('dim', !!topic && t !== topic);
    t.ring.classList.toggle('chosen', t === topic);
  }
  list();
}
function render(data) {
  inventory = data;
  const summary = buildAtlasSummary(data);
  const booksList = Array.isArray(data.books) ? data.books : [];
  const guidesList = Array.isArray(data.guides) ? data.guides : [];
  const weight = items => byTitle ? items.length : sum(items);
  const scale = byTitle ? (booksList.length + guidesList.length) : summary.totalBytes;

  el('stat-books').textContent = summary.booksStat;
  el('stat-books').dataset.state = summary.booksWarn ? 'warn' : 'ok';
  el('stat-guides').textContent = summary.guidesStat;
  el('stat-index').textContent = summary.indexStat;
  el('stat-index').dataset.state = summary.indexWarn ? 'warn' : 'ok';

  el('hint').textContent = byTitle
    ? 'Each inner arc is one book or core guide. Select a topic button to filter the list below.'
    : 'Outer arcs show Kiwix storage by topic. Inner arcs show individual books. Select a topic button to filter the list below.';
  el('orbit').setAttribute('aria-label', byTitle ? 'Books and core guides by topic' : 'Kiwix storage by topic');

  topics = groups.map(([name, color]) => ({name, color, items: []}));
  for (const item of [...booksList, ...guidesList]) {
    const id = item.slug || String(item.path || '').slice(5);
    const idx = groups.findIndex(g => g[2].test(id));
    topics[idx >= 0 ? idx : topics.length - 1].items.push(item);
  }
  topics = topics.filter(t => t.items.length).sort((a, b) => weight(b.items) - weight(a.items));

  let start = 0;
  el('arcs').replaceChildren();
  el('groups').replaceChildren();
  for (const t of topics) {
    const size = sum(t.items);
    const books = t.items.filter(i => i.slug).sort((a, b) => (b.size || 0) - (a.size || 0));
    const guidesCount = t.items.length - books.length;
    const degrees = scale > 0 ? 360 * weight(t.items) / scale : 0;
    const choose = () => select(active === t ? null : t);
    const ring = t.ring = svg('g', {color: t.color});
    const titleNode = svg('title', {});
    titleNode.textContent = `${t.name} · ${countSummary(books.length, guidesCount)} · ${amount(size)}`;
    ring.append(titleNode);
    if (degrees > 0) ring.append(arc(148, 30, start, degrees, 2, t.color));
    let angle = start;
    for (const b of (byTitle ? t.items : books)) {
      const length = scale > 0 ? 360 * weight([b]) / scale : 0;
      if (length > 0) ring.append(arc(118, 15, angle, length, 1.3, t.color));
      angle += length;
    }
    start += degrees;
    ring.onclick = choose;
    el('arcs').append(ring);

    const button = t.button = node('button', '', 'row');
    button.type = 'button';
    button.style.setProperty('--color', t.color);
    button.append(
      node('b', t.name),
      node('span', countSummary(books.length, guidesCount)),
      node('strong', byTitle ? `${t.items.length} titles` : amount(size)),
    );
    button.onclick = choose;
    el('groups').append(button);
  }
  el('status').textContent = summary.statusLine;
  el('free').textContent = isFiniteNum(data.free) ? `${gb(data.free)} GB available` : 'Free space unknown';
  const diskTotal = isFiniteNum(data.total) && data.total > 0 ? data.total : 0;
  const diskUsed = isFiniteNum(data.used) ? Math.min(data.used, diskTotal) : 0;
  el('used').setAttribute('width', diskTotal ? String(1000 * diskUsed / diskTotal) : '0');
  el('books').setAttribute('width', diskTotal ? String(1000 * Math.min(summary.totalBytes, diskTotal) / diskTotal) : '0');
  el('labels').replaceChildren(
    node('span', `${gb(summary.totalBytes)} GB Kiwix`),
    node('span', `${gb(Math.max(0, diskUsed - summary.totalBytes))} GB other data`),
    node('span', `${gb(Math.max(0, diskTotal - diskUsed))} GB free including reserve`),
  );
  el('capacity').setAttribute('aria-label', diskTotal ? `${gb(diskUsed)} of ${gb(diskTotal)} GB used` : 'Disk usage unknown');
  el('all').onclick = () => select(null);
  select(topics.find(t => t.name === active?.name) || null);
}

async function load() {
  const gen = ++loadGeneration;
  el('refresh').disabled = true;
  try {
    const response = await fetch('/api/atlas', {cache: 'no-store', headers: phone ? {} : {'X-Argos-Token': token}});
    if (!response.ok) throw new Error('Inventory unavailable');
    const data = await response.json();
    if (gen !== loadGeneration) return;
    el('inventory').hidden = !data.mounted;
    if (data.mounted) render(data);
    else el('status').textContent = 'The archive drive is not connected. Reconnect it on this computer, then select Refresh.';
  } catch {
    if (gen !== loadGeneration) return;
    el('inventory').hidden = true;
    el('status').textContent = 'Could not read the archive list right now. Select Refresh to try again.';
  } finally {
    if (gen === loadGeneration) el('refresh').disabled = false;
  }
}

const atlasLibLink = el('atlas-library-link');
if (atlasLibLink && phone) atlasLibLink.href = '/library/';

const archiveRoute = el('archive-route-link');
if (archiveRoute && !phone) {
  archiveRoute.href = '/archive?' + new URLSearchParams({token});
  archiveRoute.hidden = false;
}

for (const mode of ['storage', 'titles']) {
  el(mode).onclick = () => {
    byTitle = mode === 'titles';
    el('storage').setAttribute('aria-pressed', String(!byTitle));
    el('titles').setAttribute('aria-pressed', String(byTitle));
    if (inventory) render(inventory);
  };
}
for (const [id, key] of [['kind-all', 'all'], ['kind-guides', 'guides'], ['kind-books', 'books']]) {
  el(id).onclick = () => {
    sourceKind = key;
    for (const [btnId, btnKey] of [['kind-all', 'all'], ['kind-guides', 'guides'], ['kind-books', 'books']]) {
      el(btnId).setAttribute('aria-pressed', String(sourceKind === btnKey));
    }
    list();
  };
}
el('reset-filters').onclick = () => resetFilters({focusTarget: true});
el('filter').oninput = list;
el('refresh').onclick = load;
load();

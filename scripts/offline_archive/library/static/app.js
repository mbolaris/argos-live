'use strict';
const $ = id => document.getElementById(id);
const main = $('main');
const app = {library: null, state: {saved: [], trail: [], races: []}, reader: null, race: null, run: 0, pages: '', shelf: {}, books: {}};
const PHONE = matchMedia('(max-width: 640px), (max-height: 480px)');
const ORDER = ['guides', 'encyclopedia', 'howto', 'repair', 'health', 'kitchen', 'land', 'science', 'places', 'books', 'watch', 'words', 'computing', 'more'];
const HUE = {guides: 38, encyclopedia: 208, howto: 160, repair: 18, health: 350, kitchen: 28, land: 96, science: 252, places: 186, books: 8, watch: 300, words: 226, computing: 142, more: 210};

// --- small helpers ---------------------------------------------------------
function h(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'style') for (const [name, v] of Object.entries(value)) node.style.setProperty(name, v);
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
  return node;
}
async function api(path, params = {}, body = null) {
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null)).toString();
  const options = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  let response;
  try { response = await fetch(`__BASE__/api/${path}${query ? '?' + query : ''}`, options); }
  catch { throw new Error('Cannot reach the library. Check that Toronado is on and Argos Library is running, then reload this page.'); }
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || 'Something went wrong.');
  return value;
}
const segments = path => path.split('/').map(encodeURIComponent).join('/');
const pageUrl = (book, path, anchor) => `${app.pages}/content/${encodeURIComponent(book)}/${segments(path)}${anchor ? '#' + anchor : ''}`;
const link = item => item.guide ? `#/guide/${segments(item.guide)}` : `#/read/${encodeURIComponent(item.book)}/${segments(item.path)}${item.anchor ? '?at=' + encodeURIComponent(item.anchor) : ''}`;
const searchLink = params => `#/search?${new URLSearchParams(params)}`;
const big = n => n >= 1e6 ? `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} million` : n.toLocaleString();
const clicks = n => `${n} ${n === 1 ? 'click' : 'clicks'}`;
const same = (a, b) => a.guide === b.guide && a.book === b.book && a.path === b.path;
const isSaved = item => app.state.saved.some(s => same(s, item));
const bookName = slug => app.books[slug] ? spineName(app.books[slug]) : slug;
const shelfName = id => app.shelf[id]?.name || '';
const tint = id => ({'--hue': HUE[id] ?? 210});
const localDay = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const when = iso => new Date(iso).toLocaleString([], {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
const clock = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
const failure = error => h('p', {class: 'empty', role: 'alert'}, error.message);
const backButton = () => h('button', {type: 'button', 'aria-label': 'Back', onclick: () => history.back()}, '←');
function go(hash) { if (location.hash === hash) route(); else location.hash = hash; }

let toastTimer;
function toast(text, label, action) {
  const note = $('toast');
  note.replaceChildren(h('span', {}, text), label ? h('button', {type: 'button', onclick: () => { note.hidden = true; action(); }}, label) : '');
  note.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { note.hidden = true; }, label ? 12000 : 4000);
}
async function change(body) {
  try { app.state = await api('state', {}, body); return true; }
  catch (error) { toast(error.message); return false; }
}
function marked(text, query) {
  const words = [...new Set(query.toLowerCase().match(/[\p{L}\p{N}]{3,}/gu) || [])];
  if (!words.length || !text) return [text || ''];
  return text.split(new RegExp(`(${words.join('|')})`, 'giu')).map((part, i) => i % 2 ? h('mark', {}, part) : part);
}
function show(title, ...nodes) {
  app.reader = null;
  document.body.classList.remove('reading');
  document.title = title ? `${title} · Argos Library` : 'Argos Library';
  main.className = '';
  main.replaceChildren(...nodes);
  scrollTo(0, 0);
}

// --- home ------------------------------------------------------------------
const LANGUAGE = {ara: 'Arabic', deu: 'German', fra: 'French', hin: 'Hindi', spa: 'Spanish', zho: 'Chinese'};
const CLASSICS = {s: 'Farming', r: 'Medical', t: 'Technology', q: 'Science', n: 'Art', a: 'General'};
function spineName(book) {
  const subject = book.name.match(/^gutenberg_en_lcc-([a-z]+)$/);
  if (subject) return CLASSICS[subject[1]] ? `${CLASSICS[subject[1]]} classics` : `Gutenberg ${subject[1].toUpperCase()}`;
  if (book.language !== 'eng' && LANGUAGE[book.language]) return `${LANGUAGE[book.language]} ${book.name.startsWith('wiktionary') ? 'Wiktionary' : 'Wikipedia'}`;
  if (book.name.startsWith('maps_')) return `${book.title} map`;
  if (book.name === 'ted_mul_ted-ed') return 'TED-Ed';
  return book.title.replace(/:.*$/, '').replace(/ (in English|Q&A.*|Medical Encyclopedia)$/, '');
}
function spine(name, href, width, height, light, extra = {}) {
  return h('a', {class: 'spine', href, style: {'--w': `${width}px`, '--t': `${height}%`, '--l': `${light}%`}, ...extra}, h('span', {}, name));
}
function bookcase() {
  return h('div', {class: 'case'}, ORDER.map(id => app.shelf[id]).filter(Boolean).map(shelf => {
    const spines = shelf.books.map(book => {
      const size = Math.log10(book.pages + 1);
      return spine(spineName(book), `#/read/${encodeURIComponent(book.slug)}/`, Math.round(26 + size * 4.5), Math.round(62 + size * 5.4),
        30 + (book.slug.length * 7) % 17, {title: `${book.title}: ${big(book.pages)} entries`});
    });
    if (shelf.id === 'guides') spines.push(...['Water', 'Medicine', 'Food', 'Repair', 'Energy', 'Radio'].map((name, i) =>
      spine(name, '#/shelf/guides', 31, 70 + (i * 7) % 16, 34 + (i * 5) % 12, {tabindex: '-1', 'aria-hidden': 'true'})));
    if (shelf.id === 'kitchen') spines.unshift(spine('Argos Kitchen', '#/cook', 48, 88, 38));
    return h('section', {class: 'shelf', style: {...tint(shelf.id), '--books': spines.length}},
      h('div', {class: 'spines'}, spines),
      h('a', {class: 'plank', href: `#/shelf/${shelf.id}`}, h('b', {}, shelf.name), h('span', {}, big(shelf.pages))));
  }));
}
function pickCard(pick, linked = true) {
  const image = pick.image ? h('img', {src: app.pages + pick.image, alt: '', loading: 'lazy', onerror: event => event.target.remove()}) : null;
  return h(linked ? 'a' : 'div', {class: `pick${image ? '' : ' plain'}`, href: linked ? link(pick) : null, style: tint(pick.shelf)}, image,
    h('span', {class: 'pick-text'}, h('small', {}, pick.label || shelfName(pick.shelf)), h('b', {}, pick.title), pick.text ? h('span', {class: 'lead'}, pick.text) : ''));
}
async function home() {
  const run = app.run;
  const picks = h('div', {class: 'picks', 'aria-busy': 'true'}, Array.from({length: 6}, () => h('div', {class: 'pick waiting'})));
  const dayLink = h('span', {});
  const recent = app.state.trail.filter((item, i, all) => all.findIndex(x => same(x, item)) === i).slice(0, 5);
  show('', h('section', {class: 'hello'}, h('h1', {}, 'Look anything up.'),
    h('p', {}, `${app.library.books} books and ${big(app.library.pages)} entries, all on your own drives.`)),
  h('div', {class: 'homeparts'}, bookcase(),
  recent.length ? h('section', {class: 'block'}, h('h2', {}, 'Pick up where you left off'),
    h('div', {class: 'chips'}, recent.map(item => h('a', {class: 'chip', href: link(item)}, item.title)))) : '',
  h('section', {class: 'block finds'}, h('div', {class: 'row'}, h('h2', {}, 'Today’s finds'), dayLink), picks)));
  try {
    const today = await api('today', {date: localDay()});
    if (run !== app.run) return;
    picks.removeAttribute('aria-busy');
    picks.replaceChildren(...today.picks.map(pick => pickCard(pick)));
    if (!today.picks.length) picks.replaceChildren(h('p', {class: 'empty'}, 'Nothing to show. Check that the book server is running.'));
    if (today.on_this_day) dayLink.replaceChildren(h('a', {href: link(today.on_this_day)}, `What happened on ${today.on_this_day.title}`));
  } catch (error) { if (run === app.run) picks.replaceChildren(failure(error)); }
}

// --- search ----------------------------------------------------------------
const KIND = {recipe: 'Recipe', reference: 'Cooking reference', historical: 'Historical cookbook', guide: 'Field guide', document: 'Source document'};
function resultRow(row, query) {
  const guide = row.kind !== undefined;
  return h('li', {}, h('a', {class: 'result', href: link(guide ? {guide: row.path} : row)},
    h('b', {}, marked(row.title, query)), h('span', {class: 'lead'}, marked(guide ? row.summary : row.text, query)),
    h('small', {}, guide ? KIND[row.kind] : bookName(row.book))));
}
async function results(params) {
  const run = app.run;
  const query = (params.get('q') || '').trim(), only = params.get('shelf'), book = params.get('book');
  if (query.length < 2) return go('#/');
  $('q').value = query;
  const shelves = ORDER.filter(id => app.shelf[id]);
  const chip = (text, href, on, style = {}) => h('a', {class: 'chip', href, style, 'aria-current': on ? 'true' : null}, text);
  const filter = book ? h('p', {class: 'quiet'}, `In ${bookName(book)}. `, h('a', {href: searchLink({q: query})}, 'Search everything')) :
    h('nav', {class: 'chips', 'aria-label': 'Limit to a shelf'}, chip('Everything', searchLink({q: query}), !only),
      shelves.map(id => chip(shelfName(id), searchLink({q: query, shelf: id}), only === id, tint(id))));
  const best = h('div', {}), lists = h('div', {class: only || book ? '' : 'lists'}), status = h('p', {class: 'quiet', role: 'status'}, 'Searching…');
  show(query, h('h1', {class: 'sr'}, `Results for ${query}`), filter, best, status, lists);
  let found = 0, failed = null;
  const one = async job => {
    const section = h('section', {class: 'group', hidden: true, style: tint(job.shelf)});
    lists.append(section);
    const limit = only || book ? 40 : 4;
    try {
      const answer = await api('search', {q: query, ...job, limit});
      const rows = [...answer.guides, ...answer.results].slice(0, limit);
      if (run !== app.run || !rows.length) return;
      found += rows.length;
      section.hidden = false;
      section.append(
        h('div', {class: 'row'}, h('h2', {}, job.book ? bookName(job.book) : shelfName(job.shelf)),
          !only && !book && rows.length >= 4 ? h('a', {href: searchLink({q: query, shelf: job.shelf}), 'aria-label': `More from ${shelfName(job.shelf)}`}, 'See more') : ''),
        answer.ignored.length ? h('p', {class: 'quiet'}, `Few pages had every word, so some of these leave out: ${answer.ignored.join(', ')}.`) : '',
        h('ul', {class: 'results'}, rows.map(row => resultRow(row, query))));
    } catch (error) { failed = error; }
  };
  if (!only && !book) bestMatch(query, best, run);
  await Promise.all((book ? [{book}] : (only ? [only] : shelves).map(shelf => ({shelf}))).map(one));
  if (run !== app.run) return;
  status.hidden = found > 0 && !failed;
  if (failed) status.textContent = failed.message;
  else if (!found) status.textContent = `Nothing found for “${query}”. Try fewer words, or a more general one.`;
}
async function bestMatch(query, place, run) {
  try {
    const exact = (await api('suggest', {q: query})).find(s => s.shelf === 'encyclopedia' && s.title.toLowerCase() === query.toLowerCase());
    if (!exact) return;
    const card = await api('card', {book: exact.book, path: exact.path});
    if (run === app.run && card.text) place.replaceChildren(h('div', {class: 'best'}, pickCard({...card, label: 'Best match', shelf: 'encyclopedia'})));
  } catch { /* The full results still appear below. */ }
}

// --- suggestions while typing ----------------------------------------------
const hints = $('hints'), box = $('q');
let hintTimer, hintRun = 0, active = -1;
function closeHints() {
  hints.hidden = true; active = -1; hintRun++;
  clearTimeout(hintTimer);
  box.setAttribute('aria-expanded', 'false');
  box.removeAttribute('aria-activedescendant');
}
async function loadHints(text) {
  const run = ++hintRun;
  try {
    const rows = await api('suggest', {q: text});
    if (run !== hintRun || document.activeElement !== box) return;
    hints.replaceChildren(...rows.map((row, i) => h('li', {role: 'option', id: `hint-${i}`, 'aria-selected': 'false', style: tint(row.shelf)},
      h('a', {href: link(row), tabindex: '-1', onclick: closeHints}, h('span', {}, row.title), h('small', {}, row.guide ? 'Field guide' : bookName(row.book))))));
    active = -1;
    hints.hidden = !rows.length;
    box.setAttribute('aria-expanded', String(rows.length > 0));
  } catch { closeHints(); }
}
box.addEventListener('input', () => {
  clearTimeout(hintTimer);
  const text = box.value.trim();
  if (text.length < 2) closeHints(); else hintTimer = setTimeout(loadHints, 120, text);
});
box.addEventListener('keydown', event => {
  const rows = [...hints.children];
  if (event.key === 'Escape') { if (hints.hidden) box.blur(); closeHints(); }
  if (hints.hidden || !rows.length) return;
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    // -1 is the search box itself.
    active += event.key === 'ArrowDown' ? 1 : -1;
    if (active >= rows.length) active = -1; else if (active < -1) active = rows.length - 1;
    rows.forEach((row, i) => row.setAttribute('aria-selected', String(i === active)));
    if (active >= 0) box.setAttribute('aria-activedescendant', `hint-${active}`); else box.removeAttribute('aria-activedescendant');
  } else if (event.key === 'Enter' && active >= 0) {
    event.preventDefault();
    const target = rows[active].querySelector('a').getAttribute('href');
    closeHints();
    box.blur();
    go(target);
  }
});
box.addEventListener('blur', () => setTimeout(closeHints, 180));
$('find').addEventListener('submit', event => {
  event.preventDefault();
  const text = box.value.trim();
  closeHints();
  if (text.length > 1) { box.blur(); go(searchLink({q: text})); }
});

// --- reader ----------------------------------------------------------------
const prefs = {
  get night() { return localStorage.getItem('night') === '1'; }, set night(v) { localStorage.setItem('night', v ? '1' : '0'); },
  get zoom() { return Number(localStorage.getItem('zoom')) || 1; }, set zoom(v) { localStorage.setItem('zoom', String(v)); },
};
function tools(extra) {
  const size = step => () => { prefs.zoom = Math.min(2, Math.max(.7, Math.round((prefs.zoom + step) * 10) / 10)); applyLook(); };
  const save = h('button', {type: 'button', title: 'Save this page (S)', onclick: toggleSave});
  const night = h('button', {type: 'button', onclick: () => { prefs.night = !prefs.night; applyLook(); }}, 'Night');
  const node = h('div', {class: 'tools', id: 'tools'}, extra,
    h('button', {type: 'button', class: 'phone', onclick: () => go('#/')}, 'Shelves and search'),
    h('button', {type: 'button', onclick: () => editNote(app.reader.item)}, 'Note'),
    h('button', {type: 'button', 'aria-label': 'Smaller text', onclick: size(-.1)}, 'A−'),
    h('button', {type: 'button', 'aria-label': 'Larger text', onclick: size(.1)}, 'A+'), night);
  const more = h('button', {type: 'button', class: 'phone', 'aria-label': 'Page tools', 'aria-expanded': 'false', 'aria-controls': 'tools', onclick: () => {
    more.setAttribute('aria-expanded', String(node.classList.toggle('open')));
  }}, '⋯');
  // Text size and night mode stay open, so they can be tried out.
  node.addEventListener('click', event => { if (!/^(A[−+]|Night)/.test(event.target.textContent)) { node.classList.remove('open'); more.setAttribute('aria-expanded', 'false'); } });
  return {save, night, nodes: [save, more, node]};
}
function applyLook() {
  const reader = app.reader;
  if (!reader) return;
  reader.tools.night.setAttribute('aria-pressed', String(prefs.night));
  if (reader.frame) reader.frame.contentWindow?.postMessage({library: 1, type: 'look', night: prefs.night, zoom: prefs.zoom}, app.pages);
  else { reader.paper.style.fontSize = `${prefs.zoom}em`; reader.paper.classList.toggle('dark', prefs.night); }
}
function paintSave() {
  if (!app.reader) return;
  const saved = isSaved(app.reader.item);
  app.reader.tools.save.replaceChildren(saved ? '★' : '☆', h('span', {}, saved ? ' Saved' : ' Save'));
  app.reader.tools.save.setAttribute('aria-label', saved ? 'Saved' : 'Save');
  app.reader.tools.save.setAttribute('aria-pressed', String(saved));
}
async function toggleSave() {
  const item = app.reader?.item;
  if (!item || (!item.guide && !item.path)) return;
  if (isSaved(item) && app.state.saved.find(s => same(s, item)).note && !confirm('Remove this page and its note?')) return;
  if (await change({action: isSaved(item) ? 'unsave' : 'save', item})) paintSave();
}
function editNote(item) {
  if (!item.guide && !item.path) return;
  const area = h('textarea', {rows: '5', maxlength: '2000', 'aria-label': 'Your note'});
  area.value = app.state.saved.find(s => same(s, item))?.note || '';
  const submit = async event => {
    event.preventDefault();
    if (!await change({action: 'save', item, note: area.value})) return;
    dialog.close();
    paintSave();
    if (location.hash === '#/saved') saved();
  };
  const dialog = h('dialog', {}, h('form', {onsubmit: submit}, h('h2', {}, item.title), area,
    h('div', {class: 'row'}, h('button', {type: 'button', onclick: () => dialog.close()}, 'Cancel'), h('button', {class: 'main'}, 'Save note'))));
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
function reading(title, head, frame) {
  show(title);
  document.body.classList.add('reading');
  main.className = 'reader';
  main.replaceChildren(h('div', {class: 'readbar'}, backButton(), head), h('div', {class: 'raceline', hidden: true}), frame);
}
function read(book, path, anchor) {
  if (!app.books[book]) return show('Not found', failure(new Error('That book is not on the drives.')));
  const current = app.reader, hash = location.hash, direct = app.direct;
  app.direct = false;
  if (current?.frame) {
    // Back and Forward move the book page by themselves; step in only if it did not.
    const load = () => {
      const there = current.item.book === book && current.item.path === path;
      if (app.reader === current && location.hash === hash && !there) current.frame.contentWindow.location.replace(pageUrl(book, path, anchor));
    };
    if (direct) load(); else setTimeout(load, 600);
    return;
  }
  const title = h('b', {}, bookName(book)), source = h('a', {});
  const bar = tools(h('button', {type: 'button', onclick: () => surprise(app.books[app.reader.item.book].shelf)}, 'Another like this'));
  const frame = h('iframe', {title: 'Book page', src: pageUrl(book, path, anchor), allow: 'fullscreen'});
  reading(bookName(book), [h('div', {class: 'where'}, title, h('small', {}, source)), bar.nodes], frame);
  app.reader = {item: {book, path, title: bookName(book)}, frame, tools: bar, title, source};
  paintSave(); applyLook(); paintRace();
}
addEventListener('message', event => {
  const reader = app.reader, data = event.data;
  if (!reader?.frame || event.source !== reader.frame.contentWindow || event.origin !== app.pages || data?.library !== 1) return;
  if (data.type === 'page') arrived(String(data.book), String(data.path), String(data.title || ''), String(data.anchor || ''));
  else if (data.type === 'outside') outside(String(data.url), String(data.text || ''));
  else if (data.type === 'key') shortcut(String(data.key));
});
function arrived(book, path, rawTitle, anchor) {
  const reader = app.reader;
  if (!app.books[book]) return;
  const title = tidy(rawTitle, path, book);
  const moved = reader.item.book !== book || reader.item.path !== path;
  const fresh = moved || !reader.counted;
  Object.assign(reader, {item: {book, path, title}, counted: true});
  reader.title.textContent = title;
  reader.source.textContent = bookName(book);
  reader.source.href = `#/read/${encodeURIComponent(book)}/`;
  document.title = `${title} · Argos Library`;
  const hash = link({book, path, anchor});
  if (location.hash !== hash) history.replaceState(null, '', hash);
  paintSave(); applyLook();
  if (fresh && path) change({action: 'visit', item: reader.item}).then(paintSave);
  if (moved) raceStep(book, path);
}
function tidy(title, path, book) {
  title = title.replace(/\s+[-–|]\s+(wikiHow|iFixit|[\w &]*Stack Exchange|Stack Overflow|Appropedia|Wikipedia).*$/i, '').replace(/ \(with Pictures\).*$/i, '').trim();
  if (title === 'Maps2ZIM') return bookName(book);
  if (/[\p{L}\p{N}]/u.test(title)) return title.slice(0, 200);
  return path.split('/').pop().replace(/\.\d+$/, '').replace(/[_-]/g, ' ') || bookName(book);
}
async function outside(url, text) {
  let host;
  try { host = new URL(url).hostname.replace(/^www\./, ''); } catch { return; }
  const run = app.run;
  try {
    const copy = await api('resolve', {url});
    if (run !== app.run) return;
    if (copy.found) { app.direct = true; return go(link(copy)); }
  } catch { /* Fall through to the message. */ }
  const words = /^https?:/.test(text) ? '' : text.trim();
  if (words.length > 2) toast(`${host} is on the internet, not on these drives.`, `Search here for “${words.slice(0, 40)}”`, () => go(searchLink({q: words.slice(0, 120)})));
  else toast(`${host} is on the internet, not on these drives.`);
}

// --- guides and recipes ----------------------------------------------------
function inline(text) {
  const out = [], pattern = /\*\*(.+?)\*\*|`([^`]+)`|!?\[([^\]]*)\]\(([^)\s]+)[^)]*\)|(https?:\/\/(?:\([^\s<>()]*\)|[^\s<>()\]])*(?:\)|[^\s<>()\].,;:'"”’]))|(?<![\w*])\*([^*\s][^*]*?)\*(?!\w)/g;
  let last = 0;
  for (const m of text.matchAll(pattern)) {
    out.push(text.slice(last, m.index));
    last = m.index + m[0].length;
    if (m[1] !== undefined) out.push(h('strong', {}, inline(m[1])));
    else if (m[2] !== undefined) out.push(h('code', {}, m[2]));
    else if (m[6] !== undefined) out.push(h('em', {}, m[6]));
    else {
      const url = m[4] || m[5], label = m[3] || url;
      out.push(/^https?:/.test(url) ? h('a', {href: url, onclick: event => { event.preventDefault(); outside(url, label); }}, label) : label);
    }
  }
  out.push(text.slice(last));
  return out;
}
const HEAD = /^(#{1,6})\s+(.*?)\s*#*$/, ITEM = /^(\s*)(?:[-*+•]|(\d+)[.)])\s+(.*)$/, QUOTE = /^\s*>\s?/, FENCE = /^```/, PDF_PAGE = /^--- PDF page (\d+) ---\s*$/;
const isRow = line => /^\s*\|.*\|\s*$/.test(line) || / \| /.test(line);
function markdown(source) {
  const lines = source.replace(/\r/g, '').split('\n'), nodes = [], heads = [];
  let i = 0;
  const take = test => { const own = []; while (i < lines.length && test(lines[i])) own.push(lines[i++]); return own; };
  while (i < lines.length) {
    const line = lines[i], head = line.match(HEAD);
    if (!line.trim()) i++;
    else if (PDF_PAGE.test(line)) { nodes.push(h('p', {class: 'pagemark'}, `Page ${line.match(PDF_PAGE)[1]}`)); i++; }
    else if (head) {
      const node = h(`h${head[1].length}`, {}, inline(head[2]));
      heads.push({level: head[1].length, text: node.textContent, node});
      nodes.push(node);
      i++;
    } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { nodes.push(h('hr')); i++; }
    else if (FENCE.test(line)) { i++; nodes.push(h('pre', {}, take(l => !FENCE.test(l)).join('\n'))); i++; }
    else if (ITEM.test(line)) {
      const number = line.match(ITEM)[2], list = h(number ? 'ol' : 'ul', {start: number});
      while (i < lines.length && ITEM.test(lines[i])) {
        const m = lines[i++].match(ITEM);
        const more = take(l => /^\s{2,}\S/.test(l) && !ITEM.test(l)).map(l => l.trim());
        list.append(h('li', {class: m[1].length > 1 ? 'sub' : null}, inline([m[3], ...more].join(' '))));
      }
      nodes.push(list);
    } else if (QUOTE.test(line)) nodes.push(h('blockquote', {}, inline(take(l => QUOTE.test(l)).map(l => l.replace(QUOTE, '')).join(' '))));
    else if (isRow(line)) {
      const rows = take(isRow), headed = rows.length > 1 && /^[\s|:-]+$/.test(rows[1]) && rows[1].includes('-');
      const cells = rows.filter((row, n) => !(headed && n === 1)).map(row => row.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim()));
      nodes.push(h('div', {class: 'wide'}, h('table', {}, cells.map((row, n) => h('tr', {}, row.map((cell, c) =>
        h((headed ? n === 0 : c === 0 && row.length === 2) ? 'th' : 'td', {}, inline(cell))))))));
    } else nodes.push(h('p', {}, inline(take(l => l.trim() && !HEAD.test(l) && !ITEM.test(l) && !QUOTE.test(l) && !FENCE.test(l) && !isRow(l)).map(l => l.trim()).join(' '))));
  }
  return {nodes, heads};
}
async function guide(path) {
  const run = app.run;
  show('', h('p', {class: 'quiet'}, 'Opening…'));
  let entry;
  try { entry = await api('guide', {path}); } catch (error) { if (run === app.run) show('Not found', failure(error)); return; }
  if (run !== app.run) return;
  const {nodes, heads} = markdown(entry.content), item = {guide: path, title: entry.title};
  const bar = tools(entry.pdf ? h('a', {class: 'button', href: `#/pdf/${segments(entry.pdf)}`}, 'Original PDF') : '');
  const list = heads.filter(x => x.level > 1 && x.level < 4 && x.text.length > 2).slice(0, 250);
  const paper = h('article', {class: 'paper'}, nodes, entry.truncated ? h('p', {}, 'This document is cut off here. Open the original PDF for the rest.') : '');
  const aside = h('aside', {}, entry.kind === 'historical' ? h('p', {class: 'caution'}, 'This is an old cookbook. Use the field guides for food safety and preserving.') : '',
    list.length > 2 ? h('nav', {'aria-label': 'On this page'}, h('h2', {}, 'On this page'),
      list.map(x => h('button', {type: 'button', class: x.level > 2 ? 'sub' : null, onclick: () => x.node.scrollIntoView()}, x.text))) : '',
    h('dl', {}, h('dt', {}, 'Source'), h('dd', {}, inline(entry.source || 'Given in the document')), h('dt', {}, 'License'), h('dd', {}, entry.license || 'Given in the document')));
  show(entry.title, h('div', {class: 'guidebar'}, backButton(), bar.nodes), h('div', {class: 'desk'}, paper, aside));
  app.reader = {item, paper, tools: bar};
  paintSave(); applyLook();
  change({action: 'visit', item}).then(paintSave);
}
function pdf(path) {
  const name = path.split('/').pop(), file = `${app.pages}/files/${segments(path)}`;
  // Phone browsers show only the first page of a PDF inside another page.
  if (PHONE.matches || navigator.maxTouchPoints > 1) return show(name, h('div', {class: 'guidebar'}, backButton()), h('h1', {}, name), h('p', {}, h('a', {class: 'button', href: file, target: '_blank', rel: 'noopener'}, 'Open the PDF')));
  reading(name, h('div', {class: 'where'}, h('b', {}, name), h('small', {}, 'Original PDF')), h('iframe', {title: 'PDF document', src: file}));
}
async function shelf(id) {
  const run = app.run, own = app.shelf[id];
  if (!own) return show('Not found', failure(new Error('That shelf is empty.')));
  const field = h('input', {type: 'search', placeholder: `Search ${own.name}`, 'aria-label': `Search ${own.name}`});
  const submit = event => { event.preventDefault(); if (field.value.trim().length > 1) go(searchLink({q: field.value.trim(), shelf: id})); };
  const list = h('div', {class: 'booklist'}, own.books.map(book => h('a', {class: 'book', href: `#/read/${encodeURIComponent(book.slug)}/`}, h('b', {}, spineName(book)), h('small', {}, `${big(book.pages)} entries`))));
  show(own.name, h('section', {class: 'shelfpage', style: tint(id)}, h('h1', {}, own.name), h('p', {class: 'quiet'}, own.note),
    h('div', {class: 'row start'}, h('form', {class: 'within', onsubmit: submit}, field), h('button', {type: 'button', onclick: () => surprise(id)}, 'Open one at random'),
      id === 'kitchen' ? h('a', {class: 'button', href: '#/cook'}, 'Cook with what I have') : ''), list));
  if (id !== 'guides') return;
  try {
    const guides = await api('guides');
    if (run !== app.run) return;
    const names = {documents: 'Source documents', agriculture: 'Growing food'}, groups = {};
    for (const row of guides) (groups[row.topic] ||= []).push(row);
    const topics = Object.keys(groups).sort((a, b) => (a === 'documents') - (b === 'documents') || a.localeCompare(b));
    list.replaceWith(h('div', {class: 'lists'}, topics.map(topic => h('section', {class: 'group'}, h('h2', {}, names[topic] || topic[0].toUpperCase() + topic.slice(1)),
      h('ul', {class: 'results'}, groups[topic].map(row => resultRow(row, '')))))));
  } catch (error) { list.replaceWith(failure(error)); }
}

// --- cook ------------------------------------------------------------------
async function cook(params) {
  const run = app.run, items = params.get('have') || '', out = h('div', {});
  const cookLink = have => `#/cook?${new URLSearchParams({have})}`;
  const field = h('input', {type: 'text', value: items, placeholder: 'rice, black beans, onion', 'aria-label': 'Ingredients you have, separated by commas'});
  show('Cook', h('section', {style: tint('kitchen')}, h('h1', {}, 'What’s in the pantry?'), h('p', {class: 'quiet'}, 'List what you have. Recipes that use the most of it come first.'),
    h('form', {class: 'wideform', onsubmit: event => { event.preventDefault(); go(cookLink(field.value)); }}, field, h('button', {class: 'main'}, 'Find recipes')),
    h('div', {class: 'chips'}, ['rice, beans, onion', 'flour, eggs, milk', 'potatoes, cheese', 'lentils, tomatoes, garlic'].map(x => h('a', {class: 'chip', href: cookLink(x)}, x)),
      h('button', {type: 'button', class: 'chip', onclick: () => surprise('kitchen')}, 'Any recipe')), out));
  if (!items.trim()) return field.focus();
  try {
    const answer = await api('pantry', {items});
    if (run !== app.run) return;
    out.replaceChildren(h('p', {class: 'quiet', role: 'status'}, answer.total ? `${answer.total.toLocaleString()} recipes use at least one of these. Most need more than you typed, so check the full list.` : 'No recipe uses any of these. Check the spelling, or try plainer names.'),
      h('ul', {class: 'results'}, answer.results.map(row => h('li', {}, h('a', {class: 'result', href: link({guide: row.path})}, h('b', {}, row.title), h('span', {class: 'lead'}, row.summary),
        h('small', {}, `Uses ${row.used.length} of ${answer.items.length}: ${row.used.join(', ')}`))))));
  } catch (error) { if (run === app.run) out.replaceChildren(failure(error)); }
}

// --- link race -------------------------------------------------------------
async function raceHome() {
  const run = app.run, stage = h('div', {}, h('p', {class: 'quiet'}, 'Choosing two articles…'));
  const runs = [...app.state.races].sort((a, b) => a.clicks - b.clicks || a.seconds - b.seconds).slice(0, 8);
  show('Link race', h('h1', {}, 'Link race'), h('p', {class: 'quiet'}, 'Get from one Wikipedia article to another using only the links on the page. Fewest clicks wins.'), stage,
    runs.length ? h('section', {class: 'block'}, h('h2', {}, 'Your best runs'), h('ol', {class: 'runs'}, runs.map(r => h('li', {}, h('b', {}, `${r.start} → ${r.goal}`), h('span', {}, `${clicks(r.clicks)}, ${clock(r.seconds)}`))))) : '');
  try {
    const race = await api('race');
    if (run !== app.run) return;
    stage.replaceChildren(h('div', {class: 'versus'}, pickCard({...race.start, label: 'Start', shelf: 'encyclopedia'}, false), h('span', {'aria-hidden': 'true'}, '→'), pickCard({...race.goal, label: 'Finish', shelf: 'guides'}, false)),
      h('div', {class: 'row start'}, h('button', {type: 'button', class: 'main', onclick: () => startRace(race)}, 'Start the clock'), h('button', {type: 'button', onclick: route}, 'Pick two others')));
  } catch (error) { if (run === app.run) stage.replaceChildren(failure(error)); }
}
function startRace(race) {
  endRace();
  app.race = {...race, clicks: 0, began: Date.now(), timer: setInterval(paintRace, 1000)};
  go(link(race.start));
}
function endRace() { clearInterval(app.race?.timer); app.race = null; paintRace(); }
const raceSeconds = () => Math.round((Date.now() - app.race.began) / 1000);
function paintRace() {
  const line = main.querySelector('.raceline');
  if (!line) return;
  line.hidden = !app.race;
  if (app.race) line.replaceChildren(h('span', {}, 'Get to ', h('b', {}, app.race.goal.title)), h('span', {class: 'count'}, clicks(app.race.clicks)),
    h('span', {class: 'count'}, clock(raceSeconds())), h('button', {type: 'button', onclick: endRace}, 'Give up'));
}
async function raceStep(book, path) {
  const race = app.race;
  if (!race) return;
  if (book !== race.goal.book) { endRace(); return toast('You left Wikipedia, so the race is over.'); }
  race.clicks++;
  paintRace();
  if (path !== race.goal.path) return;
  const seconds = raceSeconds();
  endRace();
  await change({action: 'race', start: race.start.title, goal: race.goal.title, clicks: race.clicks, seconds});
  toast(`You made it: ${race.start.title} to ${race.goal.title} in ${clicks(race.clicks)} and ${clock(seconds)}.`, 'Race again', () => go('#/race'));
}

// --- saved and trail -------------------------------------------------------
const where = item => item.guide ? (item.guide.includes('/kitchen/') ? 'Kitchen' : 'Field guides') : bookName(item.book);
function saved() {
  const rows = app.state.saved;
  show('Saved', h('div', {class: 'row'}, h('h1', {}, 'Saved'), h('a', {class: 'phone', href: '#/trail'}, 'Pages you opened')), rows.length ? h('ul', {class: 'results'}, rows.map(item => h('li', {class: 'kept'},
    h('a', {class: 'result', href: link(item)}, h('b', {}, item.title), item.note ? h('span', {class: 'note'}, item.note) : '', h('small', {}, where(item))),
    h('button', {type: 'button', onclick: () => editNote(item)}, item.note ? 'Edit note' : 'Add note'),
    h('button', {type: 'button', 'aria-label': `Remove ${item.title}`, onclick: async () => {
      if ((!item.note || confirm('Remove this page and its note?')) && await change({action: 'unsave', item})) saved();
    }}, 'Remove')))) :
    h('p', {class: 'empty'}, 'Nothing saved yet. Use ☆ Save on any page to keep it here, with a note if you like.'));
}
function trail() {
  const rows = app.state.trail;
  const clear = async () => { if (confirm('Clear your whole trail?') && await change({action: 'clear-trail'})) trail(); };
  show('Trail', h('div', {class: 'row'}, h('h1', {}, 'Trail'), rows.length ? h('button', {type: 'button', onclick: clear}, 'Clear trail') : ''),
    h('p', {class: 'quiet'}, 'The last pages you opened, newest first. The list stays on Toronado.'),
    rows.length ? h('ol', {class: 'trail'}, rows.map(item => h('li', {}, h('time', {datetime: item.at}, when(item.at)), h('a', {href: link(item)}, item.title), h('small', {}, where(item))))) :
      h('p', {class: 'empty'}, 'No pages yet. Try Surprise me.'));
}

// --- getting around --------------------------------------------------------
let picking = false;
async function surprise(id) {
  if (picking) return;
  picking = true;
  try { const item = await api('surprise', {shelf: id}); app.direct = true; go(link(item)); }
  catch (error) { toast(error.message); }
  finally { picking = false; }
}
function shortcut(key) {
  if (key === '/') { window.focus(); box.focus(); box.select(); }
  else if (key === 'r') surprise();
  else if (key === 's') toggleSave();
  else if (key === 'Escape' && app.reader) history.back();
}
addEventListener('keydown', event => {
  if (event.ctrlKey || event.metaKey || event.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || document.querySelector('dialog[open]')) return;
  if (['/', 'r', 's', 'Escape'].includes(event.key)) { event.preventDefault(); shortcut(event.key); }
});
$('surprise').addEventListener('click', () => surprise());
$('skip').addEventListener('click', event => { event.preventDefault(); main.focus(); });

function route() {
  app.run++;
  $('toast').hidden = true;
  closeHints();
  const [path, search = ''] = (location.hash.slice(1) || '/').split('?');
  const params = new URLSearchParams(search);
  let view, rest;
  try { [view, ...rest] = path.split('/').slice(1).map(decodeURIComponent); } catch { return go('#/'); }
  for (const a of document.querySelectorAll('.bar nav a')) {
    if (a.getAttribute('href') === `#/${view}`) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  if (view !== 'search') box.value = '';
  if (view !== 'read' && app.race) endRace();
  const views = {
    search: () => results(params), read: () => read(rest[0], rest.slice(1).join('/'), params.get('at') || ''), guide: () => guide(rest.join('/')),
    pdf: () => pdf(rest.join('/')), shelf: () => shelf(rest[0]), cook: () => cook(params), race: raceHome, saved, trail,
  };
  return (Object.hasOwn(views, view) ? views[view] : home)();
}
async function start() {
  try {
    [app.library, app.state] = await Promise.all([api('library'), api('state')]);
  } catch (error) { return show('', failure(error)); }
  app.pages = app.library.pages_origin;
  for (const s of app.library.shelves) { app.shelf[s.id] = s; for (const b of s.books) app.books[b.slug] = {...b, shelf: s.id}; }
  $('problem').hidden = !app.library.problems.length;
  $('problem').textContent = app.library.problems.join(' ');
  addEventListener('hashchange', route);
  route();
}
start();

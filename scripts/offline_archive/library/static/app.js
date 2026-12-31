'use strict';
const $ = id => document.getElementById(id);
const main = $('main');
const app = {library: null, state: {saved: [], trail: [], races: []}, reader: null, race: null, run: 0, pages: '', shelf: {}, books: {}};
const PHONE = matchMedia('(max-width: 640px), (max-height: 480px)');
const NARROW = matchMedia('(max-width: 900px), (max-height: 480px)');
const ORDER = ['local', 'guides', 'encyclopedia', 'howto', 'repair', 'health', 'kitchen', 'land', 'science', 'places', 'books', 'watch', 'words', 'computing', 'more'];
const HUE = {local: 172, guides: 38, encyclopedia: 208, howto: 160, repair: 18, health: 350, kitchen: 28, land: 96, science: 252, places: 186, books: 8, watch: 300, words: 226, computing: 142, more: 210};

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
const answers = new Map();
function recall(path, params) {
  // Searches do not change while the page is open, so Back shows them at once.
  const key = `${path}?${new URLSearchParams(params)}`;
  if (!answers.has(key)) {
    if (answers.size > 200) answers.clear();
    const answer = api(path, params);
    answers.set(key, answer);
    answer.catch(() => answers.delete(key));
  }
  return answers.get(key);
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
const link = item => item.guide ? `#/guide/${segments(item.guide)}${item.at ? '?at=' + encodeURIComponent(item.at) : ''}` : `#/read/${encodeURIComponent(item.book)}/${segments(item.path)}${item.anchor ? '?at=' + encodeURIComponent(item.anchor) : ''}`;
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
const backButton = () => {
  const from = history.state?.fromSearch;
  if (from?.query) {
    const label = from.query.length > 22 ? from.query.slice(0, 21).trimEnd() + '…' : from.query;
    return h('button', {
      type: 'button',
      class: 'back-btn back-named',
      'aria-label': `Back to search results for ${from.query}`,
      onclick: () => { if (history.length > 1) history.back(); else go(from.hash); },
    }, `← Back to “${label}”`);
  }
  return h('button', {type: 'button', class: 'back-btn', 'aria-label': 'Back', onclick: () => history.back()}, '←');
};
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
  app.reader?.stopFollowing?.();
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
const TOPICS = {documents: 'Source documents', agriculture: 'Growing food'};
const TOPIC_SPINES = ['water', 'medicine', 'food', 'shelter', 'repair', 'energy', 'radio'];
const topicName = id => TOPICS[id] || id[0].toUpperCase() + id.slice(1);
const topicLink = id => `#/shelf/guides${id ? '?topic=' + encodeURIComponent(id) : ''}`;
function bookcase() {
  return h('div', {class: 'case'}, ORDER.map(id => app.shelf[id]).filter(Boolean).map(shelf => {
    const spines = shelf.books.map(book => {
      const size = Math.log10(book.pages + 1);
      return spine(spineName(book), `#/read/${encodeURIComponent(book.slug)}/`, Math.round(26 + size * 4.5), Math.round(62 + size * 5.4),
        30 + (book.slug.length * 7) % 17, {title: `${book.title}: ${big(book.pages)} entries`});
    });
    if (shelf.id === 'local') spines.push(...shelf.guides.map((guide, i) =>
      spine(guide.short, link({guide: guide.path}), 44, 92 - (i * 5) % 14, 30 + (i * 4) % 12, {title: guide.title})));
    if (shelf.id === 'guides') spines.push(...TOPIC_SPINES.filter(id => shelf.topics.includes(id)).map((id, i) =>
      spine(topicName(id), topicLink(id), 31, 70 + (i * 7) % 16, 34 + (i * 5) % 12)));
    if (shelf.id === 'kitchen') spines.unshift(spine('Argos Kitchen', '#/cook', 48, 88, 38));
    return h('section', {class: 'shelf', style: {...tint(shelf.id), '--books': spines.length}},
      h('div', {class: 'spines'}, spines),
      h('a', {class: 'plank', href: `#/shelf/${shelf.id}`}, h('b', {}, shelf.name), h('span', {}, big(shelf.pages))));
  }));
}
const localPicture = name => `__BASE__/local/${encodeURIComponent(name)}`;
const longDay = day => new Date(`${day}T12:00`).toLocaleDateString([], {year: 'numeric', month: 'long', day: 'numeric'});
function pickCard(pick, linked = true) {
  const source = pick.image ? app.pages + pick.image : pick.picture ? localPicture(pick.picture) : '';
  const image = source ? h('img', {src: source, alt: '', loading: 'lazy', onerror: event => event.target.remove()}) : null;
  return h(linked ? 'a' : 'div', {class: `pick${image ? '' : ' plain'}`, href: linked ? link(pick) : null, style: tint(pick.shelf)}, image,
    h('span', {class: 'pick-text'}, h('small', {}, pick.label || shelfName(pick.shelf)), h('b', {}, pick.title), pick.text ? h('span', {class: 'lead'}, pick.text) : ''));
}
function describeProblems(problems, shelves) {
  if (!Array.isArray(problems) || !problems.length) return null;
  const down = problems.map(msg => {
    const low = String(msg || '').toLowerCase();
    if (low.includes('book server is not running')) return 'Books and encyclopedias cannot be opened or searched right now because the book service is not running.';
    if (low.includes('archive drive is not mounted')) return 'Field guides and recipes cannot be opened or searched right now because the archive drive is not connected.';
    if (low.includes('guide index cannot be read')) return 'Field guides and recipes could not be read from the archive drive.';
    return String(msg);
  });
  // The Kitchen holds two things: Argos's own recipes, from the drive's index, and cooking books.
  const noIndex = problems.some(msg => /not mounted|guide index/i.test(msg)), noBooks = problems.some(msg => /book server/i.test(msg));
  const liveNames = (Array.isArray(shelves) ? shelves : []).filter(s => s.name).map(s =>
    s.id === 'kitchen' && noIndex ? `${s.name} (books only)` : s.id === 'kitchen' && noBooks ? `${s.name} (recipes only)` : s.name);
  const working = liveNames.length
    ? `Still working: ${liveNames.join(', ')}. Search checks what is available.`
    : 'No books or guides can be reached right now. Your saved pages and notes are still safe.';
  return {down, working};
}
function paintProblems() {
  const banner = $('problem');
  const info = describeProblems(app.library?.problems, app.library?.shelves);
  if (!info) {
    banner.hidden = true;
    banner.replaceChildren();
    return;
  }
  banner.hidden = false;
  banner.replaceChildren(
    h('strong', {}, 'Part of the library is unavailable. '),
    h('span', {}, info.down.join(' ') + ' '),
    h('span', {class: 'problem-working'}, info.working),
  );
}
async function home() {
  const run = app.run;
  const hasProblems = Boolean(app.library.problems?.length);
  const hasShelves = Boolean(app.library.shelves?.length);
  const picks = h('div', {class: 'picks', 'aria-busy': 'true'}, Array.from({length: 6}, () => h('div', {class: 'pick waiting'})));
  const dayLink = h('span', {});
  const recent = app.state.trail.filter((item, i, all) => all.findIndex(x => same(x, item)) === i).slice(0, 5);
  const bookCount = n => `${n} ${n === 1 ? 'book' : 'books'}`;
  const subtitle = hasProblems
    ? (hasShelves
      ? `${app.library.books ? bookCount(app.library.books) + ' and ' : ''}${big(app.library.pages)} entries available right now.`
      : 'No books or guides can be reached right now.')
    : (hasShelves
      ? `${bookCount(app.library.books)} and ${big(app.library.pages)} entries, all on your own drives.`
      : 'No books or guides are in this library yet.');
  const shelvesBlock = hasShelves
    ? bookcase()
    : h('div', {class: 'empty-missing'},
      h('p', {class: 'empty'}, hasProblems
        ? 'Reconnect the archive drive or start the book service, then reload this page.'
        : 'Add a book or guide to get started.'),
      app.state.saved.length ? h('p', {}, h('a', {class: 'button', href: '#/saved'}, 'Open your saved pages')) : '');
  const showFinds = hasShelves && app.library.books > 0;
  show('Shelves', h('section', {class: 'hello'}, h('h1', {}, 'Look anything up.'),
    h('p', {}, subtitle)),
  h('div', {class: 'homeparts'}, shelvesBlock,
  recent.length ? h('section', {class: 'block'}, h('h2', {}, 'Pick up where you left off'),
    h('div', {class: 'chips'}, recent.map(item => h('a', {class: 'chip', href: link(item)}, item.title)))) : '',
  showFinds ? h('section', {class: 'block finds'}, h('div', {class: 'row'}, h('h2', {}, 'Today’s finds'), dayLink), picks) : ''));
  if (!showFinds) return;
  try {
    const today = await api('today', {date: localDay()});
    if (run !== app.run) return;
    picks.removeAttribute('aria-busy');
    picks.replaceChildren(...today.picks.map(pick => pickCard(pick)));
    if (!today.picks.length) {
      picks.replaceChildren(h('p', {class: 'empty'},
        hasProblems ? 'Today’s finds need the book service or archive drive.' : 'Nothing to show yet.'));
    }
    if (today.on_this_day) dayLink.replaceChildren(h('a', {href: link(today.on_this_day)}, `What happened on ${today.on_this_day.title}`));
  } catch (error) { if (run === app.run) picks.replaceChildren(failure(error)); }
}

// --- search ----------------------------------------------------------------
const KIND = {local: 'Guide', recipe: 'Recipe', reference: 'Cooking reference', historical: 'Historical cookbook', guide: 'Guide', document: 'Source document'};
const SOURCE_LABEL = {local: 'Your area', recipe: 'Kitchen', reference: 'Kitchen', historical: 'Kitchen', guide: 'Field guides', document: 'Field guides'};
// What a page is, from the name of the book it is in.
const PAGE_KIND = [[/^maps_/, 'Map'], [/^phet/, 'Simulation'], [/stackexchange|^stackoverflow|^superuser|^serverfault|^askubuntu/, 'Question'],
  [/^(khanacademy|crashcourse|ted_)/, 'Video'], [/^wiktionary/, 'Dictionary'], [/^(gutenberg|survivorlibrary)/, 'Book']];
let searchView = null;
function resultMeta(row) {
  if (row.kind !== undefined) {
    const kind = KIND[row.kind] || 'Guide';
    const src = SOURCE_LABEL[row.kind] || '';
    const bits = [kind, src];
    if (row.at) bits.push(`Section: ${row.at}`);
    return bits.filter(Boolean).join(' · ');
  }
  const name = app.books[row.book]?.name || '';
  const type = PAGE_KIND.find(([pattern]) => pattern.test(name))?.[1] || 'Article';
  return `${type} · ${bookName(row.book)}`;
}
function readableSnippet(row) {
  // The server flattens a guide's table into "cell · cell; cell · cell" and keeps a checklist's boxes.
  // Leave those out rather than set an amount beside the wrong words. Pages from books arrive as sentences.
  const text = String((row.kind === undefined ? row.text : row.summary) || '').trim();
  if (row.kind === undefined) return text;
  if (text.includes('|') || /\[\s*x?\s*\]|[☐☑]/i.test(text) || /^(?:…\s*)?[-*+•]\s/.test(text)) return '';
  return row.kind === 'local' && text.includes(' · ') ? '' : text;
}
const plainWords = text => String(text).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
const SMALL_WORDS = new Set('a an and are at by can do does for from how i in is it my of on or the to what when where which who why with'.split(' '));
function titleFit(title, query) {
  // How closely a title fits the words typed: 0 is the same, 1 starts with them, 2 has them all. Otherwise null.
  const typed = plainWords(query), have = plainWords(title), key = typed.filter(w => !SMALL_WORDS.has(w));
  const wanted = key.length ? key : typed, near = (a, b) => a === b || a === b + 's' || b === a + 's';
  if (!wanted.length || !wanted.every(w => have.some(x => near(x, w)))) return null;
  if (have.length === typed.length && typed.every((w, i) => near(have[i], w))) return 0;
  return typed.every((w, i) => have[i] && near(have[i], w)) ? 1 : 2;
}
function resultRow(row, query) {
  const guide = row.kind !== undefined;
  const snippet = readableSnippet(row);
  const showSnippet = snippet && snippet.toLowerCase() !== String(row.title || '').trim().toLowerCase();
  const markFromSearch = () => {
    if (query && location.hash.startsWith('#/search?')) {
      app.pendingSearch = {query, hash: location.hash};
    }
  };
  return h('li', {}, h('a', {class: 'result', href: link(guide ? {guide: row.path, at: row.at} : row), onclick: markFromSearch},
    h('b', {}, marked(row.title, query)),
    showSnippet ? h('span', {class: 'lead'}, marked(snippet, query)) : '',
    h('small', {}, resultMeta(row))));
}
function shelfLinks() {
  const shelves = ORDER.filter(id => app.shelf[id]);
  if (!shelves.length) return '';
  return h('div', {class: 'empty-shelves'}, h('p', {class: 'quiet'}, 'Browse a shelf instead:'),
    h('div', {class: 'chips'}, shelves.map(id => h('a', {class: 'chip', href: `#/shelf/${id}`, style: tint(id)}, shelfName(id)))));
}
async function results(params) {
  const run = app.run;
  const query = (params.get('q') || '').trim(), only = params.get('shelf'), book = params.get('book');
  if (query.length < 2) return go('#/');
  $('q').value = query;
  const shelves = ORDER.filter(id => app.shelf[id]);
  const chip = (text, href, on, style = {}) => h('a', {class: 'chip', href, style, 'aria-current': on ? 'true' : null}, text);
  const buildFilter = () => book ? h('p', {class: 'quiet'}, `In ${bookName(book)}. `, h('a', {href: searchLink({q: query})}, 'Search everything')) :
    h('nav', {class: 'chips', 'aria-label': 'Limit to a shelf'}, chip('Everything', searchLink({q: query}), !only),
      shelves.map(id => chip(shelfName(id), searchLink({q: query, shelf: id}), only === id, tint(id))));

  const began = performance.now();
  // Keep the old results on screen until the new search has something to show.
  const reuse = searchView && main.contains(searchView.root);
  let root, heading, filterHost, best, status, topHost, lists, emptyHost;
  if (reuse) {
    ({root, heading, filterHost, best, status, topHost, lists, emptyHost} = searchView);
    heading.textContent = `Results for ${query}`;
    filterHost.replaceChildren(buildFilter());
    status.hidden = false;
    status.textContent = `Searching for “${query}”…`;
    lists.setAttribute('aria-busy', 'true');
    topHost.setAttribute('aria-busy', 'true');
    root.classList.add('is-searching');
    document.title = `Search: ${query} · Argos Library`;
  } else {
    heading = h('h1', {class: 'sr'}, `Results for ${query}`);
    filterHost = h('div', {}, buildFilter());
    best = h('div', {});
    status = h('p', {class: 'quiet search-status', role: 'status'}, `Searching for “${query}”…`);
    topHost = h('div', {class: 'top-matches', 'aria-busy': 'true'});
    lists = h('div', {class: only || book ? '' : 'lists', 'aria-busy': 'true'});
    emptyHost = h('div', {});
    root = h('div', {class: 'search-root is-searching'}, heading, filterHost, status, best, topHost, lists, emptyHost);
    searchView = {root, heading, filterHost, best, status, topHost, lists, emptyHost};
    show(`Search: ${query}`, root);
  }

  const jobs = book ? [{book}] : (only ? [only] : shelves).map(shelf => ({shelf}));
  const wide = !only && !book, limit = wide ? 4 : 40;
  const hits = [], errors = [], shown = new Set(), topRows = [];
  let left = jobs.length, painted = false, topList = null, exact = null;
  const group = ({job, answer, rows}) => h('section', {class: 'group', style: tint(job.shelf)},
    h('div', {class: 'row'}, h('h2', {}, job.book ? bookName(job.book) : shelfName(job.shelf)),
      wide && rows.length >= 4 ? h('a', {href: searchLink({q: query, shelf: job.shelf}), 'aria-label': `More from ${shelfName(job.shelf)}`}, 'See more') : ''),
    answer.ignored?.length ? h('p', {class: 'quiet'}, `Few pages had every word, so some of these leave out: ${answer.ignored.join(', ')}.`) : '',
    h('ul', {class: 'results'}, rows.map(row => resultRow(row, query))));
  // Shelves answer at very different speeds. Show the first answers soon, then only add below them,
  // so nothing moves under a finger and one slow shelf does not hold up the rest.
  const paint = () => {
    if (run !== app.run || !hits.length && left) return;
    if (!painted) {
      painted = true;
      root.classList.remove('is-searching');
      for (const host of [best, topHost, lists, emptyHost]) host.replaceChildren();
      lists.className = wide ? 'lists' : '';
      if (exact) best.append(exact);
      if (scrollY > 5 && reuse) scrollTo(0, 0);
    }
    if (wide) {
      const fits = hits.flatMap(({job, rows}) => rows.map((row, place) => ({row, place, fit: titleFit(row.title, query), shelf: ORDER.indexOf(job.shelf)})))
        // Until every shelf has answered, only the very same title may take a place, so a slow shelf is not shut out.
        .filter(item => item.fit !== null && (!left || item.fit === 0) && !topRows.includes(item.row) && link(item.row) !== exact?.querySelector('a')?.getAttribute('href'))
        .sort((a, b) => a.fit - b.fit || a.place - b.place || a.shelf - b.shelf);
      const added = scrollY > 5 ? [] : fits.slice(0, 4 - topRows.length).map(item => item.row);
      if (added.length && !topList) {
        topList = h('ul', {class: 'results'});
        topHost.append(h('section', {class: 'group top-group'}, h('div', {class: 'row'}, h('h2', {}, 'Closest titles')), topList),
          h('h2', {class: 'by-shelf-head'}, 'By shelf'));
      }
      topRows.push(...added);
      if (added.length) topList.append(...added.map(row => resultRow(row, query)));
    }
    const fresh = hits.filter(hit => !shown.has(hit)).sort((a, b) => ORDER.indexOf(a.job.shelf) - ORDER.indexOf(b.job.shelf));
    for (const hit of fresh) { shown.add(hit); lists.append(group(hit)); }
    if (left) status.textContent = 'Still searching the other shelves…';
  };
  if (wide) bestMatch(query, run).then(node => {
    if (!node || run !== app.run) return;
    node.querySelector('a')?.addEventListener('click', () => { app.pendingSearch = {query, hash: location.hash}; });
    exact = node;
    if (painted && scrollY <= 5) best.replaceChildren(node);
  });
  const soon = setTimeout(paint, 500);
  await Promise.all(jobs.map(async job => {
    try {
      const answer = await recall('search', {q: query, ...job, limit});
      const rows = [...(answer.guides || []), ...(answer.results || [])].slice(0, limit);
      if (rows.length) hits.push({job, answer, rows});
    } catch (error) { errors.push({job, error}); }
    left -= 1;
    if (painted || performance.now() - began > 500) paint();
  }));
  clearTimeout(soon);
  if (run !== app.run) return;
  paint();
  lists.removeAttribute('aria-busy');
  topHost.removeAttribute('aria-busy');
  status.hidden = hits.length > 0 && !errors.length;
  if (errors.length && !hits.length) {
    status.textContent = errors[0].error.message;
    emptyHost.append(shelfLinks());
  } else if (errors.length) {
    const missed = errors.map(e => e.job.book ? bookName(e.job.book) : shelfName(e.job.shelf)).filter(Boolean).join(', ');
    status.textContent = `Some shelves could not be searched (${missed}). Showing what answered.`;
  } else if (!hits.length) {
    status.textContent = app.library.problems?.length
      ? `Nothing found for “${query}” in the shelves available right now. Part of the library is offline.`
      : `Nothing found for “${query}”. Try fewer words or a more general one.`;
    emptyHost.append(
      only || book ? h('p', {}, h('a', {class: 'button', href: searchLink({q: query})}, 'Search all shelves')) : '',
      shelfLinks());
  } else status.textContent = '';
}
async function bestMatch(query, run) {
  try {
    const exact = (await recall('suggest', {q: query})).find(s => s.shelf === 'encyclopedia' && s.title.toLowerCase() === query.toLowerCase());
    if (!exact) return null;
    const card = await recall('card', {book: exact.book, path: exact.path});
    if (run === app.run && card.text) return h('div', {class: 'best'}, pickCard({...card, label: 'Best match', shelf: 'encyclopedia'}));
  } catch { /* The full results still appear below. */ }
  return null;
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
      h('a', {href: link(row), tabindex: '-1', onclick: closeHints}, h('span', {}, row.title), h('small', {}, row.guide ? row.source : bookName(row.book))))));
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
  const hasArgos = Boolean(document.querySelector('.bar .argos'));
  const smaller = h('button', {type: 'button', 'aria-label': 'Smaller text', onclick: size(-.1)}, 'A−');
  const larger = h('button', {type: 'button', 'aria-label': 'Larger text', onclick: size(.1)}, 'A+');
  const reset = h('button', {type: 'button', title: 'Reset to 100%', onclick: () => { prefs.zoom = 1; applyLook(); }});
  const scale = h('div', {class: 'text-scale', role: 'group', 'aria-label': 'Text size'}, smaller, reset, larger);
  const node = h('div', {id: 'tools', class: 'tools page-tools'}, extra,
    h('button', {type: 'button', class: 'phone', onclick: () => go('#/')}, 'Shelves and search'),
    hasArgos ? h('a', {class: 'button phone', href: document.querySelector('.bar .argos').getAttribute('href')}, '← Back to Argos') : '',
    h('button', {type: 'button', onclick: () => editNote(app.reader.item)}, 'Note'), scale, night);
  // Move the same controls into a native modal on small screens.
  const drawer = h('dialog', {class: 'page-drawer', 'aria-labelledby': 'tools-title'},
    h('div', {class: 'drawer-head'}, h('h2', {id: 'tools-title'}, 'Page tools'),
      h('button', {type: 'button', onclick: () => drawer.close()}, 'Done')));
  const more = h('button', {type: 'button', class: 'phone', 'aria-label': 'Page tools', 'aria-haspopup': 'dialog', onclick: () => {
    drawer.append(node);
    drawer.showModal();
  }}, '⋯');
  drawer.addEventListener('close', () => drawer.before(node));
  drawer.addEventListener('click', event => {
    if (event.target === drawer) drawer.close();
    const action = event.target.closest('button, a');
    if (action && node.contains(action) && !scale.contains(action) && action !== night) drawer.close();
  }, true);
  return {save, more, night, smaller, larger, reset, nodes: [save, more, node, drawer]};
}
PHONE.addEventListener('change', () => document.querySelector('.page-drawer[open]')?.close());
// Keep the same block under the reading line when a guide reflows. Store only
// its index and relative position, never the text or a reference to a past page.
function readingIndex(blocks, line) {
  let low = 0, high = blocks.length;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (blocks[mid].getBoundingClientRect().top <= line) low = mid + 1;
    else high = mid;
  }
  return low - 1;
}
function guideLine() {
  const header = document.querySelector('.bar').offsetHeight;
  const picker = NARROW.matches ? document.querySelector('.contents summary') : null;
  return header + (picker?.offsetHeight || 0) + 32;
}
function rememberPlace() {
  const place = {y: scrollY};
  const blocks = app.reader?.blocks;
  if (!blocks || !scrollY) return place;
  const line = guideLine();
  const index = readingIndex(blocks, line);
  if (index < 0) return place;
  const {top, height} = blocks[index].getBoundingClientRect();
  const offset = line - top;
  const fixed = offset <= 20 || !height;
  // Keep headings near the top steady. Farther into a paragraph, track the
  // fraction read as lines wrap. Preserve gaps between blocks in pixels.
  place.block = {index, fraction: fixed ? 0 : Math.min(1, offset / height),
    gap: fixed ? offset : Math.max(0, offset - height)};
  return place;
}
function restorePlace(place) {
  const block = place.block && app.reader?.blocks?.[place.block.index];
  if (!block) return scrollTo(0, place.y);
  const {top, height} = block.getBoundingClientRect();
  scrollBy(0, top + height * place.block.fraction + place.block.gap - guideLine());
}
function applyLook() {
  const reader = app.reader;
  if (!reader) return;
  const {night, smaller, larger, reset} = reader.tools;
  const percent = Math.round(prefs.zoom * 100);
  reset.textContent = `${percent}%`;
  reset.setAttribute('aria-label', `Text size ${percent}%, reset to 100%`);
  smaller.disabled = percent <= 70;
  larger.disabled = percent >= 200;
  night.setAttribute('aria-pressed', String(prefs.night));
  if (reader.frame) reader.frame.contentWindow?.postMessage({library: 1, type: 'look', night: prefs.night, zoom: prefs.zoom}, app.pages);
  else {
    const size = `${prefs.zoom}em`;
    const place = reader.paper.style.fontSize && reader.paper.style.fontSize !== size && rememberPlace();
    reader.paper.style.fontSize = size;
    reader.paper.classList.toggle('dark', prefs.night);
    if (place) restorePlace(place);
  }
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
  if (!app.books[book]) return app.library.away?.includes(book)
    ? show('Unavailable', failure(new Error('That book is on an archive drive that is not connected. Reconnect the drive, then open Argos Library from the desktop.')))
    : show('Not found', failure(new Error('That book is not on the drives.')));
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
  if (location.hash !== hash) history.replaceState(history.state, '', hash);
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
const PICTURE = /^[^/\\:]+\.(?:png|jpe?g|webp)$/i;
let drawing = '';  // The guide being drawn.
let ownGuide = false;  // True while one of the owner's guides is being drawn: only those may show pictures from their folder.
function picture(name, words) {
  const src = localPicture(decodeURIComponent(name));
  return h('button', {type: 'button', class: 'picture', 'aria-label': `Enlarge: ${words || 'picture'}`, onclick: () => enlarge(src, words)},
    h('img', {src, alt: words, loading: 'lazy'}));
}
function enlarge(src, words) {
  const image = h('img', {src, alt: words});
  const size = h('button', {type: 'button', 'aria-pressed': 'false', onclick: () => {
    size.setAttribute('aria-pressed', String(sheet.classList.toggle('full')));
  }}, 'Actual size');
  const sheet = h('dialog', {class: 'sheet', 'aria-label': words || 'Picture'},
    h('div', {class: 'row'}, h('span', {}, words), h('span', {class: 'tools'}, size, h('button', {type: 'button', onclick: () => sheet.close()}, 'Close'))),
    h('div', {class: 'view'}, image));
  sheet.addEventListener('close', () => sheet.remove());
  document.body.append(sheet);
  sheet.showModal();
}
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
      if (ownGuide && m[0][0] === '!' && PICTURE.test(url)) out.push(picture(url, m[3]));
      else if (ownGuide && /^[^/\\:]+\.md$/i.test(url)) out.push(h('a', {href: link({guide: `local/${decodeURIComponent(url)}`})}, label));
      else out.push(/^https?:/.test(url) ? h('a', {href: url, onclick: event => { event.preventDefault(); outside(url, label); }}, label) : label);
    }
  }
  out.push(text.slice(last));
  return out;
}
const HEAD = /^(#{1,6})\s+(.*?)\s*#*$/, ITEM = /^(\s*)(?:[-*+•]|(\d+)[.)])\s+(.*)$/, QUOTE = /^\s*>\s?/, FENCE = /^```/, PDF_PAGE = /^--- PDF page (\d+) ---\s*$/;
const isRow = line => /^\s*\|.*\|\s*$/.test(line) || / \| /.test(line);
function checkbox(words, done) {
  // Ticks are kept with the saved pages, so the phone and Toronado show the same list.
  const box = h('input', {type: 'checkbox'}), line = h('label', {}, box, h('span', {}, words));
  const tick = {guide: drawing, text: line.textContent.replace(/\s+/g, ' ').trim().slice(0, 400)};
  box.checked = done || (app.state.ticks || []).some(t => t.guide === tick.guide && t.text === tick.text);
  box.addEventListener('change', async () => { if (!await change({action: 'tick', ...tick, on: box.checked})) box.checked = !box.checked; });
  return line;
}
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
        const words = [m[3], ...more].join(' '), task = words.match(/^\[([ xX])\]\s+(.*)$/);
        list.append(h('li', {class: [m[1].length > 1 ? 'sub' : '', task ? 'task' : ''].join(' ').trim() || null}, task ? checkbox(inline(task[2]), task[1] !== ' ') : inline(words)));
      }
      nodes.push(list);
    } else if (QUOTE.test(line)) nodes.push(h('blockquote', {}, inline(take(l => QUOTE.test(l)).map(l => l.replace(QUOTE, '')).join(' '))));
    else if (isRow(line)) {
      const rows = take(isRow), headed = rows.length > 1 && /^[\s|:-]+$/.test(rows[1]) && rows[1].includes('-');
      const cells = rows.filter((row, n) => !(headed && n === 1)).map(row => row.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim()));
      const drawn = cells.map((row, n) => h('tr', {}, row.map((cell, c) => h((headed ? n === 0 : c === 0 && row.length === 2) ? 'th' : 'td', {}, inline(cell)))));
      nodes.push(h('div', {class: 'wide'}, h('table', {}, headed ? h('thead', {}, drawn.shift()) : '', h('tbody', {}, drawn))));
    } else nodes.push(h('p', {}, inline(take(l => l.trim() && !HEAD.test(l) && !ITEM.test(l) && !QUOTE.test(l) && !FENCE.test(l) && !isRow(l)).map(l => l.trim()).join(' '))));
  }
  return {nodes, heads};
}
async function guide(path, at) {
  const run = app.run;
  show('', h('p', {class: 'quiet'}, 'Opening…'));
  let entry;
  try { entry = await api('guide', {path}); } catch (error) { if (run === app.run) show('Not found', failure(error)); return; }
  if (run !== app.run) return;
  drawing = path;
  ownGuide = entry.kind === 'local';
  const {nodes, heads} = markdown(entry.content), item = {guide: path, title: entry.title};
  ownGuide = false;
  const bar = tools([h('button', {type: 'button', onclick: () => print()}, 'Print'), entry.pdf ? h('a', {class: 'button', href: `#/pdf/${segments(entry.pdf)}`}, 'Original PDF') : '']);
  const list = heads.filter(x => x.level > 1 && x.level < 4 && x.text.length > 2).slice(0, 250);
  const paper = h('article', {class: 'paper'}, nodes, entry.truncated ? h('p', {}, 'This document is cut off here. Open the original PDF for the rest.') : '');
  const contents = h('details', {class: 'contents'});
  const current = h('span', {class: 'current-section'});
  const jumps = list.map(x => h('button', {type: 'button', class: x.level > 2 ? 'sub' : null, onclick: () => {
    if (NARROW.matches) contents.open = false;
    x.node.tabIndex = -1;
    x.node.focus({preventScroll: true});
    x.node.scrollIntoView();
  }}, x.text));
  contents.append(h('summary', {}, 'On this page', current), h('nav', {'aria-label': 'On this page'}, jumps));
  const about = h('dl', {class: 'about'}, h('dt', {}, 'Source'), h('dd', {}, inline(entry.source || 'Given in the document')), h('dt', {}, 'License'), h('dd', {}, entry.license || 'Given in the document'),
    entry.changed ? [h('dt', {}, 'Last changed'), h('dd', {}, longDay(entry.changed))] : '');
  const caution = entry.kind === 'historical' ? h('p', {class: 'caution'}, 'This is an old cookbook. Use the field guides for food safety and preserving.') : null;
  const toolbar = h('div', {class: 'guidebar'}, backButton(), bar.nodes);
  const aside = h('aside', {}, list.length > 2 ? contents : '');
  if (list.length > 2) {
    // Keep the same dialog trigger beside the section picker as the guide scrolls.
    bar.more.textContent = 'Aa';
    aside.append(bar.more);
  }
  function layout() {
    contents.open = !NARROW.matches;
    const info = NARROW.matches ? paper : aside;
    if (caution) info.prepend(caution);
    info.append(about);
  }
  layout();
  show(entry.title, toolbar, h('div', {class: 'desk'}, paper, aside));
  const events = new AbortController();
  const {signal} = events;
  app.reader = {item, paper, blocks: nodes, tools: bar, stopFollowing: () => events.abort()};
  NARROW.addEventListener('change', layout, {signal});
  paintSave(); applyLook();
  if (list.length > 2) followReading(list, jumps, contents, current, signal);
  if (at) heads.find(x => x.text === at)?.node.scrollIntoView();
  change({action: 'visit', item}).then(paintSave);
}
function followReading(list, jumps, contents, current, signal) {
  const header = document.querySelector('.bar');
  const desk = contents.closest('.desk');
  const summary = contents.querySelector('summary');
  const headings = list.map(x => x.node);
  let active = -1, frame, headerHeight;
  function mark() {
    frame = null;
    const top = header.offsetHeight;
    if (top !== headerHeight) {
      headerHeight = top;
      desk.style.setProperty('--header-height', top + 'px');
    }
    const line = guideLine();
    const atEnd = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 1;
    const next = atEnd ? list.length - 1 : readingIndex(headings, line);
    if (active === next) return;
    jumps[active]?.removeAttribute('aria-current');
    active = next;
    current.textContent = list[active]?.text || '';
    jumps[active]?.setAttribute('aria-current', 'location');
    if (!NARROW.matches && contents.open && active >= 0) {
      const sidebar = contents.parentElement;
      const button = jumps[active];
      const bottom = button.offsetTop + button.offsetHeight;
      if (button.offsetTop < sidebar.scrollTop || bottom > sidebar.scrollTop + sidebar.clientHeight) {
        sidebar.scrollTop = button.offsetTop - sidebar.clientHeight / 2;
      }
    }
  }
  const update = () => { frame ??= requestAnimationFrame(mark); };
  addEventListener('scroll', update, {passive: true, signal});
  addEventListener('resize', update, {signal});
  const observer = new ResizeObserver(update);
  observer.observe(header);
  observer.observe(desk);
  signal.addEventListener('abort', () => { observer.disconnect(); cancelAnimationFrame(frame); });
  contents.addEventListener('toggle', () => {
    if (!contents.open || !NARROW.matches) return;
    const nav = contents.querySelector('nav');
    nav.scrollTop = active < 0 ? 0 : jumps[active].offsetTop - nav.clientHeight / 2;
  });
  contents.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !contents.open) return;
    event.stopPropagation();
    contents.open = false;
    summary.focus();
  });
  document.addEventListener('pointerdown', event => {
    if (NARROW.matches && !contents.contains(event.target)) contents.open = false;
  }, {signal});
  mark();
}
function pdf(path) {
  const name = path.split('/').pop(), file = `${app.pages}/files/${segments(path)}`;
  // Phone browsers show only the first page of a PDF inside another page.
  if (PHONE.matches || navigator.maxTouchPoints > 1) return show(name, h('div', {class: 'guidebar'}, backButton()), h('h1', {}, name), h('p', {}, h('a', {class: 'button', href: file, target: '_blank', rel: 'noopener'}, 'Open the PDF')));
  reading(name, h('div', {class: 'where'}, h('b', {}, name), h('small', {}, 'Original PDF')), h('iframe', {title: 'PDF document', src: file}));
}
async function shelf(id, topic) {
  const run = app.run, own = app.shelf[id];
  if (!own) {
    const msg = app.library.problems?.length
      ? 'This shelf cannot be reached right now because the drive or book service is unavailable.'
      : 'That shelf is empty.';
    return show('Unavailable', failure(new Error(msg)));
  }
  const field = h('input', {type: 'search', placeholder: `Search ${id === 'local' ? 'your guides' : own.name}`, 'aria-label': `Search ${own.name}`});
  const submit = event => { event.preventDefault(); if (field.value.trim().length > 1) go(searchLink({q: field.value.trim(), shelf: id})); };
  const list = h('div', {class: 'booklist'}, own.books.map(book => h('a', {class: 'book', href: `#/read/${encodeURIComponent(book.slug)}/`}, h('b', {}, spineName(book)), h('small', {}, `${big(book.pages)} entries`))));
  show(own.name, h('section', {class: 'shelfpage', style: tint(id)}, h('h1', {}, own.name), h('p', {class: 'quiet'}, own.note),
    h('div', {class: 'row start'}, h('form', {class: 'within', onsubmit: submit}, field), h('button', {type: 'button', onclick: () => surprise(id)}, 'Open one at random'),
      id === 'kitchen' ? h('a', {class: 'button', href: '#/cook'}, 'Cook with what I have') : ''), list));
  if (id !== 'guides' && id !== 'local') return;
  try {
    const guides = await api(id);
    if (run !== app.run) return;
    if (id === 'local') return list.replaceWith(h('div', {class: 'picks'}, guides.map(row => pickCard({guide: row.path, title: row.title, text: row.summary, picture: row.picture, shelf: id, label: `Changed ${longDay(row.changed)}`}))));
    const groups = {};
    for (const row of guides) (groups[row.topic] ||= []).push(row);
    const topics = Object.keys(groups).sort((a, b) => (a === 'documents') - (b === 'documents') || topicName(a).localeCompare(topicName(b)));
    const only = topics.includes(topic) ? topic : '';
    const chip = (text, key) => h('a', {class: 'chip', href: topicLink(key), 'aria-current': key === only ? 'true' : null}, text);
    list.replaceWith(h('nav', {class: 'chips', 'aria-label': 'Limit to a topic'}, chip('All topics', ''), topics.map(key => chip(topicName(key), key))),
      h('div', {class: only ? '' : 'lists'}, topics.filter(key => !only || key === only).map(key => h('section', {class: 'group'}, h('h2', {}, topicName(key)),
        h('ul', {class: 'results'}, groups[key].map(row => resultRow(row, '')))))));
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
const where = item => item.guide ? (item.guide.startsWith('local/') ? 'Your area' : item.guide.includes('/kitchen/') ? 'Kitchen' : 'Field guides') : bookName(item.book);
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

// Each stop in the browser's history gets a number, so Back can return to the same place on the page.
history.scrollRestoration = 'manual';
const places = new Map();
let stop = 0, stops = Date.now();
function arriveAt() {
  places.set(stop, rememberPlace());
  const known = history.state?.stop;
  stop = known ?? ++stops;
  if (known === undefined) history.replaceState({...history.state, stop}, '');
  return places.get(stop);
}
async function route() {
  const run = ++app.run, place = arriveAt();
  // An explicit heading starts a fresh visit. Back and Forward use the saved passage.
  await openView(Boolean(place));
  // Only if the reader has not started scrolling while the page was loading.
  if (run === app.run) {
    if (place) {
      requestAnimationFrame(() => { if (run === app.run && scrollY < 5) restorePlace(place); });
    } else if (location.hash.startsWith('#/search?')) {
      scrollTo(0, 0);
    }
  }
}
document.addEventListener('click', event => {
  const a = event.target.closest?.('a[href^="#/"]');
  if (a) places.set(stop, rememberPlace());
});
function openView(restoring) {
  $('toast').hidden = true;
  closeHints();
  const [path, search = ''] = (location.hash.slice(1) || '/').split('?');
  const params = new URLSearchParams(search);
  let view, rest;
  try { [view, ...rest] = path.split('/').slice(1).map(decodeURIComponent); } catch { return go('#/'); }
  if (['read', 'guide', 'pdf'].includes(view) && app.pendingSearch) {
    history.replaceState({...history.state, fromSearch: app.pendingSearch}, '');
    app.pendingSearch = null;
  } else if (!['read', 'guide', 'pdf'].includes(view)) {
    app.pendingSearch = null;
  }
  for (const a of document.querySelectorAll('.bar nav a')) {
    if (a.getAttribute('href') === `#/${view}`) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  if (view !== 'search') box.value = '';
  if (view !== 'read' && app.race) endRace();
  const views = {
    search: () => results(params), read: () => read(rest[0], rest.slice(1).join('/'), params.get('at') || ''), guide: () => guide(rest.join('/'), restoring ? '' : params.get('at') || ''),
    pdf: () => pdf(rest.join('/')), shelf: () => shelf(rest[0], params.get('topic')), cook: () => cook(params), race: raceHome, saved, trail,
  };
  return (Object.hasOwn(views, view) ? views[view] : home)();
}
function takeLibrary(value) {
  app.library = value;
  app.pages = value.pages_origin;
  app.shelf = {};
  app.books = {};
  for (const s of value.shelves) { app.shelf[s.id] = s; for (const b of s.books) app.books[b.slug] = {...b, shelf: s.id}; }
  paintProblems();
}
let looked = 0;
async function lookAgain() {
  // A drive can come or go while the page is open. Look at most twice a minute, and only when the page is in use.
  if (document.hidden || Date.now() - looked < 30000) return;
  looked = Date.now();
  try {
    const now = await api('library'), was = app.library;
    if (JSON.stringify([now.problems, now.books, now.pages]) === JSON.stringify([was.problems, was.books, was.pages])) return;
    answers.clear();
    takeLibrary(now);
    if (/^#?\/?$/.test(location.hash) && scrollY < 5) route();
  } catch { /* The page the owner is using says so itself. */ }
}
async function start() {
  let library;
  try {
    [library, app.state] = await Promise.all([api('library'), api('state')]);
  } catch (error) { return show('', failure(error)); }
  looked = Date.now();
  takeLibrary(library);
  addEventListener('hashchange', route);
  addEventListener('hashchange', lookAgain);
  document.addEventListener('visibilitychange', lookAgain);
  route();
}
start();

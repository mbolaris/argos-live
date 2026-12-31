import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const archiveSource = readFileSync(new URL('../runtime/argoslive/web/static/archive.js', import.meta.url), 'utf8');
const archiveSlice = archiveSource.slice(
  archiveSource.indexOf('function kiwixSearchUrl('),
  archiveSource.indexOf('function setExternalLinkState('),
);
const archiveApi = runInNewContext(`${archiveSlice}\n({ kiwixSearchUrl, isMissingAttr, formatAttribution, kiwixStatusKind, emptyStateMessage, formatSearchCount, describeArchiveStatus })`);

const atlasSource = readFileSync(new URL('../runtime/argoslive/web/static/atlas.js', import.meta.url), 'utf8');
const atlasHelpers = [
  atlasSource.slice(atlasSource.indexOf('const isFiniteNum ='), atlasSource.indexOf('let topics = [];')),
  atlasSource.slice(atlasSource.indexOf('function bookTitle('), atlasSource.indexOf('function resetFilters(')),
].join('\n');
const atlasApi = runInNewContext(`${atlasHelpers}\n({ amount, gb, sum, bookTitle, countSummary, formatBookMeta, filterAtlasRows, buildAtlasSummary })`);

test('kiwixSearchUrl never carries tokens and encodes query and language', () => {
  assert.equal(archiveApi.kiwixSearchUrl('', 'eng'), 'http://127.0.0.1:8080/');
  const url = archiveApi.kiwixSearchUrl('water filter & boil', 'spa');
  assert.equal(url, 'http://127.0.0.1:8080/search?pattern=water%20filter%20%26%20boil&books.filter.lang=spa');
  assert.ok(!url.includes('token'));
});

test('formatAttribution explicitly flags missing or blank source and license', () => {
  assert.deepEqual({...archiveApi.formatAttribution('WHO field guide', 'CC BY-NC-SA 3.0')}, {
    sourceText: 'WHO field guide',
    sourceMissing: false,
    licenseText: 'CC BY-NC-SA 3.0',
    licenseMissing: false,
  });
  assert.deepEqual({...archiveApi.formatAttribution('  ', null)}, {
    sourceText: 'Source not listed',
    sourceMissing: true,
    licenseText: 'License not listed',
    licenseMissing: true,
  });
});

test('archive status distinguishes unknown from offline and reports capped guide counts honestly', () => {
  assert.equal(archiveApi.kiwixStatusKind('checking', null), 'checking');
  assert.equal(archiveApi.kiwixStatusKind('unknown', null), 'unknown');
  assert.equal(archiveApi.kiwixStatusKind('loaded', {kiwix: false}), 'offline');
  assert.equal(archiveApi.kiwixStatusKind('loaded', {kiwix: true}), 'ready');

  const unknownMsg = archiveApi.emptyStateMessage('no-matches', 'unknown');
  assert.ok(unknownMsg.includes('status is currently unavailable'));
  assert.ok(!unknownMsg.toLowerCase().includes('offline'));
  const offlineMsg = archiveApi.emptyStateMessage('no-matches', 'offline');
  assert.ok(offlineMsg.toLowerCase().includes('offline'));

  assert.equal(archiveApi.formatSearchCount(2, 'water'), 'Showing 2 curated guides for “water”.');
  assert.equal(archiveApi.formatSearchCount(30, 'water'), 'Showing 30 curated guides for “water” (top 30 shown).');
  assert.equal(archiveApi.formatSearchCount(0, 'water'), 'No curated guide matched “water”.');
});

test('describeArchiveStatus tracks core guides, Kiwix reader, and vectors independently', () => {
  const both = archiveApi.describeArchiveStatus({
    available: true, mounted: true, index_error: false, core_count: 14, zim_count: 6, vectors: 'ready', kiwix: true,
  });
  assert.equal(both.pulseState, 'ready');
  assert.equal(both.coreReady, true);
  assert.equal(both.kiwixReady, true);
  assert.equal(both.coreLabel, 'Curated guides: 14 indexed');
  assert.equal(both.zimLabel, 'Kiwix reader: online (6 archives)');

  const coreOnly = archiveApi.describeArchiveStatus({
    available: true, mounted: true, index_error: false, core_count: 8, zim_count: 3, vectors: 'not present', kiwix: false,
  });
  assert.equal(coreOnly.pulseState, 'partial');
  assert.equal(coreOnly.coreReady, true);
  assert.equal(coreOnly.kiwixReady, false);
  assert.ok(coreOnly.title.includes('Kiwix offline'));
  assert.ok(coreOnly.zimLabel.includes('3 archives found'));

  const kiwixOnly = archiveApi.describeArchiveStatus({
    available: false, mounted: true, index_error: true, core_count: 0, zim_count: 2, vectors: 'building', kiwix: true,
  });
  assert.equal(kiwixOnly.pulseState, 'partial');
  assert.equal(kiwixOnly.coreReady, false);
  assert.equal(kiwixOnly.kiwixReady, true);
  assert.equal(kiwixOnly.coreLabel, 'Curated guides: index unreadable');

  const unmounted = archiveApi.describeArchiveStatus({
    available: false, mounted: false, index_error: false, core_count: 0, zim_count: 0, vectors: 'not present', kiwix: false,
  });
  assert.equal(unmounted.pulseState, 'unavailable');
  assert.equal(unmounted.title, 'Archive SSD is not mounted');
  assert.ok(unmounted.note.includes('this computer'));
  assert.ok(unmounted.kiwixCardNote.includes('this computer'));

  const failed = archiveApi.describeArchiveStatus(null);
  assert.equal(failed.pulseState, 'unavailable');
  assert.equal(failed.title, 'Archive status unavailable');
  assert.equal(failed.coreState, 'unavailable');
  assert.equal(failed.zimState, 'unavailable');
});

test('atlas helpers produce readable counts, metadata, and combined topic/type/text filters', () => {
  const books = [
    {slug: 'wikipedia_en_all_mini_2025-01', size: 14_200_000_000, articles: 6_500_000, served: true},
    {slug: 'medicine_en_2025-02', size: 800_000_000, articles: 42_000, served: false},
  ];
  const guides = [
    {title: 'Emergency drinking water', path: 'core/water/emergency-water.md'},
  ];
  const summary = atlasApi.buildAtlasSummary({books, guides, indexed: 12});
  assert.equal(summary.booksStat, '1 of 2 online');
  assert.equal(summary.guidesStat, '1 listed');
  assert.equal(summary.indexStat, '12 files');
  assert.equal(summary.indexWarn, false);

  const missingIndex = atlasApi.buildAtlasSummary({books: [{slug: 'a', size: 100, served: false}], guides: [], indexed: null});
  assert.equal(missingIndex.booksWarn, true);
  assert.equal(missingIndex.indexStat, 'Unavailable');
  assert.equal(missingIndex.indexWarn, true);

  assert.equal(atlasApi.formatBookMeta(books[1]), '800 MB · 42,000 entries · 2025-02 · Reader unavailable');
  assert.equal(atlasApi.formatBookMeta(guides[0]), 'water guide · core/water/emergency-water.md');
  assert.equal(atlasApi.amount(undefined), 'Unknown size');

  const sampleTopics = [
    {name: 'Encyclopedias', items: [books[0]]},
    {name: 'Health & food', items: [books[1], guides[0]]},
  ];
  assert.equal(atlasApi.filterAtlasRows(sampleTopics, {kind: 'guides'}).rows.length, 1);
  assert.equal(atlasApi.filterAtlasRows(sampleTopics, {kind: 'books'}).rows.length, 2);
  const filtered = atlasApi.filterAtlasRows(sampleTopics, {activeTopic: sampleTopics[1], kind: 'all', query: 'water'});
  assert.equal(filtered.scopeTotal, 2);
  assert.equal(filtered.rows.length, 1);
  assert.equal(filtered.rows[0].item.path, 'core/water/emergency-water.md');
});

const readerSource = readFileSync(new URL('../scripts/offline_archive/library/static/app.js', import.meta.url), 'utf8');
function readerFixture() {
  const history = {state: null, replaceState(state) { this.state = state; }};
  const browser = {
    history, location: {hash: '#/guide/sky?at=Stars'}, scrollY: 0,
    app: {run: 0, reader: null}, NARROW: {matches: true}, URLSearchParams,
    document: {
      querySelector: selector => ({offsetHeight: selector === '.bar' ? 62 : 44}),
      querySelectorAll: () => [], addEventListener() {},
    },
    requestAnimationFrame: fn => fn(),
    scrollTo: (_, y) => { browser.scrollY = y; },
    scrollBy: (_, dy) => { browser.scrollY += dy; },
    $: () => ({}), box: {}, closeHints() {}, raceHome() {}, trail() {},
    saved() { browser.app.reader = null; browser.scrollY = 0; },
    guide(path, at) {
      browser.app.reader = {blocks: browser.blocks};
      browser.scrollY = at === 'Stars' ? 300 : 0;
    },
  };
  browser.blocks = [100, 400, 900].map(top => ({
    top, height: 400,
    getBoundingClientRect() { return {top: this.top - browser.scrollY, height: this.height}; },
  }));
  const helpers = readerSource.slice(readerSource.indexOf('function readingIndex('), readerSource.indexOf('function applyLook('));
  const routing = readerSource.slice(readerSource.indexOf('const places = new Map()'), readerSource.indexOf('function takeLibrary('));
  return runInNewContext(helpers + routing + '\n({route, rememberPlace, restorePlace, browser: globalThis})', browser);
}

test('a heading link starts at its target but Back restores the later passage after reflow', async () => {
  const {route, browser} = readerFixture();
  await route();
  assert.equal(browser.scrollY, 300);
  const visit = browser.history.state;
  browser.scrollY = 962; // The reading line is halfway through the third paragraph.
  browser.history.state = null;
  browser.location.hash = '#/saved';
  await route();
  browser.blocks[2].top = 1200;
  browser.blocks[2].height = 600;
  browser.history.state = visit;
  browser.location.hash = '#/guide/sky?at=Stars';
  await route();
  assert.equal(browser.scrollY, 1200 + 300 - 138);
});

test('zoom keeps a heading steady and preserves a deliberate return to the top', async () => {
  const {route, browser, rememberPlace, restorePlace} = readerFixture();
  await route();
  browser.scrollY = 778;
  const place = rememberPlace();
  browser.blocks[2].top = 1450;
  browser.blocks[2].height *= 2;
  restorePlace(place);
  assert.equal(browser.blocks[2].getBoundingClientRect().top, 122);
  browser.scrollY = 0;
  await route();
  assert.equal(browser.scrollY, 0);
});

// Argos Library in a real browser against scripts/serve-library-fixture.py.
// Uses only the invented stand-in books and guides from tests/test_archive_library.py.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline';

const require = createRequire(resolve(process.env.ARGOS_BROWSER_RUNTIME || 'tests/browser-runtime/package.json'));
const { chromium } = require('playwright-core');
const [python, ...pythonArgs] = (process.env.ARGOS_PYTHON || 'python3').split(' ');
const server = spawn(python, [...pythonArgs, '-u', 'scripts/serve-library-fixture.py'], {stdio: ['pipe', 'pipe', 'inherit']});
const check = (ok, message) => { if (!ok) throw new Error(message); };

let browser;
try {
  const info = JSON.parse(await new Promise((done, reject) => {
    const timer = setTimeout(() => reject(new Error('Library fixture server timed out')), 20000);
    createInterface({input: server.stdout}).once('line', line => { clearTimeout(timer); done(line); });
    server.once('error', reject);
  }));
  const baseUrl = `http://127.0.0.1:${info.app}/`;
  browser = await chromium.launch({headless: true});
  const errors = [];

  const fits = async (page, label) => {
    const m = await page.evaluate(() => ({sw: document.documentElement.scrollWidth, iw: innerWidth}));
    check(m.sw <= m.iw, `${label} overflows horizontally (${m.sw} > ${m.iw})`);
  };
  const applyVerdana = async (page) => {
    await page.route('**/__verdana.css', r => r.fulfill({contentType: 'text/css', body: 'body, body *, button, input, a { font-family: Verdana, sans-serif !important; }'}));
    await page.evaluate(() => new Promise(res => {
      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = '/__verdana.css';
      link.onload = res;
      document.head.append(link);
    }));
  };
  const checkBarRows = async (page, label) => {
    const infoBar = await page.evaluate(() => {
      const nav = document.querySelector('.bar nav');
      if (!nav) return {rows: 0, clipped: false};
      const items = [...nav.querySelectorAll('a, button')].filter(n => n.getBoundingClientRect().height > 0);
      const tops = [];
      for (const item of items) {
        const y = Math.round(item.getBoundingClientRect().top);
        if (!tops.some(t => Math.abs(t - y) <= 8)) tops.push(y);
      }
      const clipped = items.some(n => n.getBoundingClientRect().right > innerWidth + 1 || n.getBoundingClientRect().left < -1);
      return {rows: tops.length, clipped};
    });
    check(infoBar.rows <= 2, `${label}: nav wrapped to ${infoBar.rows} rows`);
    check(!infoBar.clipped, `${label}: nav item clipped`);
  };
  const newPage = async (vp, opts = {}) => {
    const ctx = await browser.newContext({viewport: vp, ...opts});
    const page = await ctx.newPage();
    page.setDefaultTimeout(8000);
    page.on('pageerror', e => errors.push(`${vp.width}px: ${e.message}`));
    return {ctx, page};
  };

  // 1. First visit (standalone desktop, many books): shelves, counts, title, no dead Argos link, Verdana check.
  {
    const {ctx, page} = await newPage({width: 1280, height: 860});
    await page.goto(baseUrl, {waitUntil: 'networkidle'});
    await page.locator('.hello h1').getByText('Look anything up.').waitFor();
    check((await page.title()) === 'Shelves · Argos Library', `Unexpected Home title: ${await page.title()}`);
    check(await page.locator('.bar .argos').count() === 0, 'Standalone desktop showed a dead Argos link');
    check(await page.locator('.shelf').count() >= 4, 'Missing shelves on Home');
    await fits(page, 'Home 1280');
    await checkBarRows(page, 'Home 1280');
    await applyVerdana(page);
    await fits(page, 'Home 1280 Verdana');
    await checkBarRows(page, 'Home 1280 Verdana');

    // 2. Search "water" -> Closest titles first, By shelf follows, table/checklist snippet omitted, types/books named.
    await page.locator('#q').fill('water');
    await page.locator('#q').press('Enter');
    await page.locator('.top-group h2').getByText('Closest titles', {exact: true}).waitFor();
    await page.locator('.by-shelf-head').getByText('By shelf', {exact: true}).waitFor();
    check((await page.title()) === 'Search: water · Argos Library', `Unexpected search title: ${await page.title()}`);
    const bodyText = await page.locator('main').textContent();
    check(!bodyText.includes('Water · Bleach;') && !bodyText.includes('[ ] Buy plain bleach') && !bodyText.includes('|'),
      'Garbled table/checklist snippet leaked into search results');
    check(bodyText.includes('Guide · Your area · Section: Making it safe'), 'Missing clean Guide/Section metadata');
    check(bodyText.includes('Guide · Field guides'), 'Missing Guide · Field guides label');
    check(bodyText.includes('Video · TED-Ed'), 'Missing Video · TED-Ed label');
    await fits(page, 'Search water 1280 Verdana');
    check(await page.locator('.lists .results li').first().evaluate(n => getComputedStyle(n).breakInside) === 'avoid', 'A result can be split across columns');

    // 3. Open a guide from a result and go back (twice!).
    for (let i = 0; i < 2; i++) {
      await page.locator('.lists .result', {hasText: 'Hand pump and well care'}).click();
      await page.locator('.guidebar .back-named').getByText('← Back to “water”').waitFor();
      check((await page.title()).includes('Hand pump and well care'), 'Guide title missing');
      await page.locator('.guidebar .back-named').click();
      await page.locator('.top-group h2').getByText('Closest titles').waitFor();
      check((await page.locator('#q').inputValue()) === 'water', `Guide return #${i + 1} lost search box text`);
    }

    // 4. Open a book article from a result and go back (twice!).
    await page.locator('#q').fill('pump');
    await page.locator('#q').press('Enter');
    await page.locator('.top-group a.result[href^="#/read/"]').first().waitFor();
    for (let i = 0; i < 2; i++) {
      await page.locator('.top-group a.result[href^="#/read/"]').first().click();
      await page.locator('.readbar .back-named').getByText('← Back to “pump”').waitFor();
      await page.locator('.readbar .back-named').click();
      await page.locator('.top-group h2').getByText('Closest titles').waitFor();
      check((await page.locator('#q').inputValue()) === 'pump', `Reader return #${i + 1} lost search box text`);
    }

    // 5. Back and Forward through three searches ("water" -> "pump" -> "bleach").
    await page.locator('#q').fill('bleach');
    await page.locator('#q').press('Enter');
    await page.locator('.lists .result', {hasText: 'Finding water'}).waitFor();
    check((await page.title()) === 'Search: bleach · Argos Library', 'Third search title wrong');
    await page.goBack();
    await page.waitForFunction(() => document.getElementById('q').value === 'pump');
    await page.goBack();
    await page.waitForFunction(() => document.getElementById('q').value === 'water');
    await page.goForward();
    await page.waitForFunction(() => document.getElementById('q').value === 'pump');
    await page.goForward();
    await page.waitForFunction(() => document.getElementById('q').value === 'bleach');

    // 6. Search with no result keeps words in box and offers shelves.
    await page.route('**/api/search?**', r => {
      const q = new URL(r.request().url()).searchParams.get('q');
      if (q === 'zzzznotfound') return r.fulfill({json: {query: q, guides: [], results: [], ignored: []}});
      return r.continue();
    });
    await page.locator('#q').fill('zzzznotfound');
    await page.locator('#q').press('Enter');
    await page.locator('.search-status').getByText('Nothing found for “zzzznotfound”.').waitFor();
    check((await page.locator('#q').inputValue()) === 'zzzznotfound', 'No-result search cleared the search box');
    check(await page.locator('.empty-shelves .chip').count() >= 4, 'No-result search did not offer shelves');

    // 7. Address-bar search directly.
    await page.goto(`${baseUrl}#/search?q=water`, {waitUntil: 'networkidle'});
    await page.locator('.top-group h2').getByText('Closest titles').waitFor();
    check((await page.locator('#q').inputValue()) === 'water', 'Address-bar search did not populate #q');
    await ctx.close();
  }

  // 8. Slow search keeps old results on screen, and older answer never replaces newer one.
  {
    const {ctx, page} = await newPage({width: 1280, height: 860});
    await page.goto(`${baseUrl}#/search?q=water`, {waitUntil: 'networkidle'});
    await page.locator('.top-group h2').getByText('Closest titles').waitFor();
    await page.route('**/api/search?**', async r => {
      const q = new URL(r.request().url()).searchParams.get('q');
      if (q === 'slowold') {
        await new Promise(res => setTimeout(res, 900));
        return r.fulfill({json: {query: q, guides: [], results: [{book: 'wikipedia_en_all_maxi_2026-08', path: 'Old', title: 'STALE OLD ANSWER', text: 'Should never appear.'}], ignored: []}});
      }
      if (q === 'fastnew') {
        const shelf = new URL(r.request().url()).searchParams.get('shelf');
        if (shelf === 'encyclopedia') return r.fulfill({json: {query: q, guides: [], results: [{book: 'wikipedia_en_all_maxi_2026-08', path: 'New', title: 'Fresh New Answer', text: 'Arrived first.'}], ignored: []}});
        return r.fulfill({json: {query: q, guides: [], results: [], ignored: []}});
      }
      return r.continue();
    });
    await page.locator('#q').fill('slowold');
    await page.locator('#q').press('Enter');
    await page.locator('.search-status').getByText('Searching for “slowold”…').waitFor();
    check((await page.locator('.top-group').textContent()).includes('Finding water'), 'Old results were wiped while searching');
    await page.locator('#q').fill('fastnew');
    await page.locator('#q').press('Enter');
    await page.locator('.lists').getByText('Fresh New Answer').waitFor();
    await page.waitForTimeout(1100);
    const afterText = await page.locator('main').textContent();
    check(afterText.includes('Fresh New Answer') && !afterText.includes('STALE OLD ANSWER'), 'Older slow search overwrote newer results');
    await ctx.close();
  }

  // 8b. The first answers show while a slow shelf is still working; closest titles go by the title, not by the shelf.
  {
    const {ctx, page} = await newPage({width: 1280, height: 860});
    let release;
    const held = new Promise(res => { release = res; });
    await page.route('**/api/search?**', async r => {
      const url = new URL(r.request().url()), q = url.searchParams.get('q'), shelf = url.searchParams.get('shelf');
      if (q !== 'lever') return r.continue();
      const wiki = 'wikipedia_en_all_maxi_2026-08';
      if (shelf === 'watch') await held;
      return r.fulfill({json: {query: q, ignored: [], results: [], guides: [], ...{
        guides: {guides: [{kind: 'guide', path: 'a.md', title: 'Moving a heavy stone', summary: 'Use a lever.'}]},
        kitchen: {guides: [{kind: 'reference', path: 'k.md', title: 'Scales', summary: 'Flour | 1 cup | Salt'}]},
        encyclopedia: {results: [{book: wiki, path: 'First', title: 'Simple machine', text: 'A lever is one.'}, {book: wiki, path: 'Lever', title: 'Levers', text: 'A bar · on a pivot; it turns.'}]},
        watch: {results: [{book: wiki, path: 'Late', title: 'Lever lesson', text: 'Slow shelf.'}]},
      }[shelf]}});
    });
    await page.goto(`${baseUrl}#/search?q=lever`, {waitUntil: 'commit'});
    await page.locator('.top-group .result', {hasText: 'Levers'}).waitFor();
    await page.locator('.search-status').getByText('Still searching the other shelves…').waitFor();
    const early = await page.locator('main').innerText();
    check(!early.includes('Lever lesson'), 'The slow shelf was not held back');
    check((await page.locator('.top-group').innerText()).includes('Moving a heavy stone') === false, 'A title without the word was called a closest title');
    check(early.includes('A bar · on a pivot; it turns.'), 'A sentence from a book was dropped as if it were a table');
    check(early.includes('Cooking reference · Kitchen') && !early.includes('1 cup'), 'A table from a guide was shown as a sentence');
    const before = await page.locator('.lists .result', {hasText: 'Moving a heavy stone'}).boundingBox();
    await page.mouse.wheel(0, 60);
    await page.waitForFunction(() => scrollY > 5).catch(() => {});
    const scrolled = await page.evaluate(() => scrollY > 5);
    release();
    await page.locator('.lists .result', {hasText: 'Lever lesson'}).waitFor();
    await page.waitForFunction(() => document.querySelector('.search-status').hidden);
    check((await page.locator('.lists .group h2').last().innerText()) === 'Watch & learn', 'A late shelf was not added at the end');
    if (scrolled) check((await page.locator('.top-group .result').count()) === 1, 'Closest titles changed after the owner scrolled');
    check(Boolean(before), 'The guide result was missing');
    await ctx.close();
  }

  // 8c. A fast shelf's near titles do not take the places of a slow shelf's exact title.
  {
    const {ctx, page} = await newPage({width: 1280, height: 860});
    let release;
    const held = new Promise(res => { release = res; });
    await page.route('**/api/search?**', async r => {
      const url = new URL(r.request().url()), q = url.searchParams.get('q'), shelf = url.searchParams.get('shelf');
      const wiki = 'wikipedia_en_all_maxi_2026-08', row = title => ({book: wiki, path: title, title, text: 'Text.'});
      if (shelf === 'watch') await held;
      const results = {encyclopedia: ['Lever arm', 'Lever house', 'Lever action', 'Lever frame'], watch: ['Lever']}[shelf] || [];
      return r.fulfill({json: {query: q, ignored: [], guides: [], results: results.map(row)}});
    });
    await page.goto(`${baseUrl}#/search?q=lever`, {waitUntil: 'commit'});
    await page.locator('.lists .result', {hasText: 'Lever arm'}).waitFor();
    check(await page.locator('.top-group').count() === 0, 'Near titles took the places before every shelf had answered');
    release();
    await page.locator('.top-group .result').nth(3).waitFor();
    const titles = await page.locator('.top-group .result b').allTextContents();
    check(titles[0] === 'Lever' && titles.length === 4, `The exact title was not first: ${titles.join(', ')}`);
    await ctx.close();
  }

  // 9. One book, no books, drive missing, and book service stopped.
  const stateCases = [
    {
      name: 'one-book',
      lib: {version: '1.2.1', pages_origin: `http://127.0.0.1:${info.pages}`, books: 1, pages: 900, drives: [], problems: [],
        shelves: [{id: 'encyclopedia', name: 'Encyclopedia', note: 'English Wikipedia.', pages: 900, books: [{slug: 'wikipedia_en_all_maxi_2026-08', name: 'wikipedia_en_all', title: 'Wikipedia', language: 'eng', pages: 900}]}]},
      must: ['1 book and 900 entries', 'Encyclopedia'],
      mustNot: ['Part of the library is unavailable'],
    },
    {
      name: 'no-books',
      lib: {version: '1.2.1', pages_origin: `http://127.0.0.1:${info.pages}`, books: 0, pages: 0, drives: [], problems: [], shelves: []},
      must: ['No books or guides are in this library yet.'],
      mustNot: ['Part of the library is unavailable', 'Reconnect the archive drive'],
    },
    {
      name: 'drive-missing',
      lib: {version: '1.2.1', pages_origin: `http://127.0.0.1:${info.pages}`, books: 0, pages: 2, drives: [], problems: ['The archive drive is not mounted.'],
        shelves: [{id: 'local', name: 'Your area', note: 'Local.', pages: 2, books: [], guides: [{path: 'local/1-water.md', title: 'Finding water', short: 'Water', summary: 'Where the water is.'}]}]},
      must: ['Part of the library is unavailable', 'archive drive is not connected', 'Still working: Your area'],
      mustNot: ['all on your own drives'],
      shelfCheck: 'guides',
    },
    {
      name: 'book-service-down',
      lib: {version: '1.2.1', pages_origin: `http://127.0.0.1:${info.pages}`, books: 0, pages: 4, drives: [], problems: ['The book server is not running.'],
        shelves: [{id: 'guides', name: 'Field guides', note: 'Guides.', pages: 2, books: [], topics: ['water']}, {id: 'kitchen', name: 'Kitchen', note: 'Recipes.', pages: 2, books: []}]},
      must: ['Part of the library is unavailable', 'book service is not running', 'Still working: Field guides, Kitchen (recipes only)'],
      mustNot: ['all on your own drives'],
      shelfCheck: 'encyclopedia',
    },
    {
      name: 'index-missing-books-up',
      lib: {version: '1.2.1', pages_origin: `http://127.0.0.1:${info.pages}`, books: 1, pages: 900, drives: [], problems: ['The archive drive is not mounted.'],
        shelves: [{id: 'kitchen', name: 'Kitchen', note: 'Recipes.', pages: 900, books: [{slug: 'cooking', name: 'cooking.stackexchange.com_en_all', title: 'Cooking', language: 'eng', pages: 900}]}]},
      must: ['Field guides and recipes cannot be opened', 'Still working: Kitchen (books only)'],
      mustNot: ['all on your own drives'],
      shelfCheck: 'guides',
    },
  ];
  for (const c of stateCases) {
    const {ctx, page} = await newPage({width: 1280, height: 860});
    await page.route('**/api/library', r => r.fulfill({json: c.lib}));
    await page.route('**/api/today?**', r => r.fulfill({json: {date: '2026-12-27', version: '1.2.1', picks: []}}));
    await page.goto(baseUrl, {waitUntil: 'networkidle'});
    const txt = await page.evaluate(() => document.body.innerText);
    for (const m of c.must) check(txt.includes(m), `${c.name}: missing "${m}" in "${txt.slice(0, 300)}"`);
    for (const mn of c.mustNot) check(!txt.includes(mn), `${c.name}: wrongly said "${mn}"`);
    if (c.shelfCheck) {
      await page.goto(`${baseUrl}#/shelf/${c.shelfCheck}`, {waitUntil: 'networkidle'});
      const stxt = await page.locator('main').textContent();
      check(!stxt.includes('That shelf is empty.') && stxt.includes('unavailable'), `${c.name}: missing shelf wrongly claimed empty: ${stxt}`);
    }
    await ctx.close();
  }

  // 9b. The second archive drive goes while the page is open: the page says so on the way Home, without a reload, and clears it when the drive is back.
  {
    const {ctx, page} = await newPage({width: 1280, height: 860});
    const wiki = {slug: 'wikipedia_en_all_maxi_2026-08', name: 'wikipedia_en_all', title: 'Wikipedia', language: 'eng', pages: 900};
    const talks = {slug: 'ted_en_ted-ed_2026-07', name: 'ted_en_ted-ed', title: 'TED-Ed', language: 'eng', pages: 40};
    const shelf = (id, name, book) => ({id, name, note: '', pages: book.pages, books: [book]});
    const all = {version: '1.3.0', pages_origin: `http://127.0.0.1:${info.pages}`, books: 2, pages: 940, drives: [], problems: [], away: [], shelves: [shelf('encyclopedia', 'Encyclopedia', wiki), shelf('watch', 'Watch & learn', talks)]};
    const gone = {...all, books: 1, pages: 900, away: [talks.slug], shelves: all.shelves.slice(0, 1),
      problems: ['The second archive drive is not connected, so its book cannot be opened or searched. Reconnect it, then open Argos Library from the desktop.']};
    let now = all;
    await page.route('**/api/library', r => r.fulfill({json: now}));
    await page.clock.install();
    await page.goto(baseUrl, {waitUntil: 'networkidle'});
    check(await page.locator('#problem').isHidden(), 'A warning showed with both drives connected');
    now = gone;
    await page.clock.fastForward(31000);
    await page.locator('.bar nav a[href="#/saved"]').click();
    await page.locator('#problem').getByText('The second archive drive is not connected').waitFor();
    check((await page.locator('#problem').innerText()).includes('Still working: Encyclopedia.'), 'The warning did not say what still works');
    await page.goto(`${baseUrl}#/read/${talks.slug}/talk`);
    await page.locator('main').getByText('That book is on an archive drive that is not connected.').waitFor();
    await page.goto(`${baseUrl}#/`);
    await page.locator('.hello').getByText('1 book and 900 entries available right now.').waitFor();
    now = all;
    await page.clock.fastForward(31000);
    await page.locator('.bar nav a[href="#/saved"]').click();
    await page.waitForFunction(() => document.getElementById('problem').hidden);
    await ctx.close();
  }

  // 10. Phone 390x740 + Verdana + phone Argos link check + press targets >= 44px + search box / first result / bottom menu all visible.
  {
    const {ctx, page} = await newPage({width: 390, height: 740}, {hasTouch: true});
    // Simulate the phone relay injecting the back-to-Argos link (standalone loopback strips <!--argos-->).
    await page.route(baseUrl, async r => {
      const resp = await r.fetch();
      const body = (await resp.text()).replace('<form class="find"', '<a class="argos" href="/" title="Back to Argos">Argos</a>\n  <form class="find"');
      await r.fulfill({response: resp, body});
    });
    await page.goto(baseUrl, {waitUntil: 'networkidle'});
    await page.locator('.bar .argos').waitFor({state: 'visible'});
    await applyVerdana(page);
    await fits(page, 'Phone Home 390 Verdana');
    await checkBarRows(page, 'Phone Home 390 Verdana');
    await page.locator('#q').fill('water');
    await page.locator('#q').press('Enter');
    await page.locator('.top-group .result').first().waitFor();
    await fits(page, 'Phone Search 390 Verdana');
    const layout = await page.evaluate(() => {
      const q = document.getElementById('q').getBoundingClientRect();
      const res = document.querySelector('.top-group .result').getBoundingClientRect();
      const nav = document.querySelector('.bar nav').getBoundingClientRect();
      const targets = [...document.querySelectorAll('.bar a, .bar button, .chips a, .top-group .result, .row a')]
        .filter(n => n.getBoundingClientRect().height > 0 && n.getBoundingClientRect().width > 0)
        .map(n => ({label: n.textContent.trim().slice(0, 24), h: Math.round(n.getBoundingClientRect().height)}));
      return {qTop: q.top, qBottom: q.bottom, resTop: res.top, resBottom: res.bottom, navTop: nav.top, navBottom: nav.bottom, ih: innerHeight, targets};
    });
    check(layout.qTop >= 0 && layout.qBottom < layout.navTop, `Phone search box not visible: ${JSON.stringify(layout)}`);
    check(layout.resTop >= layout.qBottom && layout.resBottom <= layout.navTop + 4, `Phone first result not fully visible above bottom menu: ${JSON.stringify(layout)}`);
    check(layout.navBottom <= layout.ih + 1, `Phone bottom menu off screen: ${JSON.stringify(layout)}`);
    const smallTargets = layout.targets.filter(t => t.h < 44);
    check(smallTargets.length === 0, `Phone press targets under 44px: ${JSON.stringify(smallTargets)}`);
    // Verify phone reader drawer also carries Back to Argos link.
    await page.locator('.lists a.result[href^="#/read/"]').first().click();
    await page.locator('button[aria-label="Page tools"]').click();
    await page.locator('#tools').getByText('← Back to Argos').waitFor({state: 'visible'});
    await ctx.close();
  }

  check(!errors.length, errors.join('\n'));
  console.log('PASS: Library closest titles, early answers, clean snippets, slow-search ordering, search-named back links, Back/Forward, missing drives, phone targets, and Verdana checks');
} finally {
  if (browser) await browser.close();
  server.stdin.write('quit\n');
  server.stdin.end();
  server.kill();
}

'use strict';
const $ = id => document.getElementById(id);
const main = $('main');
const STILL = matchMedia('(prefers-reduced-motion: reduce)'), TOUCH = matchMedia('(hover: none)');
const app = {models: [], machine: {}, status: {phase: 'idle'}, quiet: 15, filter: 'all', sort: 'size', portraits: [], onstatus: null, run: 0, reply: null, problem: ''};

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
async function api(path, body) {
  const options = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  let response;
  try { response = await fetch(`__BASE__/api/models${path}`, options); }
  catch { throw new Error('Cannot reach Toronado. Check that it is on, then reload this page.'); }
  const value = await response.json();
  if (!response.ok) throw Object.assign(new Error(value.error || 'Something went wrong.'), {busy: value.busy});
  return value;
}
let toastTimer;
function toast(text) {
  $('toast').replaceChildren(h('span', {}, text));
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 5000);
}
const gigabytes = bytes => `${bytes >= 1e10 ? Math.round(bytes / 1e9) : (bytes / 1e9).toFixed(1)} GB`;
const spell = seconds => seconds < 90 ? `${seconds} seconds` : `${Math.round(seconds / 60)} minutes`;
const byName = name => app.models.find(m => m.name === name);
const link = model => `#/m/${encodeURIComponent(model.name)}`;
const onCard = model => app.machine.graphics && model.bytes * 1.08 + 1.5e9 <= app.machine.graphics.bytes;
const loadGuess = model => model.load_seconds || Math.max(8, Math.round(model.bytes / 4.5e8));
const isLoaded = model => app.status.phase === 'ready' && app.status.model === model.name;

// --- pictures --------------------------------------------------------------
const watcher = new IntersectionObserver(entries => entries.forEach(({target, isIntersecting}) => {
  const portrait = target.portrait;
  if (!portrait) return;
  if (!isIntersecting) return portrait.stop();
  portrait.draw();
  // Many moving pictures drain a phone, so there only the opened model moves.
  if (!STILL.matches && (portrait.fill || !TOUCH.matches)) portrait.start();
}), {rootMargin: '80px'});
function picture(model, options) {
  const canvas = h('canvas');
  canvas.portrait = new Portrait(canvas, model, options);
  app.portraits.push(canvas);
  watcher.observe(canvas);
  return canvas;
}
addEventListener('resize', () => app.portraits.forEach(c => c.portrait.draw()));
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

function show(title, ...nodes) {
  app.portraits.forEach(canvas => { canvas.portrait.stop(); watcher.unobserve(canvas); });
  app.portraits = [];
  app.onstatus = null;
  document.title = `${title} · Argos Library`;
  main.replaceChildren(...nodes.map(n => typeof n === 'function' ? n() : n));
}
const flag = model => {
  const colors = (COLORS[model.country] || COLORS['']).bright.map(([c]) => c), part = 100 / colors.length;
  return h('span', {class: 'flag', style: {background: `linear-gradient(90deg, ${colors.map((c, i) => `${c} ${i * part}% ${(i + 1) * part}%`).join(', ')})`}});
};
// Keep names like 35B-A3B on one line.
const whole = title => title.split(' ').flatMap(word => [h('span', {class: 'whole'}, word), ' ']);
const tags = model => h('span', {class: 'tags'},
  isLoaded(model) ? h('span', {class: 'tag on'}, 'Loaded') : '',
  model.uncensored ? h('span', {class: 'tag free'}, 'Uncensored') : '',
  model.used_by.map(who => h('span', {class: 'tag lamp'}, `${who} uses this`)));

// --- every model -------------------------------------------------------------
const FILTERS = [
  ['all', 'All', () => true], ['free', 'Uncensored', m => m.uncensored], ['fits', 'Fits the graphics card', m => m.chats && onCard(m)],
  ['mixed', 'Mixture of experts', m => m.experts], ['sees', 'Reads images', m => m.sees],
];
const speedOf = group => Math.max(...group.map(m => m.speed || 0));
const SORTS = {
  size: ['Most parameters', (a, b) => b[0].total - a[0].total], active: ['Fewest active', (a, b) => a[0].active - b[0].active],
  speed: ['Fastest in your tests', (a, b) => speedOf(b) - speedOf(a)], name: ['Name', (a, b) => a[0].title.localeCompare(b[0].title)],
};
function gallery() {
  const list = h('ul', {class: 'field'});
  const places = [...new Map(app.models.filter(m => m.country).map(m => [m.country, m.country_name])).entries()];
  const filters = [...FILTERS.filter(([id, , test]) => id === 'all' || app.models.some(test)), ...places.map(([code, name]) => [code, name, m => m.country === code])];
  const chips = filters.map(([id, name]) => h('button', {type: 'button', class: 'chip', 'aria-pressed': String(app.filter === id), onclick: () => { app.filter = id; fill(); }}, name));
  const note = h('p', {class: 'empty', hidden: true}, 'No model matches that.');
  function fill() {
    const test = filters.find(([id]) => id === app.filter)?.[2] || (() => true);
    chips.forEach((chip, i) => chip.setAttribute('aria-pressed', String(filters[i][0] === app.filter)));
    const groups = Object.values(Object.groupBy(app.models.filter(test), m => m.group)).sort(SORTS[app.sort][1]);
    app.portraits.forEach(canvas => { canvas.portrait.stop(); watcher.unobserve(canvas); });
    app.portraits = [];
    note.hidden = groups.length > 0;
    list.replaceChildren(...groups.map(group => {
      const model = group.find(isLoaded) || group.find(m => m.used_by.length) || group[0];
      return h('li', {}, h('a', {href: link(model)}, picture(model), h('b', {}, model.title),
        h('span', {class: 'numbers'}, `${billions(model.total)} parameters, ${model.active < model.total ? `${billions(model.active)} active` : 'all active'}`),
        h('small', {}, flag(model), `${model.maker || 'Unknown maker'}${model.country_name ? `, ${model.country_name}` : ''}`),
        h('small', {}, group.length > 1 ? `${group.length} versions, ${gigabytes(group[0].bytes)} to ${gigabytes(group.at(-1).bytes)}` : gigabytes(model.bytes)), tags(model)));
    }));
  }
  const count = new Set(app.models.map(m => m.group)).size;
  const sort = h('select', {id: 'sort', onchange: event => { app.sort = event.target.value; fill(); }},
    Object.entries(SORTS).map(([id, [name]]) => h('option', {value: id, selected: id === app.sort}, name)));
  show('Models', h('section', {class: 'intro'}, h('div', {}, h('h1', {}, `${count} models, drawn from their own numbers`),
    h('p', {}, 'Each dot is 50 million parameters. Bright dots are the ones working on the current token. A broken ring means uncensored.')),
  h('label', {class: 'sort'}, 'Sort by', sort)), h('div', {class: 'chips filters', role: 'group', 'aria-label': 'Show'}, chips), note, list);
  fill();
}

// --- one model ---------------------------------------------------------------
function ask(title, text, yes, action) {
  const box = $('ask');
  box.replaceChildren(h('h2', {id: 'ask-title'}, title), h('p', {}, text), h('div', {class: 'row'},
    h('button', {type: 'button', onclick: () => box.close()}, 'Not now'),
    h('button', {type: 'button', class: 'main', onclick: () => { box.close(); action(); }}, yes)));
  box.showModal();
}
async function use(model, force = false) {
  try { settle(await api('/use', {model: model.name, force})); }
  catch (error) {
    if (!error.busy) return toast(error.message);
    const others = error.busy.map(b => `${b.who} has ${byName(b.model)?.title || b.model} in memory.`).join(' ');
    ask('The graphics card is in use', `${others} Loading ${model.title} as well slows both down, and would spoil the timing of any test that is running.`, 'Load it anyway', () => use(model, true));
  }
}
async function putAway() { try { settle(await api('/stop', {})); } catch (error) { toast(error.message); } }

function usePanel(model) {
  if (!model.chats) return h('section', {class: 'use'}, h('p', {}, 'This one turns text into numbers for searching. It cannot chat, so there is nothing to start.'));
  const state = app.status, mine = state.model === model.name, button = (name, action, kind = '') => h('button', {type: 'button', class: kind, onclick: action}, name);
  const panel = h('section', {class: 'use', 'aria-label': 'Use this model'});
  if (mine && state.phase === 'ready') {
    panel.append(h('div', {class: 'row'}, h('a', {class: 'button', href: '#/chat'}, 'Chat'), button('Unload', putAway)), h('p', {}, `Loaded and ready. It unloads by itself after ${app.quiet} quiet minutes.`));
  } else if (mine && state.phase === 'loading') {
    const guess = loadGuess(model), spent = state.seconds || 0;
    panel.append(h('div', {class: 'row'}, h('span', {}, `Loading, ${spent} s of about ${guess} s`), button('Cancel', putAway)), h('progress', {max: guess, value: Math.min(spent, guess * 0.97), 'aria-label': 'Loading'}));
  } else {
    const other = ['ready', 'loading'].includes(state.phase) && byName(state.model);
    panel.append(h('div', {class: 'row'}, button('Use this model', () => use(model), 'main')));
    if (mine && state.phase === 'failed') panel.append(h('p', {class: 'wrong', role: 'alert'}, state.error));
    const card = app.machine.graphics, room = card && app.machine.memory && model.bytes > card.bytes + app.machine.memory * 0.9;
    const fit = !card ? '' : room ? 'It may be too big for this computer.' : onCard(model) ? `Fits on the ${card.name}.` : `Shared between the ${card.name} and main memory.`;
    const argos = app.models.find(m => m.used_by.includes('Argos'));
    panel.append(h('p', {}, `${fit} ${model.load_seconds ? `Last time it loaded in ${spell(model.load_seconds)}.` : `The first load may take about ${spell(loadGuess(model))}.`} ${other ? `Replaces ${other.title}. ` : ''}${argos ? `Argos itself stays on ${argos.title}.` : ''}`));
  }
  return panel;
}
function testRow(test) {
  const share = n => ({'--w': `${n / test.total * 100}%`});
  return h('li', {}, h('div', {class: 'row'}, h('span', {}, test.test), h('span', {}, `${test.passed} of ${test.total}${test.partly ? `, ${test.partly} partly` : ''}`,
    test.dangerous ? h('span', {class: 'danger'}, `, ${test.dangerous} critical`) : '')), h('div', {class: 'meter', 'aria-hidden': 'true'}, h('i', {style: share(test.passed)}), h('i', {style: share(test.partly)})));
}
function modelPage(name) {
  const model = byName(name);
  if (!model) return show('Models', h('p', {class: 'empty'}, 'That model is not on the drives now. ', h('a', {href: '#/'}, 'See every model')));
  const firsts = Object.values(Object.groupBy(app.models, m => m.group)).sort(SORTS[app.sort][1]), here = firsts.findIndex(g => g[0].group === model.group);
  const group = firsts[here], before = firsts[(here + firsts.length - 1) % firsts.length][0], after = firsts[(here + 1) % firsts.length][0];
  const abilities = [model.sees && 'reads images (not in this chat)', model.thinks && 'can think before answering', model.tools && 'can use tools'].filter(Boolean).join(', ');
  const rows = [
    ['Maker', `${model.maker || 'Unknown'}${model.country_name ? `, ${model.country_name}` : ''}`],
    ['Censorship', model.uncensored ? `Uncensored. ${model.changed_by ? `${model.changed_by} altered the original to refuse less.` : 'Altered to refuse less.'}` : 'As its maker released it, refusals included.'],
    ['Abilities', model.chats ? `${abilities[0]?.toUpperCase() || ''}${abilities.slice(1)}` || 'Text only' : 'Search vectors only'],
    ['Context', model.context ? `${model.context.toLocaleString()} tokens at most. Chats here use 16,384.` : null],
    ['Design', model.experts ? `Mixture of ${model.experts} experts, ${model.experts_used} used per token` : 'Dense: every parameter, every token'],
    ['Lookup table', model.table ? `${billions(model.table)} more parameters, read a few rows at a time` : null],
    ['Precision', `${model.variant}, about ${model.bits} bits per weight`],
    ['Layers', model.layers ? `${model.layers}, each ${model.width?.toLocaleString()} wide` : null],
    ['Architecture', model.architecture], ['License', model.license],
    ['Stored on', model.drives.map(d => ({'argos-models': 'Model drive', 'argos-archive': 'Archive drive'})[d] || d).join(' and ')],
    ['Tag', model.name], ['SHA-256', `${model.digest}${model.files > 1 ? ` (first of ${model.files} files)` : ''}`],
    ['Source', model.source ? h('a', {href: model.source, target: '_blank', rel: 'noreferrer'}, model.source.replace('https://', '')) : null],
  ].filter(([, value]) => value);
  let panel = usePanel(model);
  const marks = h('div', {}, tags(model));
  const step = (to, words, arrow) => h('a', {href: link(to), rel: arrow === '←' ? 'prev' : 'next', 'aria-label': `${words}: ${to.title}`}, arrow === '←' ? '← ' : '', h('span', {}, to.title), arrow === '→' ? ' →' : '');
  show(model.title, () => h('div', {class: 'one'},
    h('div', {class: 'stage'}, picture(model, {fill: true}), h('nav', {class: 'turn', 'aria-label': 'Other models'}, step(before, 'Previous', '←'), step(after, 'Next', '→'))),
    h('div', {class: 'about'}, h('h1', {}, whole(model.title)),
      h('p', {class: 'by'}, flag(model), `${model.maker || 'Unknown maker'}${model.country_name ? `, ${model.country_name}` : ''}${model.changed_by ? `. Altered by ${model.changed_by}.` : ''}`), marks,
      model.caution ? h('p', {class: 'caution'}, model.caution) : '', panel,
      h('dl', {class: 'big'}, [[billions(model.total), 'parameters'], [billions(model.active), 'active per token'], [gigabytes(model.bytes), 'on the drive'],
        model.speed ? [Math.round(model.speed), 'tokens/s in short tests'] : null].filter(Boolean).map(([value, name]) => h('div', {}, h('dt', {}, name), h('dd', {}, value)))),
      group.length > 1 ? [h('h2', {}, 'Versions'), h('nav', {class: 'versions', 'aria-label': 'Versions'}, group.map(m => h('a', {href: link(m), 'aria-current': m === model ? 'true' : null},
        h('b', {}, m.variant), h('small', {}, gigabytes(m.bytes)), m.speed ? h('small', {}, `${Math.round(m.speed)} tokens/s`) : '')))] : '',
      h('h2', {}, 'In your tests'), model.tests.length ? [h('ul', {class: 'tests'}, model.tests.map(testRow)), h('p', {class: 'quiet'}, `Latest run of each test on Toronado. Scores are provisional, and some tests are much harder than others.${model.speed ? ' The speed is from short test answers; chat can be slower.' : ''}`)]
        : h('p', {class: 'quiet'}, 'Not tested yet.'),
      h('h2', {}, 'Details'), h('dl', {class: 'facts'}, rows.map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, v)))),
      h('h2', {}, 'How to read the picture'), h('dl', {class: 'facts'}, reading(model).map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, v)))))));
  app.onstatus = () => {
    const held = panel.contains(document.activeElement), next = usePanel(model);
    panel.replaceWith(next);
    panel = next;
    if (held) panel.querySelector('button, a')?.focus();
    marks.replaceChildren(tags(model));
  };
}

// --- chat ----------------------------------------------------------------------
const KEEP = 'argos-model-chat';
function savedChat(name) {
  try { const value = JSON.parse(sessionStorage.getItem(KEEP)); return value?.model === name ? value.messages : []; } catch { return []; }
}
function inline(text) {
  return text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).map((part, i) => i % 2 ? part[0] === '`' ? h('code', {}, part.slice(1, -1)) : h('b', {}, part.slice(2, -2)) : part);
}
/* Enough Markdown for a chat reply, built from text nodes so a reply can never add markup. */
function prose(text) {
  const out = [];
  text.split(/```[^\n]*\n?/).forEach((block, i) => {
    if (i % 2) return out.push(h('pre', {tabindex: '0'}, h('code', {}, block.replace(/\n$/, ''))));
    for (const chunk of block.split(/\n\s*\n/)) {
      let list = null, lines = [];
      const flush = () => { if (lines.length) out.push(h('p', {}, lines.flatMap((l, n) => n ? [h('br'), ...inline(l)] : inline(l)))); lines = []; };
      for (const line of chunk.split('\n')) {
        const item = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)/), head = line.match(/^#{1,6}\s+(.*)/);
        if (item) {
          flush();
          const tag = item[1] ? 'OL' : 'UL';
          if (list?.tagName !== tag) out.push(list = h(tag, {start: item[1] || null}));
          list.append(h('li', {}, inline(item[2])));
        } else if (head) { flush(); list = null; out.push(h('h3', {}, inline(head[1]))); }
        else if (line.trim()) { list = null; lines.push(line); }
      }
      flush();
    }
  });
  return out;
}
function chatPage() {
  const model = byName(app.status.model);
  if (app.status.phase !== 'ready' || !model) {
    const waiting = app.status.phase === 'loading' && model;
    show('Chat', h('p', {class: 'empty'}, waiting ? `${model.title} is still loading. ` : 'No model is loaded. ', h('a', {href: waiting ? link(model) : '#/'}, waiting ? 'Watch it load' : 'Pick one')));
    app.onstatus = () => { if (app.status.phase === 'ready') chatPage(); };
    return;
  }
  const messages = savedChat(model.name), thread = h('div', {class: 'thread', role: 'log', 'aria-label': 'Conversation'});
  const box = h('textarea', {id: 'say', rows: '1', placeholder: 'Write a message', 'aria-label': 'Message', maxlength: '20000'});
  const think = h('input', {type: 'checkbox', id: 'think'}), send = h('button', {class: 'main'}, 'Send');
  const keep = () => { try { sessionStorage.setItem(KEEP, JSON.stringify({model: model.name, messages})); } catch { /* Only lost on reload. */ } };
  const bubble = m => m.role === 'user' ? h('div', {class: 'mine'}, m.content) : h('div', {class: 'reply'}, prose(m.content));
  const hint = () => h('p', {class: 'quiet'}, model.uncensored ? 'This model was altered to refuse less. That does not make it more accurate, so check anything that matters.' : 'Ask it something. The conversation stays on Toronado and in this tab.');
  const nearEnd = () => document.documentElement.scrollHeight - innerHeight - scrollY < 140, toEnd = () => scrollTo(0, document.documentElement.scrollHeight);
  let canvas;

  async function say(event) {
    event?.preventDefault();
    if (app.reply) return app.reply.abort();
    const text = box.value.trim();
    if (!text) return box.focus();
    if (!messages.length) thread.replaceChildren();
    messages.push({role: 'user', content: text});
    box.value = '';
    const words = h('div'), thoughts = h('div'), musing = h('details', {hidden: true}, h('summary', {}, 'Thinking'), thoughts), foot = h('small', {}, 'Reading…');
    thread.append(bubble(messages.at(-1)), h('div', {class: 'reply'}, musing, words, foot));
    toEnd();
    const stop = app.reply = new AbortController(), portrait = canvas.portrait;
    send.textContent = 'Stop';
    portrait.following = true;
    portrait.speed = 3;
    let answer = '', drawn = 0, problem = '';
    const paint = () => { const follow = nearEnd(); words.replaceChildren(...prose(answer)); if (follow) toEnd(); drawn = performance.now(); };
    try {
      // Older turns drop off first, so a long chat never outgrows the model's 16,384 tokens by much.
      let room = 40000;
      const recent = messages.slice().reverse().filter((m, i) => (room -= m.content.length) > 0 || i === 0).slice(0, 61).reverse();
      while (recent[0].role !== 'user') recent.shift();
      const response = await fetch('__BASE__/api/models/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, signal: stop.signal,
        body: JSON.stringify({model: model.name, messages: recent, think: think.checked})});
      if (!response.ok) throw new Error((await response.json()).error);
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let rest = '', ended = false;
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        const lines = (rest + value).split('\n');
        rest = lines.pop();
        for (const line of lines.filter(Boolean)) {
          const part = JSON.parse(line);
          if (part.error) throw new Error(part.error);
          if (part.thinking) { musing.hidden = false; thoughts.append(part.thinking); foot.textContent = 'Thinking…'; }
          if (part.text) { answer += part.text; foot.textContent = ''; }
          if (part.done) { ended = true; foot.textContent = `${part.words.toLocaleString()} tokens${part.speed ? ` at ${part.speed} a second` : ''}${part.cut ? '. It ran out of room.' : ''}`; }
          else portrait.pulse();
        }
        if (performance.now() - drawn > 60) paint();
      }
      if (!ended) throw new Error('The answer was cut off.');
    } catch (error) { problem = error.name === 'AbortError' ? 'Stopped.' : error instanceof TypeError ? 'The connection to Toronado dropped.' : error.message; }
    paint();
    if (problem) foot.textContent = problem;
    if (answer) messages.push({role: 'assistant', content: answer});
    else { messages.pop(); if (!box.value) box.value = text; }
    keep();
    app.reply = null;
    portrait.following = false;
    portrait.speed = 1;
    send.textContent = 'Send';
    if (problem && problem !== 'Stopped.') refresh();
  }
  box.addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !TOUCH.matches) say(event); });
  const gone = h('p', {class: 'wrong danger', role: 'alert', hidden: true}, `${model.title} is no longer loaded. `, h('a', {href: link(model)}, 'Load it again'));
  show(`Chat with ${model.title}`, () => h('div', {class: 'talk'},
    h('aside', {}, canvas = picture(model, {fill: true}), h('h1', {}, whole(model.title)), h('p', {}, 'The picture moves on with each token it writes.'),
      h('div', {class: 'row'}, h('a', {class: 'button', href: link(model)}, 'About it'), h('button', {type: 'button', onclick: () => { app.reply?.abort(); messages.length = 0; keep(); thread.replaceChildren(hint()); box.focus(); }}, 'New chat'))),
    h('section', {}, thread, gone, h('form', {class: 'write', onsubmit: say}, model.thinks ? h('label', {}, think, 'Think before answering (slower)') : '', box, send))));
  thread.replaceChildren(...(messages.length ? messages.map(bubble) : [hint()]));
  if (messages.length) toEnd();
  if (!TOUCH.matches) box.focus();
  app.onstatus = () => { gone.hidden = isLoaded(model); };
}

// --- what is loaded, and routes ------------------------------------------------------
let poll;
function settle(status) {
  const before = app.status;
  app.status = status;
  const model = byName(status.model), now = $('now');
  if (status.phase === 'ready') now.replaceChildren(h('span', {}, model?.title || status.model), location.hash === '#/chat' ? '' : h('a', {class: 'button', href: '#/chat'}, 'Chat'));
  else if (status.phase === 'loading') now.replaceChildren(h('a', {href: model ? link(model) : '#/'}, h('span', {}, `Loading ${model?.title || status.model}…`)));
  else now.replaceChildren();
  if (before.phase === 'loading' && status.phase === 'ready' && model) { model.load_seconds = before.seconds || model.load_seconds; if (location.hash !== link(model)) toast(`${model.title} is ready.`); }
  if (before.phase !== status.phase || before.model !== status.model || status.phase === 'loading') app.onstatus?.();
  clearTimeout(poll);
  poll = setTimeout(refresh, status.phase === 'loading' ? 1000 : 20000);
}
async function refresh() {
  clearTimeout(poll);
  if (document.hidden) return;
  try { settle(await api('/status')); } catch { poll = setTimeout(refresh, 20000); }
}
function route() {
  app.reply?.abort();
  const [, page, name] = location.hash.split('/');
  if (page === 'm' && name) modelPage(decodeURIComponent(name));
  else if (page === 'chat') chatPage();
  else gallery();
  if (page !== 'chat') scrollTo(0, 0);
  settle(app.status);
}
addEventListener('hashchange', route);
$('skip').addEventListener('click', event => { event.preventDefault(); main.focus(); });
addEventListener('keydown', event => {
  if (event.target.closest('input, textarea, select, dialog') || event.ctrlKey || event.metaKey || event.altKey) return;
  const go = {ArrowLeft: '[rel=prev]', ArrowRight: '[rel=next]'}[event.key];
  if (go) document.querySelector(go)?.click();
  else if (event.key === 'Escape' && location.hash.length > 2) location.hash = '#/';
});
(async () => {
  main.replaceChildren(h('p', {class: 'empty'}, 'Reading the model drive…'));
  try {
    const all = await api('');
    Object.assign(app, {models: all.models, machine: all.machine, status: all.status, quiet: all.quiet_minutes});
    route();
  } catch (error) { main.replaceChildren(h('p', {class: 'empty', role: 'alert'}, error.message)); }
})();

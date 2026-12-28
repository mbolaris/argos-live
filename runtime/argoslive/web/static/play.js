(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const STORE = 'argos.play';
  const WORK_STORE = 'argos.play.work';
  const MILESTONE_STORE = 'argos.play.milestones';
  let puzzles = [], progress = {}, filter = 'beat';

  function readStorage(key) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
    } catch { return null; }
  }
  function writeStorage(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
  }
  /* Writes back what is already there, so the page only promises to keep notes when this browser can. */
  function canKeep() {
    try { localStorage.setItem(WORK_STORE, localStorage.getItem(WORK_STORE) || '{}'); return true; } catch { return false; }
  }
  function readWorkAll() {
    const raw = readStorage(WORK_STORE);
    if (!raw) return {};
    const known = new Set(puzzles.map((p) => p.id));
    const clean = {};
    for (const [id, entry] of Object.entries(raw)) {
      if (known.size && !known.has(id)) continue;
      if (entry && typeof entry === 'object' && !Array.isArray(entry)) clean[id] = entry;
    }
    return clean;
  }
  function cleanDraft(puzzle, raw) {
    const draft = { answer: {}, clues: [], elim: {} };
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return draft;
    if (raw.answer && typeof raw.answer === 'object' && !Array.isArray(raw.answer)) {
      if (puzzle.kind === 'code') {
        const syms = [...(puzzle.symbols || [])];
        for (const f of puzzle.fields) {
          if (!(f.key in raw.answer)) continue;
          const s = String(raw.answer[f.key]);
          if (syms.includes(s)) draft.answer[f.key] = f.type === 'int' ? Number(s) : s;
        }
      } else if (puzzle.kind === 'board') {
        const allowed = new Set(puzzle.fields[0]?.options || []);
        const used = new Set();
        for (const f of puzzle.fields) {
          const val = raw.answer[f.key];
          if (typeof val === 'string' && allowed.has(val) && !used.has(val)) {
            draft.answer[f.key] = val;
            used.add(val);
          }
        }
      } else {
        const docIds = new Set((puzzle.docs || []).map((d) => d.id));
        for (const f of puzzle.fields) {
          const val = raw.answer[f.key];
          if (f.type === 'str_set') {
            if (Array.isArray(val)) draft.answer[f.key] = [...new Set(val.filter((id) => typeof id === 'string' && docIds.has(id)))];
          } else if (f.type === 'bool') {
            if (typeof val === 'boolean') draft.answer[f.key] = val;
          } else if (Array.isArray(f.options) && f.options.length) {
            if (f.options.includes(val)) draft.answer[f.key] = val;
          } else if (f.type === 'int') {
            if (typeof val === 'number' && Number.isInteger(val) && Math.abs(val) <= 1e9) draft.answer[f.key] = val;
          } else if (typeof val === 'string' && val.length > 0 && val.length <= 200) {
            draft.answer[f.key] = val;
          }
        }
      }
    }
    const ruleCount = puzzle.text.filter((row) => row.rule).length;
    if (Array.isArray(raw.clues)) {
      draft.clues = [...new Set(raw.clues.filter((i) => Number.isInteger(i) && i >= 0 && i < ruleCount))].sort((a, b) => a - b);
    }
    if (puzzle.kind === 'board' && raw.elim && typeof raw.elim === 'object' && !Array.isArray(raw.elim)) {
      const fieldKeys = new Set(puzzle.fields.map((f) => f.key));
      const allowed = new Set(puzzle.fields[0]?.options || []);
      for (const [k, list] of Object.entries(raw.elim)) {
        if (!fieldKeys.has(k) || !Array.isArray(list)) continue;
        const cleanList = [...new Set(list.filter((n) => typeof n === 'string' && allowed.has(n)))];
        if (cleanList.length) draft.elim[k] = cleanList;
      }
    }
    return draft;
  }
  function hasDraftContent(puzzle, draft) {
    if (!draft) return false;
    if (draft.clues && draft.clues.length) return true;
    if (draft.elim && Object.values(draft.elim).some((list) => list.length)) return true;
    for (const f of puzzle.fields) {
      const v = draft.answer?.[f.key];
      if (f.type === 'str_set') {
        if (Array.isArray(v) && v.length) return true;
      } else if (v !== undefined && v !== null && v !== '') return true;
    }
    return false;
  }
  function loadDraft(puzzle) {
    return cleanDraft(puzzle, readWorkAll()[puzzle.id]);
  }
  function saveDraft(puzzle, draft) {
    if (progress[puzzle.id]?.solved) return;
    const all = readWorkAll();
    // Added last, so the newest entry is the one the start page offers.
    delete all[puzzle.id];
    if (hasDraftContent(puzzle, draft)) all[puzzle.id] = draft;
    writeStorage(WORK_STORE, all);
  }
  function clearDraft(puzzleId) {
    const all = readWorkAll();
    if (puzzleId in all) { delete all[puzzleId]; writeStorage(WORK_STORE, all); }
  }
  function snapshotDraft(puzzle, answer, clues, elim) {
    const out = {};
    for (const f of puzzle.fields) {
      const v = answer[f.key];
      if (f.type === 'str_set') {
        if (v instanceof Set && v.size) out[f.key] = [...v].sort();
      } else if (v !== undefined && v !== null && v !== '') out[f.key] = v;
    }
    return { answer: out, clues: [...clues].sort((a, b) => a - b), elim: Object.fromEntries(Object.entries(elim).filter(([, list]) => list.length).map(([k, list]) => [k, [...list]])) };
  }

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function button(className, text, press) {
    const node = make('button', className, text);
    node.type = 'button';
    node.addEventListener('click', press);
    return node;
  }

  /* Answers are stored only as SHA-256 digests. This works on any address, unlike crypto.subtle. */
  function sha256(text) {
    const bytes = new TextEncoder().encode(text), words = [], primes = [];
    for (let n = 2; primes.length < 64; n++) if (primes.every((p) => n % p)) primes.push(n);
    const part = (n, root) => { const v = n ** (1 / root); return ((v - Math.floor(v)) * 2 ** 32) | 0; };
    const k = primes.map((p) => part(p, 3)), hash = primes.slice(0, 8).map((p) => part(p, 2));
    const length = ((bytes.length + 8 >> 6) + 1) * 16;
    for (let i = 0; i < length; i++) words[i] = 0;
    bytes.forEach((b, i) => { words[i >> 2] |= b << 24 - i % 4 * 8; });
    words[bytes.length >> 2] |= 128 << 24 - bytes.length % 4 * 8;
    words[length - 1] = bytes.length * 8;
    const turn = (x, n) => x >>> n | x << 32 - n;
    for (let start = 0; start < length; start += 16) {
      const w = words.slice(start, start + 16);
      let [a, b, c, d, e, f, g, h] = hash;
      for (let i = 0; i < 64; i++) {
        if (i > 15) {
          const x = w[i - 15], y = w[i - 2];
          w[i] = w[i - 16] + (turn(x, 7) ^ turn(x, 18) ^ x >>> 3) + w[i - 7] + (turn(y, 17) ^ turn(y, 19) ^ y >>> 10) | 0;
        }
        const one = h + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + (e & f ^ ~e & g) + k[i] + w[i] | 0;
        const two = (turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + (a & b ^ a & c ^ b & c) | 0;
        h = g; g = f; f = e; e = d + one | 0; d = c; c = b; b = a; a = one + two | 0;
      }
      [a, b, c, d, e, f, g, h].forEach((v, i) => { hash[i] = hash[i] + v | 0; });
    }
    return hash.map((v) => (v >>> 0).toString(16).padStart(8, '0')).join('');
  }
  function token(type, value) {
    if (type === 'str_set') return 'str_set:' + JSON.stringify([...value].sort());
    return type + ':' + (type === 'str' ? String(value).trim() : value);
  }
  function check(puzzle, answer) {
    return Object.fromEntries(puzzle.fields.map((f) => [f.key, sha256(token(f.type, answer[f.key])) === puzzle.expected[f.key]]));
  }
  function empty(field, value) { return field.type !== 'str_set' && (value === undefined || value === null || value === ''); }
  /* How an earlier try would have scored against these dials: right place, then wrong place. */
  function compare(code, guess) {
    let right = 0, near = 0;
    [...guess].forEach((symbol, i) => { if (code[i] === symbol) right++; else if (code.includes(symbol)) near++; });
    return [right, near];
  }

  const local = () => {
    const raw = readStorage(STORE);
    if (!raw) return {};
    const known = new Set(puzzles.map((p) => p.id));
    const clean = {};
    for (const [id, row] of Object.entries(raw)) {
      if (known.size && !known.has(id)) continue;
      if (!row || typeof row !== 'object' || Array.isArray(row)) continue;
      const { tries, solved } = row;
      if (typeof tries !== 'number' || !Number.isInteger(tries) || tries < 0 || tries > 9999) continue;
      if (solved !== null && solved !== undefined && Number.isNaN(Date.parse(String(solved)))) continue;
      clean[id] = { tries, solved: solved || null, first: row.first === true, hint: row.hint === true };
    }
    return clean;
  };
  const unsaved = new Set();
  async function save(id, solved, hint) {
    if (argos.desktop) {
      const response = await fetch('/api/play', { method: 'POST', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-Argos-Token': argos.token }, body: JSON.stringify({ task: id, solved, hint }) });
      if (!response.ok) throw Error();
      progress = (await response.json()).progress;
      return true;
    }
    // The phone site takes no writes, so a phone keeps its own record.
    const row = progress[id] || { tries: 0, solved: null, first: false, hint: false };
    if (!row.solved) {
      progress[id] = { tries: row.tries + 1, first: solved && !row.tries, hint: row.hint || hint, solved: solved ? new Date().toISOString() : null };
      unsaved.add(id);
    }
    if (unsaved.has(id) && writeStorage(STORE, { ...local(), [id]: progress[id] })) unsaved.delete(id);
    return !unsaved.has(id);
  }

  const GROUP_ORDER = ['advanced_reasoning', 'resource_planning', 'multi_document_investigation'];
  const GROUP_NAMES = {
    advanced_reasoning: 'Reasoning',
    resource_planning: 'Planning',
    multi_document_investigation: 'Documents'
  };
  const groupName = (cat) => GROUP_NAMES[cat] || words(cat || 'Other');
  function svgEl(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
  }
  function scoreBarSvg(count, total, isYou) {
    const w = total > 0 ? Math.max(0, Math.min(120, Math.round((count / total) * 120))) : 0;
    const svg = svgEl('svg', { class: 'play-bar-svg', viewBox: '0 0 120 10', width: 120, height: 10, 'aria-hidden': 'true' });
    svg.append(svgEl('rect', { x: 0, y: 0, width: 120, height: 10, rx: 5, fill: '#182a3b' }));
    if (w > 0) svg.append(svgEl('rect', { x: 0, y: 0, width: w, height: 10, rx: 5, fill: isYou ? '#f2b45a' : '#65d3c5' }));
    return svg;
  }
  function pickNextPuzzle() {
    const workAll = readWorkAll();
    const isStarted = (p) => !progress[p.id]?.solved && hasDraftContent(p, cleanDraft(p, workAll[p.id]));
    const draft = Object.keys(workAll).reverse().map((id) => puzzles.find((p) => p.id === id)).find((p) => p && isStarted(p));
    if (draft) return { puzzle: draft, kind: 'draft', kicker: 'In progress', act: 'Carry on', reason: 'Your entries and notes are saved in this browser.' };
    const tried = puzzles.find((p) => !progress[p.id]?.solved && (progress[p.id]?.tries || 0) > 0);
    if (tried) {
      const n = progress[tried.id].tries;
      return { puzzle: tried, kind: 'tried', kicker: 'Not solved yet', act: 'Try again', reason: n + (n === 1 ? ' try' : ' tries') + ' so far.' };
    }
    const beat = puzzles.find((p) => !progress[p.id]?.solved && p.beat_all);
    if (beat) return { puzzle: beat, kind: 'beat', kicker: 'Next puzzle: it beat both models', act: 'Open puzzle', reason: '' };
    const open = puzzles.find((p) => !progress[p.id]?.solved);
    if (open) return { puzzle: open, kind: 'open', kicker: 'Next puzzle', act: 'Open puzzle', reason: '' };
    return null;
  }
  function cardStatus(puzzle, workAll) {
    const row = progress[puzzle.id];
    if (row?.solved) return { badge: row.first ? 'Solved · 1st try' : 'Solved · ' + row.tries + ' tries', short: 'Solved', tone: 'pass' };
    if (hasDraftContent(puzzle, cleanDraft(puzzle, workAll[puzzle.id]))) return { badge: 'Started', short: 'Started', tone: 'warn' };
    if (row?.tries) return { badge: row.tries + (row.tries === 1 ? ' try' : ' tries'), short: row.tries + (row.tries === 1 ? ' try' : ' tries'), tone: 'info' };
    return null;
  }
  const filters = { beat: ['Beat both models', (p) => p.beat_all], open: ['Not solved yet', (p) => !progress[p.id]?.solved],
    done: ['Solved', (p) => progress[p.id]?.solved], all: ['All 30', () => true] };
  function shelf() {
    document.title = 'Play · Argos Live';
    $('board').hidden = true;
    $('shelf').hidden = false;
    const workAll = readWorkAll();
    const solved = puzzles.filter((p) => progress[p.id]?.solved);
    const nextPick = pickNextPuzzle();
    const nextBox = $('next-puzzle');
    if (nextBox) {
      nextBox.replaceChildren();
      if (nextPick) {
        const { puzzle, kind, reason, act } = nextPick;
        const kicker = make('p', 'play-kicker', nextPick.kicker);
        const title = make('h2', '', puzzle.title);
        title.id = 'next-puzzle-title';
        const copy = make('div', 'play-next-copy');
        copy.append(kicker, title, make('p', 'play-next-hook', puzzle.hook), make('p', 'play-next-why', (reason ? reason + ' ' : '') + puzzle.models.map((m) => m.name + ' got ' + m.right + ' of ' + puzzle.fields.length).join(' · ') + '.'));
        const go = button('go', act, () => { location.hash = puzzle.id; });
        nextBox.dataset.kind = kind;
        nextBox.append(copy, go);
      } else {
        const title = make('h2', '', 'All 30 puzzles solved');
        title.id = 'next-puzzle-title';
        const copy = make('div', 'play-next-copy');
        copy.append(make('p', 'play-kicker', 'Finished'), title, make('p', 'play-next-why', 'You solved every puzzle in this set.'));
        const act = button('quiet', 'Look over solved puzzles', () => { filter = 'done'; shelf(); $('filters').querySelector('[aria-pressed="true"]').focus(); });
        nextBox.dataset.kind = 'done';
        nextBox.append(copy, act);
      }
    }
    const rows = [['You', solved.length, 'you'], ...puzzles[0].models.map((m, i) => [m.name, puzzles.filter((p) => !p.models[i].missed.length).length, ''])];
    $('score').replaceChildren(...rows.map(([name, count, kind]) => {
      const row = make('div', 'play-score-row' + (kind ? ' ' + kind : ''));
      const text = make('div', 'play-score-text');
      text.append(make('dt', '', name), make('dd', '', count + ' of ' + puzzles.length));
      row.append(text, scoreBarSvg(count, puzzles.length, kind === 'you'));
      return row;
    }));
    $('filters').replaceChildren(...Object.entries(filters).map(([key, [label, test]]) => {
      const node = button('', key === 'all' ? label : label + ' (' + puzzles.filter(test).length + ')', () => { filter = key; shelf(); $('filters').querySelector('[aria-pressed="true"]').focus(); });
      node.setAttribute('aria-pressed', String(filter === key));
      return node;
    }));
    const shown = puzzles.filter(filters[filter][1]);
    $('row-key').textContent = 'Answers right: ' + puzzles[0].models.map((m) => m.name).join(' · ');
    $('row-key').hidden = !shown.some((p) => !cardStatus(p, workAll));
    const container = $('cards');
    container.replaceChildren();
    if (!shown.length) {
      container.append(make('p', 'lead', filter === 'done' ? 'Nothing yet. Pick one and have a go.' : 'You solved them all.'));
      return;
    }
    const cats = [...new Set([...GROUP_ORDER, ...shown.map((p) => p.category)])];
    for (const cat of cats) {
      const items = shown.filter((p) => p.category === cat);
      if (!items.length) continue;
      const allInCat = puzzles.filter((p) => p.category === cat);
      const solvedInCat = allInCat.filter((p) => progress[p.id]?.solved).length;
      const section = make('section', 'play-group');
      const head = make('div', 'play-group-head');
      head.append(make('h2', 'play-group-title', groupName(cat)),
        make('span', 'adv-status', solvedInCat + ' of ' + allInCat.length + ' solved'));
      const listEl = make('div', 'cards play-group-list');
      for (const puzzle of items) {
        const row = progress[puzzle.id];
        const status = cardStatus(puzzle, workAll);
        const card = button('card play-row' + (row?.solved ? ' solved' : status?.tone === 'warn' ? ' started' : ''), undefined, () => { location.hash = puzzle.id; });
        const top = make('div', 'play-row-top');
        top.append(make('strong', 'play-row-title', puzzle.title));
        const modelShort = puzzle.models.map((m) => m.name + ' ' + m.right + '/' + puzzle.fields.length).join(' · ');
        const modelShortCompact = puzzle.models.map((m) => m.right + '/' + puzzle.fields.length).join(' · ');
        if (status) {
          const b = make('span', 'adv-badge play-row-badge', status.short);
          b.dataset.tone = status.tone;
          top.append(b);
        } else {
          const short = make('span', 'play-row-phone-score', modelShortCompact);
          short.setAttribute('role', 'img');
          short.setAttribute('aria-label', modelShort);
          top.append(short);
        }
        const meta = make('span', 'result play-row-meta',
          row?.solved ? (row.first ? 'Solved on your first try' : 'Solved in ' + row.tries + ' tries')
            : modelShort + (row?.tries ? ' · You: ' + row.tries + (row.tries === 1 ? ' try' : ' tries') : ''));
        card.append(top, make('span', 'play-row-hook', puzzle.hook), meta);
        listEl.append(card);
      }
      section.append(head, listEl);
      container.append(section);
    }
  }

  function words(text) { const s = String(text).replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }

  /* `redo` redraws the puzzle in place after Start again or Undo: { draft, undo, says, notes }. */
  function play(puzzle, redo) {
    const isSolved = Boolean(progress[puzzle.id]?.solved);
    const savedDraft = isSolved ? { answer: {}, clues: [], elim: {} } : (redo?.draft || loadDraft(puzzle));
    const board = $('board'), answer = {}, spots = {};
    const clues = new Set(savedDraft.clues || []);
    const elim = Object.fromEntries(Object.entries(savedDraft.elim || {}).map(([k, list]) => [k, [...list]]));
    let codeTouched = puzzle.kind === 'code' && Object.keys(savedDraft.answer || {}).length > 0;
    const place = redo ? scrollY : 0;
    document.title = puzzle.title + ' · Argos Live';
    $('shelf').hidden = true;
    board.hidden = false;
    board.replaceChildren();
    const heading = make('h1', '', puzzle.title);
    heading.tabIndex = -1;
    board.append(button('back', 'All puzzles', () => { location.hash = ''; }), heading,
      make('p', 'lead', (puzzle.beat_all ? 'This beat both models. ' : '') + puzzle.models.map((m) => m.name + ' got ' + m.right + ' of ' + puzzle.fields.length).join(', ') + '.'));
    const table = make('div', 'table ' + puzzle.kind), rules = make('div', 'rules'), side = make('div');
    const cluesWrap = make('div', 'clues-wrap');
    cluesWrap.id = 'play-clues';
    let list = null;
    let ruleIndex = 0;
    const persistMarks = () => {
      if (isSolved || progress[puzzle.id]?.solved) return;
      undoBtn.hidden = true;
      if (puzzle.kind === 'code' && !codeTouched && !clues.size) { clearDraft(puzzle.id); return; }
      saveDraft(puzzle, snapshotDraft(puzzle, answer, clues, elim));
    };
    for (const row of puzzle.text) {
      if (row.rule) {
        if (!list) { list = make('ul', 'clue-list'); cluesWrap.append(list); }
        const idx = ruleIndex++;
        const li = make('li', 'clue-item');
        const usedMark = make('span', 'clue-mark', 'Used');
        usedMark.hidden = !clues.has(idx);
        const clueBtn = button('clue-btn' + (clues.has(idx) ? ' is-used' : ''), undefined, () => {
          if (clues.has(idx)) clues.delete(idx);
          else clues.add(idx);
          const isUsed = clues.has(idx);
          clueBtn.classList.toggle('is-used', isUsed);
          clueBtn.setAttribute('aria-pressed', String(isUsed));
          usedMark.hidden = !isUsed;
          persistMarks();
        });
        clueBtn.setAttribute('aria-pressed', String(clues.has(idx)));
        clueBtn.append(make('span', 'clue-text', row.text), usedMark);
        li.append(clueBtn);
        list.append(li);
      } else {
        list = null;
        (puzzle.kind === 'code' ? board : cluesWrap).append(make('p', '', row.text));
      }
    }
    if (ruleIndex > 0 && !isSolved) {
      const hintLine = make('p', 'clue-hint', 'Tap a clue to mark it as used. ' + (canKeep() ? 'Your marks stay in this browser.' : 'This browser cannot keep your marks after you close the page.'));
      cluesWrap.prepend(hintLine);
    }
    rules.append(cluesWrap);
    const says = make('p', 'says');
    says.setAttribute('role', 'status');
    const undoBtn = button('quiet', 'Undo', () => {
      saveDraft(puzzle, redo.undo);
      play(puzzle, { draft: redo.undo, says: 'Your entries are back.', notes: notesOpen() });
    });
    undoBtn.hidden = !redo?.undo;
    const notesOpen = () => Boolean(board.querySelector('.elim-fold')?.open);
    const persist = () => {
      if (isSolved || progress[puzzle.id]?.solved) return;
      if (puzzle.kind === 'code' && !codeTouched && !clues.size) { clearDraft(puzzle.id); return; }
      saveDraft(puzzle, snapshotDraft(puzzle, answer, clues, elim));
    };
    const changed = () => {
      undoBtn.hidden = true;
      says.textContent = '';
      for (const node of Object.values(spots)) node.classList.remove('right', 'wrong');
      persist();
    };

    if (puzzle.kind === 'code') {
      const symbols = [...puzzle.symbols], lock = make('div', 'lock'), dials = make('div', 'dials');
      const code = puzzle.fields.map((f, i) => {
        const savedVal = savedDraft.answer[f.key];
        return savedVal !== undefined && symbols.includes(String(savedVal)) ? String(savedVal) : symbols[i];
      });
      const marks = [];
      const paint = () => {
        puzzle.fields.forEach((f, i) => { answer[f.key] = f.type === 'int' ? Number(code[i]) : code[i]; });
        puzzle.guesses.forEach((g, i) => {
          const got = compare(code, g.guess), fits = got[0] === g.right && got[1] === g.near;
          marks[i].textContent = fits ? '✓ Agrees' : '✗ Clashes';
          marks[i].className = fits ? 'agrees' : 'clashes';
        });
      };
      puzzle.fields.forEach((field, i) => {
        const dial = make('div', 'dial'), out = make('output'), up = button('', '', () => spin(-1)), down = button('', '', () => spin(1));
        dial.setAttribute('role', 'group');
        dial.setAttribute('aria-label', field.label);
        const at = (by) => symbols[(symbols.indexOf(code[i]) + by + symbols.length) % symbols.length];
        const show = () => {
          out.textContent = code[i]; up.textContent = at(-1); down.textContent = at(1);
          up.setAttribute('aria-label', field.label + ': turn to ' + at(-1)); down.setAttribute('aria-label', field.label + ': turn to ' + at(1));
        };
        function spin(by) { code[i] = at(by); codeTouched = true; show(); paint(); changed(); }
        dial.append(up, out, down);
        spots[field.key] = dial;
        dials.append(dial);
        show();
      });
      const tries = make('ul', 'tries');
      puzzle.guesses.forEach((g) => {
        const row = make('li'), mark = make('em', 'try-mark');
        marks.push(mark);
        row.append(make('b', '', g.guess), make('span', '', (g.right || 'None') + ' in the right place, ' + (g.near || 'none') + ' in the wrong place'), mark);
        tries.append(row);
      });
      rules.append(make('h2', '', 'Earlier tries'), make('p', 'lead', 'The marks change as you turn the dials.'), tries);
      lock.append(dials);
      side.append(lock);
      paint();
    } else if (puzzle.kind === 'board') {
      for (const f of puzzle.fields) {
        if (typeof savedDraft.answer[f.key] === 'string') answer[f.key] = savedDraft.answer[f.key];
      }
      let chosen = puzzle.fields.find((f) => !answer[f.key])?.key || puzzle.fields[0].key;
      const slots = make('div', 'slots'), tray = make('div', 'chips board-tray');
      const paint = (focus) => {
        slots.replaceChildren(...puzzle.fields.map((field) => {
          const value = answer[field.key];
          const slot = button(value ? 'filled' : '', undefined, () => { if (value) delete answer[field.key]; chosen = field.key; changed(); paint('slot'); });
          slot.append(make('small', '', field.label), value ? make('b', '', value) : '');
          slot.setAttribute('aria-pressed', String(chosen === field.key && !value));
          slot.setAttribute('aria-label', field.label + (value ? ': ' + value + '. Take it out' : ': empty'));
          spots[field.key] = slot;
          return slot;
        }));
        const left = puzzle.fields[0].options.filter((name) => !Object.values(answer).includes(name));
        tray.replaceChildren(...left.map((name) => button('', name, () => {
          if (answer[chosen]) chosen = puzzle.fields.find((f) => !answer[f.key]).key;
          answer[chosen] = name;
          chosen = puzzle.fields.find((f) => !answer[f.key])?.key || chosen;
          changed();
          paint('tray');
        })));
        if (focus === 'tray') (tray.firstChild || slots.firstChild).focus();
        if (focus === 'slot') spots[chosen].focus();
      };
      paint();
      const elimFold = make('details', 'adv-details adv-fold elim-fold');
      elimFold.open = Boolean(redo?.notes);
      const elimSummary = make('summary');
      const elimCount = make('span', 'adv-status elim-count');
      elimSummary.append(make('span', '', 'Notes: rule out names'), elimCount);
      const elimBody = make('div', 'adv-details-body elim-body');
      elimBody.append(make('p', 'clue-hint', 'Note which names cannot go in a place. A note never blocks placing a name.'));
      const elimGrid = make('div', 'elim-grid');
      const optNames = puzzle.fields[0].options;
      const updateElimCount = () => {
        const total = Object.values(elim).reduce((sum, arr) => sum + arr.length, 0);
        elimCount.textContent = total === 0 ? 'None noted' : total + ' ruled out';
      };
      for (const field of puzzle.fields) {
        const rowEl = make('div', 'elim-row');
        rowEl.append(make('span', 'elim-place', field.label));
        const btnWrap = make('div', 'elim-cells');
        for (const name of optNames) {
          const isOut = () => Boolean(elim[field.key] && elim[field.key].includes(name));
          const btn = button('elim-btn' + (isOut() ? ' is-out' : ''), undefined, () => {
            const set = new Set(elim[field.key] || []);
            if (!set.delete(name)) set.add(name);
            if (set.size) elim[field.key] = [...set];
            else delete elim[field.key];
            const outNow = set.has(name);
            btn.classList.toggle('is-out', outNow);
            btn.setAttribute('aria-pressed', String(outNow));
            btn.replaceChildren(
              make('span', 'elim-sym', outNow ? '✕' : '·'),
              make('span', 'elim-name-word', outNow ? name + ' (out)' : name)
            );
            updateElimCount();
            persistMarks();
          });
          const outInit = isOut();
          btn.setAttribute('aria-pressed', String(outInit));
          btn.setAttribute('aria-label', 'Rule out ' + name + ' for ' + field.label);
          btn.append(
            make('span', 'elim-sym', outInit ? '✕' : '·'),
            make('span', 'elim-name-word', outInit ? name + ' (out)' : name)
          );
          btnWrap.append(btn);
        }
        rowEl.append(btnWrap);
        elimGrid.append(rowEl);
      }
      updateElimCount();
      elimBody.append(elimGrid);
      elimFold.append(elimSummary, elimBody);
      side.append(make('p', 'lead', 'Tap a name to place it. Tap a filled place to take it out.'), tray, slots, elimFold);
    } else {
      const form = make('div', 'answers');
      for (const field of puzzle.fields) {
        const group = make('fieldset'), legend = make('legend', '', field.label);
        const options = field.type === 'bool' ? [[true, 'Yes'], [false, 'No']] : (field.options || []).map((o) => [o, words(o) + (field.unit ? ' ' + field.unit : '')]);
        if (field.type === 'str_set') {
          answer[field.key] = new Set(Array.isArray(savedDraft.answer[field.key]) ? savedDraft.answer[field.key] : []);
          const records = make('div', 'records');
          for (const doc of puzzle.docs) {
            const node = button('record', undefined, () => {
              const picked = answer[field.key];
              if (!picked.delete(doc.id)) picked.add(doc.id);
              node.setAttribute('aria-pressed', String(picked.has(doc.id)));
              count.textContent = picked.size + ' chosen';
              changed();
            });
            node.setAttribute('aria-pressed', String(answer[field.key].has(doc.id)));
            node.append(make('small', '', doc.id.replace('DOC-0', 'Record ').replace('DOC-', 'Record ') + ' · ' + doc.when), doc.text);
            records.append(node);
          }
          rules.append(make('h2', '', 'The records'), make('p', 'lead', 'Tap each one that counts as evidence.'), records);
          const count = make('p', 'lead', answer[field.key].size + ' chosen');
          group.append(legend, count);
        } else if (options.length) {
          const chips = make('div', 'chips');
          if (field.key in savedDraft.answer) answer[field.key] = savedDraft.answer[field.key];
          for (const [value, text] of options) {
            const chip = button('', text, () => {
              answer[field.key] = value;
              for (const other of chips.children) other.setAttribute('aria-pressed', String(other === chip));
              changed();
            });
            chip.setAttribute('aria-pressed', String(answer[field.key] === value));
            chips.append(chip);
          }
          group.append(legend, chips);
        } else {
          const input = make('input'), label = make('label', '', field.label);
          input.id = 'in-' + field.key;
          input.autocomplete = 'off';
          label.htmlFor = input.id;
          if (field.hint) label.append(make('span', 'hint', field.hint));
          if (field.key in savedDraft.answer) {
            answer[field.key] = savedDraft.answer[field.key];
            input.value = String(savedDraft.answer[field.key]);
          }
          const read = () => {
            const text = input.value.trim().replace(/[−–]/, '-').replace(/,/g, '');
            answer[field.key] = field.type !== 'int' ? text : /^-?\d{1,9}$/.test(text) ? Number(text) : undefined;
            changed();
          };
          input.addEventListener('input', read);
          if (field.type === 'int') {
            const step = (by) => { input.value = String((parseInt(input.value, 10) || 0) + by); read(); };
            // Phones show a number pad without a minus sign, so the minus button is the way below zero.
            input.inputMode = 'numeric';
            const row = make('div', 'number'), less = button('', '−', () => step(-1)), more = button('', '+', () => step(1));
            less.setAttribute('aria-label', field.label + ': one less');
            more.setAttribute('aria-label', field.label + ': one more');
            row.append(less, input, more, make('span', 'hint', field.unit));
            group.append(label, row);
          } else { input.className = 'wide'; group.append(label, input); }
        }
        spots[field.key] = group;
        form.append(group);
      }
      side.append(form);
    }

    let last = null;
    const go = button('go', puzzle.kind === 'code' ? 'Pull the handle' : 'Check my answer', async () => {
      const missing = puzzle.fields.filter((f) => empty(f, answer[f.key]));
      if (missing.length) { says.textContent = missing.length === 1 ? 'Still to answer: ' + missing[0].label + '.' : missing.length + ' answers still to fill in.'; return; }
      last = check(puzzle, answer);
      const right = Object.values(last).filter(Boolean).length, solved = right === puzzle.fields.length;
      go.disabled = true;
      let kept = true;
      try { kept = await save(puzzle.id, solved, false); } catch { kept = false; }
      go.disabled = false;
      // A win that was not saved keeps its entries, so it can be checked again.
      if (solved && kept) clearDraft(puzzle.id);
      if (board.hidden || !board.contains(go)) { if (board.hidden) shelf(); return; }
      if (solved) {
        says.textContent = puzzle.kind === 'code' ? 'Click. It opens.' : 'All correct.';
        resetBtn.hidden = true;
        undoBtn.hidden = true;
        win(puzzle, board, kept);
        return;
      }
      says.textContent = (puzzle.kind === 'code' ? 'Stuck. ' : 'Not yet. ') + right + ' of ' + puzzle.fields.length + ' right.' + (kept ? '' : ' That try could not be saved.');
      hint.hidden = false;
    });
    const hint = button('quiet', 'Show which ones', () => {
      for (const field of puzzle.fields) spots[field.key].classList.add(last[field.key] ? 'right' : 'wrong');
      const wrong = puzzle.fields.filter((f) => !last[f.key]).map((f) => f.label);
      says.textContent = 'Not right yet: ' + wrong.join(', ') + '.';
    });
    hint.hidden = true;
    const resetBtn = button('quiet', 'Start again', () => {
      const current = snapshotDraft(puzzle, answer, clues, elim);
      const had = hasDraftContent(puzzle, current) || (puzzle.kind === 'code' && codeTouched);
      clearDraft(puzzle.id);
      if (!had) { says.textContent = 'Nothing entered yet.'; return; }
      play(puzzle, { draft: { answer: {}, clues: [], elim: {} }, undo: current, says: 'Cleared your entries. Your tries did not change.', notes: notesOpen() });
    });
    resetBtn.hidden = isSolved;
    undoBtn.classList.add('play-undo');
    const act = make('div', 'act');
    act.append(go, hint, resetBtn, undoBtn);
    const lock = side.querySelector('.lock');
    const answerBox = lock || side;
    answerBox.id = 'play-answer';
    answerBox.append(act, says);
    // Phone jump bar so players flip between clues, records/earlier tries, and answers without long scrolling.
    const jump = make('div', 'play-jump');
    jump.setAttribute('role', 'region');
    jump.setAttribute('aria-label', 'Jump to section');
    const scrollBehavior = () => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');
    const goTo = (target) => target && target.scrollIntoView({ behavior: scrollBehavior(), block: 'start' });
    const toggleCluesBtn = button('play-jump-btn play-jump-toggle', 'Hide clues', () => {
      const folded = cluesWrap.hidden;
      cluesWrap.hidden = !folded;
      toggleCluesBtn.textContent = folded ? 'Hide clues' : 'Show clues';
      toggleCluesBtn.setAttribute('aria-expanded', String(folded));
    });
    toggleCluesBtn.setAttribute('aria-expanded', 'true');
    if (cluesWrap.childNodes.length > 0) {
      jump.append(button('play-jump-btn', 'Clues', () => {
        cluesWrap.hidden = false;
        toggleCluesBtn.textContent = 'Hide clues';
        toggleCluesBtn.setAttribute('aria-expanded', 'true');
        goTo(cluesWrap);
      }));
    }
    const midSection = rules.querySelector('.records, .tries');
    if (midSection) {
      const midHead = midSection.previousElementSibling?.previousElementSibling || midSection;
      jump.append(button('play-jump-btn', puzzle.kind === 'code' ? 'Earlier tries' : 'Records', () => goTo(midHead)));
    }
    jump.append(button('play-jump-btn', puzzle.kind === 'code' ? 'Lock' : 'Answer', () => goTo(answerBox)));
    if (ruleIndex > 0) jump.append(toggleCluesBtn);
    table.append(rules, answerBox);
    board.append(jump, table);
    if (isSolved) win(puzzle, board, true, true);
    scrollTo(0, place);
    if (!redo) { heading.focus({ preventScroll: true }); return; }
    says.textContent = redo.says;
    (redo.undo ? undoBtn : resetBtn).focus({ preventScroll: true });
    act.scrollIntoView({ block: 'nearest' });
    says.scrollIntoView({ block: 'nearest' });
  }

  function readMilestones() {
    const raw = readStorage(MILESTONE_STORE);
    return new Set(Array.isArray(raw?.seen) ? raw.seen.filter((id) => typeof id === 'string') : []);
  }
  function claimMilestones(puzzle) {
    const seen = readMilestones();
    const solvedCount = puzzles.filter((p) => progress[p.id]?.solved).length;
    const beatBothAll = puzzles.filter((p) => p.beat_all);
    const beatBothSolved = beatBothAll.filter((p) => progress[p.id]?.solved).length;
    const catAll = puzzles.filter((p) => p.category === puzzle.category);
    const catSolved = catAll.filter((p) => progress[p.id]?.solved).length;
    const candidates = [];
    if (solvedCount === 1) candidates.push(['first-solved', 'First puzzle solved.']);
    if (puzzle.beat_all && beatBothSolved === 1) candidates.push(['first-beat-both', 'First puzzle where you beat both models.']);
    if (catAll.length > 0 && catSolved === catAll.length) candidates.push(['group-' + puzzle.category, 'All ' + catAll.length + ' ' + groupName(puzzle.category) + ' puzzles solved.']);
    if (beatBothAll.length > 0 && beatBothSolved === beatBothAll.length) candidates.push(['beat-all-' + beatBothAll.length, 'All ' + beatBothAll.length + ' puzzles that beat both models are solved.']);
    if (solvedCount === puzzles.length) candidates.push(['all-' + puzzles.length, 'All ' + puzzles.length + ' puzzles solved.']);
    const earned = [];
    for (const [id, text] of candidates) {
      if (seen.has(id)) continue;
      seen.add(id);
      earned.push(text);
    }
    if (earned.length) writeStorage(MILESTONE_STORE, { seen: [...seen] });
    return earned;
  }
  function win(puzzle, board, kept, before) {
    board.querySelector('.won')?.remove();
    const total = puzzle.fields.length, box = make('section', 'won' + (before ? '' : ' is-fresh'));
    const beaten = puzzle.models.filter((m) => m.missed.length).map((m) => m.name);
    const tied = puzzle.models.filter((m) => !m.missed.length).map((m) => m.name);
    const headingText = before ? 'You solved this one.'
      : beaten.length === 2 ? 'You beat both models.'
        : beaten.length === 1 ? (tied.length ? 'You beat ' + beaten[0] + ' and tied ' + tied[0] + '.' : 'You beat ' + beaten[0] + '.')
          : 'Solved. Both models got this one too.';
    const title = make('h2', '', headingText);
    title.tabIndex = -1;
    const tries = progress[puzzle.id]?.tries || 1;
    const leadLine = make('p', '', 'You: all ' + total + (tries === 1 ? ', first try.' : ' in ' + tries + ' tries.') + ' The models had one try each.' + (kept ? '' : ' This could not be saved. Your answers are still here, so you can check them again.'));
    const solvedTotal = puzzles.filter((p) => progress[p.id]?.solved).length;
    const standings = make('dl', 'score play-score play-won-score');
    const standingRows = [['You', solvedTotal, 'you'], ...puzzle.models.map((m, i) => [m.name, puzzles.filter((p) => !p.models[i].missed.length).length, ''])];
    for (const [name, count, kind] of standingRows) {
      const row = make('div', 'play-score-row' + (kind ? ' ' + kind : ''));
      const text = make('div', 'play-score-text');
      text.append(make('dt', '', name), make('dd', '', count + ' of ' + puzzles.length));
      row.append(text, scoreBarSvg(count, puzzles.length, kind === 'you'));
      standings.append(row);
    }
    const milestones = !before && kept ? claimMilestones(puzzle) : [];
    const table = make('table'), head = make('tr');
    head.append(make('th', '', 'Answer'), ...puzzle.models.map((m) => make('th', '', m.name)));
    table.append(make('thead'), make('tbody'));
    table.tHead.append(head);
    for (const field of puzzle.fields) {
      const row = make('tr');
      row.append(make('th', '', field.label), ...puzzle.models.map((m) => make('td', '', m.missed.includes(field.key) ? '✗ Missed' : '✓ Right')));
      table.tBodies[0].append(row);
    }
    const next = puzzles.find((p) => !progress[p.id]?.solved && p.beat_all && p !== puzzle) || puzzles.find((p) => !progress[p.id]?.solved && p !== puzzle);
    box.append(title, leadLine);
    if (milestones.length) {
      const list = make('ul', 'play-milestones');
      for (const text of milestones) list.append(make('li', '', text));
      box.append(list);
    }
    box.append(standings, table);
    if (next) box.append(button('go', 'Next: ' + next.title, () => { location.hash = next.id; }));
    else box.append(button('go', 'Back to all puzzles', () => { location.hash = ''; }));
    board.append(box);
    if (!before) { box.scrollIntoView({ block: 'nearest' }); title.focus({ preventScroll: true }); }
  }

  function route() {
    const puzzle = puzzles.find((p) => p.id === location.hash.slice(1));
    if (puzzle) play(puzzle); else shelf();
  }
  async function start() {
    if (argos.route('faceoff')) {
      $('to-faceoff').firstChild.href = argos.href('faceoff');
      $('to-faceoff').hidden = false;
    }
    const response = await fetch('/api/play', { cache: 'no-store', headers: argos.token ? { 'X-Argos-Token': argos.token } : {} });
    if (!response.ok) throw Error();
    const data = await response.json();
    puzzles = data.puzzles;
    progress = data.progress;
    if (!argos.desktop) for (const [id, row] of Object.entries(local())) if (!progress[id]?.solved) progress[id] = row;
    addEventListener('hashchange', route);
    route();
  }
  start().catch(() => { $('shelf').hidden = true; $('trouble').hidden = false; $('trouble').textContent = 'The puzzles could not be loaded. Reload the page to try again.'; });
})();

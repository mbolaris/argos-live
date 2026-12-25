(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const STORE = 'argos.play';
  let puzzles = [], progress = {}, filter = 'beat';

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

  const local = () => { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } };
  async function save(id, solved, hint) {
    if (argos.desktop) {
      const response = await fetch('/api/play', { method: 'POST', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-Argos-Token': argos.token }, body: JSON.stringify({ task: id, solved, hint }) });
      if (!response.ok) throw Error();
      progress = (await response.json()).progress;
      return;
    }
    // The phone site takes no writes, so a phone keeps its own record.
    const row = progress[id] || { tries: 0, solved: null, first: false, hint: false };
    if (!row.solved) {
      progress[id] = { tries: row.tries + 1, first: solved && !row.tries, hint: row.hint || hint, solved: solved ? new Date().toISOString() : null };
      localStorage.setItem(STORE, JSON.stringify({ ...local(), [id]: progress[id] }));
    }
  }

  const filters = { beat: ['Beat both models', (p) => p.beat_all], open: ['Not solved yet', (p) => !progress[p.id]?.solved],
    done: ['Solved', (p) => progress[p.id]?.solved], all: ['All 30', () => true] };
  function shelf() {
    document.title = 'Play · Argos Live';
    $('board').hidden = true;
    $('shelf').hidden = false;
    const solved = puzzles.filter((p) => progress[p.id]?.solved);
    const rows = [['You', solved.length, 'you'], ...puzzles[0].models.map((m, i) => [m.name, puzzles.filter((p) => !p.models[i].missed.length).length, ''])];
    $('score').replaceChildren(...rows.map(([name, count, kind]) => {
      const row = make('div', kind);
      row.append(make('dt', '', name), make('dd', '', count + ' of ' + puzzles.length));
      return row;
    }));
    $('filters').replaceChildren(...Object.entries(filters).map(([key, [label, test]]) => {
      const node = button('', key === 'all' ? label : label + ' (' + puzzles.filter(test).length + ')', () => { filter = key; shelf(); $('filters').querySelector('[aria-pressed="true"]').focus(); });
      node.setAttribute('aria-pressed', String(filter === key));
      return node;
    }));
    const shown = puzzles.filter(filters[filter][1]);
    $('cards').replaceChildren(...shown.map((puzzle) => {
      const row = progress[puzzle.id];
      const card = button('card' + (row?.solved ? ' solved' : ''), undefined, () => { location.hash = puzzle.id; });
      card.append(make('strong', '', puzzle.title), make('span', '', puzzle.hook), make('span', 'result',
        row?.solved ? (row.first ? 'Solved on your first try' : 'Solved in ' + row.tries + ' tries')
          : puzzle.models.map((m) => m.name + ' ' + m.right + ' of ' + puzzle.fields.length).join(' · ') + (row?.tries ? ' · You: ' + row.tries + (row.tries === 1 ? ' try' : ' tries') : '')));
      return card;
    }));
    if (!shown.length) $('cards').append(make('p', 'lead', filter === 'done' ? 'Nothing yet. Pick one and have a go.' : 'You solved them all.'));
  }

  function words(text) { const s = String(text).replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }

  function play(puzzle) {
    const board = $('board'), answer = {}, spots = {};
    document.title = puzzle.title + ' · Argos Live';
    $('shelf').hidden = true;
    board.hidden = false;
    board.replaceChildren();
    const heading = make('h1', '', puzzle.title);
    heading.tabIndex = -1;
    board.append(button('back', 'All puzzles', () => { location.hash = ''; }), heading,
      make('p', 'lead', (puzzle.beat_all ? 'This beat both models. ' : '') + puzzle.models.map((m) => m.name + ' got ' + m.right + ' of ' + puzzle.fields.length).join(', ') + '.'));
    const table = make('div', 'table ' + puzzle.kind), rules = make('div', 'rules'), side = make('div');
    let list = null;
    for (const row of puzzle.text) {
      if (row.rule) {
        if (!list) { list = make('ul'); rules.append(list); }
        list.append(make('li', '', row.text));
      } else { list = null; (puzzle.kind === 'code' ? board : rules).append(make('p', '', row.text)); }
    }
    const says = make('p', 'says');
    says.setAttribute('role', 'status');
    const changed = () => { says.textContent = ''; for (const node of Object.values(spots)) node.classList.remove('right', 'wrong'); };

    if (puzzle.kind === 'code') {
      const symbols = [...puzzle.symbols], lock = make('div', 'lock'), dials = make('div', 'dials');
      const code = puzzle.fields.map((_, i) => symbols[i]);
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
        function spin(by) { code[i] = at(by); show(); changed(); paint(); }
        dial.append(up, out, down);
        spots[field.key] = dial;
        dials.append(dial);
        show();
      });
      const tries = make('ul', 'tries');
      puzzle.guesses.forEach((g) => {
        const row = make('li'), mark = make('em');
        mark.style.fontStyle = 'normal';
        marks.push(mark);
        row.append(make('b', '', g.guess), make('span', '', (g.right || 'None') + ' in the right place, ' + (g.near || 'none') + ' in the wrong place'), mark);
        tries.append(row);
      });
      rules.append(make('h2', '', 'Earlier tries'), make('p', 'lead', 'The marks change as you turn the dials.'), tries);
      lock.append(dials);
      side.append(lock);
      paint();
    } else if (puzzle.kind === 'board') {
      let chosen = puzzle.fields[0].key;
      const slots = make('div', 'slots'), tray = make('div', 'chips');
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
      side.append(make('p', 'lead', 'Tap a name to place it. Tap a filled place to take it out.'), tray, slots);
      tray.style.margin = '14px 0';
    } else {
      const form = make('div', 'answers');
      for (const field of puzzle.fields) {
        const group = make('fieldset'), legend = make('legend', '', field.label);
        const options = field.type === 'bool' ? [[true, 'Yes'], [false, 'No']] : (field.options || []).map((o) => [o, words(o) + (field.unit ? ' ' + field.unit : '')]);
        if (field.type === 'str_set') {
          answer[field.key] = new Set();
          const records = make('div', 'records');
          for (const doc of puzzle.docs) {
            const node = button('record', undefined, () => {
              const picked = answer[field.key];
              if (!picked.delete(doc.id)) picked.add(doc.id);
              node.setAttribute('aria-pressed', String(picked.has(doc.id)));
              changed();
              count.textContent = picked.size + ' chosen';
            });
            node.setAttribute('aria-pressed', 'false');
            node.append(make('small', '', doc.id.replace('DOC-0', 'Record ').replace('DOC-', 'Record ') + ' · ' + doc.when), doc.text);
            records.append(node);
          }
          rules.append(make('h2', '', 'The records'), make('p', 'lead', 'Tap each one that counts as evidence.'), records);
          const count = make('p', 'lead', '0 chosen');
          group.append(legend, count);
        } else if (options.length) {
          const chips = make('div', 'chips');
          for (const [value, text] of options) {
            const chip = button('', text, () => {
              answer[field.key] = value;
              changed();
              for (const other of chips.children) other.setAttribute('aria-pressed', String(other === chip));
            });
            chip.setAttribute('aria-pressed', 'false');
            chips.append(chip);
          }
          group.append(legend, chips);
        } else {
          const input = make('input'), label = make('label', '', field.label);
          input.id = 'in-' + field.key;
          input.autocomplete = 'off';
          label.htmlFor = input.id;
          if (field.hint) label.append(make('span', 'hint', field.hint));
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
      try { await save(puzzle.id, solved, false); } catch { kept = false; }
      go.disabled = false;
      if (solved) { says.textContent = puzzle.kind === 'code' ? 'Click. It opens.' : 'All correct.'; win(puzzle, board, kept); return; }
      says.textContent = (puzzle.kind === 'code' ? 'Stuck. ' : 'Not yet. ') + right + ' of ' + puzzle.fields.length + ' right.' + (kept ? '' : ' That try could not be saved.');
      hint.hidden = false;
    });
    const hint = button('quiet', 'Show which ones', () => {
      for (const field of puzzle.fields) spots[field.key].classList.add(last[field.key] ? 'right' : 'wrong');
      const wrong = puzzle.fields.filter((f) => !last[f.key]).map((f) => f.label);
      says.textContent = 'Not right yet: ' + wrong.join(', ') + '.';
    });
    hint.hidden = true;
    const act = make('div', 'act');
    act.append(go, hint);
    const lock = side.querySelector('.lock');
    (lock || side).append(act, says);
    table.append(rules, lock || side);
    board.append(table);
    if (progress[puzzle.id]?.solved) win(puzzle, board, true, true);
    scrollTo(0, 0);
    heading.focus({ preventScroll: true });
  }

  function win(puzzle, board, kept, before) {
    board.querySelector('.won')?.remove();
    const total = puzzle.fields.length, box = make('section', 'won');
    const beaten = puzzle.models.filter((m) => m.missed.length).map((m) => m.name);
    const title = make('h2', '', before ? 'You solved this one.' : beaten.length === 2 ? 'You beat both models.' : beaten.length ? 'You beat ' + beaten[0] + '.' : 'Solved. Both models got this one too.');
    title.tabIndex = -1;
    const table = make('table'), head = make('tr');
    head.append(make('th', '', 'Answer'), ...puzzle.models.map((m) => make('th', '', m.name)));
    table.append(make('thead'), make('tbody'));
    table.tHead.append(head);
    for (const field of puzzle.fields) {
      const row = make('tr');
      row.append(make('th', '', field.label), ...puzzle.models.map((m) => make('td', '', m.missed.includes(field.key) ? '✗ Missed' : '✓ Right')));
      table.tBodies[0].append(row);
    }
    const tries = progress[puzzle.id]?.tries || 1;
    const next = puzzles.find((p) => !progress[p.id]?.solved && p.beat_all && p !== puzzle) || puzzles.find((p) => !progress[p.id]?.solved && p !== puzzle);
    box.append(title, make('p', '', 'You: all ' + total + (tries === 1 ? ', first try.' : ' in ' + tries + ' tries.') + ' The models had one try.' + (kept ? '' : ' This could not be saved.')), table);
    if (next) box.append(button('go', 'Next: ' + next.title, () => { location.hash = next.id; }));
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

'use strict';
/* A picture of a language model, drawn from its own numbers.

   One dot       50 million parameters, so more dots is a bigger model
   Bright dots   the parameters used for the current token; a mixture of experts keeps
                 its shared dots lit and switches its experts from token to token
   Grey dust     a lookup table stored beside the model (Qwen4 has one)
   Shape         the model family; a Qwen galaxy has one arm per version number
   Colour        the maker's country
   Outer ring    one segment per bit of precision; broken when refusals were removed */
const DOT = 50e6;
const FREE = '#c08bff';
const COLORS = {
  US: {bright: [['#dbe9ff', 5], ['#78aaff', 6], ['#ff6470', 2]], dim: '#4468b8'},
  CN: {bright: [['#ff5640', 7], ['#ffd057', 4]], dim: '#a8372f'},
  FR: {bright: [['#4f7dff', 4], ['#ffffff', 4], ['#ff4a5c', 4]], dim: '#4a5a9c'},
  CA: {bright: [['#ff4d4d', 5], ['#ffffff', 5]], dim: '#97403f'},
  AE: {bright: [['#3fd07f', 5], ['#ffffff', 3], ['#ff5252', 2]], dim: '#2d7650'},
  KR: {bright: [['#ffffff', 5], ['#5a8cff', 3], ['#ff5d6c', 3]], dim: '#6c7794'},
  '': {bright: [['#d9d2c0', 1]], dim: '#7a7567'},
};
const TAU = Math.PI * 2;

function seeded(text) {
  let a = 2166136261;
  for (const c of text) a = Math.imul(a ^ c.charCodeAt(0), 16777619);
  return () => {
    a = a + 0x6D2B79F5 | 0;
    let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
const bell = rnd => (rnd() + rnd() + rnd() - 1.5) / 0.75;

/* Each shape returns n points inside a ball of radius 1, and how far to tip it toward the viewer. */
const SHAPES = {
  galaxy(n, rnd, version) {
    const arms = Math.min(Math.max(version || 3, 2), 7);
    return {tip: 0.98, points: Array.from({length: n}, (_, i) => {
      if (i < n * 0.16) { const r = 0.17 * Math.abs(bell(rnd)) + 0.02, a = rnd() * TAU; return [r * Math.cos(a), bell(rnd) * 0.07, r * Math.sin(a)]; }
      const r = 0.14 + 0.86 * rnd() ** 0.72, a = (i % arms) / arms * TAU - r * 3.5 + bell(rnd) * 0.19 * (1.25 - r * 0.6);
      return [r * Math.cos(a), bell(rnd) * 0.05 * (1.2 - r), r * Math.sin(a)];
    })};
  },
  gem(n, rnd) {
    const ring = (count, y, r, turn) => Array.from({length: count}, (_, i) => [r * Math.cos((i + turn) / count * TAU), y, r * Math.sin((i + turn) / count * TAU)]);
    const table = ring(8, 0.52, 0.52, 0.5), girdle = ring(8, 0.2, 0.96, 0), tip = [0, -0.92, 0], edges = [], faces = [];
    for (let i = 0; i < 8; i++) {
      const j = (i + 1) % 8;
      edges.push([table[i], table[j]], [girdle[i], girdle[j]], [table[i], girdle[i]], [table[i], girdle[j]], [girdle[i], tip]);
      faces.push([girdle[i], girdle[j], tip], [table[i], girdle[i], girdle[j]]);
    }
    const long = edges.map(([a, b]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])), all = long.reduce((x, y) => x + y);
    const onEdges = Math.round(n * 0.74), points = [];
    for (let i = 0; i < onEdges; i++) {
      let at = (i + 0.5) / onEdges * all, e = 0;
      while (at > long[e] && e < long.length - 1) at -= long[e++];
      points.push(edges[e][0].map((v, k) => v + (edges[e][1][k] - v) * at / long[e]));
    }
    while (points.length < n) {
      const [a, b, c] = faces[Math.floor(rnd() * faces.length)];
      let u = rnd(), v = rnd(); if (u + v > 1) { u = 1 - u; v = 1 - v; }
      points.push(a.map((x, k) => x + (b[k] - x) * u + (c[k] - x) * v));
    }
    return {tip: 0.36, points};
  },
  gyroscope(n, rnd) {
    const rings = [[1, 0.2, 0], [0.82, 1.35, 0.5], [0.64, 0.75, 2.1], [0.46, 1.5, 1.4], [0.25, 0.3, 0.4]], whole = rings.reduce((s, [r]) => s + r, 0);
    const points = [];
    rings.forEach(([r, lean, turn], k) => {
      const count = k === rings.length - 1 ? n - points.length : Math.round(n * r / whole);
      for (let i = 0; i < count; i++) {
        const a = (i + rnd() * 0.5) / count * TAU, out = r * 0.95 + bell(rnd) * 0.042, up = bell(rnd) * 0.042;
        const x = out * Math.cos(a), z0 = out * Math.sin(a), y = up * Math.cos(lean) - z0 * Math.sin(lean), z = up * Math.sin(lean) + z0 * Math.cos(lean);
        points.push([x * Math.cos(turn) + z * Math.sin(turn), y, z * Math.cos(turn) - x * Math.sin(turn)]);
      }
    });
    return {tip: 0.42, points};
  },
  chips(n) {
    const layers = Math.max(2, Math.min(7, Math.round(Math.cbrt(n) / 2))), side = Math.ceil(Math.sqrt(n / layers)), points = [];
    for (let i = 0; i < n; i++) {
      const layer = i % layers, cell = Math.floor(i / layers);
      points.push([((cell % side) / Math.max(side - 1, 1) - 0.5) * 1.36, (layer / (layers - 1) - 0.5) * 1.1, (Math.floor(cell / side) / Math.max(side - 1, 1) - 0.5) * 1.36]);
    }
    return {tip: 0.5, points};
  },
  helix(n, rnd) {
    return {tip: 0.2, points: Array.from({length: n}, (_, i) => {
      const t = n > 1 ? i / (n - 1) : 0.5, a = t * TAU * 1.6 + (i % 2) * Math.PI;
      return [0.55 * Math.cos(a), (t - 0.5) * 1.7, 0.55 * Math.sin(a) + bell(rnd) * 0.02];
    })};
  },
  shells(n, rnd) {
    return {tip: 0.4, points: Array.from({length: n}, (_, i) => {
      const t = (i + 0.5) / n, a = i * 2.399963, r = [0.98, 0.7, 0.4][i % 3], y = 1 - 2 * t, s = Math.sqrt(1 - y * y);
      return [r * s * Math.cos(a), r * y, r * s * Math.sin(a) + bell(rnd) * 0.02];
    })};
  },
  funnel(n, rnd) {
    return {tip: 0.5, points: Array.from({length: n}, (_, i) => {
      const t = ((i + rnd()) / n) ** 0.6, a = i * 2.399963 + t * 5, r = 0.08 + 0.88 * t * t;
      return [r * Math.cos(a), t * 1.5 - 0.85, r * Math.sin(a)];
    })};
  },
  wave(n, rnd) {
    return {tip: 0.75, points: Array.from({length: n}, () => {
      const a = rnd() * TAU, r = Math.sqrt(rnd()), x = r * Math.cos(a), z = r * Math.sin(a);
      return [x, 0.26 * Math.sin(x * 5 + z * 2) * Math.cos(z * 3), z];
    })};
  },
};
const FAMILY = {Qwen: 'galaxy', Gemma: 'gem', 'GPT-OSS': 'gyroscope', Nemotron: 'chips', Nomic: 'helix', Llama: 'wave', Mistral: 'funnel', DeepSeek: 'shells'};
const SPARE = ['shells', 'funnel', 'wave'];
const SHAPE_WORDS = {
  galaxy: 'a spiral galaxy', gem: 'a cut gem', gyroscope: 'nested rings', chips: 'a stack of chips', helix: 'a short helix',
  shells: 'nested shells', funnel: 'a funnel', wave: 'a rippling sheet',
};
const shapeOf = model => FAMILY[model.family] || SPARE[Math.floor(seeded(model.family)() * SPARE.length)];
const dots = count => count ? Math.max(1, Math.round(count / DOT)) : 0;

const sprites = {};
function sprite(color) {
  if (sprites[color]) return sprites[color];
  const image = document.createElement('canvas'), size = image.width = image.height = 48, pen = image.getContext('2d');
  const glow = pen.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  glow.addColorStop(0, '#fff'); glow.addColorStop(0.16, color); glow.addColorStop(0.36, color);
  glow.addColorStop(0.44, color + '55'); glow.addColorStop(1, color + '00');
  pen.fillStyle = glow;
  pen.fillRect(0, 0, size, size);
  return sprites[color] = image;
}

class Portrait {
  /* fill: draw the model as large as the canvas allows. Otherwise its size is comparable with its neighbours. */
  constructor(canvas, model, {fill = false} = {}) {
    Object.assign(this, {canvas, model, fill, angle: 0.5, step: 0, blend: 1, speed: 1, following: false, last: 0, frame: 0});
    const rnd = seeded(model.family + model.total), n = Math.max(3, dots(model.total));
    const shape = SHAPES[shapeOf(model)](n, rnd, model.version);
    const paint = COLORS[model.country] || COLORS[''], bag = paint.bright.flatMap(([color, share]) => Array(share).fill(color));
    // Shared weights sit nearest the middle, so a mixture of experts has a steady lit core.
    const order = shape.points.map((p, i) => [Math.hypot(...p), i]).sort((a, b) => a[0] - b[0]);
    const steady = Math.min(n, dots(model.steady)), moving = dots(model.active - model.steady), away = model.uncensored ? Math.max(3, Math.min(70, Math.round(n * 0.07))) : 0;
    this.points = order.map(([, i], place) => ({
      at: shape.points[i], steady: place < steady, key: rnd(), color: sprite(bag[Math.floor(rnd() * bag.length)]), beat: rnd() * TAU,
      away: place >= n - away ? {phase: rnd(), side: bell(rnd) * 0.3} : null,
    }));
    this.chance = n > steady ? moving / (n - steady) : 1;
    this.dim = sprite(paint.dim);
    this.tip = shape.tip;
    this.n = n;
    this.dust = Array.from({length: dots(model.table)}, () => {
      const y = rnd() * 2 - 1, a = rnd() * TAU, r = 1.02 + rnd() * 0.13, s = Math.sqrt(1 - y * y);
      return [r * s * Math.cos(a), r * y, r * s * Math.sin(a)];
    });
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', describe(model));
    this.tick = this.tick.bind(this);
  }
  lit(point, i, step) {
    const x = Math.sin((i + 1) * 12.9898 + step * 78.233) * 43758.5453;
    return x - Math.floor(x) < this.chance;
  }
  /* A token arrived: hand over to the next set of experts. */
  pulse() { if (this.blend > 0.5) { this.step++; this.blend = 0; } }
  draw() {
    const box = this.canvas.clientWidth, sharp = Math.min(devicePixelRatio || 1, 2), size = Math.round(box * sharp);
    if (!size) return;
    if (this.canvas.width !== size) this.canvas.width = this.canvas.height = size;
    const pen = this.canvas.getContext('2d'), mid = size / 2;
    const radius = size * 0.345 * (this.fill ? 1 : Math.min(1.05, (this.n / 2472) ** 0.24));
    const dot = this.fill ? size * 0.0062 * Math.min(4.2, (2472 / this.n) ** 0.3) : Math.max(size * 0.0082, 1.5 * sharp);
    const ca = Math.cos(this.angle), sa = Math.sin(this.angle), ct = Math.cos(this.tip), st = Math.sin(this.tip);
    const place = ([x, y, z]) => {
      const u = x * ca + z * sa, w = z * ca - x * sa, v = y * ct - w * st, depth = y * st + w * ct, near = 1 / (1 - depth * 0.2);
      return [mid + u * radius * near, mid - v * radius * near, near];
    };
    pen.clearRect(0, 0, size, size);
    pen.globalCompositeOperation = 'lighter';
    pen.fillStyle = '#8fa3b0';
    for (const p of this.dust) {
      const [x, y, near] = place(p), w = dot * 0.5 * near;
      pen.globalAlpha = 0.16 + 0.3 * Math.max(0, near - 0.86);
      pen.fillRect(x - w / 2, y - w / 2, w, w);
    }
    const ease = this.blend * this.blend * (3 - 2 * this.blend), gap = -0.72;
    this.points.forEach((p, i) => {
      let [x, y, near] = place(p.at), fade = 1;
      if (p.away) {
        const t = (p.away.phase + this.angle * 0.55) % 1, far = radius * (0.5 + 1.05 * t), turn = gap + p.away.side * (0.45 + t * 0.55);
        x = mid + far * Math.cos(turn); y = mid + far * Math.sin(turn); near = 1; fade = Math.min(1, (1 - t) * 2.6, t * 5);
      }
      const on = p.steady || this.chance >= 1 ? 1 : (this.lit(p, i, this.step - 1) ? 1 - ease : 0) + (this.lit(p, i, this.step) ? ease : 0);
      if (on < 1 && !p.away) {
        const w = dot * 2 * near;
        pen.globalAlpha = 0.46 * (1 - on) * near;
        pen.drawImage(this.dim, x - w / 2, y - w / 2, w, w);
      }
      const glow = p.away ? fade : on;
      if (glow > 0) {
        const w = dot * (this.chance < 1 && !p.away ? 3.5 : 2.7) * near;
        pen.globalAlpha = glow * (0.8 + 0.2 * Math.sin(p.beat + this.angle * 5));
        pen.drawImage(p.away ? sprite(FREE) : p.color, x - w / 2, y - w / 2, w, w);
      }
    });
    this.ring(pen, mid, radius * 1.29, size, gap);
    pen.globalAlpha = 1;
    pen.globalCompositeOperation = 'source-over';
  }
  ring(pen, mid, radius, size, gap) {
    const parts = this.model.bits, between = Math.min(0.09, 1.2 / parts), open = this.model.uncensored;
    const width = Math.max(size * 0.0065, 1.5), arc = (from, to, r, cx = mid, cy = mid) => { pen.beginPath(); pen.arc(cx, cy, r, from, to); pen.stroke(); };
    pen.lineWidth = width;
    pen.strokeStyle = open ? FREE : '#a9bac3';
    pen.globalAlpha = open ? 0.85 : 0.6;
    const hole = 0.46, start = open ? gap + hole : -Math.PI / 2, span = (open ? TAU - hole * 2 : TAU) / parts;
    for (let i = 0; i < parts; i++) arc(start + i * span + between / 2, start + (i + 1) * span - between / 2, radius);
    if (!open) return;
    [[-0.36, 0.13, 0.06], [-0.12, 0.1, 0.19], [0.14, 0.12, 0.13], [0.36, 0.08, 0.05]].forEach(([turn, long, out], i) => {
      const a = gap + turn, push = radius * out * (1 + 0.05 * Math.sin(this.angle * 3 + i));
      pen.globalAlpha = 0.75;
      arc(a - long / 2 + out, a + long / 2 + out, radius, mid + push * Math.cos(a), mid + push * Math.sin(a));
    });
  }
  tick(now) {
    this.frame = requestAnimationFrame(this.tick);
    const spent = Math.min(now - this.last, 100);
    if (spent < (this.fill ? 15 : 40)) return;
    this.last = now;
    this.angle += spent * 0.00014 * this.speed;
    this.blend = Math.min(1, this.blend + spent / (this.following ? 130 : 520));
    this.wait = (this.wait || 0) + spent;
    if (!this.following && this.wait > 1300) { this.wait = 0; this.pulse(); }
    this.draw();
  }
  start() { if (!this.frame) { this.last = performance.now(); this.frame = requestAnimationFrame(this.tick); } }
  stop() { cancelAnimationFrame(this.frame); this.frame = 0; }
}

const billions = n => n >= 99.5e9 ? `${Math.round(n / 1e9)}B` : n >= 1e9 ? `${(n / 1e9).toFixed(1).replace(/\.0$/, '')}B` : `${Math.round(n / 1e6)}M`;

/* What this picture shows, one plain line per part. The page prints these beside the picture. */
function reading(model) {
  const n = Math.max(3, dots(model.total)), shape = shapeOf(model), mixed = model.active < model.total;
  return [
    ['Dots', `${n.toLocaleString()} dots, one for every 50 million of its ${billions(model.total)} parameters.`],
    ['Bright dots', mixed ? `${dots(model.active)} are lit at a time: ${billions(model.active)} active per token. The middle stays lit; ${model.experts_used} of ${model.experts} experts switch in and out around it.`
      : 'All of them are lit. Every parameter works on every token.'],
    model.table ? ['Grey dust', `${billions(model.table)} parameters of lookup table, stored beside the model and not counted above.`] : null,
    ['Shape', `${SHAPE_WORDS[shape][0].toUpperCase()}${SHAPE_WORDS[shape].slice(1)} marks the ${model.family} family.${shape === 'galaxy' && model.version ? ` ${model.version} arms for version ${model.version}.` : ''}`],
    ['Colour', model.country ? `From the flag of ${model.country === 'US' || model.country === 'AE' ? 'the ' : ''}${model.country_name}, where ${model.maker} is based.` : 'Grey, because the maker’s country is not recorded.'],
    ['Outer ring', `${model.bits} segments for ${model.bits}-bit weights. ${model.uncensored ? 'It is broken and dots escape, because this model’s refusals were reduced.' : 'It is closed: the model is as its maker released it.'}`],
  ].filter(Boolean);
}
function describe(model) {
  return `Picture of ${model.title}. ${reading(model).map(([, line]) => line).join(' ')}`;
}

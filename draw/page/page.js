
const $ = (id) => document.getElementById(id), INK = '#1a1c54', PINK = '#ff3fa4', BLUE = '#0a6cc4', YELLOW = '#ffe52e';
const NAMES = { engineering: 'Cheap and easy to build', environment: 'Least harm to nature', community: 'Far from people' };
const g = unpack(META, new Uint8Array(await new Response(new Blob([Uint8Array.from(atob(PACKED), (c) => c.charCodeAt(0))]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()));
const spot = (k) => [g.ends[k][1] + 0.5, g.ends[k][0] + 0.5], A = spot('south'), B = spot('north'), REACH = 7;
let view = 'engineering', strokes = [], drawing = null, shown = false;
const answers = {}, ideal = (v) => (answers[v] ??= { line: best(g, v), get m() { return (this._m ??= measure(g, this.line)); } });

// The map, printed in three inks. Yellow underneath, blue dots for trees and shade, pink where you can't build.
function print(c, S) {
  const p = c.getContext('2d'), { rows, cols } = g;
  c.width = cols * S; c.height = rows * S;
  p.fillStyle = '#fbfcfa'; p.fillRect(0, 0, c.width, c.height);
  p.globalCompositeOperation = 'multiply';
  for (let r = 0; r < rows; r++) for (let k = 0; k < cols; k++) square(p, r * cols + k, k * S, r * S, S, r, k);
  p.globalCompositeOperation = 'source-over';
}
function square(p, i, x, y, S, r, k) {
  const f = g.flags[i], cover = g.cover[i];
  if (cover === 5 || f & LAKE) { p.fillStyle = BLUE; p.fillRect(x, y, S, S); return; }
  p.fillStyle = cover === 3 ? '#fff27a' : '#fff8b8'; if (cover !== 4) p.fillRect(x, y, S, S);
  const left = k ? g.height[i - 1] : g.height[i], up = r ? g.height[i - g.cols] : g.height[i], shade = Math.max(-1, Math.min(1, (left - g.height[i] + up - g.height[i]) / 26));      // lit from the top left
  const dark = Math.max(0.06, Math.min(1, (g.forest[i] / 100) * 0.42 + 0.14 + shade * 0.5));
  p.fillStyle = '#2f9be0'; p.beginPath(); p.arc(x + S / 2, y + S / 2, S * 0.72 * Math.sqrt(dark), 0, 7); p.fill();
  if (f & WATER) { p.fillStyle = '#0a6cc466'; p.fillRect(x, y, S, S); }
  if (f & BESIDE) { p.fillStyle = INK; p.beginPath(); p.arc(x + S / 2, y + S / 2, S * 0.36, 0, 7); p.fill(); }
  if (!g.open[i]) { p.strokeStyle = PINK; p.lineWidth = S * 0.36; p.beginPath(); p.moveTo(x, y + S); p.lineTo(x + S, y); p.stroke(); p.fillStyle = '#ff3fa455'; p.fillRect(x, y, S, S); }
}
const sheet = document.createElement('canvas'), S = 6;
print(sheet, S);

function render() {
  const c = $('map'), w = c.clientWidth, d = Math.min(3, devicePixelRatio || 1), h = (w * g.rows) / g.cols, u = w / g.cols, p = c.getContext('2d');
  if (c.width !== Math.round(w * d)) { c.width = Math.round(w * d); c.height = Math.round(h * d); }
  p.setTransform(d, 0, 0, d, 0, 0); p.imageSmoothingQuality = 'high'; p.drawImage(sheet, 0, 0, w, h);
  const path = (line, colour, wide) => { p.lineJoin = p.lineCap = 'round'; for (const [col, t] of [['#fff', wide + 5], [colour, wide]]) { p.strokeStyle = col; p.lineWidth = t; p.beginPath(); line.forEach(([x, y], i) => p[i ? 'lineTo' : 'moveTo'](x * u, y * u)); p.stroke(); } };
  if (shown) path(ideal(view).line, PINK, 6);
  const mine = whole();
  if (mine.length > 1) path(mine, INK, 6);
  for (const [x, y] of [A, B]) { p.fillStyle = '#fff'; p.fillRect(x * u - 11, y * u - 11, 22, 22); p.fillStyle = INK; p.fillRect(x * u - 8, y * u - 8, 16, 16); p.fillStyle = YELLOW; p.beginPath(); p.moveTo(x * u + 2, y * u - 7); p.lineTo(x * u - 5, y * u + 1); p.lineTo(x * u - 0.5, y * u + 1); p.lineTo(x * u - 2, y * u + 7); p.lineTo(x * u + 5, y * u - 1.5); p.lineTo(x * u + 0.5, y * u - 1.5); p.fill(); }
  if (!arrived() && mine.length > 1) { const [x, y] = mine.at(-1); p.fillStyle = YELLOW; p.strokeStyle = INK; p.lineWidth = 3; p.beginPath(); p.arc(x * u, y * u, 8, 0, 7); p.fill(); p.stroke(); }
}
const whole = () => [A, ...strokes.flat(), ...(drawing || [])], tip = () => whole().at(-1);
const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) <= REACH, arrived = () => { const t = tip(); return t[0] === B[0] && t[1] === B[1]; };

const say = (t) => { if ($('verdict').textContent !== t) $('verdict').textContent = t; }, km = (x) => (x < 0.05 ? 'none' : `${x.toFixed(x < 10 ? 1 : 0)} km`);
function update() {
  const mine = whole(), m = mine.length > 1 ? measure(g, mine) : null, it = shown || arrived() ? ideal(view).m : null;
  $('rows').replaceChildren(...[['Length', (x) => km(x.km)], ['Through forest', (x) => km(x.forest)], ['Rivers and creeks crossed', (x) => String(x.rivers)], ['Near homes', (x) => km(x.homes)], ['Beside an old line or road', (x) => km(x.beside)], ["Where you can't build", (x) => km(x.blocked)]].map(([t, f]) => { const tr = document.createElement('tr'); for (const x of [t, m ? f(m) : '–', it ? f(it) : '–']) { const td = document.createElement('td'); td.textContent = x; tr.append(td); } return tr; }));
  if (!m) say(shown ? "That's the computer's line. Can you match it?" : 'Start at the bottom and draw to the dam.');
  else if (!arrived()) say(m.blocked > 0.3 ? `Careful, ${km(m.blocked)} of that is closed ground.` : 'Keep going to the dam.');
  else if (m.blocked > 0.3) say(`You made it, but ${km(m.blocked)} crosses ground where you can't build.`);
  else { const more = Math.round((m.cost[view] / it.cost[view] - 1) * 100); say(more <= 0 ? 'You matched the computer. That takes some doing.' : `Yours is ${more}% harder on the ground than the computer's.`); }
  $('show').disabled = shown; $('undo').disabled = !strokes.length; $('again').disabled = !strokes.length && !shown;
  render();
}
function finish() {
  if (!drawing) return;
  if (drawing.length) { const line = tidy([strokes.length ? strokes.at(-1).at(-1) : A, ...drawing], 0.35).slice(1); if (line.length && near(line.at(-1), B)) line[line.length - 1] = B; if (line.length) strokes.push(line); }
  drawing = null; update();
}
const place = (e) => { const b = $('map').getBoundingClientRect(); return [Math.max(0.1, Math.min(g.cols - 0.1, ((e.clientX - b.left) / b.width) * g.cols)), Math.max(0.1, Math.min(g.rows - 0.1, ((e.clientY - b.top) / b.height) * g.rows))]; };
$('map').addEventListener('pointerdown', (e) => { if (arrived()) { strokes = []; shown = false; } $('map').setPointerCapture(e.pointerId); drawing = [place(e)]; if (near(drawing[0], tip()) && drawing.length === 1 && !strokes.length && near(drawing[0], A)) drawing = []; update(); });
$('map').addEventListener('pointermove', (e) => { if (!drawing) return; for (const q of e.getCoalescedEvents?.().length ? e.getCoalescedEvents() : [e]) { const s = place(q), t = tip(); if (Math.hypot(s[0] - t[0], s[1] - t[1]) > 0.5) drawing.push(s); } update(); });
$('map').addEventListener('pointerup', finish); $('map').addEventListener('pointercancel', finish);
$('map').addEventListener('keydown', (e) => { const d = { ArrowUp: [0, -4], ArrowDown: [0, 4], ArrowLeft: [-4, 0], ArrowRight: [4, 0] }[e.key]; if (!d || arrived()) return; e.preventDefault(); const t = tip(); drawing = [[Math.max(0.1, Math.min(g.cols - 0.1, t[0] + d[0])), Math.max(0.1, Math.min(g.rows - 0.1, t[1] + d[1]))]]; finish(); });
$('show').onclick = () => { shown = true; update(); };
$('undo').onclick = () => { strokes.pop(); update(); };
$('again').onclick = () => { strokes = []; shown = false; update(); };

for (const v of VIEWS) { const l = document.createElement('label'), i = document.createElement('input'), s = document.createElement('span'); i.type = 'radio'; i.name = 'view'; i.checked = v === view; s.textContent = NAMES[v]; l.append(i, s); i.onchange = () => { view = v; update(); }; $('view').append(l); }

// The key is printed from real squares of the map.
for (const [name, test] of [['Forest', (i) => g.cover[i] === 0 && g.forest[i] > 90 && g.flags[i] === 0], ['Open land or farms', (i) => g.cover[i] === 3 && g.flags[i] === 0], ['Water', (i) => g.cover[i] === 5], ['River or creek', (i) => g.flags[i] === WATER], ['Old line or road', (i) => g.flags[i] === BESIDE], ["Can't build here", (i) => !g.open[i] && !(g.flags[i] & LAKE) && g.cover[i] === 0 && g.forest[i] < 60 && g.flags[i] === (NOGO | PARK)]]) {
  const c = document.createElement('canvas'), z = 12, p = c.getContext('2d'), i = g.flags.findIndex((_, j) => j > g.cols * 40 && test(j)), s = document.createElement('span');
  c.width = 88; c.height = 60; p.fillStyle = '#fbfcfa'; p.fillRect(0, 0, 88, 60); p.globalCompositeOperation = 'multiply';
  for (let y = 0; y < 5; y++) for (let x = 0; x < 8; x++) square(p, i, x * z, y * z, z, Math.floor(i / g.cols), i % g.cols);
  s.append(c, name); $('key').append(s);
}
const WHO = { engineering: 'builders', environment: 'people protecting nature', community: 'people living nearby' };
$('grudge').replaceChildren(...VIEWS.map((v) => { const d = document.createElement('div'), b = document.createElement('b'); b.textContent = NAMES[v]; d.append(b); for (const o of VIEWS) if (o !== v) { const p = document.createElement('p'), n = document.createElement('span'); n.className = 'big'; n.textContent = `${GRUDGES[v][o]}%`; p.append(n, ` worse, say ${WHO[o]}`); d.append(p); } return d; }));

function tags() { const u = $('map').clientWidth / g.cols; for (const [id, [x, y]] of [['tagA', A], ['tagB', B]]) { $(id).style.top = `${y * u - 16}px`; const w = $(id).offsetWidth; $(id).style.left = `${x * u + 18 + w < g.cols * u ? x * u + 18 : x * u - 18 - w}px`; } }
addEventListener('resize', () => { render(); tags(); }); update(); tags(); document.fonts.ready.then(tags);
globalThis.game = { g, A, B, ideal, set: (s) => { strokes = s; update(); } };

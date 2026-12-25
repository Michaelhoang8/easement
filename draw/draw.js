// Draw your own power line, and see what the computer would have done on the same ground.
export const NOGO = 1, WATER = 2, BESIDE = 4, HOMES = 8, PARK = 16, RESERVE = 32, LAKE = 64;
export const VIEWS = ['engineering', 'environment', 'community'];
const PAD = 3;                                     // squares around each substation that can always be built on

export function unpack(meta, bytes) {
  const n = meta.rows * meta.cols, g = { ...meta, km: meta.metres / 1000 };
  meta.layers.forEach((k, i) => { g[k] = bytes.subarray(i * n, (i + 1) * n); });
  g.open = Uint8Array.from(g.flags, (f, i) => { const r = Math.floor(i / g.cols), c = i % g.cols; return !(f & NOGO) || Object.values(g.ends).some(([er, ec]) => Math.hypot(r - er, c - ec) <= PAD) ? 1 : 0; });
  return g;
}

// Points along a line of [col, row] corners, a tenth of a square apart, each with how much of the line it stands for.
export function* along(line) {
  for (let i = 1; i < line.length; i++) {
    const [x0, y0] = line[i - 1], [x1, y1] = line[i], far = Math.hypot(x1 - x0, y1 - y0), n = Math.max(1, Math.ceil(far * 10));
    if (far) for (let k = 0; k < n; k++) yield [x0 + ((x1 - x0) * (k + 0.5)) / n, y0 + ((y1 - y0) * (k + 0.5)) / n, far / n];
  }
}

export function measure(g, line) {
  const m = { km: 0, blocked: 0, rivers: 0, forest: 0, homes: 0, beside: 0, cost: { engineering: 0, environment: 0, community: 0 } };
  let wet = false, dry = 1;
  for (const [x, y, part] of along(line)) {
    const c = Math.min(g.cols - 1, Math.max(0, Math.floor(x))), r = Math.min(g.rows - 1, Math.max(0, Math.floor(y))), i = r * g.cols + c, f = g.flags[i], km = part * g.km;
    m.km += km;
    if (!g.open[i]) m.blocked += km;
    if (f & WATER) { if (!wet && dry >= 1) m.rivers++; wet = true; dry = 0; } else { wet = false; dry += part; }      // out of the water for a whole square before the next one counts
    m.forest += (km * g.forest[i]) / 100;
    if (f & HOMES) m.homes += km;
    if (f & BESIDE) m.beside += km;
    for (const v of VIEWS) m.cost[v] += (km * g[v][i]) / 16;
  }
  return m;
}

const STEPS = [];
for (let r = -2; r <= 2; r++) for (let c = -2; c <= 2; c++) if ((r || c) && !(r % 2 === 0 && c % 2 === 0)) STEPS.push([r, c, Math.hypot(r, c)]);

// The cheapest way from one substation to the other, trying sixteen directions from every square.
export function best(g, view) {
  const n = g.rows * g.cols, dist = new Float64Array(n).fill(Infinity), from = new Int32Array(n).fill(-1), done = new Uint8Array(n), cost = g[view];
  const start = g.ends.south[0] * g.cols + g.ends.south[1], goal = g.ends.north[0] * g.cols + g.ends.north[1], heap = [[0, start]];
  dist[start] = 0;
  const push = (e) => { let i = heap.push(e) - 1; while (i) { const p = (i - 1) >> 1; if (heap[p][0] <= e[0]) break; heap[i] = heap[p]; i = p; } heap[i] = e; };
  const pop = () => { const top = heap[0], e = heap.pop(); if (heap.length) { let i = 0; for (;;) { let k = 2 * i + 1; if (k >= heap.length) break; if (k + 1 < heap.length && heap[k + 1][0] < heap[k][0]) k++; if (heap[k][0] >= e[0]) break; heap[i] = heap[k]; i = k; } heap[i] = e; } return top; };
  while (heap.length) {
    const [d, i] = pop();
    if (done[i]) continue;
    done[i] = 1;
    if (i === goal) break;
    const r = Math.floor(i / g.cols), c = i % g.cols;
    for (const [dr, dc, far] of STEPS) {
      const R = r + dr, K = c + dc, j = R * g.cols + K;
      if (R < 0 || K < 0 || R >= g.rows || K >= g.cols || !g.open[j] || done[j]) continue;
      if (far > 1.5 && (!g.open[(r + Math.trunc(dr / 2)) * g.cols + c + Math.trunc(dc / 2)] || !g.open[(r + Math.sign(dr)) * g.cols + c + Math.sign(dc)])) continue;      // no jumping a corner of closed ground
      const e = d + (far * (cost[i] + cost[j])) / 2;
      if (e < dist[j]) { dist[j] = e; from[j] = i; push([e, j]); }
    }
  }
  const path = [];
  for (let i = goal; i >= 0; i = from[i]) path.push([(i % g.cols) + 0.5, Math.floor(i / g.cols) + 0.5]);
  return path.length > 1 ? path.reverse() : null;
}

// Fewer corners for a line drawn by hand: drop any that sit within `slack` of a straight run.
export function tidy(line, slack = 0.6) {
  if (line.length < 3) return line;
  const [ax, ay] = line[0], [bx, by] = line.at(-1), l = Math.hypot(bx - ax, by - ay) || 1e-9;
  let far = 0, at = 0;
  for (let i = 1; i < line.length - 1; i++) { const d = Math.hypot(bx - ax, by - ay) < 1e-6 ? Math.hypot(line[i][0] - ax, line[i][1] - ay) : Math.abs((bx - ax) * (ay - line[i][1]) - (ax - line[i][0]) * (by - ay)) / l; if (d > far) { far = d; at = i; } }
  return far <= slack ? [line[0], line.at(-1)] : [...tidy(line.slice(0, at + 1), slack).slice(0, -1), ...tidy(line.slice(at), slack)];
}

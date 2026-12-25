import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { NOGO, VIEWS, WATER, along, best, measure, tidy, unpack } from './draw.js';
import { ground, grudges, page } from './build.mjs';

const g = ground(), start = [g.ends.south[1] + 0.5, g.ends.south[0] + 0.5], end = [g.ends.north[1] + 0.5, g.ends.north[0] + 0.5];
// A small made-up field, 12 x 12, everything costing 1 unless told otherwise.
function field(change = () => {}) {
  const n = 144, layers = ['engineering', 'environment', 'community', 'flags', 'cover', 'height', 'forest'], b = new Uint8Array(n * layers.length);
  b.fill(16, 0, n * 3);
  change((k, r, c, v) => { b[layers.indexOf(k) * n + r * 12 + c] = v; });
  return unpack({ rows: 12, cols: 12, metres: 500, layers, ends: { south: [11, 1], north: [0, 1] } }, b);
}

test('every bit of a line is counted once', () => {
  const line = [[1, 1], [4, 5], [4, 9]];
  assert.ok(Math.abs([...along(line)].reduce((a, [, , p]) => a + p, 0) - 9) < 1e-9);
  assert.ok(Math.abs(measure(field(), line).km - 4.5) < 1e-9);
});

test('rivers, forest and closed ground', () => {
  const f = field((set) => { for (let c = 0; c < 12; c++) { set('flags', 5, c, WATER); set('flags', 8, c, WATER); set('flags', 3, c, NOGO); set('forest', 6, c, 50); } }), m = measure(f, [[6.5, 11.5], [6.5, 0.5]]);
  assert.equal(m.rivers, 2);
  assert.ok(Math.abs(m.forest - 0.25) < 0.03 && Math.abs(m.blocked - 0.5) < 0.05);
});

test('the computer goes round closed ground and takes a cheap road', () => {
  const wall = field((set) => { for (let c = 0; c < 11; c++) set('flags', 6, c, NOGO); }), p = best(wall, 'engineering');
  assert.ok(measure(wall, p).blocked === 0 && p.some(([x]) => x > 11));
  const road = field((set) => { for (let r = 0; r < 12; r++) for (let c = 0; c < 12; c++) if (c !== 5) set('engineering', r, c, 80); });
  assert.ok(best(road, 'engineering').filter(([x]) => x === 5.5).length >= 3);
  assert.equal(best(field((set) => { for (let c = 0; c < 12; c++) set('flags', 6, c, NOGO); }), 'engineering'), null);
});

test('on the real ground nothing drawn at random beats the computer', () => {
  let seed = 5; const rand = () => (seed = (seed * 48271) % 2147483647) / 2147483647 - 0.5;
  for (const v of VIEWS) {
    const line = best(g, v), m = measure(g, line);
    assert.ok(m.blocked === 0 && m.km > 115 && m.km < 160);
    assert.deepEqual([line[0], line.at(-1)], [start, end]);
    for (let n = 0; n < 60; n++) {
      const mine = [start, ...[0.25, 0.5, 0.75].map((t) => [start[0] + (end[0] - start[0]) * t + rand() * 60, start[1] + (end[1] - start[1]) * t]), end], q = measure(g, mine);
      assert.ok(q.blocked > 0 || q.cost[v] > m.cost[v] * 0.99, `${v} ${q.cost[v]} ${m.cost[v]}`);
    }
  }
});

test('each view likes its own line best', () => { const q = grudges(g); for (const v of VIEWS) for (const o of VIEWS) assert.ok(v === o ? q[v][o] === 0 : q[v][o] > 0); });
test('a hand-drawn line loses its wobble and keeps its corners', () => assert.deepEqual(tidy([[0, 0], [1, 0.1], [2, -0.1], [3, 0], [3, 3]]), [[0, 0], [3, 0], [3, 3]]));
test('the committed page is current', () => assert.equal(readFileSync(new URL('../site/draw.html', import.meta.url), 'utf8').replaceAll('\r\n', '\n'), page()));

// Packs the page, the ground and the lettering into one file: node draw/build.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { VIEWS, best, measure, unpack } from './draw.js';

const here = (p) => new URL(p, import.meta.url), text = (p) => readFileSync(here(p), 'utf8').replaceAll('\r\n', '\n');
const font = (n) => readFileSync(here(`../site/fonts/${n}.woff2`)).toString('base64');
export const ground = () => unpack(JSON.parse(text('ground.json')), new Uint8Array(readFileSync(here('ground.bin'))));

// How much worse each view's best line looks to the other two, in percent.
export function grudges(g) {
  const own = Object.fromEntries(VIEWS.map((v) => [v, measure(g, best(g, v))]));
  return Object.fromEntries(VIEWS.map((v) => [v, Object.fromEntries(VIEWS.map((o) => [o, Math.round((own[v].cost[o] / own[o].cost[o] - 1) * 100)]))]));
}

export function page() {
  const packed = gzipSync(readFileSync(here('ground.bin')), { level: 9 });
  packed[9] = 255;                                   // the byte that says which system packed it, so every machine writes the same page
  const put = { FAT: font('syne-latin-800-normal'), TEXT: font('space-grotesk-latin-500-normal'), BOLD: font('space-grotesk-latin-700-normal'), CODE: (text('draw.js') + text('page/page.js')).replaceAll('export ', ''), META: text('ground.json').trim(), GROUND: packed.toString('base64'), GRUDGES: JSON.stringify(grudges(ground())) };
  return text('page/source.html').replace(/@@([A-Z]+)@@/g, (_, k) => { if (!(k in put)) throw new Error(k); return put[k]; });
}

if (process.argv[1]?.endsWith('build.mjs')) { writeFileSync(here('../site/draw.html'), page()); console.log(grudges(ground())); }

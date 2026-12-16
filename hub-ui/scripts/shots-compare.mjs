#!/usr/bin/env node
// Tells two shot folders apart: the check behind "two runs of the same tree give the same pictures" (phase 5 plan D8:
// two runs of the same tree, or a merge against the phase head, must match). Take both folders with
// `shots.mjs --out <dir>` into empty folders, then:
//
//   node scripts/shots-compare.mjs <dirA> <dirB> [--json]
//
// Only the .png files at the top of each folder count (last-run.json, compare.json, strings.json are ignored). Each
// picture is one of six classes:
//   identical     the same name in both, the same bytes
//   same pixels   the same name, other bytes (e.g. an extra metadata chunk), every RGBA pixel equal
//   dither        the same name and size, other pixels, but no channel (R, G, B, A) of any pixel differs by more than
//                 DITHER_MAX: WebKit dithers a gradient surface differently from run to run. Listed, never a failure
//   changed       the same name, other pixels, another size, or a file that does not decode (the safe side)
//   only in A     the name is missing in B
//   only in B     the name is missing in A
// Output: one line per picture that is not identical (changed, only in A, only in B, same pixels, dither), then
// `N identical · S same pixels · D dither · C changed · A only in A · B only in B`. --json also writes <dirB>/compare.json.
// Exit codes: 0 when nothing is changed or missing (same-pixel and dither pairs pass), 1 when something is, 2 on a usage error
// (argument count, unknown flag, a path that is no folder, no PNG in either folder: a run that wrote nowhere must not
// pass). A browser (WebKit) is started only when a byte-different pair has to be decoded.
import { readFileSync, readdirSync, realpathSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// Names of the .png files in two lists, each result sorted.
export function pairFiles(namesA, namesB) {
  const pngs = (names) => names.filter((n) => n.endsWith('.png')).sort();
  const a = pngs(namesA);
  const b = pngs(namesB);
  const inB = new Set(b);
  const inA = new Set(a);
  return { both: a.filter((n) => inB.has(n)), onlyInA: a.filter((n) => !inB.has(n)), onlyInB: b.filter((n) => !inA.has(n)) };
}

// The most a channel of a pixel may differ for a byte-different pair to count as dither, not as a change. WebKit dithers
// a gradient surface (a fade, a wash) non-deterministically, even on an idle machine: two shots of one tree differ in
// a level or two on those pixels. A real change in phase 6 (a word, a layout shift, a tone token, a dimmed row) moves
// pixels by far more than 2 levels.
export const DITHER_MAX = 2;

// sameBytes(name) -> boolean; pixelDiff(name) -> null (same pixels), a note saying how the pair differs (changed), or
// { dither: note } (every differing channel within DITHER_MAX). pixelDiff runs only for pairs whose bytes differ.
export async function classify(paired, sameBytes, pixelDiff) {
  const identical = [];
  const samePixels = [];
  const dither = [];
  const changed = [];
  for (const name of paired.both) {
    if (await sameBytes(name)) { identical.push(name); continue; }
    const note = await pixelDiff(name);
    if (note === null) samePixels.push(name);
    else if (typeof note === 'object') dither.push({ name, note: note.dither });
    else changed.push({ name, note });
  }
  return { identical, samePixels, dither, changed, onlyInA: paired.onlyInA, onlyInB: paired.onlyInB };
}

// Runs in the page: both pictures arrive as base64, become bitmaps through Blobs (a Blob never taints a canvas) and are
// compared in strips of at most 1024 rows, so a 2560 × 24 000 gallery shot never sits whole in memory.
async function comparePictures([b64A, b64B]) {
  const STRIP = 1024;
  const load = (b64) => {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return createImageBitmap(new Blob([bytes], { type: 'image/png' }));
  };
  let bmpA;
  let bmpB;
  try {
    bmpA = await load(b64A);
    bmpB = await load(b64B);
    if (bmpA.width !== bmpB.width || bmpA.height !== bmpB.height) {
      return { sizeA: [bmpA.width, bmpA.height], sizeB: [bmpB.width, bmpB.height], differ: null };
    }
    const { width, height } = bmpA;
    const make = () => Object.assign(document.createElement('canvas'), { width, height: Math.min(STRIP, height) }).getContext('2d', { willReadFrequently: true });
    const ctxA = make();
    const ctxB = make();
    let differ = 0;
    let maxDelta = 0;
    for (let y = 0; y < height; y += STRIP) {
      const rows = Math.min(STRIP, height - y);
      const strip = (ctx, bmp) => {
        ctx.clearRect(0, 0, width, STRIP);
        ctx.drawImage(bmp, 0, -y);
        return new Uint32Array(ctx.getImageData(0, 0, width, rows).data.buffer);
      };
      const pa = strip(ctxA, bmpA);
      const pb = strip(ctxB, bmpB);
      const ba = new Uint8Array(pa.buffer);
      const bb = new Uint8Array(pb.buffer);
      for (let i = 0; i < pa.length; i++) {
        if (pa[i] === pb[i]) continue;
        differ++;
        for (let c = i * 4; c < i * 4 + 4; c++) maxDelta = Math.max(maxDelta, Math.abs(ba[c] - bb[c]));
      }
    }
    return { sizeA: [width, height], sizeB: [width, height], differ, maxDelta };
  } catch (e) {
    return { error: String(e?.message ?? e) };
  } finally {
    bmpA?.close();
    bmpB?.close();
  }
}

// Both folders must exist and be folders (the CLI checks). Lists them (top level), compares bytes, decodes only the
// byte-different pairs, in one lazily started WebKit page.
export async function compareDirs(dirA, dirB) {
  const a = resolve(dirA);
  const b = resolve(dirB);
  const files = (dir) => readdirSync(dir, { withFileTypes: true }).filter((e) => e.isFile()).map((e) => e.name);
  const paired = pairFiles(files(a), files(b));
  const sameBytes = (name) => {
    const [fa, fb] = [join(a, name), join(b, name)];
    return statSync(fa).size === statSync(fb).size && readFileSync(fa).equals(readFileSync(fb));
  };
  let browser;
  let page;
  const pixelDiff = async (name) => {
    if (!page) {
      const { webkit } = await import('playwright');
      browser = await webkit.launch();
      page = await browser.newPage();
    }
    const r = await page.evaluate(comparePictures, [readFileSync(join(a, name)).toString('base64'), readFileSync(join(b, name)).toString('base64')]);
    if (r.error) return `cannot decode: ${r.error}`;
    if (r.differ === null) return `size ${r.sizeA.join('×')} → ${r.sizeB.join('×')}`;
    if (r.differ === 0) return null;
    const note = `${r.differ} px differ`;
    return r.maxDelta <= DITHER_MAX ? { dither: `${note}, by at most ${r.maxDelta}` } : `${note}, by up to ${r.maxDelta}`;
  };
  try {
    return { a, b, ...(await classify(paired, sameBytes, pixelDiff)) };
  } finally {
    await browser?.close();
  }
}

function usage(message) {
  console.error(`shots-compare: ${message}`);
  process.exit(2);
}

async function main(argv) {
  const dirs = [];
  let json = false;
  for (const k of argv) {
    if (k === '--json') json = true;
    else if (k.startsWith('--')) usage(`unknown argument ${k}`);
    else dirs.push(k);
  }
  if (dirs.length !== 2) usage('usage: shots-compare.mjs <dirA> <dirB> [--json]');
  for (const d of dirs) {
    let isDir = false;
    try { isDir = statSync(d).isDirectory(); } catch { /* missing */ }
    if (!isDir) usage(`not a folder: ${d}`);
  }
  const r = await compareDirs(dirs[0], dirs[1]);
  const counts = { identical: r.identical.length, samePixels: r.samePixels.length, dither: r.dither.length, changed: r.changed.length, onlyInA: r.onlyInA.length, onlyInB: r.onlyInB.length };
  if (Object.values(counts).every((n) => n === 0)) usage(`no PNG files in ${dirs[0]} or ${dirs[1]}`);
  for (const c of r.changed) console.log(`changed     ${c.name}  ${c.note}`);
  for (const n of r.onlyInA) console.log(`only in A   ${n}`);
  for (const n of r.onlyInB) console.log(`only in B   ${n}`);
  for (const n of r.samePixels) console.log(`same pixels ${n}`);
  for (const d of r.dither) console.log(`dither      ${d.name}  ${d.note}`);
  console.log(`${counts.identical} identical · ${counts.samePixels} same pixels · ${counts.dither} dither · ${counts.changed} changed · ${counts.onlyInA} only in A · ${counts.onlyInB} only in B`);
  if (json) {
    const doc = { a: r.a, b: r.b, counts, samePixels: r.samePixels, dither: r.dither, changed: r.changed, onlyInA: r.onlyInA, onlyInB: r.onlyInB };
    writeFileSync(join(r.b, 'compare.json'), JSON.stringify(doc, null, 1));
  }
  process.exit(counts.changed || counts.onlyInA || counts.onlyInB ? 1 : 0);
}

// Only when run as a script (not when the test imports it). Compared by real path: Node reports the main module's
// import.meta.url as its real path, so a call through a symlink must not skip the CLI and exit 0 as a silent pass.
if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));

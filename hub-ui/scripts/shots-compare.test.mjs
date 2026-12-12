// shots-compare.mjs: the pure parts (pairFiles, classify) and the CLI end to end on small PNGs the test writes itself.
// The end-to-end runs go through the real WebKit decode path.
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import zlib from 'node:zlib';
import { afterAll, describe, expect, it, vi } from 'vitest';
import { classify, pairFiles } from './shots-compare.mjs';

const script = join(dirname(fileURLToPath(import.meta.url)), 'shots-compare.mjs');
const tmp = mkdtempSync(join(tmpdir(), 'shots-compare-'));
afterAll(() => rmSync(tmp, { recursive: true, force: true }));

// 8-bit RGBA PNG, every pixel opaque. `pixel(x, y)` -> [r, g, b]; `text` adds a tEXt chunk before IEND.
function png(w, h, pixel = () => [10, 20, 30], text = false) {
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type, 'latin1'), data]);
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(zlib.crc32(body));
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr.set([8, 6, 0, 0, 0], 8);
  const raw = Buffer.alloc((w * 4 + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) raw.set([...pixel(x, y), 255], y * (w * 4 + 1) + 1 + x * 4);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', ihdr), chunk('IDAT', zlib.deflateSync(raw)),
    ...(text ? [chunk('tEXt', Buffer.from('k\0v', 'latin1'))] : []), chunk('IEND', Buffer.alloc(0)),
  ]);
}

function folders(name, a, b) {
  const dirs = [join(tmp, name, 'a'), join(tmp, name, 'b')];
  [a, b].forEach((files, i) => {
    mkdirSync(dirs[i], { recursive: true });
    for (const [f, data] of Object.entries(files)) writeFileSync(join(dirs[i], f), data);
  });
  return dirs;
}
const run = (...args) => spawnSync(process.execPath, [script, ...args], { encoding: 'utf8' });

describe('pairFiles', () => {
  it('keeps only .png names, sorted, split into both / only in A / only in B', () => {
    const r = pairFiles(['z.png', 'a.png', 'last-run.json', 'only-a.png', 'strings.json'], ['compare.json', 'a.png', 'z.png', 'b.png', 'notes.txt']);
    expect(r).toEqual({ both: ['a.png', 'z.png'], onlyInA: ['only-a.png'], onlyInB: ['b.png'] });
  });
});

describe('classify', () => {
  it('never decodes an identical pair, and sorts the others by what pixelDiff says', async () => {
    const pixelDiff = vi.fn(async (name) => ({ same: null, diff: '3 px differ' })[name.replace('.png', '')]);
    const sameBytes = (name) => name === 'ident.png';
    const r = await classify({ both: ['ident.png', 'same.png', 'diff.png'], onlyInA: ['a.png'], onlyInB: ['b.png'] }, sameBytes, pixelDiff);
    expect(pixelDiff.mock.calls.map((c) => c[0])).toEqual(['same.png', 'diff.png']);
    expect(r).toEqual({ identical: ['ident.png'], samePixels: ['same.png'], changed: [{ name: 'diff.png', note: '3 px differ' }], onlyInA: ['a.png'], onlyInB: ['b.png'] });
  });
});

describe('shots-compare CLI', () => {
  it('tells identical, same pixels, changed, other size, undecodable and one-sided files apart', () => {
    const tall = (changed) => png(4, 1500, (x, y) => (changed && x === 2 && y === 1200 ? [200, 0, 0] : [10, 20, 30]));
    const [a, b] = folders('mixed', {
      'ident.png': png(4, 4), 'same.png': png(4, 4), 'tall.png': tall(false), 'size.png': png(4, 4), 'bad.png': png(4, 4),
      'only-a.png': png(4, 4), 'last-run.json': '{}',
    }, {
      'ident.png': png(4, 4), 'same.png': png(4, 4, undefined, true), 'tall.png': tall(true), 'size.png': png(4, 5), 'bad.png': Buffer.from('not a png'),
      'only-b.png': png(4, 4), 'last-run.json': '{}',
    });
    const r = run(a, b, '--json');
    expect(r.status).toBe(1);
    expect(r.stdout).toContain('1 identical · 1 same pixels · 3 changed · 1 only in A · 1 only in B');
    expect(r.stdout).not.toContain('ident.png');
    expect(r.stdout).toMatch(/changed {5}tall\.png {2}1 px differ/);
    expect(r.stdout).toMatch(/changed {5}size\.png {2}size 4×4 → 4×5/);
    expect(r.stdout).toMatch(/changed {5}bad\.png {2}cannot decode/);
    expect(r.stdout).toMatch(/only in A {3}only-a\.png/);
    expect(r.stdout).toMatch(/only in B {3}only-b\.png/);
    expect(r.stdout).toMatch(/same pixels same\.png/);
    const doc = JSON.parse(readFileSync(join(b, 'compare.json'), 'utf8'));
    expect(doc.a).toBe(a);
    expect(doc.b).toBe(b);
    expect(doc.counts).toEqual({ identical: 1, samePixels: 1, changed: 3, onlyInA: 1, onlyInB: 1 });
    expect(doc.samePixels).toEqual(['same.png']);
    expect(doc.changed.map((c) => c.name)).toEqual(['bad.png', 'size.png', 'tall.png']);
    expect(doc.changed.find((c) => c.name === 'tall.png').note).toBe('1 px differ');
    expect(doc.onlyInA).toEqual(['only-a.png']);
    expect(doc.onlyInB).toEqual(['only-b.png']);
  }, 60_000);

  it('passes (exit 0) when only identical and same-pixel pairs are left', () => {
    const [a, b] = folders('pass', { 'ident.png': png(4, 4), 'same.png': png(4, 4) }, { 'ident.png': png(4, 4), 'same.png': png(4, 4, undefined, true) });
    const r = run(a, b);
    expect(r.stdout).toContain('1 identical · 1 same pixels · 0 changed · 0 only in A · 0 only in B');
    expect(r.status).toBe(0);
  }, 60_000);

  it('exits 2 with a "shots-compare: " message on a usage error', () => {
    const [full, empty] = folders('usage', { 'a.png': png(4, 4) }, {});
    const [empty2] = folders('usage2', {}, {});
    const missing = join(tmp, 'no-such-folder');
    const cases = [[[full, missing], missing], [[empty, empty2], 'no PNG files'], [[full, full, '--jsn'], '--jsn'], [[full], 'usage']];
    for (const [args, text] of cases) {
      const r = run(...args);
      expect(r.status, args.join(' ')).toBe(2);
      expect(r.stderr.startsWith('shots-compare: ')).toBe(true);
      expect(r.stderr).toContain(text);
    }
  }, 60_000);
});

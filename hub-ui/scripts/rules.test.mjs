// The glue of rules.mjs a run is made of: the rendered pass of one shot and the three ends of a run (attribute sites,
// the baseline, the mounted rule). Importing rules.mjs runs nothing (it only runs as a script); a fake page stands in
// for the browser. The usage errors are in rules-args.test.mjs.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { baselineEnd, mountedEnd, poolInPage, renderedPass, renderedScript, sitesEnd } from './rules.mjs';
import { emptyMounts } from './logic/mount-plugin.mjs';
import { emptySeen } from './logic/baseline.mjs';
import { root } from './shot-lib.mjs';

let lines;
beforeEach(() => { lines = []; vi.spyOn(console, 'log').mockImplementation((l) => lines.push(l)); });
afterEach(() => vi.restoreAllMocks());

const tally = (over = {}) => ({ traced: 0, fresh: 0, stale: 0, bySite: 0, byPayload: 0, foreign: 0, foreignAt: null, ms: 0, ...over });
const state = (over = {}) => ({
  a: { page: 'p', only: null, writeRendered: false }, baseline: { pages: {}, errors: [] },
  sets: { app: { fixed: {}, meaning: {}, files: new Set(['src/pages/p/F.svelte']), tags: new Set() }, dev: null },
  seen: {}, incomplete: new Set(), unsafe: new Set(), tally: tally(), ...over,
});

describe('sitesEnd', () => {
  it('fails once, with one line, when attributes were seen and none matched by its site; it keeps every page out of the baseline', () => {
    const s = state({ tally: tally({ foreign: 2500, foreignAt: '/other/hub-ui/src/App.svelte:1:0', byPayload: 2500 }) });
    expect(sitesEnd(s, ['p', 'q'])).toBe(1);
    expect(lines).toHaveLength(1);
    expect(lines[0]).toContain('/other/hub-ui/src/App.svelte:1:0');
    expect(lines[0]).toContain(root);
    expect([...s.unsafe]).toEqual(['p', 'q']);
  });

  it('says nothing when some attribute was judged by its site, or none named a foreign file', () => {
    const matched = state({ tally: tally({ bySite: 3, foreign: 2 }) });
    expect(sitesEnd(matched, ['p'])).toBe(0);
    expect(sitesEnd(state({ tally: tally() }), ['p'])).toBe(0);
    expect(lines).toEqual([]);
    expect(matched.unsafe.size).toBe(0);
  });
});

describe('baselineEnd', () => {
  const old = { pages: { p: { strings: ['gone'], attrs: [], lists: [] } }, errors: [] };

  it('judges a baseline entry no render job saw stale on a whole-page run', () => {
    const s = state({ baseline: old, seen: { p: emptySeen() } });
    expect(baselineEnd(s, ['p'], ['p'], 'unused.json')).toBe(1);
    expect(lines[0]).toMatch(/^FAIL p rendered: stale strings entry: gone/);
    expect(s.tally.stale).toBe(1);
  });

  it('judges nothing stale on an --only run or for a page with a render job that did not open', () => {
    expect(baselineEnd(state({ a: { page: 'p', only: ['x'], writeRendered: false }, baseline: old, seen: {} }), ['p'], ['p'], 'u.json')).toBe(0);
    expect(baselineEnd(state({ baseline: old, incomplete: new Set(['p']) }), ['p'], ['p'], 'u.json')).toBe(0);
    expect(lines).toEqual([]);
  });

  it('judges a page the run did not name stale only on a run without --page', () => {
    const ghost = { pages: { gone: { strings: ['x'], attrs: [], lists: [] } }, errors: [] };
    const full = state({ a: { page: null, only: null, writeRendered: false }, baseline: ghost });
    expect(baselineEnd(full, [], ['p'], 'u.json')).toBe(1);
    expect(lines).toEqual(['FAIL gone rendered: stale page']);
  });

  it('refuses to write the baseline of a page with an unsafe or incomplete run, and says why', () => {
    const w = { page: 'p', only: null, writeRendered: true };
    expect(baselineEnd(state({ a: w, unsafe: new Set(['p']) }), ['p'], ['p'], '/nonexistent/never-written.json')).toBe(1);
    expect(lines[0]).toContain('a site mismatch or a checker miss');
    lines.length = 0;
    expect(baselineEnd(state({ a: w, incomplete: new Set(['p']) }), ['p'], ['p'], '/nonexistent/never-written.json')).toBe(1);
    expect(lines[0]).toContain('a shot did not open or its check threw');
  });
});

describe('mountedEnd', () => {
  it('judges nothing on a page or shot subset: one info line, no exit', () => {
    const mounts = emptyMounts();
    expect(mountedEnd({ page: 'p', only: null }, mounts, ['p'], ['p'])).toBe(0);
    expect(mountedEnd({ page: null, only: ['x'] }, mounts, ['p'], ['p'])).toBe(0);
    expect(lines).toHaveLength(2);
    expect(lines[0]).toMatch(/^mounted: 0 components in these shots \(judged on a full run only\)$/);
  });

  it('judges a full run: components no shot mounted fail it', () => {
    expect(mountedEnd({ page: null, only: null }, emptyMounts(), ['p'], ['p'])).toBe(1);
  });
});

describe('renderedPass', () => {
  // a page whose in-page pass answers `res`; `seenArg` keeps what Node sent in
  const fakePage = (res, seenArg = {}) => ({
    addScriptTag: async () => undefined,
    evaluate: async (fn, arg) => { Object.assign(seenArg, arg); return res; },
  });
  const res = (over = {}) => ({ problems: [], unknown: [], bySite: 0, byPayload: 0, ...over });
  const shot = { name: 's', page: 'p' };

  it('sends the checkout root to the page, so a site there is read as a hub-ui-relative path', async () => {
    const sent = {};
    await renderedPass(state(), fakePage(res(), sent), shot, 's@1280');
    expect(sent.root).toBe(root);
  });

  it('counts an attribute whose site is a file the source scan never read, and prints no line for it', async () => {
    const s = state();
    const unknown = [{ key: '/other/src/App.svelte:3:1', where: 'row', name: 'tone', own: true }];
    expect(await renderedPass(s, fakePage(res({ unknown })), shot, 's@1280')).toEqual([]);
    expect(s.tally.foreign).toBe(1);
    expect(s.tally.foreignAt).toBe('/other/src/App.svelte:3:1');
    expect(s.unsafe.size).toBe(0);
  });

  it('prints a checker miss in a file it did read, and keeps that page out of the baseline', async () => {
    const s = state();
    const unknown = [{ key: 'src/pages/p/F.svelte:3:1', where: 'row', name: 'tone', own: true }];
    const out = await renderedPass(s, fakePage(res({ unknown })), shot, 's@1280');
    expect(out).toHaveLength(1);
    expect(out[0]).toMatch(/^FAIL s@1280 rendered: row: no data-tone at src\/pages\/p\/F.svelte:3:1/);
    expect(s.unsafe.has('p')).toBe(true);
  });

  it('prints a site mismatch, and an untraced problem unless the baseline is being written', async () => {
    const problems = [
      { kind: 'attr', where: 'row', name: 'tone', value: 'good', site: true, detail: 'data-tone="good", but its site writes "warn"' },
      { kind: 'string', where: 'h1', detail: 'text "Hello" is in neither the source nor the payload', text: 'Hello' },
    ];
    const s = state();
    const out = await renderedPass(s, fakePage(res({ problems })), shot, 's@1280');
    expect(out).toHaveLength(2);
    expect(out[0]).toBe('FAIL s@1280 rendered: row: data-tone="good", but its site writes "warn"');
    expect(s.tally.fresh).toBe(1);
    const w = state({ a: { page: 'p', only: null, writeRendered: true } });
    const writing = await renderedPass(w, fakePage(res({ problems })), shot, 's@1280');
    expect(writing).toHaveLength(1);   // the mismatch only: the untraced string is collected for the baseline
    expect(w.seen.p.strings.size).toBe(1);
  });

  it('marks the page incomplete when the in-page pass throws', async () => {
    const s = state();
    const page = { addScriptTag: async () => undefined, evaluate: async () => { throw new Error('boom\nstack'); } };
    expect(await renderedPass(s, page, shot, 's@1280')).toEqual(['FAIL s@1280 rendered: error: boom']);
    expect(s.incomplete.has('p')).toBe(true);
  });
});

// A gallery shot has no bridge call to record: the props are what the fake's builders made, logged by
// src/lib/dev/galleryWords.ts to `window.__fakeBuilt`. They join that shot's pool, the way a recorded answer does.
describe('the pool of a shot', () => {
  const win = {
    __fakeCalls: [{ method: 'a', args: [], answer: { x: 1 } }, { method: 'b', args: [], answer: '[hidden]' }, { method: 'c', args: [] }],
    __fakeEvents: [{ type: 'E' }],
    __fakeBuilt: [{ line_text: 'Imported 1,240 files.' }],
  };

  it('is the recorded answers and events, and for a gallery shot what the gallery built', () => {
    expect(poolInPage(win, false)).toEqual([{ x: 1 }, { type: 'E' }]);
    expect(poolInPage(win, true)).toEqual([{ x: 1 }, { type: 'E' }, { line_text: 'Imported 1,240 files.' }]);
    expect(poolInPage({}, true)).toEqual([]);
  });

  it('reaches the page: the injected script carries the pool function, and the gallery flag follows the route', async () => {
    expect(renderedScript).toContain('__fakeBuilt');
    const sentFor = async (route) => {
      const sent = {};
      const page = { addScriptTag: async () => undefined, evaluate: async (fn, arg) => { Object.assign(sent, arg); return { problems: [], unknown: [], bySite: 0, byPayload: 0 }; } };
      const sets = { app: { fixed: {}, meaning: {}, files: new Set(), tags: new Set() }, dev: { fixed: {}, meaning: {}, files: new Set(), tags: new Set() } };
      await renderedPass(state({ sets }), page, { name: 's', page: 'p', route }, 's@1280');
      return sent.gallery;
    };
    expect(await sentFor('#/dev/gallery')).toBe(true);
    expect(await sentFor('#/library')).toBe(false);
    expect(await sentFor(undefined)).toBe(false);
  });

  it('is fed only from src/lib/dev: no other source file reads the log or imports galleryWords', () => {
    const src = join(root, 'src');
    const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));
    const outside = walk(src).map((f) => relative(src, f))
      .filter((f) => /\.(ts|svelte)$/.test(f) && !f.startsWith(join('lib', 'dev')))
      .filter((f) => /__fakeBuilt|galleryWords/.test(readFileSync(join(src, f), 'utf8')));
    expect(outside).toEqual([]);
  });
});

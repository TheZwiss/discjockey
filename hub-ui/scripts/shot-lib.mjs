// Shared by shots.mjs (pictures) and rules.mjs (rule checker): which shots exist, how a shot is opened at a window
// size, and the steps that bring the page into the state to show.
//
// Shots come from src/pages/<page>/shots.json (base: src/lib/dev/shots.json):
//   [{ "name": "todo-weak-selected", "route": "#/todo?track=t2", "scenario": "normal", "query": { "speed": "5" },
//      "steps": [{ "click": "[data-test=wrong-song]" }, { "wait": "[data-test=candidates]" }, { "sleep": 300 },
//                { "press": "Escape" }, { "fill": ["input[type=search]", "gimme"] }, { "resize": [1100, 700] }],
//      "mockup": "todo.html", "mockupClip": null }]
// Steps also take { "rightclick": selector } (opens a right-click menu), { "hover": selector }, { "eval": "js" } and
// { "advance": ms } (the page's fixed clock moves forward by ms: for a countdown that has to be seen counting) and
// { "reveal": selector } (waits until every running finite animation has finished, then scrolls the element into view
// as ListRow does on mount, block "nearest": for a page that revealed its selected row while the foot was still growing,
// which left the scroll wherever the animation had got to).
// Optional shot keys: "prefs": { "shell.form.other": "rail" } (UI prefs seeded into localStorage, without the app's
// "discjockey." prefix, right after the per-shot clear: a shot can start with the folded sidebar, a wider browser column
// or an open inspector; a shot without it starts from the defaults: Library rail, other pages full),
// "mockupState": "dashboard-rail" (with "mockup": the state's hash, read by shots.mjs --compare: it loads
// <mockup>#<state>, waits for [data-win] and clips it) and "mockupScale": 1 (the mockup's size in the comparison; 1
// for library-layout.html, which is drawn at real size; 1.15 is the default for the older, smaller mockups),
// "each": "section" (also one PNG per matching element), "width"/"height" (a window of its own: with a
// width the shot is taken once, at that size; a height alone keeps the widths up to 1280, see sizesFor), "settle": ms (default 250), "fullPage": true,
// "reducedMotion": "reduce".
// Every entry also declares what the bridge did for it, exactly one of "reads": ["sidebar", "job_status", ...] (the
// bridge reads the shot makes: written by scripts/shots-reads.mjs from the fake's call log, checked by rules.mjs) or
// "view": "layout" (a ViewReason of src/lib/view.ts, by hand, only for a shot that reads nothing); a vitest holds every
// entry to it (scripts/logic/shots-declared.test.mjs).
//
// Every shot context runs at FIXED_NOW in SHOT_TIME_ZONE: Date.now() and new Date() return that instant (timers,
// requestAnimationFrame and performance.now keep running), so two runs of the same tree print the same times and give
// the same PNG bytes. A script that opens shots must get its context from newShotContext. startServer (the fake dev
// server on a free port) lives here too, and so does collectText (every string a shot shows, for strings.mjs and the
// rendered-strings check).
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { availableParallelism, tmpdir } from 'node:os';
import { createHash } from 'node:crypto';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';

const here = dirname(fileURLToPath(import.meta.url));
export const root = resolve(here, '..');

// Window sizes the design system is checked at (spec §9): the minimum, the usual, a large display.
export const SIZES = { min: [1100, 700], default: [1280, 800], large: [2560, 1440] };

// "min,default" or "1280x800,1100x700" -> [{ w, h }]; no value means all three.
export function parseSizes(value) {
  const parts = value ? value.split(',').map((p) => p.trim()).filter(Boolean) : Object.keys(SIZES);
  return parts.map((p) => {
    if (SIZES[p]) return { w: SIZES[p][0], h: SIZES[p][1] };
    const m = /^(\d+)x(\d+)$/.exec(p);
    if (!m) throw new Error(`Unknown size "${p}": use ${Object.keys(SIZES).join(', ')} or <w>x<h>`);
    return { w: Number(m[1]), h: Number(m[2]) };
  });
}

// A shot with its own width is taken once, at that size. A shot with only a height (a tall page such as the gallery)
// keeps each chosen size's width up to 1280 at that height: 1100 is where samples reflow, and above 1280 a capped
// page shows nothing new on a far larger canvas. The others run at every chosen size.
export function sizesFor(shot, sizes) {
  if (shot.width) return [{ w: shot.width, h: shot.height ?? 800 }];
  if (!shot.height) return sizes;
  const narrow = sizes.filter((s) => s.w <= 1280).map((s) => ({ w: s.w, h: shot.height }));
  return narrow.length ? narrow : [{ w: 1280, h: shot.height }];
}

// The one job of a shot that runs the pass of the rendered and reads rules: its 1280-wide size, else its only size.
// Strings and reads come from the payload, not from the width, so one size is enough.
export function renderSize(shot) {
  const sizes = sizesFor(shot, parseSizes(null));
  return sizes.find((s) => s.w === 1280) ?? sizes[0];
}

export function pageNames() {
  return ['base', ...readdirSync(join(root, 'src/pages'), { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name)];
}
// The shots.json of a page (`base` is the gallery and shell shots in src/lib/dev).
export function shotFile(page) {
  return page === 'base' ? join(root, 'src/lib/dev/shots.json') : join(root, 'src/pages', page, 'shots.json');
}
// pages: names to read; only: one or several shot names (array) or null.
export function loadShots(pages, only = null) {
  const shots = [];
  for (const p of pages) {
    const f = shotFile(p);
    if (!existsSync(f)) continue;
    for (const s of JSON.parse(readFileSync(f, 'utf8'))) shots.push({ ...s, page: p });
  }
  return only ? shots.filter((s) => only.includes(s.name)) : shots;
}

// Scrolls and their events. Moving a scroller (a scrollIntoView, an element's scrollTop, a layout shift) changes its
// position at once, but WebKit delivers the scroll event later, on its own timer (100 to 300 ms when several pages share
// the browser), not with a frame. A step that clicks in between runs before the event: the click opens a menu, the late
// event reaches it and the menu, which closes on any scroll, is gone (and a page's own scroll set at mount, such as the
// Gallery's lists, comes after the page said it was ready). So a shot never goes on while a moved scroller has not
// announced itself. Two parts: `trackScrolls` is an init script that notes every scroll the page's own code makes
// (scrollTop, scrollTo, scrollIntoView ...) as "expected" until its event is heard; afterScrollEvents also compares the
// scrollers before and after a step (the ones Playwright or the layout moved) and waits for all of them, 2 s at most (a
// scroller moved and moved back sends no event).
export const trackScrolls = () => {
  const pending = new Set();
  const key = (el) => (el === document.scrollingElement || el === document.documentElement || el === document.body ? document : el);
  const here = (el) => (el === document ? [scrollX, scrollY] : [el.scrollLeft, el.scrollTop]);
  window.addEventListener('scroll', (e) => pending.delete(e.target), true);
  const scrollable = (el) => el.scrollHeight > el.clientHeight || el.scrollWidth > el.clientWidth;
  const around = (el) => { const out = [document]; for (let n = el; n; n = n.parentElement) if (scrollable(n)) out.push(key(n)); return out; };
  // runs `act`; whatever it moved of `els` is expected to announce itself
  const watching = (els, act) => {
    const was = els.map(here);
    const r = act();
    els.forEach((el, i) => { const now = here(el); if (now[0] !== was[i][0] || now[1] !== was[i][1]) pending.add(el); });
    return r;
  };
  const wrap = (proto, name, scope) => {
    const orig = proto[name];
    proto[name] = function (...args) { return watching(scope(this), () => orig.apply(this, args)); };
  };
  for (const name of ['scrollIntoView', 'scrollTo', 'scroll', 'scrollBy']) wrap(Element.prototype, name, (el) => (name === 'scrollIntoView' ? around(el) : [key(el)]));
  for (const name of ['scrollTo', 'scroll', 'scrollBy']) wrap(window, name, () => [document]);
  for (const name of ['scrollTop', 'scrollLeft']) {
    const d = Object.getOwnPropertyDescriptor(Element.prototype, name);
    Object.defineProperty(Element.prototype, name, { ...d, set(v) { watching([key(this)], () => d.set.call(this, v)); } });
  }
  window.__scrolls = {
    pending,
    // note where every scroller is; `moved()` adds the ones that are elsewhere now to the expected ones
    snapshot() {
      const els = [document.scrollingElement, ...document.querySelectorAll('*')].filter((el) => el && scrollable(el)).map(key);
      const was = new Map(els.map((el) => [el, here(el)]));
      return () => { for (const [el, p] of was) { const now = here(el); if (now[0] !== p[0] || now[1] !== p[1]) pending.add(el); } };
    },
    async idle(ms = 2000) {
      const t0 = performance.now();
      while (pending.size && performance.now() - t0 < ms) await new Promise((r) => setTimeout(r, 16));
      pending.clear();
    },
  };
};

// Runs `step()`, then waits until every scroller that moved (by the page's own code, or during the step) has announced it.
export async function afterScrollEvents(page, step) {
  const handle = await page.evaluateHandle(() => window.__scrolls?.snapshot()).catch(() => null);
  try {
    await step();
  } finally {
    // a step that left the page (a reload) has nothing to wait for
    await page.evaluate(async (moved) => { moved?.(); await window.__scrolls?.idle(); }, handle).catch(() => undefined);
  }
}

// Runs the steps in order; each one is run by afterScrollEvents, so the next step sees the page where the last one left it.
export async function runSteps(page, steps = []) {
  for (const st of steps) await afterScrollEvents(page, () => runStep(page, st));
}
async function runStep(page, st) {
  if (st.click) await page.click(st.click);
  else if (st.metaclick) await page.click(st.metaclick, { modifiers: ['Meta'] });
  else if (st.shiftclick) await page.click(st.shiftclick, { modifiers: ['Shift'] });
  else if (st.press) await page.keyboard.press(st.press);
  else if (st.fill) await page.fill(st.fill[0], st.fill[1]);
  else if (st.wait) await page.waitForSelector(st.wait, { timeout: 10000 });
  else if (st.sleep) await page.waitForTimeout(st.sleep);
  else if (st.hover) await page.hover(st.hover);
  else if (st.rightclick) await page.click(st.rightclick, { button: 'right' });
  else if (st.resize) await page.setViewportSize({ width: st.resize[0], height: st.resize[1] });
  else if (st.eval) await page.evaluate(st.eval);
  else if (st.advance) await advanceClock(page.context(), st.advance);
  else if (st.reveal) await revealAfterAnimations(page, st.reveal);
}

// A running finite animation (the foot growing up, 220 ms) changes the height of the scroller around a row. A page that
// reveals its selected row on mount does it at whatever height the animation has reached, so the scroll differed from
// run to run; revealing it again once the layout has settled gives one result. Looping animations are skipped, as in
// `settle`.
async function revealAfterAnimations(page, selector) {
  await page.evaluate(async (sel) => {
    await Promise.all(document.getAnimations()
      .filter((a) => a.playState === 'running' && a.effect?.getComputedTiming().iterations !== Infinity)
      .map((a) => a.finished.catch(() => undefined)));
    document.querySelector(sel).scrollIntoView({ block: 'nearest' });
  }, selector);
}

// The page clock is fixed, so a countdown never counts. A shot that wants to see one count ({ "advance": ms }) moves the
// fixed time forward by exactly that much: the same new time on every run, however long the machine took. The next shot
// in this context starts from FIXED_NOW again (openShot).
const advancedBy = new WeakMap();   // context -> ms the fixed time has been moved
export async function resetShotClock(ctx) {
  if (advancedBy.get(ctx)) { advancedBy.delete(ctx); await ctx.clock.setFixedTime(FIXED_NOW); }
}
async function advanceClock(ctx, ms) {
  const total = (advancedBy.get(ctx) ?? 0) + ms;
  advancedBy.set(ctx, total);
  await ctx.clock.setFixedTime(new Date(FIXED_NOW).getTime() + total);
}

// A fake replay with a freeze line (`?freeze=`, a Terminal sync of `console:sync-reading`/`-running`) runs up to it on real
// timers, so a step that waits for a state the replay passes on its way (a card that says "downloading") can return before
// the freeze line is out, and the picture would be wherever the replay had got. The fake says so on <html data-fake-replay>:
// "heading" until the line is out. Every shot waits for it to leave "heading" before it settles, so a frozen shot shows the
// freeze line on every run. A page without the fake's marker (a built app, a shot of no replay) has nothing to wait for.
// A replay with no freeze line says "live": a shot still reading one when it has settled would show wherever it had got,
// so it fails (`refuseLiveReplay`); one that the shot's steps wait out to its end leaves no marker.
export async function waitForFrozen(page, timeout = 10000) {
  await page.waitForFunction(() => document.documentElement.dataset.fakeReplay !== 'heading', null, { timeout })
    .catch((e) => { throw new Error(`the fake's replay did not reach its freeze line: ${e.message.split('\n')[0]}`); });
}

async function refuseLiveReplay(page) {
  if (await page.evaluate(() => document.documentElement.dataset.fakeReplay !== 'live')) return;
  throw new Error("the fake's replay is still running on its own clock, so the picture depends on the machine: give the shot a freeze line (query.freeze)");
}

// After the steps: pointer out of the way (no hover left over), every running finite animation and transition
// finished (looping and paused ones skipped), then the shot's own settle time. Without it the colour rule sees
// hover and state transitions half-way. The wait for animations gives up after 3 s so a stuck one can't hang a run.
export async function settle(page, ms = 250) {
  await waitForFrozen(page);
  await page.mouse.move(0, 0);
  await Promise.race([
    page.evaluate(() => Promise.all(document.getAnimations()
      .filter((a) => a.playState === 'running' && a.effect?.getComputedTiming().iterations !== Infinity)
      .map((a) => a.finished.catch(() => undefined)))),
    new Promise((resolve) => setTimeout(resolve, 3000)),
  ]);
  await page.waitForTimeout(ms);
  await refuseLiveReplay(page);
}

// Opens the shot in a new page at `size`, runs its steps and settles. Console errors and uncaught page errors are
// collected in `errors`; `ok` is false when the page, a step or the settle itself failed (then `errors` says why).
export async function openShot(ctx, port, shot, size) {
  await resetShotClock(ctx);
  const page = await ctx.newPage();
  // every shot starts from the app's defaults: the context is shared across shots and sizes, and a shot that changes a
  // pref (Sync's playlists or amount) would otherwise carry it into the next one. Cleared once per page (its first
  // load), so a shot that reloads keeps what it set.
  // The shot's `prefs` are seeded right after that clear, in the same first load.
  await page.addInitScript((prefs) => {
    try {
      if (sessionStorage.getItem('shot-fresh')) return;
      localStorage.clear();
      sessionStorage.setItem('shot-fresh', '1');
      for (const [k, v] of Object.entries(prefs)) localStorage.setItem(`discjockey.${k}`, JSON.stringify(v));
    } catch { /* storage off */ }
  }, shot.prefs ?? {});
  await page.addInitScript(trackScrolls);
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(String(e)));
  const q = new URLSearchParams({ scenario: shot.scenario ?? 'normal', ...(shot.query ?? {}) });
  const url = `http://localhost:${port}/?${q}${shot.route ?? '#/'}`;
  let ok = true;
  try {
    await page.setViewportSize({ width: size.w, height: size.h });
    if (shot.reducedMotion) await page.emulateMedia({ reducedMotion: shot.reducedMotion });
    await page.goto(url);
    await page.waitForSelector('[data-page-ready]', { timeout: 15000 });
    await page.evaluate(() => window.__scrolls.idle());   // scrolls the page set while it came up (a Gallery list's)
    await runSteps(page, shot.steps);
    await settle(page, shot.settle);
  } catch (e) {
    ok = false;
    errors.push(`shot failed: ${e.message.split('\n')[0]}`);
  }
  return { page, errors, ok };
}

// The one moment every shot lives at: a weekday morning in mid-month, away from any day, month or DST edge (the
// Dashboard says "Good morning"), and the zone its times are printed in.
export const FIXED_NOW = '2026-11-20T10:30:00Z';
export const SHOT_TIME_ZONE = 'UTC';

// The only way a script gets a context for shots: window 1280 × 800 at scale 2 (override with `options`), the zone,
// the fixed wall time (set once per context; Playwright's clock is context-wide and each call adds an init script)
// and a muted player, all before any page exists.
export async function newShotContext(browser, options = {}) {
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, timezoneId: SHOT_TIME_ZONE, ...options,
  });
  await ctx.clock.setFixedTime(FIXED_NOW);
  await mutePlayback(ctx);
  await ctx.addInitScript(freezePlaybackPosition);
  await ctx.addInitScript(freezeAudioClock);
  await ctx.addInitScript(seedRandom);
  return ctx;
}

// The comparison player reads its position from an AudioContext's `currentTime`, which runs in real time whatever the page
// clock says (the progress bar and the time were wherever the machine had got to: 8 pixels of the bar between runs). In a
// shot the context's clock is the page's own, which is fixed: it reads 0 for as long as the page clock stands still, and
// counts with the `advance` step. The audio still plays (muted); only what the page reads is pinned. Pure page code (init
// script), so it is exported for the test.
export function freezeAudioClock() {
  const proto = window.BaseAudioContext?.prototype;
  const real = proto && Object.getOwnPropertyDescriptor(proto, 'currentTime');
  if (!real) return;
  const born = new WeakMap();   // context -> Date.now() when it was first asked
  Object.defineProperty(proto, 'currentTime', {
    ...real,
    get() {
      if (!born.has(this)) born.set(this, Date.now());
      return (Date.now() - born.get(this)) / 1000;
    },
  });
}

// Math.random gives the same sequence on every page load of a shot (the shuffled queue's order, the only user of it, was
// different on every run). mulberry32 from a fixed seed. Pure page code (init script), exported for the test.
export function seedRandom() {
  let a = 0x2f6e2b1;
  Math.random = () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// A playing media element's `currentTime` runs in real time, whatever the page clock says, so the foot's position and
// its progress line were wherever the machine had got to (0:01 or 0:02 depending on the load). In a shot the position
// is the one the page set (a seek) plus the time that went by on the page's clock, which is fixed: a track that started
// playing shows the position it started at. The element still plays (muted) and fires its events for real. Pure page
// code (init script), so it is exported for the test.
export function freezePlaybackPosition() {
  const proto = HTMLMediaElement.prototype;
  const real = Object.getOwnPropertyDescriptor(proto, 'currentTime');
  const clock = new WeakMap();   // element -> { base: seconds, since: Date.now() at the last play or seek }
  const position = (el) => {
    const c = clock.get(el);
    if (!c) return real.get.call(el);
    return el.paused ? c.base : c.base + (Date.now() - c.since) / 1000;
  };
  Object.defineProperty(proto, 'currentTime', {
    ...real,
    get() { return position(this); },
    set(v) { real.set.call(this, v); clock.set(this, { base: Number(v) || 0, since: Date.now() }); },
  });
  const play = proto.play;
  proto.play = function (...args) {
    clock.set(this, { base: position(this), since: Date.now() });
    return play.apply(this, args);
  };
  const pause = proto.pause;
  proto.pause = function (...args) {
    clock.set(this, { base: position(this), since: Date.now() });
    return pause.apply(this, args);
  };
  // a new source starts again at 0 (its event arrives after the play() that follows the src, so it restarts the clock
  // rather than dropping it)
  document.addEventListener('emptied', (e) => clock.set(e.target, { base: 0, since: Date.now() }), true);
}

// How many shots run at once: half the cores, at most 6 (each is a WebKit page; more starve the dev server).
export const WORKERS = Math.min(6, Math.max(1, Math.floor(availableParallelism() / 2)));

// The check browsers must never make a sound: a shot that presses play would play the fake player's tone through the
// Mac's speakers. `target` is a browser context or a page. Media elements are muted when they start playing (the
// player's `muted` state is not touched otherwise), and everything the Web Audio graph sends to an output goes through
// a gain of 0 (the comparison player plays decoded buffers, not an element).
export async function mutePlayback(target) {
  await target.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function (...args) { this.muted = true; return play.apply(this, args); };
    const silent = new WeakMap();
    if (!window.AudioNode || !window.AudioDestinationNode) return;
    const connect = AudioNode.prototype.connect;
    AudioNode.prototype.connect = function (dest, ...rest) {
      if (dest instanceof AudioDestinationNode) {
        let gain = silent.get(this.context);
        if (!gain) {
          gain = this.context.createGain();
          gain.gain.value = 0;
          connect.call(gain, dest);
          silent.set(this.context, gain);
        }
        connect.call(this, gain, ...rest);
        return dest;  // connect() answers the node it was given
      }
      return connect.call(this, dest, ...rest);
    };
  });
}

// Runs `fn(ctx, job)` for every job, `workers` at a time. Each worker has its own browser context, so a shot that
// changes local storage (a pref) can't leak into a shot running beside it; inside a worker the jobs run one by one
// and share its context, as they did when everything ran in one.
export async function pool(browser, jobs, workers, fn) {
  let next = 0;
  const worker = async () => {
    const ctx = await newShotContext(browser);
    try { while (next < jobs.length) await fn(ctx, jobs[next++]); } finally { await ctx.close(); }
  };
  await Promise.all(Array.from({ length: Math.min(workers, jobs.length) }, worker));
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => { const { port } = srv.address(); srv.close(() => resolve(port)); });
  });
}

// The cache folder of this checkout's dev servers (vite.config.ts reads it from DJ_VITE_CACHE_DIR). A worktree's
// node_modules is a link to the main checkout's, so Vite's default cache (node_modules/.vite) is one folder for every
// worktree and every server; two servers on it made shots fail. One folder per checkout, kept between runs (starts stay
// warm); a second server of the same checkout is not meant to run (one at a time).
export const viteCacheDir = (checkout = root) => join(tmpdir(), `discjockey-vite-${createHash('sha1').update(checkout).digest('hex').slice(0, 12)}`);

// Starts the fake-mode dev server (vite --mode fake) on a free port and waits until it answers; `stop()` ends it. It
// also dies with this process (exit, SIGINT, SIGTERM). Used by rules.mjs and shots.mjs when no --port is given. When it
// does not start, the error carries the last line it wrote to stderr.
export async function startServer() {
  const port = await freePort();
  const proc = spawn(join(root, 'node_modules/.bin/vite'), ['--mode', 'fake', '--strictPort', '--port', String(port)], {
    cwd: root, stdio: ['ignore', 'ignore', 'pipe'], env: { ...process.env, DJ_VITE_CACHE_DIR: viteCacheDir() },
  });
  let exited = false;
  let lastErr = '';
  proc.stderr.on('data', (chunk) => { lastErr = String(chunk).trim().split('\n').at(-1) || lastErr; });
  const why = () => (lastErr ? `: ${lastErr}` : '');
  proc.once('exit', () => { exited = true; });
  process.on('exit', () => proc.kill('SIGTERM'));   // also when the checker itself dies half-way
  for (const [sig, code] of [['SIGINT', 130], ['SIGTERM', 143]]) process.on(sig, () => { proc.kill('SIGTERM'); process.exit(code); });
  for (let i = 0; i < 150; i++) {
    if (exited) throw new Error(`The fake dev server stopped on start${why()}`);
    try { if ((await fetch(`http://localhost:${port}/`)).ok) return { port, stop: () => proc.kill('SIGTERM') }; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 200));
  }
  proc.kill('SIGTERM');
  throw new Error(`The fake dev server did not start within 30 s${why()}`);
}

// Everything a shot shows as text, collected in the page for the rendered-strings check (trace.mjs) and the wording
// review (strings.mjs). Pure page code (exported for its test, like freezeAudioClock): it must stay self-contained,
// since it is injected by `page.evaluate`. Returns
//   texts: { text, from, item, where, main, whole? }[]   `from` is 'text' (a text node), the attribute name (title,
//          aria-label, placeholder, alt) or '::before' / '::after' (a quoted CSS `content`); `item` the `data-item` of
//          the row it sits in, `where` the rule of rules-page.js (the nearest data-test, else the tag), `main` whether
//          it is inside <main>; `whole` only on a text node inside `[data-whole]`, a block that cuts one string into
//          elements (PathText): the text of that element; whitespace normalised, empty ones dropped, nothing else
//          filtered: consumers filter
//   attrs: { name, value, item, where, sites }[]  data-tone, data-dim, data-badge as `tone`, `dim`, `badge`; `sites` from
//          Svelte's dev metadata (`el.__svelte_meta`): [`<file>:<line>:<col>` of the element, then for every
//          `component` entry of its render stack, nearest first, `<componentTag>@<file>:<line>:<col>`]; [] without meta
//   lists: { where, items, sortView }[]          every [data-list] with the data-item values of its own rows
// Visible means no element up to <html> has display: none or visibility: hidden; the fake's toolbar is left out.
export function collectInPage() {
  const visibility = new Map();
  const visible = (el) => {
    if (!el) return true;
    if (!visibility.has(el)) {
      const cs = getComputedStyle(el);
      visibility.set(el, cs.display !== 'none' && cs.visibility !== 'hidden' && visible(el.parentElement));
    }
    return visibility.get(el);
  };
  const shown = (el) => !el.closest('[data-test=fake-toolbar]') && visible(el);
  const where = (el) => el.closest('[data-test]')?.getAttribute('data-test') ?? el.tagName.toLowerCase();
  const itemOf = (el) => el.closest('[data-item]')?.getAttribute('data-item') ?? null;
  const sitesOf = (el) => {
    const meta = el.__svelte_meta;
    if (!meta?.loc) return [];
    const sites = [`${meta.loc.file}:${meta.loc.line}:${meta.loc.column}`];
    for (let p = meta.parent; p; p = p.parent) if (p.type === 'component' && p.componentTag) sites.push(`${p.componentTag}@${p.file}:${p.line}:${p.column}`);
    return sites;
  };
  const res = { texts: [], attrs: [], lists: [] };
  const normalised = (raw) => raw.replace(/\s+/g, ' ').trim();
  const addText = (el, from, raw) => {
    const text = normalised(raw);
    if (!text) return;
    const whole = from === 'text' ? el.closest('[data-whole]') : null;
    res.texts.push({ text, from, item: itemOf(el), where: where(el), main: !!el.closest('main'),
      ...(whole ? { whole: normalised(whole.textContent) } : {}) });
  };

  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const p = n.parentElement;
    if (p && !['SCRIPT', 'STYLE'].includes(p.tagName) && shown(p)) addText(p, 'text', n.textContent);
  }
  for (const el of document.querySelectorAll('*')) {
    if (!shown(el)) continue;
    for (const a of ['title', 'aria-label', 'placeholder', 'alt']) if (el.hasAttribute(a)) addText(el, a, el.getAttribute(a));
    for (const pseudo of ['::before', '::after']) {   // WebKit: `none`, `counter(x)` or a quoted string with \" and \\ escaped
      const m = /^"(.*)"$/s.exec(getComputedStyle(el, pseudo).content);
      if (m) addText(el, pseudo, m[1].replace(/\\(["\\])/g, '$1'));
    }
    for (const a of ['data-tone', 'data-dim', 'data-badge']) {
      if (el.hasAttribute(a)) res.attrs.push({ name: a.slice(5), value: el.getAttribute(a), item: itemOf(el), where: where(el), sites: sitesOf(el) });
    }
  }
  for (const list of document.querySelectorAll('[data-list]')) {
    if (!shown(list)) continue;
    const items = [...list.querySelectorAll('[data-item]')]
      .filter((i) => shown(i) && i.parentElement.closest('[data-list]') === list)
      .map((i) => i.getAttribute('data-item'));
    res.lists.push({ where: where(list), items, sortView: list.getAttribute('data-sort-view') });
  }
  return res;
}
export const collectText = (page) => page.evaluate(collectInPage);

// The method names the page's bridge was called with, in call order (the fake's `window.__fakeCalls`); null when the
// page has no log or is gone, so one broken page never stops a pool.
export async function recordedCalls(page) {
  try {
    return await page.evaluate(() => (window.__fakeCalls ? window.__fakeCalls.map((c) => c.method) : null));
  } catch {
    return null;
  }
}

#!/usr/bin/env node
// Design-system rule checker (spec §9): runs every shot of every redesigned page at the three window sizes and
// reports what breaks the rules (rules-page.js says which; the `rendered` rule, logic/trace.mjs + attr-site.mjs,
// runs on each shot's 1280-wide job). Without --port it starts the fake-mode dev server on a
// free port and stops it at the end.
//
//   node scripts/rules.mjs                       every page listed in REDESIGNED (src/pages/designSystem.ts) and `base` (the
//                                                gallery and shell shots: the rendered rule only, no design rules); a full
//                                                run also fails a component no screen shot mounts (the `mounted` rule: the
//                                                fake-mode plugin logic/mount-plugin.mjs records each mount)
//                                                Every run also compares each shot's declared `reads` (shots.json) with the bridge
//                                                reads its render job recorded (the reads rule; written by scripts/shots-reads.mjs)
//   node scripts/rules.mjs --page sync --force   one page, even if it isn't flagged yet (while it is being built)
//   node scripts/rules.mjs --rendered-only       only the `rendered`, `reads` and (full run) `mounted` rules, no design rules (the rendered
//                                                rule: every shown string, tone, dim and list order traces to the source or the
//                                                payload, else it stands in rendered-allow.json), once per shot at 1280 wide
//   node scripts/rules.mjs --rendered-only --page todo --write-rendered-baseline
//                                                rewrite that page's part of rendered-allow.json from what the run
//                                                found (the baseline of today's debt; it only shrinks against main);
//                                                needs --page and refuses --only. A full run also fails a stale entry
//                                                of the baseline (seen by no render job any more)
//   node scripts/rules.mjs --only a,b            only the named shots
//   node scripts/rules.mjs --port 5173           use a dev server that is already running
//   node scripts/rules.mjs --jobs 1              shots checked at once (default: half the cores, at most 6)
//   node scripts/rules.mjs --self-test           check the checker against scripts/rules-fixtures/ (good*.html pass,
//                                                bad-<rule>[--<case>].html break exactly <rule>)
// Exit 0 clean, 1 a finding, 2 a usage or checker error (rules-args.test.mjs pins the usage errors).
import { webkit } from 'playwright';
import { readFileSync, readdirSync, realpathSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { WORKERS, collectInPage, loadShots, mutePlayback, openShot, pageNames, parseSizes, pool, recordedCalls, renderSize, root, sizesFor, startServer } from './shot-lib.mjs';
import { resolveAttrs } from './logic/attr-site.mjs';
import { BASELINE_FILE, emptySeen, filterKnown, keyOf, readBaseline, stale, writePage } from './logic/baseline.mjs';
import { fixedText } from './logic/fixed-text.mjs';
import { fmtAtoms, trace } from './logic/trace.mjs';
import { addMounts, emptyMounts, mountVerdict, scopeFiles } from './logic/mount-plugin.mjs';
import { notReadMethods, readsOf, readsVerdict } from './logic/reads.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const fixtures = join(here, 'rules-fixtures');
const rulesPage = join(here, 'rules-page.js');

// A usage or checker error: exit 2 (findings are exit 1, like logic.mjs).
function fail(message) {
  console.error(`rules: ${message}`);
  process.exit(2);
}

function args(argv) {
  const a = { port: null, page: null, only: null, force: false, selfTest: false, jobs: WORKERS, renderedOnly: false, writeRendered: false };
  const value = (i) => argv[i + 1] ?? fail(`${argv[i]} needs a value`);
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--port') a.port = Number(value(i++));
    else if (k === '--page') a.page = value(i++);
    else if (k === '--only') a.only = value(i++).split(',');
    else if (k === '--force') a.force = true;
    else if (k === '--self-test') a.selfTest = true;
    else if (k === '--rendered-only') a.renderedOnly = true;
    else if (k === '--write-rendered-baseline') a.writeRendered = true;
    else if (k === '--jobs') a.jobs = Math.max(1, Number(value(i++)) || 1);
    else fail(`unknown argument ${k}`);
  }
  return a;
}

// REDESIGNED is a plain list in a .ts file so vitest can read it too; read the quoted names out of it here.
function redesigned() {
  const src = readFileSync(join(root, 'src/pages/designSystem.ts'), 'utf8');
  const m = /REDESIGNED\s*:\s*string\[\]\s*=\s*\[([^\]]*)\]/.exec(src);
  if (!m) throw new Error('src/pages/designSystem.ts: REDESIGNED list not found');
  return [...m[1].matchAll(/'([^']+)'|"([^"]+)"/g)].map((x) => x[1] ?? x[2]);
}

async function selfTest() {
  const browser = await webkit.launch();
  const page = await browser.newPage({ viewport: { width: 1100, height: 700 } });
  await mutePlayback(page);
  const problems = [];
  const names = readdirSync(fixtures).filter((f) => f.endsWith('.html')).sort();
  for (const f of names) {
    // a fixture may ask for its window size (`<html data-viewport="1280x800">`), e.g. for the panel's breakpoint
    const vp = /data-viewport="(\d+)x(\d+)"/.exec(readFileSync(join(fixtures, f), 'utf8'));
    await page.setViewportSize(vp ? { width: Number(vp[1]), height: Number(vp[2]) } : { width: 1100, height: 700 });
    await page.goto(pathToFileURL(join(fixtures, f)).href);
    let found;
    try { found = await page.evaluate(() => window.__rules()); } catch (e) { problems.push(`${f}: window.__rules failed (${e.message.split('\n')[0]})`); continue; }
    const kinds = [...new Set(found.map((v) => v.rule))];
    // good*.html pass every rule; bad-<rule>[--<case>].html break exactly <rule>
    if (f.startsWith('good')) { if (found.length) problems.push(`${f}: expected no violations, got ${JSON.stringify(found)}`); continue; }
    const want = f.replace(/^bad-/, '').replace(/(--[\w-]+)?\.html$/, '');
    if (!kinds.includes(want)) problems.push(`${f}: expected a "${want}" violation, got [${kinds.join(', ')}]`);
    else if (kinds.length > 1) problems.push(`${f}: expected only "${want}", got [${kinds.join(', ')}] ${JSON.stringify(found)}`);
  }
  await browser.close();
  if (problems.length) { for (const p of problems) console.log(`FAIL ${p}`); process.exit(1); }
  console.log(`${names.length} fixtures ok`);
}

// ---- the `rendered` rule (issue 39 phase 5, group G) ---------------------------------------------------------------
// Each shot runs it once, on its render job (renderSize). In the page, `renderedInPage` collects what the shot shows
// (collectInPage), judges every data-tone/-badge/-dim at the site that wrote it (attr-site.mjs), and traces the rest
// (strings, attributes a site left to the payload, list orders) against the fixed text of the source and the fake's
// recorded answers (trace.mjs). Node adds the baseline (rendered-allow.json) and the checker-miss test.

// What a shot's strings may come from besides the source: the fake's recorded answers and events (an answer that is not
// data, or hidden, is no payload). A gallery shot (`gallery`: its route is under #/dev/) also gets what the gallery built
// with the fake's builders (`window.__fakeBuilt`, src/lib/dev/galleryWords.ts): props with no bridge call to record.
// A real page never reads that log. Self-contained like the others (injected as text).
export function poolInPage(win, gallery) {
  return [
    ...(win.__fakeCalls ?? []).map((call) => call.answer).filter((answer) => answer !== undefined && answer !== '[hidden]'),
    ...(win.__fakeEvents ?? []),
    ...(gallery ? win.__fakeBuilt ?? [] : []),
  ];
}

// Self-contained, injected into the page as text (see renderedScript): no import, no module-level name. Its five
// arguments are `collectInPage`, `fmtAtoms`, `trace`, `resolveAttrs` and `poolInPage`, each of them self-contained too.
function renderedInPage(collect, fmtAtoms, trace, resolveAttrs, poolOf) {
  return async ({ fixed, meaning, root, gallery }) => {
    const c = collect();
    const pool = poolOf(window, gallery);
    const fmt = await import('/src/lib/format.ts');   // the window's own formatters: dates use the shot's clock and zone
    const atoms = fmtAtoms(fixed.fmtCalls, pool, fmt);
    // one attribute at a time, so a key with no record can name the attribute that reached it
    const siteProblems = [];
    const rest = [];
    const unknown = [];
    let bySite = 0;
    for (const attr of c.attrs) {
      const r = resolveAttrs([attr], meaning, root);
      siteProblems.push(...r.problems);
      rest.push(...r.rest);
      bySite += r.bySite;
      for (const key of r.unknown) unknown.push({ key, where: attr.where, name: attr.name, own: key === attr.sites[0] });
    }
    const found = [...trace({ texts: c.texts, attrs: rest, lists: c.lists, pool, fixed, fmtAtoms: atoms }), ...siteProblems];
    const seen = new Set();
    const problems = found.filter((p) => {
      const key = `${p.kind}|${p.where}|${p.detail}`;
      return seen.has(key) ? false : (seen.add(key), true);
    });
    return { problems, unknown, bySite, byPayload: rest.length };
  };
}

// ONE classic-script source per run: no eval, no module URL, no CSP in the dev page.
export const renderedScript = `window.__rendered = (${renderedInPage})(${collectInPage}, ${fmtAtoms}, ${trace}, ${resolveAttrs}, ${poolInPage});`;

// What the page and Node need of one fixedText() result: the page gets the fixed text and the meaning of the sites,
// Node keeps the files and tags it read for the checker-miss test.
function fixedSet(result) {
  const { literals, patterns, fmtCalls, attrSites } = result;
  return { fixed: { literals, patterns, fmtCalls }, meaning: attrSites.meaning, files: new Set(attrSites.files), tags: new Set(attrSites.tags) };
}

// The two fixed sets of a run, computed once. The gallery (`#/dev/` routes) also reads src/lib/dev, so its own sample
// words never let a screen's string pass.
function fixedSets(shots) {
  try {
    const app = fixedSet(fixedText(root));
    const dev = shots.some((s) => (s.route ?? '').startsWith('#/dev/')) ? fixedSet(fixedText(root, { extra: ['src/lib/dev/**'] })) : null;
    return { app, dev };
  } catch (e) {
    fail(`fixed text: ${e.message.split('\n')[0]}`);
  }
}

// ---- the passes of one run: the rendered pass and the ends of a run (issue 39 phase 5, X2b) -----------------------------
// `state` is built once per run by `check`: { a, sets, baseline, seen, incomplete, unsafe, tally }.
//   sets        fixedSets(shots): the fixed text the page and the checker-miss test use
//   baseline    readBaseline(): the allowed debt (rendered-allow.json)
//   seen        page → emptySeen(): every rendered problem its render jobs found, known or not
//   incomplete  pages with a render job that did not open or threw (their stale entries are not judged)
//   unsafe      pages with a site mismatch or a checker miss: never written to the baseline
//   tally       the counts of the run's last line (`foreign`: attributes whose site names a file outside the source,
//               `foreignAt` the first of them)

// The rendered pass of one shot: its FAIL lines (empty when it is clean or when it only collects for the baseline).
export async function renderedPass(state, page, shot, label) {
  const { a, sets, baseline, seen, incomplete, unsafe, tally } = state;
  const gallery = (shot.route ?? '').startsWith('#/dev/');
  const set = gallery ? sets.dev : sets.app;
  const found = (seen[shot.page] ??= emptySeen());
  const t0 = performance.now();
  let res;
  try {
    await page.addScriptTag({ content: renderedScript });
    res = await page.evaluate((arg) => window.__rendered(arg), { fixed: set.fixed, meaning: set.meaning, root, gallery });
  } catch (e) {
    tally.ms += performance.now() - t0;
    incomplete.add(shot.page);
    return [`FAIL ${label} rendered: error: ${e.message.split('\n')[0]}`];
  }
  tally.ms += performance.now() - t0;
  tally.traced++;
  tally.bySite += res.bySite;
  tally.byPayload += res.byPayload;
  const lines = [];
  // site mismatches (a block or the checker is wrong) and checker misses are never debt: always printed, never kept
  for (const p of res.problems.filter((x) => x.site)) lines.push(`FAIL ${label} rendered: ${p.where}: ${p.detail}`);
  const missed = new Set();
  for (const u of res.unknown) {
    const file = u.key.replace(/:\d+:\d+$/, '');
    if (!set.files.has(file)) {   // a file the source scan never read: the page's paths are not this checkout's (see sitesEnd)
      tally.foreign++;
      tally.foreignAt ??= u.key;
      continue;
    }
    if ((!u.own && set.tags.has(u.key)) || missed.has(u.key)) continue;
    missed.add(u.key);
    lines.push(`FAIL ${label} rendered: ${u.where}: no data-${u.name} at ${u.key} in the source (a spread wrote it, or svelte's positions and fixed-text's disagree)`);
  }
  if (lines.length) unsafe.add(shot.page);
  const debt = res.problems.filter((x) => !x.site);
  for (const p of debt) { const { section, key } = keyOf(p); found[section].add(key); }
  const fresh = filterKnown(debt, baseline.pages[shot.page]);
  tally.fresh += fresh.length;
  if (!a.writeRendered) for (const p of fresh) lines.push(`FAIL ${label} rendered: ${p.where}: ${p.detail}`);
  return lines;
}

// The attribute sites of a run. Svelte's dev build names each element's file in the page; if the dev server runs from
// another folder the names are not this checkout's, no attribute is judged by its site and every tone, badge and dim
// falls through to the payload check as a "new" finding. A run that saw attributes but judged none by their site says
// so in one line (and keeps every page out of the baseline) instead of printing thousands of false ones.
export function sitesEnd(state, run) {
  const { tally, unsafe } = state;
  if (tally.bySite || !tally.foreign) return 0;
  console.log(`FAIL rendered: ${tally.foreign} attributes name a file outside this checkout's source (first: ${tally.foreignAt}) and none matched by its site: start the dev server from ${root} (or drop --port)`);
  for (const p of run) unsafe.add(p);
  return 1;
}

// The end of the rendered rule: write the baseline of --page (--write-rendered-baseline) or judge it stale. Returns the
// exit code it contributes (0 or 1) and prints as it goes.
export function baselineEnd(state, run, known, baselineFile) {
  const { a, baseline, seen, incomplete, unsafe, tally } = state;
  let exit = 0;
  if (a.writeRendered) {
    if (incomplete.has(a.page) || unsafe.has(a.page)) {
      console.log(`FAIL ${a.page} rendered: ${BASELINE_FILE} not written (${incomplete.has(a.page) ? 'a shot did not open or its check threw' : 'a site mismatch or a checker miss'}: fix it first)`);
      exit = 1;
    } else {
      const { before: b, after: n } = writePage(baselineFile, a.page, seen[a.page] ?? emptySeen());
      console.log(`${BASELINE_FILE}: ${a.page}: ${n.strings} strings, ${n.attrs} attrs, ${n.lists} lists (was ${b.strings}/${b.attrs}/${b.lists})`);
    }
  } else if (!a.only) {
    // an entry no render job saw again is stale (a fixed string left in the file would let it come back unnoticed)
    for (const p of run) {
      if (incomplete.has(p)) continue;
      for (const { section, key } of stale(baseline.pages[p], seen[p] ?? emptySeen())) {
        console.log(`FAIL ${p} rendered: stale ${section} entry: ${key} (seen nowhere: drop it with --rendered-only --page ${p} --write-rendered-baseline)`);
        tally.stale++;
      }
    }
    if (!a.page) {
      for (const p of Object.keys(baseline.pages).filter((p) => !known.includes(p) || !loadShots([p]).length)) {
        console.log(`FAIL ${p} rendered: stale page`);
        tally.stale++;
      }
    }
    if (tally.stale) exit = 1;
  }
  return exit;
}

// The mounted rule: judged on a full run only (a page or a shot subset cannot mount everything). Returns the exit code
// it contributes.
export function mountedEnd(a, mounts, run, known) {
  if (a.page || a.only) {
    console.log(`mounted: ${mounts.screen.size} components in these shots (judged on a full run only)`);
    return 0;
  }
  const verdict = mountVerdict(mounts, scopeFiles(root), known.filter((p) => !run.includes(p)));
  for (const l of verdict.lines) console.log(l);
  console.log(verdict.summary);
  return verdict.lines.length ? 1 : 0;
}

// ---- the mounted rule (issue 39 phase 5, group H1) -------------------------------------------------------------------
// The fake-mode plugin (logic/mount-plugin.mjs) makes each screen component record its path in window.__mounted. After
// a shot's render job this reads it; `mountVerdict` judges the union on a full run.

// What the page mounted and whether it is a gallery shot; null when the page is gone (it then counts as not opened).
async function readMounts(page) {
  try {
    return await page.evaluate(() => ({ mounted: [...(window.__mounted ?? [])], catalogue: document.querySelector('[data-catalogue]') !== null }));
  } catch {
    return null;
  }
}

// ---- the reads declarations (issue 39 phase 5, group H2) -------------------------------------------------------------
// On each shot's render job of every run (a full run, --rendered-only, --page, --only, --write-rendered-baseline: a
// declaration is never debt) the fake's call log is read as the first thing after openShot (before the design rules or
// any other evaluate, so the writer, scripts/shots-reads.mjs, and this check see the same page at the same moment).
// Its distinct bridge reads (logic/reads.mjs: no writes, no window-only methods) must equal the shot's declared `reads`.

// The FAIL lines of one render job's log (`calls`: the method names, or null when the page had none) and its tally.
function readsLines(shot, label, calls, notReads, tally) {
  tally.checked++;
  if (!calls) {
    tally.differ++;
    return [`FAIL ${label} reads: no call log`];
  }
  const verdict = readsVerdict(shot, readsOf(calls, notReads));
  if (!verdict) return [];
  tally.differ++;
  return [`FAIL ${label} ${verdict}`];
}

async function check(a) {
  const flagged = redesigned();
  const known = pageNames();
  if (a.page && !known.includes(a.page)) fail(`no page "${a.page}" (pages: ${known.join(', ')})`);
  if (a.force && !a.page) fail('--force needs --page <page>');
  if (a.writeRendered && !a.page) fail('--write-rendered-baseline needs --page <page>');
  if (a.writeRendered && a.only) fail('--write-rendered-baseline covers a whole page: drop --only');
  if (a.writeRendered) a.renderedOnly = true;
  if (a.page && a.page !== 'base' && !flagged.includes(a.page) && !a.force) fail(`"${a.page}" is not in REDESIGNED (src/pages/designSystem.ts); add --force to check it anyway`);
  const baselineFile = join(root, BASELINE_FILE);
  const baseline = readBaseline(baselineFile);
  if (baseline.errors.length) fail(`${BASELINE_FILE}: ${baseline.errors[0]}`);
  const candidates = a.page ? [a.page] : known;
  // base (the gallery and the shell's frame shots) runs the rendered rule only
  const run = candidates.filter((p) => flagged.includes(p) || p === 'base' || (a.force && p === a.page));
  const skipped = known.filter((p) => !run.includes(p) && loadShots([p]).length).length;
  const shots = loadShots(run, a.only);
  if (a.only) {
    const missing = a.only.filter((n) => !shots.some((x) => x.name === n));
    if (missing.length) fail(`no shot named ${missing.join(', ')} in ${run.length ? run.join(', ') : 'any redesigned page'}`);
  }
  if (a.page && !shots.length) fail(`page "${a.page}" has no shots`);
  const sizes = parseSizes(null);
  // design pages keep every size with the design rules; the render job also runs the rendered pass
  const jobs = shots.flatMap((s) => {
    const design = !a.renderedOnly && s.page !== 'base';
    const render = renderSize(s);
    return (design ? sizesFor(s, sizes) : [render]).map((size) => ({ s, size, design, render: size.w === render.w && size.h === render.h }));
  });
  const designPages = run.filter((p) => p !== 'base').length;
  if (!shots.length) { console.log(`${designPages} redesigned pages · ${skipped} skipped`); return; }

  let notReads;
  try {
    notReads = notReadMethods(root);
  } catch (e) {
    fail(`contract: ${e.message.split('\n')[0]}`);
  }
  const state = {
    a, baseline, sets: fixedSets(shots), seen: {}, incomplete: new Set(), unsafe: new Set(),
    tally: { traced: 0, fresh: 0, stale: 0, bySite: 0, byPayload: 0, foreign: 0, foreignAt: null, ms: 0 },
  };
  const readsTally = { checked: 0, differ: 0 };
  const mounts = emptyMounts();
  const server = a.port ? null : await startServer();
  const port = a.port ?? server.port;
  let failed = 0;
  let browser;
  try {
    browser = await webkit.launch();
    let done = 0;
    await pool(browser, jobs, a.jobs, async (ctx, { s, size, design, render }) => {
      const label = `${s.name}@${size.w}`;
      const { page, errors, ok } = await openShot(ctx, port, s, size);
      const calls = render && ok ? await recordedCalls(page) : undefined;
      const lines = errors.map((e) => `FAIL ${label} error: ${e.slice(0, 200)}`);
      if (calls !== undefined) lines.push(...readsLines(s, label, calls, notReads, readsTally));
      if (ok && design) {
        await page.addScriptTag({ path: rulesPage });
        for (const v of await page.evaluate(() => window.__rules())) lines.push(`FAIL ${label} ${v.rule}: ${v.where}: ${v.detail}`);
      }
      if (render) {
        const m = ok ? await readMounts(page) : null;
        if (m) addMounts(mounts, m, s.name);
        else mounts.unopened++;
      }
      if (render && ok) lines.push(...await renderedPass(state, page, s, label));
      else if (render) state.incomplete.add(s.page);
      for (const l of lines) console.log(l);
      if (lines.length) failed++;
      await page.close();
      // a progress line every 25 shots, so a long run is never silent
      if (++done % 25 === 0 && done < jobs.length) console.log(`… ${done}/${jobs.length} shots checked`);
    });
  } finally {
    await browser?.close();
    server?.stop();
  }

  if (!a.renderedOnly) console.log(`${designPages} redesigned pages · ${skipped} skipped · ${jobs.length} shots checked, ${failed} with problems`);
  const { tally } = state;
  const exit = (failed ? 1 : 0) | sitesEnd(state, run) | baselineEnd(state, run, known, baselineFile) | mountedEnd(a, mounts, run, known);
  console.log(`reads: ${readsTally.checked} shots checked · ${readsTally.differ} declared ≠ recorded`);
  const mean = tally.traced ? Math.round(tally.ms / tally.traced) : 0;
  console.log(`rendered: ${tally.traced} shots traced · ${tally.fresh} new · ${tally.stale} stale · attrs ${tally.bySite} by their site, ${tally.byPayload} by the payload · ${(tally.ms / 1000).toFixed(1)} s in the pass, ${mean} ms per shot`);
  if (exit) process.exit(1);
}

// Run as a script; imported (rules.test.mjs) it only exposes the passes above.
if (process.argv[1] && pathToFileURL(realpathSync(process.argv[1])).href === import.meta.url) {
  const a = args(process.argv.slice(2));
  if (a.selfTest) await selfTest();
  else await check(a);
}

#!/usr/bin/env node
// Every visible string per page of the fake-mode app, for the wording review (Task 72).
// For each page it opens the shots of src/pages/<page>/shots.json (or just #/<page> when there are none), runs
// their steps, and collects (shot-lib's collectText) the visible text plus aria-label / placeholder / title
// attributes. Strings outside <main> (sidebar, banners, toasts) go to "shell". Writes screenshots/strings.json and prints a count per page.
// Without --port it starts the fake-mode dev server on a free port and stops it at the end.
//
//   node scripts/strings.mjs [--page todo]          start its own dev server
//   node scripts/strings.mjs --port 5170 [--page todo]   use a dev server that is already running
import { webkit } from 'playwright';
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { collectText, newShotContext, runSteps, startServer } from './shot-lib.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const out = join(root, 'screenshots');
const argv = process.argv.slice(2);
const opt = (k, d) => (argv.includes(k) ? argv[argv.indexOf(k) + 1] : d);
const only = opt('--page', null);

const pages = readdirSync(join(root, 'src/pages'), { withFileTypes: true }).filter((d) => d.isDirectory())
  .map((d) => d.name).filter((p) => !only || p === only);
function visits(page) {
  const f = join(root, 'src/pages', page, 'shots.json');
  const shots = existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : [];
  return shots.length ? shots : [{ name: page, route: `#/${page === 'dashboard' ? '' : page}`, scenario: 'normal' }];
}

// Which collected strings the wording review lists: text nodes and the labelling attributes (not `alt`, not CSS
// content), minus pure numbers and separators; those outside <main> are the shell's.
const WORDING = ['text', 'title', 'aria-label', 'placeholder'];
const SKIP = /^[\d\s.,:%×·–—/+-]*$/;
function wording(collected) {
  const res = { main: [], shell: [] };
  for (const t of collected.texts) {
    if (WORDING.includes(t.from) && !SKIP.test(t.text)) (t.main ? res.main : res.shell).push(t.text);
  }
  return res;
}

const server = opt('--port', null) ? null : await startServer();
const port = server ? server.port : Number(opt('--port', null));
const browser = await webkit.launch();
const ctx = await newShotContext(browser, { deviceScaleFactor: 1 });
const result = {};
const shell = new Set();
let failed = 0;
for (const p of pages) {
  const set = new Set();
  for (const v of visits(p)) {
    const page = await ctx.newPage();
    const q = new URLSearchParams({ scenario: v.scenario ?? 'normal', ...(v.query ?? {}) });
    try {
      await page.goto(`http://localhost:${port}/?${q}${v.route ?? '#/'}`);
      await page.waitForSelector('[data-page-ready]', { timeout: 15000 });
      await runSteps(page, v.steps);
      await page.waitForTimeout(v.settle ?? 250);
      const r = wording(await collectText(page));
      r.main.forEach((s) => set.add(s));
      r.shell.forEach((s) => shell.add(s));
    } catch (e) {
      failed++;
      console.log(`FAIL ${p} ${v.name}: ${e.message.split('\n')[0]}`);
    }
    await page.close();
  }
  result[p] = [...set].sort();
  console.log(`${p}: ${result[p].length} strings`);
}
result.shell = [...shell].sort();
console.log(`shell: ${result.shell.length} strings`);
await browser.close();
server?.stop();
mkdirSync(out, { recursive: true });
writeFileSync(join(out, 'strings.json'), JSON.stringify(result, null, 1));
console.log(`wrote screenshots/strings.json${failed ? ` (${failed} visits failed)` : ''}`);
process.exit(failed ? 1 : 0);

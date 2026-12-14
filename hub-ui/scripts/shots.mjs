#!/usr/bin/env node
// Screenshots of the fake-mode app in Playwright WebKit at three window sizes (1100 × 700, 1280 × 800, 2560 × 1440;
// scale 2), optionally side by side with the mockup. Fails on any console.error or uncaught page error.
//
//   node scripts/shots.mjs --port 5173 --page todo [--only <a,b>] [--sizes min,default,large | 1280x800] [--compare]
//   node scripts/shots.mjs --port 5170 --page base --compare      (the base's shell and gallery shots)
//   node scripts/shots.mjs --port 5178 --all
//   --serve: start the fake server itself on a free port and stop it at the end (instead of --port; not both; without
//            either, port 5170)
//   --out <dir>: folder for the PNGs, the .compare.png files and last-run.json (default hub-ui/screenshots/); created
//            if missing, never emptied. Two runs into empty folders can be told apart with shots-compare.mjs.
//   --jobs <n>: shots taken at once (default: half the cores, at most 6; 1 = one after another)
//
// Files are named <shot>@<width>.png (sync-before@1280.png). Shot format and steps: see shot-lib.mjs.
// Exit 0 ok, 1 a shot failed, 2 a usage error.
import { webkit } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { WORKERS, loadShots, openShot, pageNames, parseSizes, pool, root, sizesFor, startServer } from './shot-lib.mjs';

const mockups = resolve(root, '../docs/hub-mockups');

// A usage error: exit 2 (a failed shot is exit 1), like rules.mjs and shots-reads.mjs.
function usage(message) {
  console.error(`shots: ${message}`);
  process.exit(2);
}

function args(argv) {
  const value = (i) => argv[i + 1] ?? usage(`${argv[i]} needs a value`);
  const a = { port: null, serve: false, out: join(root, 'screenshots'), page: null, only: null, sizes: null, compare: false, all: false, jobs: WORKERS };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--port') a.port = Number(value(i++));
    else if (k === '--serve') a.serve = true;
    else if (k === '--out') a.out = resolve(value(i++));
    else if (k === '--page') a.page = value(i++);
    else if (k === '--only') a.only = value(i++).split(',');
    else if (k === '--sizes') a.sizes = value(i++);
    else if (k === '--compare') a.compare = true;
    else if (k === '--all') a.all = true;
    else if (k === '--jobs') a.jobs = Math.max(1, Number(value(i++)) || 1);
    else usage(`unknown argument ${k}`);
  }
  if (!a.page && !a.all) usage('Give --page <page> or --all');
  if (a.serve && a.port !== null) usage('Give --serve or --port, not both');
  if (!a.serve) a.port ??= 5170;
  return a;
}

// Left: the built screen at its real size. Right: the mockup at `scale` (1.15 by default: mockups are drawn small, plan
// 64.2; 1 for library-layout.html, which is drawn at real size).
async function compose(ctx, leftPng, rightPng, file, name, scale = 1.15) {
  const page = await ctx.newPage();
  const src = (b) => `data:image/png;base64,${b.toString('base64')}`;
  await page.setContent(`<!doctype html><html><body style="margin:0;background:#111;color:#999;font:12px -apple-system">
    <div style="display:flex;gap:16px;padding:12px;align-items:flex-start">
      <figure style="margin:0"><figcaption>built · ${name}</figcaption><img id="l" src="${src(leftPng)}" style="display:block"></figure>
      <figure style="margin:0"><figcaption>mockup × ${scale}</figcaption><img id="r" src="${src(rightPng)}" style="display:block"></figure>
    </div></body></html>`);
  await page.waitForLoadState('load');
  await page.evaluate((k) => {
    const l = document.getElementById('l'), r = document.getElementById('r');
    l.style.width = `${l.naturalWidth / 2}px`;
    r.style.width = `${(r.naturalWidth / 2) * k}px`;
  }, scale);
  await page.screenshot({ path: file, fullPage: true, animations: 'disabled' });
  await page.close();
}

const a = args(process.argv.slice(2));
const sizes = parseSizes(a.sizes);
const shots = loadShots(a.all ? pageNames() : [a.page], a.only);
if (a.only) {   // a shot named on no page is a typo, not an empty run
  const missing = a.only.filter((n) => !shots.some((x) => x.name === n));
  if (missing.length) usage(`no shot named ${missing.join(', ')} in ${a.all ? 'any page' : `page "${a.page}"`}`);
}
if (!shots.length) { console.log('No shots.'); process.exit(0); }
mkdirSync(a.out, { recursive: true });
const server = a.serve ? await startServer() : null;
const port = server?.port ?? a.port;
if (server) console.log(`fake server on port ${port}`);
const failures = [];
const taken = [];
let browser;
try {
  browser = await webkit.launch();
  const jobs = shots.flatMap((s) => sizesFor(s, sizes).map((size) => ({ s, size })));
  await pool(browser, jobs, a.jobs, async (ctx, { s, size }) => {
    const label = `${s.name}@${size.w}`;
    const { page, errors, ok } = await openShot(ctx, port, s, size);
    try {
      if (ok) {
        const png = await page.screenshot({ path: join(a.out, `${label}.png`), fullPage: !!s.fullPage, animations: 'disabled' });
        if (s.each) {
          // one picture per matching element as well (e.g. every gallery section)
          const parts = await page.locator(s.each).all();
          for (let i = 0; i < parts.length; i++) await parts[i].screenshot({ path: join(a.out, `${s.name}-${String(i + 1).padStart(2, '0')}@${size.w}.png`), animations: 'disabled' });
        }
        if (a.compare && s.mockup) {
          const m = await ctx.newPage();
          // a mockup state (`mockupState`): the mockup's page opens at <mockup>#<state> in a window big enough that its
          // stage doesn't scale the window down, and the window ([data-win]) is clipped
          if (s.mockupState) await m.setViewportSize({ width: 1700, height: 1200 });
          await m.goto(`${pathToFileURL(join(mockups, s.mockup)).href}${s.mockupState ? `#${s.mockupState}` : ''}`);
          if (s.mockupState) await m.waitForSelector('[data-win]', { timeout: 10000 });
          const clip = s.mockupClip ?? (s.mockupState ? '[data-win]' : null);
          const mp = clip ? await m.locator(clip).first().screenshot({ animations: 'disabled' }) : await m.screenshot({ fullPage: true, animations: 'disabled' });
          await m.close();
          await compose(ctx, png, mp, join(a.out, `${label}.compare.png`), label, s.mockupScale ?? 1.15);
        }
      }
    } catch (e) {
      errors.push(`shot failed: ${e.message.split('\n')[0]}`);
    }
    taken.push(label);
    if (errors.length) failures.push({ name: label, errors });
    console.log(`${errors.length ? 'FAIL' : 'ok  '} ${String(taken.length).padStart(3)}/${jobs.length} ${label}${errors.length ? `  ${errors[0].slice(0, 160)}` : ''}`);
    await page.close();
  });
} finally {
  await browser?.close();
  server?.stop();
}
writeFileSync(join(a.out, 'last-run.json'), JSON.stringify({ shots: taken, failures }, null, 1));
if (failures.length) { console.log(`${failures.length} of ${taken.length} shots failed`); process.exit(1); }
console.log(`${taken.length} shots ok`);

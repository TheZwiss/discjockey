#!/usr/bin/env node
// Writes each shot's `reads` into its shots.json (issue 39 phase 5, group H2): the bridge reads the shot made, taken
// from the fake's call log at the end of its render job (what a read is: scripts/logic/reads.mjs). rules.mjs fails a
// shot whose recording differs from its declaration; run this after a shot or the code behind it changed.
//
//   node scripts/shots-reads.mjs --page P            every shot of page P (`base` is the gallery and shell shots)
//   node scripts/shots-reads.mjs --page P --only a,b only the named shots of that page
//
// Starts its own fake-mode dev server (one run at a time). Each shot opens once, at its render size, and the log is
// read at once. A page is written only when every shot opened and had a log; only `reads` keys change (the edit is
// checked before the file is written). A shot that read nothing is listed: give it `"view": "<ViewReason>"` by hand.
// A shot that declares `view` but reads something, or `reads` but read nothing, is a conflict the script leaves alone.
// Exit codes: 0 done, 1 refused or a conflict, 2 usage error.
import { webkit } from 'playwright';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { WORKERS, loadShots, openShot, pageNames, pool, recordedCalls, renderSize, root, startServer } from './shot-lib.mjs';
import { notReadMethods, onlyReadsChanged, planReads } from './logic/reads.mjs';

function usage(message) {
  console.error(`shots-reads: ${message}\nusage: node scripts/shots-reads.mjs --page <page> [--only a,b]`);
  process.exit(2);
}

function args(argv) {
  const a = { page: null, only: null };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--page') a.page = argv[++i];
    else if (k === '--only') a.only = (argv[++i] ?? '').split(',').filter(Boolean);
    else usage(`unknown argument ${k}`);
  }
  if (!a.page) usage('--page <page> is required');
  if (!pageNames().includes(a.page)) usage(`no page "${a.page}" (pages: ${pageNames().join(', ')})`);
  if (a.only && !a.only.length) usage('--only needs shot names');
  return a;
}

const a = args(process.argv.slice(2));
const file = join(root, a.page === 'base' ? 'src/lib/dev/shots.json' : `src/pages/${a.page}/shots.json`);
const shots = loadShots([a.page], a.only);
if (!shots.length) usage(`page "${a.page}" has no shots`);
if (a.only) {
  const missing = a.only.filter((n) => !shots.some((s) => s.name === n));
  if (missing.length) usage(`no shot named ${missing.join(', ')} in page "${a.page}"`);
}
const notReads = notReadMethods(root);

const recorded = new Map();   // shot name → method names of its call log
const failures = [];
const server = await startServer();
let browser;
try {
  browser = await webkit.launch();
  await pool(browser, shots, WORKERS, async (ctx, shot) => {
    const { page, errors, ok } = await openShot(ctx, server.port, shot, renderSize(shot));
    // nothing between openShot and the log: the check in rules.mjs reads at the same moment
    const calls = ok ? await recordedCalls(page) : null;
    if (!ok) failures.push(`FAIL ${shot.name}: ${errors.at(-1) ?? 'did not open'}`);
    else if (!calls) failures.push(`FAIL ${shot.name}: no call log`);
    else recorded.set(shot.name, calls);
    await page.close();
  });
} finally {
  await browser?.close();
  server.stop();
}

if (failures.length) {
  for (const f of failures.sort()) console.log(f);
  console.log(`shots-reads: ${a.page}: nothing written (${failures.length} shot${failures.length === 1 ? '' : 's'} did not give a recording)`);
  process.exit(1);
}

const before = readFileSync(file, 'utf8');
const plan = planReads(before, recorded, notReads);
for (const l of plan.lines) console.log(l);
let exit = plan.conflicts ? 1 : 0;
if (!onlyReadsChanged(before, plan.text, plan.written)) {
  console.log(`FAIL ${file}: the edit changed more than reads (a bug in setReads)`);
  process.exit(1);
}
if (plan.text !== before) writeFileSync(file, plan.text);
const { added, changed, unchanged, empty } = plan.counts;
console.log(`shots-reads: ${a.page}: ${shots.length} shots · ${added} added · ${changed} changed · ${unchanged} unchanged · ${empty} with no reads`);
process.exit(exit);

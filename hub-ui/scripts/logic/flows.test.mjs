// The flows rule (scripts/logic/flows.mjs) on its fixture app, scripts/logic-fixtures/flows/: one case per file, named
// for what it must give (`good-*`: no finding; `bad-<writes>--<case>`: one finding with that many writes (`two-…`: two);
// `part-*`: helpers), and on the real hub-ui tree for the units the plan names.
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { ARRAY_METHODS, CONTRACT_FILE, HANDLER_KINDS, REGISTRATIONS, flows, flowsRule, flowsRun, writeMethodsFrom, writeMethodsOf } from './flows.mjs';
import { HUB_UI, LogicError, loadProgram } from './program.mjs';

const FIXTURES = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures');
const dir = mkdtempSync(join(tmpdir(), 'flows-'));
afterAll(() => rmSync(dir, { recursive: true, force: true }));

/** @type {ReturnType<typeof loadProgram>} */
let logic, real;
/** @type {ReturnType<typeof flowsRun>} */
let run, realRun;
let realMs = 0;
beforeAll(() => {
  logic = loadProgram({ root: join(FIXTURES, 'flows') });
  run = flowsRun(logic);
  real = loadProgram();
  const t0 = performance.now();
  realRun = flowsRun(real);
  realMs = performance.now() - t0;
}, 60_000);

const byFile = (path) => run.findings.filter((f) => f.file === path);
const unit = (r, file, at, depth = 0) => r.units.find((u) => u.file === file && u.at === at && u.depth === depth);

describe('the fixture app', () => {
  it('has no diagnostics: a type error would type the cases wrongly', () => {
    expect(logic.hostDiagnostics()).toEqual([]);
  });

  it('every case meets its name: good none, bad exactly one of its writes (two-in-one-place: two), part none', () => {
    const cases = logic.files.filter((f) => f.inScope);
    expect(cases.filter((f) => /^(good|bad)-/.test(f.path.split('/').pop())).length).toBeGreaterThan(60);
    for (const file of cases) {
      const name = file.path.split('/').pop();
      const mine = byFile(file.path);
      const m = /^bad-(2|many)--(.+?)\./.exec(name);
      if (m) {
        const writes = m[1] === 'many' ? 'many' : Number(m[1]);
        expect(mine.map((f) => f.writes), name).toEqual(Array(m[2].startsWith('two-') ? 2 : 1).fill(writes));
      } else {
        expect(mine, name).toEqual([]);
      }
    }
  });

  it('out-of-scope files have no unit and no finding', () => {
    const outOfScope = logic.files.filter((f) => !f.inScope).map((f) => f.path);
    expect(outOfScope).toContain('src/lib/spy.test.ts');
    expect(outOfScope).toContain('src/lib/bridge/client.ts');
    for (const f of [...run.findings, ...run.units]) expect(outOfScope).not.toContain(f.file);
  });

  it('names its constants', () => {
    expect(HANDLER_KINDS).toEqual(['template', 'effect', 'listener', 'timer', 'event', 'store']);
    expect(ARRAY_METHODS).toHaveLength(14);
    expect([...new Set(REGISTRATIONS.map((r) => r.kind))]).toEqual(['effect', 'listener', 'timer', 'event', 'store']);
  });
});

describe('writeMethodsOf', () => {
  const sf = (text) => ts.createSourceFile('contract.ts', text, ts.ScriptTarget.ES2022, true);

  it('reads the fixture app\'s three and the real tree\'s 55, first refresh, last set_music_folder', () => {
    expect(writeMethodsOf(logic)).toEqual(['save', 'start', 'stop']);
    const all = writeMethodsOf(real);
    expect(all).toHaveLength(56);
    expect([all[0], all[all.length - 1]]).toEqual(['refresh', 'set_music_folder']);
    expect(real.file(CONTRACT_FILE)).toBeTruthy();
  });

  it('unwraps as const, satisfies and parentheses; a missing or non-literal list is a LogicError', () => {
    expect(writeMethodsFrom(sf("export const WRITE_METHODS = (['a', 'b'] as const) satisfies readonly string[];"))).toEqual(['a', 'b']);
    expect(() => writeMethodsFrom(sf("export const OTHER = ['a'] as const;"))).toThrow(LogicError);
    expect(() => writeMethodsFrom(sf('export const WRITE_METHODS = names;'))).toThrow(/not an array literal/);
    expect(() => writeMethodsFrom(sf("const A = 'a'; export const WRITE_METHODS = [A, 'b'] as const;"))).toThrow(/string literals/);
  });
});

describe('what the run reports', () => {
  it('a finding has its shape; methods are in contract order and reach through a callee of another file', () => {
    const [f] = byFile('src/lib/bad-2--callee.ts');
    expect(f).toEqual({ rule: 'flows', file: 'src/lib/bad-2--callee.ts', at: 'twice', kind: 'writes', line: 3, col: 1, text: expect.stringMatching(/^export async function twice\(\)/), writes: 2, methods: ['save', 'start'] });
    expect(flows(logic)).toEqual(run.findings);
  });

  it('a sequence is one finding, at the innermost unit that holds it', () => {
    expect(byFile('src/lib/bad-2--innermost.ts').map((f) => f.at)).toEqual(['inner']);
    expect(unit(run, 'src/lib/bad-2--innermost.ts', 'outer').writes).toBe(1);
  });

  it('a write on a path that returns, and one on another branch, are not a sequence', () => {
    for (const name of ['good-early-return', 'good-if-else', 'good-loop-return', 'good-switch']) {
      expect(run.units.filter((u) => u.file === `src/lib/${name}.ts`).map((u) => u.writes), name).toEqual([1]);
    }
  });

  it('a write after a return or throw inside try still meets the catch and finally; a break ends the loop it leaves', () => {
    const w = (name) => run.units.filter((u) => u.file === `src/lib/${name}.ts`).map((u) => u.writes);
    expect(w('bad-2--try-return-finally')).toEqual([2]);
    expect(w('bad-2--try-throw-catch')).toEqual([2]);
    for (const name of ['good-try-catch-shows', 'good-try-return-catch', 'good-loop-break', 'good-while-break', 'good-do-while-false']) expect(Math.max(...w(name)), name).toBe(1);
    expect(w('good-switch-break-in-if')).toEqual([1]);
    expect(w('bad-many--labelled-break')).toEqual(['many']);
  });

  it('a recursive pair is many in both members, whichever is counted first', () => {
    const found = byFile('src/lib/bad-many--two-mutual.ts');
    expect(found.map((f) => [f.at, f.writes, f.methods])).toEqual([['a', 'many', ['save']], ['b', 'many', ['save']]]);
    expect(run.units.filter((u) => u.file === 'src/lib/good-cycle-no-write.ts').map((u) => u.writes)).toEqual([0, 0]);
  });

  it('a unit over one write in an in-scope file counts 1 for its users: one sequence, one finding', () => {
    const own = run.units.filter((u) => u.file === 'src/lib/bad-2--innermost.ts').map((u) => [u.at, u.writes]);
    expect(own).toEqual([['inner', 2], ['outer', 1]]);
  });

  it('lists the calls that resolve to no body (a dispatch table too) and not the typed store\'s', () => {
    const sites = run.unresolved.map((u) => `${u.file.replace('src/', '')}:${u.line} ${u.text}`);
    expect(sites).toContain('lib/good-param-call.ts:4 start()');
    expect(sites).toContain('lib/good-interface-call.ts:7 source.stop()');
    expect(sites).toContain('lib/part-unresolved-element.ts:7 table[k]()');
    expect(sites.filter((s) => s.includes('good-typed-store') || s.includes('part-store'))).toEqual([]);
    expect(run.outside).toEqual([]);
  });

  it('counts the handlers of each kind', () => {
    expect(run.handlers).toEqual({ template: 16, effect: 4, listener: 2, timer: 3, event: 2, store: 2 });
    expect(Object.keys(run.handlers)).toEqual(HANDLER_KINDS);
  });

  it('--file limits what is reported to that file, the counts still come from the whole program', () => {
    const one = flowsRun(logic, { file: 'src/lib/bad-2--callee.ts' });
    expect(one.findings.map((f) => f.at)).toEqual(['twice']);
    expect(one.units.map((u) => u.at)).toEqual(['twice']);
    expect(one.handlers).toEqual({ template: 0, effect: 0, listener: 0, timer: 0, event: 0, store: 0 });
  });
});

describe('a write outside any function (the flows-outside fixture app)', () => {
  const app = loadProgram({ root: join(FIXTURES, 'flows-outside') });
  const outsideRun = flowsRun(app);
  const r = flowsRule(app, { allowPath: join(dir, 'none-outside.json') });

  it('has no diagnostics', () => {
    expect(app.hostDiagnostics()).toEqual([]);
  });

  it('every bad-outside-- file is one FAIL line per write, never a finding; good-* has neither', () => {
    const cases = app.files.filter((f) => f.inScope);
    expect(cases.filter((f) => f.path.split('/').pop().startsWith('bad-outside--')).length).toBe(3);
    expect(outsideRun.findings).toEqual([]);
    for (const file of cases) {
      const name = file.path.split('/').pop();
      const mine = outsideRun.outside.filter((o) => o.file === file.path);
      const lines = r.lines.filter((l) => l.startsWith(`FAIL flows ${file.path}:`));
      expect(lines.length, name).toBe(mine.length);
      expect(mine.length > 0, name).toBe(name.startsWith('bad-outside--'));
    }
    expect(outsideRun.outside.map((o) => [o.file, o.method])).toEqual([
      ['src/lib/bad-outside--top-level.ts', 'save'],
      ['src/pages/o/bad-outside--markup.svelte', 'save'],
      ['src/pages/o/bad-outside--markup.svelte', 'start'],
      ['src/pages/o/bad-outside--script.svelte', 'save'],
      ['src/pages/o/bad-outside--script.svelte', 'start'],
    ]);
  });

  it('fails with the line the rule prints, counts in failing, lists them in the JSON, and no allow file excuses them', () => {
    expect(r.failing).toBe(5);
    expect(r.lines[0]).toBe('FAIL flows src/lib/bad-outside--top-level.ts:4:21 save a write outside any function: put it in a handler or an effect');
    expect(r.json.outside).toHaveLength(5);
    expect(r.json.summary.failing).toBe(5);
    const entries = [{ file: 'src/lib/bad-outside--top-level.ts', at: 'boot', writes: 2, reason: 'debt', group: 'V6.3/V6.4', row: null }];
    const path = join(dir, 'excuse-outside.json');
    writeFileSync(path, JSON.stringify({ derive: [], flows: entries }, null, 1));
    const again = flowsRule(app, { allowPath: path });
    expect(again.lines.filter((l) => l.includes('outside any function'))).toHaveLength(5);
  });
});

describe('api used as a value', () => {
  it('stops the run with the file and line', () => {
    const value = loadProgram({ root: join(FIXTURES, 'flows-api-value') });
    expect(() => flowsRun(value)).toThrow(LogicError);
    expect(() => flowsRun(value)).toThrow('api used as a value at src/lib/value.ts:3: the flows check cannot see which method it calls');
  });
});

describe('the real hub-ui tree', () => {
  it('counts a watched-folder add and remove as one write each, and Keep one file as one', () => {
    const file = 'src/lib/components/watchedFoldersFlow.svelte.ts';
    expect(unit(realRun, file, 'WatchedFoldersFlow.add')).toMatchObject({ writes: 1, methods: ['add_watched_folder'] });
    expect(unit(realRun, file, 'WatchedFoldersFlow.remove')).toMatchObject({ writes: 1, methods: ['remove_watched_folder'] });
    expect(unit(realRun, 'src/lib/decisions/flows.svelte.ts', 'DuplicateFlow.#keepOne')).toMatchObject({ writes: 1, methods: ['keep_file'] });
  });

  it('finds the sequences the plan expects, and neither an early return nor the one crates write is one', () => {
    const at = (file, name) => realRun.findings.find((f) => f.file === file && f.at === name);
    expect(at('src/pages/setup/StepSpotify.svelte', 'connect')).toMatchObject({ writes: 2, methods: ['setup_save_client_id', 'setup_spotify_login'] });
    expect(unit(realRun, 'src/lib/stores/hub.ts', 'saveCratesShown')).toMatchObject({ writes: 1, methods: ['set_crates_shown'] });
    expect(at('src/lib/stores/syncScope.ts', 'flush')).toMatchObject({ writes: 'many', methods: ['set_sync_scope'] });
    expect(unit(realRun, 'src/lib/components/accountFlow.svelte.ts', 'AccountFlow.checkAgain').writes).toBe(1);
  });

  it('runs in a few seconds', () => {
    expect(realMs).toBeLessThan(10_000);
    expect(realRun.outside).toEqual([]);
  });
});

describe('flowsRule', () => {
  const entry = (p, extra = {}) => ({ ...p, reason: 'debt', group: 'V6.3/V6.4', row: null, ...extra });
  const write = (name, flows, derive = []) => {
    const path = join(dir, name);
    const sorted = [...flows].sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
    writeFileSync(path, JSON.stringify({ derive, flows: sorted }, null, 1));
    return path;
  };
  const rule = (path, extra = {}) => flowsRule(logic, { allowPath: path, ...extra });
  /** One exact entry per place of the fixture app's findings. */
  const places = () => rule(join(dir, 'none.json')).json.places;
  const CALLEE = 'src/lib/bad-2--callee.ts';
  const LINE = (f) => `FAIL flows ${f.file}:${f.line}:${f.col} ${f.at} ${f.writes} writes: ${f.methods.join(', ')}`;

  it('one exact entry per place: nothing fails, every finding counts as allowed', () => {
    const entries = places().map((p) => entry(p));
    expect(entries.some((e) => e.writes === 'many')).toBe(true);
    const r = rule(write('exact.json', entries));
    expect(r.failing).toBe(0);
    expect(r.lines).toEqual([`flows: ${r.json.summary.handlers} handlers · ${run.units.length} functions · ${run.findings.length} over one write · ${run.findings.length} allowed · 0 failing`]);
    expect(r.json.summary).toEqual({ handlers: 29, functions: run.units.length, findings: run.findings.length, allowed: run.findings.length, failing: 0, missingAllow: false });
    expect(r.json.findings).toEqual(run.findings);
  });

  it('places holds the writes an entry needs, many absorbing, sorted by file then at', () => {
    const p = places();
    expect(p.find((x) => x.at === 'a' && x.file.endsWith('two-mutual.ts'))).toEqual({ file: 'src/lib/bad-many--two-mutual.ts', at: 'a', writes: 'many' });
    expect(p.find((x) => x.file === CALLEE)).toEqual({ file: CALLEE, at: 'twice', writes: 2 });
    expect(p.map((x) => `${x.file}\0${x.at}`)).toEqual(p.map((x) => `${x.file}\0${x.at}`).sort());
    // two units of one place add up (the template arrows of a file share the place `template`)
    const sums = run.findings.filter((f) => f.file === 'src/pages/f/bad-2--bind-setter.svelte');
    expect(p.find((x) => x.file === 'src/pages/f/bad-2--bind-setter.svelte').writes).toBe(sums.reduce((n, f) => n + f.writes, 0));
  });

  it('an entry allowing fewer writes than found fails the place: its line and the "allows" line', () => {
    const entries = places().map((p) => entry(p, p.file === CALLEE ? { writes: 3 } : {}));
    expect(rule(write('more.json', entries)).lines.slice(0, 1)).toEqual([`FAIL allow ${CALLEE} twice: 2 writes now: lower writes to 2`]);
    const fewer = places().filter((p) => p.file !== CALLEE).map((p) => entry(p));
    const r = rule(write('fewer.json', fewer));
    expect(r.failing).toBe(1);
    expect(r.lines[0]).toBe(LINE(run.findings.find((f) => f.file === CALLEE)));
    expect(r.lines[0]).toBe(`FAIL flows ${CALLEE}:3:1 twice 2 writes: save, start`);
  });

  it('an entry allowing more than found asks to lower writes; one allowing less fails with the new one among the lines', () => {
    const entries = [...places().filter((p) => p.file !== CALLEE).map((p) => entry(p)), entry({ file: CALLEE, at: 'twice', writes: 'many' })];
    expect(rule(write('many-entry.json', entries)).lines[0]).toBe(`FAIL allow ${CALLEE} twice: 2 writes now: lower writes to 2`);
    const under = [...places().filter((p) => p.at !== 'again').map((p) => entry(p)), entry({ file: 'src/lib/bad-many--recursion.ts', at: 'again', writes: 5 })];
    expect(rule(write('under.json', under)).lines).toEqual([
      'FAIL flows src/lib/bad-many--recursion.ts:3:1 again many writes: save',
      'FAIL allow src/lib/bad-many--recursion.ts again: many writes, the entry allows 5: a new one is among the lines above',
      expect.stringMatching(/^flows: /),
    ]);
  });

  it('an entry matching nothing is stale; a many entry matches a many finding', () => {
    const entries = [...places().map((p) => entry(p)), entry({ file: 'src/zzz/gone.ts', at: 'f', writes: 2 })];
    const r = rule(write('stale.json', entries));
    expect(r.lines[0]).toBe('FAIL allow src/zzz/gone.ts f: matches nothing: remove it');
    expect(r.json.allow.stale).toHaveLength(1);
    expect(r.json.summary.allowed).toBe(run.findings.length);
  });

  it('a place with no entry fails with its FAIL flows line, and the summary says no allow file', () => {
    const r = rule(join(dir, 'missing.json'));
    expect(r.failing).toBe(run.findings.length);
    expect(r.lines.slice(0, -1)).toEqual(run.findings.map(LINE));
    expect(r.lines.at(-1)).toMatch(/ · 0 allowed · \d+ failing · no derive-allow\.json$/);
    expect(r.json.summary.missingAllow).toBe(true);
  });

  it('an error in the derive section leaves flows matching; an error in its own section gives only the errors', () => {
    const entries = places().map((p) => entry(p));
    const derive = [{ file: 'src/lib/a.ts', at: 'f', count: 0, reason: 'debt', group: 'V6.1/V6.2', row: null }];
    expect(rule(write('derive-error.json', entries, derive)).failing).toBe(0);
    const bad = rule(write('flows-error.json', [entry({ file: CALLEE, at: 'twice', writes: 1 })]));
    expect(bad.lines.slice(0, -1)).toEqual([`FAIL allow derive-allow.json: flows[0] ${CALLEE} twice: writes must be a whole number of at least 2 or "many"`]);
    expect(bad.json.allow.errors).toHaveLength(1);
    expect(bad.json.summary.allowed).toBe(0);
    expect(bad.json.findings).toEqual(run.findings);
  });

  it('`file` limits the findings, the entries and the summary to that file', () => {
    const r = rule(write('file.json', places().map((p) => entry(p))), { file: CALLEE });
    expect(r.lines).toEqual(['flows: 0 handlers · 1 functions · 1 over one write · 1 allowed · 0 failing']);
  });
});

describe('logic.mjs --only flows on the real tree', () => {
  const cli = (...args) => spawnSync(process.execPath, [join(HUB_UI, 'scripts', 'logic.mjs'), ...args], { cwd: HUB_UI, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });

  it('prints FAIL lines and one summary line, and exits 0 or 1', () => {
    const r = cli('--only', 'flows');
    expect([0, 1]).toContain(r.status);
    const lines = r.stdout.trimEnd().split('\n');
    expect(lines.at(-1)).toMatch(/^flows: \d+ handlers · \d+ functions · \d+ over one write · \d+ allowed · \d+ failing( · no derive-allow\.json)?$/);
    expect(lines.slice(0, -1).every((l) => /^FAIL (flows \S+:\d+:\d+ \S+ (\d+|many) writes: [a-z_, ]+|allow )/.test(l))).toBe(true);
  }, 60_000);

  it('--json: the keys of the interface the allow file is seeded from', () => {
    const r = cli('--only', 'flows', '--json');
    const { flows: f } = JSON.parse(r.stdout);
    expect(Object.keys(f)).toEqual(['findings', 'places', 'summary', 'handlers', 'allow', 'unresolved', 'outside']);
    for (const x of f.findings) expect(Object.keys(x)).toEqual(['rule', 'file', 'at', 'kind', 'line', 'col', 'text', 'writes', 'methods']);
    expect(Object.keys(f.summary)).toEqual(['handlers', 'functions', 'findings', 'allowed', 'failing', 'missingAllow']);
    expect(Object.keys(f.handlers)).toEqual(HANDLER_KINDS);
    expect(f.places.every((p) => p.writes === 'many' || p.writes >= 2)).toBe(true);
  }, 60_000);

  it('a file out of scope has nothing to report', () => {
    const r = cli('--only', 'flows', '--file', 'src/lib/format.ts');
    expect(r.status).toBe(0);
    expect(r.stdout).toMatch(/^flows: 0 handlers · 0 functions · 0 over one write · 0 allowed · 0 failing( · no derive-allow\.json)?\n$/);
  }, 60_000);
});

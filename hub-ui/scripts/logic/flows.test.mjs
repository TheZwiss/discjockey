// The flows rule (scripts/logic/flows.mjs) on its fixture app, scripts/logic-fixtures/flows/: one case per file, named
// for what it must give (`good-*`: no finding; `bad-<writes>--<case>`: one finding with that many writes (`two-…`: two);
// `part-*`: helpers), and on the real hub-ui tree for the three units the plan names.
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { beforeAll, describe, expect, it } from 'vitest';
import { ARRAY_METHODS, CONTRACT_FILE, HANDLER_KINDS, REGISTRATIONS, flows, flowsRun, writeMethodsFrom, writeMethodsOf } from './flows.mjs';
import { LogicError, loadProgram } from './program.mjs';

const FIXTURES = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures');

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
    expect(all).toHaveLength(55);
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

  it('a recursive pair is many in both members, whichever is counted first', () => {
    const found = byFile('src/lib/bad-many--two-mutual.ts');
    expect(found.map((f) => [f.at, f.writes, f.methods])).toEqual([['a', 'many', ['save']], ['b', 'many', ['save']]]);
    expect(run.units.filter((u) => u.file === 'src/lib/good-cycle-no-write.ts').map((u) => u.writes)).toEqual([0, 0]);
  });

  it('a unit over one write in an in-scope file counts 1 for its users: one sequence, one finding', () => {
    const own = run.units.filter((u) => u.file === 'src/lib/bad-2--innermost.ts').map((u) => [u.at, u.writes]);
    expect(own).toEqual([['inner', 2], ['outer', 1]]);
  });

  it('lists the calls that resolve to no body and not the typed store\'s, and the writes outside any unit', () => {
    const sites = run.unresolved.map((u) => `${u.file.replace('src/', '')}:${u.line} ${u.text}`);
    expect(sites).toContain('lib/good-param-call.ts:4 start()');
    expect(sites).toContain('lib/good-interface-call.ts:7 source.stop()');
    expect(sites.filter((s) => s.includes('good-typed-store') || s.includes('part-store'))).toEqual([]);
    expect(run.outside).toEqual([{ file: 'src/lib/good-top-level.ts', line: 4, col: 21, method: 'save' }]);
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

  it('finds the three sequences the plan expects, and an early return is not one', () => {
    const at = (file, name) => realRun.findings.find((f) => f.file === file && f.at === name);
    expect(at('src/pages/setup/StepSpotify.svelte', 'connect')).toMatchObject({ writes: 2, methods: ['setup_save_client_id', 'setup_spotify_login'] });
    expect(at('src/lib/stores/hub.ts', 'saveCratesShown')).toMatchObject({ writes: 'many', methods: ['set_crates_shown'] });
    expect(at('src/lib/stores/syncScope.ts', 'flush')).toMatchObject({ writes: 'many', methods: ['set_sync_scope'] });
    expect(unit(realRun, 'src/lib/components/accountFlow.svelte.ts', 'AccountFlow.checkAgain').writes).toBe(1);
  });

  it('runs in a few seconds', () => {
    expect(realMs).toBeLessThan(10_000);
    expect(realRun.outside).toEqual([]);
  });
});

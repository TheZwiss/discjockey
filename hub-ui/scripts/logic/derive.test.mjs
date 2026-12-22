// The derive rule (scripts/logic/derive.mjs) on its fixture app, scripts/logic-fixtures/derive/: one case per file,
// named for what it must give (`good-*`: no finding; `bad-<kind>--<case>`: one finding of that kind; `part-*`: helpers).
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { KINDS, MEANING_CLASSES, MEANING_PROPS, derive, deriveRule, deriveRun } from './derive.mjs';
import { HUB_UI, loadProgram } from './program.mjs';

const FIXTURES = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures');
const dir = mkdtempSync(join(tmpdir(), 'derive-'));
afterAll(() => rmSync(dir, { recursive: true, force: true }));

/** @type {ReturnType<typeof loadProgram>} */
let logic, programLogic;
/** @type {ReturnType<typeof derive>} */
let findings;
beforeAll(() => {
  logic = loadProgram({ root: join(FIXTURES, 'derive') });
  programLogic = loadProgram({ root: join(FIXTURES, 'program') });
  findings = derive(logic);
}, 60_000);

const namesOf = () => logic.files.map((f) => f.path.split('/').pop()).filter((n) => /^(good|bad|part)-/.test(n));
const byFile = (path) => findings.filter((f) => f.file === path);

describe('the fixture app', () => {
  it('has no diagnostics: a type error would type the cases wrongly', () => {
    expect(logic.hostDiagnostics()).toEqual([]);
  });

  it('every case meets its name: good none, bad exactly one of its kind (two-in-one-place: two), part none', () => {
    const names = namesOf();
    expect(names.length).toBeGreaterThan(40);
    for (const file of logic.files.filter((f) => f.inScope)) {
      const name = file.path.split('/').pop();
      const mine = byFile(file.path);
      const m = /^bad-([a-z-]+?)--(.+?)\./.exec(name);
      if (m) {
        expect(KINDS, name).toContain(m[1]);
        expect(mine.map((f) => f.kind), name).toEqual(Array(m[2].startsWith('two-') ? 2 : 1).fill(m[1]));
      } else {
        expect(mine, name).toEqual([]);
      }
    }
  });

  it('names its constants: the kinds, the meaning props and the twenty meaning classes', () => {
    expect(KINDS).toEqual(['arith', 'compare', 'method', 'lookup', 'string', 'call', 'cast', 'meaning', 'view-misuse']);
    expect(MEANING_PROPS).toEqual(['tone', 'dim', 'badge', 'off']);
    expect(MEANING_CLASSES).toHaveLength(20);
  });
});

describe('findings', () => {
  it('a nested disallowed expression is one finding with the whole expression as its text', () => {
    expect(byFile('src/lib/bad-arith--nested.ts')).toEqual([
      { rule: 'derive', file: 'src/lib/bad-arith--nested.ts', at: 'nested', kind: 'arith', line: 4, col: 10, text: '(a.limit + b.used) > 3' },
    ]);
  });

  it('a meaning position holding a computation is a finding at the template expression', () => {
    expect(byFile('src/pages/f/bad-meaning--ternary.svelte')).toEqual([
      { rule: 'derive', file: 'src/pages/f/bad-meaning--ternary.svelte', at: 'template', kind: 'meaning', line: 7, col: 13, text: "r.off ? 'bad' : 'good'" },
    ]);
  });

  it('a class member is named by its class and member', () => {
    expect(byFile('src/lib/bad-method--class.svelte.ts')).toEqual([
      { rule: 'derive', file: 'src/lib/bad-method--class.svelte.ts', at: 'Flow.pick', kind: 'method', line: 5, col: 12, text: 'p.rows.find((x) => x.off)' },
    ]);
  });

  it('are sorted by file, line, column, kind; out-of-scope files have none', () => {
    const key = (f) => [f.file, f.line, f.col];
    const sorted = [...findings].sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || a.line - b.line || a.col - b.col);
    expect(findings.map(key)).toEqual(sorted.map(key));
    expect(findings.every((f) => logic.file(f.file).inScope)).toBe(true);
    expect(derive(logic, { file: 'src/lib/format.ts' })).toEqual([]);
    expect(derive(logic, { file: 'src/lib/bad-arith--minus.ts' })).toHaveLength(1);
  });

  it('two findings in one place stay two (the allow file counts them)', () => {
    expect(byFile('src/lib/bad-arith--two-in-one-place.ts').map((f) => [f.at, f.line])).toEqual([['twice', 5], ['twice', 6]]);
  });

  it('a payload guard is judged by its arguments, not as a value', () => {
    expect(byFile('src/pages/f/good-4-condition.svelte')).toEqual([]);
  });

  it('a class member read through an instance is a carrier read at the member that computes on it', () => {
    expect(byFile('src/lib/bad-arith--carrier-field.svelte.ts')).toEqual([
      { rule: 'derive', file: 'src/lib/bad-arith--carrier-field.svelte.ts', at: 'Usage.double', kind: 'arith', line: 9, col: 12, text: 'this.left * 2' },
    ]);
  });
});

/** The cases that need carriers: no finding without them (§4.4). */
const CARRIER_CASES = [
  'src/lib/bad-arith--carrier-destructure.ts',
  'src/lib/bad-arith--carrier-field.svelte.ts',
  'src/lib/bad-arith--carrier-local.ts',
  'src/lib/bad-arith--carrier-map-filter.ts',
  'src/lib/bad-arith--carrier-map-literal.ts',
  'src/lib/bad-arith--carrier-object-copy.ts',
  'src/lib/bad-arith--carrier-return.ts',
  'src/lib/bad-arith--carrier-view-sink.svelte.ts',
  'src/lib/bad-compare--carrier-param.ts',
  'src/pages/f/bad-compare--carrier-derived-by.svelte',
  'src/pages/f/bad-compare--carrier-each.svelte',
  'src/pages/f/bad-compare--carrier-prop.svelte',
];

describe('carriers', () => {
  it('without them the carrier cases have no finding and every other finding is the same', () => {
    const without = derive(logic, { carriers: false });
    expect(without.filter((f) => CARRIER_CASES.includes(f.file))).toEqual([]);
    expect(findings.filter((f) => !CARRIER_CASES.includes(f.file))).toEqual(without);
    for (const path of CARRIER_CASES) expect(byFile(path), path).toHaveLength(1);
  });

  it('the fixed point takes at least two rounds, and its sets hold declaration nodes, never symbols', () => {
    const run = deriveRun(logic);
    expect(run.rounds).toBeGreaterThanOrEqual(2);
    expect(deriveRun(logic, { carriers: false }).rounds).toBe(1);
    expect(run.carriers).toEqual({ values: run.declarations.values.size, functions: run.declarations.functions.size });
    expect(run.carriers.values).toBeGreaterThan(5);
    expect(run.carriers.functions).toBeGreaterThan(2);
    for (const d of [...run.declarations.values, ...run.declarations.functions]) {
      expect(typeof d.getSourceFile, ts.SyntaxKind[d.kind]).toBe('function');
      expect(d.escapedName).toBeUndefined();
    }
  });

  it('a copy keeps no carrier when it only formats: `plural(n, …)` of a copied count is no finding', () => {
    expect(byFile('src/lib/good-carrier.ts')).toEqual([]);
    expect(deriveRun(logic).declarations.values.size).toBeGreaterThan(0);
  });

  it('a prop reaches its child by the declaration both sides share (the parent sits in another file)', () => {
    expect(derive(logic, { file: 'src/pages/f/bad-compare--carrier-prop.svelte' })).toHaveLength(1);
    expect(derive(logic, { file: 'src/pages/f/part-prop-parent.svelte' })).toEqual([]);
  });

  it('a computed key of a destructuring pattern is a lookup, with or without carriers', () => {
    for (const carriers of [true, false]) {
      expect(derive(logic, { carriers }).filter((f) => f.file === 'src/lib/bad-lookup--pattern-key.ts').map((f) => f.kind)).toEqual(['lookup']);
    }
  });
});

describe('the walker', () => {
  for (const [name, get] of [['derive', () => logic], ['program', () => programLogic]]) {
    it(`${name} root: a read has a site exactly when it is in the template, and its tsNode holds the read`, () => {
      let templateReads = 0;
      for (const file of get().files) {
        for (const r of get().reads(file)) {
          if (r.where === 'script') { expect(r.site, `${file.path}:${r.line}`).toBeNull(); continue; }
          templateReads++;
          expect(r.site, `${file.path}:${r.line}`).not.toBeNull();
          expect(r.site.tsNode.getStart(file.sf) <= r.node.getStart(file.sf) && r.node.getEnd() <= r.site.tsNode.getEnd()).toBe(true);
        }
      }
      expect(templateReads).toBeGreaterThan(5);
    });
  }

  it('empty carriers change nothing: the same reads in the same order, for every file of both roots', () => {
    const none = () => ({ values: new Set(), functions: new Set() });
    let compared = 0;
    for (const l of [logic, programLogic]) {
      for (const file of l.files) {
        const plain = l.reads(file).map((r) => r.node);
        expect(l.collectReads(file, none()).map((r) => r.node), file.path).toEqual(plain);
        compared += plain.length;
      }
    }
    expect(compared).toBeGreaterThan(50);
  });

  it('bridgeMethod names the method of `api.<m>(…)`, and nothing else', () => {
    const file = logic.file('src/pages/f/good-8-arguments.svelte');
    const calls = [];
    (function visit(n) {
      if (ts.isCallExpression(n)) calls.push(n);
      ts.forEachChild(n, visit);
    })(file.sf);
    const names = calls.map((c) => logic.bridgeMethod(c));
    expect(names).toContain('save');
    expect(names.filter((m) => m !== null)).toEqual(['save']);
    expect(logic.bridgeMethod(null)).toBeNull();
  });
});

describe('deriveRule', () => {
  const places = () => {
    const groups = new Map();
    for (const f of findings) groups.set(`${f.file}\0${f.at}`, [...(groups.get(`${f.file}\0${f.at}`) ?? []), f]);
    return [...groups.values()].map((g) => ({ file: g[0].file, at: g[0].at, count: g.length })).sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
  };
  const entry = (p, extra = {}) => ({ ...p, reason: 'debt', group: 'V6.1/V6.2', row: null, ...extra });
  const write = (name, derive) => {
    const path = join(dir, name);
    writeFileSync(path, JSON.stringify({ derive, flows: [] }, null, 1));
    return path;
  };
  const run = (path, extra = {}) => deriveRule(logic, { allowPath: path, ...extra });
  const PLACE = 'src/lib/bad-arith--two-in-one-place.ts';

  it('one exact entry per place: nothing fails and the summary counts debt and view', () => {
    const entries = places().map((p, i) => (i % 9 === 0 ? { file: p.file, at: p.at, count: p.count, reason: 'width', why: 'a bar width' } : entry(p)));
    const views = entries.filter((e) => e.reason === 'width').reduce((n, e) => n + e.count, 0);   // the findings of the view places
    expect(entries.filter((e) => e.reason === 'width').length).toBeGreaterThan(2);
    const r = run(write('exact.json', entries));
    expect(r.failing).toBe(0);
    expect(r.lines).toEqual([`derive: ${findings.length} findings in ${entries.length} places · ${findings.length} allowed (${findings.length - views} debt, ${views} view) · 0 failing`]);
    expect(r.json.summary).toEqual({ findings: findings.length, places: entries.length, allowed: findings.length, debt: findings.length - views, view: views, failing: 0, missingAllow: false });
    expect(r.json.findings).toEqual(findings);
  });

  it('an entry allowing fewer than found fails the place: its findings and the "allows" line', () => {
    const entries = places().map((p) => entry(p, p.file === PLACE ? { count: 1 } : {}));
    const r = run(write('lower.json', entries));
    expect(r.failing).toBe(3);
    expect(r.lines.slice(0, 3)).toEqual([
      'FAIL derive src/lib/bad-arith--two-in-one-place.ts:5:16 twice arith: r.n / 2',
      'FAIL derive src/lib/bad-arith--two-in-one-place.ts:6:16 twice arith: r.limit % 7',
      `FAIL allow ${PLACE} twice: 2 findings, the entry allows 1: a new one is among the lines above`,
    ]);
    expect(r.lines[3]).toMatch(/^derive: \d+ findings in \d+ places · \d+ allowed \(\d+ debt, 0 view\) · 3 failing$/);
  });

  it('an entry allowing more than found asks to lower the count; an entry with no finding is stale', () => {
    const entries = [...places().map((p) => entry(p, p.file === PLACE ? { count: 5 } : {})), entry({ file: 'src/zzz/gone.ts', at: 'f', count: 1 })];
    const r = run(write('higher.json', entries));
    expect(r.lines.slice(0, 2)).toEqual([
      `FAIL allow ${PLACE} twice: 2 findings now: lower count to 2`,
      'FAIL allow src/zzz/gone.ts f: matches nothing: remove it',
    ]);
    expect(r.failing).toBe(2);
    expect(r.json.allow.stale).toHaveLength(1);
    expect(r.json.allow.wrongCount).toHaveLength(1);
  });

  it('a place with no entry fails with its FAIL derive line', () => {
    const r = run(write('partial.json', places().filter((p) => p.file !== 'src/lib/bad-arith--minus.ts').map((p) => entry(p))));
    expect(r.failing).toBe(1);
    expect(r.lines[0]).toBe('FAIL derive src/lib/bad-arith--minus.ts:4:10 minus arith: r.limit - r.used');
  });

  it('an invalid allow file gives only its errors (and the summary); the findings stay in the JSON', () => {
    const r = run(write('invalid.json', [entry({ file: 'src/lib/a.ts', at: 'f', count: 0 })]));
    expect(r.lines.slice(0, -1)).toEqual(['FAIL allow derive-allow.json: derive[0] src/lib/a.ts f: count must be a whole number of at least 1']);
    expect(r.failing).toBe(1);
    expect(r.json.allow.errors).toHaveLength(1);
    expect(r.json.findings).toEqual(findings);
    expect(r.json.summary.allowed).toBe(0);
  });

  it('an error in the flows section leaves derive matching; a whole-file error stops it', () => {
    const entries = places().map((p) => entry(p));
    const path = join(dir, 'flows-error.json');
    writeFileSync(path, JSON.stringify({ derive: entries, flows: [{ file: 'src/lib/a.ts', at: 'f', writes: 1, reason: 'debt', group: 'V6.1/V6.2', row: null }] }, null, 1));
    const r = run(path);
    expect(r.failing).toBe(0);
    expect(r.json.allow.errors).toEqual([]);
    writeFileSync(path, '{');
    expect(run(path).json.allow.errors).toHaveLength(1);
  });

  it('a missing allow file: every finding fails and the summary says so', () => {
    const r = run(join(dir, 'missing.json'));
    expect(r.failing).toBe(findings.length);
    expect(r.lines.at(-1)).toBe(`derive: ${findings.length} findings in ${places().length} places · 0 allowed (0 debt, 0 view) · ${findings.length} failing · no derive-allow.json`);
    expect(r.json.summary.missingAllow).toBe(true);
  });

  it('`file` limits the findings and the entries to that file', () => {
    const entries = places().map((p) => entry(p));
    const r = run(write('file.json', entries), { file: PLACE });
    expect(r.failing).toBe(0);
    expect(r.lines).toEqual(['derive: 2 findings in 1 places · 2 allowed (2 debt, 0 view) · 0 failing']);
    expect(run(join(dir, 'missing.json'), { file: 'src/lib/format.ts' }).lines).toEqual(['derive: 0 findings in 0 places · 0 allowed (0 debt, 0 view) · 0 failing · no derive-allow.json']);
  });
});

describe('logic.mjs --only derive on the real tree', () => {
  const cli = (...args) => spawnSync(process.execPath, [join(HUB_UI, 'scripts', 'logic.mjs'), ...args], { cwd: HUB_UI, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });

  it('prints FAIL lines and one summary line, and exits 0 or 1', () => {
    const r = cli('--only', 'derive');
    expect([0, 1]).toContain(r.status);
    const lines = r.stdout.trimEnd().split('\n');
    expect(lines.at(-1)).toMatch(/^derive: \d+ findings in \d+ places · \d+ allowed \(\d+ debt, \d+ view\) · \d+ failing( · no derive-allow\.json)?$/);
    expect(lines.slice(0, -1).every((l) => /^FAIL (derive \S+:\d+:\d+ \S+ [a-z-]+: |allow )/.test(l))).toBe(true);
  }, 60_000);

  it('a file out of scope has no findings', () => {
    const r = cli('--only', 'derive', '--file', 'src/lib/format.ts');
    expect(r.status).toBe(0);
    expect(r.stdout).toMatch(/^derive: 0 findings in 0 places · 0 allowed \(0 debt, 0 view\) · 0 failing( · no derive-allow\.json)?\n$/);
  }, 60_000);

  it('--json: every finding has the seven keys and the summary counts them', () => {
    const r = cli('--only', 'derive', '--json');
    const { derive: d } = JSON.parse(r.stdout);
    expect(d.findings.length).toBe(d.summary.findings);
    for (const f of d.findings) expect(Object.keys(f)).toEqual(['rule', 'file', 'at', 'kind', 'line', 'col', 'text']);
    expect(Object.keys(d)).toEqual(['findings', 'summary', 'allow', 'carriers']);
    expect(Object.keys(d.summary)).toEqual(['findings', 'places', 'allowed', 'debt', 'view', 'failing', 'missingAllow']);
    expect(Object.keys(d.allow)).toEqual(['errors', 'failing', 'stale', 'wrongCount']);
  }, 60_000);
});

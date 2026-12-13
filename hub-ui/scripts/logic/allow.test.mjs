// The allow file's reader and matcher (scripts/logic/allow.mjs): pure, no TypeScript program. Allow files are written to
// a temp folder; none lives in the repo.
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterAll, describe, expect, it } from 'vitest';
import { ALLOW_FILE, DEBT_GROUPS, DEBT_ROWS, allowLines, matchAllow, parseAllow, readAllow, sectionErrors } from './allow.mjs';

const REASONS = ['layout', 'width', 'open_panel', 'selection', 'focus', 'hover', 'scroll', 'player', 'timer', 'draft', 'view_pref', 'loading'];
const REASON_LIST = REASONS.join(', ');
const dir = mkdtempSync(join(tmpdir(), 'allow-'));
afterAll(() => rmSync(dir, { recursive: true, force: true }));

const debt = (file, at, count, extra = {}) => ({ file, at, count, reason: 'debt', group: 'V6.1/V6.2', row: 3, ...extra });
const view = (file, at, count, extra = {}) => ({ file, at, count, reason: 'width', why: 'a bar width', ...extra });
const flowsDebt = (file, at, writes) => ({ file, at, writes, reason: 'debt', group: 'V6.3/V6.4', row: null });
const text = (derive, flows = []) => JSON.stringify({ derive, flows }, null, 1);
const errorsOf = (derive, flows = []) => parseAllow(text(derive, flows), REASONS).errors;
const A = 'src/lib/a.ts', B = 'src/pages/p/Page.svelte';

describe('constants', () => {
  it('the file name, the six debt groups and the 38 rows', () => {
    expect(ALLOW_FILE).toBe('derive-allow.json');
    expect(DEBT_GROUPS).toEqual(['V6.1/V6.2', 'V6.3/V6.4', 'V6.5/V6.6', 'V6.7/V6.8', 'V6.9/V6.10', 'V6.11/V6.12']);
    expect(DEBT_ROWS).toBe(38);
  });
});

describe('readAllow / parseAllow', () => {
  it('a missing file is an empty one, without an error', () => {
    expect(readAllow(join(dir, 'nothing.json'), REASONS)).toEqual({ entries: { derive: [], flows: [] }, errors: [], missing: true });
  });

  it('a valid file with both sections: a debt entry with row null, a view entry, flows with "many"', () => {
    const derive = [debt(A, 'f', 2, { row: null }), view(B, 'template', 1)];
    const flows = [flowsDebt(A, 'g', 'many'), { file: B, at: 'save', writes: 2, reason: 'selection', why: 'a pick' }];
    const path = join(dir, 'valid.json');
    writeFileSync(path, text(derive, flows));
    expect(readAllow(path, REASONS)).toEqual({ entries: { derive, flows }, errors: [], missing: false });
  });

  it('parseAllow on a string gives what readAllow gives on its file', () => {
    const path = join(dir, 'same.json');
    writeFileSync(path, text([debt(A, 'f', 1), debt(A, 'e', 1)]));
    const { missing, ...read } = readAllow(path, REASONS);
    expect(missing).toBe(false);
    expect(parseAllow(text([debt(A, 'f', 1), debt(A, 'e', 1)]), REASONS)).toEqual(read);
    expect(read.errors).toEqual([`derive[1] ${A} e: not sorted: entries go by file, then at`]);
  });

  it('a file that is not JSON', () => {
    const { errors } = parseAllow('{ "derive": [', REASONS);
    expect(errors).toHaveLength(1);
    expect(errors[0]).toMatch(/^not valid JSON: .+/);
  });

  it('the top level', () => {
    const top = 'the top level must be { "derive": […], "flows": […] }';
    expect(parseAllow('[]', REASONS).errors).toEqual([top]);
    expect(parseAllow('null', REASONS).errors).toEqual([top]);
    expect(parseAllow('{ "derive": [] }', REASONS).errors).toEqual([top]);
    expect(parseAllow('{ "derive": {}, "flows": [] }', REASONS).errors).toEqual([top]);
    expect(parseAllow('{ "derive": [], "flows": [], "other": [] }', REASONS).errors).toEqual(['unknown key other']);
  });

  it('an entry that is no object', () => {
    expect(errorsOf([7])).toEqual(['derive[0]: must be an object']);
  });

  it('unknown keys, and count / writes in the wrong section', () => {
    expect(errorsOf([debt(A, 'f', 1, { colour: 1 })])).toEqual([`derive[0] ${A} f: unknown key colour`]);
    expect(errorsOf([debt(A, 'f', 1, { writes: 2 })])).toEqual([`derive[0] ${A} f: unknown key writes`]);
    expect(errorsOf([], [{ ...flowsDebt(A, 'f', 2), count: 2 }])).toEqual([`flows[0] ${A} f: unknown key count`]);
  });

  it('file and at', () => {
    expect(errorsOf([debt('lib/a.ts', 'f', 1)])).toEqual(['derive[0] lib/a.ts f: file must be a path under src/']);
    expect(errorsOf([debt('src/', 'f', 1)])).toEqual(['derive[0] src/ f: file must be a path under src/']);
    expect(errorsOf([debt(undefined, 'f', 1)])).toEqual(['derive[0] f: file must be a path under src/']);
    expect(errorsOf([debt(A, '', 1)])).toEqual([`derive[0] ${A}: at must be a non-empty string`]);
    expect(errorsOf([debt(A, 4, 1)])).toEqual([`derive[0] ${A}: at must be a non-empty string`]);
  });

  it('count (derive) and writes (flows)', () => {
    const count = 'count must be a whole number of at least 1';
    for (const bad of [0, 1.5, '2', null, undefined, -1]) expect(errorsOf([debt(A, 'f', bad)]), String(bad)).toEqual([`derive[0] ${A} f: ${count}`]);
    const writes = 'writes must be a whole number of at least 2 or "many"';
    for (const bad of [1, 0, 2.5, '3', 'some', null]) expect(errorsOf([], [flowsDebt(A, 'f', bad)]), String(bad)).toEqual([`flows[0] ${A} f: ${writes}`]);
    expect(errorsOf([], [flowsDebt(A, 'f', 'many'), flowsDebt(A, 'g', 2)])).toEqual([]);
  });

  it('the reason', () => {
    expect(errorsOf([debt(A, 'f', 1, { reason: 'later' })])).toEqual([
      `derive[0] ${A} f: reason later is neither debt nor a view reason (${REASON_LIST})`,
    ]);
    expect(errorsOf([debt(A, 'f', 1, { reason: 3 })])[0]).toMatch(/: reason 3 is neither debt/);
  });

  it('debt: group, row and why', () => {
    const needs = `debt needs group (one of ${DEBT_GROUPS.join(', ')}) and row (1-38 or null)`;
    expect(errorsOf([debt(A, 'f', 1, { group: 'V7' })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([debt(A, 'f', 1, { group: undefined })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([debt(A, 'f', 1, { row: 0 })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([debt(A, 'f', 1, { row: 39 })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([debt(A, 'f', 1, { row: undefined })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([debt(A, 'f', 1, { row: 38 }), debt(B, 'f', 1, { row: 1 })])).toEqual([]);
    expect(errorsOf([debt(A, 'f', 1, { why: 'no' })])).toEqual([`derive[0] ${A} f: debt takes no why`]);
  });

  it('a view reason: why and no group or row', () => {
    const needs = 'a view reason needs why (1-160 characters)';
    expect(errorsOf([view(A, 'f', 1, { why: undefined })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([view(A, 'f', 1, { why: '' })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([view(A, 'f', 1, { why: '  ' })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([view(A, 'f', 1, { why: 'x'.repeat(161) })])).toEqual([`derive[0] ${A} f: ${needs}`]);
    expect(errorsOf([view(A, 'f', 1, { why: 'x'.repeat(160) })])).toEqual([]);
    expect(errorsOf([view(A, 'f', 1, { group: 'V6.1/V6.2' })])).toEqual([`derive[0] ${A} f: a view reason takes no group or row`]);
    expect(errorsOf([view(A, 'f', 1, { row: null })])).toEqual([`derive[0] ${A} f: a view reason takes no group or row`]);
  });

  it('order and duplicates: JavaScript string order on file, then at; the same place twice', () => {
    const order = 'not sorted: entries go by file, then at';
    expect(errorsOf([debt(B, 'a', 1), debt(A, 'a', 1)])).toEqual([`derive[1] ${A} a: ${order}`]);
    expect(errorsOf([debt(A, 'b', 1), debt(A, 'a', 1)])).toEqual([`derive[1] ${A} a: ${order}`]);
    expect(errorsOf([debt(A, 'B', 1), debt(A, 'a', 1)])).toEqual([]);   // uppercase sorts before lowercase
    expect(errorsOf([debt(A, 'a', 1), debt(A, 'a', 1)])).toEqual([`derive[1] ${A} a: listed twice`]);
    expect(errorsOf([debt(A, 'a', 1), debt(A, 'b', 1), debt(A, 'a', 1)])).toEqual([`derive[2] ${A} a: listed twice`]);
    // the same place in the two sections is two places
    expect(errorsOf([debt(A, 'a', 1)], [flowsDebt(A, 'a', 2)])).toEqual([]);
  });

  it('every problem is reported, in section and entry order', () => {
    expect(errorsOf([debt(A, 'f', 0), debt(A, 'e', 1)], [flowsDebt(A, 'f', 1)])).toEqual([
      `derive[0] ${A} f: count must be a whole number of at least 1`,
      `derive[1] ${A} e: not sorted: entries go by file, then at`,
      `flows[0] ${A} f: writes must be a whole number of at least 2 or "many"`,
    ]);
  });
});

describe('matchAllow', () => {
  const f = (file, at, n = 0) => ({ file, at, n });
  const key = (list) => list.map((x) => `${x.file} ${x.at} ${x.n}`);

  it('exact counts are allowed', () => {
    const entries = [debt(A, 'f', 2), debt(B, 'template', 1)];
    const m = matchAllow([f(A, 'f', 1), f(A, 'f', 2), f(B, 'template')], entries);
    expect(m).toEqual({ allowed: [{ entry: entries[0], found: 2 }, { entry: entries[1], found: 1 }], failing: [], stale: [], wrongCount: [] });
  });

  it('a place with no entry fails, with every finding of the place', () => {
    const m = matchAllow([f(A, 'f', 1), f(A, 'f', 2)], []);
    expect(key(m.failing)).toEqual([`${A} f 1`, `${A} f 2`]);
    expect(m.wrongCount).toEqual([]);
  });

  it('more than the entry allows: the group fails and the entry is a wrong count', () => {
    const entries = [debt(A, 'f', 1)];
    const m = matchAllow([f(A, 'f', 1), f(A, 'f', 2)], entries);
    expect(key(m.failing)).toEqual([`${A} f 1`, `${A} f 2`]);
    expect(m.wrongCount).toEqual([{ entry: entries[0], found: 2 }]);
    expect(m.allowed).toEqual([]);
  });

  it('fewer than the entry allows: a wrong count only, nothing fails', () => {
    const entries = [debt(A, 'f', 3)];
    const m = matchAllow([f(A, 'f', 1)], entries);
    expect(m).toEqual({ allowed: [], failing: [], stale: [], wrongCount: [{ entry: entries[0], found: 1 }] });
  });

  it('an entry with no finding is stale', () => {
    const entries = [debt(A, 'f', 1), debt(B, 'g', 1)];
    expect(matchAllow([f(A, 'f')], entries).stale).toEqual([entries[1]]);
  });

  it('flows: a measure that may say "many"; many equals many and is more than any number', () => {
    const measure = (group) => (group.some((x) => x.many) ? 'many' : group.length);
    const entries = [flowsDebt(A, 'many', 'many'), flowsDebt(A, 'two', 2), flowsDebt(B, 'low', 'many')];
    const m = matchAllow(
      [{ ...f(A, 'many'), many: true }, { ...f(A, 'two'), many: true }, f(A, 'two'), f(B, 'low'), f(B, 'low')],
      entries,
      measure,
    );
    expect(m.allowed).toEqual([{ entry: entries[0], found: 'many' }]);
    expect(m.wrongCount).toEqual([{ entry: entries[1], found: 'many' }, { entry: entries[2], found: 2 }]);
    expect(key(m.failing)).toEqual([`${A} two 0`, `${A} two 0`]);
  });
});

describe('allowLines', () => {
  it('derive: errors, more, fewer and stale, with the file name of the allow file', () => {
    const entries = [debt(A, 'more', 1), debt(A, 'less', 3), debt(B, 'gone', 1)];
    const m = matchAllow([{ file: A, at: 'more' }, { file: A, at: 'more' }, { file: A, at: 'less' }], entries);
    expect(allowLines(m, ['derive[0]: bad'])).toEqual([
      'FAIL allow derive-allow.json: derive[0]: bad',
      `FAIL allow ${A} less: 1 findings now: lower count to 1`,
      `FAIL allow ${A} more: 2 findings, the entry allows 1: a new one is among the lines above`,
      `FAIL allow ${B} gone: matches nothing: remove it`,
    ]);
  });

  it('flows: writes, and many prints as many', () => {
    const entries = [flowsDebt(A, 'a', 2), flowsDebt(A, 'b', 'many'), flowsDebt(A, 'c', 4)];
    const measure = (group) => group[0].writes;
    const m = matchAllow([{ file: A, at: 'a', writes: 3 }, { file: A, at: 'b', writes: 5 }, { file: A, at: 'c', writes: 'many' }], entries, measure);
    expect(allowLines(m, [], 'writes')).toEqual([
      `FAIL allow ${A} a: 3 writes, the entry allows 2: a new one is among the lines above`,
      `FAIL allow ${A} b: 5 writes now: lower writes to 5`,
      `FAIL allow ${A} c: many writes, the entry allows 4: a new one is among the lines above`,
    ]);
  });

  it('nothing wrong, no lines', () => {
    expect(allowLines(matchAllow([], []), [])).toEqual([]);
  });
});

describe('sectionErrors', () => {
  it('keeps the whole-file errors and the section\'s own, in order', () => {
    const errors = ['derive[0] src/a.ts f: count must be a whole number of at least 1', 'unknown key extra', 'flows[1] src/b.ts g: listed twice'];
    expect(sectionErrors(errors, 'derive')).toEqual([errors[0], errors[1]]);
    expect(sectionErrors(errors, 'flows')).toEqual([errors[1], errors[2]]);
    expect(sectionErrors([], 'flows')).toEqual([]);
  });

  it('a file that is not JSON, or has the wrong top level, concerns both sections', () => {
    for (const bad of ['{', '[]']) {
      const { errors } = parseAllow(bad, REASONS);
      expect(errors).toHaveLength(1);
      expect(sectionErrors(errors, 'derive')).toEqual(errors);
      expect(sectionErrors(errors, 'flows')).toEqual(errors);
    }
  });

  it('an error in one section\'s entry is that section\'s alone', () => {
    const { errors } = parseAllow(text([debt(A, 'f', 0)], [flowsDebt(B, 'g', 2)]), REASONS);
    expect(sectionErrors(errors, 'derive')).toHaveLength(1);
    expect(sectionErrors(errors, 'flows')).toEqual([]);
  });
});

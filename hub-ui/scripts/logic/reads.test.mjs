// scripts/logic/reads.mjs: the text edit of a shots.json (byte fixtures in scripts/logic-fixtures/reads/, the expected
// bytes written by hand), the verdict, and the writer's decisions (`planReads`) on a small inline file.
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { declarationProblems, entriesOf, notReadMethods, onlyReadsChanged, planReads, readsOf, readsVerdict, setReads } from './reads.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const fixture = (name) => readFileSync(join(here, '../logic-fixtures/reads', name), 'utf8');

describe('setReads on byte fixtures', () => {
  // case → the reads written, name by name, in order
  const cases = {
    inline: { 'a-one': ['app_update', 'sidebar'], 'limits-form': ['limits', 'sidebar'], 'only-name': ['sidebar'] },
    lines: { 'mid-scenario': ['app_update', 'sidebar'], 'last-scenario': ['sidebar'], 'no-scenario': ['sidebar'] },
    replace: { 'r-inline': ['sidebar', 'track'], 'r-lines': ['sidebar'], 'r-last': ['library', 'sidebar'], 'r-same': ['x', 'y'] },
    quotes: { 'q-one': ['sidebar'], 'q-two': ['a', 'b'] },
  };
  for (const [name, writes] of Object.entries(cases)) {
    it(`${name}: the bytes of ${name}.out.json, only reads changed`, () => {
      const input = fixture(`${name}.json`);
      let text = input;
      for (const [shot, reads] of Object.entries(writes)) text = setReads(text, shot, reads);
      expect(text).toBe(fixture(`${name}.out.json`));
      expect(onlyReadsChanged(input, text, new Map(Object.entries(writes)))).toBe(true);
      // a second pass with the same reads moves no byte
      for (const [shot, reads] of Object.entries(writes)) text = setReads(text, shot, reads);
      expect(text).toBe(fixture(`${name}.out.json`));
    });
  }

  it('an equal list in the files\' spacing gives the input back byte for byte', () => {
    const input = fixture('replace.json');
    expect(setReads(input, 'r-same', ['x', 'y'])).toBe(input);
  });

  it('refuses a name no entry has, a name two entries have, and a top level that is no array', () => {
    expect(() => setReads('[{"name": "a"}]', 'b', ['x'])).toThrow(/0 entries named "b"/);
    expect(() => setReads('[{"name": "a"}, {"name": "a"}]', 'a', ['x'])).toThrow(/2 entries named "a"/);
    expect(() => setReads('{"name": "a"}', 'a', ['x'])).toThrow(/not an array/);
    expect(() => entriesOf('[1]')).toThrow(/not an object/);
  });
});

describe('entriesOf', () => {
  it('gives each entry\'s top-level keys with their value spans', () => {
    const src = '[ {"name": "a", "steps": [{"x": "}"}], "n": 3, "t": true} ]';
    const [e] = entriesOf(src);
    expect(e.keys.map((k) => k.key)).toEqual(['name', 'steps', 'n', 't']);
    const text = (k) => src.slice(k.valueStart, k.valueEnd);
    expect(e.keys.map(text)).toEqual(['"a"', '[{"x": "}"}]', '3', 'true']);
    expect(src.slice(e.start, e.end)).toBe(src.slice(2, src.length - 2));
  });

  it('reads an empty array', () => {
    expect(entriesOf(' [ ] ')).toEqual([]);
  });
});

describe('onlyReadsChanged', () => {
  const before = '[{"name": "a", "route": "#/"}, {"name": "b", "route": "#/b"}]';
  const written = new Map([['a', ['sidebar']]]);
  const good = '[{"name": "a", "route": "#/", "reads": ["sidebar"]}, {"name": "b", "route": "#/b"}]';

  it('true when only the written reads were added (key order is not compared)', () => {
    expect(onlyReadsChanged(before, good, written)).toBe(true);
    expect(onlyReadsChanged(before, '[{"reads": ["sidebar"], "name": "a", "route": "#/"}, {"name": "b", "route": "#/b"}]', written)).toBe(true);
  });

  it('false for another key changed, an entry dropped, two entries swapped, reads on an entry not written, bad text', () => {
    expect(onlyReadsChanged(before, good.replace('"#/b"', '"#/c"'), written)).toBe(false);
    expect(onlyReadsChanged(before, '[{"name": "a", "route": "#/", "reads": ["sidebar"]}]', written)).toBe(false);
    expect(onlyReadsChanged(before, '[{"name": "b", "route": "#/b"}, {"name": "a", "route": "#/", "reads": ["sidebar"]}]', written)).toBe(false);
    expect(onlyReadsChanged(before, good.replace('"#/b"}', '"#/b", "reads": ["x"]}'), written)).toBe(false);
    expect(onlyReadsChanged(before, good.replace('["sidebar"]', '["track"]'), written)).toBe(false);
    expect(onlyReadsChanged(before, '[{"name": ', written)).toBe(false);
  });
});

describe('readsOf and readsVerdict', () => {
  const not = new Set(['refresh', 'quit']);

  it('counts each read once, drops writes and window-only methods, sorts', () => {
    expect(readsOf(['sidebar', 'job_status', 'refresh', 'sidebar', 'quit', 'app_update', 'job_status'], not)).toEqual(['app_update', 'job_status', 'sidebar']);
    expect(readsOf(['refresh'], not)).toEqual([]);
  });

  it('is null when declared equals recorded, else the FAIL text; a view entry declares nothing', () => {
    expect(readsVerdict({ reads: ['a', 'b'] }, ['a', 'b'])).toBeNull();
    expect(readsVerdict({ reads: ['a', 'b'] }, ['a', 'c'])).toBe('reads: declared [a, b] recorded [a, c]');
    expect(readsVerdict({ reads: ['a'] }, ['a', 'b'])).toBe('reads: declared [a] recorded [a, b]');
    expect(readsVerdict({ view: 'layout' }, ['a'])).toBe('reads: declared [] recorded [a]');
    expect(readsVerdict({ name: 'x' }, ['a'])).toBe('reads: declared [] recorded [a]');
    expect(readsVerdict({ view: 'layout' }, [])).toBeNull();
  });
});

describe('notReadMethods on the real tree', () => {
  it('holds the writes and the window-only methods, no read', () => {
    const not = notReadMethods(root);
    for (const m of ['refresh', 'quit', 'pick_folder', 'set_music_folder']) expect(not.has(m)).toBe(true);
    for (const m of ['sidebar', 'job_status', 'add_playlist']) expect(not.has(m)).toBe(false);
  });
});

describe('planReads', () => {
  const NOT = new Set(['save']);
  const src = [
    '[',
    ' {"name": "new", "scenario": "normal"},',
    ' {"name": "same", "scenario": "normal", "reads": ["a", "b"]},',
    ' {"name": "diff", "scenario": "normal", "reads": ["a"]},',
    ' {"name": "spaced", "scenario": "normal", "reads": ["a","b"]},',
    ' {"name": "viewed", "scenario": "normal", "view": "layout"},',
    ' {"name": "nothing", "scenario": "normal"},',
    ' {"name": "stale", "scenario": "normal", "reads": ["a"]},',
    ' {"name": "skipped", "scenario": "normal"}',
    ']',
    '',
  ].join('\n');
  const recorded = new Map([
    ['new', ['b', 'a', 'save']],
    ['same', ['a', 'b']],
    ['diff', ['a', 'b']],
    ['spaced', ['a', 'b']],
    ['viewed', ['a']],
    ['nothing', ['save']],
    ['stale', []],
  ]);
  const plan = planReads(src, recorded, NOT);
  const entry = (name) => JSON.parse(plan.text).find((e) => e.name === name);

  it('adds a new entry\'s reads, in the text and in `written`', () => {
    expect(entry('new').reads).toEqual(['a', 'b']);
    expect(plan.text).toContain(' {"name": "new", "scenario": "normal", "reads": ["a", "b"]},');
    expect(plan.written.get('new')).toEqual(['a', 'b']);
  });

  it('leaves an entry whose reads equal the recording untouched', () => {
    expect(plan.text).toContain(' {"name": "same", "scenario": "normal", "reads": ["a", "b"]},');
    expect(plan.written.has('same')).toBe(false);
  });

  it('changes a different list, and a hand-spaced equal list is rewritten in the files\' spacing', () => {
    expect(plan.text).toContain(' {"name": "diff", "scenario": "normal", "reads": ["a", "b"]},');
    expect(plan.text).toContain(' {"name": "spaced", "scenario": "normal", "reads": ["a", "b"]},');
    expect(plan.written.get('diff')).toEqual(['a', 'b']);
    expect(plan.written.get('spaced')).toEqual(['a', 'b']);
  });

  it('a view entry that read something is a conflict line and stays as it was; the others are still written', () => {
    expect(plan.lines).toContain('FAIL viewed: declares view "layout" but reads [a]: remove "view" by hand, then run again');
    expect(plan.text).toContain(' {"name": "viewed", "scenario": "normal", "view": "layout"},');
    expect(plan.written.has('viewed')).toBe(false);
  });

  it('no reads: listed and counted, left alone', () => {
    expect(plan.lines).toContain('nothing: no reads: set "view" by hand');
    expect(plan.text).toContain(' {"name": "nothing", "scenario": "normal"},');
  });

  it('no reads but a reads key is a conflict, and the entry stays', () => {
    expect(plan.lines).toContain('FAIL stale: declares reads ["a"] but read nothing: replace them by "view"');
    expect(plan.text).toContain(' {"name": "stale", "scenario": "normal", "reads": ["a"]},');
  });

  it('an entry the run did not cover stays as it was', () => {
    expect(plan.text).toContain(' {"name": "skipped", "scenario": "normal"}\n');
  });

  it('counts, conflicts and the order of the lines', () => {
    expect(plan.counts).toEqual({ added: 1, changed: 2, unchanged: 1, empty: 2 });
    expect(plan.conflicts).toBe(2);
    expect(plan.lines).toEqual([
      'FAIL viewed: declares view "layout" but reads [a]: remove "view" by hand, then run again',
      'nothing: no reads: set "view" by hand',
      'stale: no reads: set "view" by hand',
      'FAIL stale: declares reads ["a"] but read nothing: replace them by "view"',
    ]);
    expect(onlyReadsChanged(src, plan.text, plan.written)).toBe(true);
  });

  it('an entry that declares view and read nothing is fine: counted, not listed', () => {
    const p = planReads('[{"name": "v", "view": "layout"}]', new Map([['v', []]]), NOT);
    expect(p.lines).toEqual([]);
    expect(p.counts.empty).toBe(1);
    expect(p.conflicts).toBe(0);
  });

  it('a recorded name with no entry throws', () => {
    expect(() => planReads(src, new Map([['ghost', ['a']]]), NOT)).toThrow(/no entry named "ghost"/);
  });
});

describe('declarationProblems', () => {
  const lists = { reads: ['app_update', 'sidebar'], reasons: ['layout', 'width'] };
  const problems = (entry) => declarationProblems(entry, lists);

  it('a good reads entry and a good view entry have none', () => {
    expect(problems({ name: 'x', reads: ['app_update', 'sidebar'] })).toEqual([]);
    expect(problems({ name: 'x', view: 'layout' })).toEqual([]);
  });

  it('names each failure', () => {
    expect(problems({ name: 'x' })).toEqual(['declares neither reads nor view']);
    expect(problems({ name: 'x', reads: ['sidebar'], view: 'layout' })).toEqual(['declares both reads and view']);
    expect(problems({ reads: [] })).toEqual(['reads is not a non-empty array of strings']);
    expect(problems({ reads: 'sidebar' })).toEqual(['reads is not a non-empty array of strings']);
    expect(problems({ reads: ['sidebar', 3] })).toEqual(['reads is not a non-empty array of strings']);
    expect(problems({ reads: ['refresh', 'sidebar'] })).toEqual(['refresh is no read method']);
    expect(problems({ reads: ['sidebar', 'app_update'] })).toEqual(['reads are not sorted']);
    expect(problems({ reads: ['sidebar', 'sidebar'] })).toEqual(['sidebar is listed twice']);
    expect(problems({ view: 'nope' })).toEqual(['view "nope" is no view reason']);
    expect(problems({ view: 3 })).toEqual(['view 3 is no view reason']);
  });
});

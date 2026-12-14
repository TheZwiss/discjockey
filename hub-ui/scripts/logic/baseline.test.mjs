// The rendered check's allow file (scripts/logic/baseline.mjs), on its fixtures scripts/logic-fixtures/baseline/.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterAll, describe, expect, it } from 'vitest';
import { BASELINE_FILE, SECTIONS, emptySeen, filterKnown, keyOf, parseBaseline, readBaseline, serialise, stale, writePage } from './baseline.mjs';

const DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures', 'baseline');
const fixture = (name) => join(DIR, name);
const text = (name) => readFileSync(fixture(name), 'utf8');

const seenOf = (strings = [], attrs = [], lists = []) => ({ strings: new Set(strings), attrs: new Set(attrs), lists: new Set(lists) });

describe('names', () => {
  it('exports the file name, the sections in order and three empty Sets', () => {
    expect(BASELINE_FILE).toBe('rendered-allow.json');
    expect(SECTIONS).toEqual(['strings', 'attrs', 'lists']);
    expect(emptySeen()).toEqual(seenOf());
    expect(emptySeen().strings).not.toBe(emptySeen().strings);
  });
});

describe('parseBaseline', () => {
  it('reads the good file without errors', () => {
    const { pages, errors } = parseBaseline(text('good.json'));
    expect(errors).toEqual([]);
    expect(pages.base).toEqual({ strings: ['Hard_Bounce · 11 tracks', 'clears in 12 days'], attrs: ['tone|badge-row|good'], lists: [] });
    expect(pages.todo.lists).toEqual(['queue', 'rows']);
  });

  it('names the page and section of an unsorted section', () => {
    const { errors } = parseBaseline(text('unsorted.json'));
    expect(errors).toHaveLength(1);
    expect(errors[0]).toMatch(/^todo: strings: not sorted: /);
    expect(errors[0]).toMatch(/never edited by hand/);
    expect(errors[0]).toMatch(/git checkout hub-ui\/rendered-allow\.json/);
  });

  it('names an entry listed twice', () => {
    const { errors } = parseBaseline(text('twice.json'));
    expect(errors).toHaveLength(1);
    expect(errors[0]).toMatch(/^todo: strings: "a" listed twice: /);
    expect(errors[0]).toMatch(/never edited by hand/);
  });

  it('reports an unknown and a missing section, and leaves that page out', () => {
    const { pages, errors } = parseBaseline(text('bad-section.json'));
    expect(errors).toEqual(['todo: unknown section words', 'sync: attrs: section missing']);
    expect(Object.keys(pages)).toEqual(['todo']);   // todo's own three sections are fine; sync lacks one
  });

  it('reports invalid JSON', () => {
    expect(parseBaseline(text('not-json.json')).errors[0]).toMatch(/^not valid JSON: /);
  });

  it('reports a top level or a page that is no object, a section that is no array, an entry that is no string', () => {
    expect(parseBaseline('[]').errors).toHaveLength(1);
    expect(parseBaseline('{ "p": [] }').errors).toEqual(['p: must be { "strings": […], "attrs": […], "lists": […] }']);
    expect(parseBaseline('{ "p": { "strings": "x", "attrs": [], "lists": [] } }').errors).toEqual(['p: strings: must be an array']);
    expect(parseBaseline('{ "p": { "strings": [1], "attrs": [], "lists": [] } }').errors).toEqual(['p: strings[0]: entries must be strings']);
  });

  it('sorts by code unit, not by locale', () => {
    // "Z" (0x5a) < "a" (0x61): localeCompare would put "a" first
    expect(parseBaseline('{ "p": { "strings": ["Z", "a"], "attrs": [], "lists": [] } }').errors).toEqual([]);
    expect(parseBaseline('{ "p": { "strings": ["a", "Z"], "attrs": [], "lists": [] } }').errors).toHaveLength(1);
  });
});

describe('readBaseline', () => {
  it('reads a file, and a missing one is an empty baseline', () => {
    expect(readBaseline(fixture('good.json')).errors).toEqual([]);
    expect(readBaseline(fixture('no-such-file.json'))).toEqual({ pages: {}, errors: [] });
    expect(readBaseline(fixture('twice.json')).errors).toHaveLength(1);
  });
});

describe('keyOf', () => {
  it('gives each kind its section and key', () => {
    expect(keyOf({ kind: 'string', where: 'w', detail: 'Hard_Bounce · 11 tracks' })).toEqual({ section: 'strings', key: 'Hard_Bounce · 11 tracks' });
    expect(keyOf({ kind: 'attr', where: 'row-a', name: 'tone', value: 'good', detail: 'x' })).toEqual({ section: 'attrs', key: 'tone|row-a|good' });
    expect(keyOf({ kind: 'list', where: 'rows', items: ['a', 'b'], detail: 'x' })).toEqual({ section: 'lists', key: 'rows' });
  });
});

describe('filterKnown and stale', () => {
  const entry = { strings: ['a', 'b'], attrs: ['tone|w|good'], lists: ['rows'] };
  const s = (detail) => ({ kind: 'string', where: 'w', detail });
  const attr = { kind: 'attr', where: 'w', name: 'tone', value: 'good', detail: 'x' };
  const list = { kind: 'list', where: 'rows', items: [], detail: 'y' };

  it('keeps the problems the entry does not know', () => {
    expect(filterKnown([s('a'), s('c'), attr, list], entry)).toEqual([s('c')]);
    expect(filterKnown([s('a'), { ...attr, value: 'warn' }, { ...list, where: 'other' }], entry)).toHaveLength(2);
  });

  it('a key moved to another section is not known there', () => {
    expect(filterKnown([s('rows'), s('tone|w|good')], entry)).toHaveLength(2);
  });

  it('knows nothing without an entry', () => {
    expect(filterKnown([s('a')], undefined)).toEqual([s('a')]);
  });

  it('lists what the entry holds and the run did not see, by section then key', () => {
    expect(stale(entry, seenOf(['b'], [], ['rows']))).toEqual([{ section: 'strings', key: 'a' }, { section: 'attrs', key: 'tone|w|good' }]);
    expect(stale({ strings: ['z', 'Z', 'a'], attrs: [], lists: [] }, seenOf())).toEqual([
      { section: 'strings', key: 'Z' }, { section: 'strings', key: 'a' }, { section: 'strings', key: 'z' },
    ]);
    expect(stale(entry, seenOf(['a', 'b'], ['tone|w|good'], ['rows']))).toEqual([]);
    expect(stale(undefined, seenOf())).toEqual([]);
  });
});

describe('serialise', () => {
  it('sorts pages and entries by code unit, drops duplicates and an empty page, ends with a newline', () => {
    const out = serialise({
      zed: { strings: ['b', 'a', 'a', 'Z'], attrs: new Set(['x']), lists: [] },
      empty: { strings: [], attrs: [], lists: [] },
      alpha: { lists: ['l'] },
    });
    expect(out.endsWith('\n')).toBe(true);
    expect(JSON.parse(out)).toEqual({
      alpha: { strings: [], attrs: [], lists: ['l'] },
      zed: { strings: ['Z', 'a', 'b'], attrs: ['x'], lists: [] },
    });
    expect(Object.keys(JSON.parse(out))).toEqual(['alpha', 'zed']);
    expect(Object.keys(JSON.parse(out).zed)).toEqual(SECTIONS);
  });

  it('is the empty object for nothing', () => {
    expect(serialise({})).toBe('{}\n');
  });

  it('round-trips the good file byte for byte', () => {
    expect(serialise(parseBaseline(text('good.json')).pages)).toBe(text('good.json'));
  });
});

describe('writePage', () => {
  const dir = mkdtempSync(join(tmpdir(), 'baseline-'));
  afterAll(() => rmSync(dir, { recursive: true, force: true }));

  it('creates the file, then replaces one page and leaves the other byte-identical', () => {
    const path = join(dir, BASELINE_FILE);
    expect(writePage(path, 'todo', seenOf(['b', 'a'], [], ['rows']))).toEqual({
      before: { strings: 0, attrs: 0, lists: 0 }, after: { strings: 2, attrs: 0, lists: 1 },
    });
    expect(readBaseline(path).pages.todo).toEqual({ strings: ['a', 'b'], attrs: [], lists: ['rows'] });

    writePage(path, 'base', seenOf(['x'], ['tone|w|good']));
    const withBoth = readFileSync(path, 'utf8');
    const result = writePage(path, 'todo', seenOf(['c']));
    expect(result).toEqual({ before: { strings: 2, attrs: 0, lists: 1 }, after: { strings: 1, attrs: 0, lists: 0 } });
    const now = readBaseline(path).pages;
    expect(now.todo).toEqual({ strings: ['c'], attrs: [], lists: [] });
    expect(serialise({ base: now.base })).toBe(serialise({ base: parseBaseline(withBoth).pages.base }));   // base untouched
    expect(readFileSync(path, 'utf8')).toBe(serialise(now));
  });

  it('writing an empty page removes it', () => {
    const path = join(dir, 'empty.json');
    writePage(path, 'a', seenOf(['x']));
    writePage(path, 'b', seenOf(['y']));
    expect(writePage(path, 'a', emptySeen()).after).toEqual({ strings: 0, attrs: 0, lists: 0 });
    expect(Object.keys(readBaseline(path).pages)).toEqual(['b']);
  });

  it('throws on an existing file with errors and writes nothing', () => {
    const path = join(dir, 'broken.json');
    const broken = text('twice.json');
    writeFileSync(path, broken);
    expect(() => writePage(path, 'sync', seenOf(['x']))).toThrow(/rendered-allow\.json: todo: strings: "a" listed twice/);
    expect(readFileSync(path, 'utf8')).toBe(broken);
  });
});

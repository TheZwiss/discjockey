// trace and fmtAtoms (scripts/logic/trace.mjs): which strings of a shot trace to the source or to the pool.
import { describe, expect, it } from 'vitest';
import * as format from '../../src/lib/format.ts';
import { fmtAtoms, trace } from './trace.mjs';

const fixedBase = { literals: [], patterns: [], fmtCalls: [], attrSites: { files: [], tags: [], meaning: {} }, dropped: { lone: 0, viewSeparators: 0 } };
/** Runs trace on texts `[text, item?]` against a pool, a fixed result and fmt atoms; returns the failing strings. */
function strings(texts, pool, fixed = {}, atoms = []) {
  return trace({
    texts: texts.map(([text, item = null]) => ({ text, item, where: 'w' })), attrs: [], lists: [], pool,
    fixed: { ...fixedBase, ...fixed }, fmtAtoms: atoms,
  }).map((p) => p.detail);
}
const pat = (...parts) => ({ parts, file: 'F.svelte', line: 1 });
const value = { hole: 'value' };
const view = { hole: 'view' };

const rows = {
  rows: [
    { id: 'a', title: 'Alpha', plays: 7 },
    { id: 'b', title: 'Beta', plays: 8 },
    { id: 'c', title: 'Gamma', plays: 9 },
  ],
  summary: 'Sixteen found',
};

describe('literals and atoms', () => {
  it('passes a fixed literal, normalising whitespace', () => {
    expect(strings([['  Save   it ']], [], { literals: ['Save it'] })).toEqual([]);
  });

  it('passes a scalar of the pool and fails a string nobody wrote', () => {
    expect(strings([['Alpha'], ['Delta']], [rows])).toEqual(['Delta']);
  });

  it('passes a number of the pool and fails a computed one', () => {
    expect(strings([['7'], ['24']], [rows])).toEqual(['24']);
  });

  it('skips a text with no letter or digit', () => {
    expect(strings([[' · '], ['—']], [])).toEqual([]);
  });

  it('reports each failing string once per place', () => {
    expect(strings([['Delta'], ['Delta']], [rows])).toEqual(['Delta']);
  });
});

describe('scope of a row', () => {
  it('passes an atom of the row itself and fails the atom of another row', () => {
    expect(strings([['Alpha', 'a'], ['Beta', 'a']], [rows])).toEqual(['Beta']);
  });

  it('lets a page-level atom through inside a row, also under a root with its own key', () => {
    const library = { key: 'all', ...rows, chips: ['Hot'] };
    expect(strings([['Sixteen found', 'a'], ['Hot', 'b']], [library])).toEqual([]);
  });

  it('scopes an item by a track field whose value is a string, and by a numeric id', () => {
    const pool = [{ matches: [{ track: 't1', score: 'Exact' }, { track: 't2', score: 'Close' }], entries: [{ id: 5, name: 'Five' }] }];
    expect(strings([['Exact', 't1'], ['Close', 't1'], ['Five', '5']], pool)).toEqual(['Close']);
  });

  it('does not take a track object for an id: its row stays page-level', () => {
    const pool = [{ list: [{ track: { name: 'Inner' }, note: 'Outer' }] }];
    expect(strings([['Outer', 'zzz'], ['Inner', 'zzz']], pool)).toEqual([]);
  });

  it('puts an item no object has in the page-level scope only', () => {
    expect(strings([['Alpha', 'zzz'], ['Sixteen found', 'zzz']], [rows])).toEqual(['Alpha']);
  });

  it('puts a string outside any item in the scope of the whole pool', () => {
    expect(strings([['Gamma']], [rows])).toEqual([]);
  });

  it('reads an event like an answer', () => {
    expect(strings([['Event word']], [{ type: 'Thing', label: 'Event word' }])).toEqual([]);
  });

  it('known limit: an id shared by two kinds scopes both (R2-5)', () => {
    const pool = [{ tracks: [{ id: 1, title: 'Track one' }], playlists: [{ id: 1, name: 'Hard Bounce' }] }];
    expect(strings([['Hard Bounce', '1'], ['Track one', '1']], pool)).toEqual([]);
  });

  it('known limit: a foreign key makes the referring object part of the item scope (R2-5)', () => {
    const pool = [{ sources: [{ id: 'qobuz' }], tracks: [{ id: 't1', source_id: 'qobuz', plays: 9001 }] }];
    expect(strings([['9001', 'qobuz']], pool)).toEqual([]);
  });
});

describe('patterns', () => {
  const sep = pat(value, ' · ', value);

  it('matches the whole text, not a prefix', () => {
    const fixed = { patterns: [pat('Found ', value)], literals: ['five'] };
    expect(strings([['Found five'], ['Found five more']], [], fixed)).toEqual(['Found five more']);
  });

  it('takes atoms in its value holes', () => {
    expect(strings([['Alpha · Beta'], ['Alpha · Nope']], [rows], { patterns: [sep] })).toEqual(['Alpha · Nope']);
  });

  it('tries every split when a hole value holds the separator', () => {
    const pool = [{ list: [{ id: 'q', name: 'x · y', other: 'z' }] }];
    expect(strings([['x · y · z']], pool, { patterns: [sep] })).toEqual([]);
  });

  it('lets a value hole take a literal that stands elsewhere and an empty value', () => {
    const fixed = { patterns: [pat(value, ' ', value)], literals: ['tracks'] };
    expect(strings([['7 tracks'], ['7']], [rows], fixed)).toEqual([]);
  });

  it('lets a view hole take anything', () => {
    expect(strings([['Open: whatever it is']], [], { patterns: [pat('Open: ', view)] })).toEqual([]);
  });

  it('fails when a value hole holds no atom, wherever the literal part sits', () => {
    expect(strings([['Zeta of 9']], [rows], { patterns: [pat(value, ' of ', value)] })).toEqual(['Zeta of 9']);
  });

  it('matches whitespace of a part loosely', () => {
    expect(strings([['Alpha·Beta']], [rows], { patterns: [sep] })).toEqual([]);
  });
});

describe('fmt atoms', () => {
  const pool = [{ rows: [{ id: 'a', n: 3, artist: 'Ann', title: 'Song' }, { id: 'b', n: 1, artist: 'Bob', title: 'Tune' }] }];
  const calls = [
    { name: 'plural', args: ['$', 'track'] },
    { name: 'artistTitle', args: [{ field: 'artist' }, { field: 'title' }] },
  ];
  const atoms = fmtAtoms(calls, pool, format);

  it('computes plural for every scalar and artistTitle by fields', () => {
    expect(atoms).toContainEqual({ text: '3 tracks', inputs: ['3'] });
    expect(atoms).toContainEqual({ text: '1 track', inputs: ['1'] });
    expect(atoms).toContainEqual({ text: 'Ann – Song', inputs: ['Ann', 'Song'] });
  });

  it('passes an fmt atom inside its item and fails it in another', () => {
    expect(strings([['3 tracks', 'a'], ['3 tracks', 'b']], pool, {}, atoms)).toEqual(['3 tracks']);
    expect(strings([['Ann – Song', 'a'], ['Ann – Song', 'b']], pool, {}, atoms)).toEqual(['Ann – Song']);
  });

  it('fails a computed number', () => {
    expect(strings([['4 tracks']], pool, {}, atoms)).toEqual(['4 tracks']);
  });

  it('calls a function without non-literal arguments once', () => {
    const got = fmtAtoms([{ name: 'plural', args: [2, 'match', 'matches'] }], pool, format);
    expect(got).toEqual([{ text: '2 matches', inputs: [] }]);
  });

  it('skips a name that is no function, a call that throws and a call with a non-field argument pair', () => {
    const stub = { boom: () => { throw new Error('no'); }, k: 1 };
    const got = fmtAtoms([{ name: 'boom', args: ['$'] }, { name: 'k', args: [] }, { name: 'gone', args: ['$'] }, { name: 'plural', args: ['$', '$'] }], pool, { ...stub, plural: format.plural });
    expect(got).toEqual([]);
  });

  it('leaves out an atom that holds NaN, Invalid Date, undefined or [object', () => {
    const stub = { f: (v) => (v === 'Ann' ? 'x NaN' : v === 'Bob' ? { a: 'Invalid Date', b: 'fine' } : `${undefined}`) };
    const got = fmtAtoms([{ name: 'f', args: ['$'] }], pool, stub);
    expect(got.map((a) => a.text)).toEqual(['fine']);
  });

  it('flattens an object result to its string and number leaves', () => {
    const got = fmtAtoms([{ name: 'est', args: [90] }], [], { est: () => ({ value: '1.5', unit: 'h', n: 2, ok: true, none: null }) });
    expect(got.map((a) => a.text)).toEqual(['1.5', 'h', '2']);
  });
});

describe('attributes', () => {
  const attr = (value, item) => ({ name: 'tone', value, item, where: 'row' });
  const run = (attrs, pool) => trace({ texts: [], attrs, lists: [], pool, fixed: fixedBase, fmtAtoms: [] });

  it('passes a tone equal to a field of its item and fails one that is not', () => {
    const pool = [{ rows: [{ id: 'a', tone: 'warn' }, { id: 'b', tone: 'good' }] }];
    const got = run([attr('warn', 'a'), attr('warn', 'b')], pool);
    expect(got).toEqual([{ kind: 'attr', where: 'row', name: 'tone', value: 'warn', detail: 'data-tone="warn" is no field of its item' }]);
  });

  it('known limit: it passes on the word, not the field (R2-2)', () => {
    const pool = [{ rows: [{ id: 'a', status: 'ok', ready: true }] }];
    // a tone the window chose from another field still passes when the item's payload holds that word
    expect(run([attr('ok', 'a'), attr('ok', null), { ...attr('true', 'a'), name: 'dim' }], pool)).toEqual([]);
  });

  it('reads outside any item against the whole pool', () => {
    const pool = [{ rows: [{ id: 'a', tone: 'warn' }] }];
    expect(run([attr('warn', null), attr('bad', null)], pool).map((p) => p.value)).toEqual(['bad']);
  });
});

describe('lists', () => {
  const list = (items, sortView = null) => ({ where: 'rows', items, sortView });
  const run = (lists, pool) => trace({ texts: [], attrs: [], lists, pool, fixed: fixedBase, fmtAtoms: [] });

  it('keeps a list in the order of a payload array', () => {
    expect(run([list(['a', 'c']), list(['a', 'b', 'c'])], [rows])).toEqual([]);
  });

  it('reports a list in no payload array order', () => {
    expect(run([list(['a', 'c', 'b'])], [rows])).toEqual([{ kind: 'list', where: 'rows', items: ['a', 'c', 'b'], detail: "rows a, c, b are in no payload array's order" }]);
  });

  it('reports a list holding an id of no array', () => {
    expect(run([list(['a', 'zzz'])], [rows]).map((p) => p.kind)).toEqual(['list']);
  });

  it('skips a list the user sorts and a list of fewer than two rows', () => {
    expect(run([list(['c', 'a'], 'name'), list(['c'])], [rows])).toEqual([]);
  });

  it('takes a repeated id as equal and a scalar array as a list', () => {
    expect(run([list(['a', 'a', 'b'])], [rows])).toEqual([]);
    expect(run([list(['x', 'y'])], [{ order: ['x', 'y'] }])).toEqual([]);
  });
});

describe('injection', () => {
  const rebuild = (f) => new Function(`return ${f.toString()}`)();
  const pool = [rows];
  const calls = [{ name: 'plural', args: ['$', 'track'] }];

  it('gives the same result when each export is rebuilt from its source alone', () => {
    const atoms = fmtAtoms(calls, pool, format);
    const rebuiltAtoms = rebuild(fmtAtoms)(calls, pool, format);
    expect(rebuiltAtoms).toEqual(atoms);
    const input = {
      texts: [{ text: '7 tracks', item: 'a', where: 'w' }, { text: 'Nope', item: 'a', where: 'w' }],
      attrs: [{ name: 'tone', value: 'x', item: 'a', where: 'w' }], lists: [{ where: 'l', items: ['c', 'a'], sortView: null }],
      pool, fixed: { ...fixedBase, patterns: [pat(value, ' tracks')] }, fmtAtoms: atoms,
    };
    const got = trace(input);
    expect(got.length).toBe(3);
    expect(rebuild(trace)(input)).toEqual(got);
  });
});

describe('a string a block cuts into pieces (PathText: `whole`)', () => {
  const pool = [{ target: 'Example Drive › Music/Sets/Alpha – Beta' }];
  const fixed = { literals: ['→'], patterns: [pat(value, value)] };
  const pieces = (texts, whole) => trace({
    texts: texts.map((text) => ({ text, item: null, where: 'w', whole })), attrs: [], lists: [], pool,
    fixed: { ...fixedBase, ...fixed }, fmtAtoms: [],
  }).map((p) => p.detail);

  it('passes every piece of a whole that traces', () => {
    expect(pieces(['→ Example Drive ›', 'Music/', 'Sets/'], '→ Example Drive › Music/Sets/Alpha – Beta')).toEqual([]);
  });

  it('judges the pieces one by one where the whole does not trace', () => {
    expect(pieces(['Example Drive › Music/Sets/Alpha – Beta', 'Made up/'], '→ Somewhere else/Made up/')).toEqual(['Made up/']);
  });
});

describe("a tooltip that repeats the payload's parts (the page header's)", () => {
  const pool = [{ title: 'All tracks', subtitle: ['1,470 tracks', 'every folder', 'Library'] }];
  const fails = (text, from = 'title', literals = []) => trace({
    texts: [{ text, from, item: null, where: 'w' }], attrs: [], lists: [], pool,
    fixed: { ...fixedBase, literals }, fmtAtoms: [],
  }).length > 0;

  it('passes the whole list joined, alone or after a heading of the payload or the source', () => {
    expect(fails('1,470 tracks · every folder · Library')).toBe(false);
    expect(fails('All tracks\n1,470 tracks · every folder · Library')).toBe(false);
    expect(fails('Not in a playlist\n1,470 tracks · every folder · Library', 'title', ['Not in a playlist'])).toBe(false);
  });

  it('refuses what the window made of it: a heading, a word, an order or a choice of its own', () => {
    expect(fails('Every track\n1,470 tracks · every folder · Library')).toBe(true);
    expect(fails('All tracks\n1,470 tracks · every folder · Library · synced')).toBe(true);
    expect(fails('All tracks\nevery folder · 1,470 tracks · Library')).toBe(true);
    expect(fails('All tracks\n1,470 tracks · Library')).toBe(true);
    expect(fails('All tracks\n1,470 tracks, every folder, Library')).toBe(true);
  });

  it('is a rule for tooltips only', () => {
    for (const from of ['text', 'aria-label', null]) {
      expect(fails('All tracks\n1,470 tracks · every folder · Library', from)).toBe(true);
    }
  });

  it("takes no list whose parts are not in the row's scope", () => {
    const rows = [{ rows: [{ id: 'a', parts: ['one', 'two', 'three'] }, { id: 'b', parts: ['four'] }] }];
    const found = trace({ texts: [{ text: 'one · two · three', from: 'title', item: 'b', where: 'w' }], attrs: [],
      lists: [], pool: rows, fixed: fixedBase, fmtAtoms: [] });
    expect(found.map((x) => x.detail)).toEqual(['one · two · three']);
  });
});

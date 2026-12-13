// fixedText (scripts/logic/fixed-text.mjs) on its fixture app, scripts/logic-fixtures/fixed-text/, and on the real tree.
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { beforeAll, describe, expect, it } from 'vitest';
import { fixedText } from './fixed-text.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures', 'fixed-text');
const PAGE = 'src/pages/p/Page.svelte';

/** @type {ReturnType<typeof fixedText>} */
let r;
beforeAll(() => { r = fixedText(ROOT); });

/** The kept patterns of a file as strings: text as it is, a hole as `{value}` / `{view}`. */
const shapes = (file) => r.patterns.filter((p) => p.file === file)
  .map((p) => p.parts.map((x) => (typeof x === 'string' ? x : `{${x.hole}}`)).join(''));

describe('literals of the code', () => {
  it('holds the strings of scripts, constants and no-substitution templates', () => {
    expect(r.literals).toEqual(expect.arrayContaining(['script literal', 'script note', 'plain template', 'a thing', 'later', 'muted']));
  });

  it('leaves out type strings, module specifiers and property-name keys', () => {
    for (const s of ['type-only-b', 'quoted-key', 'prop-key', '$lib/format', './thing', './later', '$lib/view']) expect(r.literals).not.toContain(s);
    // `type-only-a` is a type, but `WORDS: Kind = 'type-only-a'` is a value that stands there
    expect(r.literals).toContain('type-only-a');
  });

  it('leaves out a string used as an element-access key and the reason of view()', () => {
    expect(r.literals).not.toContain('title');
    for (const s of ['open_panel', 'selection']) expect(r.literals).not.toContain(s);
  });

  it('leaves out a pure-number literal and keeps "99+"', () => {
    for (const s of ['0', '60', '12']) expect(r.literals).not.toContain(s);
    expect(r.literals).toContain('99+');
  });

  it('gives a template literal with a substitution neither a literal nor a pattern', () => {
    expect(r.literals).not.toContain(' x');
    expect(r.literals).not.toContain('templated');
    expect(r.literals.some((s) => s.includes('templated'))).toBe(false);
    expect(shapes(PAGE).some((s) => s.includes('templated'))).toBe(false);
  });

  it('reads format.ts for its literals only: a constant counts, a default-parameter template does not', () => {
    expect(r.literals).toContain('Offline: connect the drive');
    expect(r.literals).not.toContain('s');
  });

  it('reads App.svelte, dev/ only through extra, and never bridge/ or tests', () => {
    expect(r.literals).toContain('This screen could not be loaded');
    expect(r.literals).not.toContain('Gallery sentence');
    const wide = fixedText(ROOT, { extra: ['src/lib/dev/**', 'src/lib/bridge/**', '**/*.test.ts'] });
    expect(wide.literals).toContain('Gallery sentence');
    for (const s of ['fake bridge data', 'test only literal']) {
      expect(r.literals).not.toContain(s);
      expect(wide.literals).not.toContain(s);
    }
  });
});

describe('markup text', () => {
  it('turns a text run without an expression into a literal', () => {
    expect(r.literals).toEqual(expect.arrayContaining(['Plain words here', 'tooltip', 'in snippet', 'inner', 'tail']));
  });

  it('makes `{a} · {b}` one pattern of three parts', () => {
    const p = r.patterns.find((x) => x.file === PAGE || x.file.endsWith('Other.svelte'));
    expect(p.parts).toEqual([{ hole: 'value' }, ' · ', { hole: 'value' }]);
  });

  it('keeps a run through a comment, a {@const} and a {#snippet}, and splits it at an element, an {#if} and {@html}', () => {
    const page = shapes(PAGE);
    expect(page).toContain('before {value} after');   // the comment
    expect(page).toContain('A {value} B');            // {@const}
    expect(page).toContain('s1 {value} s2');          // {#snippet}
    expect(page).toContain('Hello {value},');         // <b> splits: " left" is a literal, `{b}` a lone hole
    expect(r.literals).toContain('left');
    expect(r.literals).toEqual(expect.arrayContaining(['x', 'y']));   // `x {#if}…{/if} y`
    expect(r.literals).toContain('tail');             // `{@html a} tail`
  });

  it('records the pattern\'s file and the line of its first non-blank character', () => {
    const hello = r.patterns.find((p) => p.file === PAGE && p.parts[0] === 'Hello ');
    expect(hello.line).toBe(17);   // the text starts on the line after `<p>`
  });

  it('keeps an identical pattern of two files once, with the first file', () => {
    expect(r.patterns.filter((p) => JSON.stringify(p.parts) === JSON.stringify([{ hole: 'value' }, ' · ', { hole: 'value' }]))).toHaveLength(1);
    expect(r.patterns[0].file).toBe('src/pages/p/Other.svelte');   // `{a}  ·  {b}` collapses to the same parts
  });

  it('drops a lone hole, counted', () => {
    expect(r.dropped.lone).toBe(5);
    expect(shapes(PAGE)).not.toContain('{value}');
  });
});

describe('attributes and props', () => {
  it('reads a text attribute and a component prop as literals when static, as patterns when mixed', () => {
    expect(r.literals).toEqual(expect.arrayContaining(['Fixed label', 'Type here', 'Prop words']));
    expect(shapes(PAGE)).toEqual(expect.arrayContaining(['{value} of {value}', '{value} remaining']));
  });

  it('reads nothing from class, a component\'s test props, id, data-* or a mixed class', () => {
    for (const s of ['plain-class', 'skip-me', 'skip-me-too', 'skip-data', 'x-1']) expect(r.literals).not.toContain(s);
    expect(shapes(PAGE).some((s) => s.includes('plain'))).toBe(false);
  });

  it('lists every static value under its name as written, whatever the skip list says', () => {
    expect(r.attrValues.tone).toEqual(['good', 'quiet', 'warn']);
    expect(r.attrValues['data-tone']).toEqual(['info']);
    expect(r.attrValues.test).toEqual(['skip-me']);
    expect(r.attrValues.hidden).toEqual(['true']);
    expect(Object.keys(r.attrValues)).toEqual([...Object.keys(r.attrValues)].sort());
  });
});

describe('holes', () => {
  it('names a local $state(view()) identifier and a class-field member `view`, `sel.name` `value`', () => {
    const page = shapes(PAGE);
    expect(page).toContain('{view} is on');          // `{shown}`: let shown = $state(view(…)) in this file
    expect(page).toContain('{view} and {value}');    // `{model.sel}` (field `sel = $state.raw(view(…))`), `{sel.name}`
  });

  it('drops a view pattern whose text holds no letter or digit, counted', () => {
    expect(r.dropped.viewSeparators).toBe(2);   // `{shown} · {model.open}` and `{model.open}{shown}`
    expect(shapes(PAGE).filter((s) => !/[A-Za-z0-9]/.test(s.replace(/\{(view|value)\}/g, '')) && s.includes('{view}'))).toEqual([]);
  });
});

describe('CSS content', () => {
  it('reads the quoted strings of `content`, escapes decoded and adjacent strings joined', () => {
    expect(r.literals).toEqual(expect.arrayContaining(['→ next', 'ab', '→style']));   // `\2192  next`: one space ends the escape
  });

  it('reads nothing from a comment, `content: \'\'`, a counter or a `.content:has(…)` selector', () => {
    for (const s of ['in a comment', 'no', 'center', 'step']) expect(r.literals).not.toContain(s);
    expect(r.literals).not.toContain('');
  });
});

describe('fmt calls', () => {
  it('finds named, aliased, namespace and re-exported calls of format.ts functions, with their arguments', () => {
    expect(r.fmtCalls).toEqual(expect.arrayContaining([
      { name: 'plural', args: ['$', 'track'] },
      { name: 'plural', args: ['$', 'day', 'days'] },
      { name: 'plural', args: [2, 'track'] },
      { name: 'plural', args: [3, 'file', null] },
      { name: 'plural', args: [-1, 'x', true] },
      { name: 'artistTitle', args: [{ field: 'artist' }, { field: 'title' }] },
    ]));
  });

  it('reads `a?.x` and `a[\'x\']` as fields and finds nothing in a call of the constant', () => {
    expect(r.fmtCalls.filter((c) => c.name === 'artistTitle')).toHaveLength(1);   // `at(r.artist, r.title)` and `artistTitle(r?.artist, r['title'])`
    expect(r.fmtCalls.some((c) => c.name === 'TIMES')).toBe(false);
    expect(r.fmtCalls.every((c) => ['plural', 'artistTitle'].includes(c.name))).toBe(true);
  });

  it('lists each call once, sorted', () => {
    const keys = r.fmtCalls.map((c) => JSON.stringify([c.name, c.args]));
    expect(new Set(keys).size).toBe(keys.length);
    expect(keys).toEqual([...keys].sort());
  });
});

describe('the real tree', () => {
  it('reads in about a second and finds the shapes check-F measured', () => {
    const t = performance.now();
    const real = fixedText();
    expect(performance.now() - t).toBeLessThan(5000);
    expect(real.literals.length).toBeGreaterThan(1500);
    expect(real.literals).toContain('This screen could not be loaded. Close Discjockey and open it again.');
    expect(real.patterns.length).toBeGreaterThan(30);
    expect(real.dropped.lone).toBeGreaterThan(300);
    expect(real.fmtCalls.some((c) => c.name === 'plural')).toBe(true);
    expect(real.fmtCalls.some((c) => c.name === 'foundText')).toBe(true);   // reached through todoModel's re-export
    expect(real.attrValues.tone).toEqual(expect.arrayContaining(['warn', 'good']));
  });
});

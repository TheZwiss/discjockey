// fixedText (scripts/logic/fixed-text.mjs) on its fixture app, scripts/logic-fixtures/fixed-text/, and on the real tree.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { compile } from 'svelte/compiler';
import { beforeAll, describe, expect, it } from 'vitest';
import { fixedText } from './fixed-text.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures', 'fixed-text');
const PAGE = 'src/pages/p/Page.svelte';
const SITES_ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures', 'attr-sites');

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
    const records = (file) => Object.entries(real.attrSites.meaning).filter(([k]) => k.startsWith(`${file}:`)).flatMap(([, r]) => Object.values(r));
    expect(Object.values(real.attrSites.meaning).some((r) => r.tone?.kind === 'static')).toBe(true);
    expect(records('src/lib/components/Badge.svelte')).toContainEqual({ kind: 'through' });
    expect(records('src/lib/components/Surface.svelte')).toContainEqual({ kind: 'through' });   // data-tone={rest['data-tone'] ?? toneProp}
    expect(records('src/lib/components/ListRow.svelte')).toContainEqual({ kind: 'through' });   // data-dim={off} (R2-1)
    expect(real.attrSites.tags.length).toBeGreaterThan(500);
  });
});

describe('attrSites: where tone, badge, dim and off are written', () => {
  const SITES = 'src/pages/p/Sites.svelte';
  const BOX = 'src/lib/components/Box.svelte';
  const at = (file, line) => `${file}:${line}:0`;
  const staticOf = (value) => ({ kind: 'static', value });
  const through = { kind: 'through' };
  const expr = { kind: 'expr' };
  /** @type {ReturnType<typeof fixedText>['attrSites']} */
  let sites;
  beforeAll(() => { sites = fixedText(SITES_ROOT).attrSites; });

  it('reads the .svelte files, sorted', () => {
    expect(sites.files).toEqual([BOX, 'src/pages/p/Moved.svelte', 'src/pages/p/Shadowed.svelte', SITES]);
  });

  it('keys every component tag by file:line:column, <Panel /> included', () => {
    expect(sites.tags).toEqual([
      at(BOX, 8), at(BOX, 9), at('src/pages/p/Moved.svelte', 8), at('src/pages/p/Shadowed.svelte', 10), 'src/pages/p/Shadowed.svelte:8:2',
      ...[11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 27, 28].map((l) => at(SITES, l)),
    ]);
  });

  it('records a static value as written, a bare attribute as "true", a literal in braces as its string', () => {
    expect(sites.meaning[at(SITES, 11)]).toEqual({ tone: staticOf('warn') });
    expect(sites.meaning[at(SITES, 12)]).toEqual({ tone: staticOf('warn') });
    expect(sites.meaning[at(SITES, 17)]).toEqual({ dim: staticOf('true') });
    expect(sites.meaning[at(SITES, 19)]).toEqual({ dim: staticOf('false') });
    expect(sites.meaning[at(SITES, 23)]).toEqual({ 'data-tone': staticOf('good') });
    expect(sites.meaning[at(SITES, 27)]).toEqual({ off: staticOf('false') });   // <ListRow off={false}>
  });

  it('a bare attribute is "true" on a component and the empty string on an element (Svelte renders data-dim="")', () => {
    expect(sites.meaning[at(SITES, 17)]).toEqual({ dim: staticOf('true') });       // <Chip dim />
    expect(sites.meaning[at(SITES, 30)]).toEqual({ 'data-dim': staticOf('') });    // <div data-dim>
  });

  it('records what a file only hands on as through, under the external name of the attribute', () => {
    expect(sites.meaning[at(SITES, 13)]).toEqual({ tone: through });         // {tone}
    expect(sites.meaning[at(SITES, 16)]).toEqual({ badge: through });        // badge={b}, `badge: b` in $props()
    expect(sites.meaning[at(SITES, 18)]).toEqual({ dim: through });          // dim={d}
    expect(sites.meaning[at(SITES, 22)]).toEqual({ 'data-tone': through });
    expect(sites.meaning[at(SITES, 24)]).toEqual({ 'data-dim': through });
    expect(sites.meaning[at(SITES, 25)]).toEqual({ 'data-tone': through });  // rest['data-tone'] ?? tone
    expect(sites.meaning[at(SITES, 29)]).toEqual({ 'data-dim': through });   // data-dim={off}: ListRow's name for a dim
    expect(sites.meaning[at(SITES, 28)]).toEqual({ off: expr });             // <ListRow off={d}>: `d` is the dim prop, not `off`
    expect(sites.meaning[at(BOX, 8)]).toEqual({ tone: through });            // `tone: toneProp`
    expect(sites.meaning[at(BOX, 10)]).toEqual({ 'data-tone': through });
  });

  it('records a tag\'s data-tone and tone apart', () => {
    expect(sites.meaning[at(SITES, 21)]).toEqual({ 'data-tone': through, tone: staticOf('info') });
  });

  it('records anything else as expr: another prop, a conditional, a local that is bound again or assigned', () => {
    expect(sites.meaning[at(SITES, 14)]).toEqual({ tone: expr });   // tone={other}: no hand-on of `tone`
    expect(sites.meaning[at(SITES, 15)]).toEqual({ tone: expr });
    expect(sites.meaning['src/pages/p/Shadowed.svelte:8:2']).toEqual({ tone: expr });    // inside {#each xs as tone}
    expect(sites.meaning[at('src/pages/p/Shadowed.svelte', 10)]).toEqual({ tone: expr }); // outside it: the rule goes by file
    expect(sites.meaning[at('src/pages/p/Moved.svelte', 8)]).toEqual({ tone: expr });      // `tone = 'x'`
  });

  it('leaves out a tag that writes none of those names, and a spread', () => {
    expect(sites.meaning).not.toHaveProperty(at(SITES, 20));   // <Panel />
    expect(sites.meaning).not.toHaveProperty(at(SITES, 26));   // <div {...rest}>
    expect(Object.keys(sites.meaning)).toHaveLength(24);
  });

  describe('positions equal the ones svelte compiles into its dev build', () => {
    const compiled = (file) => compile(readFileSync(join(SITES_ROOT, file), 'utf8'), { dev: true, filename: file }).js.code;
    /** Every `[line, column` pair inside the `$.add_locations(…)` calls of a compiled file (nested arrays included). */
    const locations = (code) => {
      const pairs = new Set();
      for (let i = code.indexOf('$.add_locations('); i !== -1; i = code.indexOf('$.add_locations(', i + 1)) {
        let depth = 0, j = i + '$.add_locations'.length;
        do { depth += code[j] === '(' ? 1 : code[j] === ')' ? -1 : 0; j++; } while (depth > 0);
        for (const m of code.slice(i, j).matchAll(/\[(\d+),\s*(\d+)/g)) pairs.add(`${m[1]}:${m[2]}`);
      }
      return pairs;
    };

    for (const file of [SITES, BOX]) {
      it(`${file}: component tags and elements sit where fixed-text says`, () => {
        const code = compiled(file);
        const tags = [...code.matchAll(/'component',\s*\w+,\s*(\d+),\s*(\d+),\s*\{\s*componentTag:\s*'\w+'\s*\}/g)].map((m) => `${file}:${m[1]}:${m[2]}`);
        expect(tags.sort()).toEqual(sites.tags.filter((k) => k.startsWith(`${file}:`)));
        const placed = locations(code);
        const elements = Object.keys(sites.meaning).filter((k) => k.startsWith(`${file}:`) && !sites.tags.includes(k));
        expect(elements.length).toBeGreaterThan(0);
        for (const key of elements) expect(placed, key).toContain(key.slice(file.length + 1));
      });
    }
  });
});

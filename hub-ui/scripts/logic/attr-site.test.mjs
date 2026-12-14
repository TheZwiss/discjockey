// resolveAttrs (scripts/logic/attr-site.mjs): a tone, badge or dim judged at the site that wrote it. Inline `meaning`
// and `sites`, as fixedText's attrSites and collectInPage give them.
import { describe, expect, it } from 'vitest';
import { resolveAttrs } from './attr-site.mjs';

const stat = (value) => ({ kind: 'static', value });
const through = { kind: 'through' };
const expr = { kind: 'expr' };
const attr = (name, value, sites, where = 'w') => ({ name, value, item: null, where, sites });

const P = 'src/pages/p/F.svelte';
const BADGE = 'src/lib/components/Badge.svelte';
const SURFACE = 'src/lib/components/Surface.svelte';
const NOTE = 'src/lib/components/NoteCard.svelte';

const run = (attrs, meaning) => resolveAttrs(attrs, meaning);

describe('static sites', () => {
  it('passes a static site that says the shown value', () => {
    const meaning = { [`${P}:12:2`]: { 'data-tone': stat('warn') } };
    const a = attr('tone', 'warn', [`${P}:12:2`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
  });

  it('reports a static site that says another value, with its file and line', () => {
    const meaning = { [`${P}:12:2`]: { 'data-tone': stat('warn') } };
    const a = attr('tone', 'good', [`${P}:12:2`], 'row');
    expect(run([a], meaning)).toEqual({
      problems: [{
        kind: 'attr', where: 'row', name: 'tone', value: 'good', site: true,
        detail: `data-tone="good", but its site ${P}:12 writes "warn"`,
      }],
      rest: [], unknown: [], bySite: 1,
    });
  });

  it('judges dim and badge the same way', () => {
    const meaning = { 'a:1:0': { 'data-dim': stat('true') }, 'a:2:0': { 'data-badge': stat('new') } };
    expect(run([attr('dim', 'true', ['a:1:0']), attr('badge', 'new', ['a:2:0'])], meaning)).toMatchObject({ problems: [], rest: [], bySite: 2 });
    expect(run([attr('dim', 'false', ['a:1:0'])], meaning).problems).toHaveLength(1);
  });
});

describe('through sites', () => {
  it('finds the tag of the file past an unrelated component entry of another file (the snippet case)', () => {
    const meaning = {
      [`${BADGE}:18:2`]: { 'data-tone': through },
      [`${P}:30:4`]: { tone: stat('muted') },
    };
    const a = attr('tone', 'muted', [`${BADGE}:18:2`, `Frame@${P}:20:2`, `Badge@${P}:30:4`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
  });

  it('a block\'s own static inner tag passes although the page tag above it writes another tone (AwayTag)', () => {
    const meaning = {
      [`${BADGE}:18:2`]: { 'data-tone': through },
      'src/lib/components/AwayTag.svelte:5:0': { tone: stat('warn') },
      [`${P}:9:0`]: { tone: stat('good') },
    };
    const a = attr('tone', 'warn', [`${BADGE}:18:2`, 'Badge@src/lib/components/AwayTag.svelte:5:0', `AwayTag@${P}:9:0`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
  });

  it('goes across two files, a caller\'s own data-tone winning over its tone (NoteCard → Surface)', () => {
    const meaning = {
      [`${SURFACE}:103:0`]: { 'data-tone': through },
      [`${NOTE}:20:0`]: { 'data-tone': through, tone: expr },
      [`${P}:40:2`]: { tone: stat('info') },
    };
    const a = attr('tone', 'info', [`${SURFACE}:103:0`, `Surface@${NOTE}:20:0`, `NoteCard@${P}:40:2`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
    const bad = attr('tone', 'warn', a.sites);
    expect(run([bad], meaning).problems[0].detail).toBe(`data-tone="warn", but its site ${P}:40 writes "info"`);
  });

  it('a through that ends in an expr goes to the payload pass', () => {
    const meaning = { [`${BADGE}:18:2`]: { 'data-tone': through }, [`${P}:30:4`]: { tone: expr } };
    const a = attr('tone', 'good', [`${BADGE}:18:2`, `Badge@${P}:30:4`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [a], unknown: [], bySite: 0 });
  });

  it('a through with no tag of that name above goes to the payload pass', () => {
    const meaning = { [`${BADGE}:18:2`]: { 'data-tone': through } };
    const a = attr('tone', 'good', [`${BADGE}:18:2`, `Frame@${P}:1:0`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [a], unknown: [], bySite: 0 });
  });

  it('goes on from the entry last used, so a component that renders itself ends', () => {
    const TREE = 'src/lib/components/Tree.svelte';
    const meaning = {
      [`${TREE}:9:2`]: { 'data-tone': through },
      [`${TREE}:12:4`]: { tone: through },   // <Tree tone={tone}> inside Tree.svelte
      [`${P}:3:0`]: { tone: stat('good') },
    };
    const a = attr('tone', 'good', [`${TREE}:9:2`, `Tree@${TREE}:12:4`, `Tree@${P}:3:0`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
  });
});

describe('a ListRow dim is written as off (R2-1)', () => {
  const ROW = 'src/lib/components/ListRow.svelte';
  const meaning = (off) => ({ [`${ROW}:57:0`]: { 'data-dim': through }, [`${P}:20:2`]: { off } });
  const sites = [`${ROW}:57:0`, `ListRow@${P}:20:2`];

  it('a dim through ending in a tag\'s off static passes when equal', () => {
    expect(run([attr('dim', 'false', sites)], meaning(stat('false')))).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
  });

  it('is a problem when the tag\'s off static says another value', () => {
    const r = run([attr('dim', 'true', sites)], meaning(stat('false')));
    expect(r.problems).toHaveLength(1);
    expect(r.problems[0].detail).toBe(`data-dim="true", but its site ${P}:20 writes "false"`);
  });

  it('an off={expr} goes to the payload pass', () => {
    const a = attr('dim', 'true', sites);
    expect(run([a], meaning(expr))).toEqual({ problems: [], rest: [a], unknown: [], bySite: 0 });
  });

  it('only a dim reads off: a tone does not', () => {
    const m = { [`${BADGE}:18:2`]: { 'data-tone': through }, [`${P}:30:4`]: { off: stat('warn') } };
    const a = attr('tone', 'warn', [`${BADGE}:18:2`, `Badge@${P}:30:4`]);
    expect(run([a], m).unknown).toEqual([`${P}:30:4`]);
  });
});

describe('everything else', () => {
  it('known limit: a tag with no stack entry lets the search end at an outer tag of the same name (R2-4)', () => {
    // the inner `<Surface tone={expr}>` has no entry in the stack; the outer one writes "warn", the shown value
    const meaning = { [`${SURFACE}:106:0`]: { 'data-tone': through }, [`${P}:10:2`]: { tone: stat('warn') } };
    const a = attr('tone', 'warn', [`${SURFACE}:106:0`, `Surface@${P}:10:2`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
  });


  it('an expr site goes to the payload pass', () => {
    const meaning = { 'a:1:0': { 'data-tone': expr } };
    const a = attr('tone', 'good', ['a:1:0']);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [a], unknown: [], bySite: 0 });
  });

  it('a dim expr goes to the payload pass, a static dim passes', () => {
    const meaning = { 'a:1:0': { 'data-dim': expr }, 'a:2:0': { 'data-dim': stat('true') } };
    const r = run([attr('dim', 'true', ['a:1:0']), attr('dim', 'true', ['a:2:0'])], meaning);
    expect(r.rest).toHaveLength(1);
    expect(r.bySite).toBe(1);
  });

  it('an own key with no record goes to the payload pass and is reported once as unknown', () => {
    const a = attr('tone', 'good', ['a:9:9']);
    const b = attr('badge', 'new', ['a:9:9']);
    expect(run([a, b], {})).toEqual({ problems: [], rest: [a, b], unknown: ['a:9:9'], bySite: 0 });
  });

  it('a tag found with no record of that name is unknown too', () => {
    const meaning = { [`${BADGE}:18:2`]: { 'data-tone': through }, [`${P}:30:4`]: { badge: stat('x') } };
    const a = attr('tone', 'good', [`${BADGE}:18:2`, `Badge@${P}:30:4`]);
    expect(run([a], meaning)).toEqual({ problems: [], rest: [a], unknown: [`${P}:30:4`], bySite: 0 });
  });

  it('an attr without sites goes to the payload pass', () => {
    const a = attr('tone', 'good', []);
    expect(run([a], { 'a:1:0': { 'data-tone': stat('good') } })).toEqual({ problems: [], rest: [a], unknown: [], bySite: 0 });
    const noField = { name: 'tone', value: 'good', item: null, where: 'w' };
    expect(run([noField], {}).rest).toEqual([noField]);
  });

  it('keeps the order of rest and problems', () => {
    const meaning = { 'a:1:0': { 'data-tone': expr }, 'a:2:0': { 'data-tone': stat('x') } };
    const attrs = [attr('tone', '1', ['a:1:0']), attr('tone', '2', ['a:2:0']), attr('tone', '3', ['a:1:0'])];
    const r = run(attrs, meaning);
    expect(r.rest.map((a) => a.value)).toEqual(['1', '3']);
    expect(r.problems.map((p) => p.value)).toEqual(['2']);
  });
});

describe('a dev server started from another folder (absolute site files)', () => {
  const ROOT = '/work/with space/hub-ui';
  const meaning = {
    [`${NOTE}:5:1`]: { 'data-tone': through },
    [`${SURFACE}:9:2`]: { 'data-tone': stat('warn') },
  };

  it('reads a site under the root as the hub-ui-relative path, own element and component entries alike', () => {
    const a = attr('tone', 'warn', [`${ROOT}/${NOTE}:5:1`, `NoteCard@${ROOT}/${P}:3:0`]);
    const m = { ...meaning, [`${P}:3:0`]: { 'data-tone': stat('warn') } };
    expect(resolveAttrs([a], m, ROOT)).toEqual({ problems: [], rest: [], unknown: [], bySite: 1 });
    const t = attr('tone', 'warn', [`${ROOT}/${BADGE}:2:2`, `Badge@${ROOT}/${SURFACE}:9:2`]);
    const m2 = { [`${BADGE}:2:2`]: { 'data-tone': through }, ...meaning };
    expect(resolveAttrs([t], m2, ROOT).bySite).toBe(1);
  });

  it('without the root the same sites find no record (the unknown keys name the absolute files)', () => {
    const a = attr('tone', 'warn', [`${ROOT}/${P}:3:0`]);
    const got = resolveAttrs([a], { [`${P}:3:0`]: { 'data-tone': stat('warn') } });
    expect(got.bySite).toBe(0);
    expect(got.unknown).toEqual([`${ROOT}/${P}:3:0`]);
  });

  it('leaves a site outside the root as given', () => {
    const a = attr('tone', 'warn', ['/elsewhere/src/pages/p/F.svelte:3:0']);
    const got = resolveAttrs([a], { [`${P}:3:0`]: { 'data-tone': stat('warn') } }, ROOT);
    expect(got.bySite).toBe(0);
    expect(got.unknown).toEqual(['/elsewhere/src/pages/p/F.svelte:3:0']);
  });
});

describe('as injected into the page', () => {
  it('rebuilt from its source it gives the same result (self-contained)', () => {
    const rebuild = (f) => new Function(`return ${f.toString()}`)();
    const meaning = {
      [`${BADGE}:18:2`]: { 'data-tone': through },
      [`${P}:30:4`]: { tone: stat('muted') },
      'a:1:0': { 'data-tone': expr },
    };
    const attrs = [
      attr('tone', 'muted', [`${BADGE}:18:2`, `Frame@${P}:20:2`, `Badge@${P}:30:4`]),
      attr('tone', 'good', [`${BADGE}:18:2`, `Badge@${P}:30:4`]),
      attr('tone', 'good', ['a:1:0']),
      attr('tone', 'good', ['z:1:0']),
      attr('dim', 'true', []),
    ];
    const got = run(attrs, meaning);
    expect(got.problems).toHaveLength(1);
    expect(got.rest).toHaveLength(3);
    expect(rebuild(resolveAttrs)(attrs, meaning)).toEqual(got);
    const abs = attrs.map((x) => ({ ...x, sites: x.sites.map((k) => k.replace(/^(?:([^/@]+@))?/, '$1/r/hub-ui/')) }));
    const viaRoot = rebuild(resolveAttrs)(abs, meaning, '/r/hub-ui');
    expect({ ...viaRoot, rest: viaRoot.rest.length }).toEqual({ ...got, rest: got.rest.length });
  });
});

// The logic program (scripts/logic/program.mjs) on the fixture apps of scripts/logic-fixtures/ and on the real tree.
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { parse } from 'svelte/compiler';
import { beforeAll, describe, expect, it } from 'vitest';
import { HUB_UI, LogicError, inScope, loadProgram, templateSites } from './program.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const FIXTURES = join(here, '..', 'logic-fixtures');
const VIEW_REASONS = ['layout', 'width', 'open_panel', 'selection', 'focus', 'hover', 'scroll', 'player', 'timer', 'draft', 'view_pref', 'loading'];
const PAGE = 'src/pages/demo/Page.svelte';

/** @type {ReturnType<typeof loadProgram>} */
let logic;
beforeAll(() => {
  logic = loadProgram({ root: join(FIXTURES, 'program') });
});

/** Every node of a TSX or TS tree whose text starts with `prefix` and that is a call. */
function callsStartingWith(file, prefix) {
  const found = [];
  (function visit(n) {
    if (ts.isCallExpression(n) && n.getText(file.sf).startsWith(prefix)) found.push(n);
    ts.forEachChild(n, visit);
  })(file.sf);
  return found;
}

describe('loading', () => {
  it('lists every .ts, .svelte.ts and .svelte file under src/ with its kind and scope', () => {
    expect(logic.files.map((f) => [f.path, f.kind, f.inScope])).toEqual([
      ['src/lib/bridge/types.ts', 'ts', false],
      ['src/lib/dev/Tool.svelte', 'svelte', false],
      ['src/lib/flow.svelte.ts', 'ts', true],
      ['src/lib/format.ts', 'ts', false],
      ['src/lib/model.ts', 'ts', true],
      ['src/lib/scope.test.ts', 'ts', false],
      ['src/pages/demo/Badge.svelte', 'svelte', true],
      ['src/pages/demo/Page.svelte', 'svelte', true],
      ['src/pages/demo/Plain.svelte', 'svelte', true],
    ]);
    expect(logic.file(PAGE).ast.type).toBe('Root');
    expect(logic.file('src/lib/model.ts').ast).toBeNull();
    expect(logic.file('src/nothing.ts')).toBeUndefined();
  });

  it('inScope: the scope globs, root-relative', () => {
    expect(inScope('src/pages/limits/Page.svelte')).toBe(true);
    expect(inScope('src/lib/stores/hub.ts')).toBe(true);
    expect(inScope('src/lib/bridge/types.ts')).toBe(false);
    expect(inScope('src/lib/format.ts')).toBe(false);
    expect(inScope('src/lib/view.ts')).toBe(false);
    expect(inScope('src/lib/dev/Gallery.svelte')).toBe(false);
    expect(inScope('src/lib/format.test.ts')).toBe(false);
    expect(inScope('src/main.ts')).toBe(false);
  });

  it('viewReasons: the twelve of view.ts, in its order', () => {
    expect(logic.viewReasons).toEqual(VIEW_REASONS);
  });

  it('an X.svelte beside an X.svelte.ts is an error, not a silent pick', () => {
    expect(() => loadProgram({ root: join(FIXTURES, 'program-pair') })).toThrow(LogicError);
    expect(() => loadProgram({ root: join(FIXTURES, 'program-pair') })).toThrow(/A\.svelte and .*A\.svelte\.ts: imports of \.\/A\.svelte are ambiguous/);
  });

  it('a root without a tsconfig is a LogicError', () => {
    expect(() => loadProgram({ root: join(FIXTURES, 'nothing-here') })).toThrow(LogicError);
  });

  it('the host agrees with svelte-check on the fixture: no diagnostics', () => {
    expect(logic.hostDiagnostics()).toEqual([]);
  });
});

describe('templateSites (syntax only)', () => {
  const sitesOf = (markup) => templateSites(parse(markup, { modern: true }), markup).map((s) => [s.position, s.name, s.element, markup.slice(s.start, s.end)]);

  it('names every position, the element and the directive prefixes', () => {
    const markup = [
      '<div class:dim={a} style:width="{w}px" bind:value={v} use:tip={t} transition:fade={f} in:fly={g} animate:flip={h} onclick={c} {...rest} data-x="a {b} c">{x}</div>',
      '<Comp tone={t} {onpick} {...more} bind:open on:custom={d} />',
      '{#if p}{:else if q}{/if}{#each list as r (r.id)}{/each}{#key k}{/key}{@html h}{@render snip(a)}',
      '<svelte:boundary onerror={e}></svelte:boundary>',
    ].join('\n');
    expect(sitesOf(markup)).toEqual([
      ['class', 'dim', 'div', 'a'],
      ['style', 'width', 'div', 'w'],
      ['other', 'bind:value', 'div', 'v'],
      ['other', 'use:tip', 'div', 't'],
      ['other', 'transition:fade', 'div', 'f'],
      ['other', 'in:fly', 'div', 'g'],
      ['other', 'animate:flip', 'div', 'h'],
      ['handler', 'click', 'div', 'c'],
      ['attribute', '...', 'div', 'rest'],
      ['attribute', 'data-x', 'div', 'b'],
      ['text', null, 'div', 'x'],
      ['prop', 'tone', 'Comp', 't'],
      ['handler', 'pick', 'Comp', 'onpick'],
      ['prop', '...', 'Comp', 'more'],
      ['other', 'bind:open', 'Comp', 'open'],
      ['handler', 'custom', 'Comp', 'd'],
      ['if', null, null, 'p'],
      ['if', null, null, 'q'],
      ['each', null, null, 'list'],
      ['each-key', null, null, 'r.id'],
      ['other', null, null, 'k'],
      ['text', null, null, 'h'],
      ['other', null, null, 'snip(a)'],
      ['handler', 'error', 'svelte:boundary', 'e'],
    ]);
  });

  it('leaves out patterns and names; a get/set bind is one site per member', () => {
    const markup = '{#each list as r, i}{/each}{#snippet s(p, q)}{/snippet}{#await x then v}{/await}<input bind:value={() => a, (v) => (a = v)} let:z />';
    expect(sitesOf(markup)).toEqual([
      ['each', null, null, 'list'],
      ['other', null, null, 'x'],
      ['other', 'bind:value', 'input', '() => a'],
      ['other', 'bind:value', 'input', '(v) => (a = v)'],
    ]);
  });

  it('a template node it does not know is an error, not a skipped subtree', () => {
    expect(() => templateSites({ fragment: { type: 'Fragment', nodes: [{ type: 'Mystery' }] } }, '')).toThrow(LogicError);
  });
});

describe('mapping back to the .svelte source', () => {
  const svelteFiles = () => logic.files.filter((f) => f.kind === 'svelte');

  it('every template expression has its TSX node, with the text of the source', () => {
    for (const f of svelteFiles()) {
      const exprs = logic.templateExpressions(f);
      expect(exprs.length, f.path).toBe(templateSites(f.ast, f.source).length);
      for (const e of exprs) {
        expect(e.tsNode.getText(f.sf), `${f.path}:${e.line}:${e.col}`).toBe(e.text);
        expect(f.source.slice(0).split('\n')[e.line - 1].slice(e.col - 1).startsWith(e.text.split('\n')[0]), `${f.path}:${e.line}:${e.col}`).toBe(true);
      }
    }
    expect(logic.templateExpressions(logic.file('src/lib/model.ts'))).toEqual([]);
  });

  it('position() gives the .svelte line:col of a template expression', () => {
    // one per position, the multi-line one, one in a snippet, one after the module script, the use: one
    const page = logic.file(PAGE);
    const at = (text, line, col) => {
      const e = logic.templateExpressions(page).find((x) => x.text === text && x.line === line);
      expect(e, `${text} @${line}`).toBeDefined();
      expect([e.line, e.col]).toEqual([line, col]);
      const p = logic.position(page, e.tsNode);
      expect(p, text).toEqual({ line, col });
      expect(logic.textOf(page, e.tsNode)).toBe(text);
    };
    at('row.name', 45, 5);                       // text
    at('page.title', 46, 29);                    // mixed-text attribute
    at('row.id', 47, 16);                        // attribute
    at('row.tone', 48, 14);                      // prop
    at('row', 49, 12);                           // spread on a component
    at('() => toggle()', 51, 18);                // handler
    at('toggle', 52, 19);                        // legacy on:
    at('row.off', 53, 18);                       // class:
    at('row.w', 54, 21);                         // style:
    at('page.count > 2', 57, 11);                // {:else if}
    at('page.rows', 62, 8);                      // each
    at('r.id', 62, 27);                          // each key
    at('r.name', 64, 8);                         // inside an each block
    at('c.name', 67, 7);                         // inside a snippet
    at('cell(row)', 69, 10);                     // {@render}
    at('row.name', 70, 20);                      // bind: on an element
    at('() => row.name', 71, 20);                // get member
    at('(v) => (row.name = v)', 71, 36);         // set member
    at('row.w', 72, 15);                         // use: (svelte2tsx wraps it in generated parentheses)
    at('row.name', 73, 8);                       // {@html}
    at('rowTitle(\n  row,\n)', 74, 5);           // a multi-line expression
    at('picked?.id', 77, 12);                    // after everything else
  });

  it('position() of every template expression is its own line:col (a {@const} starts at its brace)', () => {
    for (const f of svelteFiles()) {
      for (const e of logic.templateExpressions(f)) {
        if (e.name === '@const') continue;
        expect(logic.position(f, e.tsNode), `${f.path}:${e.line}:${e.col} ${e.text}`).toEqual({ line: e.line, col: e.col });
      }
    }
  });

  it('position() of svelte2tsx\'s own code is null, never a neighbour\'s', () => {
    const page = logic.file(PAGE);
    const element = callsStartingWith(page, 'svelteHTML.createElement("p", {})');
    expect(element.length).toBeGreaterThan(0);
    for (const n of element) expect(logic.position(page, n)).toBeNull();
    const ensure = callsStartingWith(page, '__sveltets_2_ensureType(');
    expect(ensure.length).toBeGreaterThan(0);
    for (const n of ensure) expect(logic.position(page, n)).toBeNull();
    // the inserted $$ComponentProps sits between ignore markers
    let props = null;
    (function visit(n) {
      if (ts.isTypeReferenceNode(n) && n.getText(page.sf) === '$$ComponentProps' && n.parent && ts.isVariableDeclaration(n.parent)) props = n;
      ts.forEachChild(n, visit);
    })(page.sf);
    expect(props).not.toBeNull();
    expect(logic.position(page, props)).toBeNull();
  });

  it('textOf: the original text; svelte2tsx\'s markers are not in the fallback', () => {
    const page = logic.file(PAGE);
    const call = callsStartingWith(page, 'svelteHTML.createElement("p", {})')[0];
    expect(logic.textOf(page, call)).not.toContain('Ω');
  });

  it('scriptRoots: the module script\'s statements, then the instance script\'s, as TSX statements', () => {
    const page = logic.file(PAGE);
    const label = (n) => (ts.isImportDeclaration(n) ? 'import' : ts.isVariableStatement(n) ? 'var' : ts.isFunctionDeclaration(n) ? 'function'
      : ts.isExpressionStatement(n) ? 'expr' : ts.isIfStatement(n) ? 'if' : ts.SyntaxKind[n.kind]);
    const seen = logic.scriptRoots(page).map((n) => {
      const p = logic.position(page, n);
      return [label(n), p.line, p.col];
    });
    // `export function reset` is found through the declaration: svelte2tsx drops its `export `
    expect(seen).toEqual([
      ['import', 2, 3], ['var', 4, 3], ['var', 5, 3],
      ['import', 9, 3], ['import', 10, 3], ['import', 11, 3], ['import', 12, 3], ['import', 13, 3],
      ['var', 15, 3], ['var', 16, 3], ['var', 17, 3], ['var', 18, 3], ['var', 19, 3],
      ['function', 21, 3], ['function', 25, 10], ['function', 28, 3], ['expr', 32, 3], ['expr', 35, 3], ['if', 38, 3],
    ]);
    const model = logic.file('src/lib/model.ts');
    expect(logic.scriptRoots(model)).toBe(model.sf.statements);
  });
});

describe('the real tree', () => {
  /** @type {ReturnType<typeof loadProgram>} */
  let real;
  beforeAll(() => {
    real = loadProgram();
  }, 60_000);

  it('loads; the root is hub-ui and view.ts is in scope of nothing', () => {
    expect(real.root).toBe(HUB_UI);
    expect(real.files.length).toBeGreaterThan(300);
    expect(real.file('src/lib/view.ts').inScope).toBe(false);
    expect(real.viewReasons).toEqual(VIEW_REASONS);
  }, 60_000);

  it('every template expression and script statement of every in-scope file is found in the TSX', () => {
    let count = 0;
    for (const f of real.files.filter((x) => x.inScope && x.kind === 'svelte')) {
      count += real.templateExpressions(f).length;
      real.scriptRoots(f);
    }
    expect(count).toBeGreaterThan(5000);
  }, 60_000);

  it('the host agrees with svelte-check: no diagnostics', () => {
    expect(real.hostDiagnostics()).toEqual([]);
  }, 60_000);
});

// The logic program (scripts/logic/program.mjs) on the fixture apps of scripts/logic-fixtures/ and on the real tree.
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { parse } from 'svelte/compiler';
import { beforeAll, describe, expect, it } from 'vitest';
import { run } from '../logic.mjs';
import { dumpFiles } from './dump.mjs';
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
      ['src/lib/shapes.ts', 'ts', true],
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
    expect(inScope('src/pages/limits/fake.ts')).toBe(false);   // the fake engine's scenarios, not window code
    expect(inScope('src/lib/format.test.ts')).toBe(false);
    expect(inScope('src/main.ts')).toBe(true);   // the shell files are window code too (design §8.4)
    expect(inScope('src/App.svelte')).toBe(true);
    expect(inScope('src/vite-env.d.ts')).toBe(false);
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

/** The (first) node of a file whose text is `text` and that satisfies `is`. */
function find(file, text, is = () => true) {
  let found = null;
  (function visit(n) {
    if (!found && n.getText(file.sf) === text && is(n)) found = n;
    if (!found) ts.forEachChild(n, visit);
  })(file.sf);
  expect(found, text).not.toBeNull();
  return found;
}
const tuple = (r) => [r.line, r.col, r.at, r.where, r.chain];
/** A read as plain text, so a failing assertion prints a line, not a TypeScript node graph. */
const show = (r) => (r ? `${r.chain} [root ${r.root.getText()}]` : null);

describe('payload reads', () => {
  it('Page.svelte: every read, with where it sits (script, then each template position)', () => {
    expect(logic.reads(logic.file(PAGE)).map(tuple)).toEqual([
      [4, 46, 'rowName', 'script', 'r.name'],
      [5, 49, 'firstRow', 'script', 'p.rows[0]'],
      [18, 25, 'flow', 'script', 'row'],
      [19, 28, 'doubled', 'script', 'page.count'],
      [23, 14, 'toggle', 'script', 'row'],
      [26, 14, 'reset', 'script', 'flow.sel'],
      [33, 22, 'effect', 'script', 'page.title'],
      [36, 17, 'effect', 'script', 'page.rows'],           // page.rows.length is the read page.rows
      [43, 57, 'template', 'handler:keydown', 'row.off'],
      [45, 5, 'template', 'text', 'row.name'],
      [46, 15, 'template', 'attribute:title', 'row.name'],
      [46, 29, 'template', 'attribute:title', 'page.title'],
      [47, 16, 'template', 'attribute:data-id', 'row.id'],
      [48, 14, 'template', 'prop:tone', 'row.tone'],
      [49, 12, 'template', 'prop:...', 'row'],
      [50, 20, 'template', 'attribute:...', 'row.name'],
      [53, 18, 'template', 'class:dim', 'row.off'],
      [54, 21, 'template', 'style:width', 'row.w'],
      [55, 6, 'template', 'if', 'row.off'],
      [57, 11, 'template', 'if', 'page.count'],
      [62, 8, 'template', 'each', 'page.rows'],
      [62, 27, 'template', 'each-key', 'r.id'],
      [63, 17, 'template', 'other:@const', 'r.w'],           // inside the {@const}, not at its brace
      [64, 8, 'template', 'text', 'r.name'],
      [67, 7, 'template', 'text', 'c.name'],                  // in a snippet
      [69, 15, 'template', 'other', 'row'],                   // {@render cell(row)}
      [70, 20, 'template', 'other:bind:value', 'row.name'],
      [71, 26, 'template', 'other:bind:value', 'row.name'],   // the get member; the set member only assigns
      [72, 15, 'template', 'other:use:act', 'row.w'],
      [73, 8, 'template', 'text', 'row.name'],
      [75, 3, 'template', 'text', 'row'],                     // the multi-line expression
      [77, 12, 'template', 'text', 'picked?.id'],
    ]);
  });

  it('.ts and .svelte.ts files: reads with their top-level statement', () => {
    expect(logic.reads(logic.file('src/lib/model.ts')).map(tuple)).toEqual([
      [4, 13, 'rowTitle', 'script', 'r.name'],
      [4, 24, 'rowTitle', 'script', 'r.id'],
      [7, 36, 'stateOf', 'script', 'r.state'],
      [13, 51, 'sampleName,sampleId', 'script', 'SAMPLE'],
      [15, 25, 'default', 'script', 'SAMPLE'],
      [17, 13, 'top', 'script', 'SAMPLE.name'],
      [25, 10, 'wordOf', 'script', 'k'],                      // k: Kind | null, a flat union TypeScript keeps an origin for
      [29, 7, 'onlyA', 'script', 'k'],                        // the condition
      [30, 15, 'onlyA', 'script', 'k'],                       // narrowed to "a": the symbol's declared type is Kind
    ]);
    expect(logic.reads(logic.file('src/lib/flow.svelte.ts')).map(tuple)).toEqual([
      [9, 16, 'Flow.constructor', 'script', 'first'],
      [13, 12, 'Flow.#keepOne', 'script', 'r.name'],
      [17, 12, 'Flow.names', 'script', 'this.data'],
      [17, 24, 'Flow.names', 'script', 'this.data.rows'],
      [17, 64, 'Flow.names', 'script', 'r'],
      [21, 12, 'Flow.title', 'script', 'this.data?.title'],
      [25, 9, 'Flow.firstName', 'script', 'res.ok'],         // `if (res.ok)` narrows Res<Page> to `{ ok: true } & Page`
      [25, 24, 'Flow.firstName', 'script', 'res.rows[0].name'],
      [29, 29, 'Flow.misplaced', 'script', 'this.sel'],
    ]);
  });

  it('no payload, no read: a local type, primitive props, declaration names, assignment targets', () => {
    expect(logic.reads(logic.file('src/pages/demo/Plain.svelte'))).toEqual([]);
    expect(logic.reads(logic.file('src/pages/demo/Badge.svelte'))).toEqual([]);
    const model = logic.file('src/lib/model.ts');
    const none = (text, is) => expect(show(logic.payloadRead(find(model, text, is))), text).toBeNull();
    none('r', (n) => ts.isParameter(n.parent) && n.parent.name === n);        // a parameter name
    none('SAMPLE', (n) => ts.isVariableDeclaration(n.parent) && n.parent.name === n);
    none('name', (n) => ts.isPropertyAccessExpression(n.parent) && n.parent.name === n);   // property name of r.name
    none('Row', (n) => ts.isTypeReferenceNode(n.parent));                    // inside a type node
    none('localName', (n) => ts.isFunctionDeclaration(n.parent));
    const page = logic.file(PAGE);
    const target = find(page, 'row.name', (n) => ts.isPropertyAccessExpression(n) && ts.isBinaryExpression(n.parent) && n.parent.left === n);
    expect(show(logic.payloadRead(target))).toBeNull();                              // `row.name = v` of the set member
    const picked = find(page, 'picked', (n) => ts.isBinaryExpression(n.parent) && n.parent.left === n);
    expect(show(logic.payloadRead(picked))).toBeNull();                              // `picked = row`
  });

  it('every node of a chain returns the same read; a chain stops at a lib member', () => {
    const page = logic.file(PAGE);
    const len = find(page, 'page.rows.length', ts.isPropertyAccessExpression);
    const rows = len.expression;
    const r = logic.payloadRead(rows);
    expect(r.chain).toBe('page.rows');
    expect(logic.payloadRead(rows.expression).node === r.node).toBe(true);        // `page` inside the chain
    expect(show(logic.payloadRead(len))).toBeNull();                              // `.length` is a number, not a payload value
    expect(r.root.getText(page.sf)).toBe('page');
    const model = logic.file('src/lib/model.ts');
    const deep = logic.payloadRead(find(model, 'SAMPLE', (n) => ts.isIdentifier(n) && ts.isPropertyAccessExpression(n.parent)));
    expect(deep.node.getText(model.sf)).toBe('SAMPLE.name');
    expect(deep.root.getText(model.sf)).toBe('SAMPLE');
  });

  it('stopAt: a template expression is a root (use:act={row.w} sits in generated parentheses)', () => {
    const page = logic.file(PAGE);
    const use = logic.templateExpressions(page).find((e) => e.name === 'use:act');
    const inner = use.tsNode;
    const climbing = logic.payloadRead(inner);
    expect(climbing.node.getText(page.sf)).toBe('(row.w)');      // through the generated parentheses…
    expect(logic.position(page, climbing.node)).toBeNull();      // …to a node with no position of its own
    const stopped = logic.payloadRead(inner, inner);
    expect(stopped.node === inner).toBe(true);
    expect(logic.position(page, stopped.node)).toEqual({ line: 72, col: 15 });
  });
});

describe('isPayloadType', () => {
  const shapes = () => logic.file('src/lib/shapes.ts');
  const typeOfDeclared = (name) => {
    const decl = find(shapes(), name, (n) => ts.isIdentifier(n) && ts.isVariableDeclaration(n.parent));
    return logic.checker.getTypeAtLocation(decl);
  };
  it.each([
    ['aRow', true],
    ['aRows', true],
    ['aTuple', true],
    ['aPromise', true],
    ['aPartial', true],
    ['aPick', true],
    ['aNullable', true],
    ['aKind', true],
    ['aKindOrNull', true],     // flattened to null | "a" | "b": only TypeScript's internal `origin` knows Kind
    ['aRes', true],
    ['aMixed', false],
    ['aString', false],
    ['aNumbers', false],
    ['aLocal', false],
    ['aRecord', false],
  ])('%s: %s', (name, expected) => {
    expect(logic.isPayloadType(typeOfDeclared(name))).toBe(expected);
  });
});

describe('view', () => {
  const flow = () => logic.file('src/lib/flow.svelte.ts');
  const page = () => logic.file(PAGE);

  it('viewRoots: a variable, a $state.raw variable and a class field, each with its reason and position', () => {
    expect(logic.viewRoots(page()).map((r) => [r.name, r.reason, r.line, r.col])).toEqual([
      ['open', 'open_panel', 16, 7],
      ['picked', 'selection', 17, 7],
    ]);
    expect(logic.viewRoots(flow()).map((r) => [r.name, r.reason, r.line, r.col])).toEqual([['sel', 'selection', 5, 3]]);
    expect(logic.viewRoots(logic.file('src/lib/model.ts'))).toEqual([]);
    expect(logic.viewRoots(logic.file('src/pages/demo/Plain.svelte'))).toEqual([]);
  });

  it('isViewCall: the root\'s own call, a misplaced view(), never a local function named view', () => {
    for (const f of [page(), flow()]) for (const r of logic.viewRoots(f)) expect(logic.isViewCall(r.call), r.name).toBe(true);
    const misplaced = find(flow(), "view(this.sel, 'hover')", ts.isCallExpression);
    expect(logic.isViewCall(misplaced)).toBe(true);
    expect(logic.viewRoots(flow()).some((r) => r.call === misplaced)).toBe(false);   // what a rule reports as view-misuse
    const local = find(logic.file('src/lib/model.ts'), 'view(3)', ts.isCallExpression);
    expect(logic.isViewCall(local)).toBe(false);
    expect(logic.isViewCall(find(page(), '$props()', ts.isCallExpression))).toBe(false);
  });

  it('isViewSymbol: the field through this.sel and through flow.sel in another file; not a plain field', () => {
    const symbolOf = (file, text) => logic.checker.getSymbolAtLocation(find(file, text, ts.isPropertyAccessExpression).name);
    expect(logic.isViewSymbol(symbolOf(flow(), 'this.sel'))).toBe(true);
    expect(logic.isViewSymbol(symbolOf(page(), 'flow.sel'))).toBe(true);
    expect(logic.isViewSymbol(symbolOf(flow(), 'this.data'))).toBe(false);
    const open = logic.viewRoots(page()).find((r) => r.name === 'open');
    expect(logic.isViewSymbol(open.symbol)).toBe(true);
    expect(logic.isViewSymbol(undefined)).toBe(false);
  });
});

describe('atOf', () => {
  it('names the top-level statement: function, arrow const, const table, destructuring, default, top', () => {
    const model = logic.file('src/lib/model.ts');
    const at = (text, is = ts.isIdentifier) => logic.atOf(model, find(model, text, is));
    expect(at('r', (n) => ts.isParameter(n.parent) && n.parent.name === n && n.parent.parent.name?.text === 'rowTitle')).toBe('rowTitle');
    expect(at('stateOf')).toBe('stateOf');
    expect(at('TABLE')).toBe('TABLE');
    expect(at('sampleName', ts.isIdentifier)).toBe('sampleName,sampleId');
    expect(at('rowTitle(SAMPLE)', ts.isCallExpression)).toBe('default');
    expect(at('console.log(SAMPLE.name)', ts.isCallExpression)).toBe('top');
    expect(at('import type { Kind, Row } from \'./bridge/types\';', ts.isImportDeclaration)).toBe('top');
  });

  it('names class members: private method, constructor, getter, field; the class itself', () => {
    const flow = logic.file('src/lib/flow.svelte.ts');
    const at = (text, is) => logic.atOf(flow, find(flow, text, is));
    expect(at('this.#keepOne(r)', ts.isCallExpression)).toBe('Flow.names');
    expect(at('r.name', ts.isPropertyAccessExpression)).toBe('Flow.#keepOne');
    expect(at('this.sel = first', ts.isBinaryExpression)).toBe('Flow.constructor');
    expect(at('this.data?.title', ts.isPropertyAccessExpression)).toBe('Flow.title');
    expect(at("$state(view<Row | null>(null, 'selection'))", ts.isCallExpression)).toBe('Flow.sel');
    expect(at('Flow', (n) => ts.isIdentifier(n) && ts.isClassDeclaration(n.parent))).toBe('Flow');
  });

  it('svelte: effect, onMount, a script function, the module script\'s const, markup, snippet, {@const}', () => {
    const page = logic.file(PAGE);
    const reads = Object.fromEntries(logic.reads(page).map((r) => [`${r.line}:${r.col}`, r.at]));
    expect(reads['33:22']).toBe('effect');        // $effect(() => { page.title })
    expect(reads['36:17']).toBe('effect');        // onMount(() => { page.rows.length })
    expect(reads['23:14']).toBe('toggle');
    expect(reads['26:14']).toBe('reset');         // export function: the TSX drops `export`
    expect(reads['4:46']).toBe('rowName');        // the module script's const
    expect(reads['45:5']).toBe('template');
    expect(reads['67:7']).toBe('template');       // snippet body
    expect(reads['63:17']).toBe('template');      // {@const}
  });

  it('svelte: a $effect.pre statement is an effect too', () => {
    const badge = logic.file('src/pages/demo/Badge.svelte');
    expect(logic.atOf(badge, find(badge, 'document.title = tone', ts.isBinaryExpression))).toBe('effect');
    expect(logic.atOf(badge, logic.scriptRoots(badge)[0])).toBe('tone,dim');   // a destructuring `let`: its binding names
  });
});

describe('dump', () => {
  it('prints the block of a named file: view lines first, then reads by line and column', () => {
    const { text, json } = dumpFiles(logic, [PAGE], { ms: 12 });
    const lines = text.trimEnd().split('\n');
    expect(lines.slice(0, 12)).toEqual([
      'src/pages/demo/Page.svelte (svelte, in scope)',
      '  view 16:7 open open_panel',
      '  view 17:7 picked selection',
      '  read 4:46 rowName script r.name',
      '  read 5:49 firstRow script p.rows[0]',
      '  read 18:25 flow script row',
      '  read 19:28 doubled script page.count',
      '  read 23:14 toggle script row',
      '  read 26:14 reset script flow.sel',
      '  read 33:22 effect script page.title',
      '  read 36:17 effect script page.rows',
      '  read 43:57 template handler:keydown row.off',
    ]);
    expect(lines).toContain('  read 71:26 template other:bind:value row.name');
    expect(lines).toContain('  read 72:15 template other:use:act row.w');
    expect(lines).toContain('  read 77:12 template text picked?.id');
    expect(lines).toHaveLength(1 + 2 + 32 + 1);
    expect(lines.at(-1)).toMatch(/^dump: 1 files · 32 payload reads \(8 in scripts, 24 in markup\) · 30 template expressions · 2 view roots · \d+ ms$/);
    // the JSON says the same
    expect(json.files).toHaveLength(1);
    expect(json.files[0]).toMatchObject({ path: PAGE, kind: 'svelte', inScope: true });
    expect(json.files[0].views).toEqual([
      { line: 16, col: 7, name: 'open', reason: 'open_panel' },
      { line: 17, col: 7, name: 'picked', reason: 'selection' },
    ]);
    expect(json.files[0].reads.map((r) => `read ${r.line}:${r.col} ${r.at} ${r.where} ${r.chain}`)).toEqual(
      lines.filter((l) => l.startsWith('  read ')).map((l) => l.trim()));
    expect(json.totals).toMatchObject({ files: 1, reads: 32, scriptReads: 8, markupReads: 24, templateExpressions: 30, viewRoots: 2 });
  });

  it('without paths: the in-scope files, only those with reads or view roots get a block', () => {
    const { text, json } = dumpFiles(logic, [], { ms: 1 });
    expect(text.split('\n').filter((l) => !l.startsWith('  ') && l !== '').slice(0, -1)).toEqual([
      'src/lib/flow.svelte.ts (ts, in scope)',
      'src/lib/model.ts (ts, in scope)',
      'src/pages/demo/Page.svelte (svelte, in scope)',
    ]);
    expect(json.totals.files).toBe(6);
    expect(json.totals.viewRoots).toBe(3);
  });

  it('an out-of-scope file is dumped when named, and an empty named file still gets its block', () => {
    const { text } = dumpFiles(logic, ['src/lib/dev/Tool.svelte', 'src/pages/demo/Plain.svelte'], { ms: 1 });
    expect(text).toContain('src/lib/dev/Tool.svelte (svelte, out of scope)\n  read 7:5 template text row.name\n');
    expect(text).toContain('src/pages/demo/Plain.svelte (svelte, in scope)\ndump:');   // named, so a block, though empty
  });

  it('a long chain is cut at 80 characters on one line; a view root without a reason has a dash', () => {
    const long = `rows.${'a'.repeat(100)}\n  .b`;
    const fake = {
      file: () => ({ path: 'src/x.ts', kind: 'ts', inScope: true }),
      viewRoots: () => [{ line: 3, col: 5, name: 'sel', reason: null }, { line: 1, col: 1, name: 'first', reason: 'hover' }],
      reads: () => [{ line: 2, col: 2, at: 'f', where: 'script', chain: long }],
      templateExpressions: () => [],
    };
    const { text, json } = dumpFiles(fake, ['src/x.ts'], { ms: 1 });
    expect(text.split('\n').slice(0, 4)).toEqual([
      'src/x.ts (ts, in scope)', '  view 1:1 first hover', '  view 3:5 sel -', `  read 2:2 f script rows.${'a'.repeat(75)}…`,
    ]);
    expect(json.files[0].reads[0].chain).toBe(`rows.${'a'.repeat(75)}…`);
  });
});

describe('dumpFiles refuses a path outside the program', () => {
  it('with a LogicError (a usage line, never "internal error"), if anything but the CLI ever asks', () => {
    expect(() => dumpFiles(logic, ['src/none.ts'], { ms: 1 })).toThrow(LogicError);
  });
});

describe('logic.mjs', () => {
  const script = join(HUB_UI, 'scripts', 'logic.mjs');
  const cli = (...args) => spawnSync(process.execPath, [script, ...args], { cwd: HUB_UI, encoding: 'utf8' });

  const USAGE_ERRORS = [['--only', 'nosuch'], ['--nonsense'], ['--dump', '--only', 'x'], ['stray']];

  it('a usage error exits 2 with the message and the usage, no stack', () => {
    for (const args of USAGE_ERRORS) {
      const r = cli(...args);
      expect(r.status, args.join(' ')).toBe(2);
      expect(r.stderr).toMatch(/^logic: .+\nusage: node scripts\/logic\.mjs/);
      expect(r.stderr).not.toMatch(/\n\s+at /);
    }
    expect(cli('--only', 'nosuch').stderr.split('\n')[0]).toBe('logic: unknown rule nosuch (rules: derive, flows)');
  }, 60_000);

  it('a usage error is found before the program loads: an app that cannot be loaded changes nothing about it', async () => {
    const root = join(FIXTURES, 'no-such-app');
    await expect(run(['--dump'], () => {}, { root })).rejects.toThrow(/no-such-app/);   // loading it fails, naming it
    for (const args of USAGE_ERRORS) {
      await expect(run(args, () => {}, { root }), args.join(' ')).rejects.not.toThrow(/no-such-app/);
    }
  });

  it('a path outside the program exits 2', () => {
    const r = cli('--dump', 'src/nothing/here.ts');
    expect(r.status).toBe(2);
    expect(r.stderr).toMatch(/^logic: src\/nothing\/here\.ts is not a file of the program/);
    expect(r.stderr).not.toMatch(/\n\s+at /);
  }, 60_000);

  it('--help prints the usage and exits 0', () => {
    const r = cli('--help');
    expect(r.status).toBe(0);
    expect(r.stdout).toMatch(/^usage: node scripts\/logic\.mjs/);
  });

  it('--dump <path> lists the reads of a real file; the JSON form has the same totals', () => {
    const r = cli('--dump', 'src/pages/limits/limitsModel.ts');
    expect(r.status).toBe(0);
    expect(r.stdout.split('\n')[0]).toBe('src/pages/limits/limitsModel.ts (ts, in scope)');
    expect(r.stdout).toMatch(/\n {2}read \d+:\d+ isService script SERVICES\n/);   // the file changes; its shape of a read does not
    const j = JSON.parse(cli('--dump', '--json', 'src/pages/limits/limitsModel.ts').stdout);
    expect(j.files[0].path).toBe('src/pages/limits/limitsModel.ts');
    expect(j.totals.reads).toBe(j.files[0].reads.length);
  }, 60_000);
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

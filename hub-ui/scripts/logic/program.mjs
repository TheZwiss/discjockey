// The logic checker's program: one TypeScript program over every .ts and .svelte file of an app, with each .svelte
// file seen as svelte2tsx's TSX (the same TSX `svelte-check` type-checks, built the way svelte-check builds it), and
// positions mapped back from that TSX to the .svelte source. Rules (`derive`, `flows`) and `logic.mjs --dump` read the
// program through `loadProgram()`; nothing here decides what is allowed.
//
// A template expression's `tsNode` is a root. Its TSX parents are svelte2tsx's scaffolding (`svelteHTML.
// createElement(…, { "tone": … })`, `__sveltets_2_ensureType(…)`, `for (let r of __sveltets_2_ensureArray(…))`), so
// payloadRead and every rule stop climbing at the `tsNode` of the site they started from (`stopAt`). Script code of a
// .svelte file is only what scriptRoots() returns; the rest of the TSX is scaffolding and is never walked as script.
//
// Every root a test uses (the real hub-ui, the fixtures of `scripts/logic-fixtures/`) is a small app of its own: its
// `tsconfig.json`, its payload stand-in at `src/lib/bridge/types.ts`, and its cases under `src/lib/` or `src/pages/`.
// PAYLOAD_FILES and the scope globs are relative to that root, and only `<root>/src/` is listed in `files`.
import { createRequire } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, matchesGlob, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { VERSION, parse } from 'svelte/compiler';
import { TraceMap, generatedPositionFor, originalPositionFor, traceSegment } from '@jridgewell/trace-mapping';

export const HUB_UI = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
export const VIEW_FILE = join(HUB_UI, 'src', 'lib', 'view.ts');

/** The files whose types are "payload": the shapes the engine sends (D2). Relative to the program's root. */
export const PAYLOAD_FILES = ['src/lib/bridge/types.gen.ts', 'src/lib/bridge/types.ts', 'src/lib/bridge/events.ts'];
export const IN_SCOPE = ['src/pages/**', 'src/lib/**'];
export const OUT_OF_SCOPE = ['src/lib/bridge/**', 'src/lib/format.ts', 'src/lib/view.ts', 'src/lib/dev/**', '**/*.test.ts'];

/** Whether a root-relative, `/`-separated path is checked by the rules. */
export function inScope(path) {
  return IN_SCOPE.some((g) => matchesGlob(path, g)) && !OUT_OF_SCOPE.some((g) => matchesGlob(path, g));
}

/** An internal error of the checker's input (a file svelte2tsx cannot read, a template expression the TSX lost).
 * `logic.mjs` prints `logic: <message>` and exits 2; anything else that is thrown is a bug in the checker. */
export class LogicError extends Error {
  constructor(message) {
    super(message);
    this.name = 'LogicError';
  }
}

const require = createRequire(import.meta.url);
// svelte2tsx is required, not imported: its CommonJS bundle holds `export …` lines inside template strings, so vitest
// takes it for an ES module, inlines it and cannot load it; a require runs natively under node and under vitest alike.
const { svelte2tsx } = require('svelte2tsx');
// svelte-check's own host setup: it loads these shims for Svelte 5 (svelte2tsx `get_global_types`).
const shimFiles = () => [
  join(dirname(require.resolve('svelte2tsx')), 'svelte-shims-v4.d.ts'),
  join(dirname(require.resolve('svelte2tsx')), 'svelte-native-jsx.d.ts'),
  join(dirname(require.resolve('svelte/package.json')), 'svelte-html.d.ts'),
];

const IGNORE_START = '/*Ωignore_startΩ*/';
const IGNORE_END = '/*Ωignore_endΩ*/';

// ---------------------------------------------------------------------------------------------------------------
// Template sites (syntax only, no TypeScript)

const COMPONENT_LIKE = new Set(['Component', 'SvelteComponent', 'SvelteSelf']);
const ELEMENT_LIKE = new Set(['RegularElement', 'SvelteElement', 'SvelteWindow', 'SvelteDocument', 'SvelteBody', 'SvelteHead',
  'SvelteBoundary', 'SvelteFragment', 'TitleElement', 'SlotElement']);
const HANDLER = /^on[a-z]/;

/**
 * Every template expression of a svelte modern AST (`parse(source, { modern: true })`), as
 * `{ node, position, name, element, start, end }` (node: the ESTree expression), sorted by `start`.
 *   position: 'text' | 'attribute' | 'prop' | 'handler' | 'class' | 'style' | 'if' | 'each' | 'each-key' | 'other'
 *   name:     attribute / prop name, the event of a handler, class name, style property, the directive with its
 *             prefix (`bind:open`, `use:tip`, `in:x`), `...` for a spread, `@const`; else null
 *   element:  the name of the nearest enclosing element or component, else null
 * Patterns and names are not sites (`{#each}` context and index, snippet names and parameters, `{:then}`/`{:catch}`
 * values, `let:`, `{@debug}`). A get/set `bind:x={get, set}` gives one site per member. `source` only guards the
 * ranges: a site outside it means the AST and the text are not of one file.
 * @param {any} ast
 * @param {string} source
 */
export function templateSites(ast, source) {
  const sites = [];
  const site = (node, position, name, element) => {
    if (!node) return;
    if (node.start == null || node.end > source.length) {
      throw new LogicError(`template expression outside the source (${node.type} ${node.start}-${node.end})`);
    }
    sites.push({ node, position, name, element, start: node.start, end: node.end });
  };

  // `value` of an attribute or style directive: true, one ExpressionTag or an array of Text and ExpressionTag.
  const valueSites = (value, position, name, element) => {
    if (value === true || value == null) return;
    for (const part of Array.isArray(value) ? value : [value]) if (part.type === 'ExpressionTag') site(part.expression, position, name, element);
  };

  const directiveName = (a) => {
    if (a.type === 'TransitionDirective') return `${a.intro && a.outro ? 'transition' : a.intro ? 'in' : 'out'}:${a.name}`;
    const prefix = { BindDirective: 'bind', UseDirective: 'use', AnimateDirective: 'animate' }[a.type];
    return `${prefix}:${a.name}`;
  };

  const attributes = (list, isComponent, element) => {
    for (const a of list ?? []) {
      switch (a.type) {
        case 'Attribute':
          if (HANDLER.test(a.name)) valueSites(a.value, 'handler', a.name.slice(2), element);
          else valueSites(a.value, isComponent ? 'prop' : 'attribute', a.name, element);
          break;
        case 'SpreadAttribute': site(a.expression, isComponent ? 'prop' : 'attribute', '...', element); break;
        case 'OnDirective': site(a.expression, 'handler', a.name, element); break;
        case 'ClassDirective': site(a.expression, 'class', a.name, element); break;
        case 'StyleDirective': valueSites(a.value, 'style', a.name, element); break;
        case 'BindDirective':
          if (a.expression?.type === 'SequenceExpression') for (const e of a.expression.expressions) site(e, 'other', directiveName(a), element);
          else site(a.expression, 'other', directiveName(a), element);
          break;
        case 'UseDirective': case 'TransitionDirective': case 'AnimateDirective':
          site(a.expression, 'other', directiveName(a), element);
          break;
        case 'AttachTag': site(a.expression, 'other', null, element); break;
        case 'LetDirective': break;
        default: throw new LogicError(`template attribute of unknown type ${a.type}`);
      }
    }
  };

  const walk = (n, element) => {
    if (!n) return;
    if (n.type === 'Fragment') { for (const c of n.nodes) walk(c, element); return; }
    switch (n.type) {
      case 'Text': case 'Comment': case 'DebugTag': return;
      case 'ExpressionTag': case 'HtmlTag': site(n.expression, 'text', null, element); return;
      case 'ConstTag': site(n.declaration, 'other', '@const', element); return;
      case 'RenderTag': site(n.expression, 'other', null, element); return;
      case 'AttachTag': site(n.expression, 'other', null, element); return;
      case 'IfBlock': site(n.test, 'if', null, element); walk(n.consequent, element); walk(n.alternate, element); return;
      case 'EachBlock':
        site(n.expression, 'each', null, element);
        site(n.key, 'each-key', null, element);
        walk(n.body, element);
        walk(n.fallback, element);
        return;
      case 'AwaitBlock': site(n.expression, 'other', null, element); walk(n.pending, element); walk(n.then, element); walk(n.catch, element); return;
      case 'KeyBlock': site(n.expression, 'other', null, element); walk(n.fragment, element); return;
      case 'SnippetBlock': walk(n.body, element); return;
      default: {
        const component = COMPONENT_LIKE.has(n.type);
        if (!component && !ELEMENT_LIKE.has(n.type)) throw new LogicError(`template node of unknown type ${n.type}`);
        if (n.type === 'SvelteElement') site(n.tag, 'other', null, element);
        if (n.type === 'SvelteComponent') site(n.expression, 'other', null, element);
        attributes(n.attributes, component, n.name);
        walk(n.fragment, n.name);
      }
    }
  };

  walk(ast.fragment, null);
  return sites.sort((a, b) => a.start - b.start || a.end - b.end);
}

// ---------------------------------------------------------------------------------------------------------------
// Small helpers

function lineStarts(text) {
  const starts = [0];
  for (let i = 0; i < text.length; i++) if (text.charCodeAt(i) === 10) starts.push(i + 1);
  return starts;
}

/** The 0-based line holding `offset` (binary search in `starts`). */
function lineOf(starts, offset) {
  let lo = 0, hi = starts.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (starts[mid] <= offset) lo = mid; else hi = mid - 1;
  }
  return lo;
}

const BLOCK_LIKE = (n) => !!n && (ts.isBlock(n) || ts.isSourceFile(n) || ts.isModuleBlock(n));

/**
 * Loads the program of an app root.
 * @param {{ root?: string, tsconfig?: string }} [options]
 */
export function loadProgram({ root = HUB_UI, tsconfig = 'tsconfig.json' } = {}) {
  root = resolve(root);
  const srcDir = `${root}/src/`;
  const tsconfigPath = resolve(root, tsconfig);

  // --- configuration (svelte-check's own setup: `.svelte` as mixed content so `include` can match it)
  const read = ts.readConfigFile(tsconfigPath, ts.sys.readFile);
  if (read.error) throw new LogicError(`${tsconfigPath}: ${ts.flattenDiagnosticMessageText(read.error.messageText, '\n')}`);
  const parsed = ts.parseJsonConfigFileContent(read.config, ts.sys, root, undefined, tsconfigPath, undefined,
    [{ extension: '.svelte', isMixedContent: true, scriptKind: ts.ScriptKind.Deferred }]);
  if (parsed.errors.length) {
    throw new LogicError(`${tsconfigPath}: ${parsed.errors.map((d) => ts.flattenDiagnosticMessageText(d.messageText, '\n')).join('; ')}`);
  }
  const options = { ...parsed.options, noEmit: true, jsx: ts.JsxEmit.Preserve };

  // --- the .svelte files and their TSX, made once
  const svelteNames = parsed.fileNames.filter((n) => n.endsWith('.svelte'));
  for (const n of svelteNames) {
    if (existsSync(`${n}.ts`)) {
      throw new LogicError(`${relative(root, n)} and ${relative(root, n)}.ts: imports of ./${n.split('/').pop()} are ambiguous`);
    }
  }
  /** @type {Map<string, any>} key: the absolute .svelte path */
  const tsxOf = new Map();
  const svelteEntry = (abs) => {
    let e = tsxOf.get(abs);
    if (e) return e;
    const source = readFileSync(abs, 'utf8');
    let out;
    try {
      out = svelte2tsx(source, { filename: abs, isTsFile: true, mode: 'ts', parse, version: VERSION });
    } catch (err) {
      throw new LogicError(`${relative(root, abs)}: svelte2tsx failed: ${err instanceof Error ? err.message : err}`);
    }
    // svelte2tsx's own generated code between these markers has no author's position
    const ignore = [];
    for (let i = out.code.indexOf(IGNORE_START); i >= 0;) {
      const end = out.code.indexOf(IGNORE_END, i);
      ignore.push([i, end < 0 ? out.code.length : end + IGNORE_END.length]);
      i = end < 0 ? -1 : out.code.indexOf(IGNORE_START, end);
    }
    e = {
      abs, source, tsx: out.code, map: new TraceMap(out.map), ignore,
      srcStarts: lineStarts(source), tsxStarts: lineStarts(out.code),
      ast: parse(source, { modern: true }),
    };
    tsxOf.set(abs, e);
    return e;
  };
  for (const n of svelteNames) svelteEntry(n);

  // --- host, program, checker
  const host = ts.createCompilerHost(options, true);
  const baseFileExists = host.fileExists.bind(host);
  const baseReadFile = host.readFile.bind(host);
  const baseGetSourceFile = host.getSourceFile.bind(host);
  const isTsx = (name) => name.endsWith('.svelte.tsx');
  host.fileExists = (name) => (isTsx(name) ? baseFileExists(name.slice(0, -4)) : baseFileExists(name));
  host.readFile = (name) => (isTsx(name) && baseFileExists(name.slice(0, -4)) ? svelteEntry(name.slice(0, -4)).tsx : baseReadFile(name));
  host.getSourceFile = (name, languageVersionOrOptions, onError, shouldCreate) => (isTsx(name) && baseFileExists(name.slice(0, -4))
    ? ts.createSourceFile(name, svelteEntry(name.slice(0, -4)).tsx, languageVersionOrOptions, true, ts.ScriptKind.TS)
    : baseGetSourceFile(name, languageVersionOrOptions, onError, shouldCreate));

  const rootNames = [...new Set([
    ...parsed.fileNames.map((n) => (n.endsWith('.svelte') ? `${n}.tsx` : n)),
    VIEW_FILE,
    ...shimFiles(),
  ])];
  const program = ts.createProgram({ rootNames, options, host });
  const checker = program.getTypeChecker();

  // --- files
  const files = [];
  const byPath = new Map();
  const bySf = new Map();
  for (const sf of program.getSourceFiles()) {
    if (!sf.fileName.startsWith(srcDir)) continue;
    const isSvelte = isTsx(sf.fileName);
    const abs = isSvelte ? sf.fileName.slice(0, -4) : sf.fileName;
    const entry = isSvelte ? tsxOf.get(abs) : null;
    const path = relative(root, abs);
    const info = { path, abs, kind: isSvelte ? 'svelte' : 'ts', source: isSvelte ? entry.source : sf.text, sf, ast: entry ? entry.ast : null, inScope: inScope(path) };
    files.push(info);
    byPath.set(path, info);
    bySf.set(sf, info);
  }
  files.sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));

  const fileEntry = (file) => tsxOf.get(file.abs);

  // --- positions
  /** TSX offset → the author's position in the .svelte file, only for an exact segment outside generated code. */
  const toOriginal = (file, tsxOffset) => {
    const e = fileEntry(file);
    if (e.ignore.some(([s, t]) => tsxOffset >= s && tsxOffset < t)) return null;
    const line = lineOf(e.tsxStarts, tsxOffset), column = tsxOffset - e.tsxStarts[line];
    const seg = traceSegment(e.map, line, column);
    if (!seg || seg[0] !== column || seg.length < 4) return null;
    return { line: seg[2] + 1, col: seg[3] + 1, offset: e.srcStarts[seg[2]] + seg[3] };
  };
  /** .svelte offset → TSX offset, only when the map has that exact character (never a neighbour's). */
  const toGenerated = (file, srcOffset) => {
    const e = fileEntry(file);
    const line = lineOf(e.srcStarts, srcOffset), column = srcOffset - e.srcStarts[line];
    const g = generatedPositionFor(e.map, { source: e.map.sources[0], line: line + 1, column });
    if (g.line == null) return null;
    const back = originalPositionFor(e.map, { line: g.line, column: g.column });
    if (back.line !== line + 1 || back.column !== column) return null;
    return e.tsxStarts[g.line - 1] + g.column;
  };

  const position = (file, node) => {
    const start = node.getStart(file.sf);
    if (file.kind === 'ts') {
      const p = file.sf.getLineAndCharacterOfPosition(start);
      return { line: p.line + 1, col: p.character + 1 };
    }
    const o = toOriginal(file, start);
    return o && { line: o.line, col: o.col };
  };
  const textOf = (file, node) => {
    if (file.kind === 'ts') return node.getText(file.sf);
    const a = toOriginal(file, node.getStart(file.sf)), b = toOriginal(file, node.getEnd() - 1);
    if (a && b && b.offset >= a.offset) return file.source.slice(a.offset, b.offset + 1);
    return node.getText(file.sf).replace(/\/\*Ω[^]*?Ω\*\//g, '');
  };

  // --- the TSX's nodes by range, for mapping template sites and statements (outermost first)
  const indexes = new Map();
  const nodeIndex = (file) => {
    let idx = indexes.get(file);
    if (idx) return idx;
    idx = { byRange: new Map(), byStart: new Map() };
    const visit = (n) => {
      const s = n.getStart(file.sf), key = `${s}:${n.getEnd()}`;
      if (!idx.byRange.has(key)) idx.byRange.set(key, n);
      const at = idx.byStart.get(s);
      if (at) at.push(n); else idx.byStart.set(s, [n]);
      ts.forEachChild(n, visit);
    };
    ts.forEachChild(file.sf, visit);
    indexes.set(file, idx);
    return idx;
  };

  // --- view reasons, from the AST of VIEW_REASONS in the marker file (source order)
  const viewReasons = (() => {
    const sf = program.getSourceFile(VIEW_FILE);
    let found = null;
    if (sf) {
      ts.forEachChild(sf, function find(n) {
        if (found) return;
        if (ts.isVariableDeclaration(n) && ts.isIdentifier(n.name) && n.name.text === 'VIEW_REASONS' && n.initializer) found = n.initializer;
        else ts.forEachChild(n, find);
      });
    }
    let arr = found;
    while (arr && (ts.isAsExpression(arr) || ts.isSatisfiesExpression(arr) || ts.isParenthesizedExpression(arr))) arr = arr.expression;
    if (!arr || !ts.isArrayLiteralExpression(arr)) throw new LogicError(`${VIEW_FILE}: no VIEW_REASONS array literal`);
    return arr.elements.map((e) => {
      if (!ts.isStringLiteralLike(e)) throw new LogicError(`${VIEW_FILE}: VIEW_REASONS holds something but string literals`);
      return e.text;
    });
  })();

  // --- script code
  const scriptRootsCache = new Map();
  const scriptRoots = (file) => {
    if (file.kind === 'ts') return file.sf.statements;
    let roots = scriptRootsCache.get(file);
    if (roots) return roots;
    const idx = nodeIndex(file);
    roots = [];
    for (const script of [file.ast.module, file.ast.instance]) {
      for (const st of script?.content.body ?? []) {
        // svelte2tsx drops `export ` of an `export function` in an instance script: map the declaration's start then
        const starts = [st.start, st.declaration?.start].filter((s) => s != null);
        let found = null;
        for (const s of starts) {
          const t = toGenerated(file, s);
          found = t == null ? null : (idx.byStart.get(t) ?? []).find((n) => BLOCK_LIKE(n.parent)) ?? null;
          if (found) break;
        }
        if (!found) {
          const p = file.source.slice(0, st.start).split('\n');
          throw new LogicError(`${file.path}:${p.length}:${p[p.length - 1].length + 1} script statement not found in svelte2tsx output: ${file.source.slice(st.start, st.end).slice(0, 60)}`);
        }
        roots.push(found);
      }
    }
    scriptRootsCache.set(file, roots);
    return roots;
  };

  // --- template expressions
  const templateCache = new Map();
  const templateExpressions = (file) => {
    if (file.kind !== 'svelte') return [];
    let list = templateCache.get(file);
    if (list) return list;
    const idx = nodeIndex(file);
    list = [];
    for (const s of templateSites(file.ast, file.source)) {
      const text = file.source.slice(s.start, s.end);
      const p = file.source.slice(0, s.start).split('\n');
      const line = p.length, col = p[p.length - 1].length + 1;
      let tsNode = null;
      const first = toGenerated(file, s.start);
      if (first != null) {
        const n = idx.byRange.get(`${first}:${first + text.length}`);
        if (n && n.getText(file.sf) === text) tsNode = n;
      }
      if (!tsNode) {
        // the end is mapped alone when the start is not: take the node by range
        const last = toGenerated(file, s.end - 1);
        const n = last == null ? null : idx.byRange.get(`${last + 1 - text.length}:${last + 1}`);
        if (n && n.getText(file.sf) === text) tsNode = n;
      }
      if (!tsNode) throw new LogicError(`${file.path}:${line}:${col} template expression not found in svelte2tsx output: ${text}`);
      list.push({ tsNode, position: s.position, name: s.name, element: s.element, line, col, text });
    }
    templateCache.set(file, list);
    return list;
  };

  // --- diagnostics
  const hostDiagnostics = () => {
    const out = [];
    for (const file of files) {
      const all = [...program.getSyntacticDiagnostics(file.sf), ...program.getSemanticDiagnostics(file.sf)];
      for (const d of all) {
        const start = d.start ?? 0;
        // svelte-check's filter: a transition whose third argument svelte2tsx's helper wants (Foot.svelte)
        if (d.code === 2554 && file.sf.text.slice(0, start).endsWith('__sveltets_2_ensureTransition(')) continue;
        let line, col;
        if (file.kind === 'ts') {
          const p = file.sf.getLineAndCharacterOfPosition(start);
          line = p.line + 1; col = p.character + 1;
        } else {
          const e = fileEntry(file);
          const g = lineOf(e.tsxStarts, start);
          const o = originalPositionFor(e.map, { line: g + 1, column: start - e.tsxStarts[g] });
          line = o.line ?? 0; col = (o.column ?? 0) + 1;
        }
        out.push({ path: file.path, line, col, code: d.code, message: ts.flattenDiagnosticMessageText(d.messageText, '\n') });
      }
    }
    return out;
  };

  return {
    root, program, checker, files,
    file: (path) => byPath.get(path),
    fileOf: (sf) => bySf.get(sf),
    viewReasons,
    scriptRoots, templateExpressions, position, textOf, toOriginal, hostDiagnostics,
  };
}

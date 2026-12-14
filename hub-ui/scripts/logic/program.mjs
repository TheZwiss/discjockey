// The logic checker's program: one TypeScript program over every .ts and .svelte file of an app, with each .svelte
// file seen as svelte2tsx's TSX (the same TSX `svelte-check` type-checks, built the way svelte-check builds it), and
// positions mapped back from that TSX to the .svelte source. Rules (`derive`, `flows`) and `logic.mjs --dump` read the
// program through `loadProgram()`; nothing here decides what is allowed (that is the rules' job). It decides only what
// is payload (`isPayloadType`, D2's payload) and what carries a copy of payload (`carrierDecl`, `isCarrierRoot`,
// `descend`, `hasCarrierRoot`, `payloadRead(…, carriers)`, `collectReads(file, carriers)`: the machinery behind derive's
// carriers; it sits here because it is part of the walk, not of a rule).
//
// A template expression's `tsNode` is a root. Its TSX parents are svelte2tsx's scaffolding (`svelteHTML.
// createElement(…, { "tone": … })`, `__sveltets_2_ensureType(…)`, `for (let r of __sveltets_2_ensureArray(…))`), so
// payloadRead and every rule stop climbing at the `tsNode` of the site they started from (`stopAt`). Script code of a
// .svelte file is only what scriptRoots() returns; the rest of the TSX is scaffolding and is never walked as script.
//
// Every root a test uses (the real hub-ui, the fixtures of `scripts/logic-fixtures/`) is a small app of its own: its
// `tsconfig.json`, its payload stand-in at `src/lib/bridge/types.ts`, and its cases under `src/lib/` or `src/pages/`.
// PAYLOAD_FILES and the scope globs are relative to that root, and only `<root>/src/` is listed in `files`.
//
// Shared by the rules (one walker serves derive, flows and the dump): `collectReads(file)` is the traversal behind
// `reads(file)`, each read carrying the template expression it came from (`site`, null in script code); `bridgeMethod`
// names the bridge method a call goes to (`api.save(…)` → `save`; derive treats it as an allowed destination, flows
// finds the writes with it); `BRIDGE_CLIENT` and `FORMAT_FILE` name the two files whose declarations the rules
// recognise by identity; `oneLine` is the one-line, capped text of findings, dump lines and flows' lines.
//
// Carriers (derive, issue 39 phase 5): `payloadRead(node, stopAt, carriers)` and `collectReads(file, carriers)`
// also see the values copied out of payload: `carriers = { values, functions }`, two sets of DECLARATION nodes (never
// `ts.Symbol`s: a property read through an instance is a transient clone of its symbol, so symbols are compared by
// what they declare). A read may then start at a carrier (a variable, parameter, field or property holding a copy; a
// call of a function that returns one; a getter) and its chain goes on through `.name` / `[L]` of program files.
// Without `carriers` nothing changes; the dump never passes them.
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
/** The bridge's one client (`export const api`) and the formatting helpers, root-relative like PAYLOAD_FILES. */
export const BRIDGE_CLIENT = 'src/lib/bridge/client.ts';
export const FORMAT_FILE = 'src/lib/format.ts';
// The window is the pages, the lib and the two shell files that hold payload-conditioned logic (`main.ts`: the first-run
// route; `App.svelte`: the toasts of a dropped file).
export const IN_SCOPE = ['src/pages/**', 'src/lib/**', 'src/App.svelte', 'src/main.ts'];
// `src/pages/*/fake.ts` are the fake engine's page scenarios (imported only by the fake bridge and their own tests):
// design §9.1 is about the window, and `src/lib/bridge/fake/` is out of scope for the same reason.
export const OUT_OF_SCOPE = ['src/lib/bridge/**', 'src/lib/format.ts', 'src/lib/view.ts', 'src/lib/dev/**', 'src/pages/*/fake.ts', '**/*.test.ts'];

/** Whether a root-relative, `/`-separated path is checked by the rules. */
export function inScope(path) {
  return IN_SCOPE.some((g) => matchesGlob(path, g)) && !OUT_OF_SCOPE.some((g) => matchesGlob(path, g));
}

/** `text` on one line (whitespace runs collapsed), cut at `max` characters with an ellipsis. */
export function oneLine(text, max = 80) {
  const one = text.replace(/\s+/g, ' ').trim();
  return one.length > max ? `${one.slice(0, max)}…` : one;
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

  // --- payload types (D2): what the engine sends, as far as the type tells
  const payloadAbs = new Set(PAYLOAD_FILES.map((f) => `${root}/${f}`));
  const declaredIn = (symbol, test) => !!symbol?.declarations?.some((d) => test(d.getSourceFile()));
  const inLibFile = (symbol) => declaredIn(symbol, (sf) => program.isSourceFileDefaultLibrary(sf));
  // A global the payload files only augment (`interface Window { dj?: Sink }` in events.ts) is the platform's, not payload.
  const inPayloadFile = (symbol) => declaredIn(symbol, (sf) => payloadAbs.has(sf.fileName)) && !inLibFile(symbol);
  const nullish = (t) => (t.flags & (ts.TypeFlags.Null | ts.TypeFlags.Undefined)) !== 0;
  const PAYLOAD_WRAPPERS = new Set(['Pick', 'Omit', 'Partial', 'Readonly']);

  const payloadMemo = new Map();
  const computePayload = (type) => {
    if (inPayloadFile(type.aliasSymbol)) return true;
    if (type.flags & ts.TypeFlags.Union) {
      const members = type.types.filter((t) => !nullish(t));
      if (members.length > 0 && members.every(isPayloadType)) return true;
      // TypeScript flattens `Kind | null` to `null | "a" | "b"` and drops the alias; only the (TypeScript-internal)
      // `origin` still says `Kind | null`. Test 4's `Kind | null` case fails if an upgrade drops `origin`.
      return !!type.origin && type.origin !== type && isPayloadType(type.origin);
    }
    if (type.flags & ts.TypeFlags.Intersection) return type.types.some(isPayloadType);
    if (inPayloadFile(type.symbol)) return true;
    if (checker.isArrayType(type) || checker.isTupleType(type)) {
      const args = checker.getTypeArguments(type);
      return args.length > 0 && args.every(isPayloadType);
    }
    if (type.symbol?.name === 'Promise' && inLibFile(type.symbol)) {
      const args = checker.getTypeArguments(type);
      return args.length > 0 && isPayloadType(args[0]);
    }
    if (type.aliasSymbol && PAYLOAD_WRAPPERS.has(type.aliasSymbol.name) && inLibFile(type.aliasSymbol)) {
      return !!type.aliasTypeArguments?.[0] && isPayloadType(type.aliasTypeArguments[0]);
    }
    return false;
  };
  /** D2: is this type the engine's data? Memoised per type object. */
  const isPayloadType = (type) => {
    let r = payloadMemo.get(type);
    if (r === undefined) {
      payloadMemo.set(type, false);   // a type that contains itself is not payload because of itself
      r = computePayload(type);
      payloadMemo.set(type, r);
    }
    return r;
  };

  // --- payload reads
  const typeAt = (n) => checker.getTypeAtLocation(n);
  const symbolOfName = (n) => checker.getSymbolAtLocation(n);
  const literalIndex = (e) => !!e.argumentExpression && (ts.isNumericLiteral(e.argumentExpression) || ts.isStringLiteralLike(e.argumentExpression));
  /** Is `parent` a chain step with `child` as the expression it hangs off? (`.name`, `?.name`, `[L]`, `!`, parentheses) */
  const isStep = (parent, child, carriers) => {
    if (ts.isParenthesizedExpression(parent) || ts.isNonNullExpression(parent)) return parent.expression === child;
    if (ts.isPropertyAccessExpression(parent)) {
      if (parent.expression !== child) return false;
      const name = symbolOfName(parent.name);
      return inPayloadFile(name) || (!!carriers && inProgramFile(name) && hasCarrierRoot(child, carriers));
    }
    if (ts.isElementAccessExpression(parent)) {
      return parent.expression === child && literalIndex(parent) && (isPayloadType(typeAt(child)) || (!!carriers && hasCarrierRoot(child, carriers)));
    }
    return false;
  };
  const insideTypeNode = (n) => {
    for (let a = n; a; a = a.parent) if (ts.isTypeNode(a)) return true;
    return false;
  };
  /** Names that declare or label something, and keys: never a read of a value. */
  const isNameOnly = (n) => {
    const p = n.parent;
    if (!ts.isIdentifier(n) || !p) return false;
    if (p.name === n && !ts.isShorthandPropertyAssignment(p)) return true;
    if ((ts.isBindingElement(p) || ts.isImportSpecifier(p) || ts.isExportSpecifier(p)) && p.propertyName === n) return true;
    if ((ts.isLabeledStatement(p) || ts.isBreakOrContinueStatement(p)) && p.label === n) return true;
    return ts.isImportClause(p) || ts.isNamespaceImport(p) || ts.isQualifiedName(p);
  };
  const ROOT_KINDS = [ts.isIdentifier, ts.isPropertyAccessExpression, ts.isElementAccessExpression, ts.isCallExpression, ts.isAwaitExpression];
  /** The symbol an identifier / property access reads (a shorthand property's value symbol; an alias followed). */
  const symbolOfRoot = (root) => {
    let symbol = ts.isShorthandPropertyAssignment(root.parent) && root.parent.name === root
      ? checker.getShorthandAssignmentValueSymbol(root.parent)
      : ts.isIdentifier(root) ? symbolOfName(root) : ts.isPropertyAccessExpression(root) ? symbolOfName(root.name) : undefined;
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return symbol;
  };
  const rootIsPayload = (root) => {
    if (ts.isIdentifier(root) && root.text === 'undefined') return false;
    if (isPayloadType(typeAt(root))) return true;
    // flow narrowing turns `k: Kind` into `"a"`; the declared type of the symbol is still the payload's
    const symbol = symbolOfRoot(root);
    return !!symbol && isPayloadType(checker.getTypeOfSymbol(symbol));
  };

  // --- carriers: declarations (not symbols) that hold a copy of a payload value
  /** The declaration of `set` that `symbol` stands for (an alias followed, a transient clone resolved to its roots), else undefined. */
  const carrierDecl = (symbol, set) => {
    if (!symbol || set.size === 0) return undefined;
    if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    for (const root of checker.getRootSymbols(symbol)) {
      for (const d of root.declarations ?? []) if (set.has(d)) return d;
    }
    return undefined;
  };
  const calleeSymbol = (call) => {
    const e = call.expression;
    return ts.isIdentifier(e) ? symbolOfName(e) : ts.isPropertyAccessExpression(e) ? symbolOfName(e.name) : undefined;
  };
  /** An identifier / property access of a carrier value, a property access of a carrier getter, or a call of a carrier function. */
  const isCarrierRoot = (n, carriers) => {
    if (ts.isCallExpression(n)) return !!carrierDecl(calleeSymbol(n), carriers.functions);
    if (!ts.isIdentifier(n) && !ts.isPropertyAccessExpression(n)) return false;
    const symbol = symbolOfRoot(n);
    if (carrierDecl(symbol, carriers.values)) return true;
    const getter = ts.isPropertyAccessExpression(n) ? carrierDecl(symbol, carriers.functions) : undefined;
    return !!getter && ts.isGetAccessorDeclaration(getter);
  };
  /** Declared in a file of the program (not a lib or `node_modules` member): the members a carrier's chain may take.
   * A property of a mapped type (`Record<Step, boolean>`) declares nothing, and belongs to the types of the program. */
  const inProgramFile = (symbol) => !!symbol && (!symbol.declarations?.length || declaredIn(symbol, (sf) => bySf.has(sf)));
  /** The base of an expression's chain: parentheses, `!`, payload steps and (with carriers) program-file steps off a carrier root. */
  const descend = (start, carriers) => {
    let root = start, stepped = false;
    for (;;) {
      if (ts.isParenthesizedExpression(root) || ts.isNonNullExpression(root)) root = root.expression;
      else if (ts.isPropertyAccessExpression(root) && inPayloadFile(symbolOfName(root.name))) { root = root.expression; stepped = true; }
      else if (ts.isElementAccessExpression(root) && literalIndex(root) && isPayloadType(typeAt(root.expression))) { root = root.expression; stepped = true; }
      else if (carriers && ts.isPropertyAccessExpression(root) && !isCarrierRoot(root, carriers) && inProgramFile(symbolOfName(root.name))
        && hasCarrierRoot(root.expression, carriers)) { root = root.expression; stepped = true; }
      else if (carriers && ts.isElementAccessExpression(root) && literalIndex(root) && hasCarrierRoot(root.expression, carriers)) { root = root.expression; stepped = true; }
      else return { root, stepped };
    }
  };
  const hasCarrierRoot = (e, carriers) => isCarrierRoot(descend(e, carriers).root, carriers);

  /**
   * D2's payload read around `node`: the chain of `.name` / `?.name` (property declared in a payload file), `[L]` on
   * a payload object, `!` and parentheses, up to its outermost expression (`node` of the result) and down to its
   * base (`root`). A read exists only when the root is payload. Every node inside a chain returns the same result;
   * `rows.length` is the read `rows` (lib members end the chain). The chain never extends above `stopAt`: a template
   * expression's `tsNode`, above which svelte2tsx's scaffolding sits. With `carriers` (see the header) a carrier is
   * also a root, and a carrier call is a read by itself.
   * @returns {{ root: ts.Node, node: ts.Node, chain: string, type: ts.Type } | null}
   */
  const payloadRead = (node, stopAt, carriers) => {
    if (!ROOT_KINDS.some((is) => is(node)) && !ts.isParenthesizedExpression(node) && !ts.isNonNullExpression(node)) return null;
    if (isNameOnly(node) || insideTypeNode(node)) return null;
    let top = node;
    while (top !== stopAt && top.parent && isStep(top.parent, top, carriers)) top = top.parent;
    const { root, stepped } = descend(top, carriers);
    if (!ROOT_KINDS.some((is) => is(root))) return null;
    const carrier = !!carriers && isCarrierRoot(root, carriers);
    if (!carrier && !rootIsPayload(root)) return null;
    // a call or an await is the base of a chain (`f().x`), not a read by itself: `$state(view(…))` is no payload read.
    // A carrier call is: `limitOf(r)` is the copy.
    if (!stepped && (ts.isAwaitExpression(root) || (ts.isCallExpression(root) && !carrier))) return null;
    const up = top.parent;
    if (up && ts.isBinaryExpression(up) && up.operatorToken.kind === ts.SyntaxKind.EqualsToken && up.left === top) return null;
    const file = bySf.get(top.getSourceFile());
    const chain = file ? textOf(file, top) : top.getText();
    return { root, node: top, chain, type: typeAt(top) };
  };

  // --- view roots
  const viewSf = program.getSourceFile(VIEW_FILE);
  /** A call of the `view` function declared in VIEW_FILE (an import, a namespace member, an alias). */
  const isViewCall = (node) => {
    if (!node || !ts.isCallExpression(node)) return false;
    const callee = ts.isPropertyAccessExpression(node.expression) ? node.expression.name : node.expression;
    if (!ts.isIdentifier(callee)) return false;
    let symbol = symbolOfName(callee);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return !!symbol?.declarations?.some((d) => d.getSourceFile() === viewSf && ts.isFunctionDeclaration(d) && d.name?.text === 'view');
  };
  /** `$state(view(…))` / `$state.raw(view(…))`: the `view(…)` call, else null. */
  const viewCallOfState = (init) => {
    if (!init || !ts.isCallExpression(init)) return null;
    const c = init.expression;
    const isState = (ts.isIdentifier(c) && c.text === '$state')
      || (ts.isPropertyAccessExpression(c) && ts.isIdentifier(c.expression) && c.expression.text === '$state' && c.name.text === 'raw');
    return isState && init.arguments[0] && isViewCall(init.arguments[0]) ? init.arguments[0] : null;
  };
  const viewRootsCache = new Map();
  const viewRoots = (file) => {
    let list = viewRootsCache.get(file);
    if (list) return list;
    list = [];
    const visit = (n) => {
      const named = (ts.isVariableDeclaration(n) && ts.isIdentifier(n.name)) || (ts.isPropertyDeclaration(n) && (ts.isIdentifier(n.name) || ts.isPrivateIdentifier(n.name)));
      const call = named ? viewCallOfState(n.initializer) : null;
      if (call) {
        const reason = call.arguments[1] && ts.isStringLiteralLike(call.arguments[1]) ? call.arguments[1].text : null;
        const at = position(file, n.name);
        if (at) list.push({ symbol: symbolOfName(n.name), name: n.name.text, reason, line: at.line, col: at.col, call });
      }
      ts.forEachChild(n, visit);
    };
    for (const st of scriptRoots(file)) visit(st);
    viewRootsCache.set(file, list);
    return list;
  };
  // A property read through an instance (`flow.sel`) is a transient clone of the field's symbol, so symbols are
  // compared by what they declare.
  let viewDeclarations = null;
  const isViewSymbol = (symbol) => {
    if (!symbol) return false;
    if (!viewDeclarations) viewDeclarations = new Set(files.flatMap((f) => viewRoots(f).flatMap((r) => r.symbol?.declarations ?? [])));
    if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return !!symbol.declarations?.some((d) => viewDeclarations.has(d));
  };

  // --- at: where a node sits (D3)
  const bindingNames = (name) => (ts.isIdentifier(name) ? [name.text]
    : name.elements.flatMap((e) => (ts.isOmittedExpression(e) ? [] : bindingNames(e.name))));
  const isEffectStatement = (st) => {
    if (!ts.isExpressionStatement(st) || !ts.isCallExpression(st.expression)) return false;
    const c = st.expression.expression;
    return (ts.isIdentifier(c) && (c.text === '$effect' || c.text === 'onMount'))
      || (ts.isPropertyAccessExpression(c) && ts.isIdentifier(c.expression) && c.expression.text === '$effect' && c.name.text === 'pre');
  };
  const nameStatement = (file, st, node) => {
    const child = (parent) => { let a = node; while (a && a.parent !== parent) a = a.parent; return a; };
    if (ts.isFunctionDeclaration(st) || ts.isEnumDeclaration(st) || ts.isModuleDeclaration(st)) return st.name?.text ?? 'default';
    if (ts.isClassDeclaration(st)) {
      const cls = st.name?.text ?? 'default', m = child(st);
      if (!m || !st.members.includes(m)) return cls;
      return `${cls}.${ts.isConstructorDeclaration(m) ? 'constructor' : ts.isClassStaticBlockDeclaration(m) ? 'static' : m.name.getText(file.sf)}`;
    }
    if (ts.isVariableStatement(st)) {
      const decls = st.declarationList.declarations, held = child(st.declarationList);
      return bindingNames((held && decls.includes(held) ? held : decls[0]).name).join(',');
    }
    if (ts.isExportAssignment(st)) return 'default';
    return 'top';
  };
  const rootSets = new Map();
  /** D3's `at`: the top-level statement holding `node` (a function, class member, variable, `default`, `top`),
   * `effect` for a svelte script's `$effect` / `onMount` statement, `template` for everything else in markup. */
  const atOf = (file, node) => {
    if (file.kind === 'ts') {
      let st = node;
      while (st.parent && !ts.isSourceFile(st.parent)) st = st.parent;
      return nameStatement(file, st, node);
    }
    let set = rootSets.get(file);
    if (!set) { set = new Set(scriptRoots(file)); rootSets.set(file, set); }
    for (let a = node; a; a = a.parent) {
      if (set.has(a)) return isEffectStatement(a) ? 'effect' : nameStatement(file, a, node);
    }
    return 'template';
  };

  /**
   * Every distinct payload read of a file, with its original position, sorted: the script code of `scriptRoots(file)`
   * (`where`: 'script', `site`: null) and each template expression's subtree (`where`: its position, `:<name>`
   * appended when it has one: `prop:tone`, `class:dim`, `handler:click`, `other:bind:value`; `site`: that
   * `templateExpressions` entry). A read in svelte2tsx's generated code has no position and is not the author's: left
   * out. Rules classify these; the dump prints them. `reads` is the cached call without carriers; derive passes `carriers`.
   */
  const collectReads = (file, carriers) => {
    const out = [];
    const seen = new Set();
    const collect = (start, stopAt, where, site) => {
      const visit = (n) => {
        const r = payloadRead(n, stopAt, carriers);
        if (r && !seen.has(r.node)) {
          seen.add(r.node);
          const at = position(file, r.node);
          if (at) out.push({ ...r, line: at.line, col: at.col, at: atOf(file, r.node), where, site });
        }
        ts.forEachChild(n, visit);
      };
      visit(start);
    };
    for (const st of scriptRoots(file)) collect(st, undefined, 'script', null);
    for (const e of templateExpressions(file)) collect(e.tsNode, e.tsNode, e.name ? `${e.position}:${e.name}` : e.position, e);
    return out.sort((a, b) => a.line - b.line || a.col - b.col);
  };
  const readsCache = new Map();
  const reads = (file) => {
    let out = readsCache.get(file);
    if (!out) readsCache.set(file, out = collectReads(file));
    return out;
  };

  // --- the bridge
  const bridgeAbs = `${root}/${BRIDGE_CLIENT}`;
  /** `api.<m>(…)` / `api?.<m>(…)` where `api` is the variable `api` of BRIDGE_CLIENT (an import, an alias): `m`, else null. */
  const bridgeMethod = (call) => {
    const callee = call?.expression;
    if (!call || !ts.isCallExpression(call) || !callee || !ts.isPropertyAccessExpression(callee) || !ts.isIdentifier(callee.expression)) return null;
    let symbol = symbolOfName(callee.expression);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    const isApi = !!symbol?.declarations?.some((d) => ts.isVariableDeclaration(d) && ts.isIdentifier(d.name) && d.name.text === 'api'
      && d.getSourceFile().fileName === bridgeAbs);
    return isApi ? callee.name.text : null;
  };

  return {
    root, program, checker, files,
    file: (path) => byPath.get(path),
    fileOf: (sf) => bySf.get(sf),
    viewReasons,
    scriptRoots, templateExpressions, position, textOf, toOriginal, hostDiagnostics,
    isPayloadType, payloadRead, collectReads, reads, bridgeMethod, isViewCall, viewRoots, isViewSymbol, atOf,
  };
}

// The strings that stand in the source of the window (issue 39 phase 5, group F). The rendered-strings check
// (`trace.mjs`, run per shot by rule `rendered`) asks of every string a shot shows: is it a fixed literal of the
// source, an atom of the payload the page was given, or a markup pattern whose holes are atoms? This module answers
// the first and the third question from syntax alone: no program, no svelte2tsx, no type information.
//
//     fixedText(root = HUB_UI, { extra = [] }) → {
//       literals:   string[]            every fixed string, whitespace-normalised, unique, sorted
//       patterns:   { parts: (string | { hole: 'value' | 'view' })[], file, line }[]
//       fmtCalls:   { name, args: (string | number | boolean | null | '$' | { field: string })[] }[]
//       attrValues: Record<string, string[]>   the static values of every attribute or prop, by name as written
//       dropped:    { lone: number, viewSeparators: number }
//     }
//
// What counts as fixed: a string that stands in the source (plan E1 (a)). Every string or no-substitution template
// literal of the code, except module specifiers, type positions and property-name keys; every markup text run
// without an expression; the static value of `title`, `aria-label`, `placeholder`, `alt` on elements and of every
// prop on a component (a prop may be shown as text) except the props that are never shown (`class`, `style`, `id`,
// `test`, names ending in `Test`, `data-*`); the quoted strings of CSS `content`. A template literal with `${…}`
// gives nothing: derive owns it. A pure number ("0", "60", "12,5%") is no literal: the check exists to catch a
// computed number, and `padStart(2, '0')` or `width="60%"` must not let a shown "0" or "60" pass.
//
// Files: the files of the rules' scope (`inScope`), `src/App.svelte`, the `extra` globs (the base page's gallery),
// and `src/lib/format.ts` for its literals only (its constants and fixed returns are shown as they stand). Never
// `src/lib/bridge/**` (the fake's data would pass as "fixed") and never tests, not even through `extra`.
//
// Text runs: in a markup fragment, a maximal sequence of text and `{expression}` siblings is ONE DOM text node
// (Svelte 5.57.2 compiles `{a} · {b}` to one `set_text`). A comment, `{@const}`, `{@debug}` and a `{#snippet}`
// make no DOM and do not end the run; an element, a component, a block, `{@html}`, `{@render}` do. A run without
// an expression is a literal; with one, a pattern: its text parts (whitespace runs as one space, the ends trimmed)
// and one hole per expression. `line` is the line of the pattern's first non-blank character. Attribute values
// that mix text and expressions (`title="{a} of {b}"`) on the four text attributes or a component prop are
// patterns the same way.
//
// Holes: `{ hole: 'view' }` when the expression is exactly a view value: an identifier declared in the SAME
// .svelte file as `let|const NAME = $state(view(…))` (or `$state.raw`), or a non-computed member access whose last
// property is a class field declared `NAME = $state(view(…))` in any file read. Deeper reads (`sel.name`) are
// value holes: a payload value put into view state is still payload where it is read. Known limit: the class-field
// rule goes by the field's NAME (syntax only), so a payload read `row.open` is a view hole once any class declares
// `open = $state(view(…))`. Every other hole is `'value'`.
//
// Kept patterns: a pattern of one hole with no text is dropped (it is the atom check itself; `dropped.lone`), and
// so is a pattern with a view hole whose text parts hold no letter or digit (`{x} · {y}` would accept any string
// with a dot; `dropped.viewSeparators`). Both count every occurrence. Kept patterns are unique by their parts
// (the first one in file, then source order keeps its file and line).
//
// fmt calls: calls of a function that `src/lib/format.ts` exports, reached by a named import (aliases followed), a
// namespace import or a re-export (`export { f } from '$lib/format'`, `export * from`), with each argument as its
// value (a string, number, boolean or null literal), `{ field }` for `a.x`, `a?.x`, `a['x']` (the last name), else
// `'$'`. Module specifiers resolve syntactically (`$lib/`, `./`, `../`; `.ts`, `.js`, `/index.ts`); a local
// declaration that shadows an imported name is not noticed.
//
// attrValues: every static attribute or prop value under its name as written at the site (a bare attribute is
// 'true'; empty values are left out), on elements and components alike: the skip list above does not apply.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { matchesGlob, posix, resolve } from 'node:path';
import ts from 'typescript';
import { parse } from 'svelte/compiler';
import { FORMAT_FILE, HUB_UI, LogicError, inScope, templateSites } from './program.mjs';

const APP_FILE = 'src/App.svelte';
const BRIDGE_GLOB = 'src/lib/bridge/**';
const TEST_GLOB = '**/*.test.ts';
const TEXT_ATTRS = new Set(['title', 'aria-label', 'placeholder', 'alt']);
const COMPONENT_LIKE = new Set(['Component', 'SvelteComponent', 'SvelteSelf']);
/** Nodes that make no DOM: they sit inside a text run without ending it. */
const NO_DOM = new Set(['Comment', 'ConstTag', 'DebugTag', 'SnippetBlock']);
const FRAGMENT_KEYS = ['fragment', 'consequent', 'alternate', 'body', 'fallback', 'pending', 'then', 'catch'];
const PURE_NUMBER = /^[+-]?(\d+([.,]\d+)?|[.,]\d+)%?$/;

const normalise = (s) => s.replace(/\s+/g, ' ').trim();
const hasWord = (s) => /[\p{L}\p{N}]/u.test(s);

/** Whether a root-relative `.svelte`/`.ts`/`.css` path is read, and how. */
function readable(rel, extra) {
  if (rel.endsWith('.d.ts')) return false;
  if (matchesGlob(rel, BRIDGE_GLOB) || matchesGlob(rel, TEST_GLOB)) return false;
  return inScope(rel) || rel === APP_FILE || extra.some((g) => matchesGlob(rel, g));
}

/** Every file under `dir`, root-relative with `/`, sorted. */
function walkFiles(root, dir = 'src', out = []) {
  for (const e of readdirSync(resolve(root, dir), { withFileTypes: true })) {
    const rel = `${dir}/${e.name}`;
    if (e.isDirectory()) walkFiles(root, rel, out);
    else if (/\.(ts|svelte|css)$/.test(e.name)) out.push(rel);
  }
  return out.sort();
}

function lineStarts(text) {
  const starts = [0];
  for (let i = 0; i < text.length; i++) if (text.charCodeAt(i) === 10) starts.push(i + 1);
  return starts;
}

/** The 1-based line holding `offset`. */
function lineAt(starts, offset) {
  let lo = 0, hi = starts.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (starts[mid] <= offset) lo = mid; else hi = mid - 1;
  }
  return lo + 1;
}

const parseTs = (text) => ts.createSourceFile('chunk.ts', text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);

// ---------------------------------------------------------------------------------------------------------------
// CSS `content`

const CSS_STRING = /"((?:[^"\\]|\\[\s\S])*)"|'((?:[^'\\]|\\[\s\S])*)'/g;
const CSS_CONTENT = /(?<![\w.#-])content\s*:\s*((?:"(?:[^"\\]|\\[\s\S])*"|'(?:[^'\\]|\\[\s\S])*'|[^;}"'])*)/g;

/** `\XXXX` (hex, one optional space after) → the code point, `\<newline>` → nothing, `\c` → `c`. */
const cssUnescape = (s) => s.replace(/\\(?:([0-9a-fA-F]{1,6})[ \t\n\r\f]?|(\r\n|[\n\r\f])|([\s\S]))/g,
  (_, hex, newline, char) => (hex ? String.fromCodePoint(Math.min(parseInt(hex, 16), 0x10ffff)) : newline ? '' : char));

/** The strings of the `content` declarations of a stylesheet text (adjacent strings joined). */
function cssContentStrings(css) {
  const found = [];
  for (const m of css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(CSS_CONTENT)) {
    const joined = [...m[1].matchAll(CSS_STRING)].map((s) => cssUnescape(s[1] ?? s[2])).join('');
    if (joined) found.push(joined);
  }
  return found;
}

// ---------------------------------------------------------------------------------------------------------------
// TypeScript chunks (a .ts file, a .svelte script, a template expression)

/** `$state(view(…))` or `$state.raw(view(…))`. */
function isViewState(init) {
  if (!init || !ts.isCallExpression(init)) return false;
  const f = init.expression;
  const isState = (ts.isIdentifier(f) && f.text === '$state')
    || (ts.isPropertyAccessExpression(f) && ts.isIdentifier(f.expression) && f.expression.text === '$state' && f.name.text === 'raw');
  const arg = init.arguments[0];
  return isState && !!arg && ts.isCallExpression(arg) && ts.isIdentifier(arg.expression) && arg.expression.text === 'view';
}

/** The call's argument as the trace sees it (see the header comment). */
function fmtArg(arg) {
  let n = arg;
  while (ts.isParenthesizedExpression(n) || ts.isNonNullExpression(n) || ts.isAsExpression(n) || ts.isSatisfiesExpression(n) || ts.isTypeAssertionExpression(n)) n = n.expression;
  if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) return n.text;
  if (ts.isNumericLiteral(n)) return Number(n.text);
  if (ts.isPrefixUnaryExpression(n) && n.operator === ts.SyntaxKind.MinusToken && ts.isNumericLiteral(n.operand)) return -Number(n.operand.text);
  if (n.kind === ts.SyntaxKind.TrueKeyword) return true;
  if (n.kind === ts.SyntaxKind.FalseKeyword) return false;
  if (n.kind === ts.SyntaxKind.NullKeyword) return null;
  if (ts.isPropertyAccessExpression(n)) return { field: n.name.text };
  if (ts.isElementAccessExpression(n)) {
    const a = n.argumentExpression;
    if (ts.isStringLiteral(a) || ts.isNoSubstitutionTemplateLiteral(a)) return { field: a.text };
  }
  return '$';
}

/** Imports (`local → { spec, name }`; name `'*'` for a namespace) and re-exports of one source file. */
function readModuleLinks(sf, into) {
  for (const st of sf.statements) {
    if (ts.isImportDeclaration(st) && st.importClause && ts.isStringLiteral(st.moduleSpecifier)) {
      const spec = st.moduleSpecifier.text;
      const c = st.importClause;
      if (c.name) into.imports.set(c.name.text, { spec, name: 'default' });
      if (c.namedBindings && ts.isNamespaceImport(c.namedBindings)) into.imports.set(c.namedBindings.name.text, { spec, name: '*' });
      else if (c.namedBindings) for (const e of c.namedBindings.elements) into.imports.set(e.name.text, { spec, name: (e.propertyName ?? e.name).text });
    } else if (ts.isExportDeclaration(st) && st.moduleSpecifier && ts.isStringLiteral(st.moduleSpecifier)) {
      const spec = st.moduleSpecifier.text;
      if (!st.exportClause) into.exportStars.push(spec);
      else if (ts.isNamedExports(st.exportClause)) for (const e of st.exportClause.elements) into.reexports.set(e.name.text, { spec, name: (e.propertyName ?? e.name).text });
    }
  }
}

/** The names of the functions `format.ts` exports: `export function f` and `export const f = <arrow or function>`. */
function exportedFunctions(sf) {
  const names = new Set();
  const exported = (st) => st.modifiers?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword);
  for (const st of sf.statements) {
    if (ts.isFunctionDeclaration(st) && st.name && exported(st)) names.add(st.name.text);
    else if (ts.isVariableStatement(st) && exported(st)) {
      for (const d of st.declarationList.declarations) {
        const init = d.initializer;
        if (ts.isIdentifier(d.name) && init && (ts.isArrowFunction(init) || ts.isFunctionExpression(init))) names.add(d.name.text);
      }
    }
  }
  return names;
}

// ---------------------------------------------------------------------------------------------------------------

/**
 * The fixed text of an app root (see the header comment).
 * @param {string} [root]
 * @param {{ extra?: string[] }} [options]
 */
export function fixedText(root = HUB_UI, { extra = [] } = {}) {
  root = resolve(root);
  const rels = walkFiles(root).filter((rel) => readable(rel, extra));
  const hasFormat = existsSync(resolve(root, FORMAT_FILE));
  const all = hasFormat && !rels.includes(FORMAT_FILE) ? [...rels, FORMAT_FILE].sort() : rels;

  const isFile = (rel) => {
    try { return statSync(resolve(root, rel)).isFile(); } catch { return false; }
  };
  const resolveSpec = (from, spec) => {
    let base;
    if (spec.startsWith('$lib/')) base = `src/lib/${spec.slice(5)}`;
    else if (spec.startsWith('./') || spec.startsWith('../')) base = posix.normalize(posix.join(posix.dirname(from), spec));
    else return null;
    return [base, `${base}.ts`, `${base}.js`, `${base}/index.ts`].find(isFile) ?? null;
  };

  // ---- pass 1: every file's scripts (chunks), imports, re-exports, view names
  /** @type {Map<string, any>} */
  const files = new Map();
  const viewFields = new Set();
  let formatFunctions = new Set();
  for (const rel of all) {
    if (rel.endsWith('.css')) { files.set(rel, { rel, css: readFileSync(resolve(root, rel), 'utf8') }); continue; }
    const source = readFileSync(resolve(root, rel), 'utf8');
    const info = { rel, source, chunks: [], imports: new Map(), reexports: new Map(), exportStars: [], viewNames: new Set(), ast: null };
    let scripts;
    if (rel.endsWith('.svelte')) {
      try { info.ast = parse(source, { modern: true }); } catch (e) { throw new LogicError(`${rel}: ${e.message}`); }
      scripts = [info.ast.instance, info.ast.module].filter(Boolean).map((s) => source.slice(s.content.start, s.content.end));
    } else scripts = [source];
    for (const text of scripts) {
      const sf = parseTs(text);
      info.chunks.push(sf);
      readModuleLinks(sf, info);
      if (rel === FORMAT_FILE) for (const n of exportedFunctions(sf)) formatFunctions.add(n);
      (function visit(n) {
        if (ts.isPropertyDeclaration(n) && isViewState(n.initializer) && (ts.isIdentifier(n.name) || ts.isPrivateIdentifier(n.name))) viewFields.add(n.name.text.replace(/^#/, ''));
        else if (rel.endsWith('.svelte') && ts.isVariableDeclaration(n) && ts.isIdentifier(n.name) && isViewState(n.initializer)) info.viewNames.add(n.name.text);
        ts.forEachChild(n, visit);
      })(sf);
    }
    files.set(rel, info);
  }

  /** The format.ts function a name exported by `rel` stands for, through re-exports; null when it is none. */
  const formatName = (rel, name, seen = new Set()) => {
    if (rel === FORMAT_FILE) return formatFunctions.has(name) ? name : null;
    const key = `${rel}\0${name}`;
    const f = files.get(rel);
    if (seen.has(key) || !f?.reexports) return null;
    seen.add(key);
    const named = f.reexports.get(name);
    if (named) { const to = resolveSpec(rel, named.spec); return to ? formatName(to, named.name, seen) : null; }
    for (const spec of f.exportStars) {
      const to = resolveSpec(rel, spec);
      const found = to && formatName(to, name, seen);
      if (found) return found;
    }
    return null;
  };

  // ---- pass 2: literals, fmt calls, markup, patterns
  const literals = new Set();
  const addLiteral = (text) => {
    const s = normalise(text);
    if (s && !PURE_NUMBER.test(s)) literals.add(s);
  };
  const calls = new Map();
  const attrValues = new Map();
  const candidates = [];   // { parts, file, line, order, kind }
  const dropped = { lone: 0, viewSeparators: 0 };

  /** Strings and fmt calls of one TS tree. `info` is null for format.ts (literals only). */
  const walkCode = (sf, info) => {
    const reasons = new Set();   // the reason argument of `view(value, 'reason')` is a closed list of words, never shown
    const visit = (n) => {
      if (ts.isInterfaceDeclaration(n) || ts.isTypeAliasDeclaration(n)) return;
      if (ts.isTypeNode(n) && n.kind !== ts.SyntaxKind.ExpressionWithTypeArguments) return;
      if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) {
        const p = n.parent;
        const specifier = (ts.isImportDeclaration(p) || ts.isExportDeclaration(p)) && p.moduleSpecifier === n
          || ts.isExternalModuleReference(p)
          || (ts.isCallExpression(p) && p.expression.kind === ts.SyntaxKind.ImportKeyword)
          || ts.isImportAttribute?.(p);
        const key = p.name === n || p.propertyName === n || (ts.isElementAccessExpression(p) && p.argumentExpression === n);
        if (!specifier && !key && !reasons.has(n)) addLiteral(n.text);
      } else if (ts.isCallExpression(n) && ts.isIdentifier(n.expression) && n.expression.text === 'view' && n.arguments[1]) {
        reasons.add(n.arguments[1]);
      }
      if (info && ts.isCallExpression(n)) {
        const name = fmtCallee(n.expression, info);
        if (name) {
          const args = n.arguments.map(fmtArg);
          calls.set(JSON.stringify([name, args]), { name, args });
        }
      }
      ts.forEachChild(n, visit);
    };
    visit(sf);
  };

  const fmtCallee = (callee, info) => {
    if (ts.isIdentifier(callee)) {
      const imp = info.imports.get(callee.text);
      const from = imp && resolveSpec(info.rel, imp.spec);
      return from && imp.name !== '*' ? formatName(from, imp.name) : null;
    }
    if (ts.isPropertyAccessExpression(callee) && ts.isIdentifier(callee.expression)) {
      const imp = info.imports.get(callee.expression.text);
      const from = imp?.name === '*' && resolveSpec(info.rel, imp.spec);
      return from ? formatName(from, callee.name.text) : null;
    }
    return null;
  };

  /** Pattern parts of a run of Text / ExpressionTag nodes; `holeOf` names the kind of one expression. */
  const buildParts = (nodes, holeOf) => {
    const parts = [];
    for (const n of nodes) {
      if (n.type === 'Text') {
        if (typeof parts.at(-1) === 'string') parts[parts.length - 1] += n.data; else parts.push(n.data);
      } else parts.push({ hole: holeOf(n.expression) });
    }
    const tidy = parts.map((p) => (typeof p === 'string' ? p.replace(/\s+/g, ' ') : p));
    if (typeof tidy[0] === 'string') tidy[0] = tidy[0].trimStart();
    if (typeof tidy.at(-1) === 'string') tidy[tidy.length - 1] = tidy.at(-1).trimEnd();
    return tidy.filter((p) => p !== '');
  };

  /** Candidate pattern (file order and offset kept for the final sort) or, without an expression, a literal. */
  const addRun = (info, starts, nodes, holeOf) => {
    if (!nodes.some((n) => n.type === 'ExpressionTag')) { addLiteral(nodes.map((n) => n.data).join('')); return; }
    const parts = buildParts(nodes, holeOf);
    const first = nodes[0];
    const lead = first.type === 'Text' ? first.data.length - first.data.trimStart().length : 0;
    const offset = first.start + lead;
    candidates.push({ parts, file: info.rel, line: lineAt(starts, offset), offset });
  };

  const viewHole = (info) => (e) => {
    let x = e;
    while (x?.type === 'ChainExpression') x = x.expression;
    if (x?.type === 'Identifier' && info.viewNames.has(x.name)) return 'view';
    if (x?.type === 'MemberExpression' && !x.computed && x.property.type === 'Identifier' && viewFields.has(x.property.name)) return 'view';
    return 'value';
  };

  const noteAttr = (name, value) => {
    if (value === '') return;
    if (!attrValues.has(name)) attrValues.set(name, new Set());
    attrValues.get(name).add(value);
  };

  const attributes = (n, info, starts, holeOf) => {
    const component = COMPONENT_LIKE.has(n.type);
    for (const a of n.attributes ?? []) {
      if (a.type !== 'Attribute') continue;
      const nodes = a.value === true ? [] : Array.isArray(a.value) ? a.value : [a.value];
      if (a.value === true) noteAttr(a.name, 'true');
      const mixed = nodes.some((x) => x.type === 'ExpressionTag');
      if (!mixed && a.value !== true) noteAttr(a.name, nodes.map((x) => x.data).join(''));
      const shown = component
        ? !(['class', 'style', 'id', 'test'].includes(a.name) || a.name.endsWith('Test') || a.name.startsWith('data-'))
        : TEXT_ATTRS.has(a.name);
      if (!shown || a.value === true) continue;
      if (mixed) {
        if (nodes.length > 1) addRun({ rel: info.rel }, starts, nodes, holeOf);   // one lone {expr} is code, read as such
      } else addLiteral(nodes.map((x) => x.data).join(''));
    }
  };

  const markup = (info) => {
    const { ast, source } = info;
    const starts = lineStarts(source);
    const holeOf = viewHole(info);
    const fragment = (frag) => {
      let run = [];
      const flush = () => { if (run.length) addRun(info, starts, run, holeOf); run = []; };
      for (const n of frag.nodes) {
        if (n.type === 'Text' || n.type === 'ExpressionTag') { run.push(n); continue; }
        if (!NO_DOM.has(n.type)) flush();
        node(n);
      }
      flush();
    };
    const node = (n) => {
      attributes(n, info, starts, holeOf);
      for (const k of FRAGMENT_KEYS) if (n[k]?.type === 'Fragment') fragment(n[k]);
    };
    fragment(ast.fragment);

    // the template's expressions, as TS: `(expr)`, a `{@const}` declaration as it stands
    for (const site of templateSites(ast, source)) {
      const text = source.slice(site.start, site.end);
      walkCode(parseTs(site.name === '@const' ? text : `(${text})`), info);
    }
    if (ast.css) for (const s of cssContentStrings(source.slice(ast.css.content.start, ast.css.content.end))) addLiteral(s);
  };

  for (const rel of all) {
    const info = files.get(rel);
    if (info.css != null) { for (const s of cssContentStrings(info.css)) addLiteral(s); continue; }
    for (const sf of info.chunks) walkCode(sf, rel === FORMAT_FILE ? null : info);
    if (info.ast) markup(info);
  }

  // ---- patterns: drop, count, unique
  const patterns = [];
  const seen = new Set();
  candidates.sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : a.offset - b.offset));
  for (const c of candidates) {
    const holes = c.parts.filter((p) => typeof p !== 'string');
    if (c.parts.length === 1 && holes.length === 1) { dropped.lone++; continue; }
    if (holes.some((h) => h.hole === 'view') && !c.parts.some((p) => typeof p === 'string' && hasWord(p))) { dropped.viewSeparators++; continue; }
    const key = JSON.stringify(c.parts);
    if (seen.has(key)) continue;
    seen.add(key);
    patterns.push({ parts: c.parts, file: c.file, line: c.line });
  }

  const byKey = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  return {
    literals: [...literals].sort(),
    patterns,
    fmtCalls: [...calls.values()].sort((a, b) => byKey(JSON.stringify([a.name, a.args]), JSON.stringify([b.name, b.args]))),
    attrValues: Object.fromEntries([...attrValues].sort(([a], [b]) => byKey(a, b)).map(([k, v]) => [k, [...v].sort()])),
    dropped,
  };
}

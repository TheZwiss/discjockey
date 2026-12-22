// The `derive` rule of the logic checker (issue 39 phase 5, design §9.1): the window computes no fact, decision or
// state. In every in-scope file, an expression that reads a payload value (program.mjs `reads`) may be only one of
// the allowed forms below or a view value (state that stays in the window, `view()` in src/lib/view.ts); anything
// else is a finding `{ rule: 'derive', file, at, kind, line, col, text }`, matched against `derive-allow.json`
// by place (allow.mjs).
//
// How a read is judged: `climb` walks from the read's node to its parents, step by step, with a state:
//   P  an allowed value (the payload value as is, formatted text, a literal)
//   C  a condition (a boolean the payload decides: `r.state === 'a'`, `!r.note`, a payload guard)
//   S  a selection result (`sel === r.id`, `open.has(r.id)`: view state compared with payload)
//   X  disallowed; `kind` says the first step that made it so (KINDS)
// and ends where the value is used: stored, returned, shown (a value position: P and S pass, C does not), tested
// (a condition position: C and S pass, P must be a presence test), or handed to a function that is allowed to
// receive it. Once X, the climb goes on through every expression parent: an expression holding a disallowed one is
// not an allowed form, so the finding sits on the outermost expression (`(a.x + b.y) > 3` is one finding).
// The table of steps is the `switch` in `climb` (rows 1-14, listed in the comment above `climb`; a `// row N` comment
// names the row a case or a boundary implements).
//
// Template reads never climb above their site's `tsNode` (svelte2tsx's scaffolding sits there); script reads never
// above their statement; nothing climbs into a function from its body (a read in a callback ends at the callback's
// own statements). `climb` returns where a climb ended (`end`); `commitsOf` follows values through copies with it.
//
// Carriers (a change to D2's "payload"): a primitive copied out of a payload object has no
// payload type, so a type-only rule would never see `const lim = u.limit; lim - used`, or `compareDays(shown.days_to_load,
// saved)` computing on its parameters. A carrier is a declaration (a variable, parameter, field, property, binding, or a
// function / getter that returns one) that receives a value whose climb ended ok in state P. `commitsOf` reads where a
// climb ended and names what it fed (c1 initializers, c2 assignments, c3 arguments, c4 returns, c5 each / for-of items,
// c6 props and object-literal properties; a `.map` callback's literal also feeds the item type of the list it ends in);
// `deriveRun` repeats the walk with the carriers found so far until a round
// finds none (declarations only ever join, so it ends). Reads of carriers are payload reads for every rule after that.
//
// Implicit flow: a counter or sum built by control flow (`if (x.on) c++`, `n += 5` in a payload-conditioned branch or loop)
// holds no read of its own, so `implicitCounts` looks for it by its shape and reports it as `arith`; a literal assigned in
// such a branch (`label = 'Alpha'`) is form 4's presentation per value and stays allowed.
//
// Derived meanings (`derivedMeaning`): a tone, dim, badge or off chosen from payload outside the meaning position itself (a
// variable, a `$derived`, a model's `{ tone: on ? 'good' : 'none' }`, a function that returns by a payload test) is a
// `meaning` finding where it is used as the prop or set as the property. The `class="… {c ? 'bad' : ''}"` string route is
// left out (`class=` strings carry classes that mean nothing); `class:<meaning>` directives are judged.
//
// Limits (what the rule does not see; the rendered check T5b is the backstop for these): a payload copy stored in a Svelte
// store (`part.set(r.name)`) and computed on after `get(part)` / `$part` (a store's `set` ends a climb, it commits no carrier);
// a callback reached through a function-typed value (`handlers['a'](r.n)` with `(n) => n + 1`: the callee's body is not
// followed, c3 needs the `decl.body` of the resolved signature).
//
// `derive(logic)` → findings; `deriveRun` also says how many rounds ran and how many carriers there are; `deriveRule`
// is the registry entry of logic.mjs (findings, allow file, FAIL lines and the summary).
import { join } from 'node:path';
import ts from 'typescript';
import { ALLOW_FILE, allowLines, matchAllow, readAllow, sectionErrors } from './allow.mjs';
import { FORMAT_FILE, LogicError, PAYLOAD_FILES, oneLine } from './program.mjs';

/** The kinds of finding, in the order the allow file and the reports list them. */
export const KINDS = ['arith', 'compare', 'method', 'lookup', 'string', 'call', 'cast', 'meaning', 'view-misuse'];
/** Attributes and props that carry a meaning (a tone, dimming, a badge): the engine decides them, the window passes them on. */
export const MEANING_PROPS = ['tone', 'dim', 'badge', 'off'];
/** `class:<n>` directives that carry a meaning, the design language's 20 names. */
export const MEANING_CLASSES = ['dim', 'off', 'muted', 'bad', 'ok', 'good', 'warn', 'problem', 'risky', 'better', 'gain', 'loss',
  'missing', 'nofile', 'gone', 'away', 'rejected', 'differs', 'invalid', 'err'];

const K = ts.SyntaxKind;
const P = 'P', C = 'C', S = 'S', X = 'X';
const ASSIGN_VALUE = new Set([K.EqualsToken, K.QuestionQuestionEqualsToken, K.BarBarEqualsToken, K.AmpersandAmpersandEqualsToken]);
const ARITH = new Set([K.MinusToken, K.AsteriskToken, K.SlashToken, K.PercentToken, K.AsteriskAsteriskToken, K.LessThanLessThanToken,
  K.GreaterThanGreaterThanToken, K.GreaterThanGreaterThanGreaterThanToken, K.AmpersandToken, K.BarToken, K.CaretToken,
  K.MinusEqualsToken, K.AsteriskEqualsToken, K.SlashEqualsToken, K.PercentEqualsToken, K.AsteriskAsteriskEqualsToken,
  K.LessThanLessThanEqualsToken, K.GreaterThanGreaterThanEqualsToken, K.GreaterThanGreaterThanGreaterThanEqualsToken,
  K.AmpersandEqualsToken, K.BarEqualsToken, K.CaretEqualsToken]);
const PLUS = new Set([K.PlusToken, K.PlusEqualsToken]);
const EQUALITY = new Set([K.EqualsEqualsToken, K.ExclamationEqualsToken, K.EqualsEqualsEqualsToken, K.ExclamationEqualsEqualsToken]);
const COMPARE = new Set([K.LessThanToken, K.GreaterThanToken, K.LessThanEqualsToken, K.GreaterThanEqualsToken, K.InKeyword, K.InstanceOfKeyword]);
const VIEW_READS = new Set(['has', 'includes', 'get']);
/** Lib methods that put their argument into a collection (row 12 f2'): a list or set built from payload is a filter, an order, a
 * membership the window decides, the `.filter` / `.map` / `.sort` of the design spelled with a loop (`Map.set`'s key is a lookup). */
const COLLECT_METHODS = new Map([
  ['Array', new Set(['push', 'unshift', 'splice'])],
  ...['Set', 'WeakSet'].map((c) => [c, new Set(['add'])]),
  ...['Map', 'WeakMap'].map((c) => [c, new Set(['set'])]),
]);
/** Lib methods whose first argument is a lookup key (row 12 f2), by the interface that declares them. */
const LOOKUP_METHODS = new Map([
  ...['Map', 'WeakMap', 'ReadonlyMap', 'Set', 'WeakSet', 'ReadonlySet'].map((c) => [c, new Set(['get', 'has', 'set', 'delete'])]),
  ...['Array', 'ReadonlyArray', 'String'].map((c) => [c, new Set(['includes', 'indexOf', 'lastIndexOf'])]),
]);

const kindName = (node) => ts.SyntaxKind[node.kind];

// ---------------------------------------------------------------------------------------------------------------
// What the climb asks of types and symbols; one set per loaded program.

const toolsOf = new WeakMap();
function tools(logic) {
  let t = toolsOf.get(logic);
  if (t) return t;
  const { checker, program } = logic;
  const typeAt = (n) => checker.getTypeAtLocation(n);
  const members = (type) => (type.isUnion() ? type.types : [type]);
  const nullish = (type) => (type.flags & (ts.TypeFlags.Null | ts.TypeFlags.Undefined)) !== 0;
  const nonNullish = (type) => members(type).filter((m) => !nullish(m));
  const unalias = (symbol) => (symbol && symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol);
  const rootAbs = (rel) => `${logic.root}/${rel}`;
  const payloadAbs = new Set(PAYLOAD_FILES.map(rootAbs));
  const formatAbs = rootAbs(FORMAT_FILE);
  const inFile = (decl, abs) => decl?.getSourceFile().fileName === abs;
  const isLib = (decl) => !!decl && program.isSourceFileDefaultLibrary(decl.getSourceFile());
  const inProgram = (decl) => !!decl && !!logic.fileOf(decl.getSourceFile());
  const inScopeDecl = (decl) => !!decl && !!logic.fileOf(decl.getSourceFile())?.inScope;

  /** The key of a literal type (`s:a`, `n:-1`, `bool:true`, `null`), by value: fresh and regular literal types are two objects. */
  const literalKey = (type) => {
    const f = type.flags;
    if (f & ts.TypeFlags.StringLiteral) return `s:${type.value}`;
    if (f & ts.TypeFlags.NumberLiteral) return `n:${type.value}`;
    if (f & ts.TypeFlags.BigIntLiteral) return `b:${type.value.negative ? '-' : ''}${type.value.base10Value}`;
    if (f & ts.TypeFlags.BooleanLiteral) return `bool:${type.intrinsicName}`;
    if (f & ts.TypeFlags.Null) return 'null';
    if (f & ts.TypeFlags.Undefined) return 'undefined';
    return null;
  };
  const isBoolean = (type) => (type.flags & ts.TypeFlags.BooleanLike) !== 0 || (type.isUnion() && type.types.every((m) => m.flags & ts.TypeFlags.BooleanLike));
  const isStringLike = (type) => (type.flags & ts.TypeFlags.StringLike) !== 0;
  /** T (truthiness): a presence test. A number's truthiness is a zero test. */
  const presence = (type) => nonNullish(type).every((m) => !(m.flags & (ts.TypeFlags.NumberLike | ts.TypeFlags.BigIntLike)));

  /** fmt's "text": a string, an object whose properties are text, an array of text, or a union of those; null/undefined stripped everywhere. */
  const isText = (type, depth = 0) => {
    const parts = nonNullish(type);
    if (parts.length === 0 || depth > 6) return false;
    return parts.every((m) => {
      if (m.flags & ts.TypeFlags.String) return true;
      if (m.flags & ts.TypeFlags.StringLiteral) return false;
      if (checker.isArrayType(m)) return isText(checker.getTypeArguments(m)[0], depth + 1);
      if (m.flags & ts.TypeFlags.Object) {
        const props = checker.getPropertiesOfType(m);
        return props.length > 0 && props.every((p) => isText(checker.getTypeOfSymbol(p), depth + 1));
      }
      return false;
    });
  };

  // --- reads in a file: "holds no read" (L) needs to know where the file's reads are
  const readSpans = new Map();
  /** The reads a walk of `file` found (carriers included): what "holds no read" is measured against. Set before each walk. */
  const setReads = (file, reads) => readSpans.set(file, reads.map((r) => [r.node.getStart(file.sf), r.node.getEnd()]));
  const holdsRead = (file, e) => {
    const a = e.getStart(file.sf), b = e.getEnd();
    return readSpans.get(file).some(([s, t]) => s >= a && t <= b);
  };
  /** L: an expression with no read whose type is one literal (`'a'`, `-1`, `NOT_IN_PLAYLIST`, `null`, `undefined`). */
  const isL = (file, e) => !holdsRead(file, e) && literalKey(typeAt(e)) !== null;
  /** V: strip parens and `!`; an identifier, property or element access whose base, at any depth, is a view symbol. */
  const isV = (e) => {
    while (ts.isParenthesizedExpression(e) || ts.isNonNullExpression(e)) e = e.expression;
    if (ts.isIdentifier(e)) return logic.isViewSymbol(checker.getSymbolAtLocation(e));
    if (ts.isPropertyAccessExpression(e)) return logic.isViewSymbol(checker.getSymbolAtLocation(e.name)) || isV(e.expression);
    if (ts.isElementAccessExpression(e)) return isV(e.expression);
    return false;
  };

  /** The declaration a call resolves to: its resolved signature's, else the callee symbol's first. */
  const calleeDecl = (call) => {
    const sig = checker.getResolvedSignature(call);
    if (sig?.declaration && !ts.isJSDocSignature(sig.declaration)) return { sig, decl: sig.declaration };
    const e = call.expression;
    const symbol = unalias(checker.getSymbolAtLocation(ts.isPropertyAccessExpression(e) ? e.name : e));
    return { sig, decl: symbol?.declarations?.[0] ?? null };
  };
  const isRune = (e) => (ts.isIdentifier(e) && (e.text === '$state' || e.text === '$derived'))
    || (ts.isPropertyAccessExpression(e) && ts.isIdentifier(e.expression) && e.expression.text === '$state' && e.name.text === 'raw');

  /**
   * What a call does with the argument the climb comes from (row 12): 'rune' | 'view' | 'fmt' | 'bridge' | 'guard'
   * | 'view-read' (`has`/`includes`/`get` on a view receiver) | 'view-write' | 'lookup' | 'collect' (`push`, `add`, `Map.set`'s
   * value on a local collection) | 'store' | 'in-scope' | 'other'.
   */
  const calleeKind = (call, argIndex) => {
    if (isRune(call.expression)) return 'rune';
    if (logic.isViewCall(call)) return 'view';
    const { sig, decl } = calleeDecl(call);
    if (decl && inFile(decl, formatAbs) && sig && isText(checker.getReturnTypeOfSignature(sig))) return 'fmt';
    if (logic.bridgeMethod(call) !== null) return 'bridge';
    if (decl && payloadAbs.has(decl.getSourceFile().fileName) && sig && checker.getTypePredicateOfSignature(sig)) return 'guard';
    const callee = call.expression;
    if (ts.isPropertyAccessExpression(callee)) {
      const name = callee.name.text;
      if (isV(callee.expression)) return VIEW_READS.has(name) ? 'view-read' : 'view-write';
      const owner = decl && isLib(decl) ? decl.parent?.name?.text : null;
      if (owner && argIndex === 0 && LOOKUP_METHODS.get(owner)?.has(name)) return 'lookup';
      if (owner && COLLECT_METHODS.get(owner)?.has(name)) return 'collect';
      if ((name === 'set' || name === 'update') && decl?.getSourceFile().fileName.includes('/node_modules/svelte/')) return 'store';
    }
    return inScopeDecl(decl) ? 'in-scope' : 'other';
  };

  t = { typeAt, members, nonNullish, literalKey, isBoolean, isStringLike, presence, isText, setReads, holdsRead, isL, isV, calleeDecl, calleeKind, inProgram, inScopeDecl, checker };
  toolsOf.set(logic, t);
  return t;
}

// ---------------------------------------------------------------------------------------------------------------
// The climb

/** Where a node's parent makes the climb end (row 14, and row 8's `case`): `{ type, mode }`, mode `value` | `condition` | `switch` | `for-in` | `case`; else null. */
function boundaryOf(logic, cur, p) {
  switch (p.kind) {
    case K.VariableDeclaration: case K.PropertyDeclaration: case K.Parameter: case K.BindingElement:
      return p.initializer === cur ? { type: 'initializer', mode: 'value' } : null;
    case K.BinaryExpression:
      return ASSIGN_VALUE.has(p.operatorToken.kind) ? { type: 'assign', mode: 'value' } : null;
    case K.ReturnStatement: case K.YieldExpression: return { type: 'return', mode: 'value' };
    case K.ThrowStatement: return { type: 'throw', mode: 'value' };
    case K.ExpressionStatement: return { type: 'statement', mode: 'value' };
    case K.VoidExpression: return { type: 'void', mode: 'value' };
    case K.DeleteExpression: return { type: 'delete', mode: 'value' };
    case K.ExportAssignment: return { type: 'export', mode: 'value' };
    case K.ArrowFunction: return p.body === cur ? { type: 'return', mode: 'value' } : null;
    case K.ForStatement:
      return p.condition === cur ? { type: 'condition', mode: 'condition' } : { type: 'statement', mode: 'value' };
    case K.ForOfStatement: return { type: 'for-of', mode: 'value' };
    case K.ForInStatement: return { type: 'for-in', mode: 'for-in' };
    case K.IfStatement: case K.WhileStatement: case K.DoStatement: return { type: 'condition', mode: 'condition' };
    case K.SwitchStatement: return { type: 'switch', mode: 'switch' };
    case K.CaseClause: return p.expression === cur ? { type: 'case', mode: 'case' } : null;
    case K.CallExpression:
      return logic.isViewCall(p) && p.arguments[0] === cur ? { type: 'view', mode: 'value' } : null;
    default: return null;
  }
}

/** Parents the climb passes through when the state is X (anything that holds the disallowed expression). */
const X_THROUGH = new Set([K.ParenthesizedExpression, K.NonNullExpression, K.SatisfiesExpression, K.AsExpression, K.TypeAssertionExpression,
  K.AwaitExpression, K.TemplateExpression, K.TaggedTemplateExpression, K.BinaryExpression, K.PrefixUnaryExpression, K.PostfixUnaryExpression,
  K.TypeOfExpression, K.ConditionalExpression, K.PropertyAccessExpression, K.ElementAccessExpression, K.CallExpression, K.NewExpression,
  K.SpreadElement, K.ArrayLiteralExpression, K.ObjectLiteralExpression, K.ComputedPropertyName]);

/*
 * The rows of the climb (design §8.4's forms 1-9 and §9.1's disallowed steps), in the order `climb` implements them:
 *   1 parentheses, non-null `!`, `satisfies`, a cast (to `any`/`unknown`: `cast`)   2 `await`   3 template strings, tagged templates
 *   4 `??`   5 `&&` / `||`   6 `!`   7 `===` / `!==` / `==` / `!=` (literal, null, view selection)   8 `<` `>` `in`
 *   `instanceof` `typeof` and a `case`   9 `+` and arithmetic   10 `?:`   11 `.name` / `[k]` member reads   12 calls and
 *   `new` (what the callee does with the argument)   13 spread, array and object literals   14 boundaries: where a
 *   value is stored, returned, tested or handed on, which end the climb (`boundaryOf`).
 */
/**
 * Judges one read. `file` is the read's file (a Logic `files` entry), `read` an entry of `logic.reads(file)` (with
 * its `site`). Returns `{ ok: true, state, node, end }` (the climb ended on an allowed use: `end` = `{ type, parent,
 * child, index }`, `type` one of 'site', 'initializer', 'assign', 'return', 'statement', 'condition', 'switch', 'for-of',
 * 'for-in', 'void', 'delete', 'throw', 'export', 'view', 'ternary-test', 'bridge', 'view-write', 'store', 'in-scope', 'argument')
 * or `{ ok: false, kind, node }`: `node` is where the disallowed expression ends, `kind` its first disallowed step.
 */
function climb(logic, file, read) {
  const t = tools(logic);
  const { typeAt } = t;
  const site = read.site ?? null;
  const stopAt = site?.tsNode ?? null;
  const siteMode = !site ? null
    : site.position === 'if' || (site.position === 'class' && !MEANING_CLASSES.includes(site.name)) ? 'condition'
      : isMeaningSite(site) ? 'free' : 'value';
  let cur = read.node, state = P, kind = null;
  const carries = [];
  const bad = (k) => { if (state !== X) { state = X; kind = k; } };
  const fail = () => ({ ok: false, kind, node: cur });
  const ok = (end) => ({ ok: true, state, node: cur, end, carries });
  /** The end of a climb in a value or condition position. */
  const finish = (mode, end) => {
    if (state === X) return fail();
    if (mode === 'free') return ok(end);
    if (mode === 'value' && state === C) bad('compare');
    if (mode === 'condition' && state === P && !t.presence(typeAt(cur))) bad('compare');
    return state === X ? fail() : ok(end);
  };
  /** The parent the climb goes on from: a template span is one step with its template, a property is one with its object
   * literal (unless the property itself is the site's expression: svelte2tsx's `{ preview }` shorthand prop). */
  const up = (p) => (p === stopAt ? p : ts.isTemplateSpan(p) || isPropertyContainer(p) ? p.parent : p);
  const noRule = (p) => {
    const at = logic.position(file, cur) ?? { line: read.line, col: read.col };
    return new LogicError(`${file.path}:${at.line}:${at.col} derive: no rule for ${kindName(p)} around ${oneLine(logic.textOf(file, p))}`);
  };

  for (;;) {
    if (cur === stopAt) return finish(siteMode, { type: 'site', parent: cur.parent, child: cur });
    const p = cur.parent;
    if (!p) throw new LogicError(`${file.path}: derive: a climb left the file at ${kindName(cur)}`);

    // row 14: boundaries and condition positions
    const b = boundaryOf(logic, cur, p);
    if (b) {
      const end = { type: b.type, parent: p, child: cur };
      if (b.mode === 'case') { bad('compare'); return fail(); }                       // row 8
      if (b.mode === 'switch') {
        if (state === P && !switchCovers(t, file, p, cur)) bad('compare');
        return state === X ? fail() : ok(end);
      }
      if (b.mode === 'for-in') {
        if (state === P) bad('call');
        return state === X ? fail() : ok(end);
      }
      return finish(b.mode, end);
    }

    // row 11, in a destructuring pattern: `const { [key]: _, ...rest } = table` looks `table` up by the key
    if (p.kind === K.BindingElement && ts.isComputedPropertyName(cur)) { bad('lookup'); return fail(); }

    if (state === X) {
      if (p !== stopAt && isLiteralMember(p, cur)) return fail();                    // row 13: a member is an expression of its own
      if (!X_THROUGH.has(p.kind) && !isPropertyContainer(p) && !ts.isTemplateSpan(p)) throw noRule(p);
      cur = up(p);
      continue;
    }

    switch (p.kind) {
      // row 1
      case K.ParenthesizedExpression: case K.NonNullExpression: case K.SatisfiesExpression:
        cur = p; break;
      case K.AsExpression: case K.TypeAssertionExpression:
        if (p.type.kind === K.AnyKeyword || p.type.kind === K.UnknownKeyword) bad('cast');
        cur = p; break;
      // row 2
      case K.AwaitExpression: cur = p; break;
      // row 3
      case K.TemplateSpan: {
        const te = p.parent;
        if (!(state === P && te.templateSpans.length === 1 && te.head.text === '' && p.literal.text === '')) bad('string');
        cur = te; break;
      }
      case K.TaggedTemplateExpression: bad('call'); cur = p; break;
      case K.BinaryExpression: {
        const op = p.operatorToken.kind, other = p.left === cur ? p.right : p.left;
        if (op === K.CommaToken) {                                                       // row 9: the left value is discarded, the right is the value
          if (p.left === cur) return ok({ type: 'void', parent: p, child: cur });
        } else if (op === K.QuestionQuestionToken) {                                     // row 4
          if (state !== P) bad('compare');
        } else if (op === K.AmpersandAmpersandToken || op === K.BarBarToken) {          // row 5
          if (p.left === cur && state === P && !t.presence(typeAt(cur))) bad('compare');
          else if (state === S && !t.holdsRead(file, other)) state = S;
          else state = t.isBoolean(typeAt(p)) || state === C ? C : P;
        } else if (EQUALITY.has(op)) {                                                   // row 7
          if (state === P && t.isV(cur)) state = S;                                      // a view value (a carrier once a payload copy was put in) is the selection side
          else if (state !== P) bad('compare');
          else if (t.isL(file, other) && ['null', 'undefined'].includes(t.literalKey(typeAt(other)))) state = C;
          else if (t.isL(file, other)) {
            const key = t.literalKey(typeAt(other));
            if (t.nonNullish(typeAt(cur)).some((m) => t.literalKey(m) === key)) state = C; else bad('compare');
          } else if (t.isV(other)) state = S;
          else bad('compare');
        } else if (COMPARE.has(op)) bad('compare');                                      // row 8
        else if (PLUS.has(op)) bad(t.isStringLike(typeAt(p.left)) || t.isStringLike(typeAt(p.right)) ? 'string' : 'arith');   // row 9
        else if (ARITH.has(op)) bad('arith');
        else throw noRule(p);
        cur = p; break;
      }
      case K.PrefixUnaryExpression:
        if (p.operator === K.ExclamationToken) {                                         // row 6
          if (state === P) { if (t.presence(typeAt(cur))) state = C; else bad('compare'); }
        } else bad('arith');                                                             // row 9
        cur = p; break;
      case K.PostfixUnaryExpression: bad('arith'); cur = p; break;
      case K.TypeOfExpression: bad('compare'); cur = p; break;                           // row 8
      case K.ConditionalExpression:                                                      // row 10
        if (p.condition === cur) {
          if (state === P && !t.presence(typeAt(cur))) { bad('compare'); cur = p; break; }
          return ok({ type: 'ternary-test', parent: p, child: cur });
        }
        cur = p; break;
      case K.PropertyAccessExpression: {                                                 // row 11
        // a member of the program's own types passes; a property of a mapped type (`Record<Step, boolean>`) declares nothing and is one
        const member = t.checker.getSymbolAtLocation(p.name);
        if (!member || (member.declarations?.length && !member.declarations.some((d) => t.inProgram(d)))) bad('method');
        cur = p; break;
      }
      case K.ElementAccessExpression:
        if (p.expression === cur) {
          const arg = p.argumentExpression;
          if (ts.isNumericLiteral(arg) || ts.isStringLiteralLike(arg)) { /* a literal index the chain did not take: same state */ }
          else if (t.isV(arg)) { /* the selected item */ } else bad('lookup');
        } else if (t.isV(p.expression)) state = S;                                       // t[cur], t a view value
        else bad('lookup');
        cur = p; break;
      case K.CallExpression: case K.NewExpression: {                                     // row 12
        if (p.expression === cur) { bad('call'); cur = p; break; }
        const index = p.arguments?.indexOf(cur) ?? -1;
        if (index < 0) throw noRule(p);
        const what = t.calleeKind(p, index);
        if (what === 'rune') { cur = p; break; }
        if (state === C) { bad('compare'); cur = p; break; }
        if (what === 'fmt') { state = P; cur = p; break; }
        if (what === 'guard') { state = C; cur = p; break; }
        if (what === 'view-read') { state = S; cur = p; break; }
        if (what === 'lookup') { bad('lookup'); cur = p; break; }
        if (what === 'collect') { bad('method'); cur = p; break; }
        if (what === 'other' || what === 'view') { bad('call'); cur = p; break; }
        return ok({ type: what === 'view-write' || what === 'store' || what === 'bridge' ? what : 'in-scope', parent: p, child: cur, index });
      }
      // row 13
      case K.SpreadElement: cur = p; break;
      case K.ArrayLiteralExpression:
        if (state === C) bad('compare');
        if (state === X && p !== stopAt) return fail();
        cur = p; break;
      case K.PropertyAssignment: case K.ShorthandPropertyAssignment: case K.SpreadAssignment:
        if (state === C) bad('compare');
        else if (state === P && p.kind !== K.SpreadAssignment) carries.push(p);
        if (state === X && p !== stopAt) return fail();
        cur = up(p); break;
      case K.ComputedPropertyName: bad('lookup'); cur = p; break;
      default: throw noRule(p);
    }
  }
}

/**
 * Row 13: the members of an object or array literal (a property's value, a spread, an element) are expressions of their own:
 * a disallowed member is a finding at the member, so the others, and members added later, are counted on their own and no
 * kind of one hides the kind of another (`{ unit: n === 1 ? 'day' : 'days', better: n < saved }` is two findings).
 */
const isLiteralMember = (p, cur) => (p.kind === K.PropertyAssignment && p.initializer === cur)
  || (p.kind === K.SpreadAssignment && p.expression === cur) || ts.isArrayLiteralExpression(p);

/** Property assignments climb to their object literal. */
const isPropertyContainer = (p) => p.kind === K.PropertyAssignment || p.kind === K.ShorthandPropertyAssignment || p.kind === K.SpreadAssignment;

/** `switch (P)` passes when every `case` is a literal that is a member of P's type (row 7's test, once per case). */
function switchCovers(t, file, sw, cur) {
  const members = t.nonNullish(t.typeAt(cur)).map((m) => t.literalKey(m));
  return sw.caseBlock.clauses.every((c) => !ts.isCaseClause(c)
    || (t.isL(file, c.expression) && members.includes(t.literalKey(t.typeAt(c.expression)))));
}

const isMeaningSite = (site) => ((site.position === 'attribute' || site.position === 'prop') && MEANING_PROPS.includes(site.name))
  || (site.position === 'class' && MEANING_CLASSES.includes(site.name));

// ---------------------------------------------------------------------------------------------------------------
// Carriers: what an allowed climb fed (c1-c6, listed at `commitsOf`)

const FUNCTION_LIKE_VALUES = new Set([K.ArrowFunction, K.FunctionExpression]);

/** The declarations a binding declares: `{ decl, name }` per identifier (a variable, parameter, field, or each leaf of a pattern). */
function bindingTargets(decl) {
  const out = [];
  const visit = (owner, name) => {
    if (ts.isIdentifier(name) || ts.isPrivateIdentifier(name)) out.push({ decl: owner, name });
    else if (ts.isObjectBindingPattern(name) || ts.isArrayBindingPattern(name)) {
      for (const e of name.elements) if (ts.isBindingElement(e)) visit(e, e.name);
    }
  };
  if (decl.name) visit(decl, decl.name);
  return out;
}

/**
 * A declaration may carry when it is in an in-scope file and its type is no payload (a payload-typed declaration is read
 * through its type already). A view value may carry too: a payload copy put into view state is still a payload value
 * where it is read (view.ts's header), only a read of the view value as is stays allowed.
 */
function mayCarry(logic, decl, type) {
  return tools(logic).inScopeDecl(decl) && !logic.isPayloadType(type);
}

/**
 * The declared type of the items of the list a callback's literal ends up in: `fn` is an argument of a call whose result is
 * a list of what `fn` returns (`rows.map((r) => ({ … }))`, through `.filter` / `.slice` / `.sort` after it), and the list's
 * place (`return`, a declared variable, an argument) declares its type (`FolderRow[]`). Undefined when it declares none.
 */
function listElementContext(checker, fn, literal) {
  let call = fn.parent;
  while (ts.isParenthesizedExpression(call)) call = call.parent;
  if (!ts.isCallExpression(call) || !call.arguments.includes(fn)) return undefined;
  const itemOf = (c) => {
    const type = checker.getTypeAtLocation(c);
    return checker.isArrayType(type) ? checker.getTypeArguments(type)[0] : undefined;
  };
  const item = itemOf(call);
  if (!item || !checker.isTypeAssignableTo(checker.getTypeAtLocation(literal), item)) return undefined;
  // the same list on: `rows.map(…).filter(…)` is the list the place receives
  for (;;) {
    const access = call.parent;
    const outer = access?.parent;
    if (!ts.isPropertyAccessExpression(access) || access.expression !== call || !ts.isCallExpression(outer) || outer.expression !== access) break;
    const next = itemOf(outer);
    if (!next || !checker.isTypeAssignableTo(item, next) || !checker.isTypeAssignableTo(next, item)) break;
    call = outer;
  }
  const contextual = checker.getContextualType(call);
  if (!contextual) return undefined;
  const list = checker.getNonNullableType(contextual);
  return checker.isArrayType(list) ? checker.getTypeArguments(list)[0] : undefined;
}

/**
 * What a climb that ended ok in state P fed: c1 an initializer (variable, field, parameter default, binding default),
 * c2 `t = E`, c3 an argument of a call to an in-scope function with a body, c4 a function's return, c5 the item of a
 * `for…of` / `{#each}`, c6 an object-literal property `k: E` whose contextual type declares `k` in an in-scope file
 * (and a component prop, svelte2tsx's `"k":E`). Pushes declaration nodes onto `fed.values` / `fed.functions`.
 */
function commitsOf(logic, file, read, result, fed) {
  const t = tools(logic);
  const { checker } = t;
  const { end } = result;
  const valueOfType = result.node;
  /** An object literal whose carried members are all payload objects (`menu = { row, x: e.clientX }`) holds no copy: `row` is
   * read through its payload type, and the holder must not become a carrier, or the members beside it (a pointer position)
   * would read as payload (R1a-6). A member that is a copy (`{ row, n: r.count }`) keeps the whole holder a carrier: an
   * object passed on whole cannot be followed property by property (a different type declares its properties). */
  const holdsNoCopy = result.carries.length > 0 && result.carries.every((a) => logic.isPayloadType(t.typeAt(ts.isShorthandPropertyAssignment(a) ? a.name : a.initializer)));
  const feedBinding = (decl) => {
    for (const target of bindingTargets(decl)) {
      if (!holdsNoCopy && mayCarry(logic, target.decl, checker.getTypeAtLocation(target.name))) fed.values.push(target.decl);
    }
  };
  const feedProperty = (assignment, contextual = undefined) => {
    const literal = assignment.parent;
    const name = ts.isIdentifier(assignment.name) || ts.isStringLiteralLike(assignment.name) ? assignment.name.text : null;
    if (name === null || !ts.isObjectLiteralExpression(literal)) return;
    // `props: { … }` is typed `$$ComponentProps | undefined`: the child's own props type, so it is the very declaration its `$props()` binding reads
    contextual ??= checker.getContextualType(literal);
    const property = contextual && checker.getNonNullableType(contextual).getProperty(name);
    if (!property) return;
    const propertyType = checker.getTypeOfSymbol(property);
    for (const root of checker.getRootSymbols(property)) {
      for (const d of root.declarations ?? []) if (mayCarry(logic, d, propertyType)) fed.values.push(d);
    }
  };
  for (const assignment of result.carries) feedProperty(assignment);
  switch (end.type) {
    case 'initializer':                                                                // c1
      if (ts.isVariableDeclaration(end.parent) || ts.isPropertyDeclaration(end.parent) || ts.isParameter(end.parent) || ts.isBindingElement(end.parent)) feedBinding(end.parent);
      break;
    case 'assign': {                                                                    // c2
      const b = end.parent;
      if (!ts.isBinaryExpression(b) || b.right !== end.child) break;
      let target = b.left;
      while (ts.isParenthesizedExpression(target) || ts.isNonNullExpression(target)) target = target.expression;
      const symbol = ts.isIdentifier(target) ? checker.getSymbolAtLocation(target)
        : ts.isPropertyAccessExpression(target) ? checker.getSymbolAtLocation(target.name) : undefined;
      if (!symbol) break;
      const type = checker.getTypeAtLocation(target);
      if (holdsNoCopy) break;
      for (const root of checker.getRootSymbols(symbol)) {
        for (const d of root.declarations ?? []) if (mayCarry(logic, d, type)) fed.values.push(d);
      }
      break;
    }
    case 'in-scope': {                                                                  // c3
      const { decl } = t.calleeDecl(end.parent);
      if (!decl || !ts.isFunctionLike(decl) || !decl.body) break;
      const params = decl.parameters;
      const param = end.index < params.length ? params[end.index] : params.at(-1)?.dotDotDotToken ? params.at(-1) : null;
      if (param) feedBinding(param);
      break;
    }
    case 'return': {                                                                    // c4
      const fn = ts.isArrowFunction(end.parent) ? end.parent : ts.findAncestor(end.parent, ts.isFunctionLike);
      if (!fn || !t.inScopeDecl(fn) || logic.isPayloadType(t.typeAt(valueOfType))) break;
      fed.functions.push(fn);
      // c6 through a callback: the literal a `.map` callback returns is typed as its own anonymous shape, so the property it
      // feeds is the literal's; the declared element type the list is then returned as (`FolderRow[]`) is the one read later
      for (const assignment of result.carries) {
        if (stripped(end.child) === assignment.parent) feedProperty(assignment, listElementContext(checker, fn, assignment.parent));
      }
      if (FUNCTION_LIKE_VALUES.has(fn.kind)) {
        let holder = fn.parent;
        while (ts.isParenthesizedExpression(holder)) holder = holder.parent;
        if ((ts.isVariableDeclaration(holder) || ts.isPropertyDeclaration(holder) || ts.isPropertyAssignment(holder)) && holder.initializer) fed.functions.push(holder);
      }
      break;
    }
    case 'for-of':                                                                      // c5
      if (end.parent.expression === end.child) feedForOf(end.parent, feedBinding);
      break;
    case 'site': {
      const site = read.site;
      const tsNode = end.child;
      if (site?.position === 'each' && ts.isForOfStatement(tsNode.parent?.parent) && tsNode.parent.parent.expression === tsNode.parent) {
        feedForOf(tsNode.parent.parent, feedBinding);                                    // c5: svelte2tsx's `for (let x of __sveltets_2_ensureArray(E))`
      } else if (site?.position === 'prop') {                                            // c6: `"k":E` in `props: { … }`
        const holder = ts.isShorthandPropertyAssignment(tsNode) ? tsNode : tsNode.parent;
        if (holder && (ts.isPropertyAssignment(holder) || ts.isShorthandPropertyAssignment(holder))) feedProperty(holder);
      }
      break;
    }
    default: break;
  }
}

function feedForOf(statement, feedBinding) {
  if (ts.isVariableDeclarationList(statement.initializer)) for (const d of statement.initializer.declarations) feedBinding(d);
}

const patternsOf = new WeakMap();
/** Per file, once: the object-pattern bindings (`let { left } = $props()`) and the `$derived.by(f)` declarations. */
function patternsInFile(logic, file) {
  let found = patternsOf.get(file);
  if (found) return found;
  found = { elements: [], derivedBy: [] };
  const visit = (n) => {
    if (ts.isBindingElement(n) && ts.isObjectBindingPattern(n.parent) && !n.dotDotDotToken) found.elements.push(n);
    if ((ts.isVariableDeclaration(n) || ts.isPropertyDeclaration(n)) && n.initializer && ts.isCallExpression(n.initializer)) {
      const c = n.initializer.expression;
      if (ts.isPropertyAccessExpression(c) && ts.isIdentifier(c.expression) && c.expression.text === '$derived' && c.name.text === 'by' && n.initializer.arguments[0]) {
        found.derivedBy.push({ decl: n, fn: n.initializer.arguments[0] });
      }
    }
    ts.forEachChild(n, visit);
  };
  for (const st of logic.scriptRoots(file)) visit(st);
  patternsOf.set(file, found);
  return found;
}

/**
 * The two carrier sources that are no climb: c6's other side (a binding element whose property is a carrier property
 * becomes a carrier: the child's `let { left }: { left: number } = $props()`) and c1's `$derived.by(f)` with `f` a
 * carrier function. Once per round, after all climbs, so a parent's prop reaches its child in the same round.
 */
function feedFromPatterns(logic, files, sets) {
  const { checker } = tools(logic);
  const decls = (symbol, set) => {
    if (!symbol || set.size === 0) return false;
    if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return checker.getRootSymbols(symbol).some((root) => root.declarations?.some((d) => set.has(d)));
  };
  const feed = (decl) => {
    for (const target of bindingTargets(decl)) {
      if (mayCarry(logic, target.decl, checker.getTypeAtLocation(target.name))) sets.values.add(target.decl);
    }
  };
  for (const file of files) {
    const { elements, derivedBy } = patternsInFile(logic, file);
    for (const e of elements) {
      const key = e.propertyName ?? e.name;
      if (!ts.isIdentifier(key) && !ts.isStringLiteralLike(key)) continue;
      if (decls(checker.getTypeAtLocation(e.parent).getProperty(key.text), sets.values)) feed(e);
    }
    for (const { decl, fn } of derivedBy) {
      const symbol = ts.isIdentifier(fn) ? checker.getSymbolAtLocation(fn) : ts.isPropertyAccessExpression(fn) ? checker.getSymbolAtLocation(fn.name) : undefined;
      if (sets.functions.has(fn) || decls(symbol, sets.functions)) feed(decl);
    }
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Findings

/** Parens and non-`any` casts stripped: the expression a meaning position really holds. */
function stripped(e) {
  for (;;) {
    if (ts.isParenthesizedExpression(e) || ts.isSatisfiesExpression(e)) e = e.expression;
    else if ((ts.isAsExpression(e) || ts.isTypeAssertionExpression(e)) && e.type.kind !== K.AnyKeyword && e.type.kind !== K.UnknownKeyword) e = e.expression;
    else return e;
  }
}

/** Meaning positions pass a value on as is: the whole expression is a read, `<read> ?? L`, L or V. */
function isPlainMeaning(t, file, site, siteReads) {
  const e = stripped(site.tsNode);
  const isRead = (n) => siteReads.some((r) => r.node === n);
  if (isRead(e)) return true;
  if (ts.isBinaryExpression(e) && e.operatorToken.kind === K.QuestionQuestionToken && isRead(stripped(e.left))) {
    return t.isL(file, e.right) || t.isV(e.right);
  }
  return t.isL(file, e) || t.isV(e);
}

/**
 * One walk of a file with the carriers known so far (null: none). Returns its candidates, `{ node, kind, line, col }`
 * (line/col: the read's, for a node starting in generated code), and what its allowed climbs fed: `{ values, functions }`,
 * arrays of declaration nodes (`commitsOf`).
 */
function candidatesOf(logic, file, carriers) {
  const t = tools(logic);
  const out = [];
  const fed = { values: [], functions: [] };
  const bySite = new Map();
  const reads = carriers ? logic.collectReads(file, carriers) : logic.reads(file);
  t.setReads(file, reads);
  for (const read of reads) {
    // a payload function being called (a guard like `isA(r)`) is not a value: the call is judged by its arguments
    const p = read.node.parent;
    if (p && (ts.isCallExpression(p) || ts.isNewExpression(p)) && p.expression === read.node && t.typeAt(read.node).getCallSignatures().length > 0) continue;
    const r = climb(logic, file, read);
    if (!r.ok) out.push({ node: r.node, kind: r.kind, line: read.line, col: read.col });
    else if (carriers && r.state === P) commitsOf(logic, file, read, r, fed);
    if (read.site) {
      if (!bySite.has(read.site)) bySite.set(read.site, []);
      bySite.get(read.site).push(read);
    }
  }
  for (const [site, siteReads] of bySite) {
    if (isMeaningSite(site) && !isPlainMeaning(t, file, site, siteReads)) {
      out.push({ node: site.tsNode, kind: 'meaning', line: siteReads[0].line, col: siteReads[0].col });
    }
  }
  implicitCounts(t, logic, file, out);
  // view(): only `$state(view(…))` / `$state.raw(view(…))` declarations with a literal reason make view values
  // (every file is walked: `view` may be imported under another name, which only the symbol tells)
  const roots = new Map(logic.viewRoots(file).map((v) => [v.call, v]));
  const seen = new Set();
  const visit = (n) => {
    if (logic.isViewCall(n) && !seen.has(n)) {
      seen.add(n);
      const root = roots.get(n);
      if (!root || root.reason === null) out.push({ node: n, kind: 'view-misuse', line: 0, col: 0 });
    }
    ts.forEachChild(n, visit);
  };
  for (const st of logic.scriptRoots(file)) visit(st);
  for (const e of logic.templateExpressions(file)) visit(e.tsNode);
  return { candidates: out, fed };
}

/** `++`, `--` and the arithmetic compound assignments (`+=`, `-=` …; `??=` and the logical ones set a value, they count nothing). */
const COUNTING = new Set([K.PlusEqualsToken, K.MinusEqualsToken, K.AsteriskEqualsToken, K.SlashEqualsToken, K.PercentEqualsToken,
  K.AsteriskAsteriskEqualsToken, K.LessThanLessThanEqualsToken, K.GreaterThanGreaterThanEqualsToken,
  K.GreaterThanGreaterThanGreaterThanEqualsToken, K.AmpersandEqualsToken, K.BarEqualsToken, K.CaretEqualsToken]);

/**
 * Implicit flow (§9.1 b, a count the person reads): `c++` / `n += 2` of a variable or field declared outside the control
 * statement, inside the body of a `for…of`, `for`, `while` or `do` or a branch of an `if` / `switch` whose condition (or
 * list) holds a payload or carrier read. The count is then a function of the payload though no read stands in it, so
 * neither `p.rows.filter(…).length` nor `c += x.n` (which holds a read) is the only spelling. A plain assignment of a
 * literal in such a branch (`label = 'Alpha'`) stays allowed, as the presentation per value of form 4, and so does a view
 * value (a selection or a page counter that stays in the window).
 */
function implicitCounts(t, logic, file, out) {
  const { checker } = t;
  const controlOf = (n) => {
    for (let c = n, a = n.parent; a && !ts.isFunctionLike(a); c = a, a = a.parent) {
      const test = ts.isIfStatement(a) && (c === a.thenStatement || c === a.elseStatement) ? a.expression
        : (ts.isWhileStatement(a) || ts.isDoStatement(a) || ts.isForOfStatement(a) || ts.isForInStatement(a)) && c === a.statement ? a.expression
          : ts.isForStatement(a) && c === a.statement ? a.condition
            : ts.isCaseBlock(a) ? a.parent.expression : null;
      if (test && t.holdsRead(file, test)) return ts.isCaseBlock(a) ? a.parent : a;
    }
    return null;
  };
  const visit = (n) => {
    let target = null;
    if ((ts.isPrefixUnaryExpression(n) || ts.isPostfixUnaryExpression(n)) && (n.operator === K.PlusPlusToken || n.operator === K.MinusMinusToken)) target = n.operand;
    else if (ts.isBinaryExpression(n) && COUNTING.has(n.operatorToken.kind)) target = n.left;
    if (target) {
      while (ts.isParenthesizedExpression(target) || ts.isNonNullExpression(target)) target = target.expression;
      const control = controlOf(n);
      const symbol = ts.isIdentifier(target) ? checker.getSymbolAtLocation(target) : ts.isPropertyAccessExpression(target) ? checker.getSymbolAtLocation(target.name) : undefined;
      const decl = symbol?.valueDeclaration;
      const declaredInside = !!control && !!decl && decl.getSourceFile() === file.sf && decl.pos >= control.pos && decl.end <= control.end;
      if (control && !declaredInside && !logic.isViewSymbol(symbol) && !t.isV(target)) out.push({ node: n, kind: 'arith', line: 0, col: 0 });
    }
    ts.forEachChild(n, visit);
  };
  for (const st of logic.scriptRoots(file)) visit(st);
}

/**
 * R1a-1: a tone, dim, badge or off a model or a template chooses from payload without the choice standing in the meaning
 * position itself: `const t = r.state === 'a' ? 'good' : 'bad'` then `tone={t}`, `tone={toneOf(r)}` with a function that
 * returns by a payload test, `{ tone: on ? 'good' : 'none' }` in a model. The choice is a "derived" value: a conditional whose
 * test holds a payload read, a variable / field / `$derived` initialised with one, or a call of an in-scope function that
 * returns one (or returns inside a branch or `case` of a payload test). A derived value in a meaning position (a template
 * `tone` / `dim` / `badge` / `off` prop or a meaning `class:`, or a script property, variable or field of that name) is a
 * `meaning` finding at that expression. A value passed on as is (a prop, a parameter, `r.tone`) is not derived. The
 * `class="… {c ? 'bad' : ''}"` string route is left out: `class=` strings carry classes that mean nothing.
 */
function derivedMeaning(logic, file) {
  const t = tools(logic);
  const out = [];
  const memo = new Map();
  const tainted = new Map();
  /** A test "holds payload": it holds a read, or names a variable initialised by an expression that does (`const on = f(c.x)`
   * is a finding of its own, so its value is no carrier, yet `on ? 'good' : 'none'` still chooses by the payload). */
  const readsIn = (node) => {
    const f = logic.fileOf(node.getSourceFile());
    if (!f || !f.inScope) return false;
    if (t.holdsRead(f, node)) return true;
    if (tainted.has(node)) return tainted.get(node);
    tainted.set(node, false);
    let found = false;
    const visit = (n) => {
      if (found || ts.isFunctionLike(n)) return;
      if (ts.isIdentifier(n)) {
        const decl = t.checker.getSymbolAtLocation(n)?.valueDeclaration;
        if (decl && ts.isVariableDeclaration(decl) && decl.initializer && t.inScopeDecl(decl) && readsIn(decl.initializer)) found = true;
      }
      ts.forEachChild(n, visit);
    };
    visit(node);
    tainted.set(node, found);
    return found;
  };
  /** A `return` in `fn`'s own body (not a nested function's), with whether a payload test guards it. */
  const returnsOf = (fn) => {
    const found = [];
    const visit = (n, guarded) => {
      if (ts.isFunctionLike(n) && n !== fn) return;
      if (ts.isReturnStatement(n) && n.expression) found.push({ expression: n.expression, guarded });
      if (ts.isIfStatement(n)) {
        const g = guarded || readsIn(n.expression);
        visit(n.thenStatement, g);
        if (n.elseStatement) visit(n.elseStatement, g);
        return;
      }
      if (ts.isSwitchStatement(n)) {
        const g = guarded || readsIn(n.expression);
        for (const c of n.caseBlock.clauses) for (const st of c.statements) visit(st, g);
        return;
      }
      ts.forEachChild(n, (c) => visit(c, guarded));
    };
    if (fn.body && ts.isBlock(fn.body)) visit(fn.body, false);
    else if (fn.body) found.push({ expression: fn.body, guarded: false });
    return found;
  };
  const derivedFn = (fn) => {
    if (memo.has(fn)) return memo.get(fn);
    memo.set(fn, false);                                                  // a function that calls itself is no choice by itself
    const result = returnsOf(fn).some((r) => (r.guarded && !readAsIs(r.expression)) || isDerived(r.expression));
    memo.set(fn, result);
    return result;
  };
  /** Whether `e` (stripped) is a payload read as is, a literal or a view value: the allowed forms of a returned value. */
  const readAsIs = (e) => {
    e = stripped(e);
    return !!logic.fileOf(e.getSourceFile()) && (ts.isIdentifier(e) || ts.isPropertyAccessExpression(e)) && t.holdsRead(logic.fileOf(e.getSourceFile()), e)
      && !ts.isConditionalExpression(e);
  };
  const isDerived = (e) => {
    e = stripped(e);
    if (ts.isConditionalExpression(e)) return readsIn(e.condition);
    if (ts.isCallExpression(e)) {
      const c = e.expression;
      if (ts.isIdentifier(c) && c.text === '$derived') return e.arguments[0] ? isDerived(e.arguments[0]) : false;
      if (ts.isPropertyAccessExpression(c) && ts.isIdentifier(c.expression) && c.expression.text === '$derived' && c.name.text === 'by') {
        const f = e.arguments[0];
        return !!f && ts.isFunctionLike(f) && derivedFn(f);
      }
      const { decl } = t.calleeDecl(e);
      return !!decl && ts.isFunctionLike(decl) && !!decl.body && t.inScopeDecl(decl) && derivedFn(decl);
    }
    if (ts.isIdentifier(e) || ts.isPropertyAccessExpression(e)) {
      const symbol = t.checker.getSymbolAtLocation(ts.isPropertyAccessExpression(e) ? e.name : e);
      const decl = symbol?.valueDeclaration;
      if (!decl || !t.inScopeDecl(decl) || !(ts.isVariableDeclaration(decl) || ts.isPropertyDeclaration(decl)) || !decl.initializer) return false;
      if (memo.has(decl)) return memo.get(decl);
      memo.set(decl, false);
      const result = isDerived(decl.initializer);
      memo.set(decl, result);
      return result;
    }
    return false;
  };
  const meaningName = (name) => !!name && (ts.isIdentifier(name) || ts.isStringLiteralLike(name)) && MEANING_PROPS.includes(name.text);
  for (const e of logic.templateExpressions(file)) {
    if (isMeaningSite(e) && isDerived(e.tsNode)) out.push({ node: e.tsNode, kind: 'meaning', line: e.line, col: e.col });
  }
  const visit = (n) => {
    const initializer = (ts.isPropertyAssignment(n) || ts.isVariableDeclaration(n) || ts.isPropertyDeclaration(n)) && meaningName(n.name) ? n.initializer : null;
    if (initializer && isDerived(initializer)) out.push({ node: stripped(initializer), kind: 'meaning', line: 0, col: 0 });
    ts.forEachChild(n, visit);
  };
  for (const st of logic.scriptRoots(file)) visit(st);
  return out;
}

const PRECEDENCE = (kind) => (kind === 'view-misuse' ? 0 : kind === 'meaning' ? 2 : 1);

/**
 * Equal nodes become one finding (kind: view-misuse, then the first disallowed step of the earliest read, then
 * meaning); a candidate inside another's node is dropped. Each result: `{ node, kind, line, col, start, end }`.
 */
function mergeCandidates(logic, file, candidates) {
  const byNode = new Map();
  for (const c of candidates) {
    if (!byNode.has(c.node)) byNode.set(c.node, []);
    byNode.get(c.node).push(c);
  }
  const merged = [];
  for (const [node, list] of byNode) {
    const best = list.reduce((a, c) => (PRECEDENCE(c.kind) - PRECEDENCE(a.kind) || c.line - a.line || c.col - a.col) < 0 ? c : a);
    const at = logic.position(file, node);
    merged.push({ node, kind: best.kind, line: at?.line ?? best.line, col: at?.col ?? best.col, start: node.getStart(file.sf), end: node.getEnd() });
  }
  merged.sort((a, b) => a.start - b.start || b.end - a.end);
  const kept = [];
  let reach = -1;
  for (const c of merged) {
    if (c.end <= reach) continue;
    kept.push(c);
    reach = c.end;
  }
  return kept;
}

/** The findings of one walked file. */
function findingsOf(logic, file, candidates) {
  return mergeCandidates(logic, file, candidates).map((c) => ({
    rule: 'derive',
    file: file.path,
    at: logic.atOf(file, c.node),
    kind: c.kind,
    line: c.line,
    col: c.col,
    text: oneLine(logic.textOf(file, c.node)),
  }));
}

const KIND_ORDER = new Map(KINDS.map((k, i) => [k, i]));
const byPlace = (a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || a.line - b.line || a.col - b.col || KIND_ORDER.get(a.kind) - KIND_ORDER.get(b.kind);

const MAX_ROUNDS = 30;

/**
 * Runs the rule over every in-scope file (or reports `file` alone: carriers always come from the whole program).
 * With `carriers` (the default) the walk repeats, each round with the carriers the rounds before found, until a round
 * finds none; that round's findings are the result. `carriers: false` is the single type-only round.
 * `declarations` holds the carrier sets themselves (declaration nodes), for tests and reports; `carriers` counts them.
 * @returns {{ findings: object[], rounds: number, carriers: { values: number, functions: number }, declarations: { values: Set<ts.Declaration>, functions: Set<ts.Declaration> } }}
 */
export function deriveRun(logic, { file = null, carriers: follow = true } = {}) {
  const sets = { values: new Set(), functions: new Set() };
  // a file out of scope has no findings: nothing to walk for it
  if (file !== null && !logic.file(file)?.inScope) return { findings: [], rounds: 0, carriers: { values: 0, functions: 0 }, declarations: sets };
  const scoped = logic.files.filter((f) => f.inScope);
  const walked = new Map();
  let rounds = 0;
  for (;;) {
    if (++rounds > MAX_ROUNDS) throw new LogicError(`derive: carriers did not settle in ${MAX_ROUNDS} rounds (a bug of the checker)`);
    for (const f of scoped) walked.set(f, candidatesOf(logic, f, follow ? sets : null));
    if (!follow) break;
    const size = sets.values.size + sets.functions.size;
    for (const w of walked.values()) {
      for (const d of w.fed.values) sets.values.add(d);
      for (const d of w.fed.functions) sets.functions.add(d);
    }
    feedFromPatterns(logic, scoped, sets);
    if (sets.values.size + sets.functions.size === size) break;
  }
  for (const f of scoped) walked.get(f).candidates.push(...derivedMeaning(logic, f));
  const findings = [];
  for (const f of scoped) if (file === null || f.path === file) findings.push(...findingsOf(logic, f, walked.get(f).candidates));
  return { findings: findings.sort(byPlace), rounds, carriers: { values: sets.values.size, functions: sets.functions.size }, declarations: sets };
}

/** @returns {object[]} the findings, sorted by file, line, column, kind */
export function derive(logic, options) {
  return deriveRun(logic, options).findings;
}

// ---------------------------------------------------------------------------------------------------------------
// The registry entry

/**
 * `derive` as logic.mjs runs it: the findings matched against the allow file, the FAIL lines and the summary.
 * @returns {{ failing: number, lines: string[], json: object }}
 */
export function deriveRule(logic, { file = null, allowPath = join(logic.root, ALLOW_FILE) } = {}) {
  const run = deriveRun(logic, { file });
  const allow = readAllow(allowPath, logic.viewReasons);
  const errors = sectionErrors(allow.errors, 'derive');
  const entries = file ? allow.entries.derive.filter((e) => e.file === file) : allow.entries.derive;
  // a section with errors matches nothing: all its findings would bury them
  const match = errors.length ? { allowed: [], failing: [], stale: [], wrongCount: [] } : matchAllow(run.findings, entries);
  const lines = [
    ...match.failing.map((f) => `FAIL derive ${f.file}:${f.line}:${f.col} ${f.at} ${f.kind}: ${f.text}`),
    ...allowLines(match, errors),
  ];
  const failing = lines.length;
  const places = new Set(run.findings.map((f) => `${f.file}\0${f.at}`)).size;
  const count = (pick) => match.allowed.filter(pick).reduce((n, a) => n + a.found, 0);
  const summary = {
    findings: run.findings.length,
    places,
    allowed: count(() => true),
    debt: count((a) => a.entry.reason === 'debt'),
    view: count((a) => a.entry.reason !== 'debt'),
    failing,
    missingAllow: allow.missing,
  };
  lines.push(`derive: ${summary.findings} findings in ${summary.places} places · ${summary.allowed} allowed (${summary.debt} debt, ${summary.view} view)`
    + ` · ${summary.failing} failing${allow.missing ? ` · no ${ALLOW_FILE}` : ''}`);
  return {
    failing,
    lines,
    json: {
      findings: run.findings,
      summary,
      allow: { errors, failing: match.failing, stale: match.stale, wrongCount: match.wrongCount },
      carriers: { ...run.carriers, rounds: run.rounds },
    },
  };
}

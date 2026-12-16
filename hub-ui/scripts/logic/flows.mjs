// The `flows` rule of the logic checker (issue 39 phase 5, design §8.4 item 2, R42): one user action calls at most
// one bridge write, because a window action built from several calls has no single command. Every function of the
// in-scope code is counted for the most bridge writes along one path through it; a function over one write is a
// finding `{ rule: 'flows', file, at, kind: 'writes', line, col, text, writes, methods }`, matched against the `flows`
// section of `derive-allow.json` by place and exact `writes` (allow.mjs).
//
// What is counted. A write is a call `logic.bridgeMethod(call)` names (`api.save(…)`) whose method is in
// `WRITE_METHODS` (src/lib/bridge/contract.ts, read from the checked program: it is what tests/test_hub_catalog.py
// pins to the catalogue). `api` may only be called: any other use of it hides the method from the count (`LogicError`).
// A unit is every function-like node (function, arrow, method, constructor, accessor) of an in-scope file; each is
// counted, reached or not. Handlers (`HANDLER_KINDS`: template `on*` sites and `bind:` setters, and the function
// argument of `REGISTRATIONS`' calls) are the entry points of user and window actions; the summary counts them, and
// a registered callback adds nothing to the function that registers it (it is counted alone).
//
// The count of a unit (path rules). Counts are whole numbers or `many` (Infinity: it absorbs). A statement is
// `{ through, exit, leave }`: the most writes on paths that go on to the next statement, on paths that leave the
// function (`return`, `throw`) and on paths that `break` out of the innermost loop or `switch`; each may be `none`
// (null: no path of that sort). A sequence adds `through` along the way and keeps the best `exit` and `leave`, so a
// write before a `return` and a write after the `if` are two paths, not one sequence. Branches (`if`, `switch`, `?:`)
// take the larger branch after their condition; `a && b`, `a ?? b`, `?.()` add both sides; a loop whose body writes on
// a path that goes round again is `many` (a write only on paths that leave the function or the loop, by `return` or
// an unlabelled `break`, happens once; a labelled `break` counts as going round again, and `do … while (false)` runs
// its body once); a `try` block is followed by its `catch` (which can run after any part of it) and its `finally`
// (which runs on every path, even one that left by `return` or `throw`). Every other expression adds its sub-expressions,
// left to right. A function literal adds nothing where it sits (called later, if at all), except as a direct
// argument of a call: there it adds its count, `many` for the callback of an array method, and nothing for a
// registered callback. A reference passed as an argument that resolves to a unit counts like a literal.
//
// The reach. A call adds the count of the unit its callee resolves to (`resolveExpr`: functions, methods, class
// fields and variables holding functions, an alias, a shorthand property, and a member of the object literal a typed
// store was built from), through any number of files and any depth. A callee declared under src/ with no body to find
// (a parameter, a prop, an interface member) is `unresolved`: it counts 0 and is listed; one declared outside src/
// (the DOM, svelte, the libs) is external; a callee no symbol names (`t[k]()`, `f()()`, `(a || b)()`) is listed the same
// way. Recursion: the units are the nodes of a call graph whose strongly connected
// parts are counted callees first; a cycle is `many` when any member writes, whatever is counted first. A unit over
// one write that sits in an in-scope file is a finding of its own and counts 1 for the units that use it, so one
// sequence is one finding.
//
// A write outside any function (a script's or a module's top level, a template expression that is no handler) belongs
// to no action and has no count: `flowsRule` fails each one (`outside`), and the allow file cannot excuse it.
import { join } from 'node:path';
import ts from 'typescript';
import { ALLOW_FILE, allowLines, matchAllow, readAllow, sectionErrors } from './allow.mjs';
import { BRIDGE_CLIENT, LogicError, oneLine } from './program.mjs';

/** The contract file that holds `WRITE_METHODS`, root-relative. */
export const CONTRACT_FILE = 'src/lib/bridge/contract.ts';
/** The kinds of handler, in the order the summary lists them. */
export const HANDLER_KINDS = ['template', 'effect', 'listener', 'timer', 'event', 'store'];
/** Methods that run their callback once per item: a callback that writes makes the call `many`. */
export const ARRAY_METHODS = ['map', 'flatMap', 'forEach', 'filter', 'find', 'findIndex', 'findLast', 'findLastIndex', 'some', 'every',
  'reduce', 'reduceRight', 'sort', 'toSorted'];
/**
 * The calls whose function argument is a handler (§4.2), as data. A call is matched by `call` (the callee's name, `a.b`
 * of identifiers; a leading `window.` or `globalThis.` is dropped), `method` (a property access of that name, whatever
 * the receiver), `construct` (`new X(…)`) or `declared` (the callee is that function of that root-relative file, so a
 * rename or a lookalike elsewhere does not match). `arg` is the index of the function argument, else every argument.
 */
export const REGISTRATIONS = [
  { kind: 'effect', call: ['$effect', '$effect.pre', '$effect.root', 'onMount', 'onDestroy'] },
  { kind: 'listener', call: ['addEventListener'], method: ['addEventListener'], construct: ['MutationObserver', 'ResizeObserver', 'IntersectionObserver'] },
  { kind: 'timer', call: ['setTimeout', 'setInterval', 'requestAnimationFrame', 'queueMicrotask'] },
  { kind: 'event', declared: [['src/lib/bridge/events.ts', 'onEvent'], ['src/lib/bridge/client.ts', 'onNoLibrary'], ['src/lib/router.ts', 'onRouteChange']] },
  { kind: 'store', method: ['subscribe'] },
  { kind: 'store', call: ['writable', 'readable'], arg: 1 },
];

// ---------------------------------------------------------------------------------------------------------------
// WRITE_METHODS

/**
 * The string literals of `export const <name> = [ … ]` (`as const` / `satisfies` / parentheses unwrapped) in the source
 * file `sf`, which is `where` in messages. Used for `WRITE_METHODS` here and for `WINDOW_ONLY_METHODS` in reads.mjs.
 */
export function stringListFrom(sf, name, where = CONTRACT_FILE) {
  let init = null;
  for (const st of sf.statements) {
    if (!ts.isVariableStatement(st)) continue;
    for (const d of st.declarationList.declarations) if (ts.isIdentifier(d.name) && d.name.text === name) init = d.initializer ?? null;
  }
  if (!init) throw new LogicError(`${where}: no ${name} declaration`);
  let e = init;
  while (ts.isParenthesizedExpression(e) || ts.isAsExpression(e) || ts.isSatisfiesExpression(e)) e = e.expression;
  if (!ts.isArrayLiteralExpression(e)) throw new LogicError(`${where}: ${name} is not an array literal`);
  return e.elements.map((el) => {
    if (!ts.isStringLiteralLike(el)) throw new LogicError(`${where}: ${name} holds something but string literals`);
    return el.text;
  });
}

/** The string literals of `export const WRITE_METHODS = [ … ]`. */
export const writeMethodsFrom = (sf, where = CONTRACT_FILE) => stringListFrom(sf, 'WRITE_METHODS', where);

/** The write methods of the checked program, in contract order. */
export function writeMethodsOf(logic) {
  const file = logic.file(CONTRACT_FILE);
  if (!file) throw new LogicError(`${CONTRACT_FILE} is not in the program (it holds WRITE_METHODS)`);
  return writeMethodsFrom(file.sf);
}

// ---------------------------------------------------------------------------------------------------------------
// Counts: whole numbers, `many` (Infinity), and `none` (null) for "no path of that sort"

const NONE = null;
const MANY = Infinity;
const add = (a, b) => (a === NONE || b === NONE ? NONE : a + b);
const max = (a, b) => (a === NONE ? b : b === NONE ? a : Math.max(a, b));
const shown = (n) => (n === MANY ? 'many' : n);
const seq = (parts) => {
  let through = 0, exit = NONE, leave = NONE;
  for (const p of parts) {
    exit = max(exit, add(through, p.exit));
    leave = max(leave, add(through, p.leave));
    through = add(through, p.through);
  }
  return { through, exit, leave };
};
const plain = (n) => ({ through: n, exit: NONE, leave: NONE });
/** What stops running where a `break` leaves: the paths that leave a loop or `switch` go on after it. */
const afterBreak = (p) => ({ through: max(p.through, p.leave), exit: p.exit, leave: NONE });
/** A loop: a body that writes on a path that goes round again runs the write again and again. */
const loopOf = (body) => (body.through !== NONE && body.through >= 1
  ? { through: MANY, exit: MANY, leave: NONE }
  : { through: max(0, body.leave), exit: body.exit, leave: NONE });

// ---------------------------------------------------------------------------------------------------------------
// Syntax helpers

const isFnLike = (n) => ts.isFunctionDeclaration(n) || ts.isFunctionExpression(n) || ts.isArrowFunction(n) || ts.isMethodDeclaration(n)
  || ts.isConstructorDeclaration(n) || ts.isGetAccessorDeclaration(n) || ts.isSetAccessorDeclaration(n);
const strip = (e) => {
  while (e && (ts.isParenthesizedExpression(e) || ts.isNonNullExpression(e) || ts.isAsExpression(e) || ts.isSatisfiesExpression(e) || ts.isTypeAssertionExpression(e))) e = e.expression;
  return e;
};
/** `a.b.c` of identifiers (a leading `window.` / `globalThis.` dropped), else null. */
function dotted(e) {
  e = strip(e);
  if (ts.isIdentifier(e)) return e.text;
  if (ts.isPropertyAccessExpression(e) && ts.isIdentifier(e.name)) {
    const o = dotted(e.expression);
    return o === null ? null : `${o}.${e.name.text}`.replace(/^(window|globalThis)\./, '');
  }
  return null;
}
/** A callee no symbol names: `t[k]()`, `f()()`, `(a ? b : c)()`, `(await load())()`, `(a || b)()`. It cannot be followed, so the call is listed as unresolved. */
const isDynamicCallee = (e) => {
  const c = strip(e);
  return ts.isElementAccessExpression(c) || ts.isCallExpression(c) || ts.isConditionalExpression(c) || ts.isAwaitExpression(c) || ts.isBinaryExpression(c);
};
const methodNameOf = (call) => {
  const callee = strip(call.expression);
  return ts.isPropertyAccessExpression(callee) ? callee.name.text : null;
};

// ---------------------------------------------------------------------------------------------------------------
// The run

/**
 * Counts every unit of the in-scope files and returns the findings.
 * @param {ReturnType<typeof import('./program.mjs').loadProgram>} logic
 * @param {{ file?: string | null, writeMethods?: string[] }} [options] `file`: report that file alone (counts come from the whole program)
 * @returns {{ findings: object[], units: object[], handlers: Record<string, number>, unresolved: object[], outside: object[] }}
 */
export function flowsRun(logic, { file = null, writeMethods = writeMethodsOf(logic) } = {}) {
  const { checker } = logic;
  const writeSet = new Set(writeMethods);
  checkApiUses(logic);

  // --- units and the resolution of a call to them (cached per node)
  const unitsByNode = new Map();
  const unitOf = (node) => {
    let u = unitsByNode.get(node);
    if (!u) {
      const f = logic.fileOf(node.getSourceFile());
      unitsByNode.set(node, u = { node, file: f, inScope: f.inScope, depth: null });
    }
    return u;
  };
  const inSrc = (decl) => !!logic.fileOf(decl.getSourceFile());
  /** The declarations of a symbol: an alias followed, a transient clone (a property read through an instance) resolved to its roots. */
  const declsOf = (symbol) => {
    if (!symbol) return [];
    if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return checker.getRootSymbols(symbol).flatMap((s) => s.declarations ?? []);
  };
  const symbolOfExpr = (e) => (ts.isIdentifier(e) ? checker.getSymbolAtLocation(e) : ts.isPropertyAccessExpression(e) ? checker.getSymbolAtLocation(e.name) : undefined);

  /** Adds the function nodes `decl` stands for to `found`: a function, method or constructor with a body; what a variable, field or property holds. */
  const fromDecl = (decl, found, seen) => {
    if (seen.has(decl)) return;
    seen.add(decl);
    if (ts.isFunctionDeclaration(decl) || ts.isMethodDeclaration(decl) || ts.isConstructorDeclaration(decl)) {
      if (decl.body) found.add(decl);
    } else if (ts.isShorthandPropertyAssignment(decl)) {
      for (const d of declsOf(checker.getShorthandAssignmentValueSymbol(decl))) fromDecl(d, found, seen);
    } else if ((ts.isVariableDeclaration(decl) || ts.isPropertyDeclaration(decl) || ts.isPropertyAssignment(decl)) && decl.initializer) {
      fromValue(decl.initializer, found, seen);
    }
  };
  const fromValue = (expr, found, seen) => {
    const e = strip(expr);
    if (isFnLike(e)) { if (e.body) found.add(e); return; }
    if (ts.isIdentifier(e) || ts.isPropertyAccessExpression(e)) for (const d of declsOf(symbolOfExpr(e))) fromDecl(d, found, seen);
  };
  /** `X.m` where `m` is only a type member and `X` a variable holding an object literal: that literal's member (a typed store). */
  const fromTypeMember = (e, found, seen) => {
    const x = strip(e.expression);
    if (!ts.isIdentifier(x) && !ts.isPropertyAccessExpression(x)) return;
    for (const d of declsOf(symbolOfExpr(x))) {
      const lit = ts.isVariableDeclaration(d) && d.initializer ? strip(d.initializer) : null;
      if (!lit || !ts.isObjectLiteralExpression(lit)) continue;
      for (const p of lit.properties) if (p.name && ts.isIdentifier(p.name) && p.name.text === e.name.text) fromDecl(p, found, seen);
    }
  };
  const resolveCache = new Map();
  /** The units an expression (a function literal, an identifier or a property access) stands for; `declared`: its symbol is declared under src/. */
  const resolveExpr = (expr) => {
    const e = strip(expr);
    let r = resolveCache.get(e);
    if (r) return r;
    r = { units: [], declared: false };
    resolveCache.set(e, r);
    const found = new Set(), seen = new Set();
    if (isFnLike(e)) {
      if (e.body) found.add(e);
      r.declared = true;
    } else if (ts.isIdentifier(e) || ts.isPropertyAccessExpression(e)) {
      const decls = declsOf(symbolOfExpr(e));
      r.declared = decls.some(inSrc);
      for (const d of decls) fromDecl(d, found, seen);
      if (!found.size && ts.isPropertyAccessExpression(e)) fromTypeMember(e, found, seen);
    }
    r.units = [...found].map(unitOf);
    return r;
  };
  /** `new C(…)`: C's constructor, if it has one. */
  const resolveNew = (node) => {
    let r = resolveCache.get(node);
    if (r) return r;
    r = { units: [], declared: false };
    resolveCache.set(node, r);
    const e = strip(node.expression);
    for (const d of declsOf(ts.isIdentifier(e) || ts.isPropertyAccessExpression(e) ? symbolOfExpr(e) : undefined)) {
      if (!ts.isClassDeclaration(d)) continue;
      r.declared = true;
      for (const m of d.members) if (ts.isConstructorDeclaration(m) && m.body) r.units.push(unitOf(m));
    }
    return r;
  };
  const resolveCall = (call) => (ts.isNewExpression(call) ? resolveNew(call) : resolveExpr(call.expression));
  /** The units a value stands for: a function literal, or a reference that resolves to one. */
  const fnValueUnits = (arg) => {
    const e = strip(arg);
    return isFnLike(e) || ts.isIdentifier(e) || ts.isPropertyAccessExpression(e) ? resolveExpr(e).units : [];
  };

  // --- registrations
  const registrationCache = new Map();
  const declaredAs = (call, list) => declsOf(symbolOfExpr(strip(call.expression))).some((d) => ts.isFunctionDeclaration(d)
    && list.some(([path, name]) => d.name?.text === name && d.getSourceFile().fileName === `${logic.root}/${path}`));
  /** `{ kind, args }` when the call registers a callback (its function arguments), else null. */
  const registrationOf = (call) => {
    if (registrationCache.has(call)) return registrationCache.get(call);
    const isNew = ts.isNewExpression(call);
    const name = dotted(call.expression);
    const method = isNew ? null : methodNameOf(call);
    let found = null;
    for (const r of REGISTRATIONS) {
      const hit = isNew ? !!r.construct?.includes(name)
        : !!r.call?.includes(name) || (method !== null && !!r.method?.includes(method)) || (!!r.declared && declaredAs(call, r.declared));
      if (hit) {
        const args = [...(call.arguments ?? [])];
        found = { kind: r.kind, args: r.arg === undefined ? args : args.slice(r.arg, r.arg + 1) };
        break;
      }
    }
    registrationCache.set(call, found);
    return found;
  };
  const isFunctionValue = (arg) => {
    const e = strip(arg);
    return isFnLike(e) || checker.getTypeAtLocation(e).getCallSignatures().length > 0;
  };

  // --- counting. `ctx`: { value(unit) → what a dependency adds, own: write methods called here, first: the first node
  // that counted, unresolved(call) | null }. Function bodies are never entered: a nested function is a unit of its own.
  const expr = (n, ctx) => {
    if (!n || ts.isTypeNode(n) || isFnLike(n) || ts.isClassLike(n)) return 0;
    if (ts.isConditionalExpression(n)) return add(expr(n.condition, ctx), max(expr(n.whenTrue, ctx), expr(n.whenFalse, ctx)));
    if (ts.isCallExpression(n) || ts.isNewExpression(n)) return callCount(n, ctx);
    let sum = 0;
    ts.forEachChild(n, (c) => { sum += expr(c, ctx); });
    return sum;
  };

  /** What the arguments add: their expressions, plus a function value passed down (literal or reference) by the call's rule. */
  const argsCount = (call, reg, resolved, ctx) => {
    const external = resolved !== null && !resolved.declared;
    const name = methodNameOf(call);
    const mode = (i) => (reg ? 'register'
      : external && name !== null && ARRAY_METHODS.includes(name) ? 'many'
        : external && dotted(call.expression) === 'Array.from' && i === 1 ? 'many'
          : external && name === 'then' ? 'max' : 'sum');
    let total = 0, best = 0;
    (call.arguments ?? []).forEach((arg, i) => {
      total += expr(arg, ctx);
      const how = mode(i);
      if (how === 'register') return;
      const units = fnValueUnits(arg);
      if (!units.length) return;
      const v = units.reduce((m, u) => Math.max(m, ctx.value(u)), 0);
      if (how === 'many') total += v >= 1 ? MANY : 0;
      else if (how === 'max') best = Math.max(best, v);
      else total += v;
    });
    return total + best;
  };

  const callCount = (call, ctx) => {
    const isNew = ts.isNewExpression(call);
    const method = isNew ? null : logic.bridgeMethod(call);
    const reg = registrationOf(call);
    const resolved = method === null && !reg ? resolveCall(call) : null;
    let n = expr(call.expression, ctx);
    if (method !== null && writeSet.has(method)) {
      n += 1;
      ctx.own.add(method);
      ctx.first ??= call;
    }
    n += argsCount(call, reg, resolved, ctx);
    if (resolved?.units.length) {
      n += resolved.units.reduce((m, u) => Math.max(m, ctx.value(u)), 0);
      ctx.first ??= call;
    } else if (resolved && !isNew && (resolved.declared || isDynamicCallee(call.expression))) ctx.unresolved?.(call);
    return n;
  };

  const stmt = (n, ctx) => {
    if (ts.isBlock(n)) return seq(n.statements.map((s) => stmt(s, ctx)));
    if (ts.isReturnStatement(n) || ts.isThrowStatement(n)) return { through: NONE, exit: expr(n.expression, ctx), leave: NONE };
    if (ts.isBreakStatement(n) && !n.label) return { through: NONE, exit: NONE, leave: 0 };
    if (ts.isBreakStatement(n) || ts.isContinueStatement(n) || ts.isEmptyStatement(n)) return plain(0);
    if (ts.isLabeledStatement(n)) return stmt(n.statement, ctx);
    if (ts.isIfStatement(n)) {
      const c = expr(n.expression, ctx), a = stmt(n.thenStatement, ctx), b = n.elseStatement ? stmt(n.elseStatement, ctx) : plain(0);
      return { through: add(c, max(a.through, b.through)), exit: add(c, max(a.exit, b.exit)), leave: add(c, max(a.leave, b.leave)) };
    }
    if (ts.isSwitchStatement(n)) {
      const clauses = n.caseBlock.clauses;
      let next = null;
      const starts = [];
      for (let i = clauses.length - 1; i >= 0; i--) {
        const c = clauses[i];
        let p = seq([plain(ts.isCaseClause(c) ? expr(c.expression, ctx) : 0), ...c.statements.map((s) => stmt(s, ctx))]);
        if (next) p = seq([p, next]);   // a clause that does not stop (no `break` on the path) runs into the next one
        starts.push(next = p);
      }
      if (!clauses.some(ts.isDefaultClause)) starts.push(plain(0));
      const best = starts.map(afterBreak).reduce((m, p) => ({ through: max(m.through, p.through), exit: max(m.exit, p.exit), leave: NONE }), { through: NONE, exit: NONE, leave: NONE });
      return seq([plain(expr(n.expression, ctx)), best]);
    }
    if (ts.isForStatement(n)) {
      const body = seq([plain(expr(n.condition, ctx)), plain(expr(n.incrementor, ctx)), stmt(n.statement, ctx)]);
      return seq([plain(expr(n.initializer, ctx)), loopOf(body)]);
    }
    if (ts.isForOfStatement(n) || ts.isForInStatement(n)) return seq([plain(expr(n.expression, ctx)), loopOf(stmt(n.statement, ctx))]);
    if (ts.isWhileStatement(n) || ts.isDoStatement(n)) {
      const body = seq([plain(expr(n.expression, ctx)), stmt(n.statement, ctx)]);
      return ts.isDoStatement(n) && n.expression.kind === ts.SyntaxKind.FalseKeyword ? afterBreak(body) : loopOf(body);
    }
    if (ts.isTryStatement(n)) {
      const t = stmt(n.tryBlock, ctx);
      const c = n.catchClause ? stmt(n.catchClause.block, ctx) : null, f = n.finallyBlock ? stmt(n.finallyBlock, ctx) : plain(0);
      const done = max(max(t.through, t.exit), t.leave);   // the most the try block wrote when it threw
      // the catch runs after any part of the try block; without one, a throw leaves the function (`t.exit`)
      const u = c ? { through: max(t.through, add(done, c.through)), exit: max(t.exit, add(done, c.exit)), leave: max(t.leave, add(done, c.leave)) } : t;
      const any = max(max(u.through, u.exit), u.leave);
      // the finally runs on every path; its own `return` replaces the way out
      return {
        through: add(u.through, f.through),
        exit: max(add(u.exit, f.through), add(any, f.exit)),
        leave: max(add(u.leave, f.through), add(any, f.leave)),
      };
    }
    return plain(expr(n, ctx));   // an expression statement, a declaration, an import…
  };

  /** One unit counted with `value` for what each dependency adds. */
  const analyse = (unit, value, unresolved = null) => {
    const ctx = { own: new Set(), first: null, value, unresolved };
    const body = unit.node.body;
    const p = ts.isBlock(body) ? stmt(body, ctx) : plain(expr(body, ctx));
    const c = max(p.through, p.exit);
    return { count: c === NONE ? 0 : c, own: ctx.own, first: ctx.first };
  };

  // --- what the in-scope files hold: units, handlers, writes outside any unit
  const inUnits = [], handlerList = [], outside = [];
  const unresolvedSites = new Map();
  const addHandler = (f, kind, count = 1) => { for (let i = 0; i < count; i++) handlerList.push({ file: f.path, kind }); };
  for (const f of logic.files) {
    if (!f.inScope) continue;
    const exprs = f.kind === 'svelte' ? logic.templateExpressions(f) : [];
    for (const e of exprs) {
      const v = strip(e.tsNode);
      if (e.position === 'handler' || (e.position === 'other' && e.name?.startsWith('bind:') && isFnLike(v) && v.parameters.length >= 1)) addHandler(f, 'template');
    }
    const roots = f.kind === 'ts' ? [f.sf] : [...logic.scriptRoots(f), ...exprs.map((e) => e.tsNode)];
    const visit = (n, depth) => {
      const fn = isFnLike(n);
      if (fn && n.body) {
        const u = unitOf(n);
        u.depth = depth;
        inUnits.push(u);
      }
      if (ts.isCallExpression(n) || ts.isNewExpression(n)) {
        const reg = registrationOf(n);
        if (reg) addHandler(f, reg.kind, reg.args.filter(isFunctionValue).length);
        const m = ts.isCallExpression(n) ? logic.bridgeMethod(n) : null;
        if (depth === 0 && m !== null && writeSet.has(m)) {
          const at = logic.position(f, n);
          outside.push({ file: f.path, line: at?.line ?? null, col: at?.col ?? null, method: m });
        }
      }
      ts.forEachChild(n, (c) => visit(c, fn ? depth + 1 : depth));
    };
    for (const r of roots) visit(r, 0);
  }

  // --- pass 1: the call graph (what each unit's count reads), from the in-scope units outward
  const info = new Map();
  const queue = [...inUnits];
  for (let i = 0; i < queue.length; i++) {
    const u = queue[i];
    if (info.has(u)) continue;
    const deps = new Set();
    const unresolved = u.inScope ? (call) => {
      if (!unresolvedSites.has(call)) {
        const at = logic.position(u.file, call);
        unresolvedSites.set(call, { file: u.file.path, at: logic.atOf(u.file, call), line: at?.line ?? null, col: at?.col ?? null, text: oneLine(logic.textOf(u.file, call)) });
      }
    } : null;
    const r = analyse(u, (d) => { deps.add(d); return 0; }, unresolved);
    info.set(u, { deps, own: r.own, first: r.first });
    for (const d of deps) if (!info.has(d)) queue.push(d);
  }

  // --- pass 2: Tarjan's strongly connected parts, callees first, each counted with its dependencies known
  const parts = stronglyConnected(info);
  const counts = new Map(), reach = new Map();
  /** What a user of `u` adds: a unit over one write in an in-scope file is a finding of its own and counts 1. */
  const reported = (u) => { const c = counts.get(u); return c > 1 && u.inScope ? 1 : c; };
  for (const part of parts) {
    const members = new Set(part);
    const cyclic = part.length > 1 || info.get(part[0]).deps.has(part[0]);
    const own = part.map((u) => analyse(u, (d) => (members.has(d) ? 0 : reported(d))).count);
    if (!cyclic) counts.set(part[0], own[0]);
    else {
      const writes = own.some((c) => c > 0);   // every member reaches the write and can reach it again
      for (const u of part) counts.set(u, writes ? MANY : 0);
    }
    const methods = new Set();
    for (const u of part) {
      for (const m of info.get(u).own) methods.add(m);
      for (const d of info.get(u).deps) if (!members.has(d)) for (const m of reach.get(d)) methods.add(m);
    }
    for (const u of part) reach.set(u, methods);
  }

  // --- the result
  const place = (u) => {
    const a = logic.position(u.file, u.node) ?? (info.get(u).first && logic.position(u.file, info.get(u).first));
    return { line: a?.line ?? null, col: a?.col ?? null };
  };
  const byPlace = (a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || (a.line ?? 0) - (b.line ?? 0) || (a.col ?? 0) - (b.col ?? 0);
  const mine = (f) => file === null || f.file === file;
  const units = [], findings = [];
  for (const u of inUnits) {
    if (!mine({ file: u.file.path })) continue;
    const at = logic.atOf(u.file, u.node);
    const { line, col } = place(u);
    const writes = shown(counts.get(u));
    const methods = writeMethods.filter((m) => reach.get(u).has(m));
    units.push({ file: u.file.path, at, line, col, depth: u.depth, writes, methods });
    if (counts.get(u) > 1) findings.push({ rule: 'flows', file: u.file.path, at, kind: 'writes', line, col, text: oneLine(logic.textOf(u.file, u.node)), writes, methods });
  }
  const handlers = Object.fromEntries(HANDLER_KINDS.map((k) => [k, handlerList.filter((h) => h.kind === k && mine(h)).length]));
  return {
    findings: findings.sort(byPlace),
    units: units.sort(byPlace),
    handlers,
    unresolved: [...unresolvedSites.values()].filter(mine).sort(byPlace),
    outside: outside.filter(mine).sort(byPlace),
  };
}

/** Tarjan's strongly connected components of `info` (unit → { deps }), callees first. */
function stronglyConnected(info) {
  const index = new Map(), low = new Map(), stack = [], onStack = new Set(), out = [];
  let next = 0;
  const connect = (v) => {
    index.set(v, next);
    low.set(v, next++);
    stack.push(v);
    onStack.add(v);
    for (const w of info.get(v).deps) {
      if (!index.has(w)) {
        connect(w);
        low.set(v, Math.min(low.get(v), low.get(w)));
      } else if (onStack.has(w)) low.set(v, Math.min(low.get(v), index.get(w)));
    }
    if (low.get(v) !== index.get(v)) return;
    const part = [];
    let w;
    do { w = stack.pop(); onStack.delete(w); part.push(w); } while (w !== v);
    out.push(part);
  };
  for (const v of info.keys()) if (!index.has(v)) connect(v);
  return out;
}

/** `api` may only be called (`api.m(…)`), named in a type (`typeof api.m`) or imported; any other use hides the method. */
function checkApiUses(logic) {
  const clientFile = `${logic.root}/${BRIDGE_CLIENT}`;
  const { checker } = logic;
  const isApi = (id) => {
    let symbol = ts.isShorthandPropertyAssignment(id.parent) ? checker.getShorthandAssignmentValueSymbol(id.parent) : checker.getSymbolAtLocation(id);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return !!symbol?.declarations?.some((d) => ts.isVariableDeclaration(d) && ts.isIdentifier(d.name) && d.name.text === 'api' && d.getSourceFile().fileName === clientFile);
  };
  const allowed = (id) => {
    const p = id.parent;
    if (ts.isImportSpecifier(p)) return true;
    if (ts.isPropertyAccessExpression(p) && p.expression === id) return ts.isCallExpression(p.parent) && p.parent.expression === p;
    let q = p;
    while (ts.isQualifiedName(q)) q = q.parent;
    return ts.isTypeQueryNode(q);
  };
  for (const f of logic.files) {
    if (f.path.startsWith('src/lib/bridge/') || f.path.endsWith('.test.ts')) continue;
    const roots = f.kind === 'ts' ? [f.sf] : [...logic.scriptRoots(f), ...logic.templateExpressions(f).map((e) => e.tsNode)];
    const names = new Set(['api']);
    for (const r of roots) if (ts.isImportDeclaration(r) && r.importClause?.namedBindings && ts.isNamedImports(r.importClause.namedBindings)) {
      for (const s of r.importClause.namedBindings.elements) if ((s.propertyName ?? s.name).text === 'api') names.add(s.name.text);
    }
    const visit = (n) => {
      if (ts.isIdentifier(n) && names.has(n.text) && !allowed(n) && isApi(n)) {
        throw new LogicError(`api used as a value at ${f.path}:${logic.position(f, n)?.line ?? '?'}: the flows check cannot see which method it calls`);
      }
      ts.forEachChild(n, visit);
    };
    for (const r of f.kind === 'ts' ? f.sf.statements : roots) visit(r);
  }
}

/** The findings of `flowsRun`. */
export function flows(logic, options) {
  return flowsRun(logic, options).findings;
}

// ---------------------------------------------------------------------------------------------------------------
// The registry entry

/** What a group of findings at one place adds up to: the sum of their writes, `many` absorbing. */
const measureWrites = (group) => (group.some((f) => f.writes === 'many') ? 'many' : group.reduce((n, f) => n + f.writes, 0));

/**
 * `flows` as logic.mjs runs it: the findings matched against the `flows` section of the allow file, the FAIL lines and
 * the summary.
 * @returns {{ failing: number, lines: string[], json: object }}
 */
export function flowsRule(logic, { file = null, allowPath = join(logic.root, ALLOW_FILE) } = {}) {
  const run = flowsRun(logic, { file });
  const allow = readAllow(allowPath, logic.viewReasons);
  const errors = sectionErrors(allow.errors, 'flows');
  const entries = file ? allow.entries.flows.filter((e) => e.file === file) : allow.entries.flows;
  // a section with errors matches nothing: all its findings would bury them
  const match = errors.length ? { allowed: [], failing: [], stale: [], wrongCount: [] } : matchAllow(run.findings, entries, measureWrites);
  const lines = [
    ...match.failing.map((f) => `FAIL flows ${f.file}:${f.line}:${f.col} ${f.at} ${f.writes} writes: ${f.methods.join(', ')}`),
    // a write that runs when a file loads belongs to no action and has no count to allow: the allow file cannot excuse it
    ...run.outside.map((o) => `FAIL flows ${o.file}:${o.line}:${o.col} ${o.method} a write outside any function: put it in a handler or an effect`),
    ...allowLines(match, errors, 'writes'),
  ];
  const failing = lines.length;
  const allowedPlaces = new Set(match.allowed.map((a) => `${a.entry.file}\0${a.entry.at}`));
  const groups = new Map();
  for (const f of run.findings) {
    const key = `${f.file}\0${f.at}`;
    groups.set(key, [...(groups.get(key) ?? []), f]);
  }
  const places = [...groups.values()].map((g) => ({ file: g[0].file, at: g[0].at, writes: measureWrites(g) }))
    .sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
  const summary = {
    handlers: HANDLER_KINDS.reduce((n, k) => n + run.handlers[k], 0),
    functions: run.units.length,
    findings: run.findings.length,
    allowed: run.findings.filter((f) => allowedPlaces.has(`${f.file}\0${f.at}`)).length,
    failing,
    missingAllow: allow.missing,
  };
  lines.push(`flows: ${summary.handlers} handlers · ${summary.functions} functions · ${summary.findings} over one write · ${summary.allowed} allowed`
    + ` · ${summary.failing} failing${allow.missing ? ` · no ${ALLOW_FILE}` : ''}`);
  return {
    failing,
    lines,
    json: {
      findings: run.findings,
      places,
      summary,
      handlers: run.handlers,
      allow: { errors, failing: match.failing, stale: match.stale, wrongCount: match.wrongCount },
      unresolved: run.unresolved,
      outside: run.outside,
    },
  };
}

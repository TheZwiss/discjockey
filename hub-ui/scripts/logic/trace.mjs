// The rendered-strings check (issue 39 phase 5, group F; rule `rendered` of group G runs it per shot). Every string a
// shot shows must trace to one of three things: a fixed literal of the source (`fixedText`'s `literals`), an atom of
// the payload the page was given (a scalar of the fake's recorded answers and events, in the scope of its row), or a
// markup pattern (`fixedText`'s `patterns`) whose holes are such atoms. What traces to none of them is a computed
// string: wording or a number the window made up, which the redesign rules forbid (the engine writes words).
//
//     trace(input) → Problem[]
//       input   { texts: { text, item, where, from?, whole? }[], attrs: { name, value, item, where }[],
//                 lists: { where, items, sortView }[], pool: unknown[], fixed: <fixedText's result>,
//                 fmtAtoms: <fmtAtoms' result> }       (extra keys, `main` of a text, are ignored)
//       Problem { kind: 'string' | 'attr' | 'list', where, detail } + `name`, `value` on an attr, `items` on a list
//     fmtAtoms(fmtCalls, pool, fmt) → { text, inputs }[]
//       what the window's own formatting functions (src/lib/format.ts, `fmt` = that module, imported in the page so
//       dates use the shot's clock and zone) print for the pool's scalars: `plural(3, 'track')` → "3 tracks".
//
// Scope. The pool is the recorded answers and events (a gallery shot adds what the gallery built with the fake's
// builders, rules.mjs `poolInPage`): each entry is a root. Inside a row (a `data-item` X) a string
// may be a scalar of the objects that carry the id X (an id-like field: `id`, `key`, a name ending in `_id`, `track`
// when it is a string or number) at any depth, or a page-level scalar: one with no ancestor that is an array element
// and an object with an id-like field (a root's own `key` does not make its summary, chips or title non-page). A row
// X that no object has sees the page-level scalars only. Outside any row the whole pool is in scope.
//
// What passes. A text passes when it is a fixed literal, an atom in scope (a scalar, or an fmt atom whose inputs are
// all in scope), or matches a pattern over its WHOLE text: literal parts match with each whitespace run as `\s*`, a
// `value` hole takes '' (Svelte prints null as nothing), any fixed literal or an atom in scope, a `view` hole takes
// anything; every split is tried. A text with no letter or digit (separators) is skipped; numbers are kept, a
// computed "3" is what this check exists for. A text with a `whole` (a block cut one string into elements, e.g. a path
// at its slashes) also passes when that whole string does, judged the same way. A tooltip (`from: 'title'`) also
// passes when it repeats a list of parts the payload holds, all of them in their order joined by " · " as the window
// draws them, alone or after a heading that is a literal or an atom: the page header's tooltip says what a narrow
// header drops (design §5a). Nothing else joins a list: the same words as visible text still fail. An attribute
// (`data-tone`, `data-dim`, `data-badge`) passes when its value is a scalar of its scope (rules.mjs runs attr-site.mjs
// first: an attribute a static site wrote never reaches this check, and it judges only what the site pass left to the
// payload). A list passes when some payload array holds every shown id in the shown order (skipped: fewer than two
// rows, or a list whose own sort the user picks, `sortView`).
//
// Known limits (the plan's design, not bugs): a small number may pass by coincidence, since outside a row every
// scalar of the pool is in scope and inside one the page-level scalars are ("3 tracks" counted from an array passes
// when any page-level 3 exists); a pattern with only separators between value holes (`{a} {b}`) accepts any two
// atoms or literals joined that way; the view-hole rule goes by name (see fixed-text.mjs); an attribute passes on the
// word, not the field: a tone the window chose passes when the item's payload holds that word (the tone words are
// also the payload's `quality`/`state` words; a dim, `true`/`false`, nearly always); the item match is by the id's
// value alone, across kinds: an id shared by two kinds (track 1, playlist 1) scopes both objects, and a foreign key
// makes the referring object part of the item's scope (a list's order passes on any array holding its ids in order).
//
// Both functions are injected into the page alone (`page.evaluate`, `new Function('return ' + f.toString())`): each
// is one self-contained function with every helper inside its body, no import, no module-level name. The pool
// walkers are therefore written twice; keep their idea of an id and of a scalar the same.

export function trace(input) {
  const { texts = [], attrs = [], lists = [], pool = [], fixed, fmtAtoms: atoms = [] } = input;
  const norm = (s) => String(s).replace(/\s+/g, ' ').trim();
  const isScalar = (v) => typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean';
  const isId = (k, v) => (k === 'id' || k === 'key' || k === 'track' || k.endsWith('_id')) && (typeof v === 'string' || typeof v === 'number');

  // ---- the pool: every scalar, the page-level ones, the objects by id, the arrays
  const all = new Set();
  const page = new Set();
  const byId = new Map();
  const arrays = [];
  const walk = (v, nonPage, fromArray) => {
    if (Array.isArray(v)) {
      arrays.push(v);
      for (const e of v) walk(e, nonPage, true);
    } else if (v !== null && typeof v === 'object') {
      const entries = Object.entries(v);
      let hasId = false;
      for (const [k, x] of entries) {
        if (!isId(k, x)) continue;
        hasId = true;
        const id = String(x);
        if (!byId.has(id)) byId.set(id, []);
        if (!byId.get(id).includes(v)) byId.get(id).push(v);
      }
      const inner = nonPage || (fromArray && hasId);
      for (const [, x] of entries) walk(x, inner, false);
    } else if (isScalar(v)) {
      all.add(String(v));
      if (!nonPage) page.add(String(v));
    }
  };
  for (const root of pool) walk(root, false, false);
  const deep = (v, into) => {
    if (v !== null && typeof v === 'object') for (const x of Object.values(v)) deep(x, into);
    else if (isScalar(v)) into.add(String(v));
  };

  // ---- scopes: raw scalars, and their normalised copy for texts
  const scopes = new Map();
  const scopeOf = (item) => {
    const key = item === null || item === undefined ? null : String(item);
    if (scopes.has(key)) return scopes.get(key);
    let raw = all;
    if (key !== null) {
      raw = new Set(page);
      for (const o of byId.get(key) ?? []) deep(o, raw);
    }
    const scope = { raw, norm: new Set([...raw].map(norm)) };
    scopes.set(key, scope);
    return scope;
  };

  // ---- what a text may be
  const literals = new Set((fixed?.literals ?? []).map(norm));
  const atomsByText = new Map();
  for (const a of atoms) {
    if (!atomsByText.has(a.text)) atomsByText.set(a.text, []);
    atomsByText.get(a.text).push(a.inputs);
  }
  const isAtom = (s, scope) => scope.norm.has(s) || (atomsByText.get(s) ?? []).some((inputs) => inputs.every((i) => scope.raw.has(i)));
  const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const patterns = (fixed?.patterns ?? []).map((p) => ({
    parts: p.parts,
    need: p.parts.filter((x) => typeof x === 'string').map((x) => x.trim()).filter(Boolean),
    res: p.parts.map((x) => (typeof x === 'string' ? new RegExp(x.split(/\s+/).map(escape).join('\\s*'), 'y') : null)),
  }));
  const matches = (p, text, scope) => {
    const failed = new Set();
    const at = (i, pos) => {
      if (i === p.parts.length) return pos === text.length;
      const key = i * (text.length + 1) + pos;
      if (failed.has(key)) return false;
      let ok = false;
      if (p.res[i]) {
        p.res[i].lastIndex = pos;
        const m = p.res[i].exec(text);
        ok = m !== null && at(i + 1, pos + m[0].length);
      } else if (p.parts[i].hole === 'view') {
        for (let e = pos; e <= text.length && !ok; e++) ok = at(i + 1, e);
      } else {
        for (let e = pos; e <= text.length && !ok; e++) {
          const s = text.slice(pos, e).trim();
          ok = (s === '' || literals.has(s) || isAtom(s, scope)) && at(i + 1, e);
        }
      }
      if (!ok) failed.add(key);
      return ok;
    };
    return at(0, 0);
  };
  const passes = (text, scope) => literals.has(text) || isAtom(text, scope)
    || patterns.some((p) => p.need.every((n) => text.includes(n)) && matches(p, text, scope));
  const partLists = arrays.filter((a) => a.length > 1 && a.every((e) => typeof e === 'string'));
  const repeatsParts = (text, scope) => partLists.some((parts) => {
    if (!parts.every((e) => scope.raw.has(e))) return false;
    const joined = norm(parts.join(' · '));
    if (text === joined) return true;
    if (!text.endsWith(` ${joined}`)) return false;
    const heading = text.slice(0, -joined.length - 1);
    return literals.has(heading) || isAtom(heading, scope);
  });

  // ---- the problems
  const problems = [];
  const seen = new Set();
  const add = (p) => {
    const key = `${p.kind}|${p.where}|${p.detail}`;
    if (!seen.has(key)) { seen.add(key); problems.push(p); }
  };

  for (const t of texts) {
    const text = norm(t.text);
    if (!/[\p{L}\p{N}]/u.test(text)) continue;
    const scope = scopeOf(t.item);
    const traced = passes(text, scope) || (t.whole && passes(norm(t.whole), scope))
      || (t.from === 'title' && repeatsParts(text, scope));
    if (!traced) add({ kind: 'string', where: t.where, detail: text });
  }

  for (const a of attrs) {
    if (scopeOf(a.item).raw.has(String(a.value))) continue;
    add({
      kind: 'attr', where: a.where, name: a.name, value: a.value,
      detail: `data-${a.name}="${a.value}" is ${a.item === null ? 'a value of no payload' : 'no field of its item'}`,
    });
  }

  const idsOf = new Map();   // array → shown id → first index in it
  const indexOf = (arr) => {
    if (idsOf.has(arr)) return idsOf.get(arr);
    const m = new Map();
    arr.forEach((e, i) => {
      const ids = isScalar(e) ? [String(e)]
        : e !== null && typeof e === 'object' && !Array.isArray(e) ? Object.entries(e).filter(([k, x]) => isId(k, x)).map(([, x]) => String(x)) : [];
      for (const id of ids) if (!m.has(id)) m.set(id, i);
    });
    idsOf.set(arr, m);
    return m;
  };
  for (const l of lists) {
    if (l.sortView !== null || l.items.length < 2) continue;
    const ordered = arrays.some((arr) => {
      const ids = indexOf(arr);
      let last = -1;
      for (const id of l.items) {
        const i = ids.get(String(id));
        if (i === undefined || i < last) return false;
        last = i;
      }
      return true;
    });
    if (!ordered) add({ kind: 'list', where: l.where, items: l.items, detail: `rows ${l.items.join(', ')} are in no payload array's order` });
  }
  return problems;
}

export function fmtAtoms(fmtCalls, pool, fmt) {
  const isScalar = (v) => typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean';
  const norm = (s) => String(s).replace(/\s+/g, ' ').trim();

  // ---- the pool's distinct scalars (by type and value) and its plain objects, at any depth
  const scalars = new Map();
  const objects = [];
  const walk = (v) => {
    if (Array.isArray(v)) v.forEach(walk);
    else if (v !== null && typeof v === 'object') { objects.push(v); Object.values(v).forEach(walk); }
    else if (isScalar(v)) scalars.set(`${typeof v}:${String(v)}`, v);
  };
  pool.forEach(walk);

  // ---- the strings and numbers a result is made of
  const leaves = (r, into) => {
    if (typeof r === 'string') into.push(r);
    else if (typeof r === 'number') into.push(String(r));
    else if (r !== null && typeof r === 'object') for (const x of Object.values(r)) leaves(x, into);
  };
  const out = [];
  const seen = new Set();
  const record = (fn, args, inputs) => {
    let r;
    try { r = fn(...args); } catch { return; }
    const found = [];
    leaves(r, found);
    for (const raw of found) {
      const text = norm(raw);
      if (!text || /NaN|Invalid Date|undefined|\[object/.test(text)) continue;
      const key = JSON.stringify([text, inputs]);
      if (!seen.has(key)) { seen.add(key); out.push({ text, inputs }); }
    }
  };

  for (const call of fmtCalls) {
    const fn = fmt[call.name];
    if (typeof fn !== 'function') continue;
    const open = call.args.map((a, i) => (a === '$' || (a !== null && typeof a === 'object') ? i : -1)).filter((i) => i >= 0);
    if (open.length === 0) record(fn, call.args, []);
    else if (open.length === 1) {
      for (const v of scalars.values()) record(fn, call.args.map((a, i) => (i === open[0] ? v : a)), [String(v)]);
    } else if (open.every((i) => call.args[i] !== '$')) {
      const keys = open.map((i) => call.args[i].field);
      for (const o of objects) {
        if (!keys.every((k) => Object.hasOwn(o, k) && (o[k] === null || isScalar(o[k])))) continue;
        const values = keys.map((k) => o[k]);
        record(fn, call.args.map((a, i) => (open.includes(i) ? values[open.indexOf(i)] : a)),
          values.filter((v) => v !== null).map(String));
      }
    }
  }
  return out;
}

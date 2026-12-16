// A shot's declared bridge reads (issue 39 phase 5, group H2; design §8.4 item 4). Every entry of a `shots.json` declares
// `"reads": ["sidebar", …]`, the bridge reads the shot made (written by scripts/shots-reads.mjs from the fake's call
// log, checked by scripts/rules.mjs), or `"view": "<ViewReason>"` (by hand) for a shot that made none.
//
// What counts as a read: the distinct method names of the shot's `window.__fakeCalls` at the end of its render job,
// without WRITE_METHODS and WINDOW_ONLY_METHODS (src/lib/bridge/contract.ts), sorted. The shell's own reads (sidebar,
// job_status, …) are in: they are what the sidebar, the foot and the update line show.
//
// This module is pure (text and values in, text and values out), so node scripts and vitest share it; only
// `notReadMethods` reads a file. The text of a `shots.json` is edited, not re-serialised: `setReads` changes the one
// `reads` value, or inserts one key after the entry's `scenario` (else `name`), and no other byte.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import ts from 'typescript';
import { CONTRACT_FILE, stringListFrom } from './flows.mjs';

/**
 * The methods that are no read: WRITE_METHODS and WINDOW_ONLY_METHODS of `<root>/src/lib/bridge/contract.ts`, read by
 * AST (a `LogicError` when either list is missing or no list of string literals).
 */
export function notReadMethods(root) {
  const sf = ts.createSourceFile(CONTRACT_FILE, readFileSync(join(root, CONTRACT_FILE), 'utf8'), ts.ScriptTarget.Latest, true);
  return new Set([...stringListFrom(sf, 'WRITE_METHODS'), ...stringListFrom(sf, 'WINDOW_ONLY_METHODS')]);
}

/** A shot's reads from the method names of its call log: each once, without `notReads` (a Set), sorted. */
export function readsOf(methods, notReads) {
  return [...new Set(methods)].filter((m) => !notReads.has(m)).sort();
}

/**
 * `null` when the entry's `reads` equal `recorded` element by element, else the FAIL text
 * `reads: declared [a, b] recorded [a, c]`. An entry with `view`, or with neither key, declares `[]`.
 */
export function readsVerdict(entry, recorded) {
  const declared = Array.isArray(entry.reads) ? entry.reads : [];
  if (declared.length === recorded.length && declared.every((m, i) => m === recorded[i])) return null;
  return `reads: declared [${declared.join(', ')}] recorded [${recorded.join(', ')}]`;
}

// ---- the text of a shots.json -----------------------------------------------------------------------------------

const WS = /\s/;

// The end (exclusive) of the string that starts at `i` (a quote): escapes skipped.
function stringEnd(src, i) {
  for (let j = i + 1; j < src.length; j++) {
    if (src[j] === '\\') j++;
    else if (src[j] === '"') return j + 1;
  }
  throw new Error(`shots.json: a string starting at ${i} does not end`);
}

// The end (exclusive) of the value that starts at `i`: a string, an object or array (depth over {} and [], strings
// skipped), or a bare word (number, true, false, null) up to the next `,` `}` `]` or space.
function valueEnd(src, i) {
  const c = src[i];
  if (c === '"') return stringEnd(src, i);
  if (c === '{' || c === '[') {
    let depth = 0;
    for (let j = i; j < src.length; j++) {
      const d = src[j];
      if (d === '"') j = stringEnd(src, j) - 1;
      else if (d === '{' || d === '[') depth++;
      else if (d === '}' || d === ']') { if (--depth === 0) return j + 1; }
    }
    throw new Error(`shots.json: the value starting at ${i} does not end`);
  }
  let j = i;
  while (j < src.length && !WS.test(src[j]) && !',}]'.includes(src[j])) j++;
  if (j === i) throw new Error(`shots.json: no value at ${i}`);
  return j;
}

const skipWs = (src, i) => { while (i < src.length && WS.test(src[i])) i++; return i; };

/**
 * The entries of a `shots.json` text, by scanning it (not a regex): the top level must be an array of objects (else
 * throws). Per entry `{ start, end, keys }`, `keys` the top-level keys in order as `{ key, keyStart, valueStart,
 * valueEnd }` (offsets into `src`, ends exclusive; `keyStart` is the opening quote).
 */
export function entriesOf(src) {
  let i = skipWs(src, 0);
  if (src[i] !== '[') throw new Error('shots.json: the top level is not an array');
  i = skipWs(src, i + 1);
  const entries = [];
  if (src[i] === ']') return entries;
  for (;;) {
    if (src[i] !== '{') throw new Error(`shots.json: entry ${entries.length + 1} is not an object (at ${i})`);
    const entry = { start: i, end: 0, keys: [] };
    i = skipWs(src, i + 1);
    while (src[i] !== '}') {
      if (src[i] !== '"') throw new Error(`shots.json: a key of entry ${entries.length + 1} does not start with a quote (at ${i})`);
      const keyStart = i;
      const keyEnd = stringEnd(src, i);
      i = skipWs(src, keyEnd);
      if (src[i] !== ':') throw new Error(`shots.json: no colon after the key at ${keyStart}`);
      const start = skipWs(src, i + 1);
      const end = valueEnd(src, start);
      entry.keys.push({ key: JSON.parse(src.slice(keyStart, keyEnd)), keyStart, valueStart: start, valueEnd: end });
      i = skipWs(src, end);
      if (src[i] === ',') i = skipWs(src, i + 1);
      else if (src[i] !== '}') throw new Error(`shots.json: expected , or } at ${i}`);
    }
    entry.end = i + 1;
    entries.push(entry);
    i = skipWs(src, i + 1);
    if (src[i] === ',') i = skipWs(src, i + 1);
    else if (src[i] === ']') return entries;
    else throw new Error(`shots.json: expected , or ] after entry ${entries.length} (at ${i})`);
  }
}

const readsText = (reads) => `[${reads.map((m) => JSON.stringify(m)).join(', ')}]`;

/**
 * The text with `reads` set on the one entry whose `name` is `name` (throws unless exactly one). An entry that has
 * `reads` gets its value replaced; else the key is inserted right after the value of the entry's `scenario` (else
 * `name`) key: `, "reads": […]` when that key shares its line with other text, `,` + newline + the key's own
 * indentation + `"reads": […]` when the key starts its line. Whatever followed the anchor's value follows unchanged,
 * and no other byte changes.
 */
export function setReads(src, name, reads) {
  const hits = entriesOf(src).filter((e) => {
    const k = e.keys.find((x) => x.key === 'name');
    return k && JSON.parse(src.slice(k.valueStart, k.valueEnd)) === name;
  });
  if (hits.length !== 1) throw new Error(`shots.json: ${hits.length} entries named "${name}" (need exactly one)`);
  const { keys } = hits[0];
  const value = readsText(reads);
  const own = keys.find((k) => k.key === 'reads');
  if (own) return src.slice(0, own.valueStart) + value + src.slice(own.valueEnd);
  const anchor = keys.find((k) => k.key === 'scenario') ?? keys.find((k) => k.key === 'name');
  const lineStart = src.lastIndexOf('\n', anchor.keyStart) + 1;
  const before = src.slice(lineStart, anchor.keyStart);
  const insert = /^\s*$/.test(before) ? `,\n${before}"reads": ${value}` : `, "reads": ${value}`;
  return src.slice(0, anchor.valueEnd) + insert + src.slice(anchor.valueEnd);
}

/**
 * Whether `after` differs from `before` in `reads` only: both parse, have as many entries, and entry `i` of `after`
 * deep-equals entry `i` of `before` with `reads` set to `written.get(name)` where the Map holds the name (key order is
 * not compared).
 */
export function onlyReadsChanged(before, after, written) {
  let a;
  let b;
  try { a = JSON.parse(before); b = JSON.parse(after); } catch { return false; }
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
  return a.every((e, i) => isDeepStrictEqual(b[i], written.has(e.name) ? { ...e, reads: written.get(e.name) } : e));
}

/**
 * What the writer does with one page (its decisions, so they are tested here and the script only does I/O).
 * `src` is the page's text, `recorded` a Map shot name → the method names its call log holds, for the shots the run
 * covered (a name that is no entry of `src` throws), `notReads` as `notReadMethods` returns. Per covered entry, in file
 * order, with `r = readsOf(…)`:
 *   - `r` and a `view` key: a conflict (`FAIL …`: remove `view` by hand), the entry is left alone;
 *   - no `r`: `empty`; listed (`<shot>: no reads: set "view" by hand`) unless it declares `view` already, and a
 *     conflict when it declares `reads` (they are stale: replace them by `view`); the entry is left alone;
 *   - else `setReads`: `added` (it had no `reads`), `changed` (it had other text, which includes a hand-spaced equal
 *     list: it is rewritten in the files' spacing) or `unchanged` (the text did not move).
 * Returns `{ text, written, lines, counts: { added, changed, unchanged, empty }, conflicts }`: `written` is a Map name
 * → reads of the added and changed entries, `lines` the listing and FAIL lines in file order, `conflicts` the number
 * of FAIL lines.
 */
export function planReads(src, recorded, notReads) {
  const entries = JSON.parse(src);
  const names = new Set(entries.map((e) => e.name));
  for (const name of recorded.keys()) if (!names.has(name)) throw new Error(`shots.json: no entry named "${name}"`);
  let text = src;
  const written = new Map();
  const lines = [];
  const counts = { added: 0, changed: 0, unchanged: 0, empty: 0 };
  let conflicts = 0;
  const fail = (line) => { lines.push(`FAIL ${line}`); conflicts++; };
  for (const entry of entries) {
    if (!recorded.has(entry.name)) continue;
    const r = readsOf(recorded.get(entry.name), notReads);
    if (r.length && 'view' in entry) {
      fail(`${entry.name}: declares view ${JSON.stringify(entry.view)} but reads [${r.join(', ')}]: remove "view" by hand, then run again`);
    } else if (!r.length) {
      counts.empty++;
      if (!('view' in entry)) lines.push(`${entry.name}: no reads: set "view" by hand`);
      if ('reads' in entry) fail(`${entry.name}: declares reads ${JSON.stringify(entry.reads)} but read nothing: replace them by "view"`);
    } else {
      const next = setReads(text, entry.name, r);
      if (next === text) counts.unchanged++;
      else { counts['reads' in entry ? 'changed' : 'added']++; written.set(entry.name, r); }
      text = next;
    }
  }
  return { text, written, lines, counts, conflicts };
}

/**
 * The problems of one entry's declaration (strings, empty when it is good). `reads` is the list of allowed read names
 * (the contract minus writes and window-only methods), `reasons` the ViewReason list (`VIEW_REASONS`). One of `reads`
 * and `view` is declared, not both; `reads` is a non-empty, sorted, duplicate-free array of allowed names; `view`
 * is one of `reasons`.
 */
export function declarationProblems(entry, { reads, reasons }) {
  const problems = [];
  const hasReads = 'reads' in entry;
  const hasView = 'view' in entry;
  if (!hasReads && !hasView) problems.push('declares neither reads nor view');
  if (hasReads && hasView) problems.push('declares both reads and view');
  if (hasReads) {
    const r = entry.reads;
    if (!Array.isArray(r) || !r.length || !r.every((m) => typeof m === 'string')) problems.push('reads is not a non-empty array of strings');
    else {
      const allowed = new Set(reads);
      for (const m of new Set(r)) if (!allowed.has(m)) problems.push(`${m} is no read method`);
      for (const m of new Set(r.filter((x, i) => r.indexOf(x) !== i))) problems.push(`${m} is listed twice`);
      if (!r.every((m, i) => i === 0 || r[i - 1] <= m)) problems.push('reads are not sorted');
    }
  }
  if (hasView && !(typeof entry.view === 'string' && reasons.includes(entry.view))) problems.push(`view ${JSON.stringify(entry.view)} is no view reason`);
  return problems;
}

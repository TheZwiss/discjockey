// The allow file of the logic checker (issue 39 phase 5): `hub-ui/derive-allow.json` lists, per place, how many
// findings of a rule are accepted for now (`debt`, owed to a later phase) or on purpose (a view reason). This module
// reads and validates it, matches a rule's findings against it and words the result. `derive` (derive.mjs) and
// `flows` use it with their own counts; the ratchet test reads the base branch's file through `parseAllow`. Nothing
// here loads the TypeScript program.
//
// Format (1-space JSON, entries sorted by `file`, then `at`, per section):
//   { "derive": [ { "file", "at", "count", "reason", ("row", "group") | "why" } … ],
//     "flows":  [ { "file", "at", "writes", "reason", ("row", "group") | "why" } … ] }
// `reason` is `debt` (then `group` and `row`, no `why`) or one of the view reasons (then `why`, no `group` or `row`).
// A place is `file` (root-relative, under src/) and `at` (`atOf`'s answer: a function, a class member, `template`…).
import { existsSync, readFileSync } from 'node:fs';

export const ALLOW_FILE = 'derive-allow.json';
export const DEBT_GROUPS = ['V6.1/V6.2', 'V6.3/V6.4', 'V6.5/V6.6', 'V6.7/V6.8', 'V6.9/V6.10', 'V6.11/V6.12'];
export const DEBT_ROWS = 38;

const SECTIONS = ['derive', 'flows'];
const COMMON_KEYS = ['file', 'at', 'reason', 'row', 'group', 'why'];
const COUNT_KEY = { derive: 'count', flows: 'writes' };
const WHY_MAX = 160;

/** JavaScript string order, the order the file is sorted in. */
const byString = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const byPlace = (a, b) => byString(a.file, b.file) || byString(a.at, b.at);
const isWhole = (v, min) => Number.isInteger(v) && v >= min;

/** The problems of one entry, in the order the format lists them. */
function entryProblems(section, e, viewReasons) {
  if (e === null || typeof e !== 'object' || Array.isArray(e)) return ['must be an object'];
  const problems = [];
  const countKey = COUNT_KEY[section];
  for (const k of Object.keys(e)) if (!COMMON_KEYS.includes(k) && k !== countKey) problems.push(`unknown key ${k}`);
  if (typeof e.file !== 'string' || !e.file.startsWith('src/') || e.file.length === 'src/'.length) problems.push('file must be a path under src/');
  if (typeof e.at !== 'string' || e.at === '') problems.push('at must be a non-empty string');
  if (section === 'derive') {
    if (!isWhole(e.count, 1)) problems.push('count must be a whole number of at least 1');
  } else if (!(isWhole(e.writes, 2) || e.writes === 'many')) {
    problems.push('writes must be a whole number of at least 2 or "many"');
  }
  if (e.reason === 'debt') {
    if (!DEBT_GROUPS.includes(e.group) || !('row' in e) || !(e.row === null || (isWhole(e.row, 1) && e.row <= DEBT_ROWS))) {
      problems.push(`debt needs group (one of ${DEBT_GROUPS.join(', ')}) and row (1-${DEBT_ROWS} or null)`);
    }
    if ('why' in e) problems.push('debt takes no why');
  } else if (viewReasons.includes(e.reason)) {
    if (typeof e.why !== 'string' || e.why.trim() === '' || e.why.length > WHY_MAX) problems.push(`a view reason needs why (1-${WHY_MAX} characters)`);
    if ('group' in e || 'row' in e) problems.push('a view reason takes no group or row');
  } else {
    problems.push(`reason ${typeof e.reason === 'string' ? e.reason : JSON.stringify(e.reason)} is neither debt nor a view reason (${viewReasons.join(', ')})`);
  }
  return problems;
}

/**
 * The validation of `readAllow` on a string. Every problem of every entry is reported (`errors`), none stops the rest.
 * @param {string} text the file's content
 * @param {readonly string[]} viewReasons the view reasons, in order (`logic.viewReasons`, or `VIEW_REASONS` of view.ts)
 * @returns {{ entries: { derive: object[], flows: object[] }, errors: string[] }}
 */
export function parseAllow(text, viewReasons) {
  const entries = { derive: [], flows: [] };
  const errors = [];
  let data;
  try {
    data = JSON.parse(text);
  } catch (err) {
    return { entries, errors: [`not valid JSON: ${err.message}`] };
  }
  const isObject = data !== null && typeof data === 'object' && !Array.isArray(data);
  if (!isObject || !SECTIONS.every((s) => Array.isArray(data[s]))) {
    errors.push('the top level must be { "derive": […], "flows": […] }');
  }
  if (isObject) for (const k of Object.keys(data)) if (!SECTIONS.includes(k)) errors.push(`unknown key ${k}`);
  if (!isObject) return { entries, errors };

  for (const section of SECTIONS) {
    if (!Array.isArray(data[section])) continue;
    const seen = new Set();
    let previous = null;
    data[section].forEach((e, i) => {
      const where = [`${section}[${i}]`, ...['file', 'at'].filter((k) => typeof e?.[k] === 'string' && e[k] !== '').map((k) => e[k])].join(' ');
      const problems = entryProblems(section, e, viewReasons);
      // order and duplicates only make sense for a well-formed place
      if (typeof e?.file === 'string' && typeof e?.at === 'string') {
        const key = `${e.file}\0${e.at}`;
        if (seen.has(key)) problems.push('listed twice');
        else if (previous && byPlace(previous, e) > 0) problems.push('not sorted: entries go by file, then at');
        seen.add(key);
        previous = e;
      }
      for (const p of problems) errors.push(`${where}: ${p}`);
      if (e !== null && typeof e === 'object' && !Array.isArray(e)) entries[section].push(e);
    });
  }
  return { entries, errors };
}

/**
 * Reads the allow file. A missing file is an empty one (`missing: true`, no error): the checker runs before anyone
 * has seeded it.
 * @returns {{ entries: { derive: object[], flows: object[] }, errors: string[], missing: boolean }}
 */
export function readAllow(path, viewReasons) {
  if (!existsSync(path)) return { entries: { derive: [], flows: [] }, errors: [], missing: true };
  return { ...parseAllow(readFileSync(path, 'utf8'), viewReasons), missing: false };
}

/** A count as a number: `"many"` is `Infinity`. */
const sizeOf = (n) => (n === 'many' ? Infinity : n);
/** An entry's expected number (`count` of a derive entry, `writes` of a flows entry). */
const expectedOf = (entry) => sizeOf(entry.count ?? entry.writes);

/**
 * Findings grouped by place (`file`, `at`) against the entries of one section.
 * - no entry: the group's findings fail;
 * - as many as the entry allows: `allowed` (`{ entry, found }`);
 * - more: the group's findings fail (one of them is new, the lines cannot tell which) and `wrongCount` has the entry;
 * - fewer, but some: `wrongCount` only (the entry must come down);
 * - an entry with no group: `stale`.
 * @param {{ file: string, at: string }[]} findings
 * @param {object[]} entries one section of the allow file
 * @param {(group: object[]) => number | 'many'} measure how much a group is: its length, or flows' writes (may be `"many"`)
 */
export function matchAllow(findings, entries, measure = (group) => group.length) {
  const groups = new Map();
  for (const f of findings) {
    const key = `${f.file}\0${f.at}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(f);
  }
  const byKey = new Map(entries.map((e) => [`${e.file}\0${e.at}`, e]));
  const out = { allowed: [], failing: [], stale: [], wrongCount: [] };
  for (const [key, group] of groups) {
    const entry = byKey.get(key);
    if (!entry) { out.failing.push(...group); continue; }
    const found = measure(group), n = sizeOf(found), expected = expectedOf(entry);
    if (n === expected) out.allowed.push({ entry, found });
    else {
      if (n > expected) out.failing.push(...group);
      out.wrongCount.push({ entry, found });
    }
  }
  for (const [key, entry] of byKey) if (!groups.has(key)) out.stale.push(entry);
  return out;
}

/**
 * The allow-file errors that concern one rule: the whole-file ones (not valid JSON, a wrong top level, an unknown
 * top-level key: no `<section>[` prefix) and that section's own. A typo in one section must not bury the other
 * rule's findings, nor the reverse.
 * @param {string[]} errors from `readAllow`
 * @param {'derive' | 'flows'} section
 */
export function sectionErrors(errors, section) {
  const ofSection = (e) => SECTIONS.some((s) => e.startsWith(`${s}[`));
  return errors.filter((e) => !ofSection(e) || e.startsWith(`${section}[`));
}

/**
 * The FAIL lines of an allow problem: the file's errors, then the counts that are wrong, then the stale entries.
 * @param {ReturnType<typeof matchAllow>} match
 * @param {string[]} errors from `readAllow`
 * @param {'count' | 'writes'} field the entry's field, which also names what is counted (findings, writes)
 */
export function allowLines(match, errors, field = 'count') {
  const noun = field === 'writes' ? 'writes' : 'findings';
  const lines = errors.map((e) => `FAIL allow ${ALLOW_FILE}: ${e}`);
  for (const { entry, found } of [...match.wrongCount].sort((a, b) => byPlace(a.entry, b.entry))) {
    const allows = entry.count ?? entry.writes;
    lines.push(sizeOf(found) > expectedOf(entry)
      ? `FAIL allow ${entry.file} ${entry.at}: ${found} ${noun}, the entry allows ${allows}: a new one is among the lines above`
      : `FAIL allow ${entry.file} ${entry.at}: ${found} ${noun} now: lower ${field} to ${found}`);
  }
  for (const entry of [...match.stale].sort(byPlace)) lines.push(`FAIL allow ${entry.file} ${entry.at}: matches nothing: remove it`);
  return lines;
}

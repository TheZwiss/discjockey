// The allow file of the rendered check (issue 39 phase 5, group G): `hub-ui/rendered-allow.json` lists, per page, what
// the `rendered` rule (rules.mjs, `trace` + attr-site.mjs) may still find untraced on that page's shots: today's debt.
// It is generated (`npm run rules -- --rendered-only --page P --write-rendered-baseline`), never edited by hand, and
// it only shrinks against `main` (ratchet.mjs, `npm run check`). Pure but for the two fs calls of `readBaseline` and
// `writePage`.
//
//     { "<page>": { "strings": [...], "attrs": [...], "lists": [...] }, ... }
//
// Keys: a string's text (normalised, as trace gives it); an attr `<name>|<where>|<value>`; a list `<where>`. Pages are
// sorted, the three sections always all there and in that order, entries unique and sorted by code unit (`a < b`,
// never `localeCompare`), a page with three empty arrays left out, `JSON.stringify(obj, null, 1) + '\n'`: byte-stable.
//
//     parseBaseline(text) → { pages, errors }     errors: one string per problem, each naming the page and section
//     readBaseline(path)  → the same; a missing file is `{ pages: {}, errors: [] }`
//     keyOf(problem)      → { section, key }
//     filterKnown(problems, entry) → the problems whose key is not in the page's `entry` (undefined: all of them)
//     stale(entry, seen)  → { section, key }[]    in the baseline, not in `seen` (emptySeen()'s Sets); sections in order
//     serialise(pages)    → string
//     writePage(path, page, seen) → { before, after }   counts per section; re-reads the file, replaces only `page`
import { existsSync, readFileSync, writeFileSync } from 'node:fs';

export const BASELINE_FILE = 'rendered-allow.json';
export const SECTIONS = ['strings', 'attrs', 'lists'];

const byCodeUnit = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const short = (s) => JSON.stringify(s.length > 60 ? `${s.slice(0, 60)}…` : s);
// A file that is out of order or lists an entry twice was edited by hand: the run refuses it before any write (rules.mjs),
// so `--write-rendered-baseline` cannot repair it. The way back is the committed file, then a re-seed of the page.
const HAND_EDITED = `the file is generated and never edited by hand: \`git checkout hub-ui/${BASELINE_FILE}\`, then re-seed the page with \`node scripts/rules.mjs --rendered-only --page <page> --write-rendered-baseline\``;
const isObject = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);

/** Three empty Sets, one per section: what a page's render jobs found. */
export const emptySeen = () => ({ strings: new Set(), attrs: new Set(), lists: new Set() });

/**
 * @param {string} text the file's content
 * @returns {{ pages: Record<string, Record<string, string[]>>, errors: string[] }} `pages` holds every page whose
 *   sections are arrays (their string entries); a page with another shape is reported and left out
 */
export function parseBaseline(text) {
  const pages = {};
  const errors = [];
  let data;
  try {
    data = JSON.parse(text);
  } catch (err) {
    return { pages, errors: [`not valid JSON: ${err.message}`] };
  }
  if (!isObject(data)) return { pages, errors: ['the top level must be an object of pages: { "<page>": { "strings": […], "attrs": […], "lists": […] } }'] };

  for (const [page, entry] of Object.entries(data)) {
    if (!isObject(entry)) { errors.push(`${page}: must be { "strings": […], "attrs": […], "lists": […] }`); continue; }
    for (const k of Object.keys(entry)) if (!SECTIONS.includes(k)) errors.push(`${page}: unknown section ${k}`);
    const sections = {};
    let ok = true;
    for (const section of SECTIONS) {
      const list = entry[section];
      if (list === undefined) { errors.push(`${page}: ${section}: section missing`); ok = false; continue; }
      if (!Array.isArray(list)) { errors.push(`${page}: ${section}: must be an array`); ok = false; continue; }
      const seen = new Set();
      let previous = null;
      let unsorted = false;
      const kept = [];
      list.forEach((e, i) => {
        if (typeof e !== 'string') { errors.push(`${page}: ${section}[${i}]: entries must be strings`); return; }
        if (seen.has(e)) errors.push(`${page}: ${section}: ${short(e)} listed twice: ${HAND_EDITED}`);
        else if (previous !== null && previous > e) unsorted = true;
        seen.add(e);
        previous = e;
        kept.push(e);
      });
      if (unsorted) errors.push(`${page}: ${section}: not sorted: ${HAND_EDITED}`);
      sections[section] = kept;
    }
    if (ok) pages[page] = sections;
  }
  return { pages, errors };
}

/** Reads the baseline file. A missing file is an empty baseline (no error): nothing is seeded yet. */
export function readBaseline(path) {
  if (!existsSync(path)) return { pages: {}, errors: [] };
  return parseBaseline(readFileSync(path, 'utf8'));
}

/** The section and key of a rendered problem (trace's, or attr-site's site problem). */
export function keyOf(problem) {
  if (problem.kind === 'attr') return { section: 'attrs', key: `${problem.name}|${problem.where}|${problem.value}` };
  if (problem.kind === 'list') return { section: 'lists', key: problem.where };
  return { section: 'strings', key: problem.detail };
}

/** The problems a page's baseline `entry` (`{ strings, attrs, lists }`, may be undefined) does not know. */
export function filterKnown(problems, entry) {
  if (!entry) return problems;
  const known = Object.fromEntries(SECTIONS.map((s) => [s, new Set(entry[s] ?? [])]));
  return problems.filter((p) => {
    const { section, key } = keyOf(p);
    return !known[section].has(key);
  });
}

/** The entries of `entry` that `seen` (`emptySeen()`'s shape) does not hold: sections in order, keys sorted. */
export function stale(entry, seen) {
  if (!entry) return [];
  return SECTIONS.flatMap((section) => [...(entry[section] ?? [])]
    .filter((key) => !seen[section].has(key))
    .sort(byCodeUnit)
    .map((key) => ({ section, key })));
}

/** The file's text for `pages` (page → section → array or Set): sorted, unique, empty pages left out. */
export function serialise(pages) {
  const out = {};
  for (const page of Object.keys(pages).sort(byCodeUnit)) {
    const sections = Object.fromEntries(SECTIONS.map((s) => [s, [...new Set(pages[page][s] ?? [])].sort(byCodeUnit)]));
    if (SECTIONS.some((s) => sections[s].length)) out[page] = sections;
  }
  return `${JSON.stringify(out, null, 1)}\n`;
}

const counts = (entry) => Object.fromEntries(SECTIONS.map((s) => [s, entry?.[s]?.length ?? 0]));

/**
 * Replaces one page of the file by what `seen` holds (the file is created when missing) and writes it with
 * `serialise`. Throws when the existing file has errors, so nothing half-valid is written over it.
 * @returns {{ before: Record<string, number>, after: Record<string, number> }} entries per section
 */
export function writePage(path, page, seen) {
  const { pages, errors } = readBaseline(path);
  if (errors.length) throw new Error(`${BASELINE_FILE}: ${errors[0]}`);
  const before = counts(pages[page]);
  pages[page] = Object.fromEntries(SECTIONS.map((s) => [s, [...seen[s]]]));
  writeFileSync(path, serialise(pages));
  return { before, after: Object.fromEntries(SECTIONS.map((s) => [s, new Set(seen[s]).size])) };
}

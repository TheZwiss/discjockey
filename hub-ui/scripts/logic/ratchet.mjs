// The ratchets of the checkers (issue 39 phase 5): `debt` in `derive-allow.json` and the entries of
// `rendered-allow.json` only shrink against `main`.
//
// `ratchet(base, head)` compares the allow file's entries at the base with the entries now. Why `main` and not the
// previous commit: anyone can raise a committed number in the same commit that adds the code; `main` is the one
// baseline a branch can't edit. Why the fork point (`atBase`): main moving on must not count against a branch.
// View entries are not ratcheted: they carry a `why` and are reviewed like code. Pure; `atBase` is the git half.
//
// `ratchetRendered(base, head)` does the same for the rendered check's baseline (group G, baseline.mjs): every entry
// of the head (page, section, key) must be in the base's same page and section; removals say nothing. A page new on
// the branch starts with no debt, so all its keys are new, as for derive ("a renamed file or at counts as new").
//
// Used by `ratchet.test.mjs` (part of `npm run check`). CI does not run it: it needs main's history, and on a push
// to main it would compare main with itself.
import { execFileSync } from 'node:child_process';
import { SECTIONS as RENDERED_SECTIONS } from './baseline.mjs';

const SECTIONS = ['derive', 'flows'];
const COUNT_KEY = { derive: 'count', flows: 'writes' };
const byString = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const keyOf = (e) => `${e.file}\0${e.at}`;
/** `many` is `Infinity`: more than any number. */
const sizeOf = (n) => (n === 'many' ? Infinity : n);
const rowText = (e) => `${e.group} row ${e.row}`;

/**
 * @param {{ derive: object[], flows: object[] } | null} base `parseAllow(...).entries` at the base, or null when the
 *   base has no allow file
 * @param {{ derive: object[], flows: object[] }} head the entries now
 * @returns {{ problems: string[], notes: string[] }} problems fail the check; notes are for the phase 6 review
 */
export function ratchet(base, head) {
  if (base === null) return { problems: [], notes: ['no derive-allow.json at the base: nothing to compare'] };
  const problems = [];
  const notes = [];
  for (const section of SECTIONS) {
    const countKey = COUNT_KEY[section];
    const baseDebt = new Map((base[section] ?? []).filter((e) => e.reason === 'debt').map((e) => [keyOf(e), e]));
    for (const e of head[section] ?? []) {
      const place = `${section} ${e.file} ${e.at}`;
      const before = baseDebt.get(keyOf(e));
      if (e.reason === 'debt') {
        if (!before) {
          problems.push({ section, e, text: `new debt: ${place} (${e[countKey]}): debt only shrinks against main; a renamed file or at counts as new` });
          continue;
        }
        if (sizeOf(e[countKey]) > sizeOf(before[countKey])) {
          problems.push({ section, e, text: `debt grew: ${place}: ${before[countKey]} → ${e[countKey]}` });
        }
        if (e.group !== before.group || e.row !== before.row) {
          notes.push({ section, e, text: `debt moved: ${place}: ${rowText(before)} → ${rowText(e)}` });
        }
      } else if (before) {
        notes.push({ section, e, text: `debt → view: ${place} ${e.reason}` });
      }
    }
  }
  const order = (a, b) => byString(a.section, b.section) || byString(a.e.file, b.e.file) || byString(a.e.at, b.e.at);
  return { problems: problems.sort(order).map((p) => p.text), notes: notes.sort(order).map((n) => n.text) };
}

/**
 * @param {Record<string, Record<string, string[]>> | null} base `parseBaseline(...).pages` at the base, or null when
 *   the base has no `rendered-allow.json`
 * @param {Record<string, Record<string, string[]>>} head the pages now
 * @returns {{ problems: string[], notes: string[] }} problems fail the check
 */
export function ratchetRendered(base, head) {
  if (base === null) return { problems: [], notes: ['no rendered-allow.json at the base: nothing to compare'] };
  const problems = [];
  for (const page of Object.keys(head).sort(byString)) {
    for (const section of RENDERED_SECTIONS) {
      const before = new Set(base[page]?.[section] ?? []);
      for (const key of [...(head[page][section] ?? [])].sort(byString)) {
        if (before.has(key)) continue;
        problems.push(`new rendered entry: ${page} ${section}: ${key}: rendered-allow.json only shrinks against main (a changed text or a renamed data-test counts as new: fix the string instead)`);
      }
    }
  }
  return { problems, notes: [] };
}

const git = (args, cwd) => execFileSync('git', args, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 64 * 1024 * 1024 });
const gitOk = (args, cwd) => {
  try {
    git(args, cwd);
    return true;
  } catch {
    return false;
  }
};

/**
 * The file at the fork point of HEAD and the local `main`. On `main` itself that is HEAD: the working-tree file is
 * then compared with the committed one, so an uncommitted raise fails too. Git runs without a shell (no quoting).
 * @param {string} path repo-relative, e.g. `hub-ui/derive-allow.json`
 * @param {string} cwd any folder of the repo
 * @returns {{ base: string, text: string | null }} `base` the full sha; `text` null when the file did not exist there
 * @throws when there is no local `main` or no merge base with it
 */
export function atBase(path, cwd) {
  if (!gitOk(['rev-parse', '--verify', '--quiet', 'refs/heads/main'], cwd)) {
    throw new Error('the ratchet needs a local main (git fetch origin main:main)');
  }
  let base;
  try {
    base = git(['merge-base', 'HEAD', 'refs/heads/main'], cwd).trim();
  } catch {
    throw new Error('no merge base with main (a shallow clone? git fetch --unshallow)');
  }
  if (!gitOk(['cat-file', '-e', `${base}:${path}`], cwd)) return { base, text: null };
  return { base, text: git(['show', `${base}:${path}`], cwd) };
}

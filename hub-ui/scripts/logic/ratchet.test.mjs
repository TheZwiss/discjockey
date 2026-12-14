// The ratchets (scripts/logic/ratchet.mjs): pure comparisons on inline entries (`ratchet` for derive-allow.json,
// `ratchetRendered` for rendered-allow.json), `atBase` on a scratch git repo, and the real repo against its own
// `main`. This file is part of `npm run check`.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterAll, describe, expect, it } from 'vitest';
import { VIEW_REASONS } from '../../src/lib/view.ts';
import { ALLOW_FILE, parseAllow, readAllow } from './allow.mjs';
import { BASELINE_FILE, parseBaseline, readBaseline } from './baseline.mjs';
import { atBase, ratchet, ratchetRendered } from './ratchet.mjs';

const F = 'src/lib/a.ts';
const debt = (at, count, extra = {}) => ({ file: F, at, count, reason: 'debt', group: 'V6.1/V6.2', row: 3, ...extra });
const view = (at, count, extra = {}) => ({ file: F, at, count, reason: 'width', why: 'a bar width', ...extra });
const flowsDebt = (at, writes, extra = {}) => ({ file: F, at, writes, reason: 'debt', group: 'V6.3/V6.4', row: null, ...extra });
const files = (derive = [], flows = []) => ({ derive, flows });

describe('ratchet', () => {
  it('no allow file at the base: nothing to compare', () => {
    expect(ratchet(null, files([debt('f', 9)]))).toEqual({
      problems: [],
      notes: ['no derive-allow.json at the base: nothing to compare'],
    });
  });

  it('equal files say nothing', () => {
    const both = files([debt('f', 3), view('g', 1)], [flowsDebt('h', 2)]);
    expect(ratchet(both, both)).toEqual({ problems: [], notes: [] });
  });

  it('a new debt key is a problem, a renamed place counts as new', () => {
    const { problems } = ratchet(files([debt('old', 2)]), files([debt('new', 2)]));
    expect(problems).toEqual(['new debt: derive src/lib/a.ts new (2): debt only shrinks against main; a renamed file or at counts as new']);
  });

  it('a raised count is a problem', () => {
    expect(ratchet(files([debt('f', 2)]), files([debt('f', 3)])).problems).toEqual(['debt grew: derive src/lib/a.ts f: 2 → 3']);
  });

  it('raised writes are a problem, also 2 → many', () => {
    expect(ratchet(files([], [flowsDebt('f', 2)]), files([], [flowsDebt('f', 3)])).problems).toEqual(['debt grew: flows src/lib/a.ts f: 2 → 3']);
    expect(ratchet(files([], [flowsDebt('f', 2)]), files([], [flowsDebt('f', 'many')])).problems).toEqual(['debt grew: flows src/lib/a.ts f: 2 → many']);
  });

  it('many → 2 and 3 → 2 are fine', () => {
    expect(ratchet(files([], [flowsDebt('f', 'many')]), files([], [flowsDebt('f', 2)]))).toEqual({ problems: [], notes: [] });
    expect(ratchet(files([debt('f', 3)]), files([debt('f', 2)]))).toEqual({ problems: [], notes: [] });
  });

  it('a removed or lowered debt says nothing', () => {
    expect(ratchet(files([debt('f', 3), debt('g', 4)]), files([debt('g', 1)]))).toEqual({ problems: [], notes: [] });
  });

  it('debt → view is no problem and leaves a note', () => {
    expect(ratchet(files([debt('f', 2)]), files([view('f', 2, { reason: 'layout' })]))).toEqual({
      problems: [],
      notes: ['debt → view: derive src/lib/a.ts f layout'],
    });
  });

  it('view → debt is new debt', () => {
    const { problems } = ratchet(files([view('f', 2)]), files([debt('f', 2)]));
    expect(problems).toHaveLength(1);
    expect(problems[0]).toMatch(/^new debt: derive src\/lib\/a\.ts f \(2\)/);
  });

  it('a changed group or row is no problem and leaves a note', () => {
    expect(ratchet(files([debt('f', 2)]), files([debt('f', 2, { group: 'V6.5/V6.6', row: 9 })]))).toEqual({
      problems: [],
      notes: ['debt moved: derive src/lib/a.ts f: V6.1/V6.2 row 3 → V6.5/V6.6 row 9'],
    });
    expect(ratchet(files([debt('f', 2, { row: null })]), files([debt('f', 2)])).notes).toEqual([
      'debt moved: derive src/lib/a.ts f: V6.1/V6.2 row null → V6.1/V6.2 row 3',
    ]);
  });

  it('view entries added, removed or changed say nothing', () => {
    expect(ratchet(files([view('f', 1), view('g', 2)]), files([view('f', 5, { why: 'else' }), view('h', 1)]))).toEqual({ problems: [], notes: [] });
  });

  it('the same key in derive and flows is two keys', () => {
    const { problems } = ratchet(files([debt('f', 2)]), files([debt('f', 2)], [flowsDebt('f', 2)]));
    expect(problems).toEqual(['new debt: flows src/lib/a.ts f (2): debt only shrinks against main; a renamed file or at counts as new']);
  });

  it('problems and notes go by section, file, then at', () => {
    const base = files([debt('b', 1), debt('a', 1)], [flowsDebt('a', 2)]);
    const head = files([debt('b', 2), debt('a', 2)], [flowsDebt('a', 3)]);
    expect(ratchet(base, head).problems).toEqual([
      'debt grew: derive src/lib/a.ts a: 1 → 2',
      'debt grew: derive src/lib/a.ts b: 1 → 2',
      'debt grew: flows src/lib/a.ts a: 2 → 3',
    ]);
  });
});

describe('ratchetRendered', () => {
  const page = (strings = [], attrs = [], lists = []) => ({ strings, attrs, lists });
  const NEW = (p, section, key) => `new rendered entry: ${p} ${section}: ${key}: rendered-allow.json only shrinks against main (a changed text or a renamed data-test counts as new: fix the string instead)`;

  it('no file at the base: nothing to compare', () => {
    expect(ratchetRendered(null, { todo: page(['a']) })).toEqual({
      problems: [],
      notes: ['no rendered-allow.json at the base: nothing to compare'],
    });
  });

  it('equal files say nothing', () => {
    const both = { todo: page(['a', 'b'], ['tone|w|good'], ['rows']), sync: page() };
    expect(ratchetRendered(both, both)).toEqual({ problems: [], notes: [] });
  });

  it('a removed key, a removed page and an empty head say nothing', () => {
    const base = { todo: page(['a', 'b'], [], ['rows']), sync: page(['x']) };
    expect(ratchetRendered(base, { todo: page(['b']) })).toEqual({ problems: [], notes: [] });
    expect(ratchetRendered(base, {})).toEqual({ problems: [], notes: [] });
  });

  it('a new key is a problem; a changed text counts as a new key', () => {
    expect(ratchetRendered({ todo: page(['a']) }, { todo: page(['a', 'b']) }).problems).toEqual([NEW('todo', 'strings', 'b')]);
    expect(ratchetRendered({ todo: page(['3 tracks']) }, { todo: page(['4 tracks']) }).problems).toEqual([NEW('todo', 'strings', '4 tracks')]);
  });

  it('a new page has every key new, one problem per key', () => {
    const { problems } = ratchetRendered({ todo: page(['a']) }, { sync: page(['x', 'y'], ['tone|w|good'], ['rows']) });
    expect(problems).toEqual([
      NEW('sync', 'strings', 'x'), NEW('sync', 'strings', 'y'), NEW('sync', 'attrs', 'tone|w|good'), NEW('sync', 'lists', 'rows'),
    ]);
  });

  it('the same key moved to another section is new', () => {
    expect(ratchetRendered({ todo: page(['rows']) }, { todo: page([], [], ['rows']) }).problems).toEqual([NEW('todo', 'lists', 'rows')]);
  });

  it('a section the base page lacks counts as empty', () => {
    expect(ratchetRendered({ todo: { strings: ['a'] } }, { todo: page(['a'], ['x|w|v']) }).problems).toEqual([NEW('todo', 'attrs', 'x|w|v')]);
  });

  it('goes by page, then section, then key', () => {
    const head = { zed: page(['b', 'a']), alpha: page([], ['k'], ['l']), mid: page(['Z', 'a']) };
    expect(ratchetRendered({}, head).problems).toEqual([
      NEW('alpha', 'attrs', 'k'), NEW('alpha', 'lists', 'l'), NEW('mid', 'strings', 'Z'), NEW('mid', 'strings', 'a'),
      NEW('zed', 'strings', 'a'), NEW('zed', 'strings', 'b'),
    ]);
  });
});

describe('the real repo against main', () => {
  it('debt in derive-allow.json did not grow since the fork point', () => {
    const cwd = fileURLToPath(new URL('../..', import.meta.url)); // hub-ui/
    const { base, text } = atBase(`hub-ui/${ALLOW_FILE}`, cwd); // a throw fails the test with its message
    let baseEntries = null;
    if (text !== null) {
      const parsed = parseAllow(text, VIEW_REASONS);
      if (parsed.errors.length) expect.fail(`the allow file at ${base.slice(0, 8)} has errors: ${parsed.errors[0]}`);
      baseEntries = parsed.entries;
    }
    // the head's own errors are logic.mjs's to report
    const head = readAllow(join(cwd, ALLOW_FILE), VIEW_REASONS).entries;
    const { problems, notes } = ratchet(baseEntries, head);
    for (const note of notes) console.log(note);
    expect(problems).toEqual([]);
  });
});

describe('the real repo against main (rendered)', () => {
  it('rendered-allow.json has no entry main did not have at the fork point', () => {
    const cwd = fileURLToPath(new URL('../..', import.meta.url)); // hub-ui/
    const { base, text } = atBase(`hub-ui/${BASELINE_FILE}`, cwd);
    let basePages = null;
    if (text !== null) {
      const parsed = parseBaseline(text);
      if (parsed.errors.length) expect.fail(`${BASELINE_FILE} at ${base.slice(0, 8)} has errors: ${parsed.errors[0]}`);
      basePages = parsed.pages;
    }
    // `npm run check` is the only place that reads the file without a browser, so its own errors fail here
    const head = readBaseline(join(cwd, BASELINE_FILE));
    if (head.errors.length) expect.fail(`${BASELINE_FILE} has errors: ${head.errors[0]}`);
    const { problems, notes } = ratchetRendered(basePages, head.pages);
    for (const note of notes) console.log(note);
    expect(problems).toEqual([]);
  });
});

describe('atBase', () => {
  const dir = mkdtempSync(join(tmpdir(), 'ratchet-'));
  afterAll(() => rmSync(dir, { recursive: true, force: true }));
  const git = (cwd, ...args) =>
    execFileSync('git', ['-c', 'user.name=ratchet', '-c', 'user.email=ratchet@example.invalid', '-c', 'commit.gpgsign=false', ...args], {
      cwd,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trim();
  const commit = (cwd, name, content) => {
    writeFileSync(join(cwd, name), content);
    git(cwd, 'add', name);
    git(cwd, 'commit', '-m', `add ${name}`);
    return git(cwd, 'rev-parse', 'HEAD');
  };
  const PATH = 'hub-ui/derive-allow.json';
  const withFile = (cwd, content) => {
    execFileSync('mkdir', ['-p', join(cwd, 'hub-ui')]);
    return commit(cwd, PATH, content);
  };

  it('finds the fork point, the file there (or none), and refuses a repo without main or a merge base', () => {
    const repo = join(dir, 'repo');
    execFileSync('mkdir', ['-p', repo]);
    git(repo, 'init', '-q', '-b', 'main');
    const first = commit(repo, 'readme', 'x'); // main: no allow file
    git(repo, 'checkout', '-q', '-b', 'feat');
    withFile(repo, '{"derive":[],"flows":[]}');
    expect(atBase(PATH, repo)).toEqual({ base: first, text: null }); // base found, the file not there

    git(repo, 'checkout', '-q', 'main');
    const second = withFile(repo, 'on main\n'); // main gets the file
    git(repo, 'checkout', '-q', '-b', 'later');
    commit(repo, 'more', 'y'); // a commit past it; main stays at `second`
    expect(atBase(PATH, repo)).toEqual({ base: second, text: 'on main\n' });
    expect(atBase(PATH, join(repo, 'hub-ui'))).toEqual({ base: second, text: 'on main\n' }); // any folder of the repo

    git(repo, 'checkout', '-q', 'main');
    expect(atBase(PATH, repo).base).toBe(second); // on main the base is HEAD

    git(repo, 'checkout', '-q', '--orphan', 'island');
    commit(repo, 'island', 'z');
    expect(() => atBase(PATH, repo)).toThrow(/no merge base with main/);

    const trunk = join(dir, 'trunk');
    execFileSync('mkdir', ['-p', trunk]);
    git(trunk, 'init', '-q', '-b', 'trunk');
    commit(trunk, 'readme', 'x');
    expect(() => atBase(PATH, trunk)).toThrow(/needs a local main/);
  });
});

describe('npm run check', () => {
  it('runs the type check, the logic checker, then the two checks of this folder, each only if the one before passed', () => {
    const pkg = JSON.parse(readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'package.json'), 'utf8'));
    const parts = pkg.scripts.check.split(' && ');
    expect(parts).toHaveLength(3);
    expect(parts[0]).toMatch(/^svelte-check /);
    expect(parts[1]).toBe('node scripts/logic.mjs');
    expect(parts[2]).toBe('vitest run scripts/logic/ratchet.test.mjs scripts/logic/shots-declared.test.mjs');
  });
});

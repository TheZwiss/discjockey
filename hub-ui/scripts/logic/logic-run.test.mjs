// `run` of scripts/logic.mjs on a fixture app: the exit code of a failing rule and of a clean run, and one print of a
// problem with the allow file that both rules report. The CLI against the real tree is in program.test.mjs.
import { cpSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { run } from '../logic.mjs';
import { HUB_UI } from './program.mjs';

const FIXTURES = join(dirname(fileURLToPath(import.meta.url)), '..', 'logic-fixtures');
const FLOWS = join(FIXTURES, 'flows');
const dir = mkdtempSync(join(tmpdir(), 'logic-run-'));
afterAll(() => rmSync(dir, { recursive: true, force: true }));

/** `run` with its output collected: `{ code, lines }`. */
async function logic(argv, root) {
  const lines = [];
  const code = await run(argv, (s) => lines.push(...s.split('\n').filter(Boolean)), { root });
  return { code, lines };
}

/** The flows fixture app copied under the temp dir, so that it can have an allow file (its own root is the repo's). */
let copy;
beforeAll(() => {
  copy = join(dir, 'app');
  cpSync(FLOWS, copy, { recursive: true });
  symlinkSync(join(HUB_UI, 'node_modules'), join(dir, 'app', 'node_modules'));   // the tsconfig's `extends` and types
  const tsconfig = join(copy, 'tsconfig.json');
  writeFileSync(tsconfig, JSON.stringify({
    extends: '@tsconfig/svelte/tsconfig.json',
    compilerOptions: {
      target: 'ES2022', module: 'ESNext', moduleResolution: 'bundler', lib: ['ES2022', 'DOM', 'DOM.Iterable'], types: ['vite/client', 'node'],
      strict: true, noEmit: true, resolveJsonModule: true, allowJs: false, checkJs: false, isolatedModules: true, verbatimModuleSyntax: true,
      skipLibCheck: true, baseUrl: '.', paths: { '$lib/view': [join(HUB_UI, 'src/lib/view.ts')], '$lib/*': ['src/lib/*'] },
    },
    include: ['src/**/*.ts', 'src/**/*.svelte'],
  }, null, 1));
});

describe('run', () => {
  it('a rule that fails is exit 1, with its FAIL lines and its summary', async () => {
    const r = await logic(['--only', 'flows'], FLOWS);   // the fixture app has findings and no allow file
    expect(r.code).toBe(1);
    expect(r.lines.some((l) => l.startsWith('FAIL flows src/lib/bad-2--callee.ts:3:1 twice 2 writes: save, start'))).toBe(true);
    expect(r.lines.at(-1)).toMatch(/ · [1-9]\d* failing · no derive-allow\.json$/);
  }, 60_000);

  it('a run with nothing failing is exit 0', async () => {
    const r = await logic(['--only', 'flows', '--file', join(FLOWS, 'src/lib/good-callee.ts')], FLOWS);
    expect(r.code).toBe(0);
    expect(r.lines).toEqual([expect.stringMatching(/ · 0 failing · no derive-allow\.json$/)]);
  }, 60_000);

  it('an exact allow file turns the same failing run into exit 0', async () => {
    const json = await (async () => {
      const out = [];
      await run(['--only', 'flows', '--json'], (s) => out.push(s), { root: copy });
      return JSON.parse(out.join(''));
    })();
    const flows = json.flows.places.map((p) => ({ ...p, reason: 'debt', group: 'V6.3/V6.4', row: null }));
    expect(flows.length).toBeGreaterThan(10);
    writeFileSync(join(copy, 'derive-allow.json'), JSON.stringify({ derive: [], flows }, null, 1));
    const r = await logic(['--only', 'flows'], copy);
    expect(r.code).toBe(0);
    expect(r.lines).toEqual([expect.stringMatching(/ · 0 failing$/)]);
  }, 60_000);

  it('a broken allow file is one line, though both rules report it; --json keeps both reports', async () => {
    writeFileSync(join(copy, 'derive-allow.json'), '{ "derive": [], "flo');
    const r = await logic([], copy);
    expect(r.code).toBe(1);
    expect(r.lines.filter((l) => l.startsWith('FAIL allow derive-allow.json: not valid JSON'))).toHaveLength(1);
    const out = [];
    await run(['--json'], (s) => out.push(s), { root: copy });
    const json = JSON.parse(out.join(''));
    expect(json.derive.allow.errors).toHaveLength(1);
    expect(json.flows.allow.errors).toHaveLength(1);
  }, 60_000);
});

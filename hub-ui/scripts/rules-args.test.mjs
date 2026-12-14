// The usage errors of the shot scripts (rules.mjs, shots.mjs): each prints one `<script>: ...` line and exits 2, before
// any browser or dev server starts (so these runs take a fraction of a second). Exit 1 is a finding, 2 a usage error.
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const run = (script, ...args) => {
  const r = spawnSync('node', [join(root, 'scripts', script), ...args], { cwd: root, encoding: 'utf8', timeout: 20000 });
  return { status: r.status, err: r.stderr.trim(), out: r.stdout.trim() };
};

describe('rules.mjs usage errors', () => {
  it.each([
    [['--bogus'], 'unknown argument --bogus'],
    [['--page'], '--page needs a value'],
    [['--only'], '--only needs a value'],
    [['--page', 'nosuch'], 'no page "nosuch"'],
    [['--force'], '--force needs --page'],
    [['--write-rendered-baseline'], '--write-rendered-baseline needs --page'],
    [['--write-rendered-baseline', '--page', 'limits', '--only', 'limits-seen'], 'drop --only'],
    [['--page', 'limits', '--only', 'nosuch'], 'no shot named nosuch'],
    [['--only', 'nosuch'], 'no shot named nosuch'],
  ])('%j exits 2 saying "%s"', (argv, text) => {
    const r = run('rules.mjs', ...argv);
    expect(r.err).toContain('rules: ');
    expect(r.err).toContain(text);
    expect(r.err.split('\n')).toHaveLength(1);
    expect(r.out).toBe('');
    expect(r.status).toBe(2);
  });
});

describe('shots.mjs usage errors', () => {
  it.each([
    [['--bogus'], 'unknown argument --bogus'],
    [[], 'Give --page <page> or --all'],
    [['--page'], '--page needs a value'],
    [['--page', 'limits', '--serve', '--port', '5170'], 'Give --serve or --port, not both'],
    [['--page', 'limits', '--only', 'nosuch'], 'no shot named nosuch in page "limits"'],
    [['--all', '--only', 'nosuch,nope'], 'no shot named nosuch, nope in any page'],
  ])('%j exits 2 saying "%s"', (argv, text) => {
    const r = run('shots.mjs', ...argv);
    expect(r.err).toBe(`shots: ${text}`);
    expect(r.status).toBe(2);
  });
});

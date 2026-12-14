import { describe, expect, it } from 'vitest';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { compile, parse } from 'svelte/compiler';
import { GALLERY_ONLY, MOUNTED_MODULE, TO_DELETE, inScope, mountCall, mountPlugin, mountTransform, scopeFiles } from './mount-plugin.mjs';

const root = fileURLToPath(new URL('../..', import.meta.url)).replace(/\/$/, '');
const REL = 'src/lib/components/X.svelte';

// the four shapes of a component's scripts; every one has two or more elements on later lines
const FIXTURES = {
  'instance only': '<script lang="ts">\n  let a: number = 1;\n</script>\n<div>{a}</div>\n<p>two</p>\n',
  'module and instance, generics': '<script module lang="ts">\n  export const k = 1;\n</script>\n<script lang="ts" generics="X extends Record<string, unknown>">\n  let { x }: { x: X } = $props();\n</script>\n<div>{k}</div>\n<span>{JSON.stringify(x)}</span>\n',
  'module only': '<script module lang="ts">\n  export const k = 1;\n</script>\n<div>{k}</div>\n<p>two</p>\n',
  'no script, no final newline': '<div>a</div>\n<p>b</p>',
};

describe('mountTransform', () => {
  it('puts the call first in the instance script, on the opening tag line', () => {
    const src = FIXTURES['instance only'];
    const out = mountTransform(src, REL);
    const lines = out.split('\n');
    expect(lines[0]).toBe(`<script lang="ts">${mountCall(REL)}`);
    expect(lines.length).toBe(src.split('\n').length);
    expect(lines.slice(1)).toEqual(src.split('\n').slice(1));
  });

  it('leaves the module script alone and keeps generics intact', () => {
    const src = FIXTURES['module and instance, generics'];
    const out = mountTransform(src, REL);
    const a = src.split('\n');
    const b = out.split('\n');
    expect(b.length).toBe(a.length);
    const tag = '<script lang="ts" generics="X extends Record<string, unknown>">';
    const i = a.indexOf(tag);
    expect(i).toBeGreaterThan(0);
    expect(b[i]).toBe(tag + mountCall(REL));
    b.forEach((line, n) => { if (n !== i) expect(line).toBe(a[n]); });
  });

  it('appends an instance script to a file without one, changing no original line', () => {
    for (const name of ['module only', 'no script, no final newline']) {
      const src = FIXTURES[name];
      const out = mountTransform(src, REL);
      expect(out.startsWith(src)).toBe(true);
      expect(out.slice(src.length)).toBe(`${src.endsWith('\n') ? '' : '\n'}<script lang="ts">${mountCall(REL)}</script>\n`);
    }
  });

  it('returns null for source that does not parse', () => {
    expect(mountTransform('<p>{', REL)).toBeNull();
  });

  it('quotes the path with JSON.stringify', () => {
    expect(mountCall('src/lib/a "b".svelte')).toBe(`import { __mounted } from '${MOUNTED_MODULE}'; __mounted("src/lib/a \\"b\\".svelte");`);
  });
});

describe('positions', () => {
  const positionLines = (code) => code.split('\n').filter((l) => /\$\.add_(locations|svelte_meta)\(/.test(l));
  for (const [name, src] of Object.entries(FIXTURES)) {
    it(`keeps every position line of the compiled code (${name})`, () => {
      const before = compile(src, { dev: true, filename: REL }).js.code;
      const after = compile(mountTransform(src, REL), { dev: true, filename: REL }).js.code;
      const afterLines = new Set(after.split('\n'));
      // not vacuous: the original has position lines at all
      expect(positionLines(before).length).toBeGreaterThan(0);
      for (const line of before.split('\n')) expect(afterLines.has(line), line).toBe(true);
      expect(after).toContain(`__mounted("${REL}")`);
    });
  }
});

describe('mountPlugin', () => {
  const source = FIXTURES['instance only'];
  const plugin = mountPlugin();
  plugin.configResolved({ root: '/r' });

  it('runs before vite-plugin-svelte', () => {
    expect(plugin.name).toBe('discjockey-mounted');
    expect(plugin.enforce).toBe('pre');
  });

  it('transforms a component in scope', () => {
    const out = plugin.transform(source, '/r/src/lib/components/X.svelte');
    expect(out.map).toBeNull();
    expect(out.code).toBe(mountTransform(source, 'src/lib/components/X.svelte'));
  });

  it.each([
    '/r/src/lib/components/X.svelte?svelte&type=style&lang.css',
    '/r/src/lib/dev/Gallery.svelte',
    '/r/src/App.svelte',
    '/r/src/lib/x.ts',
    '/elsewhere/src/lib/X.svelte',
  ])('leaves %s alone', (id) => {
    expect(plugin.transform(source, id)).toBeNull();
  });

  it('leaves a component that does not parse to the svelte plugin', () => {
    expect(plugin.transform('<p>{', '/r/src/lib/components/Y.svelte')).toBeNull();
  });
});

describe('vite.config.ts modes', () => {
  const names = async (env) => {
    const config = (await import('../../vite.config.ts')).default;
    return config(env).plugins.flat(Infinity).map((p) => p.name);
  };

  it('adds the plugin before the svelte plugin in fake mode only', async () => {
    const fake = await names({ command: 'serve', mode: 'fake' });
    expect(fake.indexOf('discjockey-mounted')).toBeGreaterThanOrEqual(0);
    expect(fake.indexOf('discjockey-mounted')).toBeLessThan(fake.indexOf('vite-plugin-svelte'));
    expect(await names({ command: 'build', mode: 'production' })).not.toContain('discjockey-mounted');
    expect(await names({ command: 'serve', mode: 'test' })).not.toContain('discjockey-mounted');
  });
});

describe('scope', () => {
  it('inScope: components under src/pages and src/lib, not lib/dev', () => {
    expect(inScope('src/lib/components/X.svelte')).toBe(true);
    expect(inScope('src/pages/NotFound.svelte')).toBe(true);
    expect(inScope('src/lib/dev/Gallery.svelte')).toBe(false);
    expect(inScope('src/App.svelte')).toBe(false);
    expect(inScope('src/lib/x.ts')).toBe(false);
    expect(inScope('elsewhere/src/lib/X.svelte')).toBe(false);
  });

  const files = scopeFiles(root);

  it('scopeFiles lists the real tree, sorted, nothing from lib/dev', () => {
    expect(files).toContain('src/pages/NotFound.svelte');
    expect(files).toContain('src/lib/components/ListRow.svelte');
    expect(files.some((f) => f.startsWith('src/lib/dev/'))).toBe(false);
    expect(files).toEqual([...files].sort());
    for (const f of files) {
      expect(inScope(f), f).toBe(true);
      expect(existsSync(`${root}/${f}`), f).toBe(true);
    }
  });

  it('no instance script closes on its opening tag line (the position rule, D-H1-3)', () => {
    for (const rel of files) {
      const src = readFileSync(`${root}/${rel}`, 'utf8');
      const { instance } = parse(src, { modern: true });
      if (!instance) continue;
      const eol = src.indexOf('\n', instance.content.start);
      expect(instance.end > eol && eol !== -1,
        `${rel}: the instance script closes on its opening line; markup after it would move and break the rendered pass's site keys (D-H1-3)`).toBe(true);
    }
  });
});

describe('the lists', () => {
  const files = new Set(scopeFiles(root));

  it('name components in scope, none twice', () => {
    for (const k of [...Object.keys(GALLERY_ONLY), ...Object.keys(TO_DELETE)]) expect(files.has(k), k).toBe(true);
    for (const k of Object.keys(GALLERY_ONLY)) expect(k in TO_DELETE, k).toBe(false);
  });

  it('give a short reason, and TO_DELETE names its group', () => {
    for (const [k, why] of [...Object.entries(GALLERY_ONLY), ...Object.entries(TO_DELETE)]) {
      expect(why.length, k).toBeGreaterThan(0);
      expect(why.length, k).toBeLessThanOrEqual(160);
    }
    for (const [k, why] of Object.entries(TO_DELETE)) expect(why, k).toMatch(/V\d+\.\d+/);
  });
});

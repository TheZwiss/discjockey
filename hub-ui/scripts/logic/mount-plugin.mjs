// Mount coverage (issue 39 phase 5, group H1): proves that every screen component is mounted by at least one shot
// that is not the gallery. FAKE MODE ONLY: vite.config.ts adds `mountPlugin()` for `--mode fake` (`npm run dev` and the
// checkers' `startServer()`), never for the build, vitest or svelte-check.
//
//   - the plugin puts one call, `__mounted("<path>")` (src/lib/dev/mounted.ts), at the start of every in-scope
//     component's instance script; mounting the component records its path in `window.__mounted`. Nothing is added to
//     the DOM.
//   - rules.mjs reads that set after each shot's render job (`readMounts`), collects it with `addMounts` and, on a full
//     run, prints `mountVerdict`'s lines: `FAIL mounted: <path>` for a component no screen shot mounted.
//
// The position rule: the call goes on the instance script's OWN opening-tag line, right after its `>`, never on a
// line of its own and never before the file. The rendered pass (attr-site.mjs) matches each element's Svelte dev
// position (`__svelte_meta`, line:column of the code THIS plugin returns) against fixedText()'s keys, computed from
// the files on disk: one inserted line would shift every key below it. On the tag's line only the columns after the
// tag move, where no element stands. A file without an instance script gets one appended at its end, which moves
// nothing before it.
//
// The two lists name the components that no screen shot mounts, each with why:
//   GALLERY_ONLY  no screen imports it and the gallery shows it on purpose (the gallery must still mount it);
//   TO_DELETE     a later group deletes it and no shot needs to keep it.
// A listed component that a screen shot mounts, or that is no component in scope any more, fails: drop the entry.
import { readdirSync } from 'node:fs';
import { relative, sep } from 'node:path';
import { parse } from 'svelte/compiler';

/** The alias vite.config.ts defines; it resolves after this plugin's transform. */
export const MOUNTED_MODULE = '$lib/dev/mounted';

/** Components no screen shot mounts, shown by the gallery on purpose: path → why. */
export const GALLERY_ONLY = Object.freeze({
  'src/lib/components/Card.svelte': 'OUTDATED (lib/outdated.ts): no redesigned page may import it; the gallery shows it beside its replacement Surface; V6.2 deletes it',
  'src/lib/components/Chip.svelte': 'OUTDATED (lib/outdated.ts): no redesigned page may import it; the gallery shows it beside its replacement ToggleGroup or Segmented; V6.2 deletes it',
  'src/lib/components/ChipGroup.svelte': 'OUTDATED (lib/outdated.ts): no redesigned page may import it; the gallery shows it beside its replacement ToggleGroup or Segmented; V6.2 deletes it',
  'src/lib/components/Tile.svelte': 'OUTDATED (lib/outdated.ts): no redesigned page may import it; the gallery shows it beside its replacement StatCard; V6.2 deletes it',
  'src/lib/components/SplitView.svelte': 'OUTDATED (lib/outdated.ts): no redesigned page may import it; the gallery shows it beside its replacement ListPanelFrame; V6.2 deletes it',
});

/** Components a later group deletes: path → why (names the group). */
export const TO_DELETE = Object.freeze({
  'src/lib/components/SectionLabel.svelte': 'deleted by V6.2, plan v2 §8.2',
  'src/lib/components/TrackRow.svelte': 'deleted by V6.2 with its gallery entry, plan v2 §8.2',
  'src/lib/shell/PageStub.svelte': 'deleted by V6.2, plan v2 §8.2',
});

// ---- the scope and the transform ------------------------------------------------------------------------------

/** `rel`: a posix path from hub-ui/. In scope: a component under src/pages or src/lib, not under src/lib/dev. */
export function inScope(rel) {
  return /^src\/(pages|lib)\/.+\.svelte$/.test(rel) && !rel.startsWith('src/lib/dev/');
}

/** The sorted in-scope paths under `root` (hub-ui/). The one definition of the scope. */
export function scopeFiles(root) {
  const found = [];
  for (const dir of ['src/pages', 'src/lib']) {
    for (const f of readdirSync(`${root}/${dir}`, { recursive: true })) {
      const rel = `${dir}/${String(f).split(sep).join('/')}`;
      if (inScope(rel)) found.push(rel);
    }
  }
  return found.sort();
}

/** The one-line call that records a mount (no newline: see the position rule). */
export function mountCall(rel) {
  return `import { __mounted } from '${MOUNTED_MODULE}'; __mounted(${JSON.stringify(rel)});`;
}

/** The component's source with the call added, or null when it does not parse (svelte reports that error itself). */
export function mountTransform(code, rel) {
  let ast;
  try { ast = parse(code, { modern: true }); } catch { return null; }
  if (ast.instance) {
    const at = ast.instance.content.start;
    return code.slice(0, at) + mountCall(rel) + code.slice(at);
  }
  return `${code}${code.endsWith('\n') ? '' : '\n'}<script lang="ts">${mountCall(rel)}</script>\n`;
}

/** The Vite plugin: before vite-plugin-svelte (both `pre`, in array order), in-scope components only. */
export function mountPlugin() {
  let root = '';
  return {
    name: 'discjockey-mounted',
    enforce: 'pre',
    configResolved(config) { root = config.root; },
    transform(code, id) {
      // vite-plugin-svelte's CSS sub-requests (`X.svelte?svelte&type=style&lang.css`) are no component source
      if (id.includes('?') || !id.endsWith('.svelte')) return null;
      const rel = relative(root, id).split(sep).join('/');
      if (rel.startsWith('..') || !inScope(rel)) return null;
      const out = mountTransform(code, rel);
      return out === null ? null : { code: out, map: null };   // no line moves: the identity map is right
    },
  };
}

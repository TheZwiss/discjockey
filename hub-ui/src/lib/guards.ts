// Source guards of the design system (spec §9), pure so their tests can feed them strings as fixtures.
// guards.test.ts runs them over the tree.

/** The markers the rule checker trusts: a block or a frame sets each one, a page never writes it by hand. A page that
 *  wrote `data-note` on a paragraph made its own shelter from the loose-text rule (final review I5: LiveView did).
 *  The rendered check's attributes (`data-item`, `-tone`, `-dim`, `-badge`, `-list`, `-sort-view`) are block markers
 *  too: a value the page wrote by hand would pass the check unread. */
export const BLOCK_MARKERS = ['note', 'banner', 'surface', 'infotip', 'dev', 'hint', 'row-hit', 'frame', 'frame-main',
  'frame-content', 'frame-foot', 'panel', 'panel-root', 'panel-head', 'panel-fill', 'panel-after', 'panel-foot',
  'page-header', 'max', 'stretch', 'primary', 'read-status', 'catalogue', 'item', 'tone', 'dim', 'badge', 'list',
  'sort-view'] as const;
// Scanned for them (guards.test.ts): `src/pages`, `src/lib/decisions`, `src/lib/shell`, `src/App.svelte`. `src/lib/components`
// is not: the blocks are where the six names are written.

/** The block markers written as attributes in a file's markup. A selector that names one (`'[data-panel]'`, a
 *  `querySelector` or a shot's `wait`, with a value or without) reads it and is fine: a name right after `[` is a
 *  selector, never markup. */
export function handWrittenMarkers(src: string): string[] {
  const names = [...BLOCK_MARKERS].sort((a, b) => b.length - a.length).join('|');
  return [...src.matchAll(new RegExp(`(?<![\\w\\[-])data-(${names})(?=[\\s=>/{])`, 'g'))].map((m) => `data-${m[1]}`);
}

/** The hand-written markers still carried outside the blocks. `file` is relative to `src`; `count` is how many times
 *  the file writes `marker`. Phase 6 deletes the entries; a test fails an entry that no longer matches its file. */
const NOTE_WHY = "the watched-folder flow's note is a page-built box of Hints carrying the flow's note tone; moving it into a block now would move pixels, and phase 6 rewrites both notes on a block";
const MODEL_TONE_WHY = 'carries a tone a model chose (editLine / checkLine); phase 6 moves it into the engine';
export const MARKER_EXCEPTIONS: readonly { file: string; marker: string; count: number; why: string }[] = [
  { file: 'pages/settings/FoldersPanel.svelte', marker: 'data-tone', count: 1,
    why: NOTE_WHY },
  { file: 'pages/setup/StepExisting.svelte', marker: 'data-tone', count: 1,
    why: NOTE_WHY },
  { file: 'lib/decisions/UpgradeCards.svelte', marker: 'data-tone', count: 1, why: MODEL_TONE_WHY },
  { file: 'lib/components/FolderField.svelte', marker: 'data-tone', count: 1, why: MODEL_TONE_WHY },
  { file: 'lib/shell/NowPlayingRow.svelte', marker: 'data-row-hit', count: 1,
    why: "the foot's now-playing row is its own row, not a ListRow: its title button is the row's hit target, marked by hand (found by R2-7's wider scan; no tone, dim or badge)" },
];

/** `found` (a page's `handWrittenMarkers`) minus what `MARKER_EXCEPTIONS` excuses for that file: per exception, at
 *  most `count` of its marker, so a second hand-written one in the same file still fails. Order kept. */
export function unexcusedMarkers(file: string, found: string[]): string[] {
  const left = new Map<string, number>();
  for (const e of MARKER_EXCEPTIONS) if (e.file === file) left.set(e.marker, (left.get(e.marker) ?? 0) + e.count);
  return found.filter((m) => {
    const n = left.get(m) ?? 0;
    if (n > 0) left.set(m, n - 1);
    return n === 0;
  });
}

/** Where a `.svelte` block edge carries a blank on the same line as its text: `{#if n} · {n} files{/if}`. Svelte 5
 *  trims whitespace at the start and the end of a block's text, so the page shows "· 9 files" glued to the word before
 *  (shots E-S2 `2026· 9 files`, third time). The blank belongs outside the block, or is written `{' '}` inside it
 *  (`{#if n}{' '}· {n} files{/if}`). Returns each offending line, trimmed. A blank before a tag (`<b>`), or one that ends
 *  its line, is markup layout and not flagged. */
export function blockEdgeBlanks(src: string): string[] {
  const out: string[] = [];
  const markup = src.replace(/<(script|style)\b[\s\S]*?<\/\1>/g, '');   // a comment in the script that names a block is no block
  for (const line of markup.split('\n')) {
    // the edge's own tag may hold braces (`{#each rows as { f } (f.id)}`): match to the last `}` that closes it
    const starts = /\{(?:#(?:if|each|key|await)\b|:(?:else|then|catch)\b)(?:[^{}]|\{[^{}]*\})*\} +(?=[^\s<{]|\{[^#:/@])/;
    const ends = /(?:[^\s>}]|\{[^{}]*\}) +\{(?:\/(?:if|each|key|await)|:(?:else|then|catch)\b)/;
    if (starts.test(line) || ends.test(line)) out.push(line.trim());
  }
  return out;
}

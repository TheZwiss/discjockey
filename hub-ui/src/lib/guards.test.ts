import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { FULL_W, NARROW_BELOW, RAIL_W } from './stores/chrome';
import { blockEdgeBlanks, handWrittenMarkers, importedBlocks, MARKER_EXCEPTIONS, outdatedBlocksIn, outdatedTokensIn, unexcusedMarkers, usesGhost } from './guards';

const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => {
  const p = join(dir, f);
  return statSync(p).isDirectory() ? files(p) : /\.(svelte|ts)$/.test(f) && !f.endsWith('.test.ts') ? [p] : [];
});

describe('the guards on source fixtures', () => {
  it('importedBlocks: named, aliased, type, index and direct-path imports, either quote', () => {
    expect(importedBlocks(`import { Button, Card as Box, type Bulk } from '$lib/components';`)).toEqual(['Button', 'Card', 'Bulk']);
    expect(importedBlocks(`import Card from "$lib/components/Card.svelte";`)).toEqual(['Card']);
    expect(importedBlocks(`import Chip from './Chip.svelte';\nimport { Tile } from "../components";`)).toEqual(['Tile', 'Chip']);
    expect(importedBlocks(`import { api } from '$lib/bridge/client';\nimport { Card } from './cards';`)).toEqual([]);
  });
  it('outdatedBlocksIn fails an outdated block, passes a current one', () => {
    expect(outdatedBlocksIn(`import Card from '$lib/components/Card.svelte';`)).toEqual(['Card']);
    expect(outdatedBlocksIn(`import { Surface } from '$lib/components';`)).toEqual([]);
  });
  it('outdatedTokensIn fails an outdated token (also with a fallback), passes a current one', () => {
    expect(outdatedTokensIn(`.a { border-radius: var(--r-card); transition: opacity var(--t-fast, 120ms); }`)).toEqual(['--t-fast', '--r-card']);
    expect(outdatedTokensIn(`.a { border-radius: var(--r-surface); font-size: var(--fs-bigger); }`)).toEqual([]);
  });
  it('usesGhost fails the ghost variant, passes the others', () => {
    expect(usesGhost(`<Button variant="ghost">Cancel</Button>`)).toBe(true);
    expect(usesGhost(`const b = { variant: 'ghost' };`)).toBe(true);
    expect(usesGhost(`<Button variant="secondary">Cancel</Button> <!-- not a ghost -->`)).toBe(false);
  });
  it('handWrittenMarkers fails a marker written in markup, passes one read in a selector', () => {
    expect(handWrittenMarkers(`<p class="err" data-note="problem">x</p><div data-banner data-surface={k} data-panel-foot>`))
      .toEqual(['data-note', 'data-banner', 'data-surface', 'data-panel-foot']);
    expect(handWrittenMarkers(`el.closest('[data-panel-foot]'); <div data-test="x" data-notes="y" data-scrolls-itself>`)).toEqual([]);
  });
  it("handWrittenMarkers also fails the rendered check's six attributes, and passes the names they only start", () => {
    expect(handWrittenMarkers(`<i data-item={x} data-tone="a" data-dim data-badge={b} data-list data-sort-view="x">`))
      .toEqual(['data-item', 'data-tone', 'data-dim', 'data-badge', 'data-list', 'data-sort-view']);
    expect(handWrittenMarkers(`<div data-list-section data-items="y" data-dimmed>{el.closest('[data-tone]')} q('[data-tone=good]')`)).toEqual([]);
    expect(handWrittenMarkers(`q('[data-test=a][data-tone=warn]')`)).toEqual([]);
  });
  it('unexcusedMarkers keeps an exception up to its count, in its file and for its marker only', () => {
    expect(unexcusedMarkers('pages/settings/FoldersPanel.svelte', ['data-tone'])).toEqual([]);
    expect(unexcusedMarkers('pages/settings/FoldersPanel.svelte', ['data-tone', 'data-tone'])).toEqual(['data-tone']);
    expect(unexcusedMarkers('pages/settings/Other.svelte', ['data-tone'])).toEqual(['data-tone']);
    expect(unexcusedMarkers('pages/settings/FoldersPanel.svelte', ['data-dim'])).toEqual(['data-dim']);
    expect(unexcusedMarkers('pages/setup/StepExisting.svelte', ['data-note', 'data-tone'])).toEqual(['data-note']);
    expect(unexcusedMarkers('lib/decisions/UpgradeCards.svelte', ['data-tone'])).toEqual([]);
  });
});

describe('a blank at the edge of a block is lost (Svelte 5 trims it)', () => {
  it('blockEdgeBlanks fails a blank before the first or after the last text of a block on its line', () => {
    expect(blockEdgeBlanks('<p>{#if f.files} · {f.files} files{/if}</p>')).toHaveLength(1);
    expect(blockEdgeBlanks('{#if n !== null} · {n} {noun(n)}{/if}')).toHaveLength(1);
    expect(blockEdgeBlanks('{#each rows as { f } (f.id)} {f.name}{/each}')).toHaveLength(1);
    expect(blockEdgeBlanks('{:else} or {x}{/if}')).toHaveLength(1);
    expect(blockEdgeBlanks('{#if x}{y} {/if}')).toHaveLength(1);
    expect(blockEdgeBlanks('{#if x}Moved {n} files {/if}')).toHaveLength(1);
  });
  it('passes the forms that keep the blank: {\' \'} inside, outside the block, a tag, or the end of the line', () => {
    expect(blockEdgeBlanks("{#if f.files}{' '}· {f.files} files{/if}")).toEqual([]);
    expect(blockEdgeBlanks('word {#if x}· 9 files{/if}')).toEqual([]);
    expect(blockEdgeBlanks('{#if x} <b>bold</b> {/if}')).toEqual([]);
    expect(blockEdgeBlanks('{#if x}\n  text\n{/if}')).toEqual([]);
    expect(blockEdgeBlanks('{#if x}   \n  text {y}\n{/if}')).toEqual([]);
    expect(blockEdgeBlanks('{#if a} {#if b}x{/if}{/if}')).toEqual([]);
    expect(blockEdgeBlanks('<script>\n  // the {#each} key when {x} is one\n</script>\n<p>x</p>')).toEqual([]);   // script text is no markup
  });
  it('no .svelte file of src has one', () => {
    const src = join(__dirname, '..');
    const bad = files(src).filter((f) => f.endsWith('.svelte'))
      .flatMap((f) => blockEdgeBlanks(readFileSync(f, 'utf8')).map((l) => `${relative(src, f)}: ${l}`));
    expect(bad).toEqual([]);
  });
});

describe('nothing outside the blocks writes a block marker by hand (final review I5, R2-7)', () => {
  const src = join(__dirname, '..');
  // the pages and every other place that composes blocks; lib/components holds the blocks themselves
  const scanned = [...files(join(src, 'pages')), ...files(join(src, 'lib/decisions')), ...files(join(src, 'lib/shell')), join(src, 'App.svelte')];
  it('src/pages, src/lib/decisions, src/lib/shell and src/App.svelte', () => {
    expect(scanned.length).toBeGreaterThan(50);
    const bad = scanned.flatMap((f) => unexcusedMarkers(relative(src, f), handWrittenMarkers(readFileSync(f, 'utf8')))
      .map((m) => `${relative(src, f)}: ${m}`));
    expect(bad).toEqual([]);
  });
  it('each exception is still needed (phase 6 removes them by deleting the entries)', () => {
    for (const e of MARKER_EXCEPTIONS) {
      const found = handWrittenMarkers(readFileSync(join(src, e.file), 'utf8')).filter((m) => m === e.marker);
      expect(found.length, e.file).toBe(e.count);
    }
  });
});

describe('only the gallery is a catalogue', () => {
  it('data-catalogue (the rule checker skips its screen rules there) is written in lib/dev/Gallery.svelte alone', () => {
    const src = join(__dirname, '..');
    const writers = files(src).filter((f) => handWrittenMarkers(readFileSync(f, 'utf8')).includes('data-catalogue'))
      .map((f) => relative(src, f));
    expect(writers).toEqual(['lib/dev/Gallery.svelte']);
  });
});

describe('the panel breakpoint has one value', () => {
  it("tokens.css --panel-narrow-below is ListPanelFrame's media query", () => {
    const token = /--panel-narrow-below:\s*(\d+)px/.exec(readFileSync(join(__dirname, 'styles/tokens.css'), 'utf8'));
    const query = /@media \(width < (\d+)px\)/.exec(readFileSync(join(__dirname, 'frames/ListPanelFrame.svelte'), 'utf8'));
    expect(token?.[1]).toBeDefined();
    expect(query?.[1]).toBe(token?.[1]);
  });
});

describe('the chrome widths have one value', () => {
  const css = readFileSync(join(__dirname, 'styles/tokens.css'), 'utf8');
  const token = (name: string) => Number(new RegExp(`${name}:\\s*(\\d+)px`).exec(css)?.[1]);
  it("chrome.ts FULL_W, RAIL_W and NARROW_BELOW are tokens.css's --sidebar-full-w, --rail-w and --panel-narrow-below", () => {
    expect(token('--sidebar-full-w')).toBe(FULL_W);
    expect(token('--rail-w')).toBe(RAIL_W);
    expect(token('--panel-narrow-below')).toBe(NARROW_BELOW);
  });
});

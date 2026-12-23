<script lang="ts">
  import type { ByQuality } from '../bridge/types';
  import { QUALITIES } from '../bridge/types';
  import { barParts, barTitle, QUALITY_NAMES } from './qualityBarModel';
  // by_quality null: not known yet. The empty track shimmers and the legend holds one line of its own height, so a
  // card that draws its bar later keeps its height (final review I4: placeholders built from the real blocks)
  // `waiting`: a playlist's songs with no file yet. They end the bar as a dashed segment, outline only (the dashed
  // empty cover's look: the house shape for "waiting to be filled"), sized by their share of everything the bar spans
  // (sources round I4, notes problem 8). The legend doesn't list them: the caption beside the bar says the count.
  // `words`: the bar in words as the engine sends them (the Library strip's `by_quality_text`; null: the bar is
  // empty), for its tooltip and VoiceOver; without it the bar words its own segments (`barTitle`).
  let { by_quality, height = 6, legend = false, waiting = 0, words }: {
    by_quality: ByQuality | null; height?: 4 | 6; legend?: boolean; waiting?: number; words?: string | null;
  } = $props();
  const parts = $derived(by_quality ? barParts(by_quality, waiting) : []);
  const title = $derived(words ?? barTitle(parts));
</script>

<div class="qbar" class:wait={!by_quality} style:height="{height}px" role="img"
  aria-label={by_quality ? title || 'No tracks' : 'Loading'} title={title || undefined}>
  {#each parts as p (p.key)}
    <span class={p.key} style:width="{p.pct}%" data-test={p.key === 'waiting' ? 'quality-bar-waiting' : undefined}></span>
  {/each}
</div>
{#if legend}
  <div class="legend">
    {#if by_quality}
      {#each QUALITIES as q (q)}
        {#if by_quality[q]}<span><i class={q}></i>{by_quality[q]} {QUALITY_NAMES[q]}</span>{/if}
      {/each}
    {:else}<span class="wait line">&nbsp;</span>{/if}
  </div>
{/if}

<style>
  .qbar { display: flex; width: 100%; border-radius: 3px; overflow: hidden; background: var(--bg-inset); }
  .qbar span { display: block; height: 100%; }
  .lossless { background: var(--q-lossless-bar); }
  .good_lossy { background: var(--q-good-bar); }
  .weak, .missing { background: var(--q-weak-bar); }
  .fake { background: var(--q-fake-bar); }
  .missing { opacity: .55; }
  /* no fill of its own: the bar's empty track shows through the dashed outline, as an empty cover's place does. The
     dashes take the quietest text grey, not the cover's control line: on a 6 px bar that line's 1 px dashes merged
     with the track and read as nothing; this grey reads as "still to fill" yet stays under every filled colour */
  .qbar .waiting { box-sizing: border-box; background: transparent; border: var(--bw) dashed var(--text-label);
    border-radius: 0 3px 3px 0; }
  .legend { display: flex; flex-wrap: wrap; gap: var(--s-1) var(--s-3); margin-top: 6px; color: var(--text-muted);
    font-size: var(--fs-small); }
  .legend span { display: inline-flex; align-items: center; gap: 5px; }
  .wait { animation: dj-shimmer 1.6s ease-in-out infinite; }
  /* the waiting legend keeps its line's height but draws a cap-height pill (.7em of the legend's 12 px), the weight
     of the small muted text and dots it stands for; a full-line slab read heavier than the 6 px bar above it
     (final review fix B) */
  .line { width: 48%; position: relative; }
  .line::before { content: ''; position: absolute; left: 0; right: 0; top: 50%; height: .7em; transform: translateY(-50%);
    border-radius: var(--r-pill); background: var(--bg-inset); }
  .legend i { width: 7px; height: 7px; border-radius: var(--r-pill); display: inline-block; }
</style>

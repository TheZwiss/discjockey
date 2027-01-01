<script lang="ts">
  import type { Quality } from '../bridge/types';
  import Badge from './Badge.svelte';
  // `checked` false: an imported file whose sound isn't judged yet. Its quality is only the codec's guess, so the badge
  // is neutral (no quality colour, no kHz) and says so; the colours come back when the sound check has run.
  // `titled` false: no hover words of its own (the ↑ badge's Tip "Upgrade ready", "Not checked"'s title), where a Tip
  // already says it (TrackHead's state line: its word, or the badge's Tip when the word is hidden), so one hover never
  // shows two tooltips. The ↑ is a badge like the one beside it, never in a wrapper of its own: the two share top and
  // bottom.
  // The ↑ alone reads "up arrow", and its Tip describes it only while it is open (the badge takes no focus): "Upgrade
  // ready" stands beside it for VoiceOver, titled or not, since hidden words are no second tooltip.
  let { quality, label, upgrade = false, checked = true, titled = true }: { quality: Quality; label: string;
    upgrade?: boolean; checked?: boolean; titled?: boolean } = $props();
</script>

{#if checked}
  <span class="qb"><Badge tone={quality} text={label} />{#if upgrade}<Badge tone="accent" text="↑"
      tip={titled ? 'Upgrade ready' : null} /><span class="sr-only">Upgrade ready</span>{/if}</span>
{:else}
  <span class="qb" title={titled ? "The sound hasn't been checked yet" : undefined} data-test="not-checked"><Badge tone="muted"
      text="Not checked" /></span>
{/if}

<style>
  /* `relative`: holds the `.sr-only` words, which would otherwise be placed against the page */
  .qb { position: relative; display: inline-flex; gap: var(--s-1); align-items: center; }
</style>

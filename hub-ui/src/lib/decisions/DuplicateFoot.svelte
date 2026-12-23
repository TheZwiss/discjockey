<script lang="ts">
  // "Which file stays?"'s foot, the same in To-do's and the Library's details: the one filled button names the result
  // with the engine's words (the picked file's `keep_text`, or the group's `keep_all_text`; off with "Choose the file
  // that stays" until a pick), and under a picked file the line says the others aren't deleted. Its flow is the one
  // DuplicateChoice picks in.
  import type { DuplicateItem } from '$lib/bridge/types';
  import { Hint, WriteButton } from '$lib/components';
  import type { DuplicateFlow } from './flows.svelte';

  let { item, flow }: { item: DuplicateItem; flow: DuplicateFlow } = $props();

  const g = $derived(item.pair);
  const pick = $derived(flow.pick(g));
  const kept = $derived(g.files.find((f) => f.file_id === pick));
  const off = $derived(pick !== 'all' && !kept);
</script>

<WriteButton variant="filled" wide busy={flow.busy} disabled={off} onclick={() => void flow.keep(g, pick)}
  data-test="duplicates-keep">{pick === 'all' ? g.keep_all_text : kept?.keep_text ?? 'Choose the file that stays'}</WriteButton>
{#if kept}<div class="centered"><Hint text="Not deleted: kept in Superseded/" wrap data-test="duplicates-hint" /></div>{/if}

<style>
  .centered :global(.hint) { text-align: center; }
</style>

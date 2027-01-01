<script lang="ts">
  // One to-do in the list: cover · name over its second line · quality badge (or the AwayTag of a file that is away) ·
  // a fixed slot for UPGRADE / FREE / HIDDEN, so every badge ends at one x down the whole list. The name, second line,
  // badge, dimming and key are the engine's, drawn as sent; a batch is named by what it did and its tooltip lists its
  // tracks, every other row's is its name and why it is dimmed, as in the Library; VoiceOver hears that reason after the
  // second line.
  import { AwayTag, Badge, Cover, ListRow } from '$lib/components';
  import { isBatch, type TodoItem } from '$lib/bridge/types';
  import { titleLines } from '$lib/format';

  let { item, selected, multi, reveal, onclick }: {
    item: TodoItem; selected: boolean; multi: boolean; reveal: boolean; onclick: (e: MouseEvent) => void;
  } = $props();
  const batch = $derived(isBatch(item) ? item.batch : null);
</script>

<!-- a batch's row: the first track's cover -->
{#snippet lead()}<Cover url={item.cover_url} seed={batch?.tracks[0]?.track_id ?? item.track_id} size={28} />{/snippet}
{#snippet name()}{item.name}{/snippet}
{#snippet sub()}<span class="why">{item.sub}{#if item.dim_text}<span class="sr-only">, {item.dim_text}</span>{/if}</span>{/snippet}
{#snippet trailing()}
  {#if item.away}<AwayTag away={item.away} test="todo-away" />{:else}<Badge tone={item.badge.tone} text={item.badge.text} />{/if}
  <span class="act">{#if item.hidden}<Badge tone="muted" text="HIDDEN" />{:else if item.upgrade_ready}<Badge tone="lossless"
    text="UPGRADE" />{:else if item.free}<span title="The artist gives it away for free"><Badge tone="accent"
    text="FREE" /></span>{/if}</span>
{/snippet}

<ListRow item={item.track_id} {lead} {name} {sub} {trailing} {selected} {multi} {reveal} {onclick} pick off={item.dim}
  title={batch ? batch.tip_text : titleLines(item.name, item.dim_text)}
  test="todo-row" data-key={item.item_key} data-track={item.track_id} data-batch={batch?.id} />

<style>
  /* the containing block of the absolute `.sr-only`: without one it is placed against the page and stretches it far
     down a long list */
  .why { position: relative; }
  /* the badge's slot after it: 64 px fits UPGRADE, the widest, so every quality badge ends at one x */
  .act { display: inline-flex; justify-content: flex-end; min-width: var(--w-row-action); }
</style>

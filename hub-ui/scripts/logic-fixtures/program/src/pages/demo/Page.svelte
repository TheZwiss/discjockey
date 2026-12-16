<script module lang="ts">
  import type { Page as PageData, Row } from '$lib/bridge/types';

  export const rowName = (r: Row): string => r.name;
  export const firstRow = (p: PageData): Row => p.rows[0];
</script>

<script lang="ts">
  import { onMount } from 'svelte';
  import { view } from '$lib/view';
  import { rowTitle } from '$lib/model';
  import { Flow } from '$lib/flow.svelte';
  import Badge from './Badge.svelte';

  let { page, row }: { page: PageData; row: Row } = $props();
  let open = $state(view(false, 'open_panel'));
  let picked = $state.raw(view<Row | null>(null, 'selection'));
  const flow = new Flow(row);
  const doubled = $derived(page.count * 2);

  function toggle() {
    open = !open;
    picked = row;
  }
  export function reset() {
    picked = flow.sel;
  }
  function act(node: Element, w: number) {
    void node;
    void w;
  }
  $effect(() => {
    document.title = page.title;
  });
  onMount(() => {
    console.log(page.rows.length);
  });
  if (doubled > 6) {
    open = true;
  }
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'x' && row.off) toggle(); }} />

<p>{row.name}</p>
<p title="by {row.name} on {page.title}">mixed</p>
<span data-id={row.id}>attribute</span>
<Badge tone={row.tone} />
<Badge {...row} />
<span {...{ title: row.name }}>spread</span>
<button onclick={() => toggle()}>handler</button>
<button on:click={toggle}>legacy</button>
<span class:dim={row.off}>class</span>
<span style:width="{row.w}px">style</span>
{#if row.off}
  <i>off</i>
{:else if page.count > 2}
  <i>many</i>
{:else}
  <i>few</i>
{/if}
{#each page.rows as r, i (r.id)}
  {@const big = r.w * 2}
  <li>{r.name} {i} {big}</li>
{/each}
{#snippet cell(c: Row)}
  <b>{c.name}</b>
{/snippet}
{@render cell(row)}
<input bind:value={row.name} />
<input bind:value={() => row.name, (v) => (row.name = v)} />
<div use:act={row.w}>action</div>
{@html row.name}
<p>{rowTitle(
  row,
)}</p>
<p>{open} {picked?.id}</p>

<script lang="ts">
  import { view } from '$lib/view';
  import type { Page } from '$lib/bridge/types';
  let { p }: { p: Page } = $props();
  let sel = $state(view<string | null>(null, 'selection'));
  let open = $state(view(new Set<string>(), 'open_panel'));
  let idx = $state(view(0, 'selection'));
</script>

{#each p.rows as r (r.id)}
  {#if sel === r.id}<i>sel</i>{/if}
  <b class:picked={open.has(r.id)} onclick={() => open.add(r.id)}>x</b>
{/each}
<p>{p.rows[idx].name}</p>

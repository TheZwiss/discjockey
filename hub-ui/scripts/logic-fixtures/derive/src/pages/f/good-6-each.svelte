<script lang="ts">
  import type { Page } from '$lib/bridge/types';
  let { p }: { p: Page } = $props();
</script>

{#each p.rows ?? [] as x (x.id)}
  <i>{x.name}</i>
{/each}
{#each p.rows as x, i (i)}
  <i>{x.name}</i>
{/each}

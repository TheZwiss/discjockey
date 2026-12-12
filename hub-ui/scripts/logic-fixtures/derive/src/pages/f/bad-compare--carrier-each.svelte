<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

{#each r.sizes as s}
  {#if s > 0}<i>size</i>{/if}
{/each}

<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
  const lim = $derived.by(() => r.limit);
</script>

{#if lim > 3}<i>big</i>{/if}

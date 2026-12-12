<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

{#if r.n < 3}<i>few</i>{/if}

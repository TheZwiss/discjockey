<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

{#if r.n}<i>some</i>{/if}

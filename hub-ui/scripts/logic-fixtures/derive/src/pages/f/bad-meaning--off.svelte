<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  import Part from './part-listrow.svelte';
  let { r }: { r: Row } = $props();
</script>

<Part off={r.on ? true : false} name={r.name} />

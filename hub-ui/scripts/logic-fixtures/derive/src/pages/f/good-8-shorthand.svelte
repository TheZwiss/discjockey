<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  import PartRow from './part-row.svelte';
  let { r }: { r: Row } = $props();
</script>

<PartRow {r} />

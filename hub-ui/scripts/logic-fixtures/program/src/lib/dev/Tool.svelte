<script lang="ts">
  import type { Row } from '$lib/bridge/types';

  let { row }: { row: Row } = $props();
</script>

<p>{row.name}</p>

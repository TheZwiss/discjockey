<script lang="ts">
  import type { Page } from '$lib/bridge/types';
  let { p }: { p: Page } = $props();
</script>

<p>{p.rows.length}</p>

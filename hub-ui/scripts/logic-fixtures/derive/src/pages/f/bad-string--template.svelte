<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

<p title={`${r.n} of ${r.limit}`}>x</p>

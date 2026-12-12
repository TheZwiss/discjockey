<script lang="ts">
  import { view } from '$lib/view';
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
  const shown = $derived(view(r.n, 'layout'));
</script>

<p>{shown}</p>

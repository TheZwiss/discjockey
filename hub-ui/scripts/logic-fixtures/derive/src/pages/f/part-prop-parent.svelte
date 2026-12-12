<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  import Child from './bad-compare--carrier-prop.svelte';
  let { r }: { r: Row } = $props();
</script>

<Child left={r.limit} />

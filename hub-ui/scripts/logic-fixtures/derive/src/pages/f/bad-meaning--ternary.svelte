<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  import Part from './part-badge.svelte';
  let { r }: { r: Row } = $props();
</script>

<Part tone={r.off ? 'bad' : 'good'} name="x" />

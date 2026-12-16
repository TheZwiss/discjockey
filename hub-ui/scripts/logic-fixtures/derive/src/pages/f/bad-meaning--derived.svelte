<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  import Part from './part-badge.svelte';
  let { r }: { r: Row } = $props();
  const t = $derived(r.state === 'a' ? 'good' : 'bad');
</script>

<Part tone={t} name="x" />

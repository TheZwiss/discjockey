<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  import Part from './part-badge.svelte';
  import ListPart from './part-listrow.svelte';
  let { r }: { r: Row } = $props();
</script>

<Part tone={r.tone} dim={r.off} badge={r.badge ?? null} name={r.name} />
<ListPart off={r.off} name={r.name} />
<span class:dim={r.off}>dim</span>

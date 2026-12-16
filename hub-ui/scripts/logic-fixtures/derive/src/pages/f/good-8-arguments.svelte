<script lang="ts">
  import { api } from '$lib/bridge/client';
  import type { Row } from '$lib/bridge/types';
  import Part from './part-badge.svelte';
  let { r }: { r: Row } = $props();
  function label(x: Row): string {
    return x.name;
  }
</script>

<button onclick={() => api.save(r.id, [r.n, { x: r.name }])}>save</button>
<Part tone={r.tone} name={r.name} />
<p>{label(r)}</p>

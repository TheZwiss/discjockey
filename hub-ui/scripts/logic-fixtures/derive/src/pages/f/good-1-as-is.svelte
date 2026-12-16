<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

<p>{r.name}</p>
<p title={r.note}>note</p>
<p title="x {r.name}">mixed</p>
{@html r.name}
<input bind:value={r.name} />

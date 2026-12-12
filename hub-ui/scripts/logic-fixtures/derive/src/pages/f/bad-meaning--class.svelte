<script lang="ts">
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

<span class:dim={!r.on}>x</span>

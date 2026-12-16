<script lang="ts">
  import { duration, parts, plural } from '$lib/format';
  import type { Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

<p>{duration(r.n)} {plural(r.n, 'day')} {parts(r.n).unit}</p>

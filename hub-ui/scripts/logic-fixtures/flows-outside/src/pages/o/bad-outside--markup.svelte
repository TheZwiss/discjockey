<script lang="ts">
  import { api } from '$lib/bridge/client';
</script>

{#await Promise.all([api.save(), api.start()]) then r}
  <p>{r.length}</p>
{/await}

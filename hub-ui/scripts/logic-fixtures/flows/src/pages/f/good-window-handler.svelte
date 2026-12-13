<script lang="ts">
  import { api } from '$lib/bridge/client';
</script>

<svelte:window onkeydown={() => api.save()} />

<script lang="ts">
  import { api } from '$lib/bridge/client';
</script>

<svelte:window
  onkeydown={async () => {
    await api.save();
    await api.start();
  }} />

<script>
  import { api } from '$lib/bridge/client';
</script>

<button
  on:click={async () => {
    await api.save();
    await api.start();
  }}>both</button>

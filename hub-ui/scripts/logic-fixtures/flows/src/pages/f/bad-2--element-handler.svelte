<script lang="ts">
  import { api } from '$lib/bridge/client';
</script>

<button
  onclick={async () => {
    await api.save();
    await api.start();
  }}>both</button>

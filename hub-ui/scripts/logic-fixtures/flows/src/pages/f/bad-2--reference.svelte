<script lang="ts">
  import { api } from '$lib/bridge/client';
  async function both() {
    await api.save();
    await api.start();
  }
</script>

<button onclick={both}>both</button>

<script lang="ts">
  import { api } from '$lib/bridge/client';
  async function one() {
    await api.save();
  }
</script>

<button onclick={one}>save</button>

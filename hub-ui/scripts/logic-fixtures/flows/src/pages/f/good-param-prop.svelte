<script lang="ts">
  import { api } from '$lib/bridge/client';
  let { onpick }: { onpick: () => void } = $props();
  async function pick() {
    await api.save();
    onpick();
  }
</script>

<button onclick={pick}>pick</button>

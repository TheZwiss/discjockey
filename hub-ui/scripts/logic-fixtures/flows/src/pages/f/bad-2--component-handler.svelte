<script lang="ts">
  import { api } from '$lib/bridge/client';
  import Child from './part-Child.svelte';
</script>

<Child
  onpick={async () => {
    await api.save();
    await api.start();
  }} />

<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '$lib/bridge/client';
  onMount(() => {
    void api.save();
    void api.start();
  });
</script>

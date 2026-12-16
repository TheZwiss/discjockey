<script lang="ts">
  import { api } from '$lib/bridge/client';
  import Child from './part-Child.svelte';
  let open = false;
</script>

<Child bind:open={() => open, (v) => { open = v; void api.save(); void api.start(); }} />

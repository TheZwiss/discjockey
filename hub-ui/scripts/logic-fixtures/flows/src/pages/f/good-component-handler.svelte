<script lang="ts">
  import { api } from '$lib/bridge/client';
  import Child from './part-Child.svelte';
</script>

<Child onpick={() => api.save()} />

<script>
  import { api } from '$lib/bridge/client';
</script>

<button on:click={() => api.save()}>save</button>

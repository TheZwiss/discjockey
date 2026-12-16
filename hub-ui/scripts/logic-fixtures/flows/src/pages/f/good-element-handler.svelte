<script lang="ts">
  import { api } from '$lib/bridge/client';
</script>

<button onclick={() => api.save()}>save</button>

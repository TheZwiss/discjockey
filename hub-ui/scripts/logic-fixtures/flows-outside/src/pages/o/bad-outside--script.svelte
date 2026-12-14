<script lang="ts">
  import { api } from '$lib/bridge/client';

  await api.save();
  await api.start();
</script>

<p>top level</p>

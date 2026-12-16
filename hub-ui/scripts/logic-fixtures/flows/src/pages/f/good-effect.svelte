<script lang="ts">
  import { api } from '$lib/bridge/client';
  $effect(() => {
    void api.save();
  });
</script>

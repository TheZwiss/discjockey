<script lang="ts">
  let { tone = 'good', dim = false }: { tone?: string; dim?: boolean } = $props();
</script>

<span class:dim>{tone}</span>

<script lang="ts">
  let { tone = 'good', dim = false }: { tone?: string; dim?: boolean } = $props();
  $effect.pre(() => {
    document.title = tone;
  });
</script>

<span class:dim>{tone}</span>

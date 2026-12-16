<script lang="ts">
  let { tone, dim = false, badge = null, name }: { tone: 'good' | 'bad'; dim?: boolean; badge?: string | null; name: string } = $props();
  void dim;
  void badge;
</script>

<span data-tone={tone}>{name}</span>

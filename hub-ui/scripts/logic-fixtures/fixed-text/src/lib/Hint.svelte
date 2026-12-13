<script lang="ts">
  let { text = '', tone = 'muted' }: { text?: string; tone?: string } = $props();
</script>
<span data-tone={tone}>{text}</span>

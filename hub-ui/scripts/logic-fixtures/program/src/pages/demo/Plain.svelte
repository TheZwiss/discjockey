<script lang="ts">
  type Local = { id: number; name: string };

  let { label, count }: { label: string; count: number } = $props();
  const local: Local = { id: 1, name: 'x' };
  const twice = $derived(count * 2);
</script>

<p title={label}>{label} {count} {local.name} {twice}</p>

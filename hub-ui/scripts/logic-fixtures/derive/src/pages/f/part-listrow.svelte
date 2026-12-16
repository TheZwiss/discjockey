<script lang="ts">
  let { off, name }: { off?: boolean; name: string } = $props();
</script>

<span class:off data-dim={off}>{name}</span>

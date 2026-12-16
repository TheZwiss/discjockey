<script lang="ts">
  import Badge from '../../lib/components/Badge.svelte';

  let { tone } = $props();
  tone = 'x';
</script>

<Badge {tone} />

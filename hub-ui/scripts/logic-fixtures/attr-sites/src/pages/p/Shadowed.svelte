<script lang="ts">
  import Badge from '../../lib/components/Badge.svelte';

  let { tone, xs } = $props();
</script>

{#each xs as tone}
  <Badge {tone} />
{/each}
<Badge {tone} />

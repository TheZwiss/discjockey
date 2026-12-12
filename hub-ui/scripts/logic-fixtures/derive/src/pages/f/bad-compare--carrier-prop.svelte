<script lang="ts">
  let { left }: { left: number } = $props();
</script>

{#if left > 0}<i>left</i>{/if}

<script lang="ts">
  let { onpick, open = $bindable(false) }: { onpick?: () => void; open?: boolean } = $props();
</script>

<button onclick={() => onpick?.()}>pick</button>
{#if open}<i>open</i>{/if}

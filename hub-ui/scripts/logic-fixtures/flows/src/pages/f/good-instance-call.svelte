<script lang="ts">
  import { flow } from '$lib/good-class-field.svelte';
</script>

<button onclick={flow.add}>add</button>
<button onclick={() => flow.add()}>again</button>

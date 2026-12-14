<script lang="ts">
  import Inner from './Inner.svelte';
  import StatusMark from './StatusMark.svelte';

  let { tone: toneProp } = $props();
</script>

<Inner tone={toneProp} />
<StatusMark tone="warn" />
<span data-tone={toneProp}>box</span>

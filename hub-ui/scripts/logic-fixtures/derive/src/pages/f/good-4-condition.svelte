<script lang="ts">
  import { isA, type Row } from '$lib/bridge/types';
  let { r }: { r: Row } = $props();
</script>

{#if r.off}
  <i>off</i>
{:else if r.note == null}
  <i>none</i>
{/if}
{#if r.state === 'a'}<i>a</i>{/if}
{#if !r.note}<i>no note</i>{/if}
{#if isA(r)}<i>guard</i>{/if}
<span class:sel={r.on}>class</span>

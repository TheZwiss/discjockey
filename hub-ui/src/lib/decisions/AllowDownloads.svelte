<script lang="ts">
  // "Allow downloads" in a song's details, the same in To-do's and the Library's: the way off Never download for a song
  // that has a file (the Sync page lists only the songs it would download). The engine offers it (`actions`) beside
  // whatever else the foot holds (a check, a parked upgrade, a duplicate group, the song's own buttons), so each panel
  // draws it under all of them, never as the filled button. A panel keys it by its song, so a press spins only there.
  import type { Action } from '$lib/bridge/types';
  import { WriteButton } from '$lib/components';
  import { AllowFlow } from './flows.svelte';

  let { track_id, actions }: { track_id: string; actions: Action[] } = $props();

  const flow = new AllowFlow();
</script>

{#each actions as a (a.id)}
  {#if a.id === 'never_download'}
    <WriteButton wide busy={flow.busy} onclick={() => flow.run(track_id)} data-test="allow-downloads">
      {a.label}</WriteButton>
  {/if}
{/each}

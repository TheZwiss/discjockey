<script lang="ts">
  // "Allow downloads" for a song, the same in To-do's details, the Library's and the "Wrong song?" dialog: the way off
  // Never download for a song that has a file (the Sync page lists only the songs it would download). The engine offers
  // it (`actions`) beside whatever else stands there (a check, a parked upgrade, a duplicate group, the song's own
  // buttons), so each panel draws it under all of them, never as the filled button. A panel keys it by its song, so a
  // press spins only there. `compact`: small and at its own width, for beside a reason line (the dialog). The button goes
  // once it has run: `then` names what takes the focus it leaves behind (the dialog: "None of these", which it made
  // possible; a panel: the list its song is selected in).
  import type { Action } from '$lib/bridge/types';
  import { WriteButton } from '$lib/components';
  import { refocus } from '$lib/focus';
  import { AllowFlow } from './flows.svelte';

  let { track_id, actions, compact = false, then }:
    { track_id: string; actions: Action[]; compact?: boolean; then?: () => HTMLElement | null | undefined } = $props();

  const flow = new AllowFlow();

  /** On the button's box: the focus is handed on when it is taken away. */
  function handsOn(_: HTMLElement) {
    return { destroy() { if (then) void refocus(then); } };
  }
</script>

{#each actions as a (a.id)}
  {#if a.id === 'never_download'}
    <span class="box" use:handsOn>
      <WriteButton wide={!compact} size={compact ? 'sm' : 'md'} busy={flow.busy} onclick={() => flow.run(track_id)} data-test="allow-downloads">
        {a.label}</WriteButton>
    </span>
  {/if}
{/each}

<style>
  .box { display: contents; }   /* only there for the action: the button sits as if alone */
</style>

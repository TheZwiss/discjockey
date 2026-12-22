<script lang="ts">
  // The files the import couldn't read (plan library stage 4, W6), shared by Settings → Watched folders and Setup:
  // a foldable list headed with the engine's `label` ("Couldn't read (3)"); each row the file's name (MiddleText: a long
  // one gives way in its middle, so its end shows) over "{where} · {reason}" (the engine's `where_text`: the folder
  // relative to its watched folder, or that folder's name at its root; the title is the file's name already), wrapping between words only,
  // since the reason must be read whole; "Tried again at the next import." closes the list (beside the label it cut the label short
  // in a 320 px panel). Open while it is short, folded once it
  // would push the rest away (it sits in a Panel's `after`, which never shrinks). Nothing to show: nothing rendered
  // (the engine sends the label only with files, so a label always has rows).
  import type { UnreadableFile } from '$lib/bridge/types';
  import Hint from './Hint.svelte';
  import ListRow from './ListRow.svelte';
  import MiddleText from './MiddleText.svelte';
  import StatusMark from './StatusMark.svelte';
  import Surface from './Surface.svelte';

  /** up to this many rows the list starts open */
  const OPEN_UP_TO = 5;

  let { files, label, test = 'unreadable' }: { files: UnreadableFile[]; /** `WatchedFolders.unreadable_text` */ label: string | null;
    test?: string } = $props();
</script>

{#if label}
  <Surface kind="list" {label} foldable
    open={files.length <= OPEN_UP_TO} tone="warn" style="--row-cols: 16px minmax(0, 1fr)" data-test={test}>
    {#each files as u (u.path)}
      <ListRow wrap title={u.path}>
        {#snippet lead()}<StatusMark tone="warn" />{/snippet}
        {#snippet name()}<MiddleText text={u.name} />{/snippet}
        {#snippet sub()}<span class="sub">{u.where_text} · {u.reason}</span>{/snippet}
      </ListRow>
    {/each}
    <div class="foot"><Hint text="Tried again at the next import." /></div>
  </Surface>
{/if}

<style>
  /* only between words: a long folder name is cut by the row, never broken mid-word */
  .sub { overflow-wrap: normal; word-break: normal; }
  .foot { display: flex; align-items: center; min-height: var(--h-list-row); padding: 0 var(--s-4); min-width: 0; }
</style>

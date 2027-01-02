<script lang="ts">
  // The one confirm dialog (confirm.ts), mounted once in App.svelte. Under the body: `files`, the things the question is
  // about (Move to Trash's files), as a list of name and place with a fixed height of four rows and a half, so a dozen
  // files scroll inside it with faded ends and the dialog keeps its buttons in view; then `note`, a warn NoteCard right
  // above the buttons, where the person decides (the rekordbox note). The confirm button is `primary` (the page under the
  // dialog keeps its own filled button) and has the focus; a `danger` one is red and does not: Cancel has it, so a Return
  // held or typed twice can't confirm what can't be undone. Cancel is `secondary`. Every word is the caller's.
  import Dialog from './Dialog.svelte';
  import Button from './Button.svelte';
  import ListRow from './ListRow.svelte';
  import NoteCard from './NoteCard.svelte';
  import Surface from './Surface.svelte';
  import { titleLines } from '$lib/format';
  import { answerConfirm, confirmRequest } from './confirm';
  let open = $state(false);
  $effect(() => { open = !!$confirmRequest; });
  // The file list scrolls inside a clipped region: it takes Tab (so the arrow keys scroll it) and has a name for VoiceOver,
  // the dialog's own question ("Move 12 files to the Trash?"), which also says how many files it holds.
  let listEl = $state<HTMLElement | null>(null);
  $effect(() => {
    if (!listEl) return;
    listEl.tabIndex = 0;
    listEl.setAttribute('role', 'region');
    listEl.setAttribute('aria-label', $confirmRequest?.title ?? '');
  });
</script>

{#if $confirmRequest}
  {@const c = $confirmRequest}
  <Dialog bind:open title={c.title} onclose={() => answerConfirm(false)}>
    {#if c.body}<p class="body">{c.body}</p>{/if}
    {#if c.files?.length}
      <Surface kind="list" fade bind:scroller={listEl} class="confirm-items" style="--row-cols: minmax(0, 1fr)" data-test="confirm-items">
        {#each c.files as it, i (i)}
          <ListRow title={titleLines(it.name, it.place)} test="confirm-item">
            {#snippet name()}{it.name}{/snippet}
            {#snippet sub()}{it.place}{/snippet}
          </ListRow>
        {/each}
      </Surface>
    {/if}
    {#if c.note}<NoteCard tone="warn" title={c.note.title} data-test="confirm-note">{c.note.text}</NoteCard>{/if}
    {#snippet footer()}
      <Button variant="secondary" onclick={() => answerConfirm(false)} data-test="confirm-cancel">Cancel</Button>
      <!-- without `data-autofocus` the Dialog focuses the footer's first button, Cancel -->
      <Button variant={c.tone === 'danger' ? 'danger' : 'primary'} onclick={() => answerConfirm(true)}
        data-autofocus={c.tone === 'danger' ? undefined : true}
        data-test="confirm-yes">{c.confirm_label ?? 'OK'}</Button>
    {/snippet}
  </Dialog>
{/if}

<style>
  .body { color: var(--text-muted); }
  /* four and a half two-line rows (the half says there is more), as WatchedFolderList caps its list: the head-less
     list's rows, their rules and its two borders. It never shrinks: the dialog's body scrolls before the list is cut */
  :global(.surface.confirm-items) { flex-shrink: 0; max-height: calc(4.5 * var(--h-list-row-tall) + 6 * var(--bw)); }
  /* the list is clipped by its Surface: the focus ring stays inside it */
  :global(.surface.confirm-items .rows:focus-visible) { outline-offset: -2px; }
</style>

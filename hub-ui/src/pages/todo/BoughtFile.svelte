<script lang="ts">
  // The bought file (drag and drop, spec §6.6). Python handles the drop on the whole document; this zone reacts to
  // FileDropped: add the file (by its path) to the open track, show macOS's refusal inline (a drop with nothing selected is
  // toasted by the shell). While the engine blocks the action (the song's drive is away) the zone says why and takes no
  // file, and a drop anywhere on the window is answered with the same words.
  import type { Action, TrackDetail } from '$lib/bridge/types';
  import { api, runJob } from '$lib/bridge/client';
  import { onEvent } from '$lib/bridge/events';
  import { artistTitle } from '$lib/format';
  import { Button, DropZone } from '$lib/components';
  import { get } from 'svelte/store';
  import { dragging, dropTarget } from '$lib/stores/drag';
  import { toasts } from '$lib/stores/toasts';
  import { canRetryAdd, dropDecision } from './todoModel';

  let { track, action }: { track: TrackDetail; action: Action } = $props();
  let busy = $state(false);
  let error = $state<string | null>(null);
  let fileName = $state<string | null>(null);
  let filePath = $state<string | null>(null);  // the dropped file's path, kept for "Add … again"
  let canRetry = $state(false);     // the add was refused (e.g. busy): the path is kept, so try again

  $effect(() => onEvent((e) => {
    if (e.type !== 'FileDropped' || busy) return;
    const d = dropDecision(e, get(dropTarget), track.track_id, action.blocked_text);
    if (d.do === 'blocked') toasts.show({ tone: 'problem', title: "Can't add this file.", body: d.text });
    else if (d.do === 'message') { error = d.text; fileName = e.name; canRetry = false; }
    else if (d.do === 'add' && e.path) { fileName = e.name; filePath = e.path; void add(); }
  }));

  async function add() {
    if (!filePath) return;
    error = null; canRetry = false; busy = true;
    const o = await runJob(api.add_bought_file(track.track_id, filePath, track.rev), { quiet: true });
    busy = false;
    if (o.ok) { fileName = null; filePath = null; return; }      // success toast from runJob; the page re-fetches
    error = o.message; canRetry = canRetryAdd(o);
  }
  const zone = $derived(busy ? 'busy' : action.blocked_text ? 'blocked' : $dragging ? 'dragging' : error ? 'refused' : 'idle');
</script>

<div class="bought" data-test="bought-file" data-state={zone}>
  <DropZone trackName={artistTitle(track.artist, track.title)} expectedName={track.bought_name_text}
    note={track.bought_deletes_text} {busy} {error} {fileName} blocked={action.blocked_text} />
  {#if canRetry && error && !busy && !action.blocked_text}
    <Button size="sm" onclick={add} data-test="add-again">Add {fileName ?? 'the file'} again</Button>
  {/if}
</div>

<style>
  .bought { display: flex; flex-direction: column; gap: var(--s-2); align-items: flex-start; }
  .bought > :global(:first-child) { align-self: stretch; }
</style>

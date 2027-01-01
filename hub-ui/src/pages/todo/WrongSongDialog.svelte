<script lang="ts">
  // "Wrong song?" / "Find a version" dialog (Task 67 part B, spec §6.6): candidates with ▶ preview, Use this,
  // Use link, None of these; the download's progress while a use job runs (the dialog can't be closed then). It follows
  // its song: a change to the library reads it again, so its buttons and what they send are never yesterday's, and a
  // change of what the list marks searches again.
  import { untrack } from 'svelte';
  import type { TrackDetail } from '$lib/bridge/types';
  import { Button, Dialog, Hint, ProblemCard, ProgressBar, Spinner, TextField, WriteButton } from '$lib/components';
  import AllowDownloads from '$lib/decisions/AllowDownloads.svelte';
  import { artistTitle, duration } from '$lib/format';
  import { filesVersion, networkReadsAllowed } from '$lib/stores/hub';
  import { run } from '$lib/stores/run';
  import { NOTHING_FOUND, SEARCHING, SEARCH_BLOCKED, lengthText, progressText, progressValue } from './candidates';
  import { VersionsFlow } from './versionsFlow.svelte';

  let { track, onclose, flow = new VersionsFlow(() => track) }:
    { track: TrackDetail; onclose: () => void; flow?: VersionsFlow } = $props();

  let open = $state(true);
  const song = $derived(flow.song);
  const blocked = $derived(!$networkReadsAllowed);
  const songLength = $derived(flow.res?.track_duration_s ?? song.duration_s);   // null: nobody knows it
  const mine = $derived(flow.job === 'use' || flow.job === 'link'
    ? $run.job_track_id === song.track_id && ($run.job_kind === 'use_candidate' || $run.job_kind === 'use_link')
    : false);

  $effect(() => {
    const allowed = $networkReadsAllowed;
    untrack(() => flow.searchWhen(allowed));
  });
  $effect(() => {
    const version = $filesVersion;
    untrack(() => flow.rereadWhenChanged(version));
  });
  $effect(() => () => flow.leave());

  let root = $state<HTMLElement>();
  const noneOfThese = () => root?.querySelector<HTMLElement>('[data-test="none-of-these"]');

  function close() { flow.hush(); onclose(); }
  /** A download or decision that ended well closes the dialog. */
  async function closeAfter(ended: Promise<boolean>) {
    if (await ended) { open = false; close(); }
  }
</script>

{#snippet searchProblem()}
  {#if flow.problem}
    <div data-test="search-problem"><ProblemCard alert kind={flow.problem.kind} said={flow.problem.said}
        onretry={() => flow.search()} compact /></div>
  {/if}
{/snippet}

<Dialog bind:open title="Pick another version: {artistTitle(song.artist, song.title)}" width={760}
  busy={flow.job !== null} onclose={close}>
  <div class="body" bind:this={root} data-test="wrong-song-dialog" data-track={song.track_id}>
    <p class="sub">{#if songLength !== null}This song: {duration(songLength)} · sorted{:else}Sorted{/if}
      by how well they match · ▶ plays a 20-second preview</p>

    {#if blocked && !flow.res}
      <p class="note" data-test="search-blocked">{SEARCH_BLOCKED}</p>
    {:else if flow.searching && !flow.res}
      <p class="loading" data-test="searching"><Spinner size={14} /> {SEARCHING}</p>
    {:else if flow.problem && !flow.res}
      {@render searchProblem()}
    {:else if flow.res}
      {#if blocked}<p class="note" data-test="search-blocked">{SEARCH_BLOCKED}</p>{/if}
      {@render searchProblem()}
      {#if flow.nothingListed}
        <p class="empty" data-test="no-candidates">{NOTHING_FOUND}</p>
      {:else}
        <div class="table" data-test="candidates" role="table" aria-label="Versions">
          <div class="row head" role="row">
            <span role="columnheader" aria-label="Preview"></span><span role="columnheader">Candidate</span>
            <span role="columnheader">Source</span><span role="columnheader">Length</span>
            <span role="columnheader">Match</span><span role="columnheader" aria-label="Use"></span>
          </div>
          {#each flow.shown as c (c.key)}
            {@const playing = flow.playingKey === c.key}
            <div class="row" class:cur={c.current} class:rejected={c.rejected} role="row" data-test="candidate"
              data-key={c.key}>
              <span class="play" role="cell">
                {#if c.can_preview}
                  <button type="button" class="pbtn"
                    aria-label="{playing ? 'Stop the preview' : 'Play a 20-second preview'} of {c.title} from {c.source_name}"
                    disabled={(blocked && !playing) || flow.job !== null}
                    onclick={() => flow.preview(c)} data-test="preview">
                    {#if flow.previewKey === c.key}<Spinner size={10} />{:else if playing}❚❚{:else}▶{/if}
                  </button>
                {:else if c.no_preview_text}
                  <span class="pbtn off" role="img" title={c.no_preview_text} aria-label={c.no_preview_text}>▶</span>
                {/if}
              </span>
              <span class="cand" role="cell">
                <span class="title">{c.title}</span>
                <span class="second">{c.line_text}</span>
              </span>
              <span class="src" role="cell">{c.source_name}</span>
              <span class="fact tone-{c.length_tone}" role="cell">{lengthText(c)}</span>
              <span class="fact tone-{c.match_tone}" role="cell">{#if c.match_tone}{c.score} %{:else}–{/if}</span>
              <span class="use" role="cell">
                {#if c.can_use}
                  <WriteButton size="sm" busy={flow.usingKey === c.key} aria-label="Use this: {c.title} from {c.source_name}"
                    disabled={blocked || flow.searching || (flow.job !== null && flow.usingKey !== c.key)}
                    onclick={() => closeAfter(flow.use(c))} data-test="use-candidate">Use this</WriteButton>
                {/if}
              </span>
            </div>
          {/each}
        </div>
      {/if}
      {#each flow.res.notes as n}<p class="muted">{n}</p>{/each}
    {/if}

    {#if mine}
      <div class="progress" data-test="use-progress">
        <ProgressBar value={progressValue($run)} pace="live" label="Download progress" />
        <p class="muted">{progressText($run)}</p>
      </div>
    {/if}
    {#if flow.message}<p class="msg" role="alert" data-test="use-message">{flow.message}</p>{/if}

    <div class="link">
      <span class="muted">Or paste a link (YouTube / SoundCloud / Qobuz):</span>
      <div class="linkrow">
        <TextField bind:value={flow.link} placeholder="https://…" type="url" mono disabled={flow.job !== null}
          onenter={() => closeAfter(flow.useLink())} label="Link to another version" />
        <WriteButton size="sm" busy={flow.job === 'link'}
          disabled={!flow.link.trim() || (flow.job !== null && flow.job !== 'link')}
          onclick={() => closeAfter(flow.useLink())} data-test="use-link">Use link</WriteButton>
        <!-- the song's "None of these", when the engine offers it; blocked, it says why under the row, and beside that
             stands the way out of Never download, which the reason names -->
        {#each song.actions as a (a.id)}
          {#if a.id === 'reject_current'}
            <WriteButton size="sm" variant="secondary" busy={flow.job === 'none'} disabled={flow.noneOff(a)}
              aria-describedby={a.blocked_text ? 'none-why' : undefined} onclick={() => closeAfter(flow.none())}
              data-test="none-of-these">{a.label}</WriteButton>
            {#if a.blocked_text}
              <div class="why">
                <Hint id="none-why" text={a.blocked_text} wrap data-test="none-why" />
                <AllowDownloads track_id={song.track_id} actions={song.actions} compact then={noneOfThese} />
              </div>
            {/if}
          {/if}
        {/each}
      </div>
    </div>
  </div>
  {#snippet footer()}
    <Button onclick={() => { open = false; close(); }} disabled={flow.job !== null}>Close</Button>
  {/snippet}
</Dialog>

<style>
  /* it shrinks to the dialog's room, and the table takes what is left and scrolls: the link row never goes under the
     foot (F2-5) */
  .body { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; min-height: 0; }
  .sub, .muted { color: var(--text-muted); font-size: var(--fs-small); margin: 0; }
  .loading, .note, .empty { display: flex; align-items: center; gap: var(--s-2); color: var(--text-muted); margin: 0; }
  .table { display: flex; flex-direction: column; max-height: 360px; overflow-y: auto; }
  .row { display: grid; grid-template-columns: 24px minmax(0, 1fr) 82px 64px 56px 84px; gap: var(--s-2);
    align-items: center; padding: var(--s-2) var(--s-1); border-bottom: var(--bw) solid var(--line-row); }
  .row.head { color: var(--text-label); font-size: var(--fs-label); text-transform: uppercase; }
  .row.cur { background: var(--bg-inset); }
  .row.rejected .title, .row.rejected .second, .row.rejected .src, .row.rejected .fact {
    color: var(--text-dim); }
  .cand { display: flex; flex-direction: column; min-width: 0; }
  .title { color: var(--text-strong); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .second { color: var(--text-muted); font-size: var(--fs-small); overflow: hidden; text-overflow: ellipsis;
    white-space: nowrap; }
  .src, .fact { color: var(--text-muted); }
  .tone-good { color: var(--q-lossless); } .tone-warn { color: var(--q-good); }
  .pbtn { width: 20px; min-width: 20px; height: 20px; border-radius: 50%; border: var(--bw) solid var(--line-control);
    background: none; color: var(--text-muted); font-size: var(--fs-label); display: flex; align-items: center;
    justify-content: center; padding: 0; cursor: pointer; }
  .pbtn:hover:not(:disabled) { border-color: var(--line-control-hover); color: var(--text); }
  .pbtn:disabled, .pbtn.off { color: var(--text-disabled); cursor: default; }
  .use { display: flex; justify-content: flex-end; }
  .progress { display: flex; flex-direction: column; gap: var(--s-1); }
  .msg { color: var(--q-weak); margin: 0; }
  .link { display: flex; flex-direction: column; gap: var(--s-2); padding-top: var(--s-2); }
  .linkrow { display: flex; flex-wrap: wrap; gap: var(--s-2); align-items: center; }
  .linkrow > :global(:first-child) { flex: 1; min-width: 0; }
  .why { flex-basis: 100%; display: flex; gap: var(--s-3); align-items: center; justify-content: space-between; }
</style>

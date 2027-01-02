<script lang="ts">
  // Several upgrades selected (plan issue 33 stage B §6.2), the To-do panel while two or more items of Upgrade ready
  // are selected (or "Upgrade all" selected the group). One Panel in three phases, the way the Playlists moves panel
  // reads (MovesPanel: the number and its bar on top, the rows below, Stop in the foot):
  // - decide: the selected tracks as rows (fill: the one list of unknown length, scrolling in place), each saying how
  //   it goes under the picked way and dimmed where it stays; "In rekordbox" as the single panel's card
  //   (UpgradeWaysCard); what Same track does for them as the head's line; the foot's one filled button (Replace),
  //   Discard, and when a replace can be undone. All of it is the engine's dry run (`flow.previews`: both ways read at
  //   once): until the first answer the rows show without words and there are no buttons; while a later read is out
  //   the last answer stays drawn and the buttons wait; a failed read says why where the undo line stands;
  // - running: how many of how many with the track in work and its bar, the rows marked as they pass, Stop;
  // - ended (until the next pick): the number done in its words, a note when it ended early (stopped, rekordbox open,
  //   busy, refused) and the tracks not done with their reasons; Done, or Resume · k left / Try again.
  // The batch itself is the window's UpgradeBatchFlow, so its progress survives a pick of another row.
  import type { Outcome, TodoItem, UpgradePreviewItem } from '$lib/bridge/types';
  import {
    Button, Cover, Hint, ListRow, ListSection, NoteCard, ProgressBar, Spinner, StatCard, StatusMark, Surface, WriteButton,
  } from '$lib/components';
  import { onDestroy, untrack } from 'svelte';
  import { Panel } from '$lib/frames';
  import { writeBlockedReason } from '$lib/stores/hub';
  import {
    endGroups, endNote, endNoteSaysCount, endWords, focusAfterDrop, leftTitle, notDoneTitle, panelFocus, resumeLabel,
    runLabel, runUnit, selectedTitle, tracksSummary, upgradeRowWords, type RunRow, type Way,
  } from './decisionModel';
  import { refocus } from '$lib/focus';
  import { pickedWay, upgradeBatch, type UpgradeBatchFlow } from './flows.svelte';
  import UpgradeWaysCard from './UpgradeWaysCard.svelte';

  let { items, all, nameOf, ondrop, ondone, onact, flow = upgradeBatch }: {
    /** the selected items, in list order */
    items: TodoItem[];
    /** the selection is the whole group: Same track runs as Upgrade all */
    all: boolean;
    /** "Artist – Title" of an item */
    nameOf: (i: TodoItem) => string;
    /** ✕ on a row: leave it out of the selection */
    ondrop: (i: TodoItem) => void;
    /** Done: the end is put away, the page selects the group's first item */
    ondone: () => void;
    /** a batch starts from this panel (Replace, Discard, Resume, Try again): the page keeps the panel until the next pick */
    onact?: () => void;
    flow?: UpgradeBatchFlow;
  } = $props();

  const KEPT_FILES: Outcome = { tone: 'file', text: 'Your old files are kept in Superseded/' };
  let picked = $state<Way | null>(null);
  const view = $derived(flow.view);
  const blocked = $derived($writeBlockedReason);

  // the engine's dry run of the selection, read again when the songs change and after a job or a change on disk (not
  // while a batch shows: its songs leave the group one by one, and nothing of the dry run is drawn)
  const ids = $derived(items.map((i) => i.track_id));
  const asked = $derived(ids.join('\n'));
  const paused = $derived(!!view);
  $effect(() => {
    const now = asked, off = paused;
    return untrack(() => flow.previews.follow(now, off));
  });
  onDestroy(() => flow.leave());
  // drawn: the last answer, also while a later read is out; pressed: only an answer for the songs selected now
  const drawn = $derived(flow.previews.value);
  const ready = $derived(flow.previews.of(ids)?.phase === 'ready');
  const ways = $derived(drawn?.same_track?.ways ?? null);   // both answers carry the selection's card
  const way = $derived<Way>(ways ? pickedWay(picked, ways) : 'same_track');
  const answer = $derived(drawn?.[way] ?? null);
  const replaceButton = $derived(ways?.options.find((o) => o.way === way)?.button ?? null);
  const discardButton = $derived(answer?.discard ?? null);
  const failed = $derived(drawn?.phase === 'error' ? drawn.message : null);
  const replaceOff = $derived(!ready || flow.asking || !!replaceButton?.blocked);
  const discardOff = $derived(!ready || flow.asking || !!discardButton?.blocked);
  const before = $derived(answer?.before_text ?? null);
  /** The picked way's answer about one song (its few words, whether it runs). */
  const answerFor = (track_id: string) => answer?.items.find((x) => x.key === track_id) as UpgradePreviewItem | undefined;

  const ended = $derived(view?.phase === 'ended' ? endGroups(view.rows) : { notDone: [], left: [] });
  const endCount = $derived(ended.notDone.length + ended.left.length);
  const words = $derived(view?.end ? endWords(view.end) : null);
  const note = $derived(view?.end ? endNote(view.end) : null);

  function replace() {
    if (!ready || !answer) return;
    onact?.();
    void flow.start(way, answer, items, nameOf, all);
  }
  function discard() {
    if (!ready) return;
    onact?.();
    void flow.discard(items, nameOf);
  }
  function resume(batch_id: number) { onact?.(); void flow.resume(batch_id); }
  function done() { flow.clear(); ondone(); }

  // Focus follows the foot: Replace and Discard, Resume and Try again are gone once pressed, so Stop takes it, and at
  // the end the filled button (Resume, Try again, Done). Only for a change seen here, never when the panel opens on a
  // batch already in a phase, and only when focus was lost (decisionModel panelFocus, focus.ts).
  let root = $state<HTMLElement>();
  let lastPhase = untrack(() => view?.phase);
  $effect(() => {
    const phase = view?.phase;
    const target = panelFocus(view);
    untrack(() => {
      if (phase === lastPhase) return;
      lastPhase = phase;
      if (target) void refocus(() => root?.querySelector<HTMLElement>(`[data-test="${target}"]`));
    });
  });
  /** ✕ on a row: the selection gives it up, and the ✕ of the row now in its place takes focus. */
  function drop(i: TodoItem) {
    const at = items.indexOf(i);
    const next = focusAfterDrop(items, at)?.track_id;
    ondrop(i);
    if (next) void refocus(() => root?.querySelector<HTMLElement>(`[data-test="selection-row"][data-track="${CSS.escape(next)}"] [data-test="selection-drop"]`));
  }
</script>

{#snippet mark(r: RunRow)}
  <span class="mark" data-mark>
    {#if r.state === 'now'}<Spinner size={12} label="Working on it" />
    {:else if r.state === 'handled'}<StatusMark tone="good" quiet />
    {:else if r.state === 'done'}<StatusMark tone="good" />
    {:else if r.state === 'skipped'}<StatusMark tone="warn" />
    {:else if r.state === 'failed'}<StatusMark tone="problem" />
    {:else if r.state === 'waiting'}<StatusMark tone="none" />{/if}
  </span>
{/snippet}

{#snippet runRows(rows: RunRow[])}
  {#each rows as r (r.track_id)}
    <ListRow item={r.track_id} wrap wrapName title={r.name} test="run-row" data-track={r.track_id} data-state={r.state}>
      {#snippet lead()}<span class="lead">{@render mark(r)}<Cover url={r.cover_url} seed={r.track_id} size={28} /></span>{/snippet}
      {#snippet name()}{r.name}{/snippet}
      {#snippet sub()}{#if r.text}<span class={r.state === 'failed' ? 'bad' : 'warn'}>{r.text}</span>{:else}{r.sub}{/if}{/snippet}
    </ListRow>
  {/each}
{/snippet}
<!-- the title says the count where it has one ("2 left", "3 not upgraded"); the running list's is "4 tracks" -->
{#snippet runList(rows: RunRow[], label: string, test: string, more?: { label: string; rows: RunRow[] })}
  <Surface kind="list" {label} style="--row-cols: 52px minmax(0, 1fr)"
    grow={{ rows: rows.length + (more ? more.rows.length + 1 : 0), tall: true }} data-test={test}>
    {@render runRows(rows)}
    {#if more}
      <ListSection label={more.label} test="batch-left" />
      {@render runRows(more.rows)}
    {/if}
  </Surface>
{/snippet}

{#snippet head()}
  {#if !view}
    <!-- design §8's before-line: what Same track does for these and what stays (said here, not in the choice's rows) -->
    {#if before}<NoteCard tone="info" data-test="selection-before">{before}</NoteCard>{/if}
  {:else if view.phase === 'running'}
    <StatCard value={view.done} unit={runUnit(view.total || view.rows.length)} label={runLabel(view.mode, view.now)}
      valueTest="batch-done" data-test="batch-progress">
      <ProgressBar value={view.total ? view.done / view.total : 0} label={runLabel(view.mode, null)} />
    </StatCard>
  {:else if view?.phase === 'ended' && view.end && words}
    <!-- the number only when something was done or the batch finished ("0 upgraded" over a note that says why adds
         nothing), and not where the note already counts ("Stopped after 2 of 4.") -->
    {#if (view.done || view.end.kind === 'done') && !endNoteSaysCount(view.end)}
      <StatCard value={view.done} unit={words.unit} label={words.label} valueTest="batch-result" data-test="batch-result" />
    {/if}
    {#if note}<NoteCard tone={note.tone} data-test="batch-note" data-kind={view.end.kind}>{note.text}</NoteCard>{/if}
  {/if}
{/snippet}

{#snippet fill()}
  {#if view?.phase === 'running'}
    {@render runList(view.rows, tracksSummary(view.rows.length), 'batch-rows')}
  {:else if view?.phase === 'ended'}
    {#if ended.notDone.length}
      {@render runList(ended.notDone, notDoneTitle(ended.notDone.length, view.mode), 'batch-not-done',
        ended.left.length ? { label: leftTitle(ended.left.length), rows: ended.left } : undefined)}
    {:else if ended.left.length}
      {@render runList(ended.left, leftTitle(ended.left.length), 'batch-not-done')}
    {/if}
  {:else}
    <Surface kind="list" label={selectedTitle(items.length)} style="--row-cols: 28px minmax(0, 1fr) var(--h-ctl-sm)"
      grow={{ rows: items.length, tall: true }} data-test="selection-rows">
      {#each items as i (i.track_id)}
        {@const w = upgradeRowWords(answerFor(i.track_id))}
        <ListRow item={i.track_id} off={w.dim} title={nameOf(i)} test="selection-row" data-track={i.track_id}>
          {#snippet lead()}<Cover url={i.cover_url} seed={i.track_id} size={28} />{/snippet}
          {#snippet name()}{nameOf(i)}{/snippet}
          {#snippet sub()}{w.text}{/snippet}
          {#snippet trailing()}
            <Button variant="icon" size="xs" aria-label="Leave {nameOf(i)} out" tip="Leave out of the selection"
              onclick={() => drop(i)} data-test="selection-drop">
              <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 2l6 6M8 2l-6 6"
                stroke="currentColor" stroke-width="1.3" stroke-linecap="round" /></svg></Button>
          {/snippet}
        </ListRow>
      {/each}
    </Surface>
  {/if}
{/snippet}

{#snippet after()}
  {#if !view && ways}
    <UpgradeWaysCard {ways} {way} onpick={(w) => (picked = w)} kept={KEPT_FILES} summary="new tracks" test="selection" />
  {/if}
{/snippet}

{#snippet foot()}
  {#if view?.phase === 'running'}
    <Button wide busy={view.stopping} busyLabel="Stopping" onclick={() => flow.stop()} data-test="batch-stop">Stop</Button>
  {:else if view?.phase === 'ended' && view.end}
    {@const end = view.end}
    {#if end.resume || view.again}
      <div class="row">
        <Button onclick={done} data-test="batch-done-plain">Done</Button>
        {#if end.resume}
          {@const r = end.resume}
          <WriteButton variant="filled" wide onclick={() => resume(r.batch_id)} data-test="batch-resume">{resumeLabel(r.left)}</WriteButton>
        {:else}
          <WriteButton variant="filled" wide onclick={() => { onact?.(); view?.again?.(); }} data-test="batch-again">Try again</WriteButton>
        {/if}
      </div>
    {:else}
      <Button variant="filled" wide onclick={done} data-test="batch-close">Done</Button>
    {/if}
  {:else}
    {#if replaceButton && discardButton}
      <WriteButton variant="filled" wide disabled={replaceOff}
        title={replaceButton.blocked_text ?? replaceButton.tip_text ?? undefined} onclick={replace}
        data-test="selection-replace" data-mode={way}>{replaceButton.label}</WriteButton>
      <WriteButton wide busy={flow.asking} disabled={discardOff}
        title={discardButton.blocked_text ?? discardButton.tip_text ?? undefined} onclick={discard}
        data-test="selection-discard">{discardButton.label}</WriteButton>
    {/if}
    <div class="centered">
      {#if failed && !blocked}
        <Hint text={failed} wrap data-test="selection-read-failed" />
      {:else}
        <Hint text={blocked ?? 'You can undo a replace until you press Done'} />
      {/if}
    </div>
  {/if}
{/snippet}

<div class="sel" bind:this={root} data-test="upgrade-selection" data-phase={view?.phase ?? 'decide'} data-end={view?.end?.kind}>
  <Panel head={view || before ? head : undefined} fill={view?.phase !== 'ended' || endCount ? fill : undefined} {after} {foot} />
</div>

<style>
  .sel { display: contents; }
  /* mark · cover on a fixed grid, so the covers stay in one column whatever the mark (none, ✓, spinner) */
  .lead { display: grid; grid-template-columns: 16px 28px; column-gap: var(--s-2); align-items: center; }
  .mark { display: grid; place-items: center; width: 16px; height: 16px; }
  .row { display: flex; gap: var(--s-2); }
  .centered :global(.hint) { text-align: center; }
  /* a reason's words in the colours of its mark, as the moves panel's (MovesPanel) */
  .warn { color: var(--risk-notice); }
  .bad { color: var(--q-weak); }
</style>

<script module lang="ts">
  import type { JobOutcome } from '$lib/bridge/client';
  import type { SavePlaylistsResult } from '$lib/bridge/types';
  import type { MoveItem } from './tidyModel';

  /** What opened the panel: Tidy up files, an Undo of the move log, or a save that moves files (the page runs the
   *  save itself and hands its outcome over). */
  export type MovesEntry =
    | { kind: 'tidy' }
    | { kind: 'undo'; batch_id: number }
    | { kind: 'save'; items: MoveItem[]; outcome: Promise<JobOutcome<SavePlaylistsResult>> };
</script>

<script lang="ts">
  // The Playlists panel while files move (plan library stage 2, 6.3/6.4; approved mockup): the Tidy up files preview
  // (one list in three groups, the warning card above Cancel · Move N files), the undo confirmation (the rows going
  // back marked ↩, "Can't move back" with reasons, U_WARN/U_RENAME, Cancel · Move N files back), the progress
  // (MovesProgress drives the number and the bar, done rows get a ✓; Stop) and the result (the number moved, the
  // "not moved" list with reasons; Undo · Done). The list scrolls inside the panel; the warning and the foot stay.
  // Every word and number comes as the engine sent it (`TidyRow.group`, `from_text`, `count_text`, `SkippedMove.tone`,
  // `MovesProgress.job_done`, the result's `moved`, `undo_batch`, ...); the window keeps the ticks and the steps.
  import { untrack } from 'svelte';
  import {
    Button, Cover, EmptyState, ListRow, ListSection, NoteCard, ProblemCard, ProgressBar, Skeleton, StatCard,
    StatusMark, Surface, Tick, WriteButton,
  } from '$lib/components';
  import { Panel } from '$lib/frames';
  import { api, runJob } from '$lib/bridge/client';
  import { onEvent } from '$lib/bridge/events';
  import type { BatchResult, ProblemKind, TidyPreview, UndoPreview } from '$lib/bridge/types';
  import type { MoveOutcome } from '$lib/bridge/events';
  import { noun } from '$lib/format';
  import { problemCopy } from '$lib/copy';
  import { choiceKey, countLine, isOld } from '$lib/countLine';
  import { toasts } from '$lib/stores/toasts';
  import TidyList from './TidyList.svelte';
  import {
    CANT_MOVE_BACK, confirmLabel, folderParts, initialTicks, itemOfRow, movesOf, notMovedText, problemToTell,
    resultOfBatch, resultOfSave, tickedRows, toggleGroup, toggleTick, undoItems, undoTarget, type MoveResult, type Ticks,
  } from './tidyModel';

  let { entry, onclose, onlist, onbusy }: {
    entry: MovesEntry;
    onclose: () => void;              // Cancel, Done
    onlist: () => void;               // a result of several batches: Undo opens the Recent moves list
    onbusy: (busy: boolean) => void;  // while files move (the page keeps this panel open)
  } = $props();

  const TIDY_TITLE = 'Tidy up files';
  const SAVE_TITLE = 'Saved playlists';

  type Step =
    | { s: 'loading' }
    | { s: 'failed'; kind: ProblemKind; message: string; retry: () => void }
    // `counted`: the choice (`choiceKey` of the moves the ticks send) the shown count line (`count_text`) answers; it
    // is dimmed while the ticks are newer
    | { s: 'tidy'; preview: TidyPreview; ticks: Ticks; counted: { key: string; text: string | null } }
    | { s: 'undo'; preview: UndoPreview }
    // `done` of `total`: the last `MovesProgress` of the job (`job_done`, `job_total`), the list's own length before it;
    // `outcomes`: what each handled move came to (`MovesProgress.outcome`, one per event, in the order the moves run)
    | { s: 'moving'; title: string; items: MoveItem[]; back: boolean; done: number; total: number;
        outcomes: MoveOutcome[] }
    // the result as the engine sent it (`tidyModel.MoveResult`: where Undo goes, or why it is off)
    | { s: 'result'; result: MoveResult };
  let step = $state<Step>({ s: 'loading' });
  let stopping = $state(false);
  const line = countLine();

  // ---------- reads ----------
  async function loadTidy() {
    step = { s: 'loading' };
    const r = await api.tidy_preview();
    if (!r.ok) { step = { s: 'failed', kind: r.kind, message: r.message, retry: loadTidy }; return; }
    const { ok: _ok, ...preview } = r;
    const ticks = initialTicks(preview.rows);
    line.answered();
    step = { s: 'tidy', preview, ticks, counted: { key: choiceKey(movesOf(preview.rows, ticks)), text: preview.count_text } };
  }
  async function loadUndo(batch_id: number) {
    step = { s: 'loading' };
    const r = await api.undo_preview(batch_id);
    if (!r.ok) { step = { s: 'failed', kind: r.kind, message: r.message, retry: () => loadUndo(batch_id) }; return; }
    const { ok: _ok, ...preview } = r;
    step = { s: 'undo', preview };
  }

  // ---------- moving ----------
  $effect(() => onEvent((e) => {
    if (e.type === 'MovesProgress' && step.s === 'moving') {
      step.done = e.job_done; step.total = e.job_total; step.outcomes = [...step.outcomes, e.outcome];
    }
  }));

  function startMoving(title: string, items: MoveItem[], back: boolean) {
    stopping = false;
    step = { s: 'moving', title, items, back, done: 0, total: items.length, outcomes: [] };
    onbusy(true);
  }
  function problem(kind: ProblemKind, message: string) {
    toasts.show({ tone: 'problem', title: problemCopy(kind).title, body: message || undefined });
  }
  /** A job that ran quiet: a failure is told in a toast, except a Stop the user pressed. */
  function tell(out: { ok: boolean; kind?: ProblemKind; message?: string }) {
    const bad = problemToTell(out);
    if (bad) problem(bad.kind, bad.message);
  }

  async function moveTicked(preview: TidyPreview, ticks: Ticks) {
    startMoving(TIDY_TITLE, tickedRows(preview.rows, ticks).map(itemOfRow), false);
    const out = await runJob<BatchResult>(api.tidy_up(movesOf(preview.rows, ticks)), { quiet: true, success: false });
    onbusy(false);
    tell(out);
    if (out.result) step = { s: 'result', result: resultOfBatch(out.result, false) };
    else await loadTidy();
  }
  async function moveBack(preview: UndoPreview) {
    startMoving(preview.title, undoItems(preview), true);
    const out = await runJob<BatchResult>(api.undo_moves(preview.batch_id), { quiet: true, success: false });
    onbusy(false);
    tell(out);
    if (out.result) step = { s: 'result', result: resultOfBatch(out.result, true) };
    else await loadUndo(preview.batch_id);
  }
  async function followSave(e: Extract<MovesEntry, { kind: 'save' }>) {
    startMoving(SAVE_TITLE, e.items, false);
    const out = await e.outcome;
    onbusy(false);
    // a save that failed before it moved anything is the page's to say (changed elsewhere, refused, …)
    const saved = resultOfSave(out);
    if (saved) step = { s: 'result', result: saved };
    else onclose();
  }
  async function stop() {
    stopping = true;
    const r = await api.stop();
    if (!r.ok) { stopping = false; problem(r.kind, r.message); }
  }

  function undoResult(r: MoveResult) {
    const to = undoTarget(r);
    if (to?.to === 'list') onlist();
    else if (to) void loadUndo(to.id);
  }

  // The ticks changed: the warning's count line is the engine's answer for them (a selection's dry run), asked after
  // the ticks rest (the controller drops an answer to older ticks); until it comes the old line stays, dimmed. Nothing
  // ticked asks nothing: the engine refuses an empty selection (the Move button is off too), so there is no line. A
  // count that fails keeps the old line and is told once, not on every tick.
  async function recount(t: Extract<Step, { s: 'tidy' }>, key: string, moves: [number, string][], isCurrent: () => boolean) {
    const r = moves.length ? await api.tidy_preview(moves) : null;
    if (!isCurrent()) return;
    if (r && !r.ok) {
      if (line.failed()) problem(r.kind, r.message);
      return;
    }
    line.answered();
    t.counted = { key, text: r?.ok ? r.count_text : null };
  }
  $effect(() => {
    const t = tidy;
    if (!t) { line.cancel(); return; }
    const moves = movesOf(t.preview.rows, t.ticks);
    const key = choiceKey(moves);
    return line.want(key, t.counted.key, (isCurrent) => recount(t, key, moves, isCurrent));
  });

  $effect(() => {
    const e = entry;
    untrack(() => {
      if (e.kind === 'tidy') void loadTidy();
      else if (e.kind === 'undo') void loadUndo(e.batch_id);
      else void followSave(e);
    });
  });
  $effect(() => () => onbusy(false));

  // ---------- what each step shows ----------
  const tidy = $derived(step.s === 'tidy' ? step : null);
  const tidyTicked = $derived(tidy ? tickedRows(tidy.preview.rows, tidy.ticks) : []);
  // the choice the ticks make as the bridge is sent it: what the count line is asked for
  const wantKey = $derived(tidy ? choiceKey(movesOf(tidy.preview.rows, tidy.ticks)) : null);
  const undo = $derived(step.s === 'undo' ? step.preview : null);
  const moving = $derived(step.s === 'moving' ? step : null);
  const result = $derived(step.s === 'result' ? step.result : null);
  // the person's ticks: how many, the Move button's label and off state, and whether the count line still answers older ticks
  const tick = $derived.by(() => {
    const n = tidyTicked.length;
    return { n, label: confirmLabel(n), off: n === 0, title: n ? undefined : 'Tick the files to move first.',
      oldCount: isOld(wantKey, tidy?.counted.key ?? null) };
  });
  // the moving step: the unit's words (a folder rename carries many files) and how full the bar is, from the last event
  const progress = $derived({ folder: !!moving?.items.some((i) => i.folder),
    share: moving && moving.total ? moving.done / moving.total : 0 });
  // whether a part of the sent answer has content to show, and the rows a list gives its height by
  const shows = $derived({
    tidyEmpty: !!tidy && !tidy.preview.rows.length,
    undoRows: undo ? undo.rows.length + (undo.skipped ? 1 : 0) : 0, undoSkipped: !!undo?.skipped, undoSkippedCount: undo ? String(undo.skipped) : '',
    undoWarning: !!undo?.warning.length,
    resultSkipped: !!result?.skipped.length, resultRows: result ? result.skipped.length : 0,
    movingRows: moving ? moving.items.length : 0,
  });
  const hasFill = $derived(!!tidy?.preview.rows.length || !!undo?.rows.length || !!moving
    || !!result?.skipped.length);
</script>

<!-- a folder may break after a "/" (Powertrance_2026/ not_lossless), never inside a name; the arrow is spaced -->
{#snippet place(f: string)}
  {#each folderParts(f) as part, i (i)}{#if i}/<wbr />{/if}{part}{/each}
{/snippet}
{#snippet route(from: string, to: string)}
  {@render place(from)} <span class="arrow" aria-label="to">→</span> {@render place(to)}
{/snippet}

<!-- a folder's file count, after its route: "→ Old_Sets · 7 files" (a file has none) -->
{#snippet count(n: number | null)}{#if n !== null}{' '}· {n} {noun(n, 'file')}{/if}{/snippet}

{#snippet head()}
  {#if step.s === 'loading'}
    <div data-test="moves-loading"><Skeleton lines={4} height={52} gap={2} /></div>
  {:else if step.s === 'failed'}
    <ProblemCard kind={step.kind} message={step.message} onretry={step.retry} />
  {:else if tidy}
    {#if tidy.preview.empty_text}
      {#if shows.tidyEmpty}
        <Surface kind="card" data-test="tidy-empty">
          <EmptyState title={tidy.preview.empty_text} action={null} />
        </Surface>
      {:else}
        <NoteCard data-test="tidy-only-yours">{tidy.preview.empty_text}</NoteCard>
      {/if}
    {/if}
  {:else if undo?.nothing_left_text}
    <NoteCard data-test="undo-nothing-left">{undo.nothing_left_text}</NoteCard>
  {:else if moving}
    <StatCard value={moving.done} unit="of {moving.total}" label={progress.folder ? 'moved' : moving.back ? 'files moved back' : 'files moved'}
      valueTest="moves-done" data-test="moves-progress">
      <ProgressBar value={progress.share} label="Files moved" />
    </StatCard>
  {:else if result}
    <StatCard value={result.moved} unit={noun(result.moved, 'file')}
      label={result.back ? 'moved back' : 'moved'} valueTest="moves-moved" data-test="moves-result" />
  {/if}
{/snippet}

{#snippet fill()}
  {#if tidy}
    <TidyList label={TIDY_TITLE} summary="{tick.n} of {tidy.preview.tickable} ticked"
      rows={tidy.preview.rows} ticks={tidy.ticks} yoursHeader={tidy.preview.yours?.header}
      yoursControl={tidy.preview.yours?.control} ontick={(r) => { tidy.ticks = toggleTick(tidy.ticks, r); }}
      ongroup={(group) => { tidy.ticks = toggleGroup(tidy.ticks, group); }} />
  {:else if undo}
    <Surface kind="list" label={undo.title} summary={undo.going_text}
      style="--row-cols: 16px minmax(0, 1fr)" grow={{ rows: shows.undoRows, tall: true }}
      data-test="undo-list">
      {#each undo.rows as r, i (i)}{#if !r.skip}
        <ListRow wrap title={r.name_text} test="undo-row">
          {#snippet lead()}<StatusMark tone="back" />{/snippet}
          {#snippet name()}{r.name_text}{/snippet}
          {#snippet sub()}{@render route(r.from_text, r.to_text)}{@render count(r.files)}{/snippet}
        </ListRow>
      {/if}{/each}
      {#if shows.undoSkipped}
        <ListSection label={CANT_MOVE_BACK} summary={shows.undoSkippedCount} test="undo-skipped" />
        {#each undo.rows as r, i (i)}{#if r.skip}
          {@const skip = r.skip}
          <ListRow wrap title={r.name_text} test="undo-skip">
            {#snippet lead()}<StatusMark tone="warn" />{/snippet}
            {#snippet name()}{r.name_text}{/snippet}
            {#snippet sub()}<span class="warn">{skip.text}</span>{/snippet}
          </ListRow>
        {/if}{/each}
      {/if}
    </Surface>
  {:else if moving}
    <Surface kind="list" label={moving.title} summary="{shows.movingRows} moving"
      style="--row-cols: 52px minmax(0, 1fr)" grow={{ rows: shows.movingRows, tall: true }} data-test="moves-list">
      {#each moving.items as it, i (it.key)}
        {@const outcome = moving.outcomes[i]}
        <ListRow item={it.track_id} wrap title={it.label} data-outcome={outcome} test="moving-row">
          {#snippet lead()}
            {#if outcome === 'moved'}<StatusMark tone="good" quiet />
            {:else if outcome === 'skipped'}<StatusMark tone="warn" />
            {:else if outcome === 'failed'}<StatusMark tone="problem" />
            {:else if moving.back}<StatusMark tone="back" />
            {:else}<Tick on />{/if}
            {#if it.folder}<span class="folder" aria-hidden="true">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3">
                <path d="M2 4.5a1 1 0 0 1 1-1h3.2l1.3 1.5H13a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z" /></svg></span>
            {:else}<Cover url={it.cover_url} seed={it.track_id ?? it.key} size={28} />{/if}
          {/snippet}
          {#snippet name()}{it.label}{/snippet}
          {#snippet sub()}{@render route(it.from, it.to)}{@render count(it.files)}{/snippet}
        </ListRow>
      {/each}
    </Surface>
  {:else if shows.resultSkipped && result}
    <Surface kind="list" label={notMovedText(shows.resultRows)} style="--row-cols: 16px minmax(0, 1fr)"
      grow={{ rows: shows.resultRows, tall: true }} data-test="moves-skipped">
      {#each result.skipped as s, i (i)}
        <ListRow wrap title={s.label} test="skipped-row">
          {#snippet lead()}<StatusMark tone={s.tone} />{/snippet}
          {#snippet name()}{s.label}{/snippet}
          {#snippet sub()}<span class={s.tone === 'problem' ? 'bad' : 'warn'}>{s.text}</span>{/snippet}
        </ListRow>
      {/each}
    </Surface>
  {/if}
{/snippet}

{#snippet after()}
  {#if tidy && !tick.off}
    <NoteCard tone="warn" title={tidy.counted.text ?? undefined} class={tick.oldCount ? 'dim' : ''} data-test="tidy-warning">
      {#each tidy.preview.rekordbox as line (line)}{line}{' '}{/each}{tidy.preview.undo_note}</NoteCard>
  {:else if shows.undoWarning && undo}
    <NoteCard tone="warn" data-test="undo-warning">
      {#each undo.warning as w (w)}<p class="line">{w}</p>{/each}</NoteCard>
  {/if}
{/snippet}

{#snippet foot()}
  <div class="foot">
    {#if shows.tidyEmpty}
      <Button wide onclick={onclose} data-test="moves-cancel">Cancel</Button>
    {:else if tidy}
      <Button onclick={onclose} data-test="moves-cancel">Cancel</Button>
      <WriteButton wide variant="filled" disabled={tick.off} title={tick.title}
        onclick={() => tidy && moveTicked(tidy.preview, tidy.ticks)} data-test="tidy-move">{tick.label}</WriteButton>
    {:else if undo}
      <Button onclick={onclose} data-test="moves-cancel">Cancel</Button>
      <WriteButton wide variant="filled" disabled={undo.nothing_left}
        onclick={() => undo && moveBack(undo)} data-test="undo-move">{undo.confirm_text}</WriteButton>
    {:else if moving}
      <Button wide busy={stopping} busyLabel="Stopping" onclick={stop} data-test="moves-stop">Stop</Button>
    {:else if result}
      {#if result.undoBlockedText}
        <Button disabled title={result.undoBlockedText} data-test="result-undo">Undo</Button>
      {:else}
        <Button onclick={() => result && undoResult(result)} data-test="result-undo">Undo</Button>
      {/if}
      <Button wide variant="filled" onclick={onclose} data-test="moves-done">Done</Button>
    {:else}
      <Button wide onclick={onclose} data-test="moves-cancel">Cancel</Button>
    {/if}
  </div>
{/snippet}

<div class="moves" data-test="moves-panel" data-step={step.s}>
  <Panel {head} fill={hasFill ? fill : undefined} {after} {foot} />
</div>

<style>
  .moves { display: contents; }
  .foot { display: flex; gap: var(--s-2); }
  .arrow { color: var(--text-label); }
  .warn { color: var(--risk-notice); }
  .bad { color: var(--q-weak); }
  .line { margin: 0; }
  .line + .line { margin-top: var(--s-1); }
  .folder { width: 28px; height: 28px; flex: none; display: grid; place-items: center; border-radius: var(--r-icon);
    border: var(--bw) solid var(--ctl-line); color: var(--text-muted); }
</style>

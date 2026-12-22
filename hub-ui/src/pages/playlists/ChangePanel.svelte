<script lang="ts">
  // The Playlists panel (design system mockup design-system/playlists.html; tidy-up mockup, plan library stage 2 6.2/6.4)
  // as a Panel whose foot is the page's Undo · Save. Nothing unsaved: one Segmented on top, "In several playlists" (the
  // tracks in several playlists, as a number and as one list grouped by the playlist that loses them) or "Recent
  // moves" (the move log, newest first, each with Undo or "Nothing left to undo"). Unsaved:
  // preview_playlist_change(lines), debounced (PREVIEW_DEBOUNCE_MS); request ids drop answers that arrive out of order; while a newer
  // answer loads the last one stays, dimmed. The preview shows every part that applies, numbers first: new downloads
  // and their days, tracks left out of the sync (their files stay), then either the save question (a change that puts files in another
  // folder: the rename on disk as a switch, the files as one list, the warning card, Save and move · Save, leave
  // files where they are) or each changed folder's count after the change (DeltaBar) and the tracks without a file
  // that land elsewhere later. A problem is a red NoteCard; Save is off while it shows.
  // `empty` (no playlist in the file or the draft; sources round problem 9): no Segmented and no "0 tracks" card, but
  // how a playlist comes in (NumberedSteps) and where its link is (LinkGuide, its two-line form at the panel's width);
  // the foot stays, grey (disabled controls are never removed). The first added row brings the usual content back.
  import { untrack } from 'svelte';
  import {
    Button, Cover, DeltaBar, EmptyState, Hint, InfoTip, LinkGuide, ListRow, ListSection, NoteCard, NumberedSteps,
    ProblemCard, QualityBadge, Segmented, Spinner, StatCard, Surface, ToggleRow, WriteButton,
  } from '$lib/components';
  import { Panel } from '$lib/frames';
  import { api } from '$lib/bridge/client';
  import type { MoveBatches, PlaylistLine, PlaylistTrack, Playlists, ProblemKind, SaveFiles } from '$lib/bridge/types';
  import { dataVersion, networkReadsAllowed } from '$lib/stores/hub';
  import { artistTitle, noun, signed } from '$lib/format';
  import { problemCopy } from '$lib/copy';
  import { choiceKey, countLine, isOld } from '$lib/countLine';
  import { PREVIEW_DEBOUNCE_MS, previewRequests } from '$lib/previewRequests';
  import { toasts } from '$lib/stores/toasts';
  import {
    NO_PREVIEW, PREVIEW_AFTER_SYNC, panelFor, shownFolders, type Panel as PanelState, type PanelTab, type PreviewState,
  } from './changeModel';
  import TidyList from './TidyList.svelte';
  import {
    LEAVE_HINT, NO_MOVES_YET, R1, R2, U1, carryOver, folderRows, initialQuestion, offerDetail,
    saveFileCount, saveFiles, saveHeadline, saveItems, saveMoving, toggleGroup, toggleRename,
    toggleTick, visibleRows, type MoveItem, type SaveQuestion,
  } from './tidyModel';

  let { dirty, empty = false, lines, playlists, saving, tab, onpanel, ontab, onundo, onsave, onundobatch }: {
    dirty: boolean;                          // the draft differs from the loaded file
    empty?: boolean;                         // no playlist yet: the panel says how one comes in
    lines: PlaylistLine[];                   // lines(draft), top first
    playlists: Playlists | null;             // from playlists(), for the "not dirty" view: the overlap count, words and cards
    saving: boolean;                         // a save is running
    tab: PanelTab;                           // nothing unsaved: which list the panel shows
    onpanel: (p: PanelState) => void;        // what the panel shows now (Save allowed, the preview)
    ontab: (t: PanelTab) => void;
    onundo: () => void;                      // back to the loaded file
    onsave: (files: SaveFiles | null, items: MoveItem[]) => void;   // files: the save question's answer
    onundobatch: (batch_id: number) => void; // Undo of a recent move
  } = $props();

  const req = previewRequests();
  let preview = $state<PreviewState>(NO_PREVIEW);
  // the save question's count line (`ChangePreviewTidy.count_text`) and the answer it is for: `key` is the `choiceKey`
  // of the question's `saveFiles` ("move") it was asked with; a new list's answer is for the default save, which is
  // what the question starts as. A key the question has moved on from means the line is old (shown dimmed) until the
  // engine answers (the same controller as the tidy-up's count line).
  let counted = $state<{ key: string; text: string | null } | null>(null);
  const line = countLine();

  async function ask(ls: PlaylistLine[], id: number) {
    const r = await api.preview_playlist_change(ls, null, true);  // the window reads a line not read yet
    if (!req.isLatest(id)) return;
    preview = { loading: false, answer: r };
    if (r.ok && r.tidy) {
      line.cancel();   // a count asked for the older list no longer counts
      line.answered();
      counted = { key: choiceKey(saveFiles(initialQuestion(r.tidy.rows, r.renames), 'move')), text: r.tidy.count_text };
    }
  }

  $effect(() => {
    const ls = lines;
    if (!dirty) { req.cancel(); line.cancel(); preview = NO_PREVIEW; counted = null; return; }
    if (!$networkReadsAllowed) {
      req.cancel();
      preview = { loading: false, answer: { ok: false, kind: 'sync_running', message: PREVIEW_AFTER_SYNC } };
      return;
    }
    const id = req.next();   // planned now, so an answer to older lines no longer counts
    untrack(() => { preview = { loading: true, answer: preview.answer?.ok ? preview.answer : null }; });
    const t = setTimeout(() => ask(ls, id), PREVIEW_DEBOUNCE_MS);
    return () => clearTimeout(t);
  });

  function retry() {
    const id = req.next();
    preview = { loading: true, answer: preview.answer };
    ask(lines, id);
  }

  const panel = $derived(panelFor(dirty, preview));
  $effect(() => { onpanel(panel); });

  // ---------- the save question ----------
  let question = $state<SaveQuestion | null>(null);
  $effect(() => {
    const pv = panel.preview;
    const t = pv && !pv.problem ? pv.tidy : null;
    untrack(() => { question = t && pv ? carryOver(question, t.rows, pv.renames) : null; });
  });
  const q = $derived(question);
  // the pointer or the keyboard is on "Save, leave files where they are": it renames no folder, so the switch greys out
  let leaving = $state(false);
  const qShown = $derived(q ? visibleRows(q) : []);
  const qMoving = $derived(q ? saveMoving(q) : 0);
  // the count line follows the switches and ticks: the engine counts the question as the person has it now, asked once
  // they rest (the same throttle as the line edits; a request id drops an answer to older choices)
  const want = $derived.by(() => {
    if (!q) return null;
    const files = saveFiles(q, 'move');
    return { files, key: choiceKey(files) };
  });
  // the stored reads count it (`read_unread` false: nothing is fetched again on every tick, and a running sync does not
  // refuse it). A count that fails keeps the question, its choices and the old line (dimmed) and is told once.
  async function recount(files: SaveFiles, key: string, isCurrent: () => boolean) {
    const r = await api.preview_playlist_change(lines, null, false, files);
    if (!isCurrent()) return;
    if (!r.ok) {
      if (line.failed()) toasts.show({ tone: 'problem', title: problemCopy(r.kind).title, body: r.message || undefined });
      return;
    }
    line.answered();
    counted = { key, text: r.tidy?.count_text ?? null };
  }
  $effect(() => {
    const w = want;
    if (!w) { line.cancel(); return; }
    return line.want(w.key, counted?.key ?? null, (isCurrent) => recount(w.files, w.key, isCurrent));
  });
  const countOld = $derived(panel.dim || isOld(want?.key ?? null, counted?.key ?? null));

  // ---------- recent moves ----------
  let moves = $state<MoveBatches | null>(null);
  let movesFail = $state<{ kind: ProblemKind; message: string } | null>(null);
  let movesTurn = 0;
  async function loadMoves() {
    const t = ++movesTurn;
    const r = await api.move_batches();
    if (t !== movesTurn) return;
    if (r.ok) { const { ok: _ok, ...m } = r; moves = m; movesFail = null; }
    else movesFail = { kind: r.kind, message: r.message };
  }
  $effect(() => {
    void $dataVersion;
    if (dirty) return;
    untrack(() => { void loadMoves(); });
  });
  const showMoves = $derived(panel.view === 'overlaps' && tab === 'moves');

  const shownCards = $derived(panel.view === 'overlaps' && !showMoves ? playlists?.overlap_cards ?? [] : []);
  const p = $derived(panel.preview && !panel.preview.problem ? panel.preview : null);
  // the button unmounts with the question, and WebKit fires no pointerleave or blur for that
  $effect(() => { if (!(p && q)) leaving = false; });
  // the folders the engine says to show (`shown`: a switched-off playlist's folder keeps its files, issue 38), the scale
  // of their bars the biggest change
  const bars = $derived.by(() => {
    const rows = p && !q ? shownFolders(p).map((f) => ({ f, gain: f.delta > 0 })) : [];
    return { rows, max: Math.max(0, ...rows.map((r) => Math.abs(r.f.delta))) };
  });
  const routes = $derived(p && !q ? p.routes : []);
  // the backend's headline only when no number or list says the change (rename of an empty folder, nothing changes)
  const headlineOnly = $derived(!!p && !q && !p.new_downloads && !p.stopped && !bars.rows.length && !routes.length
    && !p.unknown_text);
  // whether a part of the sent answer has content to show, and the rows a list gives its height by
  const shows = $derived({
    movesEmpty: !!moves && !moves.batches.length, movesList: !!moves?.batches.length,
    movesRows: moves ? moves.batches.length : 0, newDownloads: !!p?.new_downloads, days: !!p?.days, stopped: !!p?.stopped,
    cards: shownCards.length, cardRows: shownCards.length + shownCards.reduce((n, c) => n + c.tracks.length, 0),
    routes: !!routes.length, routeRows: routes.length + routes.reduce((n, r) => n + r.tracks.length, 0),
  });
  // the number of tracks a section lists, shown on its head
  const sections = $derived({
    cards: shownCards.map((c) => ({ ...c, count: String(c.tracks.length) })),
    routes: routes.map((r) => ({ ...r, count: String(r.tracks.length) })),
  });
  // Save is off while nothing is changed, while the answer is on its way, and while the sent answer has a problem
  const save = $derived({
    off: !dirty || !panel.saveAllowed || panel.view === 'loading',
    title: !dirty ? 'Nothing to save yet.' : !panel.saveAllowed ? 'Fix the problem first.'
      : panel.view === 'loading' ? 'Working out what changes…' : undefined,
  });
  const hasFill = $derived(!empty && ((panel.view === 'overlaps' && (showMoves ? true : shownCards.length > 0))
    || !!(p && q) || !!(p && routes.length)));
</script>

<!-- a track of a list: the song is the name line (the one that ends in "…"); where its playlist's tracks land in more
     than one folder, `lands_in` is the sub-line, `wrap`ped so the folder is read whole and every "→" starts in the
     name's column (the arrow's no-break space keeps it with its folder when the name column is narrow). The trailing cell is the badge's column: the quality badge once the track has a file, else the
     engine's note ("never download", "not downloaded yet") -->
{#snippet track(t: PlaylistTrack, lands_in: string | null)}
  {@const song = artistTitle(t.artist, t.title)}
  {#snippet lead()}<Cover url={t.cover_url} seed={t.track_id} size={28} />{/snippet}
  {#snippet name()}{song}{/snippet}
  {#snippet trailing()}
    {#if t.note_text}<span class="note">{t.note_text}</span>{/if}
    {#if t.badge}<QualityBadge quality={t.quality} label={t.quality_label ?? ''} />{/if}
  {/snippet}
  {#if lands_in}
    {#snippet dest()}→&nbsp;{lands_in}{/snippet}
    <ListRow item={t.track_id} title={song} wrap sub={dest} {lead} {name} {trailing} />
  {:else}
    <ListRow item={t.track_id} title={song} {lead} {name} {trailing} />
  {/if}
{/snippet}

{#snippet head()}
  <div class="part" class:dim={panel.dim} data-test="change-panel" aria-busy={panel.dim || undefined}>
    {#if empty && panel.view === 'overlaps'}
      <Surface kind="card" label="How a playlist comes in" data-test="panel-how">
        <NumberedSteps test="panel-how-steps">
          <li><span>Copy its link in the music app</span></li>
          <li><span>Paste it above: it gets a folder</span></li>
          <li><span>Sync downloads its songs as AIFF</span></li>
        </NumberedSteps>
      </Surface>
      <LinkGuide data-test="panel-link-guide" />
    {:else if panel.view === 'overlaps'}
      <Segmented label="What the panel shows" value={tab} onchange={ontab} test="panel-tab"
        options={[{ key: 'overlaps', label: 'In several playlists', count: playlists?.overlap_count },
          { key: 'moves', label: 'Recent moves', count: moves?.total ?? null }]} />
      {#if showMoves}
        {#if movesFail}
          <ProblemCard compact kind={movesFail.kind} message={movesFail.message} onretry={loadMoves} />
        {:else if shows.movesEmpty}
          <Surface kind="card" data-test="moves-empty"><EmptyState title={NO_MOVES_YET} action={null} /></Surface>
        {/if}
      {:else}
        {#if playlists}
          <StatCard value={playlists.overlap_count} unit={playlists.overlap_unit} label={playlists.overlap_text}
            data-test="overlaps" />
        {/if}
      {/if}
    {:else if panel.view === 'loading'}
      <Surface kind="card" data-test="preview-loading">
        <span class="working"><Spinner size={16} />Working out what changes…</span>
      </Surface>
    {:else if panel.view === 'sync_running'}
      <NoteCard tone="warn" title={PREVIEW_AFTER_SYNC} data-test="preview-sync_running">
        You can keep editing. Save works again after the sync.</NoteCard>
    {:else if panel.view === 'failed' && panel.fail}
      <div data-test="preview-failed">
        <ProblemCard alert compact kind={panel.fail.kind} message={panel.fail.message} onretry={retry} />
      </div>
    {:else if panel.view === 'problem' && panel.preview?.problem}
      <NoteCard tone="problem" data-test="preview-problem">
        <span data-test="preview-problem-text">{panel.preview.problem}</span></NoteCard>
    {:else if p}
      <div class="part" data-test="preview-{panel.view}">
        {#if shows.newDownloads}
          <div class="pair">
            <StatCard value={p.new_downloads} label={noun(p.new_downloads, 'new download')}
              data-test="stat-new" />
            {#if shows.days}
              <StatCard value={p.days} unit={noun(p.days, 'day')} label="at your daily limit"
                data-test="stat-days" />
            {/if}
          </div>
        {/if}
        {#if shows.stopped}
          <StatCard value={p.stopped} unit={noun(p.stopped, 'track')}
            label="left out of the sync · their files stay" data-test="stat-stopped" />
        {/if}
        {#if p.unknown_text}
          <NoteCard title="Discjockey hasn't read the new playlist yet" data-test="preview-unknown">
            {p.unknown_text}</NoteCard>
        {/if}
        {#if q && q.renames.length}
          <Surface kind="list" data-test="rename-offers">
            {#each q.renames as o (o.from)}
              <ToggleRow item={{ key: o.from, label: o.option, on: o.offered && q.renameOn.has(o.from) }}
                sub={offerDetail(o, leaving)} disabled={!o.offered || leaving} title={o.offered ? undefined : o.why_not ?? undefined}
                onchange={(k) => { if (question) question = toggleRename(question, k); }} test="rename-{o.from}" />
            {/each}
          </Surface>
        {/if}
        {#if headlineOnly}
          <Surface kind="card" label={p.headline} data-test="preview-headline">
            <Hint text={panel.view === 'switch_off' ? 'Its files stay where they are.'
              : 'Read your playlists after saving to see its tracks.'} />
          </Surface>
        {/if}
        {#if bars.rows.length}
          <Surface kind="list" label={p.folders_text ?? undefined}
            style="--row-cols: minmax(0, 1fr) auto" data-test="folder-changes">
            {#snippet header()}<Hint text="files after" />{/snippet}
            {#each bars.rows as { f, gain } (f.folder)}
              <ListRow height={40} title={f.folder} data-folder={f.folder}>
                {#snippet name()}<span class:top={gain}>{f.folder}</span>{/snippet}
                {#snippet trailing()}
                  <DeltaBar value={f.delta} max={bars.max} />
                  <span class="after">{f.after}</span>
                  <span class="diff" class:gain>{signed(f.delta)}</span>
                {/snippet}
              </ListRow>
            {/each}
          </Surface>
        {/if}
      </div>
    {/if}
  </div>
{/snippet}

{#snippet fill()}
  {#if showMoves}
    {#if shows.movesList && moves}
      <Surface kind="list" style="--row-cols: minmax(0, 1fr) var(--w-row-action)" grow={{ rows: shows.movesRows, tall: true }}
        data-test="recent-moves">
        {#each moves.batches as b (b.id)}
          <ListRow item={b.id} wrap title={b.title} data-batch={b.id} test="batch">
            {#snippet name()}{b.title}{/snippet}
            {#snippet sub()}{b.when_text} · {b.undo_text}{/snippet}
            {#snippet trailing()}
              <Button size="sm" disabled={b.blocked} title={b.blocked_text ?? undefined}
                onclick={() => onundobatch(b.id)} data-test="batch-undo-{b.id}">Undo</Button>
            {/snippet}
          </ListRow>
        {/each}
      </Surface>
    {/if}
  {:else if p && q}
    <TidyList label={saveHeadline(saveFileCount(q))} rows={qShown} ticks={q.ticks} folders={folderRows(q)}
      dim={panel.dim} test="save-files"
      ontick={(r) => { if (question) question = { ...question, ticks: toggleTick(question.ticks, r) }; }}
      ongroup={(group) => { if (question) question = { ...question, ticks: toggleGroup(question.ticks, group) }; }} />
  {:else if shows.cards}
    <Surface kind="list" label="Where they land" style="--row-cols: 28px minmax(7.5rem, 1fr) auto"
      grow={{ rows: shows.cardRows }} data-test="overlap-list">
      {#each sections.cards as c (c.folder)}
        <ListSection label={c.folder} summary={c.count} hint={c.hint_text} test="overlap-section" />
        {#each c.tracks as t (t.track_id)}
          {@render track(t, c.split ? t.lands_in : null)}
        {/each}
      {/each}
    </Surface>
  {:else if shows.routes}
    <Surface kind="list" label={p?.reroutes_text ?? undefined}
      class={panel.dim ? 'dim' : ''} style="--row-cols: 28px minmax(7.5rem, 1fr) auto"
      grow={{ rows: shows.routeRows }} data-test="moves">
      {#each sections.routes as r, i (i)}
        <ListSection label="{r.from} → {r.to}" summary={r.count} test="route" />
        {#each r.tracks as t (t.track_id)}{@render track(t, null)}{/each}
      {/each}
    </Surface>
  {/if}
{/snippet}

{#snippet after()}
  {#if p && q}
    {#if counted?.text}
      <NoteCard tone="warn" title={counted.text} class={countOld ? 'dim' : ''} data-test="save-warning">
        {[R1, R2, U1].join(' ')}</NoteCard>
    {/if}
    <div class="safe" class:dim={panel.dim} data-test="checklist">
      <Hint wrap text={LEAVE_HINT} data-test="leave-hint" />
      {#if p.checklist_text}<InfoTip label="What this change keeps safe">{p.checklist_text}</InfoTip>{/if}
    </div>
  {:else if p && p.checklist_text}
    <!-- what stays safe, in one line above Save (the tracks list keeps the height); the full list behind the ⓘ -->
    <div class="safe" class:dim={panel.dim} data-test="checklist">
      <Hint text="Nothing is deleted · at the next sync" />
      <InfoTip label="What this change keeps safe">{p.checklist_text}</InfoTip>
    </div>
  {/if}
{/snippet}

{#snippet foot()}
  {#if p && q}
    <!-- the main action sits by Undo, as in every foot; the long "leave" save gets the full width above (1100 px) -->
    <div class="foot two">
      <WriteButton wide busy={saving} disabled={panel.dim} title={panel.dim ? 'Working out what changes…' : undefined}
        onpointerenter={() => (leaving = true)} onpointerleave={() => (leaving = false)}
        onfocus={() => (leaving = true)} onblur={() => (leaving = false)}
        onclick={() => question && onsave(saveFiles(question, 'leave'), [])} data-test="save-leave">Save, leave files where they are</WriteButton>
      <div class="line">
        <Button disabled={saving} onclick={onundo} data-test="undo">Undo</Button>
        <WriteButton wide variant="filled" busy={saving} disabled={panel.dim || !qMoving}
          title={panel.dim ? 'Working out what changes…' : !qMoving ? 'Tick the files to move first.' : undefined}
          onclick={() => question && onsave(saveFiles(question, 'move'), saveItems(question))} data-test="save-move">Save and move the files</WriteButton>
      </div>
    </div>
  {:else}
    <div class="foot">
      <Button disabled={!dirty || saving} onclick={onundo} data-test="undo">Undo</Button>
      <WriteButton wide variant="filled" busy={saving} disabled={save.off} title={save.title}
        onclick={() => onsave(null, [])} data-test="save">Save</WriteButton>
    </div>
  {/if}
{/snippet}

<Panel {head} fill={hasFill ? fill : undefined} {after} {foot} />

<style>
  .part { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0;
    transition: opacity var(--t-state) var(--ease); }
  .dim { opacity: var(--dim-locked); }
  .pair { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); }
  .working { display: flex; align-items: center; gap: var(--s-2); color: var(--text-muted); }
  /* the engine's note sits in the badge's column. Its column gives way before the name column goes under 7.5rem (the room
     a folder under the song needs), so in a narrow list (277 px at 1100) the note wraps to two lines and the song name
     is the one that shortens; in a wide list the note stays on one line */
  .note { color: var(--text-label); text-align: right; line-height: 1.25; white-space: normal; text-wrap: balance; }
  .after { min-width: 32px; text-align: right; color: var(--text-strong); font-weight: var(--fw-semi); }
  .diff { min-width: 28px; text-align: right; color: var(--text-muted); font-size: var(--fs-label); }
  .gain { color: var(--accent-text); }
  .top { color: var(--text-strong); font-weight: var(--fw-semi); }
  .safe { display: flex; align-items: center; gap: var(--s-2); min-width: 0; }
  .safe > :global(:first-child) { min-width: 0; }
  /* a Hint that wraps fills the line and puts the ⓘ at the edge: room for the ⓘ's 22 px hit ring (margin -2 px) */
  .safe:has(> :global(.hint.wrap)) { padding-right: 2px; }
  .foot { display: flex; gap: var(--s-2); }
  .foot.two { flex-direction: column; }
  .line { display: flex; gap: var(--s-2); }
</style>

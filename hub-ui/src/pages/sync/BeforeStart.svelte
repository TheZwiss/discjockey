<script lang="ts">
  // Before the start (docs/archive/pre-public/hub-ui-pages/sync-REDESIGN.md; issue 36): the playlists switch in the
  // browser column on the left (the chrome; `syncScope`), the plan in the middle under the kinds at a glance
  // (KindStrip) with ticks and search, "This run" on the right (how many downloads, the two weekly checks, Start sync). While the playlists are read, a card says which
  // playlist; nothing to do → "Up to date" with the last sync. They are read by themselves once per app session (the
  // hub when it opens, else this page when it opens first; shouldAutoRead) and by the backend whenever playlists.txt
  // changes; otherwise only with "↻ Read playlists".
  import { onDestroy, onMount, untrack } from 'svelte';
  import {
    Button, EmptyState, Hint, NoteCard, PageHeader, ProblemCard, SearchField, Skeleton, WriteButton,
  } from '$lib/components';
  import { ListPanelFrame } from '$lib/frames';
  import { api, rekordboxStatus, runJob } from '$lib/bridge/client';
  import type { Fail, PlaylistRow, PreviewAction, RekordboxStatus, RunSummary, SyncPreview } from '$lib/bridge/types';
  import { bumpData, dataVersion, hub, readBlock, readBlocked, refreshHub, syncRunning, writeBlockedReason } from '$lib/stores/hub';
  import { toasts } from '$lib/stores/toasts';
  import { getPref, setPref } from '$lib/prefs';
  import { markReady } from '$lib/ready';
  import { latestOnly } from '$lib/latest';
  import { sayInBody } from '$lib/stores/shell';
  import { artistTitle, plural } from '$lib/format';
  import { planCounts as publishedCounts, syncScope } from '$lib/stores/syncScope';
  import { carryTicks } from './selection';
  import {
    PREF_HOW_MANY, chosenOf, dayBarEmpty, enginePresets, everyOff, inRunOrder, kindShares, leftOutBody, planCounts, sectionOf, stripLine, weeklyItems, inScope, isDownload, matches, nextSyncSet,
    mayWaitToday, downloadsInScope, choiceFor, presetSelected, readHowMany, runTotals, scopeSet, sections, shouldAutoRead, shownPreset,
    NOTHING_TODAY, leftOutCount, readBlockLine, runsNothingToday, sectionCounts, startLabel, startNote, toggleScope,
    type HowMany, type Section,
  } from './planModel';
  import { keepDetail, lastSyncStats, lastSyncView, needsDetail, type LastSyncDetail } from './endModel';
  import ReadingCard from './plan/ReadingCard.svelte';
  import PlanRows from './plan/PlanRows.svelte';
  import PlanFolds from './plan/PlanFolds.svelte';
  import RunPanel from './plan/RunPanel.svelte';
  import KindStrip from './plan/KindStrip.svelte';
  import UpToDate from './plan/UpToDate.svelte';
  import UpToDatePanel from './plan/UpToDatePanel.svelte';

  let preview = $state<SyncPreview | null>(null);
  let problem = $state<Fail | null>(null);
  let loading = $state(true);
  let ticked = $state(new Set<string>());
  let known = new Set<string>();
  const scope = $derived($syncScope);
  /** a preset, or 'custom' once ticked by hand; null until the first preview gives the default */
  let howMany = $state<HowMany | 'custom' | null>(readHowMany(getPref<unknown>(PREF_HOW_MANY, null)));
  let query = $state('');
  /** undefined until the dashboard answers; null: no sync has run */
  let lastRun = $state<RunSummary | null | undefined>(undefined);
  let upgrades = $state<number | null>(null);
  let lastDetail = $state<LastSyncDetail | null>(null);
  let starting = $state(false);
  let startProblem = $state<Fail | null>(null);
  let neverBusy = $state<string | null>(null);

  // left null: no daily limit (only free sources are set up), so nothing waits for tomorrow
  const limitLeft = $derived(preview?.estimate ? preview.estimate.left : 0);
  const left = $derived(limitLeft === null ? Number.POSITIVE_INFINITY : Math.max(0, limitLeft));
  const limit = $derived(preview?.estimate?.limit ?? 0);
  const ordered = $derived(inRunOrder(preview));
  const scoped = $derived(ordered.filter((a) => inScope(a, scope)));
  const total = $derived(downloadsInScope(ordered, scope));
  const presetList = $derived(enginePresets(preview?.presets ?? []));
  // what Start sends: only ticked rows in scope (issue 37: a song whose every collection is off is never sent)
  const chosen = $derived(chosenOf(ordered, ticked, scope));
  // Later counts only what's in scope, so it agrees with "All N" and the days (issue 7)
  const totals = $derived(runTotals(chosen, total, left, limit,
    preview?.estimate?.minutes_by_downloads ?? []));
  // only downloads that wait for the next sync are ticked: a run would do nothing today, so Start is off (Task 9B ruling)
  const nothingToday = $derived(runsNothingToday(chosen.length, totals.downloads, totals.uses));
  const nextSync = $derived(nextSyncSet(ordered, ticked, scope, left));
  // some ticked download may wait while others run today (fixed while the plan is)
  const mayWait = $derived(mayWaitToday(ordered.filter(isDownload).length, left));
  // the collections' names (the preview's), for the sections a row stands under
  const names = $derived(preview?.collections ?? {});
  const sectionName = (a: PreviewAction) => sectionOf(a, scope, names);
  const shares = $derived(kindShares(ordered, scope, names));
  const weekly = $derived(weeklyItems(ordered, scope));
  // every playlist and folder that has rows in the plan switched off (the strip says it so, not just "everything")
  const everyListOff = $derived(everyOff(ordered, scope));
  // the column's switch tooltips: what each playlist and folder holds for the sync, only while a plan is on screen
  $effect(() => { publishedCounts.set(hasPlan ? planCounts(ordered, scope) : null); });
  onDestroy(() => publishedCounts.set(null));
  const visible = $derived(scoped.filter((a) => matches(a, query)));
  const sectionList = $derived<Section[]>(sections(visible, preview?.folders ?? [], sectionName).map((s) =>
    ({ ...s, ...sectionCounts(scoped.filter((a) => sectionName(a) === s.folder), ticked, nextSync) })));
  const searching = $derived(query.trim() !== '');
  const hidden = $derived(ordered.length - scoped.length);

  const reading = $derived($hub.refresh_running || !!preview?.read_status.reading);
  // the shared store first (it also knows a missing login before any read failed), so this card, the banner on
  // other pages and the header slot say the same state with the same words (spec §11)
  const readProblem = $derived($readBlock?.kind ?? preview?.read_status.problem ?? null);
  const problemService = $derived($readBlock?.service ?? preview?.read_status.problem_service ?? null);
  // the engine's words for it, from the read status that named it: a missing login is headed by the block's own words
  // (the last read's problem may be another one), an expired one by the read's
  const readSaid = $derived(!$readBlock ? preview?.read_status.said
    : $readBlock.kind === 'login_expired' ? $hub.read_status?.said
    : $hub.read_status?.login_block ?? $hub.read_status?.said);
  // what a missing or expired login affects: the switched-on lines of that service (playlists.txt is local, so this
  // is cheap); until it answers the line speaks of "your Qobuz playlists" without promising anything
  let lines = $state<PlaylistRow[] | null>(null);
  $effect(() => {
    const svc = problemService;
    void $dataVersion;
    if (!svc || (readProblem !== 'not_set_up' && readProblem !== 'login_expired')) return;
    void api.playlists().then((r) => { lines = r.ok ? r.rows : null; });
  });
  const problemLine = $derived(problemService && (readProblem === 'not_set_up' || readProblem === 'login_expired')
    ? readBlockLine(readProblem, problemService, lines) : undefined);
  const lastView = $derived(lastSyncView(lastRun, lastDetail));
  // up to date with no sync ever and nothing that could be better: the frame's empty panel, not a blank Panel
  const upToDatePanel = $derived(preview?.empty === 'up_to_date'
    && !(lastView === null && !upgrades && !$hub.sidebar?.todo));
  const hasPlan = $derived(!!preview && preview.empty === null && ordered.length > 0);
  const neverBlocked = $derived($writeBlockedReason);
  // the shell's banners stay off only for what this view says itself (lib/stores/shell.ts): the console while Start
  // and its Hint show (a plan), Spotify while the card above the plan can show (a preview); up to date and the empty
  // states have no Start, so the console banner stays there (final review I1). While loading, both are claimed: the
  // body says them in nearly every outcome, and a banner drawn over the skeleton would jump away when the plan comes
  $effect(() => sayInBody({ console: loading || hasPlan, readStatus: loading || (!problem && !!preview) }));
  const startTitle = $derived($hub.console ? `${$hub.console.sentence_text} Its progress shows there.`
    : scoped.length === 0 ? 'Everything is switched off' : chosen.length === 0 ? 'Nothing ticked' : nothingToday ? NOTHING_TODAY : undefined);

  /** Ticks what the engine's preset for this choice holds; a choice the plan doesn't offer changes nothing. */
  function applyPreset(h: HowMany) {
    const ids = preview ? presetSelected(preview.presets, h, total, left) : null;
    if (ids) ticked = new Set(ids);
  }

  // two quick data bumps (a JobFinished, then a refresh) can answer out of order: only the newest reply is applied
  const PLAN_KEEP_MS = 60 * 60_000;
  const previews = latestOnly();
  const dashboards = latestOnly();
  async function load() {
    const ticket = previews.next();
    const r = await api.sync_preview();
    if (!previews.isLatest(ticket)) return;
    loading = false;
    if (!r.ok) { problem = r; markReady('sync'); return; }
    problem = null;
    const first = preview === null;
    const prev = { ticked, known };
    preview = r;
    known = new Set(inRunOrder(r).map((a) => a.id));
    howMany = choiceFor(howMany, r.presets, r.default_how_many, total, left);
    if (howMany === 'custom') ticked = carryTicks(r, first ? null : prev);
    else if (howMany !== null) applyPreset(howMany);
    if (r.empty === 'up_to_date') void loadUpToDate();
    markReady('sync');
    if (first) autoRead(r);
  }
  async function loadUpToDate() {
    // the newest run is the dashboard's last_runs[0], so one call gives it and the upgrades count
    const ticket = dashboards.next();
    const dash = await api.dashboard();
    // an older reply would set lastRun back, and keepDetail would then drop the newer run's details (final review M12)
    if (!dashboards.isLatest(ticket)) return;
    if (dash.ok) { lastRun = dash.last_runs[0] ?? null; upgrades = dash.needs_you.upgrades; }
    else if (lastRun === undefined) lastRun = null;
    // the panel counts the last run as its end screen does and waits for these details (lastSyncView); a reply that
    // comes after a newer run took its place is dropped
    const id = lastRun?.run_id;
    if (!id || !needsDetail(lastDetail, id)) return;
    const r = await api.run(id);
    lastDetail = keepDetail(lastDetail, { run_id: id, stats: r.ok ? lastSyncStats(r.run) : 'failed' }, lastRun?.run_id);
  }
  /** The session's one automatic read, if the hub hasn't started it yet (never during a read or a sync). */
  function autoRead(r: SyncPreview) {
    if (!shouldAutoRead(r, { refreshRunning: $hub.refresh_running, syncRunning: $syncRunning })) return;
    void runJob(api.refresh(true), { success: false, quiet: true });
  }

  // Auto-upgrade (issue 33 stage C): whether rekordbox runs now, read when the page opens and whenever the window gets
  // focus back (the user quits rekordbox, then returns to Discjockey); only the newest answer counts. null: not known,
  // so the note under Start stays out.
  let rekordbox = $state<RekordboxStatus | null>(null);
  const rekordboxReads = latestOnly();
  async function readRekordbox() {
    const ticket = rekordboxReads.next();
    const r = await rekordboxStatus();
    if (rekordboxReads.isLatest(ticket)) rekordbox = r;
  }
  onMount(() => {
    void load();
    void readRekordbox();
    const onFocus = () => void readRekordbox();
    window.addEventListener('focus', onFocus);
    // the engine keeps the shown plan for a day and saves it again whenever a preview is asked (`PLAN_RESAVE`): a page
    // left open for longer asks once an hour, so Start never meets "That plan is more than a day old". The ticks stay
    // (`carryTicks`).
    const keepPlan = setInterval(() => void load(), PLAN_KEEP_MS);
    return () => { window.removeEventListener('focus', onFocus); clearInterval(keepPlan); };
  });
  const note = $derived(startNote({ consoleText: $hub.console?.text ?? null, nothingToday, auto: preview?.auto_upgrade ?? null,
    rekordboxRunning: rekordbox ? rekordbox.running : null }));
  let seen = -1;
  $effect(() => {
    const v = $dataVersion;
    if (seen !== -1 && v !== seen) untrack(() => void load());
    seen = v;
  });

  // ---------- ticks ----------
  function toggle(a: PreviewAction) {
    const id = a.id;
    const next = new Set(ticked);
    if (next.has(id)) next.delete(id); else next.add(id);
    ticked = next;
    howMany = 'custom';
  }
  function tickFolder(folder: string, on: boolean) {
    const next = new Set(ticked);
    for (const a of scoped) if (sectionName(a) === folder) { if (on) next.add(a.id); else next.delete(a.id); }
    ticked = next;
    howMany = 'custom';
  }
  /** "Sync only this artist": exactly the matches in scope are ticked. */
  function tickOnlyMatches() {
    ticked = new Set(visible.map((a) => a.id));
    howMany = 'custom';
  }
  function pickHowMany(h: HowMany) {
    howMany = h;
    setPref(PREF_HOW_MANY, h);
    applyPreset(h);
  }
  function changeWeekly(key: string) {
    syncScope.update((s) => toggleScope(s, 'kinds', key));
  }
  /** All · None in the Weekly checks group: both on or off at once. */
  function changeWeeklyAll(keys: string[], on: boolean) {
    syncScope.update((s) => scopeSet(s, 'kinds', keys, on));
  }

  // ---------- never download ----------
  async function never(a: PreviewAction) {
    neverBusy = a.track_id;
    const r = await runJob(api.never_download([a.track_id], true), { success: false });
    neverBusy = null;
    if (r.ok) {
      toasts.show({ tone: 'success', title: `Won't download ${artistTitle(a.artist, a.title)}`,
        body: 'It stays in your playlist. Find it under "Never download" below the plan.',
        action: { label: 'Undo', onclick: () => void again(a) } });
    }
  }
  async function again(a: PreviewAction) {
    neverBusy = a.track_id;
    const r = await runJob(api.never_download([a.track_id], false), { success: false });
    neverBusy = null;
    if (r.ok) toasts.show({ tone: 'success', title: `Back in the plan: ${artistTitle(a.artist, a.title)}` });
  }

  // ---------- start ----------
  async function start() {
    if (!preview || !chosen.length || nothingToday) return;
    starting = true;
    startProblem = null;
    // the engine's record of what was started (`last_sync`) is read as soon as the job has an id: the live view names the songs from it
    const started = api.start_sync(preview.plan_id, chosen.map((a) => a.id)).then((r) => { if (r.ok) void refreshHub(); return r; });
    const out = await runJob(started, { quiet: true });
    starting = false;
    if (!out.ok && out.job_id === null) {
      startProblem = { ok: false, kind: out.kind, message: out.message, said: out.said };
      void load();   // an expired or pruned plan is replaced at once; the refusal shows as before
    }
  }
</script>

{#snippet main()}
  <div class="before" data-test="sync-before">
    <PageHeader title="Sync" readStatus readStatusInBody />

    {#if loading}
      <Skeleton height={28} />
      <Skeleton lines={8} height={28} />
    {:else if problem}
      <ProblemCard kind={problem.kind} said={problem.said} onretry={bumpData} />
    {:else if preview}
      <!-- The read's problem is said here once (the banner stays off on this view): no Retry, since Read playlists
           sits in the header slot right above, its one place (spec §11) -->
      {#if readProblem && readSaid}
        <div data-test="read-problem">
          <ProblemCard kind={readProblem} said={readSaid} hint={problemLine} />
        </div>
      {/if}
      {#if reading}<ReadingCard progress={$hub.read_progress} stale={hasPlan || preview.empty === 'up_to_date'} />{/if}

      {#if preview.empty === 'up_to_date'}
        <UpToDate tracks={preview.in_playlists} playlists={preview.folders.length}
          waitingAnswers={preview.waiting_answers} />
        <PlanFolds {preview} busy={neverBusy} blocked={neverBlocked} onagain={again} />
      {:else if preview.empty || !hasPlan}
        <!-- "Read your playlists above" only while that button works; else the card above says why -->
        {#if !reading}<EmptyState kind={preview.empty ?? 'up_to_date'}
          body={preview.empty === 'no_preview' && $readBlocked ? '' : undefined} />{/if}
      {:else}
        <KindStrip kinds={shares.kinds} total={shares.total} line={stripLine(shares.total, shares.playlists, shares.folders, everyListOff)} />
        <div class="search">
          <SearchField bind:value={query} placeholder="Find an artist or title…" shortcut="cmd+f" />
        </div>
        {#if searching}
          <div class="found" data-test="sync-search-head">
            {#if visible.length}
              <span>{plural(visible.length, 'match', 'matches')}</span>
              <Button size="sm" onclick={tickOnlyMatches} data-test="sync-tick-only">Tick only these</Button>
            {:else}
              <span>Nothing matches “{query.trim()}”.</span>
              <Button size="sm" variant="link" onclick={() => (query = '')}>Clear search</Button>
            {/if}
          </div>
        {/if}
        <div class="plan" class:dim={reading} data-test="sync-plan">
          <PlanRows sections={sectionList} {ticked} {nextSync} {mayWait} {neverBlocked} ontoggle={toggle} onfolder={tickFolder}
            onnever={never} />
          {#if hidden > 0 && !searching}
            <!-- a NoteCard, not a Hint: the controls it explains sit in the other column, and a Hint goes directly
                 under its own control (design language §2 "everything sits in a container", §5 Text; issue 7) -->
            <NoteCard title="{leftOutCount(hidden, scoped.length)} left out" data-test="sync-hidden">
              {leftOutBody(scope)}</NoteCard>
          {/if}
        </div>
        <PlanFolds {preview} busy={neverBusy} blocked={neverBlocked} onagain={again} />
      {/if}
    {/if}
  </div>
{/snippet}

{#snippet startArea()}
  {#if note?.kind === 'rekordbox-open'}
    <!-- a NoteCard, not a Hint: the sentence runs over three lines in the 360 px panel (a Hint is one cut line) and warns
         that something waits (design language §6). Above Start, not under it: the foot grows upward, so a note under
         the button moves it when rekordbox quits (stage review B7) -->
    <NoteCard tone="warn" data-test="sync-rekordbox-open">{note.text}{#if note.place}<span class="place"
      data-test="sync-place-open">{note.place}</span>{/if}</NoteCard>
  {:else if note?.kind === 'place-open'}
    <!-- the missing songs' better versions wait for rekordbox as the upgrades do: the same warn note, above Start -->
    <NoteCard tone="warn" data-test="sync-place-open">{note.text}</NoteCard>
  {/if}
  <!-- why the last Start was refused, whole (the reason is in the detail): above Start as the notes are -->
  {#if startProblem}<ProblemCard kind={startProblem.kind} said={startProblem.said} alert />{/if}
  <WriteButton variant="filled" wide onclick={start} busy={starting} busyLabel="Starting…"
    disabled={chosen.length === 0 || nothingToday || $hub.console_running} title={startTitle} data-test="start-sync">
    {startLabel(chosen.length, totals.downloads, totals.uses)}</WriteButton>
  {#if note?.kind === 'console'}<Hint text={note.text} data-test="sync-console" />
  {:else if note?.kind === 'nothing-today'}<Hint text={note.text} data-test="sync-nothing-today" />
  {:else if note?.kind === 'auto-plan'}<Hint text={note.text} wrap balance={false} data-test="sync-auto-plan" />
    {#if note.place}<Hint text={note.place} wrap balance={false} data-test="sync-place" />{/if}
  {:else if note?.kind === 'place'}<Hint text={note.text} wrap balance={false} data-test="sync-place" />
  {:else if note?.kind === 'rekordbox-open' || note?.kind === 'place-open'}<span class="slot" aria-hidden="true"></span>
  {/if}
{/snippet}

{#snippet panel()}
  {#if hasPlan}
    <RunPanel summary={totals} left={limitLeft === null ? null : left} {limit} presets={presetList}
      accounts={preview?.estimate?.accounts ?? []}
      howMany={shownPreset(howMany ?? 'custom', presetList, total, left)} {weekly}
      dayEmpty={dayBarEmpty(scoped.length, chosen.length)} onhowmany={pickHowMany} onweekly={changeWeekly}
      onweeklyall={changeWeeklyAll} start={startArea} waitingAnswers={preview?.waiting_answers ?? 0}
      deferredChecks={preview?.deferred_checks ?? 0} />
  {:else if upToDatePanel}
    <UpToDatePanel last={lastRun ?? null} view={lastView} todo={$hub.sidebar?.todo ?? null} {upgrades} />
  {/if}
{/snippet}

<ListPanelFrame {main} panel={hasPlan || upToDatePanel ? panel : null}
  emptyPanel={reading ? 'The plan shows here when your playlists are read.' : preview?.empty === 'up_to_date'
    ? 'Your last sync shows here.' : 'The plan for the next sync shows here.'} />

<style>
  .before { display: flex; flex-direction: column; gap: var(--s-3); }
  /* the line the plan Hint takes under Start while rekordbox is closed, kept free while the warning stands above: the
     button stays where it is when rekordbox quits */
  .slot { height: calc(var(--fs-small) * 1.4); }
  /* the placement's sentence after the upgrades' in the one warn note: its own line, the note's text */
  .place { display: block; margin-top: var(--s-1); }
  .search { display: flex; }
  .search :global(.sf) { flex: 1; }
  .found { display: flex; align-items: center; gap: var(--s-3); color: var(--text-muted); font-size: var(--fs-small); }
  .plan { display: flex; flex-direction: column; gap: var(--s-3); transition: opacity var(--t-state) var(--ease); }
  .plan.dim { opacity: var(--dim-locked); }
</style>

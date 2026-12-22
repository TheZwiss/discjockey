<script lang="ts">
  // Library (spec §5.4; plan library stage 5 A6, notes N5–N7 and N14, mockup design-system/library-layout.html): on
  // ListPanelFrame (`wide`, the table gets up to 1200 px) in inspector mode. The list area: the header (title, the
  // subtitle's parts that drop whole, the track search, the details toggle), the collection at a glance as a 72 px
  // SummaryStrip, the quality filter as one Segmented, then the tracks as one table Surface that fills the height and
  // scrolls in place (LibraryTable). No docked panel: the docked panel squeezed the table, so the selected track's
  // details (TrackDetails, the same cards as To-do's, its decisions decided here as there) are an inspector that comes when wanted: picking a track (a
  // click, ↑ ↓) opens it, it follows the selection and stays open (remembered, closed at first). It never stands
  // empty: with no track selected, or the selected one off the table (filtered or searched away, gone, an empty
  // folder), it closes and the toggle waits, disabled, until there is a track again (`detailsStand`). Closing it with the
  // toggle or ⌘I hides it by hand: picks then only select, and the toggle shows the choice in words ("Show details",
  // a dashed outline, the glyph struck through) until the user opens the details by hand (the toggle, ⌘I, a quality
  // badge, the menu's Show details); the rules are `detailsAfter` in stores/chrome.ts. A right-click selects without
  // opening (the menu is what it asks for). A double-click or Enter plays. Below 1240 px the open inspector steps the
  // browser column back behind the rail (the chrome's job, stores/chrome.ts).
  // Several rows can be selected (issue 33 stage D, plan §6.0.1, §6.2; the table's keys in LibraryTable): one row shows
  // its details, two or more the AIFF batch panel for them (`AiffBatchPanel`, scope `tracks`), and the header's
  // "Make AIFF…" the plan for every lossless file of the view (scope `lossless`; the selection clears, a pick of a row
  // goes back to the details, Cancel to the selection it came from). The route's `?track=` is the anchor; a batch
  // subject is told to the chrome (`batchSubject`), so the inspector never stands empty without a track in the route.
  // While the batch runs the table follows it, a fresh answer per file done; the selection stays on the same tracks.
  // The views (plan library stage 5, B6): a playlist lists its songs in its order (`#`), a song without a file too
  // (Waiting / NOT FOUND, its details from the row itself), then the other files of its folder in an `Also in this
  // folder` section; a folder view has its own columns (Subfolder, Playlist). Each view kind remembers its own sort.
  // The header's second line, the filter strip, the empty states and a song without a file are worded by the engine's
  // answer; a playlist never read has Read playlists in the header's read-status slot (its one place, design language
  // §4); a watched folder with too many crates for the sidebar links to Settings' list, where the user picks the ones
  // to show.
  import { untrack, type ComponentProps } from 'svelte';
  import {
    Button, EmptyState, PageHeader, ProblemCard, SearchField, Segmented, Skeleton, Spectrum, SummaryStrip, Surface,
  } from '$lib/components';
  import { AiffBatchPanel, aiffBatch } from '$lib/decisions';
  import { NONE, escape as escapeSelection, only, single, type Selection } from '$lib/components/selectionModel';
  import { ListPanelFrame } from '$lib/frames';
  import { api } from '$lib/bridge/client';
  import type {
    Action, Fail, Library, LibraryFilter, LibrarySort, LibraryView, TrackDetail,
  } from '$lib/bridge/types';
  import { filesVersion, hub } from '$lib/stores/hub';
  import {
    batchSubject, detailsHidden, detailsShown, detailsSubject, pickTrack, showDetails, toggleInspector, trackOffTable,
  } from '$lib/stores/chrome';
  import { artistTitle } from '$lib/format';
  import { batchListStep } from '../todo/todoModel';
  import { player } from '$lib/stores/player';
  import { listen } from '$lib/listen';
  import { toasts } from '$lib/stores/toasts';
  import { getPref, setPref } from '$lib/prefs';
  import { buildHash, go, keyTarget, libraryHref, libraryTarget, respellLibrary, settingsFolderHref, targetKey } from '$lib/router';
  import { markReady } from '$lib/ready';
  import LibraryTable from './LibraryTable.svelte';
  import TrackDetails from './TrackDetails.svelte';
  import {
    LEGACY_SORT_KEY, LIBRARY_FILTERS, allRows, inspectorSubject, isBatchSubject, keepTableSelection, filterKey, heldRow, holdApplies, answeredPlace, askPlace,
    askKey, filterFallsBack, keptOnFailure, type AskInputs,
    nextSort, offTable, withHeld, type Hold,
    playQueue, playlistColumnFor, artistColumnFor, shownSort, rowOf, sortKey, tableKind, targetTitle,
    viewSort,
    type SortColumn,
  } from './libraryModel';

  let { params, query }: { params: Record<string, string>; query: URLSearchParams } = $props();
  type Spec = ComponentProps<typeof Spectrum>['spectrum'];

  // the route's collection (router.libraryTarget) as one string: `target` changes only when it does, not on ?track=
  const folder = $derived(targetKey(libraryTarget(params)));
  const target = $derived(keyTarget(folder));
  // each view kind's sort as the user chose it, here or saved; null: the engine's own order for the view
  let sorts = $state<Partial<Record<LibraryView, LibrarySort>>>({});
  const sortOf = (v: LibraryView): LibrarySort | null => sorts[v]
    ?? viewSort(v, getPref<string | null>(sortKey(v), null), getPref<string | null>(LEGACY_SORT_KEY, null));
  let filter = $state<LibraryFilter>('all');
  let search = $state('');
  let q = $state('');
  let lib = $state<Library | null>(null);
  /** the collection (`folder`) `lib` is the answer for */
  let libFor = $state<string | null>(null);
  // an answer can be of another place than the address (`answeredPlace`): the address then takes it and nothing starts
  // over. `respelled`: the collection the address is changing to; `askedWith`: the last call's inputs (`askKey`; the
  // respelled address asks nothing)
  let respelled: string | null = null;
  let askedWith = '';
  let libError: Fail | null = $state(null);
  let loading = $state(true);
  // the selection: its keys (track ids) and the anchor, which `?track=` in the route names; `selected` is the one track
  // whose details show (a selection of several shows the batch panel instead)
  let sel = $state<Selection>(single(untrack(() => query.get('track'))));
  const selected = $derived(only(sel));
  // the header's "Make AIFF…" plan stands in the inspector (the selection it came from, for Cancel and Done)
  let viewOpen = $state(false);
  let viewFrom: Selection = NONE;
  // the track just acted on in the details stays on the table and selected (libraryModel Hold, keepHeld)
  let hold = $state<Hold | null>(null);
  $effect(() => {
    const h = hold;
    if (h && (selected !== h.id || !holdApplies(h, folder, q, filter))) untrack(() => { hold = null; });
  });

  let detail = $state<TrackDetail | null>(null);
  let detailLoading = $state(false);
  let gone = $state(false);
  let detailError = $state<Fail | null>(null);
  let spectrum = $state<Spec>(null);
  let spectrumLoading = $state(false);
  let spectrumError = $state<string | null>(null);
  let upgradeSpectrum = $state<Spec>(null);
  /** the files version the current spectrum was drawn at: a replace keeps the file's name (and so its audio_url) but
   *  not its sound, so a new version draws it again (the old picture stays meanwhile) */
  let spectrumAt = -1;
  let ready = false;
  let retry = $state(0);

  // folder change → its remembered filter, a fresh search, and no failure of the collection left
  $effect(() => {
    const f = folder;
    // the same collection under the engine's spelling: its filter, search and selection stay
    if (f !== null && f === respelled) { respelled = null; return; }
    untrack(() => {
      const saved = getPref<string>(filterKey(keyTarget(f)), 'all');
      filter = ((LIBRARY_FILTERS as string[]).includes(saved) ? saved : 'all') as LibraryFilter;
      search = '';
      q = '';
      libError = null;
      // a selection of several rows is the old folder's: this one starts from the route's track
      if (sel.keys.length > 1 || viewOpen) { viewOpen = false; sel = single(query.get('track')); }
    });
  });
  // ?q= from the browser column's hand-off ("Search tracks for “…”", plan library stage 5 A5, notes N3): the text goes
  // into the track search at once (no debounce), over every quality, and the field takes the focus; the route then
  // drops the q, so the search is the page's own again (clearing it, a reload, Back don't bring the text back). After
  // the folder's effect above, which starts a folder with an empty search.
  const handed = $derived(query.get('q'));
  let searchInput: HTMLInputElement | undefined = $state();
  $effect(() => {
    const text = handed;
    if (text === null) return;
    untrack(() => {
      search = text;
      q = text.trim();
      filter = 'all';
      const rest = new URLSearchParams(query);
      rest.delete('q');
      const qs = rest.toString();
      void go(`${libraryHref(target)}${qs ? `?${qs}` : ''}`, { replace: true });
      requestAnimationFrame(() => searchInput?.focus());
    });
  });
  // ?track= from outside (sidebar, other pages)
  $effect(() => {
    const t = query.get('track');
    if (t !== untrack(() => sel.anchor)) { sel = single(t); if (t) viewOpen = false; }
  });
  // 200 ms debounce for the search
  $effect(() => {
    const v = search;
    const h = setTimeout(() => { q = v.trim(); }, 200);
    return () => clearTimeout(h);
  });

  // the view the page shows and so its sort: the answer's, before one the address's. The fetch doesn't follow it:
  // each call takes its own view's sort (askPlace), and a sort chosen by the user (`sorts`) asks again.
  const view = $derived<LibraryView>(lib && libFor === folder ? lib.view : target.kind);
  // the head's arrow: the chosen sort, else the order the answer says its rows are in
  const sort = $derived(sortOf(view) ?? lib?.sort ?? null);
  // whether the Playlist column can say anything (libraryModel.playlistColumnFor): the collection's last answer without
  // search or filter, held while one is on so the columns don't jump; before one, the answer at hand
  let playlistHeld = $state<{ for: string | null; value: boolean; artist: boolean } | null>(null);
  let libTurn = 0;
  $effect(() => {
    const inputs: AskInputs = { folder, q, filter, sorts: { ...sorts }, files: $filesVersion, retry };
    if (askKey(inputs) === askedWith) return; // the address was only respelled
    askedWith = askKey(inputs);
    const { folder: f, q: text, filter: filt, sorts: chosen } = inputs;
    const turn = ++libTurn;
    untrack(() => { loading = true; });
    const order = (v: LibraryView) => chosen[v] ?? sortOf(v);
    const asked = keyTarget(f);
    const ask = (v: LibraryView, key: string | null, s: LibrarySort | null) => api.library(v, key, text, filt, s);
    void askPlace(asked, ask, order).then(async (r) => {
      if (turn !== libTurn) return;
      // an answer of another place: a row held in the collection asked for doesn't follow into it
      const there = r.ok ? answeredPlace(asked, r) : null;
      if (r.ok && !there) r = await keepHeld(r, order, turn);
      if (turn !== libTurn) return;
      loading = false;
      if (r.ok) {
        let answered = f;
        if (there && respellLibrary(asked, there)) {
          answered = respelled = targetKey(there);
          askedWith = askKey({ ...inputs, folder: answered });
        }
        lib = r;
        libFor = answered;
        if (!text && filt === 'all') playlistHeld = { for: answered, value: playlistColumnFor(r), artist: artistColumnFor(r) };
        libError = null;
        if (filterFallsBack(r.chips, filter, q, holdApplies(hold, folder, q, filter))) setFilter('all');
      } else {
        // the full card then, with its retry, under the route's title
        if (!keptOnFailure(libFor, f)) { lib = null; libFor = null; }
        libError = r;
      }
      if (!ready) { ready = true; markReady('library'); }
    });
  });

  // the held track (Hold) on a new answer: still listed, it stays selected; a duplicate's Keep that took its row (its
  // file went, or the engine's heir renamed it) moves the selection to the track that has the kept file now. Not
  // listed (filtered away: a replace under "Upgrade ready" leaves it lossless), its row is asked from the same view
  // without filter and search, then from All tracks, and put back where it stood, so the details keep its result and
  // Undo instead of closing. Not found anywhere: the details say the track isn't here any more. An answer that came
  // too late (`turn` is no longer the last call's, or the hold is gone) moves nothing.
  async function keepHeld<L extends Library>(r: L, order: (v: LibraryView) => LibrarySort | null,
    turn: number): Promise<L> {
    const h = hold;
    if (!holdApplies(h, folder, q, filter)) return r;
    const follow = (id: string) => { if (id !== h.id) { hold = { ...h, id }; select(id, false); } };
    const here = heldRow(allRows(r), h);
    if (here) { follow(here.track_id); return r; }
    const before = libFor === folder ? lib : null;
    const own = { view: r.view, key: r.key };
    for (const c of r.view === 'all' ? [own] : [own, { view: 'all' as const, key: null }]) {
      const a = await api.library(c.view, c.key, '', 'all', order(c.view));
      if (turn !== libTurn || hold !== h) return r;
      if (!a.ok) continue;
      const row = heldRow(allRows(a), h);
      if (row) { follow(row.track_id); return withHeld(r, row, before, h.id); }
    }
    return r;
  }
  // gone from the page: an answer still on its way writes nothing and moves nowhere
  $effect(() => () => { libTurn++; trackTurn++; });
  function acted(keep: string[] | null) {
    if (selected) hold = { id: selected, keep, folder, q, filter };
  }

  let trackTurn = 0;
  let trackRetry = $state(0);
  // the selected row when it is a song without a file: its details come from the row (the engine may not know it yet)
  const selRow = $derived(rowOf(lib, selected));
  const noFileRow = $derived(selRow?.file_state === 'no_file' ? selRow : null);
  // so there is nothing to ask track() (a song only just read isn't one it knows)
  const skipTrack = $derived(!!noFileRow);
  $effect(() => {
    const id = selected;
    const skip = skipTrack;
    const version = $filesVersion;
    void trackRetry;
    const turn = ++trackTurn;
    untrack(() => {
      gone = false;
      detailError = null;
      if (!id || skip) { detail = null; detailLoading = false; return; }
      if (detail?.track_id !== id) { detail = null; spectrum = null; upgradeSpectrum = null; }
      void loadTrack(id, turn, version);
    });
  });

  /** `quiet`: the song shown is asked again as it stands, nothing dims (the focus re-ask of a Convert). */
  async function loadTrack(id: string, turn: number, version: number, quiet = false) {
    detailLoading = !quiet;
    const r = await api.track(id);
    if (turn !== trackTurn) return;
    detailLoading = false;
    if (!r.ok) {
      if (r.kind === 'refused' || r.kind === 'changed') gone = true;
      else detailError = r;
      return;
    }
    const t = r.track;
    const fresh = detail?.track_id !== t.track_id || detail?.audio_url !== t.audio_url;
    detail = t;
    // no file to measure: nothing of an earlier read stands (its picture, its wait, its problem)
    if (!t.audio_url) { spectrum = null; spectrumLoading = false; spectrumError = null; return; }
    if (fresh || !spectrum || spectrumAt !== version) {
      spectrumAt = version;
      spectrumLoading = true;
      spectrumError = null;
      const s = await api.spectrum(id, 'current');
      if (turn !== trackTurn) return;
      spectrumLoading = false;
      if (s.ok) spectrum = s.spectrum;
      else { spectrum = null; spectrumError = s.message; }
    }
    upgradeSpectrum = null;
    if (t.upgrade) {
      const s = await api.spectrum(id, 'upgrade');
      if (turn === trackTurn && s.ok) upgradeSpectrum = s.spectrum;
    }
  }

  function setFilter(f: LibraryFilter) {
    filter = f;
    setPref(filterKey(target), f);
  }
  function onsort(c: SortColumn) {
    const next = nextSort(shown, c);
    sorts = { ...sorts, [view]: next };
    setPref(sortKey(view), next);
  }
  // `pick`: the user chose these rows in the table (a click, ↑ ↓), which opens the inspector unless hidden by hand. A
  // pick puts the view's plan away and an ended batch's panel with it (a running one goes on: the header opens it again)
  function choose(next: Selection, pick = true) {
    if (pick && next.keys.length) pickTrack();
    viewOpen = false;
    aiffBatch.clear();
    setSelection(next);
  }
  function setSelection(next: Selection) {
    sel = next;
    const at = next.anchor === null ? '' : `?track=${encodeURIComponent(next.anchor)}`;
    void go(`${libraryHref(target)}${at}`, { replace: true });
  }
  const select = (id: string, pick = true) => choose(single(id), pick);
  // ▶ starts the folder as shown (filter, search and sort applied) as the queue, from this track: a playlist's songs,
  // then the other files of its folder, as the table lists them. The rows come sorted from the engine
  // (`api.library(…, sort)`), and the table shows them in that order.
  function play(id: string) {
    const label = (lib?.title ?? 'All tracks') + (q ? ` · “${q}”` : '');
    // the queue holds the rows whose file is there: ⏭ never lands on a file on an ejected drive or a song not downloaded
    if (!lib || !listen(playQueue(lib), id, { label, href: libraryHref(target) })) {
      toasts.show({ tone: 'problem', title: "Can't play this file." });
    }
  }
  async function finder(id: string) {
    const r = await api.show_in_finder(id, 'current');
    if (!r.ok) toasts.problem(r);
  }
  function todo(id: string) {
    void go(buildHash('/todo', {}, { track: id }));
  }
  // the table's kind (its columns)
  const kind = $derived(lib ? tableKind(lib) : 'library');
  const playlistColumn = $derived(!lib ? true : playlistHeld && playlistHeld.for === libFor ? playlistHeld.value
    : playlistColumnFor(lib));
  // the same for the Artist column (artistColumnFor); with it gone a sort by Artist reads as one by Track
  const artistColumn = $derived(!lib ? true : playlistHeld && playlistHeld.for === libFor ? playlistHeld.artist
    : artistColumnFor(lib));
  const shown = $derived(sort && shownSort(sort, artistColumn));
  // a duplicate's file playing in the foot links back to this track in this view
  const playSource = $derived(detail ? { label: lib?.title ?? 'All tracks',
    href: `${libraryHref(target)}?track=${encodeURIComponent(detail.track_id)}` } : undefined);
  const playing = $derived($player.playing ? $player.track_id : null);
  function playOrPause(id: string) {
    if ($player.track_id === id && $player.url) player.toggle();
    else play(id);
  }
  // the details stand only with a track to show: the chrome reads the selection from the route, the page tells it when
  // that track is off the table, so ⌘I waits, nothing steps the browser back, and no inspector stands empty
  const selectedOff = $derived(offTable(lib, libFor, folder, selected));
  $effect(() => { trackOffTable.set(selectedOff); });
  $effect(() => () => trackOffTable.set(false));
  // ---- several rows and the AIFF batch (issue 33 stage D) ----
  const subject = $derived(inspectorSubject(sel, viewOpen));
  $effect(() => { batchSubject.set(isBatchSubject(subject)); });
  $effect(() => () => batchSubject.set(false));
  // a new answer of the table: a selection of several keeps the rows still listed (a done file changes its row's format
  // and name, the track stays), the anchor going to the nearest one left
  let walked: string[] = [];
  $effect(() => {
    const after = lib ? allRows(lib).map((r) => r.track_id) : [];
    untrack(() => {
      const before = walked;
      walked = after;
      const next = keepTableSelection(sel, before, after);
      if (next !== sel) setSelection(next);
    });
  });
  const names = $derived(new Map((lib ? allRows(lib) : []).map((r) => [r.track_id,
    { name: artistTitle(r.artist, r.title), cover_url: r.cover_url }])));
  // the batch the hub runs that this window didn't start (it was reloaded): its panel opens for the view
  $effect(() => {
    const j = $hub.job;
    untrack(() => {
      const had = !!aiffBatch.view;
      aiffBatch.adopt(j);
      if (!had && aiffBatch.view) openView();
    });
  });
  // the table follows a running batch: a fresh answer per file done, so the rows' format and name move as the engine's do
  let seenDone = -1;
  $effect(() => {
    const v = aiffBatch.view;
    const step = batchListStep(untrack(() => seenDone), v ? { phase: v.phase, done: v.done } : null);
    untrack(() => { seenDone = step.seen; if (step.reload) retry++; });
  });
  const running = $derived(aiffBatch.view?.phase === 'running');
  // the header's button is the view's one action (Make AIFF…, or Resume); while the batch runs it stays the one it
  // was when the batch started
  let frozen = $state<Action | null>(null);
  $effect(() => {
    const on = running;
    untrack(() => { frozen = on ? lib?.actions[0] ?? null : null; });
  });
  const header = $derived(running && frozen ? frozen : lib?.actions[0] ?? null);
  /** The view's plan stands in the inspector; the selection clears and comes back with Cancel or Done. */
  function openView() {
    if (!viewOpen) { viewFrom = sel; viewOpen = true; sel = NONE; void go(libraryHref(target), { replace: true }); }
    showDetails();
  }
  function aiffHeaderClick() {
    const stopped = lib?.aiff_stopped;
    openView();
    if (header?.id === 'batch_resume' && stopped && !running) void aiffBatch.resume(stopped.batch_id);
  }
  /** Cancel and Done of the view's plan: back to the selection it came from. */
  function leaveView() {
    if (viewOpen) choose(viewFrom, false);
  }
  /** Cancel and Done of a selection's panel: back to its anchor's details. */
  function leaveSelection() {
    choose(escapeSelection(sel), false);
  }
  const detailsOpen = $derived($detailsShown);
  const handHidden = $derived($detailsHidden);
  // nothing to show: the toggle keeps its place and its words (hidden by hand: "Show details"), disabled, and says why
  const detailsTip = $derived(!$detailsSubject ? { text: 'Select a track to see its details', keys: '⌘I' }
    : detailsOpen ? { text: 'Hide details', keys: '⌘I' }
    : handHidden ? { text: "Hidden by you: selecting a track won't open them", keys: '⌘I' }
    : { text: 'Show details', keys: '⌘I' });
</script>

{#snippet detailsIcon()}
  <!-- the macOS inspector symbol: a window with its right-hand pane -->
  <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="2.4" /><path d="M10 2.5v11" />
    <path d="M11.6 5.2h1.3M11.6 7.2h1.3M11.6 9.2h1.3" /></svg>
{/snippet}
{#snippet detailsHiddenIcon()}
  <!-- the same window, its pane empty and struck through (hidden on purpose, like eye.slash) -->
  <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="2.4" /><path d="M10 2.5v11" />
    <path d="M1.8 1.6l12.4 12.8" /></svg>
{/snippet}

{#snippet main()}
  <!-- a playlist or folder that isn't there any more has nothing to search and no track to show: the header keeps only
       the title (the empty state's All tracks is the way on) -->
  <PageHeader title={lib?.title ?? targetTitle(target)} sub={lib?.header_subtitle}
    readStatus={lib?.never_read}>
    {#snippet actions()}{#if lib?.too_many_text && lib.key}<Button variant="link" size="sm" href={settingsFolderHref(lib.key)}
        tip={lib.too_many_text} data-test="library-show-some">Show some in the sidebar…</Button>{/if}{#if header}<Button variant="secondary" size="sm" tip={header.blocked_text ?? header.tip_text} disabled={header.blocked}
        onclick={aiffHeaderClick} data-test="library-make-aiff" data-kind={header.id}
        data-running={running || undefined}>{header.label}</Button>{/if}{#if !lib?.gone}<SearchField bind:value={search}
      bind:input={searchInput} placeholder="Search title, artist…" shortcut="cmd+f"
      test="library-search" />{/if}{#if !lib?.gone && lib?.empty_kind !== 'library'}<Button variant="icon"
        icon={handHidden ? detailsHiddenIcon : detailsIcon} pressed={detailsOpen} disabled={!$detailsSubject}
        switchedOff={handHidden ? 'Show details' : undefined}
        aria-label={detailsOpen ? 'Hide details' : 'Show details'}
        tip={detailsTip} aria-keyshortcuts="Meta+I" onclick={toggleInspector} data-test="library-details"
        data-hidden={handHidden || undefined} />{/if}{/snippet}
  </PageHeader>
  {#if libError && !lib}
    <ProblemCard kind={libError.kind} said={libError.said} onretry={() => { retry++; }} />
  {:else if !lib}
    <!-- waiting: the strip at its height with dashes, so nothing moves when the numbers come -->
    <SummaryStrip summary={null} onupgrades={() => {}} ontodo={() => {}} />
    <Surface kind="card"><Skeleton lines={8} height={18} gap={14} /></Surface>
  {:else}
    {#if libError}<ProblemCard compact kind={libError.kind} said={libError.said} />{/if}
    <!-- the strip and the filter count the files the collection holds: none, nothing to sum up or to filter -->
    {#if lib.has_files}
      <SummaryStrip summary={lib.summary} songs={lib.songs}
        onupgrades={() => setFilter('upgrade_ready')} ontodo={() => void go('/todo')} />
      <Segmented options={lib.filters} value={filter} onchange={setFilter} label="Quality" test="library-filter" />
    {/if}
    <!-- no `empty_kind` but an `empty_text`: a playlist's own part is empty beside its folder's other files, so the table
         stays and the text is its one line -->
    {#if lib.empty_kind}
      {@const why = lib.empty_kind}
      <Surface kind="card" data-test="library-empty-{why}">
        <EmptyState title={lib.empty_text ?? undefined} body={lib.empty_body_text ?? undefined}
          action={why === 'library' ? { label: 'Open Sync', href: '#/sync' }
          : why === 'gone' ? { label: 'All tracks', href: '#/library' }
          : why === 'search' ? { label: 'Clear search', onclick: () => { search = ''; q = ''; } }
          : why === 'filter' ? { label: 'Show all', onclick: () => setFilter('all') } : null} />
      </Surface>
    {:else if shown}<!-- always here: an answer says its sort -->
      <LibraryTable rows={lib.rows} also={lib.also} alsoHint={lib.also_text ?? undefined} alsoCount={lib.also_count_text}
        emptyLine={lib.empty_text} {loading} {kind}
        subfolders={lib.has_subfolders} {playlistColumn} {artistColumn} sort={shown} {sel} {playing} {onsort} onselect={choose} onplay={playOrPause}
        onfinder={(id) => void finder(id)} ontodo={todo} ondetails={showDetails} />
    {/if}
  {/if}
{/snippet}

{#snippet panel()}
  {#if subject?.kind === 'tracks' || subject?.kind === 'view'}
    <AiffBatchPanel scope={subject.kind === 'tracks' ? { kind: 'tracks', tracks: subject.ids }
      : { kind: 'lossless', view: lib?.view ?? view, key: lib?.key ?? null }}
      origin="library" label={subject.kind === 'view' ? lib?.title ?? null : null} known={(id) => names.get(id) ?? null}
      oncancel={subject.kind === 'view' ? leaveView : leaveSelection}
      ondone={subject.kind === 'view' ? leaveView : leaveSelection} />
  {:else}
  <TrackDetails {detail} {playSource} pending={noFileRow} loading={detailLoading} {gone} error={detailError} {spectrum}
    {spectrumLoading} {spectrumError} {upgradeSpectrum} onretry={() => { trackRetry++; }}
    onrecheck={() => { if (selected) void loadTrack(selected, trackTurn, $filesVersion, true); }}
    onfinder={() => detail && void finder(detail.track_id)} ontodo={() => { const id = noFileRow?.track_id ?? detail?.track_id; if (id) todo(id); }}
    onlisten={() => detail && play(detail.track_id)} onacted={acted} />
  {/if}
{/snippet}

<ListPanelFrame {main} panel={subject ? panel : null} emptyPanel="Select a track to see its details." wide
  panelMode="inspector" open={detailsOpen} panelLabel="Track details" />

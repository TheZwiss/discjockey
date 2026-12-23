<script lang="ts">
  // The track table (design system mockup design-system/library-layout.html): one `Surface kind="table" grow` that
  // fills the list area up to its rows and scrolls inside, its column head (`SortHeader`s and the ⓘ with the keys)
  // fixed above the rows. Columns: a playlist's `#` · cover + track · artist · the optional ones · quality · a fixed
  // slot for UPGRADE (To-do's), so every badge ends at one x. The optional columns follow the table's own width, never
  // the window's (plan library stage 5 D10, notes N6): Folder or Subfolder, Playlist, Length, each by the table's kind;
  // they go in the reverse order. The rows' width is measured (a ResizeObserver, which reports before the frame is
  // painted, so a column never shows for a frame at the wrong width) and `columnsAt` picks the columns, so the
  // thresholds live in one tested place; the head and the rows share the one grid. A playlist's view lists its songs,
  // then, under the `Also in this folder` section head, the other files of its folder (`also`, D9): one table, one
  // grid. Above 300 lines only the visible ones are rendered (windowSlice). A click or ↑ / ↓ picks a row (`onselect`;
  // the page opens the details unless the user hid them by hand); a click on a row's quality badge opens the details
  // even then ("why is this weak?", N5). Enter plays (on a focused head button it is that button's click). Right-click
  // selects without picking (`onselect(…, false)`), leaves the list where it is and opens the shared menu. The cover is
  // the row's play button (▶ while the row is hovered, ❚❚ while it plays).
  // Several rows can be selected (issue 33 stage D, lib/components/selectionModel, scope libraryModel.tableScope: the
  // rows with a file, `also` rows included): ⌘-click toggles, ⇧-click ranges from the anchor, ⌘A the rows on screen
  // (filter and search apply), Esc back to the anchor, ↑ ↓ one row from the anchor. Every selected row wears the
  // picked wash (`.sel`, as `ListRow selected pick`), only the anchor scrolls into view. Right-click on a selected row
  // keeps the selection; outside it selects that row alone. Double-click and Enter play the anchor.
  // The menu's last item, after a rule, is the row's way out (issue 51), the engine's `removal`: Move to Trash… (its file
  // is here), Don't want it… (its file waits as missing) or Never download (a playlist song the sync would look for).
  // It acts on the selection when the row is in it, else on the row (libraryModel.menuKeys, in the table's order, `also`
  // rows included); the table's one RemovalFlow
  // asks, runs the job and toasts the engine's words, and the item waits, dimmed, while one runs.
  // Row signals (D6), all the engine's: `dim` dims the lead (a song that left every playlist, `dim_text` says so in the
  // tooltip; a file that is away, an `AwayTag` in the quality column says why; a playlist song without a file). A song
  // without a file has a `wait_mark`: a dashed empty cover, and "Waiting", "Switched off" or the red NOT FOUND badge in
  // the quality column. Only a `playable` row plays; `in_todo` puts "Open in To-do" in the menu.
  // `playlistColumn` false: no row of the collection's unfiltered answer is in a playlist, so the Playlist column would
  // say "–" on every row and only take room from the cut titles (D10 amended); the page holds it while a search or
  // filter is on.
  import {
    AwayTag, Badge, ContextMenu, Cover, InfoTip, ListLine, ListSection, MiddleText, QualityBadge, Skeleton, SortHeader, Surface, tip,
  } from '$lib/components';
  import { artistTitle, lengthText, titleLines } from '$lib/format';
  import { view } from '$lib/view';
  import { click as clickSelection, escape as escapeSelection, isSelected, single, type Selection } from '$lib/components/selectionModel';
  import type { LibraryRow, LibrarySort } from '$lib/bridge/types';
  import { api } from '$lib/bridge/client';
  import { RemovalFlow } from '$lib/decisions';
  import {
    columnsAt, folderCell, gridColumns, lineTop, moveSelection, centerLine, followSelection, enterPlays, selectedIndex,
    selectAllRows, tableScope, sortColumns, sortState, subfolderCell, tableLines, windowSlice, type OptionalColumn,
    type SortColumn, type TableKind, menuKeys, rowMenu, type RowMenuItem,
  } from './libraryModel';

  let { rows, also = null, alsoHint = '', alsoCount = null, emptyLine = null, loading = false, kind = 'library', subfolders = false,
    playlistColumn = true, artistColumn = true, sort,
    sel, playing = null, onsort, onselect, onplay, onfinder, ontodo, ondetails }: {
    rows: LibraryRow[];
    /** a playlist's other files of its folder, under their own section head (null elsewhere) */
    also?: LibraryRow[] | null; alsoHint?: string;
    /** the section head's count of those files (`Library.also_count_text`) */
    alsoCount?: string | null;
    /** the playlist's own part has no rows but `also` has: what the table says above the section */
    emptyLine?: string | null;
    loading?: boolean;
    /** which collection: its optional columns (libraryModel.optionalColumns) and its sortable heads */
    kind?: TableKind;
    /** a watched folder or crate with crates inside it: the Subfolder column */
    subfolders?: boolean;
    /** whether the Playlist column can say anything (libraryModel.columnsAt's `playlists`) */
    playlistColumn?: boolean;
    /** whether the Artist column can say anything (libraryModel.artistColumnFor) */
    artistColumn?: boolean;
    sort: LibrarySort;
    /** the selected rows' keys and the anchor (selectionModel): the anchor is the row that scrolls and plays */
    sel: Selection;
    /** the track playing now */
    playing?: string | null;
    onsort: (c: SortColumn) => void;
    /** the selection after a click or key; `pick` false: selected for the right-click menu only, not picked to look at */
    onselect: (next: Selection, pick?: boolean) => void;
    onplay: (id: string) => void;
    onfinder: (id: string) => void; ontodo: (id: string) => void;
    /** open the details inspector (a quality badge, the menu's Show details); the row is selected first */
    ondetails: () => void;
  } = $props();

  const LABEL: Record<SortColumn | OptionalColumn, string> = { order: '#', title: 'Track', artist: 'Artist',
    folder: 'Folder', subfolder: 'Subfolder', playlist: 'Playlist', length: 'Length', quality: 'Quality' };

  let root = $state<HTMLElement | undefined>();
  let scroller = $state<HTMLElement | null>(null);
  let scrollTop = $state(0);
  let viewport = $state(400);
  let rowH = $state(38);
  let otherH = $state(32);
  let hovered = $state(view<string | null>(null, 'hover'));
  let centred = false;
  // `link`: the row's `track_link` (sources round row 18), so "Open in {Service}" is there when the menu opens
  let menu: { id: string; x: number; y: number; todo: boolean; finder: boolean; link: LibraryRow['track_link'];
    removal: LibraryRow['removal'] } | null = $state(null);
  const removal = new RemovalFlow();
  // the row a right-click just selected: the one selection the list doesn't follow (followSelection)
  let pointed: string | null = null;
  // the rows' own width (the `list` container's): what the optional columns follow
  let width = $state(0);

  const playlist = $derived(kind === 'playlist');
  const viewOf = $derived(kind === 'library' || kind === 'watched' || kind === 'crate' ? 'folder' as const : kind);
  const sortable = $derived(new Set<string>(sortColumns(viewOf)));
  const st = $derived(sortState(sort));
  const extra = $derived(columnsAt(kind, width, subfolders, playlistColumn));
  const grid = $derived(gridColumns(extra, playlist, artistColumn));
  const lines = $derived(tableLines(rows, also, emptyLine, alsoCount));
  // what ↑ ↓ walk and a selection is found in: the rows, the section's included, in the table's order
  const walk = $derived(lines.flatMap((l) => (l.kind === 'row' ? [l.row] : [])));
  const order = $derived(walk.map((r) => r.track_id));
  const scopeOf = $derived(tableScope(walk));
  // the row that scrolls into view, plays on Enter and ranges ⇧-clicks: the selection's anchor
  const selected = $derived(sel.anchor);
  const slice = $derived(windowSlice(scrollTop, viewport, rowH, lines.length));
  const visible = $derived(lines.slice(slice.start, slice.end).map((l, i) => ({ l, i: slice.start + i })));
  const above = $derived(lineTop(lines, slice.start, rowH, otherH));
  const below = $derived(lineTop(lines, lines.length, rowH, otherH) - lineTop(lines, slice.end, rowH, otherH));
  // ↑ ↓ move the selection while the focus stays on the grid, so the grid names the anchor's row for VoiceOver, while
  // that row is rendered. The engine lists a song once in a view (the rows' `each` is keyed on it too), so its id is one
  const uid = $props.id();
  const rowId = (id: string) => `${uid}-row-${id}`;
  const active = $derived(visible.some(({ l }) => l.kind === 'row' && l.row.track_id === selected) ? rowId(selected!) : undefined);
  const sorted = (c: SortColumn) => (st.column === c ? (st.desc ? 'desc' : 'asc') : null);

  $effect(() => {
    const el = scroller;
    if (!el || !root) return;
    const cs = getComputedStyle(root);
    const v = parseFloat(cs.getPropertyValue('--h-row'));
    if (v > 0) rowH = v;
    const h = parseFloat(cs.getPropertyValue('--h-section'));
    if (h > 0) otherH = h;
    viewport = el.clientHeight;
    width = el.clientWidth;
    const ro = new ResizeObserver(() => { viewport = el.clientHeight; width = el.clientWidth; });
    ro.observe(el);
    const onScroll = () => { scrollTop = el.scrollTop; menu = null; };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => { ro.disconnect(); el.removeEventListener('scroll', onScroll); };
  });

  // The selected row stays in view (first load with ?track=: in the middle). Its top is measured in lines (rows and
  // the section head have their own heights); a row of the section keeps clear of its head, which may be stuck.
  $effect(() => {
    const i = lines.findIndex((l) => l.kind === 'row' && l.row.track_id === selected);
    const el = scroller;
    if (!el || !lines.length) return;
    if (i < 0) { centred = true; return; }
    const line = lines[i];
    const top = lineTop(lines, i, rowH, otherH);
    const clear = line.kind === 'row' && line.also ? otherH : 0;
    const next = centred ? followSelection(el.scrollTop, el.clientHeight, top, rowH, clear, selected === pointed)
      : centerLine(el.clientHeight, top, rowH);
    centred = true;
    pointed = null;
    if (next !== el.scrollTop) { el.scrollTop = next; scrollTop = next; }
  });

  function key(e: KeyboardEvent) {
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !e.metaKey) {
      e.preventDefault();
      const id = moveSelection(walk, selected, e.key === 'ArrowDown' ? 1 : -1);
      if (id) onselect(single(id));
    } else if (e.key === 'a' && e.metaKey && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      const all = selectAllRows(sel, order, scopeOf);
      if (all !== sel) onselect(all);
    } else if (e.key === 'Escape' && !menu && sel.keys.length > 1) {
      e.preventDefault();
      onselect(escapeSelection(sel), false);
    } else if (e.key === 'Enter') {
      const r = walk[selectedIndex(walk, selected)];
      if (enterPlays(r, !!(e.target as HTMLElement).closest('button'))) { e.preventDefault(); onplay(r.track_id); }
    } else if (e.key === 'Escape' && menu) {
      menu = null;
    }
  }
  function choose(e: MouseEvent, r: LibraryRow) {
    onselect(clickSelection(sel, r.track_id, { meta: e.metaKey, shift: e.shiftKey }, order, scopeOf));
  }
  function context(e: MouseEvent, r: LibraryRow) {
    e.preventDefault();
    // a row inside the selection keeps it (the menu acts on this row); outside it, the row alone
    if (!isSelected(sel, r.track_id)) { pointed = r.track_id; onselect(single(r.track_id), false); }
    // a file that isn't there can't be shown in Finder (the panel offers it only for a file that is there)
    menu = { id: r.track_id, x: e.clientX, y: e.clientY, todo: r.in_todo, finder: r.playable, link: r.track_link,
      removal: r.removal };
  }
  // a quality badge asks "why is this weak?": it selects its row and opens the details (a double-click on it doesn't
  // also play: the badge is a button of its own)
  function badge(e: MouseEvent, id: string) {
    e.stopPropagation();
    onselect(single(id));
    ondetails();
  }
  function pick(fn: (id: string) => void) {
    const id = menu?.id;
    menu = null;
    if (id) fn(id);
  }
  /** what a menu item does when picked */
  function onpick(i: RowMenuItem, link: LibraryRow['track_link']): () => void {
    if (i.kind === 'details') return () => pick(() => ondetails());
    if (i.kind === 'finder') return () => pick(onfinder);
    if (i.kind === 'open') return () => pick(() => { if (link) void api.open_external(link.url); });
    if (i.kind === 'removal') return () => pick((id) => { if (i.action) void removal.run(i.action, menuKeys(sel, id, lines)); });
    return () => pick(ontodo);
  }
  /** the open menu's items with what each pick does; the removal item waits while one runs */
  function menuItems(m: NonNullable<typeof menu>) {
    return rowMenu(m).map((i) => ({ label: i.label, test: i.test, separator: i.separator, onpick: onpick(i, m.link),
      disabled: i.kind === 'removal' && removal.busy }));
  }
</script>

{#snippet head(c: SortColumn | OptionalColumn)}
  {#if sortable.has(c)}
    <SortHeader label={LABEL[c]} align={c === 'length' || c === 'order' ? 'end' : 'start'} sorted={sorted(c as SortColumn)}
      onsort={() => onsort(c as SortColumn)} test="sort-{c}" />
  {:else}
    <!-- the engine has no sort by this column: its name, not a button -->
    <SortHeader label={LABEL[c]} test="head-{c}" />
  {/if}
{/snippet}

{#snippet columns()}
  <div class="tr head" role="row" bind:this={root} style:grid-template-columns={grid}>
    {#if playlist}{@render head('order')}{/if}
    {@render head('title')}
    {#if artistColumn}{@render head('artist')}{/if}
    {#each extra as c (c)}{@render head(c)}{/each}
    {@render head('quality')}
    <span class="tip"><InfoTip label="Keys and clicks" data-test="library-keys">Click a header to sort, again to turn it
      round. A click or ↑ ↓ selects a row and shows its details, unless you hid them. ⌘-click and ⇧-click select
      several rows, ⌘A all of them, Esc goes back to one. Double-click, Enter or the cover plays. ⌘I shows or hides the
      details; a quality badge shows them. Right-click: Show details, Show in Finder, open on its service, Open in To-do;
      Move to Trash, Don't want it or Never download act on every selected row.</InfoTip></span>
  </div>
{/snippet}

{#snippet place(text: string | null)}
  {#if text}<span class="td sub" role="gridcell"><MiddleText {text} sep="›" /></span>
  {:else}<span class="td sub quiet" role="gridcell">–</span>{/if}
{/snippet}

<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<Surface kind="table" grow={{ rows: Math.max(1, lines.length) }} {columns} bind:scroller role="grid" aria-label="Tracks"
  tabindex={0} onkeydown={key} aria-multiselectable="true" aria-activedescendant={active} data-test="library-table">
  {#if loading && !lines.length}
    <div class="sk"><Skeleton lines={8} height={14} gap={24} /></div>
  {:else}
    <div class="spacer" aria-hidden="true" data-test="spacer-above" style:height="{above}px"></div>
    {#each visible as { l, i } (l.kind === 'row' ? l.row.track_id : `${l.kind}-${i}`)}
      {#if l.kind === 'section'}
        <ListSection label="Also in this folder" summary={l.summary} hint={alsoHint} test="library-also" />
      {:else if l.kind === 'empty'}
        <ListLine text={l.text} test="library-main-empty" />
      {:else}
        {@const r = l.row}
        {@const note = r.place_text}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div id={rowId(r.track_id)} class="tr" style:grid-template-columns={grid} class:sel={isSelected(sel, r.track_id)} class:off={r.dim} role="row"
          tabindex="-1"  aria-selected={isSelected(sel, r.track_id)} data-test="row-{r.track_id}"
          data-away={r.playable || r.wait_mark ? undefined : r.file_state}
          data-wait={r.wait ?? undefined}
          onmousedown={(e) => { if (e.shiftKey) e.preventDefault(); }}
          onclick={(e) => choose(e, r)} ondblclick={() => { if (r.playable) onplay(r.track_id); }}
          oncontextmenu={(e) => context(e, r)}
          onpointerenter={() => (hovered = r.track_id)} onpointerleave={() => { if (hovered === r.track_id) hovered = null; }}>
          {#if playlist}<span class="td num pos" role="gridcell">{r.position ?? ''}</span>{/if}
          <span class="td title" role="gridcell" title={titleLines(artistTitle(r.artist, r.title), r.dim_text, note)}>
            {#if r.wait_mark}<span class="cov nofile"><Cover url={r.cover_url} seed={r.track_id} size={22} empty /></span>
            {:else}<span class="cov"><Cover url={r.cover_url} seed={r.track_id} size={22} playing={playing === r.track_id}
              hint={hovered === r.track_id} name={artistTitle(r.artist, r.title)}
              onplay={r.playable ? () => onplay(r.track_id) : undefined} /></span>{/if}
            {#if note}<span class="nm"><span class="cut name">{r.title}</span><span class="cut note"
              data-test="note-{r.track_id}">{note}</span></span>
            {:else}<span class="cut name">{r.title}</span>{/if}
            <!-- why the row is dimmed is otherwise only a colour and the tooltip -->
            {#if r.dim_text}<span class="sr-only">, {r.dim_text}</span>{/if}
          </span>
          {#if artistColumn}<span class="td cut sub" role="gridcell">{r.artist}</span>{/if}
          {#each extra as c (c)}
            {#if c === 'length'}<span class="td num" role="gridcell">{lengthText(r.duration_s, r.wait_mark)}</span>
            {:else if c === 'folder'}{@render place(folderCell(r))}
            {:else if c === 'subfolder'}{@render place(subfolderCell(r))}
            {:else}
              {#if r.playlists_text}<span class="td" role="gridcell"><Badge tone="muted" text={r.playlists[0]} more={r.playlists_more}
                tip="In {r.playlists_text}" /></span>
              {:else}<span class="td sub quiet" role="gridcell">–</span>{/if}
            {/if}
          {/each}
          <span class="td" role="gridcell">{#if r.wait_mark}<Badge tone={r.wait_mark.tone} text={r.wait_mark.text} tip={r.wait_mark.tip_text}
              test="wait-{r.track_id}" />
            <!-- one branch per state on purpose: AwayTag picks its words by the state, so each branch hands it a fixed
                 one; handing it `r.file_state` would make those words the window's own lookup (the derive check) -->
            {:else if r.file_state === 'offline'}<AwayTag state="offline" test="away-{r.track_id}" />
            {:else if r.file_state === 'folder_missing'}<AwayTag state="folder_missing" test="away-{r.track_id}" />
            {:else if r.file_state === 'file_missing'}<AwayTag state="file_missing" test="away-{r.track_id}" />{:else}<button type="button"
            class="qbtn" tabindex="-1" use:tip={'Show details'} onclick={(e) => badge(e, r.track_id)}
            ondblclick={(e) => e.stopPropagation()} data-test="badge-{r.track_id}"><QualityBadge quality={r.quality}
            label={r.quality_label} checked={r.sound_checked} /></button>{/if}</span>
          <span class="td slot" role="gridcell">{#if r.upgrade_ready}<Badge tone="lossless" text="UPGRADE" />{/if}</span>
        </div>
      {/if}
    {/each}
    <div class="spacer" aria-hidden="true" data-test="spacer-below" style:height="{below}px"></div>
  {/if}
</Surface>

{#if menu}
  <ContextMenu x={menu.x} y={menu.y} test="library-context-menu" onclose={() => (menu = null)} items={menuItems(menu)} />
{/if}

<style>
  /* the columns belong to the table (gridColumns): # · cover + track · artist · optional · quality · UPGRADE slot. */
  .tr {
    display: grid; column-gap: var(--s-3); align-items: center; height: var(--h-row); padding: 0 var(--s-4);
    min-width: 0; color: var(--text); font-size: var(--fs-body); cursor: default;
    transition: background var(--t-hover) var(--ease);
  }
  .tr.head { height: var(--h-list-row); }
  /* a row's rule is its top edge; after the section head the head is the line above the first row of its files */
  .tr:not(.head) + .tr, :global([data-list-section]) + .tr { border-top: var(--bw) solid var(--line-soft); }
  .tr:not(.head):hover { background: var(--ctl-hover); }
  /* the picked track: the orange wash (`--row-picked`, as To-do's `ListRow pick`), deeper under the pointer */
  .tr.sel { background: var(--row-picked); }
  .tr.sel:not(.head):hover { background: var(--row-picked-hover); }
  .tr.off .name { color: var(--text-muted); }
  .tr.off .cov { opacity: var(--dim-cover); }
  /* the dashed empty cover is already the faint thing: dimmed again it would vanish */
  .tr.off .cov.nofile { opacity: 1; }
  .td { min-width: 0; }
  /* the title, and after it a playlist row's "in …" note, which gives way first and whole: the title keeps its
     width (up to all of it) and the note takes what is left, so the title is cut only once the note is gone */
  /* `relative`: the cell holds its `.sr-only` line, which would otherwise be placed against the page and stretch it
     for a row far down the list */
  .title { position: relative; display: flex; align-items: center; gap: var(--s-2); }
  .nm { display: flex; align-items: baseline; gap: var(--s-2); flex: 1; min-width: 0; }
  .nm .name { flex: none; max-width: 100%; }
  .note { flex: 0 1 auto; min-width: 0; color: var(--text-label); font-size: var(--fs-small); }
  .cov { display: flex; flex: none; transition: opacity var(--t-state) var(--ease); }
  .cut { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--text-muted); font-size: var(--fs-small); }
  .quiet { color: var(--text-label); }
  .num { justify-self: end; color: var(--text-muted); font-size: var(--fs-small); font-variant-numeric: tabular-nums; }
  .pos { color: var(--text-label); }
  .slot { display: flex; justify-content: flex-end; }
  .tip { display: flex; justify-content: flex-end; }
  .sk { padding: var(--s-3) var(--s-4); }
  /* the quality badge is a button (it opens the details): no box of its own, a faint wash of the badge under the
     pointer says it can be clicked; it highlights, it doesn't shrink (a badge in a row) */
  .qbtn { display: inline-flex; padding: 0; border: 0; background: none; border-radius: var(--r-badge);
    cursor: default; transition: background var(--t-hover) var(--ease); }
  .qbtn:hover { background: var(--ctl-hover); }
  .qbtn:active { transform: none; background: var(--ctl-press); }
</style>

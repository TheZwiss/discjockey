// Pure helpers for the Library page (sorting, windowing, selection, the columns, the cells, the inspector). The words
// of the header, the filter strip, the empty states and a song without a file come with the engine's answer. Tested
// in libraryModel.test.ts.
import type { Decision } from '$lib/decisions/decisionModel';
import type { Library, LibraryFilter, LibraryRow, LibrarySort, LibraryView, Res, RowRemoval, TrackDetail,
  TrackRow } from '$lib/bridge/types';
import { targetKey, type LibraryTarget } from '$lib/router';
import { heldRow, putAt } from '$lib/decisions/hold';
import {
  keep as keepSelected, only, selectAll, single, type ScopeOf, type Selection,
} from '$lib/components/selectionModel';

// ---------- what kind of collection the table shows ----------
/** The table's kind: the four views, with a folder view told apart by what the folder is (plan library stage 5 D10:
 *  each has its own column set). A folder whose kind isn't known (gone) is drawn as a Library folder. */
export type TableKind = 'all' | 'unlisted' | 'playlist' | 'library' | 'watched' | 'crate';
export function tableKind(lib: Pick<Library, 'view' | 'folder_kind'>): TableKind {
  if (lib.view !== 'folder') return lib.view;
  return lib.folder_kind ?? 'library';
}

// ---------- sorting (a saved sort per view kind) ----------
/** The columns a header click sorts by (the engine's sorts, views.SORTS). Source and Added left the table (D10: the
 *  inspector shows both), and the engine has no sort by Subfolder or Playlist, so those heads don't sort. `order` is a
 *  playlist's own (the `#` column), `folder` the two views' Folder column. */
export type SortColumn = 'order' | 'title' | 'artist' | 'folder' | 'length' | 'quality';
const COMMON: SortColumn[] = ['title', 'artist', 'length', 'quality'];
export function sortColumns(view: LibraryView): SortColumn[] {
  if (view === 'playlist') return ['order', ...COMMON];
  if (view === 'folder') return COMMON;
  return [...COMMON, 'folder'];
}
/** A playlist starts in its own order (D9), every other view by Artist ↑ (the mockup). */
export function defaultSort(view: LibraryView): LibrarySort {
  return view === 'playlist' ? 'order' : 'artist';
}
/** Each view kind remembers its own sort: a playlist sorted by Length doesn't turn All tracks round, and `order` (a
 *  playlist's) never reaches a view that has no order. */
export function sortKey(view: LibraryView): string {
  return `library.sort.${view}`;
}
/** The sort every view shared before (step A); a view kind with no sort of its own yet starts from it. */
export const LEGACY_SORT_KEY = 'library.sort';
export function isSort(v: unknown, view: LibraryView): v is LibrarySort {
  if (typeof v !== 'string') return false;
  const c = v.startsWith('-') ? v.slice(1) : v;
  return (sortColumns(view) as string[]).includes(c);
}
/** The sort a view kind opens with: its own saved one, else the shared one from before (when this view has that
 *  column), else its default. */
export function viewSort(view: LibraryView, saved: unknown, legacy: unknown = null): LibrarySort {
  if (isSort(saved, view)) return saved;
  if (isSort(legacy, view)) return legacy;
  return defaultSort(view);
}

/** Header click: same column → flips direction; another column → ascending. */
export function nextSort(current: LibrarySort, column: SortColumn): LibrarySort {
  if (current === column) return `-${column}`;
  return column;
}

/** The column a sort value belongs to and its direction (for the header arrow). */
export function sortState(sort: LibrarySort): { column: string; desc: boolean } {
  return sort.startsWith('-') ? { column: sort.slice(1), desc: true } : { column: sort, desc: false };
}

// ---------- windowing and selection ----------
/** Above this many rows only the visible rows (plus overscan) are rendered. */
export const WINDOW_FROM = 300;
export const OVERSCAN = 10;

/** Rows to render: all of them up to WINDOW_FROM, else the visible ones plus OVERSCAN on each side. */
export function windowSlice(scrollTop: number, viewport: number, rowH: number, count: number,
  overscan = OVERSCAN, from = WINDOW_FROM): { start: number; end: number } {
  if (count <= from || rowH <= 0) return { start: 0, end: count };
  const first = Math.floor(Math.max(0, scrollTop) / rowH);
  const last = Math.ceil((Math.max(0, scrollTop) + Math.max(0, viewport)) / rowH);
  return { start: Math.max(0, first - overscan), end: Math.min(count, last + overscan) };
}

/** The scrollTop that keeps a line (its top and height in px) in view, unchanged when it already is; `clear`: the
 *  height at the top it must stay below (a stuck section head over the rows of its section). */
export function keepLine(scrollTop: number, viewport: number, top: number, height: number, clear = 0): number {
  if (top - clear < scrollTop) return Math.max(0, top - clear);
  if (top + height > scrollTop + viewport) return Math.max(0, top + height - viewport);
  return scrollTop;
}

/** The scrollTop that puts a line in the middle of the view (first load with ?track=). */
export function centerLine(viewport: number, top: number, height: number): number {
  return Math.max(0, top - (viewport - height) / 2);
}

/** The table's lines in order: the main rows, then (a playlist whose folder holds files it doesn't) the main part's
 *  empty line when it has no rows, the `Also in this folder` head and those files. One table, one column grid (D9). */
export type TableLine = { kind: 'row'; row: LibraryRow; also: boolean } | { kind: 'empty'; text: string }
  /** `summary`: the section head's count of the rows under it */
  | { kind: 'section'; summary: string };
export function tableLines(rows: LibraryRow[], also: LibraryRow[] | null, emptyLine: string | null): TableLine[] {
  const out: TableLine[] = rows.map((row) => ({ kind: 'row', row, also: false }));
  if (also?.length) {
    // the engine sends the line only while the main part has no rows (and `withHeld` takes it away with a row)
    if (emptyLine) out.push({ kind: 'empty', text: emptyLine });
    out.push({ kind: 'section', summary: String(also.length) });
    for (const row of also) out.push({ kind: 'row', row, also: true });
  }
  return out;
}
/** The top of line `index` when rows are `rowH` high and the other lines (the empty line, the section head) `otherH`. */
export function lineTop(lines: TableLine[], index: number, rowH: number, otherH: number): number {
  let top = 0;
  for (let i = 0; i < Math.min(index, lines.length); i++) top += lines[i].kind === 'row' ? rowH : otherH;
  return top;
}

/** Selection survives a re-fetch by track id; the index is -1 when the track is not in the new rows. */
export function selectedIndex(rows: Pick<TrackRow, 'track_id'>[], id: string | null): number {
  return id === null ? -1 : rows.findIndex((r) => r.track_id === id);
}

/** The rows the table shows, main ones then a playlist's `also` (what ↑ ↓ walk, what a selection is found in). */
export function allRows(lib: Pick<Library, 'rows' | 'also'>): LibraryRow[] {
  return lib.also?.length ? [...lib.rows, ...lib.also] : lib.rows;
}
/** The row of the selected track on the table, if it is there. */
export function rowOf(lib: Pick<Library, 'rows' | 'also'> | null, id: string | null): LibraryRow | null {
  if (!lib || id === null) return null;
  return allRows(lib).find((r) => r.track_id === id) ?? null;
}

/** Whether the selected track is known to be off the table (its details then don't stand, stores/chrome.ts
 *  `detailsStand`): not among the rows shown (a playlist's `also` count), filtered or searched away, gone from the
 *  library, or no rows at all (an empty library or folder, nothing matches). Not known (false) before the first
 *  answer, or while the answer on screen is still another folder's (a link into a new folder with a track): the
 *  selection came from a table. `answeredFor` is the route's folder param the answer on screen was asked for; the
 *  answer's own `key` is not compared, since the engine echoes its spelling of it (`Library/Old_Sets` for the route's
 *  `Old_Sets`). */
export function offTable(lib: Pick<Library, 'rows' | 'also'> | null, answeredFor: string | null | undefined,
  folder: string | null, track: string | null): boolean {
  if (!lib || track === null || answeredFor !== folder) return false;
  return rowOf(lib, track) === null;
}

/** The track the user just acted on in the details (a replace, Discard, Done, Undo, Keep): it stays on the table and
 *  selected, its result and Undo in the details, until the user picks another track or changes the view, the search or
 *  the filter, so a replace under "Upgrade ready" doesn't take the row (and with it the rekordbox steps) away, as To-do
 *  keeps the item it acted on. `keep`: a duplicate's Keep, the paths of the files that stay; when the track's own file
 *  went (or its row took another name, the engine's heir), the hold follows the track that has a kept file now. */
export type Hold = { id: string; keep: string[] | null; folder: string | null; q: string; filter: LibraryFilter };
export function holdApplies(h: Hold | null, folder: string | null, q: string, filter: LibraryFilter): h is Hold {
  return !!h && h.folder === folder && h.q === q && h.filter === filter;
}
/** The held track's row among `rows` (lib/decisions/hold). */
export { heldRow };
/** What `withHeld` reads and changes of an answer: its two lists, and the words that go with them. */
export type HeldAnswer = Pick<Library, 'rows' | 'also' | 'also_text' | 'gone' | 'empty_kind' | 'empty_text' | 'empty_body_text'>;
/** The answer with the held row put back where it stood before (`before`: the answer on screen, the held track's
 *  place in it), when the new answer no longer lists it: in the playlist's `also` part when it stood there, else among
 *  the rows (at their end when it stood nowhere). An answer that lists it already comes back as it is. With the row
 *  back there is a table again, so the answer's empty state goes (a view that isn't there any more stays said). */
export function withHeld<L extends HeldAnswer>(lib: L, row: LibraryRow,
  before: Pick<Library, 'rows' | 'also' | 'also_text'> | null, was: string): L {
  if (rowOf(lib, row.track_id)) return lib;
  const put = (list: LibraryRow[], at: number) => putAt(list, row, at);
  const inAlso = before?.also?.findIndex((r) => r.track_id === was) ?? -1;
  const shown: L = lib.gone ? lib : { ...lib, empty_kind: null, empty_body_text: null };
  // into `also`: the playlist's own part is as empty as it was, so its one line stays; the head keeps its hint
  if (inAlso >= 0 && lib.also) {
    return { ...shown, also: put(lib.also, Math.min(inAlso, lib.also.length)), also_text: lib.also_text ?? before?.also_text ?? null };
  }
  const at = before ? before.rows.findIndex((r) => r.track_id === was) : -1;
  return { ...shown, empty_text: lib.gone ? lib.empty_text : null, rows: put(lib.rows, at < 0 ? lib.rows.length : Math.min(at, lib.rows.length)) };
}

/** ↑/↓: the next selected id (stays at the ends; nothing selected → first/last row). */
export function moveSelection(rows: Pick<TrackRow, 'track_id'>[], id: string | null, delta: 1 | -1): string | null {
  if (!rows.length) return null;
  const i = selectedIndex(rows, id);
  if (i < 0) return rows[delta > 0 ? 0 : rows.length - 1].track_id;
  return rows[Math.min(rows.length - 1, Math.max(0, i + delta))].track_id;
}

// ---------- to-do ----------
/** "Open in to-do" only for tracks the to-do list shows: in a playlist, not hidden, and not lossless or with an upgrade
 *  ready (views.todo; a track in no playlist or a hidden one isn't there, so the link would find nothing). */
export function inTodo(t: Pick<TrackRow, 'status' | 'upgrade_ready' | 'in_playlists' | 'hidden'>): boolean {
  return t.in_playlists && !t.hidden && (t.status !== 'lossless' || t.upgrade_ready);
}
export function todoHref(id: string): string {
  return `/todo?track=${encodeURIComponent(id)}`;
}
/** A song whose file waits as missing (issue 43; `track().missing` is set): its details' note is the engine's `line` and
 *  `hint` (`missingNote`), and its one button "Open in To-do" goes to the Missing files group with the song picked. The
 *  actions stay in To-do (one place decides). */
export { missingNote } from '$lib/decisions/missingModel';
export function missingTodoHref(id: string): string {
  return `/todo?filter=missing_file&track=${encodeURIComponent(id)}`;
}

// ---------- the quality filter ----------
/** Remembered filter per collection (a playlist and a Library folder keep their step A key, the folder's name). */
export function filterKey(t: LibraryTarget): string {
  const k = t.kind === 'all' ? '__all__' : t.kind === 'unlisted' ? '__not_in_playlist__' : t.kind === 'playlist' ? t.name
    : t.path.startsWith('Library/') ? t.path.slice('Library/'.length) : t.path;
  return `library.filter.${k}`;
}

/** The filters the engine takes, what a remembered one is checked against (the strip's segments come with the
 *  answer, `Library.filters`). */
export const LIBRARY_FILTERS: LibraryFilter[] = ['all', 'lossless', 'good_lossy', 'weak', 'fake', 'upgrade_ready'];

// ---------- columns (D10) ----------
/** The table's optional columns (D10, notes N6, the mockup's `columns()`): Track, Artist, Quality and the upgrade slot
 *  are always there; these come in as the table's own width allows, in this order, and go in the reverse one (Length
 *  first, Subfolder or Folder last). A column that would say the same on every row isn't one: a playlist has Length
 *  only (its order and its "in …" notes carry the rest), a Library folder too (its files hold no crates and no
 *  playlist of their own beyond the one the folder is named for, or none); a watched folder or a crate has Subfolder
 *  only when crates sit inside it (`subfolders`). All tracks and Not in a playlist name the Folder (where the file
 *  sits, D12); Not in a playlist has no Playlist column (every row is in none). */
export type OptionalColumn = 'folder' | 'subfolder' | 'playlist' | 'length';
export function optionalColumns(kind: TableKind, subfolders = false, playlists = true): OptionalColumn[] {
  if (kind === 'all') return ['folder', 'playlist', 'length'];
  if (kind === 'unlisted') return ['folder', 'length'];
  if (kind === 'playlist' || kind === 'library') return ['length'];
  return [...(subfolders ? ['subfolder' as const] : []), ...(playlists ? ['playlist' as const] : []), 'length'];
}
/** Whether a folder view's Playlist column can say anything (`columnsAt`'s `playlists`; D10 amended): false only when
 *  no row of the collection's unfiltered answer is in a playlist (an album drive no playlist uses), where the column
 *  would print "–" on every row and only take room from the cut titles; Length then shows from where Playlist did.
 *  The page asks it of an answer without search or filter and holds that value while one is on, so the columns don't
 *  jump as the user types. Only the watched and crate kinds have the column. */
export function playlistColumnFor(lib: Pick<Library, 'rows' | 'also'>): boolean {
  return allRows(lib).some((r) => r.playlists.length > 0);
}
/** Whether the table's Artist column can say anything: false only when no row of the view has an artist (a crate of
 *  the user's own untagged files, whose titles come from the file names), where the column would be empty on every
 *  row and only take room from the cut titles. Nothing stands in for it: a name is shown as the file gives it. Asked of
 *  an answer without search or filter, held while one is on (like `playlistColumnFor`); an empty view keeps the column. */
export function artistColumnFor(lib: Pick<Library, 'rows' | 'also'>): boolean {
  const rows = allRows(lib);
  return rows.length === 0 || rows.some((r) => r.artist.trim() !== '');
}
/** The sort the table shows: with no Artist column, a sort by Artist reads as the same direction on Track (the
 *  engine's Artist sort breaks ties by title, and with no artist anywhere that is a sort by title). */
export function shownSort(sort: LibrarySort, artist: boolean): LibrarySort {
  if (artist) return sort;
  const { column, desc } = sortState(sort);
  return column === 'artist' ? (desc ? '-title' : 'title') : sort;
}
/** The width (px) the table needs for Track and Artist beside Quality and the upgrade slot, and what each optional
 *  column adds to it (D10, the mockup's numbers): a column shows from the sum of its own and those before it. A
 *  playlist's `#` column comes on top of the base. */
export const BASE_WIDTH = 380;
export const ORDER_WIDTH = 40;
export const COLUMN_WIDTH: Record<OptionalColumn, number> = { folder: 140, subfolder: 140, playlist: 180, length: 200 };
/** The table's own width from which each of the kind's optional columns shows (All tracks: Folder 520, Playlist 700,
 *  Length 900). */
export function columnThresholds(kind: TableKind, subfolders = false, playlists = true): { column: OptionalColumn; from: number }[] {
  let need = BASE_WIDTH + (kind === 'playlist' ? ORDER_WIDTH : 0);
  return optionalColumns(kind, subfolders, playlists).map((column) => ({ column, from: (need += COLUMN_WIDTH[column]) }));
}
/** The optional columns a table this wide shows; `playlists` false leaves the Playlist column out (playlistColumnFor). */
export function columnsAt(kind: TableKind, width: number, subfolders = false, playlists = true): OptionalColumn[] {
  return columnThresholds(kind, subfolders, playlists).filter((t) => width >= t.from).map((t) => t.column);
}
/** The grid's tracks for those columns: the names share what is left (Track a little more than Artist, a place less:
 *  with the details open at 1280 a wider Folder cut the artists while "Hard_Bounce" had room to spare; the mockup's
 *  116 px / .95fr), a place never below a playlist folder's name ("Hard_Bounce"), the Playlist badge a little more
 *  than the Artist (a playlist's name and its +n), Length fits "12:34", Quality the widest badge (FAKE · 16.0 kHz), so
 *  every badge starts at one x, and the slot fits UPGRADE. A playlist's `#` comes first and fits "999". */
const TRACK: Record<OptionalColumn | 'order' | 'title' | 'artist' | 'end', string> = {
  order: '24px', title: 'minmax(0, 1.45fr)', artist: 'minmax(0, 1fr)', folder: 'minmax(96px, .8fr)',
  subfolder: 'minmax(96px, .8fr)', playlist: 'minmax(0, 1.1fr)', length: '52px', end: '116px var(--w-row-action)',
};
export function gridColumns(cols: OptionalColumn[], order = false, artist = true): string {
  return [...(order ? [TRACK.order] : []), TRACK.title, ...(artist ? [TRACK.artist] : []), ...cols.map((c) => TRACK[c]), TRACK.end].join(' ');
}
// ---------- the cells ----------
/** The two views' Folder cell: where the file sits (D12, `place`); null → "–". Being in no playlist is told by the
 *  dim and the title's tooltip, not here. */
export function folderCell(r: Pick<LibraryRow, 'place'>): string | null {
  return r.place || null;
}
/** A folder view's Subfolder cell: the crate (a watched folder) or the folders below (a crate); null ("–") for a file
 *  in the folder itself. */
export function subfolderCell(r: Pick<LibraryRow, 'subfolder'>): string | null {
  return r.subfolder || null;
}

// ---------- the inspector ----------
/** What the panel's foot holds: the decision the track waits for (the upgrade, the rekordbox check a replace left, a
 *  duplicate group: decisionFor), decided right here with To-do's own foot; else the AIFF card's button (Convert to
 *  AIFF, Give it its clean name: `aiff`, its look and whether the CDJs refuse the file) and Open in to-do for any other
 *  to-do (a weak file is bought and dropped there); nothing for a lossless track (or one the to-do list doesn't show).
 *  A file the CDJs refuse is To-do's CDJ item, so the AIFF button stands in for Open in to-do; any other file keeps
 *  both, the filled one first (`aiff_todo`: Convert above Open in to-do; `todo_aiff`: the outlined Convert under it).
 *  A song whose file waits as missing and that the Missing files group lists (`missing.in_missing_files`, issue 43)
 *  has `missing`: Open in to-do to its item (`missingTodoHref`), where Download again or Don't want it is decided; the Library
 *  offers no action of its own for it. A song already asked for is in no group, so it has no such button. */
export type FootKind = NonNullable<Decision>['kind'] | 'todo' | 'aiff' | 'aiff_todo' | 'todo_aiff' | 'missing';
export function footAction(t: Pick<TrackDetail, 'status' | 'upgrade_ready' | 'in_playlists' | 'hidden'> & Partial<Pick<TrackDetail, 'missing'>>,
  decision: Decision, aiff: { variant: 'filled' | 'outline'; cdj: boolean } | null = null): FootKind | null {
  if (decision) return decision.kind;
  if (t.missing?.in_missing_files) return 'missing';
  const todo = inTodo(t);
  if (!aiff) return todo ? 'todo' : null;
  if (!todo || aiff.cdj) return 'aiff';
  return aiff.variant === 'filled' ? 'aiff_todo' : 'todo_aiff';
}

/** The file's name from its path; the folder is in the track card already. */
export function fileName(path: string | null | undefined): string {
  if (!path) return '';
  return path.slice(path.lastIndexOf('/') + 1);
}

/** "youtube.com/watch?v=…" from a source URL: host without www, path shortened. */
export function shortUrl(url: string | null | undefined, max = 9): string {
  if (!url) return '';
  try {
    const u = new URL(url);
    const host = u.hostname.replace(/^www\./, '');
    const rest = `${u.pathname === '/' ? '' : u.pathname}${u.search}`;
    if (!rest) return host;
    return rest.length > max ? `${host}${rest.slice(0, max)}…` : `${host}${rest}`;
  } catch {
    return url;
  }
}

/** The panel head's place (D11): where the file sits, in the Folder and Subfolder columns' words ("in Hardtechno ›
 *  2019"); a song with no file yet says so, in the words the header counts it with. (Which playlists it is in is the
 *  Playlists row, by name.) */
export const NO_FILE_PLACE = 'not downloaded yet';
export function placeLine(place: string | null): string {
  return place ? `in ${place}` : '';
}
/** The details' Playlists row: every playlist holding the song, by name; "–" for a song in none; nothing while the
 *  playlists weren't read yet (`playlists` null). */
export function playlistsLine(t: Pick<TrackDetail, 'in_playlists' | 'playlists'>): string | null {
  if (!t.in_playlists) return '–';
  return t.playlists?.length ? t.playlists.join(', ') : null;
}

// ---------- the place asked and the place answered ----------
/** What `api.library` is asked for a target: the view is the target's kind, the key its name or path. */
const callOf = (t: LibraryTarget): { view: LibraryView; key: string | null } =>
  ({ view: t.kind, key: t.kind === 'playlist' ? t.name : t.kind === 'folder' ? t.path : null });
/** The `library` call of a target, in its view kind's sort. The answer may be of another view (an old playlist link
 *  that is a Library folder is answered as that folder): when that view is sorted otherwise, it is asked once more, in
 *  its own sort. Once, whatever the second answer says. */
export async function askPlace(asked: LibraryTarget,
  ask: (view: LibraryView, key: string | null, sort: LibrarySort) => Promise<Res<Library>>,
  order: (view: LibraryView) => LibrarySort): Promise<Res<Library>> {
  const { view, key } = callOf(asked);
  const r = await ask(view, key, order(view));
  if (!r.ok || order(r.view) === order(view)) return r;
  return ask(r.view, r.key, order(r.view));
}
/** The place an answer is of (`Library.view` / `key`) when the address doesn't name it: another view, or the engine's
 *  spelling of the name or path. The address then takes it (`router.respellLibrary`). null: the address is right. */
export function answeredPlace(asked: LibraryTarget, a: Pick<Library, 'view' | 'key'>): LibraryTarget | null {
  // a playlist's and a folder's answer always has its key
  const there: LibraryTarget = a.view === 'playlist' ? { kind: 'playlist', name: a.key! }
    : a.view === 'folder' ? { kind: 'folder', path: a.key! } : { kind: a.view };
  return targetKey(there) === targetKey(asked) ? null : there;
}
/** The header's title before the engine's answer names the collection. */
export function targetTitle(t: LibraryTarget): string {
  if (t.kind === 'all') return 'All tracks';
  if (t.kind === 'unlisted') return 'Not in a playlist';
  return t.kind === 'playlist' ? t.name : t.path.split('/').filter(Boolean).pop() ?? t.path;
}
/** What ▶ queues for a collection asked whole (no search, no filter): the page's own list as the table shows it (a
 *  playlist's songs, then the other files of its folder) and, of it, the rows whose file is there. The browser's Play
 *  uses it, so both start the same queue. */
export function playQueue(lib: Pick<Library, 'rows' | 'also'>): LibraryRow[] {
  return allRows(lib).filter((r) => r.playable);
}

// ---------- the row's context menu ----------
/** The row menu's items in their order, worked out from the row alone when the menu opens (`link`: the row's own
 *  `track_link`, so "Open in {Service}" is in the menu from its first frame and nothing joins it later). `todo`: the
 *  row is on the to-do list; `finder`: its file can be shown in Finder. */
export type MenuKind = 'details' | 'finder' | 'open' | 'todo' | 'removal';
/** One item of the row menu. The `removal` item (issue 51) is the engine's: its `label` and its `action` come from the
 *  row's `removal`, it is always the last item, and `separator` marks it as the start of a block of its own (a line above
 *  it, where the menu can draw one). */
export type RowMenuItem = { kind: MenuKind; label: string; test?: string; action?: RowRemoval['action']; separator?: true };
export function rowMenu(m: { todo: boolean; finder: boolean; link: LibraryRow['track_link']; removal?: RowRemoval | null }): RowMenuItem[] {
  return [{ kind: 'details', label: 'Show details', test: 'menu-details' },
    ...(m.finder ? [{ kind: 'finder' as const, label: 'Show in Finder' }] : []),
    ...(m.link ? [{ kind: 'open' as const, label: m.link.label, test: 'menu-open-in' }] : []),
    ...(m.todo ? [{ kind: 'todo' as const, label: 'Open in to-do', test: 'menu-todo' }] : []),
    ...(m.removal ? [{ kind: 'removal' as const, label: m.removal.label, action: m.removal.action, test: 'menu-removal', separator: true as const }] : [])];
}
/** The songs the row menu acts on: the whole selection when the clicked row is in it, else the row alone. A selection
 *  comes in the table's order (`order`, the rows on screen), not the order the rows were picked in, so a confirm's list
 *  and the job read like the table; a selected row the table no longer shows is left out. */
export function menuKeys(sel: Selection, id: string, order: string[]): string[] {
  return sel.keys.includes(id) ? order.filter((k) => sel.keys.includes(k)) : [id];
}

// ---------- multi-select and the AIFF batch (issue 33 stage D, plan §6.0.1, §6.2) ----------
/** The one scope several rows can be selected in: rows with a file (an `also` row too). A song without a file is null:
 *  a click selects it alone, and ⌘-click, ⇧-click and ⌘A leave it out. Away rows have a file and take part (the
 *  plan leaves them out with their reason). */
export const FILES_SCOPE = 'files';
export function tableScope(rows: Pick<LibraryRow, 'track_id' | 'wait_mark'>[]): ScopeOf {
  // only a song without a file has a wait mark
  const scopes = new Map(rows.map((r): [string, string | null] => [r.track_id, r.wait_mark ? null : FILES_SCOPE]));
  return (key) => scopes.get(key) ?? null;
}
/** ⌘A: every row of the scope on screen (the table's rows after filter and search, in its order). With nothing selected
 *  it starts from the first row that can take part; with only a song without a file selected it does nothing. */
export function selectAllRows(sel: Selection, order: string[], scopeOf: ScopeOf): Selection {
  if (sel.anchor === null) {
    const first = order.find((k) => scopeOf(k) !== null);
    return first === undefined ? sel : selectAll(single(first), order, scopeOf);
  }
  return selectAll(sel, order, scopeOf);
}
/** The selection after a new answer of the table: keys that left drop out, the anchor goes to the nearest one left,
 *  none left: nothing. A single selection is never touched (its track may be off the table on purpose: `offTable`,
 *  Hold); the selection stays on the same tracks when a done file changed its row's format and name. */
export function keepTableSelection(sel: Selection, before: string[], after: string[]): Selection {
  if (sel.keys.length < 2) return sel;
  const next = keepSelected(sel, before, after, () => null);
  const same = next.keys.length === sel.keys.length && next.anchor === sel.anchor;
  return same ? sel : next;
}

/** What the inspector shows: one track's details, a batch panel for two or more rows, the view's plan (the header's
 *  Make AIFF…), or nothing. The view's plan comes before the selection (opening it clears the selection, a pick
 *  closes it). */
export type InspectorSubject = { kind: 'track'; id: string } | { kind: 'tracks'; ids: string[] } | { kind: 'view' } | null;
export function inspectorSubject(sel: Selection, viewOpen: boolean): InspectorSubject {
  if (viewOpen) return { kind: 'view' };
  if (sel.keys.length > 1) return { kind: 'tracks', ids: sel.keys };
  const id = only(sel);
  return id === null ? null : { kind: 'track', id };
}
/** Whether the subject is a batch panel (the chrome's `batchSubject`). */
export const isBatchSubject = (s: InspectorSubject): boolean => s?.kind === 'tracks' || s?.kind === 'view';

export const MAKE_AIFF = 'Make AIFF…';
export const MAKE_AIFF_TIP = 'Make all lossless files AIFF';
/** The header's AIFF button: "Make AIFF…" opens the view's plan; "Resume · {k} left" while a library batch is stopped.
 *  While the flow runs it keeps the label it had when it started (`frozen`) and opens the panel. */
export type AiffHeader = { kind: 'make' | 'resume'; label: string; tip: string | null; batch_id: number | null };
export function aiffHeader(stopped: { batch_id: number; left: number } | null, running: boolean,
  frozen: string | null = null): AiffHeader {
  const resume = !!stopped && !running;
  const base: AiffHeader = resume
    ? { kind: 'resume', label: `Resume · ${stopped.left} left`, tip: 'Carry on with the files this batch left', batch_id: stopped.batch_id }
    : { kind: 'make', label: MAKE_AIFF, tip: MAKE_AIFF_TIP, batch_id: null };
  return running && frozen ? { ...base, label: frozen } : base;
}

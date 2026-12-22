import { describe, expect, it } from 'vitest';
import type { TrackRow } from '$lib/bridge/types';
import { NOT_IN_PLAYLIST } from '$lib/bridge/types';
import {
  centerLine, columnThresholds, columnsAt, defaultSort, fileName, folderCell, footAction, gridColumns, hasSubfolders, inTodo,
  isSort, keepLine, lineTop, moveSelection, noFileNote, pageEmpty, placeLine, playQueue, playable,
  playlistCell, playlistsLine, libraryCalls, filterKey, nextTryLine, notFoundTip, localDay, nextSort, offTable, optionalColumns, rowAway, rowDim, rowInTodo, rowOf, rowOff,
  rowTitleTip, segOptions, selectedIndex, shortUrl, sortKey, sortState, subfolderCell, subtitleParts, tableKind, tableLines,
  titleNote, viewSort, waitWords, windowSlice, alsoHint, playlistColumnFor, artistColumnFor, shownSort, tooManyFor,
  heldRow, holdApplies, withHeld, rowMenu, menuKeys, FILES_SCOPE, MAKE_AIFF, aiffHeader, inspectorSubject, isBatchSubject,
  keepTableSelection, selectAllRows, tableScope, missingNote, missingTodoHref,
} from './libraryModel';
import { click, escape, move, single, NONE, type Selection } from '$lib/components/selectionModel';
import { decisionFor } from '$lib/decisions/decisionModel';
import type { LibraryRow, TrackDetail } from '$lib/bridge/types';
import { rowPlace, rowPlaylists, rowState } from '$lib/bridge/fake/library';

const row = (id: string, extra: Partial<TrackRow> = {}): TrackRow => ({
  track_id: id, artist: 'A', title: id, folder: 'Hard_Bounce', duration_s: 200, status: 'lossless', quality: 'lossless',
  quality_label: 'LOSSLESS', cutoff_hz: null, source: 'qobuz', source_name: 'Qobuz', in_playlists: true, own: false, hidden: false,
  upgrade_ready: false, path: `Library/Hard_Bounce/A - ${id}.aiff`, added: null, cover_url: null, ...extra,
} as TrackRow);

describe('header click → next sort', () => {
  it('flips the same column: artist → -artist → artist', () => {
    expect(nextSort('artist', 'artist')).toBe('-artist');
    expect(nextSort('-artist', 'artist')).toBe('artist');
  });
  it('another column starts ascending', () => {
    expect(nextSort('artist', 'quality')).toBe('quality');
    expect(nextSort('-artist', 'length')).toBe('length');
    expect(nextSort('-quality', 'title')).toBe('title');
  });
  it('reads the arrow state', () => {
    expect(sortState('-quality')).toEqual({ column: 'quality', desc: true });
    expect(sortState('artist')).toEqual({ column: 'artist', desc: false });
  });
});

describe('windowing slice', () => {
  it('renders every row up to 300', () => {
    expect(windowSlice(5000, 400, 36, 300)).toEqual({ start: 0, end: 300 });
  });
  it('top of a long list: visible rows plus 10 below', () => {
    expect(windowSlice(0, 360, 36, 1500)).toEqual({ start: 0, end: 20 });
  });
  it('middle of a long list: 10 overscan on each side', () => {
    // rows 750..760 visible
    expect(windowSlice(750 * 36, 360, 36, 1500)).toEqual({ start: 740, end: 770 });
  });
  it('end of a long list stops at the count', () => {
    expect(windowSlice(1500 * 36, 360, 36, 1500)).toEqual({ start: 1490, end: 1500 });
  });
  it('keeps the selected line in view, clear of a stuck section head', () => {
    expect(keepLine(0, 360, 3 * 36, 36)).toBe(0);
    expect(keepLine(0, 360, 12 * 36, 36)).toBe(13 * 36 - 360);
    expect(keepLine(500, 360, 2 * 36, 36)).toBe(72);
    // a row of the Also section under a 32 px stuck head stops below it, not half under it
    expect(keepLine(500, 360, 510, 36, 32)).toBe(478);
    expect(keepLine(500, 360, 540, 36, 32)).toBe(500);
    expect(centerLine(360, 20 * 36, 36)).toBe(20 * 36 - 162);
    expect(centerLine(360, 36, 36)).toBe(0);
  });
});

describe('selection after a re-fetch', () => {
  it('follows the track id to its new position', () => {
    const before = [row('t1'), row('t2'), row('t3')];
    const after = [row('t3'), row('t1'), row('t2')];
    expect(selectedIndex(before, 't2')).toBe(1);
    expect(selectedIndex(after, 't2')).toBe(2);
  });
  it('is -1 when the track is gone, and null stays null', () => {
    expect(selectedIndex([row('t1')], 't9')).toBe(-1);
    expect(selectedIndex([row('t1')], null)).toBe(-1);
  });
  it('↑/↓ moves and stops at the ends', () => {
    const rows = [row('t1'), row('t2')];
    expect(moveSelection(rows, null, 1)).toBe('t1');
    expect(moveSelection(rows, 't1', 1)).toBe('t2');
    expect(moveSelection(rows, 't2', 1)).toBe('t2');
    expect(moveSelection(rows, 't1', -1)).toBe('t1');
    expect(moveSelection([], 't1', 1)).toBeNull();
  });
});

describe('"Open in to-do" availability', () => {
  it('only for tracks the to-do list shows', () => {
    expect(inTodo(row('a'))).toBe(false);
    expect(inTodo(row('b', { status: 'not_lossless' }))).toBe(true);
    expect(inTodo(row('c', { status: 'fake_lossless' }))).toBe(true);
    expect(inTodo(row('d', { status: 'lossless', upgrade_ready: true }))).toBe(true);
  });
  it('not for a track in no playlist or a hidden one: To-do leaves them out', () => {
    expect(inTodo(row('e', { status: 'not_lossless', in_playlists: false }))).toBe(false);
    expect(inTodo(row('f', { status: 'not_lossless', hidden: true }))).toBe(false);
  });
});

describe('the panel', () => {
  const up = (swap_safe: boolean, swap_possible = true) => ({ swap_safe, swap_possible }) as TrackDetail['upgrade'];
  const t = (extra: Partial<TrackDetail>) => ({ ...row('x'), upgrade: null, ...extra }) as TrackDetail;
  it('foot: the decision the track waits for, Open in to-do for other to-dos, nothing for lossless', () => {
    expect(footAction(t({ status: 'not_lossless', upgrade_ready: true, upgrade: up(true) }), { kind: 'upgrade' })).toBe('upgrade');
    expect(footAction(t({ status: 'not_lossless', upgrade_ready: true, upgrade: up(false) }), { kind: 'upgrade' })).toBe('upgrade');
    // a hidden track or one in no playlist can still be upgraded right here
    expect(footAction(t({ status: 'not_lossless', in_playlists: false, upgrade: up(true) }), { kind: 'upgrade' })).toBe('upgrade');
    expect(footAction(t({}), { kind: 'check', item: { ...row('x'), group: 'rekordbox_check', detail: '', free: false, file_state: 'here' } }))
      .toBe('check');
    expect(footAction(t({ status: 'not_lossless' }), null)).toBe('todo');
    expect(footAction(t({}), null)).toBeNull();
    expect(footAction(t({ status: 'not_lossless', in_playlists: false }), null)).toBeNull();
  });
  it('foot with the AIFF card: its button stands in for Open in to-do on a CDJ file, else both, the filled one first', () => {
    const weak = t({ status: 'not_lossless' });
    const filled = { variant: 'filled' as const, cdj: false };
    expect(footAction(t({}), null, filled)).toBe('aiff');                       // lossless: not on the to-do list
    expect(footAction(weak, null, { variant: 'filled', cdj: true })).toBe('aiff');   // the to-do item is the CDJ item
    expect(footAction(weak, null, { variant: 'outline', cdj: true })).toBe('aiff');
    expect(footAction(weak, null, filled)).toBe('aiff_todo');
    expect(footAction(weak, null, { variant: 'outline', cdj: false })).toBe('todo_aiff');
    expect(footAction(t({ status: 'not_lossless', in_playlists: false }), null, { variant: 'outline', cdj: false })).toBe('aiff');
    // a decision wins; the card isn't there then, and without it the foot is as before
    expect(footAction(weak, { kind: 'upgrade' }, filled)).toBe('upgrade');
    expect(footAction(weak, null, null)).toBe('todo');
  });
  it('foot of a song whose file waits as missing: Open in to-do to its Missing files item, whatever else it is', () => {
    const missing = { line: 'Missing since 12 Nov.', hint: 'Put the file back.', in_missing_files: true } as TrackDetail['missing'];
    expect(footAction(t({ missing }), null)).toBe('missing');                                     // lossless
    expect(footAction(t({ status: 'not_lossless', missing }), null)).toBe('missing');             // would be Open in to-do
    expect(footAction(t({ in_playlists: false, missing }), null, { variant: 'filled', cdj: false })).toBe('missing');
    // a decision the to-do list holds for it (its rekordbox check) still wins
    expect(footAction(t({ missing }), { kind: 'check', item: { ...row('x'), group: 'rekordbox_check', detail: '', free: false,
      file_state: 'here' } })).toBe('check');
    expect(footAction(t({ missing: null }), null)).toBeNull();
    // a song already asked for (Download again) is in no group: no button that would find nothing, the usual foot instead
    const asked = { ...missing!, in_missing_files: false };
    expect(footAction(t({ missing: asked }), null)).toBeNull();
    expect(footAction(t({ status: 'not_lossless', missing: asked }), null)).toBe('todo');
    // a parked better version is no decision for it (its file is gone: Download again in To-do puts it in): the foot says Open in to-do
    const parked = t({ status: 'not_lossless', upgrade: up(true), missing });
    expect(decisionFor([], parked)).toBeNull();
    expect(footAction(parked, decisionFor([], parked))).toBe('missing');
    expect(footAction({ ...parked, missing: null }, decisionFor([], { ...parked, missing: null }))).toBe('upgrade');
  });
  it('file name without the folders', () => {
    expect(fileName('Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff')).toBe('Armin Hermann - Get Naughty.aiff');
    expect(fileName('x.aiff')).toBe('x.aiff');
    expect(fileName(null)).toBe('');
  });
});

describe('table and strip', () => {
  it('filter strip: Fake only when there are fake files or it is chosen; dots and counts', () => {
    const c = { all: 3, lossless: 1, good_lossy: 1, weak: 1, fake: 0, upgrade_ready: 1 };
    expect(segOptions(c, 'all').map((o) => o.label)).toEqual(['All', 'Lossless', 'Good lossy', 'Weak', 'Upgrade ready']);
    expect(segOptions({ ...c, fake: 2 }, 'all').map((o) => o.key)).toContain('fake');
    expect(segOptions(c, 'fake').map((o) => o.key)).toContain('fake');
    expect(segOptions(c, 'all')[1]).toEqual({ key: 'lossless', label: 'Lossless', count: 1, dot: 'lossless' });
    expect(segOptions(null, 'all')[0].count).toBe(0);
  });
  it('optional columns (D10): per kind, a column that would say the same on every row left out', () => {
    expect(optionalColumns('all')).toEqual(['folder', 'playlist', 'length']);
    expect(optionalColumns('unlisted')).toEqual(['folder', 'length']);
    expect(optionalColumns('playlist')).toEqual(['length']);
    expect(optionalColumns('library')).toEqual(['length']);
    expect(optionalColumns('watched', true)).toEqual(['subfolder', 'playlist', 'length']);
    expect(optionalColumns('watched', false)).toEqual(['playlist', 'length']);
    expect(optionalColumns('crate', true)).toEqual(['subfolder', 'playlist', 'length']);
    expect(optionalColumns('crate')).toEqual(['playlist', 'length']);
  });
  it('thresholds add up from Track + Artist (380): Folder or Subfolder +140, Playlist +180, Length +200; a playlist\'s # +40', () => {
    expect(columnThresholds('all')).toEqual([{ column: 'folder', from: 520 }, { column: 'playlist', from: 700 },
      { column: 'length', from: 900 }]);
    expect(columnThresholds('watched', true)).toEqual([{ column: 'subfolder', from: 520 }, { column: 'playlist', from: 700 },
      { column: 'length', from: 900 }]);
    expect(columnThresholds('playlist')).toEqual([{ column: 'length', from: 620 }]);
    expect(columnThresholds('library')).toEqual([{ column: 'length', from: 580 }]);
  });
  it("columns by the table's own width: Length goes first, then Playlist, Subfolder or Folder last (the widths table)", () => {
    // 1280 · Library (rail + browser), details closed: 946
    expect(columnsAt('watched', 946, true)).toEqual(['subfolder', 'playlist', 'length']);
    expect(columnsAt('all', 946)).toEqual(['folder', 'playlist', 'length']);
    // 1280 · the browser dragged to 320: 866 (Length goes first)
    expect(columnsAt('watched', 866, true)).toEqual(['subfolder', 'playlist']);
    // 1100 · Library, details closed: 766 (today's 1280 set)
    expect(columnsAt('watched', 766, true)).toEqual(['subfolder', 'playlist']);
    // 1100 · details open (the browser stepped back): 685; 1280 · details open: 586 (today's 1100 set)
    expect(columnsAt('watched', 685, true)).toEqual(['subfolder']);
    expect(columnsAt('watched', 586, true)).toEqual(['subfolder']);
    expect(columnsAt('crate', 586)).toEqual(['playlist']);   // no crates inside: Playlist from 560
    expect(columnsAt('crate', 559)).toEqual([]);
    expect(columnsAt('unlisted', 586)).toEqual(['folder']);
    expect(columnsAt('playlist', 619)).toEqual([]);
    expect(columnsAt('playlist', 620)).toEqual(['length']);
    expect(columnsAt('library', 580)).toEqual(['length']);
    expect(columnsAt('all', 519)).toEqual([]);
    expect(columnsAt('all', 699)).toEqual(['folder']);
    expect(columnsAt('unlisted', 720)).toEqual(['folder', 'length']);
  });
  it('no row in a playlist (D10 amended): the Playlist column leaves, its room goes to Track and Length', () => {
    // Albums at 1100: Subfolder, and Length from where Playlist was (520 + 200), not "–" on every row
    expect(columnsAt('watched', 766, true, false)).toEqual(['subfolder', 'length']);
    expect(columnsAt('watched', 719, true, false)).toEqual(['subfolder']);
    expect(columnsAt('crate', 586, false, false)).toEqual(['length']);
    expect(columnThresholds('watched', true, false)).toEqual([{ column: 'subfolder', from: 520 }, { column: 'length', from: 720 }]);
    // the kinds without the column don't change
    expect(columnsAt('all', 946, false, false)).toEqual(['folder', 'playlist', 'length']);
    expect(columnsAt('library', 580, false, false)).toEqual(['length']);
    const lr = (id: string, playlists: string[]) => ({ ...here(row(id)), playlists });
    expect(playlistColumnFor({ rows: [lr('a', []), lr('b', [])], also: null })).toBe(false);
    expect(playlistColumnFor({ rows: [lr('a', []), lr('b', ['Hard_Bounce'])], also: null })).toBe(true);
    expect(playlistColumnFor({ rows: [], also: [lr('x', ['Bouncy'])] })).toBe(true);
    expect(playlistColumnFor({ rows: [], also: null })).toBe(false);
  });
  it('no row has an artist: the Artist column leaves, whitespace counts as none', () => {
    const ar = (id: string, artist: string) => ({ ...here(row(id)), artist });
    expect(artistColumnFor({ rows: [ar('a', ''), ar('b', '  ')], also: null })).toBe(false);
    expect(artistColumnFor({ rows: [ar('a', ''), ar('b', 'Frau Funk')], also: null })).toBe(true);
    expect(artistColumnFor({ rows: [], also: [ar('x', 'Frau Funk')] })).toBe(true);
    expect(artistColumnFor({ rows: [], also: null })).toBe(true);   // an empty view keeps the default
  });
  it('without the Artist column the grid has no track for it, and an Artist sort reads as Track', () => {
    expect(gridColumns(['length'], false, false)).toBe('minmax(0, 1.45fr) 52px 116px var(--w-row-action)');
    expect(gridColumns(['length'], true, false)).toBe('24px minmax(0, 1.45fr) 52px 116px var(--w-row-action)');
    expect(shownSort('artist', false)).toBe('title');
    expect(shownSort('-artist', false)).toBe('-title');
    expect(shownSort('-artist', true)).toBe('-artist');
    expect(shownSort('length', false)).toBe('length');
    expect(shownSort('order', false)).toBe('order');
  });
  it('grid: the names share the rest, fixed #, Length, Quality and slot', () => {
    expect(gridColumns([])).toBe('minmax(0, 1.45fr) minmax(0, 1fr) 116px var(--w-row-action)');
    expect(gridColumns(['folder', 'playlist', 'length']))
      .toBe('minmax(0, 1.45fr) minmax(0, 1fr) minmax(96px, .8fr) minmax(0, 1.1fr) 52px 116px var(--w-row-action)');
    expect(gridColumns(['length'], true)).toBe('24px minmax(0, 1.45fr) minmax(0, 1fr) 52px 116px var(--w-row-action)');
  });
  it('tells the kinds apart: the views, and a folder view by what the folder is', () => {
    expect(tableKind({ view: 'all', folder_kind: null })).toBe('all');
    expect(tableKind({ view: 'unlisted', folder_kind: null })).toBe('unlisted');
    expect(tableKind({ view: 'playlist', folder_kind: null })).toBe('playlist');
    expect(tableKind({ view: 'folder', folder_kind: 'watched' })).toBe('watched');
    expect(tableKind({ view: 'folder', folder_kind: 'crate' })).toBe('crate');
    expect(tableKind({ view: 'folder', folder_kind: 'library' })).toBe('library');
    expect(tableKind({ view: 'folder', folder_kind: null })).toBe('library');
  });
});

describe('sorts: a default and a saved sort per view kind', () => {
  it('a playlist opens in its own order, every other view by Artist', () => {
    expect(defaultSort('playlist')).toBe('order');
    expect(defaultSort('all')).toBe('artist');
    expect(defaultSort('folder')).toBe('artist');
  });
  it('each kind has its own key', () => {
    expect(sortKey('playlist')).toBe('library.sort.playlist');
    expect(sortKey('folder')).not.toBe(sortKey('all'));
  });
  it('a sort a view has no column for is not one of its sorts', () => {
    expect(isSort('-order', 'playlist')).toBe(true);
    expect(isSort('order', 'all')).toBe(false);
    expect(isSort('folder', 'playlist')).toBe(false);
    expect(isSort('-folder', 'all')).toBe(true);
    expect(isSort('folder', 'folder')).toBe(false);
    expect(isSort('length', 'folder')).toBe(true);
    // Source and Added left the table: a sort by them saved before falls back to the default
    expect(isSort('added', 'all')).toBe(false);
    expect(isSort('-source', 'all')).toBe(false);
    expect(isSort('bpm', 'all')).toBe(false);
    expect(isSort(3, 'all')).toBe(false);
  });
  it('opens with its own saved sort, else the shared one from before when it fits, else its default', () => {
    expect(viewSort('playlist', '-length', 'artist')).toBe('-length');
    expect(viewSort('playlist', null, '-title')).toBe('-title');
    expect(viewSort('folder', null, 'folder')).toBe('artist');
    expect(viewSort('playlist', 'folder', null)).toBe('order');
    expect(viewSort('all', null, null)).toBe('artist');
  });
});

describe('the cells', () => {
  const lr = (over: Partial<LibraryRow> = {}): LibraryRow => ({ ...here(row('a')), ...over });
  it('Folder says where the file sits (D12), "–" without a place', () => {
    expect(folderCell(lr({ place: 'Rekordbox Library › Hardtechno › 2019' }))).toBe('Rekordbox Library › Hardtechno › 2019');
    expect(folderCell(lr({ place: null }))).toBeNull();
  });
  it('Subfolder: the crate or the folders below; "–" for a file in the folder itself', () => {
    expect(subfolderCell(lr({ subfolder: '2019' }))).toBe('2019');
    expect(subfolderCell(lr({ subfolder: '' }))).toBeNull();
    expect(subfolderCell(lr({ subfolder: null }))).toBeNull();
  });
  it('Playlist: the first playlist, +n for the others, all of them by name as the tooltip', () => {
    expect(playlistCell(lr({ playlists: ['Hard_Bounce', 'Powertrance', 'Bouncy'] })))
      .toEqual({ name: 'Hard_Bounce', more: 2, tip: 'In Hard_Bounce, Powertrance, Bouncy' });
    expect(playlistCell(lr({ playlists: ['Hard_Bounce'] }))).toEqual({ name: 'Hard_Bounce', more: 0, tip: 'In Hard_Bounce' });
    expect(playlistCell(lr({ playlists: [] }))).toBeNull();
  });
  it('a playlist row whose file sits elsewhere says where after its title; nowhere else', () => {
    expect(titleNote(lr({ place: 'Techno 2019' }), 'playlist')).toBe('in Techno 2019');
    expect(titleNote(lr({ place: null }), 'playlist')).toBeNull();
    expect(titleNote(lr({ place: 'Techno 2019' }), 'all')).toBeNull();
    expect(titleNote(lr({ place: 'Techno 2019', file_state: 'no_file' }), 'playlist')).toBeNull();
  });
});

const here = (r: TrackRow, file_state: LibraryRow['file_state'] = 'here'): LibraryRow => ({ ...r, sound_checked: true, file_state,
  wait: null, next_try: null, next_try_text: null, wait_mark: null, no_file_text: null, position: null, place: null, subfolder: null,
  playlists: [], in_missing_files: false, track_link: null, removal: null, in_todo: false, ...rowState({ ...r, file_state }), ...rowPlace(null, false), ...rowPlaylists([]) });

describe('a dimmed row', () => {
  it('is a downloaded song that left every playlist', () => {
    expect(rowOff(row('a'))).toBe(false);
    expect(rowOff(row('a', { in_playlists: false }))).toBe(true);
  });
  it('is never one of the users own files, which no playlist holds', () => {
    expect(rowOff(row('a', { in_playlists: false, own: true, source_name: 'own file' }))).toBe(false);
    expect(rowOff(row('a', { in_playlists: true, own: true }))).toBe(false);
  });
  it('says why in its title tooltip, under the name, at every width', () => {
    expect(rowTitleTip(here(row('a', { in_playlists: false })), 'Artist - Title')).toBe('Artist - Title\nNot in any playlist any more');
  });
  it('has the name alone in the tooltip when it is in a playlist or the users own file', () => {
    expect(rowTitleTip(here(row('a')), 'Artist - Title')).toBe('Artist - Title');
    expect(rowTitleTip(here(row('a', { in_playlists: false, own: true, source_name: 'own file' })), 'Artist - Title')).toBe('Artist - Title');
  });
  it('leaves an away row to its own tag: the name alone', () => {
    expect(rowTitleTip(here(row('a', { in_playlists: false }), 'offline'), 'Artist - Title')).toBe('Artist - Title');
    expect(rowTitleTip(here(row('a', { in_playlists: false }), 'folder_missing'), 'Artist - Title')).toBe('Artist - Title');
  });
});

describe('copy helpers', () => {
  it('short source link, the place line (D11) and the Playlists row', () => {
    expect(shortUrl('https://www.youtube.com/watch?v=abcdefghijk')).toBe('youtube.com/watch?v=…');
    expect(shortUrl('https://soundcloud.com/a')).toBe('soundcloud.com/a');
    expect(placeLine('Hardtechno › 2019')).toBe('in Hardtechno › 2019');
    expect(placeLine(null)).toBe('');
    expect(playlistsLine({ in_playlists: true, playlists: ['Hard_Bounce', 'Bouncy'] })).toBe('Hard_Bounce, Bouncy');
    expect(playlistsLine({ in_playlists: false, playlists: [] })).toBe('–');
    expect(playlistsLine({ in_playlists: true, playlists: null })).toBeNull();
  });
});

describe('an away row (library stage 4 fix K)', () => {
  it('plays only when its file is there, and names why it is not', () => {
    expect(playable({ file_state: 'here' })).toBe(true);
    expect(playable({ file_state: 'offline' })).toBe(false);
    expect(playable({ file_state: 'folder_missing' })).toBe(false);
    expect(rowAway({ file_state: 'here' })).toBeNull();
    expect(rowAway({ file_state: 'offline' })).toBe('offline');
    expect(rowAway({ file_state: 'folder_missing' })).toBe('folder_missing');
  });
});

describe('offTable: the selected track known to be off the table (the details then never stand empty)', () => {
  // the answer's own `folder`/`key` is the engine's spelling; offTable goes by the route param the answer was asked for
  const lib = (ids: string[], also: string[] | null = null) => ({ folder: 'Library/Old_Sets', key: 'Library/Old_Sets',
    rows: ids.map((id) => row(id)) as unknown as LibraryRow[], also: also && (also.map((id) => row(id)) as unknown as LibraryRow[]) });
  it('a track among the rows shown is on the table', () => {
    expect(offTable(lib(['t1', 't2']), 'Hard_Bounce', 'Hard_Bounce', 't2')).toBe(false);
  });
  it('filtered or searched away, or gone from the library: off', () => {
    expect(offTable(lib(['t1']), 'Hard_Bounce', 'Hard_Bounce', 't2')).toBe(true);
  });
  it('the engine echoing another spelling of the folder (Library/Old_Sets for the route Old_Sets) changes nothing', () => {
    expect(offTable(lib(['t1']), 'Old_Sets', 'Old_Sets', 't2')).toBe(true);
    expect(offTable(lib(['t1', 't2']), 'Old_Sets', 'Old_Sets', 't2')).toBe(false);
  });
  it('no rows at all (an empty library or folder, nothing matches): off', () => {
    expect(offTable(lib([]), 'Hard_Bounce', 'Hard_Bounce', 't2')).toBe(true);
    expect(offTable(lib([]), NOT_IN_PLAYLIST, NOT_IN_PLAYLIST, 'local:1')).toBe(true);
    expect(offTable(lib([]), null, null, 't2')).toBe(true);
  });
  it('not known yet: before the first answer, or while the answer is still another folder\'s', () => {
    expect(offTable(null, null, 'Hard_Bounce', 't2')).toBe(false);
    expect(offTable(lib(['t9']), 'Qobuz_Picks', 'Hard_Bounce', 't2')).toBe(false);
  });
  it('a playlist\'s other files of its folder (`also`) are on the table too', () => {
    expect(offTable(lib(['t1'], ['left']), 'Hard_Bounce', 'Hard_Bounce', 'left')).toBe(false);
    expect(rowOf(lib(['t1'], ['left']), 'left')?.track_id).toBe('left');
    expect(rowOf(lib(['t1']), 'x')).toBeNull();
  });
  it('nothing selected: nothing to be off', () => {
    expect(offTable(lib([]), 'Hard_Bounce', 'Hard_Bounce', null)).toBe(false);
  });
});

describe('which library(view, key, …) call answers the route', () => {
  const side = { playlists: [{ name: 'Hard_Bounce' }, { name: 'Peak_Time' }], library_folders: [{ name: 'Old_Sets', path: 'Library/Old_Sets' }] } as never;
  const pl = (name: string) => ({ kind: 'playlist' as const, name });
  it('All tracks and Not in a playlist are views of their own; a folder asks by its path', () => {
    expect(libraryCalls({ kind: 'all' }, side)).toEqual([{ view: 'all', key: null }]);
    expect(libraryCalls({ kind: 'unlisted' }, side)).toEqual([{ view: 'unlisted', key: null }]);
    // an import folder or a crate by its path (the browser column's rows), a Library folder by its own
    expect(libraryCalls({ kind: 'folder', path: '/Users/you/Music/Rekordbox Library/Hardtechno' }, side))
      .toEqual([{ view: 'folder', key: '/Users/you/Music/Rekordbox Library/Hardtechno' }]);
    expect(libraryCalls({ kind: 'folder', path: 'Library/Hard_Bounce' }, null)).toEqual([{ view: 'folder', key: 'Library/Hard_Bounce' }]);
  });
  it('a playlist is a playlist; an old link naming a Library folder no playlist uses asks by its path', () => {
    expect(libraryCalls(pl('hard_bounce'), side)).toEqual([{ view: 'playlist', key: 'hard_bounce' }]);
    expect(libraryCalls(pl('Old_Sets'), side)).toEqual([{ view: 'folder', key: 'Library/Old_Sets' }]);
  });
  it('a name nothing lists is asked as a playlist, which the engine answers as gone', () => {
    expect(libraryCalls(pl('Nowhere'), side)).toEqual([{ view: 'playlist', key: 'Nowhere' }]);
  });
  it('without the sidebar yet the playlist is tried first, then the Library folder', () => {
    expect(libraryCalls(pl('Old_Sets'), null)).toEqual([{ view: 'playlist', key: 'Old_Sets' }, { view: 'folder', key: 'Library/Old_Sets' }]);
  });
  it('remembers a filter per collection, a playlist and a Library folder under their names as before', () => {
    expect([filterKey({ kind: 'all' }), filterKey({ kind: 'unlisted' }), filterKey(pl('Techno')),
      filterKey({ kind: 'folder', path: 'Library/Old_Sets' }), filterKey({ kind: 'folder', path: '/Volumes/X/Hard' })]).toEqual([
      'library.filter.__all__', 'library.filter.__not_in_playlist__', 'library.filter.Techno', 'library.filter.Old_Sets',
      'library.filter./Volumes/X/Hard']);
  });
});

describe("NOT FOUND's tooltip gives To-do's next-try line", () => {
  it('words the next try against today', () => {
    expect(nextTryLine('2026-11-10', '2026-11-05')).toBe('next try in 5 days');
    expect(nextTryLine('2026-11-06', '2026-11-05')).toBe('next try in 1 day');
    expect(nextTryLine('2026-11-05', '2026-11-05')).toBe('tried again at the next sync');
    expect(nextTryLine('2026-11-01', '2026-11-05')).toBe('tried again at the next sync');
    expect(nextTryLine('next_sync', '2026-11-05')).toBe('tried again at the next sync');
    expect(nextTryLine(null, '2026-11-05')).toBeNull();
    expect(nextTryLine('2026-04-01', '2026-03-28')).toBe('next try in 4 days'); // across a clock change
  });
  it('names To-do, or that the song is hidden there', () => {
    expect(notFoundTip({ next_try: '2026-11-10', hidden: false }, '2026-11-05'))
      .toBe('Nothing usable found yet, next try in 5 days. To-do has other ways to get it.');
    expect(notFoundTip({ next_try: 'next_sync', hidden: true }, '2026-11-05'))
      .toBe('Nothing usable found yet, tried again at the next sync. You hid it from To-do.');
    expect(notFoundTip({ next_try: null, hidden: false }, '2026-11-05')).toBe('Nothing usable found yet. To-do has other ways to get it.');
    expect(localDay(new Date(2026, 0, 3))).toBe('2026-01-03');
  });
});


describe('a playlist view (D6, D9): its rows, its queue and its count', () => {
  const lr = (id: string, over: Partial<LibraryRow> = {}): LibraryRow => ({ ...here(row(id, { title: id })), ...over });
  const waiting = (id: string, wait: LibraryRow['wait'] = 'waiting'): LibraryRow =>
    ({ ...here(row(id, { path: null, quality: 'missing', status: 'missing' }), 'no_file'), wait });
  const summary = (tracks: number) => ({ tracks, lossless_share: null, by_quality: { lossless: 0, good_lossy: 0, weak: 0, fake: 0, missing: 0 },
    upgrades_ready: 0, to_do: 0, not_lossless: 0 });
  const view = (over: object): never => ({ view: 'playlist', key: 'Hard_Bounce', title: 'Hard_Bounce', folder: 'Hard_Bounce',
    folder_kind: null, empty: null, subtitle: ['Spotify playlist', '9 tracks', 'Library › Hard_Bounce'], summary: summary(9),
    chips: { all: 9, lossless: 0, good_lossy: 0, weak: 0, fake: 0, upgrade_ready: 0 }, rows: [], also: null,
    songs: null, read_at: '2026-10-01', enabled: true, service: 'spotify', ...over }) as never;

  it('a song without a file is dimmed, never plays, and is in To-do only when it was not found', () => {
    expect(rowDim(waiting('w'))).toBe(true);
    expect(rowDim(lr('a', { file_state: 'offline' }))).toBe(true);
    expect(rowDim(lr('a', { in_playlists: false }))).toBe(true);
    expect(rowDim(lr('a'))).toBe(false);
    expect(rowDim(lr('a', { in_playlists: false, own: true }))).toBe(false);
    expect(playable(waiting('w'))).toBe(false);
    expect(rowAway(waiting('w'))).toBeNull();
    expect(rowInTodo(waiting('w'))).toBe(false);
    expect(rowInTodo(waiting('w', 'not_found'))).toBe(true);
    expect(rowInTodo({ ...waiting('w', 'not_found'), hidden: true })).toBe(false);  // To-do doesn't show a hidden one
    expect(rowInTodo(lr('a', { status: 'not_lossless' }))).toBe(true);
    // the engine says whether the Missing files group lists the song: a lossless playlist song and an own song count
    expect(rowInTodo({ ...here(row('m'), 'here'), in_missing_files: true })).toBe(true);
    expect(rowInTodo({ ...here(row('m', { in_playlists: false }), 'here'), in_missing_files: true })).toBe(true);
    expect(rowInTodo({ ...here(row('m'), 'here'), in_missing_files: false })).toBe(false);
    expect(rowTitleTip({ ...waiting('w'), in_playlists: false }, 'A - w')).toBe('A - w');
  });
  it('the table lists the songs, then the folder\'s other files under their head; an empty line only beside them', () => {
    const kinds = (l: ReturnType<typeof tableLines>) => l.map((x) => (x.kind === 'row' ? `${x.also ? '+' : ''}${x.row.track_id}` : x.kind));
    expect(kinds(tableLines([lr('a'), waiting('w')], [lr('left')], 'x'))).toEqual(['a', 'w', 'section', '+left']);
    expect(kinds(tableLines([], [lr('left')], 'This playlist is empty.'))).toEqual(['empty', 'section', '+left']);
    expect(kinds(tableLines([lr('a')], [], null))).toEqual(['a']);
    expect(kinds(tableLines([lr('a')], null, null))).toEqual(['a']);
    const lines = tableLines([lr('a'), lr('b')], [lr('left')], null);
    expect(lineTop(lines, 3, 38, 32)).toBe(2 * 38 + 32);
    expect(lineTop(lines, 99, 38, 32)).toBe(3 * 38 + 32);
  });
  it('the queue (the browser\'s Play too) is the table\'s order: songs, then the other files, only files that are there', () => {
    const away = lr('away', { file_state: 'offline' });
    expect(playQueue(view({ rows: [lr('b'), waiting('w'), away], also: [lr('a', { in_playlists: false })] })).map((r) => r.track_id))
      .toEqual(['b', 'a']);
    expect(playQueue(view({ rows: [lr('x'), away], also: null, view: 'folder' })).map((r) => r.track_id)).toEqual(['x']);
  });
  it('the subtitle counts the songs with a file against all of them, from the one answer, so 9 + 3 make its 12', () => {
    const songs = (listed: number, with_file: number) => ({ listed, with_file });
    // a playlist's count stands after its service, which leads (the last part to drop when the header is narrow)
    expect(subtitleParts(view({ songs: songs(12, 9) }))).toEqual(['Spotify playlist', '9 of 12 downloaded', 'Library › Hard_Bounce']);
    // all downloaded, never read, or not a playlist: the engine's parts as they are
    expect(subtitleParts(view({ songs: songs(9, 9) }))).toEqual(['Spotify playlist', '9 tracks', 'Library › Hard_Bounce']);
    expect(subtitleParts(view({ songs: null }))).toEqual(['Spotify playlist', '9 tracks', 'Library › Hard_Bounce']);
    expect(subtitleParts(view({ songs: songs(12, 9), subtitle: [] }))).toEqual([]);
    expect(subtitleParts(view({ songs: songs(12, 0), read_at: null, subtitle: ['Spotify playlist', 'not read yet'] })))
      .toEqual(['Spotify playlist', 'not read yet']);
    // any other view leads with its count
    expect(subtitleParts(view({ view: 'folder', songs: songs(12, 9), subtitle: ['9 tracks', 'Library › X'] })))
      .toEqual(['9 of 12 downloaded', 'Library › X']);
    // with the strip shown a read playlist's count leaves the header: the strip says it (D10)
    expect(subtitleParts(view({ songs: songs(12, 9) }), true)).toEqual(['Spotify playlist', 'Library › Hard_Bounce']);
    expect(subtitleParts(view({ songs: songs(9, 9) }), true)).toEqual(['Spotify playlist', 'Library › Hard_Bounce']);
    expect(subtitleParts(view({ songs: null }), true)).toEqual(['Spotify playlist', '9 tracks', 'Library › Hard_Bounce']);
    expect(subtitleParts(view({ songs: songs(12, 0), read_at: null, subtitle: ['Spotify playlist', 'not read yet'] }), true))
      .toEqual(['Spotify playlist', 'not read yet']);
  });
  it('a song not found says what To-do offers; a waiting one when it comes', () => {
    expect(noFileNote('waiting')).toMatch(/^It downloads at the next sync/);
    expect(noFileNote('not_found', '2026-10-20'))
      .toBe('No source had a usable copy when the sync looked. Qobuz looks again on 20\u00a0Oct. To-do has links to buy it or get it another way.');
    expect(noFileNote('not_found', '2026-10-20', false, true)).toBe(
      'No source had a usable copy when the sync looked. Qobuz looks again on 20\u00a0Oct. You hid it from To-do.');
    expect(noFileNote('not_found', 'next_sync')).toMatch(/Qobuz looks again at the next sync\./);
    expect(noFileNote('not_found')).not.toMatch(/Qobuz/);
    // a switched-off playlist downloads nothing new: its waiting song says how to get it, not "at the next sync"
    expect(noFileNote('waiting', null, true)).toMatch(/switched off.*Switch it on in Playlists/);
    expect(noFileNote('not_found', null, true)).toMatch(/^No source/);
    expect(waitWords(false)).toEqual({ word: 'Waiting', tip: 'Downloads at the next sync' });
    expect(waitWords(true)).toEqual({ word: 'Switched off', tip: 'Switched off: its files stay, nothing new downloads' });
  });
});

describe('the empty states, worded by the view (I7; the engine says no_match even without search)', () => {
  const lr = (id: string): LibraryRow => here(row(id));
  const lib = (over: object) => ({ view: 'playlist', title: 'Hard_Bounce', empty: 'no_match', read_at: '2026-10-01', rows: [],
    also: null, ...over }) as never;
  it('an empty playlist, an empty folder, Not in a playlist with nothing', () => {
    expect(pageEmpty(lib({}), '', 'all').page).toMatchObject({ kind: 'empty', title: 'This playlist is empty.' });
    expect(pageEmpty(lib({ view: 'folder' }), '', 'all').page).toMatchObject({ kind: 'empty', title: 'No music in this folder.' });
    expect(pageEmpty(lib({ view: 'unlisted' }), '', 'all').page?.title).toBe('Every track is in a playlist.');
  });
  it('a playlist never read: not in the last read, which the header\'s "read 2 min ago" may name beside it', () => {
    expect(pageEmpty(lib({ read_at: null }), '', 'all').page).toEqual({ kind: 'never_read',
      title: "This playlist wasn't in the last read.",
      body: "It was added since, or it couldn't be opened. Read your playlists to see its songs." });
    expect(pageEmpty(lib({ read_at: null }), 'neon', 'all').page?.kind).toBe('never_read');
    // a filter changes nothing either: there are no songs to filter
    expect(pageEmpty(lib({ read_at: null }), '', 'weak').page?.kind).toBe('never_read');
    expect(pageEmpty(lib({ read_at: null, also: [lr('left')] }), '', 'weak').line).toBe("This playlist wasn't in the last read.");
  });
  it('All tracks and Not in a playlist with a search that matches nothing', () => {
    expect(pageEmpty(lib({ view: 'all', title: 'All tracks' }), 'neon', 'all').page)
      .toEqual({ kind: 'search', title: 'Nothing in All tracks matches “neon”.' });
    expect(pageEmpty(lib({ view: 'unlisted', title: 'Not in a playlist' }), 'neon', 'all').page)
      .toEqual({ kind: 'search', title: 'Nothing in Not in a playlist matches “neon”.' });
  });
  it('gone, by the view', () => {
    expect(pageEmpty(lib({ empty: 'gone' }), '', 'all').page?.title).toBe("This playlist isn't in your list any more.");
    expect(pageEmpty(lib({ empty: 'gone', view: 'folder' }), '', 'all').page?.title).toBe("This folder isn't in your library any more.");
  });
  it('a search or a filter that matches nothing; an empty library', () => {
    expect(pageEmpty(lib({}), ' neon ', 'all').page).toEqual({ kind: 'search', title: 'Nothing in Hard_Bounce matches “neon”.' });
    expect(pageEmpty(lib({}), '', 'weak').page).toEqual({ kind: 'filter', title: 'No tracks with this quality here.' });
    expect(pageEmpty(lib({ empty: 'empty_library', view: 'all' }), '', 'all').page?.kind).toBe('library');
  });
  it('rows on the table: nothing to say', () => {
    expect(pageEmpty(lib({ rows: [lr('a')], empty: null }), '', 'all')).toEqual({ page: null, line: null });
  });
  it('the playlist\'s own part empty beside its folder\'s other files: one line in the table, no empty page', () => {
    const also = [lr('left')];
    expect(pageEmpty(lib({ also }), '', 'all')).toEqual({ page: null, line: 'This playlist is empty.' });
    expect(pageEmpty(lib({ also, read_at: null }), '', 'all').line).toBe("This playlist wasn't in the last read.");
    expect(pageEmpty(lib({ also }), 'neon', 'all').line).toBe("None of the playlist's songs match “neon”.");
    expect(pageEmpty(lib({ also }), '', 'weak').line).toBe("None of the playlist's songs have this quality.");
  });
});

describe('the Also section\'s hint', () => {
  it('says the files aren\'t in the playlist only once it was read', () => {
    expect(alsoHint('Hard_Bounce')).toBe("files in Hard_Bounce that aren't in this playlist");
    expect(alsoHint('Hard_Bounce', true)).toBe('files in Hard_Bounce, until the playlist is read');
  });
});

describe('a folder view\'s Subfolder column: only with crates inside', () => {
  const lib = (over: object) => ({ view: 'folder', folder_kind: 'watched', key: '/Users/you/Music/Rekordbox Library', rows: [], ...over }) as never;
  const crate = (path: string, has_crates: boolean) => ({ path, has_crates });
  const side = { watched: [{ path: '/Users/you/Music/Rekordbox Library/', crate_count: 4, too_many: false,
    crates: [crate('/Users/you/Music/Rekordbox Library/Hardtechno', true), crate('/Users/you/Music/Rekordbox Library/Edits', false)] },
  { path: '/Volumes/Example Drive/Albums', crate_count: 312, too_many: true, crates: [] },
  { path: '/Users/you/Music/Plain', crate_count: 0, too_many: false, crates: [] }] } as never;
  it('the sidebar says: a watched folder by its crates, a crate by the crates inside it', () => {
    expect(hasSubfolders(lib({}), side)).toBe(true);
    expect(hasSubfolders(lib({ key: '/Volumes/Example Drive/Albums' }), side)).toBe(true);
    expect(hasSubfolders(lib({ key: '/Users/you/Music/Plain' }), side)).toBe(false);
    expect(hasSubfolders(lib({ folder_kind: 'crate', key: '/Users/you/Music/Rekordbox Library/Hardtechno' }), side)).toBe(true);
    expect(hasSubfolders(lib({ folder_kind: 'crate', key: '/Users/you/Music/Rekordbox Library/Edits' }), side)).toBe(false);
  });
  it('before the sidebar, the rows do; a Library folder and the views never', () => {
    expect(hasSubfolders(lib({ rows: [{ subfolder: '2019' }] }), null)).toBe(true);
    expect(hasSubfolders(lib({ rows: [{ subfolder: '' }] }), null)).toBe(false);
    expect(hasSubfolders(lib({ folder_kind: 'library', rows: [{ subfolder: 'x' }] }), side)).toBe(false);
    expect(hasSubfolders(lib({ view: 'all' }), side)).toBe(false);
  });
  it('a key with a trailing slash is the same folder', () => {
    expect(hasSubfolders(lib({ key: '/Users/you/Music/Plain/' }), side)).toBe(false);
    expect(hasSubfolders(lib({ key: '/Volumes/Example Drive/Albums/' }), side)).toBe(true);
    expect(hasSubfolders(lib({ folder_kind: 'crate', key: '/Users/you/Music/Rekordbox Library/Hardtechno/' }), side)).toBe(true);
  });
  it('the too-many link: a watched folder whose crates the sidebar can\'t hold, matched as a path', () => {
    expect(tooManyFor(lib({ key: '/Volumes/Example Drive/Albums' }), side)?.crate_count).toBe(312);
    expect(tooManyFor(lib({ key: '/Volumes/Example Drive/Albums/' }), side)?.crate_count).toBe(312);
    // NFD spelling of the same name (a drive's file system may hand it so)
    const nfd = { watched: [{ path: '/Volumes/Cafe\u0301/Albums', crate_count: 40, too_many: true, crates: [] }] } as never;
    expect(tooManyFor(lib({ key: '/Volumes/Caf\u00e9/Albums' }), nfd)?.crate_count).toBe(40);
    expect(tooManyFor(lib({}), side)).toBeNull();
    expect(tooManyFor(lib({ folder_kind: 'crate', key: '/Volumes/Example Drive/Albums' }), side)).toBeNull();
    expect(tooManyFor(lib({ view: 'playlist', key: '/Volumes/Example Drive/Albums' }), side)).toBeNull();
    expect(tooManyFor(lib({ key: '/Volumes/Example Drive/Albums' }), null)).toBeNull();
    expect(tooManyFor(null, side)).toBeNull();
  });
});

describe('the held track (the one just acted on in the details)', () => {
  const lr = (id: string, path: string | null = `Library/X/${id}.aiff`) => ({ ...row(id, { path }) }) as LibraryRow;
  const hold = { id: 't2', keep: null, folder: 'X', q: '', filter: 'upgrade_ready' as const };

  it('holds only in the view, search and filter it was made in', () => {
    expect(holdApplies(hold, 'X', '', 'upgrade_ready')).toBe(true);
    expect(holdApplies(hold, 'Y', '', 'upgrade_ready')).toBe(false);
    expect(holdApplies(hold, 'X', 'a', 'upgrade_ready')).toBe(false);
    expect(holdApplies(hold, 'X', '', 'all')).toBe(false);
    expect(holdApplies(null, 'X', '', 'upgrade_ready')).toBe(false);
  });
  it('finds the track itself, else the one with a kept file (a duplicate\'s Keep)', () => {
    const rows = [lr('t1'), lr('t9', '/Volumes/M/kept.aiff')];
    expect(heldRow(rows, { id: 't1', keep: null })?.track_id).toBe('t1');
    expect(heldRow(rows, { id: 'local:5', keep: ['/Volumes/M/kept.aiff'] })?.track_id).toBe('t9');
    expect(heldRow(rows, { id: 'local:5', keep: null })).toBeNull();
  });
  it('puts the held row back where it stood, or leaves an answer that lists it alone', () => {
    const before = { rows: [lr('t1'), lr('t2'), lr('t3')], also: null };
    const after = { rows: [lr('t1'), lr('t3')], also: null };
    expect(withHeld(after, lr('t2'), before, 't2').rows.map((r) => r.track_id)).toEqual(['t1', 't2', 't3']);
    expect(withHeld(before, lr('t2'), before, 't2')).toBe(before);
    expect(withHeld(after, lr('t9'), null, 't2').rows.map((r) => r.track_id)).toEqual(['t1', 't3', 't9']);
    const inAlso = { rows: [lr('t1')], also: [lr('a1'), lr('t2')] };
    expect(withHeld({ rows: [lr('t1')], also: [lr('a1')] }, lr('t2'), inAlso, 't2').also?.map((r) => r.track_id))
      .toEqual(['a1', 't2']);
  });
});

describe('rowMenu (the row context menu)', () => {
  const link = { url: 'https://open.qobuz.com/track/1', label: 'Open in Qobuz', service: 'qobuz' as const };
  it('has "Open in {Service}" from the row on its first render, between Finder and to-do, in the old order', () => {
    expect(rowMenu({ todo: true, finder: true, link }).map((i) => i.label))
      .toEqual(['Show details', 'Show in Finder', 'Open in Qobuz', 'Open in to-do']);
    expect(rowMenu({ todo: false, finder: false, link }).map((i) => i.label)).toEqual(['Show details', 'Open in Qobuz']);
  });
  it('leaves the item out from the start when the row has no link', () => {
    expect(rowMenu({ todo: true, finder: true, link: null }).map((i) => i.label))
      .toEqual(['Show details', 'Show in Finder', 'Open in to-do']);
  });
  it('the removal is the last item, with the engine\'s label and action and a separator above it; null adds nothing', () => {
    const m = { todo: true, finder: true, link };
    for (const removal of [{ action: 'dont_want', label: 'WORDS A' }, { action: 'trash', label: 'WORDS B' }, { action: 'never', label: 'WORDS C' }] as const) {
      const items = rowMenu({ ...m, removal });
      expect(items.map((i) => i.label)).toEqual(['Show details', 'Show in Finder', 'Open in Qobuz', 'Open in to-do', removal.label]);
      expect(items.at(-1)).toMatchObject({ kind: 'removal', action: removal.action, label: removal.label, separator: true });
      expect(items.slice(0, -1).some((i) => i.separator || i.action)).toBe(false);
    }
    expect(rowMenu({ ...m, removal: null })).toEqual(rowMenu(m));
    expect(rowMenu({ todo: false, finder: false, link: null, removal: { action: 'trash', label: 'T' } }).map((i) => i.label))
      .toEqual(['Show details', 'T']);
  });
  it('the menu acts on the selection when the clicked row is in it, else on the row alone', () => {
    const sel = { keys: ['a', 'b', 'c'], anchor: 'c' };
    const order = ['a', 'b', 'c', 'z'];
    expect(menuKeys(sel, 'b', order)).toEqual(['a', 'b', 'c']);
    expect(menuKeys(sel, 'z', order)).toEqual(['z']);
    expect(menuKeys({ keys: [], anchor: null }, 'z', order)).toEqual(['z']);
    expect(menuKeys({ keys: ['z'], anchor: 'z' }, 'z', order)).toEqual(['z']);
  });
  it('a selection reaches the menu in the table\'s order, not the order it was picked in; a row the table no longer shows is left out', () => {
    const order = ['t1', 't2', 't3'];
    expect(menuKeys({ keys: ['t3', 't1'], anchor: 't1' }, 't1', order)).toEqual(['t1', 't3']);
    expect(menuKeys({ keys: ['t3', 'gone', 't1'], anchor: 't1' }, 't3', order)).toEqual(['t1', 't3']);
  });
  it('is fixed by the row: the same input always gives the same items, nothing is asked later', () => {
    const m = { todo: false, finder: true, link };
    expect(rowMenu(m)).toEqual(rowMenu({ ...m }));
    expect(rowMenu(m).find((i) => i.kind === 'open')?.test).toBe('menu-open-in');
  });
});

// ---------- multi-select on the table, the inspector's subject, the header's AIFF button (issue 33 stage D) ----------
describe('the table\'s multi-select (one scope: the rows with a file, `also` rows included)', () => {
  const r = (id: string, file_state: LibraryRow['file_state'] = 'here') => ({ track_id: id, file_state } as LibraryRow);
  // a playlist: three songs with a file, one without, then two files of its folder (`also`), one of them away
  const walk = [r('a'), r('b'), r('c'), r('n', 'no_file'), r('x'), r('y', 'offline')];
  const order = walk.map((x) => x.track_id);
  const scopeOf = tableScope(walk);
  const mod = (sel: Selection, id: string, mods: { meta?: boolean; shift?: boolean }) => click(sel, id, mods, order, scopeOf);

  it('rows with a file are in the one scope (also rows and away rows too); a song without a file is in none', () => {
    expect(['a', 'x', 'y'].map(scopeOf)).toEqual([FILES_SCOPE, FILES_SCOPE, FILES_SCOPE]);
    expect(scopeOf('n')).toBeNull();
    expect(scopeOf('gone')).toBeNull();
  });
  it('a plain click selects one; ⌘-click adds and takes out; the last one picked is the anchor', () => {
    let sel = mod(NONE, 'a', {});
    sel = mod(sel, 'c', { meta: true });
    expect([sel.keys, sel.anchor]).toEqual([['a', 'c'], 'c']);
    sel = mod(sel, 'x', { meta: true });
    expect([sel.keys, sel.anchor]).toEqual([['a', 'c', 'x'], 'x']);
    sel = mod(sel, 'x', { meta: true });
    expect([sel.keys, sel.anchor]).toEqual([['a', 'c'], 'c']);
  });
  it('⇧-click ranges from the anchor in the table\'s order and leaves the song without a file out', () => {
    const sel = mod(single('b'), 'x', { shift: true });
    expect(sel.keys).toEqual(['b', 'c', 'x']);   // n (no file) is skipped
    expect(sel.anchor).toBe('b');
    expect(mod(single('x'), 'a', { shift: true }).keys).toEqual(['a', 'b', 'c', 'x']);
  });
  it('a song without a file is always selected alone, and ⌘-click on it starts over', () => {
    expect(mod(single('a'), 'n', { meta: true })).toEqual(single('n'));
    expect(mod(single('n'), 'a', { meta: true })).toEqual(single('a'));
    expect(mod(single('n'), 'b', { shift: true })).toEqual(single('b'));
  });
  it('⌘A selects the rows on screen with a file; from nothing it starts at the first of them', () => {
    expect(selectAllRows(single('b'), order, scopeOf).keys).toEqual(['a', 'b', 'c', 'x', 'y']);
    expect(selectAllRows(single('b'), order, scopeOf).anchor).toBe('b');
    expect(selectAllRows(NONE, order, scopeOf).keys).toEqual(['a', 'b', 'c', 'x', 'y']);
    // a filter or search shows fewer rows: only they are the order
    const some = ['b', 'x'];
    expect(selectAllRows(single('b'), some, scopeOf).keys).toEqual(['b', 'x']);
    // only a song without a file selected: nothing more to take
    const alone = single('n');
    expect(selectAllRows(alone, order, scopeOf)).toBe(alone);
    expect(selectAllRows(NONE, ['n'], scopeOf)).toBe(NONE);
  });
  it('Esc goes back to the anchor alone; ↑ ↓ move one row from the anchor and end the multi-selection', () => {
    const sel = mod(mod(single('a'), 'c', { meta: true }), 'x', { meta: true });
    expect(escape(sel)).toEqual(single('x'));
    expect(move(sel, order, -1)).toEqual(single('n'));   // the table walks every row, also one without a file
    expect(move(sel, order, 1)).toEqual(single('y'));
  });
});

describe('the selection after the table\'s answer changed (a done file, a filter)', () => {
  const sel: Selection = { keys: ['a', 'b', 'd'], anchor: 'b' };
  it('the same rows (a done file only changed its format and name): the very same selection', () => {
    expect(keepTableSelection(sel, ['a', 'b', 'c', 'd'], ['a', 'b', 'c', 'd'])).toBe(sel);
  });
  it('rows that left drop out; the anchor going goes to the nearest one left', () => {
    expect(keepTableSelection(sel, ['a', 'b', 'c', 'd'], ['a', 'b', 'c'])).toEqual({ keys: ['a', 'b'], anchor: 'b' });
    expect(keepTableSelection(sel, ['a', 'b', 'c', 'd'], ['a', 'c', 'd'])).toEqual({ keys: ['a', 'd'], anchor: 'd' });
  });
  it('none left: nothing selected', () => {
    expect(keepTableSelection(sel, ['a', 'b', 'd'], ['z'])).toEqual(NONE);
  });
  it('a single selection is never touched: its track may be off the table on purpose', () => {
    const one = single('q');
    expect(keepTableSelection(one, ['q'], ['a'])).toBe(one);
  });
});

describe('the inspector\'s subject', () => {
  it('one row: its details; two or more: the batch panel for them; nothing: nothing', () => {
    expect(inspectorSubject(single('a'), false)).toEqual({ kind: 'track', id: 'a' });
    expect(inspectorSubject({ keys: ['a', 'b'], anchor: 'b' }, false)).toEqual({ kind: 'tracks', ids: ['a', 'b'] });
    expect(inspectorSubject(NONE, false)).toBeNull();
  });
  it('the view\'s plan comes before any selection, and it is a batch subject; a pick closes it (the page clears the flag)', () => {
    expect(inspectorSubject(NONE, true)).toEqual({ kind: 'view' });
    expect(inspectorSubject({ keys: ['a', 'b'], anchor: 'b' }, true)).toEqual({ kind: 'view' });
    expect(isBatchSubject({ kind: 'view' })).toBe(true);
    expect(isBatchSubject({ kind: 'tracks', ids: ['a', 'b'] })).toBe(true);
    expect(isBatchSubject({ kind: 'track', id: 'a' })).toBe(false);
    expect(isBatchSubject(null)).toBe(false);
  });
});

describe('the header\'s AIFF button (three states)', () => {
  const stopped = { batch_id: 3, left: 7 };
  it('"Make AIFF…" with its tip; "Resume · k left" while a library batch is stopped', () => {
    expect(aiffHeader(null, false)).toEqual({ kind: 'make', label: MAKE_AIFF, tip: 'Make all lossless files AIFF', batch_id: null });
    expect(aiffHeader(stopped, false)).toMatchObject({ kind: 'resume', label: 'Resume · 7 left', batch_id: 3 });
  });
  it('while the flow runs it keeps the label it had when it started', () => {
    expect(aiffHeader(null, true, MAKE_AIFF).label).toBe('Make AIFF…');
    // a Resume that started: the stopped batch is running now, the answer still (or no longer) says it was stopped
    expect(aiffHeader(stopped, true, 'Resume · 7 left').label).toBe('Resume · 7 left');
    expect(aiffHeader(null, true, 'Resume · 7 left').label).toBe('Resume · 7 left');
    // a run found in a reloaded window has no frozen label: the idle one
    expect(aiffHeader(null, true).label).toBe('Make AIFF…');
  });
});

describe('a missing file\'s details (issue 43)', () => {
  it('"Open in To-do" goes to the Missing files group with the song picked; the note is the engine\'s line and hint', () => {
    expect(missingTodoHref('t7')).toBe('/todo?filter=missing_file&track=t7');
    expect(missingTodoHref('a b/c')).toBe('/todo?filter=missing_file&track=a%20b%2Fc');
    expect(missingNote({ missing: { line: 'Missing since 12 Nov. It was in Techno 2019.', hint: 'Put the file back.', hint_library: 'Open it in To-do.' } as any }, 'library'))
      .toEqual({ title: 'Missing since 12 Nov. It was in Techno 2019.', text: 'Open it in To-do.' });
    expect(missingNote({ missing: null })).toBeNull();
  });
});

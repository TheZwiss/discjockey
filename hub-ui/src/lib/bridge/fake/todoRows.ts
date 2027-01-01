// Fake mode only: a To-do item's row words, marks and place in its group as discjockey says them (views.todo_row,
// todo_row_state, away_mark, _item_order; words.song_name, row_sub, batch_tip_text and row_dim_text).
import type { Todo, TodoFilter, TodoGroupKey, TodoItem } from '../types';
import { artistTitle } from '../../format';
import { FILE_STATE_WORDS, LIBRARY_NO_TRACKS } from './data';
import { aiffBlockedText } from './actions';
import { fold } from './names';

/** words.MIXED: the badge of a batch whose tracks differ in quality */
const MIXED = 'MIXED';

/** The four fields `todoRow` adds. */
type RowFields = 'item_key' | 'name' | 'sub' | 'badge';
/** The three fields `todoRowState` adds. */
type StateFields = 'away' | 'dim' | 'dim_text';
/** A To-do item before its row words and marks. */
export type RowSource = Omit<TodoItem, RowFields | StateFields>;

/** models.named: "Artist – Title", a part that is empty left out; `fallback` for a song with neither. */
export function named(e: { artist?: string | null; title?: string | null } | undefined, fallback: string): string {
  return artistTitle(e?.artist, e?.title) || fallback;
}
/** words.song_name: `named`, with "?" */
export const songName = (e: { artist?: string | null; title?: string | null } | undefined): string => named(e, '?');

/** words.row_sub: "folder · detail", a part that is empty left out. */
function rowSubText(folder: string, detail: string): string {
  return [folder, detail].filter(Boolean).join(' · ');
}

/** words.batch_tip_text: a batch's tracks by name, a line each. */
export function batchTipText(tracks: { artist?: string | null; title?: string | null }[]): string {
  return tracks.map(songName).join('\n');
}

function itemKey(i: RowSource): string {
  const p = i.pair;
  if (i.group === 'same_song' && p && 'own_key' in p) return `same_song/${p.song_key}/${p.own_key}`;
  if (i.group === 'duplicate' && p && 'group_id' in p) return `duplicate/${p.group_id}`;
  return `${i.group}/${i.track_id}`;
}

/** A question shows the quality of the user's file it asks about (the playlist song has none); a batch its tracks'
 *  when they share one, else MIXED; every other item its track's. Muted while the file's sound isn't checked. */
function rowBadge(i: RowSource): TodoItem['badge'] {
  if (i.batch) {
    const shared = new Set(i.batch.tracks.map((t) => `${t.badge.tone}|${t.badge.text}`));
    return shared.size === 1 ? { ...i.batch.tracks[0].badge } : { tone: 'muted', text: MIXED };
  }
  const seen = i.group === 'same_song' && i.pair && 'file' in i.pair ? i.pair.file : i;
  return { tone: seen.sound_checked ? seen.quality : 'muted', text: seen.quality_label };
}

/** views.todo_row: an item's key, name, second line and badge. A batch is named by what it did, so its `name` and
 *  `sub` are given (`batchWords`). */
export function todoRow(item: RowSource, words?: { name: string; sub: string }): Pick<TodoItem, RowFields> {
  return { item_key: itemKey(item), name: words?.name ?? songName(item), sub: words?.sub ?? rowSubText(item.folder, item.detail),
    badge: rowBadge(item) };
}

/** words.AWAY_TAG: the short words of an away mark. */
const AWAY_TAG = { offline: 'Offline', folder_missing: 'Folder not found', file_missing: 'Missing' } as const;

/** views.away_mark: the mark of a row whose file isn't there; null for a file that is there and a song without one. */
export function awayMark(file_state: TodoItem['file_state']): TodoItem['away'] {
  return file_state === 'here' || file_state === 'no_file' ? null
    : { text: AWAY_TAG[file_state], tip_text: FILE_STATE_WORDS[file_state] };
}

const ROW_DIM_TEXT = 'Not in any playlist any more';   // words.ROW_DIM_TEXT
const AIFF_NO_NAME = "This song has no artist or title yet, so Discjockey can't give its file a clean name."; // words.AIFF_NO_NAME

/** views._own_row: the user's own, never dimmed for being in no playlist: a song of theirs (`local:`; the fake's
 *  generated own songs are `own:`), also after a download replaced its file, or a file of theirs that is the file of a
 *  playlist song (`own`). */
export const ownRow = (r: { own?: boolean; track_id?: string }): boolean => !!r.own || /^(local|own):/.test(r.track_id ?? '');

/** words.row_dim_text: why a row whose file is here is dimmed: its song is in no playlist any more, or only in
 *  switched-off ones (`playlists`: how many hold it). */
export function rowDimText(off: boolean, here: boolean, playlists: number): string | null {
  if (!off || !here) return null;
  if (!playlists) return ROW_DIM_TEXT;
  return playlists === 1 ? 'Its playlist is switched off' : 'Its playlists are switched off';
}

/** views.DIMMED_OFF_GROUPS: the groups whose rows dim for a song no playlist holds any more. */
const DIMMED_OFF_GROUPS: TodoGroupKey[] = ['upgrade_ready', 'not_found', 'weak', 'good_lossy', 'fake', 'other'];

/** views.todo_row_state: what a row shows of its file and playlists. A batch shows none of it. */
export function todoRowState(i: RowSource, rb_state: string, running: boolean): Pick<TodoItem, StateFields> {
  if (i.batch) return { away: null, dim: false, dim_text: null };
  // in Missing files the group's head says that the file is missing
  const away = i.group === 'missing_file' && i.file_state === 'file_missing' ? null : awayMark(i.file_state);
  const off = DIMMED_OFF_GROUPS.includes(i.group) && !i.in_playlists && !ownRow(i);
  const waits = i.group === 'cdj' && !!i.aiff;
  // a missing name has no AIFF card and no tag to say it, so the row does
  const waitText = () => aiffBlockedText(i.aiff!, 'convert', rb_state, running)
    ?? (!away && i.aiff === 'no_name' ? AIFF_NO_NAME : null);
  return { away, dim: off || !!away || waits, dim_text: waits ? waitText() : rowDimText(off, !away, 0) };
}

/** What a row's place in its group is read from. */
type Ordered = Pick<RowSource, 'folder' | 'artist' | 'title' | 'batch'>;

/** views._item_order, the order of every group's rows: a batch first, then by folder, artist and title, each folded
 *  (`names.fold`) and compared as it is then written, never by a language's rules (`localeCompare`). */
export function itemOrder(a: Ordered, b: Ordered): number {
  if (!a.batch !== !b.batch) return a.batch ? -1 : 1;
  for (const part of ['folder', 'artist', 'title'] as const) {
    const x = fold(a[part]), y = fold(b[part]);
    if (x !== y) return x < y ? -1 : 1;
  }
  return 0;
}

/** views.group_all_ids: the songs a group's "all" button selects: not hidden, in `cdj` also with no reason to wait. */
export function groupAllIds(group: TodoGroupKey, items: TodoItem[]): string[] {
  return items.filter((i) => !i.hidden && (group !== 'cdj' || i.aiff === null)).map((i) => i.track_id);
}

/** rekordbox's cached state, as the marks ask for it; a CDJ file's alone does. */
type Rekordbox = { state: string; running: boolean };

/** The item with its row words and marks (views._with_row). */
export function withRow<T extends RowSource>(item: T, words?: { name: string; sub: string },
  rekordbox: Rekordbox = { state: 'ready', running: false }): T & Pick<TodoItem, RowFields | StateFields> {
  return { ...item, ...todoRow(item, words), ...todoRowState(item, rekordbox.state, rekordbox.running) };
}

/** words.TODO_GROUP_EMPTY: what a listing of one group with nothing in it says. */
const TODO_GROUP_EMPTY: Record<string, string> = { rekordbox_check: 'No checks are open in rekordbox.',
  missing_file: 'No files are missing.', same_song: 'No questions are waiting.', duplicate: 'No duplicates to look at.',
  upgrade_ready: 'No upgrades are ready.', cdj: 'No files that CDJs play badly.', not_found: 'No songs are without a version.',
  weak: 'No weak tracks.', good_lossy: 'No good lossy tracks.', fake: 'No fake lossless tracks.',
  other: 'Nothing else is in the way.' };

/** views.todo_empty: why a To-do list holds nothing and its words, both null when a group is listed. */
export function todoEmpty(listed: boolean, counted: number, hidden: number, hasFile: boolean, filt: readonly TodoFilter[] | null,
  hiddenIn: Record<string, number>): Pick<Todo, 'empty' | 'empty_text'> {
  if (listed) return { empty: null, empty_text: null };
  const words = { empty_library: LIBRARY_NO_TRACKS, all_lossless: 'Everything is lossless.',  // words.TODO_EMPTY
    all_hidden: 'Only hidden tracks are left.', nothing_here: 'Nothing here.' };
  const empty = counted ? 'nothing_here' : hidden ? 'all_hidden' : hasFile ? 'all_lossless' : 'empty_library';
  const group = filt?.length === 1 ? filt[0] : null;
  if (group === null || !(group in TODO_GROUP_EMPTY)) return { empty, empty_text: words[empty] };
  return { empty, empty_text: hiddenIn[group] ? words.all_hidden : TODO_GROUP_EMPTY[group] };
}

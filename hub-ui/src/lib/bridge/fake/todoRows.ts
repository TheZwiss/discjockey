// Fake mode only: a To-do item's row words as discjockey says them (views.todo_row; words.song_name, row_sub and
// batch_tip_text): the window's own functions, moved here.
import type { TodoItem } from '../types';
import { artistTitle } from '../../format';

/** words.MIXED: the badge of a batch whose tracks differ in quality */
export const MIXED = 'MIXED';

/** The four fields `todoRow` adds. */
type RowFields = 'item_key' | 'name' | 'sub' | 'badge';
/** A To-do item before its row words. */
export type RowSource = Omit<TodoItem, RowFields>;

/** words.song_name: "Artist – Title", a part that is empty left out; "?" for a song with neither. */
export function songName(e: { artist?: string | null; title?: string | null } | undefined): string {
  return artistTitle(e?.artist, e?.title) || '?';
}

/** words.row_sub: "folder · detail", a part that is empty left out. */
export function rowSubText(folder: string, detail: string): string {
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
 *  when they share one, else MIXED; every other item its track's. */
function rowBadge(i: RowSource): TodoItem['badge'] {
  if (i.batch) {
    const shared = new Set(i.batch.tracks.map((t) => `${t.badge.tone}|${t.badge.text}`));
    return shared.size === 1 ? { ...i.batch.tracks[0].badge } : { tone: 'muted', text: MIXED };
  }
  const seen = i.group === 'same_song' && i.pair && 'file' in i.pair ? i.pair.file : i;
  return { tone: seen.quality, text: seen.quality_label };
}

/** views.todo_row: an item's key, name, second line and badge. A batch is named by what it did, so its `name` and
 *  `sub` are given (`batchWords`). */
export function todoRow(item: RowSource, words?: { name: string; sub: string }): Pick<TodoItem, RowFields> {
  return { item_key: itemKey(item), name: words?.name ?? songName(item), sub: words?.sub ?? rowSubText(item.folder, item.detail),
    badge: rowBadge(item) };
}

/** The item with its row words. */
export function withRow<T extends RowSource>(item: T, words?: { name: string; sub: string }): T & Pick<TodoItem, RowFields> {
  return { ...item, ...todoRow(item, words) };
}

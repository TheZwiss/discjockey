// Editing model of the Playlists page (plan Task 69, pure). The page keeps `loaded` (what playlists() returned)
// and `draft` (the rows as the user edits them). Nothing here talks to the backend.
import type {
  AddedPlaylist, ByQuality, ChangePreview, Confirm, Fail, PlaylistInfo, PlaylistLine, PlaylistRow, PlaylistService,
  Playlists, SettingKey, Tone,
} from '$lib/bridge/types';
import { plural } from '$lib/format';

export type Loaded = { version: string; rows: PlaylistRow[] };
/** A line of the unsaved list: the row as the engine sent it (or the playlist it found, for a new one) with the
 *  draft's own `key` and flag, and the `folder`, `enabled` and place in the list the person has edited. Its words
 *  (`info_text`, `lossless_text`, `remove_confirm`) are the engine's as sent: a new row has no question before it
 *  leaves (`remove_confirm` null) and nothing downloaded yet (`lossless_text` null); its Setup line is its row line. */
export type DraftRow = {
  key: string; isNew: boolean; folder: string; link: string; enabled: boolean;
  playlist_id: string | null; service: PlaylistService; service_name: string; info: PlaylistInfo | null;
  tracks: number | null; quality: ByQuality; needs_setting: SettingKey | null;
  info_text: string; info_tone: Tone; setup_text: string; setup_tone: Tone; lossless_text: string | null;
  remove_confirm: Confirm | null;
};

const NO_QUALITY: ByQuality = { lossless: 0, good_lossy: 0, weak: 0, fake: 0, missing: 0 };

export function loadedFrom(p: Pick<Playlists, 'version' | 'rows'>): Loaded {
  return { version: p.version, rows: p.rows };
}

/** Draft rows from the loaded rows. Keys stay stable for the same row of the same file. */
export function draftFrom(loaded: Loaded): DraftRow[] {
  return loaded.rows.map((r) => ({ ...r, key: `r${r.place}:${r.link}`, isNew: false }));
}

/** The lines for preview_playlist_change / save_playlists, top (highest priority) first. */
export function lines(draft: Pick<DraftRow, 'folder' | 'link' | 'enabled'>[]): PlaylistLine[] {
  return draft.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
}

/** True when order, folder names, on/off or links differ from the loaded file. */
export function isDirty(draft: DraftRow[], loaded: Loaded | null): boolean {
  if (!loaded) return false;
  const a = lines(draft);
  const b = loaded.rows;
  if (a.length !== b.length) return true;
  return a.some((l, i) => l.folder !== b[i].folder || l.link !== b[i].link || l.enabled !== b[i].enabled);
}

/** Back to the loaded file. */
export function undo(loaded: Loaded): DraftRow[] {
  return draftFrom(loaded);
}

/** Moves the row at `from` to index `to` (indexes of the list before the move). */
export function reorder(draft: DraftRow[], from: number, to: number): DraftRow[] {
  if (from < 0 || from >= draft.length) return draft;
  const t = Math.max(0, Math.min(draft.length - 1, to));
  if (t === from) return draft;
  const out = [...draft];
  const [row] = out.splice(from, 1);
  out.splice(t, 0, row);
  return out;
}

/** ⌥↑ / ⌥↓: one step up (-1) or down (+1). */
export function moveBy(draft: DraftRow[], key: string, delta: number): DraftRow[] {
  const i = draft.findIndex((r) => r.key === key);
  return i < 0 ? draft : reorder(draft, i, i + delta);
}

/**
 * Pointer drag: where the dragged row lands. `mids` are the vertical centres of all rows as laid out when the
 * drag started, `from` is the dragged row, `y` the dragged row's current centre.
 */
export function dropIndex(mids: number[], from: number, y: number): number {
  let to = 0;
  mids.forEach((m, i) => { if (i !== from && m < y) to++; });
  return to;
}

/** Visual shift of row `i` while row `from` is dragged to `to` (in rows: -1, 0 or +1). */
export function shiftFor(i: number, from: number, to: number): number {
  if (i === from) return 0;
  if (from < to && i > from && i <= to) return -1;
  if (from > to && i >= to && i < from) return 1;
  return 0;
}

/** The row's folder name, as the engine wrote it in its answer to the rename (`preview_playlist_change`). */
export function rename(draft: DraftRow[], key: string, folder: string): DraftRow[] {
  return draft.map((r) => (r.key === key ? { ...r, folder } : r));
}

export function toggle(draft: DraftRow[], key: string): DraftRow[] {
  return draft.map((r) => (r.key === key ? { ...r, enabled: !r.enabled } : r));
}

export function remove(draft: DraftRow[], key: string): DraftRow[] {
  return draft.filter((r) => r.key !== key);
}

let added = 0;
/** "Add to the list": appends at the bottom (lowest priority) the line the engine wrote for the add (its answer to
 *  `preview_playlist_change`, which names the folder and the link as they are saved). */
export function addRow(draft: DraftRow[], a: AddedPlaylist, line: PlaylistLine): DraftRow[] {
  added++;
  return [...draft, { ...a, key: `new${added}:${line.link}`, folder: line.folder, link: line.link, enabled: true,
    isNew: true, quality: { ...NO_QUALITY }, needs_setting: null, lossless_text: null, remove_confirm: null, setup_text: a.info_text, setup_tone: a.info_tone }];
}

/** Priority numbers: rows that are read 1…n from the top, rows that read as off (switched off, or waiting for a
 *  Settings choice, `readsOff`) "–". */
export function priorities(draft: DraftRow[]): string[] {
  let n = 0;
  return draft.map((r) => (readsOff(r) ? '–' : String(++n)));
}

/** The row reads like a switched-off one: switched off, or listed while the Settings choice it needs is off (the
 *  sync leaves it out without a problem; its files stay). */
export function readsOff(r: Pick<DraftRow, 'enabled' | 'needs_setting'>): boolean {
  return !r.enabled || !!r.needs_setting;
}

/** The list head's summary (sources round problem 10: the count left the page header and joins the list's own
 *  counts): "7 on · 1 off · 70 tracks". The tracks are those of the playlists that are read; a row that reads as off
 *  (`readsOff`: switched off, or Liked music while its Settings choice is off) counts as off; "off" only when one is. */
export function listSummary(draft: DraftRow[]): string {
  const on = draft.filter((r) => !readsOff(r)).length;
  const off = draft.length - on;
  const n = draft.reduce((a, r) => a + (readsOff(r) ? 0 : r.tracks ?? 0), 0);
  return [`${on} on`, off ? `${off} off` : '', plural(n, 'track')].filter(Boolean).join(' · ');
}

// ---- Right panel "What this change does" (part B) ----

export type PreviewAnswer = ({ ok: true } & ChangePreview) | Fail;
/** What the panel knows about the preview: the last answer that counted, and whether a newer one is on its way. */
export type PreviewState = { loading: boolean; answer: PreviewAnswer | null };
export type Overlap = Playlists['overlaps'][number];
export type PanelView = 'overlaps' | 'loading' | 'moves' | 'reroute' | 'add' | 'rename' | 'switch_off' | 'unknown' | 'none'
  | 'problem' | 'sync_running' | 'failed';
export type Panel = {
  view: PanelView;
  dim: boolean;             // a newer preview is on its way: keep this one, dimmed
  saveAllowed: boolean;     // false only while the preview names a problem
  preview: ChangePreview | null;
  fail: Fail | null;        // view 'failed' (offline, ...)
  overlaps: Overlap[];
};

/** Nothing unsaved: the panel's Segmented, the tracks in several playlists or the move log. */
export type PanelTab = 'overlaps' | 'moves';

export const PREVIEW_AFTER_SYNC = 'The preview is available when the sync is finished.';
/** How long the list rests before the engine is asked what it does (the change panel's preview, a folder name's check). */
export const PREVIEW_DEBOUNCE_MS = 300;
export const NO_PREVIEW: PreviewState = { loading: false, answer: null };

export function panelFor(dirty: boolean, preview: PreviewState, overlaps: Overlap[]): Panel {
  const base: Panel = { view: 'overlaps', dim: false, saveAllowed: true, preview: null, fail: null, overlaps };
  if (!dirty) return base;
  const a = preview.answer;
  if (!a) return { ...base, view: 'loading' };
  const dim = preview.loading;
  if (!a.ok) return { ...base, dim, view: a.kind === 'sync_running' ? 'sync_running' : 'failed', fail: a };
  const { ok: _ok, ...p } = a;
  return { ...base, dim, preview: p, view: p.problem ? 'problem' : p.kind, saveAllowed: !p.problem };
}

/** Request ids: only the answer to the newest request counts. `next()` when a request is planned, `cancel()` when
 *  no answer is wanted any more (draft clean again, sync started). */
export function previewRequests() {
  let latest = 0;
  return {
    next: (): number => ++latest,
    cancel: (): void => { latest++; },
    isLatest: (id: number): boolean => id === latest,
  };
}

/** What the unsaved change does to each folder (`delta` of the folders the engine says to `shown`), for the main list. */
export function folderChanges(p: ChangePreview | null): Map<string, number> {
  return new Map((p ? p.folders.filter((f) => f.shown) : []).map((f) => [f.folder, f.delta]));
}

/** Under a playlist's name while a change is unsaved: "gets 27 more" / "gives 20 away". */
export function changeText(delta: number): string {
  return delta > 0 ? `gets ${delta} more` : `gives ${-delta} away`;
}

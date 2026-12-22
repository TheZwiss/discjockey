// Tidy-up model of the Playlists page (plan library stage 2, task 6.1; pure). One list of files, three groups (the
// files that move by default, "You put these here", "Can't move"), the ticks per file, the confirm
// label and what goes to the bridge. Used by the Tidy up files preview and by the save question, where a folder renamed
// on disk replaces its files' rows. The engine sends the groups, the places, the count lines, the details and the
// results (`TidyRow.group`, `from_text`, `TidyPreview.count_text`, `SavePlaylistsResult`, `undo_blocked_text`, ...); what
// is left here is the person's draft (their ticks and switches, carried across a newer answer), the few fixed words of
// the panel and the result step's shape (`MoveResult`: what the panel keeps of an answer).
import type { BatchResult, ProblemKind, RenameOffer, SaveFiles, SavePlaylistsResult, SkippedMove, TidyRow, UndoPreview }
  from '$lib/bridge/types';
import { artistTitle, plural } from '$lib/format';

export type Ticks = ReadonlySet<number>;

// ---- I6 words ----
export const R1 = 'rekordbox may show the moved tracks as missing.';
export const R2 = 'Its Relocate finds them again by file name: Discjockey never renames them.';
export const U1 = 'You can undo this afterwards.';  // the engine's `TidyPreview.undo_note` word (views.UNDO_NOTE)
export const YOURS_HEADER = 'You put these here';
export const YOURS_CONTROL = 'Put these in playlist order too';
export const CANT_MOVE = "Can't move";
export const CANT_MOVE_BACK = "Can't move back";
export const LEAVE_HINT = 'If you leave them, Tidy up files can move them later.';
export const LEAVE_RENAME = 'Not renamed when you leave the files where they are.';
export const NO_MOVES_YET = 'No files moved yet.';

/** SAVE_HEADLINE: "{n} files would sit in a different folder". The save question's heading counts the rows its list
 *  shows while the person switches renames (`saveFileCount`: the draft's own count), so the sentence stays a window
 *  twin of `words.save_headline`, pinned to it by the shared cases (`parity.window.test.ts`, `playlists.json`).
 *  `ChangePreviewTidy.headline` (the default save's) serves the preview that asks no question. */
export function saveHeadline(n: number): string {
  return `${plural(n, 'file')} would sit in a different folder`;
}

/** The confirm button: "Move 4 files" / "Move 1 file". */
export function confirmLabel(n: number): string {
  return `Move ${plural(n, 'file')}`;
}

/** A folder's parts, to break the shown name after a "/" and never inside a name (Powertrance_2026/ not_lossless). */
export function folderParts(place: string): string[] {
  return place.split('/');
}

/** The result's list head: "2 not moved:". */
export function notMovedText(n: number): string {
  return `${n} not moved:`;
}

// ---- ticks ----

/** The ticks a list starts with: the rows the engine ticks by default (`ticked`; a skipped row never is). */
export function initialTicks(rows: TidyRow[]): Set<number> {
  return new Set(rows.filter((r) => r.ticked).map((r) => r.file_id));
}

/** Ticks or unticks one row; a skipped row can't be ticked. */
export function toggleTick(ticks: Ticks, row: TidyRow): Set<number> {
  const out = new Set(ticks);
  if (row.group === 'skipped') return out;
  if (out.has(row.file_id)) out.delete(row.file_id); else out.add(row.file_id);
  return out;
}

export type GroupState = 'all' | 'some' | 'none';
export function groupState(ticks: Ticks, rows: TidyRow[]): GroupState {
  const n = rows.filter((r) => ticks.has(r.file_id)).length;
  return n === 0 ? 'none' : n === rows.length ? 'all' : 'some';
}

/** The group's control: ticks every row of the group, or unticks them all when they all are. */
export function toggleGroup(ticks: Ticks, rows: TidyRow[]): Set<number> {
  const out = new Set(ticks);
  const all = groupState(ticks, rows) === 'all';
  for (const r of rows) if (r.group !== 'skipped') { if (all) out.delete(r.file_id); else out.add(r.file_id); }
  return out;
}

/** The ticked rows, in list order (main group first, then the user's own): the order the moves happen in. */
export function tickedRows(rows: TidyRow[], ticks: Ticks): TidyRow[] {
  const ticked = rows.filter((r) => ticks.has(r.file_id));
  return [...ticked.filter((r) => r.group === 'main'), ...ticked.filter((r) => r.group === 'yours')];
}

/** What `tidy_up` / `save_playlists` get: `[file_id, from_path]` of each ticked row. */
export function movesOf(rows: TidyRow[], ticks: Ticks): [number, string][] {
  return tickedRows(rows, ticks).map((r) => [r.file_id, r.from_path]);
}

// ---- the save question: folder renames on disk ----

/** A folder renamed on disk, in place of its files' rows. `files` = the files in the folder (the offer's count, the
 *  one count this row, the option's detail, the heading and `C` all come from: the folder moves as a whole, so it
 *  carries more than the rows the preview lists when files sit in it that no playlist places); `name_text` the row's
 *  name as the engine says it ("Old_Sets, the whole folder", `RenameOffer.name_text`). */
export type FolderRow = { from: string; to: string; files: number; name_text: string };

/** The save question's choices: ticks, and which offered renames are on (all on by default). */
export type SaveQuestion = { rows: TidyRow[]; renames: RenameOffer[]; ticks: Ticks; renameOn: ReadonlySet<string> };

export function initialQuestion(rows: TidyRow[], renames: RenameOffer[]): SaveQuestion {
  return { rows, renames, ticks: initialTicks(rows), renameOn: new Set(renames.filter((r) => r.offered).map((r) => r.from)) };
}

/** A newer preview of the same draft: its rows and renames, keeping what the user chose for the files and folders
 *  both previews have (a file new to the list starts as the backend ticks it). */
export function carryOver(old: SaveQuestion | null, rows: TidyRow[], renames: RenameOffer[]): SaveQuestion {
  const next = initialQuestion(rows, renames);
  if (!old) return next;
  const known = new Set(old.rows.map((r) => r.file_id));
  const ticks = new Set([...next.ticks].filter((id) => !known.has(id)));
  for (const r of rows) if (known.has(r.file_id) && old.ticks.has(r.file_id) && r.group !== 'skipped') ticks.add(r.file_id);
  const renameOn = new Set([...next.renameOn].filter((f) => {
    const was = old.renames.find((o) => o.from === f);
    return !was || !was.offered || old.renameOn.has(f);
  }));
  return { ...next, ticks, renameOn };
}

export function toggleRename(q: SaveQuestion, from: string): SaveQuestion {
  const offer = q.renames.find((r) => r.from === from);
  if (!offer?.offered) return q;
  const on = new Set(q.renameOn);
  if (on.has(from)) on.delete(from); else on.add(from);
  return { ...q, renameOn: on };
}

/** The rows shown: a rename that is on hides the files it moves (its folder row stands for them). */
export function visibleRows(q: SaveQuestion): TidyRow[] {
  return q.rows.filter((r) => !(r.by_rename && q.renameOn.has(r.by_rename)));
}

/** The folder rows of the renames that are on. */
export function folderRows(q: SaveQuestion): FolderRow[] {
  return q.renames.filter((r) => r.offered && q.renameOn.has(r.from))
    .map((r) => ({ from: r.from, to: r.to, files: r.files, name_text: r.name_text }));
}

/** The option's detail line as the engine sent it. `leaving`: the user is on "Save, leave files where they are",
 *  which renames nothing, so an offered rename says so instead. */
export function offerDetail(offer: RenameOffer, leaving = false): string {
  if (!offer.offered) return offer.why_not ?? '';
  return leaving ? LEAVE_RENAME : offer.detail;
}

/** The files the save question is about: the shown rows, and each folder renamed on disk with all it carries. */
export function saveFileCount(q: SaveQuestion): number {
  return visibleRows(q).length + folderRows(q).reduce((a, f) => a + f.files, 0);
}

/** How many files "Save and move the files" moves (0: the button is off). */
export function saveMoving(q: SaveQuestion): number {
  return folderRows(q).reduce((a, f) => a + f.files, 0) + tickedRows(visibleRows(q), q.ticks).length;
}

/** `save_playlists`' third argument. Leave: nothing moves, no folder is renamed. Move: the renames that are on, then
 *  the ticked rows still shown. */
export function saveFiles(q: SaveQuestion, choice: 'leave' | 'move'): SaveFiles {
  if (choice === 'leave') return { choice, renames: [], moves: [] };
  return { choice, renames: folderRows(q).map((f) => [f.from, f.to]), moves: movesOf(visibleRows(q), q.ticks) };
}

// ---- progress ----

/** What moves, as the progress list shows it: a folder renamed on disk (with the files it carries) or a file. `label`,
 *  `from` and `to` are the words as shown (the engine's `name_text`, `from_text`, `to_text`). */
export type MoveItem = { key: string; label: string; from: string; to: string; folder: boolean; files: number | null;
  track_id: string | null; cover_url: string | null };

export function itemOfRow(r: TidyRow): MoveItem {
  return { key: `f${r.file_id}`, label: artistTitle(r.artist, r.title), from: r.from_text, to: r.to_text, folder: false,
    files: null, track_id: r.track_id, cover_url: r.cover_url };
}

export function itemOfFolder(f: FolderRow): MoveItem {
  return { key: `d${f.from}`, label: f.name_text, from: f.from, to: f.to, folder: true, files: f.files,
    track_id: null, cover_url: null };
}

/** The save's moves in the order they happen: the folder renames, then the files. */
export function saveItems(q: SaveQuestion): MoveItem[] {
  return [...folderRows(q).map(itemOfFolder), ...tickedRows(visibleRows(q), q.ticks).map(itemOfRow)];
}

/** What an undo run moves, in the order it runs. A row that can't go back isn't here: the batch records it skipped
 *  before anything moves, so the run's progress (`MovesProgress`, moves handled of moves planned) counts only these;
 *  the result lists the skipped ones with their reasons. */
export function undoItems(p: UndoPreview): MoveItem[] {
  return p.rows.filter((r) => !r.skip).map((r, i) => ({ key: `u${i}`, label: r.name_text, from: r.from_text,
    to: r.to_text, folder: r.kind === 'folder', files: r.kind === 'folder' ? r.files : null, track_id: null, cover_url: null }));
}

/** The problem the page tells (a toast) after a move job that ran `quiet`: every failure except a Stop the user
 *  pressed, which explains itself (the result lists what was not moved). Null: nothing to tell. */
export function problemToTell(out: { ok: boolean; kind?: ProblemKind; message?: string }):
  { kind: ProblemKind; message: string } | null {
  if (out.ok || !out.kind || out.kind === 'stopped') return null;
  return { kind: out.kind, message: out.message ?? '' };
}

// ---- the result step ----

/** What the result step keeps of a move job's answer: the number moved, what was not, and where Undo goes: `undoBatch`
 *  (the one batch that moved files), `undoList` (several did: the Recent moves list), neither (`undoBlockedText` says
 *  why Undo is off, as the engine sent it; null when it may run). */
export type MoveResult = { moved: number; skipped: SkippedMove[]; back: boolean; undoBatch: number | null;
  undoList: boolean; undoBlockedText: string | null };

/** A tidy-up's or an undo's result (`back`: the files went back). */
export function resultOfBatch(r: BatchResult, back: boolean): MoveResult {
  return { moved: r.moved, skipped: r.skipped, back, undoBatch: r.batch_id, undoList: false,
    undoBlockedText: r.undo_blocked_text };
}

/** A save's outcome: its result when it moved files or ended well; null when it failed before it moved anything
 *  (changed elsewhere, refused, ...): the page says that, the panel closes. */
export function resultOfSave(out: { ok: boolean; result?: SavePlaylistsResult | null }): MoveResult | null {
  const saved = out.result;
  if (!saved || !(out.ok || saved.batches.length)) return null;
  return { moved: saved.moved, skipped: saved.moves_skipped, back: false, undoBatch: saved.undo_batch,
    undoList: saved.undo_list, undoBlockedText: saved.undo_blocked_text };
}

/** Where the result's Undo goes: the Recent moves list, one batch's undo preview, or nowhere (it is off). */
export type UndoTarget = { to: 'list' } | { to: 'batch'; id: number } | null;
export function undoTarget(r: Pick<MoveResult, 'undoBatch' | 'undoList'>): UndoTarget {
  if (r.undoList) return { to: 'list' };
  return r.undoBatch === null ? null : { to: 'batch', id: r.undoBatch };
}

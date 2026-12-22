// Fake mode: the tidy-up, the move log, undo and the save question (plan library stage 2, I5/I6). The words are
// views.py's, verbatim. A file's target is its track's `folder`; where it sits is `at ?? folder`.
import type { HubEvent } from '../events';
import { count, runWhen } from '../../format';
import type {
  BatchResult, ChangePreview, MoveBatch, MoveBatches, RenameOffer, SaveFiles, SaveItem, SavePlaylistsResult, SkippedMove, TidyGroup,
  TidyPreview, TidyRow, UndoPreview,
} from '../types';
import { isoLocal, pathOf, trackRow, type FakeBatch, type FakeMove, type FakeState, type FakeTrack } from './data';
import { filesCount } from './importWords';
import { undoCounts, undoGoing } from './playlists';

const SKIP_OFFLINE = 'Offline, skipped';
const SKIP_NOT_FOUND = 'Not where Discjockey last saw it';
const SKIP_CHANGED = 'Changed since the list was shown';
const SKIP_STOPPED = 'Not moved: the moves were stopped first';
const SKIP_MOVED_ON = 'Moved or changed since';
const FAILED_FULL = "Couldn't move it: the drive is full";
export const NO_BATCH = 'Discjockey has no record of these moves.';
export const undoneAlready = (id: number) =>
  `These moves were undone already, by moves:${id}. Nothing is left to put back.`;
export const NOTHING_CHOSEN = 'No files were chosen to move.';
const FOLDER_TAKEN = (name: string) => `A folder called ${name} is already in your Library.`;
const EMPTY = 'Every file is where the playlist order puts it.';
/** Undo's reason when no move of a batch can go back (`words.NOTHING_TO_UNDO`). */
export const NOTHING_TO_UNDO = 'Nothing left to undo';
export const REKORDBOX = ['rekordbox may show the moved tracks as missing.',
  'Its Relocate finds them again by file name: Discjockey never renames them.'];
export const UNDO_NOTE = 'You can undo this afterwards.';
const SKIPPED_TEXT = { offline: SKIP_OFFLINE, not_found: SKIP_NOT_FOUND } as const;

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('{n}', String(n)));
const sub = (t: FakeTrack) => (t.status === 'lossless' ? '' : '/not_lossless');
/** a folder of `Library/` as the page shows it (relative; the not_lossless sub-folder included) */
const dirOf = (t: FakeTrack, folder: string) => `${folder}${sub(t)}`;
/** the folder part of a snapshot path, relative to `Library/` */
const folderOfPath = (path: string) => path.replace(/^Library\//, '').split('/').slice(0, -1).join('/');
const fileId = (s: FakeState, t: FakeTrack) => s.tracks.indexOf(t) + 1;
export const trackOfId = (s: FakeState, id: number) => (Number.isInteger(id) ? s.tracks[id - 1] : undefined);
const placedBy = (s: FakeState, t: FakeTrack): 'app' | 'user' | 'import' => s.tidy.placed[t.track_id] ?? 'app';
export const hasFile = (t: FakeTrack) => t.status !== 'missing';
export const outOfPlace = (t: FakeTrack) => hasFile(t) && t.in_playlists && t.at !== undefined && t.at !== t.folder;

// ---------- the engine's words and facts for the tidy list, the count lines and the save's sums (words.py, views.py) ----------

/** A folder as the page says it: `""` (the Library folder itself) is "Library" (`words.library_place`). */
export const libraryPlace = (folder: string) => folder || 'Library';
/** The group of the tidy list a row is in (`views.tidy_group`). */
export const tidyGroup = (yours: boolean, skipped: boolean): TidyGroup => (skipped ? 'skipped' : yours ? 'yours' : 'main');
/** A row of an undo, named (`words.undo_row_name`): a folder says so. */
export const undoRowName = (label: string, kind: string) => (kind === 'folder' ? `${label}, the whole folder` : label);
/** The colour of a move that was not made (`views.skip_tone`). */
/** What `MovesProgress.outcome` says of a move handled (`tidy._outcome`): moved (no skip reason), failed, or skipped. */
export const outcomeOf = (reason: string | null): 'moved' | 'skipped' | 'failed' =>
  (reason === null ? 'moved' : reason === 'failed' ? 'failed' : 'skipped');
export const skipTone = (move: { reason: string }): 'problem' | 'warn' => (move.reason === 'failed' ? 'problem' : 'warn');

/** `null` when Undo may run, else why it is off (`views.undo_blocked`). */
export const undoBlocked = (may: boolean): string | null => (may ? null : NOTHING_TO_UNDO);
/** The confirm button of an undo that puts `n` files back (`words.undo_confirm`). */
export const undoConfirm = (n: number) => plural(n, 'Move 1 file back', 'Move {n} files back');
/** The undo preview's words that follow its counts (`views.undo_texts`). */
export const undoTexts = (going: number, moving: number) => ({ nothing_left_text: undoBlocked(going > 0), confirm_text: undoConfirm(moving) });
/** The head of the files a save would put in another folder (`words.save_headline`). */
export const saveHeadline = (n: number) => plural(n, '1 file would sit in a different folder', '{n} files would sit in a different folder');
/** When a batch started in few words (`words.run_when`): `runWhen`, with the year when it is not `today`'s. `today`: an ISO date. */
export function runWhenText(iso: string, today: string): string {
  const at = new Date(iso), now = new Date(`${today}T12:00:00`);
  const text = runWhen(iso, now);
  return /^(Today|Yesterday) /.test(text) || at.getFullYear() === now.getFullYear() ? text : `${text} ${at.getFullYear()}`;
}

export type Pair = [from: string, to: string, files: number];
/** The routes of `items` as `[from, to, files]`, one route once, in order of appearance (`views.tidy_pairs`). */
export function tidyPairs(items: Iterable<{ from: string; to: string; n?: number }>): Pair[] {
  const routes = new Map<string, Pair>();
  for (const it of items) {
    const key = `${it.from}\u0000${it.to}`;
    const pair = routes.get(key) ?? [it.from, it.to, 0];
    pair[2] += it.n ?? 1;
    routes.set(key, pair);
  }
  return [...routes.values()].filter((p) => p[2] > 0);
}

/** The line over the files a tidy-up or a save moves, null when none moves (`words.tidy_count`). */
export function tidyCount(pairs: Pair[]): string | null {
  const n = pairs.reduce((a, p) => a + p[2], 0);
  if (!n) return null;
  const verb = n === 1 ? '1 file moves' : `${count(n)} files move`;
  const route = (from: string, to: string) => `from ${libraryPlace(from)} to ${libraryPlace(to)}`;
  if (pairs.length === 1) return `${verb} ${route(pairs[0][0], pairs[0][1])}.`;
  if (pairs.length <= 3) return `${verb}: ${pairs.map(([f, t, c]) => `${count(c)} ${route(f, t)}`).join(', ')}.`;
  return `${verb} between ${new Set(pairs.flatMap(([f, t]) => [f, t])).size} folders.`;
}

/** What the tidy preview says of its rows beyond each row's fields (`views.tidy_facts`). */
export function tidyFacts(every: TidyRow[], shown: TidyRow[], selected: boolean) {
  const movableYours = every.filter((r) => r.yours && !r.skip).length;
  const empty = !every.length ? EMPTY : !every.some((r) => r.ticked) && movableYours
    ? plural(movableYours, '1 file is where you put it, not where the playlist order puts it.',
      '{n} files are where you put them, not where the playlist order puts them.') : null;
  const moving = shown.filter((r) => !r.skip && (selected || r.ticked));
  return { tickable: shown.filter((r) => !r.skip).length, count_text: tidyCount(tidyPairs(moving)), empty: empty !== null,
    empty_text: empty };
}

/** A name as the engine compares them (`names.fold`: NFC and casefold; JS has no casefold, `toLowerCase` is the nearest). */
export const fold = (name: string) => name.normalize('NFC').toLowerCase();

/** The line over what a save moves, from the save question's offers (`items`) and the answer `files` to it (`api.save_count`):
 *  no answer is the default save, `leave` moves nothing, the window's own answer (both lists) is taken as sent, any other is
 *  the default with its picks. The command line's refusals of a pick that names no offer are not part of the fake. */
export function saveCount(items: SaveItem[], files: SaveFiles | null | undefined): string | null {
  if (files?.choice === 'leave') return null;
  const renames = items.filter((i) => i.kind === 'rename');
  const moves = items.filter((i) => i.kind === 'move');
  let chosen: SaveItem[];
  if (files && files.renames && files.moves && files.no_rename === undefined && files.no_moves === undefined) {
    const named = new Set(files.renames.map(([old]) => fold(`rename:${old}`)));
    const sent = new Set(files.moves.map(([id]) => `file:${id}`));
    chosen = [...renames.filter((i) => named.has(fold(i.key))), ...moves.filter((i) => sent.has(i.key))];
  } else {
    const pickedRenames = files?.no_rename ? [] : files?.renames
      ? renames.filter((i) => files.renames!.some(([old]) => fold(old) === fold(i.from))) : renames;
    const carried = new Set(pickedRenames.map((i) => fold(i.from)));
    const left = new Set((files?.no_moves ?? []).map(([id]) => `file:${id}`));
    const byAsk = files?.moves ? new Set(files.moves.map(([id]) => `file:${id}`)) : null;
    chosen = [...pickedRenames, ...moves.filter((i) => byAsk ? byAsk.has(i.key)
      : i.ticked && !(i.by_rename && carried.has(fold(i.by_rename))) && !left.has(i.key))];
  }
  return tidyCount(tidyPairs(chosen.map((i) => ({ from: i.from, to: i.to, n: i.kind === 'rename' ? i.files ?? 0 : 1 }))));
}

/** What a save's batches add up to and where Undo goes (`views.save_outcome`). */
export function saveOutcome(batches: BatchResult[]) {
  const undoable = batches.filter((b) => b.batch_id !== null && b.moved > 0).map((b) => b.batch_id as number);
  return { moved: batches.reduce((a, b) => a + b.moved, 0), moves_skipped: batches.flatMap((b) => b.skipped),
    undo_batch: undoable.length === 1 ? undoable[0] : null, undo_list: undoable.length > 1, undo_blocked_text: undoBlocked(undoable.length > 0) };
}

/** `save_playlists`' result: the new version, the batches, and their sums (every result, a failed or stopped one too). */
export const saveResult = (version: string, batches: BatchResult[]): SavePlaylistsResult => ({ version, batches, ...saveOutcome(batches) });

/** `emit` with every `MovesProgress` made the job's: the moves handled over all the batches so far and the moves `asked`
 *  for, never fewer than the batches' own (`tidy.counted`). A batch whose last event says `done == total` is folded into the
 *  sums: a batch in which nothing moved is dropped and its id is given to the next one, so the sums are not kept by id. */
export function counted(emit: (e: HubEvent) => void, asked = 0): (e: HubEvent) => void {
  let finished: [number, number] = [0, 0];
  return (e) => {
    if (e.type !== 'MovesProgress') return emit(e);
    const sums: [number, number] = [finished[0] + e.done, finished[1] + e.total];
    if (e.done >= e.total) finished = sums;
    emit({ ...e, job_done: sums[0], job_total: Math.max(asked, sums[1]) });
  };
}

// ---------- the seed: a believable library (tidy_preview rows, a move log with one moved-on file) ----------

/** Called once by createFakeBridge: some files out of place (app, user, name taken, offline) and a short log. */
export function seedTidy(s: FakeState): void {
  const files = s.tracks.filter((t) => hasFile(t) && t.in_playlists && !t.other && !t.rekordbox_check && !t.hidden
    && !t.upgrade && s.playlists.some((p) => p.folder === t.folder));
  if (files.length < 12) return;
  const folders = s.playlists.map((p) => p.folder);
  const elsewhere = (t: FakeTrack, n = 0) => folders.filter((f) => f !== t.folder)[n % (folders.length - 1)];
  const [a, b, c, d, e, f, g, h, i, j, k, l] = files;
  for (const [n, t] of [a, b, c].entries()) t.at = elsewhere(t, n);
  for (const t of [d, e]) { t.at = 'Elsewhere'; s.tidy.placed[t.track_id] = 'user'; }
  f.at = elsewhere(f, 1); s.tidy.skips[f.track_id] = 'name_taken';
  g.at = elsewhere(g, 2); s.tidy.skips[g.track_id] = 'offline';
  // the log: a tidy-up two days ago (i has been moved by hand since), a save an hour ago
  i.at = 'Elsewhere';
  const at = (ms: number) => isoLocal(new Date(s.now.getTime() - ms));
  const done = (t: FakeTrack, from: string): FakeMove => ({ kind: 'file', track_id: t.track_id,
    label: `${t.artist} - ${t.title}`, src: `Library/${dirOf(t, from)}/${t.artist} - ${t.title}.aiff`,
    dst: `Library/${dirOf(t, t.folder)}/${t.artist} - ${t.title}.aiff`, state: 'done', reason: null, text: null,
    placedBefore: 'app' });
  s.tidy.batches.push(
    { id: 1, at: at(2 * 86400e3), startedBy: 'tidy', about: null, undoes: null,
      moves: [done(h, elsewhere(h)), done(i, elsewhere(i)), done(j, elsewhere(j, 1))] },
    { id: 2, at: at(3600e3), startedBy: 'save', about: null, undoes: null,
      moves: [done(k, elsewhere(k)), done(l, elsewhere(l))] });
  s.tidy.nextBatch = 3;
}

// ---------- reads ----------

function skipOf(s: FakeState, t: FakeTrack, to: string): TidyRow['skip'] {
  const reason = s.tidy.skips[t.track_id];
  if (!reason) return null;
  return { reason, text: reason === 'name_taken' ? `A file with this name is already in ${libraryPlace(to)}`
    : SKIPPED_TEXT[reason] };
}

/** The row of a file that goes to `toFolder` (its track's folder in the tidy-up; the new one in a save preview). */
export function tidyRow(s: FakeState, t: FakeTrack, toFolder: string, byRename: string | null = null): TidyRow {
  const from = dirOf(t, t.at ?? t.folder), to = dirOf(t, toFolder);
  const skip = skipOf(s, t, to);
  const placed = placedBy(s, t);
  const file_id = fileId(s, t);
  return { ...trackRow(t), key: `file:${file_id}`, file_id, from, to, from_text: libraryPlace(from), to_text: libraryPlace(to),
    from_path: pathOf(t) ?? '', placed_by: placed, ticked: !skip && placed === 'app', yours: placed !== 'app',
    group: tidyGroup(placed !== 'app', skip !== null), skip, by_rename: byRename };
}

export function tidyWaiting(s: FakeState): number {
  if (s.tidy.noRows) return 0;
  return s.tracks.filter((t) => outOfPlace(t) && !s.tidy.skips[t.track_id] && placedBy(s, t) === 'app').length;
}

/** `tidy_preview`: every row, or with `picked` (the files of a selection, `views.tidy_preview(chosen=…)`) only those rows,
 *  `ticked` and the count line over them; `empty` and `yours` stay those of every row. */
export function tidyPreview(s: FakeState, picked?: ReadonlySet<number>): TidyPreview {
  const every = s.tidy.noRows ? [] : s.tracks.filter(outOfPlace).map((t) => tidyRow(s, t, t.folder));
  const rows = picked ? every.filter((r) => picked.has(r.file_id)) : every;
  const yours = every.filter((r) => r.yours);
  return { rows, ticked: rows.filter((r) => r.ticked).length, ...tidyFacts(every, rows, !!picked), rekordbox: [...REKORDBOX],
    undo_note: UNDO_NOTE,
    yours: yours.length ? { count: yours.length, movable: yours.filter((r) => !r.skip).length, mark: 'You put this here',
      header: 'You put these here', control: 'Put these in playlist order too' } : null };
}

function titleOf(s: FakeState, b: FakeBatch): string {
  if (b.startedBy === 'rename') return `Renamed ${b.about?.from} to ${b.about?.to}`;
  if (b.startedBy === 'undo') {
    const target = s.tidy.batches.find((x) => x.id === b.undoes);
    return target ? `Undo of: ${titleOf(s, target)}` : 'Undo';
  }
  return b.startedBy === 'save' ? 'Saved playlists' : 'Tidy-up';
}

/** how many done moves could still be undone: the file is at `dst` today (a folder: the folder is there) */
function undoable(s: FakeState, b: FakeBatch): number {
  return b.moves.filter((m) => m.state === 'done' && canGoBack(s, m)).length;
}
function canGoBack(s: FakeState, m: FakeMove): boolean {
  if (m.kind === 'folder') return s.tracks.some((t) => hasFile(t) && pathOf(t)?.startsWith(`${m.dst}/`));
  const t = m.track_id ? s.tracks.find((x) => x.track_id === m.track_id) : undefined;
  return !!t && pathOf(t) === m.dst;
}
/** the files a done move put somewhere: one, or for a folder move the files it carried */
const filesOf = (m: FakeMove) => (m.kind === 'folder' ? (m.files || 1) : 1);
const movedFiles = (b: FakeBatch) => b.moves.filter((m) => m.state === 'done').reduce((n, m) => n + filesOf(m), 0);
const filesUnder = (s: FakeState, folder: string) =>
  s.tracks.filter((t) => hasFile(t) && pathOf(t)?.startsWith(`${folder}/`)).length;
const summary = (moved: number, skipped: number) =>
  plural(moved, '1 file moved', '{n} files moved') + (skipped ? ` · ${skipped} not moved` : '');
/** What a batch of the log says of its Undo (`views.batch_undo`). */
export const batchUndo = (moved: number, skipped: number, undoable: number) => ({ summary: summary(moved, skipped),
  undo_text: undoable ? summary(moved, skipped) : NOTHING_TO_UNDO, blocked: !undoable, blocked_text: undoBlocked(undoable > 0) });

export function moveBatches(s: FakeState): MoveBatches {
  const newest = [...s.tidy.batches].reverse();
  const batches: MoveBatch[] = newest.slice(0, 20).map((b) => {
    const moved = movedFiles(b);
    const skipped = b.moves.filter((m) => m.state === 'skipped').length;
    const by = newest.find((u) => u.undoes === b.id);
    const may = undoable(s, b);
    return { id: b.id, at: b.at, when_text: runWhenText(b.at, isoLocal(s.now).slice(0, 10)), title: titleOf(s, b), moved, skipped,
      undoable: may, undone_by: by ? by.id : null, ...batchUndo(moved, skipped, may) };
  });
  return { batches, total: s.tidy.batches.length };
}

/** the undo that put a batch back already, when nothing of it can go back now (the engine's `BatchRow.undone_already`) */
export function undoneBy(s: FakeState, b: FakeBatch): number | null {
  const by = [...s.tidy.batches].reverse().find((u) => u.undoes === b.id);
  return by && !undoable(s, b) ? by.id : null;
}

export function undoPreview(s: FakeState, id: unknown): UndoPreview | null {
  const b = s.tidy.batches.find((x) => x.id === id);
  if (!b) return null;
  const rows = b.moves.filter((m) => m.state === 'done').reverse().map((m) => {
    const from = m.kind === 'folder' ? m.dst.replace(/^Library\//, '') : folderOfPath(m.dst);
    const to = m.kind === 'folder' ? m.src.replace(/^Library\//, '') : folderOfPath(m.src);
    return { label: m.label, kind: m.kind,
    files: m.kind === 'folder' ? filesUnder(s, m.dst) || filesOf(m) : null,
    from, to, from_text: libraryPlace(from), to_text: libraryPlace(to), name_text: undoRowName(m.label, m.kind),
    skip: canGoBack(s, m) ? null : { reason: 'moved_on', text: m.kind === 'folder'
      ? `The folder ${m.dst.replace(/^Library\//, '')} isn't there any more` : SKIP_MOVED_ON } };
  });
  const going = [...b.moves].reverse().filter((m) => m.state === 'done' && canGoBack(s, m));
  const moving = going.reduce((n, m) => n + (m.kind === 'file' ? 1 : filesUnder(s, m.dst)), 0);
  const warning = moving ? [plural(moving, '1 file goes back to where it was. rekordbox may show it as missing again; '
    + 'Relocate finds it by file name.', '{n} files go back to where they were. rekordbox may show them as missing '
    + 'again; Relocate finds them by file name.')] : [];
  const folder = going.find((m) => m.kind === 'folder');
  if (folder) {
    const old = folder.src.replace(/^Library\//, '');
    warning.push(`The folder goes back to its old name ${old}, with everything in it, and the playlist is called ${old} again.`);
  }
  const by = undoneBy(s, b);
  const undone = by === null ? {} : { undone_by: by };
  const [back, skipped] = undoCounts(rows);
  return { batch_id: b.id, title: titleOf(s, b), rows, moving, warning, nothing_left: back === 0, going: back, skipped, going_text: undoGoing(back, rows.length), ...undoTexts(back, moving), ...undone };
}

// ---------- running a batch ----------

/** One move to make: `apply` changes the fake files when it happens. */
export type Planned = {
  kind: 'file' | 'folder'; track: FakeTrack | null; label: string; src: string; dst: string;
  skip: [string, string] | null; apply: () => void; undo?: () => void;
};
/** Stop between two moves (`stop()` of the bridge sets it). */
export type MoveRun = { stopped: boolean };

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function toSkipped(m: FakeMove): SkippedMove {
  const [from, to] = m.kind === 'folder' ? [m.src.replace(/^Library\//, ''), m.dst.replace(/^Library\//, '')]
    : [folderOfPath(m.src), folderOfPath(m.dst)];
  const reason = m.reason ?? 'failed';
  return { label: m.label, from, to, reason, tone: skipTone({ reason }), text: m.text ?? '' };
}

export function batchResult(s: FakeState, b: FakeBatch, stopped: boolean): BatchResult {
  // a batch in which nothing moved is not kept in the log, so its result has no id (its skipped moves are still listed)
  const moved = movedFiles(b);
  const kept = s.tidy.batches.includes(b);
  const skipped = b.moves.filter((m) => m.state === 'skipped').map(toSkipped);
  const back = b.startedBy === 'undo' ? ' back' : '';
  let headline = plural(moved, `Moved 1 file${back}.`, `Moved {n} files${back}.`);
  if (skipped.length) headline += ` ${skipped.length} not moved:`;
  return { batch_id: kept ? b.id : null, title: titleOf(s, b), moved, headline, skipped, stopped, undo_blocked_text: undoBlocked(kept) };
}

/** Runs the plan move by move (a `MovesProgress` after each, Stop and the `stopAfter` hook between two), records the
 *  batch in the log and returns it. As the engine (`tidy._run`): a tidy-up's or save's page lists every move it asked, so a
 *  move skipped at planning is counted and sends its event; an undo's page lists only the rows that go back, so its pre-skipped
 *  moves are recorded but neither counted nor sent. */
export async function runBatch(s: FakeState, emit: (e: HubEvent) => void, run: MoveRun, pause: number,
  startedBy: FakeBatch['startedBy'], plan: Planned[], opts: { about?: { from: string; to: string }; undoes?: number } = {},
): Promise<{ result: BatchResult; stopped: boolean }> {
  const batch: FakeBatch = { id: s.tidy.nextBatch++, at: isoLocal(new Date(s.now)), startedBy,
    about: opts.about ?? null, undoes: opts.undoes ?? null, moves: [] };
  s.tidy.batches.push(batch);
  let stopped = false;
  const listed = startedBy === 'undo' ? plan.filter((p) => !p.skip).length : plan.length;
  let handled = 0;
  for (const [i, p] of plan.entries()) {
    if (run.stopped || (s.tidy.stopAfter !== null && i >= s.tidy.stopAfter)) { stopped = true; break; }
    await sleep(pause);
    const before = p.track ? placedBy(s, p.track) : 'app';
    const carried = p.kind === 'folder' ? filesUnder(s, p.src) : 0;  // counted before the folder moves
    const move = (state: FakeMove['state'], reason: string | null, text: string | null): FakeMove => ({ kind: p.kind,
      track_id: p.track ? p.track.track_id : null, label: p.label, src: p.src, dst: p.dst, state, reason, text,
      placedBefore: before });
    if (p.skip) batch.moves.push(move('skipped', p.skip[0], p.skip[1]));
    else if (s.tidy.failMove === i) batch.moves.push(move('skipped', 'failed', FAILED_FULL));
    else {
      p.apply();
      batch.moves.push({ ...move('done', null, null), ...(p.kind === 'folder' ? { files: carried } : {}) });
    }
    if (startedBy === 'undo' && p.skip) continue;
    handled++;
    emit({ type: 'MovesProgress', batch_id: batch.id, done: handled, total: listed, job_done: handled, job_total: listed,
      outcome: outcomeOf(batch.moves[batch.moves.length - 1].reason) });
  }
  if (stopped) {
    for (const p of plan.slice(batch.moves.length)) {
      batch.moves.push({ kind: p.kind, track_id: p.track ? p.track.track_id : null, label: p.label, src: p.src,
        dst: p.dst, state: 'skipped', reason: 'stopped', text: SKIP_STOPPED, placedBefore: 'app' });
    }
  }
  if (!batch.moves.some((m) => m.state === 'done')) {
    s.tidy.batches.splice(s.tidy.batches.indexOf(batch), 1);
    s.tidy.nextBatch--;
  }
  return { result: batchResult(s, batch, stopped), stopped };
}

// ---------- plans ----------

/** `[[file_id, from_path]]` as the page sends it, or null when it is malformed */
export function validMoves(moves: unknown): [number, string][] | null {
  if (!Array.isArray(moves)) return null;
  for (const m of moves) {
    if (!Array.isArray(m) || m.length !== 2 || !Number.isInteger(m[0]) || typeof m[1] !== 'string' || !m[1]) return null;
  }
  return moves as [number, string][];
}

/** The tidy-up of the sent files: each moves to its track's folder if it still looks as shown. `accept`: other
 *  spellings of a file's path the page may send (the path from before a rename in the same save). */
export function planTidy(s: FakeState, moves: [number, string][], accept: Map<string, string> = new Map()): Planned[] {
  const seen = new Set<number>();
  const plan: Planned[] = [];
  for (const [id, path] of moves) {
    if (seen.has(id)) continue;
    seen.add(id);
    const t = trackOfId(s, id);
    if (!t) { plan.push({ kind: 'file', track: null, label: path.split('/').pop()?.replace(/\.aiff$/, '') ?? path,
      src: path, dst: path, skip: ['not_found', SKIP_NOT_FOUND], apply: () => {} }); continue; }
    const now = pathOf(t) ?? '';
    const dst = `Library/${dirOf(t, t.folder)}/${t.artist} - ${t.title}.aiff`;
    const label = `${t.artist} - ${t.title}`;
    const skip: [string, string] | null = path !== now && accept.get(t.track_id) !== path ? ['changed', SKIP_CHANGED]
      : !outOfPlace(t) ? ['not_found', SKIP_NOT_FOUND]
        : s.tidy.skips[t.track_id] ? [s.tidy.skips[t.track_id], skipOf(s, t, dirOf(t, t.folder))!.text]
          : null;
    plan.push({ kind: 'file', track: t, label, src: now, dst, skip, apply: () => {
      delete t.at; delete s.tidy.placed[t.track_id];
    } });
  }
  return plan;
}

/** The undo of a batch: its done moves in reverse, each back where it was if it is still where the batch left it. */
export function planUndo(s: FakeState, b: FakeBatch): Planned[] {
  return [...b.moves].reverse().filter((m) => m.state === 'done').map((m): Planned => {
    const t = m.track_id ? s.tracks.find((x) => x.track_id === m.track_id) ?? null : null;
    const ok = canGoBack(s, m);
    if (m.kind === 'folder') {
      const [old, now] = [m.src.replace(/^Library\//, ''), m.dst.replace(/^Library\//, '')];
      return { kind: 'folder', track: null, label: m.label, src: m.dst, dst: m.src,
        skip: ok ? null : ['moved_on', `The folder ${now} isn't there any more`],
        apply: () => renameFolder(s, now, old) };
    }
    return { kind: 'file', track: t, label: m.label, src: m.dst, dst: m.src,
      skip: ok ? null : ['moved_on', SKIP_MOVED_ON], apply: () => {
        if (!t) return;
        const back = folderOfPath(m.src).replace(/\/not_lossless$/, '');
        if (back === t.folder) delete t.at; else t.at = back;
        if (m.placedBefore === 'app') delete s.tidy.placed[t.track_id]; else s.tidy.placed[t.track_id] = m.placedBefore;
      } };
  });
}

/** `Library/old` becomes `Library/new` as one move: its files, their playlists and the songs' folders follow. */
export function renameFolder(s: FakeState, old: string, now: string): void {
  for (const t of s.tracks) {
    if (t.at === old) t.at = now;
    if (t.folder === old) t.folder = now;
    if (t.at === t.folder) delete t.at;
    t.playlists = t.playlists.map((f) => (f === old ? now : f));
  }
  for (const p of s.playlists) if (p.folder === old) p.folder = now;
}

export function planRename(s: FakeState, old: string, now: string): Planned {
  const taken = s.tracks.some((t) => hasFile(t) && (t.at ?? t.folder) === now) || s.extraFolders.some((f) => f.folder === now);
  return { kind: 'folder', track: null, label: old, src: `Library/${old}`, dst: `Library/${now}`,
    skip: taken ? ['name_taken', FOLDER_TAKEN(now)] : null, apply: () => renameFolder(s, old, now) };
}

// ---------- the save question ----------

/** The choice and the `[old, new]` pairs and `[file_id, from_path]` moves it carries (a key left out stays out: it means
 *  every one the question offers), or null when `files` is null, or 'bad' when it is malformed */
export function validSaveFiles(files: unknown): SaveFiles | null | 'bad' {
  if (files === null || files === undefined) return null;
  const f = files as Partial<SaveFiles>;
  if (typeof f !== 'object' || (f.choice !== 'leave' && f.choice !== 'move')) return 'bad';
  const { renames } = f;
  if (renames !== undefined && (!Array.isArray(renames) || renames.some((r) => !Array.isArray(r) || r.length !== 2
    || typeof r[0] !== 'string' || typeof r[1] !== 'string' || !/^[\w .-]+$/.test(r[0]) || !/^[\w .-]+$/.test(r[1])))) return 'bad';
  const moves = f.moves === undefined ? undefined : validMoves(f.moves);
  if (moves === null) return 'bad';
  return { choice: f.choice, ...(renames === undefined ? {} : { renames }), ...(moves === undefined ? {} : { moves }) };
}

/** Every choice the save question offers, each with its id (the engine's `views.save_items`): the folder renames that are
 *  offered, in their order, then the files that can move, in row order. A rename that is not offered and a row that
 *  cannot move have nothing to choose. */
export function saveItems(preview: { tidy: { rows: TidyRow[] } | null; renames: RenameOffer[] }): SaveItem[] {
  const renames = preview.renames.filter((r) => r.offered).map((r): SaveItem => ({
    key: `rename:${r.from}`, kind: 'rename', from: r.from, to: r.to, file_id: null, from_path: null, ticked: true,
    by_rename: null, files: r.files,
  }));
  const moves = (preview.tidy?.rows ?? []).filter((r) => !r.skip).map((r): SaveItem => ({
    key: `file:${r.file_id}`, kind: 'move', from: r.from, to: r.to, file_id: r.file_id, from_path: r.from_path,
    ticked: r.ticked, by_rename: r.by_rename, files: null,
  }));
  return [...renames, ...moves];
}

/** What the save question asks by default, from a change preview's items (the engine's `save_keys` rule): `renames` (the
 *  chosen ones, else every offered folder rename) and every ticked file that can move and no chosen rename carries. */
export function saveOffers(preview: ChangePreview, chosen?: [string, string][]): { renames: [string, string][]; moves: [number, string][] } {
  const renames: [string, string][] = chosen ?? preview.items.filter((i) => i.kind === 'rename').map((i) => [i.from, i.to]);
  const carried = new Set(renames.map(([from]) => from));
  return {
    renames,
    moves: preview.items.filter((i) => i.kind === 'move' && i.ticked && !(i.by_rename && carried.has(i.by_rename)))
      .map((i): [number, string] => [i.file_id!, i.from_path!]),
  };
}

/** `files` with every key the caller left out filled in: for "move" the preview's offers, for "leave" nothing */
export function filledFiles(files: SaveFiles, preview: () => ChangePreview): Required<Pick<SaveFiles, 'choice' | 'renames' | 'moves'>> {
  if (files.renames && files.moves) return { choice: files.choice, renames: files.renames, moves: files.moves };
  if (files.choice === 'leave') return { choice: 'leave', renames: files.renames ?? [], moves: files.moves ?? [] };
  const offers = saveOffers(preview(), files.renames);
  return { choice: 'move', renames: offers.renames, moves: files.moves ?? offers.moves };
}

/** The target folder of every song under the order of `lines`: its first switched-on playlist (the others keep it). */
export function targetsUnder(s: FakeState, lines: { folder: string; enabled: boolean }[]): Map<string, string> {
  const out = new Map<string, string>();
  for (const t of s.tracks) {
    const first = lines.filter((l) => l.enabled).map((l) => l.folder).find((f) => t.playlists.includes(f));
    if (first && first !== t.folder) out.set(t.track_id, first);
  }
  return out;
}

/** What a save does to the songs: the folder each one gets under `lines` (first switched-on playlist it is in,
 *  a renamed playlist counted under its old name too) when that is not its folder now, and the playlist renames. */
export function retargets(s: FakeState, lines: { folder: string; link: string; enabled: boolean }[]) {
  const renames: [string, string][] = lines.flatMap((l) => {
    const was = s.playlists.find((o) => o.link === l.link);
    return was && was.folder !== l.folder && was.folder.toLowerCase() !== l.folder.toLowerCase()
      ? [[was.folder, l.folder] as [string, string]] : [];
  });
  const byRename = new Map(renames);
  const memberOf = (t: FakeTrack, l: { folder: string; link: string }) => t.playlists.includes(l.folder)
    || t.playlists.includes(s.playlists.find((o) => o.link === l.link)?.folder ?? '\0');
  const moved = new Map<string, { to: string; by: string | null }>();
  for (const t of s.tracks) {
    const target = lines.find((l) => l.enabled && memberOf(t, l))?.folder;
    if (target === undefined || target === t.folder) continue;
    // the folder rename on disk moves a file only when it sits in that folder (a file the user put elsewhere stays)
    const sits = t.at ?? t.folder;
    moved.set(t.track_id, { to: target, by: byRename.get(t.folder) === target && sits === t.folder ? t.folder : null });
  }
  return { renames, moved };
}

export function renameOffers(s: FakeState, renames: [string, string][], lines: { folder: string }[]): RenameOffer[] {
  const files = (folder: string) => s.tracks.filter((t) => hasFile(t) && (t.at ?? t.folder) === folder).length;
  const taken = (name: string) => s.tracks.some((t) => (t.at ?? t.folder) === name && hasFile(t))
    || s.extraFolders.some((f) => f.folder === name);
  return renames.filter(([was]) => files(was) > 0 || s.extraFolders.some((f) => f.folder === was)).map(([was, now]) => {
    const inUse = lines.some((l) => l.folder === was);
    const why = taken(now) ? FOLDER_TAKEN(now) : inUse ? `${was} is still the folder of another playlist.` : null;
    const n = files(was);
    return { from: was, to: now, files: n, files_text: filesCount(n), offered: why === null, why_not: why, option: 'Rename the folder on disk too',
      detail: `One folder move instead of ${n} file move${n === 1 ? '' : 's'}.`, name_text: undoRowName(was, 'folder') };
  });
}

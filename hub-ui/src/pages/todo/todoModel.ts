// To-do page logic (Task 67, spec §5.3; design system mockup design-system/todo.html): navigation order, selection
// across re-fetches, the filter strip, the list's sections and what a pick of several rows stands for.
import type { SegOption } from '$lib/components/segmentedModel';
import type {
  Action, FileSide, FreeDownload, Quality, QuestionPair, QuestionWhy, Todo, TodoFilter,
  BatchCheck, CountedGroup, Fail, MissingGroup, Res, TodoGroup, TodoGroupKey, TodoItem, TrackAnswer, TrackDetail,
} from '$lib/bridge/types';
import { isBatch, isDuplicate, isQuestion } from '$lib/bridge/types';
import { dayMonth, duration, rowAway } from '$lib/format';
import { fileName } from '$lib/decisions/decisionModel';
import { heldRow, putAt } from '$lib/decisions/hold';
import { fitPath } from '$lib/components/fitPath';
import { keep as keepSelected, type Selection } from '$lib/components/selectionModel';

/** Filter order = the contract's group order (= the list's section order), All first. The import's two groups come
 *  right after rekordbox: they hold downloads back until they are answered (plan library stage 4 D4), and the strip
 *  reads in the order the sections do. With every group present, the later ones go under More (FILTER_MAX). */
export const FILTER_ORDER: TodoFilter[] = ['all', 'rekordbox_check', 'missing_file', 'same_song', 'duplicate', 'upgrade_ready',
  'cdj', 'not_found', 'weak', 'good_lossy', 'fake', 'other'];
/** Short, so the strip holds five and More on one line at 1100 (the section heads carry the full names). */
const FILTER_LABEL: Record<TodoFilter, string> = {
  all: 'All', rekordbox_check: 'rekordbox', missing_file: 'Missing', same_song: 'Same song?', duplicate: 'Duplicates', upgrade_ready: 'Upgrades',
  // the strip's short form of "Won't play well on CDJs" (plan §3): short as its neighbours, and the acronym is how a DJ says it
  cdj: 'CDJs', not_found: 'Not found', weak: 'Weak', good_lossy: 'Good lossy', fake: 'Fake lossless', other: 'Other',
};
const FILTER_DOT: Partial<Record<TodoFilter, Quality>> = {
  upgrade_ready: 'lossless', not_found: 'missing', weak: 'weak', good_lossy: 'good_lossy', fake: 'fake',
};
/** On the strip before More: All and four groups. */
export const FILTER_MAX = 5;

/** The Segmented's options in contract order; groups at zero are left out, except All and the chosen one. */
export function segOptions(chips: Record<TodoFilter, number>, value: TodoFilter): SegOption<TodoFilter>[] {
  return FILTER_ORDER.filter((k) => k === 'all' || k === value || (chips[k] ?? 0) > 0)
    .map((k) => ({ key: k, label: FILTER_LABEL[k], count: chips[k] ?? 0, dot: FILTER_DOT[k] ?? null }));
}

export function isFilter(v: unknown): v is TodoFilter {
  return typeof v === 'string' && (FILTER_ORDER as string[]).includes(v);
}
/** `?filter=` wins over the remembered filter. */
export function filterFrom(query: string | null, saved: string): TodoFilter {
  return isFilter(query) ? query : isFilter(saved) ? saved : 'all';
}

// ---------- navigation ----------
/** A track can be in two groups, so an item is "group/track_id". The import's items are named by what they are
 *  about: a question by its playlist song and the file of the user's own (one song can be asked about more than one
 *  file), a duplicate group by its id. */
export function itemKey(i: Pick<TodoItem, 'group' | 'track_id' | 'pair'>): string {
  const p = i.pair;
  if (i.group === 'same_song' && p && 'own_key' in p) return `same_song/${p.song_key}/${p.own_key}`;
  if (i.group === 'duplicate' && p && 'group_id' in p) return `duplicate/${p.group_id}`;
  return `${i.group}/${i.track_id}`;
}
const find = (items: TodoItem[], key: string) => items.find((i) => itemKey(i) === key);
/** The file ids of a duplicate group's item (none for every other item). */
const fileIds = (i: TodoItem | undefined): number[] => (i && isDuplicate(i) ? i.pair.files.map((f) => f.file_id) : []);

/** Every item in navigation order (the groups come in the contract's order). */
export function flatten(t: Todo | null): TodoItem[] {
  return t ? t.groups.flatMap((g) => g.items) : [];
}

/**
 * The selection after a re-fetch: the same item, else the same track (now in another group), else the item now at
 * the old position, else the previous one. Without a selection: the first item.
 * The import's items: an answered question or duplicate group is done, so the selection goes on to the item now in
 * its place (the next question) rather than following the song into another group; a duplicate group that lost a
 * file to Superseded/ (its id names its files, so the id changes) stays selected as the group of the files left;
 * one that is gone altogether (Keep all) goes to the next item of its own kind, else to the item in its place.
 */
export function keepSelection(key: string | null, before: TodoItem[], after: TodoItem[]): string | null {
  if (!after.length) return null;
  if (key === null) return itemKey(after[0]);
  if (after.some((i) => itemKey(i) === key)) return key;
  const old = find(before, key);
  const ids = fileIds(old);
  const rest = ids.length ? after.find((i) => fileIds(i).some((id) => ids.includes(id))) : undefined;
  if (rest) return itemKey(rest);
  // an import item that is gone (answered, or kept) hands the selection to the next item of its own kind, so a
  // duplicate stays on a duplicate and a question on a question; only without one does the position decide
  if (old?.pair) {
    const kind = (list: TodoItem[]) => list.filter((i) => i.group === old.group);
    const at = kind(before).findIndex((i) => itemKey(i) === key);
    const peers = kind(after);
    if (peers.length) return itemKey(peers[Math.min(Math.max(at, 0), peers.length - 1)]);
  }
  const same = old && !old.pair ? after.find((i) => !i.pair && i.track_id === old.track_id) : undefined;
  if (same) return itemKey(same);
  const pos = before.findIndex((i) => itemKey(i) === key);
  if (pos < 0) return itemKey(after[0]);
  return itemKey(after[Math.min(pos, after.length - 1)]);
}

// ---------- multi-select (issue 33 stage B §6.1) ----------
/** Two or more items selected, all of the Missing files group: its selection panel (MissingSelection). */
export function multiMissing(selected: TodoItem[]): boolean {
  return selected.length > 1 && selected.every((i) => i.group === 'missing_file');
}
/** The Missing files group of an answer (its `all.label` is the head's link: the engine's words, null under two songs),
 *  null when it has none. */
export function missingGroup(t: Todo | null): MissingGroup | null {
  return t?.groups.find((g): g is MissingGroup => g.key === 'missing_file') ?? null;
}
/** What "Select all" selects: the group's items that are not hidden (also with Show hidden on), in list order. A song
 *  that can't act now is selected too: the panel lists it dimmed with the reason's words and the buttons skip it. */
export function missingAllKeys(group: { items: TodoItem[] } | null): string[] {
  return group ? group.items.filter((i) => !i.hidden).map(itemKey) : [];
}
/** A list row's second line: "folder · detail" (the Missing files item's detail says since when and where it was). */
export function rowSub(i: TodoItem): string {
  return [i.folder, i.detail].filter(Boolean).join(' · ');
}
/** Two or more items selected, all of the CDJ group: the AIFF batch panel for them. */
export function multiCdj(selected: TodoItem[]): boolean {
  return selected.length > 1 && selected.every((i) => i.group === 'cdj');
}
/** Two or more items selected, all checks: the checks' selection panel (BatchCheckCards). */
export function multiChecks(selected: TodoItem[]): boolean {
  return selected.length > 1 && selected.every((i) => i.group === 'rekordbox_check');
}
/** selectionModel's scope of a key: its item's group where the section it is listed in allows several (the engine's
 *  `multi`), else null. */
export function multiScope(groups: TodoGroup[]): (key: string) => string | null {
  const scopes = new Map(groups.flatMap((g) => g.items.map((i) => [itemKey(i), g.multi ? i.group : null])));
  return (key) => scopes.get(key) ?? null;
}
/** Whether the picked rows are exactly the songs a group's "all" button selects (the engine's `all.ids`, which hold no
 *  hidden item and, in the CDJ group, none that waits): the panel then acts on the group as a whole, else on a list. */
export function wholeGroup(ids: readonly string[] = [], picked: TodoItem[]): boolean {
  const all = new Set(ids);
  return ids.length > 0 && picked.length === ids.length && picked.every((i) => all.has(i.track_id));
}
/** The checks a batch card or a selection of checks acted on (Done, Undo all, Undo this one): the page keeps them in
 *  its panel until the next pick, whatever shape the list gives them now. `batch`: the panel was that batch's card (its
 *  id only: its words are read from the list again, `heldBatch`). */
export type CheckHold = { ids: string[]; batch: { id: number } | null };
/** The held batch as the list says it now: its words (`card_summary`, `list_title`, `placed_summary`) change as checks
 *  are undone, so they are never kept from the first read. Null when the hold was no batch, or one check is left (the
 *  engine's item is a plain check now: the panel then shows its single mode). */
export function heldBatch(items: TodoItem[], h: CheckHold | null): BatchCheck | null {
  if (!h?.batch) return null;
  const id = h.batch.id;
  const found = items.find((i) => isBatch(i) && i.batch.id === id);
  return found && isBatch(found) ? found.batch : null;
}
/** The open checks of a hold in `items` (a batch item gives its tracks), in the list's order, with the keys of the
 *  rows that hold them; null when none is left (all done or undone). */
export function heldChecks(items: TodoItem[], h: CheckHold): { keys: string[]; tracks: TodoItem[] } | null {
  const keys: string[] = [];
  const tracks: TodoItem[] = [];
  for (const i of items) {
    if (i.group !== 'rekordbox_check') continue;
    const mine = (isBatch(i) ? i.batch.tracks : [i]).filter((t) => h.ids.includes(t.track_id));
    if (!mine.length) continue;
    keys.push(itemKey(i));
    tracks.push(...mine);
  }
  return tracks.length ? { keys, tracks } : null;
}
/** The Upgrade ready group of an answer (its `head_action`, `all` and `stopped` drive the head), null when it has none. */
export function upgradeGroup(t: Todo | null): CountedGroup | null {
  return t?.groups.find((g): g is CountedGroup => g.key === 'upgrade_ready') ?? null;
}

/** The CDJ group of an answer (its `head_action`, `all` and `stopped` drive the head), null when it has none. */
export function cdjGroup(t: Todo | null): CountedGroup | null {
  return t?.groups.find((g): g is CountedGroup => g.key === 'cdj') ?? null;
}

export type GroupHead = { action: Action; resumes: number | null; off: boolean };
/** A group head's button, the engine's `head_action`: Resume while the group's batch is stopped, else Upgrade all or
 *  Convert all, which only select the group's songs. `resumes`: the batch a Resume carries on, null for the other.
 *  `batch`: the window's own batch of that kind, as its `phase` and the batch whose Resume its panel `offers` right
 *  now. Null: no button, also for a Resume the panel offers, so it isn't said twice. A Resume is `off` while the
 *  window's batch runs, which starts before the job's snapshot says so. */
export function headOf(group: CountedGroup | null,
  batch: { phase: 'running' | 'ended' | undefined; offers: number | undefined }): GroupHead | null {
  const action = group?.head_action;
  if (!action) return null;
  const resumes = action.id === 'batch_resume' ? group.stopped!.batch_id : null;
  if (resumes !== null && resumes === batch.offers) return null;
  return { action, resumes, off: action.blocked || (resumes !== null && batch.phase === 'running') };
}

/** A batch's panel stays until the next pick of the user's own: while it is pinned, a re-fetch keeps only the rows
 *  still in the list selected (the batch's tracks leave it one by one) and never moves the pick to a neighbour, which
 *  could be the new check row of the batch just done. */
export function keepPinned(sel: Selection, before: string[], after: string[]): Selection {
  return keepSelected(sel, before, after, () => null);
}
/** The checks panel gives way to a pinned batch's result: its rows may have become the checks' (the batch's own check
 *  row appears in another group when it is done). */
export const checksPanelShows = (pinnedBatch: boolean, hasChecks: boolean): boolean => hasChecks && !pinnedBatch;
/** The list follows a running batch: one fresh answer per track done. `prev`: the count seen last (-1: no batch ran);
 *  returns whether to ask again and the count to remember. */
export function batchListStep(prev: number, v: { phase: 'running' | 'ended'; done: number } | null): { reload: boolean; seen: number } {
  if (!v || v.phase !== 'running') return { reload: false, seen: -1 };
  return { reload: prev >= 0 && v.done > prev, seen: v.done };
}
/** One run at a time, a call during a run asks for exactly one more after it (the list's fresh answers during a batch:
 *  a burst of progress events is not a burst of requests). */
export function coalesce(run: () => Promise<void>): () => void {
  let busy = false;
  let again = false;
  const go = async (): Promise<void> => {
    if (busy) { again = true; return; }
    busy = true;
    try {
      do { again = false; await run(); } while (again);
    } finally { busy = false; }
  };
  return () => { void go(); };
}

// ---------- the item just acted on ----------
/** The item the user just acted on in the details (a Replace, Discard, Done, Undo or a duplicate's Keep). It stays in
 *  the list where it stood and stays selected, its result and Undo in the details, until the user picks another item
 *  or changes the filter or Show hidden: "Upgrades" shows only upgrades, and a replace takes the track to "Check in
 *  rekordbox", so without it the rekordbox steps and "Undo the replace" would go out of sight with the row (the
 *  Library keeps the track it acted on the same way, libraryModel Hold). `keep`: a duplicate's Keep, the paths of the
 *  files that stay (the hold follows the song that has a kept file now). `put`: the item was put into the list after
 *  an answer dropped it, so the list asks again when the hold ends. `ghost`: no to-do is left of it (Done, Discard on a
 *  lossless track): its row stays as it was, and its details are the track's, without a decision. */
export type TodoHold = { key: string; id: string; keep: string[] | null; filter: TodoFilter; showHidden: boolean;
  put: boolean; ghost: boolean };
export function holdApplies(h: TodoHold | null, key: string | null, filter: TodoFilter, showHidden: boolean): boolean {
  return !!h && h.key === key && h.filter === filter && h.showHidden === showHidden;
}
/** The held item among `items`: the same item, else the same track (now in another group), else (a duplicate's Keep)
 *  the song whose file stayed. The import's items are never "the same track". */
export function findHeld(items: TodoItem[], h: Pick<TodoHold, 'key' | 'id' | 'keep'>): TodoItem | null {
  return find(items, h.key) ?? heldRow(items.filter((i) => !i.pair), h);
}
/** A held item with no to-do left: the row as it was, minus what only a to-do has. */
export function ghostOf(old: TodoItem): TodoItem {
  return { ...old, upgrade_ready: false, can_undo: false, check: undefined, detail: '' };
}
/** How many of a section's `items` are open to-dos: the item a load put back into the list (`extraKey`, the answer
 *  didn't list it) stays in view but is not one, so it is in neither the section's count nor the chip's. */
export function openCount(items: TodoItem[], extraKey: string | null): number {
  return extraKey === null ? items.length : items.filter((i) => itemKey(i) !== extraKey).length;
}
/** The answer with the held item put back where its place stood in `before` (the answer on screen; `was`: the held
 *  key there): in the section it stood in, at its position there; the section is made again when the answer has none
 *  left. An answer that lists the item already comes back as it is. */
export function withHeldItem(view: Todo, item: TodoItem, before: Todo | null, was: string): Todo {
  if (flatten(view).some((i) => itemKey(i) === itemKey(item))) return view;
  const home = before?.groups.find((g) => g.items.some((i) => itemKey(i) === was));
  const key = home?.key ?? item.group;
  const at = home ? home.items.findIndex((i) => itemKey(i) === was) : -1;
  const there = view.groups.find((g) => g.key === key);
  if (there) {
    const groups = view.groups.map((g) => (g === there ? { ...g, items: putAt(g.items, item, at < 0 ? g.items.length : at) } : g));
    return { ...view, groups, empty: null };
  }
  if (!home) return view;
  const rank = (k: TodoGroupKey) => FILTER_ORDER.indexOf(k);
  const next = view.groups.findIndex((g) => rank(g.key) > rank(key));
  // a group the answer no longer lists has no head button
  const made = { key, label: home.label, hint: home.hint, multi: home.multi, items: [item], head_action: null,
    n: 0 };  // the answer lists none of them
  return { ...view, groups: putAt(view.groups, made, next < 0 ? view.groups.length : next), empty: null };
}

/** ↑ (-1) / ↓ (+1); stays at the ends. */
export function moveSelection(items: TodoItem[], key: string | null, delta: number): string | null {
  if (!items.length) return null;
  const pos = items.findIndex((i) => itemKey(i) === key);
  if (pos < 0) return itemKey(items[0]);
  return itemKey(items[Math.max(0, Math.min(items.length - 1, pos + delta))]);
}

/** `?track=`: the first item of that track; `file:<id>` (a file of the import's items, playing in the foot: its
 *  link back) selects the question or duplicate group that file is in. */
export function selectFromTrack(items: TodoItem[], track_id: string | null): string | null {
  const m = track_id ? /^file:(\d+)$/.exec(track_id) : null;
  const i = m ? items.find((x) => filesOf(x).some((f) => f.file_id === Number(m[1])))
    : track_id ? items.find((x) => x.track_id === track_id)
      // a track a batch upgraded is its batch's row (Sync's "Fix →", the Library's link)
      ?? items.find((x) => isBatch(x) && x.batch.tracks.some((t) => t.track_id === track_id)) : undefined;
  return i ? itemKey(i) : null;
}

/** After "Hide" of the song `hidden`: where the selection `key` moves, to the next item that is another song (at the
 *  end the previous one; `to` null when there is none). Null: it stays. It moves on only while `key` is still on that
 *  song: a pick made while the job ran, or the move the list's fresh answer already made, stands. */
export function selectAfterHide(items: TodoItem[], key: string | null, hidden: string): { to: string | null } | null {
  const pos = items.findIndex((i) => itemKey(i) === key);
  if (items[pos]?.track_id !== hidden) return null;
  const next = items.slice(pos + 1).find((i) => i.track_id !== hidden)
    ?? items.slice(0, pos).reverse().find((i) => i.track_id !== hidden);
  return { to: next ? itemKey(next) : null };
}

/** Whether a row is dimmed ("not in your playlists", for the older kinds). A same-song question and a duplicate
 *  group are never dimmed: they are about the user's own files, which no playlist holds. Neither are the files of the
 *  `cdj` and `rekordbox_check` groups: they are asked about because of the file or rekordbox's library, whichever
 *  playlists hold the track. Nor are the rows of Missing files, whose head already says why they are there (an own song
 *  is in no playlist by nature). */
export const rowOff = (i: TodoItem): boolean => !i.pair && !i.in_playlists && i.group !== 'cdj' && i.group !== 'rekordbox_check'
  && i.group !== 'missing_file';
/** A CDJ row whose Convert can't run now (its `aiff` says why: its panel does): dimmed like a row that is away. */
export const rowWaits = (i: TodoItem): boolean => i.group === 'cdj' && !!i.aiff;
/** The row's lead is dimmed: a track no playlist holds (`rowOff`), a file that is away (`rowAway`: offline, its
 *  folder not found: what its tag says, `rowAwayTag`; the missing file of Missing files is no tag), or a CDJ file that waits (`rowWaits`). The trailing column tells the
 *  first two apart: the quality badge, or the `AwayTag` in its place, which says why the file can't play. */
export const rowDim = (i: TodoItem): boolean => !isBatch(i) && (rowOff(i) || rowAwayTag(i) !== null || rowWaits(i));

/** The rows ▶ in a track's details plays through as the to-do queue. The import's items are left out: a question's
 *  song has no file yet and a duplicate group is several files, so neither is a track the queue could ask for. */
export function queueRows(items: TodoItem[]): TodoItem[] {
  // a batch's row is its tracks, each one in the queue in the batch's order
  return items.filter((i) => !i.pair).flatMap((i) => (isBatch(i) ? i.batch.tracks : [i]));
}

/** The away tag a row shows in the badge slot: its file's state (`rowAway`), except in Missing files, whose head already
 *  says the file is missing: those rows keep their quality badge (LOSSLESS / lossy); an offline drive or a folder not
 *  found is still said by its tag. */
export function rowAwayTag(i: TodoItem): ReturnType<typeof rowAway> {
  const a = rowAway(i);
  return i.group === 'missing_file' && a === 'file_missing' ? null : a;
}

/** The badge a row shows: a question shows the quality of the user's file it asks about (the playlist song waits
 *  for the answer and has no file); every other row its track's. */
export function rowBadge(i: TodoItem): { quality: Quality | 'muted'; label: string } {
  // a batch's row: its tracks' quality when they share one (a Same track batch of lossless versions), else MIXED
  if (isBatch(i)) {
    const q = new Set(i.batch.tracks.map((t) => `${t.quality}|${t.quality_label}`));
    return q.size === 1 ? { quality: i.batch.tracks[0].quality, label: i.batch.tracks[0].quality_label }
      : { quality: 'muted', label: 'MIXED' };
  }
  return isQuestion(i) ? { quality: i.pair.file.quality, label: i.pair.file.quality_label }
    : { quality: i.quality, label: i.quality_label };
}

// ---------- the import's details (plan library stage 4, W8) ----------
/** The files of an import item: a question's one file, a duplicate group's files; none for any other item. */
export function filesOf(i: TodoItem): FileSide[] {
  return isQuestion(i) ? [i.pair.file] : isDuplicate(i) ? i.pair.files : [];
}

/** The folder a file is in, home as "~" ("/Volumes/Example Drive/Music/Old", "Library/Hard_Bounce"). */
export function fileFolder(path: string): string {
  const dir = path.replace(/\/+$/, '').split('/').slice(0, -1).join('/');
  return dir.replace(/^\/Users\/[^/]+(?=\/|$)/, '~') || '/';
}
/** `fileFolder` as the watched folders read in Settings: a folder on another drive is "Example Drive › Music/Old" (the
 *  drive's name first, as it is what tells which one to connect), any other stays as `fileFolder` has it. Whole, for
 *  a place that wraps (nothing is cut). */
export function filePlace(path: string): string {
  const { head, tail } = fitPath(fileFolder(path), () => true);
  // the blank after "›" is a plain one: a line may break after the "›", never before it (fitPath keeps that one tight)
  return head.replace(/\u00A0$/, ' ') + tail;
}

/** One line of "Is this the same song?": the playlist song's value beside the file's; `differs` marks the line the
 *  why is about (the artist for `artist` / `no_artist`, the length for `length` / `no_length`). */
export type CompareLine = { key: 'title' | 'artist' | 'length' | 'where'; song: string; file: string;
  differs: boolean; fileTitle?: string };
/** Stands for a value that isn't there (no artist in the file, a length that couldn't be read). */
export const NO_VALUE = '—';
const DIFFERS: Record<QuestionWhy, CompareLine['key']> = {
  artist: 'artist', no_artist: 'artist', length: 'length', no_length: 'length' };

export function compareLines(p: QuestionPair): CompareLine[] {
  const d = DIFFERS[p.why];
  const len = (s: number) => (s > 0 ? duration(s) : NO_VALUE);
  return [
    { key: 'title', song: p.track.title, file: p.file.title || fileName(p.file.path), differs: false },
    { key: 'artist', song: p.track.artist || NO_VALUE, file: p.file.artist || NO_VALUE, differs: d === 'artist' },
    { key: 'length', song: len(p.track.duration_s), file: p.why === 'no_length' ? NO_VALUE : len(p.file.duration_s),
      differs: d === 'length' },
    { key: 'where', song: p.track.folder, file: filePlace(p.file.path), differs: false, fileTitle: p.file.path },
  ];
}

/** The playlist service a song's link opens ("Open in Spotify"); null for a link of no known service. */
export function linkService(link: string | null): string | null {
  if (!link) return null;
  if (/^https:\/\/open\.spotify\.com\//.test(link)) return 'Spotify';
  if (/^https:\/\/([a-z]+\.)?qobuz\.com\//.test(link)) return 'Qobuz';
  return null;
}

// ---------- details panel ----------
/** What the panel holds of the selected song: its last details and why its last read failed. */
export type DetailRead = { id: string | null; track: TrackDetail | null; error: Fail | null };
export const NO_DETAILS: DetailRead = { id: null, track: null, error: null };
/** The details after asking for the song `id` (`answer` null: just asked). Another song starts clean; a failed read of
 *  the same one keeps what is shown and says why; a good one replaces both. */
export function detailStep(prev: DetailRead, id: string | null, answer: Res<TrackAnswer> | null = null): DetailRead {
  const at = id === prev.id ? prev : { ...NO_DETAILS, id };
  if (!answer) return at;
  return answer.ok ? { id, track: answer.track, error: null } : { ...at, error: answer };
}

/** Under an artist's free download: what the user does there and what they usually get. */
export function freeHint(fs: FreeDownload[]): string {
  return fs.every((f) => f.direct) ? 'The artist\'s own file · usually WAV or 320 kbps MP3'
    : 'For a follow, a like or an e-mail · usually WAV or 320 kbps MP3';
}

/** The "Qobuz" fact from `next_qobuz_check`: ISO date → "not there yet · looks again on 20 Oct", null → nothing. */
export function qobuzText(next: string | null): string | null {
  if (!next) return null;
  if (next === 'next_sync') return 'not there yet · looks again at the next sync';
  const day = dayMonth(next);
  return day ? `not there yet · looks again on ${day}` : null;
}

// ---------- bought file (part B) ----------
/** The FileDropped event as the page sees it. */
export type DroppedFile = { name: string; path: string | null; readable: boolean; message: string };
export type DropDecision = { do: 'add' } | { do: 'message'; text: string } | { do: 'toast' } | { do: 'ignore' };

/** What the drop zone of `selectedId` does with a FileDropped event (plan Task 67, §6.6). `target` is the to-do item
 *  the window had open when the file came (the `dropTarget` store; callers pass `get(dropTarget)`).
 *  'toast' = nothing selected: the shell (App.svelte) shows the toast. */
export function dropDecision(e: DroppedFile, target: string | null, selectedId: string | null): DropDecision {
  if (target === null) return { do: 'toast' };
  if (target !== selectedId) return { do: 'ignore' };
  if (!e.readable) return { do: 'message', text: e.message };
  return { do: 'add' };
}

/** Whether a refused add can be tried again with the same file: only the answers that came before any job and say
 *  "not now" (another job is running, the console is busy). The permanent refusals ("There is no file at …", macOS's
 *  no access) would give the same answer again. */
export function canRetryAdd(o: { job_id: string | null; kind: string }): boolean {
  return o.job_id === null && (o.kind === 'busy' || o.kind === 'console');
}

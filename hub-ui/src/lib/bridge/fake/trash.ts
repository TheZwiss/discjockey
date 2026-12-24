// Fake mode: Move to Trash (issue 51, plan docs/2026-12-08-issue51-dont-want-plan.md §2.5, §3.2, §4): the rules and the
// words of discjockey/trash.py, the dry run (`move_to_trash_preview`) and the job's result (`move_to_trash`), and the
// Library's `removal` (views.removal_of). The words are the engine's; fake/trash.test.ts reads trash.py and pins them.
// The fake's Trash is nothing: a file that goes is a song that leaves the tracks (the engine forgets it the same way).
import type { FakeState, FakeTrack } from './data';
import { pathOf } from './data';
import { trackPlace } from './library';
import { skippedWhy } from './questions';
import { NEVER_ALL, NEVER_ONE, NO_SONG, goesOnNever, missingScenario, neverSome } from './missingFiles';
import type { RowRemoval, TrashConfirm, TrashItemResult, TrashNote, TrashPreview, TrashPreviewItem, TrashReason, TrashRekordbox,
  TrashResult } from '../types';

/** trash.REASONS (`finder_refused`, `trash_failed` and `stopped` belong to a run the fake never fails) */
export const REASON_WORDS: Partial<Record<TrashReason, string>> = {
  no_song: NO_SONG,
  no_file: 'This song has no file.',
  not_here: "Its file isn't there now: choose Don't want it for it.",
  away: "Its drive isn't connected; plug it in first.",
  folder_missing: "Its folder isn't found; put it back first.",
  check_open: 'Its rekordbox check is still open: finish it first.',
};
/** trash.WILL */
export const WILL = { never: 'Goes to the Trash; never downloaded again', plain: 'Goes to the Trash' };
/** trash.MENU_LABEL and views.REMOVAL_LABELS */
export const REMOVAL_LABELS: Record<RowRemoval['action'], string> = {
  dont_want: "Don't want it…", trash: 'Move to Trash…', never: 'Never download',
};
export const FORGETS_ONE = 'Discjockey forgets its song, your answers about it and any better version waiting for it.';
export const FORGETS_MANY = 'Discjockey forgets their songs, your answers about them and any better version waiting for them.';
export const PUT_BACK = "Finder's Put Back returns a file to where it was; Discjockey then adds it as a song of your own.";
export const RB_HOLDS_TITLE = 'In your rekordbox collection';
export const RB_UNCHECKED_TITLE = 'rekordbox not checked';
/** words.rekordbox_words for the unreadable state, as the window's fake says it */
const RB_UNREADABLE_WHY = "rekordbox's library can't be read";

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** trash.summary: the one line of the dry run and of the finished job */
export function summary(n: number, skipped = 0, done = false): string {
  if (!n) return `Nothing to move: ${plural(skipped, 'file is', 'files are')} skipped.`;
  const tail = skipped ? `; ${skipped} ${skipped === 1 ? 'is' : 'are'} skipped` : '';
  return `${done ? 'Moved' : 'Moves'} ${plural(n, 'file', 'files')} to the Trash${tail}.`;
}

/** trash.why_not: the first reason the song's file can't go now (the fake's files are all on drives with a Trash) */
export function whyNot(t: FakeTrack | undefined): TrashReason | null {
  if (!t) return 'no_song';
  if (!pathOf(t)) return 'no_file';
  if (t.away === 'offline') return 'away';
  if (t.away === 'folder_missing') return 'folder_missing';
  if (t.missing || t.away) return 'not_here';
  return t.rekordbox_check ? 'check_open' : null;
}

/** views.removal_of for a song with a file: `trash` when its file is here (also with an open check, the preview says
 *  why not), `dont_want` when it waits as missing, none when its drive or folder is away */
export function removalOfFile(t: FakeTrack): RowRemoval | null {
  const reason = whyNot(t);
  const action = reason === 'not_here' ? 'dont_want' : reason === null || reason === 'check_open' ? 'trash' : null;
  return action ? { action, label: REMOVAL_LABELS[action] } : null;
}
/** views.removal_of for a playlist song without a file: Never download, as the engine offers it only for a song its sync plan
 *  holds. `planned`: a switched-on playlist holds it, it isn't on Never download and no "same song" question holds it. A
 *  Not found song waits for its next try, so the plan lacks it until it is due (the fake's plan holds a song one day from
 *  its next try, `acquire:retry`). */
export const removalOfWaiting = (t: FakeTrack | null, planned: boolean): RowRemoval | null =>
  (planned && (t?.next_try_days ?? 0) <= 1 ? { action: 'never', label: REMOVAL_LABELS.never } : null);

/** trash.rekordbox_note */
function note(n: number, holding: number, state: TrashRekordbox['state']): TrashNote | null {
  if (state === 'unreadable') {
    return { title: RB_UNCHECKED_TITLE, text: `Discjockey couldn't look in rekordbox's collection just now (${RB_UNREADABLE_WHY}). If rekordbox uses these files, it will show them as missing.` };
  }
  if (state !== 'ready' || !holding) return null;
  const what = n === 1 ? 'this file' : `${holding} of these files`;
  return { title: RB_HOLDS_TITLE, text: `rekordbox has ${what} and will show ${holding === 1 ? 'it' : 'them'} as missing. Put a file back from the Trash and rekordbox finds it again with its cues. Removing a track in rekordbox deletes its beat grid and cues.` };
}

/** trash.confirm_for */
function confirmFor(rows: { never: boolean; file: string; place: string }[], rb: TrashNote | null): TrashConfirm | null {
  const n = rows.length;
  if (!n) return null;
  const k = rows.filter((r) => r.never).length;
  const body = [n === 1 ? FORGETS_ONE : FORGETS_MANY];
  if (k) body.push(n === 1 ? NEVER_ONE : k === n ? NEVER_ALL : neverSome(k));
  body.push(PUT_BACK);
  return { title: n === 1 ? 'Move this file to the Trash?' : `Move ${n} files to the Trash?`, body: body.join(' '),
    confirm_label: 'Move to Trash', tone: 'danger', files: rows.map((r) => ({ name: r.file, place: r.place })), note: rb };
}

/** trash.preview: what Move to Trash would do for `ids`, one item per song in the order asked. Reads only. */
export function previewTrash(s: FakeState, ids: string[]): TrashPreview {
  const state = s.rekordbox_state ?? 'ready';
  const found = [...new Set(ids)].map((id) => ({ id, t: s.tracks.find((x) => x.track_id === id) }));
  const going = found.filter(({ t }) => whyNot(t) === null);
  const asked = going.length > 0;
  const rb: TrashRekordbox = { state: asked ? state : 'none', writing: false,
    holding: asked && state === 'ready' ? going.filter(({ t }) => t!.inRekordbox !== false).length : 0 };
  const items: TrashPreviewItem[] = found.map(({ id, t }) => {
    const reason = whyNot(t);
    const never = reason === null && goesOnNever(t!);
    const path = t ? pathOf(t) : null;
    return { track_id: id, artist: t?.artist ?? '', title: t?.title ?? '', file: path ? path.split('/').pop()! : '',
      place: t && path ? trackPlace(s, t) ?? '' : '', will: reason === null, reason,
      words: reason === null ? (never ? WILL.never : WILL.plain) : REASON_WORDS[reason]!, never,
      upgrade_waiting: !!t?.upgrade, in_rekordbox: asked && state === 'ready' && reason === null ? (t!.inRekordbox === false ? 0 : 1) : null };
  });
  const rows = items.filter((i) => i.will);
  return { items, n: rows.length, ids: rows.map((i) => i.track_id), skipped: items.length - rows.length, words: summary(rows.length, items.length - rows.length),
    why_text: rows.length ? null : skippedWhy(items.map((i) => i.words)),
    confirm: confirmFor(rows, asked ? note(rows.length, rb.holding, rb.state) : null), rekordbox: rb };
}

/** trash.run, as the job runs it: each song is asked again, a song that can't go is skipped with its reason, the others'
 *  files go to the Trash and their songs are forgotten (they leave the tracks; a playlist song goes on `never`). */
export function runTrash(s: FakeState, ids: string[]): TrashResult {
  const results: TrashItemResult[] = [];
  for (const id of new Set(ids)) {
    const t = s.tracks.find((x) => x.track_id === id);
    const reason = whyNot(t);
    if (!t || reason) {
      results.push({ track_id: id, state: 'skipped', reason, words: REASON_WORDS[reason!]!, trashed_to: null });
      continue;
    }
    const never = goesOnNever(t);
    results.push({ track_id: id, state: 'done', reason: null, words: never ? WILL.never : WILL.plain,
      trashed_to: `/Users/you/.Trash/${pathOf(t)!.split('/').pop()}` });
    if (never && !s.never.includes(id)) s.never = [...s.never, id];
    s.tracks.splice(s.tracks.indexOf(t), 1);
  }
  const done = results.filter((r) => r.state === 'done');
  return { results, done: done.map((r) => r.track_id), skipped: results.filter((r) => r.state === 'skipped').map((r) => r.track_id),
    words: summary(done.length, results.length - done.length, true), recovered: [] };
}

// ---------- scenes (`?scenario=…`) for the Library's menu and the Move to Trash question ----------
// All three start from `missing_files`: its songs are the states the menu and the question have words for (a playlist song
// and an own song whose file waits as missing, an away drive, a Never download song, the rest with their file here).
const twelve = new WeakMap<FakeState, string[]>();
/** The scene `trash_twelve`'s files: twelve songs with a file that goes (the question lists all of them). */
export const trashTwelve = (s: FakeState): string[] | undefined => twelve.get(s);

export const trashScenarios: Record<string, (s: FakeState) => void> = {
  /** rekordbox's library can't be read: the question's note is "rekordbox not checked". */
  trash_not_checked(s) {
    missingScenario(s);
    s.rekordbox_state = 'unreadable';
  },
  /** Twelve songs go at once (select them all): the list under the question scrolls, and rekordbox holds each. */
  trash_twelve(s) {
    missingScenario(s);
    const going = s.tracks.filter((t) => whyNot(t) === null);
    // ten playlist songs and two of the user's own: the question's body names both
    const ids = [...going.filter((t) => !t.own).slice(0, 10), ...going.filter((t) => t.own).slice(0, 2)].map((t) => t.track_id);
    if (ids.length < 12) throw new Error('trash_twelve: the scenario has too few files that go');
    twelve.set(s, ids);
  },
  /** A Not found playlist song whose next try is due (the sync's Try again holds it): its menu offers Never download (t3).
   *  In every other scene t3 is five days from its next try and has no item. */
  removal_not_found(s) {
    missingScenario(s);
    const t3 = s.tracks.find((t) => t.track_id === 't3');
    if (!t3) throw new Error('removal_not_found: the plain scenario has no t3');
    t3.next_try_days = 1;
  },
};

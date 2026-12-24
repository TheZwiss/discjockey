// Fake mode: the songs whose file waits as missing (issue 43, plan docs/2026-11-17-missing-files-plan.md §5; issue 51, plan
// docs/2026-12-08-issue51-dont-want-plan.md): the rules
// and the words of discjockey/missing.py, the `missing` of a To-do item and of the track's details, the group's `all`,
// and the scenario `missing_files` (open it with ?scenario=missing_files) that shows every state the plan's shots need.
// The words are the engine's: fake/missingFiles.test.ts reads missing.py and pins each one.
import type { FakeState, FakeTrack } from './data';
import { dateOnly, inMissingGroup, makeUpgrade, pathOf } from './data';
import { placeAt, trackPlace } from './library';
import { MUSIC_DIR, ownTrack } from './aiffScenes';
import { NEVER_BACK } from './switches';
import { skippedWhy } from './questions';
import { groupAllIds, named } from './todoRows';
import type { Confirm, MissingAction, MissingAll, MissingAlso, MissingDetail, MissingItemResult, MissingPreview, MissingPreviewItem,
  MissingReason, MissingResult, MissingView, TodoItem } from '../types';

export const DOWNLOAD_AGAIN: MissingAction = 'download_again';
export const DONT_WANT: MissingAction = 'dont_want';
export const MISSING_ACTIONS: MissingAction[] = [DOWNLOAD_AGAIN, DONT_WANT];
export const BAD_MISSING_ACTION = 'action must be one of download_again, dont_want.';
/** The buttons' words, without the dots (missing.ACTION_WORDS) */
export const ACTION_WORDS: Record<MissingAction, string> = { download_again: 'Download again', dont_want: "Don't want it" };
/** missing.REASONS: `wrong_action` names the action the song gets instead */
export const REASON_WORDS: Record<MissingReason, string> = {
  not_missing: 'Its file is back.',
  away: "Its drive isn't connected; plug it in to decide.",
  folder_missing: "Its folder isn't found; put it back to decide.",
  wrong_action: 'This song gets {other} instead.',
  found_twice: "Delete or move away the copies you don't want; the one left links again.",
  check_open: 'Its rekordbox check is still open: finish it first.',
  place_refused: "The sync couldn't put its better version in; it tries again when that changes.",
  asked: 'You asked for it already: it happens at your next sync.',
  not_asked: 'It was only just found to be missing, so it was left. Ask again to forget it.',  // a real job's scan only
};
/** missing.WILL */
export const WILL = {
  download: 'Downloads again at your next sync',
  place: 'Gets the better version already waiting for it at your next sync; nothing is downloaded',
  dont_want_never: 'Forgotten, and never downloaded again',
  dont_want: 'Forgotten from your library',
};
/** missing.COMES_BACK and the hints built on it */
export const COMES_BACK = 'Put the file back in any watched folder and it links again with everything it had.';
export const HINT_DOWNLOAD = `${COMES_BACK} Or download it again at your next sync, or let it go with Don't want it.`;
export const HINT_PLACE = `${COMES_BACK} Or press Download again: the better version already waiting for it goes in at your next `
  + "sync, and nothing is downloaded. Or let it go with Don't want it.";
export const HINT_DONT_WANT = `${COMES_BACK} Or let it go with Don't want it.`;
export const HINT_DONT_WANT_PARKED = ' Its better version waiting in Upgrade ready goes with it.';
/** the Library's hints: the same first sentence, the end points at To-do or the right-click (its foot has no such buttons) */
export const HINT_DOWNLOAD_LIBRARY = `${COMES_BACK} Or open it in To-do to download it again, or right-click it and choose Don't want it.`;
const HIDDEN_DOWNLOAD = `${COMES_BACK} You hid it from To-do: show hidden tracks there to download it again`;
export const HINT_DOWNLOAD_LIBRARY_HIDDEN = `${HIDDEN_DOWNLOAD}, or right-click it and choose Don't want it.`;
export const HINT_PLACE_LIBRARY = `${COMES_BACK} Or open it in To-do to download it again: the better version already waiting for it `
  + "goes in, and nothing is downloaded. Or right-click it and choose Don't want it.";
export const HINT_PLACE_LIBRARY_HIDDEN = `${HIDDEN_DOWNLOAD}. The better version already waiting for it then goes in, `
  + "and nothing is downloaded. Or right-click it and choose Don't want it.";
export const HINT_DONT_WANT_LIBRARY = `${COMES_BACK} Or right-click it and choose Don't want it.`;
export const HINT_TWICE = "Delete or move away the copies you don't want; the one left links again.";

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/** words.short_day: "12 Nov" in today's year, "12 Nov 2025" otherwise (a plain space, as the engine writes it) */
export function shortDay(iso: string, today: Date): string {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const day = `${d} ${MONTHS[m - 1]}`;
  return y === today.getFullYear() ? day : `${day} ${y}`;
}

/** missing.action_for: a song in a playlist that is not on Never download gets Download again, any other song Don't want it */
export const missingAction = (s: FakeState, t: FakeTrack): MissingAction =>
  (t.in_playlists && !s.never.includes(t.track_id) ? DOWNLOAD_AGAIN : DONT_WANT);
/** missing.also_for: a Download again song gets Don't want it as a second button */
const alsoAction = (s: FakeState, t: FakeTrack): MissingAction | null => (missingAction(s, t) === DOWNLOAD_AGAIN ? DONT_WANT : null);
/** forget.goes_on_never: forgetting the song puts it on Never download (it is in a playlist) */
export const goesOnNever = (t: FakeTrack): boolean => !!t.in_playlists;

/** missing.place_refused: the message of the refusal the sync's phase recorded on the parked upgrade, else null */
export const placeRefused = (t: FakeTrack): string | null => t.upgrade?.auto_refused?.message || null;

/** missing.why_not: the first reason `action` can't run for the song now, else null */
export function whyNot(s: FakeState, t: FakeTrack, action: MissingAction): MissingReason | null {
  if (!t.missing) return 'not_missing';
  if (t.away === 'offline') return 'away';   // its drive isn't there to tell: this wins, for both actions
  if (t.away === 'folder_missing') return 'folder_missing';
  if (action === DOWNLOAD_AGAIN && missingAction(s, t) !== DOWNLOAD_AGAIN) return 'wrong_action';
  if (t.missing.found?.length) return 'found_twice';   // both actions: both copies are there
  if (action === DOWNLOAD_AGAIN) {
    if (t.fileGone) return placeRefused(t) ? 'place_refused' : 'asked';
  } else if (t.rekordbox_check) return 'check_open';
  return null;
}
export const NO_SONG = 'Discjockey has no record of this song.';
export const NEVER_HAD_FILE = 'This song has no missing file.';
/** missing.reason_words; nothing came back for a skipped song with no record (`t` undefined) or with no file */
export function reasonWords(reason: MissingReason, action: MissingAction, t?: FakeTrack): string {
  if (reason === 'not_missing') {
    if (!t) return NO_SONG;
    if (pathOf(t) === null) return NEVER_HAD_FILE;
  }
  if (reason === 'place_refused' && t && placeRefused(t)) return placeRefused(t)!;
  const other = action === DOWNLOAD_AGAIN ? DONT_WANT : DOWNLOAD_AGAIN;
  return REASON_WORDS[reason].replace('{other}', ACTION_WORDS[other]);
}
/** missing.will_words */
export const willWords = (action: MissingAction, upgradeWaiting: boolean, never = false): string =>
  action === DONT_WANT ? (never ? WILL.dont_want_never : WILL.dont_want) : upgradeWaiting ? WILL.place : WILL.download;

const wasIn = (s: FakeState, t: FakeTrack): string => trackPlace(s, t) ?? '';

/** missing.item_detail: the item's one line */
export function itemDetail(s: FakeState, t: FakeTrack): string {
  const found = t.missing!.found ?? [];
  if (found.length) return `In ${found.length} places now · keep one and it links again`;
  const since = shortDay(t.missing!.since, s.now);
  const where = wasIn(s, t);
  return where ? `Missing since ${since} · was in ${where}` : `Missing since ${since}`;
}

/** missing.action_label: the single song's button ("Don't want it…": it asks first) */
const actionLabel = (action: MissingAction): string => ACTION_WORDS[action] + (action === DONT_WANT ? '…' : '');
/** missing.SAID_BY_HINT: the reasons whose words To-do's note `hint` says already, so `foot_note` leaves them out */
const SAID_BY_HINT: MissingReason[] = ['found_twice', 'away', 'folder_missing'];

/** missing._button: one button of a song, the fields the main button and `also` share */
function button(s: FakeState, t: FakeTrack, action: MissingAction) {
  const reason = whyNot(s, t, action);
  const words = reason ? reasonWords(reason, action, t) : null;
  return { action, label: actionLabel(action), tone: action === DONT_WANT ? 'danger' as const : 'filled' as const, why_not: reason, words,
    foot_note: reason && SAID_BY_HINT.includes(reason) ? null : words, will: willWords(action, !!t.upgrade, goesOnNever(t)) };
}

/** missing.dimmed: neither of the song's buttons can run, so a press skips it whichever it is */
export const missingDim = (v: { why_not: string | null; also: { why_not: string | null } | null }): boolean =>
  [v, v.also].every((b) => !b || b.why_not !== null);

/** missing.view: the `missing` of a To-do item, null when the song's file isn't marked missing */
export function missingView(s: FakeState, t: FakeTrack): MissingView | null {
  if (!t.missing) return null;
  const second = alsoAction(s, t);
  const v = { since: t.missing.since.slice(0, 10), place: wasIn(s, t), ...button(s, t, missingAction(s, t)),
    also: second ? (button(s, t, second) as MissingAlso) : null, upgrade_waiting: !!t.upgrade, in_missing_files: inMissingGroup(t) };
  return { ...v, dim: missingDim(v) };
}

function line(s: FakeState, t: FakeTrack): string {
  const found = t.missing!.found ?? [];
  if (found.length) {
    const where = found.map((p) => placeAt(s, p));
    const names = where.length > 1 ? `${where.slice(0, -1).join(', ')} and ${where[where.length - 1]}` : where[0];
    return `Found in ${found.length} places: ${names}.`;
  }
  const since = shortDay(t.missing!.since, s.now);
  const where = wasIn(s, t);
  return where ? `Missing since ${since}. It was in ${where}.` : `Missing since ${since}.`;
}
/** missing._hint: what can be done, by action. To-do's (`library` false) follows `reason` (the song's `why_not`): a
 *  disabled button's action isn't advised; the Library's has no buttons, its foot opens To-do. A song already asked for
 *  (`asked`) says it happens at the next sync in both. */
function hint(t: FakeTrack, action: MissingAction, reason: MissingReason | null, library = false): string {
  if (library) {
    if (reason === 'asked') return `${COMES_BACK} ${REASON_WORDS.asked}`;
    if (t.missing!.found?.length) return HINT_TWICE;
  } else if (reason === 'found_twice') return HINT_TWICE;
  else if (reason === 'away' || reason === 'folder_missing') return REASON_WORDS[reason];
  else if (reason === 'check_open' || reason === 'place_refused') return COMES_BACK;
  else if (reason === 'asked') return `${COMES_BACK} ${REASON_WORDS.asked}`;
  const waiting = !!t.upgrade;
  if (action === DOWNLOAD_AGAIN) {
    if (!library) return waiting ? HINT_PLACE : HINT_DOWNLOAD;
    if (t.hidden) return waiting ? HINT_PLACE_LIBRARY_HIDDEN : HINT_DOWNLOAD_LIBRARY_HIDDEN;
    return waiting ? HINT_PLACE_LIBRARY : HINT_DOWNLOAD_LIBRARY;
  }
  return (library ? HINT_DONT_WANT_LIBRARY : HINT_DONT_WANT) + (waiting ? HINT_DONT_WANT_PARKED : '');
}
/** missing.detail_view: `track().missing`, the view plus its `line`, `hint` and `hint_library` */
export function missingDetail(s: FakeState, t: FakeTrack): MissingDetail | null {
  const v = missingView(s, t);
  return v ? { ...v, line: line(s, t), hint: hint(t, v.action, v.why_not), hint_library: hint(t, v.action, v.why_not, true) } : null;
}

/** missing.select_all_label: the head link's words, from two songs */
const selectAllLabel = (k: number): string | null => (k >= 2 ? `Select all · ${k}` : null);
/** The group's `all`: the items not hidden whose main action or `also` button can run now, by action (what `--all` acts on), and the head link's
 *  `label` over every item not hidden (what Select all selects: a song that can't act too) */
export function missingAll(items: TodoItem[]): { all: MissingAll } {
  const n = (a: MissingAction) => items.filter((r) => !r.hidden && [r.missing, r.missing?.also].some((b) => b?.action === a && b.why_not === null)).length;
  const ids = groupAllIds('missing_file', items);
  return { all: { download_again: n(DOWNLOAD_AGAIN), dont_want: n(DONT_WANT), label: selectAllLabel(ids.length), ids } };
}

// ---------- the two actions: the dry run and the job ----------

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
/** missing.summary: the one line of the dry run, the job's result and the commands. `plain` songs download again, `placed`
 *  get the parked version, `forgotten` are taken out (Don't want it) and `never` of those go on Never download, `skipped`
 *  don't run; `done`: the run is over (Don't want it says "Forgot"). */
export interface SummaryCounts { plain?: number; placed?: number; forgotten?: number; never?: number; skipped?: number }
export function summary(action: MissingAction, c: SummaryCounts, done = false): string {
  const { plain = 0, placed = 0, forgotten = 0, never = 0, skipped = 0 } = c;
  const tail = skipped ? `; ${skipped} ${skipped === 1 ? 'is' : 'are'} skipped` : '';
  if (action === DONT_WANT) {
    if (!forgotten) return `Nothing to forget: ${plural(skipped, 'song is', 'songs are')} skipped.`;
    const also = never ? `; ${never} of them ${never === 1 ? 'is' : 'are'} never downloaded again` : '';
    return `${done ? 'Forgot' : 'Forgets'} ${plural(forgotten, 'song', 'songs')}${also}${tail}.`;
  }
  if (!plain && !placed) return `Nothing to do: ${plural(skipped, 'song is', 'songs are')} skipped.`;
  const it = placed === 1 ? 'it' : 'them';
  if (plain && placed) {
    return `${plural(plain, 'song downloads', 'songs download')} again and ${plural(placed, 'gets', 'get')} the better version `
      + `already waiting for ${it}, at your next sync${tail}.`;
  }
  if (placed) {
    return `${plural(placed, 'song gets', 'songs get')} the better version already waiting for ${it} at your next sync; `
      + `nothing is downloaded${tail}.`;
  }
  return `${plural(plain, 'song downloads', 'songs download')} again at your next sync${tail}.`;
}

/** missing._counts: `summary`'s counts of rows that carry `will`, `upgrade_waiting` and, for Don't want it, `never` */
function counts(action: MissingAction, rows: { will: boolean; upgrade_waiting: boolean; never: boolean }[]): SummaryCounts {
  const will = rows.filter((r) => r.will);
  const skipped = rows.length - will.length;
  if (action === DONT_WANT) return { forgotten: will.length, never: will.filter((r) => r.never).length, skipped };
  const placed = will.filter((r) => r.upgrade_waiting).length;
  return { plain: will.length - placed, placed, skipped };
}

/** missing.FORGETS_ONE / FORGETS_MANY and the sentences of Don't want it's question */
export const FORGETS_ONE = 'Discjockey forgets this song, your answers about it and any better version waiting for it.';
export const FORGETS_MANY = 'Discjockey forgets these songs, your answers about them and any better version waiting for them.';
export const NEVER_ONE = `It is in your playlists and is never downloaded again: ${NEVER_BACK('it')}`;
export const NEVER_ALL = `They are in your playlists and are never downloaded again: ${NEVER_BACK('one')}`;
export const neverSome = (k: number): string => `${k} of them ${k === 1 ? 'is' : 'are'} in your playlists and never downloaded again: ${NEVER_BACK('one')}`;
export const OWN_ONE = 'If its file comes back later, it is added as a new song.';
export const OWN_MANY = 'If a file comes back later, it is added as a new song.';
/** missing.button_label: the selection panel's button over the `n` songs that run */
export const buttonLabel = (action: MissingAction, n: number): string | null =>
  (n ? `${ACTION_WORDS[action]} · ${n}${action === DONT_WANT ? '…' : ''}` : null);
/** missing.confirm_for: Don't want it's question for the songs that run (the plural for several; each sentence only when it applies) */
export function confirmFor(action: MissingAction, going: { never: boolean }[]): Confirm | null {
  const n = going.length;
  if (action !== DONT_WANT || !n) return null;
  const k = going.filter((r) => r.never).length;
  const body = [n === 1 ? FORGETS_ONE : FORGETS_MANY];
  if (k) body.push(n === 1 ? NEVER_ONE : k === n ? NEVER_ALL : neverSome(k));
  if (k < n) body.push(n === 1 ? OWN_ONE : OWN_MANY);
  return { title: n === 1 ? "Don't want this song?" : `Don't want these ${n} songs?`, body: body.join(' '),
    confirm_label: "Don't want it", tone: 'danger' };
}

/** missing.none_line (words.missing_none_text): the panel's line when no action runs for any of these songs */
export function noneLine(songs: { main: MissingAction | null; runs: boolean }[]): string | null {
  if (!songs.length || songs.some((x) => x.runs)) return null;
  const mains = songs.flatMap((x) => (x.main ? [x.main] : []));
  const dontWantOnly = mains.length > 0 && mains.every((m) => m === DONT_WANT);
  return summary(dontWantOnly ? DONT_WANT : DOWNLOAD_AGAIN, { skipped: songs.length });
}

/** missing.none_text: `noneLine` over the songs `ids` */
const noneText = (s: FakeState, ids: string[]): string | null => noneLine(ids.map((id) => {
  const t = s.tracks.find((x) => x.track_id === id);
  return { main: t?.missing ? missingAction(s, t) : null, runs: !!t && MISSING_ACTIONS.some((a) => whyNot(s, t, a) === null) };
}));

/** missing.preview: what `action` would do for `ids`, one item per song in the order asked (a key that is no song is
 *  `not_missing`). Reads only. */
export function previewMissing(s: FakeState, ids: string[], action: MissingAction): MissingPreview {
  const items: MissingPreviewItem[] = ids.map((id) => {
    const t = s.tracks.find((x) => x.track_id === id);
    const reason = t ? whyNot(s, t, action) : 'not_missing';
    const waiting = !!t?.upgrade;
    const never = action === DONT_WANT && !!t && goesOnNever(t);
    return { track_id: id, artist: t?.artist ?? '', title: t?.title ?? '', place: t ? wasIn(s, t) : '',
      since: t?.missing ? t.missing.since.slice(0, 10) : null, will: reason === null, reason,
      words: reason === null ? willWords(action, waiting, never) : reasonWords(reason, action, t), upgrade_waiting: waiting, never };
  });
  const going = items.filter((i) => i.will);
  return { action, items, n: going.length, ids: going.map((i) => i.track_id), skipped: items.length - going.length,
    words: summary(action, counts(action, items)), button: buttonLabel(action, going.length), none_text: noneText(s, ids),
    why_text: going.length ? null : skippedWhy(items.map((i) => i.words)), confirm: confirmFor(action, going) };
}

/**
 * missing.download_again / missing.dont_want, as the job runs them: each song is asked again (`whyNot`), a song the action
 * does not fit is skipped with its reason, never switched to the other action. Download again sets `fileGone` and changes
 * nothing else (the song leaves To-do; the parked version stays); Don't want it forgets the song (it leaves the tracks;
 * a playlist song goes on `never`) with its answers and its parked version, and no music file (there is none). The fake's
 * Sync page lists its never songs from the tracks, so a forgotten song is not listed there (the engine lists it).
 * The result is the engine's `MissingResult`.
 */
export function runMissing(s: FakeState, ids: string[], action: MissingAction): MissingResult {
  const results: MissingItemResult[] = [];
  const rows: { will: boolean; upgrade_waiting: boolean; never: boolean }[] = [];
  for (const id of ids) {
    const t = s.tracks.find((x) => x.track_id === id);
    const reason = t ? whyNot(s, t, action) : 'not_missing';
    if (!t || reason) {
      results.push({ track_id: id, name: named(t, id), action, state: 'skipped', reason, words: reasonWords(reason!, action, t) });
      rows.push({ will: false, upgrade_waiting: false, never: false });
      continue;
    }
    const never = action === DONT_WANT && goesOnNever(t);
    results.push({ track_id: id, name: named(t, id), action, state: 'done', reason: null, words: willWords(action, !!t.upgrade, never) });
    rows.push({ will: true, upgrade_waiting: !!t.upgrade, never });
    if (action === DOWNLOAD_AGAIN) t.fileGone = true;
    else {
      if (never && !s.never.includes(id)) s.never = [...s.never, id];
      s.tracks.splice(s.tracks.indexOf(t), 1);
    }
  }
  return { action, results, done: results.filter((r) => r.state === 'done').map((r) => r.track_id),
    skipped: results.filter((r) => r.state === 'skipped').map((r) => r.track_id),
    n_skipped: results.filter((r) => r.state === 'skipped').length,
    words: summary(action, counts(action, rows), true), recovered: [] };
}

// ---------- the scenario ----------

const OFFLINE_DIR = '/Volumes/Old Drive/Music';
const daysBefore = (s: FakeState, n: number) => dateOnly(new Date(s.now.getTime() - n * 86400000));

/** A parked better version for the song: it turns lossy first (a lossless song has nothing to upgrade). */
function park(s: FakeState, t: FakeTrack): void {
  Object.assign(t, { status: 'not_lossless', cutoff_hz: 16000, codec: 'mp3', kbps: 192 });
  if (t.own) t.audio = { codec: 'mp3', rate: 44100, bits: null, kbps: 192, ext: 'mp3' };
  else Object.assign(t, { source: 'youtube_music' });
  t.upgrade = makeUpgrade(t, 'exact', dateOnly(s.now), false);
}

/** The lossless playlist songs of the plain scenarios a scenario may change (the generated ones: t7 on). */
function playlistPool(s: FakeState): FakeTrack[] {
  return s.tracks.filter((t) => /^t([7-9]|\d\d+)$/.test(t.track_id) && t.in_playlists && !t.hidden && !t.rekordbox_check
    && !t.other && !t.upgrade && !t.away && !t.own && t.status === 'lossless');
}

/** What the scenario `missing_files` made of which song, by track id. */
export type MissingSet = Record<'plain' | 'parked' | 'twice' | 'never' | 'hidden' | 'asked' | 'askedParked' | 'own' | 'ownParked' | 'ownCheck' | 'ownOffline', string>;
const sets = new WeakMap<FakeState, MissingSet>();
/** The scenario's songs for a state it made (tests and shots); undefined for any other state. */
export const missingSet = (s: FakeState): MissingSet | undefined => sets.get(s);

/**
 * `missing_files`: the plain scenario plus eleven songs whose file waits as missing, one for each state of plan §7.5.
 *   plain      playlist song          Download again; "Downloads again at your next sync"
 *   parked     playlist song          Download again with a parked better version: "Gets the better version already waiting…"
 *   twice      playlist song          found in two places: Download again blocked (`found_twice`)
 *   never      playlist song          "Never download" chosen: its main action is Don't want it
 *   hidden     playlist song          hidden: only with Show hidden, left out of the group's `all`
 *   asked      playlist song          Download again was asked (`fileGone`): in no group; Library: next sync; the Sync plan
 *                                     lists its download (`acquire:redownload`)
 *   askedParked playlist song         Download again was asked and a better version is parked: the sync's last phase puts it in
 *                                     (a `place` row of the Auto-upgrade block; no download is planned)
 *   own        own song               Don't want it
 *   ownParked  own song               Don't want it with a parked better version (the hint's extra line)
 *   ownCheck   own song               Don't want it blocked by an open rekordbox check (`check_open`); also in Check in rekordbox
 *   ownOffline own song, drive away   file_state `offline` wins over the missing mark; Don't want it
 */
export function missingScenario(s: FakeState): void {
  const [plain, parked, twice, never, hidden, asked, askedParked] = playlistPool(s);
  if (!askedParked) throw new Error('missing_files: the plain scenario has too few playlist songs');
  const mark = (t: FakeTrack, daysAgo: number, found?: string[]) => { t.missing = { since: daysBefore(s, daysAgo), ...(found ? { found } : {}) }; };
  mark(plain, 6);
  park(s, parked); mark(parked, 3);
  mark(twice, 9, [`${MUSIC_DIR}/Crates/${twice.artist} - ${twice.title}.aiff`, `${MUSIC_DIR}/Old/${twice.artist} - ${twice.title}.aiff`]);
  mark(never, 12); s.never.push(never.track_id);
  mark(hidden, 15); hidden.hidden = true;
  mark(asked, 2); asked.fileGone = true;
  park(s, askedParked); mark(askedParked, 4); askedParked.fileGone = true;

  const own = ownTrack(s, 21), ownParked = ownTrack(s, 22), ownCheck = ownTrack(s, 23), ownOffline = ownTrack(s, 24);
  mark(own, 40);
  park(s, ownParked); mark(ownParked, 21);
  mark(ownCheck, 5); ownCheck.rekordbox_check = { reason: 'renamed', since: daysBefore(s, 8), oldName: `${ownCheck.artist}_-_${ownCheck.title}` };
  // its folder sits on a drive that isn't there: the drive wins over the mark
  s.imp.folders.push({ id: s.imp.nextId++, path: OFFLINE_DIR, kind: 'import', offline: true, imported: 1, waiting: 0, redownload: 0 });
  Object.assign(ownOffline, { dir: OFFLINE_DIR, away: 'offline' as const });
  mark(ownOffline, 30);

  sets.set(s, { plain: plain.track_id, parked: parked.track_id, twice: twice.track_id, never: never.track_id,
    hidden: hidden.track_id, asked: asked.track_id, askedParked: askedParked.track_id, own: own.track_id, ownParked: ownParked.track_id,
    ownCheck: ownCheck.track_id, ownOffline: ownOffline.track_id });
}

export const missingScenarios: Record<string, (s: FakeState) => void> = { missing_files: missingScenario };

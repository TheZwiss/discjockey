// Fake mode only: a run as the fake files it, counted and said as the engine does it (views.py `run_counts`,
// `stopped_after`, `still_waiting`, `run_end` and `run_detail`, words.py `run_did_text`, `took_text`, `run_end_title`,
// `stopped_text` and `waiting_text`; tests/fixtures/parity/sync.json pins them).
import { minutesLong } from '../../format';
import type { EndList, EndNote, EndPart, Result, RunCounts, RunDetail, RunEnd } from '../types';
import { SERVICE_TITLES } from './accountWords';
import { REASONS, syncLine } from './checks';
import { byName, compare } from './library';
import { fold } from './names';
import { byQuality, isoLocal, PART_LABELS, PROBLEM_SECTIONS, SECTION_LABELS, type FakeRun, type FakeTrack } from './data';

/** As views.py: the sections of a file that is lossless or lossy when the run got it. */
const LOSSLESS_SECTIONS = ['new_lossless', 'redownloaded', 'bought', 'replaced', 'swapped', 'added_new', 'upgraded',
  'placed_missing'];
const LOSSY_SECTIONS = ['new_not_lossless', 'fake'];
/** As views.NEW_FILE_SECTIONS and UPGRADED_SECTIONS: a new file in the library, and a better version of a song. */
const NEW_FILE_SECTIONS = ['new_lossless', 'new_not_lossless', 'fake', 'redownloaded', 'bought', 'replaced', 'added_new'];
const UPGRADED_SECTIONS = ['swapped', 'upgraded', 'placed_missing'];
const MOVED_SECTIONS = ['moved', 'adopted'];
/** As report.UNHANDLED_SECTIONS: rows of songs the run did not work on. */
const UNHANDLED_SECTIONS = ['queued', 'upgrade_waits', 'rekordbox_check', 'dropped', 'ambiguous'];
const CHECKED_STATUSES = ['lossless', 'not_lossless', 'fake_lossless'];
/** As report.QUIET_SECTIONS: rows that say nothing happened. */
const QUIET_SECTIONS = ['rekordbox_check', 'skipped'];
const LEFT_OUT = 'left out of this run by you';
const NEW_SINCE_PREVIEW = 'new since the preview, next run';
/** As pacing.AUTO_STOP_AFTER, and pacing.LIMIT_WAITS and PAUSED_WAITS: why a song waits, and for which service. */
const AUTO_STOP_AFTER = 3;
const LIMIT_WAITS = new Map(Object.values(SERVICE_TITLES).map((name) => [`daily ${name} limit reached`, name]));
const PAUSED_WAITS = new Map(Object.values(SERVICE_TITLES).map((name) =>
  [`${name} paused after ${AUTO_STOP_AFTER} failed requests in a row`, name]));
/** As views.NOT_TAKEN_UP: the waits a sync today would meet again. */
const NOT_TAKEN_UP = [LEFT_OUT, ...LIMIT_WAITS.keys()];

/** `views.run_counts`: what a run did, from its results. The newer counts are of songs, each once; the older three of rows. */
export function runCounts(results: Partial<Result>[]): RunCounts {
  const added = new Set<string>();
  const upgraded = new Set<string>();
  const moved = new Set<string>();
  const needs = new Set<string>();
  const notFound = new Set<string>();
  const files = new Map<string, Partial<Result>>();   // per song, the result that last gave it a file
  let lossless = 0;
  let lossy = 0;
  let problems = 0;
  for (const r of results) {
    const { section = '', status = null, track_id: id } = r;
    if (LOSSLESS_SECTIONS.includes(section) && status === 'lossless') lossless++;
    else if (LOSSY_SECTIONS.includes(section) || (LOSSLESS_SECTIONS.includes(section) && status !== null)) lossy++;
    if (PROBLEM_SECTIONS.includes(section)) problems++;
    if (!id) continue;
    if (NEW_FILE_SECTIONS.includes(section)) {
      added.add(id);
      files.set(id, r);
    } else if (UPGRADED_SECTIONS.includes(section)) {
      upgraded.add(id);
      files.set(id, r);
    } else if (MOVED_SECTIONS.includes(section)) {
      moved.add(id);
    } else if (PROBLEM_SECTIONS.includes(section)) {
      needs.add(id);
      if (section === 'missing') notFound.add(id);
    }
  }
  const addedFiles = [...added].map((id) => files.get(id)!);
  const checked = addedFiles.length > 0 && addedFiles.every((r) => CHECKED_STATUSES.includes(r.status ?? ''));
  return { lossless, lossy, problems, moved: moved.size, added: added.size,
    by_quality: checked ? byQuality(addedFiles.map((r) => ({ status: r.status, cutoff_hz: r.cutoff_hz ?? null }) as FakeTrack)) : null,
    upgraded: upgraded.size, needs_you: needs.size, not_found: notFound.size };
}

/** `words.run_did_text`: what a run did, in one line. */
export function runDidText(counts: RunCounts): string {
  const number = (n: number) => n.toLocaleString('en-US');
  const parts = (['added', 'upgraded', 'moved'] as const).filter((key) => counts[key]).map((key) => `${number(counts[key])} ${key}`);
  if (counts.needs_you) parts.push(`${number(counts.needs_you)} ${counts.needs_you === 1 ? 'needs' : 'need'} you`);
  return parts.join(', ') || 'nothing changed';
}

/** `views.stopped_after`: how many different songs a stopped run had done. */
export function stoppedAfter(results: Partial<Result>[]): number {
  return new Set(results.filter((r) => r.track_id && !UNHANDLED_SECTIONS.includes(r.section ?? '')).map((r) => r.track_id)).size;
}

/** `words.took_text`: how long a run took; null when it isn't known, or it finished before it started. */
export function tookText(seconds: number | null): string | null {
  if (seconds === null || seconds < 0) return null;
  return seconds < 60 ? 'under a minute' : minutesLong(seconds / 60);
}

const trackCount = (n: number) => `${n.toLocaleString('en-US')} ${n === 1 ? 'track' : 'tracks'}`;

/** `words.waiting_text`. */
export function waitingText(n: number): string {
  return `${trackCount(n)} ${n === 1 ? 'waits' : 'wait'} for the next sync`;
}

/** `words.stopped_text`: what a stop left behind. */
export function stoppedText(after: number | null, waiting: number): string {
  const when = after === null ? '' : after === 0 ? ' before the first track' : ` after ${trackCount(after)}`;
  return `Stopped by you${when}. Nothing is half done; ${waiting ? waitingText(waiting) : 'the next sync continues'}.`;
}

/** `views.still_waiting`: how many different songs the next sync takes up. */
export function stillWaiting(results: Partial<Result>[]): number {
  return new Set(results.filter((r) => r.section === 'queued' && !NOT_TAKEN_UP.includes(r.note ?? ''))
    .map((r) => r.track_id)).size;
}

const END_WORDS: Record<RunEnd['state'], string> = { finished: 'finished', nothing: 'finished',
  problems: 'finished with some problems', stopped: 'stopped', crashed: "didn't finish" };

/** `views.run_state`. */
export function runState(exit_code: number, crashed: boolean): Exclude<RunEnd['state'], 'nothing'> {
  if (crashed) return 'crashed';
  if (exit_code === 130) return 'stopped';
  return exit_code === 1 ? 'problems' : 'finished';
}

/** `words.run_end_title`. */
export function runEndTitle(state: RunEnd['state'], kind: string): string {
  return `${kind === 'auto_upgrade_only' ? 'Auto-upgrade' : 'Sync'} ${END_WORDS[state]}`;
}

/** `views.run_end`: how a run ended, from its report; `after`: `stoppedAfter` of a stopped one. */
export function runEnd(report: { results: Partial<Result>[]; exit_code: number; kind?: string; crashed?: string },
  after: number | null): RunEnd {
  let state: RunEnd['state'] = runState(report.exit_code, !!report.crashed);
  if (state === 'finished' && report.results.every((r) => QUIET_SECTIONS.includes(r.section ?? ''))) state = 'nothing';
  const note_text = state === 'stopped' ? stoppedText(after, stillWaiting(report.results))
    : state === 'nothing' ? 'Nothing changed.' : null;
  return { state, title_text: runEndTitle(state, report.kind ?? 'sync'), note_text };
}

/** `views.run_detail`'s `sync_rest`: a stopped run with songs waiting that no later run has had (the fake files syncs only). */
export function syncRest(run: FakeRun, runs: FakeRun[]): boolean {
  return run.end.state === 'stopped' && stillWaiting(Object.values(run.sections).flat()) > 0
    && !runs.some((r) => r.run_id > run.run_id);
}

/** As views.COUNTED_SECTIONS: the rows the end screen only counts. */
const COUNTED_SECTIONS = ['checked', 'queued', 'skipped', 'recovered'];
const FILE_FACTS = ['status', 'cutoff_hz', 'source', 'path'] as const;

/** `words.section_title`. */
const sectionTitle = (section: string): string => {
  const said = section.replace(/_/g, ' ');
  return SECTION_LABELS[section] ?? said.charAt(0).toUpperCase() + said.slice(1).toLowerCase();
};
const countText = (n: number) => n.toLocaleString('en-US');

/** `views._one_row_a_song`: one row a song, the row `stands` picks of its rows, with the notes of all of them. */
function oneRowASong(rows: Result[], stands: (mine: Result[]) => Result): Result[] {
  const songs = new Map<string, Result[]>();
  for (const r of rows) songs.set(r.track_id!, [...(songs.get(r.track_id!) ?? []), r]);
  return [...songs.values()].map((mine) => (mine.length === 1 ? mine[0]
    : { ...stands(mine), note: [...new Set(mine.map((r) => r.note).filter(Boolean))].join(' · ') }));
}

/** `views.end_lists`: the rows of a run as the end screen lists them and as it only counts them, each in one part. */
export function endLists(results: Result[], auto: Pick<NonNullable<RunDetail['auto_upgrade']>, 'results'> | null,
  folderOrder: string[], there: (path: string) => boolean = () => true): { lists: EndList[]; rest: EndPart[] } {
  const refused = new Set((auto?.results ?? []).filter((x) => x.state === 'refused').map((x) => x.track));
  const groups = new Map<string, Result[]>();
  const counted = new Map<string, Result[]>();
  const files = new Map<string, Result>();   // per song, the result that last gave it a file
  const push = (into: Map<string, Result[]>, key: string, r: Result) => into.set(key, [...(into.get(key) ?? []), r]);
  for (const r of results) {
    const { section, track_id: id } = r;
    if (id && (NEW_FILE_SECTIONS.includes(section) || UPGRADED_SECTIONS.includes(section))) files.set(id, r);
    if (!id || COUNTED_SECTIONS.includes(section)) { push(counted, section, r); continue; }
    push(groups, PROBLEM_SECTIONS.includes(section) ? 'needs_you'
      : NEW_FILE_SECTIONS.includes(section) ? 'added'
      : section === 'upgraded' ? 'upgraded'
      : section === 'upgrade_waits' ? (refused.has(id) ? 'refused' : 'waiting')
      : section === 'placed_missing' ? 'placed'
      : section === 'rekordbox_check' ? 'rekordbox' : 'other', r);
  }
  const part = (key: string, title_text: string, rows: Result[], count_text = countText(rows.length),
    path: string | null = null): EndPart => ({ key, title_text, count_text, path, rows });
  const one = (key: string, title: string): EndPart[] => (groups.has(key) ? [part(key, title, groups.get(key)!)] : []);

  const added = oneRowASong(groups.get('added') ?? [], (mine) => mine[mine.length - 1]).map((r) => {
    const last = files.get(r.track_id!)!;
    return last.status && last !== r
      ? { ...r, ...Object.fromEntries(FILE_FACTS.map((fact) => [fact, last[fact] ?? null])) } as Result : r;
  });
  const byFolder = new Map<string, Result[]>();
  for (const r of [...added].sort((a, b) => compare(byName(a), byName(b)))) push(byFolder, r.folder, r);
  const rank = (f: string) => { const i = folderOrder.indexOf(f); return i < 0 ? folderOrder.length : i; };
  const folderParts = [...byFolder.keys()].sort((a, b) => compare([rank(a), fold(a), a], [rank(b), fold(b), b]))
    .map((folder) => {
      const rows = byFolder.get(folder)!;
      const path = `Library/${folder}`;
      return part(folder, folder || 'Your music', rows, rows.length === 1 ? '1 new track' : `${countText(rows.length)} new tracks`,
        folder && there(path) ? path : null);
    });

  const needs = oneRowASong(groups.get('needs_you') ?? [], (mine) => mine.reduce((worst, r) =>
    (PROBLEM_SECTIONS.indexOf(r.section) < PROBLEM_SECTIONS.indexOf(worst.section) ? r : worst)));
  const parts: Record<EndList['key'], EndPart[]> = {
    needs_you: needs.length ? [part('needs_you', 'Needs you', needs)] : [],
    added: folderParts,
    auto_upgrade: (['upgraded', 'waiting', 'refused'] as const).flatMap((key) => one(key, PART_LABELS[key])),
    placed: one('placed', sectionTitle('placed_missing')),
    other: one('other', 'Other changes'),
    rekordbox: one('rekordbox', sectionTitle('rekordbox_check')),
  };
  const known = Object.keys(SECTION_LABELS);
  const place = (key: string) => (known.includes(key) ? known.indexOf(key) : known.length);
  const rest = [...counted.keys()].sort((a, b) => place(a) - place(b))
    .map((key) => part(key, sectionTitle(key), counted.get(key)!));
  return { lists: (Object.keys(parts) as EndList['key'][]).filter((key) => parts[key].length)
    .map((key) => ({ key, parts: parts[key] })), rest };
}

/** The words of an end screen's row (`words.end_detail` and its helpers; tests/fixtures/parity/sync.json `detail_*`). */
export const WAITS_FOR_REKORDBOX = 'Waits for rekordbox to be closed';
const UPGRADED_HOW: Record<string, string> = {
  new_aiff: 'Now an AIFF file; rekordbox follows it', in_place: 'Same AIFF, lossless audio' };
const NOTE_EXTRAS = [/Kept your own [^.]*? in rekordbox\./,
  /This file isn't in your rekordbox collection, so there was nothing to keep there\./];

/** `words.upgraded_detail`: what the note adds of its own, else how the song went. */
export function upgradedDetail(note: string, how: string | null): string | null {
  const found = NOTE_EXTRAS.map((re) => re.exec(note)?.[0].replace(/\.$/, '')).filter(Boolean);
  return found.length ? [...new Set(found)].join(' · ') : UPGRADED_HOW[how ?? ''] ?? null;
}

/** `words.refused_detail`. */
export const refusedDetail = (reason: string | null): string => syncLine(REASONS[reason ?? '']) ?? PART_LABELS.refused;

/** `words.other_detail`: the line of a row under "Other changes"; `hasFile`: the song has a file now. */
export function otherDetail(r: Result, hasFile: boolean): string | null {
  if (r.section === 'moved') {
    const from = /^from Library\/([^/]+)\//.exec(r.note ?? '')?.[1];
    return from ? `from ${from}` : null;
  }
  if (r.section === 'adopted') return 'found again after you moved it';
  if (r.section === 'dropped') return hasFile ? 'no longer in a playlist; the file stays' : 'no longer in a playlist';
  return r.badge?.line_text || r.note || null;
}

/** `words.end_detail`: `part` the list, for the Auto-upgrade its part; `auto` the block's row for the song. */
export function endDetail(part: string, r: Result, auto: { reason?: string | null; how?: string | null } | null,
  hasFile: boolean): string | null {
  if (part === 'needs_you') return r.folder || null;
  if (part === 'upgraded') return upgradedDetail(r.note ?? '', auto?.how ?? null);
  if (part === 'waiting') return auto?.reason === 'rekordbox_open' ? WAITS_FOR_REKORDBOX : 'Waits for your next sync';
  if (part === 'refused') return refusedDetail(auto?.reason ?? null);
  if (part === 'other') return otherDetail(r, hasFile);
  return r.note || null;   // added, placed, rekordbox
}

/** As views.END_BUTTONS. */
const END_BUTTONS: Record<string, 'Fix' | 'Review'> = { needs_you: 'Fix', refused: 'Fix', waiting: 'Review', rekordbox: 'Review' };

/** `views.end_button`: the row's button, null when To-do doesn't list the song now (`listed`: as `views.in_todo`, and
 *  for a rekordbox row whether the song has an open check). */
export function endButton(part: string, r: Result, listed: (part: string) => boolean): 'Fix' | 'Review' | null {
  const act = part === 'other' ? (r.section === 'upgrade_ready' ? 'Review' : null) : END_BUTTONS[part] ?? null;
  return act && listed(part) ? act : null;
}

/** `words.end_notes_text`: `n` the songs (`trouble`: the errors only counted), `name` the service. */
export function endNotesText(key: EndNote['key'], n: number, name: string | null): string {
  const many = (one: string, more: string) => (n === 1 ? one : `${countText(n)} ${more}`);
  if (key === 'trouble') return many("1 more error is in the run's report", "more errors are in the run's report");
  if (key === 'upgrades') return many('1 upgrade ready to review', 'upgrades ready to review');
  if (key === 'paused') return `${name} was paused after ${AUTO_STOP_AFTER} failed requests in a row; ${waitingText(n)}`;
  if (key === 'limit') return `The daily ${name} limit was reached; ${trackCount(n)} ${n === 1 ? 'waits' : 'wait'} for another day`;
  if (key === 'new_since') {
    return many('1 new since the check, it waits for the next sync', 'new since the check, they wait for the next sync');
  }
  if (key === 'checked') return `${trackCount(n)} checked, nothing better yet`;
  return waitingText(n);
}

/** As views.TROUBLE_SHOWN. */
const TROUBLE_SHOWN = 5;

/** `views.end_notes`: what the numbers of a run's end can't say, each song counted in one note. */
export function endNotes(results: Partial<Result>[], auto: { line?: string | null } | null, upgrades: number,
  newest: boolean, stopped = false, unread: string[] = []): EndNote[] {
  const notes: EndNote[] = [];
  const note = (key: EndNote['key'], text: string, act_text: EndNote['act_text'] = null) => notes.push({ key, text, act_text });
  const counted = (key: EndNote['key'], n: number, name: string | null = null, act: EndNote['act_text'] = null) => {
    if (n) note(key, endNotesText(key, n, name), act);
  };
  if (auto?.line) note('auto_upgrade', auto.line);
  const errors = results.filter((r) => r.section === 'errors' && !r.track_id && r.note).map((r) => r.note!);
  const shown = errors.length <= TROUBLE_SHOWN ? errors.length : TROUBLE_SHOWN - 1;
  for (const text of errors.slice(0, shown)) note('trouble', text);
  counted('trouble', errors.length - shown);
  for (const said of unread) note('unread', said);
  if (newest) counted('upgrades', upgrades, null, 'Review');

  const waits = new Map<string, string>();
  for (const r of results) {
    if (r.section === 'queued' && r.note !== LEFT_OUT && !waits.has(r.track_id!)) waits.set(r.track_id!, r.note ?? '');
  }
  const paused = new Map<string, number>();
  const limit = new Map<string, number>();
  const add = (into: Map<string, number>, name: string) => into.set(name, (into.get(name) ?? 0) + 1);
  let newSince = 0;
  let waiting = 0;
  for (const why of waits.values()) {
    if (LIMIT_WAITS.has(why)) add(limit, LIMIT_WAITS.get(why)!);
    else if (stopped) continue;
    else if (PAUSED_WAITS.has(why)) add(paused, PAUSED_WAITS.get(why)!);
    else if (why === NEW_SINCE_PREVIEW && newest) newSince++;
    else waiting++;
  }
  for (const name of Object.values(SERVICE_TITLES)) counted('paused', paused.get(name) ?? 0, name);
  for (const name of Object.values(SERVICE_TITLES)) counted('limit', limit.get(name) ?? 0, name);
  counted('new_since', newSince);
  counted('checked', new Set(results.filter((r) => r.section === 'checked' && r.track_id).map((r) => r.track_id)).size);
  counted('waiting', waiting);
  return notes;
}

/** A run as the fake keeps it, filed from its results (`views.run_detail`; `when_text`, `sync_rest`, `notes`, `lists`
 *  and `rest` are added when it is answered). */
export function runDetail(id: string, started: Date, duration_s: number, exit_code: number, results: Result[],
  upgrades_ready: number, auto_upgrade: RunDetail['auto_upgrade'] = null): FakeRun {
  const sections: Record<string, Result[]> = {};
  for (const r of results) (sections[r.section] ??= []).push(r);
  const newFiles = results.filter((r) => NEW_FILE_SECTIONS.includes(r.section) && r.path).map((r) => r.path!);
  const after = exit_code === 130 ? stoppedAfter(results) : null;
  return {
    run_id: id, id: `report:${id}`, kind: 'sync', started: isoLocal(started),
    finished: isoLocal(new Date(started.getTime() + duration_s * 1000)), duration_s, took_text: tookText(duration_s),
    exit_code, end: runEnd({ results, exit_code }, after), said: null, counts: runCounts(results), results,
    stopped_after: after, sections, needs_you: results.filter((r) => PROBLEM_SECTIONS.includes(r.section) && r.track_id),
    for_rekordbox: { new_files: newFiles.length, folders: [...new Set(newFiles.map((p) => p.slice(0, p.lastIndexOf('/'))))].sort() },
    upgrades_ready, report_md: `reports/${id}.md`, queued: results.filter((r) => r.section === 'queued').length,
    folder_order: [], auto_upgrade, section_labels: SECTION_LABELS, part_labels: PART_LABELS,
  };
}

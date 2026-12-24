// Fake mode only: what each row of the Sync plan is, what the plan says of its kinds and what its ticked songs mean, as
// `views.plan_why`, `in_scope`, `plan_section`, `plan_sections`, `plan_kinds`, `plan_scope` and `sync_outlook` say it
// (issue 39, phase 6, V6.7/V6.8). `numberPlan` (plan.ts) puts the facts on a scenario's rows.
import { daysToLoad } from '../../days';
import type { DayBar, DaySegment, EmptyKind, EstimateAccount, OutlookSection, PlanKind, PlanSection, PreviewAction,
  ReadStatus, Service, ServiceUse, SyncKind, SyncOutlook, SyncPreset, SyncPreview } from '../types';
import { gate, minutesEstimate, split, type Money } from './limitsWords';
import { runMinutes } from './minutes';
import { playlistsCount, tracksCount } from './playlists';
import { switchCountTip } from './scope';

export type Scope = { off: string[]; weekly_off: string[] };
export type PreviewWords = Pick<SyncPreview, 'left_out_text' | 'left_out_where_text' | 'limits_text' | 'never_text'
  | 'dropped_text' | 'ambiguous_text' | 'notes_text' | 'up_to_date_text'>;
type Held = Pick<PreviewAction, 'in'>;
type Why = Pick<PreviewAction, 'kind' | 'reason'>;

export const DOWNLOADS = ['acquire', 'upgrade'];

/** `views.plan_why`: why a row is in the plan. */
export function planWhy(a: Why): SyncKind {
  if (a.kind === 'acquire') return a.reason === 'retry' || a.reason === 'redownload' ? a.reason : 'new';
  return a.kind === 'upgrade' ? 'weekly' : 'bought';
}

/** `views._target_on`: a playlist by its own switch; a folder by its own and those of the folders around it (`folders`:
 *  the row's, outer to inner). */
const targetOn = (folders: string[], t: string, off: string[]): boolean =>
  t.startsWith('folder:') ? folders.slice(0, folders.indexOf(t) + 1).every((f) => !off.includes(f)) : !off.includes(t);
const foldersOf = (a: Held) => a.in.filter((t) => t.startsWith('folder:'));

/** `views.collections_on`: any playlist of the row on keeps it; else its innermost folder and those around it must be
 *  on. */
export function collectionsOn(a: Held, off: string[]): boolean {
  if (!a.in.length || a.in.some((t) => t.startsWith('playlist:') && !off.includes(t))) return true;
  const folders = foldersOf(a);
  return folders.length > 0 && targetOn(folders, folders[folders.length - 1], off);
}

/** `views.in_scope` */
export const inScope = (a: Why & Held, scope: Scope): boolean =>
  !scope.weekly_off.includes(planWhy(a)) && collectionsOn(a, scope.off);

/** `views.collection_tips`: each collection holding a row whose kind is on -> its tooltip with the count, a crate under
 *  its own name. */
export function collectionTips(rows: (Why & Held)[], names: Record<string, string>,
  weeklyOff: readonly string[]): Record<string, string> {
  const tracks = new Map<string, number>();
  const said = new Map<string, string>();
  for (const a of rows) {
    if (weeklyOff.includes(planWhy(a))) continue;
    const folders = foldersOf(a);
    for (const t of new Set(a.in)) {
      tracks.set(t, (tracks.get(t) ?? 0) + 1);
      const root = `${names[folders[0]]} › `;
      said.set(t, folders.indexOf(t) > 0 && names[t].startsWith(root) ? names[t].slice(root.length) : names[t]);
    }
  }
  return Object.fromEntries([...tracks].map(([t, n]) => [t, switchCountTip(said.get(t)!, n)]));
}

/** `views.plan_section`: the row's `folder` while that collection is on, else the first playlist on, else the innermost
 *  folder on. */
export function planSection(a: Held & Pick<PreviewAction, 'folder'>, names: Record<string, string>, off: string[]): string {
  const folders = foldersOf(a);
  const home = a.in.find((t) => names[t] === a.folder);
  if (home === undefined || targetOn(folders, home, off)) return a.folder;
  const on = a.in.filter((t) => targetOn(folders, t, off));
  const pick = on.find((t) => t.startsWith('playlist:')) ?? on[on.length - 1];
  return (pick && names[pick]) || a.folder;
}

type Row = Pick<PreviewAction, 'kind' | 'run' | 'why' | 'section' | 'left_out'>;

/** `views.plan_sections`: the sections with a row the sync would take, playlists.txt first, then as the sync reaches
 *  them; `marked`: a row is no plain new song, or is a download that may wait (`left`: today's allowance, null: no
 *  limit). */
export function planSections(rows: Row[], folders: string[], left: number | null): PlanSection[] {
  const taken = rows.filter((a) => !a.left_out).sort((a, b) => (a.run ?? 0) - (b.run ?? 0));
  const mayWait = left !== null && left > 0 && taken.filter((a) => DOWNLOADS.includes(a.kind)).length > left;
  const marked = new Map<string, boolean>();
  for (const a of taken) {
    marked.set(a.section!, (marked.get(a.section!) ?? false) || a.why !== 'new' || (mayWait && DOWNLOADS.includes(a.kind)));
  }
  return [...new Set([...folders, ...marked.keys()])].filter((n) => marked.has(n)).map((name) => ({ name, marked: marked.get(name)! }));
}

/** `words.run_time` */
export function runTime(minutes: number, tracks: number): [string, string] {
  if (!tracks) return ['0', 'min'];
  return minutes <= 0 ? ['1–2', 'min'] : minutesEstimate(minutes);
}

const count = (n: number): string => n.toLocaleString('en-US');

/** `words.service_use`: (the sentence, the number column). */
export function serviceUse(a: EstimateAccount): [string, string] {
  if (a.uses === null) return [`${a.name}: ${count(a.left)} left today · for tracks Qobuz doesn't have`, `${count(a.left)} left`];
  const [about, mark] = a.about ? ['about ', '~'] : ['', ''];
  return [`${a.name}${a.service === 'qobuz' ? ' today' : ''}: uses ${about}${count(a.uses)} of ${count(a.left)} left`,
    `${mark}${count(a.uses)} of ${count(a.left)}`];
}

const SHORT_NAMES: Record<Service, string> = { qobuz: 'Qobuz', youtube: 'YouTube', soundcloud: 'SoundCloud' };

/** `views._service_use` */
function useRow(a: EstimateAccount): ServiceUse {
  const [text, short_text] = serviceUse(a);
  const share = a.uses === null ? null : a.left ? a.uses / a.left : 1;
  return { service: a.service, name: SHORT_NAMES[a.service], text, short_text, share };
}

/** `words.section_ticks` */
export const sectionTicks = (ticked: number, total: number, waiting: number): string =>
  `${count(ticked)} of ${count(total)} ticked${waiting ? ` · ${count(waiting)} next sync` : ''}`;

/** `words.start_blocked_text` */
export function startBlockedText(inScope: number, ticked: number, runTracks: number): string | null {
  if (!inScope) return 'Everything is switched off';
  if (!ticked) return 'Nothing ticked';
  return runTracks ? null : 'Nothing to run today · downloads start tomorrow';
}

type DayPart = 'used' | 'today' | 'later' | 'free';

/** `words.day_segment` */
export function daySegment(part: DayPart, n: number, days: number | null, wholeDay: boolean): string {
  if (part === 'used') return `Used ${count(n)}`;
  if (part === 'today') return `${wholeDay ? 'This sync' : 'Today'} ${count(n)}`;
  if (part === 'free') return `${count(n)} left`;
  if (days === null) return `Later ${count(n)}`;
  return days <= 1 ? `Tomorrow ${count(n)}` : `Later ${count(n)} · ~${count(days)} days`;
}

/** `words.day_bar_empty` */
export function dayBarEmpty(inScope: number, ticked: number): string {
  if (!inScope) return 'Everything switched off';
  return ticked ? 'No downloads' : 'Nothing ticked';
}

/** `views.day_bar`: today against the days after; `used` and `allowance` draw the whole day. */
export function dayBar(today: number, later: number | null, later_days: number | null, empty_text: string,
  used: number | null = null, allowance: number | null = null): DayBar {
  const wholeDay = later !== null && used !== null && allowance !== null;
  const part = (name: DayPart, n: number): DaySegment | null =>
    n > 0 ? { count: n, text: daySegment(name, n, later_days, wholeDay) } : null;
  const parts = { used: part('used', wholeDay ? used! : 0), today: part('today', today), later: part('later', later ?? 0),
    free: part('free', wholeDay && !later ? allowance! - used! - today : 0) };
  const text = Object.values(parts).flatMap((p) => (p ? [p.text] : [])).join(' · ') || empty_text;
  return { ...parts, text, note_text: later === null ? 'No daily limit' : null };
}

/** `words.outlook_waiting` */
export const outlookWaiting = (n: number): string =>
  n === 1 ? '1 ticked waits for the next sync' : `${count(n)} ticked wait for the next sync`;

/** `words.start_label` */
export const startLabel = (runTracks: number): string =>
  runTracks ? `Start sync · ${count(runTracks)} track${runTracks === 1 ? '' : 's'}` : 'Start sync';

/** `views._section_heads` */
function sectionHeads(rows: OutlookRow[], sections: string[], ticked: Set<string>, waits: Set<string>): OutlookSection[] {
  return sections.map((name) => {
    const mine = rows.filter((a) => a.section === name);
    const on = mine.filter((a) => ticked.has(a.id));
    const waiting = on.filter((a) => waits.has(a.id)).length;
    const downloads = on.filter((a) => DOWNLOADS.includes(a.kind)).length;
    return { name, total: mine.length, ticked: on.length, text: sectionTicks(on.length, mine.length, waiting),
      all_wait: waiting > 0 && waiting === downloads, all_ticked: on.length === mine.length, none_ticked: !on.length };
  });
}

export type OutlookRow = Pick<PreviewAction, 'id' | 'kind' | 'run' | 'section' | 'left_out'>;

/** `views.sync_outlook`: what the ticked rows mean before a start; `money`: by service, as `moneys()`; `sections`: the
 *  names of the plan's sections in their order. */
export function syncOutlook(rows: OutlookRow[], selected: string[], money: Money, sections: string[]): SyncOutlook {
  const ticked = new Set(selected);
  const scoped = rows.filter((a) => !a.left_out).sort((a, b) => (a.run ?? 0) - (b.run ?? 0));
  const chosen = scoped.filter((a) => ticked.has(a.id));
  const downloads = chosen.filter((a) => DOWNLOADS.includes(a.kind)).map((a) => a.id);
  const g = gate(money);
  const today = g === null ? downloads.length : Math.min(downloads.length, g.remaining);
  const next_sync = downloads.slice(today);
  const run_tracks = chosen.length - next_sync.length;
  const [time_value_text, time_unit_text] = runTime(runMinutes(today), run_tracks);
  const later = g === null ? null : scoped.filter((a) => DOWNLOADS.includes(a.kind)).length - today;
  const later_days = g !== null && g.limit > 0 ? daysToLoad(later!, g.remaining - today, g.limit) : null;
  const usedUp = g !== null && g.remaining === 0;
  const services = downloads.length ? split(downloads.length, money).filter((a) => !(usedUp && a.left === 0)).map(useRow) : [];
  const blocked_text = rows.length ? startBlockedText(scoped.length, chosen.length, run_tracks) : 'Nothing ticked';
  const empty_text = rows.length ? dayBarEmpty(scoped.length, chosen.length) : 'Nothing ticked';
  const waiting = !usedUp && next_sync.length !== later ? next_sync.length : 0;
  return { run_tracks, time_value_text, time_unit_text, today, later, later_days, next_sync, services,
    limit_reached: usedUp && downloads.length > 0, day_bar: dayBar(today, later, later_days, empty_text),
    waiting_text: waiting ? outlookWaiting(waiting) : null, start_text: startLabel(run_tracks),
    sections: sectionHeads(scoped, sections, ticked, new Set(next_sync)), blocked: blocked_text !== null, blocked_text };
}

/** `words.PLAN_KIND_WORDS`: (label, tip, why) by kind. */
const KIND_WORDS: Record<SyncKind, [string, string, string]> = {
  new: ['New downloads', 'Songs in your playlists with no file yet', 'not downloaded yet'],
  redownload: ['Download again', 'Songs you asked to download again because their file is missing: downloaded at this sync',
    'its file is missing'],
  retry: ['Not found last time', 'Not found last time: looked for again once a week', 'not found last time'],
  weekly: ['Lossy files', "Files that aren't lossless: checked once a week for a lossless copy", 'weekly check'],
  bought: ['Bought files', 'Files you bought, put in their playlists: nothing to download', 'bought file'],
};
const PLAN_KINDS: SyncKind[] = ['new', 'redownload', 'retry', 'weekly', 'bought'];
const SWITCHABLE: SyncKind[] = ['retry', 'weekly'];  // settings.SCOPE_KINDS
const NO_FILE: SyncKind[] = ['new', 'redownload', 'retry'];  // views.ACQUIRE_KINDS

/** `views.plan_kinds`: the kinds the rows have (strip order) and the two that switch, counted in collections on. */
export function planKinds(rows: (Held & Pick<PreviewAction, 'why'>)[], off: string[], weekly_off: string[]):
  [PlanKind[], PlanKind[]] {
  const counted = rows.filter((a) => collectionsOn(a, off));
  const kind = (key: SyncKind): PlanKind => {
    const [label, tip_text, why_text] = KIND_WORDS[key];
    return { key, label, tip_text, why_text, count: counted.filter((a) => a.why === key).length,
      off: weekly_off.includes(key), can_never: NO_FILE.includes(key) };
  };
  return [PLAN_KINDS.filter((k) => rows.some((a) => a.why === k)).map(kind), SWITCHABLE.map(kind)];
}

/** `words.plan_scope_text` */
function planScopeText(tracks: number, playlists: number, folders: number, allOff: boolean): string {
  if (allOff) return 'every playlist and folder switched off';
  if (!tracks) return 'everything switched off';
  const lists = playlistsCount(playlists);
  const crates = folders === 1 ? '1 folder' : `${count(folders)} folders`;
  return `to sync in ${playlists && folders ? `${lists} and ${crates}` : folders ? crates : lists}`;
}

/** `views.plan_scope`: how many rows the sync would take and where they are. */
export function planScope(rows: (Held & Pick<PreviewAction, 'run' | 'section' | 'left_out'>)[],
  names: Record<string, string>, off: string[]): [number, string] {
  if (!rows.length) return [0, ''];
  const taken = rows.filter((a) => !a.left_out).sort((a, b) => (a.run ?? 0) - (b.run ?? 0));
  const isPlaylist = new Map<string, boolean>();
  for (const a of taken) {
    if (!isPlaylist.has(a.section!)) {
      isPlaylist.set(a.section!, a.in.some((t) => t.startsWith('playlist:') && names[t] === a.section));
    }
  }
  const playlists = [...isPlaylist.values()].filter(Boolean).length;
  const allOff = !rows.some((a) => collectionsOn(a, off));
  return [taken.length, planScopeText(taken.length, playlists, isPlaylist.size - playlists, allOff)];
}

/** `words.left_out_text` */
export function leftOutText(leftOut: number, taken: number): string | null {
  if (!leftOut) return null;
  if (!taken) return `${tracksCount(leftOut)} left out`;
  return leftOut === 1 ? '1 more track left out' : `${count(leftOut)} more tracks left out`;
}

/** `words.left_out_where` */
export function leftOutWhere(playlists: boolean, folders: boolean, kinds: boolean): string | null {
  if (!(playlists || folders || kinds)) return null;
  if (!(playlists || folders)) return 'Weekly checks you switched off on the right.';
  const what = playlists && folders ? 'Playlists and folders' : folders ? 'Folders' : 'Playlists';
  return kinds ? `${what} switched off on the left and weekly checks switched off on the right.`
    : `${what} you switched off on the left.`;
}

/** `words.limits_line` */
export function limitsLine(limit: number | null, fits: boolean): string | null {
  return [fits && '✦ fits today', limit !== null && `${count(limit)} a day`].filter(Boolean).join(' · ') || null;
}

const FOLD_WORDS = {
  never: ['your choice, the sync skips it', 'your choice, the sync skips them'],
  dropped: ['nothing is deleted', 'nothing is deleted'], // some never had a file
  ambiguous: ['the sync leaves it alone', 'the sync leaves them alone'],
} as const;

/** `words.plan_fold` */
export function planFold(fold: keyof typeof FOLD_WORDS | 'notes', n: number): string | null {
  if (!n) return null;
  if (fold === 'notes') return n === 1 ? '1 note' : `${count(n)} notes`;
  return `${tracksCount(n)} · ${FOLD_WORDS[fold][n === 1 ? 0 : 1]}`;
}

/** `words.upgrades_ready` */
export const upgradesReady = (n: number): string | null =>
  (n ? (n === 1 ? '1 upgrade ready' : `${n.toLocaleString('en-US')} upgrades ready`) : null);

/** `words.up_to_date_line` */
export const upToDateLine = (playlists: number, tracks: number): string =>
  `${playlistsCount(playlists)} · ${tracksCount(tracks)}`;

/** What `views.sync_preview` says of the object it built: the note on what the switches leave out, the line under the
 *  day bar, the closed lists' lines and the up-to-date line. `rows`: the grouped ones, numbered. */
export function previewWords(rows: (Why & Held & Pick<PreviewAction, 'why' | 'left_out'>)[], taken: number, scope: Scope,
  p: Pick<SyncPreview, 'folders' | 'estimate'> & Partial<Pick<SyncPreview, 'never' | 'dropped' | 'ambiguous' | 'notes'
    | 'empty' | 'in_playlists'>>, presets: Pick<SyncPreset, 'key'>[]): PreviewWords {
  const leftOut = rows.filter((a) => a.left_out);
  const off = leftOut.filter((a) => !collectionsOn(a, scope.off)).flatMap((a) => a.in.filter((t) => scope.off.includes(t)));
  const left = p.estimate?.left ?? null;
  return {
    left_out_text: leftOutText(leftOut.length, taken),
    left_out_where_text: leftOutWhere(off.some((t) => t.startsWith('playlist:')), off.some((t) => t.startsWith('folder:')),
      leftOut.some((a) => scope.weekly_off.includes(a.why))),
    limits_text: limitsLine(left === null ? null : p.estimate!.limit, presets.some((x) => x.key === 'fits')),
    never_text: planFold('never', p.never?.length ?? 0),
    dropped_text: planFold('dropped', p.dropped?.length ?? 0),
    ambiguous_text: planFold('ambiguous', p.ambiguous?.length ?? 0),
    notes_text: planFold('notes', p.notes?.length ?? 0),
    up_to_date_text: p.empty === 'up_to_date' ? upToDateLine(p.folders.length, p.in_playlists ?? 0) : null,
  };
}

/** `words.waiting_answers_text` */
export function waitingAnswersText(n: number): string | null {
  if (n <= 0) return null;
  return n === 1 ? '1 song waits for your answer on the To-do page.'
    : `${n.toLocaleString('en-US')} songs wait for your answer on the To-do page.`;
}

/** `words.deferred_checks_text` */
export function deferredChecksText(n: number): string | null {
  if (n <= 0) return null;
  const allowance = "so today's Qobuz allowance isn't used up.";
  return n === 1 ? `1 first upgrade check of your imported music waits for later runs, ${allowance}`
    : `${n.toLocaleString('en-US')} first upgrade checks of your imported music wait for later runs, ${allowance}`;
}

/** `views.auto_read_due`: whether the page starts the session's automatic read now. */
export const autoReadDue = (status: Pick<ReadStatus, 'auto_read' | 'reading' | 'problem'>, empty: EmptyKind | null,
  syncRunning: boolean): boolean =>
  !status.auto_read && !status.reading && !syncRunning && status.problem !== 'not_set_up' && empty !== 'not_set_up';

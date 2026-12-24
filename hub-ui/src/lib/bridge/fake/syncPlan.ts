// Fake mode only: what each row of the Sync plan is, what the plan says of its kinds and what its ticked songs mean, as
// `views.plan_why`, `in_scope`, `plan_section`, `plan_sections`, `plan_kinds`, `plan_scope` and `sync_outlook` say it
// (issue 39, phase 6, V6.7/V6.8). `numberPlan` (plan.ts) puts the facts on a scenario's rows.
import { daysToLoad } from '../../days';
import type { EmptyKind, PlanKind, PlanSection, PreviewAction, ReadStatus, SyncKind, SyncOutlook } from '../types';
import { gate, minutesEstimate, type Money } from './limitsWords';
import { runMinutes } from './minutes';

export type Scope = { off: string[]; weekly_off: string[] };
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

export type OutlookRow = Pick<PreviewAction, 'id' | 'kind' | 'run' | 'left_out'>;

/** `views.sync_outlook`: what the ticked rows mean before a start; `money`: by service, as `moneys()`. */
export function syncOutlook(rows: OutlookRow[], selected: string[], money: Money): SyncOutlook {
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
  return { run_tracks, time_value_text, time_unit_text, today, later, later_days, next_sync };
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
  const count = (n: number, one: string) => `${n.toLocaleString('en-US')} ${one}${n === 1 ? '' : 's'}`;
  const lists = count(playlists, 'playlist');
  const crates = count(folders, 'folder');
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

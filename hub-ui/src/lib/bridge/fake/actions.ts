// Fake mode only: the buttons an answer offers (`Action`), as discjockey/hub/actions.py builds them: the window's own
// decision functions, moved here and joined into the one list.
import { count, sizeWords } from '../../format';
import type { Action, ActionId, AiffPlan, AiffScope, Library, TodoGroupKey, TrackDetail } from '../types';
import { fileStateText } from './data';
import { filesCount } from './importWords';

/** `shlex.quote`: a word the shell takes as typed. */
const quote = (w: string): string => (/^[A-Za-z0-9_@%+=:,./-]+$/.test(w) ? w : `'${w.replaceAll("'", `'"'"'`)}'`);
/** The command line a person types for a button (`catalog.typed`). */
export const typed = (command: string, ...words: string[]): string => [command, ...words.map(quote)].join(' ');

export const action = (id: ActionId, label: string, command: string,
  more: Partial<Pick<Action, 'tip_text' | 'primary' | 'blocked_text'>> = {}): Action =>
  ({ id, label, tip_text: null, primary: false, command, ...more, blocked: !!more.blocked_text,
    blocked_text: more.blocked_text ?? null });

/** `actions.resume_button` */
export const resumeButton = (batch_id: number, left: number, primary = false): Action =>
  action('batch_resume', `Resume · ${left.toLocaleString('en-US')} left`, typed('batch resume', `aiff:${batch_id}`),
    { tip_text: 'Carry on with the files this batch left', primary });

/** `actions.again_button` over `catalog.typed`: a batch job's request once more, `words` after its `command` */
export const againButton = (id: ActionId, command: string, ...words: string[]): Action =>
  action(id, 'Try again', typed(command, ...words), { primary: true });

/** `actions.way_words` */
export const wayWords = (way: 'same_track' | 'new_track'): [string, string] => ['--way', way.replace('_', '-')];

/** `actions.in_view`: `--in` for a Library view, no words for All tracks */
export const inView = (view: string, key: string | null): string[] =>
  (view === 'all' ? [] : ['--in', key === null ? view : `${view}:${key}`]);

/** `actions.scope_words`: the words a typed `aiff convert` / `aiff rename` names a scope's files with */
export function scopeWords(scope: AiffScope): string[] {
  if (scope.kind === 'tracks') return scope.tracks;
  if (scope.kind === 'cdj') return ['--all', '--todo', 'cdj'];
  return ['--all', ...inView(scope.view, scope.key ?? null)];
}

/** A drive's room as `aiff_plan` counts it, before the words of it (`needs_text`, `free_text`) */
export type DriveRoom = Pick<AiffPlan['space'][number], 'drive' | 'needed' | 'free' | 'enough'>;
type PlanFacts = Pick<AiffPlan, 'scope' | 'kinds' | 'total' | 'rekordbox'> & { space: DriveRoom[] };

/** `words.drive_name` */
export const driveName = (folder: string): string => /^\/Volumes\/([^/]+)/.exec(folder)?.[1] ?? 'this Mac';

/** `actions.plan_block`: why a plan can't run, and its colour; a drive that is too full comes first. */
export function planBlock({ space, rekordbox }: PlanFacts): { text: string; tone: 'problem' | 'muted' } | null {
  const short = space.find((d) => !d.enough);
  if (short) {
    return { tone: 'problem',
      text: `Not enough space on ${driveName(short.drive)}: ${sizeWords(short.needed)} needed, ${sizeWords(short.free)} free` };
  }
  return rekordbox.running && rekordbox.needs_closed ? { tone: 'muted', text: 'Quit rekordbox before you start' } : null;
}

/** `words.aiff_run_label` */
function runLabel(kinds: PlanFacts['kinds'], total: number, cdj: boolean): string {
  if (cdj) return `Convert ${count(total)} to AIFF`;
  if (kinds.every((k) => k.kind === 'name')) {
    return total === 1 ? 'Give 1 file its clean name' : `Give ${count(total)} files their clean names`;
  }
  return `Make ${filesCount(total)} AIFF`;
}

/** `actions.plan_run`: the button that runs a plan; null with no file to change. */
export function planRun(plan: PlanFacts, origin: 'library' | 'todo', only?: 'rename' | null): Action | null {
  const { scope, total } = plan;
  if (!total) return null;
  const method = only ? 'rename' : scope.kind === 'tracks' ? 'convert' : 'make_aiff';
  return action(method, runLabel(plan.kinds, total, scope.kind === 'cdj' || origin === 'todo'),
    typed(only ? 'aiff rename' : 'aiff convert', ...scopeWords(scope)),
    { primary: true, blocked_text: planBlock(plan)?.text ?? null });
}

/** The head button of a To-do group (`actions.group_action`): Resume while its batch is stopped, else Upgrade all or
 *  Convert all from two songs that can run now; null for every other group. */
export function groupAction(key: TodoGroupKey, n: number, stopped?: { batch_id: number; left: number } | null): Action | null {
  if (key !== 'upgrade_ready' && key !== 'cdj') return null;
  if (stopped) return resumeButton(stopped.batch_id, stopped.left);
  if (n < 2) return null;
  return key === 'upgrade_ready'
    ? action('upgrade_all', `Upgrade all · ${n.toLocaleString('en-US')}`, typed('upgrade apply', '--all'))
    : action('make_aiff', `Convert all · ${n.toLocaleString('en-US')}`, typed('aiff convert', '--all', '--todo', 'cdj'));
}

/** The buttons of a Library view's header (`actions.library_actions`): Make AIFF, or Resume while a batch is stopped. */
export function libraryActions(lib: Pick<Library, 'view' | 'key' | 'has_any_file' | 'gone' | 'library_empty' | 'aiff_stopped'>): Action[] {
  if (!lib.has_any_file || lib.gone || lib.library_empty) return [];
  const stopped = lib.aiff_stopped;
  if (stopped) return [resumeButton(stopped.batch_id, stopped.left)];
  return [action('make_aiff', 'Make AIFF…', typed('aiff convert', '--all', ...inView(lib.view, lib.key)),
    { tip_text: 'Make all lossless files AIFF' })];
}

/** `words.aiff_label` */
const aiffLabel = (act: string | null): string => (act === 'rename' ? 'Give it its clean name' : 'Convert to AIFF');

/** The reasons that stop a step the AIFF card still explains (`aiff_plan.BLOCKED`). */
const AIFF_WHY: Record<string, string> = {
  rekordbox_unreadable: "Discjockey can't open rekordbox's library yet, so it can't point your track at the file.",
  cloud: "This track is in rekordbox's Cloud Library Sync, which Discjockey doesn't change yet.",
  rename_blocked: 'Every name this file could take is in use, so it keeps its name for now.',
};

/** `words.aiff_blocked_text`: why the AIFF button is off (null: it can run). */
export function aiffBlockedText(why_not: string | null, act: string | null, rb_state: string, running: boolean): string | null {
  if (why_not && why_not in AIFF_WHY) return AIFF_WHY[why_not];
  if (act !== 'rename' || rb_state === 'none') return null;
  const why = rb_state === 'unreadable' ? "rekordbox's library can't be opened" : running ? 'rekordbox is open' : null;
  return why && `${why}, so Discjockey can't point your track at the new name.`;
}

type ActionsDetail = Pick<TrackDetail, 'track_id' | 'status' | 'file_state' | 'decision' | 'aiff' | 'missing' | 'in_todo'
  | 'hidden' | 'upgrade'>;

/** Convert or Rename for a file that is there, when the step can run or waits for a reason the card explains. */
function aiffStep({ aiff, file_state, track_id }: ActionsDetail, rb_state: string, running: boolean): Action | null {
  if (file_state !== 'here' || !aiff || !(aiff.action || (aiff.why_not && aiff.why_not in AIFF_WHY))) return null;
  const method = aiff.action === 'rename' ? 'rename' : 'convert';
  return action(method, aiffLabel(aiff.action), typed(`aiff ${method}`, track_id),
    { primary: method === 'rename' || !!aiff.cdj || !aiff.lossy,
      blocked_text: aiffBlockedText(aiff.why_not, aiff.action, rb_state, running) });
}

/** A file the user buys can help: the song isn't lossless and no lossless version waits for its decision (a song whose
 *  file waits as missing has none: it takes one while Download again is its action). */
function wantsBoughtFile({ status, missing, upgrade }: ActionsDetail): boolean {
  if (status === 'lossless') return false;
  return missing ? missing.action === 'download_again' : upgrade?.what !== 'lossless version';
}

/** The buttons of one song's details (`actions.track_actions`); `group`: the To-do group it stands in for what it is. */
export function trackActions(detail: ActionsDetail, group: TodoGroupKey | null, rb_state: string, running: boolean): Action[] {
  const { track_id: id, missing, hidden } = detail;
  const free = !detail.decision;
  const step = free ? aiffStep(detail, rb_state, running) : null;
  // a file the CDJs refuse is To-do's CDJ item: the AIFF step stands in for going there
  const todo = free && detail.in_todo && !(step && detail.aiff?.cdj)
    ? action('todo', 'Open in To-do', typed('todo list', '--group', group ?? 'same_song')) : null;
  const offered = (step?.primary ? [step, todo] : [todo, step]).filter((a): a is Action => !!a);
  if (!missing) {
    const hasFile = detail.status !== 'missing';
    offered.push(action('search_candidates', hasFile ? 'Wrong song?' : 'Find a version', typed('version search', id),
      { primary: free && !hasFile }));
    // the dialog's "None of these": the pages leave it out. A file that isn't there can't be moved
    if (hasFile) {
      offered.push(action('reject_current', 'None of these', typed('version reject', id),
        { blocked_text: fileStateText(detail.file_state) }));
    }
  }
  if (wantsBoughtFile(detail)) {
    offered.push(action('add_bought_file', missing ? 'Put its file back' : 'Get a lossless file',
      typed('version add-file', id, 'PATH')));
  }
  if (group === 'other' && detail.file_state === 'here') {
    offered.push(action('show_in_finder', 'Show in Finder', typed('open file', id),
      { primary: free && !offered.some((a) => a.primary) }));
  }
  // a song with an open rekordbox check is not hidden from here: the check comes first
  if (hidden || (group && detail.decision?.kind !== 'check')) {
    offered.push(action('hide', hidden ? 'Unhide' : 'Hide', typed(`track ${hidden ? 'unhide' : 'hide'}`, id)));
  }
  return offered;
}

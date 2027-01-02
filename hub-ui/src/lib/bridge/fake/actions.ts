// Fake mode only: the buttons an answer offers (`Action`), as discjockey/hub/actions.py builds them: the window's own
// decision functions, moved here and joined into the one list.
import type { Action, ActionId, Library, TodoGroupKey, TrackDetail } from '../types';
import { fileStateText } from './data';
import { inScope, scopeKind } from './plan';
import { SEARCH_GAP } from './questions';

/** `shlex.quote`: a word the shell takes as typed. */
const quote = (w: string): string => (/^[A-Za-z0-9_@%+=:,./-]+$/.test(w) ? w : `'${w.replaceAll("'", `'"'"'`)}'`);
/** The command line a person types for a button (`catalog.typed`). */
export const typed = (command: string, ...words: string[]): string => [command, ...words.map(quote)].join(' ');

export const action = (id: ActionId, label: string, command: string,
  more: Partial<Pick<Action, 'tip_text' | 'primary' | 'blocked_text'>> = {}): Action =>
  ({ id, label, tip_text: null, primary: false, command, ...more, blocked: !!more.blocked_text,
    blocked_text: more.blocked_text ?? null });

/** `actions._resume` */
const resume = (batch_id: number, left: number): Action =>
  action('batch_resume', `Resume · ${left.toLocaleString('en-US')} left`, typed('batch resume', `aiff:${batch_id}`),
    { tip_text: 'Carry on with the files this batch left' });

/** The head button of a To-do group (`actions.group_action`): Resume while its batch is stopped, else Upgrade all or
 *  Convert all from two songs that can run now; null for every other group. */
export function groupAction(key: TodoGroupKey, n: number, stopped?: { batch_id: number; left: number } | null): Action | null {
  if (key !== 'upgrade_ready' && key !== 'cdj') return null;
  if (stopped) return resume(stopped.batch_id, stopped.left);
  if (n < 2) return null;
  return key === 'upgrade_ready'
    ? action('upgrade_all', `Upgrade all · ${n.toLocaleString('en-US')}`, typed('upgrade apply', '--all'))
    : action('make_aiff', `Convert all · ${n.toLocaleString('en-US')}`, typed('aiff convert', '--all', '--todo', 'cdj'));
}

/** The buttons of a Library view's header (`actions.library_actions`): Make AIFF, or Resume while a batch is stopped. */
export function libraryActions(lib: Pick<Library, 'view' | 'key' | 'has_any_file' | 'gone' | 'library_empty' | 'aiff_stopped'>): Action[] {
  if (!lib.has_any_file || lib.gone || lib.library_empty) return [];
  const stopped = lib.aiff_stopped;
  if (stopped) return [resume(stopped.batch_id, stopped.left)];
  const where = lib.view === 'all' ? [] : ['--in', lib.key === null ? lib.view : `${lib.view}:${lib.key}`];
  return [action('make_aiff', 'Make AIFF…', typed('aiff convert', '--all', ...where), { tip_text: 'Make all lossless files AIFF' })];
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

export type SearchGap = 'no_playlist' | 'never' | 'switched_off' | 'sync_off' | 'retry_off';

/** `views.search_gap`: why no sync would search for another version of a song; null if one would. `playlists`: those
 *  whose read holds it, `unread`: those no sync reads; `collections`: the song's (`songCollections`), `off` and
 *  `weekly_off`: the Sync page's switches, by the sync's rule on the row it would plan (no file: a retry, no folder). */
export function searchGap(inPlaylist: boolean, playlists: readonly string[] | null, unread: readonly string[],
  never: boolean, collections: string[], off: string[], weekly_off: ('retry' | 'weekly')[]): SearchGap | null {
  if (!playlists?.length && !inPlaylist) return 'no_playlist';
  if (never) return 'never';
  if (playlists?.length && playlists.every((name) => unread.includes(name))) return 'switched_off';
  const row = { kind: 'acquire' as const, reason: 'retry', in: collections };
  if (inScope(row, { off, weekly_off })) return null;
  return weekly_off.some((k) => k === scopeKind(row)) ? 'retry_off' : 'sync_off';
}

/** The buttons of one song's details (`actions.track_actions`); `group`: the To-do group it stands in for what it is,
 *  `gap`: why no sync would search for another version (`searchGap`); `never`: the song is on Never download. */
export function trackActions(detail: ActionsDetail, group: TodoGroupKey | null, rb_state: string, running: boolean,
  gap: SearchGap | null, never: boolean): Action[] {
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
    // the dialog's "None of these": the pages leave it out. `ops.reject_problem`'s rule: nothing for a song in no
    // playlist; blocked, saying why, where the user can change it, or the file isn't there
    if (hasFile && gap !== 'no_playlist') {
      offered.push(action('reject_current', 'None of these', typed('version reject', id),
        { blocked_text: gap ? SEARCH_GAP[gap] : fileStateText(detail.file_state) }));
    }
    // the way off Never download for a song that has a file: the Sync page lists only the songs it would download
    if (hasFile && never) offered.push(action('never_download', 'Allow downloads', typed('track download', id)));
  }
  if (wantsBoughtFile(detail)) {
    // `ops.bought_dest`: nothing is written where the song's drive or watched folder is away
    const away = detail.file_state === 'offline' || detail.file_state === 'folder_missing';
    offered.push(action('add_bought_file', missing ? 'Put its file back' : 'Get a lossless file',
      typed('version add-file', id, 'PATH'), { blocked_text: away ? fileStateText(detail.file_state) : null }));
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

// Fake mode only: the buttons an answer offers (`Action`), as discjockey/hub/actions.py builds them: the window's own
// decision functions, moved here and joined into the one list.
import type { Action, ActionId, Library } from '../types';

/** `shlex.quote`: a word the shell takes as typed. */
const quote = (w: string): string => (/^[A-Za-z0-9_@%+=:,./-]+$/.test(w) ? w : `'${w.replaceAll("'", `'"'"'`)}'`);
/** The command line a person types for a button (`catalog.typed`). */
const typed = (command: string, ...words: string[]): string => [command, ...words.map(quote)].join(' ');

const action = (id: ActionId, label: string, command: string, more: Partial<Pick<Action, 'tip_text'>> = {}): Action =>
  ({ id, label, tip_text: null, primary: false, blocked: false, blocked_text: null, command, ...more });

/** The buttons of a Library view's header (`actions.library_actions`): Make AIFF, or Resume while a batch is stopped. */
export function libraryActions(lib: Pick<Library, 'view' | 'key' | 'has_any_file' | 'gone' | 'library_empty' | 'aiff_stopped'>): Action[] {
  if (!lib.has_any_file || lib.gone || lib.library_empty) return [];
  const stopped = lib.aiff_stopped;
  if (stopped) {
    return [action('batch_resume', `Resume · ${stopped.left.toLocaleString('en-US')} left`,
      typed('batch resume', `aiff:${stopped.batch_id}`), { tip_text: 'Carry on with the files this batch left' })];
  }
  const where = lib.view === 'all' ? [] : ['--in', lib.key === null ? lib.view : `${lib.view}:${lib.key}`];
  return [action('make_aiff', 'Make AIFF…', typed('aiff convert', '--all', ...where), { tip_text: 'Make all lossless files AIFF' })];
}

// The music-folder flow (spec public-release §4): the one place that calls pick_folder → check_music_folder →
// (confirm, the question the check sends) → set_music_folder, so Setup, Settings and the missing screen choose a
// folder the same way. No UI of its own besides confirm(); every step answers like a bridge call (`ok` true with its
// value, or a Fail) and callers show a Fail's message as the Hint under their FolderField or button.
import { api } from './bridge/client';
import type { FolderCheck, Res } from './bridge/types';
import { confirm, confirmOptions } from './components/confirm';
import { saidByWindow } from './copy';
import { bumpData } from './stores/hub';

/** The Mac's folder dialog: the chosen path and how the engine says it (`path_text`), both null when the user
 *  cancelled it, a Fail when the dialog could not open. */
export const chooseFolder = (start: string | null = null): Promise<Res<{ path: string | null; path_text: string | null }>> => api.pick_folder(start);

/** What is in a folder and whether Discjockey can use it. */
export const checkFolder = (path: string): Promise<Res<FolderCheck>> => api.check_music_folder(path);

/** `saved`: the new folder is saved, but Discjockey could not close (quit refused, e.g. busy); it is used the next
 *  time Discjockey opens. */
export type UseResult = Res<{ result: 'bound' | 'restart' | 'saved' | 'cancelled' }>;
export const SAVED_MESSAGE = "The new folder is saved. Discjockey couldn't close just now; it uses the new folder the "
  + 'next time you open it.';

/** Makes `path` the music folder. Asks first when the check says it needs a yes (`needs_yes`: other files in it, or
 *  another folder is open, so the app closes): the question is the check's own `confirm`. `cancelled` when the user
 *  said no; the engine answers `restart` when the app has to close. On `bound` the shell and pages read everything
 *  again. */
export async function useFolder(path: string): Promise<UseResult> {
  const check = await checkFolder(path);
  if (!check.ok) return check;
  // a refusal says why in `line_text` (the check's one line: the engine's `message` for a folder it can't use)
  if (!check.usable) return { ok: false, kind: 'refused', message: check.line_text, said: saidByWindow(check.line_text) };
  if (check.confirm && !(await confirm(confirmOptions(check.confirm)))) return { ok: true, result: 'cancelled' };
  const r = await api.set_music_folder(check.path);
  if (!r.ok) return r;
  if (r.restart) {
    const q = await api.quit();
    return { ok: true, result: q.ok ? 'restart' : 'saved' };
  }
  bumpData();
  return { ok: true, result: 'bound' };
}

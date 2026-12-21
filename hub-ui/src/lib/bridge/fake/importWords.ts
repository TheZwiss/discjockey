// The words and decisions of the music folder, the watched folders and the import, as the engine says them (words.py
// `# --- Watched folders and import ---`, views.py `# --- The music folder ---`). The fake builds the fields the window
// used to work out; tests/fixtures/parity/settings.json holds the cases both sides run.
import type { Confirm, FolderCheck, MusicStatus } from '../types';
import { shortPath } from './settingsWords';

export const CLOSE_TITLE = 'Discjockey closes to use the new folder';
export const CLOSE_BODY = 'Your music stays where it is. To move it, move the folder in Finder first, then choose it here.';
export const CLOSE_LABEL = 'Close and use it';
export const OTHER_FILES_TITLE = 'Use a folder with other files in it?';
export const OTHER_FILES_BODY = 'Other files are in it. Discjockey adds its folders next to them.';
export const OTHER_FILES_LABEL = 'Use this folder';

/** `MusicStatus` from the facts the fake keeps: `ready` (chosen and there) and `path_text` (views.music_status). */
export type MusicFacts = Omit<MusicStatus, 'ready' | 'path_text'>;
export function musicStatus(m: MusicFacts, home: string): MusicStatus {
  return { ...m, ready: m.state === 'ok', path_text: m.path === null ? null : shortPath(m.path, home) };
}

type CheckFacts = Pick<FolderCheck, 'path' | 'usable' | 'problem' | 'kind'>;

/** `needs_yes` and `confirm` of a folder check (views.music_confirm): a usable folder with other files asks, and so does
 *  a folder that is not the one open (`openPath`) while one is open: the window closes. One question for both. */
export function musicConfirm(check: CheckFacts, openPath: string | null): { needs_yes: boolean; confirm: Confirm | null } {
  const usable = check.usable && !check.problem;
  const other = usable && check.kind === 'other_files';
  const closes = usable && openPath !== null && check.path !== openPath;
  const confirm: Confirm | null = closes
    ? { title: CLOSE_TITLE, body: other ? `${OTHER_FILES_BODY} ${CLOSE_BODY}` : CLOSE_BODY, confirm_label: CLOSE_LABEL, tone: 'primary' }
    : other ? { title: OTHER_FILES_TITLE, body: OTHER_FILES_BODY, confirm_label: OTHER_FILES_LABEL, tone: 'primary' } : null;
  return { needs_yes: confirm !== null, confirm };
}

/** What `check_music_folder` adds to a check: the path as the page says it and the question (the open music folder is the
 *  one `music` names while it is `ok`). */
export function musicCheck(check: CheckFacts, music: Pick<MusicStatus, 'state' | 'path'> | null, home: string) {
  return { path_text: shortPath(check.path, home), ...musicConfirm(check, music?.state === 'ok' ? music.path : null) };
}

// The words and decisions of the music folder, the watched folders and the import, as the engine says them (words.py
// `# --- Watched folders and import ---`, views.py `# --- The music folder ---`). The fake builds the fields the window
// used to work out; tests/fixtures/parity/settings.json holds the cases both sides run.
import type { Confirm, FolderCheck, ImportPhase, ImportStatus, MusicStatus, WatchedFolders } from '../types';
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

// ---------- the import card (words.py `import_phase`, `import_stopped`, `import_done`; views.import_status) ----------
/** A count as people read it: 1,240 (words.count). */
export const count = (n: number): string => n.toLocaleString('en-US');
/** "1 file" · "1,240 files" (words.files_count). */
export const filesCount = (n: number): string => (n === 1 ? '1 file' : `${count(n)} files`);

const PHASE_LINES: Record<ImportPhase, (done: string, total: string) => string> = {
  scan: () => 'Looking for music files',
  facts: (done, total) => `Reading what your files are · ${done} of ${total}`,
  tags: (done, total) => `Reading tags · ${done} of ${total}`,
  sound: (done, total) => `Checking the sound · ${done} of ${total}`,
  link: () => 'Linking to your playlists',
};
/** The line of a running import's phase (`ImportProgress.text`). */
export const phaseLine = (phase: ImportPhase, done: number, total: number): string => PHASE_LINES[phase](count(done), count(total));
/** How far the phase got, 0..1; null while there is nothing to count (`ImportProgress.share`). */
export function phaseShare(phase: ImportPhase, done: number, total: number): number | null {
  if (phase === 'scan' || phase === 'link' || total <= 0) return null;
  return Math.max(0, Math.min(1, done / total));
}
export const stoppedLine = (left: number): string => `Import stopped with ${filesCount(left)} to go. It carries on where it stopped.`;
export const doneLine = (files: number): string => `Imported ${filesCount(files)}.`;
/** Continue import is offered: files wait and no import runs. */
export const canContinue = (running: boolean, waiting: number): boolean => waiting > 0 && !running;

/** The import job's facts `views.import_status` reads: an import runs (`phase`, `done`, `total` its newest progress, null
 *  before the first) and this process's own last import's end (`files` the result's). */
export type ImportJobFacts = {
  running: boolean; phase: ImportPhase | null; done: number; total: number;
  finished: { ok: boolean; problem: string | null; message: string; files: number } | null;
};
/** `ImportStatus` from the job's facts and the folders' answer (views.import_status). */
export function importView(job: ImportJobFacts, folders: Pick<WatchedFolders, 'waiting' | 'stopped'>): ImportStatus {
  const { waiting } = folders, fin = job.finished;
  const idle: ImportStatus = { state: 'idle', phase: null, state_text: null, share: null, waiting,
    can_continue: canContinue(job.running, waiting), tone: 'default' };
  if (job.running) {
    const phase = job.phase ?? 'scan';
    return { ...idle, state: 'running', phase, state_text: phaseLine(phase, job.done, job.total), share: phaseShare(phase, job.done, job.total) };
  }
  if (folders.stopped && waiting > 0) return { ...idle, state: 'stopped', state_text: stoppedLine(waiting) };
  if (fin && fin.problem !== 'stopped') {
    if (fin.ok) return { ...idle, state: 'done', state_text: fin.message || doneLine(fin.files), tone: 'good' };
    if (fin.message) return { ...idle, state: 'failed', state_text: fin.message, tone: 'problem' };
  }
  return idle;
}

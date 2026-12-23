// The words and decisions of the music folder, the watched folders and the import, as the engine says them (words.py
// `# --- Watched folders and import ---`, views.py `# --- The music folder ---`). The fake builds the fields the window
// used to work out; tests/fixtures/parity/settings.json holds the cases both sides run.
import type { Confirm, FolderCheck, ImportPhase, ImportStatus, MusicStatus, RemovalPreview, SettingsRowLine, UnreadableFile, WatchedFolderRow,
  WatchedFolders } from '../types';
import { FILE_STATE_WORDS } from '../../format';
import { fold } from './names';
import { shortPath } from './settingsWords';

/** A watched folder's row when the folder isn't found (moved, renamed or deleted; the row keeps its ×). */
const FOLDER_NOT_FOUND_LINE = 'Folder not found: moved, renamed or deleted? Put it back or remove it here.';
const CLOSE_TITLE = 'Discjockey closes to use the new folder';
const CLOSE_BODY = 'Your music stays where it is. To move it, move the folder in Finder first, then choose it here.';
const CLOSE_LABEL = 'Close and use it';
const OTHER_FILES_TITLE = 'Use a folder with other files in it?';
const OTHER_FILES_BODY = 'Other files are in it. Discjockey adds its folders next to them.';
const OTHER_FILES_LABEL = 'Use this folder';

/** `MusicStatus` from the facts the fake keeps: `ready` (chosen and there), `path_text` and `suggested_text` (views.music_status). */
export type MusicFacts = Omit<MusicStatus, 'ready' | 'path_text' | 'suggested_text'>;
export function musicStatus(m: MusicFacts, home: string): MusicStatus {
  return { ...m, ready: m.state === 'ok', path_text: m.path === null ? null : shortPath(m.path, home),
    suggested_text: shortPath(m.suggested, home) };
}

type CheckFacts = Pick<FolderCheck, 'path' | 'usable' | 'problem' | 'kind' | 'message'>;

/** the sentence under a usable folder, by what it holds (words.FOLDER_CHECK_LINES) and its tone (views.FOLDER_LINE_TONES) */
const FOLDER_LINES: Record<NonNullable<FolderCheck['kind']>, [FolderCheck['line_tone'], string]> = {
  new: ['good', 'Discjockey makes this folder.'],
  empty: ['good', 'An empty folder.'],
  discjockey_library: ['good', 'Your Discjockey library is here; it is used as it is.'],
  other_files: ['warn', OTHER_FILES_BODY],
};

/** `line_text` and `line_tone` of a folder check (views.folder_line): what a usable folder holds, or why it cannot be used. */
export function folderCheckLine(check: CheckFacts): Pick<FolderCheck, 'line_text' | 'line_tone'> {
  if (check.problem || !check.usable || !check.kind) return { line_text: check.message ?? '', line_tone: 'problem' };
  const [line_tone, line_text] = FOLDER_LINES[check.kind];
  return { line_text, line_tone };
}

/** Whether using `path` closes the window: another music folder is open (views.closes_window). */
const closesWindow = (path: string, openPath: string | null): boolean => openPath !== null && path !== openPath;

/** `needs_yes` and `confirm` of a folder check (views.music_confirm): a usable folder with other files asks, and so does
 *  a folder that is not the one open (`openPath`) while one is open: the window closes. One question for both. */
function musicConfirm(check: CheckFacts, openPath: string | null): { needs_yes: boolean; confirm: Confirm | null } {
  const usable = check.usable && !check.problem;
  const other = usable && check.kind === 'other_files';
  const confirm: Confirm | null = usable && closesWindow(check.path, openPath)
    ? { title: CLOSE_TITLE, body: other ? `${OTHER_FILES_BODY} ${CLOSE_BODY}` : CLOSE_BODY, confirm_label: CLOSE_LABEL, tone: 'primary' }
    : other ? { title: OTHER_FILES_TITLE, body: OTHER_FILES_BODY, confirm_label: OTHER_FILES_LABEL, tone: 'primary' } : null;
  return { needs_yes: confirm !== null, confirm };
}

/** What `check_music_folder` adds to a check: the path as the page says it, the line under it and the question (the open
 *  music folder is the one `music` names while it is `ok`). */
export function musicCheck(check: CheckFacts, music: Pick<MusicStatus, 'state' | 'path'> | null, home: string) {
  return { path_text: shortPath(check.path, home), ...folderCheckLine(check), ...musicConfirm(check, music?.state === 'ok' ? music.path : null) };
}

// ---------- the import card (words.py `import_phase`, `import_stopped`, `import_done`; views.import_status) ----------
/** A count as people read it: 1,240 (words.count). */
const count = (n: number): string => n.toLocaleString('en-US');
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
/** Under a watched folder's own list of crates (Library, Settings' switches), when the sidebar lists none of the
 *  (too many) crates (words.crates_too_many_note). */
export const tooManyText = (crates: number): string =>
  `${count(crates)} folders with music, too many for the sidebar: switch on the ones you want there.`;
export const stoppedLine = (left: number): string => `Import stopped with ${filesCount(left)} to go. It carries on where it stopped.`;
export const doneLine = (files: number): string => `Imported ${filesCount(files)}.`;
/** Continue import is offered: files wait and no import runs. */
const canContinue = (running: boolean, waiting: number): boolean => waiting > 0 && !running;

/** The import job's facts `views.import_status` reads: an import runs (`job_id`, `stopping` a stop was asked, `phase`,
 *  `done`, `total` its newest progress, null before the first) and this process's own last import's end (`files` the result's). */
export type ImportJobFacts = {
  running: boolean; job_id: string | null; stopping: boolean; phase: ImportPhase | null; done: number; total: number;
  finished: { ok: boolean; problem: string | null; message: string; files: number } | null;
};
/** `ImportStatus` from the job's facts and the two counts (views.import_status). */
export function importView(job: ImportJobFacts, waiting: number, stopped: boolean): ImportStatus {
  const fin = job.finished;
  const idle: ImportStatus = { state: 'idle', job_id: null, stopping: false, phase: null, state_text: null, share: null, waiting,
    can_continue: canContinue(job.running, waiting), tone: 'default', mark_tone: 'warn' };
  if (job.running) {
    const phase = job.phase ?? 'scan';
    return { ...idle, state: 'running', job_id: job.job_id, stopping: job.stopping, phase,
      state_text: phaseLine(phase, job.done, job.total), share: phaseShare(phase, job.done, job.total) };
  }
  if (stopped && waiting > 0) return { ...idle, state: 'stopped', state_text: stoppedLine(waiting) };
  if (fin && fin.problem !== 'stopped') {
    if (fin.ok) return { ...idle, state: 'done', state_text: fin.message || doneLine(fin.files), tone: 'good', mark_tone: 'good' };
    if (fin.message) return { ...idle, state: 'failed', state_text: fin.message, tone: 'problem', mark_tone: 'problem' };
  }
  return idle;
}

// ---------- the watched folders (words.py `folder_state` and the lines after it; views.folder_texts, removal_confirm) ----------
/** "1 folder" · "2 folders" (words.folders_count). */
const foldersCount = (n: number): string => (n === 1 ? '1 folder' : `${count(n)} folders`);

/** A folder's state line (words.folder_state): the Library is always watched; an import says how many of its own files wait. */
function folderLine(kind: WatchedFolderRow['kind'], state: WatchedFolderRow['state'], waiting: number): string {
  if (kind === 'library') return 'Always watched';
  switch (state) {
    case 'online': return 'Online';
    case 'offline': return FILE_STATE_WORDS.offline;
    case 'missing': return FOLDER_NOT_FOUND_LINE;
    case 'scanning': return 'Checking for new files';
    case 'importing':
      if (waiting <= 0) return 'Importing';
      return waiting === 1 ? '1 file waiting' : `Importing · ${count(waiting)} waiting`;
  }
}
/** A row's mark (`WatchedFolderRow.tone`): good readable, warn away, null while an import works on it. */
function folderMark(state: WatchedFolderRow['state']): WatchedFolderRow['tone'] {
  if (state === 'offline' || state === 'missing') return 'warn';
  return state === 'scanning' || state === 'importing' ? null : 'good';
}
/** Two watched folders may share a name (case apart); then the short path tells them apart. */
const sharesName = (f: Pick<WatchedFolderRow, 'id' | 'name'>, all: Pick<WatchedFolderRow, 'id' | 'name'>[]): boolean =>
  all.some((o) => o.id !== f.id && fold(o.name) === fold(f.name));
/** The folder as a sentence names it (words.folder_label). */
const folderLabel = (name: string, path: string, shared: boolean, home: string): string =>
  (shared ? `${name} (${shortPath(path, home)})` : name);
/** A watched folder's Remove button (words.remove_row_text). */
const removeRowText = (label: string): string => `Remove ${label}`;
/** Settings' `folders` row (words.folders_row_line): the first folder away, else how many folders and files. */
function foldersRowLine(away: { state: string; name: string; path: string; shared: boolean } | null, imports: number,
  files: number, home: string): string {
  if (away) {
    const label = folderLabel(away.name, away.path, away.shared, home);
    return away.state === 'offline' ? `${label} is offline` : `${label} isn't found`;
  }
  return imports ? `${foldersCount(imports)} · ${filesCount(files)}` : 'Library only';
}
const unreadableLabel = (n: number): string => `Couldn't read (${count(n)})`;
/** Where an unreadable file is, not its name again (words.unreadable_where). */
function unreadableWhere(path: string, rootPath: string | null, rootName: string | null, home: string): string {
  const dir = path.includes('/') ? path.replace(/\/[^/]*$/, '') : '';
  if (rootPath === null || rootName === null) return shortPath(dir, home);
  const base = rootPath.replace(/\/+$/, '');
  if (dir === base || !dir.startsWith(`${base}/`)) return rootName;
  return dir.slice(base.length + 1);
}
/** The question before a watched folder is removed (views.removal_confirm); `where` leads the body when another folder has the name. */
export function removeWords(p: Pick<RemovalPreview, 'name' | 'files' | 'redownload'>, where: string | null): Confirm {
  const lead = where ? `This is the folder at ${where}. ` : '';
  const forget = `Discjockey forgets its ${filesCount(p.files)}. The files stay where they are.`;
  const again = p.redownload <= 0 ? ''
    : p.redownload === 1
      ? ' 1 song from your playlists had its only copy there. It will be downloaded again at the next sync.'
      : ` ${count(p.redownload)} songs from your playlists had their only copy there. They will be downloaded again at the next sync.`;
  return { title: `Remove ${p.name}?`, body: lead + forget + again, confirm_label: 'Remove folder', tone: 'danger' };
}

export type FolderFacts = Omit<WatchedFolderRow, 'state_text' | 'tone' | 'files_text' | 'label_text' | 'remove_text' | 'path_text' | 'too_many_text' | 'crate_switches'>;
export type UnreadableFacts = Omit<UnreadableFile, 'name' | 'where_text'>;
/** `WatchedFolders` from the facts of its folders and files (views.folder_texts): every row's and file's words, and the list's. */
export function folderTexts(answer: { folders: FolderFacts[]; unreadable: UnreadableFacts[]; waiting: number; stopped: boolean },
  home: string): WatchedFolders {
  const { folders: rows } = answer;
  const folders: WatchedFolderRow[] = rows.map((r) => {
    const label = folderLabel(r.name, r.path, sharesName(r, rows), home);
    return { ...r, state_text: folderLine(r.kind, r.state, r.waiting), tone: folderMark(r.state),
      files_text: filesCount(r.files), label_text: label, remove_text: r.kind === 'import' ? removeRowText(label) : null,
      path_text: shortPath(r.path, home), too_many_text: r.too_many ? tooManyText(r.crates.length) : null,
      crate_switches: r.kind === 'import' && r.crates.length > 0 };
  });
  const imports = rows.filter((r) => r.kind === 'import');
  const first = imports.find((r) => r.state === 'offline' || r.state === 'missing');
  const away = first ? { state: first.state, name: first.name, path: first.path, shared: sharesName(first, rows) } : null;
  const unreadable = answer.unreadable.map((u) => {
    const root = rows.find((r) => r.id === u.folder_id);
    return { ...u, name: u.path.split('/').filter(Boolean).at(-1) ?? u.path,
      where_text: unreadableWhere(u.path, root?.path ?? null, root?.name ?? null, home) };
  });
  const row: SettingsRowLine = { id: 'folders', tone: first ? 'warn' : imports.length ? 'good' : 'none',
    line_text: foldersRowLine(away, imports.length, imports.reduce((n, r) => n + r.files, 0), home), card_tone: 'default' };
  return { ...answer, folders, unreadable, watching: imports.length > 0,
    unreadable_text: unreadable.length ? unreadableLabel(unreadable.length) : null, row };
}

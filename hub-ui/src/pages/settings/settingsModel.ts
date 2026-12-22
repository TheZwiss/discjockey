// Settings (spec settings-setup §3): the rows' names, leads and groups, which are the window's own words, and the page's
// one small rule about its jobs. What each row says (its mark, its line, the colour of its panel's card, the row that
// opens first) is the engine's, sent with `setup_status` (`rows`, `attention`).
import type { ImportStatus, JobSnap, SettingsRowLine, StateTone, ToolsChange } from '$lib/bridge/types';
import type { LogoKey } from '$lib/components/serviceLogos';
import { SETTINGS_ROWS } from '$lib/router';

// the rows are the window's own list (the address `#/settings/<row>` names one; a test pins it to the engine's `SETTINGS_ROWS`)
export type SettingsRow = (typeof SETTINGS_ROWS)[number];
export { SETTINGS_ROWS };
export const ROW_GROUPS: { label: string; rows: SettingsRow[] }[] = [
  { label: 'Downloads', rows: ['qobuz', 'youtube', 'soundcloud'] },
  // the services Discjockey reads playlists from with a choice of their own (sources round problem 3)
  { label: 'Reading playlists', rows: ['spotify', 'youtube_music'] },
  // the watched folders sit with the music folder: both say where Discjockey looks for music on this Mac; Upgrades acts
  // on the files and the rekordbox library of this Mac too (stage C plan §0.12)
  { label: 'This Mac', rows: ['music', 'folders', 'upgrades', 'programs', 'about', 'reports'] },
];
export const ROW_NAMES: Record<SettingsRow, string> = {
  qobuz: 'Qobuz', youtube: 'YouTube Premium', soundcloud: 'SoundCloud Go+', spotify: 'Spotify',
  youtube_music: 'YouTube Music', music: 'Music folder',
  folders: 'Watched folders', upgrades: 'Upgrades', programs: 'Programs',
  about: 'About Discjockey', reports: 'Reports',
};
/** Each row's lead in one 14 px box (`heavy`: a glyph drawn with thin strokes, the arrow ↑, set bolder and a size up so it
 *  weighs what the boxy ▤ ◫ ⌘ ☰ weigh in the same group); a service's row its own coloured logo (ServiceMark; sources round problem 3:
 *  every service row has its logo, YouTube's for Premium), the others a glyph in the sidebar's style. */
export type RowLead = { logo: LogoKey } | { glyph: string; heavy?: boolean };
export const ROW_LEADS: Record<SettingsRow, RowLead> = {
  qobuz: { logo: 'qobuz' }, youtube: { logo: 'youtube' }, soundcloud: { logo: 'soundcloud' }, spotify: { logo: 'spotify' },
  youtube_music: { logo: 'youtubemusic' }, music: { glyph: '▤' }, folders: { glyph: '◫' }, upgrades: { glyph: '↑', heavy: true }, programs: { glyph: '⌘' },
  about: { glyph: '©' }, reports: { glyph: '☰' },
};
export function isSettingsRow(v: string | undefined): v is SettingsRow {
  return !!v && (SETTINGS_ROWS as readonly string[]).includes(v);
}
export type AccountRow = 'qobuz' | 'youtube' | 'soundcloud';
/** The download services' rows: their panel is an AccountPanel. */
export function isAccountRow(r: SettingsRow): r is AccountRow {
  return r === 'qobuz' || r === 'youtube' || r === 'soundcloud';
}

/** The hub's write job when it is this card's own (Spotify's Connect: `setup_spotify_login`; Programs' update and
 *  Go back: `update_tools`, `rollback_tools`), so a panel opened while it runs, or after it ended, picks it up: its
 *  id to wait for while it runs, else how it ended. null: no job, or another kind. */
export function cardJob(job: JobSnap | null, kind: 'setup_spotify_login' | 'update_tools' | 'rollback_tools'):
  { id: string; running: true } | { id: string; running: false; finished: JobSnap['finished'] } | null {
  if (!job || job.kind !== kind) return null;
  return job.running ? { id: job.id, running: true } : { id: job.id, running: false, finished: job.finished };
}

/** A row of the list as it draws: its mark and line. A `null` mark draws none (`none` is the dashed ring of "not set up");
 *  an empty line: not read yet (the row shows a skeleton). */
export type RowLine = { tone: StateTone | null; text: string };
/** A row as the engine sent it (`setup_status`' `rows`). */
export function rowLine(sent: SettingsRowLine | null | undefined): RowLine {
  return { tone: sent?.tone ?? null, text: sent?.line_text ?? '' };
}
/** The Watched folders row follows the import card: while the engine says an import runs (this window's or another
 *  process's, `import_status`) it says the run's words, the newest event's text when this window runs it, else the
 *  engine's line for the moment before the first event; any other time it is the watched folders' own row. */
export function foldersRowLine(job: JobSnap | null, status: ImportStatus | null, sent: SettingsRowLine | null | undefined): RowLine {
  if (status?.state !== 'running') return rowLine(sent);
  const live = job?.kind === 'import' && job.running ? job.last?.ImportProgress?.text : null;
  return { tone: null, text: live || status.state_text || '' };
}

/** How Update download tools or Go back ended, as the card shows it: the engine's lines (`lines_text`) or the problem's
 *  words; a stopped job says nothing. */
export function updateOutcome(fin: { ok: boolean; problem?: string | null; message?: string; result?: unknown } | null):
  { lines: string[] | null; error: string | null } {
  if (!fin) return { lines: null, error: null };
  if (fin.ok) return { lines: (fin.result as ToolsChange | null)?.lines_text ?? null, error: null };
  return { lines: null, error: fin.problem === 'stopped' ? null : fin.message || null };
}

/** The YouTube Music panel (sources round problem 3, binding words). */
export const LIKED_WARNING = 'Reading your Liked music signs in with your YouTube account. Many reads can set off '
  + "YouTube's bot check, which pauses those reads, and YouTube Premium downloads if you have them, for a while.";

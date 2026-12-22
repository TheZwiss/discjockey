// Fake mode only: the words and decisions of Settings' rows, the Programs card and the update check, one function for each of
// discjockey/words.py and hub/views.py that says a fact of them (phase 6, V6.11, E11b). Same names (camelCase), same
// arguments, same answers: the parity cases (tests/fixtures/parity/settings.json) run each one here and in Python.
import type { Confirm, DownloadsViewSpotify, DownloadTool, SettingsRowId, SettingsRowLine, SetupStatus, SetupTools, ToolRow }
  from '../types';
import { count } from '../../format';
import { SERVICE_TITLES } from './accountWords';

type Spotify = DownloadsViewSpotify;
type ToolName = ToolRow['name'];

// ---------- words.py: Settings ----------

const TOOL_PURPOSE: Record<ToolName, string> = {
  ffmpeg: 'converts files to AIFF', ffprobe: 'checks length and quality (comes with ffmpeg)', deno: 'helps with YouTube downloads',
};
export const TOOL_HINTS: Record<ToolName, string> = {  // tools.TOOL_HINTS: how to get each program
  ffmpeg: 'brew install ffmpeg', ffprobe: 'brew install ffmpeg', deno: 'brew install deno',
};
const LIKED_NO_LOGIN = 'Sign in to YouTube first';
const LIKED_USES_LOGIN = 'uses your YouTube login';
const AUTO_UPGRADE_LINE = { on: 'Automatic at the end of each sync', off: 'Off: upgrades wait for you in To-do' } as const;
const TOOLS_BACK_BODY = 'Use this when downloads got worse after the last update. '
  + 'Discjockey uses the earlier version once you open it again.';
const TOOLS_BACK_LABEL = 'Go back';
const TOOL_NOT_INSTALLED = 'not installed';
const UPDATE_UP_TO_DATE = 'Up to date';
const REOPEN_TITLE = 'Open Discjockey again';
const SPOTIFY_NOTE = {  // words.SPOTIFY_NOTE
  left_out: "You chose I don't use Spotify in Setup. Connect it when a playlist of yours is on Spotify.",
  other: 'Discjockey reads your playlists from Spotify; it never changes them.',
};
const SPOTIFY_TEXT = {  // words.SPOTIFY_STATE
  connected: (user: string | null) => (user ? `Connected as ${user}.` : 'Connected.'),
  left_out: () => 'Left out: your playlists come from your Qobuz, SoundCloud and YouTube Music links.',
  not_connected: () => 'Not connected. The Client ID is saved, so `login sign-in spotify` connects in one step.',
  not_set_up: () => 'Not set up: it needs the Client ID of a free Spotify app of your own (`login spotify --client-id <ID>`).',
};

const join = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(' · ');

/** "1.8.0" -> "1.8" (a patch of 0 is dropped); "1.8.1" and anything that is not x.y.z stay as they are. */
function shortVersion(v: string): string {
  const m = /^(\d+)\.(\d+)\.(\d+)$/.exec(v);
  return m && m[3] === '0' ? `${m[1]}.${m[2]}` : v;
}

function updateAbout(state: string, latest: string | null): string | null {
  if (state === 'up_to_date') return 'up to date';
  return state === 'available' && latest ? `${shortVersion(latest)} is available` : null;
}

function updateLink(state: string, latest: string | null, url: string | null): string | null {
  if (state !== 'available' || !latest || !url) return null;
  return `Discjockey ${shortVersion(latest)} is available`;
}

/** A path for the user's eyes: the home folder as `~`; a path outside it stays as it is. */
export function shortPath(path: string, home: string): string {
  const base = home.replace(/\/+$/, '');
  if (base && path === base) return '~';
  return base && path.startsWith(`${base}/`) ? `~${path.slice(base.length)}` : path;
}

function spotifyNote(state: Spotify['state']): string {
  return SPOTIFY_NOTE[state === 'left_out' ? 'left_out' : 'other'];
}

function spotifyTitle(state: Spotify['state'], user: string | null): string {
  if (state === 'connected') return user ? `Connected as ${user}` : 'Connected';
  return state === 'left_out' ? 'Left out' : state === 'not_connected' ? 'Not connected' : 'Not set up';
}

function spotifyRow(state: Spotify['state'], user: string | null): string {
  if (state === 'connected') return user ? `connected as ${user}` : 'connected';
  return state === 'left_out' ? 'left out' : state === 'not_connected' ? 'not connected' : 'not set up';
}

const reportsPhrase = (reports: number): string => (reports === 0 ? 'no reports yet' : reports === 1 ? '1 sync report' : `${count(reports)} sync reports`);
/** The Reports panel's headline (words.reports_text): the row's words with a capital. */
export const reportsText = (reports: number): string => reportsPhrase(reports).replace(/^./, (c) => c.toUpperCase());

/** The facts a row's line reads, by row (words.settings_row_line). */
type RowFacts = {
  qobuz: { row_text: string }; youtube: { row_text: string }; soundcloud: { row_text: string };
  spotify: { state: Spotify['state']; user: string | null };
  youtube_music: { liked_music: boolean };
  music: { state: string; path: string | null; home: string };
  upgrades: { auto_upgrade: boolean };
  programs: { missing: string[] };
  about: { version: string; about_text: string | null };
  reports: { count: number };
};

const LINES: { [R in keyof RowFacts]: (facts: RowFacts[R]) => string } = {
  qobuz: (f) => f.row_text, youtube: (f) => f.row_text, soundcloud: (f) => f.row_text,
  spotify: (f) => spotifyRow(f.state, f.user),
  youtube_music: (f) => `public playlists · Liked music ${f.liked_music ? 'on' : 'off'}`,
  music: (f) => (f.state === 'ok' && f.path ? shortPath(f.path, f.home) : f.state === 'missing' ? 'not found' : 'not chosen'),
  upgrades: (f) => (f.auto_upgrade ? AUTO_UPGRADE_LINE.on : AUTO_UPGRADE_LINE.off),
  programs: (f) => (f.missing.length ? `${f.missing.join(', ')} missing` : 'all there'),
  about: (f) => join(f.version, f.about_text),
  reports: (f) => reportsPhrase(f.count),
};

const settingsRowLine = <R extends keyof RowFacts>(row: R, facts: RowFacts[R]): string =>
  (LINES[row] as (facts: RowFacts[R]) => string)(facts);

const likedMusicSub = (canTurnOn: boolean): string => (canTurnOn ? LIKED_USES_LOGIN : LIKED_NO_LOGIN);
const toolPurpose = (name: ToolName): string => TOOL_PURPOSE[name];
const toolLine = (name: ToolName, found: boolean): string => (found ? TOOL_PURPOSE[name] : `missing · ${TOOL_PURPOSE[name]}`);

export function toolValue(version: string | null, source: string): string {
  if (!version) return TOOL_NOT_INSTALLED;
  return `${version} (${source === 'updated' ? 'updated' : 'built in'})`;
}

export function toolsChangeLines(before: Record<string, string | null>, after: Record<string, string | null>): string[] {
  return [...new Set([...Object.keys(before), ...Object.keys(after)])].map((name) => {
    const was = before[name] || TOOL_NOT_INSTALLED, now = after[name] || TOOL_NOT_INSTALLED;
    return was === now ? `${name} ${now} (already the newest)` : `${name} ${was} → ${now}`;
  });
}

/** The result of `update_tools` / `rollback_tools` (`ToolsChange`): the versions before and after, whether a restart is needed, and
 *  their lines. */
export function toolsChanged(before: Record<string, string | null>, after: Record<string, string | null>, restart: boolean) {
  return { before, after, restart, lines_text: toolsChangeLines(before, after) };
}

const reopenText = (waiting: string, quitting: boolean): string => (quitting
  ? `Open Discjockey again to start using yt-dlp ${waiting}.`
  : `Quit Discjockey and open it again to start using yt-dlp ${waiting}.`);
const toolsBackTitle = (version: string): string => `Go back to yt-dlp ${version}?`;

// ---------- views.py: Settings ----------

/** Spotify's state with its words and marks (`views.spotify_view`). */
export function spotifyPanel(app: boolean, login: boolean, user: string | null, skipped: boolean, used: boolean): DownloadsViewSpotify {
  const state: Spotify['state'] = login ? 'connected' : skipped && !used ? 'left_out' : app ? 'not_connected' : 'not_set_up';
  const name = login ? user : null;
  return { state, app, user: name, text: SPOTIFY_TEXT[state](name), tone: state === 'connected' ? 'good' : state === 'left_out' ? 'none' : 'problem',
    card_tone: state === 'connected' ? 'good' : state === 'left_out' ? 'default' : 'problem',
    title_text: spotifyTitle(state, name), note_text: spotifyNote(state), row_text: spotifyRow(state, name) };
}

type Liked = Pick<SetupStatus['youtube_music'], 'liked_music' | 'can_turn_on' | 'listed'>;
export function likedMusicPanel(y: Liked): Pick<SetupStatus['youtube_music'], 'on' | 'can_add' | 'sub_text'> {
  return { on: y.can_turn_on && y.liked_music, can_add: y.can_turn_on && y.liked_music && !y.listed, sub_text: likedMusicSub(y.can_turn_on) };
}

export const updateWords = (u: { state: string; latest: string | null; url: string | null }) =>
  ({ about_text: updateAbout(u.state, u.latest), link_text: updateLink(u.state, u.latest, u.url),
    panel_text: u.state === 'up_to_date' ? UPDATE_UP_TO_DATE : null });

export const downloadToolsWords = (tools: Record<string, Omit<DownloadTool, 'name' | 'value_text'>>): DownloadTool[] =>
  Object.entries(tools).map(([name, t]) => ({ name: name as DownloadTool['name'], ...t, value_text: toolValue(t.version, t.source) }));

/** The Terminal line under each missing program, once per command (views.tool_fixes): a hint is cut to its `brew install ...`
 *  when it has one, else it is the line itself; null for a program that is found or has no hint. */
function toolFixes(found: Record<ToolName, boolean>, hints: Partial<Record<ToolName, string>>): Record<ToolName, string | null> {
  const seen = new Set<string>();
  const out = {} as Record<ToolName, string | null>;
  for (const [name, ok] of Object.entries(found) as [ToolName, boolean][]) {
    const hint = hints[name];
    out[name] = null;
    if (ok || !hint) continue;
    const line = /brew install \S+/.exec(hint)?.[0] ?? hint;
    if (!seen.has(line)) { out[name] = line; seen.add(line); }
  }
  return out;
}

/** The programs' mark as a whole (views.tools_tone): `problem` while any is missing, else `good`. */
export const toolsTone = (tools: Record<string, boolean>): ToolRow['tone'] => (Object.values(tools).every(Boolean) ? 'good' : 'problem');

/** What to do with the Terminal lines under the missing programs (views.tools_fix_text): the sentence while any is missing. */
export const toolsFixText = (tools: Record<string, boolean>): string | null => (Object.values(tools).every(Boolean) ? null
  : 'Paste the line into the Terminal app, press Return, then Check again.');

export const toolRows = (tools: Record<ToolName, boolean>, hints: Partial<Record<ToolName, string>>): ToolRow[] => {
  const fixes = toolFixes(tools, hints);
  return (Object.entries(tools) as [ToolName, boolean][]).map(([name, found]) => ({ name, found, tone: found ? 'good' : 'problem',
    purpose_text: toolPurpose(name), line_text: toolLine(name, found), fix: fixes[name] }));
};

type Waiting = Pick<DownloadTool, 'waiting' | 'previous'>;
/** What the Programs card says while a yt-dlp waits for a reopen (views.tools_waiting). */
export function toolsWaiting(tools: Record<string, Waiting> | null): Pick<SetupTools, 'needs_reopen' | 'reopen_title' | 'reopen_text' | 'reopen_quit_text'> {
  const waiting = tools?.['yt-dlp']?.waiting ?? null;
  return { needs_reopen: waiting !== null, reopen_title: waiting === null ? null : REOPEN_TITLE,
    reopen_text: waiting === null ? null : reopenText(waiting, false), reopen_quit_text: waiting === null ? null : reopenText(waiting, true) };
}

/** Go back's words and question, offered only while an earlier yt-dlp is there and no version waits for a reopen (views.tools_back). */
export function toolsBack(tools: Record<string, Waiting> | null): Pick<SetupTools, 'back_text' | 'back_confirm'> {
  const yt = tools?.['yt-dlp'];
  const previous = yt?.previous ?? null;
  if (previous === null || (yt?.waiting ?? null) !== null) return { back_text: null, back_confirm: null };
  const back: Confirm = { title: toolsBackTitle(previous), body: TOOLS_BACK_BODY, confirm_label: TOOLS_BACK_LABEL, tone: 'primary' };
  return { back_text: `Go back to yt-dlp ${previous}`, back_confirm: back };
}

const ROW_ORDER: SettingsRowId[] = ['qobuz', 'youtube', 'soundcloud', 'spotify', 'youtube_music', 'music', 'folders', 'upgrades',
  'programs', 'about', 'reports'];
type Mark = Pick<SettingsRowLine, 'tone' | 'card_tone'>;
type AccountMark = { row_text: string } & Mark;

export function settingsRows(
  status: { music: { state: string; path: string | null }; tools: Record<string, boolean>; auto_upgrade: boolean; version: string;
    youtube_music: { liked_music: boolean } },
  downloads: Record<'qobuz' | 'youtube' | 'soundcloud', AccountMark>,
  spotify: Pick<Spotify, 'state' | 'user' | 'tone' | 'card_tone'>,
  update: { state: string; latest: string | null; url: string | null },
  reports: number,
  home: string,
): { rows: SettingsRowLine[]; attention: SettingsRowId } {
  const missing = Object.entries(status.tools).filter(([, found]) => !found).map(([name]) => name);
  const { music } = status;
  const facts: Partial<RowFacts> = {
    spotify: { state: spotify.state, user: spotify.user },
    youtube_music: { liked_music: status.youtube_music.liked_music },
    music: { state: music.state, path: music.path, home },
    upgrades: { auto_upgrade: status.auto_upgrade },
    programs: { missing },
    about: { version: status.version, about_text: updateWords(update).about_text },
    reports: { count: reports },
  };
  const marks: Partial<Record<SettingsRowId, Mark>> = {
    spotify: { tone: spotify.tone, card_tone: spotify.card_tone },
    youtube_music: { tone: 'good', card_tone: 'default' },
    music: music.state === 'ok' ? { tone: 'good', card_tone: 'good' }
      : music.state === 'missing' ? { tone: 'problem', card_tone: 'default' } : { tone: 'none', card_tone: 'default' },
    upgrades: { tone: status.auto_upgrade ? 'good' : 'none', card_tone: 'default' },
    programs: { tone: toolsTone(status.tools), card_tone: 'default' },
    about: { tone: 'none', card_tone: 'default' },
    reports: { tone: 'none', card_tone: 'default' },
  };
  const rows: SettingsRowLine[] = [];
  for (const id of ROW_ORDER) {
    if (id === 'folders') continue;
    if (id in SERVICE_TITLES) {
      const d = downloads[id as 'qobuz' | 'youtube' | 'soundcloud'];
      rows.push({ id, tone: d.tone, line_text: settingsRowLine(id as 'qobuz', d), card_tone: d.card_tone });
    } else {
      rows.push({ id, ...marks[id]!, line_text: settingsRowLine(id as 'spotify', facts[id as 'spotify']!) });
    }
  }
  return { rows, attention: rows.find((r) => r.tone === 'problem' || r.tone === 'warn')?.id ?? 'qobuz' };
}

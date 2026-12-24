// Fake mode only: the engine's words of a problem (words.py, the problems section) and of the read status
// (views.py `read_words`), and the two makers that carry a problem: the failed answer (api.py `_failed`) and the
// `JobFinished` event (jobs.py). Pinned by tests/fixtures/parity/problems.json.
import type { HubEvent } from '../events';
import type { Fail, PlaylistService, ProblemAction, ProblemKind, ProblemWords, ReadStatus, SettingKey } from '../types';
import { PLAYLIST_SERVICE_NAMES } from '../../copy';

type Goto = ProblemAction['goto'];

// the sentences that head a message of their own, or are a headline and a message at once (words.py, ops.py,
// playlist_words.py, outcomes.py, report.py): every fake maker of one takes it from here
export const STOPPED = 'Stopped. Nothing was left half-done.';
const TRACK_CHANGED = 'This track changed in the meantime.';
/** api.HubApi._entry: a read of a song the records no longer hold (kind `changed`; a write's job says `CHANGED`) */
export const TRACK_GONE = 'This track is not in your library any more.';
/** `ops.CHANGED`: what a write on a song that is gone or not as it was answers */
export const CHANGED = `${TRACK_CHANGED} Nothing was done. The page shows it as it is now.`;
export const STILL_BUSY = 'Discjockey is still busy with the last change.';
export const WAIT_FOR_IT = 'Wait until it has finished.';
/** `words.UNNAMED_HOLDER`: what is said of a holder the registry knows nothing of */
export const UNNAMED_HOLDER = 'A Discjockey command is running in the Terminal';
const PLAYLISTS_CHANGED_ELSEWHERE = 'playlists.txt was changed elsewhere.';
export const CHANGED_ELSEWHERE = `${PLAYLISTS_CHANGED_ELSEWHERE} It was edited by hand or in another window or Terminal, so nothing was saved. Reload it, then make your change again.`;
export const LIKED_LISTED = 'Liked music is in your playlists already.';
/** `playlist_words.PLAYLISTS_NOT_TEXT` */
export const PLAYLISTS_NOT_TEXT = "playlists.txt isn't readable as text. Save it as UTF-8, then try again.";
export const NOT_CHOSEN = 'Choose your music folder first. It is the first step of Setup.';
const MUSIC_GONE_TITLE = "Your music folder isn't there any more.";
/** `words.MISSING`: the chosen folder isn't there when the window starts */
export const musicMissing = (path: string): string =>
  `${MUSIC_GONE_TITLE} Connect the drive it is on, or choose the folder again. It was at ${path}.`;
const SYNC_CRASHED = 'The sync stopped unexpectedly';
const CRASHED_OPENING = 'Something unexpected went wrong';
/** `jobs.UNEXPECTED`: what a call that broke says */
export const UNEXPECTED = `${CRASHED_OPENING}. Try again, and if it keeps happening, restart Discjockey.`;

const TITLES: Record<ProblemKind, string> = {
  busy: 'Wait until the current change is finished.',
  console: `${UNNAMED_HOLDER}.`,
  sync_running: "Not while a sync runs. Try again when it's finished.",
  not_set_up: "Discjockey isn't set up yet.",
  login_expired: 'Your Spotify login has expired.',
  offline: "No internet connection. Try again when you're online.",
  playlist_unreadable: "A playlist can't be read.",
  config_invalid: 'Something in your settings needs fixing.',
  qobuz_login_failed: "Qobuz didn't accept the login.",
  login_failed: "The Spotify login didn't work.",
  changed: 'Something changed in the meantime.',
  refused: "That isn't possible.",
  failed: "That didn't work.",
  protected: 'This version is DRM-protected.',
  stopped: STOPPED,
  rekordbox_open: 'rekordbox is open.',
  no_library: 'Choose your music folder first.',
  crashed: 'Something went wrong',
  setting_off: 'That needs a choice in Settings.',
  exists: 'That is in your playlists already.',
};
const ACTIONS: Partial<Record<ProblemKind, [string, Goto]>> = {
  not_set_up: ['Open setup →', 'setup'],
  login_expired: ['Connect Spotify →', 'settings_spotify'],
  offline: ['Retry', 'retry'],
  playlist_unreadable: ['Open Playlists', 'playlists'],
  qobuz_login_failed: ['Open Qobuz in Settings →', 'settings_qobuz'],
  no_library: ['Open setup →', 'setup_music'],
  crashed: ['Open report', 'report'],
};
const SERVICE_SETTINGS: Partial<Record<PlaylistService, Goto>> = {
  spotify: 'settings_spotify', qobuz: 'settings_qobuz', soundcloud: 'settings_soundcloud',
};
/** `words.OWN_HEADLINES`: a message of this kind that opens with one of these is headed by it */
const OWN_HEADLINES: Partial<Record<ProblemKind, string[]>> = {
  crashed: [SYNC_CRASHED],
  changed: [TRACK_CHANGED, PLAYLISTS_CHANGED_ELSEWHERE, 'Things changed since the plan was made.'],
  busy: [STILL_BUSY, 'Another Discjockey job is working on your music folder.',
    'Another Discjockey job is already updating the tools.'],
  exists: [LIKED_LISTED],
  no_library: [MUSIC_GONE_TITLE],
};
/** `words.OWN_ACTIONS` */
const OWN_ACTIONS: Record<string, [string, Goto]> = { [MUSIC_GONE_TITLE]: ['Choose the folder →', 'setup_music'] };
const RESTATED: Record<string, string[]> = {
  [TITLES.crashed]: [CRASHED_OPENING],
  [STOPPED]: ['Stopped.'],
};

/** `words._after`: what `text` says after the sentence `opening`; null when it doesn't open with it, or goes on in it */
function after(opening: string, text: string): string | null {
  const said = opening.trim().replace(/[.…]+$/, '');
  if (!said || !text.toLowerCase().startsWith(said.toLowerCase())) return null;
  const rest = text.slice(said.length);
  return rest && !'.…:'.includes(rest[0]) ? null : rest.replace(/^[.…:\s]+/, '');
}

export function problemTitle(kind: string, message: string | null, service: PlaylistService | null): string {
  const own = (OWN_HEADLINES[kind as ProblemKind] ?? []).find((h) => after(h, (message ?? '').trim()) !== null);
  if (own) return own;
  if (kind === 'console' && message?.endsWith(` ${WAIT_FOR_IT}`)) return message.slice(0, -WAIT_FOR_IT.length - 1);
  if (service && kind === 'not_set_up') return `${PLAYLIST_SERVICE_NAMES[service]} isn't connected.`;
  if (service && kind === 'login_expired') return `Your ${PLAYLIST_SERVICE_NAMES[service]} login has expired.`;
  if (service && kind === 'login_failed') return `The ${PLAYLIST_SERVICE_NAMES[service]} login didn't work.`;
  if (service && kind === 'offline') return `${PLAYLIST_SERVICE_NAMES[service]} isn't answering.`;
  return TITLES[kind as ProblemKind] ?? TITLES.crashed;
}

function problemAction(kind: string, service: PlaylistService | null): ProblemAction | null {
  if (service && (kind === 'not_set_up' || kind === 'login_expired')) {
    const goto = SERVICE_SETTINGS[service];
    return goto ? { label: `Connect ${PLAYLIST_SERVICE_NAMES[service]} →`, goto } : null;
  }
  const found = ACTIONS[(kind in TITLES ? kind : 'crashed') as ProblemKind];
  return found ? { label: found[0], goto: found[1] } : null;
}

export function problemDetail(message: string | null, title: string): string | null {
  const text = (message ?? '').trim();
  if (!text || !title.trim()) return text || null;
  for (const said of [title, ...(RESTATED[title] ?? [])]) {
    const rest = after(said, text);
    if (rest !== null) return rest || null;
  }
  return text;
}

export function problemWords(kind: string, message: string | null, service: PlaylistService | null): ProblemWords {
  const title_text = problemTitle(kind, message, service);
  const own = OWN_ACTIONS[title_text];
  const action = own ? { label: own[0], goto: own[1] } : problemAction(kind, service);
  const buttonSaysIt = kind === 'not_set_up' && !!service && !!action;
  return { title_text, detail_text: buttonSaysIt ? null : problemDetail(message, title_text), action };
}

/** `words.sentence` */
export const sentence = (text: string): string => (/[.!?…]$/.test(text) ? text : `${text}.`);

/** The engine's words for a playlist service that isn't logged in (`words.NOT_CONNECTED`) */
export const notConnected = (service: PlaylistService): string => `Connect ${PLAYLIST_SERVICE_NAMES[service]} first.`;

/** `words.login_block_line`: which playlists wait for the login of `service` (`folders`: its switched-on lines'). */
export function loginBlockLine(kind: 'not_set_up' | 'login_expired', service: PlaylistService,
  folders: string[]): string {
  const name = PLAYLIST_SERVICE_NAMES[service];
  const until = kind === 'login_expired' ? `you connect ${name} again` : `${name} is connected`;
  const shown = folders.slice(0, 3);
  const more = folders.length - shown.length;
  const subject = more > 0 ? `${shown.join(', ')} and ${more.toLocaleString('en-US')} more`
    : shown.length > 1 ? `${shown.slice(0, -1).join(', ')} and ${shown[shown.length - 1]}`
      : shown[0] ?? `Your ${name} playlists`;
  const verb = folders.length === 1 ? "isn't" : "aren't";
  return `${subject} ${verb} read until ${until}.`;
}

/** `views.read_words`: the last read's problem in words, the login a read needs first and which playlists wait for it
 *  (`lines`: the switched-on lines as [folder, service]), and why Read playlists can't run */
export function readWords(problem: ProblemKind | null, service: PlaylistService | null, message: string,
  services: ReadStatus['services'], noActivePlaylist: boolean, lines: [string, PlaylistService][] = []):
  Pick<ReadStatus, 'said' | 'login_block' | 'login_block_text' | 'blocked' | 'blocked_text'> {
  const off = services.find((x) => !x.connected)?.service;
  let block: ['login_expired' | 'not_set_up', PlaylistService] | null = null;
  if (problem === 'login_expired') block = ['login_expired', service ?? 'spotify'];
  else if (off) block = ['not_set_up', off];
  else if (problem === 'not_set_up' && service && !services.some((x) => x.service === service)) block = ['not_set_up', service];
  const needsSetup = problem === 'not_set_up' && !service && noActivePlaylist;
  const blocked_text = block ? notConnected(block[1]) : needsSetup ? 'Finish setup first.' : null;
  return { said: problem ? problemWords(problem, message, service) : null,
    login_block: block ? { ...problemWords(block[0], block[0] === 'login_expired' ? message : null, block[1]),
      kind: block[0], service: block[1] } : null,
    login_block_text: block ? loginBlockLine(block[0], block[1],
      lines.filter(([, x]) => x === block[1]).map(([folder]) => folder)) : null,
    blocked: blocked_text !== null, blocked_text };
}

/** A problem's failed answer, as the engine makes it (a `bad_args`, the command line's own, is made apart: no `said`). */
export const failed = (kind: ProblemKind, message: string, service?: PlaylistService | null, setting?: SettingKey): Fail =>
  ({ ok: false, kind, message, said: problemWords(kind, message, service ?? null),
    ...(service ? { service } : {}), ...(setting ? { setting } : {}) });

type Finished = Extract<HubEvent, { type: 'JobFinished' }>;
/** A `JobFinished` with the words the engine gives a job that did not go well (a recorded one without them gets them). */
export const jobFinished = (e: Omit<Finished, 'type' | 'said'>): Finished =>
  ({ ...e, type: 'JobFinished', said: e.ok ? null : problemWords(e.problem ?? 'crashed', e.message, e.service ?? null) });

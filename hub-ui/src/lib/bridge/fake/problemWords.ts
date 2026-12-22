// Fake mode only: the engine's words of a problem (words.py, the problems section) and of the read status
// (views.py `read_words`), and the two makers that carry a problem: the failed answer (api.py `_failed`) and the
// `JobFinished` event (jobs.py). Pinned by tests/fixtures/parity/problems.json.
import type { HubEvent } from '../events';
import type { Fail, PlaylistService, ProblemAction, ProblemKind, ProblemWords, ReadStatus, SettingKey } from '../types';
import { PLAYLIST_SERVICE_NAMES } from '../../copy';

type Goto = ProblemAction['goto'];

const TITLES: Record<ProblemKind, string> = {
  busy: 'Wait until the current change is finished.',
  console: 'A sync is running in the terminal.',
  sync_running: "Not while a sync runs. Try again when it's finished.",
  not_set_up: "Discjockey isn't set up yet.",
  login_expired: 'Your Spotify login has expired.',
  offline: "No internet connection. Try again when you're online.",
  playlist_unreadable: "A playlist can't be read.",
  config_invalid: 'Something in your settings needs fixing.',
  qobuz_login_failed: "Qobuz didn't accept the login.",
  login_failed: "The Spotify login didn't work.",
  changed: 'This track changed in the meantime.',
  refused: "That isn't possible.",
  failed: "That didn't work.",
  protected: 'This version is DRM-protected.',
  stopped: 'Stopped. Nothing was left half done.',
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
const RESTATED: Record<string, string[]> = {
  [TITLES.crashed]: ['Something unexpected went wrong', 'The sync stopped unexpectedly'],
};

export function problemTitle(kind: string, service: PlaylistService | null): string {
  if (service && kind === 'not_set_up') return `${PLAYLIST_SERVICE_NAMES[service]} isn't connected.`;
  if (service && kind === 'login_expired') return `Your ${PLAYLIST_SERVICE_NAMES[service]} login has expired.`;
  if (service && kind === 'offline') return `${PLAYLIST_SERVICE_NAMES[service]} isn't answering.`;
  return TITLES[kind as ProblemKind] ?? TITLES.crashed;
}

export function problemAction(kind: string, service: PlaylistService | null): ProblemAction | null {
  if (service && (kind === 'not_set_up' || kind === 'login_expired')) {
    const goto = SERVICE_SETTINGS[service];
    return goto ? { label: `Connect ${PLAYLIST_SERVICE_NAMES[service]} →`, goto } : null;
  }
  const found = ACTIONS[(kind in TITLES ? kind : 'crashed') as ProblemKind];
  return found ? { label: found[0], goto: found[1] } : null;
}

export function problemDetail(message: string | null, title: string): string | null {
  const text = (message ?? '').trim();
  const headline = title.trim().replace(/[.…]+$/, '');
  if (!text || !headline) return text || null;
  const said = [headline, ...(RESTATED[headline] ?? [])].find((s) => text.toLowerCase().startsWith(s.toLowerCase()));
  return said ? text.slice(said.length).replace(/^[.…:;,\s–-]+/, '').trim() || null : text;
}

export function problemWords(kind: string, message: string | null, service: PlaylistService | null): ProblemWords {
  const title_text = problemTitle(kind, service);
  const action = problemAction(kind, service);
  const buttonSaysIt = kind === 'not_set_up' && !!service && !!action;
  return { title_text, detail_text: buttonSaysIt ? null : problemDetail(message, title_text), action };
}

/** `words.sentence` */
export const sentence = (text: string): string => (/[.!?…]$/.test(text) ? text : `${text}.`);

/** The engine's words for a playlist service that isn't logged in (`words.NOT_CONNECTED`) */
export const notConnected = (service: PlaylistService): string => `Connect ${PLAYLIST_SERVICE_NAMES[service]} first.`;

/** `views.read_words`: the last read's problem in words, the login a read needs first, and why Read playlists can't run */
export function readWords(problem: ProblemKind | null, service: PlaylistService | null, message: string,
  services: ReadStatus['services'], noPlaylistsFile: boolean): Pick<ReadStatus, 'said' | 'login_block' | 'blocked_text'> {
  const off = services.find((x) => !x.connected)?.service;
  let block: ['login_expired' | 'not_set_up', PlaylistService] | null = null;
  if (problem === 'login_expired') block = ['login_expired', service ?? 'spotify'];
  else if (off) block = ['not_set_up', off];
  else if (problem === 'not_set_up' && service && !services.some((x) => x.service === service)) block = ['not_set_up', service];
  const needsSetup = problem === 'not_set_up' && !service && noPlaylistsFile;
  return { said: problem ? problemWords(problem, message, service) : null,
    login_block: block ? problemWords(block[0], null, block[1]) : null,
    blocked_text: block ? notConnected(block[1]) : needsSetup ? 'Finish setup first.' : null };
}

/** A problem's failed answer, as the engine makes it (a `bad_args`, the command line's own, is made apart: no `said`). */
export const failed = (kind: ProblemKind, message: string, service?: PlaylistService | null, setting?: SettingKey): Fail =>
  ({ ok: false, kind, message, said: problemWords(kind, message, service ?? null),
    ...(service ? { service } : {}), ...(setting ? { setting } : {}) });

type Finished = Extract<HubEvent, { type: 'JobFinished' }>;
/** A `JobFinished` with the words the engine gives a job that did not go well (a recorded one without them gets them). */
export const jobFinished = (e: Omit<Finished, 'type' | 'said'>): Finished =>
  ({ ...e, type: 'JobFinished', said: e.ok ? null : problemWords(e.problem ?? 'crashed', e.message, e.service ?? null) });

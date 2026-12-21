// Fake mode only: the words and decisions of Setup's steps and Spotify line, one function for each of discjockey/words.py
// (`# --- Setup ---`) and hub/views.py (`# --- Setup ---`) that says a fact of them (phase 6, V6.11, E11d1). Same names
// (camelCase), same arguments, same answers: the parity cases (tests/fixtures/parity/settings.json) run each one here and in
// Python.
import { SETUP_STEPS, type SetupStatus, type SetupStepId, type SetupStepRow, type SpotifyState, type TextPart } from '../types';

// ---------- words.py: Setup ----------

/** Why Continue is off on a step that blocks it; "Your existing music" never does. */
const STEP_BLOCKED: Record<Exclude<SetupStepId, 'existing'>, string> = {
  music: 'Choose your music folder first.',
  tools: 'Install the missing programs, then Check again.',
  spotify: "Connect Spotify, or choose I don't use Spotify.",
  downloads: "Sign in to Qobuz, or choose I don't have Qobuz.",
  playlists: 'Add a playlist first.',
};
export const setupStepBlocked = (step: Exclude<SetupStepId, 'existing'>): string => STEP_BLOCKED[step];

/** Setup's Spotify line as pieces, the strong ones marked. */
export function setupSpotifyParts(state: SpotifyState, user: string | null): TextPart[] {
  if (state === 'connected') return [{ text: user ? `Connected as ${user}` : 'Connected', strong: true }];
  if (state === 'left_out') {
    return [{ text: 'Left out.', strong: true },
      { text: ' Connect it here or in Settings when a playlist of yours is on Spotify.', strong: false }];
  }
  return [{ text: state === 'not_connected' ? 'Your Spotify app is ready. Connect to log in.'
    : 'Not set up. It needs a free Spotify app, once (about 2 minutes).', strong: false }];
}

// ---------- views.py: Setup ----------

const OPTIONAL: readonly SetupStepId[] = ['existing'];  // never required: they block nothing and lock nothing

type Facts = Pick<SetupStatus, 'tools' | 'spotify_app' | 'spotify_login' | 'spotify_skipped' | 'qobuz' | 'qobuz_skipped'
  | 'existing' | 'playlists'> & { music: Pick<SetupStatus['music'], 'state'> };

/** Which steps are done, from the status's facts (views.setup_done). */
export function setupDone(s: Facts): Record<SetupStepId, boolean> {
  return { music: s.music.state === 'ok', existing: !!s.existing, tools: s.tools.ffmpeg && s.tools.ffprobe && s.tools.deno,
    spotify: (s.spotify_app && s.spotify_login) || s.spotify_skipped, downloads: s.qobuz || s.qobuz_skipped,
    playlists: s.playlists };
}

/** Setup's six steps with where each stands (views.setup_steps). */
export function setupSteps(done: Record<SetupStepId, boolean>): SetupStepRow[] {
  const firstOpen = SETUP_STEPS.findIndex((k) => !done[k] && !OPTIONAL.includes(k));
  return SETUP_STEPS.map((id, i) => {
    const optional = OPTIONAL.includes(id);
    const blocked = !optional && !done[id];
    return { id, done: done[id], optional,
      reachable: !done.music ? id === 'music' : optional || done[id] || firstOpen === -1 || i <= firstOpen,
      blocked, blocked_text: blocked ? setupStepBlocked(id as Exclude<SetupStepId, 'existing'>) : null,
      continue_filled: !blocked && (!optional || done[id]) };
  });
}

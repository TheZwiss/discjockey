// Fake mode only: the words and decisions of Setup's steps and Spotify line, one function for each of discjockey/words.py
// (`# --- Setup ---`) and hub/views.py (`# --- Setup ---`) that says a fact of them (phase 6, V6.11, E11d1). Same names
// (camelCase), same arguments, same answers: the parity cases (tests/fixtures/parity/settings.json) run each one here and in
// Python.
import { SETUP_STEPS, type SetupStatus, type SetupStep, type SetupStepId, type SetupStepRow, type SpotifyState, type TextPart } from '../types';

// ---------- words.py: Setup ----------

/** Why Continue is off on a step that blocks it; "Your existing music" never does. */
const STEP_BLOCKED: Record<Exclude<SetupStepId, 'existing'>, string> = {
  music: 'Choose your music folder first.',
  tools: 'Install the missing programs, then Check again.',
  spotify: "Connect Spotify, or choose I don't use Spotify.",
  downloads: "Sign in to Qobuz, or choose I don't have Qobuz.",
  playlists: 'Add a playlist first.',
};
const setupStepBlocked = (step: Exclude<SetupStepId, 'existing'>): string => STEP_BLOCKED[step];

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

/** the facts views.setup_done reads: `spotify_state` is the state of the status's `spotify` (setup_status' own input, not a field) */
type Facts = Pick<SetupStatus, 'tools' | 'qobuz' | 'qobuz_skipped' | 'existing' | 'playlists'>
  & { music: Pick<SetupStatus['music'], 'state'>; spotify_state: SpotifyState };

/** The Spotify states in which the step counts done: one rule for Setup and Settings (views.SPOTIFY_DONE_STATES). */
const SPOTIFY_DONE: readonly SpotifyState[] = ['connected', 'left_out'];

/** Which steps are done, from the status's facts (views.setup_done). */
export function setupDone(s: Facts): Record<SetupStepId, boolean> {
  return { music: s.music.state === 'ok', existing: !!s.existing, tools: s.tools.ffmpeg && s.tools.ffprobe && s.tools.deno,
    spotify: SPOTIFY_DONE.includes(s.spotify_state), downloads: s.qobuz || s.qobuz_skipped,
    playlists: s.playlists };
}

/** The steps whose card is framed `good`: the thing itself is set up, not merely left out or skipped (views.setup_set_up). */
export function setupSetUp(s: { music: Pick<SetupStatus['music'], 'state'>; import_folders: number; spotify_login: boolean }): SetupStepId[] {
  const set: [SetupStepId, boolean][] = [['music', s.music.state === 'ok'], ['existing', s.import_folders > 0], ['spotify', !!s.spotify_login]];
  return set.filter(([, on]) => on).map(([id]) => id);
}

/** What Setup's Spotify card needs of the state: the line's mark and whether "I don't use Spotify" is offered
 *  (views.setup_spotify_card). */
export function setupSpotifyCard(state: SpotifyState, skipped: boolean): { tone: 'good' | 'none'; can_skip: boolean } {
  return { tone: state === 'connected' ? 'good' : 'none', can_skip: state !== 'connected' && !skipped };
}

/** The required step still to do and whether Setup is complete, from the steps (HubApi.setup_status): the first required
 *  step not done; complete when none is left. */
export function setupProgress(steps: readonly SetupStepRow[]): Pick<SetupStatus, 'next_step' | 'complete'> {
  const next = steps.find((row) => !row.optional && !row.done);
  return { next_step: next ? (next.id as SetupStep) : null, complete: next === undefined };
}

/** Setup's six steps with where each stands (views.setup_steps); `setUp`: the steps whose card is `good` (`setupSetUp`). */
export function setupSteps(done: Record<SetupStepId, boolean>, setUp: readonly SetupStepId[] = []): SetupStepRow[] {
  const firstOpen = SETUP_STEPS.findIndex((k) => !done[k] && !OPTIONAL.includes(k));
  return SETUP_STEPS.map((id, i) => {
    const optional = OPTIONAL.includes(id);
    const blocked = !optional && !done[id];
    return { id, done: done[id], optional,
      reachable: !done.music ? id === 'music' : optional || done[id] || firstOpen === -1 || i <= firstOpen,
      blocked, blocked_text: blocked ? setupStepBlocked(id as Exclude<SetupStepId, 'existing'>) : null,
      continue_filled: !blocked && (!optional || done[id]), card_tone: setUp.includes(id) ? 'good' : 'default' };
  });
}

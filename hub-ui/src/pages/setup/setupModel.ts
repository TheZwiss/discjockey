// Setup, the first-run guide (spec settings-setup §8). Pure helpers; nothing here talks to the backend on its own.
// What each step is (done, reachable, blocked and why, Continue's fill) is the engine's: `SetupStatus.steps`.
// Credentials (the Spotify Client ID, the Qobuz password) are never kept here: `takeSecret` reads the value straight
// out of the input element and empties it; the page only holds booleans about fields.
import type { SetupStatus, SetupStepId, SetupStepRow } from '$lib/bridge/types';
// one copy of takeSecret for Settings and Setup (the account panel's model); Spotify's Client ID uses it here
export { takeSecret } from '$lib/components/accountModel';

/** The steps in the order the guide goes (the engine's `SETUP_STEPS`): Back and Continue's neighbours and the address's
 *  check. `STEP_LABELS` has a key for every `SetupStepId`, so a step added in the engine fails to compile until it is here. */
export const STEPS = ['music', 'existing', 'tools', 'spotify', 'downloads', 'playlists'] as const satisfies readonly SetupStepId[];
export type WizardStep = (typeof STEPS)[number];
export const STEP_LABELS: Record<SetupStepId, string> = {
  music: 'Music folder', existing: 'Your existing music', tools: 'Programs', spotify: 'Spotify', downloads: 'Downloads',
  playlists: 'First playlist',
};

export type ClientIdCheck = 'empty' | 'ok' | 'bad';
/** A Spotify Client ID: 32 hex characters, any case; spaces around it are ignored. */
export function checkClientId(raw: string): ClientIdCheck {
  const v = (raw ?? '').trim();
  if (!v) return 'empty';
  return /^[0-9a-f]{32}$/i.test(v) ? 'ok' : 'bad';
}
export const CLIENT_ID_BAD = 'A Client ID has 32 letters and digits.';

/** One step's row of the status: where it stands (done, reachable, why Continue is off). */
export function stepRow(s: SetupStatus, step: WizardStep): SetupStepRow | undefined {
  return s.steps.find((r) => r.id === step);
}

/** The step Setup opens at without a step in the address: the music folder while none is bound, else the engine's
 *  next step; with everything done, Spotify (Programs only when a program is missing). */
export function firstStep(s: SetupStatus): WizardStep {
  if (!s.music.ready) return 'music';
  if (s.next_step) return s.next_step;
  return stepRow(s, 'tools')?.done ? 'spotify' : 'tools';
}

export function isStep(v: string | undefined): v is WizardStep {
  return !!v && (STEPS as readonly string[]).includes(v);
}

export function neighbour(step: WizardStep, delta: -1 | 1): WizardStep | null {
  return STEPS[STEPS.indexOf(step) + delta] ?? null;
}

/** The Downloads step's one card whose main action is filled (plan R10): Qobuz while it is required (neither signed
 *  in nor left out); afterwards none, and Continue is the filled button. The other cards' actions are `primary`. */
export function filledCard(s: SetupStatus): 'qobuz' | null {
  return stepRow(s, 'downloads')?.done ? null : 'qobuz';
}

/** A step's row in Settings, where a done setup sends its links (spec §3.3); the first playlist goes to Playlists. */
const DONE_HOME: Record<WizardStep, string> = {
  music: '/settings/music', existing: '/settings/folders', tools: '/settings/programs', spotify: '/settings/spotify', downloads: '/settings/qobuz', playlists: '/playlists',
};
/** Where Setup sends you when you arrive with setup done: a step's own place in Settings, `#/setup` itself goes to
 *  Settings. null: stay in the guide. Only on arrival: a user finishing the guide keeps going to its end. A Spotify
 *  left out stays in the guide's Spotify step: Settings sends a Spotify without an app there to make one. */
export function doneRedirect(s: SetupStatus, step: WizardStep | null): string | null {
  if (!s.complete) return null;
  if (step === 'spotify' && s.spotify_state !== 'connected') return null;
  return step ? DONE_HOME[step] : '/settings';
}

// Setup, the first-run guide (spec settings-setup §8). Pure helpers; nothing here talks to the backend on its own.
// What each step is (done, reachable, blocked and why, Continue's fill) is the engine's: `SetupStatus.steps`.
// Credentials (the Spotify Client ID, the Qobuz password) are never kept here: `takeSecret` reads the value straight
// out of the input element and empties it; the page only holds booleans about fields.
import type { SetupStatus, SetupStepId, SetupStepRow } from '$lib/bridge/types';
// one copy of takeSecret for Settings and Setup (the account panel's model); Spotify's Client ID uses it here
export { takeSecret } from '$lib/components/accountModel';

/** The steps in the order the guide goes (the engine's `SETUP_STEPS`, which a test pins this equal to): Back and Continue's
 *  neighbours and the address's check. A local copy, `satisfies`-checked against the engine's step ids: the logic checker
 *  reads the generated `SETUP_STEPS` as a payload value, and a lookup in it as a fact made in the window. `STEP_LABELS`
 *  has a key for every `SetupStepId`, so a step added in the engine fails to compile until it is here. */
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

export function isStep(v: string | undefined): v is WizardStep {
  return !!v && (STEPS as readonly string[]).includes(v);
}

export function neighbour(step: WizardStep, delta: -1 | 1): WizardStep | null {
  return STEPS[STEPS.indexOf(step) + delta] ?? null;
}

/** The step strip: every step with the engine's `done`; the one on screen is the route's (`current`), else the
 *  engine's `done`, else `open` when the engine says the step can be opened (`reachable`), else `locked`. */
export function stripFrom(rows: SetupStepRow[], current: WizardStep | null) {
  return rows.map((r) => ({ key: r.id, label: STEP_LABELS[r.id], done: r.done,
    state: r.id === current ? 'current' as const : r.done ? 'done' as const : r.reachable ? 'open' as const : 'locked' as const }));
}

/** Where an address that is not a step's goes: with no music folder the music step whatever was asked (the later steps
 *  read the library), a bare `#/setup` the engine's next step. null: the address is right (a bare address with nothing
 *  left to do is `doneRedirect`'s: it opens Settings). */
export function setupRoute(s: SetupStatus, asked: WizardStep | null): string | null {
  if (!s.music.ready) return asked === 'music' ? null : '/setup/music';
  return !asked && s.next_step ? `/setup/${s.next_step}` : null;
}

/** Spotify's Client ID form shows while no ID is saved (also when Spotify was left out before it was set up: Connect
 *  needs one) or the person asked to use another. */
export function needsClientId(s: SetupStatus, otherId: boolean): boolean {
  return !s.spotify_app || otherId;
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
  if (step === 'spotify' && s.spotify.state !== 'connected') return null;
  return step ? DONE_HOME[step] : '/settings';
}

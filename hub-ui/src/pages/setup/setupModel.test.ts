// What stays in the window of Setup: the step labels, the strip's marks from the route and the sent rows, where an
// address goes, where a done setup sends each step, the Client ID form and check and the secret field. Which steps are done or reachable, why Continue is off and its fill are the
// engine's (`SetupStatus.steps`, tests/fixtures/parity/settings.json setup_steps_*).
import { describe, expect, it } from 'vitest';
import { SETUP_STEPS, type SetupStatus, type SetupStepRow } from '$lib/bridge/types';
import {
  STEPS, STEP_LABELS, checkClientId, doneRedirect, filledCard, isStep, needsClientId, neighbour, setupRoute, stepRow, stripFrom,
  takeSecret, type WizardStep,
} from './setupModel';

/** the rows `setup status` sends, with the named steps done (only `id` and `done` are read here) */
const rows = (...done: string[]): SetupStepRow[] => SETUP_STEPS.map((id) => ({ id, done: done.includes(id), reachable: true,
  optional: id === 'existing', blocked: false, blocked_text: null, continue_filled: true, card_tone: 'default' }));
const ALL = SETUP_STEPS.filter((id) => id !== 'existing');

const complete: SetupStatus = {
  music: { state: 'ok', path: '/Users/you/Music/Discjockey', suggested: '/Users/you/Music/Discjockey', ready: true,
    path_text: '~/Music/Discjockey', suggested_text: '~/Music/Discjockey' },
  tools: { ffmpeg: true, ffprobe: true, deno: true }, spotify_app: true,
  spotify_login: true, qobuz: true, playlists: true, complete: true, next_step: null, version: '1.0.0',
  qobuz_skipped: false, spotify_skipped: false, existing: false, import_folders: 0, import_skipped: false,
  qobuz_last_check: null, spotify_user: null, accounts: { youtube: null, soundcloud: null },
  youtube_music: { liked_music: false, can_turn_on: false, listed: false, on: false, can_add: false, sub_text: 'Sign in to YouTube first' }, auto_upgrade: true,
  rows: [], attention: 'qobuz', steps: rows(...ALL), spotify_tone: 'good', spotify_can_skip: false, spotify_parts: [],
  spotify: { state: 'connected', app: true, user: null, text: 'Connected.', tone: 'good', card_tone: 'good', title_text: 'Connected',
    note_text: '', row_text: 'connected' }, reports_text: 'No reports yet' };
const fresh: SetupStatus = { ...complete, spotify_app: false, spotify_login: false, qobuz: false, playlists: false,
  complete: false, next_step: 'spotify', steps: rows('music', 'tools'),
  spotify_tone: 'none', spotify_can_skip: true,
  spotify: { ...complete.spotify, state: 'not_set_up', app: false, tone: 'none', card_tone: 'default' } };
const status = (over: Partial<SetupStatus>): SetupStatus => ({ ...complete, ...over });
const noMusic = status({ music: { state: 'not_chosen', path: null, suggested: '/Users/you/Music/Discjockey', ready: false, path_text: null, suggested_text: '~/Music/Discjockey' },
  complete: false, next_step: 'music', playlists: false, steps: rows() });

describe('the steps', () => {
  it('are Music folder, Your existing music, Programs, Spotify, Downloads and First playlist, in that order', () => {
    expect(STEPS).toEqual(['music', 'existing', 'tools', 'spotify', 'downloads', 'playlists']);
    expect(STEPS.map((s) => STEP_LABELS[s])).toEqual(['Music folder', 'Your existing music', 'Programs', 'Spotify',
      'Downloads', 'First playlist']);
  });
  it("are the engine's six, in the engine's order", () => {
    expect([...STEPS]).toEqual([...SETUP_STEPS]);
    expect(Object.keys(STEP_LABELS)).toEqual([...SETUP_STEPS]);
  });
  it('go back and forward along that order', () => {
    expect(neighbour('downloads', -1)).toBe('spotify');
    expect(neighbour('downloads', 1)).toBe('playlists');
    expect(neighbour('music', 1)).toBe('existing');
    expect(neighbour('tools', -1)).toBe('existing');
    expect(neighbour('existing', -1)).toBe('music');
    expect(neighbour('music', -1)).toBeNull();
    expect(neighbour('playlists', 1)).toBeNull();
  });
  it('are told from other words in the address', () => {
    expect(isStep('spotify')).toBe(true);
    expect(isStep('nothing')).toBe(false);
    expect(isStep(undefined)).toBe(false);
  });
  it("find a step's row in the status", () => {
    expect(stepRow(fresh, 'tools')).toMatchObject({ id: 'tools', done: true });
    expect(stepRow(fresh, 'spotify')).toMatchObject({ id: 'spotify', done: false });
    expect(stepRow(status({ steps: [] }), 'spotify')).toBeUndefined();
  });
});

describe('the music folder step', () => {
  it('opens Settings → Music folder once setup is done', () => {
    expect(doneRedirect(complete, 'music')).toBe('/settings/music');
  });
});

describe('Client ID check', () => {
  it('accepts 32 hex characters in any case', () => {
    expect(checkClientId('4f1c0a9b2d3e4f5a6b7c8d9e0f1ae9a2')).toBe('ok');
    expect(checkClientId('4F1C0A9B2D3E4F5A6B7C8D9E0F1AE9A2')).toBe('ok');
  });
  it('trims spaces around it', () => {
    expect(checkClientId('  4f1c0a9b2d3e4f5a6b7c8d9e0f1ae9a2 \n')).toBe('ok');
  });
  it('refuses wrong length, other letters and spaces inside', () => {
    expect(checkClientId('4f1c0a9b2d3e4f5a6b7c8d9e0f1ae9a')).toBe('bad');
    expect(checkClientId('zf1c0a9b2d3e4f5a6b7c8d9e0f1ae9a2')).toBe('bad');
    expect(checkClientId('4f1c0a9b2d3e4f5a 6b7c8d9e0f1ae9a2')).toBe('bad');
  });
  it('is empty for nothing typed', () => {
    expect(checkClientId('   ')).toBe('empty');
  });
});

describe('the strip', () => {
  const marks = (r: SetupStepRow[], current: WizardStep | null) => stripFrom(r, current).map((x) => x.state);
  it('marks the step on screen as the route says, whatever the row says', () => {
    expect(marks(rows('music'), 'music')[0]).toBe('current');
    expect(marks(rows(), 'tools')[2]).toBe('current');
  });
  it('then a done step, then one the engine says can be opened, then a locked one', () => {
    const r = rows('music').map((x) => (x.id === 'tools' || x.id === 'spotify' ? { ...x, reachable: false } : x));
    expect(marks(r, 'existing')).toEqual(['done', 'current', 'locked', 'locked', 'open', 'open']);
  });
  it('says each step in its words and sends its done', () => {
    expect(stripFrom(rows('music'), null)[0]).toEqual({ key: 'music', label: 'Music folder', done: true, state: 'done' });
    expect(stripFrom([], 'music')).toEqual([]);
  });
});

describe('where an address goes', () => {
  it('a step address stays while a folder is chosen', () => {
    expect(setupRoute(fresh, 'tools')).toBeNull();
    expect(setupRoute(fresh, 'music')).toBeNull();
  });
  it("a bare #/setup opens at the engine's next step", () => {
    expect(setupRoute(fresh, null)).toBe('/setup/spotify');
    expect(setupRoute({ ...fresh, next_step: 'downloads' }, null)).toBe('/setup/downloads');
  });
  it('nothing left to do: the address stays (a done setup opens Settings: doneRedirect)', () => {
    expect(setupRoute(complete, null)).toBeNull();
  });
  it('with no music folder only the music step opens, whatever was asked', () => {
    expect(setupRoute(noMusic, null)).toBe('/setup/music');
    expect(setupRoute(noMusic, 'playlists')).toBe('/setup/music');
    expect(setupRoute({ ...noMusic, next_step: 'tools' }, 'tools')).toBe('/setup/music');
    expect(setupRoute(noMusic, 'music')).toBeNull();
  });
});

describe("Spotify's Client ID form", () => {
  it('shows while no Client ID is saved, also when Spotify was left out before it was set up', () => {
    expect(needsClientId(fresh, false)).toBe(true);
    const skipped = status({ spotify_app: false, spotify_login: false, spotify_skipped: true,
      spotify: { ...complete.spotify, state: 'left_out', app: false } });
    expect(needsClientId(skipped, false)).toBe(true);
  });
  it('is hidden once one is saved, unless the person asks for another', () => {
    expect(needsClientId(complete, false)).toBe(false);
    expect(needsClientId(complete, true)).toBe(true);
  });
});

describe('the one filled card on the Downloads step', () => {
  it('is Qobuz while the step is not done', () => {
    expect(filledCard(status({ steps: rows('music', 'tools', 'spotify') }))).toBe('qobuz');
  });
  it('is none once the step is done (Continue is filled then)', () => {
    expect(filledCard(complete)).toBeNull();
  });
});

describe('a done setup opens Settings', () => {
  it('sends each step to its Settings row (the first playlist to Playlists)', () => {
    expect(doneRedirect(complete, 'tools')).toBe('/settings/programs');
    expect(doneRedirect(complete, 'existing')).toBe('/settings/folders');
    expect(doneRedirect(complete, 'spotify')).toBe('/settings/spotify');
    expect(doneRedirect(complete, 'downloads')).toBe('/settings/qobuz');
    expect(doneRedirect(complete, 'playlists')).toBe('/playlists');
  });
  it('sends #/setup to Settings', () => {
    expect(doneRedirect(complete, null)).toBe('/settings');
    expect(doneRedirect(status({ complete: false }), null)).toBeNull();
  });
  it('keeps an open setup in the guide', () => {
    expect(doneRedirect(fresh, 'spotify')).toBeNull();
    expect(doneRedirect(fresh, null)).toBeNull();
  });
  it("keeps a Spotify left out in the guide's Spotify step, where Settings sends it to make the app (plan stage 3, D1)", () => {
    const skipped = status({ spotify_app: false, spotify_login: false, spotify_skipped: true,
      spotify: { ...complete.spotify, state: 'left_out', app: false, tone: 'none', card_tone: 'default' } });
    expect(doneRedirect(skipped, 'spotify')).toBeNull();
    expect(doneRedirect(skipped, 'downloads')).toBe('/settings/qobuz');
    expect(doneRedirect(skipped, null)).toBe('/settings');
  });
});

describe('secrets are not kept', () => {
  it('takeSecret empties the input element', () => {
    const el = { value: 'my password' };
    expect(takeSecret(el)).toBe('my password');
    expect(el.value).toBe('');
  });
});

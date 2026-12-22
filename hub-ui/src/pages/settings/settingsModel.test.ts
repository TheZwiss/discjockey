import { describe, expect, it } from 'vitest';
import { SETTINGS_ROWS as SENT_ROWS, type JobSnap } from '$lib/bridge/types';
import { ROW_GROUPS, ROW_LEADS, ROW_NAMES, SETTINGS_ROWS, cardJob, isAccountRow, isSettingsRow, updateOutcome } from './settingsModel';

const snap = (kind: string, running: boolean, finished: unknown = null): JobSnap => ({ id: 'job:00000004', kind, track_id: null,
  started: '', running, stopping: false, last: {}, results: [], finished, actions: [] });

describe('a card picks up its job', () => {
  it('its own kind: the id while it runs, how it ended after; another kind or none: nothing', () => {
    expect(cardJob(snap('update_tools', true), 'update_tools')).toEqual({ id: 'job:00000004', running: true });
    const fin = { ok: true, problem: null, message: '', result: { before: {}, after: {} } };
    expect(cardJob(snap('update_tools', false, fin), 'update_tools')).toEqual({ id: 'job:00000004', running: false, finished: fin });
    expect(cardJob(snap('setup_spotify_login', true), 'setup_spotify_login')).toEqual({ id: 'job:00000004', running: true });
    expect(cardJob(snap('sync', true), 'update_tools')).toBeNull();
    expect(cardJob(null, 'setup_spotify_login')).toBeNull();
  });
  it("a rollback job is the card's own too", () => {
    expect(cardJob(snap('rollback_tools', true), 'rollback_tools')).toEqual({ id: 'job:00000004', running: true });
  });
});

describe('how an update or Go back ended', () => {
  it("the engine's lines when it worked, the words when it failed, nothing when stopped", () => {
    expect(updateOutcome({ ok: true, result: { lines_text: ['streamrip 2.1.0 → 2.1.1'], restart: false } }))
      .toEqual({ lines: ['streamrip 2.1.0 → 2.1.1'], error: null });
    expect(updateOutcome({ ok: false, problem: 'failed', message: "The tools couldn't be updated." }))
      .toEqual({ lines: null, error: "The tools couldn't be updated." });
    expect(updateOutcome({ ok: false, problem: 'stopped', message: 'Stopped.' })).toEqual({ lines: null, error: null });
    expect(updateOutcome(null)).toEqual({ lines: null, error: null });
  });
  it('an answer without lines shows none', () => {
    expect(updateOutcome({ ok: true, result: null })).toEqual({ lines: null, error: null });
  });
});

describe('settings list', () => {
  it('every row has a name and a lead and sits in exactly one group', () => {
    const grouped = ROW_GROUPS.flatMap((g) => g.rows);
    expect([...grouped].sort()).toEqual([...SETTINGS_ROWS].sort());
    for (const r of SETTINGS_ROWS) {
      expect(ROW_LEADS[r]).toBeTruthy();
      expect(ROW_NAMES[r]).toBeTruthy();
    }
  });
  it("the rows are the engine's rows, in its order", () => {
    expect([...SETTINGS_ROWS]).toEqual([...SENT_ROWS]);
  });
  it('every service row leads with its own logo (YouTube for Premium), the rest with a glyph', () => {
    expect(ROW_LEADS.qobuz).toEqual({ logo: 'qobuz' });
    expect(ROW_LEADS.youtube).toEqual({ logo: 'youtube' });
    expect(ROW_LEADS.soundcloud).toEqual({ logo: 'soundcloud' });
    expect(ROW_LEADS.spotify).toEqual({ logo: 'spotify' });
    expect(ROW_LEADS.youtube_music).toEqual({ logo: 'youtubemusic' });
    for (const r of ['music', 'folders', 'upgrades', 'programs', 'about', 'reports'] as const) expect('glyph' in ROW_LEADS[r]).toBe(true);
  });
  it('Reading playlists holds Spotify and YouTube Music', () => {
    expect(ROW_GROUPS.find((g) => g.label === 'Reading playlists')?.rows).toEqual(['spotify', 'youtube_music']);
    expect(ROW_GROUPS.map((g) => g.label)).toEqual(['Downloads', 'Reading playlists', 'This Mac']);
  });
  it('This Mac holds the music folder, the watched folders, upgrades, programs, About and reports', () => {
    expect(ROW_GROUPS.find((g) => g.label === 'This Mac')?.rows).toEqual(['music', 'folders', 'upgrades', 'programs',
      'about', 'reports']);
  });
  it('Upgrades sits after Watched folders and leads with the upgrade arrow, set heavier to weigh what ▤ ◫ ⌘ weigh', () => {
    const mac = ROW_GROUPS.find((g) => g.label === 'This Mac')!.rows;
    expect(mac.indexOf('upgrades')).toBe(mac.indexOf('folders') + 1);
    expect(ROW_LEADS.upgrades).toEqual({ glyph: '↑', heavy: true });
    expect(Object.entries(ROW_LEADS).filter(([, l]) => 'heavy' in l).map(([r]) => r)).toEqual(['upgrades']);
  });
  it('only the download services open an account panel', () => {
    expect(SETTINGS_ROWS.filter(isAccountRow)).toEqual(['qobuz', 'youtube', 'soundcloud']);
  });
  it('a row in the address is a known row', () => {
    expect(isSettingsRow('programs')).toBe(true);
    expect(isSettingsRow('nope')).toBe(false);
    expect(isSettingsRow(undefined)).toBe(false);
  });
});

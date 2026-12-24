import { afterEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { installBridge, _resetBridge } from '../bridge/client';
import { dispatch } from '../bridge/events';
import { EMPTY_HUB, dataVersion, filesVersion, hub, refreshHub, refreshOnNoLibrary, readBlockIn, reduceHub,
  saveCrateShown, saveCratesShown, saveFavourites } from './hub';
import type { ReadStatus } from '../bridge/types';

describe('reduceHub', () => {
  it('tracks the write job from JobStarted to JobFinished', () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000003', kind: 'sync', track_id: null, batch_kind: null });
    expect(s.job).toMatchObject({ id: 'job:00000003', kind: 'sync', running: true });
    s = reduceHub(s, { type: 'RunStarted', total: 1, actions: [{ kind: 'acquire', track_id: 't4', title: 'AEIOU', artist: 'Pegassi' }] });
    expect(s.job?.actions).toHaveLength(1);
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000003', kind: 'sync', ok: true, problem: null, message: '', result: null });
    expect(s.job).toMatchObject({ id: 'job:00000003', running: false });
  });
  it('the snapshot a live JobStarted builds carries its batch kind, as job_status does after a reload', () => {
    const s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000004', kind: 'batch_resume', track_id: null, batch_kind: 'convert' });
    expect(s.job).toMatchObject({ id: 'job:00000004', kind: 'batch_resume', batch_kind: 'convert', running: true });
  });
  it('a sign-in waits in its own slot and never blocks a write', () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000005', kind: 'account_sign_in', track_id: null, batch_kind: null });
    expect(s.job).toBeNull();
    expect(s.sign_in).toMatchObject({ id: 'job:00000005', running: true });
    s = reduceHub(s, { type: 'JobStarted', job_id: 'job:00000006', kind: 'sync', track_id: null, batch_kind: null });
    expect(s.job).toMatchObject({ id: 'job:00000006', running: true });
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000005', kind: 'account_sign_in', ok: true, problem: null, message: '',
      result: null });
    expect(s.sign_in).toMatchObject({ id: 'job:00000005', running: false });
    expect(s.job).toMatchObject({ id: 'job:00000006', running: true });
  });
  it("keeps the running import's last ImportProgress on its job, and only there", () => {
    const p = { type: 'ImportProgress' as const, phase: 'tags' as const, done: 40, total: 300, unreadable: 1,
      text: 'Reading tags · 40 of 300', share: 40 / 300 };
    expect(reduceHub(EMPTY_HUB, p)).toBe(EMPTY_HUB);
    const sync = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000002', kind: 'sync', track_id: null, batch_kind: null });
    expect(reduceHub(sync, p).job?.last.ImportProgress).toBeUndefined();
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000003', kind: 'import', track_id: null, batch_kind: null });
    s = reduceHub(s, p);
    expect(s.job?.last.ImportProgress).toEqual(p);
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000003', kind: 'import', ok: true, problem: null, message: 'Imported 300 files.',
      result: null });
    expect(reduceHub(s, { ...p, done: 41 }).job?.last.ImportProgress).toEqual(p);
  });
  it('a refresh is not a write job', () => {
    const s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000001', kind: 'refresh', track_id: null, batch_kind: null });
    expect(s.job).toBeNull();
    expect(s.refresh_running).toBe(true);
    expect(reduceHub(s, { type: 'JobFinished', job_id: 'job:00000001', kind: 'refresh', ok: true, problem: null, message: '',
      result: null }).refresh_running).toBe(false);
  });
  it("says the same of the running read in read_status.reading, which the header slot reads", () => {
    const read_status = { reading: false } as ReadStatus;
    let s = reduceHub({ ...EMPTY_HUB, read_status }, { type: 'JobStarted', job_id: 'job:00000001', kind: 'refresh', track_id: null, batch_kind: null });
    expect([s.refresh_running, s.read_status?.reading]).toEqual([true, true]);
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000001', kind: 'refresh', ok: true, problem: null, message: '', result: null });
    expect([s.refresh_running, s.read_status?.reading]).toEqual([false, false]);
  });
  it('remembers that the read was stopped until the next read starts', () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000001', kind: 'refresh', track_id: null, batch_kind: null });
    expect(s.read_stopped).toBe(false);
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000001', kind: 'refresh', ok: false, problem: 'stopped',
      message: 'Stopped.', result: null });
    expect(s.refresh_running).toBe(false);
    expect(s.read_stopped).toBe(true);
    s = reduceHub(s, { type: 'JobStarted', job_id: 'job:00000002', kind: 'refresh', track_id: null, batch_kind: null });
    expect(s.read_stopped).toBe(false);
    expect(reduceHub(s, { type: 'JobFinished', job_id: 'job:00000002', kind: 'refresh', ok: true, problem: null, message: '',
      result: null }).read_stopped).toBe(false);
  });
  it('a terminal read that ended stopped leaves the window\'s own read flags alone', () => {
    const ended = { type: 'JobFinished', job_id: 'job:00000009', kind: 'refresh', ok: false, problem: 'stopped',
      message: 'Stopped.', result: null } as const;
    expect(reduceHub({ ...EMPTY_HUB, refresh_running: false }, ended).read_stopped).toBe(false);
    expect(reduceHub({ ...EMPTY_HUB, refresh_running: true }, ended).read_stopped).toBe(true);
  });
  it('keeps which playlist is being read until the read ends', () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000001', kind: 'refresh', track_id: null, batch_kind: null });
    s = reduceHub(s, { type: 'ReadingPlaylist', index: 3, total: 7, folder: 'Powertrance' });
    expect(s.read_progress).toEqual({ index: 3, total: 7, folder: 'Powertrance' });
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000001', kind: 'refresh', ok: true, problem: null, message: '',
      result: null });
    expect(s.read_progress).toBeNull();
  });
  it("a sync's own read ends at RunStarted", () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000002', kind: 'sync', track_id: null, batch_kind: null });
    s = reduceHub(s, { type: 'ReadingPlaylist', index: 1, total: 2, folder: 'Hard_Bounce' });
    expect(s.read_progress?.index).toBe(1);
    expect(reduceHub(s, { type: 'RunStarted', total: 0, actions: [] }).read_progress).toBeNull();
  });
  it('a background scan is no activity: it keeps the job slot, the reading progress and the reading line', () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000002', kind: 'sync', track_id: null, batch_kind: null });
    s = reduceHub(s, { type: 'ReadingPlaylist', index: 1, total: 2, folder: 'Hard_Bounce' });
    s = reduceHub(s, { type: 'JobStarted', job_id: 'job:00000003', kind: 'scan', track_id: null, batch_kind: null });
    expect(s.job).toMatchObject({ id: 'job:00000002', kind: 'sync', running: true });
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000003', kind: 'scan', ok: true, problem: null, message: '', result: null });
    expect(s.job).toMatchObject({ id: 'job:00000002', running: true });
    expect(s.read_progress).toEqual({ index: 1, total: 2, folder: 'Hard_Bounce' });
  });
  it('a scan alone leaves the job slot empty', () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000003', kind: 'scan', track_id: null, batch_kind: null });
    s = reduceHub(s, { type: 'JobFinished', job_id: 'job:00000003', kind: 'scan', ok: true, problem: null, message: '', result: null });
    expect(s.job).toBeNull();
  });
  it("a sync's finish ends the reading line; another write job's finish does not", () => {
    let s = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000002', kind: 'sync', track_id: null, batch_kind: null });
    s = reduceHub(s, { type: 'ReadingPlaylist', index: 1, total: 2, folder: 'Hard_Bounce' });
    expect(reduceHub(s, { type: 'JobFinished', job_id: 'job:00000002', kind: 'sync', ok: false, problem: 'crashed', message: '',
      result: null }).read_progress).toBeNull();
    let t = reduceHub(EMPTY_HUB, { type: 'JobStarted', job_id: 'job:00000004', kind: 'refresh', track_id: null, batch_kind: null });
    t = reduceHub(t, { type: 'ReadingPlaylist', index: 1, total: 2, folder: 'Hard_Bounce' });
    t = reduceHub(t, { type: 'JobStarted', job_id: 'job:00000005', kind: 'download_track', track_id: 't1', batch_kind: null });
    expect(reduceHub(t, { type: 'JobFinished', job_id: 'job:00000005', kind: 'download_track', ok: true, problem: null, message: '',
      result: null }).read_progress).not.toBeNull();
  });
  it('follows the console: the engine\'s words and what they name, until the holder ends', () => {
    const busy = { type: 'ConsoleBusy' as const, running: true, job: 'job:00000007', kind: 'sync', line: '4 of 60',
      text: 'Sync running in the Terminal · 4 of 60', where: 'In the Terminal', sentence_text: 'Sync running in the Terminal · 4 of 60.' };
    const held = reduceHub(EMPTY_HUB, busy);
    expect(held.console_running).toBe(true);
    expect(held.console).toEqual({ job: 'job:00000007', kind: 'sync', line: '4 of 60', text: 'Sync running in the Terminal · 4 of 60',
      sentence_text: 'Sync running in the Terminal · 4 of 60.', where: 'In the Terminal' });
    // another window's job is told as such (the live view says "In another window", not "In the Terminal")
    expect(reduceHub(EMPTY_HUB, { ...busy, text: 'Sync running in another window · 4 of 60', where: 'In another window' }).console?.where)
      .toBe('In another window');
    const ended = reduceHub(held, { type: 'ConsoleBusy', running: false, job: null, kind: null, line: null, text: null, where: null, sentence_text: null });
    expect([ended.console_running, ended.console]).toEqual([false, null]);
    // a changed line is a new event: the words follow it
    expect(reduceHub(held, { ...busy, line: '5 of 60', text: 'Sync running in the Terminal · 5 of 60' }).console?.text)
      .toBe('Sync running in the Terminal · 5 of 60');
    // a holder with no registry entry (an older Discjockey) names nothing but still has its sentence
    const unnamed = reduceHub(EMPTY_HUB, { type: 'ConsoleBusy', running: true, job: null, kind: null, line: null,
      text: 'A Discjockey command is running in the Terminal', where: null, sentence_text: 'A Discjockey command is running in the Terminal.' });
    expect([unnamed.console_running, unnamed.console]).toEqual([true, { job: null, kind: null, line: null,
      text: 'A Discjockey command is running in the Terminal', sentence_text: 'A Discjockey command is running in the Terminal.',
      where: null }]);
  });
  it('AppUpdate replaces the update answer', () => {
    const url = 'https://github.com/TheZwiss/discjockey/releases/tag/v1.1.0';
    const s = reduceHub(EMPTY_HUB, { type: 'AppUpdate', state: 'available', current: '1.0.0', latest: '1.1.0', url,
      about_text: '1.1 is available', link_text: 'Discjockey 1.1 is available', panel_text: null });
    expect(s.app_update).toEqual({ state: 'available', current: '1.0.0', latest: '1.1.0', url, about_text: '1.1 is available',
      link_text: 'Discjockey 1.1 is available', panel_text: null });
    expect(reduceHub(s, { type: 'AppUpdate', state: 'up_to_date', current: '1.1.0', latest: null, url: null,
      about_text: 'up to date', link_text: null, panel_text: 'Up to date' })
      .app_update?.state).toBe('up_to_date');
  });
});

describe('readBlockIn: the read is blocked only by a service playlists.txt uses (plan stage 3, D1)', () => {
  const both = (spotify: boolean, qobuz: boolean): ReadStatus['services'] => [
    { service: 'spotify', name: 'Spotify', connected: spotify }, { service: 'qobuz', name: 'Qobuz', connected: qobuz }];
  const ok: ReadStatus = { read_at: '2026-10-21T10:00:00Z', minutes_ago: 2, problem: null, problem_service: null,
    message: '', services: both(true, true), said: null, login_block: null, login_block_text: null, blocked: false, blocked_text: null, lines_changed: false, reading: false, offline: false, auto_read: false };
  it('is null while nothing is known yet and while every used service is connected', () => {
    expect(readBlockIn(null)).toBeNull();
    expect(readBlockIn(ok)).toBeNull();
  });
  it('names the first used service that is not connected', () => {
    expect(readBlockIn({ ...ok, services: both(true, false) })).toEqual({ kind: 'not_set_up', service: 'qobuz' });
    expect(readBlockIn({ ...ok, services: both(false, false) })).toEqual({ kind: 'not_set_up', service: 'spotify' });
  });
  it('ignores a service playlists.txt does not use (a Spotify left out with only Qobuz lines)', () => {
    expect(readBlockIn({ ...ok, services: [{ service: 'qobuz', name: 'Qobuz', connected: true }] })).toBeNull();
    expect(readBlockIn({ ...ok, services: [] })).toBeNull();
  });
  it("takes the read's expired login, with its service (Spotify when the bridge doesn't say)", () => {
    expect(readBlockIn({ ...ok, problem: 'login_expired', problem_service: 'spotify' }))
      .toEqual({ kind: 'login_expired', service: 'spotify' });
    expect(readBlockIn({ ...ok, problem: 'login_expired' })).toEqual({ kind: 'login_expired', service: 'spotify' });
  });
  it("takes a read's missing login only with its service (without one it is a missing playlists.txt)", () => {
    expect(readBlockIn({ ...ok, services: both(true, false), problem: 'not_set_up', problem_service: 'qobuz' }))
      .toEqual({ kind: 'not_set_up', service: 'qobuz' });
    expect(readBlockIn({ ...ok, problem: 'not_set_up' })).toBeNull();
  });
  it("drops a read's stored missing login once that service is connected (the user logged in since)", () => {
    expect(readBlockIn({ ...ok, problem: 'not_set_up', problem_service: 'qobuz' })).toBeNull();
    // the other service being down still blocks, and names itself
    expect(readBlockIn({ ...ok, services: both(false, true), problem: 'not_set_up', problem_service: 'qobuz' }))
      .toEqual({ kind: 'not_set_up', service: 'spotify' });
  });
  it('keeps a stored missing login when the poll does not list the service at all', () => {
    expect(readBlockIn({ ...ok, services: [], problem: 'not_set_up', problem_service: 'qobuz' }))
      .toEqual({ kind: 'not_set_up', service: 'qobuz' });
  });
  it('keeps a stored expired login even when the service is connected', () => {
    expect(readBlockIn({ ...ok, problem: 'login_expired', problem_service: 'qobuz' }))
      .toEqual({ kind: 'login_expired', service: 'qobuz' });
  });
  it('is null for problems a read can fix (offline)', () => {
    expect(readBlockIn({ ...ok, problem: 'offline', offline: true })).toBeNull();
  });
});

describe('a no_library answer from any page', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  const music = (state: string) => ({ ok: true, music: { state, ready: state === 'ok', path: '/Volumes/DJ', suggested: '/x' } });
  function bridge(setupState: () => string) {
    const calls = { setup: 0 };
    const w = new EventTarget() as any;
    (globalThis as any).window = w;
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => { calls.setup += 1; return music(setupState()); },
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
      todo: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
    });
    return calls;
  }
  it('reads the setup state again, so the gate shows the missing screen', async () => {
    let state = 'ok';
    const calls = bridge(() => state);
    await refreshHub();
    expect(get(hub).setup?.music.state).toBe('ok');
    const { api } = await import('../bridge/client');
    state = 'missing';
    await api.todo('all', false);
    await vi.waitFor(() => expect(get(hub).setup?.music.state).toBe('missing'));
    const after = calls.setup;
    await api.todo('all', false);  // the gate knows now: no more reads
    await new Promise((r) => setTimeout(r, 20));
    expect(calls.setup).toBe(after);
  });
  it('does not loop on the sidebar call of its own refresh', async () => {
    const calls = bridge(() => 'ok');
    await refreshHub();  // the gate knows "ok"
    const before = calls.setup;
    refreshOnNoLibrary();
    await vi.waitFor(() => expect(calls.setup).toBe(before + 1));
    await new Promise((r) => setTimeout(r, 30));
    expect(calls.setup).toBe(before + 1);
  });
});

describe('an AppUpdate event that arrives while a refresh runs', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  // the event reads the hub again (Settings' About row is the setup status' line), so a second round follows the first;
  // the first round's (older) answer, which the gate holds back, must not overwrite the event's even before it ends
  it('is not overwritten by the older app_update() answer', async () => {
    (globalThis as any).window = new EventTarget();
    let release: () => void = () => {};
    let release2: () => void = () => {};
    let asked = 0;
    const gate = new Promise<void>((r) => { release = r; });
    const gate2 = new Promise<void>((r) => { release2 = r; });
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => {
        if (++asked > 1) {
          await gate2;
          return { ok: true, state: 'available', current: '1.0.0', latest: '1.1.0', url: null, about_text: null, link_text: null };
        }
        await gate;
        return { ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null, about_text: null, link_text: null };
      },
    });
    const refresh = refreshHub();
    dispatch({ type: 'AppUpdate', state: 'available', current: '1.0.0', latest: '1.1.0',
      url: 'https://github.com/TheZwiss/Discjockey/releases/tag/v1.1.0', about_text: '1.1 is available',
      link_text: 'Discjockey 1.1 is available', panel_text: null });
    release();
    await vi.waitFor(() => expect(get(hub).setup).not.toBeNull());  // the first round ended; the second waits for its gate
    expect(get(hub).app_update?.state).toBe('available');
    release2();
    await refresh;
    expect(get(hub).app_update?.state).toBe('available');
  });
});

describe('a plain refresh after an AppUpdate event', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  // nothing newer arrived during this round: the answer of app_update() is taken, even over an earlier event
  it('takes the answer of app_update() when no event arrived during the round', async () => {
    (globalThis as any).window = new EventTarget();
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null, about_text: null,
        link_text: null, panel_text: null }),
    });
    dispatch({ type: 'AppUpdate', state: 'available', current: '1.0.0', latest: '1.1.0', url: null, about_text: '1.1 is available',
      link_text: null, panel_text: null });
    expect(get(hub).app_update?.state).toBe('available');
    await refreshHub();
    expect(get(hub).app_update?.state).toBe('unknown');
  });
});

describe('a setup_status that fails', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  it('is kept as setup_error until a read answers, so a page can tell "not read yet" from "could not be read"', async () => {
    (globalThis as any).window = new EventTarget();
    let fail = true;
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => fail ? { ok: false, kind: 'failed', message: "Discjockey couldn't read its setup." }
        : { ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } },
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
    expect(EMPTY_HUB.setup_error).toBeNull();
    await refreshHub();
    expect(get(hub).setup_error).toMatchObject({ kind: 'failed', message: "Discjockey couldn't read its setup." });
    fail = false;
    await refreshHub();
    expect(get(hub).setup?.music.state).toBe('ok');
    expect(get(hub).setup_error).toBeNull();
  });
});

describe('a sidebar read that fails', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  it('is kept as sidebar_error until a read answers, so the column can say why it has no rows', async () => {
    (globalThis as any).window = new EventTarget();
    let fail = true;
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => fail ? { ok: false, kind: 'config_invalid', message: "playlists.txt isn't readable as text." }
        : { ok: true, todo: 4, favourites: [], playlists: [], folders: [] },
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
    await refreshHub();
    expect(get(hub).sidebar_error).toMatchObject({ kind: 'config_invalid', message: "playlists.txt isn't readable as text." });
    fail = false;
    await refreshHub();
    expect(get(hub).sidebar).toMatchObject({ todo: 4 });
    expect(get(hub).sidebar_error).toBeNull();
    // a later failed read says why but keeps the rows there are
    fail = true;
    await refreshHub();
    expect(get(hub).sidebar).toMatchObject({ todo: 4 });
    expect(get(hub).sidebar_error?.kind).toBe('config_invalid');
  });
});

describe('the last sync in job_status', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  it('starts as none and is copied from the engine on every refresh', async () => {
    expect(EMPTY_HUB.last_sync).toBeNull();
    (globalThis as any).window = new EventTarget();
    let last: unknown = { job: 'job:0000000a', args: { plan_id: 'plan:0123456789ab', selected: ['act:acquire:t4:1'] }, ended: null };
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        last_sync: last, sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
    await refreshHub();
    expect(get(hub).last_sync).toEqual(last);
    last = null;
    await refreshHub();
    expect(get(hub).last_sync).toBeNull();
  });
});

describe('the console state while the hub is read (B2, B4)', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  const JOB = 'job:00000c0d';
  const busy = (job: string | null, line: string | null) => ({ type: 'ConsoleBusy' as const, running: true, job, kind: 'sync', line,
    text: `Sync running in the Terminal${line ? ` · ${line}` : ''}`, where: 'In the Terminal',
    sentence_text: `Sync running in the Terminal${line ? ` · ${line}` : ''}.` });
  const none = { ok: true, job: null, refresh_running: false, console_running: false, console: null, read_status: null, sign_in: null };
  function bridge(jobStatus: () => Promise<unknown>) {
    (globalThis as any).window = new EventTarget();
    installBridge({
      job_status: jobStatus,
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
  }
  const settle = async () => { await refreshHub(); };
  const flush = () => new Promise<void>((r) => setTimeout(r, 0));

  it('a ConsoleBusy naming a new job reads job_status again, so last_sync names it', async () => {
    let reads = 0;
    let named: string | null = null;
    bridge(async () => { reads++; return named ? { ...none, console_running: true, last_sync: { job: named, args: { plan_id: 'plan:1', selected: [] }, ended: null },
      console: { job: named, via: 'registry', kind: 'sync', line: null, text: 'Sync running in the Terminal', where: 'In the Terminal', sentence_text: 'Sync running in the Terminal.' } } : none; });
    await settle();
    reads = 0;
    named = JOB;
    dispatch(busy(JOB, null));
    await flush();
    expect(reads).toBe(1);
    expect(get(hub).last_sync?.job).toBe(JOB);
    named = 'job:00000c0e';   // the next Terminal sync
    dispatch(busy('job:00000c0e', null));
    await flush();
    expect(reads).toBe(2);
    expect(get(hub).last_sync?.job).toBe('job:00000c0e');
  });
  it('a ConsoleBusy of the job the state already holds reads nothing', async () => {
    let reads = 0;
    const named = { job: JOB, via: 'registry', kind: 'sync', line: null, text: 'Sync running in the Terminal', where: 'In the Terminal', sentence_text: 'Sync running in the Terminal.' };
    bridge(async () => { reads++; return { ...none, console_running: true, console: named }; });
    dispatch(busy(JOB, null));
    await flush();
    expect(get(hub).console?.job).toBe(JOB);
    reads = 0;
    dispatch(busy(JOB, '4 of 60'));
    dispatch(busy(JOB, '5 of 60'));
    await flush();
    expect(reads).toBe(0);
    expect(get(hub).console?.line).toBe('5 of 60');
    dispatch(busy(null, null));   // a holder nobody can name has no job to look up
    await flush();
    expect(reads).toBe(0);
  });

  it('a ConsoleBusy during refreshHub\'s calls beats its older job_status answer', async () => {
    let answer: unknown = { ...none, console_running: true,
      console: { job: JOB, via: 'registry', kind: 'sync', line: null, text: 'Sync running in the Terminal', where: 'In the Terminal', sentence_text: 'Sync running in the Terminal.' } };
    let gate: Promise<void> = Promise.resolve();
    bridge(async () => { await gate; return answer; });
    dispatch(busy(JOB, null));
    await settle();
    expect(get(hub).console).toMatchObject({ job: JOB, line: null });
    // the Terminal's progress line arrives while job_status (read before it) is still on its way
    let release: () => void = () => {};
    gate = new Promise<void>((r) => { release = r; });
    const read = answer;
    const refresh = refreshHub();
    dispatch(busy(JOB, '5 of 60'));
    release();
    await refresh;
    expect(read).toBe(answer);
    expect(get(hub).console).toMatchObject({ job: JOB, line: '5 of 60' });
    expect(get(hub).console_running).toBe(true);
    gate = Promise.resolve();
    answer = none;
    await refreshHub();   // nothing newer arrived during this one: its answer is taken again
    expect(get(hub).console).toBeNull();
    expect(get(hub).console_running).toBe(false);
  });
});

describe('a scan job in job_status', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  const snap = (kind: string) => ({ id: 'job:00000009', kind, track_id: null, started: '2026-10-24T10:00:00', running: true,
    stopping: false, last: {}, results: [], finished: null, actions: [] });
  function bridge(job: unknown) {
    (globalThis as any).window = new EventTarget();
    installBridge({
      job_status: async () => ({ ok: true, job, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
  }
  it('stays out of the job slot, like its events', async () => {
    bridge(snap('scan'));
    await refreshHub();
    expect(get(hub).job).toBeNull();
  });
  it('does not replace a sync that is running', async () => {
    bridge(snap('sync'));
    await refreshHub();
    expect(get(hub).job).toMatchObject({ kind: 'sync', running: true });
  });
});

describe('a JobFinished of another process', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  it("for a job this window never saw makes the pages read again", async () => {
    (globalThis as any).window = new EventTarget();
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: true, todo: 2, all_tracks: 5, folders: [], not_in_playlist: 3, limits_warning: false }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
    const before = get(dataVersion);
    dispatch({ type: 'JobFinished', job_id: 'job:0000ffff', kind: 'sync', ok: true, problem: null, message: '', result: null });
    expect(get(dataVersion)).toBe(before + 1);
    await refreshHub();
  });
});

describe('a DrivesChanged event', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  it("re-reads what shows a file's state and the sidebar, but not every page", async () => {
    (globalThis as any).window = new EventTarget();
    let sidebars = 0;
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => { sidebars++; return { ok: true, todo: 2, all_tracks: 5, folders: [], not_in_playlist: 3,
        limits_warning: false }; },
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
    const files = get(filesVersion), data = get(dataVersion);
    dispatch({ type: 'DrivesChanged', away: 1 });
    expect(get(filesVersion)).toBe(files + 1);
    expect(get(dataVersion)).toBe(data);  // Sync, Playlists and the rest don't re-read for a drive
    await refreshHub();
    expect(sidebars).toBeGreaterThanOrEqual(1);
    expect(get(hub).sidebar?.todo).toBe(2);
    dispatch({ type: 'JobFinished', job_id: 'job:00000001', kind: 'scan', ok: true, problem: null, message: '', result: null });
    expect(get(filesVersion)).toBe(files + 2);  // a finished job counts for both
    await refreshHub();
  });
});

describe('a full refreshHub that lands during a Favourites save', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  /** the sidebar answer is what was stored when the call was made, and the first call answers late */
  function slowFirstSidebar() {
    (globalThis as any).window = new EventTarget();
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => { release = r; });
    let stored = ['playlist:a'];
    let calls = 0;
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
      sidebar: async () => {
        const read = [...stored];
        if (++calls === 1) await gate;
        return { ok: true, todo: 0, all_tracks: 0, not_in_playlist: 0, limits_warning: false,
          favourites: read.map((key) => ({ key })), playlists: [], watched: [], library_folders: [] };
      },
      edit_favourites: async (_op: string, keys: string[]) => { stored = [...keys, ...stored]; return { ok: true, favourites: stored }; },
    });
    return release;
  }
  const order = () => get(hub).sidebar?.favourites.map((f) => f.key);
  it('does not put the old order back when its sidebar answer arrives after the save read the new one', async () => {
    const release = slowFirstSidebar();
    const refresh = refreshHub();           // its sidebar question was asked before the save wrote
    await saveFavourites('add', 'playlist:b', 1);
    expect(order()).toEqual(['playlist:b', 'playlist:a']);
    release();
    await refresh;
    expect(order()).toEqual(['playlist:b', 'playlist:a']);
  });
  it('a save is read back even when a full refresh asks after it and has not answered yet', async () => {
    (globalThis as any).window = new EventTarget();
    let stored = ['playlist:a'];
    let release = () => {};
    const gate = new Promise<void>((r) => { release = r; });
    let calls = 0;
    let answerSave = () => {};
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, read_status: null, sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
      sidebar: async () => {
        const read = [...stored];
        // the first read fills the sidebar; the save's own read answers when told; the full refresh's after it stays out
        const call = ++calls;
        if (call === 2) await new Promise<void>((r) => { answerSave = r; });
        else if (call === 3) await gate;
        return { ok: true, todo: 0, all_tracks: 0, not_in_playlist: 0, limits_warning: false,
          favourites: read.map((key) => ({ key })), playlists: [], watched: [], library_folders: [] };
      },
      edit_favourites: async (_op: string, keys: string[]) => { stored = [...keys, ...stored]; return { ok: true, favourites: stored }; },
    });
    await refreshHub();
    expect(order()).toEqual(['playlist:a']);
    const saved = saveFavourites('add', 'playlist:b', 1);
    await vi.waitFor(() => expect(calls).toBe(2));
    const refresh = refreshHub();
    await vi.waitFor(() => expect(calls).toBe(3));
    answerSave();
    await saved;
    expect(order()).toEqual(['playlist:b', 'playlist:a']);
    release();
    await refresh;
    expect(order()).toEqual(['playlist:b', 'playlist:a']);
  });
  it('still takes the full refresh answer when no save came after it', async () => {
    const release = slowFirstSidebar();
    const refresh = refreshHub();
    release();
    await refresh;
    expect(order()).toEqual(['playlist:a']);
  });
});

describe('the sidebar is read again (plan library stage 5, B2.4 and D15)', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  /** a bridge that counts the sidebar reads and keeps the Favourites the way library.db would */
  function bridge(opts: { busy?: boolean; hang?: boolean } = {}) {
    (globalThis as any).window = new EventTarget();
    const seen = { sidebars: 0, others: 0, edits: [] as unknown[][], stored: ['playlist:a'], crates: [] as unknown[][] };
    const never = new Promise<never>(() => {});   // an unrelated call that does not answer
    installBridge({
      job_status: async () => { seen.others++; if (opts.hang) return never; return { ok: true, job: null, refresh_running: false, console_running: false, read_status: null,
        sign_in: null }; },
      setup_status: async () => { seen.others++; return { ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }; },
      sidebar: async () => { seen.sidebars++; return { ok: true, todo: 0, all_tracks: 0, not_in_playlist: 0, limits_warning: false,
        favourites: seen.stored.map((key) => ({ key })), playlists: [], watched: [], library_folders: [] }; },
      app_update: async () => { seen.others++; if (opts.hang) return never; return { ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }; },
      edit_favourites: async (op: string, keys: string[], to: number | null) => {
        seen.edits.push([op, keys, to]);
        if (opts.busy) return { ok: false, kind: 'busy', message: 'Discjockey couldn\'t save that just now.' };
        seen.stored = [...keys, ...seen.stored.filter((k) => !keys.includes(k))];
        return { ok: true, favourites: seen.stored };
      },
      set_crates_shown: async (paths: string[], shown: boolean) => {
        seen.crates.push(['many', paths, shown]);
        return opts.busy ? { ok: false, kind: 'busy', message: 'Held.' } : { ok: true, paths, shown };
      },
      set_crate_shown: async (path: string, shown: boolean) => {
        seen.crates.push(['one', path, shown]);
        return opts.busy ? { ok: false, kind: 'busy', message: 'Held.' } : { ok: true, path, shown };
      },
    });
    return seen;
  }
  const finished = (kind: string) => ({ type: 'JobFinished' as const, job_id: 'job:00000009', kind, ok: true, problem: null, message: '',
    result: null });
  it.each(['refresh', 'sync', 'import'])('after a finished %s job', async (kind) => {
    const seen = bridge();
    await refreshHub();
    const before = seen.sidebars;
    dispatch(finished(kind));
    await vi.waitFor(() => expect(seen.sidebars).toBeGreaterThan(before));
  });
  it('after a drive was plugged in or ejected', async () => {
    const seen = bridge();
    await refreshHub();
    const before = seen.sidebars;
    dispatch({ type: 'DrivesChanged', away: 1 });
    await vi.waitFor(() => expect(seen.sidebars).toBeGreaterThan(before));
  });
  it('after its own save of the Favourites, which shows the stored list', async () => {
    const seen = bridge();
    await refreshHub();
    const r = await saveFavourites('add', 'playlist:b', 1);
    expect(r).toMatchObject({ ok: true, favourites: ['playlist:b', 'playlist:a'] });
    expect(get(hub).sidebar?.favourites.map((f) => f.key)).toEqual(['playlist:b', 'playlist:a']);
    await saveFavourites('remove', 'playlist:b');
    expect(seen.edits).toEqual([['add', ['playlist:b'], 1], ['remove', ['playlist:b'], null]]);
  });
  it('after a refused save too: the stored list comes back and the refusal is handed on', async () => {
    const seen = bridge({ busy: true });
    await refreshHub();
    const before = seen.sidebars;
    const r = await saveFavourites('add', 'playlist:b');
    expect(r).toMatchObject({ ok: false, kind: 'busy' });
    expect(seen.sidebars).toBeGreaterThan(before);
    expect(get(hub).sidebar?.favourites.map((f) => f.key)).toEqual(['playlist:a']);
  });
  it('after its own crate switch', async () => {
    const seen = bridge();
    await refreshHub();
    const before = seen.sidebars;
    expect(await saveCrateShown('/Volumes/Example Drive/Albums/Aphex', false)).toMatchObject({ ok: true, shown: false });
    expect(seen.sidebars).toBeGreaterThan(before);
  });
  it('after several crate switches: one write, the sidebar read once, also after a refusal', async () => {
    const paths = ['/A/x', '/A/y', '/A/z'];
    const seen = bridge();
    await refreshHub();
    const before = seen.sidebars;
    expect(await saveCratesShown(paths, true)).toMatchObject({ ok: true, shown: true });
    expect(seen.crates).toEqual([['many', paths, true]]);
    expect(seen.sidebars).toBe(before + 1);
    const held = bridge({ busy: true });
    await refreshHub();
    const reads = held.sidebars;
    expect(await saveCratesShown(paths, false)).toMatchObject({ ok: false, kind: 'busy' });
    expect(held.sidebars).toBe(reads + 1);
  });
  it('a save reads only the sidebar and does not wait for the other calls', async () => {
    const seen = bridge();
    await refreshHub();
    const others = seen.others;
    await saveFavourites('add', 'playlist:b');
    await saveCrateShown('/Volumes/Example Drive/Albums/Aphex', false);
    expect(seen.others).toBe(others);
    const hung = bridge({ hang: true });
    const r = await saveFavourites('add', 'playlist:b', 1);   // would never return if it waited for job_status or app_update
    expect(r).toMatchObject({ ok: true });
    expect(get(hub).sidebar?.favourites.map((f) => f.key)).toEqual(['playlist:b', 'playlist:a']);
    expect(hung.sidebars).toBeGreaterThan(0);
  });
});

describe('a reloaded window while another process holds the library', () => {
  afterEach(() => { _resetBridge(); delete (globalThis as any).window; });
  it("learns the holder's words from job_status at once, and drops them when it has ended", async () => {
    (globalThis as any).window = new EventTarget();
    let holder: unknown = { job: 'job:00000007', via: 'terminal', kind: 'sync', line: '4 of 60',
      text: 'Sync running in the Terminal · 4 of 60' };
    installBridge({
      job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: holder !== null, console: holder,
        read_status: null, sign_in: null }),
      setup_status: async () => ({ ok: true, music: { state: 'ok', ready: true, path: '/Volumes/DJ', suggested: '/x' } }),
      sidebar: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      app_update: async () => ({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null }),
    });
    await refreshHub();
    expect([get(hub).console_running, get(hub).console]).toEqual([true, { job: 'job:00000007', kind: 'sync', line: '4 of 60',
      text: 'Sync running in the Terminal · 4 of 60' }]);
    holder = null;
    await refreshHub();
    expect([get(hub).console_running, get(hub).console]).toEqual([false, null]);
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { _resetBridge } from './bridge/client';
import { dispatch } from './bridge/events';
import { failed, jobFinished } from './bridge/fake/problemWords';
import type { ProblemKind } from './bridge/types';
import { readPlaylists } from './readPlaylists';
import { _resetJobs } from './stores/jobs';
import { toasts } from './stores/toasts';

/** A window whose `refresh` answers `answer` and whose read status holds `stored` as the last read's problem. */
function fakeWindow(answer: object, stored: ProblemKind | null = null) {
  const w = new EventTarget() as any;
  w.pywebview = { api: {
    refresh: vi.fn(async () => answer),
    job_status: async () => ({ ok: true, job: null, refresh_running: false, console_running: false, console: null,
      read_status: { problem: stored }, last_sync: null, sign_in: null }),
    setup_status: async () => failed('crashed', 'x'),
    sidebar: async () => failed('crashed', 'x'),
    app_update: async () => failed('crashed', 'x'),
  } };
  (globalThis as any).window = w;
}
const said = () => get(toasts).map((t) => [t.tone, t.title]);
/** Ends the job the read started, once `readPlaylists` waits for it. */
async function end(problem: ProblemKind, message: string) {
  await new Promise((r) => setTimeout(r, 0));
  dispatch(jobFinished({ job_id: 'job:00000001', kind: 'refresh', ok: false, problem, message, result: null,
    service: null }));
}
const started = { ok: true, job_id: 'job:00000001' };

beforeEach(() => { _resetBridge(); _resetJobs(); toasts.clear(); vi.spyOn(console, 'warn').mockImplementation(() => {}); });
afterEach(() => { vi.restoreAllMocks(); delete (globalThis as any).window; });

describe('readPlaylists', () => {
  it('says a refused read: nothing on screen would', async () => {
    const busy = failed('busy', 'A sync is running; it reads your playlists itself.');
    fakeWindow(busy);
    await readPlaylists();
    expect(said()).toEqual([['problem', busy.said.title_text]]);
  });
  it('says a failed read that stored no problem', async () => {
    fakeWindow(started);
    const read = readPlaylists();
    await end('failed', 'Your playlists were read, but the read could not be saved just now.');
    await read;
    expect(said()).toEqual([['problem', "That didn't work."]]);
  });
  it('leaves a stored problem to the read status', async () => {
    fakeWindow(started, 'offline');
    const read = readPlaylists();
    await end('offline', 'Spotify did not answer.');
    await read;
    expect(said()).toEqual([]);
  });
  it('says nothing of a stopped read', async () => {
    fakeWindow(started);
    const read = readPlaylists();
    await end('stopped', 'Stopped.');
    await read;
    expect(said()).toEqual([]);
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { _resetBridge } from '../bridge/client';
import { dispatch } from '../bridge/events';
import type { ImportStatus, JobSnap, WatchedFolderRow } from '../bridge/types';
import { _resetJobs } from '../stores/jobs';
import { answerConfirm, confirmRequest } from './confirm';
import { WatchedFoldersFlow, followsForeign } from './watchedFoldersFlow.svelte';

const row = (over: Partial<WatchedFolderRow> = {}): WatchedFolderRow => ({ id: 2, path: '/Volumes/Example Drive/Music',
  name: 'Music', kind: 'import', state: 'online', files: 1240, waiting: 0, unreadable: 0, crates: [], too_many: false, too_many_text: null,
  state_text: '', tone: null, files_text: '', label_text: '', remove_text: 'Remove Music', path_text: '', crate_switches: false, ...over });
const LIB = row({ id: 1, kind: 'library', name: 'Library', path: '/Users/you/Music/Discjockey/Library', files: 412 });
const list = (...folders: WatchedFolderRow[]) => ({ ok: true, folders, unreadable: [], waiting: 0, stopped: false, watching: true,
  unreadable_text: null, row: { id: 'folders', tone: 'good', line_text: '', card_tone: 'default' } });
const IDLE: ImportStatus = { state: 'idle', job_id: null, stopping: false, phase: null, state_text: null, share: null, waiting: 0, can_continue: false, tone: 'default', mark_tone: 'warn' };

let calls: [string, unknown[]][] = [];
/** how often each read was asked */
let reads = { folders: 0, status: 0 };
let folders: ReturnType<typeof list> | { ok: false; kind: string; message: string } = list(LIB);
let status: (ImportStatus & { ok: true }) | { ok: false; kind: string; message: string } = { ok: true, ...IDLE };
function fakeWindow(over: Record<string, (...a: any[]) => any> = {}) {
  const rec = (name: string, answer: unknown) => async (...a: unknown[]) => { calls.push([name, a]); return answer; };
  const w = new EventTarget() as any;
  w.pywebview = { api: {
    watched_folders: async () => { reads.folders++; return folders; },
    import_status: async () => { reads.status++; return status; },
    pick_folder: rec('pick_folder', { ok: true, path: '/Volumes/Example Drive/Music' }),
    check_import_folder: async (path: string) => ({ ok: true, path, exists: true, usable: true, problem: null, kind: 'import',
      message: null, merges: [], merge_hints: [] }),
    add_watched_folder: rec('add_watched_folder', { ok: true, job_id: 'job:00000005' }),
    removal_preview: rec('removal_preview', { ok: true, name: 'Music', files: 1240, redownload: 4,
      confirm: { title: 'Remove Music?', confirm_label: 'Remove folder', tone: 'danger',
        body: "Discjockey forgets its 1,240 files. The files stay where they are." } }),
    remove_watched_folder: rec('remove_watched_folder', { ok: true, job_id: 'job:00000006' }),
    start_import: rec('start_import', { ok: true, job_id: 'job:00000007' }),
    stop: rec('stop', { ok: true, stopped: true }),
    ...over,
  } };
  (globalThis as any).window = w;
}
const flush = () => new Promise((r) => setTimeout(r, 0));
const names = () => calls.map(([n]) => n);
/** answers the next confirm() with `ok` and hands back what it asked */
function answerNext(ok: boolean): Promise<{ title: string; body?: string; confirm_label?: string; tone?: string }> {
  return new Promise((resolve) => {
    const stop = confirmRequest.subscribe((p) => {
      if (!p) return;
      queueMicrotask(() => { stop(); resolve({ title: p.title, body: p.body, confirm_label: p.confirm_label, tone: p.tone }); answerConfirm(ok); });
    });
  });
}

beforeEach(() => { _resetBridge(); _resetJobs(); calls = []; reads = { folders: 0, status: 0 }; folders = list(LIB);
  status = { ok: true, ...IDLE };
  vi.spyOn(console, 'warn').mockImplementation(() => {}); });
afterEach(() => { vi.restoreAllMocks(); answerConfirm(false); delete (globalThis as any).window; });

const FOREIGN: ImportStatus = { ...IDLE, state: 'running', job_id: 'job:00000042', phase: 'tags', share: 0.2,
  state_text: 'Reading tags · 340 of 1,500' };
const ownJob = (id: string, over: Partial<JobSnap> = {}): JobSnap => ({ id, kind: 'import', track_id: null, started: '', running: true,
  stopping: false, last: {}, results: [], finished: null, actions: [], ...over });

describe('followsForeign', () => {
  it("is true only for a running import whose job is not this window's own", () => {
    expect(followsForeign(null, null)).toBe(false);
    expect(followsForeign(IDLE, null)).toBe(false);
    expect(followsForeign({ ...IDLE, state: 'stopped', can_continue: true }, null)).toBe(false);
    expect(followsForeign(FOREIGN, null)).toBe(true);
    expect(followsForeign(FOREIGN, ownJob('job:00000007'))).toBe(true);
    expect(followsForeign(FOREIGN, ownJob('job:00000042'))).toBe(false);   // the window's own events follow it
    expect(followsForeign({ ...FOREIGN, job_id: null }, null)).toBe(false);
  });
});

describe('WatchedFoldersFlow', () => {
  it("shows an add's refusal in the engine's words, unchanged, and adds nothing", async () => {
    const words = 'This is inside your music folder, which Discjockey watches already.';
    fakeWindow({ check_import_folder: async () => ({ ok: true, path: '/Users/you/Music/Discjockey/Library/x', exists: true,
      usable: false, problem: 'music', kind: null, message: words, merges: [], merge_hints: [] }) });
    const f = new WatchedFoldersFlow();
    await f.add();
    expect(f.note).toEqual({ tone: 'problem', lines: [words] });
    expect(names()).not.toContain('add_watched_folder');
    expect(f.adding).toBe(false);
    // a refusal of the call itself (another change runs) says its own words too
    fakeWindow({ check_import_folder: async () => ({ ok: false, kind: 'busy', message: 'Wait until the current change is finished.' }) });
    await f.add();
    expect(f.note).toEqual({ tone: 'problem', lines: ['Wait until the current change is finished.'] });
  });

  it('adds a usable folder and says what it took over with the engine merge lines (W5)', async () => {
    const hints = ['Crates is inside it and becomes part of it.', 'Old is inside it and becomes part of it.'];
    fakeWindow({ check_import_folder: async (path: string) => ({ ok: true, path, exists: true, usable: true, problem: null,
      kind: 'import', message: null, merges: ['/Volumes/Example Drive/Music/Crates'], merge_hints: hints }) });
    const f = new WatchedFoldersFlow();
    await f.add();
    expect(calls.find(([n]) => n === 'add_watched_folder')?.[1]).toEqual(['/Volumes/Example Drive/Music']);
    expect(f.note).toEqual({ tone: 'info', lines: hints });
    // the next dialog starts where the last one was
    await f.add();
    expect(calls.filter(([n]) => n === 'pick_folder').at(-1)?.[1]).toEqual(['/Volumes/Example Drive/Music']);
  });

  it('a cancelled dialog changes nothing', async () => {
    fakeWindow({ pick_folder: async () => ({ ok: true, path: null }) });
    const f = new WatchedFoldersFlow();
    await f.add();
    expect(f.note).toBeNull();
    expect(names()).not.toContain('add_watched_folder');
  });

  it("Remove asks the question removal_preview sent (W4), then removes and reads again; Cancel removes nothing", async () => {
    fakeWindow();
    folders = list(LIB, row());
    const f = new WatchedFoldersFlow();
    await f.load();
    const asked = answerNext(true);
    const p = f.remove(f.data!.folders[1]);
    // the dialog's danger style is the engine's tone, passed through
    expect(await asked).toEqual({ title: 'Remove Music?', confirm_label: 'Remove folder', tone: 'danger',
      body: 'Discjockey forgets its 1,240 files. The files stay where they are.' });
    await flush();
    dispatch({ type: 'JobFinished', job_id: 'job:00000006', kind: 'remove_watched_folder', ok: true, problem: null, message: '', result: null } as any);
    await p;
    expect(calls.find(([n]) => n === 'removal_preview')?.[1]).toEqual([2]);
    expect(calls.find(([n]) => n === 'remove_watched_folder')?.[1]).toEqual([2]);
    expect(f.removing).toBeNull();

    calls = [];
    const no = answerNext(false);
    await f.remove(f.data!.folders[1]);
    await no;
    expect(names()).toEqual(['removal_preview']);
    // the Library is never removed
    await f.remove(f.data!.folders[0]);
    expect(names()).toEqual(['removal_preview']);
  });

  it('Stop and Continue import call the bridge; a refusal shows its words', async () => {
    fakeWindow();
    const f = new WatchedFoldersFlow();
    await f.stop();
    expect(names()).toEqual(['stop']);
    const p = f.continueImport();
    expect(f.starting).toBe(true);
    await p;
    expect(names()).toEqual(['stop', 'start_import']);
    expect(f.starting).toBe(false);
    expect(f.note).toBeNull();
    fakeWindow({ start_import: async () => ({ ok: false, kind: 'busy', message: 'Wait until the current change is finished.' }) });
    await f.continueImport();
    expect(f.note).toEqual({ tone: 'problem', lines: ['Wait until the current change is finished.'] });
  });

  it("a failed Stop's line goes once a Stop works", async () => {
    fakeWindow({ stop: async () => ({ ok: false, kind: 'crashed', message: 'Something went wrong. Try again.' }) });
    const f = new WatchedFoldersFlow();
    await f.stop();
    expect(f.note).not.toBeNull();
    fakeWindow();
    await f.stop();
    expect(f.note).toBeNull();
  });

  it("Stop ends the import the status names, another process's too, then reads the card again", async () => {
    fakeWindow();
    status = { ok: true, ...FOREIGN };
    const f = new WatchedFoldersFlow();
    await f.load();
    expect(reads.status).toBe(1);
    status = { ok: true, ...FOREIGN, stopping: true };
    await f.stop();
    expect(calls.find(([n]) => n === 'stop')?.[1]).toEqual(['job:00000042']);
    expect(reads.status).toBe(2);
    expect(f.status?.stopping).toBe(true);
    // an import that had ended already: the engine says nothing is stopped, and the card shows what the read says now
    fakeWindow({ stop: async () => ({ ok: true, stopped: false }) });
    status = { ok: true, ...IDLE, state: 'done', state_text: 'Imported 1,240 files.' };
    await f.stop();
    expect(reads.status).toBe(3);
    expect(f.status?.state).toBe('done');
    expect(f.note).toBeNull();
    // a refusal shows its words and reads nothing again
    fakeWindow({ stop: async () => ({ ok: false, kind: 'crashed', message: 'Something went wrong. Try again.' }) });
    await f.stop();
    expect(f.note).toEqual({ tone: 'problem', lines: ['Something went wrong. Try again.'] });
    expect(reads.status).toBe(3);
  });

  it("follows another process's import: read once a second while the card says one runs, not before and not after", async () => {
    vi.useFakeTimers();
    try {
      fakeWindow();
      status = { ok: true, ...IDLE };
      const f = new WatchedFoldersFlow();
      const off = f.mount();
      await vi.advanceTimersByTimeAsync(0);
      expect(reads.status).toBe(1);
      await vi.advanceTimersByTimeAsync(3000);
      expect(reads.status).toBe(1);                       // idle: nothing to follow
      // a Terminal import starts: the hub learns of its holder (ConsoleBusy) and the card is read at once
      status = { ok: true, ...FOREIGN };
      dispatch({ type: 'ConsoleBusy', running: true, job: 'job:00000042', kind: 'import', line: null, text: 'Import running in the Terminal',
        where: 'In the Terminal' } as any);
      await vi.advanceTimersByTimeAsync(0);
      expect(reads.status).toBe(2);
      expect(f.status?.job_id).toBe('job:00000042');
      await vi.advanceTimersByTimeAsync(3000);            // the phase counts on: read every second
      expect(reads.status).toBe(5);
      status = { ok: true, ...IDLE, state: 'done', state_text: 'Imported 1,240 files.' };
      await vi.advanceTimersByTimeAsync(1000);
      expect(f.status?.state).toBe('done');
      const after = reads.status;
      await vi.advanceTimersByTimeAsync(3000);
      expect(reads.status).toBe(after);                   // ended: no more reads
      off();
    } finally { vi.useRealTimers(); }
  });

  it("does not poll an import this window runs itself: its own events follow it", async () => {
    vi.useFakeTimers();
    try {
      fakeWindow();
      status = { ok: true, ...FOREIGN, job_id: 'job:00000007' };
      const f = new WatchedFoldersFlow();
      const off = f.mount();
      await vi.advanceTimersByTimeAsync(0);
      dispatch({ type: 'JobStarted', job_id: 'job:00000007', kind: 'import' } as any);   // the window's own job, in the hub
      await vi.advanceTimersByTimeAsync(0);
      const before = reads.status;
      await vi.advanceTimersByTimeAsync(3000);
      expect(reads.status).toBe(before);
      off();
    } finally { vi.useRealTimers(); }
  });

  it('a failed read after a good one keeps the rows and shows the error until the next good read', async () => {
    fakeWindow();
    folders = list(LIB, row());
    const f = new WatchedFoldersFlow();
    await f.load();
    expect(f.error).toBeNull();
    folders = { ok: false, kind: 'crashed', message: 'Something went wrong. Try again.' };
    await f.load();
    expect(f.error).toMatchObject({ kind: 'crashed', said: { title_text: 'Something went wrong' } });
    expect(f.data?.folders).toHaveLength(2);
    folders = list(LIB, row());
    await f.load();
    expect(f.error).toBeNull();
  });
  it('takes an answer while a later read is still out, and never an older one over a newer one', async () => {
    // a crate switch waits for its own read back, so a later read that is still out must not drop it
    const answers: ((r: unknown) => void)[] = [];
    fakeWindow({ watched_folders: () => new Promise((r) => answers.push(r)) });
    const f = new WatchedFoldersFlow();
    const first = f.load();
    const second = f.load();
    await flush();
    answers[0](list(LIB));
    await first;
    expect(f.data?.folders).toHaveLength(1);
    const third = f.load();
    await flush();
    answers[2](list(LIB, row(), row({ id: 3 })));
    await third;
    answers[1](list(LIB, row()));
    await second;
    expect(f.data?.folders).toHaveLength(3);
  });

  it('a read still out when the page leaves lands nothing', async () => {
    const answers: ((r: unknown) => void)[] = [];
    fakeWindow({ watched_folders: () => new Promise((r) => answers.push(r)) });
    const f = new WatchedFoldersFlow();
    const off = f.mount();
    await flush();
    off();
    for (const answer of answers) answer(list(LIB));
    await flush();
    expect(f.data).toBeNull();
  });

  it('reads the import status with the folders and keeps what the engine says', async () => {
    fakeWindow();
    status = { ok: true, ...IDLE, state: 'stopped', waiting: 12, can_continue: true,
      state_text: 'Import stopped with 12 files to go. It carries on where it stopped.' };
    const f = new WatchedFoldersFlow();
    await f.load();
    expect(f.status).toMatchObject({ state: 'stopped', can_continue: true });
    expect(reads).toEqual({ folders: 1, status: 1 });
    // a failed status read is the page's error too, the folders it has stay
    status = { ok: false, kind: 'crashed', message: 'Something went wrong. Try again.' };
    await f.load();
    expect(f.error).toMatchObject({ kind: 'crashed', said: { title_text: 'Something went wrong' } });
    expect(f.data?.folders).toHaveLength(1);
    // ... but the card is gone: an old "Reading tags · 340 of 1,500" with Stop beside the error would be a guess
    expect(f.status).toBeNull();
    status = { ok: true, ...IDLE, state: 'done', state_text: 'Imported 1,240 files.' };
    await f.load();
    expect(f.error).toBeNull();
    expect(f.status?.state).toBe('done');
  });

  it('reads both again as an import starts and at each phase change, and only once a second within a phase', async () => {
    vi.useFakeTimers();
    try {
      fakeWindow();
      const f = new WatchedFoldersFlow();
      const off = f.mount();
      await vi.advanceTimersByTimeAsync(0);
      expect(reads).toEqual({ folders: 1, status: 1 });   // filesVersion's first call is the first read
      dispatch({ type: 'JobStarted', job_id: 'job:00000007', kind: 'import' } as any);
      await vi.advanceTimersByTimeAsync(0);
      expect(reads).toEqual({ folders: 2, status: 2 });
      const tags = (done: number) => dispatch({ type: 'ImportProgress', phase: 'tags', done, total: 1500, unreadable: 0,
        text: `Reading tags · ${done} of 1,500`, share: done / 1500 } as any);
      tags(10);                                           // a new phase: at once
      await vi.advanceTimersByTimeAsync(0);
      expect(reads).toEqual({ folders: 3, status: 3 });
      tags(20); tags(30);                                 // the same phase: one read when the second is over
      await vi.advanceTimersByTimeAsync(500);
      expect(reads.status).toBe(3);
      await vi.advanceTimersByTimeAsync(600);
      expect(reads).toEqual({ folders: 4, status: 4 });
      off();
    } finally { vi.useRealTimers(); }
  });
});

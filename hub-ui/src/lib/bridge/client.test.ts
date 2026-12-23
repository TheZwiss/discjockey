import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { api, onNoLibrary, runJob, _resetBridge } from './client';
import { dispatch } from './events';
import { failed, problemWords } from './fake/problemWords';
import { CRASHED_MESSAGE, WINDOW_CRASH } from '../copy';
import { toasts } from '../stores/toasts';
import { _resetJobs } from '../stores/jobs';

function fakeWindow(methods: Record<string, (...a: any[]) => any>) {
  const w = new EventTarget() as any;
  w.pywebview = { api: methods };
  (globalThis as any).window = w;
}
const finished = (job_id: string, extra: object = {}) => ({ type: 'JobFinished', job_id, kind: 'hide', ok: true,
  problem: null, message: '', result: { track_id: 't2', result: {}, recovered: [] }, ...extra }) as any;

beforeEach(() => { _resetBridge(); _resetJobs(); toasts.clear(); vi.spyOn(console, 'warn').mockImplementation(() => {}); });
afterEach(() => { vi.restoreAllMocks(); delete (globalThis as any).window; });

describe('calls', () => {
  it('passes ok:false through unchanged', async () => {
    const fail = failed('offline', 'No connection.');
    fakeWindow({ dashboard: async () => fail });
    expect(await api.dashboard()).toEqual(fail);
  });
  it('gives a failure without words (a bad_args: the window\'s own mistake) the crash words', async () => {
    fakeWindow({ dashboard: async () => ({ ok: false, kind: 'refused', message: 'bad_args' }) });
    expect(await api.dashboard()).toEqual({ ok: false, kind: 'refused', message: 'bad_args', said: WINDOW_CRASH });
  });
  it('words its own crash as the engine words one', () => {
    expect(WINDOW_CRASH).toEqual(problemWords('crashed', CRASHED_MESSAGE, null));
  });
  it('passes positional arguments in order', async () => {
    const seen: unknown[] = [];
    fakeWindow({ library: async (...a: unknown[]) => { seen.push(...a); return { ok: true }; } });
    await api.library('playlist', 'Hard_Bounce', 'gim', 'weak', '-added');
    expect(seen).toEqual(['playlist', 'Hard_Bounce', 'gim', 'weak', '-added']);
  });
  it('turns a rejected promise into crashed, without the original text', async () => {
    fakeWindow({ dashboard: async () => { throw new Error('Traceback: KeyError'); } });
    const r = await api.dashboard();
    expect(r).toEqual({ ok: false, kind: 'crashed', message: 'Something went wrong. Try again.', said: WINDOW_CRASH });
  });
  it('waits for pywebviewready', async () => {
    const w = new EventTarget() as any;
    (globalThis as any).window = w;
    const p = api.sidebar();
    w.pywebview = { api: { sidebar: async () => ({ ok: true, todo: 3 }) } };
    w.dispatchEvent(new Event('pywebviewready'));
    expect(await p).toMatchObject({ ok: true, todo: 3 });
  });
});

describe('runJob', () => {
  it('resolves when JobFinished arrives after the job id', async () => {
    fakeWindow({ hide: async () => ({ ok: true, job_id: 'job:00000007' }) });
    const p = runJob(api.hide(['t2'], true));
    await new Promise((r) => setTimeout(r, 0));
    dispatch(finished('job:00000007'));
    const out = await p;
    expect(out).toMatchObject({ ok: true, job_id: 'job:00000007' });
    expect(get(toasts).map((t) => t.title)).toEqual(['Hidden from the to-do list.']);
  });
  it('resolves when JobFinished arrived before the bridge call returned', async () => {
    fakeWindow({ hide: async () => { dispatch(finished('job:00000008')); return { ok: true, job_id: 'job:00000008' }; } });
    expect(await runJob(api.hide(['t2'], true))).toMatchObject({ ok: true, job_id: 'job:00000008' });
  });
  it('hands the engine\'s own line of a job that ends well to the caller, which may toast it', async () => {
    fakeWindow({ keep_file: async () => ({ ok: true, job_id: 'job:0000000c' }) });
    const p = runJob(api.keep_file('dup:1-2-3', 2, ['/a', '/b', '/c']), { success: false });
    await new Promise((r) => setTimeout(r, 0));
    dispatch(finished('job:0000000c', { kind: 'supersede', message: 'Moved 2 files to Superseded/.' }));
    expect(await p).toMatchObject({ ok: true, message: 'Moved 2 files to Superseded/.' });
    expect(get(toasts)).toEqual([]);  // `success: false`: the flow shows the line itself
  });
  it('resolves an immediate refusal at once with job_id null', async () => {
    const busy = failed('busy', 'Wait.');
    fakeWindow({ hide: async () => busy });
    const out = await runJob(api.hide(['t2'], true));
    expect(out).toEqual({ ok: false, job_id: null, kind: 'busy', message: 'Wait.', said: busy.said });
    expect(get(toasts)[0]).toMatchObject({ tone: 'problem', title: busy.said.title_text, body: 'Wait.' });
  });
  it('a toast carries the engine\'s detail and way on, as the card does', async () => {
    const no = failed('not_set_up', 'Connect Qobuz first.', 'qobuz');
    fakeWindow({ hide: async () => no });
    await runJob(api.hide(['t2'], true));
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: "Qobuz isn't connected.",
      action: { label: 'Connect Qobuz →', href: '#/settings/qobuz' } }]);
    expect(get(toasts)[0].body).toBeUndefined();   // the headline already says the whole message
  });
  it('quiet suppresses the problem toast', async () => {
    fakeWindow({ hide: async () => ({ ok: true, job_id: 'job:00000009' }) });
    const p = runJob(api.hide(['t2'], true), { quiet: true });
    const said = problemWords('changed', 'It changed.', null);
    dispatch(finished('job:00000009', { ok: false, problem: 'changed', message: 'It changed.', result: null, said }));
    expect(await p).toEqual({ ok: false, job_id: 'job:00000009', kind: 'changed', message: 'It changed.', said, result: null });
    expect(get(toasts)).toEqual([]);
  });
  it('gives a failed job logged without words the crash words', async () => {
    fakeWindow({ hide: async () => ({ ok: true, job_id: 'job:0000000d' }) });
    const p = runJob(api.hide(['t2'], true));
    await new Promise((r) => setTimeout(r, 0));
    dispatch(finished('job:0000000d', { ok: false, problem: 'failed', message: 'No.', result: null }));
    expect(await p).toMatchObject({ ok: false, said: WINDOW_CRASH });
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: WINDOW_CRASH.title_text,
      body: WINDOW_CRASH.detail_text }]);
  });
  it('a job that ends with a problem still hands over its result (a stopped move batch)', async () => {
    fakeWindow({ tidy_up: async () => ({ ok: true, job_id: 'job:0000000b' }) });
    const p = runJob(api.tidy_up([[1, 'Library/A/x.aiff']]), { quiet: true });
    const result = { batch_id: 3, title: 'Tidy-up', moved: 1, headline: 'Moved 1 file.', skipped: [], stopped: true };
    dispatch(finished('job:0000000b', { ok: false, problem: 'stopped', message: 'Stopped.', result }));
    expect(await p).toMatchObject({ ok: false, kind: 'stopped', result });
  });
  it('success:false suppresses the success toast; recovered lines become an info toast', async () => {
    fakeWindow({ hide: async () => ({ ok: true, job_id: 'job:0000000a' }) });
    const p = runJob(api.hide(['t2'], true), { success: false });
    dispatch(finished('job:0000000a', { result: { track_id: 't2', result: {}, recovered: [['Moved a file back', true]] } }));
    await p;
    expect(get(toasts).map((t) => [t.tone, t.body])).toEqual([['info', 'Moved a file back']]);
  });
});

describe('no_library', () => {
  it('tells the handlers on any call that answers it, and on no other failure', async () => {
    fakeWindow({
      todo: async () => ({ ok: false, kind: 'no_library', message: 'Gone.' }),
      dashboard: async () => ({ ok: false, kind: 'offline', message: 'No connection.' }),
    });
    const seen = vi.fn();
    const off = onNoLibrary(seen);
    await api.dashboard();
    expect(seen).not.toHaveBeenCalled();
    expect(await api.todo('all', false)).toMatchObject({ ok: false, kind: 'no_library' });
    expect(seen).toHaveBeenCalledTimes(1);
    off();
    await api.todo('all', false);
    expect(seen).toHaveBeenCalledTimes(1);
  });
});

// The fake's two logs, `__fakeCalls` (with answers) and `__fakeEvents`: the pool of the rendered-strings check.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { HubEvent } from '../events';
import { installFake } from './index';

// createFakeBridge as it is, unless a test sets `around`: a scenario whose build emits, a method that rejects
const around = vi.hoisted(() => ({ build: null as null | ((opts: { emit(e: unknown): void; holdImport?: number | null }) => void), fake: null as null | ((f: Record<string, unknown>) => void) }));
vi.mock('./bridge', async (original) => {
  const real = await original<typeof import('./bridge')>();
  return {
    ...real,
    createFakeBridge: (...args: Parameters<typeof real.createFakeBridge>) => {
      around.build?.(args[1] as { emit(e: unknown): void; holdImport?: number | null });
      const fake = real.createFakeBridge(...args);
      around.fake?.(fake as unknown as Record<string, unknown>);
      return fake;
    },
  };
});

type Api = Record<string, (...a: unknown[]) => Promise<unknown>>;
let onEvent: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.useFakeTimers();   // a job the fake starts (setup_save_client_id) ends on a timer
  onEvent = vi.fn();
  const win = Object.assign(new EventTarget(), { dj: { onEvent } });
  vi.stubGlobal('window', win);
  vi.stubGlobal('location', { search: '' });
});
afterEach(() => {
  around.build = null;
  around.fake = null;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const SECRET = 'abcdef0123456789abcdef0123456789';
const api = () => (window.pywebview as unknown as { api: Api }).api;

describe('the fake call log', () => {
  it('records the answer of a call, equal to what the page got', async () => {
    installFake('normal');
    const got = await api().dashboard();
    const entry = window.__fakeCalls!.find((c) => c.method === 'dashboard')!;
    expect(entry.args).toEqual([]);
    expect(entry.answer).toEqual(got);
  });

  it('keeps the answer as given when the page changes its copy', async () => {
    installFake('normal');
    const got = (await api().dashboard()) as Record<string, unknown>;
    const before = JSON.stringify(window.__fakeCalls!.find((c) => c.method === 'dashboard')!.answer);
    for (const k of Object.keys(got)) got[k] = 'XX-by-the-page-XX';
    expect(JSON.stringify(window.__fakeCalls!.find((c) => c.method === 'dashboard')!.answer)).toBe(before);
    expect(before).not.toContain('XX-by-the-page-XX');
  });

  it('hides the arguments and the answer of a credentials call', async () => {
    installFake('normal');
    await api().setup_save_client_id(SECRET);
    const entry = window.__fakeCalls!.find((c) => c.method === 'setup_save_client_id')!;
    expect(entry.args).toBe('[hidden]');
    expect(entry.answer).toBe('[hidden]');
    expect(JSON.stringify(window.__fakeCalls)).not.toContain(SECRET);
  });
});

describe('the fake call log of a rejected call', () => {
  it('keeps the entry with no answer, and the page gets the rejection', async () => {
    around.fake = (f) => { f.dashboard = async () => { throw new Error('boom'); }; };
    installFake('normal');
    await expect(api().dashboard()).rejects.toThrow('boom');
    const entry = window.__fakeCalls!.find((c) => c.method === 'dashboard')!;
    expect(entry).toBeDefined();
    expect('answer' in entry).toBe(false);
  });
});

describe('the fake event log', () => {
  it('holds an emitted event, equal to what the page got and not the same object', () => {
    installFake('normal');
    window.__fake!.drive(true);
    const logged = window.__fakeEvents!;
    expect(logged.length).toBeGreaterThan(0);
    expect(onEvent).toHaveBeenCalledTimes(logged.length);
    const sent = onEvent.mock.calls[0][0] as HubEvent;
    expect(logged[0]).toEqual(sent);
    expect(logged[0]).not.toBe(sent);
    expect(logged[0].type).toBe('DrivesChanged');
  });

  it('holds an event emitted while the fake is built (the log exists before the build)', () => {
    const e = { type: 'ReadingPlaylist', index: 1, total: 1, folder: 'built' };
    around.build = (opts) => opts.emit(e);
    installFake('normal');
    expect(window.__fakeEvents![0]).toEqual(e);
    expect(onEvent).toHaveBeenCalledWith(e);
  });

  it('reads ?holdImport as a whole positive number of files, else none', () => {
    const held = (search: string) => {
      let got: number | null | undefined;
      vi.stubGlobal('location', { search });
      around.build = (opts) => { got = opts.holdImport; };
      installFake('normal');
      return got;
    };
    expect(held('?holdImport=24')).toBe(24);
    for (const bad of ['', '?holdImport=', '?holdImport=0', '?holdImport=-3', '?holdImport=1.5', '?holdImport=abc']) expect(held(bad), bad).toBeNull();
  });

  // <html data-fake-replay>: what the screenshots wait for (shot-lib `settle`), so a frozen picture is the one at its freeze line
  describe('the freeze marker on <html>', () => {
    let dataset: Record<string, string>;
    beforeEach(() => { dataset = {}; vi.stubGlobal('document', { documentElement: { dataset } }); });

    it('is "heading" while the syncing scenario runs up to its freeze line, "frozen" once it is out', () => {
      vi.stubGlobal('location', { search: '?freeze=62' });
      installFake('syncing');
      expect(dataset.fakeReplay).toBe('heading');
      vi.advanceTimersByTime(60_000);
      expect(dataset.fakeReplay).toBe('frozen');
    });

    it('is "frozen" at once for a scenario that starts at its freeze line, "live" without one', () => {
      vi.stubGlobal('location', { search: '?freeze=downloading' });
      installFake('syncing');
      expect(dataset.fakeReplay).toBe('frozen');
      delete dataset.fakeReplay;
      vi.stubGlobal('location', { search: '' });
      installFake('syncing');
      expect(dataset.fakeReplay).toBe('live');
      vi.advanceTimersByTime(10 * 60_000);
      expect(dataset.fakeReplay).toBeUndefined();   // it has ended: the picture stands
    });

    it('consoleBusy(true, "sync", "reading") stands the Terminal sync still at its reading moment; without a mode it runs', () => {
      installFake('normal');
      window.__fake!.consoleBusy(true, 'sync', 'reading');
      expect(dataset.fakeReplay).toBe('frozen');
      vi.advanceTimersByTime(60_000);
      expect(window.__fakeEvents!.filter((e) => e.type === 'ActionStarted')).toEqual([]);   // no track started: it stands before RunStarted
    });

    it('a Terminal sync without a mode runs on the fake clock and says so', () => {
      installFake('normal');
      window.__fake!.consoleBusy(true);
      expect(dataset.fakeReplay).toBe('live');
    });
  });
});

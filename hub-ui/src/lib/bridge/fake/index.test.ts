// The fake's two logs, `__fakeCalls` (with answers) and `__fakeEvents`: the pool of the rendered-strings check.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { HubEvent } from '../events';
import { installFake } from './index';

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
});

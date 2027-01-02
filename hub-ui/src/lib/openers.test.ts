// Opening Finder, a report or a web page: a refusal (the file was moved, the drive pulled, the report never written)
// is said, and no call drops that answer.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { api } from './bridge/client';
import { failed } from './bridge/fake/problemWords';
import { openExternal, openReport, revealInFinder, showInFinder } from './openers';
import { toasts } from './stores/toasts';

beforeEach(() => { toasts.clear(); });
afterEach(() => { vi.restoreAllMocks(); });

const refused = failed('refused', 'That file is not there.');
const said = [{ tone: 'problem', title: refused.said.title_text, body: refused.said.detail_text }];

describe('showInFinder', () => {
  it("a refusal is one problem toast with the engine's words", async () => {
    const asked = vi.spyOn(api, 'show_in_finder').mockResolvedValueOnce(refused);
    await showInFinder('t1');
    expect(asked).toHaveBeenCalledWith('t1', 'current');
    expect(get(toasts)).toMatchObject(said);
    expect(get(toasts)).toHaveLength(1);
  });
  it('an opened file says nothing', async () => {
    vi.spyOn(api, 'show_in_finder').mockResolvedValueOnce({ ok: true } as never);
    await showInFinder('t1');
    expect(get(toasts)).toEqual([]);
  });
});

describe('revealInFinder', () => {
  it("a refusal is one problem toast with the engine's words", async () => {
    const asked = vi.spyOn(api, 'reveal').mockResolvedValueOnce(refused);
    await revealInFinder('Library/House');
    expect(asked).toHaveBeenCalledWith('Library/House');
    expect(get(toasts)).toMatchObject(said);
  });
});

describe.each([
  ['openReport', 'open_report', openReport, 'not-lossless'],
  ['openExternal', 'open_external', openExternal, 'https://example.com/'],
] as const)('%s', (_name, method, open, arg) => {
  it("a refusal is one problem toast with the engine's words", async () => {
    const asked = vi.spyOn(api, method).mockResolvedValueOnce(refused);
    await open(arg);
    expect(asked).toHaveBeenCalledWith(arg);
    expect(get(toasts)).toMatchObject(said);
    expect(get(toasts)).toHaveLength(1);
  });
  it('an opened one says nothing', async () => {
    vi.spyOn(api, method).mockResolvedValueOnce({ ok: true } as never);
    await open(arg);
    expect(get(toasts)).toEqual([]);
  });
});

it('no call drops what an opener answered', () => {
  const sources = import.meta.glob(['../**/*.{svelte,ts}', '!../**/*.test.ts', '!./openers.ts', '!./bridge/**'],
    { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
  expect(Object.keys(sources).length).toBeGreaterThan(100);
  // These say a refusal beside the control that was pressed, so they read the answer themselves
  const own = ['./components/accountFlow.svelte.ts', '../pages/settings/RowPanel.svelte'];
  const opener = /\bapi\.(show_in_finder|reveal|open_report|open_external|open_licenses|open_privacy_settings)\b/g;
  const wrong = Object.entries(sources).flatMap(([file, text]) => [...text.matchAll(opener)]
    .filter((m) => !(own.includes(file) && /const r = await $/.test(text.slice(0, m.index))))
    .map((m) => `${file}: ${m[0]}`));
  expect(wrong).toEqual([]);
  expect(own.filter((file) => !(file in sources))).toEqual([]);
});

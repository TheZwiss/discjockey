// Opening Finder: a refusal (the file was moved, the drive pulled) is said, and every press that opens Finder goes
// through lib/finder.ts, so none can drop that answer again.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { api } from './bridge/client';
import { failed } from './bridge/fake/problemWords';
import { revealInFinder, showInFinder } from './finder';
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

it('no component opens Finder by itself', () => {
  const sources = import.meta.glob('../**/*.svelte', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
  expect(Object.keys(sources).length).toBeGreaterThan(50);
  // Settings' two rows say a refusal in their own line, beside the row that was pressed
  const own = ['../pages/settings/RowPanel.svelte'];
  const direct = Object.entries(sources).filter(([file, text]) => /\bapi\.(reveal|show_in_finder)\(/.test(text) && !own.includes(file));
  expect(direct.map(([file]) => file)).toEqual([]);
});

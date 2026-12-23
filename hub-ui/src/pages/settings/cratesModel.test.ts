import { describe, expect, it, vi } from 'vitest';
import { CRASHED } from '$lib/bridge/client';
import type { Crate, Fail, Res, WatchedFolderRow } from '$lib/bridge/types';
import { crateChanges, crateItems, crateSaves, pickedFolder } from './cratesModel';

const W = '/Users/you/Music/Rekordbox Library';
const crate = (rel: string, over: Partial<Crate> = {}): Crate => ({ path: `${W}/${rel}`, label: rel.split('/').join(' › '),
  name: rel.split('/').pop()!, tip: ['Rekordbox Library', ...rel.split('/')].join(' › '), files: 4, hidden: false,
  has_crates: false, search_words: rel.split('/').slice(0, -1).join(' '), ...over });
const folder = (over: Partial<WatchedFolderRow> = {}): WatchedFolderRow => ({ id: 2, path: W, name: 'Rekordbox Library',
  kind: 'import', state: 'online', files: 30, waiting: 0, unreadable: 0,
  crates: [crate('Bounce'), crate('Edits', { hidden: true }), crate('Hardtechno/2019')], too_many: false, too_many_text: null,
  state_text: '', tone: null, files_text: '', label_text: '', remove_text: null, path_text: '', crate_switches: true, ...over });
const lib = folder({ id: 1, kind: 'library', name: 'Library', path: '/Users/you/Music/Discjockey/Library', crates: [],
  crate_switches: false });
const albums = folder({ id: 3, path: '/Volumes/Example Drive/Albums', name: 'Albums', too_many: true,
  crates: [crate('Aphex/Night Tapes', { label: 'Night Tapes', hidden: true })] });

describe('the picked folder', () => {
  it("is the route's, by the engine's spelling of the path", () => {
    expect(pickedFolder([lib, folder(), albums], '/Volumes/Example Drive/Albums')?.id).toBe(3);
  });
  it('else the first folder with switches; none when none has any', () => {
    const bare = folder({ id: 5, crates: [], crate_switches: false });
    expect(pickedFolder([lib, bare, albums], undefined)?.id).toBe(3);
    expect(pickedFolder([lib, bare, albums], bare.path)?.id).toBe(3);
    expect(pickedFolder([lib, folder(), albums], '/Users/you/Gone')?.id).toBe(2);
    expect(pickedFolder([lib], '/Users/you/Music/Discjockey/Library')).toBeNull();
    expect(pickedFolder(null, undefined)).toBeNull();
  });
});

describe('the switch rows', () => {
  it('say each crate as the sidebar does, on while in the sidebar', () => {
    expect(crateItems(folder())).toEqual([
      { key: `${W}/Bounce`, label: 'Bounce', count: 4, on: true, tip: 'Rekordbox Library › Bounce', find: '' },
      { key: `${W}/Edits`, label: 'Edits', count: 4, on: false, tip: 'Rekordbox Library › Edits', find: '' },
      { key: `${W}/Hardtechno/2019`, label: 'Hardtechno › 2019', count: 4, on: true,
        tip: 'Rekordbox Library › Hardtechno › 2019', find: 'Hardtechno' },
    ]);
  });
  it('show a save under way at once', () => {
    expect(crateItems(folder(), { [`${W}/Edits`]: true, [`${W}/Bounce`]: false }).map((i) => i.on)).toEqual([false, true, true]);
  });
  it('find an album by the folder it sits in', () => expect(crateItems(albums)[0].find).toBe('Aphex'));
});

describe('what a switch saves', () => {
  it('only the crates that change', () => {
    const keys = [`${W}/Bounce`, `${W}/Edits`, `${W}/Hardtechno/2019`];
    expect(crateChanges(folder(), keys, true)).toEqual([`${W}/Edits`]);
    expect(crateChanges(folder(), keys, false)).toEqual([`${W}/Bounce`, `${W}/Hardtechno/2019`]);
    expect(crateChanges(folder(), keys, false, { [`${W}/Bounce`]: false })).toEqual([`${W}/Hardtechno/2019`]);
  });
  it('ignores keys that are no crate of the folder', () => expect(crateChanges(folder(), ['/elsewhere'], true)).toEqual([]));
});

// the saves behind the switches: a fake store that answers when told, and the rows' pending state as the page sees it
describe('the saves', () => {
  type Call = { paths: string[]; shown: boolean; answer: (r: Res<unknown>) => void; throws: () => void };
  const REFUSED: Fail = { ok: false, kind: 'busy', message: 'Wait until the current change is finished.',
    said: { title_text: 'Discjockey is busy.', detail_text: null, action: null } };
  const rig = (f = folder()) => {
    const calls: Call[] = [];
    const log: string[] = [];
    let pending: Record<string, boolean> = {};
    const reload = vi.fn(async () => { log.push(`reload with ${JSON.stringify(pending)}`); });
    const failed = vi.fn();
    const save = crateSaves({
      folder: () => f,
      send: (paths, shown) => new Promise<Res<unknown>>((answer, reject) => calls.push({ paths, shown, answer,
        throws: () => reject(new Error('no answer')) })),
      reload, pending: (p) => { pending = p; }, failed,
    });
    const tick = () => new Promise((r) => setTimeout(r, 0));
    return { calls, log, save, reload, failed, tick, pending: () => pending };
  };
  const [BOUNCE, EDITS, HARD] = [`${W}/Bounce`, `${W}/Edits`, `${W}/Hardtechno/2019`];

  it('shows a click at once and sends the state asked for', async () => {
    const t = rig();
    const done = t.save([EDITS], true);
    expect(t.pending()).toEqual({ [EDITS]: true });
    await t.tick();
    expect(t.calls[0]).toMatchObject({ paths: [EDITS], shown: true });
    t.calls[0].answer({ ok: true });
    await done;
    expect(t.pending()).toEqual({});
    expect(t.reload).toHaveBeenCalledOnce();
    expect(t.failed).not.toHaveBeenCalled();
  });

  it('sends All in one call, only the crates that change', async () => {
    const t = rig();
    void t.save([BOUNCE, EDITS, HARD], false);
    await t.tick();
    expect(t.calls.map((c) => [c.paths, c.shown])).toEqual([[[BOUNCE, HARD], false]]);
  });

  it('sends a later click only after the earlier one is answered', async () => {
    const t = rig();
    const a = t.save([EDITS], true);
    const b = t.save([BOUNCE], false);
    await t.tick();
    expect(t.calls).toHaveLength(1);
    t.calls[0].answer({ ok: true });
    await a; await t.tick();
    expect(t.calls).toHaveLength(2);
    t.calls[1].answer({ ok: true });
    await b;
    expect(t.pending()).toEqual({});
  });

  it('an older failed answer never takes back a later click', async () => {
    const t = rig();
    const a = t.save([EDITS], true);        // Edits on
    void t.save([EDITS], false);            // and off again, before the first is answered
    expect(t.pending()).toEqual({ [EDITS]: false });
    await t.tick();
    t.calls[0].answer(REFUSED);
    await a; await t.tick();
    expect(t.pending()).toEqual({ [EDITS]: false });   // the later click still shows
    expect(t.failed).toHaveBeenCalledOnce();
  });

  it('rapid on, off, on of one crate: the last click wins and each is stored in order', async () => {
    const t = rig();
    const all = [t.save([EDITS], true), t.save([EDITS], false), t.save([EDITS], true)];
    expect(t.pending()).toEqual({ [EDITS]: true });
    for (let i = 0; i < 3; i++) {
      await t.tick();
      expect(t.calls).toHaveLength(i + 1);
      t.calls[i].answer({ ok: true });
      // while a later click is waiting, the crate keeps its latest value
      if (i < 2) { await t.tick(); expect(t.pending()).toEqual({ [EDITS]: true }); }
    }
    await Promise.all(all);
    expect(t.calls.map((c) => c.shown)).toEqual([true, false, true]);
    expect(t.pending()).toEqual({});
  });

  it('a stored save keeps its value until the folders are read again', async () => {
    const t = rig();
    const done = t.save([BOUNCE, HARD], false);
    await t.tick();
    t.calls[0].answer({ ok: true });
    await done;
    expect(t.log).toEqual([`reload with ${JSON.stringify({ [BOUNCE]: false, [HARD]: false })}`]);
    expect(t.pending()).toEqual({});
  });

  it('a refused All puts everything back, says why once and reads nothing again', async () => {
    const t = rig();
    const done = t.save([BOUNCE, HARD], false);
    await t.tick();
    t.calls[0].answer(REFUSED);
    await done;
    expect(t.pending()).toEqual({});
    expect(t.reload).not.toHaveBeenCalled();
    expect(t.failed).toHaveBeenCalledExactlyOnceWith(REFUSED);
  });

  it('a save that got no answer is put back like a refused one', async () => {
    const t = rig();
    const done = t.save([EDITS], true);
    await t.tick();
    t.calls[0].throws();
    await done;
    expect(t.pending()).toEqual({});
    expect(t.failed).toHaveBeenCalledExactlyOnceWith(CRASHED);
  });

  it('queues a second All · None while the first runs: stored in order, the last click shows', async () => {
    const t = rig();
    const keys = [BOUNCE, EDITS, HARD];
    const first = t.save(keys, true);      // All: only Edits changes
    const second = t.save(keys, false);    // None, straight after: all three change against what the rows show
    expect(t.pending()).toEqual({ [EDITS]: false, [BOUNCE]: false, [HARD]: false });
    await t.tick();
    expect(t.calls).toHaveLength(1);
    t.calls[0].answer({ ok: true });
    await first; await t.tick();
    expect(t.pending()).toEqual({ [EDITS]: false, [BOUNCE]: false, [HARD]: false });
    expect(t.calls).toHaveLength(2);
    t.calls[1].answer({ ok: true });
    await second;
    expect(t.pending()).toEqual({});
  });

  it('does nothing for a click that changes nothing', async () => {
    const t = rig();
    await t.save([BOUNCE], true);
    expect(t.calls).toHaveLength(0);
  });
});

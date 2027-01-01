// The fake lists a To-do group's rows in the engine's order (views._item_order).
import { describe, expect, it } from 'vitest';
import { createFakeBridge } from './bridge';
import { itemOrder } from './todoRows';
import type { FakeState } from './data';
import type { Todo } from '../types';

const item = (folder: string, artist: string, title: string, batch?: object) =>
  ({ folder, artist, title, batch }) as unknown as Parameters<typeof itemOrder>[0];

describe('itemOrder', () => {
  const ordered = (...rows: ReturnType<typeof item>[]) =>
    [...rows].sort(itemOrder).map((r) => [r.folder, r.artist, r.title].join('/'));

  it('a batch first, then by folder, artist and title', () => {
    expect(ordered(item('A', 'a', 'a'), item('Z', 'z', 'z', {}), item('A', 'a', 'B'), item('', 'z', 'z'), item('A', 'B', 'a')))
      .toEqual(['Z/z/z', '/z/z', 'A/a/a', 'A/a/B', 'A/B/a']);
  });

  it('ignores case as the disk does, and compares what is left as written, not by the rules of a language', () => {
    expect(ordered(item('', 'ß', '2'), item('', 'SS', '1'))).toEqual(['/SS/1', '/ß/2']);
    expect(ordered(item('', 'Ärger', 'x'), item('', 'Zebra', 'x'), item('', 'apfel', 'x')))
      .toEqual(['/apfel/x', '/Zebra/x', '/Ärger/x']);
  });

  it('a folder sorts before the artist, not glued to it', () => {
    expect(ordered(item('Hard_Bounce', 'a', 'x'), item('Hard', 'z', 'x'))).toEqual(['Hard/z/x', 'Hard_Bounce/a/x']);
  });
});

describe('the fake To-do rows', () => {
  it.each(['normal', 'todo_same_song', 'todo_duplicates_three', 'todo:check-batch', 'todo:cdj', 'todo:upgrade-group'])(
    '%s: every group comes in that order', async (scenario) => {
      const t = await createFakeBridge(scenario, { speed: 1000 }).todo('all', false) as Todo & { ok: true };
      expect(t.groups.length).toBeGreaterThan(0);
      for (const g of t.groups) {
        const keys = g.items.map((i) => i.item_key);
        expect(keys, g.key).toEqual([...g.items].sort(itemOrder).map((i) => i.item_key));
      }
    });
});

describe('the fake To-do answer, as views.todo', () => {
  const setup = () => {
    const f = createFakeBridge('normal', { speed: 1000 });
    const s = (f as unknown as { _ctx: { s: FakeState } })._ctx.s;
    const todo = async () => await f.todo('all', false) as Todo & { ok: true };
    return { s, todo };
  };

  it('counts a hidden song with an open check, which "Check in rekordbox" lists', async () => {
    const { s, todo } = setup();
    const before = (await todo()).chips.all;
    const t = s.tracks.find((x) => x.status === 'lossless' && x.in_playlists && !x.rekordbox_check && !x.upgrade)!;
    Object.assign(t, { hidden: true, rekordbox_check: { reason: 'swapped', since: '2026-11-01' } });
    expect((await todo()).chips.all).toBe(before + 1);
  });

  it('calls a file of yours that is a playlist song\'s your own file, not a bought one', async () => {
    const { s, todo } = setup();
    const t = s.tracks.find((x) => x.own && x.status === 'lossless')!;
    Object.assign(t, { in_playlists: true, status: 'not_lossless', cutoff_hz: 16000 });
    const row = (await todo()).groups.find((g) => g.key === 'weak')!.items.find((i) => i.track_id === t.track_id)!;
    expect([row.own, row.source_name, row.detail]).toEqual([true, 'own file', 'own file']);
  });
});

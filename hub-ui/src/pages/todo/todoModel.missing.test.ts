// To-do's Missing files group (issue 43, plan §7.1, §7.2): the model's parts, with the fake bridge's scenario
// `missing_files` for the engine's shapes.
import { describe, expect, it } from 'vitest';
import type { Todo, TodoItem } from '$lib/bridge/types';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { missingAll, missingSet } from '$lib/bridge/fake/missingFiles';
import { rowAway } from '$lib/format';
import {
  itemKey, missingAllKeys, missingGroup, multiMissing, multiScope,
  rowAwayTag, rowDim, rowSub, selectFromTrack, segOptions,
} from './todoModel';

async function scene() {
  const f = createFakeBridge('missing_files');
  const ids = missingSet((f as any)._ctx.s)!;
  const todo = (await f.todo('all', false)) as Todo & { ok: true };
  const shown = (await f.todo('all', true)) as Todo & { ok: true };
  const item = (id: string) => shown.groups.find((g) => g.key === 'missing_file')!.items.find((i) => i.track_id === id)!;
  return { f, ids, todo, shown, item };
}

describe('the group in the list', () => {
  it('Missing files comes second and several can be selected at once', async () => {
    const { todo, ids, item } = await scene();
    const keys = todo.groups.map((g) => g.key);
    expect(keys.indexOf('missing_file')).toBe(keys[0] === 'rekordbox_check' ? 1 : 0);
    const scope = multiScope(todo.groups);
    expect(scope(itemKey(item(ids.plain)))).toBe('missing_file');
  });
  it('a row keeps its quality badge (the group says Missing), an offline drive shows its tag, and its sub line is folder · detail', async () => {
    const { item, ids } = await scene();
    expect(rowAway(item(ids.plain))).toBe('file_missing');
    expect(rowAwayTag(item(ids.plain))).toBeNull();                      // in Missing files the badge is the quality
    expect(rowAwayTag(item(ids.ownOffline))).toBe('offline');
    expect(rowAwayTag({ ...item(ids.plain), group: 'upgrade_ready' })).toBe('file_missing');   // elsewhere the tag stays
    // only a row that differs is dimmed: the group's head says the file is missing, so a plain song and an own song
    // (in no playlist) stay plain; an offline drive keeps its tag and is dimmed
    expect(rowDim(item(ids.plain))).toBe(false);
    expect(rowDim(item(ids.own))).toBe(false);
    expect(rowDim(item(ids.ownOffline))).toBe(true);
    const i = item(ids.plain);
    expect(rowSub(i)).toBe([i.folder, i.detail].filter(Boolean).join(' · '));
    expect(rowSub(i)).toContain('Missing since');
    expect(rowSub({ ...i, folder: '' })).toBe(i.detail);
  });
  it('the head link is the engine\'s words over the songs shown; Select all selects exactly those (the hidden one is left out)', async () => {
    const { todo, shown, ids } = await scene();
    const g = missingGroup(todo)!;
    expect(g.all!.label).toBe(`Select all · ${g.items.filter((i) => !i.hidden).length}`);
    expect(g.all!.label).toMatch(/^Select all · \d+$/);
    // the hidden song is in the shown answer only; the head's keys leave it out either way
    const gs = missingGroup(shown)!;
    expect(gs.items.some((i) => i.track_id === ids.hidden)).toBe(true);
    expect(missingAllKeys(gs)).toEqual(gs.items.filter((i) => i.track_id !== ids.hidden).map(itemKey));
    expect(gs.all!.label).toBe(g.all!.label);
    expect(missingAllKeys(null)).toEqual([]);
  });
  it('one song shown, or no group: the engine sends no label, so the page shows no head link', async () => {
    const { todo } = await scene();
    const items = missingGroup(todo)!.items;
    expect(missingGroup(null)).toBeNull();
    expect(missingAll(items.slice(0, 1)).all.label).toBeNull();
    expect(missingAll(items.slice(0, 2)).all.label).toBe('Select all · 2');
    expect(missingAll([]).all.label).toBeNull();
  });
  it('multiMissing: two or more items, all of the group', async () => {
    const { item, ids } = await scene();
    expect(multiMissing([item(ids.plain)])).toBe(false);
    expect(multiMissing([item(ids.plain), item(ids.own)])).toBe(true);
    expect(multiMissing([item(ids.plain), { ...item(ids.own), group: 'weak' } as TodoItem])).toBe(false);
  });
  it('the Library\'s link finds the item by its track', async () => {
    const { shown, ids } = await scene();
    const items = shown.groups.flatMap((g) => g.items);
    expect(selectFromTrack(items, ids.twice)).toBe(`missing_file/${ids.twice}`);
  });
  it('the strip counts the songs whose file is missing', () => {
    const none = { all: 0, rekordbox_check: 0, missing_file: 0, same_song: 0, duplicate: 0, cdj: 0, upgrade_ready: 0, not_found: 0, weak: 0, good_lossy: 0, fake: 0, other: 0 };
    expect(segOptions({ ...none, missing_file: 2 }, 'all').find((o) => o.key === 'missing_file')).toMatchObject({ label: 'Missing', count: 2 });
  });
});

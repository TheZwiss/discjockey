// To-do's Missing files group (issue 43, plan §7.1, §7.2): the model's parts, with the fake bridge's scenario
// `missing_files` for the engine's shapes.
import { describe, expect, it } from 'vitest';
import type { Todo, TodoItem } from '$lib/bridge/types';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { missingAll, missingSet } from '$lib/bridge/fake/missingFiles';
import { allSelection, missingGroup, multiMissing, multiScope, selectFromTrack } from './todoModel';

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
    expect(scope(item(ids.plain).item_key)).toBe('missing_file');
  });
  it('the head link is the engine\'s words over the songs shown; Select all selects exactly those (the hidden one is left out)', async () => {
    const { todo, shown, ids } = await scene();
    const g = missingGroup(todo)!;
    expect(g.all!.label).toBe(`Select all · ${g.items.filter((i) => !i.hidden).length}`);
    expect(g.all!.label).toMatch(/^Select all · \d+$/);
    // the hidden song is in the shown answer only; the head's keys leave it out either way
    const gs = missingGroup(shown)!;
    expect(gs.items.some((i) => i.track_id === ids.hidden)).toBe(true);
    const keys = gs.items.filter((i) => i.track_id !== ids.hidden).map((i) => i.item_key);
    expect(allSelection(gs)).toEqual({ keys, anchor: keys[0] });
    expect(gs.all!.label).toBe(g.all!.label);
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
});

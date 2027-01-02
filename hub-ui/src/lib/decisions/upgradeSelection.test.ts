// The selection panel of several upgrades as it is first drawn (server-side, no effects): what it shows of the dry run,
// and that no button works but for an answer about the songs selected now.
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import { _resetBridge, installBridge } from '../bridge/client';
import { dispatch } from '../bridge/events';
import { createFakeBridge } from '../bridge/fake/bridge';
import { failed } from '../bridge/fake/problemWords';
import type { Todo, TodoItem } from '../bridge/types';
import { artistTitle } from '../format';
import { UpgradeBatchFlow } from './flows.svelte';
import UpgradeSelection from './UpgradeSelection.svelte';

let fake: ReturnType<typeof createFakeBridge>;
let items: TodoItem[];
const nameOf = (i: TodoItem) => artistTitle(i.artist, i.title);

beforeEach(async () => {
  (globalThis as any).window = new EventTarget();
  _resetBridge();
  fake = createFakeBridge('todo:upgrade-group', { emit: dispatch });
  installBridge(fake);
  const todo = await fake.todo('all', false) as Todo & { ok: true };
  items = todo.groups.find((g) => g.key === 'upgrade_ready')!.items;
});

/** The panel of `selected` with what `flow` has read: the buttons by `data-test`, each row's words and dimming. */
function draw(flow: UpgradeBatchFlow, selected: TodoItem[]) {
  const { body } = render(UpgradeSelection, { props: { items: selected, all: false, nameOf, ondrop: () => {}, ondone: () => {}, flow } });
  const button = (test: string) => {
    const found = body.match(new RegExp(`<button[^>]*data-test="${test}"[^>]*>([\\s\\S]*?)</button>`));
    if (!found) return null;
    // the house Button says it with aria-disabled, so the reason's tooltip still shows
    return { disabled: /^<button[^>]*aria-disabled="true"/.test(found[0]), label: found[1].replace(/<!--.*?-->|<[^>]*>/g, '').trim() };
  };
  const words = [...body.matchAll(/<[a-z]+[^>]*data-test="selection-row"[\s\S]*?(?=data-test="selection-drop")/g)]
    .map((m) => m[0].replace(/<!--.*?-->/g, ''));
  return { body, replace: button('selection-replace'), discard: button('selection-discard'), rows: words };
}

describe('several upgrades selected: the panel', () => {
  it('before the first answer the rows show without words and there are no buttons', () => {
    const p = draw(new UpgradeBatchFlow(), items.slice(0, 3));
    expect(p.rows).toHaveLength(3);
    expect(p.rows.join()).not.toMatch(/Same track|New track/);
    expect([p.replace, p.discard]).toEqual([null, null]);
  });

  it('draws the dry run: the card, the head line, each row\'s words and dimming, both buttons with the engine\'s labels', async () => {
    const flow = new UpgradeBatchFlow();
    const ids = items.map((i) => i.track_id);
    await flow.previews.read(ids);
    const answer = flow.previews.value!.same_track!;
    const p = draw(flow, items);
    const option = answer.ways!.options.find((o) => o.way === answer.ways!.way)!;
    expect(p.replace).toEqual({ disabled: false, label: option.button.label });
    expect(p.discard).toEqual({ disabled: false, label: answer.discard!.label });
    expect(p.body).toContain(answer.ways!.title_text);
    expect(p.body).toContain('Your old files are kept in Superseded/');
    if (answer.before_text) expect(p.body).toContain(answer.before_text);
    answer.items.forEach((item, at) => {
      expect(p.rows[at]).toContain((item as { what_text: string }).what_text);
      expect(p.rows[at]).toContain(`data-dim="${item.state === 'skipped'}"`);
    });
    expect(answer.items.some((i) => i.state === 'skipped')).toBe(true);   // the scenario has a row that stays
  });

  it('a row\'s words and its dimming are the answer\'s, whatever its state', async () => {
    const flow = new UpgradeBatchFlow();
    const selected = items.slice(0, 2);
    const ids = selected.map((i) => i.track_id);
    const real = fake.upgrade_preview.bind(fake);
    vi.spyOn(fake, 'upgrade_preview').mockImplementation(async (asked, way) => {
      const answer = await real(asked, way);
      return answer.ok ? { ...answer, items: answer.items.map((item, at) =>
        ({ ...item, what_text: `Sent words ${at}`, dim: at === 0, state: at === 0 ? 'planned' : 'skipped' })) } as never : answer;
    });
    await flow.previews.read(ids);
    const p = draw(flow, selected);
    expect(p.rows.map((r) => [r.match(/Sent words \d/)?.[0], r.match(/data-dim="(\w+)"/)?.[1]]))
      .toEqual([['Sent words 0', 'true'], ['Sent words 1', 'false']]);
  });

  it('an answer for another selection never enables a button: the words stay, the buttons wait', async () => {
    const flow = new UpgradeBatchFlow();
    await flow.previews.read(items.map((i) => i.track_id));
    const p = draw(flow, items.slice(1));
    expect(p.replace!.disabled).toBe(true);
    expect(p.discard!.disabled).toBe(true);
    expect(p.rows[0]).toMatch(/Same track|needs your choice|drive not connected|its file is missing|nothing/);
  });

  it('a read that is still out keeps the last answer drawn and its buttons off', async () => {
    const flow = new UpgradeBatchFlow();
    const ids = items.map((i) => i.track_id);
    await flow.previews.read(ids);
    const label = draw(flow, items).replace!.label;
    vi.spyOn(fake, 'upgrade_preview').mockReturnValue(new Promise(() => {}));
    void flow.previews.read(ids);
    const p = draw(flow, items);
    expect(p.replace).toEqual({ disabled: true, label });
    expect(p.discard!.disabled).toBe(true);
  });

  it('a failed read says its message under where the buttons stood, and draws none', async () => {
    const flow = new UpgradeBatchFlow();
    vi.spyOn(fake, 'upgrade_preview').mockResolvedValue(failed('crashed', 'It broke.') as never);
    await flow.previews.read(items.map((i) => i.track_id));
    const p = draw(flow, items);
    expect([p.replace, p.discard]).toEqual([null, null]);
    expect(p.body).toContain('It broke.');
  });

  it('no button works while Discard reads its question', async () => {
    const flow = new UpgradeBatchFlow();
    const selected = items.slice(0, 3);
    await flow.previews.read(selected.map((i) => i.track_id));
    let let_go = () => {};
    vi.spyOn(fake, 'upgrade_preview').mockImplementation(() =>
      new Promise((resolve) => { let_go = () => resolve(failed('busy', 'Wait.') as never); }));
    const pressed = flow.discard(selected, nameOf);
    await new Promise((r) => setTimeout(r, 0));        // the read is out
    const p = draw(flow, selected);
    expect([p.replace?.disabled, p.discard?.disabled]).toEqual([true, true]);
    let_go();
    await pressed;
  });
});

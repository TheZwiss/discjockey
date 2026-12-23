// The list area of To-do, rendered on the server with the fake backend's own answers: the strip and the heads say what
// the engine sent. Their words and numbers are overwritten with ones no rule of the window's could make.
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import TodoList from './TodoList.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import type { Todo, TodoFilter } from '$lib/bridge/types';

async function answer(filter: TodoFilter = 'all'): Promise<Todo> {
  const r = await createFakeBridge('normal', { speed: 1000 }).todo(filter, false);
  if (!r.ok) throw new Error(r.message);
  const { ok: _ok, ...todo } = r;
  return todo;
}
function draw(data: Todo, extra: { filter?: TodoFilter; showHidden?: boolean } = {}): string {
  const none = () => {};
  return render(TodoList, { props: { data, filter: 'all', sel: { keys: [], anchor: null }, showHidden: false,
    onfilter: none, onchoose: none, ontogglehidden: none, headAction: () => undefined, ...extra } }).body;
}
const text = (body: string) => body.replace(/<!--.*?-->/g, '').replace(/<[^>]*>/g, '|').replace(/\|[\s|]*/g, '|');
/** the strip's segments: key, whether chosen, and their words */
const segments = (body: string) => [...body.matchAll(/<button[^>]*role="radio"[^>]*>[\s\S]*?<\/button>/g)]
  .map(([b]) => ({ key: b.match(/data-key="([^"]*)"/)![1], chosen: /aria-checked="true"/.test(b), text: text(b) }));

describe('a head says the number the engine sent', () => {
  it('each section head its group\'s `n`, whatever the rows under it are', async () => {
    const data = await answer();
    expect(data.groups.length).toBeGreaterThan(1);
    const body = draw({ ...data, groups: data.groups.map((g, i) => ({ ...g, n: 400 + i })) });
    for (const i of data.groups.keys()) expect(text(body)).toContain(`|${400 + i}|`);
  });
  it('a single group names the list itself, with its `n`', async () => {
    const data = await answer();
    const body = draw({ ...data, groups: [{ ...data.groups[0], n: 41 }] });
    expect(body.match(/data-test="todo-count"[^>]*>(?:<!--.*?-->)*41(?:<!--.*?-->)*</)).not.toBeNull();
  });
});

describe('the strip is the engine\'s', () => {
  const chip = (key: TodoFilter, count: number) => ({ key, label: `Sent ${key}`, count, dot: null });

  it('every sent segment in its order, one at zero too, and no other', async () => {
    const body = draw({ ...(await answer()), filters: [chip('all', 91), chip('weak', 0), chip('not_found', 7)] });
    expect(segments(body).map((s) => [s.key, s.text])).toEqual([
      ['all', '|Sent all|91|'], ['weak', '|Sent weak|0|'], ['not_found', '|Sent not_found|7|']]);
  });
  it('?filter= of an empty group shows it chosen: the engine sends it at zero', async () => {
    const data = await answer('duplicate');
    expect(data.chips.duplicate).toBe(0);
    const chosen = segments(draw(data, { filter: 'duplicate' })).find((s) => s.chosen);
    expect(chosen).toMatchObject({ key: 'duplicate' });
  });
  it('one segment alone is no choice: no strip', async () => {
    expect(segments(draw({ ...(await answer()), filters: [chip('all', 3)] }))).toEqual([]);
  });
});

describe('show hidden', () => {
  it('says how many are hidden, then offers to hide them again', async () => {
    const data = { ...(await answer()), hidden_count: 5 };
    expect(text(draw(data))).toContain('|Show hidden · 5|');
    expect(text(draw(data, { showHidden: true }))).toContain('|Hide hidden tracks|');
  });
});

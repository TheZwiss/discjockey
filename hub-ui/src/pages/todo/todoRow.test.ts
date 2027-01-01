// A row of the To-do list, rendered on the server with the fake backend's own items. The words the engine sends are
// overwritten with ones no rule of the window's could make, so a row that drew its own would fail.
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import TodoRow from './TodoRow.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { isBatch, type TodoItem } from '$lib/bridge/types';

async function itemsOf(scenario: string): Promise<TodoItem[]> {
  const r = await createFakeBridge(scenario, { speed: 1000 }).todo('all', true);
  if (!r.ok) throw new Error(r.message);
  return r.groups.flatMap((g) => g.items);
}
async function first(scenario: string, is: (i: TodoItem) => boolean): Promise<TodoItem> {
  const found = (await itemsOf(scenario)).find(is);
  if (!found) throw new Error(`no such item in ${scenario}`);
  return found;
}
const sent = (i: TodoItem): TodoItem => ({ ...i, item_key: 'sent-key', name: 'Sent name', sub: 'sent second line',
  badge: { tone: 'fake', text: 'SENT BADGE' }, away: null, file_state: 'here', dim: false, dim_text: null });
const draw = (item: TodoItem) =>
  render(TodoRow, { props: { item, selected: false, multi: false, reveal: false, onclick: () => {} } }).body;
const attr = (body: string, name: string) => body.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1];
const text = (body: string) => body.replace(/<!--.*?-->/g, '').replace(/<[^>]*>/g, '|');

const KINDS: [string, () => Promise<TodoItem>][] = [
  ['a song', () => first('normal', (i) => i.group === 'upgrade_ready')],
  ['a question', () => first('todo_same_song', (i) => i.group === 'same_song')],
  ['a duplicate group', () => first('todo_duplicates_three', (i) => i.group === 'duplicate')],
  ['a batch', () => first('todo:check-batch', (i) => isBatch(i))],
];

describe('a to-do row draws what the engine sent', () => {
  it.each(KINDS)('%s: its name, second line, badge and key', async (_kind, find) => {
    const body = draw(sent(await find()));
    expect(text(body)).toContain('|Sent name|');
    expect(text(body)).toContain('|sent second line|');
    expect(text(body)).toContain('|SENT BADGE|');
    expect(body).toMatch(/class="[^"]*\bfake\b/);
    expect(attr(body, 'data-key')).toBe('sent-key');
    expect(attr(body, 'data-dim')).toBe('false');
  });

  it.each(KINDS)('%s: dimmed when the engine says so, whatever the rest of the item says', async (_kind, find) => {
    const item = sent(await find());
    expect(attr(draw({ ...item, dim: true, in_playlists: true, file_state: 'here' }), 'data-dim')).toBe('true');
    expect(attr(draw({ ...item, dim: false, in_playlists: false }), 'data-dim')).toBe('false');
  });

  it('the tooltip is the name, with why the row is dimmed under it', async () => {
    const item = sent(await KINDS[0][1]());
    expect(attr(draw(item), 'title')).toBe('Sent name');
    expect(attr(draw({ ...item, dim: true, dim_text: 'Sent reason' }), 'title')).toBe('Sent name\nSent reason');
  });

  it('VoiceOver hears why a row is dimmed after its second line', async () => {
    const item = sent(await KINDS[0][1]());
    expect(draw({ ...item, dim: true, dim_text: 'Sent reason' }))
      .toMatch(/sent second line(<!--[^>]*-->)*<span class="sr-only[^"]*">, Sent reason<\/span>/);
    expect(draw(item)).not.toContain('sr-only');
  });

  it('a batch\'s tooltip is the engine\'s list of its tracks', async () => {
    const item = sent(await KINDS[3][1]());
    if (!isBatch(item)) throw new Error('not a batch');
    const body = draw({ ...item, batch: { ...item.batch, tip_text: 'Sent one\nSent two' } });
    expect(attr(body, 'title')).toBe('Sent one\nSent two');
    expect(attr(body, 'data-batch')).toBe(String(item.batch.id));
  });
});

describe('a to-do row of a file that is away', () => {
  it('wears the sent mark, its word and its tooltip, in place of the badge', async () => {
    const item = sent(await KINDS[0][1]());
    const body = draw({ ...item, away: { text: 'Sent word', tip_text: 'Sent line' } });
    expect(body).toMatch(/<span class="away[^"]*" title="Sent line" data-test="todo-away">/);
    expect(text(body)).toContain('|Sent word|');
    expect(text(body)).not.toContain('|SENT BADGE|');
  });

  it('draws the badge when the engine sends no mark, whatever the file state says', async () => {
    const item = sent(await KINDS[0][1]());
    const body = draw({ ...item, file_state: 'offline', away: null });
    expect(body).not.toContain('data-test="todo-away"');
    expect(text(body)).toContain('|SENT BADGE|');
  });

  it('a Missing files row keeps its quality badge, an offline own file shows its mark', async () => {
    const items = (await itemsOf('missing_files')).filter((i) => i.group === 'missing_file');
    const plain = items.find((i) => i.file_state === 'file_missing')!;
    const offline = items.find((i) => i.file_state === 'offline')!;
    expect(draw(plain)).not.toContain('data-test="todo-away"');
    expect(text(draw(plain))).toContain(`|${plain.badge.text}|`);
    expect(draw(offline)).toContain('data-test="todo-away"');
  });
});

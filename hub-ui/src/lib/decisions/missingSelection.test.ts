// The selection panel of several missing songs as it is first drawn (server-side, no effects): the buttons and the empty
// line are the engine's dry run's, and the end lists the job's own skipped rows.
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import { _resetBridge, installBridge } from '../bridge/client';
import { dispatch } from '../bridge/events';
import { createFakeBridge } from '../bridge/fake/bridge';
import { missingSet } from '../bridge/fake/missingFiles';
import type { MissingResult, Todo, TodoItem } from '../bridge/types';
import { artistTitle } from '../format';
import { MissingFlow } from './flows.svelte';
import MissingSelection from './MissingSelection.svelte';

let fake: ReturnType<typeof createFakeBridge>;
let items: TodoItem[];
const nameOf = (i: TodoItem) => artistTitle(i.artist, i.title);

beforeEach(async () => {
  (globalThis as any).window = new EventTarget();
  _resetBridge();
  fake = createFakeBridge('missing_files', { emit: dispatch });
  installBridge(fake);
  const todo = await fake.todo('all', true) as Todo & { ok: true };
  items = todo.groups.find((g) => g.key === 'missing_file')!.items as TodoItem[];
});

const text = (html: string) => html.replace(/<!--.*?-->/g, '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
function draw(flow: MissingFlow, selected: TodoItem[]) {
  const { body } = render(MissingSelection, { props: { items: selected, flow, nameOf, coverOf: () => null, ondrop: () => {}, ondone: () => {} } });
  const button = (test: string) => {
    const found = body.match(new RegExp(`<button[^>]*data-test="${test}"[^>]*>([\\s\\S]*?)</button>`));
    return found ? text(found[1]).trim() : null;
  };
  return { body, download: button('missing-download'), dontWant: button('missing-dont-want') };
}

const by = (ids: string[]) => ids.map((id) => items.find((i) => i.track_id === id)!);
/** the flow with the dry run of `selected` read, its answers changed by `over` */
async function read(selected: TodoItem[], over: Record<string, unknown> = {}) {
  const real = fake.missing_files_preview.bind(fake);
  vi.spyOn(fake, 'missing_files_preview').mockImplementation(async (ids, action) => ({ ...await real(ids, action), ...over }) as never);
  const flow = new MissingFlow();
  await flow.previews.read(selected.map((i) => i.track_id));
  return flow;
}

describe('several missing songs selected: the panel', () => {
  it('draws the dry run\'s buttons as sent, and none before an answer', async () => {
    const ids = missingSet((fake as any)._ctx.s)!;
    const selected = by([ids.plain, ids.parked]);
    expect([draw(new MissingFlow(), selected).download, draw(new MissingFlow(), selected).dontWant]).toEqual([null, null]);
    const flow = await read(selected, { button: 'SENT…' });
    const p = draw(flow, selected);
    expect([p.download, p.dontWant]).toEqual(['SENT…', 'SENT…']);
    expect(p.body).not.toContain('data-test="missing-none"');
  });

  it('dims a row only when the engine says neither button takes the song: a refused placement is not one', () => {
    const ids = missingSet((fake as any)._ctx.s)!;
    const refused = { why_not: 'place_refused', words: 'Not enough free space on that drive.', dim: false };
    const selected = by([ids.plain, ids.ownCheck]).map((i) => i.track_id === ids.plain
      ? { ...i, missing: { ...i.missing!, ...refused } } as TodoItem : i);
    const { body } = draw(new MissingFlow(), selected);
    const row = (id: string) => body.match(new RegExp(`<[^>]*data-test="missing-row"[^>]*data-track="${id}"[^>]*>`))?.[0]
      ?? body.match(new RegExp(`<[^>]*data-track="${id}"[^>]*data-test="missing-row"[^>]*>`))![0];
    expect(row(ids.plain)).toContain('data-runs="true"');
    expect(row(ids.ownCheck)).toContain('data-runs="false"');
    expect(body).toContain('Not enough free space on that drive.');
  });

  it('when neither action can run, the engine\'s `none_text` is the line', async () => {
    const ids = missingSet((fake as any)._ctx.s)!;
    const selected = by([ids.twice, ids.ownCheck]);
    const flow = await read(selected, { none_text: 'SENT NONE.', words: 'OTHER WORDS.' });
    const p = draw(flow, selected);
    expect([p.download, p.dontWant]).toEqual([null, null]);
    expect(p.body).toContain('SENT NONE.');
    expect(p.body).not.toContain('OTHER WORDS.');
  });

  it('a failed read shows its message and no button', async () => {
    const ids = missingSet((fake as any)._ctx.s)!;
    const selected = by([ids.plain]);
    const flow = await read(selected, { ok: false, message: 'It broke.', said: { title_text: 'T', detail_text: null, action: null } });
    const p = draw(flow, selected);
    expect([p.download, p.dontWant]).toEqual([null, null]);
    expect(p.body).toContain('It broke.');
  });

  it('the end names each skipped song by its own result row, counted by `n_skipped`, after it left the list', () => {
    const flow = new MissingFlow();
    const result: MissingResult = { action: 'dont_want', words: 'Forgot 1 song; 2 are skipped.', done: ['a'], skipped: ['b', 'c'],
      n_skipped: 2, recovered: [], results: [
        { track_id: 'a', name: 'Done – Song', action: 'dont_want', state: 'done', reason: null, words: 'Forgotten from your library' },
        { track_id: 'b', name: 'Gone – One', action: 'dont_want', state: 'skipped', reason: 'check_open', words: 'Reason one.' },
        { track_id: 'c', name: 'Gone – Two', action: 'dont_want', state: 'skipped', reason: 'away', words: 'Reason two.' }] };
    flow.ended = result;
    const p = draw(flow, []);
    const shown = text(p.body);
    expect(shown).toContain('Forgot 1 song; 2 are skipped.');
    expect(shown).toContain('Gone – One Reason one.');
    expect(shown).toContain('Gone – Two Reason two.');
    expect(shown).not.toContain('Done – Song');
    expect(shown).toContain('Skipped 2');
  });

  it('a run that skipped nothing has no list under its line', () => {
    const flow = new MissingFlow();
    flow.ended = { action: 'download_again', words: 'All set.', done: ['a'], skipped: [], n_skipped: 0, recovered: [], results: [
      { track_id: 'a', name: 'Done – Song', action: 'download_again', state: 'done', reason: null, words: 'x' }] };
    expect(draw(flow, []).body).not.toContain('data-test="missing-skipped"');
  });
});

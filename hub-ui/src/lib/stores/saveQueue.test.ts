import { describe, expect, it, vi } from 'vitest';
import type { Fail, Res } from '../bridge/types';
import { saveQueue } from './saveQueue';

const refusal = { ok: false, kind: 'busy', message: 'Held.' } as unknown as Fail;
/** A queue whose saves answer when told; `shown` is every value the page was given to show. */
function rig() {
  const sent: { name: string; answer: (r: Res<unknown>) => void }[] = [];
  const shown: (string | null)[] = [];
  const failed = vi.fn();
  const save = saveQueue<string>({ pending: (s) => shown.push(s), failed });
  const ask = (name: string) => save(name, () => new Promise<Res<unknown>>((answer) => sent.push({ name, answer })));
  const tick = () => new Promise((r) => setTimeout(r, 0));
  const answer = async (i: number, r: Res<unknown> = { ok: true }) => { sent[i].answer(r); await tick(); };
  return { sent, shown, failed, ask, tick, answer };
}

describe('saves that go one after the other', () => {
  it('sends a second save only when the first is answered, and shows each at once', async () => {
    const t = rig();
    void t.ask('b a c');
    void t.ask('b c a');
    await t.tick();
    expect(t.sent.map((s) => s.name)).toEqual(['b a c']);
    expect(t.shown).toEqual(['b a c', 'b c a']);
    await t.answer(0);
    expect(t.sent.map((s) => s.name)).toEqual(['b a c', 'b c a']);
    expect(t.shown).toEqual(['b a c', 'b c a']);   // nothing older shows between the two
    await t.answer(1);
    expect(t.shown).toEqual(['b a c', 'b c a', null]);
  });
  it('a refusal drops the saves waiting behind it, shows what is stored and reports once', async () => {
    const t = rig();
    const all = [t.ask('one'), t.ask('two'), t.ask('three')];
    await t.tick();
    await t.answer(0);
    await t.answer(1, refusal);
    await Promise.all(all);
    expect(t.sent.map((s) => s.name)).toEqual(['one', 'two']);
    expect(t.shown.at(-1)).toBeNull();
    expect(t.shown.filter((s) => s === null)).toHaveLength(1);
    expect(t.failed).toHaveBeenCalledExactlyOnceWith(refusal);
  });
  it('a save asked after a refusal is sent again', async () => {
    const t = rig();
    void t.ask('one');
    await t.tick();
    await t.answer(0, refusal);
    void t.ask('two');
    await t.tick();
    expect(t.sent.map((s) => s.name)).toEqual(['one', 'two']);
    await t.answer(1);
    expect(t.shown.at(-1)).toBeNull();
    expect(t.failed).toHaveBeenCalledOnce();
  });
  it('a save that throws counts as refused and leaves the queue working', async () => {
    const t = rig();
    const failed = t.failed;
    const save = saveQueue<string>({ pending: () => {}, failed });
    await save('boom', () => Promise.reject(new Error('gone')));
    expect(failed).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ ok: false, kind: 'crashed' }));
    const send = vi.fn(async (): Promise<Res<unknown>> => ({ ok: true }));
    await save('next', send);
    expect(send).toHaveBeenCalledOnce();
  });
});

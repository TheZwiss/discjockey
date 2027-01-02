// The dry run a selection panel reads before a press: only the newest read counts, an answer is good only for the
// songs asked, a failed read says why, and a watched read follows the files.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { dispatch } from '../bridge/events';
import type { Res } from '../bridge/types';
import { failed } from '../bridge/fake/problemWords';
import { bumpData } from '../stores/hub';
import { PreviewRead } from './previews.svelte';

type Answer = { words: string };
type Pending = { ids: string[]; key: string; resolve: (r: Res<Answer>) => void; reject: (e: Error) => void };

/** A read whose engine answers when the test says so, in any order. */
function held() {
  const pending: Pending[] = [];
  const read = new PreviewRead<'one' | 'two', Answer>(['one', 'two'], (ids, key) =>
    new Promise<Res<Answer>>((resolve, reject) => pending.push({ ids, key, resolve, reject })));
  const answer = (ids: string[]) => {
    const asked = pending.filter((p) => p.ids.join() === ids.join());
    for (const p of asked) p.resolve({ ok: true, words: `${p.key} of ${ids.join()}` });
  };
  return { read, pending, answer };
}
const settled = () => new Promise((r) => setTimeout(r, 0));

afterEach(() => { vi.restoreAllMocks(); });

describe('PreviewRead', () => {
  it('asks every key for the songs at once, and waits for both', async () => {
    const { read, pending, answer } = held();
    const run = read.read(['a', 'b']);
    expect(pending.map((p) => [p.ids, p.key])).toEqual([[['a', 'b'], 'one'], [['a', 'b'], 'two']]);
    expect(read.of(['a', 'b'])).toMatchObject({ phase: 'loading', one: null, two: null });
    answer(['a', 'b']);
    await run;
    expect(read.of(['a', 'b'])).toMatchObject({ phase: 'ready', message: '', one: { words: 'one of a,b' }, two: { words: 'two of a,b' } });
  });

  it('an answer counts only for exactly the songs it was read for, in their order', async () => {
    const { read, answer } = held();
    const run = read.read(['a', 'b']);
    answer(['a', 'b']);
    await run;
    for (const other of [['a'], ['b', 'a'], ['a', 'b', 'c'], []]) expect(read.of(other)).toBeNull();
  });

  it('a later read keeps the last answer in place while it is out', async () => {
    const { read, answer } = held();
    const first = read.read(['a']);
    answer(['a']);
    await first;
    void read.read(['a', 'b']);
    expect(read.of(['a', 'b'])).toMatchObject({ phase: 'loading', one: { words: 'one of a' }, two: { words: 'two of a' } });
  });

  it('a selection that shares no song with the last one starts without its answers', async () => {
    const { read, answer } = held();
    const first = read.read(['a']);
    answer(['a']);
    await first;
    void read.read(['z']);
    expect(read.of(['z'])).toMatchObject({ phase: 'loading', one: null, two: null });
  });

  it('a panel\'s follow watches the songs asked, unless it is paused or none is picked', async () => {
    const asked: string[] = [];
    const read = new PreviewRead<'one', Answer>(['one'], async (ids) => { asked.push(ids.join('+')); return { ok: true, words: '' }; });
    expect(read.follow('', false)).toBeUndefined();
    expect(read.follow('a\nb', true)).toBeUndefined();
    await settled();
    expect(asked).toEqual([]);
    const stop = read.follow('a\nb', false)!;
    await settled();
    bumpData();
    await settled();
    expect(asked).toEqual(['a+b', 'a+b']);
    stop();
    bumpData();
    await settled();
    expect(asked).toHaveLength(2);
  });

  it('the first answer coming last leaves the second one\'s', async () => {
    const { read, answer } = held();
    const first = read.read(['a']);
    const second = read.read(['b']);
    answer(['b']);
    await second;
    answer(['a']);
    await first;
    expect(read.value).toMatchObject({ ids: ['b'], phase: 'ready', one: { words: 'one of b' } });
    expect(read.of(['a'])).toBeNull();
  });

  it('a failed read has no answers and says why; the next read is good again', async () => {
    const { read, pending, answer } = held();
    const first = read.read(['a']);
    answer(['a']);
    await first;
    const bad = read.read(['b']);
    pending.filter((p) => p.ids[0] === 'b')[0].resolve({ ok: true, words: 'x' });
    pending.filter((p) => p.ids[0] === 'b')[1].resolve(failed('crashed', 'It broke.'));
    await bad;
    expect(read.of(['b'])).toMatchObject({ phase: 'error', message: 'It broke.', one: null, two: null });
    pending.splice(0);
    const again = read.read(['b']);
    answer(['b']);
    await again;
    expect(read.of(['b'])).toMatchObject({ phase: 'ready', message: '', one: { words: 'one of b' } });
  });

  it('a read that throws is a failure with the crash\'s words', async () => {
    const { read, pending } = held();
    const run = read.read(['a']);
    for (const p of pending) p.reject(new Error('gone'));
    await run;
    expect(read.value!.phase).toBe('error');
    expect(read.value!.message).toBeTruthy();
  });

  it('a watched read reads at once, after every finished job and change on disk, until it is stopped', async () => {
    const asked: string[] = [];
    const read = new PreviewRead<'one', Answer>(['one'], async (ids) => { asked.push(ids.join()); return { ok: true, words: '' }; });
    const stop = read.watch(['a']);
    await settled();
    expect(asked).toEqual(['a']);
    dispatch({ type: 'JobFinished', job_id: 'job:00000001', ok: true } as never);
    await settled();
    expect(asked).toEqual(['a', 'a']);
    bumpData();
    dispatch({ type: 'DrivesChanged' } as never);
    await settled();
    expect(asked).toEqual(['a', 'a', 'a', 'a']);
    stop();
    bumpData();
    await settled();
    expect(asked).toHaveLength(4);
  });
});

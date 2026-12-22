// The panel's two pictures against the fake bridge, with reads held back: what each box says while it waits, after a
// failure, and for another song.
import { beforeEach, describe, expect, it } from 'vitest';
import { _resetBridge, installBridge } from '../bridge/client';
import { createFakeBridge } from '../bridge/fake/bridge';
import { failed } from '../bridge/fake/problemWords';
import type { Which } from '../bridge/types';
import { PicturesFlow } from './picturesFlow.svelte';

/** until the calls on their way through the bridge client have got there */
const tick = () => new Promise((r) => setTimeout(r, 0));
/** A bridge whose spectrum reads wait until the test answers them: `asked` lists them as "id which". */
function setup() {
  _resetBridge();
  const f = createFakeBridge('normal', { speed: 1000 });
  const real = f.spectrum.bind(f);
  const asked: string[] = [];
  const held: ((fail?: boolean) => Promise<void>)[] = [];
  f.spectrum = (id: string, which: Which) => {
    asked.push(`${id} ${which}`);
    return new Promise((done) => {
      held.push(async (fail) => {
        done(fail ? failed('failed', 'Couldn\'t read it.') : await real(id, which));
        await tick();
      });
    });
  };
  installBridge(f);
  const song = async (id: string) => {
    const r = await f.track(id);
    if (!r.ok) throw new Error(r.message);
    return r.track;
  };
  const flow = new PicturesFlow();
  const show = async (...args: Parameters<PicturesFlow['show']>) => { flow.show(...args); await tick(); };
  return { asked, song, flow, show, answer: (i: number, fail?: boolean) => held[i](fail) };
}

describe('PicturesFlow', () => {
  beforeEach(() => { (globalThis as any).window = new EventTarget(); });

  it('each box waits on its own: the current picture is there while the new one is still on its way', async () => {
    const { asked, song, answer, flow, show } = setup();
    await show(await song('t2'));
    expect(asked).toEqual(['t2 current', 't2 upgrade']);
    await answer(0);
    expect(flow.current.spectrum).not.toBeNull();
    expect(flow.current.loading).toBe(false);
    expect(flow.upgrade).toEqual({ spectrum: null, loading: true, error: null });
    await answer(1);
    expect(flow.upgrade.spectrum).not.toBeNull();
    expect(flow.upgrade.loading).toBe(false);
  });

  it('a failed read says why in its box, and the next show asks again', async () => {
    const { asked, song, answer, flow, show } = setup();
    const t = await song('t2');
    await show(t);
    await answer(0);
    await answer(1, true);
    expect(flow.upgrade).toEqual({ spectrum: null, loading: false, error: 'Couldn\'t read it.' });
    await show(t);
    expect(asked.slice(2)).toEqual(['t2 upgrade']);
    expect(flow.upgrade).toEqual({ spectrum: null, loading: true, error: null });
  });

  it('the same song keeps its pictures: nothing is asked twice, and a change on disk reads them again over the old', async () => {
    const { asked, song, answer, flow, show } = setup();
    const t = await song('t2');
    await show(t);
    await show(t);
    expect(asked).toHaveLength(2);
    await answer(0);
    await answer(1);
    await show(t, 1);
    expect(asked).toHaveLength(4);
    expect(flow.current.loading && flow.upgrade.loading).toBe(true);
    expect(flow.current.spectrum).not.toBeNull();
    expect(flow.upgrade.spectrum).not.toBeNull();
    // another parked version starts empty
    await show({ ...t, upgrade: { ...t.upgrade!, audio_url: 'other' } }, 1);
    expect(flow.upgrade.spectrum).toBeNull();
  });

  it('another song starts empty, a picture it has none of is cleared, and a late answer writes nothing', async () => {
    const { asked, song, answer, flow, show } = setup();
    await show(await song('t2'));
    await answer(0);
    await show(await song('t1'));
    expect(flow.current).toEqual({ spectrum: null, loading: true, error: null });
    expect(flow.upgrade).toEqual({ spectrum: null, loading: false, error: null });
    await answer(1);   // t2's new picture, after the panel left it
    expect(flow.upgrade.spectrum).toBeNull();
    expect(asked).toEqual(['t2 current', 't2 upgrade', 't1 current']);
    // a file that isn't there has nothing to fetch: nothing of an earlier read stands
    await show({ ...(await song('t1')), audio_url: null });
    expect(flow.current).toEqual({ spectrum: null, loading: false, error: null });
    expect(asked).toHaveLength(3);
    // nor has the parked version of a file that waits as missing: it has nothing to swap
    const t2 = await song('t2');
    await show({ ...t2, audio_url: null, missing: {} as NonNullable<typeof t2.missing> });
    expect(flow.upgrade).toEqual({ spectrum: null, loading: false, error: null });
    expect(asked).toHaveLength(3);
    await show(await song('t1'));
    flow.clear();
    expect(flow.current).toEqual({ spectrum: null, loading: false, error: null });
  });
});

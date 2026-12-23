// The panel's two pictures against the fake bridge: what each box says while it waits, after a failure and for another
// song (with reads held back), and that every way a song's file changes reads them again (with the fake's real jobs).
import { beforeEach, describe, expect, it } from 'vitest';
import { _resetBridge, api, installBridge, runJob } from '../bridge/client';
import { dispatch } from '../bridge/events';
import { createFakeBridge } from '../bridge/fake/bridge';
import { failed } from '../bridge/fake/problemWords';
import type { Res, Which } from '../bridge/types';
import { bumpData } from '../stores/hub';
import { _resetJobs } from '../stores/jobs';
import { NO_PICTURE, PicturesFlow } from './picturesFlow.svelte';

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
    bumpData();
    await show(t);
    expect(asked).toHaveLength(4);
    expect(flow.current.loading && flow.upgrade.loading).toBe(true);
    expect(flow.current.spectrum).not.toBeNull();
    expect(flow.upgrade.spectrum).not.toBeNull();
    // another parked version starts empty
    await show({ ...t, upgrade: { ...t.upgrade!, audio_url: 'other' } });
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

/** A fake bridge whose jobs run and report to the window's stores, as in the app; `read` lists the pictures asked. */
function running(scenario: string) {
  _resetBridge();
  _resetJobs();
  const f = createFakeBridge(scenario, { speed: 1000, emit: dispatch });
  const real = f.spectrum.bind(f);
  const read: string[] = [];
  f.spectrum = (id: string, which: Which) => { read.push(`${id} ${which}`); return real(id, which); };
  installBridge(f);
  const flow = new PicturesFlow();
  /** ask for the song again, as a page does after a job, and wait for its pictures */
  const look = async (id: string) => {
    const r = await api.track(id);
    if (!r.ok) throw new Error(r.message);
    flow.show(r.track);
    await until(() => !flow.current.loading && !flow.upgrade.loading);
    return r.track;
  };
  const job = async (start: Promise<Res<{ job_id: string }>>) => {
    const out = await runJob(start, { quiet: true, success: false });
    if (!out.ok) throw new Error(out.message);
  };
  return { flow, read, look, job };
}
const until = async (done: () => boolean) => {
  for (let i = 0; i < 1000 && !done(); i++) await new Promise((r) => setTimeout(r, 3));
  if (!done()) throw new Error('the condition never held');
};

describe('PicturesFlow after a job changed the file', () => {
  beforeEach(() => { (globalThis as any).window = new EventTarget(); });

  it('a replace and its undo: the current picture is the file that is there now', async () => {
    const { flow, read, look, job } = running('normal');
    expect((await look('t2')).upgrade).not.toBeNull();
    const cut = flow.current.spectrum!.cutoff_hz;
    expect(cut).not.toBeNull();
    await job(api.upgrade(['t2'], 'same_track', null));
    await look('t2');
    expect(flow.current.spectrum!.cutoff_hz).toBeNull();
    expect(flow.upgrade.spectrum).toBeNull();
    await job(api.undo_upgrade(['t2']));
    await look('t2');
    expect(flow.current.spectrum!.cutoff_hz).toBe(cut);
    expect(flow.upgrade.spectrum).not.toBeNull();
    expect(read.filter((x) => x === 't2 current')).toHaveLength(3);
  });

  it('a Convert: the picture of the new file is read', async () => {
    const { read, look, job } = running('normal');
    await look('own:1');
    await job(api.convert(['own:1'], 'library'));
    await look('own:1');
    expect(read).toEqual(['own:1 current', 'own:1 current']);
  });

  it('a dropped bought file: the current picture is the bought file', async () => {
    const { flow, look, job } = running('normal');
    await look('t8');
    expect(flow.current.spectrum!.cutoff_hz).not.toBeNull();
    await job(api.add_bought_file('t8', '/Users/dj/Downloads/bought.wav'));
    await look('t8');
    expect(flow.current.spectrum!.cutoff_hz).toBeNull();
  });

  it('another version put in (Use this, a pasted link): the current picture is that version', async () => {
    const { flow, look, job } = running('normal');
    await look('t12');
    expect(flow.current.spectrum!.cutoff_hz).toBe(16000);
    await job(api.use_link('t12', 'https://music.youtube.com/watch?v=abcdefghijk'));
    await look('t12');
    expect(flow.current.spectrum!.cutoff_hz).toBe(20000);
  });

  it('Download again: the sync that brings the file back shows its picture', async () => {
    const { flow, look, job } = running('missing_files');
    await look('t14');
    expect(flow.current).toEqual(NO_PICTURE);
    await job(api.missing_files(['t14'], 'download_again'));
    const plan = await api.sync_preview();
    if (!plan.ok) throw new Error(plan.message);
    await job(api.start_sync(plan.plan_id, [plan.groups[0].actions[0].id], null));   // the parked version goes in as it ends
    expect((await look('t14')).audio_url).not.toBeNull();
    expect(flow.current.spectrum).not.toBeNull();
  });
});

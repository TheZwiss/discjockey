// What the fake answers to an action on a better version and on an undo, as the engine does (review RV3E1).
import { describe, expect, it } from 'vitest';
import { createFakeBridge } from './bridge';
import { pathOf, type FakeTrack } from './data';
import { scenarios } from './schemaSweep';
import type { HubEvent } from '../events';
import type { AiffBatchResult, CountedGroup, Todo } from '../types';

const NOT_THERE = 'Your current file is not where Discjockey expects it. Run a sync first, so it can find the file again.';

function setup(scenario: string) {
  const evs: HubEvent[] = [];
  const f = createFakeBridge(scenario, { speed: 400, emit: (e) => evs.push(e) });
  const run = async (start: Promise<{ ok: boolean; job_id?: string }>) => {
    const r = await start;
    if (!r.ok) throw new Error(JSON.stringify(r));
    for (let i = 0; i < 400; i++) {
      const e = evs.find((x) => x.type === 'JobFinished' && x.job_id === r.job_id);
      if (e) return e as Extract<HubEvent, { type: 'JobFinished' }>;
      await new Promise((done) => setTimeout(done, 5));
    }
    throw new Error('the job did not finish');
  };
  const s = (f as unknown as { _ctx: { s: { tracks: FakeTrack[]; rekordbox_running?: boolean; rekordbox_state?: string } } })._ctx.s;
  const track = (id: string) => s.tracks.find((t) => t.track_id === id)!;
  const ready = async () => ((await f.todo('upgrade_ready', false)) as Todo & { ok: true }).groups
    .find((g): g is CountedGroup => g.key === 'upgrade_ready')!.items;
  const block = async (id: string) => {
    const r = await f.track(id);
    if (!r.ok || !r.track.upgrade) throw new Error(`${id} has no upgrade`);
    return r.track.upgrade;
  };
  return { f, s, run, track, ready, block };
}
const isAiff = (path: string | null) => /\.aiff?$/i.test(path ?? '');

describe('a scene\'s better version agrees with its file', () => {
  it('a version goes into the file in place exactly when the file is an AIFF, in every scene', () => {
    const bad = scenarios().flatMap((name) => createFakeBridge(name)._ctx.s.tracks
      .filter((t) => t.upgrade && (t.upgrade.swap_how === 'in_place') !== isAiff(pathOf(t)))
      .map((t) => `${name} ${t.track_id} ${pathOf(t)}`));
    expect(bad).toEqual([]);
  });

  it('the MP3 scenes hold MP3s, and a selection with one says it becomes an AIFF', async () => {
    expect(pathOf(setup('todo:upgrade-mp3-same').track('t2'))).toMatch(/\.mp3$/);
    const { f, ready } = setup('todo:upgrade-group');
    const ids = (await ready()).map((i) => i.track_id);
    const p = await f.upgrade_preview(ids, 'same_track');
    if (!p.ok || !('ways' in p) || !p.ways) throw new Error('no card');
    expect(p.ways.options[0].outcomes.map((o) => o.text)).toContain("Files that aren't AIFF become AIFF files");
  });

  it('Same track makes an MP3 a new AIFF and undo brings the MP3 back', async () => {
    const { f, run, track } = setup('todo:upgrade-mp3-same');
    const old = pathOf(track('t2'))!;
    expect((await run(f.upgrade(['t2'], 'same_track', null))).ok).toBe(true);
    expect(pathOf(track('t2'))).toBe('Library/Hard_Bounce/Armin Hermann - Get Naughty.aiff');
    expect((await run(f.undo_upgrade(['t2']))).ok).toBe(true);
    expect(pathOf(track('t2'))).toBe(old);
  });

  it('New track of an MP3 is an AIFF too', async () => {
    const { f, run, track } = setup('todo:upgrade-mp3-same');
    await run(f.upgrade(['t2'], 'new_track', null));
    expect(pathOf(track('t2'))).toBe('Library/Hard_Bounce/Armin Hermann - Get Naughty.aiff');
  });

  it('a batch check\'s undo brings back the MP3 it replaced', async () => {
    const { f, run, s } = setup('todo:check-batch');
    const t = s.tracks.find((x) => x.rekordbox_check?.reason === 'repointed')!;
    await run(f.undo_upgrade([t.track_id]));
    expect(pathOf(t)).toMatch(/\.mp3$/);
    expect(t.upgrade!.swap_how).toBe('new_aiff');
  });
});

describe('another version replaces the file (`ops.use_candidate`)', () => {
  it('the waiting better version goes with the file it belonged to, and the old source is not offered again', async () => {
    const { f, run, track, ready } = setup('todo:upgrade-group');
    const before = track('t2').source;
    await run(f.use_link('t2', 'https://open.qobuz.com/track/1'));
    expect(track('t2').upgrade).toBeNull();
    expect((await ready()).map((i) => i.track_id)).not.toContain('t2');
    expect(track('t2').rejected_sources).toContain(`${before}:t2`);
  });

  it('"None of these" drops the waiting version with the file, and refuses a file that is not there', async () => {
    const { f, run, track, ready } = setup('todo:upgrade-group');
    await run(f.reject_current('t2'));
    expect([track('t2').status, track('t2').upgrade]).toEqual(['missing', null]);
    expect((await ready()).map((i) => i.track_id)).not.toContain('t2');
    expect(await run(f.reject_current('qobuz:112358'))).toMatchObject({ ok: false, problem: 'refused', message: NOT_THERE });
  });

  it('a download that replaces a file of yours is a download, not your own file any more, and is still not dimmed', async () => {
    const { f, s, run } = setup('normal');
    const own = s.tracks.find((t) => t.own && t.status === 'lossless' && !t.away)!;
    expect(await run(f.use_link(own.track_id, 'https://open.qobuz.com/track/1'))).toMatchObject({ ok: true });
    const r = await f.track(own.track_id);
    if (!r.ok) throw new Error(r.message);
    expect(r.track).toMatchObject({ own: false, source_name: 'Qobuz', source_full: 'Qobuz', quality_line: 'Qobuz FLAC · verified lossless' });
    const lib = await f.library('all', null, '', 'all', null);
    if (!lib.ok) throw new Error(lib.message);
    expect(lib.rows.find((x) => x.track_id === own.track_id)).toMatchObject({ own: false, dim: false });
  });

  it('a file that is not there is not replaced', async () => {
    const { f, run, track } = setup('todo:upgrade-group');
    const away = track('qobuz:112358');
    expect(away.away).toBe('offline');
    const done = await run(f.use_link('qobuz:112358', 'https://open.qobuz.com/track/1'));
    expect(done).toMatchObject({ ok: false, problem: 'refused', message: NOT_THERE });
    expect(away.upgrade).not.toBeNull();
  });
});

describe('undo and rekordbox (`batches.track_undo_preview`)', () => {
  it.each([['todo:check-repointed', 't12', 'swapped'], ['todo:check-converted', 'own:13', 'converted']] as const)(
    '%s: undoing a step that wrote rekordbox needs it closed', async (scene, id, reason) => {
      const { f, s, run, track } = setup(scene);
      expect(track(id).rekordbox_check?.reason).toBe(reason);
      s.rekordbox_running = true;
      expect(await f.undo_upgrade_preview([id])).toMatchObject({ rekordbox: { needs_rekordbox_closed: true } });
      expect(await run(f.undo_upgrade([id]))).toMatchObject({ ok: false, problem: 'rekordbox_open' });
      expect(track(id).rekordbox_check?.reason).toBe(reason);
    });

  it('a step that wrote nothing in rekordbox is undone with it open', async () => {
    const { f, s, run } = setup('todo:after-swap');
    s.rekordbox_running = true;
    expect(await f.undo_upgrade_preview(['t2'])).toMatchObject({ rekordbox: { needs_rekordbox_closed: false } });
    expect((await run(f.undo_upgrade(['t2']))).ok).toBe(true);
  });

  it('a placement\'s undo step is a convert', async () => {
    const { f, track } = setup('todo:check-repointed');
    track('t12').rekordbox_check!.reason = 'placed_missing';
    expect(await f.undo_upgrade_preview(['t12'])).toMatchObject({ items: [{ step: 'convert' }] });
  });
});

describe('the dry runs and the list jobs', () => {
  it('Upgrade all asks and runs the songs of the Upgrade ready group whose Same track can run', async () => {
    const { f, ready, run } = setup('todo:auto-refused');
    const can = (await ready()).filter((i) => i.same_track === null).map((i) => i.track_id);
    expect(can.length).toBeGreaterThan(1);
    expect(await f.upgrade_preview(null, 'same_track', true)).toMatchObject({ ids: can });
    const done = await run(f.upgrade_all());
    expect((done.result as AiffBatchResult).results.map((r) => r.track)).toEqual(can);
  });

  it('asking for all of them in another way, or with a list, is a conflict in the engine\'s words', async () => {
    const { f } = setup('todo:upgrade-group');
    expect(await f.upgrade_preview(null, 'new_track', true)).toMatchObject({ ok: false, kind: 'bad_args',
      reason: 'conflicting_flags', message: 'All of them is Same track only; name the songs to add them as new tracks.' });
    expect(await f.upgrade_preview(['t2'], 'same_track', true)).toMatchObject({ ok: false, reason: 'conflicting_flags' });
  });

  it('a Same track that makes a new AIFF needs rekordbox closed; a swap and a New track do not', async () => {
    const { f, s, ready } = setup('todo:upgrade-group');
    const ids = (await ready()).map((i) => i.track_id);
    s.rekordbox_running = true;
    const needs = async (keys: string[], mode: 'same_track' | 'new_track') => {
      const p = await f.upgrade_preview(keys, mode);
      return p.ok && 'rekordbox' in p && p.rekordbox?.needs_rekordbox_closed;
    };
    expect(await needs(ids, 'same_track')).toBe(true);
    expect(await needs(['t2'], 'same_track')).toBe(false);
    expect(await needs(ids, 'new_track')).toBe(false);
  });

  it('a New track of a song whose file is away fails with the engine\'s words', async () => {
    const { f, run, track } = setup('todo:upgrade-group');
    const one = await run(f.upgrade(['qobuz:112358'], 'new_track', null));
    expect(one).toMatchObject({ ok: false, problem: 'refused', message: NOT_THERE });
    const both = await run(f.upgrade(['t2', 'qobuz:112358'], 'new_track', null));
    expect(both.result as AiffBatchResult).toMatchObject({ done: 1, failed: 1 });
    expect((both.result as AiffBatchResult).results[1]).toMatchObject({ state: 'failed', message: NOT_THERE });
    expect(track('qobuz:112358').upgrade).not.toBeNull();
  });

  it('Discard never offers that version again', async () => {
    const { f, run, track } = setup('todo:upgrade-group');
    const up = track('t2').upgrade!;
    await run(f.upgrade(['t2'], 'discard', null));
    expect(track('t2').rejected_sources).toContain(`${up.source}:${up.source_id}`);
  });

  it('one song with no version waiting ends the job as changed', async () => {
    const { f, run, s } = setup('todo:upgrade-group');
    const none = s.tracks.find((t) => !t.upgrade)!.track_id;
    expect(await run(f.upgrade([none], 'discard', null))).toMatchObject({ ok: false, problem: 'changed',
      message: 'No better version is waiting for this track any more.' });
  });
});

describe('the block and the row with rekordbox\'s library unreadable', () => {
  it('the cue line says a new entry for a file that is not an AIFF, as `views.cue_text`', async () => {
    const { block } = setup('todo:upgrade-unreadable');
    expect((await block('t2')).cue_text).toBe('same edit, but a new rekordbox entry: set its cues there');
  });
});

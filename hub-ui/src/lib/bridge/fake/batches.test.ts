// The fake mirrors the Same track batches of the real bridge (issue 33 stage B): lists in, BatchProgress, Stop and
// Resume, rekordbox_open, the batch check item, batch undo.
import { describe, expect, it } from 'vitest';
import { createFakeBridge } from './bridge';
import { pathOf } from './data';
import type { HubEvent } from '../events';
import { isBatch, type AiffBatchResult, type CountedGroup, type Todo, type TodoItem, type UndoResult } from '../types';

function setup(scenario = 'upgrade-multi') {
  const evs: HubEvent[] = [];
  const f = createFakeBridge(scenario, { speed: 400, emit: (e) => evs.push(e) });
  const finished = async (id: string) => {
    for (let i = 0; i < 400; i++) {
      const e = evs.find((x) => x.type === 'JobFinished' && x.job_id === id);
      if (e) return e as Extract<HubEvent, { type: 'JobFinished' }>;
      await new Promise((r) => setTimeout(r, 5));
    }
    throw new Error('the job did not finish');
  };
  const run = async (start: Promise<{ ok: boolean; job_id?: string }>) => {
    const r = await start;
    if (!r.ok) throw new Error(JSON.stringify(r));
    return finished(r.job_id!);
  };
  const group = async (key: string) => {
    const t = (await f.todo('all', false)) as Todo & { ok: true };
    return t.groups.find((g): g is CountedGroup => g.key === key);
  };
  return { evs, f, run, group, s: (f as any)._ctx.s };
}

describe('the fake bridge: Same track batches', () => {
  it('check_tracks counts the tracks of the checks (a batch its size) whatever the filter; chips count items', async () => {
    for (const [scenario, items, tracks] of [['todo:check-batch', 2, 5], ['todo:check-repointed', 3, 3], ['normal', 1, 1]] as const) {
      const { f } = setup(scenario);
      for (const filter of ['all', 'rekordbox_check', 'weak'] as const) {
        const t = (await f.todo(filter, false)) as Todo & { ok: true };
        expect(t.chips.rekordbox_check, `${scenario} chips`).toBe(items);
        expect(t.check_tracks, `${scenario} ${filter}`).toBe(tracks);
      }
    }
  });

  it('bad input is refused like the real bridge', async () => {
    const { f } = setup();
    for (const bad of ['t1', [], [3], null]) {
      expect(await f.upgrade(bad as never, 'same_track', null)).toMatchObject({ ok: false, kind: 'refused' });
    }
    expect(await f.batch_resume(99)).toMatchObject({ ok: false, kind: 'refused' });
  });

  it('the selection preview names the songs the job does, words each and answers one card for both ways', async () => {
    const { f, run, group } = setup();
    const items = (await group('upgrade_ready'))!.items;
    const asked = [...items.map((i) => i.track_id), 'nope'];
    const preview = async (mode: 'same_track' | 'new_track') => {
      const p = await f.upgrade_preview(asked, mode);
      if (!p.ok) throw new Error(p.message);
      return p;
    };
    const same = await preview('same_track');
    const added = await preview('new_track');
    expect(same.ids).toEqual(items.filter((i) => i.same_track === null).map((i) => i.track_id));
    expect(same.items.map((i) => 'what_text' in i && i.what_text).slice(-1)).toEqual(['no new version waiting']);
    expect([same.ways, same.discard]).toEqual([added.ways, added.discard]);
    expect([same.before_text, added.before_text]).toEqual([expect.stringContaining('keep'), null]);
    for (const p of [same, added]) {
      expect(p.items.map((i) => 'dim' in i && i.dim)).toEqual(p.items.map((i) => i.state === 'skipped'));
    }
    expect(same.ways!.options[0].label).toBe(`Same track · ${same.ids.length}`);
    expect(await f.upgrade_preview(asked, 'swap' as never)).toMatchObject({ ok: false, kind: 'bad_args' });
    const done = await run(f.upgrade(same.ids, 'same_track', null));
    expect((done.result as AiffBatchResult).results.map((r) => r.state)).toEqual(same.ids.map(() => 'done'));
  });

  it('Discard and Undo ask with their dry runs: over the songs that would run, and why when none can', async () => {
    const { f, run, group } = setup();
    const ids = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id);
    expect(await f.upgrade_preview(ids, 'same_track')).toMatchObject({ confirm: null });
    expect(await f.upgrade_preview([...ids, 'nope'], 'discard')).toMatchObject({
      confirm: { title: `Throw away ${ids.length} new versions?`, tone: 'danger' } });
    await run(f.upgrade([ids[0]], 'same_track', null));
    expect(await f.undo_upgrade_preview([ids[0], 'nope'])).toMatchObject({ planned: 1, skipped: 1, why_text: null,
      confirm: { title: 'Undo the replace?', tone: 'primary' } });
    expect(await f.undo_upgrade_preview(['nope'])).toMatchObject({ planned: 0, confirm: null,
      why_text: 'There is no upgrade to undo for this track.' });
  });

  it("a step whose folder or drive isn't there is not promised: the preview and the job say so", async () => {
    const { f, run, group, s } = setup();
    const [id] = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id);
    await run(f.upgrade([id], 'same_track', null));
    s.tracks.find((t: { track_id: string }) => t.track_id === id).away = 'folder_missing';
    const why = "Its folder isn't found; put it back first.";
    expect(await f.undo_upgrade_preview([id])).toMatchObject({ planned: 0, confirm: null, why_text: why,
      items: [{ reason: 'folder_missing', message: why }] });
    const done = await run(f.undo_upgrade([id]));
    expect(done.result as UndoResult).toMatchObject({ undone: 0, results: [{ state: 'refused', reason: 'folder_missing', message: why }] });
  });

  it('Discard leaves a song whose file is missing, and its buttons count what it would delete', async () => {
    const { f, run, group, s } = setup();
    const ids = (await group('upgrade_ready'))!.items.map((i) => i.track_id).slice(0, 2);
    s.tracks.find((t: { track_id: string }) => t.track_id === ids[0]).away = 'file_missing';
    const gone = "Its file is missing: use Download again, which puts this version in, or Don't want it.";
    expect(await f.upgrade_preview([ids[0]], 'discard')).toMatchObject({ planned: 0, confirm: null, why_text: gone,
      items: [{ reason: 'file_missing', message: gone, parked: null }] });
    const both = await f.upgrade_preview(ids, 'same_track');
    expect(both).toMatchObject({ discard: { label: 'Discard the new version', blocked: false } });
    const alone = await f.upgrade_preview([ids[0]], 'same_track');
    expect(alone).toMatchObject({ discard: { blocked: true,
      blocked_text: "The file is missing: use Download again or Don't want it" } });
    const done = await run(f.upgrade(ids, 'discard', null));
    expect((done.result as AiffBatchResult).results.map((r) => [r.state, r.reason])).toEqual(
      [['skipped', 'file_missing'], ['done', null]]);
  });

  it('Upgrade all runs one batch with progress; its checks are one item; Undo all puts them back', async () => {
    const { evs, f, run, group } = setup();
    const before = await group('upgrade_ready');
    expect(before?.all).toBeDefined();
    const n = before!.all!.n;
    expect(n).toBeGreaterThan(1);
    expect(before!.items.filter((i) => i.same_track === null).length).toBe(n);
    const done = await run(f.upgrade_all());
    expect(done).toMatchObject({ kind: 'upgrade_batch', ok: true });
    const r = done.result as AiffBatchResult;
    expect([r.state, r.done, r.total]).toEqual(['done', n, r.total]);
    const progress = evs.filter((e) => e.type === 'BatchProgress');
    expect(progress.at(-1)).toMatchObject({ batch_id: r.batch, done: r.total, total: r.total, track_id: null });
    const checks = await group('rekordbox_check');
    const batch = checks!.items.find(isBatch);
    expect(batch).toMatchObject({ key: `batch:${r.batch}`, track_id: `batch:${r.batch}` });
    expect(batch!.batch.size).toBe(n);
    expect(batch!.batch.tracks.every((t: TodoItem) => t.check?.batch?.id === r.batch && t.can_undo)).toBe(true);
    const undone = await run(f.batch_undo(r.batch!));
    expect(undone).toMatchObject({ kind: 'batch_undo', ok: true });
    const u = undone.result as UndoResult;
    expect([u.batch, u.undone, u.total]).toEqual([r.batch, n, n]);
    expect((await group('upgrade_ready'))!.all!.n).toBe(n);
  });

  it('rekordbox open stops a batch with a file that needs a write, before anything changed', async () => {
    const { f, run, group } = setup('upgrade-rekordbox-open');
    const ids = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id);
    const done = await run(f.upgrade(ids, 'same_track', null));
    expect(done).toMatchObject({ ok: false, problem: 'rekordbox_open' });
    expect((done.result as AiffBatchResult).stop_reason).toBe('rekordbox_open');
    expect((await group('upgrade_ready'))!.stopped).toMatchObject({ left: ids.length });
  });

  it('Stop leaves the rest planned and Resume does it; rekordbox open stops with its own problem', async () => {
    const { evs, f, run, group } = setup();
    const ids = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id).slice(0, 3);
    const start = f.upgrade(ids, 'same_track', null);
    for (let i = 0; i < 400 && !evs.some((e) => e.type === 'BatchProgress'); i++) await new Promise((r) => setTimeout(r, 2));
    await f.stop();
    const stopped = await run(start);
    expect(stopped).toMatchObject({ ok: false, problem: 'stopped' });
    expect((stopped.result as AiffBatchResult).stop_reason).toBe('stop');
    const g = await group('upgrade_ready');
    expect(g!.stopped!.left).toBeGreaterThan(0);
    const resumed = await run(f.batch_resume(g!.stopped!.batch_id));
    expect(resumed).toMatchObject({ kind: 'batch_resume', ok: true });
    expect(((await f.job_status()) as any).job).toMatchObject({ kind: 'batch_resume', batch_kind: 'upgrade' });
    expect((await group('upgrade_ready'))?.stopped ?? null).toBeNull();
  });
  it('Done on tracks with nothing to check starts a job that ends changed, as the engine does', async () => {
    const { f, run } = setup();
    expect(await f.rekordbox_checked([])).toMatchObject({ ok: false, kind: 'refused' });
    const done = await run(f.rekordbox_checked(['t1']));
    expect(done).toMatchObject({ kind: 'rekordbox_checked', ok: false, problem: 'changed' });
  });

  it('Upgrade all of one track is a batch of no track; the same one by hand is a batch of one', async () => {
    const { evs, f, run, group } = setup();
    const ids = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id);
    // leave one track eligible: hide the others
    const keep = ids[0];
    for (const id of ids.slice(1)) await run(f.hide([id], true));
    await run(f.upgrade_all());
    const started = evs.filter((e) => e.type === 'JobStarted' && e.kind === 'upgrade_batch');
    expect(started).toMatchObject([{ track_id: null }]);
    await run(f.undo_upgrade([keep]));
    await run(f.upgrade([keep], 'same_track', null));
    expect(evs.filter((e) => e.type === 'JobStarted' && e.kind === 'upgrade_batch').at(-1)).toMatchObject({ track_id: keep });
  });

  it('a batch of one that cannot go is refused with the item\'s own words', async () => {
    const { f, s, run, group } = setup();
    const id = (await group('upgrade_ready'))!.items.find((i) => i.same_track === null)!.track_id;
    s.batchSkip = { [id]: 'timing' };
    const done = await run(f.upgrade([id], 'same_track', null));
    expect(done).toMatchObject({ ok: false, problem: 'refused' });
    expect(done.message).toMatch(/line the new file up/);
    s.batchSkip = {};
    const ids = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id);
    s.batchSkip = Object.fromEntries(ids.map((i) => [i, 'timing']));
    expect((await run(f.upgrade(ids, 'same_track', null))).message).toBe('None of these can be upgraded right now.');
  });

  it('takes the mode same_track | new_track | discard and refuses the old swap and add_new', async () => {
    const { f } = setup();
    for (const old of ['swap', 'add_new']) {
      expect(await f.upgrade(['x'], old as never, null)).toMatchObject({ ok: false, kind: 'refused' });
    }
  });

  it('Stop ends a New track or Discard list between tracks, the rest planned', async () => {
    for (const mode of ['new_track', 'discard'] as const) {
      const { evs, f, run, group } = setup();
      const ids = (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null).map((i) => i.track_id);
      const start = f.upgrade(ids, mode, null);
      for (let i = 0; i < 400 && !evs.some((e) => e.type === 'BatchProgress'); i++) await new Promise((r) => setTimeout(r, 1));
      expect(await f.stop()).toMatchObject({ ok: true, stopped: true });
      const done = await run(start);
      expect(done).toMatchObject({ ok: false, problem: 'stopped' });
      const r = done.result as AiffBatchResult;
      expect([r.batch, r.state, r.stop_reason]).toEqual([null, 'stopped', 'stop']);
      expect(r.results.filter((x) => x.state === 'planned').length).toBeGreaterThan(0);
      expect(r.results.map((x) => x.track)).toEqual(ids);
    }
  });
});

describe('the fake bridge: one upgrade and the dry run of it agree (the block is built when the track is asked)', () => {
  // a case file hands the builders a finished block, so how the block is built is pinned here
  async function agree(f: ReturnType<typeof setup>['f'], id: string) {
    const t = await f.track(id);
    const up = t.ok ? t.track.upgrade : null;
    if (!up) throw new Error(`${id} has no upgrade`);
    const [same, added] = [await f.upgrade_preview([id], 'same_track'), await f.upgrade_preview([id], 'new_track')];
    if (!same.ok || !added.ok) throw new Error('no preview');
    expect([id, up.why_not, up.swap_possible]).toEqual([id, same.items[0].reason, same.items[0].reason === null]);
    const button = up.ways.options.find((o) => o.way === 'new_track')?.button;
    if (button) expect([id, button.blocked]).toEqual([id, added.ids.length === 0]);
    return up;
  }

  it.each(['todo:upgrade-group', 'missing_files'])('%s: every upgrade', async (scenario) => {
    const { f, s } = setup(scenario);
    const ids = s.tracks.filter((t: { upgrade?: unknown }) => t.upgrade).map((t: { track_id: string }) => t.track_id);
    expect(ids.length).toBeGreaterThan(1);
    const whys = [];
    for (const id of ids) whys.push((await agree(f, id)).why_not);
    expect(whys.some((w) => w === 'away' || w === 'file_missing')).toBe(true);   // a file that is not there is among them
  });

  it('an unreadable library and another edit: the edit is said first', async () => {
    const { f, s } = setup('todo:upgrade-group');
    s.rekordbox_state = 'unreadable';
    const t = s.tracks.find((x: { upgrade?: unknown }) => x.upgrade)!;
    Object.assign(t.upgrade, { swap_how: 'new_aiff', swap_safe: false, alignment: { ...t.upgrade.alignment, result: 'different' } });
    expect((await agree(f, t.track_id)).why_not).toBe('needs_choice');
  });

  it('a folder that is not found is said apart from a drive that is away', async () => {
    const { f, s } = setup('todo:upgrade-group');
    const t = s.tracks.find((x: { upgrade?: unknown }) => x.upgrade)!;
    t.away = 'folder_missing';
    const up = await agree(f, t.track_id);
    expect(up.ways.options.map((o) => o.button.blocked_text)).toEqual(["Put your file's folder back first"]);
    const p = await f.upgrade_preview([t.track_id], 'new_track');
    expect(p.ok && p.items[0]).toMatchObject({ reason: 'away', what_text: 'folder not found' });
  });

  it('without rekordbox the rows of a selection say what its card says, and no line speaks of rekordbox', async () => {
    const { f, s } = setup('todo:upgrade-group');
    s.rekordbox_state = 'none';
    const ids = s.tracks.filter((t: { upgrade?: unknown }) => t.upgrade).map((t: { track_id: string }) => t.track_id);
    for (const id of ids) {
      const t = s.tracks.find((x: { track_id: string }) => x.track_id === id);
      t.file = pathOf(t)!.replace(/\.aiff$/, '.mp3');
      Object.assign(t.upgrade, { swap_how: 'new_aiff', swap_safe: true });
    }
    const p = await f.upgrade_preview(ids, 'same_track');
    if (!p.ok || !('ways' in p) || !p.ways) throw new Error('no card');
    expect(p.ways.choice).toBe(false);
    expect(new Set(p.items.flatMap((i) => (i.state === 'planned' && 'what_text' in i ? [i.what_text] : [])))).toEqual(new Set(['New track']));
    const up = await agree(f, ids[0]);
    const lines = [up.cue_text, up.ways.title_text, ...up.ways.options.flatMap((o) => [o.summary_text, ...o.outcomes.map((x) => x.text)])];
    expect(lines.filter((l) => /rekordbox|Relocate/.test(l ?? ''))).toEqual([]);
  });
});

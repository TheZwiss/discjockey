// The batch flows (issue 33 stage B) against the fake bridge, its events on the real events bus: the run-twice guard,
// adopting a batch the window didn't start, a refusal before a start, Again, covers/clear, and the checks flow.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { _resetBridge, api, installBridge } from '../bridge/client';
import { dispatch, onEvent } from '../bridge/events';
import { createFakeBridge } from '../bridge/fake/bridge';
import type { AiffBatchResult, DuplicateItem, DuplicatePair, JobSnap, Todo, TodoItem } from '../bridge/types';
import { answerConfirm, confirmRequest } from '../components/confirm';
import { _resetJobs, waitForJob } from '../stores/jobs';
import { toasts } from '../stores/toasts';
import { failed, problemTitle } from '../bridge/fake/problemWords';
import { artistTitle } from '../format';
import { AiffBatchFlow, AiffFlow, AllowFlow, ChecksFlow, DuplicateFlow, MissingFlow, RemovalFlow, TrashFlow, UpgradeBatchFlow, UpgradeFlow } from './flows.svelte';
import { missingSet } from '../bridge/fake/missingFiles';
import { trashTwelve } from '../bridge/fake/trash';
import type { AiffScope } from '../bridge/types';
import type { RunRow } from './decisionModel';

function setup(scenario = 'upgrade-multi', speed = 400) {
  (globalThis as any).window = new EventTarget();
  _resetBridge();
  _resetJobs();
  toasts.clear();
  const f = createFakeBridge(scenario, { speed, emit: dispatch });
  installBridge(f);
  const s = (f as any)._ctx.s;
  const group = async (key: string) => {
    const t = (await f.todo('all', false)) as Todo & { ok: true };
    return t.groups.find((g) => g.key === key);
  };
  const ready = async (): Promise<TodoItem[]> => (await group('upgrade_ready'))!.items.filter((i) => i.same_track === null);
  return { f, s, group, ready };
}
const name = (i: TodoItem) => artistTitle(i.artist, i.title);
/** What a dry run that would run all of `items` names (the flow needs no more of it to run them). */
const answer = (items: TodoItem[]) => ({ ids: items.map((i) => i.track_id), rev: items.length === 1 ? items[0].rev : null });
const press = (yes: boolean) => {
  const asked: { title: string; body?: string; confirm_label?: string; tone?: string }[] = [];
  const stop = confirmRequest.subscribe((p) => {
    if (!p) return;
    asked.push({ title: p.title, body: p.body, confirm_label: p.confirm_label, tone: p.tone });
    queueMicrotask(() => { stop(); answerConfirm(yes); });
  });
  return asked;
};
const until = async (cond: () => boolean) => {
  for (let i = 0; i < 600 && !cond(); i++) await new Promise((r) => setTimeout(r, 3));
  if (!cond()) throw new Error('the condition never held');
};
const snap = (over: Partial<JobSnap>): JobSnap => ({ id: 'job:00000001', kind: 'upgrade_batch', track_id: null, started: '', running: true,
  stopping: false, last: {}, results: [], finished: null, actions: [], ...over } as JobSnap);

beforeEach(() => { vi.spyOn(console, 'warn').mockImplementation(() => {}); });
afterEach(() => { vi.restoreAllMocks(); answerConfirm(false); delete (globalThis as any).window; });

describe('UpgradeBatchFlow', () => {
  it('a second Replace or Resume while a batch runs does nothing: one call, one listener, one end', async () => {
    const { ready } = setup();
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    const upgrade = vi.spyOn(api, 'upgrade');
    const resume = vi.spyOn(api, 'batch_resume');
    const first = flow.start('same_track', answer(items), items, name);
    await flow.start('same_track', answer(items), items, name);
    await flow.resume(1);
    expect(upgrade).toHaveBeenCalledTimes(1);
    expect(resume).not.toHaveBeenCalled();
    expect(flow.view).toMatchObject({ phase: 'running' });
    await first;
    expect(flow.view).toMatchObject({ phase: 'ended', end: { kind: 'done', done: items.length } });
    // the first run's progress still reached its rows
    expect(flow.view!.rows.filter((r) => r.state === 'done')).toHaveLength(items.length);
  });

  it('adopts a batch the hub runs that it did not start, from its last progress, and ends with all its tracks named', async () => {
    const { f, ready } = setup();
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    flow.know(items.map((i) => [i.track_id, name(i)]));
    const start = await f.upgrade(items.map((i) => i.track_id), 'same_track', null);
    const job_id = (start as { job_id: string }).job_id;
    const last = { batch_id: 1, done: 1, total: items.length, track_id: items[1].track_id, name: `${name(items[1])} - Radio Edit` };
    // a job for one track (track_id set) is that track's own panel's; a sync is no batch; neither is adopted
    flow.adopt(snap({ id: job_id, track_id: items[0].track_id, last: { BatchProgress: last } }));
    flow.adopt(snap({ id: job_id, kind: 'sync' }));
    flow.adopt(snap({ id: job_id, running: false }));
    expect(flow.view).toBeNull();
    flow.adopt(snap({ id: job_id, last: { BatchProgress: last }, stopping: true }));
    expect(flow.view).toMatchObject({ phase: 'running', mode: 'same_track', tracks: null, done: 1, total: items.length, stopping: true,
      now: last.name });
    // an event's name is shown as the engine sends it, also with " - " in the title: adopted, and a live one
    expect(flow.view!.rows).toHaveLength(1);
    expect(flow.view!.rows[0]).toMatchObject({ track_id: items[1].track_id, name: last.name, state: 'now' });
    dispatch({ type: 'BatchProgress', ...last, name: `${name(items[0])} - Live Edit`, track_id: items[0].track_id } as never);
    expect(flow.view!.now).toBe(`${name(items[0])} - Live Edit`);
    // a second adopt while it runs changes nothing
    const view = flow.view;
    flow.adopt(snap({ id: job_id, last: { BatchProgress: last } }));
    expect(flow.view).toBe(view);
    await until(() => flow.view?.phase === 'ended');
    expect(flow.view!.end).toMatchObject({ kind: 'done', done: items.length });
    // every track of the result has a row, named; the ones it had no progress row for from what the page knew
    expect(flow.view!.rows.map((r) => r.track_id).sort()).toEqual(items.map((i) => i.track_id).sort());
    expect(flow.view!.rows.every((r) => r.state === 'done')).toBe(true);
    expect(flow.view!.rows.find((r) => r.track_id === items[1].track_id)!.name).toBe(last.name);
    // it shows for any selection of the group
    expect(flow.covers(['anything'])).toBe(true);
  });

  it('a track the flow has no name for, that passed before the window followed, is listed under its id', async () => {
    const { f, ready } = setup('upgrade-multi', 25);
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    const seen: { track_id: string | null; name: string | null }[] = [];
    const off = onEvent((e) => { if (e.type === 'BatchProgress' && e.track_id) seen.push(e); });
    const { job_id } = (await f.upgrade_all()) as { job_id: string };
    await until(() => seen.length >= 2);
    off();
    const last = seen.at(-1)!;
    flow.adopt(snap({ id: job_id, last: { BatchProgress: { batch_id: 1, done: 1, total: items.length, ...last } } }));
    await until(() => flow.view?.phase === 'ended');
    const rows = flow.view!.rows;
    expect(rows.map((r) => r.track_id).sort()).toEqual(items.map((i) => i.track_id).sort());
    // the first one went by before the flow listened: its id; the ones that came after, by their names
    expect(rows.find((r) => r.track_id === seen[0].track_id)!.name).toBe(seen[0].track_id);
    expect(rows.find((r) => r.track_id === last.track_id)!.name).toBe(last.name);
  });

  it('a refusal before it started clears the view, says why in a toast and keeps the decision', async () => {
    const { f, ready } = setup();
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    const { job_id } = (await f.upgrade_all()) as { job_id: string }; // another write holds the engine
    await flow.start('same_track', answer(items), items, name);
    expect(flow.view).toBeNull();
    expect(get(toasts)).toMatchObject([{ tone: 'problem' }]);
    await waitForJob(job_id); // no job outlives its test
  });

  it('Again only when the end is not resumable; it runs the same call once rekordbox is closed', async () => {
    const { s, ready } = setup('upgrade-rekordbox-open');
    const items = await ready();
    const first = items.find((i) => s.tracks.find((t: any) => t.track_id === i.track_id).upgrade.swap_how === 'new_aiff')!;
    const flow = new UpgradeBatchFlow();
    // one track, rekordbox open before anything ran: the batch is closed, so nothing to resume, but a second try is worth it
    await flow.start('same_track', answer([first]), [first], name);
    expect(flow.view).toMatchObject({ phase: 'ended', end: { kind: 'rekordbox_open', resume: null } });
    expect(flow.view!.again).toBeTypeOf('function');
    s.rekordbox_running = false;
    flow.view!.again!();
    expect(flow.view).toMatchObject({ phase: 'running' });
    await until(() => flow.view?.phase === 'ended');
    expect(flow.view).toMatchObject({ end: { kind: 'done', done: 1 }, again: null });
    // several tracks stopped by rekordbox have a batch to resume: no Again
    s.rekordbox_running = true;
    const rest = items.filter((i) => i !== first);
    await flow.start('same_track', answer(rest), rest, name);
    expect(flow.view!.end).toMatchObject({ kind: 'rekordbox_open', resume: { left: rest.length } });
    expect(flow.view!.again).toBeNull();
  });

  it('Resume names every track of the batch, also those it never had a row for', async () => {
    const { ready, group } = setup('upgrade-multi', 25);
    const items = (await ready()).slice(0, 3);
    const flow = new UpgradeBatchFlow();
    flow.know(items.map((i) => [i.track_id, name(i)]));
    const run = flow.start('same_track', answer(items), items, name);
    await until(() => flow.view!.done >= 1 || flow.view!.now !== null);
    await flow.stop();
    expect(flow.view!.stopping).toBe(true);
    await run;
    expect(flow.view!.end).toMatchObject({ kind: 'stopped' });
    const left = flow.view!.end!.resume!;
    expect(left.left).toBeGreaterThan(0);
    expect((await group('upgrade_ready'))!.stopped).toMatchObject({ batch_id: left.batch_id, left: left.left });
    await flow.resume(left.batch_id);
    expect(flow.view).toMatchObject({ phase: 'ended', tracks: null, end: { kind: 'done' } });
    expect(flow.view!.rows.length).toBeGreaterThanOrEqual(left.left);
    expect(flow.view!.rows.every((r) => r.state === 'done' && !r.name.startsWith('t'))).toBe(true);
  });

  it('the hub answers the list per track while a batch runs: done tracks have left Upgrades ready before its end', async () => {
    const { ready, group } = setup('upgrade-multi', 60);
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    const run = flow.start('same_track', answer(items), items, name);
    await until(() => flow.view!.done >= 1);
    const mid = (await ready()).length;
    expect(flow.view!.phase).toBe('running');
    expect(mid).toBeLessThan(items.length);
    await run;
    expect((await group('rekordbox_check'))!.items.length).toBeGreaterThan(0);
  });

  it('Stop ends a New track list between tracks with the rest planned', async () => {
    const { ready } = setup('upgrade-multi', 25);
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    const run = flow.start('new_track', answer(items), items, name);
    await until(() => flow.view!.now !== null);
    await flow.stop();
    await run;
    expect(flow.view!.end).toMatchObject({ kind: 'stopped' });
    expect(flow.view!.rows.some((r) => r.state === 'waiting')).toBe(true);
    expect(flow.view!.rows.some((r) => r.state === 'done')).toBe(true);
  });

  it('Discard asks the engine\'s question first; a no starts nothing', async () => {
    const { f, ready } = setup();
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    const run = vi.spyOn(api, 'upgrade');
    const real = await f.upgrade_preview(items.map((i) => i.track_id), 'discard') as { ok: true; confirm: any };
    const asked = press(false);
    await flow.discard(items, name);
    expect(asked).toEqual([{ title: real.confirm.title, body: real.confirm.body, confirm_label: 'Discard', tone: 'danger' }]);
    expect(run).not.toHaveBeenCalled();
    expect(flow.view).toBeNull();
  });

  it('Discard runs the songs its answer named, with its rev where it sent one', async () => {
    const { f, ready } = setup();
    const [a, b, c] = await ready();
    const real = f.upgrade_preview.bind(f);
    vi.spyOn(f, 'upgrade_preview').mockImplementation(async (ids, mode, all) => {
      const r = await real(ids, mode, all) as { ok: true; ids: string[] };
      return { ...r, ids: [a.track_id, c.track_id] } as any;
    });
    const run = vi.spyOn(api, 'upgrade');
    const flow = new UpgradeBatchFlow();
    press(true);
    await flow.discard([a, b, c], name);
    expect(run.mock.calls).toEqual([[[a.track_id, c.track_id], 'discard', null]]);
    expect(flow.view).toMatchObject({ phase: 'ended', mode: 'discard', tracks: [a.track_id, c.track_id] });
    expect(flow.view!.rows.map((r) => r.track_id)).toEqual([a.track_id, c.track_id]);
  });

  it('Discard without a question runs nothing and reads the selection again; an unreadable one says why', async () => {
    const { f, ready } = setup();
    const items = await ready();
    const ids = items.map((i) => i.track_id);
    const flow = new UpgradeBatchFlow();
    const run = vi.spyOn(api, 'upgrade');
    const real = f.upgrade_preview.bind(f);
    const preview = vi.spyOn(f, 'upgrade_preview').mockImplementation(async (asked, mode, all) => {
      const r = await real(asked, mode, all) as { ok: true };
      return mode === 'discard' ? { ...r, confirm: null } as any : r as any;
    });
    await flow.previews.read(ids);                     // as the panel does for the songs it shows
    preview.mockClear();
    const asked = press(true);
    await flow.discard(items, name);
    await until(() => flow.previews.value?.phase === 'ready');
    expect([asked, run.mock.calls]).toEqual([[], []]);
    expect(preview.mock.calls.map((c) => c[1])).toEqual(['discard', 'same_track', 'new_track']);
    expect(flow.previews.of(ids)).not.toBeNull();
    preview.mockResolvedValue(failed('crashed', 'It broke.') as any);
    await flow.discard(items, name);
    expect(run).not.toHaveBeenCalled();
    expect(get(toasts)[0]).toMatchObject({ tone: 'problem' });
    expect(flow.view).toBeNull();
  });

  it('Replace sends the answer\'s ids and runs the list\'s rows of those songs, not the whole selection', async () => {
    const { ready } = setup();
    const [a, b, c] = await ready();
    const run = vi.spyOn(api, 'upgrade');
    const flow = new UpgradeBatchFlow();
    await flow.start('new_track', { ids: [a.track_id, c.track_id], rev: null }, [a, b, c], name);
    expect(run.mock.calls).toEqual([[[a.track_id, c.track_id], 'new_track', null]]);
    expect(flow.view!.rows.map((r) => r.track_id)).toEqual([a.track_id, c.track_id]);
    expect(flow.covers([b.track_id])).toBe(false);
  });

  it('Same track for the whole group is Upgrade all; New track never is', async () => {
    const { ready } = setup();
    const items = await ready();
    const all = vi.spyOn(api, 'upgrade_all');
    const some = vi.spyOn(api, 'upgrade');
    await new UpgradeBatchFlow().start('same_track', answer(items), items, name, true);
    expect([all.mock.calls.length, some.mock.calls.length]).toEqual([1, 0]);
    await new UpgradeBatchFlow().start('new_track', answer(items), items, name, true);
    expect([all.mock.calls.length, some.mock.calls.length]).toEqual([1, 1]);
  });

  it('the dry run reads both ways at once for the songs asked', async () => {
    const { ready } = setup();
    const ids = (await ready()).map((i) => i.track_id);
    const preview = vi.spyOn(api, 'upgrade_preview');
    const flow = new UpgradeBatchFlow();
    await flow.previews.read(ids);
    expect(preview.mock.calls).toEqual([[ids, 'same_track'], [ids, 'new_track']]);
    expect(flow.previews.of(ids)).toMatchObject({ phase: 'ready', same_track: { mode: 'same_track' },
      new_track: { mode: 'new_track' } });
  });

  it('a finished run makes a watched dry run read again: nothing from before it stays', async () => {
    const { ready } = setup();
    const items = await ready();
    const ids = items.map((i) => i.track_id);
    const flow = new UpgradeBatchFlow();
    const preview = vi.spyOn(api, 'upgrade_preview');
    const stop = flow.previews.watch(ids);
    await until(() => flow.previews.value?.phase === 'ready');
    preview.mockClear();
    await flow.start('same_track', answer(items), items, name);
    await until(() => preview.mock.calls.length > 0 && flow.previews.value?.phase === 'ready');
    // the songs have been replaced: the new answer says so
    expect(flow.previews.value!.same_track!.ids).toEqual([]);
    stop();
  });

  it('covers: a batch started for tracks shows for a selection with one of them; clear keeps a running view', async () => {
    const { ready } = setup();
    const items = await ready();
    const flow = new UpgradeBatchFlow();
    expect(flow.covers([items[0].track_id])).toBe(false);
    const run = flow.start('same_track', answer(items.slice(0, 2)), items.slice(0, 2), name);
    expect(flow.covers([items[0].track_id, 'x'])).toBe(true);
    expect(flow.covers(['x'])).toBe(false);
    flow.clear();
    expect(flow.view).toMatchObject({ phase: 'running' });
    await run;
    expect(flow.view).toMatchObject({ phase: 'ended' });
    flow.clear();
    expect(flow.view).toBeNull();
    expect(flow.covers([items[0].track_id])).toBe(false);
  });
});

describe('ChecksFlow', () => {
  async function withChecks() {
    const env = setup();
    const items = (await env.ready()).slice(0, 2);
    const done = await env.f.upgrade(items.map((i) => i.track_id), 'same_track', null);
    await waitForJob((done as { job_id: string }).job_id);
    const checks = (await env.group('rekordbox_check'))!.items.flatMap((i) => (i as any).batch?.tracks ?? [i]) as TodoItem[];
    return { ...env, checks };
  }
  /** answers the next confirm with yes */
  const yes = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(true); }); }); };

  it('Done runs once while it works', async () => {
    const { checks } = await withChecks();
    const flow = new ChecksFlow();
    const call = vi.spyOn(api, 'rekordbox_checked');
    const first = flow.checked(checks.map((t) => t.track_id));
    expect(flow.busy).toBe('done');
    await flow.checked(checks.map((t) => t.track_id));
    await first;
    expect(call).toHaveBeenCalledTimes(1);
    expect(flow.busy).toBeNull();
    await flow.checked([]);
    expect(call).toHaveBeenCalledTimes(1);
  });

  it('a refused undo keeps its words until the next pick; follow starts over only for a new key', async () => {
    const { checks, s } = await withChecks();
    const flow = new ChecksFlow();
    s.undoRefuse = { [checks[0].track_id]: 'the file changed since' };
    flow.follow('a');
    yes();
    await flow.undo(checks.map((t) => t.track_id));
    expect(flow.busy).toBeNull();
    expect(flow.problem).toMatchObject({ rows: { [checks[0].track_id]: 'The file changed since' } });
    flow.follow('a');
    expect(flow.problem).not.toBeNull();
    flow.follow('b');
    expect(flow.problem).toBeNull();
  });

  it('does not undo when the question is answered no, and onact fires as an action starts', async () => {
    const { checks } = await withChecks();
    const onact = vi.fn();
    const flow = new ChecksFlow({ onact });
    const call = vi.spyOn(api, 'undo_upgrade');
    const no = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(false); }); }); };
    no();
    await flow.undo(checks.map((t) => t.track_id));
    expect(call).not.toHaveBeenCalled();
    expect(onact).not.toHaveBeenCalled();
    await flow.checked(checks.map((t) => t.track_id));
    expect(onact).toHaveBeenCalledTimes(1);
  });
});

describe('Undo asks the engine first (`undo_upgrade_preview`)', () => {
  const withChecks = async () => {
    const env = setup('todo:check-batch', 1000);
    const batch = (await env.group('rekordbox_check'))!.items.find((i) => i.batch)!;
    return { ...env, ids: batch.batch!.tracks.map((t) => t.track_id) };
  };
  /** The fake's own answer for `ids`, with `over` in place: what the preview says, and the two calls spied on. */
  const answered = async (f: ReturnType<typeof setup>['f'], ids: string[], over: Record<string, unknown> = {}) => {
    const real = await f.undo_upgrade_preview(ids) as Extract<Awaited<ReturnType<typeof api.undo_upgrade_preview>>, { ok: true }>;
    const sent = { ...real, ...over };
    return { sent, preview: vi.spyOn(api, 'undo_upgrade_preview').mockResolvedValue(sent), run: vi.spyOn(api, 'undo_upgrade') };
  };
  /** Every question the dialog got, whole, each answered `yes`. */
  const dialog = (yes: boolean) => {
    const got: Record<string, unknown>[] = [];
    const stop = confirmRequest.subscribe((p) => {
      if (!p) return;
      const { resolve: _resolve, ...question } = p;
      got.push(question);
      queueMicrotask(() => answerConfirm(yes));
    });
    return { got, stop };
  };
  const words = { title: 'Sent title', body: 'Sent body', confirm_label: 'Sent label', tone: 'primary' as const };

  it('the dialog gets the question as sent; Cancel runs nothing; a yes runs over the songs it was read for', async () => {
    const { f, ids } = await withChecks();
    const { preview, run } = await answered(f, ids, { confirm: words });
    const onact = vi.fn();
    const flow = new ChecksFlow({ onact });
    const no = dialog(false);
    await flow.undo(ids);
    no.stop();
    expect(no.got).toEqual([words]);
    expect(run).not.toHaveBeenCalled();
    expect(onact).not.toHaveBeenCalled();
    const yes = dialog(true);
    await flow.undo(ids);
    yes.stop();
    expect(preview.mock.calls).toEqual([[ids], [ids]]);
    expect(run.mock.calls).toEqual([[ids]]);
    expect(onact).toHaveBeenCalledTimes(1);
  });

  it('a row\'s undo asks about its one song, and so does the single card\'s', async () => {
    const { f, ids } = await withChecks();
    const { preview, run } = await answered(f, [ids[0]], { confirm: words });
    const q = dialog(false);
    await new ChecksFlow().undo([ids[0]], true);
    await new UpgradeFlow().undo(ids[0]);
    q.stop();
    expect(preview.mock.calls).toEqual([[[ids[0]]], [[ids[0]]]]);
    expect(q.got).toEqual([words, words]);
    expect(run).not.toHaveBeenCalled();
  });

  it('without a question nothing is asked or run, and why_text stands where a refusal stands', async () => {
    const { f, ids } = await withChecks();
    const { run } = await answered(f, ids, { confirm: null, why_text: 'Sent why.' });
    const onact = vi.fn();
    const q = dialog(true);
    const checks = new ChecksFlow({ onact });
    await checks.undo(ids);
    expect(checks.problem).toEqual({ line: 'Sent why.', rows: {}, tone: 'warn', track: null });
    expect(checks.busy).toBeNull();
    const single = new UpgradeFlow({ onact });
    await single.undo(ids[0]);
    expect(single.undoProblem).toBe('Sent why.');
    expect(single.busy).toBeNull();
    q.stop();
    expect(q.got).toEqual([]);
    expect(run).not.toHaveBeenCalled();
    expect(onact).not.toHaveBeenCalled();
  });

  it('a second press while the question is read asks once', async () => {
    const { f, ids } = await withChecks();
    const { preview } = await answered(f, ids);
    const q = dialog(false);
    const checks = new ChecksFlow();
    await Promise.all([checks.undo(ids), checks.undo(ids), checks.undo([ids[0]], true)]);
    const single = new UpgradeFlow();
    await Promise.all([single.undo(ids[0]), single.undo(ids[0])]);
    expect(preview.mock.calls).toEqual([[ids], [[ids[0]]]]);
    expect(q.got).toHaveLength(2);
    await checks.undo(ids);                     // the answer given, the next press asks again
    q.stop();
    expect(preview).toHaveBeenCalledTimes(3);
  });

  it('a question read for a panel that has moved on, or past a Done, is not asked', async () => {
    const { f, ids } = await withChecks();
    const { run } = await answered(f, ids);
    const q = dialog(true);
    const checks = new ChecksFlow();
    checks.follow('a');
    const moved = checks.undo(ids);
    checks.follow('b');
    await moved;
    const done = checks.undo(ids);
    await checks.checked(ids);
    await done;
    const single = new UpgradeFlow();
    single.follow(ids[0]);
    const other = single.undo(ids[0]);
    single.follow(ids[1]);
    await other;
    const after = single.undo(ids[1]);
    await single.checked(ids[1]);
    await after;
    q.stop();
    expect(q.got).toEqual([]);
    expect(run).not.toHaveBeenCalled();
  });

  it('a question that can\'t be read says its message, and nothing is asked or run', async () => {
    const { ids } = await withChecks();
    const preview = vi.spyOn(api, 'undo_upgrade_preview').mockResolvedValueOnce(failed('busy', 'Wait.') as any);
    const run = vi.spyOn(api, 'undo_upgrade');
    const q = dialog(true);
    await new ChecksFlow().undo(ids);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('busy', null, null), body: 'Wait.' }]);
    toasts.clear();
    preview.mockRejectedValueOnce(new Error('gone'));
    await new UpgradeFlow().undo(ids[0]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('crashed', null, null) }]);
    q.stop();
    expect(q.got).toEqual([]);
    expect(run).not.toHaveBeenCalled();
  });
});

describe('AiffFlow (Convert and Give it its clean name for one track)', () => {
  it('runs Convert from the Library, shows the button busy meanwhile and ends without a problem; a second press does nothing', async () => {
    setup('library:aiff-flac', 1000);
    const convert = vi.spyOn(api, 'convert');
    const flow = new AiffFlow();
    const first = flow.run('own:1', 'convert');
    expect(flow.busy).toBe(true);
    await flow.run('own:1', 'convert');
    await first;
    expect(convert).toHaveBeenCalledTimes(1);
    expect(convert).toHaveBeenCalledWith(['own:1'], 'library');
    expect([flow.busy, flow.problem]).toEqual([false, null]);
  });
  it('a Rename calls rename, a To-do flow says todo as the origin', async () => {
    setup('library:aiff-rename', 1000);
    const rename = vi.spyOn(api, 'rename');
    const flow = new AiffFlow({ origin: 'todo' });
    await flow.run('own:7', 'rename');
    expect(rename).toHaveBeenCalledWith(['own:7']);
    const convert = vi.spyOn(api, 'convert');
    await flow.run('own:1', 'convert');
    expect(convert).toHaveBeenCalledWith(['own:1'], 'todo');
  });
  it('calls onact as the job starts, so the page keeps the track in view', async () => {
    setup('library:aiff-flac', 1000);
    const onact = vi.fn();
    await new AiffFlow({ onact }).run('own:1', 'convert');
    expect(onact).toHaveBeenCalledTimes(1);
  });
  it('rekordbox open: the refusal stays as the card\'s problem, no toast, until the next track', async () => {
    setup('library:aiff-rekordbox-open', 1000);
    const flow = new AiffFlow();
    await flow.run('own:1', 'convert');
    expect(flow.problem).toMatch(/^rekordbox is open\. Quit rekordbox/);
    expect(get(toasts)).toEqual([]);
    flow.follow('own:2');
    expect(flow.problem).toBeNull();
  });
  it('asks rekordbox when it attaches and when the window gets focus back; detaching stops it', async () => {
    const { s } = setup('library:aiff-flac', 1000);
    const flow = new AiffFlow();
    expect(flow.rekordbox).toBeNull();
    const off = flow.attach();
    await until(() => flow.rekordbox !== null);
    expect(flow.rekordbox).toEqual({ state: 'ready', running: false });
    s.rekordbox_running = true;
    window.dispatchEvent(new Event('focus'));
    await until(() => flow.rekordbox?.running === true);
    off();
    s.rekordbox_running = false;
    window.dispatchEvent(new Event('focus'));
    await new Promise((r) => setTimeout(r, 20));
    expect(flow.rekordbox?.running).toBe(true);
  });
});

describe('AiffBatchFlow (Make all lossless files AIFF, a selection\'s Convert, the CDJ group)', () => {
  const VIEW: AiffScope = { kind: 'lossless', view: 'folder', key: '/Volumes/Example Drive/Music' };
  const rowsOf = (flow: AiffBatchFlow): RunRow[] => flow.read!.plan!.items.map((i) => ({ track_id: i.track, name: i.name,
    sub: i.kind, cover_url: null, state: 'waiting', text: null }));

  it('reads the plan of its scope; a read again of the same scope keeps the plan on screen, a new scope starts over', async () => {
    setup('library:aiff-view', 1000);
    const flow = new AiffBatchFlow();
    const first = flow.load(VIEW);
    expect(flow.read).toMatchObject({ phase: 'loading', plan: null });
    await first;
    expect(flow.read).toMatchObject({ phase: 'ready', key: 'lossless:folder:/Volumes/Example Drive/Music' });
    expect(flow.read!.plan!.total).toBeGreaterThan(8);
    const plan = flow.read!.plan;
    const again = flow.load(VIEW);
    expect(flow.read).toMatchObject({ phase: 'loading', plan });
    await again;
    void flow.load({ kind: 'tracks', tracks: ['own:1', 'own:2'] });
    expect(flow.read).toMatchObject({ phase: 'loading', plan: null });
  });

  it('only the newest read is kept, and a refused read keeps its words', async () => {
    setup('library:aiff-view', 1000);
    const flow = new AiffBatchFlow();
    const a = flow.load(VIEW);
    const b = flow.load({ kind: 'tracks', tracks: ['own:1', 'own:7'] });
    await Promise.all([a, b]);
    expect(flow.read).toMatchObject({ phase: 'ready', key: 'tracks:own:1|own:7' });
    await flow.load({ kind: 'lossless', view: 'nowhere' as 'all', key: null });
    expect(flow.read).toMatchObject({ phase: 'error', plan: null, message: "That isn't a set of files Discjockey can make AIFF." });
  });

  it('Make all runs make_aiff for the view and ends with every file done', async () => {
    setup('library:aiff-view', 1000);
    const make = vi.spyOn(api, 'make_aiff');
    const flow = new AiffBatchFlow();
    await flow.load(VIEW);
    const rows = rowsOf(flow);
    const run = flow.start(VIEW, rows, false);
    expect(flow.view).toMatchObject({ phase: 'running', scope: 'lossless:folder:/Volumes/Example Drive/Music', total: rows.length });
    await flow.start(VIEW, rows, false); // a second press while it runs does nothing
    await run;
    expect(make).toHaveBeenCalledTimes(1);
    expect(make).toHaveBeenCalledWith(VIEW);
    expect(flow.view).toMatchObject({ phase: 'ended', end: { kind: 'done', done: rows.length }, again: null });
    expect(flow.view!.rows.every((r) => r.state === 'done')).toBe(true);
    expect(flow.covers(VIEW)).toBe(true);
    expect(flow.covers({ kind: 'cdj' })).toBe(false);
    flow.clear();
    expect(flow.view).toBeNull();
  });

  it('a selection runs convert with its origin; the songs it leaves out come back named, with their reasons', async () => {
    setup('library:aiff-selection', 1000);
    const convert = vi.spyOn(api, 'convert');
    const flow = new AiffBatchFlow();
    const scope: AiffScope = { kind: 'tracks', tracks: ['own:1', 'own:5', 'own:6', 'own:7', 'own:8', 'own:16'] };
    await flow.load(scope);
    expect(flow.read!.plan!.skipped.map((l) => l.track)).toEqual(['own:8', 'own:16']);
    await flow.start(scope, rowsOf(flow), false, 'todo');
    expect(convert).toHaveBeenCalledWith(scope.tracks, 'todo');
    const left = flow.view!.rows.filter((r) => r.state === 'skipped');
    expect(left.map((r) => r.track_id).sort()).toEqual(['own:16', 'own:8']);
    // named from the plan, the reason as the engine says it
    expect(left.every((r) => r.name !== r.track_id && !!r.text)).toBe(true);
  });

  it('a file skipped mid-way stays with its reason; the rest are made', async () => {
    setup('library:aiff-panel-ended', 1000);
    const flow = new AiffBatchFlow();
    await flow.load(VIEW);
    await flow.start(VIEW, rowsOf(flow), false);
    const skipped = flow.view!.rows.filter((r) => r.state === 'skipped');
    expect(skipped.map((r) => r.track_id)).toEqual(['own:6']);
    expect(skipped[0].text).toMatch(/^Discjockey couldn't line the new file up/);
    expect(flow.view!.end).toMatchObject({ kind: 'done', done: flow.view!.rows.length - 1 });
  });

  it('nothing to change ends refused with the engine\'s words', async () => {
    setup('library:aiff-view-empty', 1000);
    const flow = new AiffBatchFlow();
    await flow.start(VIEW, [], false);
    expect(flow.view).toMatchObject({ phase: 'ended', end: { kind: 'refused', message: 'Nothing to change: these are clean AIFFs already.' } });
  });

  it('Stop ends it between files with Resume · k left, and Resume runs the stopped batch', async () => {
    setup('library:aiff-panel-running', 100);
    const flow = new AiffBatchFlow();
    await flow.load(VIEW);
    const run = flow.start(VIEW, rowsOf(flow), false);
    await until(() => (flow.view?.done ?? 0) >= 1);
    await flow.stop();
    await run;
    const end = flow.view!.end!;
    expect(end.kind).toBe('stopped');
    expect(end.resume!.left).toBeGreaterThan(0);
    expect(flow.view!.rows.some((r) => r.state === 'waiting')).toBe(true);
    const resume = vi.spyOn(api, 'batch_resume');
    const again = flow.resume(end.resume!.batch_id);
    expect(flow.view).toMatchObject({ phase: 'running', scope: null });
    await again;
    expect(resume).toHaveBeenCalledWith(end.resume!.batch_id);
    expect(flow.view!.end).toMatchObject({ kind: 'done' });
    // a Resume shows for any scope's panel
    expect(flow.covers({ kind: 'cdj' })).toBe(true);
  });

  it('rekordbox open: the batch stops before the first file, with design §8\'s words and Resume', async () => {
    setup('library:aiff-rekordbox-open', 1000);
    const flow = new AiffBatchFlow();
    await flow.load(VIEW);
    await flow.start(VIEW, rowsOf(flow), false);
    expect(flow.view!.end).toMatchObject({ kind: 'rekordbox_open', done: 0 });
    expect(flow.view!.end!.resume).not.toBeNull();
  });

  it('a refusal before it started clears the view and says why in a toast', async () => {
    const { f } = setup('library:aiff-view', 1000);
    const flow = new AiffBatchFlow();
    const { job_id } = (await f.make_aiff(VIEW)) as { job_id: string }; // another write holds the engine
    await flow.start(VIEW, [], false);
    expect(flow.view).toBeNull();
    expect(get(toasts)).toMatchObject([{ tone: 'problem' }]);
    await waitForJob(job_id);
  });

  it('adopts an aiff_batch for several files and a resume of a Convert batch; never one file\'s job', async () => {
    const { f } = setup('library:aiff-panel-stopped', 1000);
    const flow = new AiffBatchFlow();
    const ups = new UpgradeBatchFlow();
    flow.adopt(snap({ id: 'job:00000009', kind: 'aiff_batch', track_id: 'own:1' }));
    flow.adopt(snap({ id: 'job:00000009', kind: 'aiff_batch', running: false }));
    flow.adopt(snap({ id: 'job:00000009', kind: 'batch_resume', batch_kind: 'convert', track_id: 'own:1' }));
    expect(flow.view).toBeNull();
    // a Resume this flow starts is its own, on the live job and on a reload alike: the upgrade flow, asked to follow
    // the hub's job (its snapshot says `convert`), leaves it alone
    const batch = (await f.library('folder', '/Volumes/Example Drive/Music', '', 'all', null) as { aiff_stopped: { batch_id: number } }).aiff_stopped;
    const resume = vi.spyOn(api, 'batch_resume');
    const run = flow.resume(batch.batch_id);
    const jobId = ((await resume.mock.results[0].value) as { job_id: string }).job_id;
    const live = ((await f.job_status()) as { job: JobSnap }).job;
    expect(live).toMatchObject({ id: jobId, kind: 'batch_resume', batch_kind: 'convert' });
    ups.adopt(live);
    expect(ups.view).toBeNull();
    await run;
    // a running aiff_batch the window didn't start is followed to its end
    const start = await f.make_aiff(VIEW);
    flow.clear();
    flow.adopt(snap({ id: (start as { job_id: string }).job_id, kind: 'aiff_batch' }));
    expect(flow.view).toMatchObject({ phase: 'running', scope: null });
    await until(() => flow.view?.phase === 'ended');
    expect(flow.view!.end).toMatchObject({ kind: 'done' });
  });
});

describe('a resumed batch is followed by its batch kind after a reload', () => {
  const resumed = async (scenario: string): Promise<{ f: ReturnType<typeof setup>['f']; snap: JobSnap }> => {
    const { f, ready } = setup(scenario, scenario === 'upgrade-multi' ? 60 : 1000);
    let id: string;
    if (scenario === 'upgrade-multi') {
      const ids = (await ready()).map((i) => i.track_id).slice(0, 3);
      const start = (await f.upgrade(ids, 'same_track', null)) as { job_id: string };
      let progressed = false;
      const off = onEvent((e) => { if (e.type === 'BatchProgress') progressed = true; });
      await until(() => progressed);
      off();
      await f.stop();
      await waitForJob(start.job_id);
      const t = (await f.todo('all', false)) as Todo & { ok: true };
      const stopped = t.groups.find((g) => g.key === 'upgrade_ready')!.stopped!;
      id = ((await f.batch_resume(stopped.batch_id)) as { job_id: string }).job_id;
    } else {
      const batch = (await f.library('folder', '/Volumes/Example Drive/Music', '', 'all', null) as { aiff_stopped: { batch_id: number } }).aiff_stopped;
      id = ((await f.batch_resume(batch.batch_id)) as { job_id: string }).job_id;
    }
    const job = ((await f.job_status()) as { job: JobSnap }).job;
    expect(job).toMatchObject({ id, kind: 'batch_resume', running: true });
    return { f, snap: job };
  };

  it('Same track\'s resume is the upgrade flow\'s, never the AIFF batch flow\'s', async () => {
    const { snap: job } = await resumed('upgrade-multi');
    expect(job.batch_kind).toBe('upgrade');
    const aiff = new AiffBatchFlow();
    const ups = new UpgradeBatchFlow();
    aiff.adopt(job);
    expect(aiff.view).toBeNull();
    ups.adopt(job);
    expect(ups.view).toMatchObject({ phase: 'running', mode: 'same_track' });
    await until(() => ups.view?.phase === 'ended');
  });

  it('a Convert batch\'s resume is the AIFF batch flow\'s, never the upgrade flow\'s', async () => {
    const { snap: job } = await resumed('library:aiff-panel-stopped');
    expect(job.batch_kind).toBe('convert');
    const aiff = new AiffBatchFlow();
    const ups = new UpgradeBatchFlow();
    ups.adopt(job);
    expect(ups.view).toBeNull();
    aiff.adopt(job);
    expect(aiff.view).toMatchObject({ phase: 'running', scope: null });
    await until(() => aiff.view?.phase === 'ended');
  });

  it('a mixed batch is the AIFF batch flow\'s; a resume with no known kind is neither\'s', () => {
    const aiff = new AiffBatchFlow();
    const ups = new UpgradeBatchFlow();
    for (const batch_kind of [null, undefined]) {
      const job = snap({ id: 'job:00000009', kind: 'batch_resume', batch_kind });
      aiff.adopt(job);
      ups.adopt(job);
    }
    expect([aiff.view, ups.view]).toEqual([null, null]);
    ups.adopt(snap({ id: 'job:00000009', kind: 'batch_resume', batch_kind: 'mixed' }));
    expect(ups.view).toBeNull();
    // the job kinds that say whose they are need no batch kind
    ups.adopt(snap({ id: 'job:00000009', kind: 'upgrade_discard', batch_kind: null }));
    expect(ups.view).toMatchObject({ phase: 'running', mode: 'discard' });
  });
});

describe('Undo of a Convert and a clean name (issue 33 stage D §6.3)', () => {
  const yes = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(true); }); }); };
  const asked = () => { let title = ''; const stop = confirmRequest.subscribe((p) => { if (p) { title = p.title; queueMicrotask(() => { stop(); answerConfirm(true); }); } }); return () => title; };
  it('the toast is the engine\'s words, the question is a Convert\'s own', async () => {
    const { group } = setup('todo:check-converted', 1000);
    const one = (await group('rekordbox_check'))!.items.find((i) => i.track_id === 'own:13')!;
    expect(one.check!.reason).toBe('converted');
    const flow = new ChecksFlow();
    const title = asked();
    await flow.undo(['own:13'], true);
    expect(title()).toBe('Undo the conversion?');
    expect(get(toasts)).toMatchObject([{ tone: 'success', title: 'Conversion undone. Your old file is back.' }]);
  });
  it('several converts ask by count and say the engine\'s words for several', async () => {
    const { group } = setup('todo:check-convert-batch', 1000);
    const batch = (await group('rekordbox_check'))!.items.find((i) => i.batch)!;
    const tracks = batch.batch!.tracks;
    const flow = new ChecksFlow();
    const title = asked();
    await flow.undo(tracks.map((t) => t.track_id));
    expect(title()).toBe('Undo 3 conversions?');
    expect(get(toasts)).toMatchObject([{ tone: 'success', title: 'Undone. Your old files are back.' }]);
  });
  it('the single card\'s undo (UpgradeFlow) toasts the same words', async () => {
    const { group } = setup('todo:check-renamed', 1000);
    await group('rekordbox_check');
    yes();
    await new UpgradeFlow().undo('own:7');
    expect(get(toasts)).toMatchObject([{ tone: 'success', title: 'Clean name undone. Your old name is back.' }]);
  });
});

describe('UpgradeFlow', () => {
  it("runs the card's own way until a pick, then the pick, and another song starts over", () => {
    const both = { choice: true, way: 'same_track' as const };
    const flow = new UpgradeFlow();
    flow.follow('t1');
    expect(flow.way(both)).toBe('same_track');
    flow.picked = 'new_track';
    expect(flow.way(both)).toBe('new_track');
    flow.follow('t1');                                  // the same song, read again: the pick stays
    expect(flow.way(both)).toBe('new_track');
    flow.follow('t2');
    expect([flow.picked, flow.way(both)]).toEqual([null, 'same_track']);
  });
  it('runs the one way offered when a card loses its choice after a pick', () => {
    const flow = new UpgradeFlow();
    flow.picked = 'new_track';
    expect(flow.way({ choice: false, way: 'same_track' })).toBe('same_track');
  });
  it('the single card\'s Discard asks the engine\'s question for its one song; a no runs nothing', async () => {
    const { f, ready } = setup();
    const [a] = await ready();
    const run = vi.spyOn(api, 'upgrade');
    const preview = vi.spyOn(f, 'upgrade_preview');
    const asked = press(false);
    await new UpgradeFlow().upgrade(a.track_id, 'discard', a.rev);
    expect(preview.mock.calls).toEqual([[[a.track_id], 'discard']]);
    expect(asked).toEqual([{ title: 'Throw away the new version?',
      body: 'Your current file stays. This version is not offered again.', confirm_label: 'Discard', tone: 'danger' }]);
    expect(run).not.toHaveBeenCalled();
    press(true);
    await new UpgradeFlow().upgrade(a.track_id, 'discard', a.rev);
    expect(run.mock.calls).toEqual([[[a.track_id], 'discard', null, a.rev]]);
  });

  it("the single card's Replace sends the bridge's word for each way and the job ends ok", async () => {
    const { ready } = setup();
    const [a, b] = await ready();
    const spy = vi.spyOn(api, 'upgrade');
    await new UpgradeFlow().upgrade(a.track_id, 'same_track');
    expect(spy).toHaveBeenLastCalledWith([a.track_id], 'same_track', null, null);
    expect(get(toasts)).toMatchObject([{ tone: 'success' }]);
    toasts.clear();
    await new UpgradeFlow().upgrade(b.track_id, 'new_track');
    expect(spy).toHaveBeenLastCalledWith([b.track_id], 'new_track', null, null);
    expect(get(toasts)).toMatchObject([{ tone: 'success' }]);
  });
});

describe('the writes send the rev of the row they act on', () => {
  it("a one-track upgrade's arguments are exactly [[id], mode, null, rev]; a two-track one sends no rev", async () => {
    const { ready } = setup();
    const [a, b, c] = await ready();
    expect(a.rev).toMatch(/^[0-9a-f]{10}$/);
    const spy = vi.spyOn(api, 'upgrade');
    await new UpgradeFlow().upgrade(a.track_id, 'same_track', a.rev);
    expect(spy.mock.lastCall).toEqual([[a.track_id], 'same_track', null, a.rev]);
    spy.mockResolvedValue(failed('refused', 'Not now.'));  // the batch flow's own run is not under test
    const one = new UpgradeBatchFlow();
    await one.previews.read([b.track_id]);
    expect(one.previews.value!.same_track!.rev).toBe(b.rev);
    await one.start('same_track', one.previews.value!.same_track!, [b], name);
    expect(spy.mock.lastCall).toEqual([[b.track_id], 'same_track', null, b.rev]);
    const two = new UpgradeBatchFlow();
    await two.previews.read([b.track_id, c.track_id]);
    await two.start('same_track', two.previews.value!.same_track!, [b, c], name);
    expect(spy.mock.lastCall).toEqual([[b.track_id, c.track_id], 'same_track', null]);
  });
});

describe('MissingFlow (Download again and Don\'t want it, issues 43 and 51)', () => {
  const yes = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(true); }); }); };
  const no = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(false); }); }); };
  const env = () => {
    const e = setup('missing_files');
    return { ...e, ids: missingSet(e.s)! };
  };
  const titles = () => get(toasts).map((t) => t.title);

  it('Download again runs at once with no question; the song leaves the group and its words are a toast', async () => {
    const { group, ids } = env();
    const onact = vi.fn();
    const flow = new MissingFlow({ onact });
    const call = vi.spyOn(api, 'missing_files');
    const before = (await group('missing_file'))!.items.length;
    const run = flow.downloadAgain([ids.plain]);
    expect(flow.busy).toBe('download_again');
    await run;
    expect(call).toHaveBeenCalledWith([ids.plain], 'download_again');
    expect(onact).toHaveBeenCalledTimes(1);
    expect(flow.busy).toBeNull();
    expect(flow.ended).toBeNull();   // one song: a toast, no panel phase
    expect(titles()).toEqual(['1 song downloads again at your next sync.']);
    expect((await group('missing_file'))!.items).toHaveLength(before - 1);
  });

  it('a second press while it runs, and an empty list, do nothing', async () => {
    const { ids } = env();
    const flow = new MissingFlow();
    const call = vi.spyOn(api, 'missing_files');
    const first = flow.downloadAgain([ids.plain]);
    await flow.downloadAgain([ids.parked]);
    await flow.dontWant([ids.own]);
    await first;
    await flow.downloadAgain([]);
    expect(call).toHaveBeenCalledTimes(1);
  });

  it('Don\'t want it asks first (singular words), and a no changes nothing', async () => {
    const { ids, s } = env();
    const onact = vi.fn();
    const flow = new MissingFlow({ onact });
    const call = vi.spyOn(api, 'missing_files');
    no();
    await flow.dontWant([ids.own]);
    expect(call).not.toHaveBeenCalled();
    expect(onact).not.toHaveBeenCalled();
    expect(s.tracks.some((t: any) => t.track_id === ids.own)).toBe(true);
    let asked = '';
    const stop = confirmRequest.subscribe((p) => { if (p) { asked = `${p.title}|${p.confirm_label}|${p.tone}`; queueMicrotask(() => { stop(); answerConfirm(true); }); } });
    await flow.dontWant([ids.own]);
    expect(asked).toBe('Don\'t want this song?|Don\'t want it|danger');   // the engine's words, asked for at the press
    expect(call).toHaveBeenCalledWith([ids.own], 'dont_want');
    expect(onact).toHaveBeenCalledTimes(1);
    expect(s.tracks.some((t: any) => t.track_id === ids.own)).toBe(false);
    expect(titles()).toEqual(['Forgot 1 song.']);
  });

  it('the panel reads the engine\'s previews once per action, the newest read wins, and the press asks with the engine\'s question', async () => {
    const { ids, s } = env();
    const flow = new MissingFlow();
    const preview = vi.spyOn(api, 'missing_files_preview');
    const call = vi.spyOn(api, 'missing_files');
    await flow.previews.read([ids.own, ids.ownParked, ids.ownCheck]);
    expect(preview.mock.calls.map((c) => c[1]).sort()).toEqual(['dont_want', 'download_again']);
    expect(flow.previews.value).toMatchObject({ phase: 'ready', ids: [ids.own, ids.ownParked, ids.ownCheck] });
    const rm = flow.previews.value!.dont_want!;
    expect([rm.button, rm.confirm?.title]).toEqual(['Don\'t want it · 2…', 'Don\'t want these 2 songs?']);
    // an older read that answers last is dropped
    const slow = flow.previews.read([ids.own]);
    await flow.previews.read([ids.ownParked, ids.own]);
    await slow;
    expect(flow.previews.value!.ids).toEqual([ids.ownParked, ids.own]);
    // the press: the engine's question (the panel hands over the one it read), the songs that will run
    await flow.previews.read([ids.own, ids.ownParked, ids.ownCheck]);
    const ok = flow.previews.value!.dont_want!;
    let asked = '';
    const stop = confirmRequest.subscribe((p) => { if (p) { asked = `${p.title}|${p.confirm_label}|${p.tone}`; queueMicrotask(() => { stop(); answerConfirm(true); }); } });
    preview.mockClear();
    await flow.dontWant(ok.ids, { panel: true, confirm: ok.confirm });
    expect(asked).toBe('Don\'t want these 2 songs?|Don\'t want it|danger');
    expect(preview).not.toHaveBeenCalled();                // it asked nothing more: the question came with the panel
    expect(call).toHaveBeenCalledWith([ids.own, ids.ownParked], 'dont_want');
    expect(flow.ended).toMatchObject({ action: 'dont_want', words: 'Forgot 2 songs.', done: [ids.own, ids.ownParked], n_skipped: 0 });
    expect(s.tracks.some((t: any) => t.track_id === ids.ownCheck)).toBe(true);
    expect(titles()).toEqual([]);   // the panel says it, no toast
    flow.clear();
    expect(flow.ended).toBeNull();
  });

  it('where it was pressed decides where the words go: the panel keeps them, a single press says them as a toast', async () => {
    const { ids } = env();
    const flow = new MissingFlow();
    // one song, pressed in the panel (a selection narrowed to one by ×): the end stays in the panel
    await flow.downloadAgain([ids.plain], { panel: true });
    expect(flow.ended).toMatchObject({ action: 'download_again', words: '1 song downloads again at your next sync.', done: [ids.plain] });
    expect(titles()).toEqual([]);
    flow.clear();
    // several songs, pressed from the details' button: a toast, no panel phase
    await flow.downloadAgain([ids.parked, ids.plain]);
    expect(flow.ended).toBeNull();
    expect(get(toasts).length).toBe(1);
  });

  it('the panel keeps the job\'s result, which names each skipped song with the engine\'s reason', async () => {
    const { ids, s } = env();
    const flow = new MissingFlow();
    const skipped = s.tracks.find((t: any) => t.track_id === ids.ownCheck);
    yes();
    await flow.dontWant([ids.own, ids.ownCheck], { panel: true, confirm: { title: 'Don\'t want these 2 songs?', body: 'x', confirm_label: 'Don\'t want it', tone: 'danger' } });
    expect(flow.ended).toMatchObject({ action: 'dont_want', words: 'Forgot 1 song; 1 is skipped.', done: [ids.own], n_skipped: 1 });
    expect(flow.ended!.results.filter((r) => r.state === 'skipped')).toMatchObject([{ track_id: ids.ownCheck,
      name: artistTitle(skipped.artist, skipped.title), words: 'Its rekordbox check is still open: finish it first.' }]);
    expect(s.tracks.some((t: any) => t.track_id === ids.ownCheck)).toBe(true);
  });

  it('every song skipped: the toast says the reason all the songs share, else the count; never the first song\'s', async () => {
    const { ids } = env();
    const flow = new MissingFlow();
    const ran = vi.spyOn(api, 'missing_files');
    const said = async (keys: string[]) => {
      toasts.clear();
      await flow.downloadAgain(keys);
      expect(flow.ended).toBeNull();
      expect(get(toasts)).toHaveLength(1);
      return get(toasts)[0];
    };
    const twice = "Delete or move away the copies you don't want; the one left links again.";
    expect(await said([ids.twice])).toMatchObject({ tone: 'problem', body: twice });
    const several = await said([ids.twice, ids.never]);
    expect(several).toMatchObject({ tone: 'problem', body: 'Nothing to do: 2 songs are skipped.' });
    expect(several.body).not.toContain(twice);
    expect(ran).toHaveBeenCalledTimes(2);
  });

  it('every song skipped in the panel: the end keeps the results, no toast', async () => {
    const { ids } = env();
    const flow = new MissingFlow();
    await flow.downloadAgain([ids.twice, ids.never], { panel: true });
    expect(flow.ended).toMatchObject({ action: 'download_again', done: [], n_skipped: 2 });
    expect(flow.ended!.results.map((r) => r.words)).toEqual(["Delete or move away the copies you don't want; the one left links again.",
      'This song gets Don\'t want it instead.']);
    expect(titles()).toEqual([]);
  });

  it('a failed second read leaves no buttons from the first selection (a press never acts on songs that are not selected)', async () => {
    const { ids, f } = env();
    const flow = new MissingFlow();
    await flow.previews.read([ids.plain, ids.parked]);
    expect(flow.previews.value).toMatchObject({ phase: 'ready', ids: [ids.plain, ids.parked] });
    expect(flow.previews.value!.download_again).not.toBeNull();
    vi.spyOn(f, 'missing_files_preview').mockResolvedValue(failed('crashed', 'It broke.'));
    await flow.previews.read([ids.plain]);
    expect(flow.previews.value).toMatchObject({ phase: 'error', ids: [ids.plain], download_again: null, dont_want: null, message: 'It broke.' });
  });

  it('a new press puts the old end away; a refusal before the start is a toast and no end', async () => {
    const { ids, f } = env();
    const flow = new MissingFlow();
    await flow.downloadAgain([ids.plain, ids.parked], { panel: true });
    expect(flow.ended).not.toBeNull();
    vi.spyOn(f, 'missing_files').mockResolvedValue(failed('busy', 'Another job is running.'));
    await flow.downloadAgain([ids.twice, ids.never], { panel: true });
    expect(flow.ended).toBeNull();
    expect(get(toasts).at(-1)).toMatchObject({ tone: 'problem', body: 'Another job is running.' });
  });

  it('one song\'s Don\'t want it whose question can\'t be read (a crash) is the house problem toast and asks nothing', async () => {
    const { ids } = env();
    vi.spyOn(api, 'missing_files_preview').mockRejectedValueOnce(new Error('boom'));
    await new MissingFlow().dontWant([ids.own]);
    expect(get(toasts).at(-1)).toMatchObject({ tone: 'problem', title: problemTitle('crashed', null, null) });
    expect(get(confirmRequest)).toBeNull();
  });

  it('Don\'t want it with nothing to run: the engine\'s line and, when all share one, its reason; no question, no job', async () => {
    const { ids } = env();
    const ask = vi.spyOn(api, 'missing_files_preview');
    const ran = vi.spyOn(api, 'missing_files');
    const flow = new MissingFlow();
    const empty = (words: string, why_text: string | null) => ({ ok: true, words, why_text, confirm: null, items: [] }) as never;
    ask.mockResolvedValueOnce(empty('Nothing to forget: 2 songs are skipped.', 'This song waits for its rekordbox check.'));
    await flow.dontWant([ids.own, ids.plain]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: 'Nothing to forget: 2 songs are skipped.',
      body: 'This song waits for its rekordbox check.' }]);
    toasts.clear();
    ask.mockResolvedValueOnce(empty('Nothing to forget: 2 songs are skipped.', null));
    await flow.dontWant([ids.own, ids.plain]);
    expect(get(toasts)).toMatchObject([{ title: 'Nothing to forget: 2 songs are skipped.' }]);
    expect(get(toasts)[0].body).toBeUndefined();
    expect(ran).not.toHaveBeenCalled();
    expect(get(confirmRequest)).toBeNull();
  });
});

describe('DuplicateFlow', () => {
  const env = async () => {
    const { group } = setup('todo_duplicates');
    const pairs = ((await group('duplicate'))!.items as DuplicateItem[]).map((d) => d.pair);
    const acted: string[][] = [];
    const flow = new DuplicateFlow({ onact: (keep) => acted.push(keep) });
    return { pairs, flow, acted, keepFile: vi.spyOn(api, 'keep_file'), keepAll: vi.spyOn(api, 'keep_duplicates') };
  };
  const paths = (pair: DuplicatePair) => pair.files.map((f) => f.path);

  it('starts at the engine\'s pick and keeps it: one keep_file job with the paths as sent', async () => {
    const { pairs, flow, acted, keepFile, keepAll } = await env();
    const pair = pairs.find((p) => p.recommended !== null)!;
    flow.follow(pair.group_id);
    expect(flow.pick(pair)).toBe(pair.recommended);
    await flow.keep(pair, flow.pick(pair));
    expect(keepFile).toHaveBeenCalledTimes(1);
    expect(keepFile).toHaveBeenCalledWith(pair.group_id, pair.recommended, paths(pair));
    expect(keepAll).not.toHaveBeenCalled();
    expect(acted).toEqual([[pair.files.find((f) => f.recommended)!.path]]);
  });
  it('keeping one file is one keep_file call and the engine\'s own line is the toast', async () => {
    const { pairs, flow, keepFile } = await env();
    const pair = pairs.find((p) => p.why === 'same_song')!;
    const keep = pair.files[0].file_id;
    flow.follow(pair.group_id);
    flow.chosen = keep;
    await flow.keep(pair, flow.pick(pair));
    expect(keepFile).toHaveBeenCalledTimes(1);
    expect(keepFile).toHaveBeenCalledWith(pair.group_id, keep, paths(pair));
    const other = pair.files.find((f) => f.file_id !== keep)!;
    expect(get(toasts).map((t) => t.title)).toEqual([expect.stringMatching(/^Moved to Superseded\//)]);
    expect(get(toasts)[0].title).toContain(other.title);
    expect(flow.busy).toBe(false);
  });
  it('"keep all" is one keep_duplicates job over every file, each of which stays', async () => {
    const { pairs, flow, acted, keepFile, keepAll } = await env();
    const pair = pairs[0];
    flow.follow(pair.group_id);
    flow.chosen = 'all';
    await flow.keep(pair, flow.pick(pair));
    expect(keepAll).toHaveBeenCalledTimes(1);
    expect(keepAll).toHaveBeenCalledWith(pair.group_id, paths(pair));
    expect(keepFile).not.toHaveBeenCalled();
    expect(acted).toEqual([paths(pair)]);
  });
  it('a pick holds for its group; another group starts over from the engine\'s', async () => {
    const { pairs, flow } = await env();
    const [one, two] = pairs;
    flow.follow(one.group_id);
    flow.chosen = 'all';
    flow.follow(one.group_id);
    expect(flow.pick(one)).toBe('all');
    flow.follow(two.group_id);
    expect(flow.pick(two)).toBe(two.recommended);
  });
});

describe('TrashFlow and RemovalFlow (Move to Trash…, Don\'t want it…, Never download from a Library row, issue 51)', () => {
  const yes = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(true); }); }); };
  const no = () => { const stop = confirmRequest.subscribe((p) => { if (p) queueMicrotask(() => { stop(); answerConfirm(false); }); }); };
  const env = (scenario = 'missing_files') => {
    const e = setup(scenario);
    const ids = missingSet(e.s);
    const here = e.s.tracks.filter((t: any) => !t.missing && !t.away && !t.own && t.in_playlists && t.status === 'lossless' && !t.rekordbox_check && !t.upgrade
      && !t.hidden && !Object.values(ids ?? {}).includes(t.track_id)).map((t: any) => t.track_id as string);
    return { ...e, ids, here };
  };
  const titles = () => get(toasts).map((t) => t.title);

  it('asks with the engine\'s question (title, body, files, rekordbox note), then moves the file and says the job\'s words', async () => {
    const { here, s } = env();
    const flow = new TrashFlow();
    const asked = vi.spyOn(api, 'move_to_trash_preview');
    const ran = vi.spyOn(api, 'move_to_trash');
    const q: { p?: any } = {};
    const stop = confirmRequest.subscribe((p) => { if (p) { q.p = p; queueMicrotask(() => { stop(); answerConfirm(true); }); } });
    const run = flow.run([here[0]]);
    expect(flow.busy).toBe(true);
    await run;
    expect(flow.busy).toBe(false);
    const engine = (await asked.mock.results[0].value).confirm;
    expect(asked).toHaveBeenCalledWith([here[0]]);
    expect(q.p).toMatchObject({ title: engine.title, body: engine.body, confirm_label: engine.confirm_label, tone: 'danger',
      files: engine.files, note: engine.note });
    expect(q.p.title).toBe('Move this file to the Trash?');
    expect(ran).toHaveBeenCalledWith([here[0]]);
    expect(titles()).toEqual(['Moved 1 file to the Trash.']);
    expect(s.tracks.some((t: any) => t.track_id === here[0])).toBe(false);
  });

  it('a no moves nothing and says nothing', async () => {
    const { here, s } = env();
    const ran = vi.spyOn(api, 'move_to_trash');
    no();
    await new TrashFlow().run([here[0]]);
    expect(ran).not.toHaveBeenCalled();
    expect(titles()).toEqual([]);
    expect(s.tracks.some((t: any) => t.track_id === here[0])).toBe(true);
  });

  it('twelve files: one question listing all twelve, one job', async () => {
    const { s } = env('trash_twelve');
    const ids = trashTwelve(s)!;
    const q: { p?: any } = {};
    const stop = confirmRequest.subscribe((p) => { if (p) { q.p = p; queueMicrotask(() => { stop(); answerConfirm(true); }); } });
    await new TrashFlow().run(ids);
    expect(q.p.files).toHaveLength(12);
    expect(q.p.title).toBe('Move 12 files to the Trash?');
    expect(titles()).toEqual(['Moved 12 files to the Trash.']);
  });

  it('nothing to run: the engine\'s line (and the reason all the songs share) is the toast; no question, no job', async () => {
    const { ids } = env();
    const ran = vi.spyOn(api, 'move_to_trash');
    const flow = new TrashFlow();
    await flow.run([ids!.plain]);   // its file waits as missing
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: 'Nothing to move: 1 file is skipped.',
      body: "Its file isn't there now: choose Don't want it for it." }]);
    toasts.clear();
    await flow.run([ids!.plain, ids!.own]);
    expect(get(toasts)).toMatchObject([{ title: 'Nothing to move: 2 files are skipped.',
      body: "Their files aren't there now: choose Don't want it for them." }]);
    toasts.clear();
    // different reasons: the engine sends no `why_text`, so the line stands alone
    vi.spyOn(api, 'move_to_trash_preview').mockResolvedValueOnce({ ok: true, words: 'Nothing to move: 2 files are skipped.',
      why_text: null, confirm: null, items: [{ words: 'One reason.' }, { words: 'Another.' }] } as never);
    await flow.run([ids!.plain, ids!.own]);
    expect(get(toasts)).toMatchObject([{ title: 'Nothing to move: 2 files are skipped.' }]);
    expect(get(toasts)[0].body).toBeUndefined();
    expect(ran).not.toHaveBeenCalled();
    expect(get(confirmRequest)).toBeNull();
  });

  it('a bridge problem (the answer or a crash) is the house problem toast; a second press while it runs does nothing', async () => {
    const { here } = env();
    const flow = new TrashFlow();
    const asked = vi.spyOn(api, 'move_to_trash_preview');
    asked.mockResolvedValueOnce(failed('busy', 'Wait.'));
    await flow.run([here[0]]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('busy', null, null), body: 'Wait.' }]);
    toasts.clear();
    asked.mockRejectedValueOnce(new Error('boom'));
    await flow.run([here[0]]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('crashed', null, null) }]);
    expect(flow.busy).toBe(false);
    toasts.clear();
    yes();
    const first = flow.run([here[0]]);
    await flow.run([here[1]]);
    await first;
    expect(asked).toHaveBeenCalledTimes(3);
    expect(await flow.run([])).toBeUndefined();
  });

  it('the job refused before it starts: a problem toast with the engine\'s message, nothing moved', async () => {
    const { here, s } = env();
    vi.spyOn(api, 'move_to_trash').mockResolvedValueOnce(failed('busy', 'Another change is running.'));
    yes();
    await new TrashFlow().run([here[0]]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('busy', null, null), body: 'Another change is running.' }]);
    expect(s.tracks.some((t: any) => t.track_id === here[0])).toBe(true);
  });

  it('RemovalFlow sends each action where it belongs; Never download asks nothing and says the job\'s words', async () => {
    const { ids, here } = env('removal_not_found');
    const flow = new RemovalFlow();
    const dont = vi.spyOn(flow.missing, 'dontWant');
    const trash = vi.spyOn(flow.trash, 'run');
    const never = vi.spyOn(api, 'never_download');
    no();
    await flow.run('dont_want', [ids!.own]);
    expect(dont).toHaveBeenCalledWith([ids!.own]);
    no();
    await flow.run('trash', [here[0]]);
    expect(trash).toHaveBeenCalledWith([here[0]]);
    toasts.clear();
    await flow.run('never', ['t3']);   // the due Not found song of the scene
    expect(never).toHaveBeenCalledWith(['t3'], true);
    expect(get(confirmRequest)).toBeNull();
    expect(get(toasts)).toMatchObject([{ tone: 'success', title: '1 song is left out of every sync: to get it back, '
      + 'choose Download again for it under Never download on the Sync page.' }]);
    expect(flow.busy).toBe(false);
  });

  it('a yes runs for exactly the songs the question was about, not for every picked key (F3a-1)', async () => {
    const { ids, here } = env();
    const present = here[0];
    const dont = vi.spyOn(api, 'missing_files');
    yes();
    await new RemovalFlow().run('dont_want', [present, ids!.own]);
    expect(dont).toHaveBeenCalledWith([ids!.own], 'dont_want');
    const trash = vi.spyOn(api, 'move_to_trash');
    yes();
    await new TrashFlow().run([here[1], ids!.plain]);
    expect(trash).toHaveBeenCalledWith([here[1]]);
  });

  it('RemovalFlow is busy from the pick on, also for Don\'t want it while its preview is read; a second pick waits', async () => {
    const { ids } = env('removal_not_found');
    const flow = new RemovalFlow();
    const ask = vi.spyOn(api, 'missing_files_preview');
    no();
    const first = flow.run('dont_want', [ids!.own]);
    expect(flow.busy).toBe(true);
    await flow.run('dont_want', [ids!.own]);
    await first;
    expect(ask).toHaveBeenCalledTimes(1);
    expect(flow.busy).toBe(false);
  });

  it('RemovalFlow asks neither question once its table is gone', async () => {
    const { ids, here } = env();
    const ran = [vi.spyOn(api, 'move_to_trash'), vi.spyOn(api, 'missing_files')];
    for (const [action, key] of [['trash', here[0]], ['dont_want', ids!.own]] as const) {
      const flow = new RemovalFlow();
      const pick = flow.run(action, [key]);
      flow.leave();
      await pick;
      expect([action, get(confirmRequest), flow.busy]).toEqual([action, null, false]);
    }
    expect(ran.map((r) => r.mock.calls.length)).toEqual([0, 0]);
    expect(titles()).toEqual([]);
  });

  it('RemovalFlow: an empty list does nothing; Never download that is refused or skipped says why', async () => {
    const { here } = env();
    const flow = new RemovalFlow();
    const never = vi.spyOn(api, 'never_download');
    await flow.run('never', []);
    expect(never).not.toHaveBeenCalled();
    await flow.run('never', ['gone']);    // no file and not in the sync plan: the engine refuses with its words
    expect(get(toasts)).toMatchObject([{ tone: 'problem', body: 'This track is not in the sync plan any more.' }]);
    toasts.clear();
    never.mockResolvedValueOnce(failed('busy', 'Wait.'));
    await flow.run('never', [here[0]]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('busy', null, null), body: 'Wait.' }]);
    expect(flow.busy).toBe(false);
  });
});

describe('AllowFlow', () => {
  it("takes the song off Never download and says the job's words", async () => {
    const { s } = setup('normal');
    s.never.push('t2');
    const never = vi.spyOn(api, 'never_download');
    const flow = new AllowFlow();
    const first = flow.run('t2');
    expect(flow.busy).toBe(true);
    await flow.run('t2');     // a second press while it runs does nothing
    await first;
    expect(never.mock.calls).toEqual([[['t2'], false]]);
    expect(s.never).not.toContain('t2');
    expect(get(toasts)).toMatchObject([{ tone: 'success', title: '1 song can download again.' }]);
    expect(flow.busy).toBe(false);
  });
  it("a refusal before the job is a problem toast with the engine's words", async () => {
    setup('normal');
    vi.spyOn(api, 'never_download').mockResolvedValueOnce(failed('busy', 'Wait.'));
    const flow = new AllowFlow();
    await flow.run('t2');
    expect(get(toasts)).toMatchObject([{ tone: 'problem', title: problemTitle('busy', null, null), body: 'Wait.' }]);
    expect(flow.busy).toBe(false);
  });
});

/** Holds every call of one dry run until `answer()` lets them go with the fake's own answers. */
function heldRead<K extends 'upgrade_preview' | 'missing_files_preview'>(f: ReturnType<typeof setup>['f'], method: K) {
  const real = (f[method] as (...a: unknown[]) => Promise<unknown>).bind(f);
  const gates: (() => void)[] = [];
  const spy = vi.spyOn(api, method).mockImplementation(((...a: unknown[]) =>
    new Promise((resolve) => gates.push(() => resolve(real(...a))))) as never);
  return { spy, answer: () => { for (const go of gates.splice(0)) go(); } };
}
/** Every question asked while it listens, each answered no. */
function questions() {
  const got: string[] = [];
  const stop = confirmRequest.subscribe((p) => { if (p) { got.push(p.title); queueMicrotask(() => answerConfirm(false)); } });
  return { got, stop };
}

describe('a press that reads its question first (Discard, the details\' Don\'t want it)', () => {
  it('Discard: the button waits during the read, so no Replace starts under the question; the dialog has no spinner', async () => {
    const { f, ready } = setup();
    const [a] = await ready();
    const read = heldRead(f, 'upgrade_preview');
    const run = vi.spyOn(api, 'upgrade');
    const flow = new UpgradeFlow();
    const whileAsked: (string | null)[] = [];
    const stop = confirmRequest.subscribe((p) => { if (p) { whileAsked.push(flow.busy); queueMicrotask(() => answerConfirm(false)); } });
    const pressed = flow.upgrade(a.track_id, 'discard', a.rev);
    expect(flow.busy).toBe('discard');
    await flow.upgrade(a.track_id, 'same_track', a.rev);
    await flow.upgrade(a.track_id, 'discard', a.rev);
    read.answer();
    await pressed;
    stop();
    expect(read.spy).toHaveBeenCalledTimes(1);
    expect(whileAsked).toEqual([null]);
    expect(flow.busy).toBeNull();
    expect(run).not.toHaveBeenCalled();
  });

  it('Discard: a panel that has moved on to another song, or is gone, is not asked', async () => {
    const { f, ready } = setup();
    const [a, b] = await ready();
    const read = heldRead(f, 'upgrade_preview');
    const run = vi.spyOn(api, 'upgrade');
    const q = questions();
    const moved = new UpgradeFlow();
    moved.follow(a.track_id);
    const one = moved.upgrade(a.track_id, 'discard', a.rev);
    moved.follow(b.track_id);
    expect(moved.busy).toBeNull();
    read.answer();
    await one;
    const gone = new UpgradeFlow();
    const two = gone.upgrade(a.track_id, 'discard', a.rev);
    gone.leave();
    read.answer();
    await two;
    q.stop();
    expect(q.got).toEqual([]);
    expect(run).not.toHaveBeenCalled();
  });

  it('Discard of a version that is gone already says so in the engine\'s words, without a question', async () => {
    const { ready } = setup();
    const [a] = await ready();
    press(true);
    await new UpgradeFlow().upgrade(a.track_id, 'discard', a.rev);
    toasts.clear();
    const q = questions();
    const run = vi.spyOn(api, 'upgrade');
    await new UpgradeFlow().upgrade(a.track_id, 'discard', null);
    q.stop();
    expect(q.got).toEqual([]);
    expect(run.mock.calls).toEqual([[[a.track_id], 'discard', null, null]]);
    expect(get(toasts)).toMatchObject([{ tone: 'problem' }]);
    expect(get(toasts)[0].body).toMatch(/No better version/);
  });

  it('Discard of several: the panel waits during the read; the next pick drops the question', async () => {
    const { f, ready } = setup();
    const items = await ready();
    const read = heldRead(f, 'upgrade_preview');
    const run = vi.spyOn(api, 'upgrade');
    const q = questions();
    const flow = new UpgradeBatchFlow();
    const pressed = flow.discard(items, name);
    expect(flow.asking).toBe(true);
    flow.clear();
    expect(flow.asking).toBe(false);
    read.answer();
    await pressed;
    q.stop();
    expect(q.got).toEqual([]);
    expect(run).not.toHaveBeenCalled();
    expect(flow.view).toBeNull();
  });

  it('Discard of several with nothing to delete reads again only while the panel still holds those songs', async () => {
    const { f, ready } = setup();
    const [a, b] = await ready();
    const real = f.upgrade_preview.bind(f);
    const flow = new UpgradeBatchFlow();
    const asked: string[] = [];
    vi.spyOn(api, 'upgrade_preview').mockImplementation(async (ids, mode) => {
      asked.push(`${mode} ${ids!.join()}`);
      return { ...await real(ids, mode), confirm: null } as never;
    });
    const other = flow.previews.read([b.track_id]);
    await flow.discard([a], name);
    await other;
    expect(asked.filter((x) => x.endsWith(a.track_id))).toEqual([`discard ${a.track_id}`]);
    expect(flow.previews.value!.ids).toEqual([b.track_id]);
  });

  it('the details\' Don\'t want it: the button waits during the read, and another song drops the question', async () => {
    const { f, s } = setup('missing_files');
    const ids = missingSet(s)!;
    const read = heldRead(f, 'missing_files_preview');
    const run = vi.spyOn(api, 'missing_files');
    const q = questions();
    const flow = new MissingFlow();
    flow.follow(ids.plain);
    const pressed = flow.dontWant([ids.plain]);
    expect(flow.busy).toBe('dont_want');
    flow.follow(ids.parked);
    expect(flow.busy).toBeNull();
    read.answer();
    await pressed;
    q.stop();
    expect(q.got).toEqual([]);
    expect(run).not.toHaveBeenCalled();
  });
});

describe('after the panel has moved on to another song, no button spins for the first one\'s run', () => {
  it('Replace: it runs to its end and says so once; going back shows it still running', async () => {
    const { ready } = setup();
    const [a, b] = await ready();
    const flow = new UpgradeFlow();
    flow.follow(a.track_id);
    const pressed = flow.upgrade(a.track_id, 'same_track', a.rev);
    expect(flow.busy).toBe('same_track');
    flow.follow(b.track_id);
    expect(flow.busy).toBeNull();
    flow.follow(a.track_id);
    expect(flow.busy).toBe('same_track');
    flow.follow(b.track_id);
    await pressed;
    expect(flow.busy).toBeNull();
    expect(get(toasts)).toMatchObject([{ tone: 'success' }]);
  });

  it('the end of the first song\'s run leaves the second song\'s alone', async () => {
    const { ready } = setup();
    const [a, b] = await ready();
    const flow = new UpgradeFlow();
    flow.follow(a.track_id);
    const first = flow.upgrade(a.track_id, 'same_track', a.rev);
    flow.follow(b.track_id);
    const own = flow.start('hide');
    await first;
    expect(flow.busy).toBe('hide');
    own.end();
    expect(flow.busy).toBeNull();
  });

  it('Keep, Done on a batch of checks, Convert and Download again follow the same rule', async () => {
    const { group } = setup('todo_duplicates');
    const pair = ((await group('duplicate'))!.items as DuplicateItem[])[0].pair;
    const dup = new DuplicateFlow();
    dup.follow(pair.group_id);
    const kept = dup.keep(pair, 'all');
    expect(dup.busy).toBe(true);
    dup.follow('dup:8-9');
    expect(dup.busy).toBe(false);
    await kept;

    const env = setup('missing_files');
    const ids = missingSet(env.s)!;
    const missing = new MissingFlow();
    missing.follow(ids.plain);
    const again = missing.downloadAgain([ids.plain]);
    expect(missing.busy).toBe('download_again');
    missing.follow(ids.parked);
    expect(missing.busy).toBeNull();
    await again;

    const { ready } = setup();
    const [a] = await ready();
    const checks = new ChecksFlow();
    checks.follow('a');
    const done = checks.checked([a.track_id]);
    checks.follow('b');
    expect(checks.busy).toBeNull();
    await done;
    const aiff = new AiffFlow();
    aiff.follow('a');
    const converted = aiff.run(a.track_id, 'convert');
    aiff.follow('b');
    expect(aiff.busy).toBe(false);
    await converted;
  });
});

describe('a Missing files job whose panel was left', () => {
  it('says its result as a toast; the panel keeps nothing and no button spins on the next pick', async () => {
    const { s } = setup('missing_files');
    const ids = missingSet(s)!;
    const flow = new MissingFlow();
    const pressed = flow.downloadAgain([ids.plain, ids.parked], { panel: true });
    flow.clear();
    expect(flow.busy).toBeNull();
    await pressed;
    expect(flow.ended).toBeNull();
    expect(get(toasts)).toMatchObject([{ tone: 'success' }]);
  });
});

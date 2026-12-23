// The upgrade's choices and labels, and that the fake backend answers the decisions' calls made from the Library, its
// details' `decision` following: replace → the check with its undo → undo → the upgrade again; Keep the file that
// stays. What the panel draws from a sent decision is pinned in pages/library/trackDetails.test.ts, the words and
// choices themselves in pages/todo/todoModel.test.ts (they re-export from here).
import { describe, expect, it } from 'vitest';
import type { DuplicateItem, TrackDetail, Upgrade } from '$lib/bridge/types';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import type { HubEvent } from '$lib/bridge/events';
import { canSwap, nowLabel, nowTip } from './decisionModel';

const up = { swap_safe: true, swap_possible: true } as Upgrade;
describe('the upgrade', () => {
  it('Same track only with an AIFF file and the same edit', () => {
    expect(canSwap(up)).toBe(true);
    expect(canSwap({ ...up, swap_possible: false })).toBe(false);
    expect(canSwap({ ...up, swap_safe: false })).toBe(false);
    expect(canSwap(null)).toBe(false);
  });
});

describe('the fake backend answers the decisions made from the Library', () => {
  const finished = (evs: HubEvent[], job_id: string, ms = 4000) => new Promise<void>((resolve, reject) => {
    const t0 = Date.now();
    const tick = () => {
      if (evs.some((e) => e.type === 'JobFinished' && e.job_id === job_id)) return resolve();
      if (Date.now() - t0 > ms) return reject(new Error('timeout'));
      setTimeout(tick, 5);
    };
    tick();
  });
  const fake = (scenario: string) => {
    const evs: HubEvent[] = [];
    return { evs, f: createFakeBridge(scenario, { speed: 200, emit: (e) => evs.push(e) }) };
  };
  const at = async (f: ReturnType<typeof fake>['f'], id: string) => {
    const t = await f.track(id);
    if (!t.ok) throw new Error('read failed');
    return { t: t.track as TrackDetail, d: (t.track as TrackDetail).decision };
  };
  // the playlist song of the fake's same-song group (a real track of the sample library)
  const songOfGroup = async (f: ReturnType<typeof fake>['f']) => {
    const todo = await f.todo('all', true);
    if (!todo.ok) throw new Error('read failed');
    const g = todo.groups.flatMap((x) => x.items).find((i) => i.group === 'duplicate' && i.pair?.why === 'same_song');
    const key = (g as DuplicateItem | undefined)?.pair.files.find((x) => x.in_playlist)?.song_key;
    if (!key) throw new Error('no same-song group');
    return key;
  };
  const job = async (evs: HubEvent[], start: Promise<{ ok: boolean; job_id?: string }>) => {
    const r = await start;
    if (!r.ok || r.job_id === undefined) throw new Error(JSON.stringify(r));
    await finished(evs, r.job_id);
  };

  it('replace → the check with its undo → undo → the upgrade again', async () => {
    const { evs, f } = fake('todo:upgrade-aiff-same');
    expect((await at(f, 't2')).d).toEqual({ kind: 'upgrade', item_id: 't2' });
    await job(evs, f.upgrade(['t2'], 'same_track', null));
    const after = await at(f, 't2');
    expect(after.t.upgrade).toBeNull();
    expect(after.d?.kind).toBe('check');
    if (after.d?.kind !== 'check') return;
    expect(after.d.item.check?.reason).toBe('swapped');
    expect(after.d.item.can_undo).toBe(true);
    await job(evs, f.undo_upgrade(['t2']));
    expect((await at(f, 't2')).d).toEqual({ kind: 'upgrade', item_id: 't2' });
  });
  it('a Library track in a duplicate group: keeping it moves the other file away and the decision goes', async () => {
    const { evs, f } = fake('todo_duplicates');
    const id = await songOfGroup(f);
    const before = await at(f, id);
    expect(before.d?.kind).toBe('duplicate');
    if (before.d?.kind !== 'duplicate') return;
    const g = before.d.item.pair;
    const mine = g.files.find((x) => x.song_key === id)!;
    await job(evs, f.keep_file(g.group_id, mine.file_id, g.files.map((x) => x.path)));
    expect((await at(f, id)).d).toBeNull();
  });
  it("keeping the other file: the file of the user's own takes the playlist song over (the engine's heir)", async () => {
    const { evs, f } = fake('todo_duplicates');
    const id = await songOfGroup(f);
    const before = await at(f, id);
    if (before.d?.kind !== 'duplicate') throw new Error('no group');
    const g = before.d.item.pair;
    const kept = g.files.find((x) => x.song_key !== id)!;
    await job(evs, f.keep_file(g.group_id, kept.file_id, g.files.map((x) => x.path)));
    const read = await f.track(id);
    if (!read.ok) throw new Error('read failed');
    const after = read.track;
    expect(after).toMatchObject({ path: kept.path, quality: kept.quality, status: 'not_lossless' });
    expect((await at(f, id)).d).toBeNull();
  });
});

describe("the upgrade card's Now label", () => {
  it('reads what the download was made from, never the AIFF file', () => {
    expect(nowLabel({ source_format_line: 'Opus · 135 kbps', quality_label: '16.0 kHz' })).toBe('Opus · 135 kbps');
  });
  it('falls back to the quality label without a source format (an own or bought file)', () => {
    expect(nowLabel({ source_format_line: null, quality_label: 'LOSSLESS' })).toBe('LOSSLESS');
  });
  it("says in its Tip that the AIFF was made from it, only for a download", () => {
    expect(nowTip({ source_format_line: 'Opus · 135 kbps' })).toBe('Your AIFF was made from this');
    expect(nowTip({ source_format_line: null })).toBeNull();
  });
  it('is the source format line of the fake backend\'s details, not the file format', async () => {
    const r = await createFakeBridge('normal').track('t2');
    if (!r.ok) throw new Error(r.message);
    const d = r.track;
    expect(d.format_line).toBe('AIFF · 16-bit');
    expect(d.source_format_line).toBe('Opus · 135 kbps');
    expect(nowLabel(d)).toBe('Opus · 135 kbps');
  });
});

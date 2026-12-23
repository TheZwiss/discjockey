// The fake's tidy words and counts on their own: what the engine's `tidy.counted`, `words.run_when` and `names.fold` do
// (tests/test_tidy.py, tests/fixtures/parity/playlists.json say the same numbers and words on the Python side).
import { describe, expect, it } from 'vitest';
import type { HubEvent } from '../events';
import type { SaveItem } from '../types';
import { fold } from './names';
import { counted, outcomeOf, runWhenText, saveCount } from './tidy';

describe('the job counts of a move job', () => {
  const run = (asked: number, ...batches: [id: number, total: number][]) => {
    const out: HubEvent[] = [];
    const emit = counted((e) => out.push(e), asked);
    for (const [batch_id, total] of batches) {
      for (let n = 1; n <= total; n++) emit({ type: 'MovesProgress', batch_id, done: n, total, job_done: n, job_total: total, outcome: 'moved' });
    }
    return out.map((e) => (e.type === 'MovesProgress' ? [e.done, e.total, e.job_done, e.job_total] : null));
  };

  it('makes the batch numbers the job\'s: asked from the first event, summed over the batches, never fewer than the batches own', () => {
    expect(run(0, [1, 2])).toEqual([[1, 2, 1, 2], [2, 2, 2, 2]]);
    expect(run(3, [1, 1], [2, 2])).toEqual([[1, 1, 1, 3], [1, 2, 2, 3], [2, 2, 3, 3]]);
    expect(run(1, [1, 2], [2, 2])).toEqual([[1, 2, 1, 2], [2, 2, 2, 2], [1, 2, 3, 4], [2, 2, 4, 4]]);
  });

  it('counts a finished batch even when the next one gets its id (a batch in which nothing moved is dropped)', () => {
    expect(run(2, [7, 1], [7, 1])).toEqual([[1, 1, 1, 2], [1, 1, 2, 2]]);
  });

  it('lets any other event through as it is', () => {
    const out: HubEvent[] = [];
    const message: HubEvent = { type: 'Message', level: 'info', text: 'x' } as HubEvent;
    counted((e) => out.push(e))(message);
    expect(out).toEqual([message]);
  });
});

describe('when a batch ran', () => {
  const at = (day: string) => `${day}T21:47:03`;
  it('says today and yesterday with the time, else the day, and the year when it is not this one', () => {
    expect(runWhenText(at('2026-12-10'), '2026-12-10')).toBe('Today 21:47');
    expect(runWhenText(at('2026-12-09'), '2026-12-10')).toBe('Yesterday 21:47');
    expect(runWhenText(at('2026-10-13'), '2026-12-10')).toBe('Tue 13\u00a0Oct');
    expect(runWhenText(at('2025-10-13'), '2026-12-10')).toBe('Mon 13\u00a0Oct 2025');
    expect(runWhenText(at('2025-12-31'), '2026-01-01')).toBe('Yesterday 21:47');
  });
});

describe('names compared as the engine compares them', () => {
  it('folds a decomposed accent to its precomposed letter', () => {
    expect(fold('Cafe\u0301')).toBe(fold('Caf\u00e9'));
    expect(fold('Hard_Bounce')).toBe('hard_bounce');
  });
  it("folds letter by letter as Python's casefold does, outside ASCII too", () => {
    expect(fold('Straße ẞ ﬁx')).toBe('strasse ss fix');
    expect(fold('ΟΔΟΣ ς ı K')).toBe('οδοσ σ ı k');   // no final sigma, the dotless ı stays
  });
  it('counts a rename the window names in the decomposed spelling', () => {
    const items: SaveItem[] = [{ key: 'rename:Caf\u00e9', kind: 'rename', from: 'Caf\u00e9', to: 'Caf\u00e9_2026', file_id: null,
      from_path: null, ticked: true, by_rename: null, files: 4 }];
    expect(saveCount(items, { choice: 'move', renames: [['Cafe\u0301', 'Caf\u00e9_2026']], moves: [] })).toBe('4 files move from Caf\u00e9 to Caf\u00e9_2026.');
    expect(saveCount(items, { choice: 'move', renames: [['Cafe\u0301', 'Caf\u00e9_2026']] })).toBe('4 files move from Caf\u00e9 to Caf\u00e9_2026.');
  });
});

describe('what a move handled came to', () => {
  it('says moved without a skip reason, failed for a refused move, skipped for every other reason', () => {
    expect([null, 'failed', 'name_taken', 'changed', 'not_found', 'in_place'].map(outcomeOf))
      .toEqual(['moved', 'failed', 'skipped', 'skipped', 'skipped', 'skipped']);
  });
});

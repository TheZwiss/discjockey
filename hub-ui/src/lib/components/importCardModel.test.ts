import { describe, expect, it } from 'vitest';
import type { ImportStatus, JobSnap } from '../bridge/types';
import { importCardView } from './importCardModel';

const status = (over: Partial<ImportStatus> = {}): ImportStatus => ({ state: 'idle', job_id: null, stopping: false, phase: null,
  state_text: null, share: null, waiting: 0, can_continue: false, tone: 'default', mark_tone: 'warn', ...over });
const RUNNING = status({ state: 'running', job_id: 'job:1', phase: 'tags', state_text: 'Reading tags · 340 of 1,500', share: 0.23 });
const progress = { phase: 'tags', done: 900, total: 1500, unreadable: 0, text: 'Reading tags · 900 of 1,500', share: 0.6 };
const job = (over: Partial<JobSnap> = {}): JobSnap => ({ id: 'job:1', kind: 'import', track_id: null, started: '', running: true,
  stopping: false, last: { ImportProgress: progress }, results: [], finished: null, actions: [], ...over });

describe('importCardView', () => {
  it("shows the engine's line and bar as read when no import of this window runs", () => {
    expect(importCardView(RUNNING, null)).toMatchObject({ line: 'Reading tags · 340 of 1,500', share: 0.23 });
    expect(importCardView(RUNNING, job({ kind: 'sync' }))).toMatchObject({ line: 'Reading tags · 340 of 1,500', share: 0.23 });
  });

  it("puts the own import's newest event over the last read while it runs", () => {
    expect(importCardView(RUNNING, job())).toMatchObject({ line: 'Reading tags · 900 of 1,500', share: 0.6 });
    // the event may be the first one: no phase yet, the read's line stays
    expect(importCardView(RUNNING, job({ last: {} }))).toMatchObject({ line: 'Reading tags · 340 of 1,500', share: 0.23 });
  });

  it("keeps the own import's last line after it ended until the read says it did too (no step back to an old read)", () => {
    expect(importCardView(RUNNING, job({ running: false }))).toMatchObject({ line: 'Reading tags · 900 of 1,500', share: 0.6 });
    const done = status({ state: 'done', state_text: 'Imported 1,240 files.', mark_tone: 'good', tone: 'good' });
    expect(importCardView(done, job({ running: false }))).toMatchObject({ line: 'Imported 1,240 files.', share: null });
  });

  it("shows another process's import as read, whatever this window's own last job said", () => {
    const foreign = status({ ...RUNNING, job_id: 'job:9' });
    expect(importCardView(foreign, job({ running: false }))).toMatchObject({ line: 'Reading tags · 340 of 1,500', share: 0.23 });
  });

  it('says stopping and the mark tone as the engine sends them', () => {
    expect(importCardView(status({ ...RUNNING, stopping: true }), null).stopping).toBe(true);
    // the window's own job state no longer decides: Stop pressed on it is the engine's `stopping` after the next read
    expect(importCardView(RUNNING, job({ stopping: true })).stopping).toBe(false);
    expect(importCardView(status({ state: 'done', mark_tone: 'good' }), null).markTone).toBe('good');
    expect(importCardView(status({ state: 'failed', mark_tone: 'problem' }), null).markTone).toBe('problem');
    expect(importCardView(status({ state: 'stopped', mark_tone: 'warn' }), null).markTone).toBe('warn');
  });

  it('offers Continue when the engine does and this window starts no import of its own', () => {
    const stopped = status({ state: 'stopped', can_continue: true, mark_tone: 'warn' });
    expect(importCardView(stopped, null).continueOffered).toBe(true);
    expect(importCardView(status({ state: 'done' }), null).continueOffered).toBe(false);
    // the own import started and no read says so yet (the card still shows the old state)
    expect(importCardView(stopped, job()).continueOffered).toBe(false);
    expect(importCardView(stopped, job({ running: false })).continueOffered).toBe(true);
  });
});

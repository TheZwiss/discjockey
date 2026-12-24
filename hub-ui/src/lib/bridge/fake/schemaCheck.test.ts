// The schema sweep's own checks (schemaSweep.ts): the checker fails what it should, the sample tables name no stranger
// and the shard files together run every scenario.
import { readdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  HELD, NO_SAMPLE, ONLY_REFUSED, PROVEN_ELSEWHERE, SAMPLE_ARGS, SHARDS, fakeProblems, mapped, openFake, problems,
  provedIn, sampled, scenarios, shardOf, type Bridge, type Fake,
} from './schemaSweep';

describe('the schema checker', () => {
  const row = {
    track_id: 't1', artist: 'A', title: 'T', folder: 'House', duration_s: 268, status: 'lossless', quality: 'lossless',
    quality_label: 'LOSSLESS', sound_checked: true, cutoff_hz: null, source: 'qobuz', source_name: 'Qobuz', in_playlists: true, own: false,
    hidden: false, upgrade_ready: false, path: null, added: '2026-10-13T22:15:00', cover_url: null,
    rev: '0123456789',
  };
  it('accepts a TrackRow and fails a broken one', () => {
    expect(problems('TrackRow', row)).toBe('');
    expect(problems('TrackRow', { ...row, quality: 'purple' })).not.toBe('');
    expect(problems('TrackRow', { ...row, extra: 1 })).not.toBe('');
    const { artist: _artist, ...without } = row;
    expect(problems('TrackRow', without)).not.toBe('');
  });
  it('knows an alias, a nested shape and an optional key', () => {
    expect(problems('Quality', 'weak')).toBe('');
    expect(problems('Quality', 'bad')).not.toBe('');
    const fail = { ok: false, kind: 'busy', message: 'm', next: [{ run: 'x', why: 'y' }] };
    expect(problems('Fail', fail)).toBe('');
    expect(problems('Fail', { ...fail, next: [{ run: 'x' }] })).not.toBe('');
  });
  it('every mapped method has a sample or says why not, and no list holds a stranger', () => {
    for (const m of mapped) expect(m in SAMPLE_ARGS || m in NO_SAMPLE, m).toBe(true);
    for (const m of [...Object.keys(SAMPLE_ARGS), ...Object.keys(NO_SAMPLE)]) expect(mapped, m).toContain(m);
    for (const m of [...Object.keys(ONLY_REFUSED), ...Object.keys(PROVEN_ELSEWHERE)]) expect(sampled, m).toContain(m);
  });
});

describe('the sweep covers everything', () => {
  it('the shards hold every scenario exactly once', () => {
    const dealt = Array.from({ length: SHARDS }, (_, n) => shardOf(n)).flat();
    expect([...dealt].sort()).toEqual([...scenarios()].sort());
    expect(new Set(dealt).size).toBe(dealt.length);
  });
  it('there is one test file for every shard', () => {
    const here = fileURLToPath(new URL('.', import.meta.url));
    const run = readdirSync(here).filter((f) => /^schemas\.\d+\.test\.ts$/.test(f))
      .map((f) => Number(/^sweepShard\((\d+)\);$/m.exec(readFileSync(`${here}${f}`, 'utf8'))?.[1]));
    expect(run.sort((a, b) => a - b)).toEqual(Array.from({ length: SHARDS }, (_, n) => n));
  });
  it('every method owed a proof names a scenario that exists and does not hold its answer back', () => {
    for (const m of sampled.filter((x) => !(x in ONLY_REFUSED))) {
      expect(scenarios(), m).toContain(provedIn(m));
      expect(HELD[provedIn(m)] ?? [], m).not.toContain(m);
    }
  });
});

describe('the sweep finds what it should', () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it('finds the mismatch of a wrong shape for a read and for a job (the loop works)', async () => {
    const wrong = { answers: { library: 'Empty' }, results: { hide: 'Freshness' } };
    const read = await fakeProblems('library', ['all', null, '', 'all', 'artist'], openFake('normal'), wrong);
    expect(read.bad).not.toBe('');
    expect(read.checked).toBe(true);
    const job = await fakeProblems('hide', [['t2'], true], openFake('normal'), wrong);   // the job's result is not a Freshness
    expect(job.bad).not.toBe('');
    expect(job.bad).not.toMatch(/never finished|no result shape/);
  });

  it('checks a refusal against Fail and does not count it as checked (a broken Fail is found)', async () => {
    const stub = (answer: Record<string, unknown>): Fake => ({ bridge: { probe: async () => answer } as unknown as Bridge, events: [] });
    const maps = { answers: { probe: 'Empty' }, results: {} };
    const good = await fakeProblems('probe', [], stub({ ok: false, kind: 'refused', message: 'm' }), maps);
    expect(good).toEqual({ bad: '', checked: false });
    const cli = await fakeProblems('probe', [], stub({ ok: false, kind: 'bad_args', message: 'm', outcome: 'bad_args', reason: 'usage' }), maps);
    expect(cli.bad).toBe('');
    const broken = await fakeProblems('probe', [], stub({ ok: false, kind: 'nope', message: 'm' }), maps);
    expect(broken.bad).not.toBe('');
    // a refusal the window never sees: `bad_args` fails the window's `Fail` and fits `CliFail`
    expect(problems('Fail', { ok: false, kind: 'bad_args', message: 'm' })).not.toBe('');
  });
});

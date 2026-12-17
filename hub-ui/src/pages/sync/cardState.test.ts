import { describe, expect, it } from 'vitest';
import syncRaw from '$fixtures/hub_events_sync.jsonl?raw';
import stoppedRaw from '$fixtures/hub_events_stopped.jsonl?raw';
import type { HubEvent } from '$lib/bridge/events';
import { EMPTY_RUN, reduceRun, type RunState } from '$lib/stores/run';
import type { Budget, LimitCard, Result } from '$lib/bridge/types';
import { SYNC_LINES, lineOf } from '$lib/bridge/fake/replay';
import { problemCopy } from '$lib/copy';
import { cardState, fromLine, kickerLine, lengthLine, liveUsage, qobuzFallback, stepIndex, upgradeProgress, verdict, type Card } from './cardState';

const lines = (raw: string): HubEvent[] => raw.split('\n').filter((l) => l.trim()).map((l) => JSON.parse(l));
const sync = lines(syncRaw);
const stopped = lines(stoppedRaw);
const T = (line: number) => line * 1000;   // synthetic clock: fixture line n arrives at n seconds

/** The run state after each line (1-based) and the card at that moment. */
function walk(evs: HubEvent[], hook?: (line: number, s: RunState) => RunState) {
  let s = EMPTY_RUN;
  const out: { line: number; s: RunState; card: Card }[] = [];
  evs.forEach((e, i) => {
    const line = i + 1;
    s = reduceRun(s, e, T(line));
    if (hook) s = hook(line, s);
    out.push({ line, s, card: cardState(s, T(line)) });
  });
  return out;
}
const at = (w: ReturnType<typeof walk>, line: number) => w[line - 1];
const kinds = (w: ReturnType<typeof walk>) => w.map((x) => x.card.kind).filter((k, i, a) => k !== a[i - 1]);
function inOrder(seq: string[], want: string[]) {
  let j = 0;
  for (const k of seq) if (k === want[j]) j++;
  return j === want.length;
}

describe('cardState with the recorded sync', () => {
  const w = walk(sync);   // the refresh job (lines 1–5) is not a download job: the run store ignores it
  const L = (line: number) => at(w, line);
  // the moments, found by what happens (1-based lines; line n arrives at n seconds)
  const first = (pred: (e: HubEvent) => boolean, nth = 0) => lineOf(sync, pred, nth);
  const done1 = first((e) => e.type === 'ActionFinished');                                       // Gimme Gimme, lossless
  const dl1 = first((e) => e.type === 'Progress' && e.step === 'download');
  const conv1 = first((e) => e.type === 'Progress' && e.step === 'convert');
  const pause = first((e) => e.type === 'Waiting' && e.kind === 'between' && e.remaining < 35);  // ~34 s left
  const upId = (sync.find((e) => e.type === 'ActionStarted' && e.action.kind === 'upgrade') as
    Extract<HubEvent, { type: 'ActionStarted' }>).action.track_id;
  const upDl = first((e) => e.type === 'Progress' && e.track_id === upId && e.step === 'download');
  const compare = first((e) => e.type === 'StepChanged' && e.step === 'compare');
  const upDone = first((e) => e.type === 'ActionFinished' && e.result.section === 'upgrade_ready');

  it('goes through the whole sequence in order', () => {
    expect(inOrder(kinds(w), ['preparing', 'working', 'analysed', 'working', 'downloading', 'working', 'converting',
      'analysed', 'working', 'pause', 'downloading', 'working', 'converting', 'working', 'analysed', 'finished']))
      .toBe(true);
  });
  it('shows the converting card at the moment the sync:converting scenario freezes on', () => {
    expect(L(SYNC_LINES.converting).card.kind).toBe('converting');
    expect(L(SYNC_LINES.converting - 1).card.kind).not.toBe('converting');
  });
  it('prepares with the last info message before RunStarted', () => {
    expect(L(7).card).toEqual({ kind: 'preparing', text: 'Reading your playlists...' });
    expect(L(8).card).toEqual({ kind: 'preparing', text: 'Reading your playlists · 1 of 2 · Hard_Bounce' });
    expect(L(9).card).toEqual({ kind: 'preparing', text: 'Reading your playlists · 2 of 2 · Powertrance' });
    expect(L(10).card).toEqual({ kind: 'preparing', text: 'Looking up the bitrate of 1 older download...' });
    expect(L(11).card.kind).toBe('preparing');
  });
  it('starts the first track with the search, without a card of its own before it', () => {
    const c = L(first((e) => e.type === 'StepChanged')).card;
    expect(c.kind === 'working' && c.step).toBe('search');
  });
  it('holds the analysed card 4 s, then the search with its short pause shows', () => {
    for (const line of [done1 + 1, done1 + 2, done1 + 3]) expect(L(line).card.kind).toBe('analysed');
    expect(sync[done1 + 3].type).toBe('Waiting');
    const c = L(done1 + 4).card;
    expect(c.kind).toBe('working');
    expect(c.kind === 'working' && c.step).toBe('search');
    expect(c.kind === 'working' && c.detail).toMatch(/^Short pause before searching Qobuz · \d s$/);
  });
  it('downloads with percent and MB strings', () => {
    const d = [dl1, dl1 + 1, dl1 + 2, dl1 + 3].map((l) => L(l).card);
    expect(d.map((c) => c.kind === 'downloading' && c.percent)).toEqual([25, 50, 75, 100]);
    expect(d.map((c) => c.kind === 'downloading' && c.doneMB)).toEqual(['0.3', '0.7', '1.0', '1.3']);
    expect(d.every((c) => c.kind === 'downloading' && c.totalMB === '1.3' && c.source === 'qobuz')).toBe(true);
    expect(d[0].kind === 'downloading' && d[0].secondsLeft).toBeNull();   // rate unknown on the first sample
    expect(d[1].kind === 'downloading' && d[1].secondsLeft).toBe(2);
    expect(stepIndex(d[0])).toBe(1);
  });
  it('converts with the length line', () => {
    const c = L(conv1).card;
    expect(c).toMatchObject({ kind: 'converting', lengthLine: 'Length matches (0:12 = playlist 0:12)', lengthOk: true,
      done_s: 12, total_s: 12 });
    expect(L(conv1 - 1).card).toMatchObject({ kind: 'converting', done_s: 0 });
  });
  it("compares the file with the playlist's length, whichever service it is on (plan stage 3, W13)", () => {
    expect(lengthLine({ file_duration_s: 192, track_duration_s: 268, ok: false }))
      .toBe('Length differs (3:12, playlist 4:28)');
    expect(lengthLine(null)).toBeNull();
  });
  it('shows the lossless result', () => {
    const c = L(done1).card;
    expect(c.kind === 'analysed' && verdict(c.result)).toMatchObject({ label: 'LOSSLESS', hasFile: true,
      line: 'full spectrum up to 22 kHz' });
  });
  it('pauses before Get Naughty with next up = the current action', () => {
    const c = L(pause).card;
    expect(c.kind).toBe('pause');
    if (c.kind !== 'pause') return;
    expect(c.waiting).toBe('between');
    expect(c.nextUp.track.title).toBe('Get Naughty');
    expect(c.afterThat).toBe(0);
    // today's usage is said once, in the run's progress card (liveUsage), not again on the pause card (§11)
    expect('usage' in c).toBe(false);
    expect(c.source).toBe('qobuz');
    expect(c.remaining_s).toBeCloseTo(34.31, 1);
  });
  it('a pause between account downloads: the progress card counts that account', () => {
    let s = L(pause).s;
    s = reduceRun(s, { type: 'AccountUsage', service: 'youtube', used: 2, allowance: 30 }, T(pause));
    s = reduceRun(s, { type: 'Waiting', kind: 'between', label: 'Protection pause between YouTube Premium downloads',
      remaining: 30, total: 40, service: 'youtube' }, T(pause));
    expect(cardState(s, T(pause)).kind).toBe('pause');
    expect(liveUsage(null, s.usage)).toContain('YouTube Premium 2 of 30 today');
  });
  it('counts the pause down with the clock, never below 0', () => {
    const s = L(pause).s;
    const a = cardState(s, T(pause) + 500), b = cardState(s, T(pause) + 2500), z = cardState(s, T(pause) + 99_000);
    expect(a.kind === 'pause' && b.kind === 'pause').toBe(true);
    if (a.kind !== 'pause' || b.kind !== 'pause') return;
    expect(a.remaining_s - b.remaining_s).toBeCloseTo(2, 5);
    expect(z.kind === 'pause' && z.remaining_s).toBe(0);
  });
  it('the progress card falls back to the dashboard Qobuz count before any AccountUsage', () => {
    expect(liveUsage({ used: 37, allowance: 80 }, {})).toEqual(['Qobuz 37 of 80 today']);
  });
  it('downloads after the pause, compares with 6 steps, then the upgrade result and the end', () => {
    expect(L(upDl).card.kind).toBe('downloading');
    const c = L(compare).card;
    expect(c.kind === 'working' && c.step).toBe('compare');
    expect(c.kind === 'working' && c.steps).toHaveLength(6);
    expect(stepIndex(c)).toBe(5);
    const r = L(upDone).card;
    expect(r.kind === 'analysed' && r.result.section).toBe('upgrade_ready');
    if (r.kind === 'analysed') expect(verdict(r.result).line).toBe('a better version waits for you');
    expect(L(sync.length).card).toEqual({ kind: 'finished', exit_code: 1 });
  });
  it('lets new download work end the analysed card early', () => {
    const s = L(done1).s;   // Gimme Gimme finished at T(done1); sync[done1] is the next ActionStarted
    const next = reduceRun(reduceRun(s, sync[done1], T(done1) + 100), { type: 'StepChanged',
      track_id: (sync[done1] as { action: { track_id: string } }).action.track_id, step: 'download' }, T(done1) + 200);
    expect(cardState(next, T(done1) + 300).kind).not.toBe('analysed');
  });
  it('keeps the result up while no newer action started', () => {
    expect(cardState(L(done1).s, T(done1) + 60_000).kind).toBe('analysed');
  });
  it('ignores a Progress of another track', () => {
    const s = L(dl1 + 1).s;
    const other = reduceRun(s, { type: 'Progress', track_id: 'someone-else', step: 'download', done: 9, total: 10,
      unit: 'bytes' }, T(dl1 + 1) + 10);
    expect(cardState(other, T(dl1 + 1))).toEqual(cardState(s, T(dl1 + 1)));
  });
});

describe('cardState when stopping or failing', () => {
  it('stops after action 3 starts, then finishes with 130', () => {
    const third = lineOf(stopped, (e) => e.type === 'ActionStarted' && e.index === 3);
    const w = walk(stopped, (line, s) => (line === third ? { ...s, phase: 'stopping' } : s));   // markStopping()
    expect(at(w, third - 1).card.kind).toBe('analysed');
    expect(at(w, third).card).toEqual({ kind: 'stopping' });
    expect(at(w, third + 1).card).toEqual({ kind: 'stopping' });   // RunFinished
    expect(at(w, third + 2).card).toEqual({ kind: 'finished', exit_code: 130 });
    expect(stopped).toHaveLength(third + 2);
  });
  it('fails on a JobFinished with a problem', () => {
    let s = reduceRun(EMPTY_RUN, { type: 'JobStarted', job_id: 'job:00000007', kind: 'sync', track_id: null, batch_kind: null }, 0);
    s = reduceRun(s, { type: 'JobFinished', job_id: 'job:00000007', kind: 'sync', ok: false, problem: 'login_expired',
      message: 'Your Spotify login has expired.', result: null }, 10);
    expect(cardState(s, 20)).toEqual({ kind: 'failed', problem: 'login_expired',
      message: 'Your Spotify login has expired.', service: null });
  });
  it("carries the finished job's service, so the card names it", () => {
    let s = reduceRun(EMPTY_RUN, { type: 'JobStarted', job_id: 'job:00000008', kind: 'sync', track_id: null, batch_kind: null }, 0);
    s = reduceRun(s, { type: 'JobFinished', job_id: 'job:00000008', kind: 'sync', ok: false, problem: 'not_set_up',
      message: 'Connect Qobuz first.', result: null, service: 'qobuz' }, 10);
    expect(cardState(s, 20)).toEqual({ kind: 'failed', problem: 'not_set_up', message: 'Connect Qobuz first.',
      service: 'qobuz' });
    expect(problemCopy('not_set_up', { sync: true, service: 'qobuz' }).title).toBe("Qobuz isn't connected.");
  });
});

describe('the live line counts', () => {
  const budget: Budget = { used: 0, allowance: 60, limit: 60, carry_over: 0, extra: 0, remaining: 60 };
  const card = (service: LimitCard['service']): LimitCard => ({ service, name: '', set_up: true, used: 0,
    allowance: 30, warnings: 0, new_warnings: 0, paused: false, status: { tone: 'good', text: 'All good' } });
  it("takes the dashboard's Qobuz count only when Qobuz is set up", () => {
    expect(qobuzFallback({ qobuz_today: budget, account_today: card('qobuz') })).toEqual({ used: 0, allowance: 60 });
    expect(qobuzFallback({ qobuz_today: budget, account_today: card('youtube') })).toBeNull();  // I don't have Qobuz
    expect(qobuzFallback({ qobuz_today: budget, account_today: null })).toBeNull();               // free sources only
  });
  it('lists Qobuz first, then the accounts, the run\'s own counts over the dashboard\'s', () => {
    const yt = { youtube: { used: 3, allowance: 30 } };
    expect(liveUsage(null, yt)).toEqual(['YouTube Premium 3 of 30 today']);
    expect(liveUsage({ used: 0, allowance: 60 }, yt)).toEqual(['Qobuz 0 of 60 today', 'YouTube Premium 3 of 30 today']);
    expect(liveUsage({ used: 0, allowance: 60 }, { qobuz: { used: 5, allowance: 60 } })).toEqual(['Qobuz 5 of 60 today']);
  });
});

describe('verdict of an upgrade', () => {
  const up = (source: string): Result => ({ section: 'upgrade_ready', folder: 'A', artist: 'A', title: 'x',
    track_id: 't1', note: '', status: 'not_lossless', source, cutoff_hz: null, path: 'Upgrades ready/A/x.aiff',
    error_kind: null });
  it('a Qobuz upgrade is lossless, a stream from an account is lossy', () => {
    expect(verdict(up('qobuz'))).toMatchObject({ tone: 'lossless', quality: 'lossless', label: 'UPGRADE READY' });
    expect(verdict(up('youtube_music'))).toMatchObject({ tone: 'good_lossy', quality: 'good_lossy',
      label: 'UPGRADE READY', line: 'a better version waits for you' });
    expect(verdict(up('soundcloud'))).toMatchObject({ tone: 'good_lossy', quality: 'good_lossy' });
  });
});

describe('the live card of an upgrade check that found a lossless SoundCloud original', () => {
  it('shows the lossless badge: the found file says lossless, whatever the source', () => {
    const line = lineOf(sync, (e) => e.type === 'ActionFinished' && e.result.section === 'upgrade_ready');
    const evs = sync.map((e, i) => (i === line - 1 && e.type === 'ActionFinished'
      ? { ...e, result: { ...e.result, source: 'soundcloud', found_status: 'lossless' } } : e)) as HubEvent[];
    const c = at(walk(evs), line).card;
    expect(c.kind).toBe('analysed');
    if (c.kind === 'analysed') {
      expect(verdict(c.result)).toMatchObject({ tone: 'lossless', quality: 'lossless', label: 'UPGRADE READY' });
    }
  });
  it('keeps a lossy find lossy, even from Qobuz', () => {
    const r: Result = { section: 'upgrade_ready', folder: 'A', artist: 'A', title: 'x', track_id: 't1', note: '',
      status: 'not_lossless', source: 'qobuz', cutoff_hz: null, path: 'Upgrades ready/A/x.aiff', error_kind: null,
      found_status: 'not_lossless' };
    expect(verdict(r)).toMatchObject({ tone: 'good_lossy', quality: 'good_lossy' });
  });
});

describe('the running card says where the file comes from on a line of its own (sources round problem 4)', () => {
  it('words each way a source is found (D11), with the service logo', () => {
    expect(fromLine('soundcloud', 'upload')).toEqual({ logo: 'soundcloud', name: 'SoundCloud',
      text: "SoundCloud · the playlist's own upload" });
    expect(fromLine('qobuz', 'exact')?.text).toBe('Qobuz · exact Qobuz track');
    expect(fromLine('qobuz', 'isrc')?.text).toBe('Qobuz · found by ISRC');
    expect(fromLine('youtube_music', 'name')).toEqual({ logo: 'youtubemusic', name: 'YouTube Music',
      text: 'YouTube Music · found by name' });
    expect(fromLine('youtube', 'fallback')?.text).toBe('YouTube · found by name');
    expect(fromLine('youtube_music', 'chosen')?.text).toBe('YouTube Music · picked by you');
    expect(fromLine('qobuz', null)?.text).toBe('Qobuz');
    expect(fromLine(null, 'exact')).toBeNull();
  });
  it('keeps the kicker to the folder and carries the how from SourceChosen', () => {
    expect(kickerLine({ folder: 'Powertrance' })).toBe('Now · Powertrance');
    const started = sync.findIndex((e) => e.type === 'SourceChosen');
    let st: RunState = EMPTY_RUN;
    for (const e of sync.slice(0, started + 1)) st = reduceRun(st, e, 0);
    const chosen = sync[started] as Extract<HubEvent, { type: 'SourceChosen' }>;
    const card = cardState(st, 0);
    expect('how' in card && card.how).toBe(chosen.query_kind);
  });
});

describe('the sync\'s Auto-upgrade phase (issue 33 stage C)', () => {
  const progress = (done: number, name: string | null): HubEvent =>
    ({ type: 'BatchProgress', batch_id: 4, done, total: 8, track_id: name ? 't1' : null, name }) as HubEvent;
  // the recorded sync up to its last track, then the batch's progress
  const at8 = (n: number, name: string | null) => {
    let s = EMPTY_RUN;
    for (const e of sync) s = reduceRun(s, e, 1000);
    s = { ...s, phase: 'running' };
    return reduceRun(s, progress(n, name), 2000);
  };
  it('has its own card instead of the last track\'s result', () => {
    const s = at8(3, 'Armin Hermann - Get Naughty');
    expect(s.phase).toBe('upgrading');
    expect(cardState(s, 3000)).toEqual({ kind: 'upgrading', done: 3, total: 8, name: 'Armin Hermann - Get Naughty' });
  });
  it('a Stop in the phase is the stopping card, as anywhere', () => {
    expect(cardState({ ...at8(3, 'X - Y'), phase: 'stopping' }, 3000)).toEqual({ kind: 'stopping' });
  });
  it('says its progress as "{done} of {total} upgraded", the bar counting the tracks handled', () => {
    expect(upgradeProgress({ done: 3, total: 8, name: 'Armin Hermann - Get Naughty' })).toEqual(
      { position: '3 of 8 upgraded', message: 'Upgrading · Armin Hermann - Get Naughty', share: 3 / 8 });
    expect(upgradeProgress({ done: 8, total: 8, name: null })).toEqual({ position: '8 of 8 upgraded', message: 'Upgrading', share: 1 });
    expect(upgradeProgress({ done: 0, total: 0, name: null }).share).toBeNull();
  });
});

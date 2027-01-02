// Fake mode only: replays the recorded engine streams (tests/fixtures/*.jsonl) as if a real run was going on.
import syncRaw from '$fixtures/hub_events_sync.jsonl?raw';
import stoppedRaw from '$fixtures/hub_events_stopped.jsonl?raw';
import type { HubEvent } from '../events';
import type { JobSnap } from '../types';
import { jobFinished } from './problemWords';
import { runEndTitle } from './runs';

/** Fixture Spotify ids → the fake library's ids (same tracks, see data.ts). */
export const ID_MAP: Record<string, string> = {
  '4uLU6hMCjMI75M1A2tKUQC': 't1', '1301WleyT98MSxVHPZCA6M': 't3',
  '3n3Ppam7vgaVa1iaRUc9Lp': 't5', '2takcwOaAZWiXQijPHIx7B': 't4', '7ouMYWpwJ422jRcDASZB7P': 't2',
};
function mapIds(raw: string): string {
  let out = raw;
  for (const [a, b] of Object.entries(ID_MAP)) out = out.split(a).join(b);
  return out;
}
/** A recorded stream as events; its `JobFinished` lines predate `said`, so the fake words them as the engine does now */
const parse = (raw: string): HubEvent[] => mapIds(raw).split('\n').filter((l) => l.trim()).map((l) => {
  const e = JSON.parse(l) as HubEvent;
  return e.type === 'JobFinished' ? jobFinished(e) : e;
});
export const STREAMS = { sync: parse(syncRaw), stopped: parse(stoppedRaw) };

/** The 1-based line of the `nth` (0-based) event that `pred` matches. Finds moments by what happens, not by a fixed
 *  line number, so a re-recorded fixture keeps the moments; throws when there is no such event. */
export function lineOf(evs: HubEvent[], pred: (e: HubEvent) => boolean, nth = 0): number {
  let seen = 0;
  for (let i = 0; i < evs.length; i++) if (pred(evs[i]) && seen++ === nth) return i + 1;
  throw new Error(`no event #${nth} matches in the recorded stream`);
}
const sync = STREAMS.sync;
/** 1-based fixture line of the sync job's JobStarted (the refresh job comes first). */
export const SYNC_START_LINE = lineOf(sync, (e) => e.type === 'JobStarted' && e.kind === 'sync');
/** Moments of the recorded sync the fake scenarios start or stop at (1-based lines). */
export const SYNC_LINES = {
  /** the job has said nothing but that it started: the window reads "Reading playlists" */
  started: SYNC_START_LINE,
  /** the first action's search ("1 of 5 · Searching") */
  searching: lineOf(sync, (e) => e.type === 'StepChanged' && e.step === 'search'),
  /** mid-download of "non stop" (t5): its second download Progress */
  downloading: lineOf(sync, (e) => e.type === 'Progress' && e.track_id === 't5' && e.step === 'download', 1),
  /** "non stop" (t5) is in its conversion: the sync:converting scenario freezes here */
  converting: lineOf(sync, (e) => e.type === 'StepChanged' && e.track_id === 't5' && e.step === 'convert'),
  /** Get Naughty's source is chosen, the protection pause comes next */
  sourceBeforePause: lineOf(sync, (e) => e.type === 'SourceChosen' && e.track_id === 't2'),
  /** the protection pause before Get Naughty (the searches before it have used up part: about 9 of 22 s left) */
  inPause: lineOf(sync, (e) => e.type === 'Waiting' && e.kind === 'between'),
  /** Gone Track's (t3) fallback search started: the errors scenario crashes after it */
  crash: lineOf(sync, (e) => e.type === 'StepChanged' && e.track_id === 't3' && e.step === 'search', 1),
};

/** The `freeze` of the fake's URL: a 1-based fixture line, or the name of one of SYNC_LINES ("downloading": the
 *  `syncing` scenario stands still where it starts, so a screenshot doesn't depend on how long the page took to come
 *  up). null when there is none (or it names nothing). */
export function freezeLine(raw: string | null): number | null {
  if (!raw) return null;
  const n = Number(raw);
  if (Number.isFinite(n)) return Number.isInteger(n) && n > 0 ? n : null;
  return Object.hasOwn(SYNC_LINES, raw) ? (SYNC_LINES as Record<string, number>)[raw] : null;
}

/** An event's type → the types it makes untrue (jobs.py ENDS); a `StepChanged` also ends the `Progress` of another step.
 *  `Message` and `ReadingPlaylist` are the one thing the run says now. */
const SAID = ['Message', 'ReadingPlaylist'];
const ENDS: Record<string, string[]> = {
  ActionStarted: ['StepChanged', 'Progress', 'Waiting', 'SourceChosen', 'Checked', ...SAID],
  ActionFinished: SAID,
  SourceChosen: ['Progress', 'Checked'],
  StepChanged: ['Waiting'],
  Message: ['ReadingPlaylist'],
  ReadingPlaylist: ['Message'],
};

/** `last` (type → the newest event of that type) after `e`, without what `e` made untrue (jobs.py last_events). */
export function lastEvents(last: Record<string, any>, e: { type: string; step?: string; level?: string }):
  Record<string, any> {
  if (e.type === 'Message' && e.level === 'debug') return { ...last };
  const over = new Set(ENDS[e.type] ?? []);
  if (e.type === 'StepChanged' && last.Progress?.step !== e.step) over.add('Progress');
  return { ...Object.fromEntries(Object.entries(last).filter(([type]) => !over.has(type))), [e.type]: e };
}

/** What Python's job_status() keeps per job (jobs.py Job). */
export class JobRecord {
  last: Record<string, any> = {};
  usage: Record<string, any> = {};
  results: any[] = [];
  finished: any | null = null;
  running = true;
  stopping = false;
  constructor(public id: string, public kind: string, public track_id: string | null, public started: string,
    public batch_kind: JobSnap['batch_kind'] = null) {}
  record(e: HubEvent): void {
    this.last = lastEvents(this.last, e);
    if (e.type === 'AccountUsage') this.usage[e.service] = e;
    if (e.type === 'ActionFinished') this.results.push(e);
    if (e.type === 'JobFinished') { this.finished = e; this.running = false; this.stopping = false; }
  }
  snapshot(): JobSnap {
    return { id: this.id, kind: this.kind, track_id: this.track_id, started: this.started, batch_kind: this.batch_kind, running: this.running,
      stopping: this.stopping, last: { ...this.last }, usage: Object.values(this.usage), results: [...this.results], finished: this.finished,
      actions: [...(this.last.RunStarted?.actions ?? [])] };
  }
}

export function delayOf(e: HubEvent, speed: number): number {
  // the Auto-upgrade phase's batch takes about 700 ms a track (as the fake's own Same track batches)
  return ((e.type === 'Waiting' || e.type === 'Progress') ? 1000 : e.type === 'BatchProgress' ? 700 : 150) / Math.max(0.01, speed);
}

/** Where a replay stands for a screenshot: 'heading' to its freeze line, 'frozen' there, 'live' on its own timers with
 *  no freeze line (what it shows depends on when it is looked at). */
export type FreezeState = 'heading' | 'frozen' | 'live';

export type ReplayOpts = {
  events: HubEvent[];          // the whole stream
  from: number;                // 1-based line to start with
  jobId: string;
  speed: number;
  freeze?: number | null;      // stop after this 1-based line and wait (screenshots)
  /** Where the replay stands (`FreezeState`), so a screenshot can wait for its picture or refuse to be taken; null when
   *  it has ended (a Stop, its end, or cancelled). */
  onFreeze?: (state: FreezeState | null) => void;
  reportPath: string;
  emit: (e: HubEvent) => void;
  onDone?: () => void;
  /** turns the last part into a crash: stop after this line, then the run filed with its crash note (RunFinished
   *  exit 1) and JobFinished crashed carrying that report, as jobs.sync_work does */
  crashAfter?: number | null;
  /** the 0-based index in `events` of the first event of the sync's Auto-upgrade phase (or where it would be): the phase
   *  has been reached once an event from there on is out (`phaseReached`) */
  phaseFrom?: number | null;
};

/** Rewrites a fixture event for this replay: the job id, the report path. */
export function rewrite(e: HubEvent, jobId: string, reportPath: string): HubEvent {
  if (e.type === 'JobFinished' && e.result?.report) {
    // the recorded fixtures predate the plan binding: their `new_since_preview` count is a list now, and nothing was new
    const { new_since_preview: _count, ...result } = e.result as Record<string, unknown>;
    return { ...e, job_id: jobId, result: { ...result, new_since_plan: [], report: reportPath } };
  }
  if (e.type === 'JobStarted' || e.type === 'JobFinished') return { ...e, job_id: jobId } as HubEvent;
  if (e.type === 'RunFinished') return { ...e, report_path: reportPath };
  return e;
}

export class Replay {
  private i: number;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private stopping = false;
  private inDownload = false;
  done = false;
  constructor(private o: ReplayOpts) { this.i = o.from - 1; }

  /** The run got as far as its last phase (a Stop before it means no phase; a Stop in it ends the batch). */
  get phaseReached(): boolean { return this.o.phaseFrom != null && this.i > this.o.phaseFrom; }

  start(): void { this.mark(this.o.freeze ? 'heading' : 'live'); this.schedule(); }
  cancel(): void { if (this.timer) clearTimeout(this.timer); this.timer = null; this.done = true; this.mark(null); }

  /** Tells `onFreeze` where the replay stands, once per change */
  private marked: FreezeState | null = null;
  private mark(state: FreezeState | null): void {
    if (state === this.marked) return;
    this.marked = state;
    this.o.onFreeze?.(state);
  }

  /** Stop safely: ends after the current action (at once when it hasn't started downloading yet). */
  stop(): void {
    this.stopping = true;
    if (!this.inDownload && this.timer) { clearTimeout(this.timer); this.timer = null; this.endStopped(); }
  }

  private schedule(): void {
    if (this.done) return;
    const e = this.o.events[this.i];
    if (!e) return this.finish();
    if (this.o.freeze && this.i + 1 > this.o.freeze) return this.mark('frozen');      // frozen: wait forever
    this.timer = setTimeout(() => this.step(), delayOf(e, this.o.speed));
  }

  private step(): void {
    this.timer = null;
    const e = rewrite(this.o.events[this.i], this.o.jobId, this.o.reportPath);
    if (this.stopping && e.type === 'ActionStarted') return this.endStopped();
    if (e.type === 'StepChanged') this.inDownload = e.step !== 'search';
    if (e.type === 'ActionStarted' || e.type === 'ActionFinished') this.inDownload = false;
    if (this.stopping && e.type === 'Waiting') { this.i++; return this.schedule(); }  // stop ends pauses at once
    this.o.emit(e);
    this.i++;
    if (this.o.crashAfter && this.i >= this.o.crashAfter) return this.crash();
    if (e.type === 'JobFinished') return this.finish();
    if (this.stopping && e.type === 'ActionFinished') return this.endStopped();
    this.schedule();
  }

  private endStopped(): void {
    if (this.done) return;
    const tail = STREAMS.stopped.slice(-2).map((e) => rewrite(e, this.o.jobId, this.o.reportPath));
    this.o.emit(tail[0]);
    this.o.emit(tail[1]);
    this.finish();
  }

  private crash(): void {
    const report = this.o.reportPath;
    this.o.emit({ type: 'RunFinished', exit_code: 1, report_path: report, kind: 'sync', crashed: true,
      title_text: runEndTitle('crashed', 'sync') });
    this.o.emit(jobFinished({ job_id: this.o.jobId, kind: 'sync', ok: false, problem: 'crashed',
      message: "The sync stopped unexpectedly. Everything done up to then is saved, and the next sync carries on from there.",
      result: { exit_code: 1, report, actions: this.actions(), new_since_plan: [] }, service: null }));
    this.finish();
  }

  /** How many actions the replayed run planned (its RunStarted), for the crashed sync's result. */
  private actions(): number {
    const started = this.o.events.find((e) => e.type === 'RunStarted');
    return started && started.type === 'RunStarted' ? started.total : 0;
  }

  private finish(): void {
    if (this.done) return;
    this.done = true;
    this.mark(null);
    this.o.onDone?.();
  }
}

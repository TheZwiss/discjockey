// Keeps the last 50 JobFinished events by job id. JobFinished can arrive before the bridge call that started the
// job returns (two different paths from Python), so runJob checks this cache first.
import { onEvent, type EventOf } from '../bridge/events';
import type { ProblemWords } from '../bridge/types';
import { WINDOW_CRASH } from '../copy';

/** A finished job as the window waits on it: a failed one always with its words (`said`). */
export type JobFinished = EventOf<'JobFinished'> & ({ ok: true } | { ok: false; said: ProblemWords });
export const KEEP_FINISHED = 50;

const finished = new Map<string, JobFinished>();
const waiters = new Map<string, ((e: JobFinished) => void)[]>();

onEvent((e) => {
  if (e.type !== 'JobFinished') return;
  // a log written before the engine sent `said` has none: the crash words
  const fin = (e.ok || e.said ? e : { ...e, said: WINDOW_CRASH }) as JobFinished;
  finished.set(e.job_id, fin);
  while (finished.size > KEEP_FINISHED) finished.delete(finished.keys().next().value as string);
  const ws = waiters.get(e.job_id);
  waiters.delete(e.job_id);
  for (const w of ws ?? []) w(fin);
});

export function finishedJob(job_id: string): JobFinished | undefined {
  return finished.get(job_id);
}

/** Resolves with the JobFinished of this job, at once when it already arrived. */
export function waitForJob(job_id: string): Promise<JobFinished> {
  const done = finished.get(job_id);
  if (done) return Promise.resolve(done);
  return new Promise((resolve) => {
    waiters.set(job_id, [...(waiters.get(job_id) ?? []), resolve]);
  });
}

/** Tests only. */
export function _resetJobs(): void {
  finished.clear();
  waiters.clear();
}

// What the import card shows of the engine's `import_status` and the window's own import job (plan library stage 4, W6;
// phase 6 E3-1..E3-5). The card's words, bar, tones, stopping and Continue are the engine's, as sent; the one thing the
// window adds is the live line: while this window's own import runs, its newest `ImportProgress` event is fresher than
// the last read. Pure, so the table test pins every state.
import type { ImportStatus, JobSnap, MarkTone } from '$lib/bridge/types';

export type ImportCardView = {
  /** the phase line or the state's sentence */
  line: string;
  /** the bar's fill, 0 to 1; null: no count */
  share: number | null;
  /** Stop was asked and the import has not ended yet */
  stopping: boolean;
  /** the colour of the state's mark (not drawn while it runs) */
  markTone: MarkTone;
  /** Continue import may be offered (the page also needs somewhere to put it) */
  continueOffered: boolean;
};

/**
 * `job` is the hub's write job. Its newest event speaks for the card while the import it started runs, and for the
 * moment after it ended until the next read says so too (the card would step back to a read up to a second old).
 * Another process's import (`status.job_id` is not `job`'s) is shown as read: the flow reads it again every second.
 */
export function importCardView(status: ImportStatus, job: JobSnap | null): ImportCardView {
  const ownImport = job?.kind === 'import';
  const running = ownImport && job.running;                                            // started, no read has said so yet
  const justEnded = ownImport && !job.running && status.state === 'running' && status.job_id === job.id;
  const live = running || justEnded ? job.last?.ImportProgress ?? null : null;
  return { line: live?.text ?? status.state_text ?? '', share: live ? live.share : status.share, stopping: status.stopping,
    markTone: status.mark_tone, continueOffered: status.can_continue && !running };
}

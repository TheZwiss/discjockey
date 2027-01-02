// Fake mode only: a run as the fake files it, counted and said as the engine does it (views.py `run_counts` and
// `run_detail`, words.py `run_did_text`; tests/fixtures/parity/sync.json pins both).
import type { Result, RunCounts, RunDetail } from '../types';
import { byQuality, isoLocal, PART_LABELS, PROBLEM_SECTIONS, SECTION_LABELS, type FakeRun, type FakeTrack } from './data';

/** As views.py: the sections of a file that is lossless or lossy when the run got it. */
const LOSSLESS_SECTIONS = ['new_lossless', 'redownloaded', 'bought', 'replaced', 'swapped', 'added_new', 'upgraded',
  'placed_missing'];
const LOSSY_SECTIONS = ['new_not_lossless', 'fake'];
/** As views.NEW_FILE_SECTIONS and UPGRADED_SECTIONS: a new file in the library, and a better version of a song. */
const NEW_FILE_SECTIONS = ['new_lossless', 'new_not_lossless', 'fake', 'redownloaded', 'bought', 'replaced', 'added_new'];
const UPGRADED_SECTIONS = ['swapped', 'upgraded', 'placed_missing'];
const MOVED_SECTIONS = ['moved', 'adopted'];
const CHECKED_STATUSES = ['lossless', 'not_lossless', 'fake_lossless'];

/** `views.run_counts`: what a run did, from its results. The newer counts are of songs, each once; the older three of rows. */
export function runCounts(results: Partial<Result>[]): RunCounts {
  const added = new Set<string>();
  const upgraded = new Set<string>();
  const moved = new Set<string>();
  const needs = new Set<string>();
  const notFound = new Set<string>();
  const files = new Map<string, Partial<Result>>();   // per song, the result that last gave it a file
  let lossless = 0;
  let lossy = 0;
  let problems = 0;
  for (const r of results) {
    const { section = '', status = null, track_id: id } = r;
    if (LOSSLESS_SECTIONS.includes(section) && status === 'lossless') lossless++;
    else if (LOSSY_SECTIONS.includes(section) || (LOSSLESS_SECTIONS.includes(section) && status !== null)) lossy++;
    if (PROBLEM_SECTIONS.includes(section)) problems++;
    if (!id) continue;
    if (NEW_FILE_SECTIONS.includes(section)) {
      added.add(id);
      files.set(id, r);
    } else if (UPGRADED_SECTIONS.includes(section)) {
      upgraded.add(id);
      files.set(id, r);
    } else if (MOVED_SECTIONS.includes(section)) {
      moved.add(id);
    } else if (PROBLEM_SECTIONS.includes(section)) {
      needs.add(id);
      if (section === 'missing') notFound.add(id);
    }
  }
  const addedFiles = [...added].map((id) => files.get(id)!);
  const checked = addedFiles.length > 0 && addedFiles.every((r) => CHECKED_STATUSES.includes(r.status ?? ''));
  return { lossless, lossy, problems, moved: moved.size, added: added.size,
    by_quality: checked ? byQuality(addedFiles.map((r) => ({ status: r.status, cutoff_hz: r.cutoff_hz ?? null }) as FakeTrack)) : null,
    upgraded: upgraded.size, needs_you: needs.size, not_found: notFound.size };
}

/** `words.run_did_text`: what a run did, in one line. */
export function runDidText(counts: RunCounts): string {
  const number = (n: number) => n.toLocaleString('en-US');
  const parts = (['added', 'upgraded', 'moved'] as const).filter((key) => counts[key]).map((key) => `${number(counts[key])} ${key}`);
  if (counts.needs_you) parts.push(`${number(counts.needs_you)} ${counts.needs_you === 1 ? 'needs' : 'need'} you`);
  return parts.join(', ') || 'nothing changed';
}

/** A run as the fake keeps it, filed from its results (`views.run_detail`; `when_text` is added when it is answered). */
export function runDetail(id: string, started: Date, duration_s: number, exit_code: number, results: Result[],
  stopped_after: number | null, upgrades_ready: number, auto_upgrade: RunDetail['auto_upgrade'] = null): FakeRun {
  const sections: Record<string, Result[]> = {};
  for (const r of results) (sections[r.section] ??= []).push(r);
  const newFiles = results.filter((r) => NEW_FILE_SECTIONS.includes(r.section) && r.path).map((r) => r.path!);
  return {
    run_id: id, id: `report:${id}`, kind: 'sync', started: isoLocal(started),
    finished: isoLocal(new Date(started.getTime() + duration_s * 1000)), duration_s,
    exit_code, counts: runCounts(results),
    stopped_after, sections, needs_you: results.filter((r) => PROBLEM_SECTIONS.includes(r.section) && r.track_id),
    for_rekordbox: { new_files: newFiles.length, folders: [...new Set(newFiles.map((p) => p.slice(0, p.lastIndexOf('/'))))].sort() },
    upgrades_ready, report_md: `reports/${id}.md`, queued: results.filter((r) => r.section === 'queued').length,
    folder_order: [], auto_upgrade, section_labels: SECTION_LABELS, part_labels: PART_LABELS,
  };
}

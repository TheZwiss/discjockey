// The fixed words of the "Wrong song?" dialog, and the two things it still works out: a version's length as minutes,
// and the line under a running download. What a version says and offers is the engine's (`Candidate`).
import type { Candidate } from '$lib/bridge/types';
import type { RunState } from '$lib/stores/run';
import { duration } from '$lib/format';

export const SEARCHING = 'Searching Qobuz, YouTube Music, SoundCloud and YouTube…';
export const SEARCH_BLOCKED = "Searching isn't possible while a sync runs.";
export const NOTHING_FOUND = 'Nothing found. Paste a link if you know one.';
export const NONE_CONFIRM = {
  title: 'None of these?', confirm_label: 'None of these', tone: 'danger' as const,
  body: 'The current file moves to Superseded, and the next sync searches again. Your playlists stay as they are.',
};

export function lengthText(c: Pick<Candidate, 'duration_s'>): string {
  return c.duration_s === null ? '–' : duration(c.duration_s);
}

/** The line under the progress bar while a "Use this" / "Use link" download runs. */
export function progressText(r: Pick<RunState, 'step' | 'progress'>): string {
  const p = r.progress;
  switch (r.step) {
    case 'download':
      return p && p.unit === 'bytes' && p.total ? `Downloading… ${Math.round((p.done / p.total) * 100)} %` : 'Downloading…';
    case 'check': return 'Checking the length…';
    case 'convert': return 'Converting…';
    case 'analyse': case 'compare': return 'Checking the file…';
    case 'search': return 'Looking up this version…';
    default: return 'Starting…';
  }
}
export function progressValue(r: Pick<RunState, 'step' | 'progress'>): number | null {
  const p = r.progress;
  if (!p || !p.total || p.step !== r.step) return null;
  return p.done / p.total;
}

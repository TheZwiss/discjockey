// Fake mode only: what the engine says of a run at work (`ActionStarted`, `StepChanged`, `ActionFinished.steps`,
// `SourceChosen`, `Checked`, `AccountUsage`, `Progress`, `BatchProgress.share`), as discjockey/words.py makes it (parity
// cases `song_*`, `step_*`, `from_*`, `length_*`, `usage_*`, `progress_*`, `share_*`, `left_*`). A replayed event brings
// its own words from the recorded log.
import { sourceHowWords } from '../../copy';
import { artistTitle, duration } from '../../format';
import type { HubEvent, Step } from '../events';
import type { SourceHow } from '../types';
import { SERVICE_TITLES } from './accountWords';
import { SOURCE_FULL } from './data';

/** `words.STEP_WORDS`: the name of each step and what it says while it runs; keys in `events.STEPS`' order. */
export const STEP_WORDS: Record<Step, { name: string; doing: string }> = {
  search: { name: 'Search', doing: 'Searching' },
  download: { name: 'Download', doing: 'Downloading' },
  check: { name: 'Check', doing: 'Checking' },
  convert: { name: 'Convert', doing: 'Converting' },
  analyse: { name: 'Analyse', doing: 'Analysing' },
  compare: { name: 'Compare', doing: 'Comparing' },
};

const count = (n: number): string => n.toLocaleString('en-US');

const sourceTitle = (source: string): string => (SOURCE_FULL as Record<string, string>)[source] ?? source;

/** `words.from_text`: where a download comes from and how it was found; the name alone without a how. */
export function fromText(source: string, how: SourceHow | null): string {
  return [sourceTitle(source), sourceHowWords(how)].filter(Boolean).join(' · ');
}

/** `words.length_check_text`: the length check as a line; null when a length is not known (0). */
export function lengthCheckText(fileS: number, trackS: number, ok: boolean): string | null {
  if (!fileS || !trackS) return null;
  const file = duration(fileS), track = duration(trackS);
  return ok ? `Length matches (${file} = playlist ${track})` : `Length differs (${file}, playlist ${track})`;
}

/** `words.usage_text`: how much of a service's daily limit is used. */
export function usageText(service: string, used: number, allowance: number): string {
  const name = (SERVICE_TITLES as Record<string, string>)[service] ?? service;
  return `${name} ${count(used)} of ${count(allowance)} today`;
}

/** `words.done_share`: how much of `total` is done, 0..1; null without a total. */
export const doneShare = (done: number, total: number | null): number | null =>
  (total === null || total <= 0 ? null : Math.max(0, Math.min(1, done / total)));

const megabytesWords = (bytes: number): string =>
  (bytes / 1e6).toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** `words.progress_text`: how much of how much ("3.2 of 41.0 MB", "0:05 of 3:12"); the amount done alone without a
 *  size, and never more done than the total. */
export function progressText(done: number, total: number | null, unit: 'bytes' | 'seconds'): string {
  const known = total !== null && total > 0;
  const shown = known ? Math.min(done, total) : done;
  if (unit === 'bytes') {
    return known ? `${megabytesWords(shown)} of ${megabytesWords(total)} MB` : `${megabytesWords(shown)} MB`;
  }
  return known ? `${duration(shown)} of ${duration(total)}` : duration(shown);
}

/** `words.seconds_left_text`: "12 s left", rounded up; null when not known or nothing is left. */
export function secondsLeftText(seconds: number | null): string | null {
  if (seconds === null || seconds <= 0) return null;
  return `${count(Math.max(1, Math.ceil(Math.round(seconds * 1000) / 1000)))} s left`;
}

const stepNames = (kind: string): string[] => (kind === 'adopt_bought' ? []
  : Object.entries(STEP_WORDS).filter(([step]) => step !== 'compare' || kind === 'upgrade').map(([, w]) => w.name));

const songStartText = (kind: string): string =>
  (kind === 'adopt_bought' ? 'Adding the bought file' : STEP_WORDS.search.doing);

const afterThisText = (left: number): string => (left ? `after that ${count(left)} more` : 'last one');

/** The four words an `ActionStarted` carries, from the song's facts. */
export function songStart(kind: string, artists: string[], title: string, index: number, total: number):
  { name: string; steps: string[]; text: string; after_text: string } {
  return { name: artistTitle(artists.join(', '), title) || '?', steps: stepNames(kind), text: songStartText(kind),
    after_text: afterThisText(total - index) };
}

/** The two words a `StepChanged` carries, from its step. */
export const stepWords = (step: Step): { text: string; number: number } =>
  ({ text: STEP_WORDS[step].doing, number: Object.keys(STEP_WORDS).indexOf(step) + 1 });

/** An event the fake makes by hand, with the words the engine's own event would fill. */
export function withWords(event: HubEvent): HubEvent {
  switch (event.type) {
    case 'StepChanged':
      return { ...event, ...stepWords(event.step) };
    case 'SourceChosen':
      return { ...event, source_name: sourceTitle(event.source), from_text: fromText(event.source, event.query_kind) };
    case 'Checked':
      return { ...event, text: lengthCheckText(event.file_duration_s, event.track_duration_s, event.ok) };
    case 'AccountUsage':
      return { ...event, text: usageText(event.service, event.used, event.allowance) };
    case 'Progress':   // `left_text` comes from the rate, so it is the maker's (the engine's Tracker), null without one
      return { ...event, left_text: event.left_text ?? null,
        text: progressText(event.done, event.total, event.unit), share: doneShare(event.done, event.total) };
    case 'BatchProgress':
      return { ...event, share: doneShare(event.done, event.total) };
    default:
      return event;
  }
}

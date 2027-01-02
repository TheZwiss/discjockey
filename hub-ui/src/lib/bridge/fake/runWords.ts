// Fake mode only: what the engine says of a run at work (`ActionStarted`, `StepChanged`, `ActionFinished.steps`,
// `SourceChosen`, `Checked`, `AccountUsage`, `Progress`, `BatchProgress.share`, a job's progress line), as
// discjockey/words.py makes it (parity cases `song_*`, `position_*`, `line_*`, `step_*`, `from_*`, `length_*`,
// `usage_*`, `progress_*`, `share_*`, `left_*`, `reading_*`), and the badge of a finished song (`ActionFinished.badge`, a run's
// rows; `badge_*`) and the counts of a run's results so far (`tally_*`). A replayed event brings its own words from the
// recorded log.
import { sourceHowWords } from '../../copy';
import { artistTitle, duration } from '../../format';
import type { HubEvent, Step } from '../events';
import type { Quality, Result, ResultBadge, ResultCounts, SourceHow } from '../types';
import { SERVICE_TITLES } from './accountWords';
import { PROBLEM_SECTIONS, qualityLabel, qualityOf, SOURCE_FULL, SOURCE_NAMES, type FakeTrack } from './data';
import { estimateText } from './limitsWords';
import { runMinutes } from './minutes';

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

/** `words.position_text`: which song of the run is in work, "4 of 6". */
const positionText = (index: number, total: number): string => `${count(index)} of ${count(total)}`;

/** `words.run_left_text`: how long the downloads still to come take, "~25 min left"; null when none is. */
const runLeftText = (minutes: number): string | null => (minutes > 0 ? `${estimateText(minutes)} left` : null);

/** Where the run stands as an `ActionStarted` carries it: the position, the share of the run behind the song, and the
 *  time the downloads left today (this song's included) take. */
export const runPosition = (index: number, total: number, downloadsLeft: number):
  { position_text: string; share: number | null; left_text: string | null } =>
  ({ position_text: positionText(index, total), share: doneShare(index - 1, total),
    left_text: runLeftText(runMinutes(downloadsLeft)) });

/** `words.reading_text`: which playlist is read, among all of them, from 1 (`ReadingPlaylist.text`). */
export const readingText = (index: number, total: number, folder: string): string =>
  `Reading your playlists · ${count(index)} of ${count(total)} · ${folder}`;

/** `words.job_line`: the one line a job's progress is said in (`ConsoleBusy.line`). */
export function jobLine(f: { step?: string | null; done?: number | null; total?: number | null;
  position_text?: string | null; item?: string | null; message?: string | null }): string | null {
  if (f.step === 'reading playlists') return readingText((f.done ?? 0) + 1, f.total!, f.item!);
  if (f.total === null || f.total === undefined) return f.message || null;
  const line = f.position_text || `${count(f.done ?? 0)} of ${count(f.total)}`;
  return f.item ? `${line} · ${f.item}` : line;
}

/** The two words a `StepChanged` carries, from its step. */
export const stepWords = (step: Step): { text: string; number: number } =>
  ({ text: STEP_WORDS[step].doing, number: Object.keys(STEP_WORDS).indexOf(step) + 1 });

/** `views.FILE_SECTIONS`: the sections whose line has a file to picture. */
const FILE_SECTIONS = new Set(['new_lossless', 'new_not_lossless', 'fake', 'upgrade_ready', 'swapped', 'placed_missing',
  'added_new', 'upgraded', 'converted', 'renamed', 'bought', 'replaced', 'redownloaded', 'adopted']);

const PROBLEM_BADGES: Record<string, string> = { network: 'NO INTERNET', qobuz: 'QOBUZ PROBLEM' };

const RESULT_LINES: Record<Quality, string | null> = { lossless: 'full spectrum up to 22 kHz',
  good_lossy: 'lossy, hard to hear', weak: 'audibly lossy', fake: 'not really lossless', missing: null };

/** `views.QUALITY_CHIPS`: the filter of a live list a quality falls under. */
const QUALITY_CHIPS: Record<Quality, ResultBadge['chip']> = { lossless: 'lossless', good_lossy: 'lossy', weak: 'lossy',
  fake: 'lossy', missing: null };

/** `words.result_row_text`: the badge as a list of songs says it. */
function rowText(text: string, chip: ResultBadge['chip'], source: string | null | undefined,
  errorKind: string | null | undefined): string {
  if (chip === 'problems' && errorKind === 'network') return `${PROBLEM_BADGES.network} · retried next run`;
  if (chip === 'lossy' && source) return `${text} · ${(SOURCE_NAMES as Record<string, string>)[source] ?? source}`;
  return text;
}

/** `views.add_result`: the counts of a run's results so far with one more of filter `chip`. */
export function addResult(before: ResultCounts | null | undefined, chip: ResultBadge['chip']): ResultCounts {
  const counts = { ...(before ?? { all: 0, lossless: 0, lossy: 0, problems: 0 }) };
  counts.all += 1;
  if (chip) counts[chip] += 1;
  return counts;
}

/** `views.result_badge`: a finished song's badge, its words, its filter and the file its picture is of. */
export function resultBadge(res: Pick<Result, 'section'> & Partial<Result>): ResultBadge {
  const { section, status, error_kind: errorKind } = res;
  const upgrade = section === 'upgrade_ready';
  const problem = PROBLEM_SECTIONS.includes(section);
  let quality: Quality | null = null;
  let text = section.replace(/_/g, ' ').toUpperCase();
  if (section === 'moved') text = `MOVED → ${res.folder}`;
  else if (upgrade) {
    // the found file's quality; a report from before `found_status`: a Qobuz find is lossless
    const found = res.found_status ?? (res.source === 'qobuz' ? 'lossless' : 'not_lossless');
    quality = qualityOf({ status: found, cutoff_hz: null } as FakeTrack);
    text = 'UPGRADE READY';
  } else if (problem) {
    quality = 'missing';
    text = section === 'missing' ? 'NOT FOUND' : (PROBLEM_BADGES[errorKind ?? ''] ?? 'PROBLEM');
  } else if (status && status !== 'missing') {
    const checked = { status, cutoff_hz: res.cutoff_hz ?? null } as FakeTrack;
    quality = qualityOf(checked);
    text = qualityLabel(checked);
  }
  let line = quality ? RESULT_LINES[quality] : null;
  if (upgrade) line = 'a better version waits for you';
  else if (problem) line = section !== 'missing' && errorKind === 'network' ? 'tried again next run' : null;
  const chip = problem ? 'problems' : quality ? QUALITY_CHIPS[quality] : null;
  return { tone: quality ?? (section === 'moved' ? 'other' : 'muted'), quality, text,
    row_text: rowText(text, chip, res.source, errorKind), chip, line_text: line,
    picture: res.track_id && FILE_SECTIONS.has(section) ? (upgrade ? 'upgrade' : 'current') : null };
}

/** An event the fake makes by hand, with the words the engine's own event would fill. */
export function withWords(event: HubEvent): HubEvent {
  switch (event.type) {
    case 'ActionStarted': {   // `downloads_left` comes from the run, so it is the maker's (the Executor), 0 without one
      const downloads_left = event.downloads_left ?? 0;
      return { ...event, ...songStart(event.action.kind, event.action.track.artists, event.action.track.title,
        event.index, event.total), downloads_left, ...runPosition(event.index, event.total, downloads_left) };
    }
    case 'ActionFinished': {   // `share` and `counts` come from the run, so they are the maker's (the Executor's);
      const badge = resultBadge(event.result);   // without them: no share, and the counts of this result alone
      return { ...event, badge, share: event.share ?? null, counts: event.counts ?? addResult(null, badge.chip) };
    }
    case 'StepChanged':
      return { ...event, ...stepWords(event.step) };
    case 'ReadingPlaylist':
      return { ...event, text: readingText(event.index, event.total, event.folder) };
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

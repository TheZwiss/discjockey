// Fake mode only: what the engine says of the song a run has in work (`ActionStarted`, `ActionFinished.steps`), as
// discjockey/words.py makes it (parity cases `song_*`). A replayed event brings its own words from the recorded log.
import { artistTitle } from '../../format';
import type { Step } from '../events';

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

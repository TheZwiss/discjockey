// Fake mode only: what a version of "Wrong song?" offers and says, as discjockey/hub/views.py `candidate_words` and
// words.py say it: the window's own functions, moved here with the engine's rules.
import type { Candidate } from '../types';

type Built = Pick<Candidate, 'source' | 'artist' | 'length_diff_s' | 'length_ok' | 'score' | 'matches' | 'current' | 'rejected'>;
type CandidateWords = Pick<Candidate, 'length_tone' | 'match_tone' | 'can_use' | 'no_preview_text' | 'line_text'>;

/** `words.no_preview_text` */
export const noPreviewText = (source: string): string | null =>
  (source === 'qobuz' ? 'Qobuz versions have no preview.' : null);

/** `words.version_line` */
const versionLine = (artist: string, current: boolean, rejected: boolean): string =>
  [artist, current ? 'current version' : '', rejected ? 'rejected before' : ''].filter(Boolean).join(' · ');

const tone = (ok: boolean, known: number | null): 'good' | 'warn' | null => (known === null ? null : ok ? 'good' : 'warn');

export const candidateWords = (c: Built): CandidateWords => ({
  length_tone: tone(c.length_ok, c.length_diff_s),
  match_tone: tone(c.matches, c.score),
  can_use: !(c.current || c.rejected),
  no_preview_text: noPreviewText(c.source),
  line_text: versionLine(c.artist, c.current, c.rejected),
});

// Fake mode: the result of the four switches (`hide`/`unhide`, `never`/`download`; issue 39 V4.6), as the engine builds it:
// one row per song, the one line over them, every song skipped ends the job `changed` with the result kept. The words are
// the engine's (discjockey/words.py SWITCH_*; fake/switches.test.ts reads words.py and pins each one).
import type { SwitchItemResult, SwitchResult } from '../types';

type Switch = SwitchResult['switch'];

export const SWITCH_DONE: Record<Switch, string> = {
  hide: 'Hidden from the to-do list.', unhide: 'Back on the to-do list.',
  never: 'Left out of every sync: it is never downloaded.', download: 'The sync can download it again.',
};
export const SWITCH_ALREADY: Record<Switch, string> = {
  hide: 'Hidden already: nothing to change.', unhide: 'On the to-do list already: nothing to change.',
  never: 'Set to never download already: nothing to change.', download: 'Not set to never download: nothing to change.',
};
/** missing.NEVER_BACK: how a song left out of every sync comes back (missingFiles.ts says it too) */
export const NEVER_BACK = (one: string) => `to get ${one} back, choose Download again for it under Never download on the Sync page.`;
const COUNT: Record<Switch, [string, string]> = {
  hide: ['1 song is hidden from the to-do list.', '{n} songs are hidden from the to-do list.'],
  unhide: ['1 song is back on the to-do list.', '{n} songs are back on the to-do list.'],
  never: [`1 song is left out of every sync: ${NEVER_BACK('it')}`,
    `{n} songs are left out of every sync: ${NEVER_BACK('one')}`],
  download: ['1 song can download again.', '{n} songs can download again.'],
};
/** `track never` of a song whose file is there (words.NEVER_KEPT_DONE / NEVER_KEPT_COUNT): nothing is left out today */
export const NEVER_KEPT_DONE = 'Not downloaded again if this file is rejected or lost.';
const NEVER_KEPT_COUNT: [string, string] = [
  '1 song with a file is not downloaded again if that file is rejected or lost: to take this back, choose Allow downloads in its details.',
  "{n} songs with a file are not downloaded again if their files are rejected or lost: to take this back, choose Allow downloads in a song's details.",
];
const SKIPPED: [string, string] = ['1 song is skipped.', '{n} songs are skipped.'];
export const SWITCH_GONE = 'This song is not in your library any more.';
export const NONE_IN_LIBRARY = 'None of these songs is in your library any more.';
export const NOT_IN_PLAN = 'This track is not in the sync plan any more.';
export const NONE_IN_PLAN = 'None of these songs is in the sync plan any more.';

const plural = (n: number, [one, many]: [string, string]) => (n === 1 ? one : many.replace('{n}', String(n)));

/** One row of a switch result: a song done (or already as asked) or skipped with its words. */
export type SwitchRow = Pick<SwitchItemResult, 'track_id' | 'artist' | 'title' | 'state' | 'words'>;

/** `SwitchResult` for `rows` (words.py: the count line, then the skipped count when some were skipped). `there`: the
 *  songs `never` was set on that have their file, counted in a sentence of their own. */
export function switchResult(sw: Switch, rows: SwitchRow[], there: ReadonlySet<string> = new Set()): SwitchResult {
  const results: SwitchItemResult[] = rows.map((r) => ({ ...r, reason: r.state === 'skipped' ? 'changed' : null }));
  const done = results.filter((r) => r.state === 'done').map((r) => r.track_id);
  const skipped = results.filter((r) => r.state === 'skipped').map((r) => r.track_id);
  const kept = done.filter((id) => there.has(id)).length;
  const words = [...(done.length > kept ? [plural(done.length - kept, COUNT[sw])] : []),
    ...(kept ? [plural(kept, NEVER_KEPT_COUNT)] : []), ...(skipped.length ? [plural(skipped.length, SKIPPED)] : [])];
  return { switch: sw, results, done, skipped, words: words.join(' '), recovered: [] };
}

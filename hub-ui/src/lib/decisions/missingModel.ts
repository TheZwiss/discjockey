// The words of the missing files (issue 43, plan docs/2026-11-17-missing-files-plan.md §5.4 and §7): a song whose file
// waits as missing gets Download again (a playlist song not on Never download) or Don't want it (any other, and a second
// button for a Download again song), from its Details foot and from the selection panel (several songs). Pure. The window
// shows the engine's words and counts and decides nothing: which action a song has is `missing.action`, whether it can
// run now is `missing.why_not`. The buttons themselves are drawn from `missing` and `missing.also` (Details) and from
// `missing_files_preview` (the panel's `button`, `ids`, `confirm`, `none_text`), and a job's end is its result's rows.
import type { TodoItem, TrackDetail } from '$lib/bridge/types';
import { plural } from '$lib/format';

/** The selection panel's head: "{k} songs selected". */
export const missingSelectedTitle = (k: number): string => `${plural(k, 'song', 'songs')} selected`;

/** One row of the selection panel: the engine's `will` words, or the main action's `why_not` words; dimmed when the
 *  engine says neither button takes the song (`dim`). */
export type MissingRowWords = { text: string; dim: boolean };
export function missingRowWords(i: Pick<TodoItem, 'missing'>): MissingRowWords {
  const m = i.missing;
  if (!m) return { text: '', dim: true };
  return { text: m.why_not ? m.words ?? '' : m.will, dim: m.dim };
}

/** The details' note for a missing file: the engine's `line` as its title and, as its text, `hint` (To-do, where the
 *  buttons are) or `hint_library` (the Library, whose foot only goes to To-do). */
export type MissingNote = { title: string; text: string };
export function missingNote(track: Pick<TrackDetail, 'missing'>, where: 'todo' | 'library' = 'todo'): MissingNote | null {
  const m = track.missing;
  return m ? { title: m.line, text: where === 'library' ? m.hint_library : m.hint } : null;
}

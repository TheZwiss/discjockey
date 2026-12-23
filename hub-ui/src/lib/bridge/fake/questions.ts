// Fake mode only: the questions Discard and Undo ask with their dry runs, as discjockey/hub/views.discard_confirm,
// .upgrade_undo_confirm, .undo_facts and words.py say them: the window's own decision functions, moved here.
import { count } from '../../format';
import { sentence } from './problemWords';
import type { Confirm } from '../types';

/** What Undo's question reads of one song's check (`views.undo_facts`). */
export type UndoFacts = { reason: string | null; in_rekordbox: boolean };

/** `words.UNDO_ONE`: a check of any other step is a replace */
const UNDO_ONE: Record<string, string> = { converted: 'Undo the conversion', renamed: 'Undo the clean name' };

/** `words.undo_text` */
export const undoText = (reason: string | null): string => UNDO_ONE[reason ?? ''] ?? 'Undo the replace';

export const undoFacts = (check: { reason: string; rekordbox?: { entries: number } | null }): UndoFacts =>
  ({ reason: check.reason, in_rekordbox: check.rekordbox ? check.rekordbox.entries > 0 : check.reason === 'swapped' });

/** `views.discard_confirm` */
export function discardConfirm(n: number): Confirm {
  return { title: n === 1 ? 'Throw away the new version?' : `Throw away ${count(n)} new versions?`,
    body: n === 1 ? 'Your current file stays. This version is not offered again.'
      : 'Your current files stay. These versions are not offered again.',
    confirm_label: 'Discard', tone: 'danger' };
}

/** `words.undo_body` */
function undoBody(reason: string | null, inRekordbox: boolean): string {
  if (reason === 'converted') {
    return `Your old file goes back where it was${inRekordbox ? ', and your rekordbox track plays it again' : ''}.`;
  }
  if (reason === 'renamed') return `Your file gets its old name back${inRekordbox ? ', and your rekordbox track follows it' : ''}.`;
  const back = reason === 'swapped' ? 'Your old audio goes back in the file' : 'Your old file goes back where it was';
  return `${back}. The new version waits in Upgrades ready again.`;
}

/** `words.UNDO_MANY`: what the question counts and what it says goes back */
const UNDO_MANY: Record<string, [string, string]> = {
  replace: ['replaces', 'Your old files go back where they were. The new versions wait in Upgrades ready again.'],
  converted: ['conversions', 'Your old files go back where they were.'],
  renamed: ['clean names', 'Your files get their old names back.'],
  changes: ['changes', 'Your old files and names go back where they were.'],
};

/** `views.upgrade_undo_confirm`: over the songs that will be undone, at least one */
export function upgradeUndoConfirm(checks: UndoFacts[]): Confirm {
  if (checks.length === 1) {
    const { reason, in_rekordbox } = checks[0];
    return { title: `${undoText(reason)}?`, body: undoBody(reason, in_rekordbox), confirm_label: undoText(reason), tone: 'primary' };
  }
  const kinds = new Set(checks.map((c) => (c.reason && c.reason in UNDO_ONE ? c.reason : 'replace')));
  const [what, body] = UNDO_MANY[kinds.size === 1 ? [...kinds][0] : 'changes'];
  const label = `Undo ${count(checks.length)}`;
  return { title: `${label} ${what}?`, body, confirm_label: label, tone: 'primary' };
}

/** `words.skipped_why`: the one reason all share, as a sentence, else null */
export function skippedWhy(reasons: (string | null)[]): string | null {
  const shared = new Set(reasons);
  const why = shared.size === 1 ? [...shared][0] : null;
  return why ? sentence(why) : null;
}

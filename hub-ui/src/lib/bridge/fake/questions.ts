// Fake mode only: the questions Discard and Undo ask with their dry runs, as discjockey/hub/views.discard_confirm,
// .upgrade_undo_confirm and words.py say them: the window's own decision functions, moved here.
import { count } from '../../format';
import { sentence } from './problemWords';
import type { Confirm } from '../types';
import { UNDO_ONE, undoText, type UndoFacts } from './checks';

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
  if (reason === 'placed_missing') {
    const then = inRekordbox ? 'your rekordbox track points at the missing file' : "the song's file is missing";
    return `The new version goes back to Upgrades ready and ${then} again.`;
  }
  const back = reason === 'swapped' ? 'Your old audio goes back in the file' : 'Your old file goes back where it was';
  return `${back}. The new version waits in Upgrades ready again.`;
}

/** `words.UNDO_MANY`: what the question counts and what it says goes back */
const UNDO_MANY: Record<string, [string, string]> = {
  replace: ['replaces', 'Your old files go back where they were. The new versions wait in Upgrades ready again.'],
  converted: ['conversions', 'Your old files go back where they were.'],
  renamed: ['clean names', 'Your files get their old names back.'],
  changes: ['changes', 'Your old files and names go back where they were.'],
  placed_missing: ['replaces', "The new versions go back to Upgrades ready and the songs' files are missing again."],
};

/** `views.upgrade_undo_confirm`: over the songs that will be undone, at least one */
export function upgradeUndoConfirm(checks: Pick<UndoFacts, 'reason' | 'in_rekordbox'>[]): Confirm {
  if (checks.length === 1) {
    const { reason, in_rekordbox } = checks[0];
    return { title: `${undoText(reason)}?`, body: undoBody(reason, in_rekordbox), confirm_label: undoText(reason), tone: 'primary' };
  }
  const kinds = new Set(checks.map((c) => (c.reason && (c.reason in UNDO_ONE || c.reason === 'placed_missing')
    ? c.reason : 'replace')));
  let [what, body] = UNDO_MANY[kinds.size === 1 ? [...kinds][0] : 'changes'];
  if (kinds.size > 1 && kinds.has('placed_missing')) {   // words.UNDO_AS_BEFORE
    if (kinds.size === 2 && kinds.has('replace')) what = 'replaces';
    body = 'Your songs go back to how they were.';
  }
  const label = `Undo ${count(checks.length)}`;
  return { title: `${label} ${what}?`, body, confirm_label: label, tone: 'primary' };
}

/** `words.skipped_why`: the one reason all share, as a sentence, else null */
export function skippedWhy(reasons: (string | null)[]): string | null {
  const shared = new Set(reasons);
  const why = shared.size === 1 ? [...shared][0] : null;
  return why ? sentence(why) : null;
}

/** `words.undo_why_text`: why none of the songs asked can be undone */
export const undoWhyText = (reasons: (string | null)[]): string => skippedWhy(reasons) ?? 'None of these can be undone.';

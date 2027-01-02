// Fake mode only: the questions Discard and Undo ask with their dry runs, as discjockey/hub/views.discard_confirm,
// .upgrade_undo_confirm, .undo_facts and words.py say them: the window's own decision functions, moved here.
import type { SearchGap } from './actions';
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

/** `words.SEARCH_GAP`: why "None of these" is refused for a song no sync would search for (`actions.searchGap`) */
export const SEARCH_GAP: Record<SearchGap, string> = {
  no_playlist: 'This song is in no playlist, so no sync would search for another version: choose one yourself instead.',
  never: 'This song is on Never download, so no sync would download another version after you turn this one down: choose Allow downloads first, '
    + 'or choose a version yourself instead.',
  switched_off: 'Every playlist that holds this song is switched off, so no sync would search for another version: '
    + 'switch one on first, or choose a version yourself instead.',
  sync_off: 'Every playlist that holds this song is switched off on the Sync page, so no sync would search for another '
    + 'version: switch one on there first, or choose a version yourself instead.',
  retry_off: '“Not found last time” is switched off on the Sync page, so no sync would search for another version: '
    + 'switch it on there first, or choose a version yourself instead.',
};

/** `words.DRY_PARKED` */
export const dryParked = (parked: string): string =>
  `The better version waiting for this song in Upgrades ready, ${parked}, would be deleted: it belongs to the file that goes.`;

/** `views.reject_confirm`; `parked`: the better version waiting for the song, which the change deletes */
export function rejectConfirm(parked: string | null): Confirm {
  const body = 'The current file moves to Superseded, and the next sync searches again. Your playlists stay as they are.';
  return { title: 'None of these?', body: parked ? `${body} ${dryParked(parked)}` : body, confirm_label: 'None of these',
    tone: 'danger' };
}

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

// why Discard leaves a song (`words.NO_NEW_VERSION`, `.DISCARD_MISSING_*`)
export const NO_NEW_VERSION = 'No better version is waiting for this track.';
export const DISCARD_MISSING_DOWNLOAD = "Its file is missing: use Download again, which puts this version in, or Don't want it.";
export const DISCARD_MISSING_DONT_WANT = "Its file is missing: put it back, or use Don't want it.";

/** `words.discard_skipped` */
export const discardSkipped = (reason: string, downloadAgain: boolean): string =>
  (reason === 'no_upgrade' ? NO_NEW_VERSION : downloadAgain ? DISCARD_MISSING_DOWNLOAD : DISCARD_MISSING_DONT_WANT);

/** Why a file step can't run while the song's folder or drive isn't there (`batches._away_undo` and `ops.bought_dest`,
 *  in Move to Trash's words, `trash.REASONS`), as [reason, words]; null when it is. */
export function undoAway(away: string | null | undefined): [string, string] | null {
  if (away === 'offline') return ['away', "Its drive isn't connected; plug it in first."];
  if (away === 'folder_missing') return ['folder_missing', "Its folder isn't found; put it back first."];
  return null;
}

/** `words._reason_plurals`: each sentence a skip can carry, beside what it says of several songs. Literal here (the
 *  modules that word the singulars import this one); the parity cases run every entry. */
const PLURALS: Record<string, string> = {
  "This song gets Don't want it instead.": "These songs get Don't want it instead.",
  'This song gets Download again instead.': 'These songs get Download again instead.',
  'Discjockey has no record of this song.': 'Discjockey has no record of these songs.',
  'This song has no missing file.': 'These songs have no missing files.',
  'Its file is back.': 'Their files are back.',
  "Its drive isn't connected; plug it in to decide.": "Their drives aren't connected; plug them in to decide.",
  "Its folder isn't found; put it back to decide.": "Their folders aren't found; put them back to decide.",
  "Delete or move away the copies you don't want; the one left links again.":
    "Delete or move away the copies you don't want; the one left of each song links again.",
  'Its rekordbox check is still open: finish it first.': 'Their rekordbox checks are still open: finish them first.',
  "The sync couldn't put its better version in; it tries again when that changes.":
    "The sync couldn't put their better versions in; it tries again when that changes.",
  'You asked for it already: it happens at your next sync.': 'You asked for them already: it happens at your next sync.',
  'It was only just found to be missing, so it was left. Ask again to forget it.':
    'They were only just found to be missing, so they were left. Ask again to forget them.',
  'This song has no file.': 'These songs have no files.',
  "Its file isn't there now: choose Don't want it for it.":
    "Their files aren't there now: choose Don't want it for them.",
  "Its drive isn't connected; plug it in first.": "Their drives aren't connected; plug them in first.",
  "Its folder isn't found; put it back first.": "Their folders aren't found; put them back first.",
  'Its drive has no Trash, so Discjockey leaves the file alone.':
    'Their drives have no Trash, so Discjockey leaves the files alone.',
  "macOS didn't let this app ask Finder to move files to the Trash. Allow it in System Settings › Privacy & Security › Automation, then try again.":
    "macOS didn't let this app ask Finder to move files to the Trash. Allow it in System Settings › Privacy & Security › Automation, then try again.",
  'Stopped before its turn.': 'Stopped before their turn.',
  'There is no upgrade to undo for this track.': 'There is no upgrade to undo for these tracks.',
  "This track has another file now, so its last step can't be undone.":
    "These tracks have other files now, so their last steps can't be undone.",
  "Another better version is waiting for this track now, so its last step can't be undone.":
    "Other better versions are waiting for these tracks now, so their last steps can't be undone.",
  [NO_NEW_VERSION]: 'No better version is waiting for these tracks.',
  [DISCARD_MISSING_DOWNLOAD]: "Their files are missing: use Download again, which puts these versions in, or Don't want it.",
  [DISCARD_MISSING_DONT_WANT]: "Their files are missing: put them back, or use Don't want it.",
};

/** `words.skipped_why`: the one reason all share, as a sentence (in the plural for several songs), else null */
export function skippedWhy(reasons: (string | null)[]): string | null {
  const shared = new Set(reasons);
  let why = shared.size === 1 ? [...shared][0] : null;
  if (why && reasons.length > 1) why = PLURALS[why] ?? null;
  return why ? sentence(why) : null;
}

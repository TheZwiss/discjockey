// Fake mode only: what a rekordbox check says, as discjockey/words.py (check_steps, check_summary, kept_text,
// rekordbox_note, replaced_*, day_text, done_label, undo_*), views.check_card / check_replaced / undo_facts and
// actions.check_buttons say it: the window's own decision functions, moved here.
import { count } from '../../format';
import type { CheckButtons, CheckCard, CheckReplaced, CheckStep, RekordboxCheckView, ReplacedFile, TodoItem } from '../types';
import { action, typed } from './actions';
import { dayMonth } from './limitsWords';
import { placeWords } from './places';

/** `report.BEATGRID` */
const BEATGRID = '(lock the beatgrid first if you set it by hand)';
/** `report.NO_RELOCATE`: rekordbox's Relocate offers only files of the same type. */
export const NO_RELOCATE = "rekordbox can't relocate a track to a file of another type. Add the new file to rekordbox as a new track and set its cues there; your old track keeps playing the old file in Superseded/.";

/** `words.check_summary` */
const checkSummary = (reason: string): string => (reason === 'added_as_new' ? 'a new track' : 'same track, cues kept');

/** `views.check_view`'s `in_rekordbox`: what was written there, else a swap's track. */
export const inRekordbox = (c: { reason: string | null; rekordbox?: { entries: number } | null }): boolean =>
  (c.rekordbox ? c.rekordbox.entries > 0 : c.reason === 'swapped');

/** `words.kept_text` */
export function keptText(kept: string[]): string | null {
  if (!kept.length) return null;
  const listed = kept.length === 1 ? kept[0] : `${kept.slice(0, -1).join(', ')} and ${kept[kept.length - 1]}`;
  return `Kept your own ${listed} in rekordbox`;
}

/** `words._step` */
function step(id: string, sentence: string, strong?: string, note: string | null = null): CheckStep {
  const at = strong ? sentence.indexOf(strong) : -1;
  const pieces: [string, boolean][] = !strong || at < 0 ? [[sentence, false]]
    : [[sentence.slice(0, at), false], [strong, true], [sentence.slice(at + strong.length), false]];
  return { id: `step:${id}`, step_parts: pieces.filter(([text]) => text).map(([text, bold]) => ({ text, strong: bold })),
    note_text: note };
}

const reloadTag = () => step('reload_tag', 'Right-click the track › Reload Tag', 'Reload Tag');
const analyseAgain = () => step('analyse_again', 'Analyse it again, so the waveform shows the full sound', undefined, BEATGRID);
const rebuildUsb = () => step('rebuild_usb',
  'On a USB stick? The stick still plays the old file. Rebuild the stick in rekordbox before your next gig', 'Rebuild the stick');

/** `words._added_steps` */
function addedSteps(c: RekordboxCheckView): CheckStep[] {
  const sameEdit = c.match === 'exact' || c.match === 'shifted';
  let analyse: CheckStep;
  if (c.aligned && sameEdit) analyse = step('analyse_again', 'Analyse it again', undefined, '· your cues fit exactly');
  else if (c.match === 'exact') analyse = step('analyse_again', 'Analyse it again', undefined, '· your cues fit');
  else if (c.match === 'shifted') {
    const ms = Math.round(Math.abs(c.offset_ms ?? 0));
    analyse = step('analyse_again', 'Analyse it again', undefined,
      ms ? `· your cues fit to within ${count(ms)}\u00a0ms` : '· your cues fit');
  } else {
    analyse = step('analyse_again', 'Analyse it again and set the cues again', 'set the cues again',
      c.match === 'different' ? '· a different edit' : "· it couldn't be compared");
  }
  if (c.relocate) {
    return [step('relocate_new', 'Right-click your old track › Relocate › choose the new file', 'Relocate'), analyse];
  }
  return sameEdit ? [step('add_new_track', NO_RELOCATE)] : [analyse];
}

/** `words.check_steps` */
function checkSteps(c: RekordboxCheckView): CheckStep[] {
  if (c.reason === 'converted') return c.in_rekordbox ? [rebuildUsb()] : [];
  if (c.reason === 'added_as_new') return addedSteps(c);
  if (c.reason !== 'repointed' && c.reason !== 'swapped') return [];
  const reload = c.reload_tag ? [reloadTag()] : [];
  if (c.reason === 'repointed') return c.in_rekordbox ? [...reload, analyseAgain(), rebuildUsb()] : [];
  if (c.moved) {
    return [step('auto_relocate', 'The track shows as missing: Auto Relocate finds it by its name, cues and all',
      'Auto Relocate'), ...reload, analyseAgain()];
  }
  return [...reload, analyseAgain()];
}

/** `views.check_card` */
export function checkCard(c: RekordboxCheckView): CheckCard {
  const steps = checkSteps(c);
  if (!steps.length) {
    const nothingLeft = c.reason === 'converted' || c.reason === 'renamed' || c.reason === 'repointed';
    return { tone: nothingLeft ? 'info' : 'warn', summary_text: null, lead_text: c.text, steps: [], hint_text: null };
  }
  const kept = keptText(c.rekordbox?.kept ?? []);
  let hint: string | null = null;
  if (c.reason === 'converted' || c.reason === 'repointed') hint = kept;
  else if (c.reason === 'swapped' && !c.moved) hint = kept || 'Shows as missing? Auto Relocate finds it by its name, cues and all.';
  return { tone: 'warn', summary_text: checkSummary(c.reason), lead_text: c.reason === 'converted' ? c.text : null, steps,
    hint_text: hint };
}

/** `words.rekordbox_note` */
export function rekordboxNote(c: Pick<RekordboxCheckView, 'reason' | 'rekordbox' | 'in_rekordbox'>): string | null {
  const kept = keptText(c.rekordbox?.kept ?? []);
  if (kept) return kept;
  const writes = c.reason === 'repointed' || c.reason === 'converted' || c.reason === 'renamed';
  return writes && !c.in_rekordbox ? 'Not in your rekordbox collection, so there was nothing to keep there' : null;
}

/** `words.day_text`; `today` is the day as "YYYY-MM-DD" */
export function dayText(started: string | null, today: string): string {
  if (!started) return '';
  const day = started.slice(0, 10);
  const yesterday = new Date(Date.parse(`${today}T00:00:00Z`) - 86400000).toISOString().slice(0, 10);
  return day === today ? 'today' : day === yesterday ? 'yesterday' : dayMonth(day, today);
}

/** `words.in_folder` over `views.place` of the file's folder */
const inFolderOf = (path: string): string => inFolder(placeWords(path.slice(0, Math.max(0, path.lastIndexOf('/')))));
const inFolder = (folder: string): string => (folder ? `in ${folder}` : 'in your library');
const fileName = (path: string): string => path.slice(path.lastIndexOf('/') + 1);
const line = (what: ReplacedFile['what'], name_text: string, where_text: string): ReplacedFile => ({ what, name_text, where_text });

/** `views.check_replaced` */
export function checkReplaced(item: Pick<TodoItem, 'check' | 'path' | 'quality' | 'can_undo'>,
  today: string): CheckReplaced | null {
  const c = item.check!;
  const reason = c.reason;
  if (!['swapped', 'repointed', 'added_as_new', 'converted', 'renamed'].includes(reason)) return null;
  const lossless = item.quality === 'lossless';
  const now = lossless ? 'lossless' : 'the better version';
  const inRb = c.in_rekordbox;
  const [title, newName, undo] = reason === 'converted'
    ? ['Converted to AIFF', 'New AIFF with a clean name',
      inRb ? 'Undo points rekordbox back at your old file.' : 'Undo puts your old file back as it was.']
    : reason === 'renamed'
      ? ['Given its clean name', '', inRb ? 'Undo gives it its old name and points rekordbox back at it.'
        : 'Undo gives it its old name back.']
      : [lossless ? 'Replaced with lossless' : 'Replaced with the better version',
        reason === 'swapped' ? `Your file, now ${now}` : `${reason === 'repointed' ? 'New AIFF' : 'New file'}, ${now}`,
        reason === 'swapped' ? 'Undo puts your old audio back in the file.'
          : reason === 'added_as_new' ? 'Undo puts both back as they were.'
            : inRb ? 'Undo points rekordbox back at your old file.' : 'Undo puts your old file back as it was.'];
  const files = reason === 'renamed'
    ? [line('file', item.path ? fileName(item.path) : 'Its clean name', 'its name now'),
      line('file', c.old_name ?? 'Its old name', 'its name before')]
    : [line('file', newName, item.path ? inFolderOf(item.path) : inFolder('')),
      line('folder', reason === 'swapped' ? 'A copy of the old audio' : 'Your old file',
        c.old_path ? inFolderOf(c.old_path) : inFolder('Superseded/'))];
  return { title_text: title, since_text: dayText(c.since, today) || null, files, undo_text: item.can_undo ? undo : null };
}

// ---------- Done and Undo of one check, a batch or several (actions.check_buttons) ----------

/** What the buttons and Undo's question read of one song (`views.undo_facts`): `reason` null without an open check. */
export type UndoFacts = { key: string; can_undo: boolean; reason: string | null; in_rekordbox: boolean };

export const undoFacts = (key: string, can_undo: boolean,
  check: { reason: string; rekordbox?: { entries: number } | null } | null | undefined): UndoFacts =>
  ({ key, can_undo, reason: check?.reason ?? null, in_rekordbox: !!check && inRekordbox(check) });

/** `words.UNDO_ONE`: a check of any other step is a replace */
export const UNDO_ONE: Record<string, string> = { converted: 'Undo the conversion', renamed: 'Undo the clean name' };

/** `words.undo_text` */
export const undoText = (reason: string | null): string => UNDO_ONE[reason ?? ''] ?? 'Undo the replace';

/** `words.done_label` */
const doneLabel = (checks: Pick<UndoFacts, 'reason' | 'in_rekordbox'>[]): string =>
  (checks.every((c) => (c.reason ?? '') in UNDO_ONE && !c.in_rekordbox) ? 'Done' : 'Done, checked in rekordbox');

/** `words.undo_label` */
function undoLabel(reasons: (string | null)[], asked: number, fromSync: boolean): string {
  if (asked === 1) return undoText(reasons[0]);
  if (reasons.length < asked) return `Undo ${count(reasons.length)}`;
  return fromSync ? 'Undo all from this sync' : `Undo all ${count(asked)}`;
}

/** `words.UNDO_TIPS`: the Undo button's tooltip as [one song, several] */
const UNDO_TIPS: Record<string, [string, string]> = {
  replace: ['Puts your old file back; the new version waits again', 'Puts your old files back; the new versions wait again'],
  converted: ['Puts your old file back', 'Puts your old files back'],
  renamed: ['Puts your old name back', 'Puts your old names back'],
  names_and_files: ['Puts your old files and names back', 'Puts your old files and names back'],
  changes: ['Puts your old files and names back; upgraded files wait again',
    'Puts your old files and names back; upgraded files wait again'],
};

/** `words.undo_tip` */
function undoTip(reasons: (string | null)[]): string {
  const own = reasons.filter((r) => (r ?? '') in UNDO_ONE);
  const kind = !own.length ? 'replace' : own.length < reasons.length ? 'changes'
    : new Set(own).size === 1 ? own[0]! : 'names_and_files';
  return UNDO_TIPS[kind][reasons.length > 1 ? 1 : 0];
}

/** `actions.check_buttons`: Done closes every song with an open check, Undo every one that can be undone now; `aiffId`
 *  and `fromSync` are a batch's. */
export function checkButtons(songs: UndoFacts[], fromSync = false, aiffId: string | null = null): CheckButtons {
  const checked = songs.filter((s) => s.reason !== null);
  const undoable = songs.filter((s) => s.can_undo);
  const undo_ids = undoable.map((s) => s.key);
  const reasons = undoable.map((s) => s.reason);
  const done = checked.length ? action('rekordbox_checked', doneLabel(checked),
    typed('check done', ...(aiffId ? ['--batch', aiffId] : checked.map((s) => s.key))), { primary: true }) : null;
  const undo = undoable.length ? action('undo_upgrade', undoLabel(reasons, songs.length, fromSync),
    typed('track undo', ...undo_ids), { tip_text: undoTip(reasons) }) : null;
  const cant = songs.length - undoable.length;
  return { done, undo, undo_ids, cant_text: cant ? `${count(cant)} can't be undone` : null };
}

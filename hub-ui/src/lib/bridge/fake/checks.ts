// Fake mode only: what a rekordbox check says, as discjockey/words.py (check_steps, batch_steps, batch_lead,
// check_summary, kept_text, rekordbox_note, replaced_*, day_text, on_day, done_label, undo_*), views.check_card /
// batch_card / check_replaced / undo_facts and actions.check_buttons say it: the window's own decision functions, moved here.
import { count } from '../../format';
import type { CheckButtons, CheckCard, CheckReplaced, CheckStep, RekordboxCheckView, ReplacedFile, TodoItem } from '../types';
import { action, typed } from './actions';
import { dayMonth } from './limitsWords';
import { placeWords } from './places';
import { songName } from './todoRows';

/** `eligible.REASONS`: each reason's words side by side. `text`: a piece of a sentence; `short`: under a song's name;
 *  `card`: what to do about it where New track is offered beside it; `at_sync`: under a song's name after the sync's
 *  phase refused it, set for exactly the reasons the phase records */
export type ReasonSaid = { text: string; short?: string; card?: string; at_sync?: string };
export const REASONS: Record<string, ReasonSaid> = {
  no_upgrade: { text: 'no better version is waiting', short: 'no better version waiting' },
  needs_choice: { text: "it's a different edit, so you choose", short: 'needs your choice', at_sync: "couldn't compare it" },
  file_missing: { text: "the file isn't where Discjockey expects it", short: 'its file is missing',
    card: 'Same track needs your file where Discjockey expects it. Put it back, then try again.' },
  away: { text: "its drive isn't connected", short: 'drive not connected',
    card: "Same track needs your file's drive connected. Connect it, then try again." },
  rekordbox_unreadable: { text: 'Same track needs a rekordbox library Discjockey can open',
    short: "rekordbox's library can't be opened",
    card: 'Same track needs a rekordbox library Discjockey can open. Update Discjockey, or replace it as a new track.' },
  timing: { text: "Discjockey couldn't line the new file up with your rekordbox track exactly; analyse the track again in rekordbox and try again",
    short: 'analyse it again in rekordbox', at_sync: "couldn't line it up",
    card: 'Same track needs the track analysed again in rekordbox. Analyse it again, or replace it as a new track.' },
  not_analysed: { text: "rekordbox hasn't analysed this track yet, so Discjockey can't tell exactly where your cues sit; analyse it in rekordbox, quit rekordbox, and try again",
    short: 'not analysed in rekordbox yet', at_sync: 'not analysed in rekordbox',
    card: 'Same track needs the track analysed in rekordbox first. Analyse it there, or replace it as a new track.' },
  cloud: { text: "this track is in rekordbox's Cloud Library Sync, which Discjockey doesn't change yet",
    short: "in rekordbox's Cloud Library Sync", at_sync: 'in Cloud Library Sync',
    card: "Same track can't change a track in rekordbox's Cloud Library Sync yet. Replace it as a new track instead." },
  downloaded: { text: 'a file Discjockey downloaded is clean already' },
  clean_aiff: { text: 'already a clean AIFF' },
  named_already: { text: 'already has its clean name' },
  needs_convert: { text: 'needs Convert to AIFF first' },
  no_name: { text: 'no artist or title known' },
  not_in_library: { text: 'not a file of your library' },
  auto_refused: { text: 'an automatic upgrade was refused for it before' },
  unclean: { text: "rekordbox didn't close normally last time; open rekordbox, quit it, and try again",
    short: "rekordbox didn't close normally" },
  changed: { text: 'your rekordbox track changed while Discjockey was working on it; try again', short: 'changed in rekordbox meanwhile' },
  other_library: { text: 'your rekordbox library changed while Discjockey was working on it; try again', short: "rekordbox's library changed" },
  space: { text: "there isn't enough free space for the new AIFF file", short: 'not enough free space',
    at_sync: 'not enough free space' },
  rekordbox_open: { text: 'rekordbox is open; quit rekordbox, then try again', short: 'rekordbox is open' },
  busy: { text: 'another Discjockey window or the Terminal is changing your rekordbox library; try again when it is done',
    short: 'rekordbox is being changed elsewhere' },
  rename_blocked: { text: "Discjockey can only give this file its new name while it can point your rekordbox track at it, and it can't right now",
    short: "can't be renamed now" },
  later_batch: { text: 'it was planned again in a later batch' },
  not_reached: { text: 'the sync stopped before it got to this one; it is tried again at your next sync' },
  upgrade_waits: { text: 'a better version is waiting: Same track makes it an AIFF' },
  not_missing: { text: 'its file is back, so there is nothing to put in its place' },
  relocated: { text: "this track was moved or removed in rekordbox since the replace, so Discjockey can't put it back safely" },
};

/** `ReasonSaid.sync_line`: what stood in the way, as a line under a song's name; rekordbox keeps its small letter */
export function syncLine(said: ReasonSaid | undefined): string | null {
  const words = said?.at_sync ?? said?.short;
  return words ? (words.startsWith('rekordbox') ? words : words.charAt(0).toUpperCase() + words.slice(1)) : null;
}

/** `rbstep.REFUSED` without the sentences that carry a size or a name */
const REFUSED: Record<string, string> = {
  rekordbox_unreadable: "Discjockey can't open this rekordbox version's library yet, so nothing was changed. Choose New track, or update Discjockey.",
  not_analysed: "rekordbox hasn't analysed this track yet, so Discjockey can't tell exactly where your cues sit. Nothing was changed. Analyse it in rekordbox, quit rekordbox, and try again.",
  timing: "Discjockey couldn't line the new file up with your rekordbox track exactly, so nothing was changed. Analyse the track again in rekordbox and try again.",
  cloud: "This track is in rekordbox's Cloud Library Sync, which Discjockey doesn't change yet. Nothing was changed.",
  unclean: "rekordbox didn't close normally last time. Open rekordbox, quit it, and try again. Nothing was changed.",
  changed: 'Your rekordbox track changed while Discjockey was working on it, so nothing was changed. Try again.',
  other_library: 'Your rekordbox library changed while Discjockey was working on it, so nothing was changed. Try again.',
};
/** `rbstep.OWN_FILE_REFUSED`, then `REFUSED` and `CONVERT_REFUSED`: what a file without a New track says. A fake rename
 *  is only ever blocked by a name clash (`rbstep.NO_FREE_NAME_WORDS`) */
const OWN_REFUSED: Record<string, string> = {
  ...REFUSED,
  rekordbox_unreadable: "Discjockey can't open this rekordbox version's library yet, so it can't point your rekordbox track at the file. Nothing was changed.",
  rename_blocked: 'Every name this file could take is in use, so it keeps its name for now. Nothing was changed.',
  downloaded: 'Discjockey downloaded this file: it is a clean AIFF already. Nothing was changed.',
  no_name: "This song has no artist or title yet, so Discjockey can't give its file a clean name. Nothing was changed.",
  upgrade_waits: 'A better version is waiting: Same track makes it an AIFF.',
  clean_aiff: 'This file is a clean AIFF already: Give it its clean name.',
  named_already: 'A clean AIFF with its clean name already.',
  needs_convert: "This file isn't a clean AIFF yet: Convert to AIFF gives it its clean name too. Nothing was changed.",
  away: "The file's drive isn't connected, so nothing was changed.",
  not_missing: "The song's file is back where it was, so nothing was put in its place. Nothing was changed.",
  file_missing: "Discjockey can't find the file where it expects it. Run a sync first, so it can find the file again. Nothing was changed.",
};

/** `batches.words`: the finished sentence of a skip, for an item of `action` */
export function itemText(reason: string, action = 'same_track'): string {
  const step = (action === 'same_track' ? REFUSED : OWN_REFUSED)[reason];
  if (step) return step;
  const said = REASONS[reason];
  if (!said) return "Discjockey can't do this right now. Nothing was changed.";
  const head = said.text.startsWith('rekordbox') ? said.text : said.text[0].toUpperCase() + said.text.slice(1);
  return `${head}. Nothing was changed.`;
}

/** `words.BATCH_ACTIONS`: `unit`, `after` (one song, several), `alone` and `skipped` are an end's (`batchEnd.ts`) */
export const BATCH_ACTIONS: Record<string, { lead: string; done: string; unit?: string; after?: [string, string];
  alone?: string; skipped?: string }> = {
  same_track: { lead: 'Upgrading', done: 'upgraded', alone: 'upgraded, your cues stayed' },
  place: { lead: 'Putting in better versions', done: 'put in',
    after: ['put in where the file was missing', 'put in where the file was missing'] },
  convert: { lead: 'Making AIFF', done: 'made AIFF', unit: 'file' },
  rename: { lead: 'Giving clean names', done: 'given clean names', unit: 'file',
    after: ['given its clean name', 'given their clean names'] },
  add_new: { lead: 'Adding as new tracks', done: 'added as new', skipped: 'added' },
  discard: { lead: 'Discarding', done: 'discarded', unit: 'new version' },
  undo: { lead: 'Undoing', done: 'undone' },
  trash: { lead: 'Moving to the Trash', done: 'moved' },
};

/** `words.batch_progress`: a BatchProgress's words, from the actions of the whole batch */
export function batchProgress(actions: string[], done: number, total: number): { lead: string; count: string } {
  const kinds = [...new Set(actions)].sort();
  const said = kinds.length === 1 ? BATCH_ACTIONS[kinds[0]]
    : { lead: kinds.join() === 'convert,rename' ? 'Making AIFF' : 'Upgrading', done: 'done' };
  return { lead: said.lead, count: `${count(done)} of ${count(total)} ${said.done}` };
}

/** `report.BEATGRID` */
const BEATGRID = '(lock the beatgrid first if you set it by hand)';
/** `report.NO_RELOCATE`: rekordbox's Relocate offers only files of the same type. */
export const NO_RELOCATE = "rekordbox can't relocate a track to a file of another type. Add the new file to rekordbox as a new track and set its cues there; your old track keeps playing the old file in Superseded/.";

/** `words.CARD_SUMMARY_*` */
const CARD_ONE = 'same track, cues kept', CARD_MANY = 'same tracks, cues kept';
export const CARD_PLACED = 'better versions in';
/** `words.CONVERTED_BATCH_LEAD` */
const CONVERTED_LEAD = 'Your files are now AIFFs with clean names and tags, and your rekordbox tracks play them with their '
  + 'cues, playlists and history. The sound is the same.';
/** `words._OWN_FILE_REASONS` */
const ownFile = (reason: string): boolean => reason === 'converted' || reason === 'renamed';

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
function step(id: string, sentence: string, strong: string | string[] = [], note: string | null = null,
  songs: string[] = []): CheckStep {
  const pieces: [string, boolean][] = [];
  let rest = sentence;
  for (const bold of [strong].flat()) {
    const at = rest.indexOf(bold);
    pieces.push([rest.slice(0, at), false], [bold, true]);
    rest = rest.slice(at + bold.length);
  }
  pieces.push([rest, false]);
  return { id: `step:${id}`, step_parts: pieces.filter(([text]) => text).map(([text, bold]) => ({ text, strong: bold })),
    note_text: note, songs };
}

const reloadTag = () => step('reload_tag', 'Right-click the track › Reload Tag', 'Reload Tag');
const analyseAgain = (many = false) =>
  step('analyse_again', `Analyse ${many ? 'them' : 'it'} again, so the waveform shows the full sound`, undefined, BEATGRID);
const rebuildUsb = (many = false) => step('rebuild_usb',
  `On a USB stick? The stick still plays the old file${many ? 's' : ''}. Rebuild the stick in rekordbox before your next gig`,
  'Rebuild the stick');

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
  const add = step('add_new_track', NO_RELOCATE); // rekordbox can't point the old track at it
  return sameEdit ? [add] : [add, analyse];
}

/** `words.check_steps` */
function checkSteps(c: RekordboxCheckView): CheckStep[] {
  if (c.reason === 'converted') return c.in_rekordbox ? [rebuildUsb()] : [];
  if (c.reason === 'added_as_new') return addedSteps(c);
  if (c.reason !== 'repointed' && c.reason !== 'swapped') return [];
  const reload = c.reload_tag ? [reloadTag()] : [];
  if (c.reason === 'repointed') return c.in_rekordbox ? [...reload, analyseAgain(), rebuildUsb()] : [];
  const steps = c.moved
    ? [step('auto_relocate', 'The track shows as missing: Auto Relocate finds it by its name, cues and all',
      'Auto Relocate'), ...reload, analyseAgain()]
    : [...reload, analyseAgain()];
  return c.in_rekordbox ? [...steps, rebuildUsb()] : steps; // the audio changed: a stick has the old
}

type BatchSong = Pick<TodoItem, 'artist' | 'title' | 'check'>;

/** `words.batch_steps` */
function batchSteps(tracks: BatchSong[]): CheckStep[] {
  const checked = tracks.map((t) => ({ name: songName(t), c: t.check! }));
  const here = checked.filter(({ c }) => c.reason !== 'placed_missing' && c.in_rekordbox);
  const upgraded = here.filter(({ c }) => !ownFile(c.reason));
  const onStick = here.filter(({ c }) => c.reason !== 'renamed');
  const names = (songs: typeof checked) => songs.map((x) => x.name);
  const steps: CheckStep[] = [];
  if (onStick.length) {
    const moved = names(upgraded.filter(({ c }) => c.reason === 'swapped' && c.moved));
    const reload = names(upgraded.filter(({ c }) => c.reload_tag));
    if (moved.length) {
      const many = moved.length > 1;
      steps.push(step('auto_relocate', `${many ? 'These show as missing: ' : 'This one shows as missing: '}Auto Relocate`
        + (many ? ' finds them by their names, cues and all' : ' finds it by its name, cues and all'), 'Auto Relocate', null,
      moved));
    }
    if (reload.length) {
      const these = reload.length > 1 ? 'these tracks (⌘-click each)' : 'this track';
      steps.push(step('reload_tag', `In rekordbox's Collection, select ${these}, right-click › Reload Tag · don't select all`
        + ': it replaces every name you changed in rekordbox', ['Reload Tag', "don't select all"], null, reload));
    }
    if (upgraded.length) steps.push(analyseAgain(upgraded.length > 1));
    steps.push(rebuildUsb(onStick.length > 1));
  }
  const placed = checked.filter(({ c }) => c.reason === 'placed_missing');
  for (const sentence of new Set(placed.map((x) => x.c.text))) {
    steps.push(step('placed_missing', sentence, undefined, null, names(placed.filter((x) => x.c.text === sentence))));
  }
  return steps.map((x) => (x.songs.length === tracks.length ? { ...x, songs: [] } : x));
}

/** `words.batch_lead` */
function batchLead(checks: RekordboxCheckView[]): string | null {
  const own = checks.filter((c) => c.reason !== 'placed_missing');
  const here = own.filter((c) => c.in_rekordbox).map((c) => c.reason);
  if (!here.includes('converted') || here.some((r) => !ownFile(r))) return null;
  return own.length === 1 ? own[0].text : CONVERTED_LEAD;
}

/** `views._card_summary`: the summary of a batch's "In rekordbox" card; null when it has no steps. */
export function cardSummary(checks: Pick<RekordboxCheckView, 'reason' | 'in_rekordbox'>[]): string | null {
  const steps = checks.filter((c) => c.reason !== 'placed_missing' && c.reason !== 'renamed' && c.in_rekordbox);
  if (steps.length) return steps.length > 1 ? CARD_MANY : CARD_ONE;
  return checks.some((c) => c.reason === 'placed_missing') ? CARD_PLACED : null;
}

/** `views.batch_card` */
export function batchCard(tracks: BatchSong[]): CheckCard | null {
  const steps = batchSteps(tracks);
  if (!steps.length) return null;
  const checks = tracks.map((t) => t.check!);
  return { tone: 'warn', summary_text: cardSummary(checks), lead_text: batchLead(checks), steps, hint_text: null };
}

/** `words.on_day`; `today` is the day as "YYYY-MM-DD" */
export function onDay(started: string | null, today: string): string | null {
  if (!started) return null;
  const said = dayText(started, today);
  return said === 'today' || said === 'yesterday' ? said : `on ${said}`;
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

/** `words.not_undone_text`: the one song an undo refused or failed by name, several counted; null for none */
export const notUndoneText = (names: string[]): string | null => (!names.length ? null
  : names.length === 1 ? `${names[0]} not undone` : `${count(names.length)} not undone: each row says why`);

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

// Fake mode only: a parked better version's "In rekordbox" card and its buttons (`Upgrade.ways`, `.discard`), as
// discjockey/hub/views.upgrade_ways builds them: the window's own decision functions, moved here.
import type { Action, Outcome, Upgrade, UpgradeWay, UpgradeWayKey, UpgradeWays } from '../types';
import { action, typed } from './actions';

export type FakeUpgradeBlock = Omit<Upgrade, 'ways' | 'discard' | 'edit_text' | 'edit_tone'>;

/** `words.SAME_TRACK_LINE` */
const SAME_TRACK_LINE: Record<string, string> = {
  rekordbox_unreadable: 'Same track needs a rekordbox library Discjockey can open. Update Discjockey, or replace it as a new track.',
  not_analysed: 'Same track needs the track analysed in rekordbox first. Analyse it there, or replace it as a new track.',
  timing: 'Same track needs the track analysed again in rekordbox. Analyse it again, or replace it as a new track.',
  cloud: "Same track can't change a track in rekordbox's Cloud Library Sync yet. Replace it as a new track instead.",
  file_missing: 'Same track needs your file where Discjockey expects it. Put it back, then try again.',
  away: "Same track needs your file's drive connected. Connect it, then try again.",
  folder_missing: "Same track needs your file's folder, which isn't found. Put it back, then try again.",
};
/** `words.NEW_TRACK_NEEDS_FILE` */
const NEW_TRACK_NEEDS_FILE: Record<string, string> = {
  away: "Connect your file's drive first",
  folder_missing: "Put your file's folder back first",
  file_missing: 'Put your file back first',
};
/** `words.upgrade_reason` */
export const upgradeReason = (why: string | null, folderGone: boolean): string | null =>
  folderGone && why === 'away' ? 'folder_missing' : why;
const NO_REKORDBOX = 'No rekordbox on this Mac: the new file is a new track';
const QUIT_REKORDBOX = 'Quit rekordbox before you replace';
const BECOMES_AIFF: Outcome = { tone: 'file', text: 'Becomes an AIFF file' };

const fits = (r: string): boolean => r === 'exact' || r === 'shifted';

/** `words.replace_label`: one song's button, or the `n` of a selection */
export function replaceLabel(lossless: boolean, n?: number): string {
  if (!n) return `Replace with ${lossless ? 'lossless' : 'the better version'}`;
  return `Replace ${count(n)} with ${lossless ? 'lossless' : plural(n, 'the better version', 'the better versions')}`;
}

/** `words.same_track_reason_text` */
const sameTrackReason = (why: string | null, result: string): string => SAME_TRACK_LINE[why ?? '']
  ?? (result === 'different' ? 'Same track needs the same edit' : !fits(result) ? 'Same track needs a measured match'
    : why ? "Same track isn't possible for this track right now" : 'Same track needs an AIFF file');

/** `views.edit_words` */
export function editWords(a: Upgrade['alignment'] | null): Pick<Upgrade, 'edit_text' | 'edit_tone'> {
  const result = a?.result || 'unknown';
  if (result === 'different') return { edit_text: 'A different edit', edit_tone: 'warn' };
  if (!fits(result)) return { edit_text: "Couldn't compare them", edit_tone: 'muted' };
  const ms = result === 'shifted' ? Math.round(Math.abs(a?.offset_ms ?? 0)) : 0;
  return { edit_text: ms ? `The same edit, ${count(ms)} ms apart` : 'The same edit as yours', edit_tone: 'good' };
}

export const upgradeButton = (way: UpgradeWayKey, keys: string[], label: string, blocked: string | null = null): Action =>
  action('upgrade', label, typed('upgrade apply', ...keys, '--way', way.replace('_', '-')),
    { primary: true, blocked_text: blocked });
/** `actions.discard_button`: `keys` have a parked version Discard would delete; with none it is blocked and its command
 *  names `asked`. `missing`: how many of those have one that is kept because their file is missing. */
export const discardButton = (keys: string[], asked: string[] = [], missing = 0): Action => {
  const many = keys.length > 1;
  const why = missing > 1 ? "The files are missing: use Download again or Don't want it"
    : missing ? "The file is missing: use Download again or Don't want it" : 'None of these has a new version';
  return action('upgrade', many ? `Discard ${count(keys.length)} new versions` : 'Discard the new version',
    typed('upgrade discard', ...(keys.length ? keys : asked)),
    { tip_text: many ? "Deletes the new versions; they aren't offered again" : "Deletes the new version; it isn't offered again",
      blocked_text: keys.length ? null : why });
};

export function upgradeWays(up: FakeUpgradeBlock, key: string, folderGone = false): UpgradeWays {
  const { result, offset_ms } = up.alignment;
  const newAiff = up.swap_how === 'new_aiff';
  const moved = Math.round(Math.abs(offset_ms ?? 0));
  const shifted: Outcome[] = result === 'shifted' && moved
    ? [{ tone: 'kept', text: `Moved ${moved.toLocaleString('en-US')} ms to sit on your cues` }] : [];
  const same: Outcome[] = newAiff
    ? [{ tone: 'kept', text: 'Your track keeps its cues, playlists and history' }, ...shifted, BECOMES_AIFF,
      { tone: 'step', text: QUIT_REKORDBOX }]
    : [{ tone: 'kept', text: 'Your track keeps its cues' }, ...shifted];
  const state = up.rekordbox.state;
  const noRekordbox = state === 'none';
  const relocate = !newAiff && !noRekordbox;
  const cues: Outcome = fits(result)
    ? (relocate ? { tone: 'kept', text: 'Relocate your old track: cues fit' }
      : { tone: 'step', text: 'Cues set at the same times land on the same beats' })
    : { tone: 'step', text: result === 'different' ? 'A different edit: set the cues again' : 'Unsure if your cues fit: listen first' };
  const added: Outcome[] = [...(noRekordbox ? [] : [{ tone: 'step' as const, text: 'rekordbox lists it as a new track' }]), cues];

  const why = upgradeReason(up.why_not, folderGone);
  const swap = up.swap_safe && up.swap_possible;
  let offered: [UpgradeWayKey, Outcome[]][] = [['new_track', added]];
  let reason: string | null = null;
  let tip: string | null = null;
  if (swap && newAiff && noRekordbox) {
    offered = [['same_track', [BECOMES_AIFF]]];
    reason = NO_REKORDBOX;
  } else if (swap) {
    offered = [['same_track', same], ['new_track', added]];
    tip = !newAiff && state === 'ready' ? QUIT_REKORDBOX : null;
  } else reason = sameTrackReason(why, result);

  const summary = (way: UpgradeWayKey): string => way === 'same_track' ? 'Cues and beatgrid stay'
    : !fits(result) ? 'Set the cues again' : relocate ? 'Relocate your old track to keep cues' : 'Set the cues again, on the same beats';
  const options: UpgradeWay[] = offered.map(([way, outcomes]) => ({
    way, label: way === 'same_track' ? 'Same track' : 'New track', summary_text: summary(way), outcomes,
    recommended: way === 'same_track' && offered.length === 2,
    button: upgradeButton(way, [key], replaceLabel(up.what === 'lossless version'), NEW_TRACK_NEEDS_FILE[why ?? ''] ?? null),
  }));
  return { choice: offered.length === 2, way: offered[0][0], options,
    title_text: noRekordbox ? 'The new file' : 'In rekordbox', reason_text: reason, tip_text: tip };
}

/** The upgrade block as `track` answers it: built when the track is asked, since scenarios change rekordbox, `swap_how`
 *  and `why_not` after the upgrade was made. */
export const withWays = (up: FakeUpgradeBlock, key: string, folderGone = false, fileMissing = false): Upgrade =>
  ({ ...up, ...editWords(up.alignment), ways: upgradeWays(up, key, folderGone),
    discard: discardButton(fileMissing ? [] : [key], [key], fileMissing ? 1 : 0) });

// --- several upgrades selected (`upgrade_preview`): `views.selection_ways`, `.selection_items`, `.selection_before` and
// their words ---

/** `batches.selection_rows` */
export type SelectionRow = { key: string; same_track: string | null; new_track: string | null; aiff: boolean; lossless: boolean;
  folder_gone?: boolean };

/** `words.count` */
const count = (n: number): string => n.toLocaleString('en-US');
const plural = (n: number, one: string, many: string): string => (n === 1 ? one : many.replace('{n}', count(n)));
/** `words.become_aiff_text` */
const becomeAiff = (n: number): string => plural(n, BECOMES_AIFF.text, 'Become AIFF files');
/** `views._new_aiff` */
const newAiffRow = (r: SelectionRow): boolean => r.same_track === null && !r.aiff;

/** `words.SAME_TRACK_SHORT` */
const SAME_TRACK_SHORT: Record<string, string> = {
  needs_choice: 'needs your choice', no_upgrade: 'no new version waiting', file_missing: 'its file is missing',
  away: 'drive not connected', folder_missing: 'folder not found', rekordbox_unreadable: "rekordbox's library can't be opened",
  timing: 'analyse it again in rekordbox', not_analysed: 'not analysed in rekordbox yet',
  cloud: "in rekordbox's Cloud Library Sync", rekordbox_open: 'rekordbox is open',
  busy: 'rekordbox is being changed elsewhere', unclean: "rekordbox didn't close normally",
  changed: 'changed in rekordbox meanwhile', space: 'not enough free space', rename_blocked: "can't be renamed now",
};
export const sameTrackShort = (reason: string | null): string =>
  !reason ? 'Same track' : SAME_TRACK_SHORT[reason] ?? "can't be upgraded right now";

export function selectionWays(rows: SelectionRow[], rekordboxState: string): UpgradeWays {
  const same = rows.filter((r) => r.same_track === null);
  const added = rows.filter((r) => r.new_track === null);
  const needs = rows.filter((r) => r.same_track === 'needs_choice').length;
  const newAiffs = rows.filter(newAiffRow).length;
  const noRekordbox = rekordboxState === 'none';
  const cleanOnly = noRekordbox && same.length > 0 && added.every(newAiffRow);

  let offered: [UpgradeWayKey, SelectionRow[], string, Outcome[]][] = [];
  let reason: string | null = null;
  const title = !noRekordbox ? 'In rekordbox' : (added.length || rows.length) === 1 ? 'The new file' : 'The new files';
  if (cleanOnly) {
    reason = same.length === 1 ? NO_REKORDBOX : 'No rekordbox on this Mac: the new files are new tracks';
  } else {
    const listed = (added.length || rows.length) === 1 ? 'rekordbox lists it as a new track' : 'rekordbox lists them as new tracks';
    const fresh: Outcome[] = [...(noRekordbox ? [] : [{ tone: 'step' as const, text: listed }]),
      { tone: 'step', text: needs ? `${count(needs)} may be another edit: listen first`
        : 'Cues set at the same times land on the same beats' }];
    offered = [['new_track', added, needs ? 'Cues may need setting again' : 'Set the cues again, on the same beats', fresh]];
  }
  if (same.length) {
    const kept = same.length - newAiffs;
    const converts: Outcome = { tone: 'file', text: "Files that aren't AIFF become AIFF files" };
    const outcomes: Outcome[] = noRekordbox
      ? [...(kept ? [{ tone: 'kept' as const, text: plural(kept, '1 keeps its cues', '{n} keep their cues') }] : []),
        ...(newAiffs ? [kept ? converts : { tone: 'file' as const, text: becomeAiff(newAiffs) }] : [])]
      : [{ tone: 'kept', text: plural(same.length, '1 keeps its cues, playlists and history',
        '{n} keep their cues, playlists and history') },
      ...(newAiffs ? [converts] : []), { tone: 'step', text: QUIT_REKORDBOX }];
    offered.unshift(['same_track', same, 'Cues and beatgrid stay', outcomes]);
  } else {
    reason = needs && needs === rows.length ? 'Same track needs the same edit'
      : 'None of these can stay the same track: each row says why';
  }
  const parked = rows.filter((r) => r.new_track !== 'no_upgrade');
  const options: UpgradeWay[] = offered.map(([way, going, summary, outcomes]) => {
    const lossless = (going.length ? going : parked).every((r) => r.lossless);
    return {
      way, label: `${way === 'same_track' ? 'Same track' : 'New track'} · ${count(going.length)}`, summary_text: summary,
      outcomes, recommended: way === 'same_track' && offered.length === 2,
      button: upgradeButton(way, (going.length ? going : rows).map((r) => r.key), replaceLabel(lossless, going.length),
        going.length ? null : 'None of these can be replaced this way'),
    };
  });
  return { choice: offered.length === 2, way: offered[0][0], options, title_text: title, reason_text: reason,
    tip_text: null };
}

/** `views.selection_items`: a song that would not run is dimmed; where the card offers no choice, a row that runs says
 *  what the card says. */
export function selectionItems<T extends { key: string; state: string; what_text: string }>(items: T[], rows: SelectionRow[],
  ways: Pick<UpgradeWays, 'choice' | 'way'>): (T & { dim: boolean })[] {
  const said = items.map((i) => ({ ...i, dim: i.state === 'skipped' }));
  if (ways.choice) return said;
  const why = new Map(rows.map((r) => [r.key, upgradeReason(r.same_track, !!r.folder_gone)]));
  return said.map((i) => (i.state !== 'planned' ? i
    : { ...i, what_text: ways.way === 'same_track' ? 'New track' : sameTrackShort(why.get(i.key) ?? null) }));
}

export function selectionBefore(rows: SelectionRow[], rekordboxState: string): string | null {
  const n = rows.filter((r) => r.same_track === null).length;
  const m = rows.filter((r) => r.same_track === 'needs_choice').length;
  const k = rows.length - n - m - rows.filter((r) => r.same_track === 'no_upgrade').length;
  if (!n || !(m || k)) return null;
  const replaced = rekordboxState === 'none' && rows.some(newAiffRow);
  return [replaced ? plural(n, '1 upgrade can be replaced.', '{n} upgrades can be replaced.')
      : plural(n, '1 upgrade keeps its cues.', '{n} upgrades keep their cues.'),
    ...(m ? [plural(m, '1 needs your choice and stays.', '{n} need your choice and stay.')] : []),
    ...(k ? [plural(k, '1 waits for something else.', '{n} wait for something else.')] : [])].join(' ');
}

// Fake mode only: a parked better version's "In rekordbox" card and its buttons (`Upgrade.ways`, `.discard`), as
// discjockey/hub/views.upgrade_ways builds them: the window's own decision functions, moved here.
import type { Action, Outcome, Upgrade, UpgradeWay, UpgradeWayKey, UpgradeWays } from '../types';
import { action, typed } from './actions';

export type FakeUpgradeBlock = Omit<Upgrade, 'ways' | 'discard'>;

/** `words.SAME_TRACK_LINE` */
const SAME_TRACK_LINE: Record<string, string> = {
  rekordbox_unreadable: 'Same track needs a rekordbox library Discjockey can open. Update Discjockey, or replace it as a new track.',
  not_analysed: 'Same track needs the track analysed in rekordbox first. Analyse it there, or replace it as a new track.',
  timing: 'Same track needs the track analysed again in rekordbox. Analyse it again, or replace it as a new track.',
  cloud: "Same track can't change a track in rekordbox's Cloud Library Sync yet. Replace it as a new track instead.",
  file_missing: 'Same track needs your file where Discjockey expects it. Put it back, then try again.',
  away: "Same track needs your file's drive connected. Connect it, then try again.",
};
const NO_REKORDBOX = 'No rekordbox on this Mac: the new file is a new track';
const QUIT_REKORDBOX = 'Quit rekordbox before you replace';
const BECOMES_AIFF: Outcome = { tone: 'file', text: 'Becomes an AIFF file' };

const fits = (r: string): boolean => r === 'exact' || r === 'shifted';

/** `words.replace_label` for one song */
export const replaceLabel = (up: Pick<Upgrade, 'what'>): string =>
  up.what === 'lossless version' ? 'Replace with lossless' : 'Replace with the better version';

/** `words.same_track_reason_text` */
const sameTrackReason = (why: string | null, result: string): string => SAME_TRACK_LINE[why ?? '']
  ?? (result === 'different' ? 'Same track needs the same edit' : !fits(result) ? 'Same track needs a measured match'
    : why ? "Same track isn't possible for this track right now" : 'Same track needs an AIFF file');

export const upgradeButton = (way: UpgradeWayKey, key: string, label: string): Action =>
  action('upgrade', label, typed('upgrade apply', key, '--way', way.replace('_', '-')), { primary: true });
export const discardButton = (key: string): Action =>
  action('upgrade', 'Discard the new version', typed('upgrade discard', key),
    { tip_text: "Deletes the new version; it isn't offered again" });

export function upgradeWays(up: FakeUpgradeBlock, key: string): UpgradeWays {
  const { result, offset_ms } = up.alignment;
  const newAiff = up.swap_how === 'new_aiff';
  const moved = Math.round(Math.abs(offset_ms ?? 0));
  const shifted: Outcome[] = result === 'shifted' && moved
    ? [{ tone: 'kept', text: `Moved ${moved.toLocaleString('en-US')} ms to sit on your cues` }] : [];
  const same: Outcome[] = newAiff
    ? [{ tone: 'kept', text: 'Your track keeps its cues, playlists and history' }, ...shifted, BECOMES_AIFF,
      { tone: 'step', text: QUIT_REKORDBOX }]
    : [{ tone: 'kept', text: 'Your track keeps its cues' }, ...shifted];
  const cues: Outcome = fits(result)
    ? (newAiff ? { tone: 'step', text: 'Cues set at the same times land on the same beats' }
      : { tone: 'kept', text: 'Relocate your old track: cues fit' })
    : { tone: 'step', text: result === 'different' ? 'A different edit: set the cues again' : 'Unsure if your cues fit: listen first' };
  const added: Outcome[] = [{ tone: 'step', text: 'rekordbox lists it as a new track' }, cues];

  const state = up.rekordbox.state;
  const swap = up.swap_safe && up.swap_possible;
  let offered: [UpgradeWayKey, Outcome[]][] = [['new_track', added]];
  let reason: string | null = null;
  let tip: string | null = null;
  if (swap && newAiff && state === 'none') {
    offered = [['same_track', [BECOMES_AIFF]]];
    reason = NO_REKORDBOX;
  } else if (swap) {
    offered = [['same_track', same], ['new_track', added]];
    tip = !newAiff && state === 'ready' ? QUIT_REKORDBOX : null;
  } else reason = sameTrackReason(up.why_not, result);

  const summary = (way: UpgradeWayKey): string => way === 'same_track' ? 'Cues and beatgrid stay'
    : !fits(result) ? 'Set the cues again' : newAiff ? 'Set the cues again, on the same beats' : 'Relocate your old track to keep cues';
  const options: UpgradeWay[] = offered.map(([way, outcomes]) => ({
    way, label: way === 'same_track' ? 'Same track' : 'New track', summary_text: summary(way), outcomes,
    recommended: way === 'same_track' && offered.length === 2, button: upgradeButton(way, key, replaceLabel(up)),
  }));
  return { choice: offered.length === 2, way: offered[0][0], options,
    title_text: reason === NO_REKORDBOX ? 'The new file' : 'In rekordbox', reason_text: reason, tip_text: tip };
}

/** The upgrade block as `track` answers it: built when the track is asked, since scenarios change rekordbox, `swap_how`
 *  and `why_not` after the upgrade was made. */
export const withWays = (up: FakeUpgradeBlock, key: string): Upgrade =>
  ({ ...up, ways: upgradeWays(up, key), discard: discardButton(key) });

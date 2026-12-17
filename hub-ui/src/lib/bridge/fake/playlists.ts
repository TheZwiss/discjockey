// Fake mode only: the Playlists page's words and decisions, one function for each of discjockey/words.py and
// hub/views.py that says a fact of the list (phase 6, V6.10). Same names (camelCase where the engine's differ), same
// arguments, same answers: the parity cases (tests/fixtures/parity/playlists.json) run each one here and in Python.
import type { ByQuality, PlaylistInfo, PlaylistOverlap, PlaylistRow, SettingKey, Tone } from '../types';
import { plural } from '../../format';

export const PLAYLIST_OFF_LINE = 'switched off · files stay';
export const PLAYLIST_NOT_READ = 'not read yet';
/** words.NEEDS_SETTING_LINE */
export const NEEDS_SETTING_LINE: Record<SettingKey, string> = { read_liked_music: 'Liked music is off in Settings' };
export const TIDY_NO_PLAYLISTS = 'Add a playlist first.';

type Line = { needs_setting?: SettingKey | null; info: PlaylistInfo | null };

/** words._playlist_owner: "yours", "collaborative", else the owner's name. */
const owner = (i: PlaylistInfo) => (i.yours ? 'yours' : i.collaborative ? 'collaborative' : i.owner_name);

/** views.playlist_info (words.playlist_info_line): the line of a row while it is switched on, with its colour. */
export function playlistInfo(r: Line): { info_text: string; info_tone: Tone } {
  if (r.needs_setting) return { info_text: NEEDS_SETTING_LINE[r.needs_setting], info_tone: 'muted' };
  if (!r.info) return { info_text: PLAYLIST_NOT_READ, info_tone: 'muted' };
  if (!r.info.readable) return { info_text: r.info.hint, info_tone: 'problem' };
  return { info_text: [`"${r.info.name}"`, owner(r.info)].filter(Boolean).join(' · '), info_tone: 'muted' };
}

/** views.playlist_setup (words.playlist_setup_line): Setup's line for a saved row. */
export function playlistSetup(r: Line & { enabled: boolean; tracks: number | null }): { setup_text: string; setup_tone: Tone } {
  if (!r.enabled) return { setup_text: PLAYLIST_OFF_LINE, setup_tone: 'muted' };
  const l = playlistInfo(r);
  if (l.info_tone === 'problem' || r.needs_setting || !r.info || r.tracks == null) {
    return { setup_text: l.info_text, setup_tone: l.info_tone };
  }
  return { setup_text: `${l.info_text} · ${plural(r.tracks, 'track')}`, setup_tone: l.info_tone };
}

/** words.playlist_lossless */
export function playlistLossless(q: ByQuality): string | null {
  const n = q.lossless + q.good_lossy + q.weak + q.fake + q.missing;
  return n ? `${q.lossless} of ${n} lossless` : null;
}

/** views.playlist_track_marks: the quality badge of a row and the note of a song left out (words.playlist_track_note). */
export function playlistTrackMarks(t: { downloaded: boolean; quality_label: string | null; never?: boolean }):
  { badge: boolean; note_text: string | null } {
  const badge = !!(t.downloaded && t.quality_label);
  return { badge, note_text: !badge && t.never ? 'never download' : null };
}

/** views.overlap_cards: the overlaps by the playlist that loses them, in list order (words.overlap_hint). */
export function overlapCards(overlaps: PlaylistOverlap[], rows: Pick<PlaylistRow, 'folder'>[]) {
  const lost = new Map<string, PlaylistOverlap[]>();
  for (const o of overlaps) {
    for (const f of o.folders) if (f !== o.lands_in) lost.set(f, [...(lost.get(f) ?? []), o]);
  }
  const rank = (f: string) => { const i = rows.findIndex((r) => r.folder === f); return i < 0 ? rows.length : i; };
  return [...lost.keys()].sort((a, b) => rank(a) - rank(b)).map((folder) => {
    const tracks = lost.get(folder)!;
    const counts = new Map<string, number>();
    for (const t of tracks) counts.set(t.lands_in, (counts.get(t.lands_in) ?? 0) + 1);
    const go_to = [...counts].sort((a, b) => rank(a[0]) - rank(b[0])).map(([to, count]) => ({ to, count }));
    return { folder, go_to, tracks, split: go_to.length > 1,
      hint_text: go_to.length === 1 ? `lands in ${go_to[0].to}` : go_to.map((g) => `${g.count} in ${g.to}`).join(' · ') };
  });
}

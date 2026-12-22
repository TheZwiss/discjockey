// Fake mode only: the Playlists page's words and decisions, one function for each of discjockey/words.py and
// hub/views.py that says a fact of the list (phase 6, V6.10). Same names (camelCase where the engine's differ), same
// arguments, same answers: the parity cases (tests/fixtures/parity/playlists.json) run each one here and in Python.
import type {
  AddedPlaylist, ByQuality, ChangePreviewFolder, ChangeReroute, Confirm, MoveRoute, PlaylistInfo, PlaylistLine, PlaylistOp,
  PlaylistOverlap, PlaylistRow, SettingKey, Tone, UndoRow,
} from '../types';
import { count } from '../../format';
import { canonicalLink, recognise } from './recognise';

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

/** words.tracks_count: "1 track", "1,240 tracks". */
export const tracksCount = (n: number): string => (n === 1 ? '1 track' : `${count(n)} tracks`);

/** views.playlist_setup (words.playlist_setup_line): Setup's line for a saved row. */
export function playlistSetup(r: Line & { enabled: boolean; tracks: number | null }): { setup_text: string; setup_tone: Tone } {
  if (!r.enabled) return { setup_text: PLAYLIST_OFF_LINE, setup_tone: 'muted' };
  const l = playlistInfo(r);
  if (l.info_tone === 'problem' || r.needs_setting || !r.info || r.tracks == null) {
    return { setup_text: l.info_text, setup_tone: l.info_tone };
  }
  return { setup_text: `${l.info_text} · ${tracksCount(r.tracks)}`, setup_tone: l.info_tone };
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
  const note = badge ? null : t.never ? 'never download' : t.downloaded ? null : 'not downloaded yet';
  return { badge, note_text: note };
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

// ---------- the change half (phase 6, V6.9): the draft's refusals, the change's folders and routes, the confirms ----------

/** playlist_words.FOLDER_* and PLAYLIST_* (the words of the list's rules) */
export const FOLDER_NEEDED = 'A folder name is needed.';
export const FOLDER_SLASH = 'A folder name can\'t contain "/".';
export const FOLDER_PICK_ANOTHER = 'Pick another folder name.';
export const FOLDER_USED = (folder: string) => `Another playlist already uses the folder ${folder}.`;
export const PLAYLIST_LISTED = 'This playlist is already in your list.';
export const PLAYLIST_NOT_FOUND = (name: string) => `None of your playlists is called ${name}.`;
export const PLAYLIST_TWO = (name: string) => `${name} names more than one of your playlists: say its folder name.`;
export const PLAYLIST_PLACE = (n: number) => `A place in your playlists goes from 1 to ${n}.`;
export const PLAYLIST_REMOVE_TITLE = 'Remove this playlist from Discjockey?';
export const PLAYLIST_REMOVE_LABEL = 'Remove';
export const LIKED_MUSIC_REF = 'youtube_music:LM';

/** names.fold: NFC and casefold. Upper then lower case maps the letters casefold does ("Straße" and "STRASSE" meet). */
const fold = (s: string) => s.normalize('NFC').toUpperCase().toLowerCase();
/** playlists_file._name: a folder as the list keeps it. */
const nameOf = (s: string) => s.normalize('NFC').trim();

/** views.found_line (words.playlist_found_line): "Qobuz · Example Curator · 18 tracks", a part not known left out. */
export function playlistFoundLine(a: Pick<AddedPlaylist, 'service_name' | 'info' | 'tracks'>): string {
  const n = a.info?.track_count ?? a.tracks;
  return [a.service_name, a.info ? owner(a.info) : '', n == null ? '' : tracksCount(n)].filter(Boolean).join(' · ');
}

/** views.read_line (words.playlist_read_line) */
export function playlistReadLine(playlistId: string): string {
  return playlistId === LIKED_MUSIC_REF ? 'Discjockey reads it through your YouTube login' : 'Discjockey can read this playlist';
}

/** views.added_playlist: the answer of add_playlist with its words (the row's line and the found card's). */
export function addedWords(a: AddedPlaylist | Omit<AddedPlaylist, 'info_text' | 'info_tone' | 'off_text' | 'found_text' | 'read_text'>):
  Pick<AddedPlaylist, 'info_text' | 'info_tone' | 'off_text' | 'found_text' | 'read_text'> {
  return { ...playlistInfo(a), off_text: PLAYLIST_OFF_LINE, found_text: playlistFoundLine(a),
    read_text: playlistReadLine(a.playlist_id) };
}

/** playlists_file.folder_problem: why `name` can't be a playlist's folder, or null. The line whose link is `ownLink`
 *  may keep its own name (a case-only rename is fine). */
export function folderProblem(name: string, lines: Pick<PlaylistLine, 'folder' | 'link'>[], ownLink: string | null = null): string | null {
  const n = name.trim();
  if (!n) return FOLDER_NEEDED;
  if (n.includes('/')) return FOLDER_SLASH;
  if (n === '.' || n === '..') return FOLDER_PICK_ANOTHER;
  const own = ownLink === null ? null : recognise(ownLink);
  const other = lines.find((l) => recognise(l.link) !== own && fold(l.folder) === fold(n));
  return other ? FOLDER_USED(other.folder) : null;
}

/** playlists_file.listed (sources.recognise): whether the list already has the playlist `link` names, however written. */
export function listed(lines: Pick<PlaylistLine, 'link'>[], link: string): boolean {
  const ref = recognise(link);
  return ref !== null && lines.some((l) => recognise(l.link) === ref);
}

/** views.change_folders: each folder with its `delta` and whether the change is one to show (the count changes and no
 *  playlist of `lines` that is switched off has this folder). */
export function changeFolders(folders: { folder: string; before: number; after: number }[],
  lines: Pick<PlaylistLine, 'folder' | 'enabled'>[]): ChangePreviewFolder[] {
  const off = new Set(lines.filter((l) => !l.enabled).map((l) => fold(l.folder)));
  return folders.map((f) => ({ ...f, delta: f.after - f.before, shown: f.after !== f.before && !off.has(fold(f.folder)) }));
}

/** views.move_routes: the reroutes grouped by route, the biggest first, equal ones in the order they came in. */
export function moveRoutes(reroutes: ChangeReroute[]): MoveRoute[] {
  const routes = new Map<string, MoveRoute>();
  for (const r of reroutes) {
    const k = `${r.from}\u0000${r.to}`;
    if (!routes.has(k)) routes.set(k, { from: r.from, to: r.to, tracks: [] });
    routes.get(k)!.tracks.push(r);
  }
  return [...routes.values()].sort((a, b) => b.tracks.length - a.tracks.length);
}

/** words.rows_text: the list's count in words. */
export const rowsText = (n: number): string => (n === 1 ? '1 playlist' : `${n} playlists`);

/** words.overlap_unit */
export const overlapUnit = (n: number): string => (n === 1 ? 'track' : 'tracks');

/** words.overlap_text */
export const overlapText = (n: number): string => (n ? 'in several playlists, downloaded once' : 'in several playlists');

/** words.folders_change: the head of the folders a change alters, null when none. */
export const foldersChange = (n: number): string | null => (n === 0 ? null : n === 1 ? '1 folder changes' : `${n} folders change`);

/** words.undo_going: the head of an undo's rows. */
export const undoGoing = (going: number, total: number): string => `${going} of ${total} go back`;

/** words.checklist_text: the checklist as one sentence, each line ending in a full stop. */
export const checklistText = (lines: string[]): string => `${lines.join('. ')}.`;

/** words.unknown_text: the playlists not read yet on one line, null when none. */
export const unknownText = (unknown: string[]): string | null => (unknown.length ? unknown.join(' · ') : null);

/** words.tracks_move */
export const tracksMove = (n: number): string | null => (n === 0 ? null : n === 1 ? '1 track moves' : `${n} tracks move`);

/** views.playlist_remove_confirm (words.playlist_remove_body): the question before a saved row leaves the list. */
export function removeConfirm(folder: string): Confirm {
  return { title: PLAYLIST_REMOVE_TITLE, body: `Its files stay in Library/${folder}.`, confirm_label: PLAYLIST_REMOVE_LABEL, tone: 'danger' };
}

/** views.undo_counts: (rows that go back, rows that can't) of an undo's rows. */
export function undoCounts(rows: Pick<UndoRow, 'skip'>[]): [number, number] {
  const skipped = rows.filter((r) => r.skip !== null).length;
  return [rows.length - skipped, skipped];
}

/** What a draft change can be refused with: the engine's words, from `playlists_file.apply` (the fake makes an `add` and
 *  a `rename`, the two the window sends). */
export type OpResult = { ok: true; lines: PlaylistLine[]; changed: PlaylistLine } | { ok: false; message: string };

/** playlists_file.apply (and `written`) for an add or a rename on the draft's lines: the lines after the change and the
 *  line it wrote, or the refusal. */
export function applyOp(lines: PlaylistLine[], op: PlaylistOp, linkRefused: string): OpResult {
  if (op.op === 'add') {
    const ref = recognise(op.url ?? '');
    if (ref === null) return { ok: false, message: linkRefused };
    const link = canonicalLink(ref);
    if (listed(lines, link)) return { ok: false, message: PLAYLIST_LISTED };
    const folder = nameOf(op.folder ?? '');
    const problem = folderProblem(folder, lines);
    if (problem) return { ok: false, message: problem };
    const at = op.at ?? lines.length + 1;  // playlists_file._place
    if (!Number.isInteger(at) || at < 1 || at > lines.length + 1) return { ok: false, message: PLAYLIST_PLACE(lines.length + 1) };
    const written = { folder, link, enabled: !op.off };
    return { ok: true, lines: [...lines.slice(0, at - 1), written, ...lines.slice(at - 1)], changed: written };
  }
  if (op.op === 'rename') {
    // playlists_file.find: `playlist:<folder>` is a folder, a link a source recognises names its row, else a folder name
    const text = (op.playlist ?? '').trim();
    const byFolder = text.startsWith('playlist:');
    const name = byFolder ? text.slice('playlist:'.length).trim() : text;
    const ref = byFolder ? null : recognise(text);
    const hits = lines.filter((l) => (ref !== null ? recognise(l.link) === ref : fold(l.folder) === fold(name)));
    if (hits.length === 0) return { ok: false, message: PLAYLIST_NOT_FOUND(name) };
    if (hits.length > 1) return { ok: false, message: PLAYLIST_TWO(name) };
    const folder = nameOf(op.folder ?? '');
    const problem = folderProblem(folder, lines, hits[0].link);
    if (problem) return { ok: false, message: problem };
    const written = { ...hits[0], folder };
    return { ok: true, lines: lines.map((l) => (l === hits[0] ? written : l)), changed: written };
  }
  return { ok: false, message: 'The fake makes only an add and a rename.' };
}

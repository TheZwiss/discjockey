// Fake mode: what the library's screens are made of, worked out as the engine does it (discjockey/hub/views.py:
// `crates`, `place`, `sidebar`, `library`, plan library stage 5, I4 and D8–D12). The fake keeps the same few things the
// engine keeps: files with a path, the playlists' read records (here derived from each song's `playlists`), the
// Favourites and the user's crate switches. Words and rules are the engine's; a rule that changes there changes here.
import type {
  Crate, Favourite, FavouritesEdited, FolderRef, FolderState, Library, LibraryEmptyKind, LibraryFilter, LibraryRow, LibrarySort, LibraryView, PlaylistService,
  PlaylistRow, PreviewAction, Quality, Sidebar, TodoGroupKey, TodoItem, TrackDecision, TrackDetail, TrackLink, WatchedEntry,
} from '../types';
import { NOT_IN_PLAYLIST, QUALITIES, isBatch, isDuplicate } from '../types';
import { count } from '../../format';
import { awayMark, ownRow, rowDimText } from './todoRows';
import { sourceHowWords } from '../../copy';
import { isLikedLink, likedOn, needsSetting } from './liked';
import { fold, searchFold } from './names';
import { PLAYLIST_OFF_LINE, playlistInfo, playlistLossless, playlistSetup, removeConfirm, tracksCount } from './playlists';
import { removalOfFile, removalOfWaiting } from './trash';
import { dayMonth } from './limitsWords';
import { tooManyText } from './importWords';
import {
  FILE_STATE_WORDS, fileStateText, SERVICE_NAME, byQuality, dateOnly, isoLocal, hasFileInPlace, pathOf, playlistRef, serviceOfLink, stateGroup, qualityOf, inMissingGroup, trackRow, todoListed,
  LIBRARY_NO_TRACKS, type FakeState, type FakeTrack,
} from './data';

/** When Qobuz is looked at again, `days` from the fake's today, or the next sync (null days: never looked yet; one
 *  day: the fake's plan holds it as Try again). */
function nextTry(days: number | null, now: Date): string {
  if (days === null || days === 1) return 'next_sync';
  const d = new Date(now); d.setDate(d.getDate() + days);
  return dateOnly(d);
}
/** `views.next_due` for a track with a record: null when Qobuz is never asked again. The fake keeps no day of the last
 *  look: a song without a file waits `next_try_days`, a lossy file was looked at three days ago. */
export function nextDue(t: FakeTrack, quality: Quality, now: Date): string | null {
  if (!t.in_playlists) return null;
  // Download again was asked: the next sync downloads it, or puts its parked version in (a held refusal: not by itself)
  if (t.fileGone) return t.missing && t.upgrade?.auto_refused?.message ? null : 'next_sync';
  if (t.upgrade || quality === 'lossless') return null;
  return nextTry(quality === 'missing' ? t.next_try_days : 4, now);
}

export const BAD_FAVOURITES = "That list of favourites isn't one Discjockey can keep.";
export const BAD_CRATE = "That isn't a folder Discjockey can show or hide.";
export const BRIEF_WRITE_FAILED = "Discjockey couldn't save that just now. Try again in a moment.";
const LIBRARY_VIEWS: readonly LibraryView[] = ['all', 'unlisted', 'playlist', 'folder'];
export const LIBRARY_FILTERS: readonly LibraryFilter[] = ['all', 'lossless', 'good_lossy', 'weak', 'fake', 'upgrade_ready'];
/** more crates than this under one watched folder: the folder is one row and its crates start hidden (D8) */
const CRATE_LIMIT = 25;
const SWITCHED_OFF_TIP = 'Switched off: its files stay, nothing new downloads';   // words.SWITCHED_OFF_TIP

// ---------- paths and names ----------
const nfc = (x: string): string => x.normalize('NFC');
const parent = (p: string): string => p.slice(0, p.lastIndexOf('/')) || '/';
const base = (p: string): string => p.slice(p.lastIndexOf('/') + 1);
const within = (p: string, root: string): boolean => p === root || p.startsWith(`${root}/`);
const depth = (p: string): number => p.split('/').filter(Boolean).length;
const plural = (n: number, one: string, many: string): string => (n === 1 ? one : many.replace('{n}', String(n)));

/** A folder's path as the watched-folder list words it (views.place): the home folder as "~", a folder on another
 *  drive as "Example Drive › Music/Old" (the drive's name first, a no-break blank before the "›"). */
export function placeWords(path: string): string {
  const home = /^\/Users\/[^/]+(\/.*)?$/.exec(path);
  if (home) return home[1] && home[1] !== '/' ? `~${home[1]}` : '~';
  const segs = path.replace(/\/+$/, '').split('/');
  if (segs.length > 2 && segs[0] === '' && segs[1] === 'Volumes' && segs[2]) {
    const rest = segs.slice(3).filter(Boolean).join('/');
    return rest ? `${segs[2]} › ${rest}` : segs[2];
  }
  return path;
}

// ---------- files, read records, who holds a song ----------
/** the tracks that have a file (what "All tracks" counts) */
export const filesOf = (s: FakeState): FakeTrack[] => s.tracks.filter((t) => t.status !== 'missing' && !!pathOf(t));
const importRoots = (s: FakeState): string[] => s.imp.folders.filter((f) => f.kind === 'import').map((f) => f.path);
/** How many tracks each watched folder lists, by folder id (views.listed_counts): the one count behind the sidebar's
 *  number and Settings' row, so the two never differ. A folder counts the files at or below it, the rows its page
 *  lists; the Library counts `Library/...`. Files the import still works through are no tracks yet (`waiting`). */
export function listedCounts(s: FakeState): Map<number, number> {
  const paths = filesOf(s).map((t) => nfc(pathOf(t)!));
  return new Map(s.imp.folders.map((f) => {
    const root = f.kind === 'library' ? 'Library' : nfc(f.path);
    return [f.id, paths.filter((p) => p !== root && within(p, root)).length];
  }));
}

/** One song of a playlist's read; `t` is the fake's song (None for a song only just read, which the sync has yet to
 *  look at: it waits). */
export type Held = { key: string; t: FakeTrack | null; artist: string; title: string; duration_s: number };
export type Read = { read_at: string; held: Held[] };
/** A playlist's read record (db.playlist_records), derived from the songs that name the playlist: null while it was
 *  never read (`s.unread`, or no song at all), and a read that found nothing (`s.emptyRead`) is a record of no song. */
function readOf(s: FakeState, folder: string): Read | null {
  if (s.unread.includes(folder)) return null;
  const held: Held[] = s.tracks.filter((t) => t.playlists.includes(folder))
    .map((t) => ({ key: t.track_id, t, artist: t.artist, title: t.title, duration_s: t.duration_s }));
  for (const n of s.newTracks) {
    if (n.folder === folder) held.push({ key: n.track_id, t: null, artist: n.artist, title: n.title, duration_s: n.duration_s });
  }
  if (!held.length && !s.emptyRead.includes(folder)) return null;
  return { read_at: s.read_status.read_at ?? isoLocal(s.now), held };
}
/** The Playlists page's rows (views.playlists): the song count and the quality tally come from the read record
 *  (`readOf`: the songs of the playlist, downloaded or not, each once). The Library's view and sidebar leave the Never
 *  download songs of that read out; the Playlists page doesn't. A playlist never read has no record: the service's own
 *  count, no tally. */
export function playlistRows(s: FakeState): PlaylistRow[] {
  return s.playlists.map((p, index) => {
    const read = readOf(s, p.folder);
    const service = serviceOfLink(p.link);
    const songs = new Map((read?.held ?? []).map((h) => [h.key, h.t]));
    const quality = byQuality([...songs.values()].filter((t): t is FakeTrack => t !== null));
    quality.missing += [...songs.values()].filter((t) => t === null).length;
    const row = { place: index + 1, folder: p.folder, link: p.link, playlist_id: playlistRef(p.link), service,
      service_name: SERVICE_NAME[service], enabled: p.enabled, info: p.info,
      tracks: read ? songs.size : p.info?.track_count ?? null, quality, needs_setting: needsSetting(s, p.link) };
    return { ...row, ...playlistInfo(row), ...playlistSetup(row), off_text: PLAYLIST_OFF_LINE,
      lossless_text: playlistLossless(quality), remove_confirm: removeConfirm(p.folder) };
  });
}
/** views.song_playlists: the playlists that hold the song, as its row names them; null while none was read */
export function songPlaylists(s: FakeState, key: string): string[] | null {
  if (!s.playlists.some((p) => readOf(s, p.folder))) return null;
  return holders(s).get(key) ?? [];
}
/** views.song_collections: every playlist line whose read holds the song (a switched-off line never read holds the
 *  songs of its folder), else the lines of its folder */
export function songCollections(s: FakeState, t: FakeTrack): string[] {
  const unread = unreadNames(s);
  const holds = (folder: string): boolean => {
    const read = readOf(s, folder);
    return read ? read.held.some((h) => h.key === t.track_id)
      : unread.includes(folder) && t.in_playlists && t.folder === folder;
  };
  const held = s.playlists.filter((p) => holds(p.folder));
  return (held.length ? held : s.playlists.filter((p) => p.folder === t.folder))
    .map((p) => `playlist:${playlistRef(p.link)}`);
}
/** views.bought_deletes_text: while adding a bought file would delete a waiting better version (`ops.bought_deletes`) */
export function boughtDeletesText(e: { status: string; upgrade?: object | null }): string | null {
  return e.upgrade && e.status !== 'lossless' ? 'Adding a file deletes the better version waiting for this song in Upgrades ready.'
    : null;
}
/** views.bought_name: a bought file goes beside the current one (a playlist folder's `not_lossless/` left behind:
 *  planner.replacement_dir), without one into the song's folder */
export function boughtName(e: { path: string | null; folder: string | null; artist: string; title: string }): string {
  const dir = e.path ? parent(e.path).replace(/^(Library\/[^/]+)\/not_lossless$/i, '$1')
    : ['Library', e.folder].filter(Boolean).join('/');
  return `${dir}/${e.artist} - ${e.title}.wav`;
}
/** views.bought_name_text: the same as the drop zone words it (the folder by `placeWords`, without ".wav") */
export function boughtNameText(e: Parameters<typeof boughtName>[0]): string {
  const target = boughtName(e);
  return `${placeWords(parent(target))}/${base(target).replace(/\.wav$/, '').replace(' - ', ' – ')}`;
}
/** song key -> the names of the playlists whose read holds it, in playlists.txt order */
function holders(s: FakeState): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const p of s.playlists) {
    for (const h of readOf(s, p.folder)?.held ?? []) {
      const names = out.get(h.key) ?? [];
      if (!names.includes(p.folder)) names.push(p.folder);
      out.set(h.key, names);
    }
  }
  return out;
}

// ---------- crates (views.crates) ----------
type CrateGroup = { too_many: boolean; crate_count: number; crates: Crate[] };
/** a sort key that reads numbers as numbers and ignores case ("Set 2" before "Set 10") */
const natural = (text: string): (string | number)[] => fold(text).split(/([0-9]+)/).map((p, i) => (i % 2 ? Number(p) : p));
function compareNatural(a: (string | number)[], b: (string | number)[]): number {
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
  }
  return a.length - b.length;
}

/** The crates under each watched import folder (D8). `files`: the snapshot paths of the files that are there;
 *  `watched`: the import folders' paths; `overrides`: crate path -> shown. A crate is any folder below a watched
 *  folder that holds a file itself; wrapper folders get no row, files directly in the watched folder belong to no
 *  crate, a file under two watched folders belongs to the deeper one (also when it lies directly in it). A crate's
 *  `files` are all at or below it. Crates come in label order; `hidden` is the
 *  user's switch or, without one, the default (shown; hidden under a folder with more than CRATE_LIMIT crates). A
 *  label never depends on what is hidden. */
export function cratesOf(files: string[], watched: string[], overrides: Record<string, boolean>): Record<string, CrateGroup> {
  const holding = new Map<string, Set<string>>(watched.map((w) => [w, new Set<string>()]));
  const below = new Map<string, number>();
  for (const f of files) {
    const folder = parent(f);
    const inside = watched.filter((w) => within(folder, w));
    if (!inside.length) continue;
    const w = inside.reduce((a, b) => (depth(b) > depth(a) ? b : a));
    if (folder !== w) holding.get(w)!.add(folder);
    const outermost = Math.min(...inside.map(depth));   // count up to the outermost watched folder
    for (let d = folder; depth(d) > outermost; d = parent(d)) below.set(d, (below.get(d) ?? 0) + 1);
  }
  const nearest = (d: string, dirs: Set<string>): string | null => {
    for (let a = parent(d); a !== d; d = a, a = parent(a)) if (dirs.has(a)) return a;
    return null;
  };
  const outer = new Map([...holding].map(([w, dirs]) => [w, new Map([...dirs].map((d) => [d, nearest(d, dirs)] as const))] as const));
  const sameName = new Map<string, number>();
  for (const found of outer.values()) {
    for (const [d, anc] of found) if (anc === null) sameName.set(fold(base(d)), (sameName.get(fold(base(d))) ?? 0) + 1);
  }
  const out: Record<string, CrateGroup> = {};
  for (const [w, found] of outer) {
    const tooMany = found.size > CRATE_LIMIT;
    const parents = new Set([...found.values()].filter((a): a is string => a !== null));
    const rows = [...found].map(([d, anc]): Crate => ({
      path: d,
      label: anc !== null ? `${base(anc)} › ${base(d)}` : (sameName.get(fold(base(d))) ?? 0) > 1 ? `${base(d)} · ${base(parent(d))}` : base(d),
      name: base(d),
      tip: [base(w) || w, ...d.slice(w.length + 1).split('/')].join(' › '),
      files: below.get(d) ?? 0,
      hidden: !(overrides[d] ?? !tooMany),
      has_crates: parents.has(d),
      search_words: d.slice(w.length + 1).split('/').slice(0, -1).join(' '),
    }));
    rows.sort((a, b) => compareNatural(natural(a.label), natural(b.label)) || (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
    out[w] = { too_many: tooMany, crate_count: rows.length, crates: rows };
  }
  return out;
}
/** `cratesOf` for the fake's files, watched folders and crate switches */
export const cratesIn = (s: FakeState): Record<string, CrateGroup> =>
  cratesOf(filesOf(s).map((t) => pathOf(t)!), importRoots(s), s.crateShown);

/** The write of a crate save, or null when a path is no crate of a watched folder right now (nothing is stored then).
 *  A switch is stored only where it differs from the folder's default (api._crate_switch, views.crate_defaults): null
 *  or the default state removes it. */
export function crateWrite(s: FakeState, paths: readonly string[], shown: boolean | null): (() => void) | null {
  const defaults = new Map(Object.values(cratesOf(filesOf(s).map((t) => pathOf(t)!), importRoots(s), {}))
    .flatMap((w) => w.crates.map((c) => [c.path, !w.too_many] as const)));
  if (!paths.every((p) => defaults.has(p))) return null;
  return () => {
    for (const p of paths) {
      if (shown === null || shown === defaults.get(p)) delete s.crateShown[p];
      else s.crateShown[p] = shown;
    }
  };
}

// ---------- where a file sits (views.Sites) ----------
type Sites = { names: Map<string, string>; roots: Map<string, string>; crates: Map<string, [string, string]>;
  crateCounts: Map<string, number> };
function sitesOf(s: FakeState): Sites {
  const imports = importRoots(s);
  const found = cratesOf(filesOf(s).map((t) => pathOf(t)!), imports, {});
  const roots = new Map(imports.map((w) => [nfc(w), base(w) || w] as const));
  const crates = new Map<string, [string, string]>();
  const crateCounts = new Map<string, number>();
  for (const [w, f] of Object.entries(found)) {
    crateCounts.set(nfc(w), f.crate_count);
    for (const c of f.crates) crates.set(nfc(c.path), [roots.get(nfc(w))!, c.label]);
  }
  return { names: new Map(s.playlists.map((p) => [fold(p.folder), p.folder] as const)), roots, crates, crateCounts };
}
/** the Library folder a file sits in (as the disk spells it, `not_lossless/` included), null for a file elsewhere */
function libraryFolder(path: string): string | null {
  const p = nfc(path).split('/');
  return p.length > 2 && p[0] === 'Library' ? p[1] : null;
}
/** The physical folder of the file at `path` (Sites.place): a playlist's or Library folder's name, for an import file
 *  its watched folder and crate ("Rekordbox Library › Hardtechno › 2019"; a file in the watched folder itself says
 *  just its name). */
function placeOf(sites: Sites, path: string): string {
  const own = libraryFolder(path);
  if (own !== null) return sites.names.get(fold(own)) ?? own;
  const folder = parent(nfc(path));
  const crate = sites.crates.get(folder);
  if (crate) return `${crate[0]} › ${crate[1]}`;
  return sites.roots.get(folder) || base(folder) || folder;
}
/** The place words of any path (Sites.place): where a file was or is, for the missing files' lines. */
export function placeAt(s: FakeState, path: string): string {
  return placeOf(sitesOf(s), path);
}
/** `track()`'s `place`: where the song's file sits; null without a file */
export function trackPlace(s: FakeState, t: FakeTrack): string | null {
  const path = t.status === 'missing' ? null : pathOf(t);
  return path ? placeOf(sitesOf(s), path) : null;
}

/** the state of the folder at `path`: the innermost away import folder holding it decides */
function folderState(s: FakeState, path: string): FolderState {
  const away = s.imp.folders.filter((f) => f.kind === 'import' && (f.offline || f.missing) && within(path, nfc(f.path).replace(/\/+$/, '')));
  if (!away.length) return 'here';
  const f = away.reduce((a, b) => (depth(b.path) > depth(a.path) ? b : a));
  return f.offline ? 'offline' : 'folder_missing';
}

/** a row's `file_state`, from its watched folder as the engine reads it (never from the file itself: a file that went
 *  since the last scan still reads `here` in the list); a Library file is always `here` */
function pathState(s: FakeState, t: FakeTrack): LibraryRow['file_state'] {
  const away = folderState(s, nfc(pathOf(t)!));
  // views.file_state: an away drive or folder can't tell; else the stored mark of a file that waits as missing (issue 43)
  return away === 'here' && t.missing ? 'file_missing' : away;
}

// ---------- the sidebar (views.sidebar_rows, views.sidebar) ----------
const SWITCHED_OFF_DIM = 'switched off';   // words.SWITCHED_OFF_DIM
const songsCount = (n: number): string => (n === 1 ? '1 song' : `${count(n)} songs`);
const awayLine = (state: FolderState): string => (state === 'here' ? '' : `\n${FILE_STATE_WORDS[state]}`);
const cratesTooMany = (crates: number): string =>
  `${count(crates)} folders with music, too many for the sidebar: choose which to show in Settings`;
export function playlistTip(name: string, service: PlaylistService | null, songs: number | null, enabled: boolean): string {
  const kind = service ? `${SERVICE_NAME[service]} playlist · ` : '';
  const held = songs === null ? 'not read yet' : songsCount(songs);
  return `${name}\n${kind}${held}${enabled ? '' : `\n${SWITCHED_OFF_TIP}`}`;
}
export function watchedTip(place: string, files: number, shown: number, crates: number, tooMany: boolean,
  state: FolderState): string {
  const line = !tooMany && shown < crates ? `${tracksCount(files)} · ${count(shown)} of ${count(crates)} folders shown`
    : tracksCount(files);
  return `${place}\n${line}${awayLine(state)}${tooMany ? `\n${cratesTooMany(crates)}` : ''}`;
}
export function crateTip(way: string, files: number, state: FolderState, folder: string, hidden: boolean, tooMany: boolean,
  crates: number): string {
  const out = !hidden ? '' : tooMany ? `\nNot in the sidebar: ${folder} has ${count(crates)} folders with music`
    : '\nHidden from the sidebar: Settings brings it back';
  return `${way}\n${tracksCount(files)}${awayLine(state)}${out}`;
}
export const libraryFolderTip = (name: string, files: number): string =>
  `Library › ${name}\n${tracksCount(files)} · no playlist uses it`;

type BarePlaylist = Omit<Sidebar['playlists'][number], 'target' | 'tip_text' | 'dim' | 'dim_text' | 'favourite' | 'reveal_path'>;
type BareWatched = Omit<WatchedEntry, 'target' | 'tip_text' | 'state_text' | 'crates' | 'favourite' | 'reveal_path'>
  & { crates: Crate[] };
type BareLibraryFolder = Omit<Sidebar['library_folders'][number], 'target' | 'tip_text' | 'favourite' | 'reveal_path'>;

/** Where Show in Finder points: a playlist's folder in Library/ (null until it has one), a Library folder, an import
 *  folder or a crate; null for a folder that is away. */
function revealPath(row: { kind: 'playlist'; name: string; made: boolean }
  | { kind: 'folder'; path: string; state: FolderState }): string | null {
  if (row.kind === 'playlist') return row.made ? `Library/${row.name}` : null;
  return row.path.startsWith('Library/') || row.state === 'here' ? row.path : null;
}
/** The folders around the folder at `path`, outer to inner: its watched folder, then the shown crates that hold it. */
function foldersAround(watched: readonly BareWatched[], path: string): FolderRef[] {
  const w = watched.filter((x) => path.startsWith(`${x.path}/`)).sort((a, b) => b.path.length - a.path.length)[0];
  if (!w) return [];
  const crates = w.crates.filter((c) => !c.hidden && path.startsWith(`${c.path}/`))
    .sort((a, b) => a.path.length - b.path.length);
  return [{ target: `folder:${w.path}`, name: w.name }, ...crates.map((c) => ({ target: `folder:${c.path}`, name: c.label }))];
}

/** views.sidebar_rows: the rows with their words and offers, and the Favourites they answer, by key. `favourites`: the
 *  pinned keys; `unmade`: the playlists (by name) with no folder in Library/ yet. */
export function sidebarRows(bare: readonly BarePlaylist[], folders: readonly BareWatched[],
  libraryBare: readonly BareLibraryFolder[], favourites: readonly string[] = [], unmade: ReadonlySet<string> = new Set()) {
  const targets = new Map<string, Omit<Favourite, 'key'>>();
  const pinned = new Set(favourites);
  const off = (enabled: boolean) => ({ dim: !enabled, dim_text: enabled ? null : SWITCHED_OFF_DIM });
  const folder = (target: string, name: string, n: number, path: string, state: FolderState, tip: string,
    around: FolderRef[] = [], hidden = false): void => {
    targets.set(target, { kind: 'folder', name, service: null, enabled: true, count: n, path, state, tip_text: tip,
      state_text: state === 'here' ? null : FILE_STATE_WORDS[state], ...off(true), hidden,
      reveal_path: revealPath({ kind: 'folder', path, state }), around });
  };
  const playlists: Sidebar['playlists'] = bare.map((p) => {
    const target = `playlist:${p.ref}`;
    const tip = playlistTip(p.name, p.service, p.songs, p.enabled);
    const reveal_path = revealPath({ kind: 'playlist', name: p.name, made: !unmade.has(p.name) });
    targets.set(target, { kind: 'playlist', name: p.name, service: p.service, enabled: p.enabled, count: p.songs,
      path: null, state: 'here', tip_text: tip, state_text: null, ...off(p.enabled), hidden: false, reveal_path, around: [] });
    return { ...p, target, tip_text: tip, ...off(p.enabled), favourite: pinned.has(target), reveal_path };
  });
  const library_folders: Sidebar['library_folders'] = libraryBare.map((f) => {
    const target = `folder:${f.path}`;
    const tip = libraryFolderTip(f.name, f.files);
    folder(target, f.name, f.files, f.path, 'here', tip);
    return { ...f, target, tip_text: tip, favourite: pinned.has(target), reveal_path: f.path };
  });
  const watched: WatchedEntry[] = folders.map((w) => {
    const target = `folder:${w.path}`;
    const state_text = w.state === 'here' ? null : FILE_STATE_WORDS[w.state];
    const tip = watchedTip(w.place, w.files, w.crates.filter((c) => !c.hidden).length, w.crate_count, w.too_many, w.state);
    folder(target, w.name, w.files, w.path, w.state, tip);
    const crates = w.crates.map((c) => {
      const said = (hidden: boolean) => crateTip(c.tip, c.files, w.state, w.name, hidden, w.too_many, w.crate_count);
      const key = `folder:${c.path}`;
      const around = foldersAround(folders, c.path);
      folder(key, c.label, c.files, c.path, w.state, said(false), around, c.hidden);
      return { ...c, target: key, tip_text: said(c.hidden), state_text, favourite: pinned.has(key),
        reveal_path: revealPath({ kind: 'folder', path: c.path, state: w.state }), around };
    });
    return { ...w, crates, target, tip_text: tip, state_text, favourite: pinned.has(target),
      reveal_path: revealPath({ kind: 'folder', path: w.path, state: w.state }) };
  });
  return { playlists, watched, library_folders, targets };
}

/** What To-do's and Download limits' pages say in their tooltips, beside the name (words.todo_signal, limits_signal). */
export const todoSignal = (todo: number): string | null => (todo > 0 ? `${count(todo)} to look at` : null);
export const limitsSignal = (warning: boolean): string | null =>
  (warning ? 'a warning sign to look at, or a service paused today' : null);

/** views.never_unlisted: a Never download song with no file to show is left out of its playlists */
const unlisted = (s: FakeState, h: { key: string; t: FakeTrack | null | undefined }) =>
  s.never.includes(h.key) && !hasFileInPlace(h.t);

export function sidebarOf(s: FakeState, todo: number, limits_warning: boolean): Sidebar {
  const files = filesOf(s);
  const used = new Set(s.playlists.map((p) => fold(p.folder)));
  // the Library folders by the place of the file, as the folder view lists it (libraryFolder; D5)
  const lib = new Map<string, number>();
  for (const t of files) {
    const dir = libraryFolder(pathOf(t)!);
    if (dir !== null) lib.set(dir, (lib.get(dir) ?? 0) + 1);
  }
  const libraryBare = [...lib].filter(([n]) => !used.has(fold(n)))
    .sort(([a], [b]) => (fold(a) < fold(b) ? -1 : fold(a) > fold(b) ? 1 : a < b ? -1 : a > b ? 1 : 0))
    .map(([name, n]) => ({ path: `Library/${name}`, name, files: n }));
  const barePlaylists = s.playlists.map((p) => {
    const read = readOf(s, p.folder);
    return { name: p.folder, ref: playlistRef(p.link) ?? '', service: serviceOfLink(p.link) as PlaylistService | null,
      enabled: p.enabled,
      songs: read ? new Set(read.held.filter((h) => !unlisted(s, h)).map((h) => h.key)).size : null };
  });
  const found = cratesIn(s);
  const listed = listedCounts(s);
  const bareWatched: BareWatched[] = s.imp.folders.filter((f) => f.kind === 'import')
    .sort((a, b) => (fold(base(a.path) || a.path) < fold(base(b.path) || b.path) ? -1
      : fold(base(a.path) || a.path) > fold(base(b.path) || b.path) ? 1 : a.path < b.path ? -1 : 1))
    .map((f) => ({ path: f.path, name: base(f.path) || f.path, place: placeWords(f.path),
      files: listed.get(f.id) ?? 0,
      state: f.offline ? 'offline' : f.missing ? 'folder_missing' : 'here', ...found[f.path] }));
  const made = new Set([...lib.keys()].map(fold));   // the fake's Library/ holds a folder where a file sits
  const unmade = new Set(s.playlists.filter((p) => !made.has(fold(p.folder))).map((p) => p.folder));
  const { playlists, watched, library_folders, targets } = sidebarRows(barePlaylists, bareWatched, libraryBare,
    s.favourites, unmade);
  return { todo, todo_text: todoSignal(todo), all_tracks: files.length,
    not_in_playlist: files.filter((t) => !t.in_playlists).length, limits_warning, limits_warning_text: limitsSignal(limits_warning),
    favourites: [...new Set(s.favourites)].filter((k) => targets.has(k)).map((key) => ({ key, ...targets.get(key)! })),
    playlists, watched, library_folders };
}

// words.FAVOURITE_*: the refusals of `edit_favourites`
export const FAVOURITE_OP = 'Say add, remove or move; remove takes no place (--to N).';
export const FAVOURITE_MOVE_ONE = 'Move one favourite at a time: name one playlist or folder, and --to N.';
export const FAVOURITE_ONE_PLACE = 'A place takes one favourite: name one playlist or folder with --to N.';
export const FAVOURITE_TO = '--to counts from 1, the first favourite.';
const notAPlace = (name: string): string =>
  `${name} can't be a favourite: a favourite is a playlist, a Library folder that no playlist uses, a watched folder or a folder inside one.`;
const notStored = (name: string): string => `${name} is not one of your favourites.`;
const favouriteAway = (name: string): string =>
  `${name} isn't there right now (a playlist taken out of playlists.txt, or a folder on a drive that is away), so it has no place to move to.`;

/** A favourite list operation refused: `unknown_id` (bad_args) or `refused`, with the engine's words. */
type FavouriteRefusal = { refusal: 'unknown_id' | 'refused'; message: string };

/** A favourite's name as the refusals say it (api._scope_namer): the playlist's folder name, else the folder's last part. */
export function favouriteName(playlists: readonly { folder: string; link: string }[], key: string): string {
  const playlist = playlists.find((p) => `playlist:${playlistRef(p.link)}` === key);
  if (playlist) return playlist.folder;
  return (key.startsWith('folder:') && key.slice('folder:'.length).replace(/\/+$/, '').split('/').pop()) || key;
}

/** api.HubApi._favourite_placed: `stored` with `key` (in it or not) at place `to`, counted among the favourites the
 *  Library lists, past the end being the last; and that place. The keys that are gone keep their places. */
function favouritePlaced(stored: readonly string[], key: string, to: number, resolving: ReadonlySet<string>): [string[], number] {
  const others = stored.filter((k) => k !== key);
  const listed = others.filter((k) => resolving.has(k));
  const place = Math.min(to, listed.length + 1);
  if (stored.includes(key) && stored.filter((k) => resolving.has(k)).indexOf(key) + 1 === place) return [[...stored], place];
  const at = place <= listed.length ? others.indexOf(listed[place - 1]) : listed.length ? others.indexOf(listed[listed.length - 1]) + 1 : others.length;
  return [[...others.slice(0, at), key, ...others.slice(at)], place];
}

/** api.HubApi._favourites_edited: `add` (with `to`: one key put at that place), `remove` and `move` on the `stored` list,
 *  `keys` without repeats: `[the new list, the keys changed, the keys that were so already, the place]`. `resolving`:
 *  the keys that exist right now; `name` words a refusal. */
export function editedFavourites(op: FavouritesEdited['op'], stored: readonly string[], keys: readonly string[], to: number | null,
  resolving: ReadonlySet<string> | readonly string[], name: (key: string) => string = (k) => k,
): [string[], string[], string[], number | null] | FavouriteRefusal {
  const there = new Set(resolving);
  if (op === 'remove') {
    const taken = keys.filter((k) => stored.includes(k));
    return [stored.filter((k) => !taken.includes(k)), taken, keys.filter((k) => !stored.includes(k)), null];
  }
  if (op === 'add') {
    const fresh = keys.filter((k) => !stored.includes(k));
    const bad = fresh.find((k) => !there.has(k));
    if (bad !== undefined) return { refusal: 'unknown_id', message: notAPlace(name(bad)) };
    if (to === null) return [[...stored, ...fresh], fresh, keys.filter((k) => stored.includes(k)), null];
  }
  const key = keys[0];
  if (op === 'move' && !stored.includes(key)) return { refusal: 'unknown_id', message: notStored(name(key)) };
  if (!there.has(key)) return { refusal: 'refused', message: favouriteAway(name(key)) };
  const [next, place] = favouritePlaced(stored, key, to!, there);
  const same = next.length === stored.length && next.every((k, i) => k === stored[i]);
  return [next, same ? [] : [key], same ? [key] : [], place];
}

// ---------- what a row says of its file, its playlists and To-do (views.row_state, row_place, row_playlists, in_todo) ----------
/** `switchedOff`: the names of the switched-off playlists */
export function rowState(r: Pick<LibraryRow, 'file_state' | 'in_playlists' | 'own' | 'playlists'> & { track_id?: string },
  switchedOff: readonly string[])
  : Pick<LibraryRow, 'playable' | 'dim' | 'dim_text'> {
  const playable = r.file_state === 'here';
  const off = !r.in_playlists && !ownRow(r) && r.playlists.every((p) => switchedOff.includes(p));
  return { playable, dim: off || !playable, dim_text: rowDimText(off, playable, r.playlists.length) };
}
export const rowPlace = (place: string | null, playlist: boolean): Pick<LibraryRow, 'place_text'> =>
  ({ place_text: playlist && place ? `in ${place}` : null });
export const rowPlaylists = (names: readonly string[]): Pick<LibraryRow, 'playlists_text' | 'playlists_more'> =>
  ({ playlists_text: names.length ? names.join(', ') : null, playlists_more: Math.max(names.length - 1, 0) });
/** views.has_state_to_do: the song has something to do for its own state (To-do lists it in that group, not hidden).
 *  `asked`: the songs with an open "same song" question; `never`: the Never download keys; `t` null: a playlist song with
 *  no record yet. */
function hasStateToDo(t: FakeTrack | null, asked: ReadonlySet<string>, never: readonly string[]): boolean {
  // the group of the song's own state: "Other" is another reason
  return !!t && !t.hidden && todoListed(t, asked, never) && stateGroup(t) !== null;
}
/** views.wait_of: what a song without a file waits as. `t` null: a playlist song with no record yet. */
const waitOf = (key: string, t: FakeTrack | null, asked: ReadonlySet<string>): NonNullable<LibraryRow['wait']> =>
  (t && !asked.has(key) && stateGroup(t) === 'not_found' ? 'not_found' : 'waiting');
/** views.switched_off_names */
const switchedOffNames = (s: FakeState): string[] => unreadNames(s, true);
/** views.unread_names: the playlists no sync reads (switched off, or Liked music while its switch is off) */
export function unreadNames(s: FakeState, readsLiked = likedOn(s)): string[] {
  const read = new Set(s.playlists.filter((p) => p.enabled && (readsLiked || !isLikedLink(p.link))).map((p) => p.folder));
  return s.playlists.map((p) => p.folder).filter((n) => !read.has(n));
}
/** views.track_detail's `wait_mark`: the wait of the song's Library row, for a song without a file that has one (a
 *  playlist holds it and it isn't on Never download); Switched off only when no switched-on playlist holds it. */
export function detailWait(s: FakeState, t: FakeTrack, asked: ReadonlySet<string>)
  : { wait: LibraryRow['wait']; wait_mark: LibraryRow['wait_mark'] } {
  const wait = qualityOf(t) === 'missing' && t.in_playlists && !s.never.includes(t.track_id)
    ? waitOf(t.track_id, t, asked) : null;
  const names = songPlaylists(s, t.track_id) ?? [];
  const off = names.length > 0 && names.every((n) => switchedOffNames(s).includes(n));
  const next_try = wait === 'not_found' ? nextTry(t.next_try_days, s.now) : null;
  return { wait, wait_mark: rowWait({ wait, next_try, hidden: t.hidden }, off, dateOnly(s.now), asked.has(t.track_id)).wait_mark };
}
/** views.in_todo: the song `key` is on the To-do list, for its own state or as an open question. */
export function inTodo(key: string, t: FakeTrack | null, asked: ReadonlySet<string>, never: readonly string[]): boolean {
  return asked.has(key) || hasStateToDo(t, asked, never);
}

// ---------- the words of one song's details (views.track_words) ----------
/** words.short_url: the host without "www.", then the start of the path and query, both as the link writes them (Python's
 *  `urlsplit`, not `new URL`, which encodes and resolves them); what isn't a URL with a host stays as it is */
export function shortUrl(url: string | null): string | null {
  if (!url) return null;
  const parts = /^[a-z][a-z0-9+.-]*:\/\/([^/?#]*)([^?#]*)(\?[^#]*)?/i.exec(url);
  if (!parts) return url;
  const [, authority, path, query = ''] = parts;
  const at = authority.slice(authority.lastIndexOf('@') + 1);
  const name = at.startsWith('[') ? at.slice(1, at.indexOf(']')) : at.split(':')[0];
  if (!name || authority.includes('[') !== authority.includes(']')) return url;
  const host = name.toLowerCase().replace(/^www\./, '');
  const rest = Array.from(`${path === '/' ? '' : path}${query === '?' ? '' : query}`);   // cut by characters, as Python
  return rest.length > 9 ? `${host}${rest.slice(0, 9).join('')}…` : `${host}${rest.join('')}`;
}
/** words.quality_text: what a quality class means, beside its badge (whose label may already say "LOSSY"). */
function qualityText(q: Quality, label: string, checked: boolean): string {
  if (!checked) return 'sound not checked yet';
  if (label === 'LOSSY' && q === 'good_lossy') return 'hard to hear';
  return { lossless: 'verified lossless', good_lossy: 'lossy, hard to hear', weak: 'lossy, audible',
    fake: 'fake lossless', missing: 'no file yet' }[q];
}
type TrackWordsFacts = Pick<TrackDetail, 'path' | 'place' | 'playlists' | 'source_url' | 'source_how' | 'quality'
  | 'quality_label' | 'sound_checked' | 'file_state'>;
export function trackWords(t: TrackWordsFacts) {
  return {
    place_text: rowPlace(t.place, true).place_text,
    playlists_text: t.playlists ? rowPlaylists(t.playlists).playlists_text : null,
    file_name: t.path ? base(t.path) : null,
    source_url_text: shortUrl(t.source_url),
    source_how_text: sourceHowWords(t.source_how),
    quality_text: qualityText(t.quality, t.quality_label, t.sound_checked),
    file_state_text: fileStateText(t.file_state),
  };
}

/** views.track_decision over the items `todo` lists (in To-do's order): the song's check (also one inside a batch), then a
 *  duplicate group with its file, then the parked upgrade (not while the file waits as missing). */
export function trackDecision(items: TodoItem[], track: Pick<TrackDetail, 'track_id' | 'path' | 'upgrade'>
  & Partial<Pick<TrackDetail, 'missing'>>): TrackDecision | null {
  for (const i of items) {
    const own = isBatch(i) ? i.batch.tracks.find((t) => t.track_id === track.track_id) : i;
    if (own && own.group === 'rekordbox_check' && !own.pair && own.track_id === track.track_id) {
      return { kind: 'check', item_id: own.track_id, item: own };
    }
    if (isDuplicate(i) && i.pair.files.some((f) => f.song_key === track.track_id || (!!track.path && f.path === track.path))) {
      return { kind: 'duplicate', item_id: i.track_id, item: i };
    }
  }
  return track.upgrade && !track.missing ? { kind: 'upgrade', item_id: track.track_id } : null;
}

/** views.MULTI_GROUPS: the groups where several items can be selected at once. */
export const MULTI_GROUPS: TodoGroupKey[] = ['upgrade_ready', 'rekordbox_check', 'cdj', 'missing_file'];

// ---------- the view's state and its empty words (views.library_state, library_empty_words; words.also_text) ----------
const NOT_IN_LAST_READ = "This playlist wasn't in the last read.";             // words.NOT_IN_LAST_READ
const NEVER_READ_BODY = "It was added since, or it couldn't be opened. Read your playlists to see its songs.";
const LIBRARY_GONE: Record<string, string> = { playlist: "This playlist isn't in your list any more.",
  folder: "This folder isn't in your library any more." };
const LIBRARY_EMPTY_VIEW: Record<string, string> = { all: LIBRARY_NO_TRACKS, unlisted: 'Every track is in a playlist.',
  playlist: 'This playlist is empty.', folder: 'No music in this folder.' };

export const libraryState = (view: string, gone: boolean, readAt: string | null, libraryFiles: number, viewFiles: number)
  : Pick<Library, 'gone' | 'library_empty' | 'has_files' | 'never_read'> =>
  ({ gone, library_empty: !libraryFiles, has_files: viewFiles > 0, never_read: view === 'playlist' && !gone && readAt === null });

type EmptyInput = Pick<Library, 'view' | 'title' | 'empty' | 'gone' | 'never_read'> & { rows: unknown[]; also: unknown[] | null };
function libraryEmpty(lib: EmptyInput, query: string, filter: string): LibraryEmptyKind | null {
  if (lib.empty === 'empty_library') return 'library';
  if (lib.gone) return 'gone';
  if (lib.rows.length) return null;
  if (lib.never_read) return 'never_read';
  if (searchFold(query).trim()) return 'search';
  return filter === 'all' ? 'empty' : 'filter';
}
function libraryEmptyText(kind: LibraryEmptyKind, lib: EmptyInput, query: string, beside: boolean): string {
  if (kind === 'library') return LIBRARY_NO_TRACKS;
  if (kind === 'gone') return LIBRARY_GONE[lib.view];
  if (kind === 'never_read') return NOT_IN_LAST_READ;
  const found = `“${query.trim()}”`;
  if (kind === 'search') return beside ? `None of the playlist's songs match ${found}.` : `Nothing in ${lib.title} matches ${found}.`;
  if (kind === 'filter') return beside ? "None of the playlist's songs have this quality." : 'No tracks with this quality here.';
  return LIBRARY_EMPTY_VIEW[lib.view];
}
export function libraryEmptyWords(lib: EmptyInput, query: string, filter: string)
  : Pick<Library, 'empty_text' | 'empty_body_text' | 'empty_kind'> {
  const kind = libraryEmpty(lib, query, filter);
  const beside = kind !== null && kind !== 'library' && kind !== 'gone' && !!lib.also?.length;
  return { empty_text: kind && libraryEmptyText(kind, lib, query, beside),
    empty_body_text: !beside && kind === 'never_read' ? NEVER_READ_BODY : null, empty_kind: beside ? null : kind };
}
export const alsoHint = (folder: string, neverRead: boolean): string =>
  neverRead ? `files in ${folder}, until the playlist is read` : `files in ${folder} that aren't in this playlist`;

// ---------- what a song without a file says (words.next_try_text, wait_text, wait_tip, no_file_text; views.wait_mark) ----------
export function nextTryText(next_try: string | null, today: string): string | null {
  if (next_try === null) return null;
  if (next_try === 'next_sync' || next_try <= today) return 'tried again at the next sync';
  const days = Math.round((Date.parse(`${next_try}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86_400_000);
  return `next try in ${plural(days, '1 day', '{n} days')}`;
}
export function waitMark(wait: LibraryRow['wait'], off: boolean, next_try: string | null, hidden: boolean,
  today: string): LibraryRow['wait_mark'] {
  if (wait === null) return null;
  if (wait === 'not_found') {
    const line = nextTryText(next_try, today);
    return { tone: 'missing', text: 'NOT FOUND', tip_text: `Nothing usable found yet${line ? `, ${line}` : ''}. ${
      hidden ? 'You hid it from To-do.' : 'To-do has other ways to get it.'}` };
  }
  return off ? { tone: 'quiet', text: 'Switched off', tip_text: SWITCHED_OFF_TIP }
    : { tone: 'quiet', text: 'Waiting', tip_text: 'Downloads at the next sync' };
}
export function noFileText(wait: 'waiting' | 'not_found', next_try: string | null, off: boolean, hidden: boolean,
  today: string): string {
  if (wait !== 'not_found') {
    return off ? 'Its playlist is switched off, so nothing new downloads. Switch it on in Playlists to get this song.'
      : 'It downloads at the next sync: from Qobuz when it has it, else from the best other source.';
  }
  const again = next_try === null ? '' : ` Qobuz looks again ${
    next_try === 'next_sync' || next_try <= today ? 'at the next sync' : `on ${dayMonth(next_try, today)}`}.`;
  return `No source had a usable copy when the sync looked.${again} ${
    hidden ? 'You hid it from To-do.' : 'To-do has links to buy it or get it another way.'}`;
}
/** views.row_wait: what a row without a file says of its wait, from its own `wait`, `next_try` and `hidden`; `held`:
 *  its "Is this the same song?" question is open, so it waits for the answer and nothing else */
export function rowWait(r: Pick<LibraryRow, 'wait' | 'next_try' | 'hidden'>, off: boolean, today: string, held: boolean)
  : Pick<LibraryRow, 'wait_mark' | 'next_try_text' | 'no_file_text'> {
  if (r.wait !== null && held) {
    return { wait_mark: { tone: 'quiet', text: 'Waiting', tip_text: 'Waits for your answer in To-do' }, next_try_text: null,
      no_file_text: 'To-do asks whether a file of yours is this song. It downloads only if you answer no.' };
  }
  return { wait_mark: waitMark(r.wait, off, r.next_try, r.hidden, today), next_try_text: nextTryText(r.next_try, today),
    no_file_text: r.wait === null ? null : noFileText(r.wait, r.next_try, off, r.hidden, today) };
}

// ---------- the header, the filter strip and a folder's folders inside (views.header_subtitle, library_filters, folder_crates, library_target) ----------
const FILTER_STRIP: Record<LibraryFilter, [label: string, dot: Quality | null]> = {
  all: ['All', null], lossless: ['Lossless', 'lossless'], good_lossy: ['Good lossy', 'good_lossy'], weak: ['Weak', 'weak'],
  fake: ['Fake', 'fake'], upgrade_ready: ['Upgrade ready', 'lossless'],
};
export function libraryFilters(chips: Library['chips'], chosen: string): Library['filters'] {
  return LIBRARY_FILTERS.filter((f) => f !== 'fake' || chips.fake > 0 || chosen === 'fake')
    .map((key) => ({ key, label: FILTER_STRIP[key][0], count: chips[key], dot: FILTER_STRIP[key][1] }));
}
/** views.applied_sort: the order a view's rows are in, the one asked for or the view's own. */
export function appliedSort(view: LibraryView, sort: LibrarySort | null): LibrarySort {
  const asked = sort ?? (view === 'playlist' ? 'order' : 'artist');
  return view !== 'playlist' ? asked.replace('order', 'artist') as LibrarySort : asked;
}
/** words.folders_with_music: "1 folder with music", "1,240 folders with music". */
const foldersWithMusic = (n: number): string => (n === 1 ? '1 folder with music' : `${count(n)} folders with music`);
/** views._not_lossless */
const notLosslessOf = (by: Library['summary']['by_quality']): number => by.good_lossy + by.weak + by.fake;
/** views.to_do_words: what the strip says beside "Not lossless yet" about To-do, and why fewer are in it (`m`: how many
 *  of those files are in To-do). */
export function toDoWords(m: number, notLossless: number): Pick<Library['summary'], 'to_do_text' | 'to_do_tip_text'> {
  // with nothing that isn't lossless there is nothing to say about To-do ("· none in To-do" beside a 0 says nothing)
  const to_do_text = notLossless === 0 ? null : m === notLossless ? 'all in To-do' : m === 0 ? 'none in To-do' : `${count(m)} in To-do`;
  const to_do_tip_text = m < notLossless ? `${m === 0 ? 'None' : count(m)} of them in To-do: files of your own in no playlist and hidden tracks aren't` : null;
  return { to_do_text, to_do_tip_text };
}
/** words.downloaded_of: a read playlist's count, "13 of 18 downloaded". */
const downloadedOf = (withFile: number, listed: number): string => `${count(withFile)} of ${count(listed)} downloaded`;
/** words.quality_split's words, in the bar's order. */
const SPLIT_WORDS: [Quality, string][] = [['lossless', 'lossless'], ['good_lossy', 'good lossy'], ['weak', 'weak'],
  ['fake', 'fake'], ['missing', 'missing']];
/** views.strip_words: the strip's line under the share (words.checked_line) and the quality bar in words
 *  (words.quality_split), where a read playlist's songs without a file are "waiting". */
export function stripWords(by: Library['summary']['by_quality'], tracks: number, songs: Library['songs'])
  : Pick<Library['summary'], 'lossless_share_text' | 'by_quality_text'> {
  const checked = Object.values(by).reduce((n, c) => n + c, 0);
  const line = !tracks ? 'lossless · no tracks yet' : !checked ? 'lossless · none checked yet'
    : `${count(by.lossless)} of ${count(checked)} checked${songs ? '' : ' tracks'}`;
  const waiting = songs ? Math.max(0, songs.listed - songs.with_file) : 0;
  const split = SPLIT_WORDS.filter(([q]) => by[q] > 0).map(([q, word]) => `${count(by[q])} ${word}`);
  if (waiting) split.push(`${count(waiting)} waiting`);
  return { lossless_share_text: songs ? `${line} · ${downloadedOf(songs.with_file, songs.listed)}` : line,
    by_quality_text: split.join(' · ') || null };
}
export function headerSubtitle(subtitle: string[], songs: Library['songs'], strip: boolean): string[] {
  if (!songs || subtitle.length < 2) return [...subtitle];
  if (strip) return subtitle.filter((_, i) => i !== 1);
  if (songs.listed <= songs.with_file) return [...subtitle];
  return subtitle.map((p, i) => (i === 1 ? downloadedOf(songs.with_file, songs.listed) : p));
}
export function folderCrates(kind: Library['folder_kind'], below: number, rows: readonly Pick<LibraryRow, 'subfolder'>[])
  : Pick<Library, 'has_subfolders' | 'too_many_text'> {
  return { has_subfolders: rows.some((r) => !!r.subfolder),
    too_many_text: kind === 'watched' && below > CRATE_LIMIT ? tooManyText(below) : null };
}
export function libraryTarget(view: LibraryView, key: string | null, playlists: readonly string[],
  libraryFolders: readonly string[]): { view: LibraryView; key: string | null } {
  if (view === 'folder') return { view, key: nfc(key ?? '').replace(/\/+$/, '') };
  if (view !== 'playlist') return { view, key: null };
  const name = fold(key ?? '');
  const line = playlists.find((p) => fold(p) === name);
  if (line !== undefined) return { view, key: line };
  const own = [...libraryFolders].filter((n) => fold(n) === name).sort()[0];
  return own === undefined ? { view, key } : { view: 'folder', key: `Library/${own}` };
}

// ---------- library() (views.library) ----------
type Key = string | number | boolean | Key[];
function compare(a: Key, b: Key): number {
  if (Array.isArray(a) && Array.isArray(b)) {
    for (let i = 0; i < Math.min(a.length, b.length); i++) {
      const c = compare(a[i], b[i]);
      if (c) return c;
    }
    return a.length - b.length;
  }
  return a < b ? -1 : a > b ? 1 : 0;
}
const SORTS: Record<string, (r: LibraryRow) => Key> = {
  title: (r) => fold(r.title),
  artist: (r) => [fold(r.artist), fold(r.title)],
  length: (r) => r.duration_s ?? 0,   // an unknown one is put last apart from its value
  source: (r) => r.source_name ?? '',
  quality: (r) => (r.sound_checked ? QUALITIES.indexOf(r.quality) : QUALITIES.length),
  added: (r) => r.added ?? '',
  order: (r) => [r.position === null, r.position ?? 0, fold(r.artist), fold(r.title)],
  folder: (r) => [!r.in_playlists, fold(r.folder), fold(r.artist), fold(r.title)],
};
/** Python's `round(x, 4)`: the nearer number of four places, an exact tie (an odd count of 32nds) to the even one. */
export function round4(x: number): number {
  if (Math.abs((x * 32) % 2) !== 1) return Number(x.toFixed(4));
  const down = Math.floor(x * 10000);
  return (down + Math.abs(down % 2)) / 10000;
}
type Entry = { row: LibraryRow; t: FakeTrack | null };
/** a quality filter (and its chip) never holds a file whose sound isn't checked yet, nor a song without a file */
const matches = (e: Entry, filter: string): boolean => filter === 'all'
  || (e.t !== null && (filter === 'upgrade_ready' ? !!e.t.upgrade : !e.t.unchecked && e.row.quality === filter));

type LibraryFail = { refused: string };
/** A song's page on its service, as the row and the details both carry it (the engine: the read's link, else the one
 *  its key gives); the fake gives a song without its own `link` a Spotify one. */
export const fakeLink = (t: FakeTrack): TrackLink =>
  t.link ?? { url: `https://open.spotify.com/track/${t.track_id}`, label: 'Open in Spotify', service: 'spotify' };

/** One view of the library, as `HubApi.library` answers it. A request the engine would refuse (a view it doesn't
 *  know, a playlist or folder view without its key, a filter it doesn't know) comes back as `{refused}`. */
export function libraryOf(s: FakeState, asked_view: string, asked_key: string | null, query: string, filter: string,
  sort: LibrarySort | null): Omit<Library, 'aiff_stopped' | 'actions'> | LibraryFail {
  if (!(LIBRARY_VIEWS as readonly string[]).includes(asked_view)) return { refused: `view must be one of ${LIBRARY_VIEWS.join(', ')}` };
  if ((asked_view === 'playlist' || asked_view === 'folder') && !asked_key) return { refused: `a ${asked_view} view needs its key` };
  if (!(LIBRARY_FILTERS as readonly string[]).includes(filter)) return { refused: `filter must be one of ${LIBRARY_FILTERS.join(', ')}` };
  const files = filesOf(s);
  const sites = sitesOf(s);
  const held = holders(s);
  const asked = new Set(s.imp.questions.map((q) => q.song_key));
  const own = files.map((t) => libraryFolder(pathOf(t)!)).filter((n): n is string => n !== null);
  const { view, key } = libraryTarget(asked_view as LibraryView, asked_key, s.playlists.map((p) => p.folder), own);
  const viewLine = view === 'playlist' ? s.playlists.find((p) => p.folder === key) : undefined;
  const off = viewLine !== undefined && !viewLine.enabled;
  const today = dateOnly(s.now);
  const switchedOff = switchedOffNames(s);
  type Bare = Omit<LibraryRow, 'away' | 'in_todo' | 'playable' | 'dim' | 'dim_text' | 'place_text' | 'playlists_text' | 'playlists_more'
    | 'wait_mark' | 'next_try_text' | 'no_file_text'>;
  /** the fields that follow from a row's own ones (`t` null: a song with no record yet) */
  const finish = (row: Bare, t: FakeTrack | null): LibraryRow => ({ ...row, in_todo: inTodo(row.track_id, t, asked, s.never),
    ...rowState(row, switchedOff), away: awayMark(row.file_state), ...rowPlace(row.place, view === 'playlist'),
    ...rowPlaylists(row.playlists),
    ...rowWait(row, off, today, asked.has(row.track_id)) });
  const mk = (t: FakeTrack, over: Partial<Bare> = {}): Entry => ({ t, row: finish({
    ...trackRow(t), file_state: pathState(s, t), wait: null, next_try: null, position: null,
    place: placeOf(sites, pathOf(t)!), subfolder: null, playlists: held.get(t.track_id) ?? [], track_link: fakeLink(t),
    in_missing_files: !!t.missing && inMissingGroup(t), removal: removalOfFile(t), ...over }, t) });

  let entries: Entry[] = [];
  let also: Entry[] | null = null;
  let folderKind: Library['folder_kind'] = null;
  let readAt: string | null = null;
  let enabled: boolean | null = null;
  let service: PlaylistService | null = null;
  let songs: Library['songs'] = null;
  let gone = false;
  let cratesBelow = 0;
  let title = 'All tracks';
  let shownKey: string | null = null;
  let folder: string | null = null;
  let subtitle = (n: string): string[] => [n, 'every folder'];
  if (view === 'unlisted') {
    title = 'Not in a playlist'; folder = NOT_IN_PLAYLIST;
    entries = files.filter((t) => !t.in_playlists).map((t) => mk(t));
    subtitle = (n) => [n, 'in no playlist'];
  } else if (view === 'all') {
    entries = files.map((t) => mk(t));
  } else if (view === 'playlist') {
    const line = viewLine;
    title = shownKey = folder = key ?? '';
    gone = !line;
    if (line) {
      const read = readOf(s, line.folder);
      readAt = read?.read_at ?? null; enabled = line.enabled; service = serviceOfLink(line.link);
      const label = `${SERVICE_NAME[service]} playlist`;
      subtitle = !read ? (() => [label, 'not read yet']) : (n) => [label, n, ...(line.enabled ? [] : ['switched off']), `Library › ${line.folder}`];
      const heldKeys = new Set<string>();
      let position = 0;
      for (const h of read?.held ?? []) {
        position++;
        if (unlisted(s, h)) continue;   // left out, keeping its place (views._playlist_songs)
        heldKeys.add(h.key);
        if (h.t && files.includes(h.t)) {
          const own = fold(libraryFolder(pathOf(h.t)!) ?? '') === fold(line.folder);
          entries.push(mk(h.t, { position, place: own ? null : placeOf(sites, pathOf(h.t)!) }));
          continue;
        }
        // a song without a file: waiting (or, when the sync found nothing usable, Not found)
        const name: FakeTrack = h.t ?? { track_id: h.key, artist: h.artist, title: h.title, folder: '', duration_s: h.duration_s,
          status: 'missing', cutoff_hz: null, source: null, codec: null, in_playlists: true, hidden: false, added: null, cover: null,
          isrc: null, playlists: [line.folder], upgrade: null, rekordbox_check: null, other: null, next_try_days: null,
          rejected_sources: [] };
        const missing: FakeTrack = { ...name, status: 'missing', source: null, cutoff_hz: null, upgrade: null, away: undefined,
          unchecked: undefined };  // no file: nothing whose sound could be checked
        const wait = waitOf(h.key, h.t, asked);
        const playlists = held.get(h.key) ?? [line.folder];
        // in the sync's plan: a switched-on playlist holds it and no question holds it back
        const planned = !asked.has(h.key) && playlists.some((n) => !switchedOff.includes(n));
        entries.push({ t: null, row: finish({ ...trackRow(missing), rev: null, file_state: 'no_file',
          wait, next_try: wait === 'not_found' ? nextTry(h.t!.next_try_days, s.now) : null, position, place: null,
          subfolder: null, playlists, track_link: fakeLink(missing), in_missing_files: false,
          removal: removalOfWaiting(wait === 'not_found' ? h.t : null, planned) }, h.t) });
      }
      also = files.filter((t) => !heldKeys.has(t.track_id) && fold(libraryFolder(pathOf(t)!) ?? '') === fold(line.folder))
        .map((t) => mk(t, { place: null }));
      if (read) songs = { listed: heldKeys.size, with_file: entries.filter((e) => e.row.file_state !== 'no_file').length };
    }
  } else {
    const nkey = key ?? '';
    shownKey = folder = nkey;
    const root = [...sites.roots.keys()].filter((r) => within(nkey, r)).sort((a, b) => depth(b) - depth(a))[0] ?? null;
    folderKind = root === nkey ? 'watched' : root !== null ? 'crate' : nkey.startsWith('Library/') ? 'library' : null;
    const inside = files.filter((t) => folderKind !== null && nfc(pathOf(t)!).startsWith(`${nkey}/`));
    title = folderKind === 'watched' ? sites.roots.get(nkey)! : sites.crates.get(nkey)?.[1] ?? base(nkey);
    const name = base(nkey);
    gone = folderKind === null || (folderKind !== 'watched' && !inside.length);
    cratesBelow = folderKind === 'watched' ? sites.crateCounts.get(nkey) ?? 0
      : [...sites.crates.keys()].filter((c) => c.startsWith(`${nkey}/`)).length;
    const state = folderState(s, nkey);
    const away = state !== 'here' ? [FILE_STATE_WORDS[state]] : [];
    for (const t of inside) {
      const path = nfc(pathOf(t)!);
      const between = path.slice(nkey.length + 1).split('/').slice(0, -1);   // the folders from the folder to the file
      const sub = folderKind === 'crate' ? between.join(' › ')
        : folderKind === 'watched' ? (between.length ? (sites.crates.get(parent(path)) ?? ['', between.join(' › ')])[1] : '') : null;
      entries.push(mk(t, { subfolder: sub }));
    }
    if (folderKind === 'watched') {
      const crates = sites.crateCounts.get(nkey) ?? 0;
      subtitle = (n) => [n, ...away, ...(crates ? [foldersWithMusic(crates)] : []), placeWords(nkey)];
    } else if (folderKind === 'crate') {
      const tip = [sites.roots.get(root!)!, ...nkey.slice(root!.length + 1).split('/')].join(' › ');
      subtitle = (n) => [n, ...away, tip];
    } else if (folderKind === 'library') {
      const listed = s.playlists.some((p) => fold(p.folder) === fold(name));
      subtitle = (n) => [n, ...(listed ? [] : ['no playlist uses it']), `Library › ${name}`];
    }
  }

  const inner = folderCrates(folderKind, cratesBelow, entries.map((e) => e.row));   // before the search and the filter
  const have = entries.filter((e) => e.row.file_state !== 'no_file');
  const hasAnyFile = have.length > 0 || !!also?.length;   // before the search and the filter narrow them
  const by = byQuality(have.map((e) => e.t!));
  const counted = Object.values(by).reduce((n, c) => n + c, 0);
  const notLossless = notLosslessOf(by);
  const listed = have.filter((e) => hasStateToDo(e.t, asked, s.never));
  const lossyListed = notLosslessOf(byQuality(listed.map((e) => e.t!)));
  const strip = stripWords(by, have.length, songs);
  const summary = { tracks: have.length, lossless_share: counted ? round4(by.lossless / counted) : null,
    lossless_share_text: strip.lossless_share_text, by_quality: by, by_quality_text: strip.by_quality_text,
    upgrades_ready: have.filter((e) => e.row.upgrade_ready).length,
    not_lossless: notLossless, to_do: listed.length, not_lossless_in_todo: lossyListed,
    ...toDoWords(lossyListed, notLossless) };
  // the search ignores case and accents (names.search_fold, as the engine's library search and `track find`)
  const q = searchFold(query ?? '').trim();
  const search = (list: Entry[]): Entry[] => (q ? list.filter((e) => searchFold(`${e.row.artist} ${e.row.title}`).includes(q)) : list);
  entries = search(entries);
  also = also && search(also);
  const chips = Object.fromEntries(LIBRARY_FILTERS.map((f) => [f,
    entries.filter((e) => (f === 'all' || e.row.file_state !== 'no_file') && matches(e, f)).length])) as Record<LibraryFilter, number>;
  const narrow = (list: Entry[]): Entry[] => list.filter((e) => matches(e, filter || 'all'));
  entries = narrow(entries);
  also = also && narrow(also);
  const applied = appliedSort(view, sort);
  const order = applied.replace(/^-/, '');
  const byOrder = SORTS[order] ?? SORTS.artist;
  const sign = applied.startsWith('-') ? -1 : 1;
  // views.sort_rows: by length, a row whose length nobody knows goes last either way
  const unknown = (r: LibraryRow): number => (order === 'length' && r.duration_s === null ? 1 : 0);
  const sorted = (list: Entry[]): LibraryRow[] => list.map((e) => e.row)
    .sort((a, b) => unknown(a) - unknown(b) || (unknown(a) ? 0 : sign * compare(byOrder(a), byOrder(b))));
  const rows = sorted(entries);
  const alsoRows = also && sorted(also);
  const empty = gone ? 'gone' as const : rows.length || alsoRows?.length ? null
    : !files.length ? 'empty_library' as const : 'no_match' as const;
  const facts = libraryState(view, gone, readAt, files.length, have.length);
  const emptyWords = libraryEmptyWords({ view, title, empty, rows, also: alsoRows, ...facts },
    query ?? '', filter || 'all');
  const parts = gone ? [] : subtitle(tracksCount(have.length));
  return { title, folder, view, key: shownKey, folder_kind: folderKind,
    subtitle: parts, header_subtitle: headerSubtitle(parts, songs, summary.tracks > 0), summary, chips,
    filters: libraryFilters(chips, filter || 'all'), ...inner, rows, sort: applied, also: alsoRows,
    also_text: alsoRows?.length ? alsoHint(title, facts.never_read) : null,
    also_count_text: alsoRows?.length ? count(alsoRows.length) : null, songs, read_at: readAt, enabled, service,
    empty, ...emptyWords, ...facts, has_any_file: hasAnyFile };
}

/** Issue 37: the collections of the browser column a preview row's song belongs to, as views._members gives them:
 *  every playlist whose read holds it (playlists.txt order; a song no read holds goes by its folder's playlist), then
 *  the folders its file sits in, outer to inner (the deepest watched folder, its crates shown in the sidebar that hold
 *  the file, or a Library folder no playlist uses). `names`: each target's name as the plan's sections say it. */
export function membersOf(s: FakeState, side: Sidebar): { of: (a: PreviewAction) => string[]; names: Record<string, string> } {
  const names: Record<string, string> = {};
  for (const p of side.playlists) names[`playlist:${p.ref}`] ??= p.name;
  const reads = side.playlists.map((p) => ({ target: `playlist:${p.ref}`, keys: new Set(readOf(s, p.name)?.held.map((h) => h.key)) }));
  const places = (path: string): string[] => {
    const lib = libraryFolder(path);
    if (lib !== null) {
      const f = side.library_folders.find((x) => x.name === lib);
      if (!f) return [];
      names[`folder:${f.path}`] = f.name;
      return [`folder:${f.path}`];
    }
    const around = foldersAround(side.watched, path);
    const [w, ...crates] = around;
    if (!w) return [];
    names[w.target] = w.name;
    for (const c of crates) names[c.target] = `${w.name} › ${c.name}`;
    return around.map((r) => r.target);
  };
  const of = (a: PreviewAction): string[] => {
    const out = reads.filter((r) => r.keys.has(a.track_id)).map((r) => r.target);
    const t = s.tracks.find((x) => x.track_id === a.track_id);
    const path = (t && t.status !== 'missing' ? pathOf(t) : null) ?? (a.src?.startsWith('/') ? a.src : null);
    if (path) out.push(...places(path));
    if (!out.length) out.push(...side.playlists.filter((p) => p.name === a.folder).map((p) => `playlist:${p.ref}`));
    return [...new Set(out)];
  };
  return { of, names };
}

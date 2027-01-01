// Fake mode only: an in-memory Discjockey state shaped like the contract. Reads are computed from it, writes change it.
import type {
  AppUpdate, FileState, LibraryRow,
  AnySignalKind, Alignment, Browser, Budget, LastCheck, LoginBrowser, ByQuality, Candidate, PlaylistInfo, PlaylistRow, PreviewAction, Quality, Result, RunDetail,
  DownloadTool, FolderCheck, SetupStatus, Source, ReadStatus, Status, Todo, TodoFilter, TodoGroupKey, TrackRow, Upgrade, FreeDownload,
  PlaylistService, SourceHow, TrackLink, DuplicateWhy, FileSide, ImportPhase, QuestionPair, QuestionWhy,
  RekordboxCheckView, Cutoff,
} from '../types';
import { QUALITIES } from '../types';
import { PLAYLIST_SERVICE_NAMES } from '../../copy';
import { notConnected, readWords } from './problemWords';
import { candidateWords } from './candidateWords';
import { undoText } from './questions';
import type { FakeUpgradeBlock } from './upgradeWays';
import type { MusicFacts, UnreadableFacts } from './importWords';

/** the fake's newest yt-dlp on PyPI */
export const FAKE_NEWEST_YT_DLP = '2026.10.28';

/** The download tools as the fake keeps them: the facts (`value_text` is the engine's words, added when they are read). */
type FakeDownloadTools = Record<'yt-dlp' | 'streamrip', Omit<DownloadTool, 'name' | 'value_text'>>;
export function builtInTools(): FakeDownloadTools {
  return { 'yt-dlp': { version: '2026.10.21', source: 'built_in', waiting: null, previous: null },
    streamrip: { version: '2.1.0', source: 'built_in', waiting: null, previous: null } };
}

/** A service with a daily limit (Qobuz, YouTube Premium, SoundCloud Go+), as the Download limits page shows it. */
export type FakeService = { limit: number; extra_today: number; carry_over: number; used_today: number; days: number[];
  signals: { time: string; kind: AnySignalKind; message: string }[]; last_download: string | null;
  /** "Got it": the time up to which its warning signs were seen (settings.json warnings_seen) */
  seen?: string | null };
export type FakeAccount = FakeService & { browser: Browser; profile?: string | null; profileName?: string | null;
  lastCheck?: LastCheck | null;
  /** a YouTube login kept only to read Liked music: no download account, whatever its checks say since (`Account.liked_only`) */
  likedOnly?: boolean };

/** As the state's `rekordbox_check`: an added_as_new and a swapped one also keep what the two files measured as, a
 *  swapped one whether the file moved up out of not_lossless/, and both the undo (here: the fields as they were). */
export type RekordboxCheck = { reason: 'wrong_song' | 'added_as_new' | 'swapped' | 'repointed' | 'converted' | 'renamed' | 'placed_missing'; since: string; match?: string;
  offset_ms?: number; moved?: boolean; aligned?: boolean; relocate?: boolean; undo?: Partial<FakeTrack>;
  /** issue 43: a `placed_missing` check: rekordbox's track of the missing file was pointed at the new file */
  repointed?: boolean;
  /** stage B: the AIFF batch that left it, whether Reload Tag is still needed, what was written in rekordbox */
  batch?: number; reload_tag?: boolean; rekordbox?: { entries: number; kept: string[] } | null;
  /** as the undo record's `old`: where the old file (added) or the copy of the old audio (swap) is now */
  old_path?: string;
  /** stage D: a `renamed` check's old base name */
  oldName?: string };

/** The facts the import stored about an own file (`models.FileAudio` plus its extension): what the CDJ rule and the AIFF
 *  plan read, with no decoding. `codec` is ffprobe's (`flac`, `alac`, `mp3`, `aac`, `opus`, `vorbis`, `pcm_s16le`,
 *  `pcm_s24le`, `pcm_f32le`, `wmav2` ...); `ext` the file's extension without the dot (the path's own when unset);
 *  `tagsClean` (an AIFF in the library format only): its tags are the download's, so only its name is left to fix. */
/** An AIFF batch that exists from the start (`FakeState.batches`): a scenario's stopped Make all, or a finished one whose
 *  tracks carry their own checks. `id` runs on from 1 in the order given; items `done` are marked done (set the track's
 *  own `rekordbox_check` for the check), `planned` ones are left (the batch is Resumable when `state` is `stopped`). */
export type SeedBatch = { kind: 'upgrade' | 'convert' | 'mixed'; scope: string; state: 'stopped' | 'done';
  started_by?: 'user' | 'make_aiff' | 'cdj_all' | 'upgrade_all' | 'auto_upgrade' | 'download_again';
  items: { track: string; action: 'convert' | 'rename' | 'same_track' | 'place'; state: 'done' | 'planned' }[] };
export type FakeAudio = { codec: string; rate: number | null; bits: number | null; kbps: number | null;
  ext?: string; tagsClean?: boolean };

export type FakeTrack = {
  track_id: string; artist: string; title: string; folder: string; duration_s: number;
  status: Status; cutoff_hz: number | null; source: Source | null; codec: string | null;
  in_playlists: boolean; hidden: boolean; added: string | null; cover: number | null;  // cover: gradient index
  isrc: string | null; playlists: string[]; upgrade: (FakeUpgradeBlock & { cutoff_hz?: null }) | null;
  rekordbox_check: RekordboxCheck | null;
  other: string | null;          // "Other" to-do item text (something is in the way)
  next_try_days: number | null;  // not found: next try in N days
  rejected_sources: string[];
  /** how its source was found (the engine's `source_how`); unset: the default for its source (see sourceHowOf) */
  how?: SourceHow | null;
  file_name?: string;            // superseded duplicates may carry a suffix; Library names never do
  kbps?: number;                 // lossy sources: the bitrate
  free_downloads?: FreeDownload[];
  /** the folder the file sits in when that is not `folder` (the playlist order's target): a tidy-up moves it there */
  at?: string;
  /** the track's page when it isn't the Spotify one every other fake track gets (a Qobuz track) */
  link?: TrackLink;
  /** a song of the user's own that the import found (source `manual`, no folder, in no playlist) */
  own?: boolean;
  /** an own file's folder (absolute); without it the file sits in `/Volumes/Example/Music` */
  dir?: string;
  /** a playlist song's file when it isn't its Library one: a duplicate's file of the user's own took the song over
   *  (the engine's heir, folders._heir), so the song plays from the import folder now */
  file?: string;
  /** an own file the import has read but whose sound it hasn't judged (not yet, or the check failed): its quality is
   *  the codec's guess */
  unchecked?: boolean;
  /** an own file that isn't there to play (the contract's file_state): its drive is away, its folder isn't found, or
   *  the file went since the last scan; it has a path, but the player and the spectrum can't reach it */
  away?: Exclude<FileState, 'here'>;
  /** stage D: the file's stored facts (an own file only). Unset: the WAV the details panel already says (PCM, 24-bit,
   *  44.1 kHz), see `storedAudio` in convert.ts */
  audio?: FakeAudio;
  /** stage D: the song is in rekordbox's Cloud Library Sync, which Convert and Rename leave alone (`cloud`, waiting) */
  cloud?: boolean;
  /** stage D: rekordbox holds a track for this file (default true while rekordbox has a library) */
  inRekordbox?: boolean;
  /** issue 43: the file waits as missing (the engine's `missing_since`): `since` the ISO day of the scan that missed it,
   *  `found` the paths a song found in several places has now (the engine's `ambiguous`). Its path stays. */
  missing?: { since: string; found?: string[] };
  /** issue 43: Download again was asked (the engine's `file_gone`): the song leaves To-do, the next sync downloads it */
  fileGone?: boolean;
};
/** One move of a move batch as the fake keeps it (the engine's `moves` row). */
export type FakeMove = {
  kind: 'file' | 'folder'; track_id: string | null; label: string;
  /** snapshot paths (`Library/...`); a folder move holds the folder paths */
  src: string; dst: string;
  state: 'done' | 'skipped'; reason: string | null; text: string | null;
  /** a folder move: how many files it carried (recorded when it is done) */
  files?: number;
  /** placed_by before the move (an undo restores it) */
  placedBefore: 'app' | 'user' | 'import';
};
export type FakeBatch = {
  id: number; at: string; startedBy: 'tidy' | 'save' | 'rename' | 'undo'; about: { from: string; to: string } | null;
  undoes: number | null; moves: FakeMove[];
};
/** The fake's move log and what a tidy-up knows about the files (src/lib/bridge/fake/tidy.ts). A page scenario
 *  switches the hooks: `s.tidy.noRows`, `s.tidy.failMove`, `s.tidy.stopAfter`, or `s.tidy.placed` / `s.tidy.skips`. */
export type FakeTidy = {
  batches: FakeBatch[];
  nextBatch: number;
  /** placed_by of a file; files not listed are placed by the app */
  placed: Record<string, 'user' | 'import'>;
  /** why the preview can't move a file */
  skips: Record<string, 'offline' | 'not_found' | 'name_taken'>;
  /** hook: nothing is out of place (tidy_preview answers "Every file is where the playlist order puts it.") */
  noRows: boolean;
  /** hook: the move at this index (0-based) of a batch fails ("Couldn't move it: the drive is full") */
  failMove: number | null;
  /** hook: a batch is stopped after this many moves (the job ends `stopped` and still carries its result) */
  stopAfter: number | null;
};
export const emptyTidy = (): FakeTidy => ({ batches: [], nextBatch: 1, placed: {}, skips: {}, noRows: false,
  failMove: null, stopAfter: null });
/** A watched folder as the fake keeps it (folders.ts answers watched_folders from these). */
export type FakeFolder = {
  id: number; path: string; kind: 'library' | 'import'; offline: boolean;
  /** every file the import holds here, read or not (db.import_counts): what removing the folder takes away
   *  (`removal_preview`). The tracks the folder lists, Settings' and the sidebar's number, are `listedCounts`. */
  imported: number;
  /** the folder isn't found (moved, renamed, deleted) while its drive is there; `offline`: the drive is away */
  missing?: boolean;
  /** files the import still works through (not read yet, or read and not sound-checked) */
  waiting: number;
  /** playlist songs whose only file is here: they download again when the folder is removed */
  redownload: number;
};
export type FakeQuestion = { song_key: string; own_key: string; why: QuestionWhy; delta_s: number | null;
  track: QuestionPair['track']; file: FileSide };
export type FakeDuplicate = { group_id: string; why: DuplicateWhy; files: FileSide[] };
/** The fake's watched folders, the import and its To-do questions (src/lib/bridge/fake/folders.ts). */
export type FakeImport = {
  folders: FakeFolder[]; nextId: number;
  /** the files the import couldn't read, with their reason's words */
  unreadable: UnreadableFacts[];
  /** the user stopped an import (kept in library.db until Continue import) */
  stopped: boolean;
  /** Setup's "Your existing music" was skipped */
  skipped: boolean;
  questions: FakeQuestion[]; duplicates: FakeDuplicate[];
  /** first upgrade checks the per-run cap left for later runs */
  deferred: number;
  /** the phase the running import is in (null: none runs) */
  phase: ImportPhase | null;
  /** called on every progress step of a running import (a scenario's files turning up as it reads them) */
  onStep?: (phase: ImportPhase, done: number, total: number) => void;
};
export const emptyImport = (): FakeImport => ({ folders: [], nextId: 2, unreadable: [], stopped: false, skipped: false,
  questions: [], duplicates: [], deferred: 0, phase: null });
export type FakeRun = RunDetail;
export type FakePlaylist = { folder: string; link: string; enabled: boolean; info: PlaylistInfo | null };
export type FakeState = {
  scenario: string;
  /** what check_music_folder answers per path; a path not in it is `new` and usable (unless it isn't absolute) */
  folders: Record<string, Omit<FolderCheck, 'path' | 'path_text' | 'line_text' | 'line_tone' | 'needs_yes' | 'confirm'>>;
  /** what the folder dialog (pick_folder) returns; null: the user cancelled */
  pick: string | null;
  now: Date;
  tracks: FakeTrack[];
  newTracks: { track_id: string; artist: string; title: string; folder: string; duration_s: number }[];
  extraFolders: { folder: string; listed: boolean }[];
  playlists: FakePlaylist[];
  version: number;
  runs: FakeRun[];
  qobuz: FakeService;
  accounts: { youtube: FakeAccount | null; soundcloud: FakeAccount | null };
  qobuzSkipped: boolean;  // "I don't have Qobuz" in setup
  /** Settings' "Read my Liked music" (it only counts with a YouTube account: liked.ts `likedOn`) */
  likedMusic?: boolean;
  /** scenario qobuz_unreadable: add_playlist answers that Qobuz doesn't show a pasted Qobuz playlist */
  qobuzUnreadable?: boolean;
  /** scenario soundcloud_unreadable: add_playlist answers W5 for a pasted SoundCloud playlist */
  soundcloudUnreadable?: boolean;
  /** scenario youtube_mix_refused: add_playlist answers W18 for a pasted YouTube Music link (a mix) */
  youtubeMixRefused?: boolean;
  /** scenario qobuz_not_connected: playlists.txt has a Qobuz line, but Qobuz has no login to read it with */
  qobuzNotConnected?: boolean;
  /** scenario sync:qobuz-start-fails: Start ends at once with `not_set_up` for Qobuz (the end screen's service card) */
  syncNeedsQobuz?: boolean;
  qobuzLastCheck?: LastCheck | null;
  /** find_logins per service on the fake Mac (default: Chrome without a login, Safari without Full Disk Access) */
  browsers?: Partial<Record<'youtube' | 'soundcloud', LoginBrowser[]>>;
  /** a sign-in that never sees the login (shots of the waiting state) */
  signInWaits?: boolean;
  /** a sign-in that never sees the login and gives up as after its 10 minutes (here after a few seconds) */
  signInTimesOut?: boolean;
  /** bridge methods the engine doesn't answer: they come back `crashed`, as client.ts makes a call that throws */
  unanswered?: string[];
  spotifyUser?: string | null;
  setup: FakeSetup;
  /** setup_check_tools' download_tools; update_tools / rollback_tools change it as the engine would */
  downloadTools: FakeDownloadTools;
  /** open_licenses is refused: the licences folder is missing from this copy */
  licensesMissing?: boolean;
  /** the read as it is stored: the words the bridge answers beside it are made per answer (`readStatus`) */
  read_status: StoredRead;
  console_running: boolean;
  /** what the Terminal's job is (`console_running` true): its kind and progress line; null means a sync at "4 of 60", '' a job that has not said how far it is */
  console_kind: string | null;
  console_line: string | null;
  /** the holder is one the registry knows nothing of (an older Discjockey): no job, the unnamed sentence */
  console_unnamed: boolean;
  /** the fake rekordbox is open: Same track on a file that isn't AIFF stops with `rekordbox_open` */
  rekordbox_running?: boolean;
  /** the fake rekordbox library: `none` (no rekordbox on this Mac) or `unreadable`; unset is `ready` */
  rekordbox_state?: 'ready' | 'none' | 'unreadable';
  /** a Same track batch takes this long per track (ms; default 700): long enough to see it running and stop it */
  batchStep?: number;
  /** tracks a Same track batch skips when it reaches them, with the reason its full check finds (a run-time reason) */
  batchSkip?: Record<string, string>;
  /** the sync's Auto-upgrade phase: the fake rekordbox is opened after this many tracks of the batch (the rest wait) */
  autoOpensAfter?: number;
  /** a sync a scenario shows already started: the plan rows (kind, track) it was ticked with, as `job_status().last_sync` names them by id */
  lastSyncRows?: { kind: string; track_id: string }[];
  /** who started a scenario's AIFF batch (batch id -> `aiff_batches.started_by`); unset: the user */
  batchStartedBy?: Record<number, 'user' | 'upgrade_all' | 'auto_upgrade' | 'download_again'>;
  /** stage D: the room per drive (a folder on it, as `AiffPlan.space` says it) in bytes; a drive not listed has 400 GB */
  freeBytes?: Record<string, number>;
  /** stage D: AIFF batches that exist before the page does anything, e.g. a stopped Make all (`seedBatches`, convert.ts) */
  batches?: SeedBatch[];
  /** tracks whose undo is refused when it runs (the engine's words: relocated in rekordbox since, a file changed) */
  undoRefuse?: Record<string, string>;
  offline: boolean;
  /** app_update(): the update check's answer (scenario update_available: a newer version) */
  appUpdate: Pick<AppUpdate, 'state' | 'current' | 'latest' | 'url'>;
  previewRead: boolean;          // false → sync_preview empty 'no_preview'
  errors: boolean;               // every write ends with a problem
  errorTurn: number;
  syncStarts: number;
  never: string[];               // "never download": Spotify ids the plan leaves out
  tidy: FakeTidy;
  imp: FakeImport;
  /** the Favourites' keys in the stored order (`playlist:<ref>`, `folder:<path>`); a key whose target is gone stays stored */
  favourites: string[];
  /** the user's crate switches: crate path -> shown (a crate without one has the default) */
  crateShown: Record<string, boolean>;
  /** playlists (folder names) that were never read; the others are read once a song names them */
  unread: string[];
  /** playlists that were read and held no song */
  emptyRead: string[];
  /** hook: the brief saves (`edit_favourites`, `set_crate_shown`) answer `busy`, as when a running job's write holds library.db */
  briefBusy: boolean;
  /** settings.json's `sync_scope` (issue 39 V2.5b): the collection targets left out and the weekly kinds switched off */
  scope: { off: string[]; weekly_off: ('retry' | 'weekly')[] };
};

// ---------- helpers ----------
export const COVER_COLOURS = ['#ff5a1f', '#7b2cff', '#2fd27a', '#1d6fff', '#e8b93a'];
export function coverUri(i: number | null): string | null {
  if (i === null) return null;
  const a = COVER_COLOURS[i % COVER_COLOURS.length];
  const b = COVER_COLOURS[(i + 1 + (i >> 2)) % COVER_COLOURS.length];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><defs><linearGradient id="g" x1="0" y1="0" `
    + `x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>`
    + `<rect width="10" height="10" fill="url(#g)"/></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}
export const SOURCE_NAMES: Record<Source, string> = { qobuz: 'Qobuz', youtube_music: 'YT Music',
  soundcloud: 'SoundCloud', youtube: 'YouTube', manual: 'bought' };
/** As views.SHORT_OWN / models.OWN_FILE. */
const OWN_SHORT = 'own file';
const OWN_FULL = 'your own file';
export const NOT_CHECKED = 'Not checked';  // words.NOT_CHECKED
const khz = (hz: number) => `${(hz / 1000).toFixed(1)} kHz`;
export function qualityOf(t: FakeTrack): Quality {
  if (t.status === 'missing') return 'missing';
  if (t.status === 'lossless') return 'lossless';
  if (t.status === 'fake_lossless') return 'fake';
  return t.cutoff_hz !== null && t.cutoff_hz <= 17000 ? 'weak' : 'good_lossy';
}
export function qualityLabel(t: FakeTrack): string {
  if (t.unchecked) return NOT_CHECKED;  // views.quality_label: the class is only the codec's guess
  const q = qualityOf(t);
  if (q === 'lossless') return 'LOSSLESS';
  if (q === 'missing') return 'NOT FOUND';
  if (q === 'fake') return `FAKE · ${khz(t.cutoff_hz ?? 16000)}`;
  return t.cutoff_hz ? khz(t.cutoff_hz) : 'LOSSY';
}
/** views.CUTOFF_FORMATS: the lossless containers a fake lossless file's card names, by its path's extension. */
const CUTOFF_FORMATS: Record<string, string> = { flac: 'FLAC', wav: 'WAV', wave: 'WAV', aif: 'AIFF', aiff: 'AIFF',
  aifc: 'AIFF', alac: 'ALAC', caf: 'CAF', wv: 'WavPack', ape: 'APE' };
/** views.cutoff: the current file's cutoff as its stat card shows it, the number of kHz over where the highs end and
 *  what that means (null for a lossless or missing file and for a sound not checked yet). */
export function cutoffOf(t: { status: Status; cutoff_hz: number | null; unchecked?: boolean; path?: string | null }): Cutoff | null {
  if (t.status === 'lossless' || t.status === 'missing' || t.unchecked) return null;
  const value = t.cutoff_hz ? (t.cutoff_hz / 1000).toFixed(1) : null;
  if (t.status === 'fake_lossless') {
    const format = CUTOFF_FORMATS[/\.([A-Za-z0-9]+)$/.exec(t.path ?? '')?.[1].toLowerCase() ?? ''];
    return { value, label: `where the highs end · a lossy file inside ${format ? `the ${format}` : 'a lossless file'}` };
  }
  return { value, label: value ? 'where the highs end · lossless reaches about 22 kHz' : 'no clear edge in the highs' };
}
/** views.cutoff_text: `cutoffOf` as one phrase. */
export const cutoffText = (c: Cutoff | null): string | null => (c ? (c.value ? `${c.value} kHz · ${c.label}` : c.label) : null);
export function pathOf(t: FakeTrack): string | null {
  if (t.status === 'missing') return null;
  if (t.file) return t.file;
  if (t.own) return `${t.dir ?? '/Volumes/Example/Music'}/${t.artist} - ${t.title}.${t.audio?.ext ?? 'wav'}`;
  const sub = t.status === 'lossless' ? '' : '/not_lossless';
  return `Library/${t.at ?? t.folder}${sub}/${t.artist} - ${t.title}.aiff`;
}


/** `views.has_file_in_place`: the song has a file that isn't waiting as missing (one on a drive or folder that is away
 *  counts; `fileThere` asks whether it can be played). */
export const hasFileInPlace = (t: FakeTrack | null | undefined): boolean => !!t && t.status !== 'missing' && !t.missing;
/** A to-do item's `file_state` (the contract's): the file's drive or folder state, `no_file` for a song without one. */
export function todoFileState(t: FakeTrack): 'here' | 'offline' | 'folder_missing' | 'file_missing' | 'no_file' {
  // views.file_state: an away drive or folder first (it can't tell), then the stored mark of a file that waits as missing
  return !trackRow(t).path ? 'no_file' : t.away === 'offline' || t.away === 'folder_missing' ? t.away
    : t.missing ? 'file_missing' : 'here';
}
/** Whether the file can be played: its drive is there and it isn't marked missing (views: `state == "here"`). */
export const fileThere = (t: FakeTrack): boolean => !t.away && !t.missing;
/** models.rev's stand-in: 10 hex of an FNV-1a over the record's status, path and parked file (the fake has no second
 *  writer, so its rev only has to be stable and change with those three). */
export function recordRev(status: string, path: string | null, upgradeFile: string | null): string {
  let h = 0x811c9dc5;
  for (const c of JSON.stringify([status, path, upgradeFile])) {
    h = Math.imul(h ^ c.charCodeAt(0), 0x01000193) >>> 0;
  }
  let h2 = h ^ 0x9e3779b9;
  for (const c of JSON.stringify([upgradeFile, path, status])) h2 = Math.imul(h2 ^ c.charCodeAt(0), 0x01000193) >>> 0;
  return (h.toString(16).padStart(8, '0') + h2.toString(16).padStart(8, '0')).slice(0, 10);
}
/** candidates.marks_rev's stand-in: changes with the version in the library and the ones turned down, and nothing else. */
export const marksRev = (t: Pick<FakeTrack, 'status' | 'source' | 'rejected_sources'>): string =>
  JSON.stringify([t.status === 'missing' ? null : t.source, [...t.rejected_sources].sort()]);
/** views.is_own_file: a file of the user's own that the import found, until a download replaces it (the fake's `own` stays:
 *  it says where the song came from, which `todoListed` and `ownRow` ask of the key in the engine). */
const isOwnFile = (t: FakeTrack): boolean => !!t.own && t.source === 'manual';
/** The row's short word for where a file came from (views.SHORT_OWN / SHORT_SOURCE); null without a source. */
const sourceShort = (t: FakeTrack): string | null => (!t.source ? null : isOwnFile(t) ? OWN_SHORT : SOURCE_NAMES[t.source]);
export function trackRow(t: FakeTrack): TrackRow {
  return {
    track_id: t.track_id, artist: t.artist, title: t.title, folder: t.folder, duration_s: t.duration_s || null,
    status: t.status, quality: qualityOf(t), quality_label: qualityLabel(t), sound_checked: !t.unchecked, cutoff_hz: t.cutoff_hz,
    source: t.source, source_name: sourceShort(t), in_playlists: t.in_playlists,
    own: isOwnFile(t), hidden: t.hidden, upgrade_ready: !!t.upgrade, path: pathOf(t), added: t.added, cover_url: coverUri(t.cover),
    rev: recordRev(t.status, pathOf(t), t.upgrade?.file ?? null),
  };
}
export function qualityLine(t: FakeTrack): string {
  const q = qualityOf(t);
  const src = t.source ? SOURCE_NAMES[t.source] : '';
  if (q === 'missing') return 'No file yet';
  if (isOwnFile(t)) return `Your own file (PCM) · ${t.unchecked ? 'sound not checked yet' : 'verified lossless'}`;
  if (q === 'lossless') return t.source === 'manual' ? 'bought file · lossless' : `${src} FLAC · verified lossless`;
  if (q === 'fake') return `${src} FLAC · fake lossless, cutoff ${khz(t.cutoff_hz ?? 16000)}`;
  const kbps = t.kbps ? ` ${t.kbps} kbps` : '';
  return `${src} ${(t.codec ?? 'aac').toUpperCase()}${kbps} · cutoff ${khz(t.cutoff_hz ?? 20000)}`;
}
/** missing.in_group: To-do's Missing files group lists a song whose file waits as missing, unless Download again was
 *  asked (`fileGone`) and no refusal of the placement holds. The Library's `in_missing_files` is the same rule. */
export const inMissingGroup = (t: FakeTrack): boolean => !t.fileGone || !!t.upgrade?.auto_refused?.message;

/** words.TODO_SUB_*: the header's sentence parts, [one, many ({n})] (pinned by the `sub_*` parity cases) */
const TODO_SUB_WORDS = {
  nothing: 'Nothing to do',
  tracks: ['1 track is not lossless yet', '{n} tracks are not lossless yet'],
  questions: ['1 question about your files', '{n} questions about your files'],
  checks: ['1 track to check in rekordbox', '{n} tracks to check in rekordbox'],
  cdj: ["1 file won't play well on CDJs", "{n} files won't play well on CDJs"],
  missing: ['1 song is missing its file', '{n} songs are missing their file'],
} as const;
/** words.LIBRARY_NO_TRACKS: a library with no file, said by the Library and by To-do. */
export const LIBRARY_NO_TRACKS = 'No tracks yet. Run a sync to fill your library.';

/** words.todo_sub: the To-do page's second line as parts in order of importance. Every number counts tracks: "not
 *  lossless yet" sums the chips of the groups below lossless (not `all`, which counts a track once however many groups it
 *  is in), the checks are `check_tracks` (`rekordbox_check` counts items), the CDJ files and the songs whose file is
 *  missing come last. Nothing in any of them: ["Nothing to do"]. */
export function todoSub(chips: Record<string, number>, checkTracks: number): string[] {
  const c = (g: string) => chips[g] ?? 0;
  const tracks = ['upgrade_ready', 'not_found', 'weak', 'good_lossy', 'fake', 'other'].reduce((n, g) => n + c(g), 0);
  const parts = ([[tracks, TODO_SUB_WORDS.tracks], [c('same_song') + c('duplicate'), TODO_SUB_WORDS.questions],
    [checkTracks, TODO_SUB_WORDS.checks], [c('cdj'), TODO_SUB_WORDS.cdj], [c('missing_file'), TODO_SUB_WORDS.missing]] as const)
    .filter(([n]) => n).map(([n, [one, many]]) => (n === 1 ? one : many.replace('{n}', String(n))));
  return parts.length ? parts : [TODO_SUB_WORDS.nothing];
}
/** words.TODO_FILTERS and views.TODO_FILTER_DOTS, in the strip's order (All, then the groups' own). */
const TODO_STRIP: Record<TodoFilter, [label: string, dot: Quality | null]> = {
  all: ['All', null], rekordbox_check: ['rekordbox', null], missing_file: ['Missing', null], same_song: ['Same song?', null],
  duplicate: ['Duplicates', null], upgrade_ready: ['Upgrades', 'lossless'], cdj: ['CDJs', null], not_found: ['Not found', 'missing'],
  weak: ['Weak', 'weak'], good_lossy: ['Good lossy', 'good_lossy'], fake: ['Fake lossless', 'fake'], other: ['Other', null],
};
/** views.todo_filters: To-do's filter strip: All, every filter that holds something, and the ones asked for. */
export function todoFilters(chips: Todo['chips'], asked: readonly TodoFilter[]): Todo['filters'] {
  return (Object.keys(TODO_STRIP) as TodoFilter[]).filter((k) => k === 'all' || asked.includes(k) || chips[k] > 0)
    .map((key) => ({ key, label: TODO_STRIP[key][0], count: chips[key], dot: TODO_STRIP[key][1] }));
}
/** words.FILE_STATE_TEXT: why a song's file isn't there (a watched folder's state line says the same of an away drive). */
export const FILE_STATE_WORDS: Record<Exclude<FileState, 'here'>, string> = {
  offline: 'Offline: connect the drive',
  folder_missing: 'Folder not found',
  file_missing: "This file isn't there any more.",
};
/** words.file_state_text: null when the file is there, and for a song without a file. */
export const fileStateText = (state: FileState | 'no_file'): string | null =>
  (state === 'here' || state === 'no_file' ? null : FILE_STATE_WORDS[state]);
/** words.free_line: the upload an artist's free download comes from. */
export function freeLine(title: string, uploader: string): string {
  return [title, uploader ? `from ${uploader}` : ''].filter(Boolean).join(' · ');
}
/** words.free_hint: under an artist's free download. */
export function freeHint(direct: boolean): string {
  return `${direct ? "The artist's own file" : 'For a follow, a like or an e-mail'} · usually WAV or 320 kbps MP3`;
}
/** views.todo_listed: whether To-do lists the song at all: it is in a playlist (or is the user's own file with a better
 *  version waiting, or waits as missing), has no open "same song" question (`asked`) and isn't a Never download song
 *  without a file. */
export const todoListed = (t: FakeTrack, asked: ReadonlySet<string>, never: readonly string[]): boolean => !asked.has(t.track_id)
  && (t.in_playlists || (!!t.own && !!t.upgrade) || !!t.missing) && !(t.status === 'missing' && never.includes(t.track_id));
/** views._listed_group past `todoListed`: the group of the song's own state, else "other" when something blocks it */
export const todoGroup = (t: FakeTrack): TodoGroupKey | null => stateGroup(t) ?? (t.other ? 'other' : null);
/** views._group: the group of the song's own state */
export function stateGroup(t: FakeTrack): TodoGroupKey | null {
  // a file that waits as missing wins over every other group; once Download again is asked
  // (`fileGone`) the song is in none (a song with no file and `fileGone` is no Not found either)
  // unless the sync's phase refused the placement and the refusal holds (the drive is full, Cloud Library Sync)
  if (t.missing) return inMissingGroup(t) ? 'missing_file' : null;
  if (t.status === 'missing' && t.fileGone) return null;
  if (t.unchecked) return null;  // its quality is only the codec's guess
  if (t.upgrade) return 'upgrade_ready';
  const q = qualityOf(t);
  return q === 'missing' ? 'not_found' : q === 'lossless' ? null : q === 'good_lossy' ? 'good_lossy' : q;
}
/** The row's short line in every group but Upgrade ready, whose line (`upgradeStatus`) asks rekordbox's state too. */
export function todoDetail(t: FakeTrack, g: Exclude<TodoGroupKey, 'upgrade_ready'>): string {
  if (g === 'rekordbox_check') return checkStatus(t.rekordbox_check);
  if (g === 'not_found') {
    const d = t.next_try_days;
    return d === null ? 'tried again at the next sync' : `next try in ${d} day${d === 1 ? '' : 's'}`;
  }
  if (g === 'other') return t.other ?? '';
  // as views._detail: the badge says the kHz
  const kbps = t.kbps && t.status === 'not_lossless' ? `${t.kbps} kbps` : '';
  return [sourceShort(t) ?? '', kbps].filter(Boolean).join(' · ');
}
/** As SOURCE_NAMES in models.py: the details panel's "from YouTube Music". */
export const SOURCE_FULL: Record<Source, string> = { qobuz: 'Qobuz', youtube_music: 'YouTube Music',
  soundcloud: 'SoundCloud', youtube: 'YouTube', manual: 'bought' };
/** The details panel's "from …": an own file reads "your own file" instead of "bought". */
export const sourceFull = (t: FakeTrack): string | null => !t.source ? null : isOwnFile(t) ? OWN_FULL : SOURCE_FULL[t.source];
/** As views.FREE_GROUPS: the row's FREE tag. */
export function todoFree(t: FakeTrack, g: TodoGroupKey): boolean {
  return ['not_found', 'weak', 'good_lossy', 'fake'].includes(g) && !!t.free_downloads?.length;
}
const FORMAT_NAMES: Record<string, string> = { opus: 'Opus', aac: 'AAC', mp3: 'MP3', flac: 'FLAC',
  pcm: 'uncompressed PCM' };
/** As views.source_format_line: what the download was made from; null for an own or bought file. */
export function sourceFormatLine(t: FakeTrack): string | null {
  if (t.status === 'missing' || !t.codec || t.source === 'manual') return null;
  const name = FORMAT_NAMES[t.codec] ?? t.codec.toUpperCase();
  return t.kbps && t.status === 'not_lossless' ? `${name} · ${t.kbps} kbps` : name;
}
/** As views.file_format_line: what the file is. A download is always 16-bit AIFF; an own or bought file names its
 *  container by its extension, plus the bit depth when its codec is PCM. */
export function fileFormatLine(t: FakeTrack): string | null {
  if (t.status === 'missing' || !t.source) return null;
  if (t.source !== 'manual') return 'AIFF · 16-bit';
  const ext = pathOf(t)?.split('.').pop()?.toLowerCase() ?? '';
  const name = ({ aiff: 'AIFF', aif: 'AIFF', wav: 'WAV', flac: 'FLAC', mp3: 'MP3' } as Record<string, string>)[ext]
    ?? (ext ? ext.toUpperCase() : null);
  if (!name) return null;
  // stage D: a file with stored facts says its own depth (a converted file is 16-bit now)
  if (t.audio) return t.audio.codec.startsWith('pcm_') && t.audio.bits ? `${name} · ${t.audio.bits}-bit` : name;
  return t.codec === 'pcm' ? `${name} · 24-bit` : name;
}
/** As views.track_detail's source_how: how the source was found; null for an own or bought file. */
export function sourceHowOf(t: FakeTrack): SourceHow | null {
  if (t.status === 'missing' || !t.source || t.source === 'manual') return null;
  if (t.how !== undefined) return t.how;
  return t.source === 'qobuz' ? 'exact' : 'fallback';
}
/** As views.upgrade_status: the To-do row's short line for an upgrade; `canSwap` is `sameTrackFormatOk`. */
export function upgradeStatus(up: FakeUpgradeBlock, canSwap: boolean): string {
  const r = up.alignment?.result;
  const how = r === 'exact' || r === 'shifted' ? (canSwap ? 'cues can stay' : 'new rekordbox track')
    : r === 'different' ? 'different edit' : 'not compared';
  return `${up.what === 'lossless version' ? 'Lossless' : up.what.replace(' version', '')} ready · ${how}`;
}
/** As views.check_status: the To-do row's short line for a rekordbox check. */
export function checkStatus(c: RekordboxCheck | null): string {
  if (c?.reason === 'repointed') return c.rekordbox ? 'analyse again' : 'a new AIFF, not in rekordbox';
  if (c?.reason === 'swapped' && c.reload_tag === false) return c.moved ? 'relocate, analyse again' : 'analyse again';
  if (c?.reason === 'swapped') return c.moved ? 'relocate, Reload Tag, analyse again' : 'Reload Tag, analyse again';
  if (c?.reason === 'added_as_new') {
    if (c.match === 'exact' || c.match === 'shifted') return c.relocate ? 'relocate, analyse again' : 'add as a new track, set the cues';
    return 'analyse, set the cues again';
  }
  if (c?.reason === 'wrong_song') return 'now the right song: analyse again';
  if (c?.reason === 'converted') return c.rekordbox ? 'an AIFF now: nothing to redo' : 'an AIFF now, not in rekordbox';
  if (c?.reason === 'renamed') return 'clean name now';
  if (c?.reason === 'placed_missing') {   // a better version put in for a missing file (report.placed_check_text's five cases)
    if (c.repointed) return c.aligned === false ? 'better version in place: check cues and grid' : 'better version in place: play it once';
    if (c.match === 'exact' || c.match === 'shifted') return 'better version in place, not in rekordbox';
    return c.aligned === false ? 'check cues and grid' : 'add as a new track, set the cues';
  }
  return 'check it in rekordbox';
}
/** As views.check_view. */
export function checkView(c: RekordboxCheck, batchSize = 1): RekordboxCheckView {
  return { reason: c.reason, since: c.since, match: c.match ?? null, offset_ms: c.offset_ms ?? null, moved: !!c.moved,
    aligned: !!c.aligned, relocate: c.relocate === true, reload_tag: c.reload_tag !== false, batch: c.batch ? { id: c.batch, size: batchSize } : null,
    rekordbox: c.rekordbox ?? null, text: checkText(c), old_path: c.reason === 'renamed' ? null : c.old_path ?? null,
    old_name: c.reason === 'renamed' ? c.oldName ?? null : null, undo_text: undoText(c.reason),
    person_steps: [] }; // the engine words them (words.person_steps) for the command line; the window ignores them
}
/** As report.NO_RELOCATE: rekordbox's Relocate offers only files of the same type. */
const NO_RELOCATE = "rekordbox can't relocate a track to a file of another type. Add the new file to rekordbox as a new track and set its cues there; your old track keeps playing the old file in Superseded/.";
/** As report.PLACED_*: the words of a placement for a missing file. */
const PLACED_CHECK = 'Its file was missing, so its better version took its place.';
/** As report.placed_check_text: pointed at the new file (lined up, or its timeline unknown), not pointed with the same
 *  edit (nothing beyond the first sentence), or another edit (a new file to rekordbox, or the missing file's own name). */
export function placedCheckText(check: RekordboxCheck): string {
  if (check.repointed) {
    return check.aligned === false
      ? `${PLACED_CHECK} Discjockey couldn't measure where rekordbox's timeline sat for the missing file: check that its cues and grid sit on the beat.`
      : `${PLACED_CHECK} rekordbox's track plays it with its cues and grid: play it once to check.`;
  }
  if (check.match === 'exact' || check.match === 'shifted') return PLACED_CHECK;
  return check.aligned === false
    ? `${PLACED_CHECK.slice(0, -1)} under the missing file's name, so rekordbox's track at that name plays it now (a different edit): check that its cues and grid sit on the beat.`
    : `${PLACED_CHECK.slice(0, -1)}, as a new file to rekordbox (a different edit: your old track's cues don't fit it).`;
}
/** As report.check_text: the same edit (exact or shifted) can be relocated in rekordbox and keeps its cues, exactly
 *  when the new file was rendered lined up (`aligned`). */
export function checkText(check: RekordboxCheck): string {
  if (check.reason === 'converted') {
    return check.rekordbox
      ? 'Your file is now an AIFF with a clean name and tags, and your rekordbox track plays it with its cues, playlists and history. The sound is the same.'
      : "Your file is now an AIFF with a clean name and tags. This file isn't in your rekordbox collection, so there was nothing to keep there.";
  }
  if (check.reason === 'renamed') {
    return check.rekordbox
      ? 'Your file has its clean name now, and your rekordbox track follows it with its cues, playlists and history.'
      : "Your file has its clean name now. This file isn't in your rekordbox collection, so there was nothing to keep there.";
  }
  if (check.reason === 'placed_missing') return placedCheckText(check);
  if (check.reason === 'repointed') {
    return check.rekordbox
      ? 'The better audio is in a new AIFF with a clean name, and your rekordbox track plays it with its cues, playlists and history. In rekordbox, analyse it again so the waveform shows the full sound (lock the beatgrid first if you set it by hand).'
      : "The better audio is in a new AIFF with a clean name. This file isn't in your rekordbox collection, so there was nothing to keep there.";
  }
  if (check.reason === 'swapped') {
    return check.moved
      ? 'The lossless audio is in your file, which moved up out of not_lossless/. In rekordbox: Auto Relocate finds it by its name with its cues, then Reload Tag and analyse it again.'
      : 'The lossless audio is in your file, so rekordbox keeps its cues. In rekordbox: Reload Tag, and analyse it again so the waveform shows the full sound.';
  }
  if (check.reason === 'wrong_song') {
    return 'This track now plays the right song. In rekordbox: analyse it again and delete the old cues (they belong to the wrong song).';
  }
  const relocate = check.relocate === true;
  if (check.aligned && (check.match === 'exact' || check.match === 'shifted')) {
    return relocate
      ? 'This is the same edit, lined up with your old file to the sample. In rekordbox: relocate your old track to the new file (right-click › Relocate); its cues fit exactly.'
      : `This is the same edit, lined up with your old file to the sample, so cues set at the same times land on the same beats. ${NO_RELOCATE}`;
  }
  if (check.match === 'exact') return relocate ? 'This is the same edit. In rekordbox: relocate the old entry to the new file, its cues fit.' : `This is the same edit. ${NO_RELOCATE}`;
  if (check.match === 'shifted') {
    const ms = Math.abs(Math.round(check.offset_ms ?? 0));
    return relocate ? `This is the same edit, ${ms} ms apart. In rekordbox: relocate the old entry to the new file, its cues fit to within ${ms} ms.`
      : `This is the same edit, ${ms} ms apart. ${NO_RELOCATE}`;
  }
  return 'This is a different edit. In rekordbox: analyse it again and set the cues again.';
}
/** As views.quality_counts: a file whose sound isn't checked yet is not counted. */
export function byQuality(ts: FakeTrack[]): ByQuality {
  const b = Object.fromEntries(QUALITIES.map((q) => [q, 0])) as ByQuality;
  for (const t of ts) if (!t.unchecked) b[qualityOf(t)]++;
  return b;
}
export function budget(s: FakeState): Budget {
  const allowance = s.qobuz.limit + s.qobuz.carry_over + s.qobuz.extra_today;
  return { used: s.qobuz.used_today, allowance, limit: s.qobuz.limit, carry_over: s.qobuz.carry_over,
    extra: s.qobuz.extra_today, remaining: Math.max(0, allowance - s.qobuz.used_today) };
}
export type FakeMatch = 'exact' | 'shifted' | 'different' | 'unknown';
const ALIGN: Record<FakeMatch, Alignment> = {
  exact: { drift_ms: 0, offset_ms: 0, offset_samples: 0, result: 'exact', text: 'matches exactly' },
  shifted: { drift_ms: 0.4, offset_ms: 12, offset_samples: 529, result: 'shifted', text: 'aligned by 12 ms' },
  different: { drift_ms: 412.5, offset_ms: 1830, offset_samples: 80703, result: 'different', text: "doesn't match" },
  unknown: { drift_ms: null, offset_ms: null, offset_samples: null, result: 'unknown', text: 'could not compare' },
};
/** As views.cue_text. */
export function cueText(kind: FakeMatch, swap: boolean, rekordbox = true, newAiff = false): string {
  if (!rekordbox && kind === 'different') return "doesn't match: set the cues again";
  if (!rekordbox && newAiff && (kind === 'exact' || kind === 'shifted')) {
    return 'same edit: cues set at the same times land on the same beats';
  }
  if ((kind === 'exact' || kind === 'shifted') && !swap) {
    return `${kind === 'exact' ? 'same edit' : 'same edit, 12 ms apart'}, but a new rekordbox entry: set its cues there`;
  }
  return { exact: 'matches exactly, cues stay', shifted: 'aligned by 12 ms, cues stay',
    different: "doesn't match: would be a new rekordbox entry", unknown: 'could not compare the two versions' }[kind];
}
/** What a new file of an upgrade or a Convert holds (the app's download format, clean tags). */
export const NEW_AIFF: FakeAudio = { codec: 'pcm_s16be', rate: 44100, bits: 16, kbps: null, ext: 'aiff', tagsClean: true };
/** A lossless track as the lossy download the engine parks an upgrade for (it checks no lossless file). */
export function toLossy(t: FakeTrack): void {
  if (qualityOf(t) === 'lossless') Object.assign(t, { status: 'not_lossless', source: 'youtube_music', cutoff_hz: 20000, codec: 'aac', kbps: 128 });
}
/** The song's file is an MP3 (a lossless one turns lossy first), so Same track makes it a new AIFF. */
export function asMp3(t: FakeTrack, kbps = 320): void {
  toLossy(t);
  Object.assign(t, { codec: 'mp3', kbps, file: pathOf(t)!.replace(/\.[^.]+$/, '.mp3') });
}
/** `upgrades.swap_possible`: an AIFF takes the new audio into its own file. */
export const swapPossible = (t: FakeTrack): boolean => /\.aiff?$/i.test(pathOf(t) ?? '');
/** The better version waiting for `t`, whose file is what `pathOf` says now: an AIFF takes it in place. */
export function makeUpgrade(t: FakeTrack, kind: FakeMatch, found: string): FakeUpgradeBlock {
  return {
    file: `Upgrades ready/${t.folder}/${t.artist} - ${t.title}.aiff`, source: 'qobuz', source_name: 'Qobuz',
    source_id: `q${Math.abs(hash(t.title)) % 900000}`, found, what: 'lossless version',
    quality_line: 'Qobuz FLAC · verified lossless',
    format_line: 'FLAC · lossless',
    alignment: ALIGN[kind], cue_text: cueText(kind, true),
    swap_safe: kind === 'exact' || kind === 'shifted', swap_possible: kind === 'exact' || kind === 'shifted',
    why_not: kind === 'exact' || kind === 'shifted' ? null : 'needs_choice', swap_how: swapPossible(t) ? 'in_place' : 'new_aiff',
    rekordbox: { state: 'ready', running: false }, auto_refused: null, auto_waits: false, audio_url: null,
  };
}
export function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h | 0;
}
const iso = (d: Date) => {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
};
export const isoLocal = iso;
export const dateOnly = (d: Date) => iso(d).slice(0, 10);
/** A time on the fake clock's own day that has already happened: `d` itself, or, when `d` is still to come at the
 *  clock's time of day (the fake's "tonight" before it is tonight), a few minutes before the clock, never before
 *  that day began. The later `d` is in the day, the nearer it lands to the clock, so the order of times is kept. */
export function notAfter(d: Date, now: Date): Date {
  if (d.getTime() <= now.getTime()) return d;
  const dayStart = new Date(now); dayStart.setHours(0, 0, 0, 0);
  return new Date(Math.max(dayStart.getTime(), now.getTime() - (24 - d.getHours()) * 60000));
}
const daysAgo = (now: Date, n: number, h = 21, m = 47) => {
  const d = new Date(now);
  d.setDate(d.getDate() - n);
  d.setHours(h, m, 0, 0);
  return n === 0 ? notAfter(d, now) : d;
};
export const runId = (d: Date) => iso(d).replace('T', '_').replace(/:/g, '');

// ---------- the sample library ----------
export const FOLDERS = ['Hard_Bounce', 'Powertrance', 'Bouncy', '03_06_2026', 'Tekke_Ecke'];
const ARTISTS = ['Kalte Nacht', 'Rave Kollektiv', 'DJ Fluxkompensator', 'Neon Riot', 'Hardline Theory',
  'Bassgewitter', 'Lena Strobe', 'Mira Volt', 'Tekk Tobi', 'Pulsar 9', 'Nachtfalter', 'Kai Kickdrum', 'Sora Blitz',
  'Vortex Unit', 'Jana Jump', 'Remo Rush', 'Bounce Brigade', 'Low Ceiling', 'Echo Gruppe', 'Frau Funk'];
const TITLES = ['Neonfieber', 'Strobe Light', 'Bis zum Morgen', 'Hands Up Again', 'Hyperdrive', 'Kick it Hard',
  'Gravity', 'Mitternacht', 'Rush Hour', 'Feuerwerk', 'Sunrise Tekk', 'Durch die Halle', 'Afterhour', 'Tunnelblick',
  'Laserpark', 'Sternenstaub', 'Overdrive', 'Zeitlupe', 'Schall und Rauch', 'Kopfkino', 'Wellenreiter', 'Polarlicht',
  'Herzschlag', 'Nebelmaschine', 'Lichtgeschwindigkeit', 'Druckwelle', 'Rueckenwind', 'Sonnenfinsternis',
  'Blitzlicht', 'Endlos', 'Funkenflug', 'Taktgefuehl', 'Treppenhaus', 'Unterwasser', 'Vollgas'];
// big library: same titles as other mixes (part of the real title, never a "(2)" file suffix)
const MIXES = ['', ' (Extended Mix)', ' (Radio Edit)', ' (Club Mix)', ' (Dub Mix)', ' (VIP Mix)', ' (Hard Mix)',
  ' (Festival Mix)', ' (Bounce Mix)'];

function base(id: string, artist: string, title: string, folder: string, duration_s: number, now: Date,
  ago: number): FakeTrack {
  return { track_id: id, artist, title, folder, duration_s, status: 'lossless', cutoff_hz: null, source: 'qobuz',
    codec: 'flac', in_playlists: true, hidden: false, added: iso(daysAgo(now, ago, 22, 15)),
    cover: Math.abs(hash(id)) % 5, isrc: `DE${String(Math.abs(hash(id)) % 1e10).padStart(10, '0')}`,
    playlists: [folder], upgrade: null, rekordbox_check: null, other: null, next_try_days: null,
    rejected_sources: [] };
}
function lossy(t: FakeTrack, source: Source, cutoff: number, codec: string): FakeTrack {
  const kbps = source === 'soundcloud' ? 160 : codec === 'opus' ? 135 : 128;
  return { ...t, status: 'not_lossless', source, cutoff_hz: cutoff, codec, kbps };
}
/** An artist's free download behind a download gate (fake mode). */
export function gate(t: FakeTrack, host = 'hypeddit.com'): FreeDownload {
  const slug = `${t.artist} ${t.title}`.toLowerCase().replace(/[^a-z0-9]+/g, '');
  const title = `${t.title} [FREE DL]`;
  return { url: `https://${host}/${slug}`, host, direct: false, title, uploader: t.artist,
    line_text: freeLine(title, t.artist), hint_text: freeHint(false) };
}

/** Six named tracks (contract examples + fixture tracks) and about 35 more. */
export function sampleTracks(now: Date, extra = 35): FakeTrack[] {
  const ts: FakeTrack[] = [];
  ts.push(base('t1', 'Vatoz Locoz', 'Gimme Gimme', 'Hard_Bounce', 156, now, 3));
  const naughty: FakeTrack = { ...lossy(base('t2', 'Armin Hermann', 'Get Naughty', 'Hard_Bounce', 268, now, 3),
    'youtube', 16000, 'opus'), playlists: ['Hard_Bounce', 'Powertrance'] };
  naughty.upgrade = makeUpgrade(naughty, 'exact', dateOnly(daysAgo(now, 0)));
  ts.push(naughty);
  ts.push({ ...base('t3', 'Some Artist', 'Gone Track', 'Hard_Bounce', 180, now, 3), status: 'missing', source: null,
    codec: null, next_try_days: 5 });
  ts.push({ ...base('t6', 'DJ TALLBOY', 'THE WEEKEND', 'Hard_Bounce', 192, now, 9) });
  // the one track of the Qobuz playlist: its page is Qobuz's
  ts.push({ ...base(QOBUZ_TRACK_ID, 'Mira Volt', 'Qobuz Pick', 'Qobuz_Picks', 201, now, 2),
    link: { url: 'https://open.qobuz.com/track/112358', label: 'Open in Qobuz', service: 'qobuz' } });
  for (let i = 0; i < extra; i++) {
    const n = i + 7;
    const id = `t${n}`;
    const round = Math.floor(i / TITLES.length);
    const artist = ARTISTS[(i * 7 + Math.floor(round / MIXES.length)) % ARTISTS.length];
    const title = TITLES[i % TITLES.length] + MIXES[round % MIXES.length];
    const folder = FOLDERS[i % FOLDERS.length];
    let t = base(id, artist, title, folder, 150 + ((i * 37) % 200), now, (i * 3) % 40);
    if (i % 7 === 1) t = lossy(t, 'youtube_music', 20000, 'aac');
    else if (i % 7 === 3) t = lossy(t, i % 2 ? 'soundcloud' : 'youtube', i % 2 ? 17000 : 16000, i % 2 ? 'aac' : 'opus');
    if (t.source === 'soundcloud') t.free_downloads = [gate(t)];
    else if (i % 7 === 1 && i % 3 === 1) t.free_downloads = [gate(t, 'downloadgater.com')];
    else if (i % 11 === 5) t = { ...t, status: 'fake_lossless', cutoff_hz: 16000, source: 'qobuz', codec: 'flac' };
    else if (i % 9 === 4) t = { ...t, status: 'missing', source: null, codec: null, next_try_days: i % 3 ? 2 : 1 };
    if (i % 5 === 2) t.cover = null;
    ts.push(t);
  }
  if (extra >= 30) {
    // a second upgrade that doesn't match
    const g = ts.find((t) => qualityOf(t) === 'good_lossy')!;
    g.upgrade = makeUpgrade(g, 'different', dateOnly(daysAgo(now, 1)));
    // one hidden track
    ts.filter((t) => qualityOf(t) === 'weak')[1].hidden = true;
    // one "Other" item: a move that is blocked
    const o = ts.find((t) => t.folder === 'Bouncy' && qualityOf(t) === 'lossless')!;
    o.other = 'Not moved to Powertrance: a different file with this name is already there.';
    // one "Check in rekordbox" item
    const r = ts.find((t) => t.folder === 'Powertrance' && qualityOf(t) === 'lossless')!;
    r.rekordbox_check = { reason: 'wrong_song', since: dateOnly(daysAgo(now, 1)) };
    r.source = 'youtube_music';
    r.status = 'not_lossless'; r.cutoff_hz = 20000; r.codec = 'aac';
    // two tracks no longer in a playlist, still in their old folder (Old_Sets is no longer in playlists.txt)
    for (const t of ts.filter((x) => qualityOf(x) === 'lossless' && !x.other && !x.rekordbox_check).slice(-2)) {
      t.in_playlists = false; t.folder = 'Old_Sets'; t.playlists = [];
    }
  }
  // one track for each of the other two services, each with its own page (plan library stage 6, I7)
  ts.push({ ...base(SOUNDCLOUD_TRACK_ID, 'Example Artist', 'Example Title', 'Example_Label', 233, now, 2),
    source: 'soundcloud', how: 'upload',
    link: { url: 'https://soundcloud.com/example-label/example-title', label: 'Open in SoundCloud', service: 'soundcloud' } });
  ts.push({ ...base(SOUNDCLOUD_LIKED_ID, 'Example Artist', 'Liked Title', 'Example_DJ_likes', 189, now, 2),
    link: { url: 'https://w.soundcloud.com/player/?url=https%3A//api.soundcloud.com/tracks/900000102',
      label: 'Open in SoundCloud', service: 'soundcloud' } });
  // the playlist's own upload: the source's page is the song's own page, so the details show one link
  ts.push({ ...lossy(base(YOUTUBE_MUSIC_TRACK_ID, 'Example Artist', 'Example Song', 'Example_Channel', 207, now, 2),
    'youtube_music', 20000, 'aac'), how: 'upload',
    link: { url: 'https://music.youtube.com/watch?v=EXAMPLEid01', label: 'Open in YouTube Music', service: 'youtube_music' } });
  return ts;
}

export const PLAYLIST_IDS = ['0DiscjockeyExampleList', '3DiscjockeyExampleList', '5bQx1Bounce0yW2rZtQ9aP',
  '2Juni2026mX8kLq0Pw3vNe', '7TekkeEckeQe2xYb9LmPzR', '1HardTechnoNoAccessKv4'];
export const QOBUZ_PLAYLIST_LINK = 'https://open.qobuz.com/playlist/900000001';
export const QOBUZ_TRACK_ID = 'qobuz:112358';
export const SOUNDCLOUD_SET_LINK = 'https://soundcloud.com/example-label/sets/example-set';
export const SOUNDCLOUD_LIKES_LINK = 'https://soundcloud.com/example-dj/likes';
export const YOUTUBE_MUSIC_LINK = 'https://music.youtube.com/playlist?list=PLEXAMPLE0001';
export const SOUNDCLOUD_TRACK_ID = 'soundcloud:900000101';
export const SOUNDCLOUD_LIKED_ID = 'soundcloud:900000102';
export const YOUTUBE_MUSIC_TRACK_ID = 'youtube_music:EXAMPLEid01';
/** The words of each service for a playlist it won't show (InfoDict.hint; Python: sources.py). */
export const SPOTIFY_HINT = 'Follow ≠ own: make your own copy in Spotify.';
export const QOBUZ_HINT = 'Make it public in Qobuz, or use one of your own playlists.';
export const QOBUZ_UNREADABLE = "Qobuz doesn't show this playlist. It must be public or one of yours. Check the link.";
export const SOUNDCLOUD_HINT = 'Make it public in SoundCloud, or use its private share link.';
export const YOUTUBE_MUSIC_HINT = 'Set it to public or unlisted in YouTube Music.';
/** The engine's words (plan library stage 6, I8): W5, W18 and W2. */
export const SOUNDCLOUD_UNREADABLE = "SoundCloud doesn't show this playlist. It may be private or removed; for a "
  + 'private set, use its private share link.';
export const YOUTUBE_MIX_REFUSED = 'This is a YouTube mix, which changes every time it plays. Save its songs to a '
  + 'playlist and paste that link.';
export const LINK_REFUSED = "That isn't a playlist link Discjockey can read. Open the playlist in Spotify, Qobuz, "
  + 'SoundCloud or YouTube Music, choose Share, then Copy link, and paste it here.';
export const serviceOfLink = (link: string): PlaylistService =>
  /qobuz\.com/.test(link) ? 'qobuz' : /soundcloud\.com/.test(link) ? 'soundcloud'
    : /youtube\.com/.test(link) ? 'youtube_music' : 'spotify';
export const SERVICE_NAME = PLAYLIST_SERVICE_NAMES; // the one map (copy.ts)
export const hintOf = (service: PlaylistService) => ({ spotify: SPOTIFY_HINT, qobuz: QOBUZ_HINT,
  soundcloud: SOUNDCLOUD_HINT, youtube_music: YOUTUBE_MUSIC_HINT })[service];
/** A playlist's ref: a Spotify id stays bare, every other service's is `<service>:<id>`: Qobuz the number,
 *  SoundCloud the link's path (user and slug in lower case; a private set's secret token keeps its case, as the
 *  engine's `recognise` does), YouTube Music the `list=` id. */
export function playlistRef(link: string): string | null {
  const service = serviceOfLink(link);
  if (service === 'soundcloud') {
    const path = new URL(link).pathname.replace(/^\/|\/$/g, '').split('/');
    return `soundcloud:${path.map((part, i) => (i < 3 ? part.toLowerCase() : part)).join('/')}`;
  }
  if (service === 'youtube_music') {
    const list = new URL(link).searchParams.get('list');
    return list ? `youtube_music:${list}` : null;
  }
  const id = link.split('/').pop() || null;
  return id && service === 'qobuz' ? `qobuz:${id}` : id;
}
export function samplePlaylists(): FakePlaylist[] {
  const info = (name: string, n: number, yours = true, readable = true): PlaylistInfo => ({ name,
    owner_name: yours ? 'DJ One' : 'Hard Techno Radio', yours, collaborative: false, readable, image_url: null,
    track_count: n, hint: SPOTIFY_HINT });
  const link = (id: string) => `https://open.spotify.com/playlist/${id}`;
  return [
    { folder: 'Hard_Bounce', link: link(PLAYLIST_IDS[0]), enabled: true, info: info('Hard Bounce', 12) },
    { folder: 'Powertrance', link: link(PLAYLIST_IDS[1]), enabled: true, info: info('Powertrance', 9) },
    { folder: 'Bouncy', link: link(PLAYLIST_IDS[2]), enabled: true, info: info('Bouncy', 7) },
    { folder: '03_06_2026', link: link(PLAYLIST_IDS[3]), enabled: true, info: info('03.06.2026 set', 7) },
    { folder: 'Tekke_Ecke', link: link(PLAYLIST_IDS[4]), enabled: false, info: info('Tekke Ecke', 7) },
    { folder: 'Hard_Techno', link: link(PLAYLIST_IDS[5]), enabled: true,
      info: info('Hard Techno Radio', 0, false, false) },
    { folder: 'Qobuz_Picks', link: QOBUZ_PLAYLIST_LINK, enabled: true,
      info: { name: 'Qobuz Picks', owner_name: 'Example Curator', yours: false, collaborative: false, readable: true,
        image_url: null, track_count: 1, hint: QOBUZ_HINT } },
    { folder: 'Example_Label', link: SOUNDCLOUD_SET_LINK, enabled: true,
      info: { name: 'Example Set', owner_name: 'Example Label', yours: false, collaborative: false, readable: true,
        image_url: null, track_count: 1, hint: SOUNDCLOUD_HINT } },
    // a likes list: SoundCloud gives no count (W10 names it "{username}'s likes")
    { folder: 'Example_DJ_likes', link: SOUNDCLOUD_LIKES_LINK, enabled: true,
      info: { name: "Example DJ's likes", owner_name: '', yours: false, collaborative: false, readable: true,
        image_url: null, track_count: null, hint: SOUNDCLOUD_HINT } },
    { folder: 'Example_Channel', link: YOUTUBE_MUSIC_LINK, enabled: true,
      info: { name: 'Example Warm-up', owner_name: 'Example Channel', yours: false, collaborative: false, readable: true,
        image_url: null, track_count: 1, hint: YOUTUBE_MUSIC_HINT } },
  ];
}

export function newTracks(n = 10) {
  const out = [
    { track_id: 't4', artist: 'Pegassi', title: 'AEIOU', folder: 'Hard_Bounce', duration_s: 201 },
    { track_id: 't5', artist: 'torbentorben', title: 'non stop', folder: 'Powertrance', duration_s: 174 },
  ];
  for (let i = 0; i < n; i++) {
    out.push({ track_id: `n${i + 1}`, artist: ARTISTS[(i * 3 + 5) % ARTISTS.length],
      title: `${TITLES[(i * 5 + 3) % TITLES.length]} (Extended Mix)`, folder: FOLDERS[i % 4], duration_s: 210 + i * 9 });
  }
  return out;
}

/** `act:<kind>:<track>:<n>` (`run.action_ids`): n the place of the action's folder in the plan's folder list, a folder that is
 *  none of them numbered after them. A row's own id has no list to go by (place 1); `numberPlan` numbers an assembled
 *  preview's rows by its folders. */
export const actionId = (a: Pick<PreviewAction, 'kind' | 'track_id' | 'folder'>, folders: string[] = []): string => {
  const at = folders.indexOf(a.folder);
  return `act:${a.kind}:${a.track_id}:${at < 0 ? folders.length + 1 : at + 1}`;
};

export function previewAction(kind: string, reason: string | null, t: { track_id: string; artist: string;
  title: string; folder: string }, to_not_lossless = false, src: string | null = null,
  cover: number | null = null): PreviewAction {
  const to_dir = `Library/${t.folder}${to_not_lossless ? '/not_lossless' : ''}`;
  return { id: actionId({ kind, track_id: t.track_id, folder: t.folder }), kind, reason, track_id: t.track_id, artist: t.artist, title: t.title,
    folder: t.folder, to_dir, to_not_lossless, src, cover_url: coverUri(cover), in: [] };
}

// ---------- runs ----------
export function result(section: string, t: { folder: string; artist: string; title: string; track_id: string | null },
  note: string, more: Partial<Result> = {}): Result {
  return { section, folder: t.folder, artist: t.artist, title: t.title, track_id: t.track_id, note, status: null,
    source: null, cutoff_hz: null, path: null, error_kind: null, ...more };
}
const NEW_FILE_SECTIONS = ['new_lossless', 'new_not_lossless', 'fake', 'swapped', 'added_new', 'bought', 'replaced',
  'moved', 'redownloaded'];
const PROBLEM_SECTIONS = ['missing', 'errors', 'conflicts', 'ambiguous'];
/** report.SECTIONS (the titles the window reads) and report.PART_LABELS: fake/auto.test.ts pins them against report.py */
export const SECTION_LABELS: Record<string, string> = {
  upgraded: 'Upgraded (your cues stayed)', upgrade_waits: 'Upgrades still waiting',
  placed_missing: 'Better versions put in (their files were missing)',
};
export const PART_LABELS: RunDetail['part_labels'] = { upgraded: 'Upgraded', waiting: 'Still waiting', refused: "Couldn't go in" };
export function runDetail(id: string, started: Date, duration_s: number, exit_code: number, results: Result[],
  stopped_after: number | null, upgrades_ready: number, auto_upgrade: RunDetail['auto_upgrade'] = null): RunDetail {
  const sections: Record<string, Result[]> = {};
  for (const r of results) (sections[r.section] ??= []).push(r);
  const newFiles = results.filter((r) => NEW_FILE_SECTIONS.includes(r.section) && r.path).map((r) => r.path!);
  const count = (...ss: string[]) => results.filter((r) => ss.includes(r.section)).length;
  return {
    run_id: id, id: `report:${id}`, kind: 'sync', started: iso(started), finished: iso(new Date(started.getTime() + duration_s * 1000)), duration_s,
    exit_code, counts: { lossless: count('new_lossless', 'swapped', 'redownloaded', 'upgraded', 'placed_missing'),
      lossy: count('new_not_lossless', 'fake'), problems: count(...PROBLEM_SECTIONS), moved: count('moved') },
    stopped_after, sections, needs_you: results.filter((r) => PROBLEM_SECTIONS.includes(r.section) && r.track_id),
    for_rekordbox: { new_files: newFiles.length, folders: [...new Set(newFiles.map((p) => p.slice(0, p.lastIndexOf('/'))))].sort() },
    upgrades_ready, report_md: `reports/${id}.md`, queued: count('queued'), folder_order: [], auto_upgrade,
    section_labels: SECTION_LABELS, part_labels: PART_LABELS,
  };
}
export function sampleRuns(now: Date, tracks: FakeTrack[], n = 3): FakeRun[] {
  const t = (id: string) => tracks.find((x) => x.track_id === id)!;
  const runs: FakeRun[] = [];
  const s0 = daysAgo(now, 0, 21, 47);
  runs.push(runDetail(runId(s0), s0, 1440, 1, [
    result('moved', t('t6'), 'from Library/Bouncy/DJ TALLBOY - THE WEEKEND.aiff',
      { status: 'lossless', source: 'qobuz', path: 'Library/Hard_Bounce/DJ TALLBOY - THE WEEKEND.aiff' }),
    result('new_lossless', t('t1'), 'Qobuz FLAC · verified lossless',
      { status: 'lossless', source: 'qobuz', path: 'Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff' }),
    result('missing', t('t3'), 'not found on Qobuz, YouTube Music, SoundCloud or YouTube · [Beatport](https://www.beatport.com/search?q=Some+Artist+Gone+Track) · [Bandcamp](https://bandcamp.com/search?q=Some+Artist+Gone+Track)',
      { error_kind: 'not_found' }),
    result('new_not_lossless', { folder: 'Powertrance', artist: 'torbentorben', title: 'non stop', track_id: 't5' },
      'YT Music AAC · cutoff 20.0 kHz', { status: 'not_lossless', source: 'youtube_music', cutoff_hz: 20000,
        path: 'Library/Powertrance/not_lossless/torbentorben - non stop.aiff' }),
    result('errors', { folder: 'Hard_Bounce', artist: 'Pegassi', title: 'AEIOU', track_id: 't4' },
      'no internet connection, tried again at the next sync', { error_kind: 'network' }),
    result('upgrade_ready', t('t2'), 'Qobuz FLAC · matches exactly, cues stay',
      { status: 'not_lossless', source: 'qobuz', found_status: 'lossless', path: 'Upgrades ready/Hard_Bounce/Armin Hermann - Get Naughty.aiff' }),
  ], null, 2));
  const s1 = daysAgo(now, 1, 22, 5);
  const many = tracks.filter((x) => qualityOf(x) === 'lossless').slice(0, 12);
  const r1: Result[] = [];
  for (let i = 0; i < 61; i++) {
    const x = many[i % many.length];
    r1.push(result('new_lossless', x, 'Qobuz FLAC · verified lossless', { status: 'lossless', source: 'qobuz',
      path: `Library/${x.folder}/${x.artist} - ${x.title}.aiff` }));
  }
  runs.push(runDetail(runId(s1), s1, 3720, 130, r1, 61, 2));
  for (let k = 2; k < n; k++) {
    const sk = daysAgo(now, k + 1, 20, 10 + (k % 40));
    const x = tracks[k % tracks.length];
    runs.push(runDetail(runId(sk), sk, 600 + k * 30, 0, [result('new_lossless', x, 'Qobuz FLAC · verified lossless',
      { status: 'lossless', source: 'qobuz', path: `Library/${x.folder}/${x.artist} - ${x.title}.aiff` })], null, 1));
  }
  return runs;
}

// ---------- candidates (Wrong song?) ----------
/** candidates.SOURCE_RANK, best first */
const SOURCE_RANK: Candidate['source'][] = ['qobuz', 'youtube_music', 'soundcloud', 'youtube'];
/** As candidates.search sorts what it found: the version in the library first, then by match, then by source. */
export const rankCandidates = <T extends Pick<Candidate, 'current' | 'score' | 'source'>>(found: T[]): T[] =>
  [...found].sort((a, b) => Number(b.current) - Number(a.current) || (b.score ?? 0) - (a.score ?? 0)
    || SOURCE_RANK.indexOf(a.source) - SOURCE_RANK.indexOf(b.source));

export function sampleCandidates(t: FakeTrack): Candidate[] {
  const c = (source: Source, id: string, title: string, duration_s: number | null, more: Partial<Candidate>): Candidate => {
    const row = {
      source, id, title, artist: t.artist, duration_s, url: source === 'qobuz' ? null : `https://example.org/${source}/${id}`,
      isrc: null, album: null, label: null, image_url: null, key: `${source}:${id}`, cand_id: `cand:${source}:${id}`, source_name: SOURCE_NAMES[source],
      length_diff_s: duration_s && t.duration_s ? Math.round((duration_s - t.duration_s) * 10) / 10 : null,
      can_preview: source !== 'qobuz', score: null, matches: true, length_ok: true, current: false, rejected: false,
      ...more,
    };
    return { ...row, ...candidateWords(row) };
  };
  return rankCandidates([
    c(t.source ?? 'youtube', 'cur1', t.title, t.duration_s + 41, { current: true, score: 62, length_ok: false,
      matches: false }),
    c('youtube_music', 'ytm2', t.title, t.duration_s + 1, { score: 96, album: 'Hard Bounce Vol. 3' }),
    c('soundcloud', 'sc3', `${t.title} (Edit)`, t.duration_s - 18, { score: 71, length_ok: false, matches: false }),
    c('qobuz', '448812', t.title, t.duration_s, { score: 88, isrc: t.isrc, album: 'Hard Dance Essentials',
      label: 'Kontor' }),
    c('youtube', 'yt5', `${t.title} (Live)`, t.duration_s + 95, { score: 40, length_ok: false, matches: false,
      rejected: true }),
    // DRM-protected upload: its preview answers "protected" and the dialog takes it off the list
    c('soundcloud', 'drm6', `${t.title} (Original Mix)`, t.duration_s, { score: 90 }),
  ]);
}

// ---------- the state per scenario ----------
export const FAKE_MUSIC = '/Users/you/Music/Discjockey';
/** the fake Mac's home folder, for `~` */
export const FAKE_HOME = '/Users/you';
/** What the fake keeps of `setup_status`: the facts. `rows`, `attention`, Liked music's words, the music folder's `ready` and
 *  `path_text`, the steps and Spotify's state and line are the engine's to say (`setup_status` builds them with settingsWords,
 *  importWords and setupWords); so are `next_step` and `complete`, from the steps (`setupProgress`). */
export type FakeSetup = Omit<SetupStatus, 'rows' | 'attention' | 'youtube_music' | 'music' | 'steps' | 'spotify_tone' | 'spotify_can_skip' | 'spotify_parts' | 'spotify' | 'reports_text'
  | 'next_step' | 'complete'>
  & { youtube_music: Pick<SetupStatus['youtube_music'], 'liked_music' | 'can_turn_on' | 'listed'>; music: MusicFacts };
export function setupComplete(): FakeSetup {
  return { music: { state: 'ok', path: FAKE_MUSIC, suggested: FAKE_MUSIC }, tools: { ffmpeg: true, ffprobe: true, deno: true }, spotify_app: true, spotify_login: true, qobuz: true,
    playlists: true, version: '1.0.0', qobuz_skipped: false,
    spotify_skipped: false, existing: false, import_folders: 0, import_skipped: false,
    qobuz_last_check: null, spotify_user: null, accounts: { youtube: null, soundcloud: null },
    youtube_music: { liked_music: false, can_turn_on: false, listed: false }, auto_upgrade: true };
}
/** The read status's services: the playlist services the fake's playlists.txt uses, in line order. */
export const readServices = (qobuzConnected = true): ReadStatus['services'] => [
  { service: 'spotify', name: 'Spotify', connected: true }, { service: 'qobuz', name: 'Qobuz', connected: qobuzConnected }];
/** The read status without the words worked out from it */
type StoredRead = Omit<ReadStatus, 'said' | 'login_block' | 'blocked' | 'blocked_text'>;
/** The read status as the bridge answers it: `services` worked out now, like `api._logins` — the services the
 *  switched-on lines use, in line order, Spotify connected when its login is there, Qobuz unless the scenario took
 *  its login away. So a Spotify left out in Setup is no problem while no line uses it (plan stage 3, D1). Then the
 *  words from those facts (`views.read_words`). */
export function readStatus(s: FakeState): ReadStatus {
  const used = [...new Set(s.playlists.filter((p) => p.enabled).map((p) => serviceOfLink(p.link)))];
  // SoundCloud and YouTube Music are read without a login: always connected (not_needed)
  const connected = (x: PlaylistService) => (x === 'spotify' ? s.setup.spotify_login
    : x === 'qobuz' ? !s.qobuzNotConnected : true);
  const services = used.map((x) => ({ service: x, name: SERVICE_NAME[x], connected: connected(x) }));
  const r = s.read_status;
  return { ...r, services, ...readWords(r.problem, r.problem_service, r.message, services, !s.setup.playlists) };
}
export function readOk(minutes = 2, now = new Date()): StoredRead {
  return { read_at: iso(new Date(now.getTime() - minutes * 60000)), minutes_ago: minutes, problem: null,
    problem_service: null, services: readServices(), message: '', lines_changed: false, reading: false, offline: false, auto_read: true };  // as after the hub's read when it opens
}

export function makeState(scenario: string, now = new Date()): FakeState {
  const big = scenario === 'big';
  const tracks = sampleTracks(now, big ? 1494 : 35);
  if (big) {
    // keep about 300 to-do items: lift most lossy tracks to lossless
    let todo = 0;
    for (const t of tracks) {
      if (todoGroup(t)) todo++;
      if (todo > 300 && todoGroup(t) && !t.upgrade) { t.status = 'lossless'; t.cutoff_hz = null; t.source = 'qobuz'; t.other = null; }
    }
  }
  const playlists = samplePlaylists();
  if (big) {
    for (let i = 0; i < 8; i++) {
      playlists.push({ folder: `Set_${String(i + 1).padStart(2, '0')}`, link: `https://open.spotify.com/playlist/Set${i}xxxxxxxxxxxxxxxxx`,
        enabled: true, info: { name: `Set ${i + 1}`, owner_name: 'DJ One', yours: true, collaborative: false,
          readable: true, image_url: null, track_count: null, hint: SPOTIFY_HINT } });
      // each set holds 30 + i songs the main playlists already hold (their files stay where they are: the sets come
      // last in playlists.txt), so the set has a read record and every page counts the same songs
      const pool = tracks.filter((t) => t.in_playlists && !t.hidden && FOLDERS.includes(t.folder));
      pool.slice(i * 40, i * 40 + 30 + i).forEach((t) => t.playlists.push(`Set_${String(i + 1).padStart(2, '0')}`));
    }
  }
  // the service's own song count of a playlist that was read is the number of songs the read holds (one source of
  // truth with the Playlists page and the Library sidebar); a count the service doesn't give (null) stays null
  const newTracksList = newTracks(big ? 60 : 10);
  for (const p of playlists) {
    if (!p.info || !p.info.readable || (p.info.track_count === null && !p.folder.startsWith('Set_'))) continue;
    const held = new Set([...tracks.filter((t) => t.playlists.includes(p.folder)).map((t) => t.track_id),
      ...newTracksList.filter((n) => n.folder === p.folder).map((n) => n.track_id)]);
    if (held.size) p.info = { ...p.info, track_count: held.size };
  }
  const days = Array.from({ length: 14 }, (_, i) => (i === 13 ? 37 : [12, 0, 44, 60, 31, 0, 0, 58, 75, 20, 9, 0, 66][i]));
  const s: FakeState = {
    scenario, folders: {}, pick: '/Users/you/Music/DJ Sets', now, tracks, newTracks: newTracksList,
    extraFolders: [{ folder: 'Old_Sets', listed: false }],
    playlists, version: 1, runs: sampleRuns(now, tracks, big ? 30 : 3),
    qobuz: { limit: 60, extra_today: 0, carry_over: 20, used_today: 37, days,
      signals: [{ time: iso(daysAgo(now, 3, 22, 12)), kind: 'search_failed', message: 'Qobuz search did not answer twice' },
        { time: iso(daysAgo(now, 6, 21, 58)), kind: 'duration_mismatch', message: 'Length 3:12 vs Spotify 4:28' }],
      last_download: iso(daysAgo(now, 0, 21, 47)) },
    setup: setupComplete(), downloadTools: builtInTools(), read_status: readOk(2, now), console_running: false, console_kind: null, console_line: null, console_unnamed: false, offline: false, previewRead: true,
    appUpdate: { state: 'up_to_date', current: '1.0.0', latest: null, url: null },
    errors: scenario === 'errors', errorTurn: 0, syncStarts: 0, never: [], tidy: emptyTidy(), imp: emptyImport(),
    favourites: [], crateShown: {}, unread: [], emptyRead: [], briefBusy: false, scope: { off: [], weekly_off: [] },
    accounts: { youtube: null, soundcloud: null }, qobuzSkipped: false,  // the user's own setup: Qobuz only
  };
  if (scenario === 'first_run' || scenario === 'no_music' || scenario.startsWith('setup_existing')) {
    s.tracks = []; s.newTracks = []; s.playlists = []; s.runs = []; s.extraFolders = []; s.previewRead = false;
    s.qobuz = { ...s.qobuz, used_today: 0, carry_over: 0, days: Array(14).fill(0), signals: [], last_download: null };
    s.setup = { ...setupComplete(), spotify_login: false, qobuz: false, playlists: false };
    s.read_status = { read_at: null, minutes_ago: null, problem: 'not_set_up', problem_service: null,
      services: [], message: 'Spotify is not set up yet.',
      lines_changed: false, reading: false, offline: false, auto_read: false };
  }
  if (scenario === 'no_music') {
    s.setup = { ...s.setup, music: { state: 'not_chosen', path: null, suggested: FAKE_MUSIC } };
  }
  if (scenario === 'music_missing') {
    s.setup = { ...s.setup, music: { state: 'missing', path: '/Volumes/DJ SSD/Discjockey', suggested: FAKE_MUSIC },
      playlists: false };  // no library to read playlists.txt from
  }
  if (scenario === 'offline') {
    s.offline = true;
    s.read_status = { ...readOk(184, now), problem: 'offline', offline: true,
      message: 'Spotify did not answer. Check your internet connection.' };
    s.appUpdate = { state: 'unknown', current: '1.0.0', latest: null, url: null };  // no answer: the page shows nothing
  }
  if (scenario === 'qobuz_unreadable') s.qobuzUnreadable = true;
  if (scenario === 'soundcloud_unreadable') s.soundcloudUnreadable = true;
  if (scenario === 'youtube_mix_refused') s.youtubeMixRefused = true;
  if (scenario === 'qobuz_not_connected') {
    // playlists.txt has a Qobuz line, but Qobuz has no login: the read is blocked and says which service
    s.qobuzNotConnected = true;
    s.read_status = { ...readOk(2, now), problem: 'not_set_up', problem_service: 'qobuz',
      services: readServices(false), message: notConnected('qobuz') };
  }
  if (scenario === 'console') s.console_running = true;
  if (scenario === 'upgrade-multi' || scenario === 'upgrade-rekordbox-open') {
    // Upgrade all has something to do: two more tracks of the same edit wait, one of them in an MP3
    const more = s.tracks.filter((t) => t.in_playlists && !t.upgrade && !t.hidden && !t.rekordbox_check
      && qualityOf(t) !== 'missing').slice(0, 2);
    more.forEach((t, i) => {
      toLossy(t);   // only a lossy file has a better version
      if (i) asMp3(t);
      t.upgrade = makeUpgrade(t, 'exact', dateOnly(daysAgo(now, 2)));
    });
    if (scenario === 'upgrade-rekordbox-open') s.rekordbox_running = true;
  }
  if (scenario === 'update_available') {
    s.appUpdate = { state: 'available', current: '1.0.0', latest: '1.1.0',
      url: 'https://github.com/TheZwiss/discjockey/releases/tag/v1.1.0' };
  }
  return s;
}

/** Folders as the sidebar and library see them: playlists.txt order, then folders with files only. */
export function folderList(s: FakeState): { folder: string; listed: boolean }[] {
  const out = s.playlists.map((p) => ({ folder: p.folder, listed: true }));
  for (const f of s.extraFolders) if (!out.some((o) => o.folder === f.folder)) out.push(f);
  return out;
}

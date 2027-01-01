// Fake mode: watched folders, the import and its To-do questions (plan library stage 4, I11/I12). The words are the
// engine's (folders.py, importer.py, jobs.py, views.py), verbatim; the import advances `ImportProgress` on a timer
// and honours Stop. Paths: a folder named "Missing" is not there, one named "Locked" can't be read.
import type {
  CompareLine, DuplicateItem, Fail, FileSide, ImportFolderCheck, ImportFolderProblem, ImportPhase, ImportResult, JobStart,
  QuestionItem, QuestionPair, QuestionWhy, RemovalPreview, Result, TrackRow, WatchedFolders,
} from '../types';
import { duration } from '../../format';
import { FAKE_HOME, FAKE_MUSIC, NOT_CHECKED, pathOf, recordRev, type FakeDuplicate, type FakeFolder, type FakeQuestion, type FakeState, type FakeTrack } from './data';
import { ownSongs } from './own';
import type { FakeContext, Finish } from './bridge';
import { toneUrl } from './audio';
import { fileNames, keepAllWords, keepFileText, noWinnerHintText } from './duplicateWords';
import { CHANGED, failed as fail } from './problemWords';
import { cratesIn, listedCounts, placeWords } from './library';
import { withRow } from './todoRows';
import { doneLine, folderTexts, type FolderFacts, phaseLine, phaseShare, removeWords, stoppedLine } from './importWords';

// ---------- the engine's words ----------
export const IMPORTING_BUSY = 'Discjockey is importing your music. Stop the import in Settings → Watched folders to do '
  + 'this now; it carries on later where it stopped.';
export const NO_FOLDER = "That folder isn't one of the watched folders.";
export const NOT_ANSWERABLE = 'Each answer needs the song or group it is about.';
const NOT_A_PLAYLIST_SONG = "That song isn't in your playlists any more, so there is nothing to answer.";
const NOT_ABSOLUTE = 'Choose the folder with Choose…, or type its full path (starting with / or ~).';
const PROBLEM_WORDS = (other: string): Record<ImportFolderProblem, string> => ({
  not_absolute: NOT_ABSOLUTE,
  not_a_folder: 'That is a file, not a folder.',
  system_folder: 'That folder belongs to macOS or holds your whole home folder. Choose a folder just for your music, '
    + 'such as Music/Discjockey.',
  inside_app: 'That folder is inside Discjockey itself, which is replaced on every update. Choose a folder outside it.',
  is_support_dir: 'Discjockey keeps its own settings in that folder. Choose another one for your music.',
  not_writable: "Discjockey can't write in that folder. Choose one of your own folders.",
  music: 'This is inside your music folder, which Discjockey watches already.',
  holds_music: 'This folder holds your music folder. Choose a folder inside it instead.',
  watched: `This is inside ${other}, which Discjockey watches already.`,
  already: 'Discjockey watches this folder already.',
  not_found: "That folder isn't there. If it is on a drive, connect the drive first.",
  not_readable: "macOS doesn't let Discjockey read that folder.",
});
const MERGE_HINT = (name: string) => `${name} is inside it and becomes part of it.`;
const NO_ACCESS = "macOS doesn't let Discjockey read it";
const NO_SOUND = "Discjockey can't find sound it can read in it";
const EMPTY = 'The file is empty';
const QUESTION_WORDS = (why: QuestionWhy, delta: number | null): string => {
  if (why === 'artist') return 'Same title, different artist';
  if (why === 'no_artist') return 'Same title, no artist in your file';
  if (why === 'no_length' || delta === null) return "Same artist and title, the length couldn't be read";
  return `Same artist and title, ${Math.abs(delta)} s ${delta > 0 ? 'longer' : 'shorter'}`;
};
const DUPLICATE_WORDS = (why: 'same_audio' | 'same_song', n: number) =>
  (why === 'same_audio' ? `The same audio in ${n} files` : `${n} files of the same song`);

const name = (path: string) => path.split('/').filter(Boolean).at(-1) ?? path;
const importFolders = (s: FakeState) => s.imp.folders.filter((f) => f.kind === 'import');

// ---------- the check (W5) ----------
export function checkImportFolder(s: FakeState, path: string): ImportFolderCheck {
  const base = (p: string, over: Partial<ImportFolderCheck>): ImportFolderCheck => ({
    path: p, exists: true, usable: false, problem: null, kind: null, message: null, merges: [], merge_hints: [], ...over });
  const refuse = (p: string, problem: ImportFolderProblem, other = '', exists = true) =>
    base(p, { exists, problem, message: PROBLEM_WORDS(other)[problem] });
  if (typeof path !== 'string' || !(path.startsWith('/') || path.startsWith('~'))) return refuse(String(path), 'not_absolute', '', false);
  const full = (path === '~' || path.startsWith('~/') ? FAKE_HOME + path.slice(1) : path).replace(/\/+$/, '') || '/';
  if (name(full) === 'Missing') return refuse(full, 'not_found', '', false);
  if (name(full) === 'Locked') return refuse(full, 'not_readable');
  if (full === FAKE_MUSIC || full.startsWith(FAKE_MUSIC + '/')) return refuse(full, 'music');
  if (FAKE_MUSIC.startsWith(full + '/')) return refuse(full, 'holds_music');
  const watched = importFolders(s);
  const same = watched.find((f) => f.path === full);
  if (same) return refuse(full, 'already');
  const outer = watched.find((f) => full.startsWith(f.path + '/'));
  if (outer) return refuse(full, 'watched', name(outer.path));
  const inner = watched.filter((f) => f.path.startsWith(full + '/'));
  return base(full, { usable: true, kind: 'import', merges: inner.map((f) => f.path),
    merge_hints: inner.map((f) => MERGE_HINT(name(f.path))) });
}

// ---------- the list (W2, W3) ----------
export function watchedFolders(s: FakeState): WatchedFolders {
  const phase = s.imp.phase;
  const crates = cratesIn(s);
  const listed = listedCounts(s);
  const rows: FolderFacts[] = s.imp.folders.map((f) => ({
    id: f.id, path: f.path, name: f.kind === 'library' ? 'Library' : name(f.path), kind: f.kind,
    state: f.kind === 'library' ? (phase === 'scan' ? 'scanning' : 'online')
      : f.offline ? 'offline' : f.missing ? 'missing' : phase === 'scan' ? 'scanning' : phase !== null && f.waiting > 0 ? 'importing' : 'online',
    files: listed.get(f.id) ?? 0, waiting: f.waiting,
    unreadable: s.imp.unreadable.filter((u) => u.folder_id === f.id).length,
    crates: crates[f.path]?.crates ?? [], too_many: crates[f.path]?.too_many ?? false,
  }));
  return folderTexts({ folders: rows, unreadable: s.imp.unreadable.map((u) => ({ ...u })),
    waiting: importFolders(s).filter((f) => !f.offline && !f.missing).reduce((n, f) => n + f.waiting, 0), stopped: s.imp.stopped }, FAKE_HOME);
}
export function folderOf(s: FakeState, id: unknown): FakeFolder | undefined {
  return typeof id === 'number' && Number.isInteger(id) ? importFolders(s).find((f) => f.id === id) : undefined;
}
export function removalPreview(s: FakeState, id: unknown): RemovalPreview | Fail {
  const f = folderOf(s, id);
  if (!f) return fail('refused', NO_FOLDER);
  const preview = { name: name(f.path), files: f.imported, redownload: f.redownload };
  const row = watchedFolders(s).folders.find((r) => r.id === f.id);  // another folder with its name: its path leads the question
  return { ...preview, confirm: removeWords(preview, row && row.label_text !== row.name ? row.path_text : null) };
}
export function removeFolder(s: FakeState, f: FakeFolder): { name: string; files: number; redownload: number } {
  s.imp.folders = s.imp.folders.filter((x) => x !== f);
  s.imp.unreadable = s.imp.unreadable.filter((u) => u.folder_id !== f.id);
  return { name: name(f.path), files: f.imported, redownload: f.redownload };
}

// ---------- the To-do groups (W8) ----------
const row = (id: string, artist: string, title: string, folder: string, duration_s: number | null, side: FileSide | null,
  inPlaylists: boolean): TrackRow => ({
  track_id: id, artist, title, folder, duration_s, status: side?.quality === 'lossless' ? 'lossless' : side ? 'not_lossless' : 'missing',
  quality: side?.quality ?? 'missing', quality_label: side?.quality_label ?? 'NOT FOUND',
  sound_checked: side?.sound_checked ?? true, cutoff_hz: null, source: null,
  source_name: null, in_playlists: inPlaylists, own: false, hidden: false, upgrade_ready: false, path: side?.path ?? null, added: null,
  cover_url: null, rev: null });  // a question's or a duplicate group's row: its rev is the song's, set below
/** Stands for a value that isn't there (`words.NO_VALUE`). */
const NO_VALUE = '—';
/** The folder a file is in ("/Volumes/Example Drive/Music/Old", "Library/Hard_Bounce"). */
const fileFolder = (path: string): string => path.replace(/\/+$/, '').split('/').slice(0, -1).join('/') || '/';
/** `fileFolder` as the watched folders read in Settings (`views.place`). */
const filePlace = (path: string): string => placeWords(fileFolder(path));

/** `views.question_lines`: the playlist song beside the user's file, the line of the why marked. */
export function compareLines(p: Pick<QuestionPair, 'why' | 'track' | 'file'>): CompareLine[] {
  const about = p.why === 'artist' || p.why === 'no_artist' ? 'artist' : 'length';
  const length = (s: number | null) => (s === null ? null : duration(s));
  const lines: [CompareLine['key'], string | null, string | null, string | null][] = [
    ['title', p.track.title, p.file.title || p.file.name, null],
    ['artist', p.track.artist, p.file.artist, null],
    ['length', length(p.track.duration_s), length(p.file.duration_s), null],
    ['where', p.track.folder, filePlace(p.file.path), p.file.path]];
  return lines.map(([key, song, file, tip_text]) => ({ key, song_text: song || NO_VALUE, file_text: file || NO_VALUE,
    differs: key === about, tip_text }));
}

export function questionItems(s: FakeState): QuestionItem[] {
  return s.imp.questions.map((q): QuestionItem => withRow({
    ...row(q.song_key, q.track.artist, q.track.title, q.track.folder, q.track.duration_s, null, true),
    rev: recordRev('missing', null, null),
    group: 'same_song', detail: QUESTION_WORDS(q.why, q.delta_s), free: false, file_state: q.file.online ? 'here' : 'offline',
    pair: { id: `same:${q.song_key}~${q.own_key}`, song_key: q.song_key, own_key: q.own_key, why: q.why, delta_s: q.delta_s, track: { ...q.track },
      file: { ...q.file }, lines: compareLines(q) } }));
}
/** `views._duplicate_item`: the playlist song's file names the group, and the row reads with that song's folder, status
 *  and cutoff (a group of the user's own files has none of them). The engine's row says nothing of `own`. */
export function duplicateItems(s: FakeState): DuplicateItem[] {
  return s.imp.duplicates.map((g): DuplicateItem => {
    const first = g.files.find((f) => f.in_playlist) ?? g.files[0];
    const song = s.tracks.find((t) => t.track_id === first.song_key);
    const { own: _own, ...files } = row(g.group_id, first.artist, first.title, song?.folder ?? '', first.duration_s, first,
      first.in_playlist);
    return withRow({ ...files, status: song?.status ?? 'lossless', cutoff_hz: song?.cutoff_hz ?? null,
      group: 'duplicate', detail: DUPLICATE_WORDS(g.why, g.files.length), free: false, file_state: 'here',
      pair: duplicatePair(g) });
  });
}

/** `views._duplicate_item`'s `pair`. */
function duplicatePair(g: FakeDuplicate): DuplicateItem['pair'] {
  const pick = recommend(g.files);
  return { group_id: g.group_id, why: g.why, ...pick, ...keepAllWords(g.files.length),
    hint_text: pick.recommended === null ? noWinnerHintText(g.files) : null,
    files: g.files.map((f) => ({ ...f, recommended: f.file_id === pick.recommended, keep_text: keepFileText(f, g.files) })) };
}

/** As views.recommend: the better sound (lossless, then the higher cutoff), then AIFF; else no pick, and none while a
 *  file's sound isn't checked. The cutoff is read from the label, and a label without a number is the full band, above
 *  every number. */
export function recommend(files: FileSide[]): { recommended: number | null; recommended_why: string | null } {
  const khz = (f: FileSide) => Number(/([\d.]+) kHz/.exec(f.quality_label)?.[1] ?? Infinity);
  const higher = (a: number, b: number) => (a === b ? 0 : a > b ? 1 : -1);  // not a - b: Infinity - Infinity is NaN
  const sound = (a: FileSide, b: FileSide) => higher(Number(a.quality === 'lossless'), Number(b.quality === 'lossless')) || higher(khz(a), khz(b));
  const aiff = (f: FileSide) => /\.aiff?$/i.test(f.path);
  const ranked = [...files].sort((a, b) => sound(b, a) || Number(aiff(b)) - Number(aiff(a)));
  const [best, second] = ranked;
  if (!best || !second || !files.every((f) => f.sound_checked)) return { recommended: null, recommended_why: null };
  if (sound(best, second)) return { recommended: best.file_id, recommended_why: 'Recommended: best quality' };
  if (aiff(best) && !aiff(second)) return { recommended: best.file_id, recommended_why: 'Recommended: AIFF keeps tags' };
  return { recommended: null, recommended_why: null };
}

// ---------- the answers ----------
const asJob = (ctx: FakeContext, kind: string, ms: number, work: (finish: Finish) => void): JobStart =>
  ctx.startJob(kind, null, (finish) => setTimeout(() => work(finish), ms / ctx.speed));

export function answerSameSong(ctx: FakeContext, song_key: unknown, own_key: unknown, same: unknown): JobStart | Fail {
  if (typeof song_key !== 'string' || typeof own_key !== 'string' || typeof same !== 'boolean') {
    return ctx.fail('refused', NOT_ANSWERABLE);
  }
  return asJob(ctx, 'answer', 350, (finish) => {
    const q = ctx.s.imp.questions.find((x) => x.song_key === song_key && x.own_key === own_key);
    if (!q) return finish(false, null, 'changed', NOT_A_PLAYLIST_SONG);
    ctx.s.imp.questions = ctx.s.imp.questions.filter((x) => x !== q);
    finish(true, {});
  });
}
const isGroup = (id: unknown): id is string => typeof id === 'string' && /^dup:\d+(-\d+)*$/.test(id);
const isPaths = (v: unknown): v is string[] => Array.isArray(v) && v.every((p) => typeof p === 'string');
/** The paths the card showed against the group's files now (any order): the engine's `changed` check. */
const sameFiles = (g: { files: { path: string }[] }, shown: string[]) =>
  g.files.length === shown.length && [...g.files.map((f) => f.path)].sort().join('\n') === [...shown].sort().join('\n');
export function keepDuplicates(ctx: FakeContext, group_id: unknown, paths: unknown): JobStart | Fail {
  if (!isGroup(group_id) || !isPaths(paths)) return ctx.fail('refused', NOT_ANSWERABLE);
  return asJob(ctx, 'answer', 350, (finish) => {
    const g = ctx.s.imp.duplicates.find((x) => x.group_id === group_id);
    if (g && !sameFiles(g, paths)) return finish(false, null, 'changed', CHANGED);
    ctx.s.imp.duplicates = ctx.s.imp.duplicates.filter((x) => x.group_id !== group_id);
    finish(true, {});
  });
}
/** One file of the group to Superseded/ (the engine's `folders.supersede`): its report line, and the key of the song
 *  that took the kept file over when the moved file was a playlist song's (the engine's heir, `folders._heir`). */
function moveToSuperseded(ctx: FakeContext, g: FakeDuplicate, file: FileSide, kept: FileSide): { result: Result; keptTakes: string | null } {
  const home = importFolders(ctx.s).find((f) => file.path.startsWith(f.path + '/'));
  const dst = `Superseded/${home ? name(home.path) + '/' : ''}${name(file.path)}`;
  g.files = g.files.filter((f) => f !== file);
  // the engine's heir: a playlist song's file goes while a file of the user's own stays, so that file takes the
  // song over (its quality, its place); the song's track stays, now with the kept file
  const song = ctx.s.tracks.find((t) => t.track_id === file.song_key && !t.own);
  const heir = song ? g.files.find((f) => f.song_key?.startsWith('local:')) : undefined;
  if (song && heir) {
    const lossless = heir.quality === 'lossless';
    Object.assign(song, { file: heir.path, source: 'manual', codec: 'aiff', status: lossless ? 'lossless' : 'not_lossless',
      cutoff_hz: lossless ? null : Math.round(parseFloat(heir.quality_label) * 1000) || null, kbps: undefined,
      unchecked: heir.sound_checked ? undefined : true });  // whether its sound is judged goes with the file
  }
  if (g.files.length < 2) ctx.s.imp.duplicates = ctx.s.imp.duplicates.filter((x) => x !== g);
  const result: Result = { section: 'replaced', folder: '', artist: file.artist, title: file.title,
    track_id: file.song_key, note: `Moved to ${dst}.`, status: file.quality === 'lossless' ? 'lossless' : 'not_lossless',
    source: null, cutoff_hz: null, path: dst, error_kind: null };
  return { result, keptTakes: song && heir === kept ? song.track_id : null };
}

/** `keep_file`: every other file of the group goes to Superseded/ in one job, as the engine's `folders.keep_file`. */
export function keepFile(ctx: FakeContext, group_id: unknown, file_id: unknown, paths: unknown): JobStart | Fail {
  if (!isGroup(group_id) || typeof file_id !== 'number' || !Number.isInteger(file_id) || !isPaths(paths)) {
    return ctx.fail('refused', NOT_ANSWERABLE);
  }
  return asJob(ctx, 'supersede', 450, (finish) => {
    const g = ctx.s.imp.duplicates.find((x) => x.group_id === group_id);
    const kept = g?.files.find((f) => f.file_id === file_id);
    if (!g || !kept || !sameFiles(g, paths)) return finish(false, null, 'changed', CHANGED);
    const results: Result[] = [];
    let keptTrack: string | null = kept.song_key ?? null;
    for (const file of g.files.filter((f) => f !== kept)) {
      const moved = moveToSuperseded(ctx, g, file, kept);
      results.push(moved.result);
      if (moved.keptTakes) keptTrack = moved.keptTakes;
    }
    const words = results.length === 1 ? results[0].note : `Moved ${results.length} files to Superseded/.`;
    finish(true, { results, recovered: [], kept_track: keptTrack }, null, words ?? '');
  });
}

// ---------- the import ----------
/** A running import: Stop sets `stopped`; `hold` keeps it at its resume point until then (screenshots). */
export type ImportRun = { stopped: boolean; hold: boolean };

/** Runs an import as the body of a write job: scan, tags, sound, link, with `ImportProgress` on a timer. `adding`
 *  is a folder just watched (its files turn up in the scan). `resume` starts mid-way (scenario folders_importing).
 *  `holdAt` (the fake's `holdImport` query) stands still once that many files are read, until Stop: a screenshot of an
 *  import that is under way does not depend on how fast the machine ran the timer. */
export async function runImport(ctx: FakeContext, run: ImportRun, finish: Finish,
  opts: { adding?: FakeFolder; resume?: { phase: 'tags' | 'sound'; done: number }; holdAt?: number | null } = {}): Promise<void> {
  const { s, emit } = ctx;
  const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms / ctx.speed));
  const progress = (phase: ImportPhase, done: number, total: number) => {
    s.imp.phase = phase;
    s.imp.onStep?.(phase, done, total);
    emit({ type: 'ImportProgress', phase, done, total, unreadable: s.imp.unreadable.length, text: phaseLine(phase, done, total),
      share: phaseShare(phase, done, total) });
  };
  const resumed = opts.resume;
  if (!resumed) {
    progress('scan', 0, 0);
    await sleep(700);
    if (opts.adding) { opts.adding.imported += 180; opts.adding.waiting += 180; }
  }
  const targets = importFolders(s).filter((f) => !f.offline && !f.missing && f.waiting > 0);
  const initial = new Map(targets.map((f) => [f, f.waiting] as const));
  const total = targets.reduce((n, f) => n + f.waiting, 0);
  let read = 0;
  let judged = 0;
  const result = (stopped: boolean): ImportResult => ({ files: read, own_songs: read, sound_checked: judged,
    unreadable: s.imp.unreadable.length, left: total - judged, stopped, link_note: null });
  const end = (stopped: boolean) => {
    s.imp.phase = null;
    if (stopped) {
      s.imp.stopped = true;
      return finish(false, result(true), 'stopped', stoppedLine(total - judged));
    }
    finish(true, result(false), null, doneLine(read));
  };
  const step = Math.max(1, Math.ceil(total / 24));
  if (run.stopped) return end(true);
  for (const phase of ['tags', 'sound'] as const) {
    if (resumed?.phase === 'sound' && phase === 'tags') { read = total; continue; }
    let done = resumed?.phase === phase ? resumed.done : 0;
    if (phase === 'sound') read = total;
    else read = done;
    progress(phase, done, total);
    while (done < total) {
      if (run.hold && resumed?.phase === phase && done === resumed.done) {
        while (!run.stopped) await sleep(100);
      }
      if (run.stopped) return end(true);
      await sleep(phase === 'tags' ? 140 : 220);
      done = Math.min(total, done + step);
      if (phase === 'tags') read = done;
      else {
        judged = done;
        let spent = done;  // the folders finish in order
        for (const f of targets) { const part = Math.min(initial.get(f)!, spent); spent -= part; f.waiting = initial.get(f)! - part; }
      }
      progress(phase, done, total);
      if (phase === 'tags' && opts.holdAt && done >= opts.holdAt && done < total) {
        while (!run.stopped) await sleep(100);
        return end(true);
      }
      if (run.stopped && done < total) return end(true);
    }
  }
  progress('link', 0, 0);
  await sleep(600);
  for (const f of targets) f.waiting = 0;
  end(false);
}

// ---------- the seed: watched folders and questions per scenario ----------
const DRIVE = '/Volumes/Example Drive';
/** The songs of the user's own in the plain scenarios' Music folder (see seedImport). */
export const PLAIN_SONGS = 24;
const side = (file_id: number, song_key: string | null, path: string, artist: string, title: string, duration_s: number,
  quality: FileSide['quality'], label: string, inPlaylist = false): FileSide => ({ file_id, id: `file:${file_id}`, song_key, path,
  ...fileNames(path), artist, title,
  duration_s: duration_s || null, quality, quality_label: label, sound_checked: true, online: true, in_playlist: inPlaylist,
  // every online file plays, an import folder's too (the media server's `file/<id>` address, contract FileSide)
  audio_url: toneUrl(Math.min(duration_s || 90, 90), 196 + (file_id % 6) * 22) });
const own = (id: number, artist: string, title: string, duration_s: number, quality: FileSide['quality'] = 'lossless',
  label = 'LOSSLESS', dir = 'Music'): FileSide => side(id, `local:${id}`,
  `${DRIVE}/${dir}/${artist ? artist + ' - ' : ''}${title}.aiff`, artist, title, duration_s, quality, label);
/** A file the import has read but not sound-checked yet, as `views.file_side` sends it. */
export const notChecked = (f: FileSide): FileSide => ({ ...f, sound_checked: false, quality_label: NOT_CHECKED });
const group = (why: FakeDuplicate['why'], files: FileSide[]): FakeDuplicate => ({
  group_id: 'dup:' + files.map((f) => f.file_id).sort((a, b) => a - b).join('-'), why, files });
const ask = (song_key: string, artist: string, title: string, folder: string, duration_s: number, why: QuestionWhy,
  delta_s: number | null, file: FileSide): FakeQuestion => ({ song_key, own_key: file.song_key!, why, delta_s,
  track: { artist, title, duration_s: duration_s || null, folder,
    link: { url: `https://open.spotify.com/track/${song_key}`, label: 'Open in Spotify', service: 'spotify' } }, file });

export const sampleQuestions = (): FakeQuestion[] => [
  ask('q1', 'Neon Riot', 'Hands Up Again', 'Hard_Bounce', 194, 'artist', null, own(101, 'Neonriot', 'Hands Up Again', 194)),
  ask('q2', 'Hardline Theory', 'Hyperdrive', 'Powertrance', 215, 'no_artist', null, own(102, '', 'Hyperdrive', 215)),
  ask('q3', 'DJ Fluxkompensator', 'Kick it Hard', 'Hard_Bounce', 188, 'length', 4,
    own(103, 'DJ Fluxkompensator', 'Kick it Hard', 192, 'weak', '16.0 kHz')),
  ask('q4', 'Rave Kollektiv', 'Strobe Light', 'Bouncy', 241, 'length', -8, own(104, 'Rave Kollektiv', 'Strobe Light', 233)),
  ask('q5', 'Kalte Nacht', 'Bis zum Morgen', 'Powertrance', 207, 'no_length', null,
    own(105, 'Kalte Nacht', 'Bis zum Morgen', 0, 'good_lossy', '20.0 kHz')),
];
export const sameAudio = (n: number) => group('same_audio', [
  own(201, 'Neon Riot', 'Neonfieber', 229), own(202, 'Neon Riot', 'Neonfieber', 229, 'lossless', 'LOSSLESS', 'Music/Old'),
  ...(n > 2 ? [own(203, 'Neon Riot', 'Neonfieber', 229, 'lossless', 'LOSSLESS', 'Crates')] : [])]);
/** A fake lossless file beside a lossy one of the full band, both AIFF: only their quality tells the two apart. */
export const fakeBesideLossy = () => group('same_song', [
  own(221, 'Neon Riot', 'Neonfieber', 229, 'fake', 'FAKE · 19.0 kHz'),
  own(222, 'Neon Riot', 'Neonfieber', 229, 'good_lossy', 'LOSSY', 'Music/Old')]);
/** A playlist song's lossless AIFF and a 16 kHz copy of it in an import folder. With the fake's state its side is a
 *  real track of the sample library (Bouncy's "Bis zum Morgen": its id, path, names and length), so the Library's
 *  details of that track show the group the way To-do does; without it (the fake's own tests) a made-up song. */
export const sameSong = (s?: Pick<FakeState, 'tracks'>) => {
  const t = s?.tracks.find((x) => x.title === 'Bis zum Morgen' && !x.own && x.status === 'lossless');
  const path = t ? pathOf(t) : null;
  const [id, artist, title, length] = t && path ? [t.track_id, t.artist, t.title, t.duration_s]
    : ['t7', 'Rave Kollektiv', 'Bis zum Morgen', 207];
  return group('same_song', [
    side(210, id, path ?? `Library/Hard_Bounce/${artist} - ${title}.aiff`, artist, title, length, 'lossless', 'LOSSLESS', true),
    own(211, artist, title, length, 'weak', '16.0 kHz')]);
};

/** Called once by createFakeBridge: the Library, and the scenario's import folders, questions and duplicates. */
export function seedImport(s: FakeState, scenario: string): void {
  const library: FakeFolder = { id: 1, path: `${FAKE_MUSIC}/Library`, kind: 'library', offline: false,
    imported: s.tracks.filter((t) => t.status !== 'missing').length, waiting: 0, redownload: 0 };
  s.imp.folders = [library];
  const add = (over: Partial<FakeFolder> = {}): FakeFolder => {
    const f: FakeFolder = { id: s.imp.nextId++, path: `${DRIVE}/Music`, kind: 'import', offline: false, imported: 1240,
      waiting: 0, redownload: 4, ...over };
    s.imp.folders.push(f);
    return f;
  };
  if (['first_run', 'no_music', 'music_missing', 'folders_library_only', 'setup_existing_empty'].includes(scenario)) return;
  // The songs the import read in a watched folder (`own.ts`): they are what `listedCounts` counts, so the sidebar, the
  // folder's page and Settings' row show one number. `imported` is every file the import holds there (the songs, the
  // files it can't read and the ones it hasn't read yet), which only the removal's words use.
  let nextOwn = 1;
  const stock = (f: FakeFolder, listed: number, over: { unchecked?: number; away?: FakeTrack['away'] } = {}): FakeFolder => {
    s.tracks.push(...ownSongs(f.path, listed, { first: nextOwn, ...over }));
    nextOwn += listed;
    return f;
  };
  if (scenario === 'setup_existing_added') {
    stock(add({ imported: 312, redownload: 0 }), 312);
    return;
  }
  // The plain scenarios (normal and everything built on it, the To-do and Sync ones): a DJ's own folder of 24 songs,
  // read and sound-checked, the same ones every time. 24 is more than any one playlist holds and fewer than the 40
  // playlist songs, so the Library's sidebar reads "Music 24" beside the playlists and the rows stay a screenful or two.
  // Nothing is waiting or unreadable, so the import holds exactly those files, and none of them is a playlist song's
  // only copy (`redownload`): the songs are in no playlist, so they raise no question and no To-do.
  const plain = !scenario.startsWith('folders_');
  const music = add(plain ? { imported: PLAIN_SONGS, redownload: 0 } : {});
  if (plain) stock(music, PLAIN_SONGS);
  if (scenario === 'folders_importing') {
    // reading the tags is 340 files in: those 340 are songs whose sound isn't checked yet, 340 more are done, and
    // 1,160 are not read yet (no songs); the folder holds 1,840 files, 1,500 of them waiting
    music.imported = 1840; music.waiting = 1500;
    stock(music, 680, { unchecked: 340 });
    stock(add({ path: `${DRIVE}/Crates`, imported: 220, redownload: 0 }), 220);
  }
  if (scenario === 'folders_offline') {
    stock(music, 1240);
    stock(add({ path: '/Volumes/Old Drive/Music', imported: 612, offline: true, redownload: 0 }), 612, { away: 'offline' });
  }
  if (scenario === 'folders_missing') {
    stock(music, 1240);
    stock(add({ path: '/Users/you/Music/Crates', imported: 612, missing: true, redownload: 0 }), 612, { away: 'folder_missing' });
  }
  if (scenario === 'folders_couldnt_read') {
    stock(music, 1237);  // 1,240 files, 3 of them unreadable
    s.imp.unreadable = [
      { folder_id: music.id, path: `${music.path}/Crates/Neon Riot - Strobe Light.aiff`, reason: NO_ACCESS },
      { folder_id: music.id, path: `${music.path}/Old/Rave Kollektiv - Hyperdrive.wav`, reason: NO_SOUND },
      { folder_id: music.id, path: `${music.path}/Old/Untitled 3.mp3`, reason: NO_SOUND }];
  }
  if (scenario === 'folders_long_names') {
    // names that differ only at their end, and folders on other drives with names of every length
    const crates = add({ path: '/Volumes/New Volume/Crates Mix', imported: 96, redownload: 0 });
    const rarities = add({ path: '/Volumes/Backup Drive/DJ Sets/2019/Peak Hour Rarities and Other Long Folder Names',
      imported: 3010, redownload: 0 });
    stock(music, 1238); stock(crates, 95); stock(rarities, 3010);  // two and one files can't be read
    const long = 'Example Artist - A Very Long Title (GUEST ONE x GUEST TWO EDIT)';
    s.imp.unreadable = [
      { folder_id: music.id, path: `${music.path}/Crates/${long}.wav`, reason: EMPTY },
      { folder_id: music.id, path: `${music.path}/Crates/${long}(1).wav`, reason: EMPTY },
      { folder_id: crates.id, path: `${crates.path}/Untitled 3.mp3`, reason: NO_SOUND }];
  }
  if (scenario === 'todo_same_song') s.imp.questions = sampleQuestions();
  if (scenario === 'sync_waiting_answers') { s.imp.questions = sampleQuestions().slice(0, 2); s.imp.deferred = 40; }
  if (scenario === 'todo_duplicates') s.imp.duplicates = [sameAudio(2), sameSong(s)];
  if (scenario === 'todo_duplicates_three') s.imp.duplicates = [sameAudio(3), sameSong(s)];
}

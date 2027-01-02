// Fake mode only: an object implementing every contract method from an in-memory state (plan 64.8).
import type { Bridge } from '../client';
import type { HubEvent } from '../events';
import type {
  Action, BatchResult, Candidate, ChangePreview, ChangeReroute, CliFail, Fail, JobSnap, JobStart, LibraryFilter, LibrarySort, LibraryView, PlaylistInfo, PlaylistLine, PlanSection, PreviewGroupKey, ProblemKind, Res, Result,
  AccountCheck, Browser, FavouritesEdited, LoginOffer, MissingAction, PlaylistOp, PlaylistService, SaveFiles, SettingKey, FolderCheck, FolderProblem, Service, Todo, TodoFilter, TodoGroupKey, TodoItem, Which, SyncEstimate, AiffBatchResult, AiffScope, ItemResult as AiffItemResult, UndoItem } from '../types';
import { LIBRARY_METHODS } from '../contract';
import {
  FAKE_HOME, FAKE_MUSIC, FAKE_NEWEST_YT_DLP, LINK_REFUSED, QOBUZ_UNREADABLE, SOUNDCLOUD_SET_LINK, SERVICE_NAME, SOUNDCLOUD_UNREADABLE, YOUTUBE_MIX_REFUSED, hintOf, playlistRef, serviceOfLink, budget, byQuality, checkStatus, checkView, coverUri, dateOnly, folderList, hash, isoLocal, makeState,
  cutoffOf, cutoffText, pathOf, previewAction, qualityLabel, qualityLine, qualityOf, result, runId,
  readStatus, sampleCandidates, readOk, todoDetail, todoFree, fileFormatLine, sourceFormatLine, sourceHowOf, sourceFull, fileThere, todoFileState, todoFilters, todoGroup, todoListed, todoSub, trackRow, type FakeAccount, type FakeFolder, type FakeState,
  type FakeTrack, recordRev,
} from './data';
import { addedWords, applyOp, changeFolders, checklistText, foldersChange, listed, moveRoutes, overlapCards, overlapText, overlapUnit, playlistsCount,
  PLAYLIST_LISTED, playlistTrackMarks, TIDY_NO_PLAYLISTS, tracksMove, unknownText } from './playlists';
import { againButton, groupAction, inView, libraryActions, trackActions, wayWords } from './actions';
import { BAD_CRATE, BAD_FAVOURITES, BRIEF_WRITE_FAILED, boughtName, boughtNameText, detailWait, songPlaylists, crateWrite, FAVOURITE_MOVE_ONE, FAVOURITE_ONE_PLACE, FAVOURITE_OP, FAVOURITE_TO, editedFavourites, favouriteName, fakeLink, libraryOf, membersOf, nextDue, nextTryText, playlistRows, sidebarOf, inTodo, trackDecision, trackPlace, trackWords, MULTI_GROUPS, round4 } from './library';
import { batchWords, autoDetail, autoOn, autoPreview, autoBlock, backupId, placeTracks, markRefused, markWaiting, phaseEvents, phaseResults,
  planPhase, readyTracks, rekordboxStatus, REKORDBOX_STATE_TEXT, sameTrackReasonOf, autoWaits, stopRows, withPhase, AUTO_REFUSED_WORDS, type PhasePlan } from './auto';
import { SCOPE_KIND_ITEMS, isScopeTarget, scopeOf } from './scope';
import { fold } from './names';
import { batchBody } from './batchEnd';
import { discardButton, sameTrackShort, selectionBefore, selectionWays, withWays, type SelectionRow } from './upgradeWays';
import { numberPlan } from './plan';
import { autoReadDue, deferredChecksText, syncOutlook, upgradesReady, waitingAnswersText, type OutlookRow } from './syncPlan';
import type { Money } from './limitsWords';
import { batchTipText, groupAllIds, songName, withRow } from './todoRows';
import { discardConfirm, skippedWhy, undoWhyText, upgradeUndoConfirm } from './questions';
import { batchCard, batchProgress, checkButtons, itemText, notUndoneText, onDay, undoFacts } from './checks';
import { LIKED_FOLDER, LIKED_LINK, LIKED_NEEDS_LOGIN, LIKED_OFF, LIKED_SETTING, isLikedLink, likedOn,
  likedScenarios, likedStatus } from './liked';
import { JobRecord, Replay, type FreezeState, STREAMS, SYNC_LINES, SYNC_START_LINE, lineOf, rewrite } from './replay';
import { daysToLoad } from '../../days';
import { minutesByDownloads } from './minutes';
import { fakeSpectrum } from './spectrum';
import { noPreviewText } from './candidateWords';
import { toneUrl } from './audio';
import { BROWSER_NAMES, defaultBrowsers } from './browsers';
import { CHANGED, CHANGED_ELSEWHERE, LIKED_LISTED, NOT_CHOSEN, STILL_BUSY, STOPPED, TRACK_GONE, musicMissing, failed as fail, jobFinished,
  notConnected } from './problemWords';
import { CRASHED_MESSAGE } from '../../copy';
import { count } from '../../format';
import { downloads, likedOnlyAfter, spotifyView } from './downloads';
import { importView, musicCheck, musicStatus, phaseLine, phaseShare, type ImportJobFacts } from './importWords';
import { setupDone, setupProgress, setupSetUp, setupSpotifyCard, setupSpotifyParts, setupSteps } from './setupWords';
import { TOOL_HINTS, downloadToolsWords, reportsText, settingsRows, toolRows, toolsBack, toolsChanged, toolsFixText, toolsTone, toolsWaiting, updateWords, shortPath }
  from './settingsWords';
import { browserOrder, checkResult, signInOffer, withOffers } from './accountWords';
import { resultBadge, secondsLeftText, withWords } from './runWords';
import { endButton, endDetail, endLists, endNotes, runDetail, syncRest } from './runs';
import { JOB as TERMINAL_JOB, TERMINAL_SCENARIOS, blocksOf, consoleHolder, consoleScenarios, holderWaitText, type TerminalMode } from './console';
import { TerminalJob } from './terminalJob';
import { BAD_MISSING_ACTION, MISSING_ACTIONS, itemDetail, missingAll, missingDetail, missingScenarios, missingView, previewMissing,
  runMissing } from './missingFiles';
import { previewTrash, runTrash, trashScenarios } from './trash';
import { NONE_IN_LIBRARY, NONE_IN_PLAN, NOT_IN_PLAN, SWITCH_ALREADY, SWITCH_DONE, SWITCH_GONE, switchResult } from './switches';
import type { SwitchRow } from './switches';
import {
  NO_BATCH, NOTHING_CHOSEN, undoneAlready, undoneBy, hasFile, planRename, planTidy, planUndo, renameOffers, retargets, runBatch, seedTidy,
  counted, runWhenText, saveCount, saveHeadline, saveResult, tidyPreview, tidyRow, tidyWaiting, trackOfId, undoPreview, validMoves, validSaveFiles, filledFiles, saveItems, moveBatches, outOfPlace, REKORDBOX, UNDO_NOTE,
  type MoveRun,
} from './tidy';
import { AIFF_NONE_NOW, NONE_CHANGEABLE, aiffCard, applyItem, cdjAiff, cdjMembers, fileAnswer, heldInRekordbox,
  planOf, undoneWords } from './convert';
import { SERVICES, NAMES, RECOMMENDED, serviceOf, limits as limitsOf, whatIf as whatIfOf, gate, moneys, syncSplit, cards } from './limits';
import {
  IMPORTING_BUSY, NO_FOLDER, answerSameSong, checkImportFolder, duplicateItems, folderOf, keepDuplicates, questionItems,
  removalPreview, removeFolder, runImport, seedImport, keepFile, watchedFolders, type ImportRun,
} from './folders';

/** library.FOLDER_PROBLEMS verbatim: what a refused folder says */
const FOLDER_PROBLEMS: Record<FolderProblem, string> = {
  not_absolute: 'Choose the folder with Choose…, or type its full path (starting with / or ~).',
  not_a_folder: 'That is a file, not a folder.',
  system_folder: 'That folder belongs to macOS or holds your whole home folder. Choose a folder just for your '
    + 'music, such as Music/Discjockey.',
  inside_app: 'That folder is inside Discjockey itself, which is replaced on every update. Choose a folder '
    + 'outside it.',
  is_support_dir: 'Discjockey keeps its own settings in that folder. Choose another one for your music.',
  not_writable: "Discjockey can't write in that folder. Choose one of your own folders.",
};
const PRIVACY_SETTINGS = 'x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles';  // api._PRIVACY_SETTINGS

/** Like FallbackSource.check_account + accounts.check_message: Safari needs Full Disk Access, the rest works. */
type EngineCheck = Omit<AccountCheck, 'tone'>;  // what the check found; `_account_result` adds the tone
function accountCheck(service: 'youtube' | 'soundcloud', browser: Browser): EngineCheck {
  if (browser === 'safari') {
    return { ok: false, problem: 'cookies_unreadable', kbps: null, message: "macOS didn't let Discjockey read Safari's "
      + 'login. Give Discjockey Full Disk Access (System Settings → Privacy & Security → Full Disk Access), or pick '
      + 'another browser.' };
  }
  return { ok: true, problem: null, kbps: 256, message: `✓ ${NAMES[service]} works (256 kbps).` };
}

/** `prepare` (tests): sets data on the state after the scenario did, before the bridge reads it */
export type FakeOptions = { speed?: number; freeze?: number | null; holdImport?: number | null; emit?: (e: HubEvent) => void; prepare?: (s: FakeState) => void;
  /** where a replay stands (see `ReplayOpts.onFreeze`): the window's dev page marks it for the screenshots */
  onFreeze?: (state: FreezeState | null) => void };
export type FakeContext = {
  s: FakeState;
  speed: number;
  emit(e: HubEvent): void;
  /** starts a write job; `body` calls `finish` when done */
  startJob(kind: string, track_id: string | null, body: (finish: Finish) => void, batch_kind?: JobSnap['batch_kind']): JobStart;
  /** refusal for network reads (sync running, offline), else null */
  networkBlock(): Fail | null;
  fail(kind: ProblemKind, message: string, service?: PlaylistService): Fail;
  later<T>(ms: number, value: () => T): Promise<T>;
  /** the plan a scenario's own `sync_preview` shows: the only one `start_sync` and `sync_outlook` then know (as the
   *  engine's stored plan and the rows it keeps) */
  knowPlan(id: string, rows: OutlookRow[], sections: PlanSection[]): void;
  /** the Terminal's sync as a job the window can follow, in the registry from the moment its ConsoleBusy goes out (the engine
   *  has the job before the watch sees it): `last_sync` names it, `job_events` serves it. A scenario's own console already has it. */
  startTerminal(mode?: TerminalMode): void;
  /** a login check's outcome saved / recorded as the engine does it (HubApi._account_result) */
  accountResult(service: 'youtube' | 'soundcloud', browser: Browser, profile: string | null, check: EngineCheck):
    { service: 'youtube' | 'soundcloud'; browser: Browser; profile: string | null; saved: boolean; check: AccountCheck;
      unreadable: LoginOffer | null };
};
export type Finish = (ok: boolean, result?: unknown, problem?: ProblemKind | null, message?: string,
  service?: PlaylistService | null) => void;
type Handlers = { [K in keyof Bridge]: Bridge[K] };
export type PageFake = {
  scenarios?: Record<string, (s: FakeState) => void>;
  overrides?: Partial<{ [K in keyof Bridge]: (ctx: FakeContext, base: Bridge[K]) => Bridge[K] }>;
};

const MSG = {
  busy: 'Discjockey is busy with another change. Try again when it has finished.',
  sync_running: "Not while a sync runs. Try again when it's finished.",
  offline: "Spotify did not answer. Check your internet connection.",
  quit_busy: `${STILL_BUSY} Wait until it has finished, then quit.`,
};
// api.AUTO_READ_DONE, words.SYNC_READING, api._file_of
const AUTO_READ_DONE = 'Your playlists were read by themselves once this session already. Use ↻ Read playlists to read them again.';
const SYNC_READING = 'A sync is running; it reads your playlists itself.';
const FILE_NOT_THERE = 'That file is not there.';
const ERROR_TURNS: [ProblemKind, string][] = [
  ['changed', 'This track changed in the meantime. Look at it again, then try once more.'],
  ['refused', 'Not possible: the file is open in another app.'],
  ['failed', 'The download stopped half way. Nothing was changed.'],
  ['crashed', 'Something went wrong. Try again.'],
];
const DOWNLOAD_KINDS = ['sync', 'use_candidate', 'use_link'];
const BATCH_JOBS = ['upgrade_batch', 'aiff_batch', 'batch_resume', 'upgrade_add_new', 'upgrade_discard'];  // AiffBatchResult

/** Page extensions: src/pages/<page>/fake.ts may add scenarios and override handlers. */
const pageFakes = import.meta.glob<PageFake>('/src/pages/*/fake.ts', { eager: true });
export function pageScenarios(): Record<string, (s: FakeState) => void> {
  const out: Record<string, (s: FakeState) => void> = { ...likedScenarios, ...missingScenarios, ...trashScenarios, ...consoleScenarios };
  for (const [path, mod] of Object.entries(pageFakes)) {
    const page = path.split('/').at(-2)!;
    for (const [name, fn] of Object.entries(mod.scenarios ?? {})) out[`${page}:${name}`] = fn;
  }
  return out;
}
export const SCENARIOS = ['normal', 'update_available', 'first_run', 'offline', 'console', 'syncing', 'pause', 'break', 'stopped',
  'finished', 'big', 'errors', 'no_music', 'music_missing', 'qobuz_unreadable', 'qobuz_not_connected',
  'soundcloud_unreadable', 'youtube_mix_refused',
  // the import of the user's own music (library stage 4)
  'folders_importing', 'folders_offline', 'folders_missing', 'folders_couldnt_read', 'folders_long_names', 'folders_library_only', 'setup_existing_empty',
  'setup_existing_added', 'todo_same_song', 'todo_duplicates', 'todo_duplicates_three', 'sync_waiting_answers'] as const;

/** The dashboard's estimate has no minutes or uses tables (only the Sync page ticks subsets). */
/** Setup's steps and where they stand for the fake state: the engine builds them in `setup_status` from the same facts, and
 *  `next_step` / `complete` come from the steps (`setupProgress`), never from a second copy of the rules. */
function setupOf(s: FakeState) {
  const imports = s.imp.folders.filter((f) => f.kind === 'import').length;
  const existing = imports > 0 || s.imp.skipped, spotify = spotifyView(s);
  const steps = setupSteps(setupDone({ ...s.setup, qobuz_skipped: s.qobuzSkipped, existing, spotify_state: spotify.state }),
    setupSetUp({ music: s.setup.music, import_folders: imports, spotify_login: s.setup.spotify_login }));
  return { imports, existing, spotify, steps, ...setupProgress(steps) };
}

const dashboardEstimate = ({ minutes_by_downloads: _table, accounts, ...rest }: SyncEstimate) =>
  ({ ...rest, accounts: accounts.map(({ uses_by_downloads: _uses, ...a }) => a) });

export function createFakeBridge(scenario: string, opts: FakeOptions = {}): Handlers & { _ctx: FakeContext } {
  const baseScenario = scenario.includes(':') ? 'normal' : scenario;
  const s = makeState(baseScenario);
  seedTidy(s);
  seedImport(s, baseScenario);
  pageScenarios()[scenario]?.(s);
  opts.prepare?.(s);
  const speed = opts.speed ?? 1;
  const holdImport = opts.holdImport ?? null;   // an import stands still after this many files are read (see runImport)
  const emitRaw = opts.emit ?? (() => {});
  let nextJob = 1;
  let lastRead = s.previewRead ? 1 : 0;        // the newest stored read (`read:<n>`): a refresh and a sync's own read raise it
  const readId = (): string | null => (s.previewRead ? `read:${lastRead}` : null);
  /** A read covers the lines switched on as it is made (`FakeState.readRefs`). */
  const noteRead = (): void => { s.readRefs = s.playlists.filter((p) => p.enabled).map((p) => playlistRef(p.link) ?? ''); };
  const newJobId = (): string => `job:${(nextJob++).toString(16).padStart(8, '0')}`; // the same form the engine's ids have
  let job: JobRecord | null = null;
  let lastImport: JobRecord | null = null;   // the newest import job: its end stays after other jobs run (the engine's Jobs.last_ended)
  /** The plan the last `sync_preview` showed (its id, its rows by id and the allowance then): the only one `start_sync`
   *  and `sync_outlook` know, as the engine's stored plan and the rows it keeps */
  let shownPlan: { id: string; rows: Map<string, OutlookRow>; sections: string[]; money: Money } | null = null;
  /** What the last `start_sync` was given, as the registry's record of the job (`job_status().last_sync`); `ended` once seen over */
  let lastSync: { job: string; args: { plan_id: string; selected: string[] }; ended: string | null } | null = null;
  let refreshJob: { id: string; timer: ReturnType<typeof setTimeout> } | null = null;
  let replay: Replay | null = null;
  /** The Terminal's sync as a job the window follows (`job_events`): made by its console scenario, else at the first call */
  let terminal: TerminalJob | null = null;
  const terminalJob = (mode: TerminalMode = 'live'): TerminalJob => {
    if (terminal) return terminal;
    const started = new Date(), rid = runId(started);
    // its run goes into the reports as the window's own sync's does (afterSync), from the job's file
    const onEnded = (lines: readonly HubEvent[]) => {
      const rec = new JobRecord(TERMINAL_JOB, 'sync', null, isoLocal(started));
      for (const e of lines) rec.record(e);
      afterSync(rid, rec);
    };
    terminal = new TerminalJob({ s, speed, emit, mode, reportPath: reportPath(rid), onEnded, freeze: opts.freeze,
      onFreeze: opts.onFreeze });
    // the newest sync of the folder is now the Terminal's, as the registry has it (any `via`): the plan it ran, every row ticked
    const p = preview();
    const plan = numberPlan(p, s.scope, moneys(s));
    lastSync = { job: TERMINAL_JOB, args: { plan_id: plan.plan_id!, selected: p.groups.flatMap((g) => g.actions).map((a) => a.id) }, ended: null };
    return terminal;
  };
  let pendingFinish: Finish | null = null;   // a job that only ends by itself or with stop() (Spotify login)
  let signIn: JobRecord | null = null;         // the sign-in slot (beside the write jobs, as Jobs.start_sign_in)
  let signInStop: (() => void) | null = null;
  let savePending: MoveRun | null = null;    // a save in its short wait before the file is written (Stop ends it after the save)
  let moveRun: MoveRun | null = null;         // the move batch that is running (Stop ends it between two moves)
  let importRun: ImportRun | null = null;     // the import that is running (Stop ends it between two files)

  /** `Jobs.tell_blocks`: what the running jobs keep from starting, sent as `BlocksChanged` when the answer is another
   *  than the last one sent, and not while a job has yet to say `JobStarted` */
  let toldBlocks = blocksOf(null, null, false, false);
  const tellBlocks = () => {
    const blocks = blocksOf(job?.running ? job.kind : null, consoleHolder(s), syncRunning(), !!signIn?.running);
    const unannounced = [job, signIn].some((j) => j?.running && !j.last.JobStarted);
    if (!unannounced && JSON.stringify(blocks) !== JSON.stringify(toldBlocks)) {
      toldBlocks = blocks;
      emitRaw({ type: 'BlocksChanged', blocks });
    }
    return blocks;
  };
  /** An event on its way to the window, in the engine's order: `BlocksChanged` before a `JobFinished` or `ConsoleBusy`,
   *  after a `JobStarted` */
  const publish = (e: HubEvent) => {
    if (e.type === 'JobFinished' || e.type === 'ConsoleBusy') tellBlocks();
    emitRaw(e);
    if (e.type === 'JobStarted') tellBlocks();
  };
  const emit = (e: HubEvent) => {
    if (job?.running && e.type !== 'ConsoleBusy' && e.type !== 'FileDropped') {
      if (e.type !== 'JobStarted' && e.type !== 'JobFinished') job.record(e);
      else if ((e as { job_id: string }).job_id === job.id) job.record(e);
    }
    publish(e);
  };
  /** The engine's answer for a word only the command line sends (api.py: `kind` and `outcome` `bad_args`, `reason` `usage`):
   *  a `CliFail`. The window's `Res` has no `bad_args` kind (it never sends one), so it is typed as the `Fail` it stands for.
   *  `reason` `unknown_id`: a word that names nothing. */
  const badArgs = (message: string, reason: 'usage' | 'unknown_id' = 'usage'): Fail => {
    const answer: CliFail = { ok: false, kind: 'bad_args', message, outcome: 'bad_args', reason };
    return answer as unknown as Fail;
  };
  /** `bad_args`, reason `unknown_id`: a job the registry has no folder for (a `CliFail`, as `badArgs`) */
  const noSuchJob = (id: string): Fail => {
    const answer: CliFail = { ok: false, kind: 'bad_args', message: `There is no job ${id} here.`, outcome: 'bad_args', reason: 'unknown_id' };
    return answer as unknown as Fail;
  };
  const later = <T>(ms: number, value: () => T) => new Promise<T>((r) => setTimeout(() => r(value()), ms / speed));
  const ok = <T extends object>(v: T) => ({ ok: true as const, ...v });
  // as `Jobs.sync_running`: the window's sync, or a Terminal holder that is one or that nobody can name
  const syncRunning = () => (job?.running && job.kind === 'sync') || (s.console_running && (s.console_kind ?? 'sync') === 'sync');
  /** `Jobs._console_busy`: a change is refused while another process holds the library, in the words of `blocks_of` */
  const consoleRefusal = (): Fail => fail('console', holderWaitText(consoleHolder(s)));
  const networkBlock = (): Fail | null => syncRunning() ? fail('sync_running', MSG.sync_running)
    : s.offline ? fail('offline', MSG.offline) : null;
  const track = (id: string) => s.tracks.find((t) => t.track_id === id);
  /** what a batch's end says of a song (`api._end`) */
  const endSong = (id: string) => {
    const t = track(id);
    return t && { name: songName(t), folder: t.folder, cover_url: coverUri(t.cover) };
  };
  /** setup_account / account_sign_in saving a login with its profile and check (as HubApi._account_result) */
  function saveAccount(service: 'youtube' | 'soundcloud', browser: Browser, profile: string | null, check: EngineCheck) {
    const old = s.accounts[service];
    const lastCheck = checkRecord(check);
    const profileName = (s.browsers?.[service] ?? defaultBrowsers()).find((x) => x.id === browser)?.profiles
      .find((p) => p.id === profile)?.name ?? null;
    // as Settings.with_account then with_check: a login saved again starts without its old check and `liked_only`
    const likedOnly = likedOnlyAfter(service, {}, check);
    s.accounts[service] = old ? { ...old, browser, profile, profileName, lastCheck, likedOnly }
      : { limit: RECOMMENDED[service], extra_today: 0, carry_over: 0, used_today: 0, days: Array(14).fill(0),
        signals: [], last_download: null, browser, profile, profileName, lastCheck, likedOnly };
  }
  const checkRecord = (check: EngineCheck) =>
    ({ ok: check.ok, problem: check.problem, kbps: check.kbps, at: isoLocal(new Date()) });
  /** setup_account / account_sign_in after the check, as HubApi._account_result: saved when ok (also without
   *  Premium or Go+: YouTube's then only reads Liked music); a failed check of the saved login itself (same browser and profile) is recorded on it */
  function accountResult(service: 'youtube' | 'soundcloud', browser: Browser, profile: string | null,
    check: EngineCheck) {
    const saved = check.ok || check.problem === 'no_premium';
    const old = s.accounts[service];
    if (saved) saveAccount(service, browser, profile, check);
    else if (old && old.browser === browser && (old.profile ?? null) === profile) {
      s.accounts[service] = { ...old, lastCheck: checkRecord(check), likedOnly: likedOnlyAfter(service, old, check) };
    }
    const { tone, unreadable } = checkResult(service, browser, profile, check);
    return { service, browser, profile, saved, check: { ...check, tone }, unreadable };
  }
  /** the SignInPhase event's words and offer (HubApi._sign_in_phase) */
  const signInPhase = (service: 'youtube' | 'soundcloud', phase: 'waiting' | 'checking', browser: Browser): HubEvent => {
    const defaultName = (s.browsers?.[service] ?? defaultBrowsers()).find((x) => x.default)?.name ?? null;
    return { type: 'SignInPhase', service, phase, browser, browser_name: BROWSER_NAMES[browser],
      ...signInOffer(service, phase, browser, defaultName) };
  };

  /** check_music_folder: a path in s.folders answers as set; any other absolute path is a new, usable folder */
  function checkFolder(path: string): FolderCheck {
    const facts = (c: Omit<FolderCheck, 'path_text' | 'line_text' | 'line_tone' | 'needs_yes' | 'confirm'>): FolderCheck =>
      ({ ...c, ...musicCheck(c, s.setup.music, FAKE_HOME) });
    if (typeof path !== 'string' || !(path.startsWith('/') || path.startsWith('~'))) {
      return facts({ path, exists: false, usable: false, problem: 'not_absolute', kind: null, message: FOLDER_PROBLEMS.not_absolute });
    }
    const full = path === '~' || path.startsWith('~/') ? FAKE_HOME + path.slice(1) : path;  // as the engine: resolved
    const known = s.folders[full] ?? s.folders[path];
    if (!known) return facts({ path: full, exists: false, usable: true, problem: null, kind: 'new', message: null });
    return facts({ path: full, ...known, message: known.message ?? (known.problem ? FOLDER_PROBLEMS[known.problem] : null) });
  }

  /** `again`: a batch job's own request (`againButton`), for the end of one that fails before its batch began */
  function startJob(kind: string, track_id: string | null, body: (finish: Finish) => void, batch_kind: JobSnap['batch_kind'] = null,
    again: Action | null = null): JobStart {
    if (s.console_running) return consoleRefusal();
    if (job?.running) return fail('busy', job.kind === 'import' ? IMPORTING_BUSY : MSG.busy);
    const id = newJobId();
    job = new JobRecord(id, kind, track_id, isoLocal(new Date()), batch_kind);
    const me = job;
    if (kind === 'import') lastImport = me;
    let finished = false;
    const finish: Finish = (good, res = null, problem = null, message = '', service = null) => {
      if (finished) return;
      finished = true;
      if (s.errors && good && !DOWNLOAD_KINDS.includes(kind) && kind !== 'scan' && !kind.startsWith('setup_')) {
        const [k, m] = ERROR_TURNS[s.errorTurn++ % ERROR_TURNS.length];
        good = false; problem = k; message = m; res = null;
      }
      // a batch job says how it ended however it ends: one that failed before its batch began carries the empty one
      const failed = BATCH_JOBS.includes(kind)
        ? res ?? batchBody(endSong, again, null, 'done', null, [], [], { kind: problem ?? 'failed', message })
        : ['stopped', 'rekordbox_open', 'busy', 'refused', 'changed'].includes(problem ?? '') ? res ?? null : null;
      emit(jobFinished({ job_id: id, kind, ok: good, problem: good ? null : (problem ?? 'failed'), message,
        result: good ? (res ?? {}) : failed, service }));
      me.running = false;
    };
    setTimeout(() => {
      emit({ type: 'JobStarted', job_id: id, kind, track_id, batch_kind });
      body(finish);
    }, 0);
    return { ok: true, job_id: id };
  }
  const knowPlan = (id: string, rows: OutlookRow[], sections: PlanSection[]) => {
    shownPlan = { id, money: moneys(s), sections: sections.map((x) => x.name),
      rows: new Map(rows.map((a) => [a.id, { id: a.id, kind: a.kind, run: a.run, section: a.section, left_out: a.left_out }])) };
  };
  /** `HubApi._checked_ids`: the refusal of a ticked id the shown plan does not hold. */
  const unknownId = (plan_id: string, selected: string[]): Fail | null => {
    const wrong = selected.find((id) => !shownPlan!.rows.has(id));
    return wrong === undefined ? null : fail('refused', `${JSON.stringify(wrong)} is not an action of the plan ${plan_id}.`);
  };
  const ctx: FakeContext = { s, speed, emit, startJob, networkBlock, fail, later, accountResult, knowPlan,
    startTerminal(mode) { terminalJob(mode); } };

  /** The import as a write job (kind "import"): `adding` is a folder just watched, `resume`/`hold` start it mid-way and
   *  keep it there until Stop (scenario folders_importing). */
  function beginImport(opts: { adding?: ReturnType<typeof folderOf>; resume?: { phase: 'tags' | 'sound'; done: number };
    hold?: boolean } = {}): JobStart {
    const run: ImportRun = { stopped: false, hold: !!opts.hold };
    return startJob('import', null, (finish) => {
      importRun = run;
      void runImport(ctx, run, (...args) => { importRun = null; finish(...args); }, { ...opts, holdAt: holdImport });
    });
  }

  /** The import job's facts for `import_status` (HubApi._import_job_facts): the window's own job, which is the only
   *  process here; its end is the newest import's, whatever job ran since (`lastImport`, as the engine's `Jobs.last_ended`). */
  function importJobFacts(): ImportJobFacts {
    const own = lastImport;
    const progress = own?.last.ImportProgress as { phase: ImportJobFacts['phase']; done: number; total: number } | undefined;
    const fin = own?.finished as { ok: boolean; problem: string | null; message: string; result: { files?: number } | null } | null | undefined;
    const running = !!own?.running;
    return { running, job_id: running ? own!.id : null, stopping: running && own!.stopping, phase: progress?.phase ?? null,
      done: progress?.done ?? 0, total: progress?.total ?? 0,
      finished: !running && fin ? { ok: fin.ok, problem: fin.problem, message: fin.message, files: fin.result?.files ?? 0 } : null };
  }

  /** Runs move batches as the body of a write job: ends `stopped` (with the batches so far) when Stop came. */
  function moveJob(finish: Finish, work: (run: MoveRun) => Promise<{ result: BatchResult; stopped: boolean }[]>,
    wrap: (batches: BatchResult[]) => unknown): void {
    const run: MoveRun = { stopped: false };
    moveRun = run;
    work(run).then((done) => {
      moveRun = null;
      const out = wrap(done.map((d) => d.result));
      if (done.some((d) => d.stopped)) finish(false, out, 'stopped', STOPPED);
      else finish(true, out);
    }, () => { moveRun = null; finish(false, null, 'crashed', CRASHED_MESSAGE); });
  }

  // ---------- computed views ----------
  // the weekly check of an imported file (a song of the user's own): in no playlist, so the engine names its folder
  // after the folder the file sits in ("Techno"), the way the rest of the app does (views.action_folder)
  const OWN_CHECK = [previewAction('upgrade', 'weekly', { track_id: 'own-techno-1', artist: 'Dub Chord', title: 'Night Drive',
    folder: 'Techno' }, true, '/Volumes/Example Drive/Music/Techno/Dub Chord - Night Drive.mp3', null)];
  function preview() {
    type Row = ReturnType<typeof previewAction>;
    const groups: { key: PreviewGroupKey; label: string; actions: Row[] }[] = [];
    const never: Row[] = [];
    const add = (key: PreviewGroupKey, label: string, actions: Row[]) => {
      const keep = actions.filter((a) => a.kind !== 'acquire' || !s.never.includes(a.track_id));
      never.push(...actions.filter((a) => !keep.includes(a)));
      if (keep.length) groups.push({ key, label, actions: keep });
    };
    add('acquire:new', 'Download (new)', s.newTracks.map((t, i) => previewAction('acquire', 'new', t, false,
      null, i % 3 ? i % 5 : null)));
    add('acquire:retry', 'Try again', s.tracks.filter((t) => t.status === 'missing' && t.next_try_days === 1
      && t.in_playlists).map((t) => previewAction('acquire', 'retry', t, false, null, t.cover)));
    // Download again was asked for a missing playlist song with no parked better version: the sync downloads it (a parked one
    // is placed by the sync's last phase instead, so it plans none: D12); a Never download song is left out by `add`
    add('acquire:redownload', 'Download again (its file is missing)', s.tracks.filter((t) => t.in_playlists && t.missing && t.fileGone && !t.upgrade)
      .map((t) => previewAction('acquire', 'redownload', t, false, null, t.cover)));
    add('upgrade', 'Look for a better version (weekly check)', s.tracks.filter((t) => qualityOf(t) === 'weak'
      && !t.upgrade && !t.hidden && t.in_playlists).slice(0, 3).map((t) => previewAction('upgrade', 'weekly', t,
      true, pathOf(t), t.cover)).concat(OWN_CHECK));
    // the order the sync works through them: bought files first, then downloads, then the weekly checks; playlist order
    const rank = (k: string) => ({ adopt_bought: 0, acquire: 1, upgrade: 2 }[k] ?? 1);
    const folderAt = (f: string) => { const i = s.playlists.findIndex((p) => p.folder === f); return i < 0 ? 99 : i; };
    groups.flatMap((g) => g.actions).sort((a, b) => rank(a.kind) - rank(b.kind) || folderAt(a.folder) - folderAt(b.folder))
      .forEach((a, i) => { a.run = i; });
    const n = (k: string) => groups.find((g) => g.key === k)?.actions.length ?? 0;
    const counts = { new: n('acquire:new'), retries: n('acquire:retry'), redownloads: n('acquire:redownload'),
      bought: n('adopt_bought'), weekly_checks: n('upgrade') };
    const actions = groups.reduce((a, g) => a + g.actions.length, 0);
    const needed = counts.new + counts.retries + counts.redownloads + counts.weekly_checks;
    const g = gate(s);
    const left = g ? g.remaining : needed;
    const uses = Math.min(needed, left);
    const minutes = minutesByDownloads(uses);
    const estimate = { duration_min: minutes[uses], qobuz_limit: g?.limit ?? 0,
      qobuz_needed: needed, qobuz_left: left, qobuz_uses: uses, accounts: syncSplit(s, needed, uses),
      left: g ? g.remaining : null, limit: g?.limit ?? 0, minutes_by_downloads: minutes };
    const folders = s.playlists.filter((p) => p.enabled).map((p) => p.folder);
    const in_playlists = s.tracks.filter((t) => t.in_playlists).length + s.newTracks.length;
    return { groups, counts, actions, estimate, never, folders, in_playlists };
  }
  const stillToLoad = () => {
    const p = preview();
    const count = p.estimate.qobuz_needed;
    return { count, days: daysToLoad(count, budget(s).remaining, s.qobuz.limit),
      fits_today: count <= budget(s).remaining };
  };
  const runWhenNow = (started: string) => runWhenText(started, dateOnly(s.now));
  const summary = (r: (typeof s.runs)[number]) => ({ run_id: r.run_id, id: `report:${r.run_id}`, started: r.started, finished: r.finished,
    when_text: runWhenNow(r.started),
    duration_s: r.duration_s, took_text: r.took_text, exit_code: r.exit_code, end: r.end, counts: r.counts,
    stopped_after: r.stopped_after,
    auto_upgrade: r.auto_upgrade, kind: 'sync' as const });
  const opResult = (t: FakeTrack, section: string, note: string, more: Partial<Result> = {}) => ({
    track_id: t.track_id, result: result(section, t, note, { status: t.status, source: t.source,
      cutoff_hz: t.cutoff_hz, path: pathOf(t), ...more }), recovered: [] as [string, boolean][] });
  const versionHash = () => (Math.abs(hash(`v${s.version}`)).toString(16).padStart(8, '0')).repeat(8);
  const reportPath = (id: string) => `${FAKE_MUSIC}/.discjockey/reports/${id}.md`;
  /** The answer of every opener (`api._opened`; the window opens nothing in the fake): `text` is `words.OPENED`. */
  const opened = (target: string) => ok({ target, opened: true, text: `Opened ${target}.` });
  /** words.NO_BUY_LIST */
  const NO_BUY_LIST = 'There is no buy list yet: Discjockey writes it when a sync finds songs it can only get lossy.';
  /** The upgrade block's rekordbox answer for a track: the fake library's state decides Same track for other formats. */
  const rbOf = (t: FakeTrack) => {
    const state = s.rekordbox_state ?? 'ready';
    const blocked = state === 'unreadable' && t.upgrade!.swap_how === 'new_aiff';
    return { rekordbox: { state, running: !!s.rekordbox_running },
      ...(blocked ? { swap_possible: false, why_not: 'rekordbox_unreadable' } : {}) };
  };
  /** `views.upgrade_block`'s two marks of the sync's phase: waiting is said first, so it hides the recorded refusal. */
  const autoMarks = (t: FakeTrack) => {
    const waits = autoWaits(s, t.upgrade!, sameTrackReasonOf(s, t) === null);
    return { auto_waits: waits, auto_refused: waits ? null : t.upgrade!.auto_refused };
  };
  // --- Same track batches (issue 33 stage B): the fake keeps its batch records here ---
  /** `kind` / `scope` as `aiff_batches` has them (Same track: `upgrade`; Convert and Rename: `convert`); `left`: the songs
   *  of a selection the plan left out, listed as skipped in every result of the batch */
  type AiffBatch = { id: number; state: 'running' | 'stopped' | 'done'; stop_reason: AiffBatchResult['stop_reason'];
    items: AiffItemResult[]; started_by?: 'user' | 'upgrade_all' | 'auto_upgrade' | 'download_again' | 'make_aiff' | 'cdj_all';
    kind: 'upgrade' | 'convert' | 'mixed'; scope: string; left: AiffItemResult[] };
  const aiff: AiffBatch[] = (s.batches ?? []).map((b, i) => ({ id: i + 1, state: b.state, stop_reason: b.state === 'stopped' ? 'stop' as const : null,
    started_by: b.started_by ?? 'user', kind: b.kind, scope: b.scope, left: [],
    items: b.items.map((it) => ({ track: it.track, action: it.action, state: it.state, reason: null, message: null, path: null, rekordbox: null })) }));
  /** the newest stopped batch with items left, as `views.stopped_batch`: only a scope starting with `scope`, only these kinds */
  const stoppedBatch = (scope?: string, kinds?: AiffBatch['kind'][]) => {
    const b = [...aiff].reverse().find((x) => x.state === 'stopped' && x.items.some((i) => i.state === 'planned')
      && (!scope || x.scope.startsWith(scope)) && (!kinds || kinds.includes(x.kind)));
    return b ? { batch_id: b.id, left: b.items.filter((i) => i.state === 'planned').length } : null;
  };
  let batchStop: { stopped: boolean } | null = null;
  const listOf = (ids: unknown): string[] | null => Array.isArray(ids) && ids.length && ids.every((i) => typeof i === 'string' && i)
    ? [...new Set(ids as string[])] : null;
  const itemOf = (t: FakeTrack, action: string, message: string): AiffItemResult => ({ track: t.track_id, action, state: 'done',
    reason: null, message, path: pathOf(t) ?? null, rekordbox: null });
  /** What a replace does to a fake track: the swap/add_new/Same track outcome, with its check and undo record. */
  function apply(t: FakeTrack, mode: 'swap' | 'add_new' | 'same_track', batch: number | null) {
    const measured = t.upgrade!.alignment;
    const old = pathOf(t)!;
    const inPlace = t.upgrade!.swap_how === 'in_place';
    const oldPath = `Superseded/${t.folder}/${mode === 'add_new' ? old.split('/').pop() : inPlace
      ? old.split('/').pop()!.replace(/\.[^.]+$/, ' (lossy)$&') : old.split('/').pop()}`;
    const before = { status: t.status, cutoff_hz: t.cutoff_hz, source: t.source, codec: t.codec, upgrade: t.upgrade,
      rekordbox_check: t.rekordbox_check ? { ...t.rekordbox_check, undo: undefined } : null };
    Object.assign(t, { status: 'lossless', cutoff_hz: null, source: 'qobuz', codec: 'flac', upgrade: null });
    if (mode === 'add_new') {
      t.rekordbox_check = { reason: 'added_as_new', since: dateOnly(new Date()), match: measured.result,
        offset_ms: measured.offset_ms ?? 0, aligned: measured.result === 'exact' || measured.result === 'shifted',
        relocate: inPlace, undo: before, old_path: oldPath };
    } else {
      t.rekordbox_check = { reason: inPlace ? 'swapped' : 'repointed', since: dateOnly(new Date()), match: measured.result,
        offset_ms: measured.offset_ms ?? 0, ...(inPlace ? { moved: false } : { aligned: true }), reload_tag: false,
        rekordbox: s.rekordbox_state === 'none' ? null : { entries: 1, kept: [] }, ...(batch ? { batch } : {}),
        undo: before, old_path: oldPath };
    }
  }
  /** convert.place_parked, as the fake's song sees it: the parked better version becomes the song's file where a download
   *  would have put it, the song is no longer missing, and the check says what to look at (`placed_missing`: pointed at the
   *  new file when it is the same edit and rekordbox holds the track, else a new file or the missing file's own name). */
  function place(t: FakeTrack, batch: number | null) {
    const measured = t.upgrade!.alignment;
    const same = measured.result === 'exact' || measured.result === 'shifted';
    const before = { status: t.status, cutoff_hz: t.cutoff_hz, source: t.source, codec: t.codec, upgrade: t.upgrade,
      rekordbox_check: t.rekordbox_check ? { ...t.rekordbox_check, undo: undefined } : null, missing: t.missing, fileGone: false };   // an undo puts the song back in Missing files, Download again to be asked again
    Object.assign(t, { status: 'lossless', cutoff_hz: null, source: 'qobuz', codec: 'flac', upgrade: null, missing: undefined, fileGone: false });
    t.rekordbox_check = { reason: 'placed_missing', since: dateOnly(new Date()), match: measured.result, offset_ms: measured.offset_ms ?? 0,
      aligned: true, repointed: same && t.inRekordbox !== false && s.rekordbox_state !== 'none', reload_tag: false,
      ...(batch ? { batch } : {}), undo: before };
  }
  /** One AIFF batch as a write job. Same track (`upgrade_batch`) is the default; with `plan` it is a Convert / Rename /
   *  Make all batch (`aiff_batch`, stage D): `plan.actions` the items, `plan.scope` the batch's scope, `plan.left` the songs
   *  a selection leaves out, `plan.quick` a batch of one song (rekordbox open before anything ran closes it, no Resume). */
  type AiffRun = { actions: [string, string][]; scope: string; left: AiffItemResult[]; quick: boolean; track_id: string | null };
  function runAiff(again: Action, started_by: 'user' | 'upgrade_all' | 'make_aiff' | 'cdj_all', ids: string[],
    resuming: AiffBatch | null = null, plan?: AiffRun): JobStart {
    const actions = plan?.actions ?? ids.map((id): [string, string] => [id, 'same_track']);
    const b: AiffBatch = resuming ?? { id: (aiff.at(-1)?.id ?? 0) + 1, state: 'running', stop_reason: null, started_by,
      kind: actions.every(([, a]) => a === 'same_track') ? 'upgrade' : actions.some(([, a]) => a === 'same_track') ? 'mixed' : 'convert',
      scope: plan?.scope ?? (started_by === 'upgrade_all' ? 'todo:upgrade' : 'todo:selection'), left: plan?.left ?? [],
      items: actions.map(([track, action]) => ({ track, action, state: 'planned', reason: null, message: null, path: null,
        rekordbox: null })) };
    if (!resuming) aiff.push(b);
    b.state = 'running'; b.stop_reason = null;
    const quick = plan ? plan.quick : started_by === 'user' && ids.length === 1 && !resuming; // the real upgrade_all never carries a track_id
    const jobKind = resuming ? 'batch_resume' : plan ? 'aiff_batch' : 'upgrade_batch';
    return startJob(jobKind, plan ? plan.track_id : quick ? ids[0] : null, (finish) => {
      const stop = batchStop = { stopped: false };
      const total = b.items.length + b.left.length;
      const left = () => b.items.filter((i) => i.state === 'planned');
      const end = (state: AiffBatch['state'], reason: AiffBatch['stop_reason'],
        problem: 'stopped' | 'rekordbox_open' | 'refused' | null, message = '') => {
        b.state = state; b.stop_reason = reason; batchStop = null;
        finish(!problem, batchBody(endSong, again, b.id, state, reason, b.items, b.left, problem ? { kind: problem, message } : null),
          problem, message);
      };
      const next = () => {
        const item = left()[0];
        if (!item) {
          emit(withWords({ type: 'BatchProgress', batch_id: b.id, done: total, total, track_id: null, name: null,
            ...batchProgress(b.items.map((i) => i.action), total, total) }));
          if (b.items.every((i) => i.state === 'skipped')) {
            // one track: the item's own words (as the engine's Refused), else the general sentence
            const only = total === 1 ? b.items[0] : null;
            return end('done', null, 'refused',
              only?.message || (b.kind === 'upgrade' ? 'None of these can be upgraded right now.' : NONE_CHANGEABLE));
          }
          return end('done', null, null);
        }
        const done = b.items.length - left().length;
        if (stop.stopped) return end('stopped', 'stop', 'stopped', `Stopped after ${count(done)} of ${count(total)}.`);
        const t = track(item.track);
        const converting = item.action !== 'same_track';
        // Same track writes rekordbox only for a new AIFF; Convert and Rename wherever rekordbox holds the file (at the start:
        // any item's file stops the batch, after that the item in work)
        const needsWrite = converting ? !!t && heldInRekordbox(s, t) : !!t?.upgrade && t.upgrade.swap_how === 'new_aiff';
        const blocked = converting ? (done === 0 ? left().some((i) => { const x = track(i.track); return !!x && heldInRekordbox(s, x); }) : needsWrite)
          : needsWrite || done > 0 || !quick;
        if (s.rekordbox_running && blocked) {
          // `batches.RekordboxOpen`'s words: `convert.REKORDBOX_OPEN` before anything ran (what a batch of one that is
          // closed unrun also says of its song, `close_unrun`), `STOPPED_BY_REKORDBOX` midway
          const open = done === 0
            ? 'rekordbox is open. Quit rekordbox, then try again. Discjockey changes your rekordbox tracks only while rekordbox is closed.'
            : `rekordbox was opened, so Discjockey stopped after ${count(done)} of ${count(total)}. Quit rekordbox and press Resume.`;
          if (quick && done === 0) Object.assign(item, { state: 'skipped', reason: 'rekordbox_open', message: open });
          return end(quick && done === 0 ? 'done' : 'stopped', quick && done === 0 ? null : 'rekordbox_open', 'rekordbox_open', open);
        }
        emit(withWords({ type: 'BatchProgress', batch_id: b.id, done, total, track_id: item.track, name: t ? `${t.artist} \u2013 ${t.title}` : item.track,
          ...batchProgress(b.items.map((i) => i.action), done, total) }));
        setTimeout(() => {
          const late = s.batchSkip?.[item.track];
          if (converting) {
            // the item's answer now: a song that changed under the batch is skipped with the new reason (never switched)
            const r = planOf(s, { kind: 'tracks', tracks: [item.track] }, item.action === 'rename' ? 'rename' : undefined);
            const now = 'plan' in r ? r.plan : null;
            const planned = now?.items[0];
            if (late) Object.assign(item, { state: 'skipped', reason: late, message: itemText(late, item.action) });
            else if (!t || !planned) {
              const why = now?.skipped[0];
              Object.assign(item, { state: 'skipped', reason: why?.reason ?? 'file_missing', message: why?.message ?? itemText('file_missing', item.action) });
            } else {
              const did = applyItem(s, t, planned, b.id);
              Object.assign(item, { action: planned.action, state: 'done', message: did.message, path: did.path, rekordbox: did.rekordbox });
            }
          } else if (!t?.upgrade || !t.upgrade.swap_safe || late) {
            const reason = !t?.upgrade ? 'no_upgrade' : !t.upgrade.swap_safe ? 'needs_choice' : late!;
            Object.assign(item, { state: 'skipped', reason, message: itemText(reason) });
          }
          else {
            apply(t, 'same_track', b.id);
            Object.assign(item, { state: 'done', message: 'Upgraded, your cues stayed.', path: pathOf(t) ?? null,
              rekordbox: t.rekordbox_check?.rekordbox ? { entries: ['1'], kept: [] } : null });
          }
          next();
        }, (s.batchStep ?? 700) / speed);
      };
      setTimeout(next, 200 / speed);
    }, resuming ? b.kind : plan ? 'convert' : 'upgrade', again);   // as the engine's snapshot: a resumed batch keeps its own kind
  }
  /** `convert`, `rename` and `make_aiff` after the plan: a batch of its items, or a refusal that still carries the songs
   *  it left out (a job that ends `refused` with `batch` null). `only` "rename": Rename's answer alone. */
  function aiffJob(again: Action, scope: AiffScope, only: 'rename' | undefined, started_by: 'user' | 'make_aiff' | 'cdj_all',
    batchScope: string): JobStart {
    const r = planOf(s, scope, only);
    if ('refused' in r) return fail('refused', r.refused);
    const plan = r.plan;
    const selected = scope.kind === 'tracks';
    const alone = selected && scope.tracks.length === 1;
    const track_id = alone ? scope.tracks[0] : null;
    const left: AiffItemResult[] = plan.skipped.map((l) => ({ track: l.track, action: 'convert', state: 'skipped', reason: l.reason,
      message: l.message, path: null, rekordbox: null }));
    if (!plan.items.length) {
      // a selection says why its songs can't go; a view or the CDJ group what its panel says (`words.aiff_none_text`)
      const words = selected ? (left.length === 1 ? left[0].message! : NONE_CHANGEABLE) : plan.empty_text ?? AIFF_NONE_NOW;
      return startJob('aiff_batch', track_id, (finish) => setTimeout(() => finish(false,
        batchBody(endSong, again, null, 'done', null, [], left, { kind: 'refused', message: words }), 'refused', words),
        200 / speed), 'convert', again);
    }
    return runAiff(again, started_by, [], null, { actions: plan.items.map((i) => [i.track, i.action]), scope: batchScope,
      left, quick: alone, track_id });
  }
  /** Whether undoing the song's step writes rekordbox, so it needs rekordbox closed */
  const undoNeedsClosed = (id: string) => track(id)?.rekordbox_check?.reason === 'repointed' && !!track(id)?.rekordbox_check?.rekordbox;
  const NOTHING_TO_UNDO = 'There is no upgrade to undo for this track.';   // upgrades.NOTHING_TO_UNDO
  /** As `upgrades.undo_blocker` with its words (`upgrades.UNDO_BLOCKED`); null when the step can be undone. */
  const undoBlocker = (t: FakeTrack | undefined): [string, string] | null => {
    if (!t?.rekordbox_check?.undo) return ['nothing_to_undo', NOTHING_TO_UNDO];
    return t.upgrade ? ['newer_waiting', "Another better version is waiting for this track now, so its last step can't be undone."] : null;
  };
  const UNDO_STEP: Record<string, string> = { added_as_new: 'add_new', swapped: 'swap', repointed: 'convert', converted: 'convert',
    renamed: 'rename', placed_missing: 'add_new' };
  function runUndo(kind: string, ids: string[], batch: AiffBatch | null): JobStart {
    return startJob(kind, kind === 'undo_upgrade' && ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() => {
      const results: UndoItem[] = [];
      const needs = ids.some(undoNeedsClosed);
      const body = (notUndone: string | null = null) => ({ batch: batch?.id ?? null, total: ids.length,
        undone: results.filter((r) => r.state === 'undone').length, refused: results.filter((r) => r.state === 'refused').length,
        failed: 0, results, recovered: [] as [string, boolean][], not_undone_text: notUndone });
      if (s.rekordbox_running && needs) {
        for (const id of ids) results.push({ track: id, state: 'waiting', reason: 'rekordbox_open', message: 'Not undone yet. Nothing was changed.' });
        return finish(false, body(), 'rekordbox_open', 'Quit rekordbox to undo: Discjockey points your rekordbox track back at your old file only while rekordbox is closed.');
      }
      const undone: (string | undefined)[] = [];   // the checks' reasons of the tracks put back (views.undone_words)
      for (const id of ids) {
        const t = track(id);
        const before = t?.rekordbox_check?.undo;
        const refuse = s.undoRefuse?.[id];
        if (refuse) { results.push({ track: id, state: 'refused', reason: 'changed', message: refuse }); continue; }
        const was = t?.rekordbox_check?.reason;
        if (!t || !before || t.upgrade) {
          // as `upgrades.undo` refuses: nothing to undo, or a newer version waits
          const step = was === 'converted' ? 'conversion' : was === 'renamed' ? 'clean-name change' : 'upgrade';
          results.push({ track: id, state: 'refused', reason: null, message: before
            ? `Another better version is waiting for this track now, so the ${step} can't be undone. Nothing was changed.`
            : NOTHING_TO_UNDO });
          continue;
        }
        Object.assign(t, before);
        undone.push(was);
        results.push({ track: id, state: 'undone', reason: null, message: 'the old file is back; the new version waits again' });
        const item = aiff.flatMap((x) => x.items).filter((i) => i.track === id && i.state === 'done').at(-1);
        if (item) item.state = 'undone';
      }
      const left = notUndoneText(results.filter((r) => r.state === 'refused')
        .map((r) => (track(r.track) ? songName(track(r.track)) : r.track)));
      if (ids.length && !results.some((r) => r.state === 'undone')) {
        return finish(false, body(left), 'refused', ids.length === 1 ? results[0].message : 'None of these could be undone.');
      }
      const words = undoneWords(undone);
      finish(true, { ...body(left), ...(words ? { words } : {}) });
    }, 600 / speed));
  }
  const media = (t: FakeTrack, which: Which) => toneUrl(which === 'upgrade' ? Math.min(t.duration_s, 90)
    : Math.min(t.duration_s, 120), which === 'upgrade' ? 330 : 196 + (Math.abs(hash(t.track_id)) % 6) * 22);

  /** A short synthetic download for use_candidate / use_link (SourceChosen, Progress ×4, Checked, convert). */
  function syntheticDownload(t: FakeTrack, source: string, title: string, done: () => void) {
    const total = 9_400_000;
    const evs: HubEvent[] = [
      { type: 'SourceChosen', track_id: t.track_id, source, query_kind: 'chosen', title, duration_s: t.duration_s },
      { type: 'StepChanged', track_id: t.track_id, step: 'download' },
      // the tick is 700 ms of the fake's clock: the rest of the parts takes that long each, said from the second on
      ...[1, 2, 3, 4].map((k) => ({ type: 'Progress', track_id: t.track_id, step: 'download', done: (total * k) / 4,
        total, unit: 'bytes', left_text: k === 1 || k === 4 ? null : secondsLeftText((4 - k) * 0.7) }) as HubEvent),
      { type: 'StepChanged', track_id: t.track_id, step: 'check' },
      { type: 'Checked', track_id: t.track_id, file_duration_s: t.duration_s, track_duration_s: t.duration_s,
        codec: source === 'qobuz' ? 'flac' : 'aac', ok: true },
      { type: 'StepChanged', track_id: t.track_id, step: 'convert' },
      { type: 'Progress', track_id: t.track_id, step: 'convert', done: t.duration_s, total: t.duration_s,
        unit: 'seconds' },
      { type: 'StepChanged', track_id: t.track_id, step: 'analyse' },
    ];
    let i = 0;
    const tick = () => {
      if (i >= evs.length) return done();
      const e = evs[i++];
      emit(withWords(e));
      setTimeout(tick, (e.type === 'Progress' ? 700 : 200) / speed);
    };
    tick();
  }

  /** The recorded sync with Auto-upgrade's last phase before its end (nothing extra when the switch is off). */
  function autoSync(): { events?: HubEvent[]; phase?: PhasePlan; phaseFrom?: number } {
    const phase = planPhase(s, (aiff.at(-1)?.id ?? 0) + 1);
    if (!phase) return {};
    const { events, at } = withPhase(STREAMS.sync, phaseEvents(phase));
    return { events, phase, phaseFrom: at };
  }
  function startReplay(from: number, opts2: { events?: HubEvent[]; crashAfter?: number | null; freeze?: number | null;
    preRun?: number; phase?: PhasePlan | null; phaseFrom?: number | null } = {}): JobStart {
    if (s.console_running) return consoleRefusal();
    if (job?.running) return fail('busy', MSG.busy);
    const id = newJobId();
    const events = opts2.events ?? STREAMS.sync;
    job = new JobRecord(id, 'sync', null, isoLocal(new Date()));
    const rid = runId(new Date());
    const path = reportPath(rid);
    const me = job;
    if (opts2.preRun) {
      // a sync already running at load: record the first lines silently (job_status shows them), then continue
      for (let i = from - 1; i < opts2.preRun; i++) me.record(rewrite(events[i], id, path));
    }
    const rp: Replay = new Replay({ events, from: opts2.preRun ? opts2.preRun + 1 : from, jobId: id, speed,
      freeze: opts2.freeze ?? opts.freeze ?? null, onFreeze: opts.onFreeze, reportPath: path, emit, crashAfter: opts2.crashAfter ?? null,
      phaseFrom: opts2.phaseFrom ?? null,
      onDone: () => { me.running = false; me.stopping = false; replay = null; afterSync(rid, me, opts2.phase ?? null, rp.phaseReached); } });
    replay = rp;
    rp.start();
    return { ok: true, job_id: id };
  }
  /** What a sync does once its plan and ticks are checked: the fake's scenarios (errors, a missing Qobuz login, nothing ticked). */
  function startedSync(selected: string[]): JobStart {
    if (s.errors) {
      s.syncStarts++;
      if (s.syncStarts % 2 === 1) {
        return startJob('sync', null, (finish) => setTimeout(() => finish(false, null, 'login_expired',
          'Your Spotify login has expired. Log in again in setup.'), 600 / speed));
      }
      return startReplay(SYNC_START_LINE, { crashAfter: SYNC_LINES.crash });
    }
    if (s.syncNeedsQobuz) {
      // a Qobuz line, no Qobuz login: the sync is refused at its start and says which service (JobFinished.service)
      return startJob('sync', null, (finish) => setTimeout(() => finish(false, null, 'not_set_up',
        notConnected('qobuz'), 'qobuz'), 600 / speed));
    }
    if (!selected.length) {
      return startJob('sync', null, (finish) => setTimeout(() => finish(true, { exit_code: 0, report: '',
        actions: 0, new_since_plan: [] }), 300 / speed));
    }
    return startReplay(SYNC_START_LINE, autoSync());
  }
  /** After a replayed sync: its run is in the reports, and the plan is derived from the sync's own stored read and
   *  what the run left (`HubApi._plan`), so what the run did is not offered again. */
  function afterSync(rid: string, rec: JobRecord, plan: PhasePlan | null = null, phaseReached = false) {
    const results = rec.results.map((e) => e.result as Result);
    const done = new Set(results.filter((r) => r.track_id && r.section !== 'queued' && r.section !== 'errors')
      .map((r) => r.track_id));
    s.read_status = { ...s.read_status, lines_changed: false, read_at: rec.started, minutes_ago: 0 };
    lastRead += 1;
    noteRead();
    s.newTracks = s.newTracks.filter((t) => t.track_id === 't5' || !done.has(t.track_id));
    const run = rec.last.RunFinished;
    if (!run) return;
    const started = new Date(rec.started);
    const phase = endPhase(rec, plan, phaseReached, started);
    if (phase) {
      // the sync's own check parked these a moment ago (`upgrade_ready`); the phase's row replaces it (auto_upgrade._file)
      const filed = new Set(phase.results.map((r) => r.track_id));
      results.splice(0, results.length, ...results.filter((r) => !(r.section === 'upgrade_ready' && filed.has(r.track_id))), ...phase.results);
    }
    s.runs.unshift(runDetail(rid, started, Math.round((Date.now() - started.getTime()) / 1000), run.exit_code,
      results, s.tracks.filter((t) => t.upgrade).length, phase?.block ?? null));
    const t5 = s.newTracks.find((t) => t.track_id === 't5');
    if (t5 && results.some((r) => r.track_id === 't5' && r.section === 'new_not_lossless')) {
      s.newTracks = s.newTracks.filter((t) => t.track_id !== 't5');
      s.tracks.push({ ...t5, status: 'not_lossless', cutoff_hz: 20000, source: 'youtube_music', codec: 'aac',
        in_playlists: true, hidden: false, added: isoLocal(new Date()), cover: 2, isrc: null, playlists: [t5.folder],
        upgrade: null, rekordbox_check: null, other: null, next_try_days: null, rejected_sources: [] });
    }
  }

  /** The sync's last phase, done when the sync ends (the fake works its outcome out at the start, `planPhase`): the upgrades
   *  go in as one batch (`apply`, the batch record "started by the sync"), the tracks that waited or were refused get their
   *  marks, and the rows join the run's results and block. A Stop in the phase ends the batch: the rest were not reached.
   *  Null: the switch was off, or the run never got to the phase (Stop or a crash came first). */
  function endPhase(rec: JobRecord, plan: PhasePlan | null, reached: boolean, started: Date) {
    if (!plan || !reached) return null;
    const stopped = rec.last.RunFinished?.exit_code === 130;
    const progress = rec.last.BatchProgress as Extract<HubEvent, { type: 'BatchProgress' }> | undefined;
    // the track in work when Stop came finishes; the batch had not begun without a first BatchProgress
    const handled = Math.min(plan.order.length, progress ? progress.done + (progress.track_id ? 1 : 0) : 0);
    const rows = stopped && plan.batch !== null ? stopRows(plan, handled) : plan.rows;
    const byId = new Map(rows.map((r) => [r.track, r]));
    if (plan.batch !== null) {
      const items: AiffBatch['items'] = plan.order.map((id) => {
        const r = byId.get(id)!;
        return { track: id, action: r.action ?? 'same_track', state: r.state === 'done' ? 'done' : 'skipped', reason: r.state === 'done' ? null : r.reason,
          message: r.message, path: null, rekordbox: null };
      });
      const atRekordbox = rows.some((r) => r.reason === 'rekordbox_open');
      // batches.end_auto closes the batch `done` whatever cut it short, with no stop reason: To-do never offers Resume
      // batches.start: `auto_upgrade` with the switch on, `download_again` with it off (the placements alone then)
      aiff.push({ id: plan.batch, state: 'done', stop_reason: null, started_by: autoOn(s) ? 'auto_upgrade' : 'download_again', kind: 'upgrade', scope: 'sync', left: [], items });
      if (atRekordbox) s.rekordbox_running = true;   // it was opened mid-phase and is still open
    }
    for (const r of rows) {
      const t = track(r.track);
      if (!t?.upgrade) continue;
      if (r.state === 'done') {
        if (r.action === 'place') place(t, plan.batch); else apply(t, 'same_track', plan.batch);
        const item = aiff.find((b) => b.id === plan.batch)?.items.find((i) => i.track === r.track);
        if (item) item.path = pathOf(t) ?? null;
        continue;
      }
      t.upgrade.auto_refused = null; t.upgrade.auto_waits = false;   // tried now: what was recorded before is out of date
      if (r.state === 'refused' && r.reason && r.reason in AUTO_REFUSED_WORDS) markRefused(s, t, r.reason as keyof typeof AUTO_REFUSED_WORDS);
      if (r.state === 'waiting' && r.reason === 'rekordbox_open') markWaiting(t);
    }
    // the way a batch leaves its tracks: no Resume is offered for it (nothing stays planned)
    return { results: phaseResults(rows, track), block: autoBlock(plan, rows, stopped && plan.batch !== null, plan.batch === null ? null : backupId(started)) };
  }

  // ---------- the contract ----------
  // add_playlist's answer for a pasted link; what it finds is kept (`found`), as the engine keeps each read's info
  // (hub/api.py `_infos`), so a playlist saved right after it lists with its name, owner and tracks, not "not read yet"
  const found = new Map<string, PlaylistInfo>();
  // a short link or "you/likes" is expanded first (the real engine: sources.expand); here to the sample set / likes
  const expanded = (url: string) => (url ?? '').trim().replace(/^https?:\/\/on\.soundcloud\.com\/\w+\/?$/i, SOUNDCLOUD_SET_LINK)
    .replace(/^(https?:\/\/(?:www\.)?soundcloud\.com\/)you\/likes\/?$/i, '$1example-dj/likes');
  async function findPlaylist(url: string) {
    const block = networkBlock();
    if (block) return block;
    const q = /open\.qobuz\.com\/playlist\/(\d+)/.exec(url ?? '');
    if (q) {
      if (s.qobuzNotConnected) {
        return fail('not_set_up', notConnected('qobuz'), 'qobuz');
      }
      if (s.qobuzUnreadable) return later(700, () => fail('playlist_unreadable', QOBUZ_UNREADABLE, 'qobuz'));
      const name = `Qobuz playlist ${q[1].slice(-4)}`;
      return later(700, () => ok({ playlist_id: `qobuz:${q[1]}`, service: 'qobuz' as const, service_name: 'Qobuz',
        link: `https://open.qobuz.com/playlist/${q[1]}`,
        info: { name, owner_name: 'Example Curator', yours: false, collaborative: false, readable: true,
          image_url: null, track_count: 18, hint: hintOf('qobuz') }, tracks: 18, readable: true,
        suggested_folder: name.replace(/\W+/g, '_'), hint: null }));
    }
    const pasted = expanded(url);
    const sc = /^https?:\/\/(?:www\.)?soundcloud\.com\/([\w-]+(?:\/(?:sets\/[\w-]+(?:\/s-\w+)?|likes))?)\/?$/i.exec(pasted);
    if (sc) {
      if (s.soundcloudUnreadable) return later(700, () => fail('playlist_unreadable', SOUNDCLOUD_UNREADABLE, 'soundcloud'));
      const link = `https://soundcloud.com/${sc[1].toLowerCase()}`;
      const likes = /\/likes$/.test(link);
      const name = likes ? "Example DJ's likes" : 'Example Set';
      return later(700, () => ok({ playlist_id: playlistRef(link)!, service: 'soundcloud' as const,
        service_name: 'SoundCloud', link,
        info: { name, owner_name: likes ? '' : 'Example Label', yours: false, collaborative: false,
          readable: true, image_url: null, track_count: likes ? null : 12, hint: hintOf('soundcloud') },
        tracks: 12, readable: true, suggested_folder: name.replace(/\W+/g, '_'), hint: null }));
    }
    const yt = /^https?:\/\/(?:music\.|www\.|m\.)?youtube\.com\/(?:playlist|watch)\?(?:[^#]*&)?list=([\w-]+)/i.exec((url ?? '').trim());
    if (yt && isLikedLink(url ?? '')) {
      // Liked music signs in, so it is a choice in Settings (the engine decides before any request)
      if (!likedOn(s)) return fail('setting_off', LIKED_OFF, 'youtube_music', LIKED_SETTING);
      return later(700, () => ok({ playlist_id: 'youtube_music:LM', service: 'youtube_music' as const,
        service_name: 'YouTube Music', link: LIKED_LINK,
        info: { name: 'Liked music', owner_name: 'You', yours: true, collaborative: false, readable: true,
          image_url: null, track_count: 312, hint: hintOf('youtube_music') },
        tracks: 312, readable: true, suggested_folder: LIKED_FOLDER, hint: null }));
    }
    if (yt) {
      if (s.youtubeMixRefused || /^RD(?!CLAK5uy_)/.test(yt[1])) {
        return fail('playlist_unreadable', YOUTUBE_MIX_REFUSED, 'youtube_music');
      }
      const link = `https://music.youtube.com/playlist?list=${yt[1]}`;
      return later(700, () => ok({ playlist_id: `youtube_music:${yt[1]}`, service: 'youtube_music' as const,
        service_name: 'YouTube Music', link,
        info: { name: 'Example Warm-up', owner_name: 'Example Channel', yours: false, collaborative: false,
          readable: true, image_url: null, track_count: 20, hint: hintOf('youtube_music') },
        tracks: 20, readable: true, suggested_folder: 'Example_Warm_up', hint: null }));
    }
    const m = /open\.spotify\.com\/playlist\/([A-Za-z0-9]+)/.exec(url ?? '');
    if (!m) return fail('refused', LINK_REFUSED);
    const id = m[1];
    const readable = !/private|follow/i.test(id);
    const name = `Name of ${id.slice(0, 4)}`;
    const link = `https://open.spotify.com/playlist/${id}`;
    return later(700, () => ok({ playlist_id: playlistRef(link) ?? id, service: serviceOfLink(link),
      service_name: SERVICE_NAME[serviceOfLink(link)], link,
      info: { name, owner_name: readable ? 'DJ One' : 'Someone else', yours: readable, collaborative: false, readable,
        image_url: null, track_count: readable ? 24 : 0, hint: hintOf('spotify') }, tracks: readable ? 24 : 0, readable,
      suggested_folder: name.replace(/\W+/g, '_'), hint: readable ? null : hintOf('spotify') }));
  }

  const h: Handlers = {
    async dashboard() {
      const inPl = s.tracks.filter((t) => t.in_playlists);
      const lossless = inPl.filter((t) => qualityOf(t) === 'lossless').length;
      const p = preview();
      const hour = new Date().getHours();
      return ok({
        greeting: hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening',
        read_status: readStatus(s),
        tiles: { lossless: { share: inPl.length ? round4(lossless / inPl.length) : null, lossless, total: inPl.length,
          by_quality: byQuality(inPl) }, qobuz_today: budget(s), still_to_load: stillToLoad(),
          account_today: cards(s).find((c) => c.set_up) ?? null },
        ready: s.previewRead ? { counts: p.counts, actions: p.actions, ...dashboardEstimate(p.estimate) } : null,
        needs_you: { upgrades: inPl.filter((t) => t.upgrade).length,
          upgrades_text: upgradesReady(inPl.filter((t) => t.upgrade).length),
          swappable: inPl.filter((t) => t.upgrade?.swap_safe).length,
          not_found: inPl.filter((t) => qualityOf(t) === 'missing' && !t.hidden).length,
          weak: inPl.filter((t) => qualityOf(t) === 'weak' && !t.hidden).length },
        folders: s.playlists.map((pl) => {
          const ts = s.tracks.filter((t) => t.in_playlists && t.folder === pl.folder);
          return { folder: pl.folder, tracks: ts.length, by_quality: byQuality(ts),
            lossless_share: ts.length ? round4(ts.filter((t) => qualityOf(t) === 'lossless').length / ts.length) : null };
        }),
        folders_text: playlistsCount(s.playlists.length),
        last_runs: s.runs.slice(0, 30).map(summary), has_more_runs: s.runs.length > 30,
        next_checks: p.counts.weekly_checks,
        empty: !setupOf(s).complete ? 'not_set_up' : !s.playlists.length ? 'no_playlists' : null,
      });
    },
    async sidebar() {
      return ok(sidebarOf(s, todoView('all', false).chips.all, cards(s).some((c) => c.new_warnings > 0 || c.paused)));
    },
    async sync_preview() {
      const p = preview();
      const status = readStatus(s);
      if (!s.previewRead) return ok({ read_status: status, counts: null, groups: [], estimate: null, never: [],
        folders: [], in_playlists: null, ambiguous: [], dropped: [], notes: [], waiting_answers: 0, deferred_checks: 0,
        collections_text: {},
        waiting_answers_text: null, deferred_checks_text: null,
        auto_read_due: autoReadDue(status, 'no_preview', syncRunning()), empty: 'no_preview' as const, collections: {}, auto_upgrade: null, read_id: null, plan_id: null, presets: [],
        default_how_many: null, search: null, sections: [], kinds: [], weekly_kinds: [], scope_tracks: 0,
        left_out_text: null, left_out_where_text: null, limits_text: null, never_text: null, dropped_text: null,
        ambiguous_text: null, notes_text: null, up_to_date_text: null,
        scope_text: '' });  // like views.sync_preview: never not_set_up
      // each row's collections, as views._members gives them (issue 37)
      const m = membersOf(s, sidebarOf(s, 0, false));
      for (const a of [...p.groups.flatMap((g) => g.actions), ...p.never]) a.in = m.of(a);
      // the ids, the plan's id, the "how many" presets, the sections, each row's section and the words, as the engine
      // gives them
      const empty = p.actions ? null : 'up_to_date' as const;
      const lists = { ambiguous: [], dropped: [], notes: [], empty };
      const plan = numberPlan({ ...p, ...lists, collections: m.names }, s.scope, moneys(s));
      knowPlan(plan.plan_id!, p.groups.flatMap((g) => g.actions), plan.sections);
      return ok({ read_status: status, auto_read_due: autoReadDue(status, empty, syncRunning()), counts: p.counts, groups: p.groups, estimate: p.estimate, never: p.never,
        collections: m.names, ...plan,
        folders: p.folders, in_playlists: p.in_playlists, ...lists,
        waiting_answers: s.imp.questions.length, waiting_answers_text: waitingAnswersText(s.imp.questions.length),
        deferred_checks: s.imp.deferred, deferred_checks_text: deferredChecksText(s.imp.deferred),
        auto_upgrade: autoPreview(s, autoReady(), placeTracks(s)),
        read_id: readId(), search: null });
    },
    async sync_outlook(plan_id, selected) {
      // the engine plans again for another id; the fake's window has always read the plan it asks about
      if (!shownPlan || plan_id !== shownPlan.id) return fail('refused', 'That plan is out of date, so nothing was done.');
      return unknownId(plan_id, selected)
        ?? ok(syncOutlook([...shownPlan.rows.values()], selected, shownPlan.money, shownPlan.sections));
    },
    async refresh(auto = false) {
      if (auto && s.read_status.auto_read) return fail('refused', AUTO_READ_DONE);
      // jobs.start_refresh: its own read first, then a sync of any process
      if (refreshJob) return fail('busy', 'Your playlists are being read already.');
      if (syncRunning()) return fail('busy', SYNC_READING);
      // only a service playlists.txt uses must be logged in (plan stage 3, D1)
      const off = readStatus(s).services.find((x) => !x.connected);
      if (off) return fail('not_set_up', notConnected(off.service), off.service);
      const id = newJobId();
      s.read_status = { ...s.read_status, reading: true, auto_read: s.read_status.auto_read || auto };
      const [, msg] = STREAMS.sync;
      const folders = s.playlists.filter((p) => p.enabled).map((p) => p.folder);
      const reads = folders.map((folder, i) => setTimeout(() => {
        if (refreshJob?.id === id) emit(withWords({ type: 'ReadingPlaylist', index: i + 1, total: folders.length, folder }));
      }, (100 + (i * 2300) / Math.max(1, folders.length)) / speed));
      setTimeout(() => {
        emit({ type: 'JobStarted', job_id: id, kind: 'refresh', track_id: null, batch_kind: null });
        emit(msg);
      }, 0);
      refreshJob = { id, timer: setTimeout(() => {
        reads.forEach(clearTimeout);
        refreshJob = null;
        if (s.offline) {
          s.read_status = { ...s.read_status, reading: false };
          emit(jobFinished({ job_id: id, kind: 'refresh', ok: false, problem: 'offline', message: MSG.offline,
            result: null, service: null }));
          return;
        }
        s.read_status = { ...readOk(0), auto_read: s.read_status.auto_read }; s.previewRead = true;
        lastRead += 1;
        noteRead();
        emit(jobFinished({ job_id: id, kind: 'refresh', ok: true, problem: null, message: '',
          result: { actions: preview().actions, read_id: `read:${lastRead}` }, service: null }));
      }, 2500 / speed) };
      return ok({ job_id: id });
    },
    async stop_refresh() {
      if (!refreshJob) return ok({ stopped: false });
      clearTimeout(refreshJob.timer);
      const id = refreshJob.id;
      refreshJob = null;
      s.read_status = { ...s.read_status, reading: false };
      emit(jobFinished({ job_id: id, kind: 'refresh', ok: false, problem: 'stopped',
        message: STOPPED, result: null, service: null }));
      return ok({ stopped: true });
    },
    async job_status() {
      if (!lastSync && s.lastSyncRows) {   // the scenario's started sync (the running job): its ticked rows by the plan's ids, as the registry has them
        const p = preview();
        const plan = numberPlan(p, s.scope, moneys(s));
        const rows = p.groups.flatMap((g) => g.actions).filter((a) => s.lastSyncRows!.some((r) => r.kind === a.kind && r.track_id === a.track_id));
        lastSync = { job: job?.id ?? 'job:00000000', args: { plan_id: plan.plan_id!, selected: rows.map((a) => a.id) }, ended: null };
      }
      const last = lastSync && { job: lastSync.job, args: lastSync.args,
        ended: (lastSync.job === TERMINAL_JOB ? terminal?.status !== 'done' : job?.id === lastSync.job && job.running)
          ? null : (lastSync.ended ??= isoLocal(new Date())) };
      return ok({ job: job ? job.snapshot() : null, refresh_running: !!refreshJob, console_running: s.console_running,
        console: consoleHolder(s), blocks: tellBlocks(),
        read_status: readStatus(s), last_sync: last ?? null, sign_in: signIn ? signIn.snapshot() : null });
    },
    async job_events(job_id: string, after = 0) {
      if (job_id !== TERMINAL_JOB) return noSuchJob(job_id);
      return ok(terminalJob().read(Math.max(0, after)));
    },
    async library(view: LibraryView, key: string | null, query: string, filter: LibraryFilter, sort: LibrarySort | null) {
      const r = libraryOf(s, view, key, query, filter, sort);
      if ('refused' in r) return fail('refused', r.refused);
      const lib = { ...r, aiff_stopped: stoppedBatch('library:') };
      return ok({ ...lib, actions: libraryActions(lib) });
    },
    async track(track_id: string) {
      const t = track(track_id);
      if (!t) return fail('changed', TRACK_GONE);
      const q = qualityOf(t);
      const query = `${t.artist} ${t.title}`.replace(/ /g, '+');
      const link = fakeLink(t);
      // the engine drops the source's link when it is the song's own page (a YouTube Music playlist's own upload)
      const sourceUrl = t.source === 'youtube' ? 'https://www.youtube.com/watch?v=abcdefghijk'
        : t.source === 'youtube_music' ? (t.how === 'upload' ? link.url : 'https://music.youtube.com/watch?v=abcdefghijk')
          : t.source === 'soundcloud' ? null   // as the engine: a SoundCloud id is a number, no page link
            : t.source === 'qobuz' ? 'https://open.qobuz.com/track/112233' : null;
      const playlists = songPlaylists(s, t.track_id);
      const asked = new Set(s.imp.questions.map((x) => x.song_key));
      const { wait, wait_mark } = detailWait(s, t, asked);
      const next = wait === 'waiting' ? null : nextDue(t, q, s.now);   // a song that waits isn't looked for
      const cutoff = cutoffOf({ status: t.status, cutoff_hz: t.cutoff_hz, unchecked: t.unchecked, path: pathOf(t) });
      const detail = {
        ...trackRow(t), sound_checked: !t.unchecked, file_state: todoFileState(t), wait_mark, place: trackPlace(s, t), isrc: t.isrc,
        playlists, in_playlist_count: playlists?.length ?? null, quality_line: qualityLine(t), format_line: fileFormatLine(t),
        source_format_line: sourceFormatLine(t), source_how: sourceHowOf(t),
        source_full: q === 'missing' ? null : sourceFull(t),
        source_url: sourceUrl === link.url ? null : sourceUrl,
        track_link: link,
        next_qobuz_check: next, next_qobuz_check_text: nextTryText(next, dateOnly(s.now)),
        rejected_sources: [...t.rejected_sources],
        buy_links: { beatport: `https://www.beatport.com/search?q=${query}`, bandcamp: `https://bandcamp.com/search?q=${query}` },
        free_downloads: q === 'lossless' ? [] : [...(t.free_downloads ?? [])],
        bought_name: boughtName({ path: pathOf(t), folder: t.folder, artist: t.artist, title: t.title }),
        bought_name_text: boughtNameText({ path: pathOf(t), folder: t.folder, artist: t.artist, title: t.title }),
        audio_url: q === 'missing' || !fileThere(t) ? null : media(t, 'current'),
        upgrade: t.upgrade ? withWays({ ...t.upgrade, audio_url: media(t, 'upgrade'), ...rbOf(t), ...autoMarks(t) }, t.track_id) : null,
        aiff: aiffCard(fileAnswer(s, t), s.rekordbox_state ?? 'ready', !!s.rekordbox_running),
        cutoff, cutoff_text: cutoffText(cutoff), missing: missingDetail(s, t),
      };
      const decision = trackDecision(todoView('all', true).groups.flatMap((g) => g.items), detail, dateOnly(s.now));
      const full = { ...detail, decision, in_todo: inTodo(t.track_id, t, asked, s.never), ...trackWords(detail) };
      // views.own_group: the CDJ group for an own file the CDJs play badly (cdjMembers leaves out what a question or a
      // duplicate group holds, as To-do does), else its state's
      const group = cdjMembers(s, true).has(t.track_id) ? 'cdj' : todoListed(t, asked, s.never) ? todoGroup(t) : null;
      return ok({ track: { ...full, actions: trackActions(full, group, s.rekordbox_state ?? 'ready', !!s.rekordbox_running) } });
    },
    // the engine answers bad_args for a filter that is no group; the window sends only TodoFilter keys
    async todo(filter: TodoFilter | TodoFilter[], show_hidden: boolean) { return ok(todoView(filter, show_hidden)); },
    async playlists() {
      const overlaps = s.tracks.filter((t) => t.playlists.length > 1).map((t) => {
        const r = trackRow(t);
        const track = { track_id: t.track_id, artist: t.artist, title: t.title, cover_url: r.cover_url,
          downloaded: r.quality !== 'missing', quality: r.quality, quality_label: r.quality_label,
          never: s.never.includes(t.track_id) };
        return { ...track, ...playlistTrackMarks(track), folders: [...t.playlists],
          lands_in: s.playlists.find((p) => t.playlists.includes(p.folder))?.folder ?? t.folder };
      });
      const rows = playlistRows(s);
      return ok({ version: versionHash(), problem: null, rows, overlaps, overlap_count: overlaps.length,
        overlap_unit: overlapUnit(overlaps.length), overlap_text: overlapText(overlaps.length),
        overlap_cards: overlapCards(overlaps, rows), rows_text: playlistsCount(rows.length),
        tidy: { waiting: rows.length ? tidyWaiting(s) : 0, blocked: !rows.length, blocked_text: rows.length ? null : TIDY_NO_PLAYLISTS },
        empty: s.playlists.length ? null : 'no_playlists' as const });
    },
    async limits(service: Service) {
      if (!SERVICES.includes(service)) return fail('refused', 'service must be one of qobuz, youtube, soundcloud');
      return ok(limitsOf(s, service, stillToLoad().count));
    },
    async limits_what_if(service: Service, limit: number, extra_today: number) {
      if (!serviceOf(s, service)) return fail('refused', `Set up ${NAMES[service]} first.`);
      if (!(limit >= 1 && limit <= 500)) return fail('refused', 'The daily limit is between 1 and 500.');
      return ok(whatIfOf(s, service, limit, extra_today ?? 0, stillToLoad().count));
    },
    async runs(since?: string | null) {
      // like the hub: only the runs that started at or after `since`; a run whose time cannot be read is kept
      const from = since ? new Date(since).getTime() : NaN;
      const kept = s.runs.filter((r) => Number.isNaN(from) || !(new Date(r.started).getTime() < from));
      return ok({ runs: kept.map(summary) });
    },
    async run(run_id: string) {
      // like the hub: `report:<stamp>` is the stamp, `last` the newest report
      const stamp = run_id.startsWith('report:') ? run_id.slice('report:'.length) : run_id;
      const r = stamp === 'last' ? [...s.runs].sort((x, y) => (x.run_id < y.run_id ? 1 : -1))[0] : s.runs.find((x) => x.run_id === stamp);
      if (!r) return fail('refused', stamp === 'last' ? 'There is no run report yet.' : 'That run report is not there any more.');
      // like the hub: each row shown one by one gets its badge and cover; the playlist folders in their order
      const shown = (x: Result) => x.track_id && x.section !== 'queued'
        ? { ...x, badge: resultBadge(x), cover_url: coverUri(track(x.track_id)?.cover ?? null) } : x;
      const sections = Object.fromEntries(Object.entries(r.sections).map(([k, v]) => [k, v.map(shown)]));
      const order = folderList(s).map((f) => f.folder);
      // like the hub: a folder of the music folder is there to be opened when a file sits in it
      const { lists, rest } = endLists(r.results, r.auto_upgrade, order,
        (path) => s.tracks.some((t) => pathOf(t)?.startsWith(`${path}/`)));
      const { results: _filed, ...held } = r;
      const asked = new Set(s.imp.questions.map((x) => x.song_key));
      const phase = new Map((r.auto_upgrade?.results ?? []).map((x) => [x.track, x]));
      const endRow = (part: string, x: Result) => {
        const row = shown(x);
        const t = track(row.track_id!) ?? null;
        return { ...row, detail_text: endDetail(part, row, phase.get(row.track_id!) ?? null, !!t && !t.fileGone && !!pathOf(t)),
          act_text: endButton(part, row, (p) => (p === 'rekordbox' ? !!t?.rekordbox_check : inTodo(row.track_id!, t, asked, s.never))) };
      };
      // like the hub: To-do's Upgrade ready songs, and whether this is still the newest run (the fake files syncs only)
      const ready = s.tracks.filter((t) => !t.hidden && todoListed(t, asked, s.never) && todoGroup(t) === 'upgrade_ready').length;
      const notes = endNotes(r.results, r.auto_upgrade, ready, !s.runs.some((x) => x.run_id > r.run_id), r.end.state === 'stopped');
      return ok({ run: { ...held, when_text: runWhenNow(r.started), sync_rest: syncRest(r, s.runs), notes, sections,
        needs_you: r.needs_you.map(shown), queued: r.sections.queued?.length ?? 0, folder_order: order, rest,
        lists: lists.map((l) => ({ ...l, parts: l.parts.map((p) => ({ ...p,
          rows: p.rows.map((x) => endRow(l.key === 'auto_upgrade' ? p.key : l.key, x)) })) })) } });
    },
    async spectrum(track_id: string, which: Which) {
      const t = track(track_id);
      if (!t) return fail('changed', TRACK_GONE);
      // api._file_of: the file asked for (the current one, or the parked upgrade's) is not on the disk
      if (t.status === 'missing' || !fileThere(t) || (which === 'upgrade' && !t.upgrade)) return fail('refused', FILE_NOT_THERE);
      return later(350, () => ok({ spectrum: fakeSpectrum(which === 'upgrade' ? null : t.cutoff_hz,
        Math.abs(hash(t.track_id)), t.duration_s, which) }));
    },
    async setup_status() {
      const status = (a: FakeAccount | null) => a && { browser: a.browser, browser_name: BROWSER_NAMES[a.browser],
        daily_limit: a.limit, profile: a.profile ?? null, profile_name: a.profileName ?? null,
        last_check: a.lastCheck ?? null };
      const { imports, existing, spotify, steps, next_step, complete } = setupOf(s);
      const facts = { ...s.setup, music: { ...s.setup.music }, tools: { ...s.setup.tools } };
      const card = setupSpotifyCard(spotify.state, s.setup.spotify_skipped);
      const reports = s.setup.music.state === 'ok' ? s.runs.length : 0;  // no music folder: the engine counts no report
      return ok({ ...facts, music: musicStatus(s.setup.music, FAKE_HOME), ...settingsRows({ ...facts, youtube_music: likedStatus(s) }, downloads(s), spotify,
        { ...s.appUpdate }, reports, FAKE_HOME), qobuz_skipped: s.qobuzSkipped,
        steps, next_step, complete,
        spotify_tone: card.tone, spotify_can_skip: card.can_skip,
        spotify_parts: setupSpotifyParts(spotify.state, spotify.user), spotify,
        reports_text: reportsText(reports),
        existing, import_folders: imports, import_skipped: s.imp.skipped,
        qobuz_last_check: s.qobuzLastCheck ?? null,
        spotify_user: s.setup.spotify_login ? s.spotifyUser ?? 'DJ One' : null,
        accounts: { youtube: status(s.accounts.youtube), soundcloud: status(s.accounts.soundcloud) },
        youtube_music: likedStatus(s) });
    },
    async rekordbox_status() {
      const st = rekordboxStatus(s);
      return ok({ ...st, state_text: REKORDBOX_STATE_TEXT[st.state], problem: null, problem_text: null, version: null,
        library: null, db_version: null, modified_at: null, size: null });
    },
    async downloads_view() {
      return ok({ downloads: downloads(s), spotify: spotifyView(s) });
    },
    async find_logins(service: 'youtube' | 'soundcloud') {
      if (!['youtube', 'soundcloud'].includes(service)) return fail('refused', 'service must be one of youtube, soundcloud');
      return later(250, () => ok(withOffers(service, (s.browsers?.[service] ?? defaultBrowsers()).map((b) => ({ ...b,
        profiles: b.profiles.map((p) => ({ ...p })) })).sort(browserOrder))));
    },
    async account_sign_in(service: 'youtube' | 'soundcloud', browser: Browser, profile: string | null = null) {
      if (!['youtube', 'soundcloud'].includes(service)) return fail('refused', 'service must be one of youtube, soundcloud');
      if (syncRunning()) return fail('sync_running', MSG.sync_running);
      if (signIn?.running) return fail('busy', 'A sign-in is already waiting for the browser.');
      const b = (s.browsers?.[service] ?? defaultBrowsers()).find((x) => x.id === browser);
      if (!b) return fail('refused', `${BROWSER_NAMES[browser]} isn't installed on this Mac.`);
      const id = newJobId();
      const me = signIn = new JobRecord(id, 'account_sign_in', null, isoLocal(new Date()));
      const send = (e: HubEvent) => { if (me.running) me.record(e); publish(e); };
      const timers: ReturnType<typeof setTimeout>[] = [];
      const end = (good: boolean, result: unknown, problem: ProblemKind | null, message: string) => {
        if (!me.running) return;
        timers.forEach(clearTimeout);
        send(jobFinished({ job_id: id, kind: 'account_sign_in', ok: good, problem, message,
          result: good ? result : null, service: null }));
        signInStop = null;
      };
      signInStop = () => end(false, null, 'stopped', STOPPED);
      timers.push(setTimeout(() => {
        send({ type: 'JobStarted', job_id: id, kind: 'account_sign_in', track_id: null, batch_kind: null });
        if (b.problem === 'no_access') {
          end(false, null, 'failed', accountCheck(service, 'safari').message);
          return;
        }
        send(signInPhase(service, 'waiting', browser));
        if (s.signInWaits) return;
        if (s.signInTimesOut) {
          timers.push(setTimeout(() => end(false, null, 'failed', "Didn't see a login in 10 minutes. Sign in again."),
            2400 / speed));
          return;
        }
        timers.push(setTimeout(() => {
          send(signInPhase(service, 'checking', browser));
          timers.push(setTimeout(() => {
            const check = accountCheck(service, browser);
            const prof = profile ?? b.profiles[0]?.id ?? null;
            end(true, accountResult(service, browser, prof, check), null, '');
          }, 700 / speed));
        }, 1800 / speed));
      }, 0));
      return { ok: true as const, job_id: id };
    },
    async stop_sign_in() {
      if (!signInStop) return ok({ stopped: false });
      signInStop();
      return ok({ stopped: true });
    },
    async open_privacy_settings() { return opened(PRIVACY_SETTINGS); },
    async qobuz_check_login() {
      if (syncRunning()) return fail('sync_running', MSG.sync_running);
      return startJob('qobuz_check_login', null, (finish) => setTimeout(() => {
        s.qobuzLastCheck = { ok: true, problem: null, kbps: null, at: isoLocal(new Date()) };
        finish(true, {});
      }, 600 / speed));
    },
    async spotify_sign_out() {
      return startJob('spotify_sign_out', null, (finish) => setTimeout(() => {
        s.setup = { ...s.setup, spotify_login: false };
        finish(true, {});
      }, 300 / speed));
    },

    async search_candidates(track_id: string) {
      const block = networkBlock();
      if (block) return block;
      const t = track(track_id);
      if (!t) return fail('changed', TRACK_GONE);
      return later(900, () => ok({ track_id, track_duration_s: t.duration_s, current_quality_label: qualityLabel(t),
        candidates: sampleCandidates(t), notes: ['YouTube: 1 more result is a live version, left out.'] }));
    },
    async preview(_track_id: string, candidate: Candidate) {
      const block = networkBlock();
      if (block) return block;
      const noPreview = noPreviewText(candidate?.source);
      if (noPreview) return fail('refused', noPreview);
      if (candidate?.id?.startsWith('drm')) return later(600, () => fail('protected', "SoundCloud marks this upload as "
        + "DRM-protected, so Discjockey can't play or use it. Pick another version."));
      return later(1200, () => ok({ url: toneUrl(30, 262 + (Math.abs(hash(candidate?.key ?? '')) % 5) * 30),
        path: `/Users/you/Library/Application Support/Discjockey/cache/previews/${candidate?.source}_${candidate?.id}.aiff` }));
    },
    async add_playlist(url: string, lines?: PlaylistLine[] | null) {
      // as the engine: a running sync refuses first, then a playlist the window's draft lists already is refused before
      // anything is read
      const block = networkBlock();
      if (block) return block;
      if (lines && listed(lines, expanded(url))) return fail('exists', PLAYLIST_LISTED);
      const r = await findPlaylist(url);
      if (!r.ok) return r;
      found.set(r.link, r.info);
      return { ...r, ...addedWords(r) };
    },
    // with `moves` (the window's selection: its ticks) the rows are those files only and the count line is over them; the
    // command line's `every` and `with_yours` are not part of the fake; a file that is not listed is left out here, the engine
    // refuses it (`unknown_id`, a sentence that points at the command line)
    async tidy_preview(moves?: [number, string][] | null, _every?: boolean, _with_yours?: boolean) {
      if (moves == null) return ok(tidyPreview(s));
      const sent = validMoves(moves);
      if (!sent) return fail('refused', 'Each file to move needs its number and where it is now.');
      if (!sent.length) return fail('refused', NOTHING_CHOSEN);
      return ok(tidyPreview(s, new Set(sent.map(([id]) => id))));
    },
    async move_batches() { return ok(moveBatches(s)); },
    async undo_preview(batch_id: number) {
      const p = undoPreview(s, batch_id);
      return p ? ok(p) : fail('refused', NO_BATCH);
    },
    // the window sends its lines, an `add` or `rename` `op` on them (the engine refuses with the list's own words and
    // answers the lines after the change) and `read_unread`; the command line's other ops are not part of the fake
    async preview_playlist_change(lines: PlaylistLine[] | null, op?: PlaylistOp | null, read_unread?: boolean, files?: SaveFiles | null) {
      // as the engine: only a preview that reads (`read_unread`) is refused while a sync runs, and before the change is made
      const block = read_unread ? networkBlock() : null;
      if (block) return block;
      const base = lines ?? s.playlists.map((p) => ({ folder: p.folder, link: p.link, enabled: p.enabled }));
      const made = op ? applyOp(base, op, LINK_REFUSED) : null;
      if (made && !made.ok) return fail('refused', made.message);
      const asked = made ? made.lines : base;
      return later(300, () => ok(changePreview(asked, made ? made.changed : null, files)));
    },

    async start_sync(plan_id, selected, _how_many) {   // `how_many` is the command line's: the window sends its ticks
      if (plan_id === null) return badArgs('Action ids belong to a plan: say --plan with the plan_id of the sync plan that showed them.');
      if (plan_id !== shownPlan?.id) return badArgs(`There is no plan ${plan_id}. A dry run makes one: its answer says its id.`);
      if (!Array.isArray(selected)) return fail('refused', 'Pick at least one thing to do.');
      const refused = unknownId(plan_id, selected);
      if (refused) return refused;
      const started = startedSync(selected);
      if (started.ok) lastSync = { job: started.job_id, args: { plan_id, selected: [...selected] }, ended: null };
      return started;
    },
    async stop(job_id?: string) {
      if (job_id !== undefined && job_id !== job?.id) {   // Stop safely for the Terminal's job (the fake has only that one besides the window's own)
        if (job_id !== TERMINAL_JOB) return noSuchJob(job_id);
        return ok({ stopped: terminalJob().stop() });
      }
      if (importRun && job?.running) { job.stopping = true; importRun.stopped = true; return ok({ stopped: true }); }
      if (batchStop && job?.running) { job.stopping = true; batchStop.stopped = true; return ok({ stopped: true }); }
      if (moveRun && job?.running) { job.stopping = true; moveRun.stopped = true; return ok({ stopped: true }); }
      if (savePending && job?.running) { job.stopping = true; savePending.stopped = true; return ok({ stopped: true }); }
      if (replay && job?.running) { job.stopping = true; replay.stop(); return ok({ stopped: true }); }
      if (pendingFinish && job?.running) {
        job.stopping = true;
        const f = pendingFinish; pendingFinish = null;
        f(false, null, 'stopped', STOPPED);
        return ok({ stopped: true });
      }
      return ok({ stopped: false });
    },
    // the window sends its lines, or (Setup's step) one `add` `op` on the file's rows as they are now: no version to
    // hold, so no change since the step loaded the list can refuse it; `plan_id` is the command line's
    async save_playlists(lines0: PlaylistLine[] | null, loaded_version: string | null, files?: SaveFiles | null, op?: PlaylistOp | null,
      _plan_id?: string | null) {
      const made = lines0 === null && op ? applyOp(s.playlists.map((p) => ({ folder: p.folder, link: p.link, enabled: p.enabled })), op, LINK_REFUSED) : null;
      if (made && !made.ok) return fail('refused', made.message);
      const lines = lines0 ?? (made && made.ok ? made.lines : null);
      if (lines === null) return fail('refused', 'Send the playlist rows or one change to save.');
      const problem = linesProblem(lines);
      if (problem) return fail('refused', problem);
      const asked = validSaveFiles(files);
      if (asked === 'bad') return fail('refused', 'Choose whether to move the files or leave them where they are.');
      const wait: MoveRun = { stopped: false };
      const started = startJob('save_playlists', null, (finish) => {
        setTimeout(() => {
          if (savePending === wait) savePending = null;
          if (loaded_version !== null && loaded_version !== versionHash()) {
            return finish(false, null, 'changed', CHANGED_ELSEWHERE);
          }
          // as the engine: a key of `files` left out is every one the question offers (asked on the list as it is now)
          const choice = asked && filledFiles(asked, () => changePreview(lines));
          const { renames, moved } = retargets(s, lines);
          const before = new Map(s.tracks.map((t) => [t.track_id, pathOf(t) ?? '']));
          const old = new Map(s.playlists.map((p) => [p.link, p]));
          s.playlists = lines.map((l) => ({ folder: l.folder, link: l.link, enabled: l.enabled,
            info: old.get(l.link)?.info ?? found.get(l.link) ?? null }));
          for (const t of s.tracks) t.playlists = t.playlists.map((f) => renames.find(([was]) => was === f)?.[1] ?? f);
          s.version++;
          // as the real setup_status, which reads playlists.txt: a saved list counts as "playlists added"
          s.setup = { ...s.setup, playlists: s.playlists.length > 0 };
          s.read_status = { ...s.read_status, lines_changed: true };
          if (!choice) return finish(true, saveResult(versionHash(), []));
          // the songs get their new folder; their files stay until moved, and a file left in place is the user's own
          for (const t of s.tracks) {
            const m = moved.get(t.track_id);
            if (!m) continue;
            const sits = t.at ?? t.folder;
            t.folder = m.to;
            if (hasFile(t) && t.in_playlists) {
              if (sits !== m.to) t.at = sits; else delete t.at;
              if (choice.choice === 'leave' && !s.tidy.placed[t.track_id]) s.tidy.placed[t.track_id] = 'user';
            }
          }
          if (choice.choice === 'leave') return finish(true, saveResult(versionHash(), []));
          // as the real backend: a Stop before the moves start leaves the file saved and no batch run
          if (wait.stopped) return finish(false, saveResult(versionHash(), []), 'stopped', STOPPED);
          const job = counted(emit, choice.renames.length + choice.moves.length);  // the moves asked: the job's total from its first event
          moveJob(finish, async (run) => {
            const out: { result: BatchResult; stopped: boolean }[] = [];
            for (const [was, now] of choice.renames) {
              const r = await runBatch(s, job, run, 250 / speed, 'rename', [planRename(s, was, now)], { about: { from: was, to: now } });
              out.push(r);
              if (r.stopped) return out;
            }
            const accept = new Map([...before].filter(([id]) => moved.has(id)));
            const sent = choice.moves.filter(([id]) => { const t = trackOfId(s, id); return !t || outOfPlace(t); });
            const plan = planTidy(s, sent, accept);
            if (plan.length) out.push(await runBatch(s, job, run, 250 / speed, 'save', plan));
            return out;
          }, (batches) => saveResult(versionHash(), batches));
        }, 500 / speed);
      });
      if (started.ok) savePending = wait;  // from now on a Stop reaches it, also before the job's first tick
      return started;
    },
    async tidy_up(moves: [number, string][], _every?: boolean, _with_yours?: boolean, _plan_id?: string | null) {  // (the command line's ways: the fake moves the sent files)
      const sent = validMoves(moves);
      if (!sent) return fail('refused', 'Each file to move needs its number and where it is now.');
      if (!sent.length) return fail('refused', NOTHING_CHOSEN);
      return startJob('tidy', null, (finish) => moveJob(finish, async (run) =>
        [await runBatch(s, counted(emit), run, 250 / speed, 'tidy', planTidy(s, sent))], (batches) => batches[0]));
    },
    async undo_moves(batch_id: number) {
      const b = Number.isInteger(batch_id) ? s.tidy.batches.find((x) => x.id === batch_id) : undefined;
      if (!b) return fail('refused', NO_BATCH);
      const by = undoneBy(s, b);
      if (by !== null) return fail('refused', undoneAlready(by));
      return startJob('undo_moves', null, (finish) => moveJob(finish, async (run) =>
        [await runBatch(s, counted(emit), run, 250 / speed, 'undo', planUndo(s, b), { undoes: b.id })],
      (batches) => batches[0]));
    },
    // issue 43, 51: Download again / Don't want it, as the engine answers them (fake/missingFiles.ts); an unknown action
    // is `bad_args` as there (the window sends only the two words)
    async missing_files_preview(track_ids: string[], action: MissingAction) {
      if (!MISSING_ACTIONS.includes(action)) return badArgs(BAD_MISSING_ACTION);
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      return ok(previewMissing(s, ids, action));
    },
    async missing_files(track_ids: string[], action: MissingAction) {
      if (!MISSING_ACTIONS.includes(action)) return badArgs(BAD_MISSING_ACTION);
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      return startJob('missing_files', ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() => {
        const result = runMissing(s, ids, action);
        // every song skipped ends the job `changed` with the same result kept
        if (!result.done.length) finish(false, result, 'changed', skippedWhy(result.results.map((r) => r.words)) ?? result.words);
        else finish(true, result);
      }, 300 / speed));
    },
    // issue 51: Move to Trash, as the engine answers it (fake/trash.ts); the fake's Trash is a song that leaves the tracks
    async move_to_trash_preview(track_ids: string[]) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      return ok(previewTrash(s, ids));
    },
    async move_to_trash(track_ids: string[]) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      return startJob('trash', ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() => {
        const result = runTrash(s, ids);
        // every song skipped ends the job `changed` with the same result kept
        if (!result.done.length) finish(false, result, 'changed', skippedWhy(result.results.map((r) => r.words)) ?? result.words);
        else finish(true, result);
      }, 300 / speed));
    },
    async watched_folders() { return ok(watchedFolders(s)); },
    async import_status() { const f = watchedFolders(s); return ok(importView(importJobFacts(), f.waiting, f.stopped)); },
    async check_import_folder(path: string) { return ok(checkImportFolder(s, path)); },
    async removal_preview(folder_id: number) {
      const r = removalPreview(s, folder_id);
      return 'ok' in r ? r : ok(r);
    },
    async add_watched_folder(path: string) {
      const c = checkImportFolder(s, path);
      if (!c.usable) return fail('refused', c.message ?? '');
      const folder: FakeFolder = { id: s.imp.nextId++, path: c.path, kind: 'import', offline: false, imported: 0, waiting: 0,
        redownload: 0 };
      s.imp.folders.push(folder);
      const started = beginImport({ adding: folder });
      if (!started.ok) {
        s.imp.folders = s.imp.folders.filter((f) => f !== folder);
        return started;
      }
      s.imp.stopped = false;
      // the watched folders inside it become part of it, with their files
      for (const inner of s.imp.folders.filter((f) => f.kind === 'import' && c.merges.includes(f.path))) {
        folder.imported += inner.imported; folder.waiting += inner.waiting; folder.redownload += inner.redownload;
        s.imp.unreadable = s.imp.unreadable.map((u) => (u.folder_id === inner.id ? { ...u, folder_id: folder.id } : u));
        s.imp.folders = s.imp.folders.filter((f) => f !== inner);
      }
      return started;
    },
    async start_import() {
      const started = beginImport();
      if (started.ok) s.imp.stopped = false;
      return started;
    },
    async remove_watched_folder(folder_id: number) {
      const f = folderOf(s, folder_id);
      if (!f) return fail('refused', NO_FOLDER);
      return startJob('folders', null, (finish) => setTimeout(() => finish(true, removeFolder(s, f)), 400 / speed));
    },
    async answer_same_song(song_key: string, own_key: string, same: boolean) {
      return answerSameSong(ctx, song_key, own_key, same);
    },
    async keep_duplicates(group_id: string, paths: string[]) { return keepDuplicates(ctx, group_id, paths); },
    async keep_file(group_id: string, file_id: number, paths: string[]) {
      return keepFile(ctx, group_id, file_id, paths);
    },
    async setup_skip_import() {
      if (s.console_running) return consoleRefusal();
      if (job?.running) return fail('busy', job.kind === 'import' ? IMPORTING_BUSY : MSG.busy);
      s.imp.skipped = true;
      return ok({});
    },
    // brief saves (D15): no job and no engine lock; they answer at once, or `busy` when library.db is held (a hook)
    async edit_favourites(op: FavouritesEdited['op'], keys: string[], to: number | null = null) {
      if (!['add', 'remove', 'move'].includes(op) || (to !== null && op === 'remove')) return badArgs(FAVOURITE_OP);
      if (!Array.isArray(keys) || !keys.every((k) => typeof k === 'string' && /^(playlist|folder):/.test(k))) {
        return fail('refused', BAD_FAVOURITES);
      }
      if (op === 'move' || to !== null) {
        if (keys.length !== 1) return badArgs(op === 'move' ? FAVOURITE_MOVE_ONE : FAVOURITE_ONE_PLACE);
        if (to === null || !Number.isInteger(to) || to < 1) return badArgs(FAVOURITE_TO);
      }
      if (s.briefBusy) return fail('busy', BRIEF_WRITE_FAILED);
      const resolving = new Set(sidebarOf({ ...s, favourites: [...s.favourites, ...keys] }, 0, false).favourites.map((f) => f.key));
      const edited = editedFavourites(op, s.favourites, [...new Set(keys)], to, resolving,
        (key) => favouriteName(s.playlists, key));
      if ('refusal' in edited) return edited.refusal === 'refused' ? fail('refused', edited.message) : badArgs(edited.message, 'unknown_id');
      const [next, changed, unchanged, place] = edited;
      s.favourites = next;
      return ok({ op, favourites: [...next], changed, unchanged, place, total: next.filter((k) => resolving.has(k)).length });
    },
    async set_crates_shown(paths: string[], shown: boolean | null) {
      if (!Array.isArray(paths) || !paths.length || !paths.every((p) => typeof p === 'string' && p)
        || !(shown === null || typeof shown === 'boolean')) return fail('refused', BAD_CRATE);
      const wanted = [...new Set(paths)];
      const write = crateWrite(s, wanted, shown);
      if (!write) return fail('refused', BAD_CRATE);
      if (s.briefBusy) return fail('busy', BRIEF_WRITE_FAILED);
      write();
      return ok({ paths: wanted, shown });
    },
    async set_crate_shown(path: string, shown: boolean | null) {
      if (typeof path !== 'string' || !path || !(shown === null || typeof shown === 'boolean')) return fail('refused', BAD_CRATE);
      const write = crateWrite(s, [path], shown);
      if (!write) return fail('refused', BAD_CRATE);
      if (s.briefBusy) return fail('busy', BRIEF_WRITE_FAILED);
      write();
      return ok({ path, shown });
    },
    async save_limits(service: Service, limit: number, extra_today: number) {
      const f = serviceOf(s, service);
      if (!f) return fail('refused', `Set up ${NAMES[service]} first.`);
      if (!(Number.isInteger(limit) && limit >= 1 && limit <= 500)) return fail('refused', 'The daily limit is between 1 and 500.');
      if (!(Number.isInteger(extra_today) && extra_today >= 0 && extra_today <= 200)) {
        return fail('refused', 'Extra downloads today are between 0 and 200.');
      }
      return startJob('save_limits', null, (finish) => setTimeout(() => {
        f.limit = limit; f.extra_today = extra_today;
        finish(true, { service, limit, extra_today });
      }, 400 / speed));
    },
    async mark_warnings_seen(service: Service) {
      const f = serviceOf(s, service);
      if (!f) return fail('refused', `Set up ${NAMES[service]} first.`);
      return startJob('mark_warnings_seen', null, (finish) => setTimeout(() => {
        const p = (n: number) => String(n).padStart(2, '0'), d = new Date(s.now);
        f.seen = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
        finish(true, { service, seen_until: f.seen });
      }, 300 / speed));
    },
    async hide(track_ids: string[], hidden: boolean, _expect?: string | null) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      const sw = hidden ? 'hide' : 'unhide';
      // `HubApi.hide` starts the job and ends it `changed` when no song of these is in the library (a lone song: no
      // result; several: the result kept); the command line's `prejob_hide` answers that before the job, not the window
      return startJob(sw, ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() => {
        const result = switchResult(sw, ids.map((id): SwitchRow => {
          const t = track(id);
          if (!t) return { track_id: id, artist: null, title: null, state: 'skipped', words: SWITCH_GONE };
          const already = !!t.hidden === hidden;
          t.hidden = hidden;
          return { track_id: id, artist: t.artist, title: t.title, state: 'done', words: (already ? SWITCH_ALREADY : SWITCH_DONE)[sw] };
        }));
        if (result.done.length) finish(true, result);
        else finish(false, ids.length === 1 ? null : result, 'changed', ids.length === 1 ? CHANGED : NONE_IN_LIBRARY);
      }, 400 / speed));
    },
    async never_download(track_ids: string[], never: boolean) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      const p = preview();
      const planned = [...p.groups.flatMap((g) => g.actions), ...p.never];
      const named = (id: string) => planned.find((a) => a.track_id === id);
      const lacking = (id: string) => never && !named(id);
      if (ids.every(lacking)) return fail('changed', ids.length === 1 ? NOT_IN_PLAN : NONE_IN_PLAN);
      const sw = never ? 'never' : 'download';
      return startJob('never_download', ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() => {
        finish(true, switchResult(sw, ids.map((id): SwitchRow => {
          const a = named(id);
          if (lacking(id)) return { track_id: id, artist: null, title: null, state: 'skipped', words: NOT_IN_PLAN };
          const already = s.never.includes(id) === never;
          s.never = never ? [...new Set([...s.never, id])] : s.never.filter((x) => x !== id);
          return { track_id: id, artist: a?.artist ?? null, title: a?.title ?? null, state: 'done',
            words: (already ? SWITCH_ALREADY : SWITCH_DONE)[sw] };
        })));
      }, 300 / speed));
    },
    async rescan_library() {
      // a finished scan that found nothing new (the quiet, usual answer)
      return startJob('scan', null, (finish) => setTimeout(() => {
        finish(true, { moved: 0, new: 0, gone: 0, missing: 0, back: 0, changed: 0, copies: 0 });
      }, 50 / speed));
    },
    async add_bought_file(track_id: string, path: string, _expect?: string | null) {
      const t = track(track_id);
      if (!t) return fail('changed', CHANGED);
      if (typeof path !== 'string' || !path.startsWith('/')) return fail('refused', `There is no file at ${path}.`);
      return startJob('add_bought_file', track_id, (finish) => setTimeout(() => {
        const name = path.slice(path.lastIndexOf('/') + 1);
        Object.assign(t, { status: 'lossless', cutoff_hz: null, source: 'manual', codec: 'wav', upgrade: null });
        if (t.missing) { t.missing = undefined; t.fileGone = false; }  // the dropped file is the song's file: it leaves Missing files
        finish(true, opResult(t, 'bought', `bought file ${name}`));
      }, 1500 / speed));
    },
    async use_candidate(track_id: string, candidate: Candidate, _expect?: string | null) {
      if (syncRunning()) return fail('sync_running', MSG.sync_running);   // the engine's use is paced like a sync (no offline refusal)
      const t = track(track_id);
      if (!t) return fail('changed', CHANGED);
      if (!candidate || typeof candidate !== 'object' || !candidate.id) return fail('refused', 'That is not a version from the list.');
      if (candidate.current) return fail('refused', 'This is the version you have now.');
      return startJob('use_candidate', track_id, (finish) => syntheticDownload(t, String(candidate.source), candidate.title,
        () => finishReplace(t, String(candidate.source), finish)));
    },
    async use_link(track_id: string, url: string, _expect?: string | null) {
      if (syncRunning()) return fail('sync_running', MSG.sync_running);
      const t = track(track_id);
      if (!t) return fail('changed', CHANGED);
      const source = /qobuz\.com/.test(url) ? 'qobuz' : /music\.youtube/.test(url) ? 'youtube_music'
        : /soundcloud\.com/.test(url) ? 'soundcloud' : /youtu\.?be/.test(url) ? 'youtube' : null;
      if (!source) return fail('refused', 'Paste a Qobuz, YouTube, YouTube Music or SoundCloud link.');
      return startJob('use_link', track_id, (finish) => syntheticDownload(t, source, t.title,
        () => finishReplace(t, source, finish)));
    },
    async reject_current(track_id: string, _expect?: string | null) {
      const t = track(track_id);
      if (!t) return fail('changed', CHANGED);
      return startJob('reject_current', track_id, (finish) => setTimeout(() => {
        if (t.source) t.rejected_sources.push(`${t.source}:${t.track_id}`);
        Object.assign(t, { status: 'missing', cutoff_hz: null, source: null, codec: null, next_try_days: null,
          rekordbox_check: { reason: 'wrong_song', since: dateOnly(new Date()) } });
        finish(true, opResult(t, 'rejected', `moved to Superseded/${t.folder}/`,
          { path: `Superseded/${t.folder}/${t.artist} - ${t.title}.aiff` }));
      }, 500 / speed));
    },
    async rekordbox_checked(track_ids: string[]) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      const have = ids.filter((id) => track(id)?.rekordbox_check);
      // like the engine: nothing to check is a job that ends `changed`, not a refusal at the call
      if (!have.length) return startJob('rekordbox_checked', ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() =>
        finish(false, null, 'changed', 'There is nothing to check for these tracks any more.'), 300 / speed));
      return startJob('rekordbox_checked', ids.length === 1 ? ids[0] : null, (finish) => setTimeout(() => {
        const results = have.map((id) => { const t = track(id)!; t.rekordbox_check = null;
          return opResult(t, 'rekordbox_checked', 'checked in rekordbox').result; });
        for (const b of aiff) if (b.state === 'stopped' && !b.items.some((i) => i.state === 'planned')) b.state = 'done';
        finish(true, { results, checked: have, not_checked: ids.filter((id) => !have.includes(id)), recovered: [] });
      }, 300 / speed));
    },
    // the dry run the selection panel reads (`batches.upgrade_preview`, `discard_preview` and the selection's card), with
    // no delay of its own, as `missing_files_preview`; its file names, room and rekordbox are not worked out here
    async upgrade_preview(track_ids: string[] | null, mode: 'same_track' | 'new_track' | 'discard' = 'same_track', all = false) {
      if (!['same_track', 'new_track', 'discard'].includes(mode)) return badArgs('mode must be one of same_track, new_track, discard.');
      if (all && track_ids?.length) return badArgs('Name the songs, or ask for all of them: not both.');
      if (all && mode !== 'same_track') return badArgs('Upgrade all is Same track: name the songs for a New track or a Discard.');
      if (!all && !Array.isArray(track_ids)) return badArgs('Name the songs, or ask for all of them.');
      const asked = [...new Set(all ? readyTracks(s).map((t) => t.track_id) : track_ids!)];
      const rows: SelectionRow[] = asked.map((key) => {
        const t = track(key);
        const up = t?.upgrade;
        return { key, same_track: t ? sameTrackReason(t) : 'no_upgrade',
          new_track: !up ? 'no_upgrade' : t.missing || t.away === 'file_missing' ? 'file_missing' : t.away ? 'away' : null,
          aiff: !!t && /\.aiff?$/i.test(pathOf(t) ?? ''), lossless: up?.what === 'lossless version' };
      });
      const items = rows.map((r) => {
        const t = track(r.key);
        const reason = mode === 'discard' ? (t?.upgrade ? null : 'no_upgrade') : r[mode];
        const base = { key: r.key, state: (reason ? 'skipped' : 'planned') as 'skipped' | 'planned', reason, file: t ? pathOf(t) : null };
        return mode === 'discard' ? { ...base, action: 'discard' as const, parked: t?.upgrade?.file ?? null }
          : { ...base, action: mode === 'new_track' ? 'add_new' : 'same_track', new_file: null, superseded: null,
            what_text: reason ? sameTrackShort(reason) : mode === 'new_track' ? 'New track' : 'Same track' };
      });
      const ids = items.filter((i) => i.state === 'planned').map((i) => i.key);
      const one = ids.length === 1 ? track(ids[0]) : undefined;
      const rest = { mode, total: items.length, planned: ids.length, skipped: items.length - ids.length, items, ids,
        rev: one ? recordRev(one.status, pathOf(one), one.upgrade?.file ?? null) : null,
        confirm: mode === 'discard' && ids.length ? discardConfirm(ids.length) : null };
      if (mode === 'discard') return ok(rest);
      const parked = rows.filter((r) => r.new_track !== 'no_upgrade').map((r) => r.key);
      return ok({ ...rest, space: [], rekordbox: { ...rekordboxStatus(s), needs_rekordbox_closed: false },
        ways: selectionWays(rows, rekordboxStatus(s).state), discard: discardButton(parked, asked),
        before_text: selectionBefore(rows, rekordboxStatus(s).state) });
    },
    async upgrade(track_ids: string[], way: 'same_track' | 'new_track' | 'discard', _plan_id?: string | null, expect?: string | null) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      if (!['same_track', 'new_track', 'discard'].includes(way)) return fail('refused', 'Pick Same track, New track or discard.');
      const rev = expect ? ['--if-rev', expect] : [];  // the same request: its guard goes along
      const again = way === 'discard' ? againButton('upgrade', 'upgrade discard', ...ids, ...rev)
        : againButton('upgrade', 'upgrade apply', ...ids, ...wayWords(way), ...rev);
      if (way === 'same_track') return runAiff(again, 'user', ids);
      const mode = way === 'new_track' ? 'add_new' : 'discard'; // the engine's action: the job kind and the results keep it
      return startJob(`upgrade_${mode}`, ids.length === 1 ? ids[0] : null, (finish) => {
        const results: AiffItemResult[] = [];
        const stop = batchStop = { stopped: false };
        let n = 0;
        const next = () => {
          if (stop.stopped && n < ids.length) {
            // Stop between tracks: the rest is planned, as the engine's _each_work ends it
            batchStop = null;
            for (const id of ids.slice(n)) results.push({ track: id, action: mode, state: 'planned', reason: null, message: null,
              path: null, rekordbox: null });
            const message = `Stopped after ${count(n)} of ${count(ids.length)}.`;
            return finish(false, batchBody(endSong, again, null, 'stopped', 'stop', results, [], { kind: 'stopped', message }),
              'stopped', message);
          }
          if (n >= ids.length) {
            batchStop = null;
            emit(withWords({ type: 'BatchProgress', batch_id: 0, done: ids.length, total: ids.length, track_id: null, name: null,
              ...batchProgress([mode], ids.length, ids.length) }));
            return finish(true, batchBody(endSong, again, null, 'done', null, results));
          }
          const t = track(ids[n++]);
          if (!t?.upgrade) results.push({ track: ids[n - 1], action: mode, state: 'skipped', reason: 'no_upgrade', message: itemText('no_upgrade', mode),
            path: null, rekordbox: null });
          else {
            emit(withWords({ type: 'BatchProgress', batch_id: 0, done: n - 1, total: ids.length, track_id: t.track_id, name: `${t.artist} \u2013 ${t.title}`,
              ...batchProgress([mode], n - 1, ids.length) }));
            if (mode === 'discard') { t.upgrade = null; results.push(itemOf(t, mode, 'upgrade discarded')); }
            else { apply(t, 'add_new', null); results.push(itemOf(t, mode, 'added as a new file, the old one is in Superseded')); }
          }
          setTimeout(next, 500 / speed);
        };
        setTimeout(next, 300 / speed);
      }, 'upgrade', again);
    },
    async upgrade_all() {
      const ids = s.tracks.filter((t) => t.in_playlists && !t.hidden && t.upgrade && sameTrackReason(t) === null).map((t) => t.track_id);
      if (!ids.length) return fail('refused', 'None of these can be upgraded right now.');
      return runAiff(againButton('upgrade_all', 'upgrade apply', '--all'), 'upgrade_all', ids);
    },
    async aiff_plan(scope: AiffScope, only: 'rename' | null = null, origin: 'library' | 'todo' = 'library') {
      if (origin !== 'library' && origin !== 'todo') return fail('refused', 'origin must be one of library, todo');
      const r = planOf(s, scope, only ?? undefined, origin);
      return 'refused' in r ? fail('refused', r.refused) : ok({ plan: r.plan });
    },
    async convert(track_ids: string[], origin: 'library' | 'todo' = 'library') {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      if (origin !== 'library' && origin !== 'todo') return fail('refused', 'origin must be one of library, todo');
      return aiffJob(againButton('convert', 'aiff convert', ...ids), { kind: 'tracks', tracks: ids }, undefined, 'user',
        `${origin}:selection`);
    },
    async rename(track_ids: string[]) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      return aiffJob(againButton('rename', 'aiff rename', ...ids), { kind: 'tracks', tracks: ids }, 'rename', 'user',
        'library:selection');
    },
    async make_aiff(scope: Extract<AiffScope, { kind: 'lossless' | 'cdj' }>) {
      if (!scope || (scope.kind !== 'lossless' && scope.kind !== 'cdj')) return fail('refused', 'scope kind must be one of lossless, cdj');
      if (scope.kind === 'cdj') {
        return aiffJob(againButton('make_aiff', 'aiff convert', '--all', '--todo', 'cdj'), scope, undefined, 'cdj_all',
          'todo:cdj');
      }
      const where = [scope.view, scope.key].filter(Boolean).join(':');
      return aiffJob(againButton('make_aiff', 'aiff convert', '--all', ...inView(scope.view, scope.key ?? null)), scope,
        undefined, 'make_aiff', `library:${where}`);
    },
    async batch_resume(batch_id: number) {
      const b = aiff.find((x) => x.id === batch_id);
      if (!b) return fail('refused', 'Discjockey has no record of this batch.');
      if (b.state !== 'stopped') return fail('refused', 'This batch is not stopped, so there is nothing to resume.');
      return runAiff(againButton('batch_resume', 'batch resume', `aiff:${batch_id}`), 'user', [], b);
    },
    async batch_undo(batch_id: number) {
      const b = aiff.find((x) => x.id === batch_id);
      if (!b) return fail('refused', 'Discjockey has no record of this batch.');
      return runUndo('batch_undo', b.items.filter((i) => i.state === 'done').map((i) => i.track).reverse(), b);
    },

    // the dry run of `undo_upgrade` (`batches.track_undo_preview` and Undo's question), with no delay of its own
    async undo_upgrade_preview(track_ids: string[]) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      const items = ids.map((key) => {
        const t = track(key);
        const blocked = undoBlocker(t);
        return { key, action: 'undo' as const, state: (blocked ? 'skipped' : 'planned') as 'skipped' | 'planned',
          reason: blocked?.[0] ?? null, message: blocked?.[1] ?? null, file: t ? pathOf(t) ?? null : null,
          step: blocked ? null : UNDO_STEP[t!.rekordbox_check!.reason] ?? null };
      });
      const songs = items.map((i) => undoFacts(i.key, i.state === 'planned', track(i.key)?.rekordbox_check));
      const planned = songs.filter((s) => s.can_undo);
      return ok({ total: items.length, planned: planned.length, skipped: items.length - planned.length, items,
        rekordbox: { running: !!s.rekordbox_running,
          needs_rekordbox_closed: !!s.rekordbox_running && planned.some((x) => undoNeedsClosed(x.key)) },
        confirm: planned.length ? upgradeUndoConfirm(planned) : null,
        why_text: planned.length ? null : undoWhyText(items.map((i) => i.message)),
        buttons: checkButtons(songs) });
    },

    async undo_upgrade(track_ids: string[]) {
      const ids = listOf(track_ids);
      if (!ids) return fail('refused', 'No tracks were chosen.');
      return runUndo('undo_upgrade', ids, null);
    },

    // api.show_in_finder: the track's current file, or its parked upgrade (`which`); a file that is not there is refused
    async show_in_finder(track_id: string, which: 'current' | 'upgrade' = 'current') {
      const t = s.tracks.find((x) => x.track_id === track_id);
      if (which === 'upgrade' && !t?.upgrade?.file) return fail('refused', 'That file is not there.');
      const rel = which === 'upgrade' ? t!.upgrade!.file : ((t && pathOf(t)) ?? `Library/${track_id}.aiff`);
      return opened(`${FAKE_MUSIC}/${rel}`);
    },
    // api.reveal: a place inside the music folder, or an absolute path at or inside a watched import folder
    async reveal(rel_path: string) {
      const inWatched = (p: string) => s.imp.folders.some((f) => p === f.path || p.startsWith(`${f.path}/`));
      if (typeof rel_path !== 'string' || rel_path.split('/').includes('..') || (rel_path.startsWith('/') && !inWatched(rel_path))) {
        return fail('refused', 'Discjockey only opens places inside your music folder or a folder it watches.');
      }
      return opened(rel_path.startsWith('/') ? rel_path : rel_path === '.' ? FAKE_MUSIC : `${FAKE_MUSIC}/${rel_path}`);
    },
    // api.open_report: a run's report, or the buy list (`not-lossless`), which only exists once a song was not found
    async open_report(run_id: string) {
      if (run_id === 'not-lossless') {
        return s.tracks.some((t) => t.in_playlists && qualityOf(t) === 'missing') ? opened(`${FAKE_MUSIC}/.discjockey/not_lossless.md`)
          : fail('refused', NO_BUY_LIST);
      }
      return s.runs.some((r) => r.run_id === run_id) ? opened(reportPath(run_id)) : fail('refused', 'That file or folder is not there.');
    },
    async open_licenses() {
      return s.licensesMissing ? fail('refused', 'The licences folder is missing from this copy of Discjockey.')
        : opened('/Applications/Discjockey.app/Contents/Resources/licenses');
    },
    async open_external(url: string) {
      return /^https?:\/\/\S+$/.test(url ?? '') ? opened(url) : fail('refused', 'Only web links (http:// or https://) can be opened.');
    },
    async app_update(check?: boolean) {
      const unknown = s.appUpdate.state === 'unknown';
      return ok({ ...s.appUpdate, ...updateWords(s.appUpdate), ran_check: !!check, checked_at: unknown ? null : '2026-10-20T21:47:00+00:00',
        message: check && unknown ? 'No answer: GitHub could not be reached.' : null });
    },
    // the music folder (api.py pick_folder / check_music_folder / set_music_folder / retry_music_folder)
    async pick_folder(_start?: string | null) {
      return later(300, () => ok({ path: s.pick, path_text: s.pick === null ? null : shortPath(s.pick, FAKE_HOME) }));
    },
    async check_music_folder(path: string) { return ok(checkFolder(path)); },
    async set_music_folder(path: string) {
      const c = checkFolder(path);
      if (!c.usable) return fail('refused', c.message ?? FOLDER_PROBLEMS[c.problem ?? 'not_absolute']);
      const music = s.setup.music;
      if (music.state === 'ok' && music.path === c.path) return ok({ music: musicStatus(music, FAKE_HOME), restart: false });
      // no library yet: no lock to share with a terminal run, as in the engine
      if (music.state === 'ok' && s.console_running) return consoleRefusal();
      if (job?.running) return fail('busy', MSG.busy);
      // the choice is saved, the open window keeps its library: `music` is the folder just saved
      if (music.state === 'ok') return ok({ music: musicStatus({ state: 'ok', path: c.path, suggested: music.suggested }, FAKE_HOME), restart: true });
      s.setup = { ...s.setup, music: { state: 'ok', path: c.path, suggested: music.suggested } };
      return ok({ music: musicStatus(s.setup.music, FAKE_HOME), restart: false });
    },
    async retry_music_folder() { return ok({ music: musicStatus(s.setup.music, FAKE_HOME) }); },

    async quit() { return job?.running ? fail('busy', MSG.quit_busy) : ok({}); },

    async setup_check_tools() {
      const tools = { ...s.setup.tools };
      const missing = Object.entries(tools).filter(([, v]) => !v).map(([k]) => k);
      const downloadTools = { 'yt-dlp': { ...s.downloadTools['yt-dlp'] }, streamrip: { ...s.downloadTools.streamrip } };
      const hints = Object.fromEntries(missing.map((m) => [m, TOOL_HINTS[m as keyof typeof TOOL_HINTS]]));  // tools.TOOL_HINTS
      return later(400, () => ok({ tools, programs: toolRows(tools, hints), tone: toolsTone(tools), fix_text: toolsFixText(tools), missing, hints,
        redirect_uri: 'http://127.0.0.1:8888/callback',
        download_tools: downloadToolsWords(downloadTools), download_tools_problem: null, ...toolsWaiting(downloadTools),
        ...toolsBack(downloadTools) }));
    },
    async setup_save_client_id(client_id: string) {
      if (!/^[0-9a-f]{32}$/i.test(client_id ?? '')) return fail('refused', 'That does not look like a Client ID (32 letters and digits).');
      return startJob('setup_save_client_id', null, (finish) => setTimeout(() => {
        s.setup = { ...s.setup, spotify_app: true };
        finish(true, {});
      }, 300 / speed));
    },
    async setup_spotify_login() {
      return startJob('setup_spotify_login', null, (finish) => {
        pendingFinish = finish;
        setTimeout(() => {
          if (pendingFinish !== finish) return;
          pendingFinish = null;
          s.setup = { ...s.setup, spotify_login: true, spotify_skipped: false };
          s.read_status = { ...readOk(0), auto_read: s.read_status.auto_read };
          finish(true, { user: 'DJ One' });
        }, 4000 / speed);
      });
    },
    async setup_qobuz_login(email: string, password: string) {
      const wrong = password === 'wrong' || !email?.includes('@');
      return startJob('setup_qobuz_login', null, (finish) => setTimeout(() => {
        if (wrong) return finish(false, null, 'failed', 'Qobuz did not accept this email and password.');
        s.setup = { ...s.setup, qobuz: true, qobuz_skipped: false }; s.qobuzSkipped = false;
        finish(true, {});
      }, 1200 / speed));
    },
    async setup_skip_qobuz() {
      return startJob('setup_skip_qobuz', null, (finish) => setTimeout(() => {
        s.qobuzSkipped = true; s.setup = { ...s.setup, qobuz_skipped: true };
        finish(true, {});
      }, 300 / speed));
    },
    async setup_skip_spotify() {
      return startJob('setup_skip_spotify', null, (finish) => setTimeout(() => {
        s.setup = { ...s.setup, spotify_skipped: true };
        finish(true, {});
      }, 300 / speed));
    },
    async set_read_liked_music(on: boolean) {
      if (typeof on !== 'boolean') return fail('refused', 'on must be true or false.');
      return startJob('set_read_liked_music', null, (finish) => setTimeout(() => {
        if (on && !s.accounts.youtube) return finish(false, null, 'not_set_up', LIKED_NEEDS_LOGIN);
        s.likedMusic = on;  // turning it off never touches playlists.txt
        finish(true, { read_liked_music: on });
      }, 300 / speed));
    },
    async set_auto_upgrade(on: boolean) {
      if (typeof on !== 'boolean') return fail('refused', 'on must be true or false.');
      return startJob('set_auto_upgrade', null, (finish) => setTimeout(() => {
        s.setup = { ...s.setup, auto_upgrade: on };   // turning it off touches nothing that waits
        finish(true, { auto_upgrade: on });
      }, 300 / speed));
    },
    async sync_scope() {
      return ok(scopeOf(s));
    },
    async set_sync_scope(on: string[], off: string[]) {
      const bad = [...(Array.isArray(on) ? on : []), ...(Array.isArray(off) ? off : [])]
        .find((i) => typeof i !== 'string' || !(isScopeTarget(i) || SCOPE_KIND_ITEMS.includes(i)));
      if (!Array.isArray(on) || !Array.isArray(off) || bad !== undefined) {
        return fail('refused', `${JSON.stringify(bad)} is not a playlist (playlist:<ref>), a folder (folder:<path>) or a weekly kind (kind:retry, kind:weekly).`);
      }
      const both = on.find((i) => off.includes(i));
      if (both !== undefined) return fail('refused', `${both} is in both lists: say on or off for it, not both.`);
      return startJob('set_sync_scope', null, (finish) => setTimeout(() => {
        const kinds = (items: string[]) => items.filter((i) => i.startsWith('kind:')).map((i) => i.slice(5) as 'retry' | 'weekly');
        const keep = (cur: string[], gone: string[], more: string[]) => [...new Set([...cur.filter((x) => !gone.includes(x)), ...more])];
        s.scope = {
          off: keep(s.scope.off, on, off.filter(isScopeTarget)),
          weekly_off: keep(s.scope.weekly_off, kinds(on), kinds(off)) as ('retry' | 'weekly')[],
        };
        finish(true, scopeOf(s));
      }, 150 / speed));
    },
    async add_liked_music() {
      return startJob('add_liked_music', null, (finish) => setTimeout(() => {
        if (!likedOn(s)) return finish(false, null, 'setting_off', LIKED_OFF);
        if (s.playlists.some((p) => isLikedLink(p.link))) return finish(false, null, 'exists', LIKED_LISTED);
        let folder = LIKED_FOLDER;
        for (let n = 2; s.playlists.some((p) => fold(p.folder) === fold(folder)); n++) folder = `${LIKED_FOLDER}_${n}`;
        s.playlists = [...s.playlists, { folder, link: LIKED_LINK, enabled: true,
          info: { name: 'Liked music', owner_name: 'You', yours: true, collaborative: false, readable: true,
            image_url: null, track_count: 312, hint: hintOf('youtube_music') } }];
        s.version++;
        s.setup = { ...s.setup, playlists: true };
        s.read_status = { ...s.read_status, lines_changed: true };
        finish(true, { folder });
      }, 300 / speed));
    },
    async setup_account(service: 'youtube' | 'soundcloud', browser: Browser, profile: string | null = null) {
      if (!['youtube', 'soundcloud'].includes(service)) return fail('refused', 'service must be one of youtube, soundcloud');
      if (!(browser in BROWSER_NAMES)) return fail('refused', `${browser} is not a browser Discjockey knows. Say one of: ${Object.keys(BROWSER_NAMES).join(', ')}.`);
      return startJob('setup_account', null, (finish) => setTimeout(() => {
        finish(true, accountResult(service, browser, profile, accountCheck(service, browser)));
      }, 600 / speed));
    },
    async setup_forget_account(service: 'youtube' | 'soundcloud') {
      return startJob('setup_forget_account', null, (finish) => setTimeout(() => {
        s.accounts[service] = null;
        if (service === 'youtube') s.likedMusic = false;  // nothing to read it with; signing in again doesn't resume
        finish(true, { service });
      }, 300 / speed));
    },
    async update_tools() {
      return startJob('update_tools', null, (finish) => setTimeout(() => {
        const yt = s.downloadTools['yt-dlp'];
        const next = yt.waiting ?? yt.version;
        if (next === FAKE_NEWEST_YT_DLP) {
          finish(true, toolsChanged({ 'yt-dlp': next }, { 'yt-dlp': next }, yt.waiting !== null));
          return;
        }
        s.downloadTools = { ...s.downloadTools,
          'yt-dlp': { ...yt, waiting: FAKE_NEWEST_YT_DLP, previous: next } };
        finish(true, toolsChanged({ 'yt-dlp': next }, { 'yt-dlp': FAKE_NEWEST_YT_DLP }, true));
      }, 3000 / speed));
    },
    async rollback_tools() {
      return startJob('rollback_tools', null, (finish) => setTimeout(() => {
        const yt = s.downloadTools['yt-dlp'];
        if (!yt.previous) { finish(false, null, 'refused', 'There is no earlier version to go back to.'); return; }
        const before = yt.waiting ?? yt.version;
        const after = yt.previous;
        // The engine keeps one folder back, so a second step exists only after two updates; the fake has one newest
        // version, so after stepping back (to the built-in) there is nothing earlier: previous null, as the engine says.
        s.downloadTools = { ...s.downloadTools,
          'yt-dlp': { ...yt, waiting: after === yt.version ? null : after, previous: null } };
        finish(true, toolsChanged({ 'yt-dlp': before }, { 'yt-dlp': after }, after !== yt.version));
      }, 600 / speed));
    },
  };

  function finishReplace(t: FakeTrack, source: string, finish: Finish) {
    const lossless = source === 'qobuz';
    Object.assign(t, { status: lossless ? 'lossless' : 'not_lossless', cutoff_hz: lossless ? null : 20000, source,
      codec: lossless ? 'flac' : 'aac', rekordbox_check: { reason: 'wrong_song', since: dateOnly(new Date()) } });
    finish(true, opResult(t, 'replaced', 'the old file is in Superseded'));
  }

  /** views.same_track_reason for a fake track: null when Same track can run now. */
  function sameTrackReason(t: FakeTrack): string | null { return sameTrackReasonOf(s, t); }
  /** the CDJ group's `all` (Convert all can do n now, k wait: the `cdj` plan's total and waiting) and its stopped batch */
  function cdjAll(rows: TodoItem[]) {
    const r = planOf(s, { kind: 'cdj' });
    const plan = 'plan' in r ? r.plan : null;
    return { all: { n: plan?.total ?? 0, k: plan?.waiting.reduce((n, w) => n + w.n, 0) ?? 0, ids: groupAllIds('cdj', rows) },
      stopped: stoppedBatch('todo:') };
  }
  function upgradeAll(rows: TodoItem[]) {
    const mine = rows.filter((r) => !r.hidden);
    const stopped = stoppedBatch(undefined, ['upgrade']);
    return { all: { n: mine.filter((r) => r.same_track === null).length, m: mine.filter((r) => r.same_track === 'needs_choice').length,
      k: mine.filter((r) => r.same_track && r.same_track !== 'needs_choice').length, ids: groupAllIds('upgrade_ready', rows) },
      stopped };
  }

  /** The upgrades the sync's last phase would put in place now (views/api `_auto_upgrade_ready`): Upgrade all's set,
   *  minus the ones a recorded refusal still holds. */
  function autoReady(): number { return readyTracks(s).length; }

  function todoView(filter: TodoFilter | TodoFilter[], show_hidden: boolean) {
    const wanted = ([] as TodoFilter[]).concat(filter);  // the engine takes a list too (`todo list --group fake,weak`)
    const everything = !wanted.length || wanted.includes('all');
    const order: TodoGroupKey[] = ['rekordbox_check', 'missing_file', 'same_song', 'duplicate', 'upgrade_ready', 'cdj', 'not_found', 'weak',
      'good_lossy', 'fake', 'other'];
    const LABELS: Record<TodoGroupKey, [string, string]> = {
      rekordbox_check: ['Check in rekordbox', 'the file changed; rekordbox needs a hand'],
      missing_file: ['Missing files', 'not where they were; put a file back and it links again'],
      same_song: ['Is this the same song?', 'a file of yours might be a playlist song'],
      duplicate: ['Duplicates', 'the same song more than once'],
      upgrade_ready: ['Upgrade ready', 'a better version is waiting for you'],
      cdj: ["Won't play well on CDJs", 'CDJs refuse or stutter on these files'],
      not_found: ['Not found', 'nothing usable anywhere'], weak: ['Weak (≤ 17 kHz)', 'audibly lossy'],
      good_lossy: ['Good lossy (~20 kHz)', 'hard to hear'], fake: ['Fake lossless', 'the Qobuz file is really lossy'],
      other: ['Other', 'something is in the way'],
    };
    const items: Record<TodoGroupKey, TodoItem[]> = Object.fromEntries(order.map((k) => [k, []])) as never;
    const chips = Object.fromEntries(['all', ...order].map((k) => [k, 0])) as Record<TodoFilter, number>;
    const counted = new Set<string>();
    let hidden_count = 0;
    const hiddenIn: Record<string, number> = {};
    const open = new Map<number, FakeTrack[]>();
    for (const t of s.tracks) if (t.rekordbox_check?.batch) open.set(t.rekordbox_check.batch, [...(open.get(t.rekordbox_check.batch) ?? []), t]);
    const checkItem = (t: FakeTrack, size = 1): TodoItem => withRow({ ...trackRow(t), group: 'rekordbox_check',
      detail: checkStatus(t.rekordbox_check), check: checkView(t.rekordbox_check!, size, pathOf(t)), free: false,
      file_state: todoFileState(t), can_undo: !!t.rekordbox_check!.undo && !t.upgrade });
    const asked = new Set(s.imp.questions.map((q) => q.song_key));
    for (const t of s.tracks) {
      if (t.rekordbox_check) {
        const id = t.rekordbox_check.batch;
        const group = id ? open.get(id)! : [];
        if (id && group.length > 1) {
          if (group[0] === t) {
            const key = `batch:${id}`;
            const tracks = group.map((x) => checkItem(x, group.length));
            const started = tracks.map((x) => x.check!.since).filter(Boolean).sort()[0] ?? null;
            const record = aiff.find((b) => b.id === id);
            const started_by = s.batchStartedBy?.[id] ?? record?.started_by ?? 'user';
            // the batch's own kind; a scenario that only sets checks has no record: its checks' reasons say it
            const kind = record?.kind ?? (tracks.some((x) => ['converted', 'renamed'].includes(x.check!.reason)) ? 'convert' : 'upgrade');
            const from_sync = started_by === 'auto_upgrade' || started_by === 'download_again';   // views.SYNC_STARTERS
            const w = batchWords(tracks.map((x) => x.check!), kind, from_sync, started, s.now);
            items.rekordbox_check.unshift(withRow({ ...tracks[0], track_id: key, key, rev: null, detail: `${started ?? ''} · ${w.how}`,
              batch: { id, aiff_id: `aiff:${id}`, size: group.length, started, started_by, from_sync, kind, tracks,
                tip_text: batchTipText(tracks), day_text: onDay(started, dateOnly(s.now)), card: batchCard(tracks),
                list_title: w.list_title, card_summary: w.card_summary,
                placed_summary: w.placed_summary,
                buttons: checkButtons(tracks.map((x) => undoFacts(x.track_id, !!x.can_undo, x.check)), from_sync,
                  `aiff:${id}`) } }, w));
            chips.rekordbox_check++;
            counted.add(key);
          }
        } else {
          items.rekordbox_check.push(checkItem(t, group.length || 1));
          chips.rekordbox_check++;
          if (!t.hidden) counted.add(t.track_id);
        }
      }
      const g = todoListed(t, asked, s.never) ? todoGroup(t) : null;
      if (!g) continue;
      if (t.hidden) { hidden_count++; hiddenIn[g] = (hiddenIn[g] ?? 0) + 1; }
      else { chips[g]++; counted.add(t.track_id); }
      if (!t.hidden || show_hidden) items[g].push(withRow({ ...trackRow(t), group: g, detail: g === 'missing_file' ? itemDetail(s, t)
        : todoDetail(t, g, g === 'upgrade_ready' ? (plain) => autoDetail(s, t, sameTrackReason(t), plain) : undefined), free: todoFree(t, g),
        file_state: todoFileState(t), ...(g === 'upgrade_ready' ? { same_track: sameTrackReason(t) } : {}),
        ...(g === 'missing_file' ? { missing: missingView(s, t)! } : {}) }));
    }
    // stage D: the files CDJs play badly (a song listed there only, hidden as any item)
    const members = cdjMembers(s, true);
    const why = cdjAiff(s, [...members.keys()]);
    for (const t of s.tracks) {
      const problem = members.get(t.track_id);
      if (!problem) continue;
      if (t.hidden) { hidden_count++; hiddenIn.cdj = (hiddenIn.cdj ?? 0) + 1; }
      else { chips.cdj++; counted.add(t.track_id); }
      if (!t.hidden || show_hidden) items.cdj.push(withRow({ ...trackRow(t), group: 'cdj', detail: problem.short, free: false,
        file_state: todoFileState(t), cdj: problem, aiff: why.get(t.track_id) ?? null }, undefined,
        { state: s.rekordbox_state ?? 'ready', running: !!s.rekordbox_running }));
    }
    for (const q of questionItems(s)) { items.same_song.push(q); chips.same_song++; counted.add(q.track_id); }
    for (const d of duplicateItems(s)) { items.duplicate.push(d); chips.duplicate++; counted.add(d.track_id); }
    chips.all = counted.size;
    const groups = order.filter((k) => items[k].length && (everything || wanted.includes(k)))
      .map((k) => {
        const bulk = k === 'upgrade_ready' ? upgradeAll(items[k]) : k === 'cdj' ? cdjAll(items[k]) : null;
        return { key: k, label: LABELS[k][0], hint: LABELS[k][1], multi: MULTI_GROUPS.includes(k), items: items[k], n: items[k].length,
          head_action: groupAction(k, bulk?.all.n ?? 0, bulk?.stopped), ...bulk,
          ...(k === 'missing_file' ? missingAll(items[k]) : {}) };
      }) as Todo['groups'];
    const TODO_EMPTY: Record<string, string | undefined> = { all_lossless: 'Everything is lossless.',
      all_hidden: 'Only hidden tracks are left.', nothing_here: 'Nothing here.' };  // words.TODO_EMPTY
    const TODO_GROUP_EMPTY: Record<string, string> = { rekordbox_check: 'No checks are open in rekordbox.',
      missing_file: 'No files are missing.', same_song: 'No questions are waiting.', duplicate: 'No duplicates to look at.',
      upgrade_ready: 'No upgrades are ready.', cdj: 'No files that CDJs play badly.', not_found: 'No songs are without a version.',
      weak: 'No weak tracks.', good_lossy: 'No good lossy tracks.', fake: 'No fake lossless tracks.',
      other: 'Nothing else is in the way.' };  // words.TODO_GROUP_EMPTY: a listing of one group with nothing in it
    const empty = groups.length ? null : !s.tracks.length ? 'empty_library' as const : !everything
      ? 'nothing_here' as const : hidden_count ? 'all_hidden' as const : 'all_lossless' as const;
    const check_tracks = s.tracks.filter((t) => t.rekordbox_check).length;
    return { chips, filters: todoFilters(chips, wanted), check_tracks, sub: todoSub(chips, check_tracks), hidden_count, show_hidden, groups, empty,
      empty_text: !groups.length && wanted.length === 1 && TODO_GROUP_EMPTY[wanted[0]]
        ? (hiddenIn[wanted[0]] ? TODO_EMPTY.all_hidden! : TODO_GROUP_EMPTY[wanted[0]]) : empty ? TODO_EMPTY[empty] ?? null : null };
  }

  function linesProblem(lines: PlaylistLine[]): string | null {
    if (!Array.isArray(lines)) return 'Something is wrong with the list.';
    const names = new Set<string>();
    for (const l of lines) {
      if (!l.folder?.trim()) return 'Every playlist needs a folder name.';
      // the real rules (config._check_folder, after the name is trimmed)
      const name = l.folder.trim().normalize('NFC');
      if (fold(name) === 'not_lossless') return `"${name}" is reserved, pick another folder name.`;
      if (/[/\\:]/.test(name)) return 'Folder names cannot contain / \\ or :';
      if (name.startsWith('.')) return 'Folder names cannot start with a dot.';
      if (name.length > 100) return 'The folder name is longer than 100 characters.';
      if (names.has(fold(name))) return `Two playlists use the folder ${name}.`;
      names.add(fold(name));
    }
    return null;
  }

  function changePreview(lines: PlaylistLine[], changed: PlaylistLine | null = null, files?: SaveFiles | null): ChangePreview {
    const { reroutes, ...answer } = changeAnswer(lines);
    // the engine's views.playlist_change: the folders with their delta and whether to show it, the reroutes by route,
    // the words of the panel's heads and the line the change wrote
    const folders = changeFolders(answer.folders, lines);
    const items = saveItems(answer);
    // the count line is the answer to the save question's: the default save, or `files` (api.save_count)
    const tidy = answer.tidy && { ...answer.tidy, count_text: saveCount(items, files) };
    return { ...answer, tidy, folders, folders_text: foldersChange(folders.filter((f) => f.shown).length),
      routes: moveRoutes(reroutes), reroutes_text: tracksMove(reroutes.length), unknown_text: unknownText(answer.unknown),
      checklist_text: checklistText(answer.checklist), changed, items };
  }

  function changeAnswer(lines: PlaylistLine[]): Omit<ChangePreview, 'items' | 'folders' | 'folders_text' | 'routes' | 'reroutes_text'
    | 'unknown_text' | 'checklist_text' | 'changed' | 'tidy'>
    & { folders: { folder: string; before: number; after: number }[]; reroutes: ChangeReroute[];
      tidy: Omit<NonNullable<ChangePreview['tidy']>, 'count_text'> | null } {
    const checklist = (n: number, moves: boolean) => [n ? `${n} download${n === 1 ? '' : 's'}, counted toward your Qobuz limit`
      : 'No downloads, no Qobuz quota used', 'Nothing is deleted',
    ...(moves ? ['Files move only if you choose to', 'Moves can be undone on this page'] : ['Happens at the next sync, not right away'])];
    const base = { folders: [], tidy: null, renames: [], reroutes: [], new_downloads: 0, days: 0, stopped: 0, unknown: [],
      problem: linesProblem(lines), lines, version: versionHash() };
    const old = s.playlists;
    const added = lines.filter((l) => !old.some((o) => o.link === l.link));
    const off = lines.filter((l) => !l.enabled && old.some((o) => o.link === l.link && o.enabled));
    const { renames, moved } = retargets(s, lines);
    const changed = s.tracks.filter((t) => moved.has(t.track_id));
    // as the backend: tracks with a file are on the tidy list, the others only land somewhere else later
    // … except a file that already sits in its new folder
    const rows = changed.filter((t) => hasFile(t) && (t.at ?? t.folder) !== moved.get(t.track_id)!.to).map((t) => tidyRow(s, t, moved.get(t.track_id)!.to, moved.get(t.track_id)!.by));
    const reroutes = changed.filter((t) => !hasFile(t)).map((t) => {
      const track = { track_id: t.track_id, artist: t.artist, title: t.title, cover_url: trackRow(t).cover_url,
        downloaded: false, quality: trackRow(t).quality, quality_label: trackRow(t).quality_label,
        never: s.never.includes(t.track_id) };
      return { ...track, ...playlistTrackMarks(track), from: t.folder, to: moved.get(t.track_id)!.to };
    });
    const offers = renameOffers(s, renames, lines);
    const saveHead = saveHeadline(rows.length);
    const tidy = rows.length ? { headline: saveHead, rows, rekordbox: [...REKORDBOX], undo_note: UNDO_NOTE } : null;
    if (changed.length) {
      const fs = [...new Set(changed.flatMap((t) => [moved.get(t.track_id)!.to, t.folder]))];
      const folders = s.playlists.map((p) => p.folder).filter((f) => !fs.includes(f)).map((f) => {
        const n = s.tracks.filter((t) => t.folder === f).length;
        return { folder: f, before: n, after: n };
      });
      const pairs = new Set(changed.map((t) => `${t.folder}\u0000${moved.get(t.track_id)!.to}`));
      // a rename: every song follows its playlist's new name (wherever its file sits)
      const asRename = renames.length > 0
        && changed.every((t) => renames.some(([was, now]) => was === t.folder && now === moved.get(t.track_id)!.to));
      const n = reroutes.length;
      const tracksWill = n === 1 ? '1 track will' : `${n} tracks will`;
      const first = reroutes[0];
      const kind = asRename ? 'rename' : rows.length ? 'moves' : 'reroute';
      const headline = rows.length ? saveHead : asRename ? `${tracksWill} go to the new folder name`
        : pairs.size === 1 ? `${tracksWill} go to ${first.to} instead of ${first.from}` : `${tracksWill} go to another folder`;
      return { ...base, kind, headline, tidy, renames: offers, reroutes, checklist: checklist(0, kind !== 'reroute'),
        folders: [...fs.map((f) => {
          const before = s.tracks.filter((t) => t.folder === f).length;
          return { folder: f, before, after: before + changed.filter((t) => moved.get(t.track_id)!.to === f).length
            - changed.filter((t) => t.folder === f).length };
        }), ...folders] };
    }
    if (added.length) {
      const n = added.length * 24;
      const days = Math.max(1, Math.ceil(n / s.qobuz.limit));
      return { ...base, kind: 'add', new_downloads: n, days, checklist: checklist(n, false), renames: offers,
        headline: `${n} new downloads, about ${days} day${days === 1 ? '' : 's'} at the current limit` };
    }
    if (off.length) {
      // as the engine: a folder's count is made of the playlists that are on, so a switched-off one counts 0 (its
      // files do not go anywhere); a song another playlist that is on holds is not stopped
      const stopped = s.tracks.filter((t) => off.some((o) => o.folder === t.folder)
        && !t.playlists.some((f) => f !== t.folder && lines.some((l) => l.enabled && l.folder === f))).length;
      return { ...base, kind: 'switch_off', headline: 'Left out of the sync, its files stay', checklist: checklist(0, false),
        renames: offers, stopped, folders: off.map((o) => ({ folder: o.folder,
          before: s.tracks.filter((t) => t.folder === o.folder).length, after: 0 })) };
    }
    return { ...base, kind: 'none', headline: 'Nothing changes in your library', checklist: checklist(0, false), renames: offers };
  }

  // page overrides (src/pages/*/fake.ts)
  for (const mod of Object.values(pageFakes)) {
    for (const [name, factory] of Object.entries(mod.overrides ?? {})) {
      const k = name as keyof Bridge;
      if (factory && k in h) (h as any)[k] = (factory as any)(ctx, h[k]);
    }
  }

  // methods the engine doesn't answer (s.unanswered): the window gets what client.ts gives for a call that throws
  for (const name of s.unanswered ?? []) {
    const k = name as keyof Bridge;
    if (k in h) (h as any)[k] = async () => fail('crashed', CRASHED_MESSAGE);
  }

  // the library methods answer no_library while no music folder is bound, as the engine's bridge does
  for (const name of LIBRARY_METHODS) {
    const k = name as keyof Bridge;
    const real = (h as any)[k];
    if (typeof real !== 'function') throw new Error(`LIBRARY_METHODS names ${name}, which the fake bridge doesn't have`);
    (h as any)[k] = (...args: unknown[]) => {
      const music = s.setup.music;
      if (music.state === 'ok') return real(...args);
      return Promise.resolve(fail('no_library', music.state === 'missing' ? musicMissing(music.path!) : NOT_CHOSEN));
    };
  }

  // scenarios that start with a job already running
  const at = (fn: () => void) => fn();   // at once, so the first job_status() already sees the job
  if (baseScenario === 'syncing') at(() => startReplay(SYNC_START_LINE, { preRun: SYNC_LINES.downloading }));
  if (baseScenario === 'pause') at(() => startReplay(SYNC_START_LINE, { preRun: SYNC_LINES.inPause, freeze: SYNC_LINES.inPause }));
  if (baseScenario === 'break') {
    at(() => {
      startReplay(SYNC_START_LINE, { preRun: SYNC_LINES.sourceBeforePause, freeze: SYNC_LINES.sourceBeforePause });
      job?.record({ type: 'Waiting', kind: 'break', label: 'Longer break to protect your Qobuz account',
        remaining: 690, total: 720, service: 'qobuz' });
    });
  }
  if (baseScenario === 'stopped') {
    at(() => {
      // the second song's search is waiting its turn (the recording's sixth search wait)
      startReplay(SYNC_START_LINE, { events: STREAMS.stopped, preRun: lineOf(STREAMS.stopped, (e) => e.type === 'Waiting', 5) });
      if (job) job.stopping = true;
    });
  }
  if (TERMINAL_SCENARIOS[scenario]) at(() => terminalJob(TERMINAL_SCENARIOS[scenario]));
  if (scenario === 'sync:auto-running') {
    // the sync is in its last phase, frozen with 3 of the batch's tracks done (the 4th is in work)
    at(() => {
      const a = autoSync();
      const line = lineOf(a.events!, (e) => e.type === 'BatchProgress', 3);
      startReplay(SYNC_START_LINE, { ...a, preRun: line, freeze: line });
    });
  }
  if (baseScenario === 'folders_importing') {
    // an import already running, held half way through reading the tags until Stop
    at(() => {
      const total = s.imp.folders.reduce((n, f) => n + (f.kind === 'import' ? f.waiting : 0), 0);
      beginImport({ resume: { phase: 'tags', done: 340 }, hold: true });
      s.imp.phase = 'tags';
      job?.record({ type: 'ImportProgress', phase: 'tags', done: 340, total, unreadable: 0, text: phaseLine('tags', 340, total),
        share: phaseShare('tags', 340, total) });
    });
  }
  if (baseScenario === 'finished') {
    at(() => {
      startReplay(SYNC_START_LINE, { preRun: STREAMS.sync.length });
    });
  }
  Object.defineProperty(h, '_ctx', { value: ctx, enumerable: false });
  return h as Handlers & { _ctx: FakeContext };
}

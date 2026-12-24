// T6, the fake's half (issue 39, phase 2): what the fake bridge answers, and the result of every job it finishes, must
// validate against the schema generated from discjockey/hub/shapes/ (schemas.gen.json), so the fake cannot show a field
// the engine lacks. The engine's half is the tests' check mode (discjockey/hub/shapes/__init__.py, note_answer).
//
// The sweep calls every mapped method in every scenario. Scenarios are independent (each opens its own fake), so they
// are dealt to `SHARDS` test files (schemas.<n>.test.ts), which vitest runs side by side; schemaCheck.test.ts pins that
// those files together cover every scenario, and tests the checker itself.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Ajv2020 from 'ajv/dist/2020';
import schemas from '../schemas.gen.json';
import { CONTRACT_METHODS } from '../contract';
import type { HubEvent } from '../events';
import { SCENARIOS, createFakeBridge, pageScenarios } from './bridge';

const defs = (schemas as { $defs: Record<string, unknown> }).$defs;
const answers = (schemas as { answers: Record<string, string> }).answers;
const results = (schemas as { results: Record<string, string> }).results;
const ajv = new Ajv2020({ strict: false, allErrors: true });
const validators = new Map<string, ReturnType<Ajv2020['compile']>>();

/** The problems of `value` against the shape or alias `name` ("" when it fits). */
export function problems(name: string, value: unknown): string {
  if (!validators.has(name)) validators.set(name, ajv.compile({ $ref: `#/$defs/${name}`, $defs: defs }));
  const check = validators.get(name)!;
  return check(value) ? '' : ajv.errorsText(check.errors);
}

const contract = new Set<string>(CONTRACT_METHODS);
/** The mapped methods of the window's contract (a cli-first method like `freshness` has no fake). */
export const mapped = Object.keys(answers).filter((m) => contract.has(m));

/** The arguments each mapped method is called with (a read with no argument needs none). */
const CANDIDATE = {
  source: 'qobuz', id: 'q9', title: 'Get Naughty', artist: 'Armin Hermann', duration_s: 268, url: null, isrc: null, album: null,
  label: null, image_url: null, key: 'qobuz:q9', cand_id: 'cand:qobuz:q9', source_name: 'Qobuz', length_diff_s: 0, can_preview: false, score: 1,
  matches: true, length_ok: true, current: false, rejected: false, length_tone: 'good', match_tone: 'good', can_use: true,
  no_preview_text: 'Qobuz versions have no preview.', line_text: 'Armin Hermann',
};
// The methods of one scenario share one fake, in this order: reads first, then the writes that keep the songs'
// files, then the ones that replace or reject a file (a later call sees what an earlier one did).
export type Bridge = Record<string, (...a: unknown[]) => Promise<Record<string, unknown>>>;
/** A method's arguments: fixed, or taken from the fake's own data (a version the fake hands out, a line it holds). */
type Args = unknown[] | ((bridge: Bridge) => Promise<unknown[]>);
const LINES = [{ folder: 'Hard_Bounce', link: 'https://open.spotify.com/playlist/0DiscjockeyExampleList', enabled: true }];
type Dup = { group_id: string; files: { file_id: number; path: string }[] };
/** The first duplicate group To-do shows, or a made-up one the fake refuses. */
async function duplicate(b: Bridge): Promise<Dup> {
  const todo = (await b.todo('duplicate', true)) as { groups?: { items?: { pair?: Dup; group: string }[] }[] };
  return todo.groups?.flatMap((g) => g.items ?? []).find((i) => i.group === 'duplicate' && i.pair)?.pair ?? { group_id: 'dup:0,0', files: [{ file_id: 0, path: '' }] };
}
/** The first AIFF batch To-do shows (a batch to check), or 1. */
async function batchId(b: Bridge): Promise<number> {
  const todo = (await b.todo('rekordbox_check', true)) as { groups?: { items?: { batch?: { id: number } | null }[] }[] };
  return todo.groups?.flatMap((g) => g.items ?? []).find((i) => i.batch)?.batch?.id ?? 1;
}
/** The stopped batch a group's head offers to resume, or `batchId` where none is stopped. */
async function stoppedBatchId(b: Bridge): Promise<number> {
  const todo = (await b.todo('all', true)) as { groups?: { stopped?: { batch_id: number } | null }[] };
  return todo.groups?.find((g) => g.stopped)?.stopped?.batch_id ?? batchId(b);
}
/** The first track the sync plan holds (the fake refuses `never_download` for one it does not plan), or 't2'. */
async function planned(b: Bridge): Promise<string> {
  const p = (await b.sync_preview()) as { groups?: { actions?: { track_id: string }[] }[]; never?: { track_id: string }[] };
  return p.groups?.flatMap((g) => g.actions ?? [])[0]?.track_id ?? p.never?.[0]?.track_id ?? 't2';
}
/** The last song of the Library (Move to Trash forgets it; the other samples name t2 and must still find theirs). */
async function lastTrack(b: Bridge): Promise<string> {
  const lib = (await b.library('all', null, '', 'all', null)) as { rows?: { track_id: string }[] };
  return lib.rows?.[lib.rows.length - 1]?.track_id ?? 't1';
}
/** `start_sync(plan_id, selected)`: the plan the fake shows, with nothing ticked (a quiet sync). */
async function startSyncArgs(b: Bridge): Promise<unknown[]> {
  return [((await b.sync_preview()) as { plan_id: string | null }).plan_id, []];
}
export const SAMPLE_ARGS: Record<string, Args> = {
  dashboard: [], sidebar: [], library: ['all', null, '', 'all', null], sync_preview: [], job_status: [], job_events: ['job:00000c0d', 0], playlists: [],
  limits: ['qobuz'], limits_what_if: ['qobuz', 60, 0], runs: [], run: ['last'], spectrum: ['t1', 'current'],
  edit_favourites: ['add', ['playlist:0DiscjockeyExampleList'], 1],
  set_crate_shown: ['/Users/you/Music/Rekordbox Library/Hardtechno', true],
  set_crates_shown: [['/Users/you/Music/Rekordbox Library/Hardtechno'], null],
  stop_refresh: [], stop: [], stop_sign_in: [], refresh: [false], start_sync: startSyncArgs, save_limits: ['qobuz', 60, 0],
  mark_warnings_seen: ['qobuz'], rescan_library: [],
  todo: ['all', true], track: ['t2'], missing_files_preview: [['t1', 't2'], 'download_again'], move_to_trash_preview: [['t1', 't2']], upgrade_preview: [['t1', 't2']], undo_upgrade_preview: [['t2']], reject_preview: ['t2'],
  hide: [['t2'], true], never_download: async (b) => [[await planned(b)], true], upgrade: [['t2'], 'same_track'], undo_upgrade: [['t2']],
  upgrade_all: [], rekordbox_checked: [['t2']], missing_files: [['t1', 't2'], 'download_again'], move_to_trash: async (b) => [[await lastTrack(b)]],
  add_bought_file: ['t2', '/Users/you/Downloads/t2.flac'], use_candidate: ['t2', CANDIDATE],
  use_link: ['t2', 'https://www.youtube.com/watch?v=abcdefghijk'], reject_current: ['t2'],
  // E7d: setup, settings, the music folder, watched folders and the import, tidy-up, reads with network, AIFF
  setup_status: [], check_music_folder: ['/Users/you/Music/Discjockey'], retry_music_folder: [], rekordbox_status: [],
  app_update: [], downloads_view: [], find_logins: ['youtube'], setup_check_tools: [], watched_folders: [], import_status: [],
  check_import_folder: ['/Volumes/Example Drive/Music'], removal_preview: [2], tidy_preview: [], move_batches: [],
  undo_preview: [1], search_candidates: ['t2'], preview: ['t2', { ...CANDIDATE, source: 'youtube_music', can_preview: true }],
  add_playlist: ['https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M'], preview_playlist_change: [LINES],
  aiff_plan: [{ kind: 'lossless', view: 'all', key: null }], setup_skip_import: [],
  tidy_up: async (b) => {   // the files the fake's own tidy-up ticks
    const rows = ((await b.tidy_preview()) as { rows?: { ticked: boolean; file_id: number; from_path: string }[] }).rows;
    return [(rows ?? []).filter((r) => r.ticked).map((r) => [r.file_id, r.from_path])];
  },
  undo_moves: [1], start_import: [], answer_same_song: ['t7', 'own:211', true],
  keep_file: async (b) => { const d = await duplicate(b); return [d.group_id, d.files[0].file_id, d.files.map((f) => f.path)]; },
  keep_duplicates: async (b) => { const d = await duplicate(b); return [d.group_id, d.files.map((f) => f.path)]; },
  convert: [['t2'], 'library'], rename: [['t2']], make_aiff: [{ kind: 'lossless', view: 'all', key: null }],
  batch_resume: async (b) => [await stoppedBatchId(b)], batch_undo: async (b) => [await batchId(b)],
  save_playlists: async (b) => [LINES, ((await b.playlists()) as { version: string }).version, null],
  set_read_liked_music: [true], add_liked_music: [], set_auto_upgrade: [true],
  sync_scope: [], set_sync_scope: [[], ['kind:weekly']],
  setup_account: ['youtube', 'chrome', null], account_sign_in: ['soundcloud', 'chrome', null], qobuz_check_login: [],
  setup_save_client_id: ['0123456789abcdef0123456789abcdef'], setup_spotify_login: [],
  setup_qobuz_login: ['dj@example.com', 'secret'], update_tools: [], rollback_tools: [],
  add_watched_folder: ['/Volumes/Example Drive/Old'], remove_watched_folder: [2], setup_forget_account: ['youtube'],
  spotify_sign_out: [], setup_skip_qobuz: [], setup_skip_spotify: [], set_music_folder: ['/Users/you/Music/Discjockey'],
  // E7e: the reads that answer `{}` and belong to no area
  show_in_finder: ['t2', 'current'], reveal: ['Library/House'], open_licenses: [], open_privacy_settings: [],
  open_external: ['https://example.com/'],
  open_report: async (b) => [((await b.runs()) as { runs?: { run_id: string }[] }).runs?.[0]?.run_id ?? '2026-01-01_000000'],
};
/** Why a mapped method cannot be called with fixed arguments. */
export const NO_SAMPLE: Record<string, string> = {};
/** Sampled methods the fake refuses in every scenario, with why (the last resort: fix the sample first). */
export const ONLY_REFUSED: Record<string, string> = {};
/** The sampled method's answer is proven against its shape in `normal`, unless the fake refuses it there: then in the
 *  scenario named here. Each shard fails when a method it owes the proof of was only refused (fix its sample). */
export const PROVEN_ELSEWHERE: Record<string, string> = {
  keep_file: 'todo_duplicates', keep_duplicates: 'todo_duplicates', upgrade_all: 'dashboard:grown',
  set_crate_shown: 'library:crates_held', set_crates_shown: 'library:crates_held', batch_resume: 'todo:cdj-resume',
};
export const provedIn = (method: string): string => PROVEN_ELSEWHERE[method] ?? 'normal';

/** A scenario that holds one answer back for ever, to show the page's loading state (the fake's own, by design). */
export const HELD: Record<string, string[]> = {
  'limits:loading': ['limits'], 'settings:loading': ['downloads_view', 'setup_check_tools', 'watched_folders'],
  // a waiting sign-in and a running tool update never finish, to show the busy line
  'settings:yt-waiting': ['account_sign_in'], 'setup:downloads-waiting': ['account_sign_in'],
  'setup:downloads-cancelled': ['account_sign_in'], 'setup:spotify-waits': ['setup_spotify_login'],
  'settings:tools-updating': ['update_tools', 'rollback_tools'], 'settings:tools-going-back': ['update_tools', 'rollback_tools'],
};

export const scenarios = (): string[] => [...SCENARIOS, ...Object.keys(pageScenarios())];
export const SHARDS = 8;
/** The scenarios of shard `n`: dealt one by one, so the heavy ones at the head of the list are spread. */
export const shardOf = (n: number): string[] => scenarios().filter((_, i) => i % SHARDS === n);
export const sampled = Object.keys(SAMPLE_ARGS).filter((m) => mapped.includes(m));

/** The fake's clock is stepped by `STEP_MS` up to `STEPS` times until a call has answered and its job has finished. */
const STEP_MS = 1_000;
const STEPS = 600;

/** One fake of a scenario and the events it sent: building one is the slow part, so a scenario's methods share it. */
export type Fake = { bridge: Bridge; events: HubEvent[] };
export function openFake(scenario: string): Fake {
  const events: HubEvent[] = [];
  const bridge = createFakeBridge(scenario, { speed: 1000, emit: (e) => events.push(e) }) as unknown as Bridge;
  return { bridge, events };
}

type Maps = { answers: Record<string, string>; results: Record<string, string> };

/** What one call found: `bad` is the problems ("" when the answer fits) and `checked` is true when the answer was a
 *  real answer (an ok read or a finished job) rather than a refusal; a refusal is checked against `Fail` too. */
type Found = { bad: string; checked: boolean };

/** Calls `method` on a fake of `scenario`; the problems of its answer against `maps.answers[method]`, or, for a job,
 *  of its result (ok or not) against `maps.results[kind]`; a refusal (`ok: false`) against `Fail` (`CliFail` for a
 *  `bad_args`), which does not count as the method being checked. */
export async function fakeProblems(method: string, how: Args, fake: Fake, maps: Maps): Promise<Found> {
  const { bridge, events } = fake;
  const args = typeof how === 'function' ? await how(bridge) : how;
  const promise = bridge[method](...args);
  let first: Record<string, unknown> | undefined;
  void promise.then((v) => { first = v; });
  // Step the clock until the answer is there (a call does not run the fake's idle timers for ten virtual minutes).
  for (let t = 0; t < STEPS && !first; t++) await vi.advanceTimersByTimeAsync(STEP_MS);
  if (!first) return { bad: `${method}: no answer`, checked: false };
  const { ok, ...answer } = first;
  if (ok !== true) return { bad: problems(first.kind === 'bad_args' ? 'CliFail' : 'Fail', first), checked: false };
  const keys = Object.keys(answer);
  if (keys.length === 1 && keys[0] === 'job_id') {   // a J method: follow the job to its JobFinished
    const finished = () => events.find((e) => e.type === 'JobFinished' && e.job_id === answer.job_id);
    for (let t = 0; t < STEPS && !finished(); t++) await vi.advanceTimersByTimeAsync(STEP_MS);
    const done = finished();
    if (done?.type !== 'JobFinished') return { bad: `${method}: the job never finished`, checked: false };
    if (done.result == null) return { bad: '', checked: true };
    const name = maps.results[done.kind];
    return { bad: name ? problems(name, done.result) : `job kind ${done.kind} has no result shape`, checked: true };
  }
  return { bad: problems(maps.answers[method], answer), checked: true };
}

/** The test of one shard: every mapped method with a sample, in each of its scenarios (all but the ones a scenario
 *  holds back for ever). */
export function sweepShard(n: number): void {
  describe(`the fake bridge answers fit their schemas, shard ${n + 1} of ${SHARDS}`, () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => { vi.useRealTimers(); });

    it('every mapped method with a sample, in every scenario', async () => {
      const found: string[] = [];
      const unproven: string[] = [];   // owed a real answer here (provedIn) and only refused
      const stale: string[] = [];      // in ONLY_REFUSED, yet answered
      for (const scenario of shardOf(n)) {
        const fake = openFake(scenario);
        for (const method of sampled.filter((m) => !HELD[scenario]?.includes(m))) {
          const one = await fakeProblems(method, SAMPLE_ARGS[method], fake, { answers, results });
          if (one.bad) found.push(`${method} in ${scenario}: ${one.bad}`);
          if (method in ONLY_REFUSED) { if (one.checked) stale.push(`${method} in ${scenario}`); }
          else if (provedIn(method) === scenario && !one.checked) unproven.push(`${method} in ${scenario}`);
        }
      }
      expect(found).toEqual([]);
      // a method that is only ever refused was never checked against its answer shape: fix its sample
      expect(unproven, 'sampled but refused where its answer shape is proven').toEqual([]);
      expect(stale, 'ONLY_REFUSED holds an answered method').toEqual([]);
    }, 300_000);
  });
}

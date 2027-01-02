// Engine and hub events, exactly as tests/fixtures/hub_events.schema.json (spec §6.4, contract "Events").
import type { AppUpdate, Blocks, Browser, LoginOffer, PlannedAction, PlaylistService, ProblemKind, ProblemWords, Result,
  ResultBadge, ResultCounts } from './types';

export type SourceTrack = { id: string; title: string; artists: string[]; album: string; image_url: string | null;
  duration_ms: number; isrc: string | null; service: string; link: string | null; streamable: boolean;
  /** SoundCloud: only the Go+ account plays the whole track (a free try would download a 30 s preview) */
  account_only: boolean };
export type Action = { kind: 'acquire' | 'adopt_bought' | 'upgrade' | string; track_id: string;
  folder: string; track: SourceTrack; order: [number, number]; src: string | null; dest_dir: string | null;
  aliases: string[]; reason: string; qobuz_id: string | null;
  /** the playlist's own SoundCloud / YouTube Music upload of the song, tried after Qobuz (null: none) */
  upload: SourceTrack | null };
/** What happened to a move a job handled (`MovesProgress.outcome`). */
export type MoveOutcome = 'moved' | 'skipped' | 'failed';
export type Step = 'search' | 'download' | 'check' | 'convert' | 'analyse' | 'compare';
export type HubEvent =
  | { type: 'RunStarted'; total: number; actions: PlannedAction[] }
  /** A song's turn. The words are the engine's (a log written before them lacks them): `name` "Artist, Artist – Title";
   *  `steps` the names of its steps in order (none: a bought file); `text` what it is doing until its first step;
   *  `after_text` how many come after it; `position_text` which one of the run it is ("4 of 6"); `share` 0..1 of the
   *  run behind when it starts; `downloads_left` how many downloads still run today, this one's included; `left_text`
   *  how long those take ("~25 min left", null when none is left) */
  | { type: 'ActionStarted'; index: number; total: number; action: Action; name?: string; steps?: string[];
      text?: string; after_text?: string; position_text?: string; share?: number | null; downloads_left?: number;
      left_text?: string | null }
  /** `text`: what the step does, without the "…"; `number`: its place among the song's `steps`, from 1 (a log written
   *  before them lacks both) */
  | { type: 'StepChanged'; track_id: string; step: Step; text?: string; number?: number }
  /** `text`: "3.2 of 41.0 MB", "0:05 of 3:12"; `share`: 0..1, null without a size; `left_text`: "12 s left" of a
   *  download, null while it can't be said (a log written before them lacks all three) */
  | { type: 'Progress'; track_id: string; step: Step; done: number; total: number | null; unit: 'bytes' | 'seconds';
      text?: string; share?: number | null; left_text?: string | null }
  | { type: 'Waiting'; kind: 'search' | 'between' | 'break' | 'fallback'; label: string; remaining: number;
      total: number; service: string }
  | { type: 'SourceChosen'; track_id: string; source: string; query_kind: 'exact' | 'isrc' | 'name' | 'fallback' | 'chosen' | 'upload';
      title: string; duration_s: number | null;
      /** `source_name`: the source by name ("YouTube Music"); `from_text`: with how it was found (a log written before
       *  them lacks both) */
      source_name?: string; from_text?: string }
  | { type: 'Checked'; track_id: string; file_duration_s: number; track_duration_s: number; codec: string;
      ok: boolean;
      /** the check as a line; null when a length is not known (a log written before it lacks it) */
      text?: string | null }
  /** `text`: "Qobuz 12 of 60 today" (a log written before it lacks it) */
  | { type: 'AccountUsage'; service: string; used: number; allowance: number; text?: string }
  /** `steps`: as at the song's start; `badge`: what the finished song's card says of the result, as `run()`'s rows
   *  carry it; `share`: 0..1 of the run behind with this song; `counts`: how many of the run's results so far fall
   *  under each filter, this song included, so that the newest stands (a log written before them lacks all four) */
  | { type: 'ActionFinished'; action: Action; result: Result; steps?: string[]; badge?: ResultBadge;
      share?: number | null; counts?: ResultCounts }
  /** the run is over and its report filed: `kind` the report's, `crashed` whether it holds a crash note, `title_text` how
   *  it ended ("Sync stopped"), the run's `end.title_text` (a log written before them lacks all three) */
  | { type: 'RunFinished'; exit_code: number; report_path: string; kind?: string; crashed?: boolean; title_text?: string }
  | { type: 'Message'; level: 'info' | 'warning' | 'debug'; text: string }
  /** `text`: "Reading your playlists · 2 of 7 · Powertrance" (a log written before it lacks it) */
  | { type: 'ReadingPlaylist'; index: number; total: number; folder: string; text?: string }
  | { type: 'MovesProgress'; batch_id: number; done: number; total: number;
      /** the same over the whole job, which may run several batches (a save: a batch per folder rename, then the files); the total is the moves asked, so it never shrinks between batches */
      job_done: number; job_total: number;
      /** what happened to the move just handled (the `job_done`th of the job): it moved, was skipped (changed since the list was shown, not found, name taken, ... at its turn or already at planning) or failed (the disk refused it) */
      outcome: MoveOutcome }
  /** a running batch (AIFF, the sync's last phase, a New track / Discard list, a batch's undo, Move to Trash): `done` of `total` handled; `track_id`/`name` the one in work (null after the last); `batch_id` 0 where there is no batch record (New track, Discard, Trash) */
  | { type: 'BatchProgress'; batch_id: number; done: number; total: number; track_id: string | null; name: string | null;
      /** what is going on and how far it is, in the batch's own word (words.batch_progress): "Making AIFF" / "3 of 5 made AIFF", "Discarding" / "3 of 5 discarded"; never empty */
      lead: string; count: string;
      /** 0..1, null for an empty batch (a log written before it lacks it) */
      share?: number | null }
  | { type: 'ImportProgress'; phase: 'scan' | 'facts' | 'tags' | 'sound' | 'link'; done: number; total: number; unreadable: number; text: string; share: number | null }
  | { type: 'JobStarted'; job_id: string; kind: string; track_id: string | null; batch_kind: 'upgrade' | 'convert' | 'mixed' | null }
  | { type: 'JobFinished'; job_id: string; kind: string; ok: boolean; problem: ProblemKind | null; message: string;
      result: any | null; service?: PlaylistService | null;
      /** the problem as a page says it; null when the job went well (the engine always sends it; a log written before it lacks it) */
      said?: ProblemWords | null }
  /** another process's job holds the library (`job`, `kind` and `line` name it from the registry; all null for a holder with no registry entry, and when `running` is false); `text` is what the banner says of it (the engine's words: "Sync running in the Terminal · 4 of 60") and `sentence_text` the same as a sentence, both null when `running` is false */
  | { type: 'ConsoleBusy'; running: boolean; job: string | null; kind: string | null; line: string | null; text: string | null;
      where: string | null; sentence_text: string | null }
  /** what the running jobs keep from starting has another answer (`job_status().blocks`); the window's alone, in no job's file */
  | { type: 'BlocksChanged'; blocks: Blocks }
  | { type: 'FileDropped'; name: string; path: string | null; readable: boolean; message: string }
  /** `text`: what the panel says meanwhile (the engine's words); `hint_text`: its quieter line while it waits (where to sign in, how long Discjockey watches), null while it checks; `offer`: the `none` offer for the browser, what the panel offers if the sign-in ends without a login */
  | { type: 'SignInPhase'; service: 'youtube' | 'soundcloud'; phase: 'waiting' | 'checking'; browser: Browser;
      browser_name: string; text: string; hint_text: string | null; offer: LoginOffer }
  /** `about_text`, `link_text`, `panel_text`: the About row's state, the link's words and the panel's "Up to date" (the engine's) */
  | { type: 'AppUpdate'; state: AppUpdate['state']; current: string; latest: string | null; url: string | null;
      about_text: string | null; link_text: string | null; panel_text: string | null }
  /** a watched folder came or went while the window is open (a drive plugged in or ejected): `away` folders now */
  | { type: 'DrivesChanged'; away: number };
export type EventOf<T extends HubEvent['type']> = Extract<HubEvent, { type: T }>;

/** The 23 names, same order as the schema's oneOf. */
export const EVENT_TYPES = ['RunStarted', 'ActionStarted', 'StepChanged', 'Progress', 'Waiting', 'SourceChosen',
  'Checked', 'AccountUsage', 'ActionFinished', 'RunFinished', 'Message', 'ReadingPlaylist', 'MovesProgress', 'BatchProgress', 'ImportProgress', 'JobStarted', 'JobFinished', 'ConsoleBusy',
  'BlocksChanged', 'FileDropped', 'SignInPhase', 'AppUpdate', 'DrivesChanged'] as const satisfies readonly HubEvent['type'][];

/** Runtime copy of the field names above, so a renamed field breaks a test (spec §9). */
export const EVENT_FIELDS: { [T in HubEvent['type']]: readonly (keyof EventOf<T>)[] } = {
  RunStarted: ['type', 'total', 'actions'],
  ActionStarted: ['type', 'index', 'total', 'action', 'name', 'steps', 'text', 'after_text', 'position_text', 'share',
    'downloads_left', 'left_text'],
  StepChanged: ['type', 'track_id', 'step', 'text', 'number'],
  Progress: ['type', 'track_id', 'step', 'done', 'total', 'unit', 'text', 'share', 'left_text'],
  Waiting: ['type', 'kind', 'label', 'remaining', 'total', 'service'],
  SourceChosen: ['type', 'track_id', 'source', 'query_kind', 'title', 'duration_s', 'source_name', 'from_text'],
  Checked: ['type', 'track_id', 'file_duration_s', 'track_duration_s', 'codec', 'ok', 'text'],
  AccountUsage: ['type', 'service', 'used', 'allowance', 'text'],
  ActionFinished: ['type', 'action', 'result', 'steps', 'badge', 'share', 'counts'],
  RunFinished: ['type', 'exit_code', 'report_path', 'kind', 'crashed', 'title_text'],
  Message: ['type', 'level', 'text'],
  ReadingPlaylist: ['type', 'index', 'total', 'folder', 'text'],
  MovesProgress: ['type', 'batch_id', 'done', 'total', 'job_done', 'job_total', 'outcome'],
  BatchProgress: ['type', 'batch_id', 'done', 'total', 'track_id', 'name', 'lead', 'count', 'share'],
  ImportProgress: ['type', 'phase', 'done', 'total', 'unreadable', 'text', 'share'],
  JobStarted: ['type', 'job_id', 'kind', 'track_id', 'batch_kind'],
  JobFinished: ['type', 'job_id', 'kind', 'ok', 'problem', 'message', 'result', 'service', 'said'],
  ConsoleBusy: ['type', 'running', 'job', 'kind', 'line', 'text', 'where', 'sentence_text'],
  BlocksChanged: ['type', 'blocks'],
  FileDropped: ['type', 'name', 'path', 'readable', 'message'],
  SignInPhase: ['type', 'service', 'phase', 'browser', 'browser_name', 'text', 'hint_text', 'offer'],
  AppUpdate: ['type', 'state', 'current', 'latest', 'url', 'about_text', 'link_text', 'panel_text'],
  DrivesChanged: ['type', 'away'],
};
export const ACTION_FIELDS: readonly (keyof Action)[] = ['kind', 'track_id', 'folder', 'track', 'order', 'src',
  'dest_dir', 'aliases', 'reason', 'qobuz_id', 'upload'];
export const TRACK_FIELDS: readonly (keyof SourceTrack)[] = ['id', 'title', 'artists', 'album', 'image_url',
  'duration_ms', 'isrc', 'service', 'link', 'streamable', 'account_only'];
export const RESULT_FIELDS: readonly (keyof Result)[] = ['section', 'folder', 'artist', 'title', 'track_id', 'note',
  'status', 'source', 'cutoff_hz', 'path', 'error_kind', 'found_status'];

type Listener = (e: HubEvent) => void;
const listeners = new Set<Listener>();

type Sink = { queue?: HubEvent[]; onEvent(e: HubEvent): void };
declare global {
  interface Window { dj?: Sink }
}

/** Sends one event to every subscriber; a failing subscriber never stops the others. */
export function dispatch(e: HubEvent): void {
  if (!e || typeof e !== 'object' || typeof (e as { type?: unknown }).type !== 'string') return;
  for (const fn of [...listeners]) {
    try {
      fn(e);
    } catch (err) {
      if (import.meta.env.DEV) console.warn('event listener failed', err);
    }
  }
}

/** Drains the inline script's window.dj.queue, then routes window.dj.onEvent to dispatch. */
export function installEventSink(): void {
  const old = window.dj;
  const queued = old?.queue ?? [];
  window.dj = { onEvent: dispatch };
  for (const e of queued) dispatch(e);
}

/** Subscribe; returns unsubscribe. */
export function onEvent(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

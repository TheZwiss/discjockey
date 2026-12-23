// All shared copy in one place: plain English, short, sentence case, "you" voice (plan Part C "Copy").
import type { EmptyKind, PlanCounts, PlaylistService, ProblemWords, SourceHow } from './bridge/types';

export type CopyAction = { label: string; href: string };

/** A crash that ended or refused a sync is headed as the sync's (ProblemCard `sync`). */
export const SYNC_CRASHED = 'The sync stopped unexpectedly';
export const CRASHED_MESSAGE = 'Something went wrong. Try again.';
/** The toast of a switch that couldn't be stored; the engine's message goes under it. */
export const COULDNT_SAVE = "Couldn't save that.";
export const NOT_WHILE_SYNC = "Not while a sync runs. Try again when it's finished.";

/** The words of a failure the window makes itself because the bridge call threw or answered nonsense: what the engine
 *  says of a crash with CRASHED_MESSAGE (pinned by client.test.ts). */
export const WINDOW_CRASH: ProblemWords = { title_text: 'Something went wrong', detail_text: 'Try again.',
  action: { label: 'Open report', goto: 'report' } };
/** The words of a refusal the window makes itself: its own line is the headline. */
export const saidByWindow = (title_text: string): ProblemWords => ({ title_text, detail_text: null, action: null });

/** How a download's source was found, in words (plan D11, binding): the Sync card's from line and the details' Source
 *  line under its value. A fallback search is a name search, so it says the same as `name`. */
export const SOURCE_HOW_WORDS: Record<SourceHow, string> = {
  exact: 'exact Qobuz track', isrc: 'found by ISRC', name: 'found by name', fallback: 'found by name',
  chosen: 'picked by you', upload: "the playlist's own upload",
};
/** The how in words; null without one (a file from before it was stored, an own or bought file: no second line). */
export const sourceHowWords = (how: SourceHow | null | undefined): string | null => (how ? SOURCE_HOW_WORDS[how] ?? null : null);

/** The playlist services by name (the engine's `PLAYLIST_SERVICES`; a row's `service_name` says the same). */
export const PLAYLIST_SERVICE_NAMES: Record<PlaylistService, string> = {
  spotify: 'Spotify', qobuz: 'Qobuz', soundcloud: 'SoundCloud', youtube_music: 'YouTube Music',
};
/** Job kind → success toast. Setup kinds have none (the wizard shows its own). */
export const SUCCESS: Record<string, string> = {
  hide: 'Hidden from the to-do list.',
  unhide: 'Back on the to-do list.',
  add_bought_file: 'Bought file added.',
  use_candidate: 'New version placed. The old file is in Superseded.',
  use_link: 'New version placed. The old file is in Superseded.',
  reject_current: 'Moved to Superseded. The next sync searches again.',
  rekordbox_checked: 'Marked as checked in rekordbox.',
  upgrade_batch: 'Replaced. rekordbox keeps the cue points.',
  batch_resume: 'Replaced. rekordbox keeps the cue points.',
  upgrade_add_new: 'Added as a new file.',
  upgrade_discard: 'Upgrade discarded.',
  undo_upgrade: 'Upgrade undone. Your old file is back.',
  batch_undo: 'Undone. Your old files are back.',
  save_playlists: 'Playlists saved. Changes happen at the next sync.',
  save_limits: 'Daily limit saved.',
  setup_skip_qobuz: 'Qobuz left out.',
  setup_skip_spotify: 'Spotify left out.',
  setup_forget_account: 'Login forgotten.',
  setup_account: '',  // the setup step shows the check's own message
};
export function successCopy(jobKind: string): string | null {
  return SUCCESS[jobKind] ?? null;
}
export const RECOVERED_TITLE = 'First finished an interrupted step:';

/** EmptyKind → default copy for EmptyState. */
export const EMPTY: Record<EmptyKind, { title: string; body?: string; action?: CopyAction }> = {
  no_playlists: { title: 'No playlists yet.', action: { label: 'Add a playlist →', href: '#/playlists' } },
  not_set_up: { title: "Discjockey isn't set up yet.", action: { label: 'Finish setup →', href: '#/setup' } },
  empty_library: { title: 'No tracks yet. Run a sync to fill your library.' },
  // the read status and Read playlists live in the header slot right above (spec §5a/§11): say what's missing, point up
  no_preview: { title: 'Nothing to review yet.', body: 'Read your playlists above to see what changed.' },
  up_to_date: { title: 'Everything is up to date.' },
  no_match: { title: 'Nothing matches.' },
  all_lossless: { title: 'Everything is lossless.' },
  all_hidden: { title: 'Only hidden tracks are left.' },
  nothing_here: { title: 'Nothing here.' },
  // a playlist or folder that is not there any more (library(…) answers `gone`); the playlist and folder views word it
  // each their own way (plan library stage 5, I7)
  gone: { title: "This isn't in your library any more.", action: { label: 'All tracks →', href: '#/library' } },
};

export const WRITE_BLOCKED = {
  busy: 'Wait until the current change is finished.',
  console: 'A sync is running in the terminal.',
} as const;

/** The banner while another process holds the library says the engine's words for the holder as a sentence
 *  (`HubState.console.sentence_text`), then a tail: the shell's, or Setup's (its steps wait, nothing to look around at). */
export const BANNER = {
  console_tail: "You can look around; changes wait until it's finished.",
  console_tail_setup: 'You can go on with setup when it has finished.',
} as const;

export const DROP_BLOCKED = "macOS didn't let Discjockey read this file. Move it to Downloads, or allow access in "
  + 'System Settings → Privacy & Security → Files and Folders.';

/** A readable file dropped while no to-do item is open (the window's own selection, not an engine fact). */
export const DROP_NO_TRACK = 'Select the track in the to-do list first, then drop the file on the window.';

export const STEP_LABEL: Record<string, string> = {
  search: 'Searching', download: 'Downloading', check: 'Checking', convert: 'Converting', analyse: 'Analysing',
  compare: 'Comparing',
};

/** The same plan counts on the Dashboard and in Sync's before-start counters: [key, one, many]. */
export const PLAN_COUNT_WORDS: [keyof PlanCounts, string, string][] = [
  ['new', 'new', 'new'], ['retries', 'retry', 'retries'], ['redownloads', 'download again', 'downloads again'],
  ['bought', 'bought file', 'bought files'],
  ['weekly_checks', 'weekly check', 'weekly checks'],
];

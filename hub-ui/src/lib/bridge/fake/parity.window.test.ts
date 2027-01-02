// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists, the accounts and the ladder, Settings' rows and panels, Setup) left no adapter.
import { describe, expect, it } from 'vitest';
import { STEP_LABEL, sourceHowWords } from '../../copy';
import { problemWords } from './problemWords';
import { gate, split } from './limitsWords';
import { readBlockIn } from '../../stores/hub';
import { readingLine } from '../../stores/run';
import { accountBlocked } from '../../components/accountModel';
import type { PlaylistService, ResultCounts, ReadStatus, TrackAiff, RekordboxCheckView, TodoItem, AiffBatchResult,
  ProblemKind, ItemResult, AiffPlan, PreviewAction, Dashboard, EmptyKind, JobSnap, SourceHow, Result, RunDetail } from '../types';
import { folderLine, healthCard } from '../../../pages/dashboard/dashboardModel';
import { endModel, endTitle, lastSyncStats, otherDetail, upgradedDetail } from '../../../pages/sync/endModel';
import { PROBLEM_SECTIONS } from './data';
import { chipCounts, isLossless, isLossy, isProblem, rowBadge, type ListChip } from '../../../pages/sync/results';
import { fromLine, lengthLine, liveUsage, stepsFor, upgradeProgress, verdict } from '../../../pages/sync/cardState';
import type { Action, Step } from '../events';
import { artistTitle, duration, percent } from '../../format';
import { canNever, everyOff, inScope, isDownload, kindOf, kindShares, mayWaitToday, memberOn, sectionOf, sections,
  stripLine, weeklyItems, whyColumn, folderSwitch, planCounts, switchTip, KIND_SHARE, WHY, type KindKey, deferredChecksLine, readBlockLine, shouldAutoRead,
  waitingAnswersLine, chosenOf, leftOutBody, leftOutCount, downloadsInScope, nextSyncSet, runCount, runTime, runTotals, runsNothingToday, NOTHING_TODAY,
  sectionCounts, sectionSummary, serviceRows, waitsWhole, startNote, dayBarEmpty, dayBarInput, startLabel } from '../../../pages/sync/planModel';
import { dayBar, type DayBarInput } from '../../components/dayBarModel';
import { saveHeadline } from '../../../pages/playlists/tidyModel';
import { aiffBlocked, aiffNotes, aiffOutcomes, aiffRows } from '../../decisions/aiffModel';
import { FORMAT_SENTENCE, aiffEndNote, blockReason, emptyWords, lossyNote, madeWords, panelHead, panelPhase, planOutcomes, runLabel,
  showsFormat, spaceRows } from '../../decisions/aiffBatchModel';
import {
  batchCheckCard, batchEnd, canTryAgain, checkCard, endGroups, endNote, endNoteSaysCount, endRows, endWords, checkRow,
  doneLabel, isOwnCheck, keptLine, leftTitle, notDoneTitle, replacedCard, resumeLabel, sameTrackWhy, sinceText, undoFoot,
  undoProblem, undoProblemLine, undoTitle,
} from '../../decisions/decisionModel';
import type { EndSong } from './batchEnd';
import type { Money } from './limitsWords';
import { minutesByDownloads } from './minutes';
import { CARD_PLACED, cardSummary, type UndoFacts } from './checks';
import { CASES, type ParityCase } from './parityCases';

/** The functions the window has no copy of: the engine says them (the Download limits page, V6.9, window W9a; the
 *  Playlists page and AddRow, V6.10, window W9b), the page reads the fields. */
const ENGINE_ONLY_FNS = new Set([
  // how many songs a stopped run had done and how long a run took (V6.7/V6.8, E7d1b): the window reads the run's
  // `stopped_after` and will read `took_text`
  'stopped_after', 'took_text',
  // today's limit as one whole (V6.7/V6.8, E7e2a): the Dashboard's own `gate` and `limitsLine` are private and take one
  // account where two count; its window part reads `day_bar` and `limits_text`
  'day_limit',
  // a run's rows in the end screen's lists (V6.7/V6.8, E7d3a): `groupByFolder` and `autoRows` make only parts of it, by
  // other rules (a song with two problems twice); W7d1 reads the engine's lists in their place
  'end_lists',
  // what a run's numbers can't say (V6.7/V6.8, E7d4b): `endModel`'s notes count other things (a song new since the
  // preview twice, no paused service, no daily limit, no error without a song); W7d1 reads the engine's `notes`
  'end_notes', 'end_notes_text',
  // what a window that opens in the middle of a job is given (V6.7/V6.8, E7c2b): the engine drops what no longer
  // stands; the window has no such rule of its own, its reducer keeps the state it watched
  'last_events',
  // why none of the songs asked can be undone (V6.5/V6.6): the window had no words for reasons that differ and said "That
  // didn't work."; it reads `why_text`
  'undo_why_text',
  // a problem's words and the banner's holder sentence (V6.2): the window reads `said` and `sentence_text`
  'problem_words', 'problem_detail', 'sentence', 'assessment', 'backlog', 'clears_text', 'compare_days', 'compare_run', 'day_label', 'day_tooltip',
  'default_service', 'downloads_count', 'extra_options', 'last_download', 'service_status', 'signal_latest', 'signals_by_kind',
  'suggestion', 'today_line', 'verdict_sub', 'verdict_title', 'zone_index', 'zone_range', 'zone_tone',
  'signal_title', 'limit_suggestion', 'signals_card', 'left_today', 'days_used', 'usage_day', 'zone_rows',
  'change_folders', 'folder_problem', 'listed', 'move_routes', 'overlap_cards', 'playlist_found_line', 'playlist_info',
  'playlist_lossless', 'playlist_read_line', 'playlist_remove_confirm', 'playlist_setup', 'playlist_track_marks', 'tracks_move',
  'undo_counts', 'playlists_count', 'overlap_unit', 'overlap_text', 'folders_change', 'undo_going', 'checklist_text', 'unknown_text',
  // the accounts and the ladder (V6.11, window W11a): AccountPanel, SourceLadder and AccountFlow read the engine's fields
  'account_view', 'qobuz_share', 'ladder', 'login_offer', 'login_menu', 'sign_in_phase', 'keychain_text', 'check_tone', 'sign_out_confirm',
  // Settings (V6.11/V6.12, window W11b): the rows, the Spotify and Liked music panels, the programs, the reopen note, the
  // tools card and the update words are the engine's; the page, RowPanel, YouTubeMusicPanel and StepTools read the fields
  'settings_rows', 'update_words', 'spotify_panel', 'liked_music_panel', 'tool_rows', 'tool_value', 'tools_change_lines', 'tools_waiting',
  'tools_back', 'reports_text', 'tools_fix_text',
  // a parked better version's ways and Edit line (V6.3): the cards read `Upgrade.ways` and `edit_text` / `edit_tone`
  'upgrade_ways', 'edit_words',
  // the Favourites' list operations (V6.1, E1c3): the window sends `edit_favourites`, the engine edits the stored list
  'favourites_edit',
  // the tidy-up and save windows (V6.11/V6.12, window W11c): the groups, the places, the count lines, the save's results, the
  // undo rows' words and a skipped move's tone are the engine's; MovesPanel, TidyList and ChangePanel read the fields
  // (`save_count` is asked with the answer the person's ticks and switches make)
  'tidy_rows', 'tidy_count', 'save_count', 'save_outcome', 'undo_rows', 'skip_tone',
  // the "how many" choices (V6.7/V6.8, E7a6a): the window builds none from the rows, it reads `presets`; its own
  // matching of a kept choice (`presetN`, `presetSelected`, `shownPreset`) is pinned in planModel.test.ts until W7a3
  'how_many',
  // the note under Start as one line (V6.7/V6.8, E7a6b): for the command line; the window draws the two sentences apart
  'note_line',
  // the next sync of the default choice (V6.7/V6.8, E7e1b): the Dashboard reads `DashboardReady`'s fields
  'next_sync',
  // the line under the day bar, the closed lists' lines and the up-to-date line (V6.7/V6.8, E7b3): written in
  // RunPanel, PlanFolds and UpToDate, which no adapter reaches
  'limits_line', 'plan_fold', 'up_to_date_line',
  // the upgrades that wait and the heading of "Never download" (V6.7/V6.8, E7b4): written in UpToDatePanel's labels and
  // BeforeStart's toasts, which no adapter reaches
  'upgrades_ready', 'never_title',
  // the move log's words (V6.11/V6.12, E2a): when a batch ran, what its Undo says, the undo preview's and a result's undo words;
  // the window's reads of them follow in W2a (`save_headline` keeps a window twin: the save question's heading follows the switches)
  'run_when', 'batch_undo', 'undo_texts', 'undo_blocked',
  // Setup (V6.11/V6.12, window W11d): the strip, Continue's gate and fill, the music folder's ready mark, path words and
  // question, and the Spotify line are the engine's; Page, StepMusic, StepSpotify, FolderField and useFolder read the fields
  'setup_steps', 'music_check', 'music_status', 'setup_spotify', 'setup_spotify_card',
  // the import and the watched folders (V6.11/V6.12, window W11e): the import card's state, line and bar, the live phase's
  // text and share, the folder rows, the unreadable list's head and rows, the folders' Settings row and the removal's
  // question are the engine's; ImportCard, WatchedFolderList, UnreadableList, FoldersPanel and the flow read the fields
  'import_status', 'import_phase', 'folder_rows', 'unreadable_files', 'removal_confirm',
  // the Library's rows (V6.1, window W1a): the table's dimming, play, note, playlist cell, To-do membership and what a song
  // without a file says are the engine's; LibraryTable reads the fields
  'row_state', 'row_place', 'row_playlists', 'in_todo', 'next_try_text', 'wait_mark',
  // the Library's view state, its words and its header (V6.1, E1a2): the page reads `gone`, `has_files`, `never_read`, the
  // empty state's words, `also_text`, `header_subtitle`, `filters`, `has_subfolders` and `too_many_text`
  'library_state', 'library_empty_words', 'also_text', 'header_subtitle', 'library_filters', 'folder_crates',
  // what a song without a file says in its details (V6.1, E1a3): the row's `no_file_text`
  'no_file_text',
  // the buttons of one song (V6.1, E1b2b): the Library's and To-do's panels draw them from `actions`
  'track_actions',
  // a held song's wait, the order of the crates and a bought file's name (V6.1, FX1): rows, `sidebar` and `track` say them
  'row_wait', 'crate_labels', 'bought_name', 'bought_name_text',
  // what a To-do group's "all" button selects (V6.2, window W1b1b): the page selects the sent `all.ids`
  'group_all_ids',
  // To-do's filter strip and a row's away mark (V6.3/V6.4, window W3b1b): the strip takes `filters`, `AwayTag` takes the
  // row's sent `away`
  'todo_filters', 'away_mark', 'todo_row_state',
  // what a song waits for and the Library header's one button (V6.1, window W1b1a): the Library reads `decision` and
  // `actions`
  'track_decision', 'library_actions',
  // which place a Library call is answered as (V6.1, window W1a): the page asks by its route and takes the answer's
  // `view` and `key`
  'library_target',
  // what a row of the browser column and of the sidebar's Favourites says (V6.1/V6.2, window W1b2a): the rows carry the
  // sent `tip_text`, `state_text`, `dim` and `dim_text`
  'playlist_tip', 'watched_tip', 'crate_tip', 'library_folder_tip', 'favourite_row',
  // a link cut short for a line (V6.1): the Library's details read `source_url_text`
  'short_url',
  // where a row's Show in Finder points and the page signals in words (V6.1/V6.2, window W1b2b): the menu reads the row's
  // `reveal_path`, the rail's tooltips `todo_text` and `limits_warning_text`
  'reveal_path', 'todo_signal', 'limits_signal',
  // the folders around a folder, a crate's search words and the note over too many crates (V6.1/V6.2, window W1b3a):
  // the column reads a row's `around`, CrateSwitches `search_words` and `too_many_text`
  'folders_around', 'crate_search_words', 'crates_too_many_note',
  // the cutoff card and the card as one phrase (V6.1, FX1): the engine works them out, both panels show `cutoff`
  'cutoff', 'cutoff_text',
  // how names and searches compare (names.py): the window compares none, it sends the query
  'fold', 'search_fold',
  // the order a view's rows are in (V6.1): with nothing saved the page asks without one and reads `sort`
  'applied_sort',
  // the strip's words about To-do (V6.1): it reads `to_do_text` and `to_do_tip_text`
  'to_do_words',
  // the strip's line under the share and its quality bar in words (V6.1): it reads `lossless_share_text` and
  // `by_quality_text`
  'strip_words',
  // the one reason a selection with nothing to undo shares (V6.3, E3b1a): the window reads `why_text`
  'skipped_why',
  // a To-do row's words, and a batch row's tooltip (V6.3/V6.4, E3c1): the window draws `item_key`, `name`, `sub`,
  // `badge` and `batch.tip_text`
  'todo_row', 'batch_tip_text',
  // the header's second line: the window shows the engine's `sub`
  'todo_sub',
  // the card, the head line and Discard's question of several selected upgrades (V6.3/V6.4, W3a2a): the window reads the
  // dry run's `ways`, `before_text` and `confirm`
  'selection_ways', 'selection_before', 'discard_confirm',
  // Undo's question (V6.3, E3b1a): the window reads `undo_upgrade_preview`'s `confirm`
  'upgrade_undo_confirm',
  // a group's head button (V6.4): the window draws `head_action`
  'group_action',
  // a batch's day after its list's title (V6.5/V6.6): the panel still words it in its template
  'on_day',
  // what an undo says of the songs that went back (V6.5/V6.6): the window's toast only counts them
  'undone_words',
  // the sentence of a song a batch skipped (V6.5/V6.6): the window shows the answer's `message` as it comes
  'item_text',
  // a running batch's words (V6.5/V6.6): the window's `runLabel` / `aiffRunLabel` say the lead alone and count in the
  // panels' templates
  'batch_progress',
  // the download's amount and time left in words (V6.7/V6.8, E7c3): SyncCard.svelte and cardState build them inline
  'progress_text', 'seconds_left_text',
  // where a run stands and a job's progress line (V6.7/V6.8, E7c5a): `activityText` and LiveView build the position
  // inline with a share rule of their own, and no page says the line
  'run_position', 'job_line',
  // the one line a command prints over a finished batch: the window shows the number and words of `end`
  'batch_line',
  // the panel's line when no action runs for several missing songs (V6.3/V6.4, W3a3b): the window reads `none_text`
  'missing_none_line',
  // a duplicate group's file words (V6.3/V6.4, W3a4): the window reads `format_text`, `keep_text` and `keep_all_text`
  'file_format', 'keep_file_text', 'keep_all',
  // the words of one song's details (V6.1/V6.3, E1a4, W3b3a): both panels read the sent `quality_text`, `file_state_text`
  // and `source_how_text` (the last has its adapter for Sync's card)
  'track_words',
  // "Is this the same song?" line for line and the line under a free download (V6.3/V6.4, W3b3a): the panels draw
  // `lines` and `hint_text`
  'question_lines', 'free_hint',
  // what a version of "Wrong song?" offers and says (V6.3/V6.4, W3b3b): the dialog draws the candidate's `length_tone`,
  // `match_tone`, `can_use`, `no_preview_text` and `line_text`
  'candidate_words',
  // what a run did in one line (V6.7/V6.8, E7d1a): the Dashboard says a run in parts of its own, by lossless and lossy
  'run_did_text']);

// Cases of a function the window has that its copy does not know the rule of: the engine and the fake have these.
const ENGINE_ONLY_IDS = new Set([
  // the window says "Tomorrow" for a limit of 0, which gives no number of days
  'day_later_without_days',
  // the window's count tooltip names a crate by its row, which the case's `names` (the plan's "Techno › 2019") is not
  'tips_crate_by_label',
  // the window draws no strip for a plan with nothing in it (the engine's line is empty then, not "everything switched
  // off")
  'scope_text_nothing_planned',
  // the window draws its note on what is left out only while something is
  'left_out_none', 'where_nothing',
  // the window prints a number without its thousands
  'left_out_thousands',
  // Start's other two reasons are written in BeforeStart.svelte, which no adapter reaches
  'blocked_all_off', 'blocked_nothing_ticked',
  // the window keeps the warning on a new AIFF rekordbox doesn't hold; nothing is left to do there, so the engine's
  // card is a note
  'card_repointed_not_in_rekordbox',
  // the window prints a folder's path as the record has it, and "in " for a file at the top of the music folder
  'replaced_other_drive', 'replaced_home', 'replaced_at_the_root',
  // the window says neither "yesterday" nor another year's date as such
  'day_yesterday', 'day_other_year',
  // the window shows a Done button for a selection without one open check; the engine offers none
  'buttons_no_check_at_all',
  // the window lists a step's songs even when they are every song of the batch; the engine names none then
  'batch_reload_all',
  // the window's card says no USB stick step for one swapped file, only for a batch of them
  'card_swapped', 'card_swapped_reload', 'card_swapped_moved', 'card_swapped_kept',
  // the window leaves the "add the new file" step out for a different edit rekordbox can't relocate to
  'card_added_different_other_type', 'card_added_not_compared_other_type',
  // the window's copy says "new version" for a song with no parked one and has no words for a library swapped meanwhile
  'short_no_upgrade', 'short_other_library',
  // the window words a batch that did several things, or placed songs, as one kind, and counts "0 of 0" where Stop came
  // before the batch
  'end_converted_and_renamed', 'end_mixed', 'end_mixed_none_done', 'end_placed', 'end_stopped_before_start',
  // the window lists a resumed batch's undone song as left; its AIFF panel titles the lists without their number
  'lists_none', 'lists_files',
  // the window offers Try again after a song changed meanwhile: the request carries the old rev, so it never goes through
  'next_changed',
  // the window draws a Now row with a dash for a format nobody knows; the engine draws none
  'card_unknown_format',
  // the window prints a number without its thousands, and knows no plan of Rename alone (V6.5/V6.6, E5c3)
  'plan_head_thousands', 'plan_run_rename_only',
  // the panel's `emptyWords` knows no Rename plan: nothing in the window asks for one that is empty
  'plan_empty_rename',
  // the window counts the rows the switches leave out among the downloads that may wait, though they never run
  'sections_marked_left_out_waits_not',
  // the window counts the quiet check of the music folder as a change
  'blocks_own_scan',
  // the window says one sentence for every holder (`WRITE_BLOCKED.console`), and not that it has to finish
  'blocks_terminal_sync', 'blocks_terminal_tidy', 'blocks_other_window_sync', 'blocks_unnamed',
  // the window words a length it does not know as 0:00, and prints a day's numbers without their thousands (V6.7/V6.8,
  // E7c2a)
  'length_unknown', 'usage_thousands',
  // the window writes "FAKE · —" for a fake file without a cutoff, and its list of the lines with a file lacks the
  // Auto-upgrade's sections, which its card never shows (V6.7/V6.8, E7c4a)
  'badge_fake_no_cutoff', 'badge_upgraded',
  // the window's stat cards count a song once per row, keep the first quality of a song that was added and then upgraded
  // in the same run, and call a file whose report stored no quality "good lossy" (V6.7/V6.8, E7d1a)
  'counts_song_two_rows', 'counts_upgraded_not_added', 'counts_no_status',
  // the window's end screen knows an exit code only: it heads a crashed run and an Auto-upgrade alone as a sync, says
  // nothing under a run that found nothing, counts the left out and the over the limit as waiting and a stop before the
  // first song as "after 0 tracks", and writes a count without its thousands separator (V6.7/V6.8, E7d2a)
  'end_nothing', 'end_nothing_no_rows', 'end_stopped_some_wait', 'end_stopped_none_wait', 'end_stopped_at_once',
  'end_sync_crashed', 'end_crashed_beats_problems', 'end_phase_alone', 'end_phase_alone_stopped',
  'stopped_thousands', 'waiting_many',
  // an end row whose line is the template's (a folder, a note), and where the window says otherwise: it shows no row of a
  // waiting song without the block, "Couldn't go in" for a refusal its own short table lacks, and "the file stays" of a
  // dropped song that has none (V6.7/V6.8, E7d4a)
  'detail_needs_you', 'detail_needs_you_no_folder', 'detail_added', 'detail_added_no_note', 'detail_placed',
  'detail_rekordbox', 'detail_waits_no_block', 'detail_refused_other_reason', 'detail_refused_small_letter',
  'detail_dropped_no_file',
  // the library's health and a folder (E7e2b): the window writes a count without its thousands separator, says "no
  // tracks yet" of songs that are only not checked, and "— lossless" of a folder with none checked
  'health_thousands', 'health_none_checked', 'folder_count_thousands', 'folder_tip_none_checked']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
type Folder = Dashboard['folders'][number];
type Tile = Dashboard['tiles']['lossless'];
const NO_SONGS: Folder['by_quality'] = { lossless: 0, good_lossy: 0, weak: 0, fake: 0, missing: 0 };

/** The window's `DayBar` as the engine's `day_bar` says it: the parts by kind, the whole in words and the caption. */
const windowBar = (input: DayBarInput, empty: string) => {
  const { segs, caption } = dayBar(input);
  const part = (kind: string) => {
    const seg = segs.find((s) => s.kind === kind);
    return seg ? { count: seg.n, text: seg.label } : null;
  };
  return { used: part('used'), today: part('today'), later: part('later'), free: part('free'),
    text: segs.map((s) => s.label).join(' · ') || empty, note_text: caption };
};

/** Neighbouring plain pieces as one: the window splits a sentence where it picks words for one song or several. */
const joined = (parts: { text: string; strong: boolean }[]) => parts.reduce<typeof parts>((out, p) => {
  const last = out[out.length - 1];
  return last && !last.strong && !p.strong ? [...out.slice(0, -1), { text: last.text + p.text, strong: false }] : [...out, p];
}, []);

/** The end screen of a run that ended with `exit_code` and left `queued` rows: what `endModel` reads of `run`. */
const endOf = (exit_code: number, stopped_after: number | null, queued: number) => endModel({ exit_code, stopped_after,
  queued, started: '2026-10-19T21:23:00', finished: null, duration_s: null, sections: {}, needs_you: [],
  upgrades_ready: 0, auto_upgrade: null, folder_order: [], section_labels: {},
  part_labels: { upgraded: '', waiting: '', refused: '' } } as unknown as RunDetail, null, 0);
const noteOf = (m: ReturnType<typeof endModel>, test: string) => m.notes.find((n) => n.test === test)?.text ?? null;

/** The row the end screen builds for a waiting or refused song whose row of the run's block is `auto`. */
const autoRowOf = (part: 'waiting' | 'refused', row: Result, auto: object) => endModel({
  started: '2026-10-19T21:23:00', finished: null, duration_s: null, sections: { upgrade_waits: [row] }, needs_you: [],
  upgrades_ready: 0, folder_order: [], section_labels: {}, part_labels: { upgraded: '', waiting: '', refused: '' },
  auto_upgrade: { line: null, results: [auto] },
} as unknown as RunDetail, null, 0)[part][0];

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  // the library's health and a folder in words (V6.7/V6.8, E7e2b): the Dashboard still words them until its window
  // part reads `share_text`, `count_text` and `tip_text`
  percent_text: percent,
  health_line: (lossless: number, checked: number, _tracks: number, missing: number) => healthCard({ lossless,
    total: checked, share: checked ? lossless / checked : null, by_quality: { ...NO_SONGS, missing } } as Tile, null).label,
  folder_count: (tracks: number, share: number | null) => folderLine({ folder: '', tracks, lossless_share: share,
    by_quality: NO_SONGS } as Folder).short,
  folder_tip: (folder: string, tracks: number, share: number | null, missing: number) => folderLine({ folder, tracks,
    lossless_share: share, by_quality: { ...NO_SONGS, missing } } as Folder).full,
  // the line while the playlists are read (V6.7/V6.8, E7c6a): the run store still makes it until W7c3 reads the
  // event's `text`
  reading_text: (index: number, total: number, folder: string) => readingLine({ index, total, folder }),
  // the song in work (V6.7/V6.8, E7c1a): the card's name (`who`) and the bar's steps, whose names StepBar keeps to
  // itself (its `NAME` is the step's id with a capital); what it is doing and how many follow are words of its markup
  song_start: (kind: string, artists: string[], title: string) => ({ name: artistTitle(artists.join(', '), title),
    steps: stepsFor({ kind } as Action).map((step) => step[0].toUpperCase() + step.slice(1)) }),
  // a step of it (E7c1b): the line's word, and its place in the longest bar (an upgrade's: Compare is last)
  step_words: (step: Step) => ({ text: STEP_LABEL[step],
    number: stepsFor({ kind: 'upgrade' } as Action).indexOf(step) + 1 }),
  // the lines of the running card and the run's head (E7c2a)
  from_text: (source: string, how: SourceHow | null) => fromLine(source, how)?.text ?? null,
  length_check_text: (file_duration_s: number, track_duration_s: number, ok: boolean) =>
    lengthLine({ file_duration_s, track_duration_s, ok }),
  done_share: (done: number, total: number) => upgradeProgress({ done, total, name: null }).share,
  usage_text: (service: string, used: number, allowance: number) =>
    liveUsage(null, { [service]: { used, allowance } })[0],
  // the line under a song's name on the end screen (V6.7/V6.8, E7d4a): `upgradedDetail`, `otherDetail` and the row of a
  // waiting or refused song; the other rows' folder and note stand in the template
  end_detail: (part: string, row: Result, auto: { how?: 'in_place' | 'new_aiff' } | null) => {
    if (part === 'other') return otherDetail(row) || null;
    if (part === 'upgraded') return upgradedDetail(row.note, auto?.how) || null;
    return autoRowOf(part as 'waiting' | 'refused', row, auto!)?.sub ?? null;
  },
  // how a run ended (V6.7/V6.8, E7d2a): the end screen's title, its line of a stop and the one of the songs that wait
  run_end: (report: { exit_code: number; results: Result[] }, after: number | null) => {
    const m = endOf(report.exit_code, after, report.results.filter((r) => r.section === 'queued').length);
    return { title_text: endTitle(report.exit_code), note_text: noteOf(m, 'sync-stopped-line') };
  },
  stopped_text: (after: number | null, waiting: number) => noteOf(endOf(130, after, waiting), 'sync-stopped-line'),
  waiting_text: (n: number) => noteOf(endOf(0, null, n), 'sync-waits'),
  // what a run did (V6.7/V6.8, E7d1a): the stat cards, from the run as `run` answers it
  run_counts: (results: Result[]) => {
    const sections: Record<string, Result[]> = {};
    for (const r of results) (sections[r.section] ??= []).push(r);
    const needs_you = results.filter((r) => PROBLEM_SECTIONS.includes(r.section) && r.track_id);
    const s = lastSyncStats({ sections, needs_you } as RunDetail);
    return { added: s.added, moved: s.moved, needs_you: s.needs, by_quality: s.byQuality };
  },
  // a finished song's badge (V6.7/V6.8, E7c4a): the card's `verdict`, the list's `rowBadge` and its filters. The card
  // fetches the current file's picture for every line with a file, the engine names the parked one for a better version
  // found, so that picture is not compared. A moved file has no filter in the engine, whatever the status of its result
  result_badge: (result: Result) => {
    const v = verdict(result);
    const chip = result.section === 'moved' ? null
      : isProblem(result) ? 'problems' : isLossless(result) ? 'lossless' : isLossy(result) ? 'lossy' : null;
    return { tone: v.tone, quality: v.quality, text: v.label, row_text: rowBadge(result).text, chip,
      line_text: v.line || null,
      ...(result.section === 'upgrade_ready' ? {} : { picture: v.hasFile ? 'current' : null }) };
  },
  // the counts of the results so far (V6.7/V6.8, E7d5): the list's `chipCounts` of one result of that filter, added on
  add_result: (before: ResultCounts | null, chip: ListChip | null) => {
    const one = { lossless: ['new_lossless', 'lossless'], lossy: ['new_not_lossless', 'not_lossless'],
      problems: ['errors', null], none: ['dropped', null] } as const;
    const [section, status] = one[chip === null || chip === 'all' ? 'none' : chip];
    const added = chipCounts([{ section, status } as Result]);
    return Object.fromEntries(Object.entries(added).map(([k, n]) => [k, n + (before?.[k as ListChip] ?? 0)]));
  },
  // the note under Start (V6.7/V6.8, E7a6b): the window asks per state of rekordbox and names the note by its kind. Who
  // holds the library and why Start is off, which `startNote` also says, are other fields of the engine
  start_notes: (on: boolean, ready: number, placeNotes: { closed: string; open: string } | null) => {
    const auto = { on, ready, places: placeNotes ? 1 : 0, place_notes: placeNotes };
    const at = (rekordboxRunning: boolean | null) => {
      // the window reads only these four of the block
      const n = startNote({ consoleText: null, nothingToday: false, auto: auto as Parameters<typeof startNote>[0]['auto'], rekordboxRunning });
      return n && { tone: n.kind.endsWith('open') ? 'warn' : 'info', text: n.text, place_text: n.place };
    };
    return { closed: at(false), open: at(true), unknown: at(null) };
  },
  // the lines beside the plan, what a login holds up, and the automatic read (V6.7/V6.8, E7a3)
  waiting_answers_text: waitingAnswersLine,
  deferred_checks_text: deferredChecksLine,
  // the window takes playlists.txt's rows. Only the service's own: with another service's line it still adds "Your other
  // playlists sync as usual.", which is false (one missing login stops the read) and which its own test pins until W7a1
  login_block_line: (kind: 'not_set_up' | 'login_expired', service: PlaylistService, folders: string[]) =>
    readBlockLine(kind, service, folders.map((folder) => ({ folder, service, enabled: true }))),
  auto_read_due: (status: Pick<ReadStatus, 'auto_read' | 'reading' | 'problem'>, empty: EmptyKind | null,
    syncRunning: boolean) => shouldAutoRead({ read_status: status as ReadStatus, empty },
    { refreshRunning: status.reading, syncRunning }),
  // what the ticked songs mean (V6.7/V6.8, E7a4a), as BeforeStart puts it together: a left-out row stands in a playlist
  // that is off, the engine's table of minutes is looked up, and no daily limit is an endless allowance
  // the day card's bar (E7b2), as DayBar draws it from the page's numbers
  day_bar: (today: number, later: number | null, later_days: number | null, empty: string, used?: number, allowance?: number) =>
    windowBar({ today, later: later ?? 0, limited: later !== null, laterDays: later_days ?? 0,
      ...(used === undefined ? {} : { day: { used, allowance: allowance! } }) }, empty),
  run_time: (minutes: number, tracks: number) => {
    const t = runTime(minutes, tracks);
    return [t.value, t.unit];
  },
  sync_outlook: (rows: Obj[], selected: string[], money: Money, names: string[]) => {
    const scope = { off: ['playlist:off'], kinds: [] };
    const ordered = [...rows].sort((a, b) => a.run - b.run)
      .map((a) => ({ ...a, in: a.left_out ? ['playlist:off'] : [] })) as unknown as PreviewAction[];
    const day = gate(money);
    const left = day ? day.remaining : Number.POSITIVE_INFINITY;
    const limit = day?.limit ?? 0;
    const ticked = new Set(selected);
    const chosen = chosenOf(ordered, ticked, scope);
    const t = runTotals(chosen, downloadsInScope(ordered, scope), left, limit, minutesByDownloads(ordered.length));
    const tracks = runCount(t.tracks, t.downloads, t.uses);
    const time = runTime(t.minutes, tracks);
    const nextSync = nextSyncSet(ordered, ticked, scope, left);
    // the engine's accounts, each with its `uses` for every count of downloads
    const accounts = split(t.downloads, money).map((a) => ({ ...a, uses_by_downloads: a.uses === null ? null
      : Array.from({ length: t.downloads + 1 }, (_, n) => split(n, money).find((x) => x.service === a.service)!.uses!) }));
    const services = serviceRows(accounts, t.downloads, { limitReached: left === 0 && t.downloads > 0 })
      .map((r) => ({ service: r.service, name: r.name, text: r.text, short_text: r.short, share: r.value }));
    // as BeforeStart draws the heads: the counts of the rows in scope that stand under the name
    const sections = names.map((name) => {
      const mine = ordered.filter((a) => !a.left_out && a.section === name);
      const c = sectionCounts(mine, ticked, nextSync);
      return { name, total: c.total, ticked: c.ticked, text: sectionSummary(c.ticked, c.total, c.waiting),
        all_wait: waitsWhole(c.waiting, c.downloads), all_ticked: c.ticked === c.total, none_ticked: c.ticked === 0 };
    });
    const scopedRows = ordered.filter((a) => inScope(a, scope));
    // the window draws no bar for a plan with nothing in it, and says "Tomorrow" where a limit of 0 gives no days
    const bar = !rows.length || (day && !limit) ? {} : { day_bar: windowBar(dayBarInput(t, day ? left : null),
      dayBarEmpty(scopedRows.length, chosen.length)) };
    // as RunPanel says it: the line only when the bar's later part is another number
    const waiting = day && left > 0 && t.waiting > 0 && t.waiting !== t.after ? `${t.waiting} ticked wait for the next sync` : null;
    return { run_tracks: tracks, time_value_text: time.value, time_unit_text: time.unit, today: t.uses,
      later: day ? t.after : null, later_days: limit > 0 ? t.days : null, next_sync: [...nextSync], services, sections,
      ...bar, waiting_text: waiting, limit_reached: left === 0 && t.downloads > 0,
      start_text: startLabel(t.tracks, t.downloads, t.uses) };
  },
  // Start's reason once something is ticked; the other two stand in BeforeStart.svelte itself
  start_blocked_text: (_inScope: number, ticked: number, runTracks: number) =>
    runsNothingToday(ticked, ticked - runTracks, 0) ? NOTHING_TODAY : null,
  // what each row of the Sync plan is, and the plan's sections (V6.7/V6.8, E7a1)
  plan_why: kindOf,
  // the column's switch and tooltip (V6.7/V6.8, E7a7): a playlist's rule is written in `BrowserColumn.sw`, a folder's is
  // `folderSwitch`; the tooltips are `switchTip`
  collection_switch: (target: string, name: string, around: { target: string; name: string }[], hidden: boolean,
    enabled: boolean, off: string[], read: boolean) => {
    const playlist = target.startsWith('playlist:');
    const line = !playlist || enabled || read;
    const f = playlist ? { on: line && !off.includes(target), can: line, under: null, follows: null }
      : folderSwitch(target, around, hidden, { off, kinds: [] });
    const say = (n: number | null, running: boolean) =>
      switchTip(name, { enabled: line, on: f.on, n, running, under: f.under, follows: f.follows });
    const own = line && !f.follows;
    return { on: f.on, can: f.can, tip_text: say(null, false), empty_tip_text: own && f.on ? say(0, false) : null,
      locked_tip_text: own ? say(null, true) : null };
  },
  collection_tips: (rows: PreviewAction[], names: Record<string, string>, weekly_off: string[]) => Object.fromEntries(
    Object.entries(planCounts(rows, { off: [], kinds: weekly_off as KindKey[] }))
      .map(([t, n]) => [t, switchTip(names[t], { enabled: true, on: true, n, running: false })])),
  in_scope: (row, off: string[], weekly_off: string[]) => inScope(row, { off, kinds: weekly_off as KindKey[] }),
  plan_section: (row, names: Record<string, string>, off: string[]) => sectionOf(row, { off, kinds: [] }, names),
  // as BeforeStart draws them: the rows in scope in run order; the may-wait rule counts every download of the plan
  plan_sections: (rows: Obj[], folders: string[], left: number | null) => {
    const ordered = [...rows].sort((a, b) => a.run - b.run) as PreviewAction[];
    const mayWait = mayWaitToday(ordered.filter(isDownload).length, left ?? Number.POSITIVE_INFINITY);
    return sections(ordered.filter((a) => !a.left_out), folders, (a) => a.section!)
      .map((s) => ({ name: s.folder, marked: whyColumn(s.rows, mayWait) }));
  },
  // the strip's kinds and the panel's weekly checks (V6.7/V6.8, E7a2); the window has no `key` -> action kind
  plan_kinds: (rows: PreviewAction[], off: string[], weekly_off: string[]) => {
    const scope = { off, kinds: weekly_off as KindKey[] };
    const actionKind = (key: KindKey) => (key === 'bought' ? 'adopt_bought' : key === 'weekly' ? 'upgrade' : 'acquire');
    const tipOf = new Map(KIND_SHARE.map((k) => [k.key, k.tip]));
    const card = (key: KindKey, label: string, count: number, isOff: boolean) => ({ key, label, tip_text: tipOf.get(key),
      why_text: WHY[key], count, off: isOff, can_never: canNever({ kind: actionKind(key) }) });
    return [kindShares(rows, scope).kinds.map((k) => card(k.key, k.label, k.n, k.off)),
      weeklyItems(rows, scope).map((i) => card(i.key as KindKey, i.label, i.count!, !i.on))];
  },
  // the strip's number and line; which weekly checks are off shows in the rows left out though their collections are on
  plan_scope: (rows: PreviewAction[], names: Record<string, string>, off: string[]) => {
    const ordered = [...rows].sort((a, b) => a.run! - b.run!);
    const kinds = ordered.filter((a) => a.left_out && memberOn(a, { off, kinds: [] })).map(kindOf);
    const scope = { off, kinds };
    const k = kindShares(ordered, scope, names);
    return [k.total, stripLine(k.total, k.playlists, k.folders, everyOff(ordered, scope))];
  },
  // the note on what the switches leave out: the card's title and its line, from the column's targets and the kinds off
  left_out_text: (leftOut: number, taken: number) => `${leftOutCount(leftOut, taken)} left out`,
  left_out_where: (playlists: boolean, folders: boolean, kinds: boolean) => leftOutBody({
    off: [...(playlists ? ['playlist:a'] : []), ...(folders ? ['folder:/m'] : [])], kinds: kinds ? ['retry'] : [] }),
  // which login blocks a read, as Sync's card and the add row still work it out: the window's block has the kind and
  // the service of the engine's `login_block`, whose words the fake's twin of `problem_words` says
  read_words: (problem: ReadStatus['problem'], problem_service: PlaylistService | null, message: string,
    services: ReadStatus['services']) => {
    const block = readBlockIn({ problem, problem_service, services } as ReadStatus);
    return { login_block: block ? { ...problemWords(block.kind, block.kind === 'login_expired' ? message : null,
      block.service), kind: block.kind, service: block.service } : null };
  },
  // one check's card, as the panel still works it out (V6.5, E5a1): a check without steps is the window's note
  check_card: (v: RekordboxCheckView) => {
    const c = checkCard(v);
    if (!c) {
      return { tone: isOwnCheck(v) ? 'info' : 'warn', summary_text: null, lead_text: v.text, steps: [], hint_text: null };
    }
    return { tone: 'warn', summary_text: c.summary, lead_text: c.lead ?? null, hint_text: c.hint,
      steps: c.steps.map((s) => ({ step_parts: s.parts.map((p) => ({ text: p.text, strong: !!p.strong })),
        note_text: s.note ?? null })) };
  },
  kept_text: (kept: string[]) => keptLine(kept) || null,
  // a batch's card, as its panel still works it out (V6.5/V6.6, E5a4a): the summaries are the engine's fields, the
  // names the window's own, and it gives a step no id
  batch_card: (tracks: TodoItem[]) => {
    const placed = tracks.some((t) => t.check?.reason === 'placed_missing');
    const c = batchCheckCard(tracks, (t) => artistTitle(t.artist, t.title),
      { card: cardSummary(tracks.map((t) => t.check!)), placed: placed ? CARD_PLACED : null });
    return c && { tone: 'warn', summary_text: c.summary, lead_text: c.lead ?? null, hint_text: c.hint,
      steps: c.steps.map((x) => ({ step_parts: joined(x.parts.map((p) => ({ text: p.text, strong: !!p.strong }))),
        note_text: x.note ?? null, songs: x.list ?? [] })) };
  },
  // how a batch ended, as the Upgrade and AIFF panels still work it out (V6.5/V6.6, E5b3a): each words what it did its
  // own way, and the number goes where the panel hides it
  batch_end: (result: AiffBatchResult, problem: { kind: ProblemKind; message: string } | null) => {
    const actions = result.results.map((r) => r.action);
    const aiff = actions.some((a) => a === 'convert' || a === 'rename');
    const mode = actions.includes('add_new') ? 'new_track' : actions.includes('discard') ? 'discard' : 'same_track';
    const e = batchEnd(mode, { ok: !problem, kind: problem?.kind, message: problem?.message, result });
    const note = aiff ? aiffEndNote(e) : endNote(e);
    // its "only clean names" is the button pressed: here, what the done songs were
    const words = aiff ? madeWords(e.done, result.results.every((r) => r.state !== 'done' || r.action === 'rename')) : endWords(e);
    const shown = (e.done || e.kind === 'done') && !endNoteSaysCount(e);
    return { done_text: shown ? words.label : null, unit_text: shown ? words.unit : null,
      note_text: note?.text ?? null, note_tone: note?.tone ?? null };
  },
  // one file's card, as AiffCard still works it out (V6.5/V6.6, E5c1): its rows (the window glues "24-bit" together),
  // outcome rows and lossy note
  aiff_card: (aiff: TrackAiff, state: 'none' | 'ready' | 'unreadable', running: boolean) => ({ ...aiff,
    rows: aiffRows(aiff).map((r) => ({ label: r.k, text: r.v?.replaceAll('\u2011', '-') ?? null, file_name: r.from ?? null,
      new_name: r.to ?? null })),
    outcomes: aiffOutcomes(aiff, { state, running }), lossy_text: aiffNotes(aiff).below[0]?.text ?? null }),
  // the head, the button and the empty state of a plan, as the panel still works them out (V6.5/V6.6, E5c3):
  // `panelHead`, `runLabel`, `blockReason` and `emptyWords`; the title of the files left ("3 left as they are") is the
  // engine's alone, the panel puts "Left as they are" and a number of its own over them
  aiff_plan_words: (plan: AiffPlan, origin: 'library' | 'todo' = 'library') => {
    const head = panelHead(plan.scope, plan, origin);
    const block = plan.total ? blockReason(plan) : null;
    const empty = panelPhase({ phase: 'ready', plan }, null) === 'empty';
    return { title_text: head.title, sub_text: head.sub, empty_text: empty ? emptyWords(plan.scope) : null,
      format_text: showsFormat(plan) ? FORMAT_SENTENCE : null, outcomes: planOutcomes(plan),
      lossy_text: lossyNote(plan.lossy), space: spaceRows(plan).map((r) => ({ needs_text: r.needs, free_text: r.free })),
      run: plan.total ? { label: runLabel(plan.scope, plan, origin), blocked: !!block, blocked_text: block?.text ?? null }
        : null,
      blocked_tone: block?.tone ?? null };
  },
  // the two lists of an end, as the Upgrade panel still works them out (V6.5/V6.6, E5b4): `endRows` over the rows the
  // panel started with, their folder its second line, the mark by the row's state
  batch_end_lists: (results: ItemResult[], songs: Record<string, EndSong>) => {
    const started = results.filter((r) => songs[r.track]).map((r) => ({ track_id: r.track, name: songs[r.track].name,
      sub: songs[r.track].folder, cover_url: songs[r.track].cover_url, state: 'waiting' as const, text: null }));
    const { notDone, left } = endGroups(endRows(started, results));
    const mode = results.some((r) => r.action === 'discard') ? 'discard' : 'same_track';
    const list = (title_text: string, rows: typeof notDone) => (rows.length ? [{ title_text,
      rows: rows.map((r) => ({ track_id: r.track_id, name: r.name, folder: r.sub, cover_url: r.cover_url,
        tone: r.state === 'skipped' ? 'warn' : r.state === 'failed' ? 'problem' : null, text: r.text })) }] : []);
    return [...list(notDoneTitle(notDone.length, mode), notDone), ...list(leftTitle(left.length), left)];
  },
  // Resume or Try again, as the panels still work them out (V6.5/V6.6, E5b5): `resumeLabel` and `canTryAgain`, the
  // second over the end `batchEnd` makes
  batch_next: (result: AiffBatchResult, problem: { kind: ProblemKind; message: string } | null) => {
    const e = batchEnd('same_track', { ok: !problem, kind: problem?.kind, message: problem?.message, result });
    return { resume: e.resume ? { label: resumeLabel(e.resume.left) } : null,
      again: canTryAgain(e) ? { label: 'Try again' } : null };
  },
  // the line under the foot's buttons after an undo, as `undoProblem` and `undoProblemLine` still make it (V6.5/V6.6, E5a4b)
  not_undone_text: (names: string[]) => {
    const results = names.map((track) => ({ track, state: 'refused' as const, reason: null, message: 'why' }));
    const p = undoProblem({ ok: true, result: { batch: null, total: names.length, undone: 0, refused: names.length,
      failed: 0, recovered: [], not_undone_text: null, results } });
    return p && undoProblemLine(p, (name) => name);
  },
  // what was replaced where, as the panel's card says it (V6.5, E5a2): it shows the undo line only for a check that
  // can be undone
  check_replaced: (item: TodoItem, today: string) => {
    const r = replacedCard(item.check, item);
    return r && { title_text: r.title, since_text: sinceText(item.check?.since ?? null, today) || null,
      undo_text: item.can_undo ? r.undo : null,
      files: r.rows.map((x) => ({ what: x.icon, name_text: x.name, where_text: x.where })) };
  },
  // Done and Undo as the foot still works them out (V6.5/V6.6): `doneLabel` and `undoTitle` for one check (CheckFoot
  // draws the sent `undo_text`), `undoFoot` for several (BatchCheckFoot); the engine's commands and ids it can't say
  check_buttons: (songs: UndoFacts[], fromSync = false) => {
    const view = (s: UndoFacts) => (s.reason === null ? undefined
      : { reason: s.reason, rekordbox: { entries: s.in_rekordbox ? 1 : 0, kept: [] } });
    const foot = undoFoot(songs.map((s) => ({ track_id: s.key, can_undo: s.can_undo })), {}, fromSync);
    const tip_text = undoTitle(songs.filter((s) => s.can_undo).map(view));
    return { done: { label: doneLabel(songs.map(view)) }, undo_ids: foot.ids, cant_text: foot.cant,
      undo: !foot.ids.length ? null : songs.length === 1 ? { tip_text } : { label: foot.label, tip_text } };
  },
  // the note under a row of a batch or of several checks
  rekordbox_note: (check: RekordboxCheckView) => checkRow({ check } as TodoItem, '', 'detail').notes[0] ?? null,
  day_text: (started: string | null, today: string) => sinceText(started, today),
  // why the AIFF button is off (V6.1, E1b2b)
  aiff_blocked_text: (why_not: string | null, action: TrackAiff['action'], state: 'none' | 'ready' | 'unreadable', running: boolean) =>
    aiffBlocked({ why_not, action } as TrackAiff, { state, running }),
  source_how_text: sourceHowWords,
  song_length: duration,
  same_track_short: sameTrackWhy,
  // the save question's heading counts the rows its list shows while the person switches renames: the sentence stays the window's
  save_headline: saveHeadline,
  // what a running job keeps from starting (V6.7/V6.8, E7b1a): the window's one function says the accounts' answer only
  blocks_of: (own: string | null, holder: Obj | null, _sync: boolean, signIn: boolean) => {
    const snap = (kind: string) => ({ kind, running: true }) as JobSnap;
    const accounts_text = accountBlocked({ job: own ? snap(own) : null, console_running: !!holder,
      sign_in: signIn ? snap('account_sign_in') : null });
    return { accounts: accounts_text !== null, accounts_text };
  },
};

/** `actual` has the window's fields only: every one of them must equal the case's (the engine's extra fields are not
 * the window's to say). */
function subset(actual: unknown, expected: unknown): unknown {
  // a list of another length is a difference, not a shorter window answer: the case's list is compared whole
  if (Array.isArray(actual) && Array.isArray(expected)) {
    return actual.length === expected.length ? actual.map((a, i) => subset(a, expected[i])) : expected;
  }
  if (actual && expected && typeof actual === 'object' && typeof expected === 'object') {
    return Object.fromEntries(Object.keys(actual).map((k) => [k, subset((actual as Obj)[k], (expected as Obj)[k])]));
  }
  return expected;
}

describe('parity cases on the window functions', () => {
  it('skips only functions that have cases, and every other case has an adapter', () => {
    expect([...ENGINE_ONLY_FNS].filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
    expect([...ENGINE_ONLY_IDS].filter((id) => !CASES.some((c) => c.id === id))).toEqual([]);
    expect(CASES.filter((c) => !isEngineOnly(c) && !(c.fn in ADAPTERS)).map((c) => c.id)).toEqual([]);
    expect(Object.keys(ADAPTERS).filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
  });
  const twins = CASES.filter((c) => !isEngineOnly(c));
  it.each(twins.map((c): [string, ParityCase] => [c.id, c]))('%s', (_id, c) => {
    const actual = ADAPTERS[c.fn](...c.args);
    expect(actual).toEqual(subset(actual, c.expect));
  });
});

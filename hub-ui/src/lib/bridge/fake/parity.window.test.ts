// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists, the accounts and the ladder, Settings' rows and panels, Setup) left no adapter.
import { describe, expect, it } from 'vitest';
import { sourceHowWords } from '../../copy';
import { problemWords } from './problemWords';
import { readBlockIn } from '../../stores/hub';
import type { PlaylistService, ReadStatus, TrackAiff } from '../types';
import { artistTitle, duration } from '../../format';
import { saveHeadline } from '../../../pages/playlists/tidyModel';
import { aiffBlocked } from '../../decisions/aiffModel';
import { NONE_CONFIRM } from '../../../pages/todo/candidates';
import {
  sameTrackWhy,
} from '../../decisions/decisionModel';
import { CASES, type ParityCase } from './parityCases';

/** The functions the window has no copy of: the engine says them (the Download limits page, V6.9, window W9a; the
 *  Playlists page and AddRow, V6.10, window W9b), the page reads the fields. */
const ENGINE_ONLY_FNS = new Set([
  // a problem's words and the banner's holder sentence (V6.2): the window reads `said` and `sentence_text`
  'problem_words', 'problem_detail', 'sentence', 'assessment', 'backlog', 'clears_text', 'compare_days', 'compare_run', 'day_label', 'day_tooltip',
  'default_service', 'downloads_count', 'extra_options', 'last_download', 'service_status', 'signal_latest', 'signals_by_kind',
  'suggestion', 'today_line', 'verdict_sub', 'verdict_title', 'zone_index', 'zone_range', 'zone_tone',
  'signal_title', 'limit_suggestion', 'signals_card', 'left_today', 'days_used', 'usage_day', 'zone_rows',
  'change_folders', 'folder_problem', 'listed', 'move_routes', 'overlap_cards', 'playlist_found_line', 'playlist_info',
  'playlist_lossless', 'playlist_read_line', 'playlist_remove_confirm', 'playlist_setup', 'playlist_track_marks', 'tracks_move',
  'undo_counts', 'rows_text', 'overlap_unit', 'overlap_text', 'folders_change', 'undo_going', 'checklist_text', 'unknown_text',
  // the accounts and the ladder (V6.11, window W11a): AccountPanel, SourceLadder and AccountFlow read the engine's fields
  'account_view', 'qobuz_share', 'ladder', 'login_offer', 'login_menu', 'sign_in_phase', 'keychain_text', 'check_tone', 'sign_out_confirm',
  // Settings (V6.11/V6.12, window W11b): the rows, the Spotify and Liked music panels, the programs, the reopen note, the
  // tools card and the update words are the engine's; the page, RowPanel, YouTubeMusicPanel and StepTools read the fields
  'settings_rows', 'update_words', 'spotify_panel', 'liked_music_panel', 'tool_rows', 'tool_value', 'tools_change_lines', 'tools_waiting',
  'tools_back', 'reports_text', 'tools_fix_text',
  // a parked better version's ways and Edit line (V6.3): the cards read `Upgrade.ways` and `edit_text` / `edit_tone`
  'upgrade_ways', 'edit_words',
  // which file of a duplicate group is picked and the line when none is (FX3-E1b): the card reads `pair`
  'recommend', 'no_winner_hint_text',
  // the missing files (V6.3/V6.4, FX3-Cb2): the panels read `missing`, the dry run's answer (its items, words, button and
  // `confirm`), the group's `all.label` and the day words inside the engine's lines
  'missing_song', 'missing_preview', 'missing_reason_words', 'confirm_for', 'missing_summary', 'select_all_label', 'short_day',
  // the Favourites' list operations (V6.1, E1c3): the window sends `edit_favourites`, the engine edits the stored list
  'favourites_edit',
  // the tidy-up and save windows (V6.11/V6.12, window W11c): the groups, the places, the count lines, the save's results, the
  // undo rows' words and a skipped move's tone are the engine's; MovesPanel, TidyList and ChangePanel read the fields
  // (`save_count` is asked with the answer the person's ticks and switches make)
  'tidy_rows', 'tidy_count', 'save_count', 'save_outcome', 'undo_rows', 'skip_tone',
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
  'track_actions', 'search_gap',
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
  // why a To-do list holds nothing (FX3-E7): the window reads `empty` and `empty_text`
  'todo_empty',
  // the card, the head line and Discard's question of several selected upgrades (V6.3/V6.4, W3a2a): the window reads the
  // dry run's `ways`, `before_text` and `confirm`
  'selection_ways', 'selection_before', 'selection_items', 'discard_confirm',
  // Undo's question (V6.3, E3b1a): the window reads `undo_upgrade_preview`'s `confirm`
  'upgrade_undo_confirm',
  // a group's head button (V6.4): the window draws `head_action`
  'group_action',
  // the panel's line when no action runs for several missing songs (V6.3/V6.4, W3a3b): the window reads `none_text`
  'missing_none_line',
  // whether neither button takes a missing song: the panel reads `missing.dim`
  'missing_dim',
  // a duplicate group's file words (V6.3/V6.4, W3a4): the window reads `format_text`, `keep_text` and `keep_all_text`
  'file_format', 'keep_file_text', 'keep_all',
  // the words of one song's details (V6.1/V6.3, E1a4, W3b3a): both panels read the sent `quality_text`, `file_state_text`
  // and `source_how_text` (the last has its adapter for Sync's card)
  'track_words',
  // "Is this the same song?" line for line and the lines under a free download (V6.3/V6.4, W3b3a, FX3-W2a1): the panels
  // draw `lines`, `line_text` and `hint_text`
  'question_lines', 'free_hint', 'free_line',
  // what a version of "Wrong song?" offers and says (V6.3/V6.4, W3b3b): the dialog draws the candidate's `length_tone`,
  // `match_tone`, `can_use`, `no_preview_text` and `line_text`
  'candidate_words']);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  // which login blocks a read, as Sync's card and the add row still work it out: the words of the window's block are
  // the engine's `login_block`
  read_words: (problem: ReadStatus['problem'], problem_service: PlaylistService | null, _message: string,
    services: ReadStatus['services']) => {
    const block = readBlockIn({ problem, problem_service, services } as ReadStatus);
    return { login_block: block ? problemWords(block.kind, null, block.service) : null };
  },
  // why the AIFF button is off (V6.1, E1b2b)
  aiff_blocked_text: (why_not: string | null, action: TrackAiff['action'], state: 'none' | 'ready' | 'unreadable', running: boolean) =>
    aiffBlocked({ why_not, action } as TrackAiff, { state, running }),
  source_how_text: sourceHowWords,
  // "None of these"'s question (FX3-E3b): the window's fixed words never knew of a waiting version, so with one their body
  // is not the window's to say
  reject_confirm: (parked: string | null) => {
    const { body, ...rest } = NONE_CONFIRM;
    return parked ? rest : { ...rest, body };
  },
  song_length: duration,
  same_track_short: sameTrackWhy,
  // the save question's heading counts the rows its list shows while the person switches renames: the sentence stays the window's
  save_headline: saveHeadline,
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
    expect(CASES.filter((c) => !ENGINE_ONLY_FNS.has(c.fn) && !(c.fn in ADAPTERS)).map((c) => c.id)).toEqual([]);
    expect(Object.keys(ADAPTERS).filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
  });
  const twins = CASES.filter((c) => !ENGINE_ONLY_FNS.has(c.fn));
  it.each(twins.map((c): [string, ParityCase] => [c.id, c]))('%s', (_id, c) => {
    const actual = ADAPTERS[c.fn](...c.args);
    expect(actual).toEqual(subset(actual, c.expect));
  });
});

// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists, the accounts and the ladder, Settings' rows and panels, Setup) left no adapter.
import { describe, expect, it } from 'vitest';
import { sourceHowWords } from '../../copy';
import { problemWords } from './problemWords';
import { readBlockIn } from '../../stores/hub';
import type { LibrarySort, LibraryView, PlaylistService, ReadStatus, TrackAiff, TrackDetail } from '../types';
import { cutoffStat, fileAwayWords, qualityWords } from '../../format';
import { stripView } from '../../components/summaryStripModel';
import { defaultSort } from '../../../pages/library/libraryModel';
import { saveHeadline } from '../../../pages/playlists/tidyModel';
import { aiffBlocked } from '../../decisions/aiffModel';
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
  'track_actions',
  // a held song's wait, the order of the crates and a bought file's name (V6.1, FX1): rows, `sidebar` and `track` say them
  'row_wait', 'crate_labels', 'bought_name',
  // what a To-do group's "all" button selects (V6.2, window W1b1b): the page selects the sent `all.ids`
  'group_all_ids',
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
  // the cutoff card as one phrase (V6.1, FX1-E1b): the engine joins it; the window shows the card (`cutoff`)
  'cutoff_text',
  // how names and searches compare (names.py): the window compares none, it sends the query
  'fold', 'search_fold']);

/** Cases where the engine's rule differs from the window's. */
// `order` asked outside a playlist is `artist`: the window never asks it there (its columns have no `#`)
const ENGINE_ONLY_IDS = new Set<string>(['sort_unlisted_order_is_artist', 'sort_all_order_descending']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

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
  // the words of one song's details the window still makes, for To-do's panel (V6.1, E1a4; the Library reads the rest)
  track_words: (t: Obj) => ({
    source_how_text: sourceHowWords(t.source_how),
    quality_text: qualityWords(t.quality, t.quality_label, t.sound_checked),
    file_state_text: fileAwayWords(t as Parameters<typeof fileAwayWords>[0]),
  }),
  source_how_text: sourceHowWords,
  // the sort a view opens with when nothing is saved (window W1 reads `sort`), the strip's To-do words (window W3 reads
  // `to_do_text`, `to_do_tip_text`) and the cutoff card (window W2 reads `cutoff`)
  applied_sort: (view: LibraryView, sort: LibrarySort | null) => sort ?? defaultSort(view),
  to_do_words: (to_do: number, not_lossless: number) => {
    const by_quality = { lossless: 0, good_lossy: not_lossless, weak: 0, fake: 0, missing: 0 };
    const row = stripView({ tracks: not_lossless, lossless_share: 0, by_quality, upgrades_ready: 0, to_do, to_do_text: null,
      to_do_tip_text: null, not_lossless, not_lossless_in_todo: to_do }).notLossless;
    return { to_do_text: row.todo, to_do_tip_text: row.tip };
  },
  cutoff: (e: { status: TrackDetail['status']; cutoff_hz: number | null; path?: string; import_state?: string }) =>
    cutoffStat({ status: e.status, cutoff_hz: e.cutoff_hz, path: e.path, sound_checked: e.import_state !== 'identified' }),
  // the save question's heading counts the rows its list shows while the person switches renames: the sentence stays the window's
  save_headline: saveHeadline,
};

/** `actual` has the window's fields only: every one of them must equal the case's (the engine's extra fields are not
 * the window's to say). */
function subset(actual: unknown, expected: unknown): unknown {
  if (Array.isArray(actual) && Array.isArray(expected)) return actual.map((a, i) => subset(a, expected[i]));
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

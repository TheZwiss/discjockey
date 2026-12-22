// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists, the accounts and the ladder, Settings' rows and panels, Setup) left no adapter.
import { describe, expect, it } from 'vitest';
import { alsoHint, pageEmpty, playable, playlistCell, rowDim, rowInTodo, rowTitleTip, titleNote } from '../../../pages/library/libraryModel';
import { saveHeadline } from '../../../pages/playlists/tidyModel';
import { CASES, type ParityCase } from './parityCases';

/** The functions the window has no copy of: the engine says them (the Download limits page, V6.9, window W9a; the
 *  Playlists page and AddRow, V6.10, window W9b), the page reads the fields. */
const ENGINE_ONLY_FNS = new Set(['assessment', 'backlog', 'clears_text', 'compare_days', 'compare_run', 'day_label', 'day_tooltip',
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
  // the Library's view state (V6.1, E1a2): Page.svelte computes the facts itself, no model function
  'library_state']);

/** Cases where the engine's rule differs from the window's (V6.1, E1a1): the window's `rowInTodo` reads the row's status and
 *  quality only, so it lists a file whose sound isn't checked, a Download again and a Never download song, and misses an
 *  own file with a better version waiting and a waiting song with no record yet that has an open question. */
const ENGINE_ONLY_IDS = new Set(['in_todo_own_file_upgrade', 'in_todo_sound_not_checked', 'in_todo_download_again_asked',
  'in_todo_never_without_file', 'in_todo_open_question_no_record']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  // the Library's row fields (V6.1): the table's dimming, play, note and playlist cell; To-do membership
  row_state: (r: Parameters<typeof rowDim>[0]) => ({ playable: playable(r), dim: rowDim(r), dim_text: rowTitleTip(r, '').split('\n')[1] ?? null }),
  row_place: (place: string | null, playlist: boolean) => ({ place_text: titleNote({ place, file_state: 'here' }, playlist ? 'playlist' : 'all') }),
  row_playlists: (playlists: string[]) => {
    const cell = playlistCell({ playlists });
    return { playlists_text: cell ? cell.tip.slice(3) : null, playlists_more: cell?.more ?? 0 };
  },
  in_todo: (_id: string, e: Obj | null) => rowInTodo({ status: e?.status ?? 'missing', upgrade_ready: !!e?.upgrade,
    in_playlists: e?.in_playlists ?? true, hidden: !!e?.hidden, file_state: e?.path ? 'here' : 'no_file',
    wait: e?.status === 'missing' ? 'not_found' : 'waiting', in_missing_files: !!e?.missing_since && !e?.file_gone }),
  // the empty states (V6.1, E1a2): the headline or the playlist's one line, and the second line
  library_empty_words: (lib: Parameters<typeof pageEmpty>[0], query: string, filter: Parameters<typeof pageEmpty>[2]) => {
    const { page, line } = pageEmpty(lib, query, filter);
    return { empty_text: page?.title ?? line, empty_body_text: page?.body ?? null, empty_kind: page?.kind ?? null };
  },
  also_text: alsoHint,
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

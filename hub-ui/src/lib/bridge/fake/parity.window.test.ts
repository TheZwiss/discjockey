// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists, the accounts and the ladder, Settings' rows and panels, Setup) left no adapter.
import { describe, expect, it } from 'vitest';
import {
  NOT_FOUND_WORD, aiffHeader, alsoHint, fileName, hasSubfolders, libraryCalls, nextTryLine, noFileNote, notFoundTip, pageEmpty, placeLine,
  playable, playlistCell, playlistsLine, rowDim, rowInTodo, rowTitleTip, segOptions, shortUrl, subtitleParts, titleNote, waitWords,
} from '../../../pages/library/libraryModel';
import { cdjAllKeys, upgradeAllKeys } from '../../../pages/todo/todoModel';
import { crateTip, favouriteOf, favouriteRow, foldersAround, libraryFolderTip, playlistTip, revealPath,
  watchedTip } from '../../shell/browserModel';
import { crateItems, tooManyText } from '../../../pages/settings/cratesModel';
import { navTip } from '../../shell/sidebarModel';
import { cratesOf } from './library';
import { PLAYLIST_SERVICE_NAMES, READ_NEEDS_SETUP, detailLine, problemCopy, sentence, sourceHowWords } from '../../copy';
import { readBlockIn, readNeedsSetupIn, type ReadBlock } from '../../stores/hub';
import type { PlaylistService, ReadStatus, SetupStatus, Sidebar, SidebarCrate, TrackAiff, TrackDetail, WatchedEntry } from '../types';
import { fileAwayWords, qualityWords } from '../../format';
import { saveHeadline } from '../../../pages/playlists/tidyModel';
import { decisionFor } from '../../decisions/decisionModel';
import { aiffBlocked } from '../../decisions/aiffModel';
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
  // the Library's view state (V6.1, E1a2): Page.svelte computes the facts itself, no model function
  'library_state',
  // the buttons of one song (V6.1, E1b2b): the window has no one list; the details' foot (footAction, aiffShown) and
  // To-do's panel (actionsFor) each decide a part, and put a CDJ file's Convert beside its open check
  'track_actions']);

/** Cases where the engine's rule differs from the window's (V6.1, E1a1): the window's `rowInTodo` reads the row's status and
 *  quality only, so it lists a file whose sound isn't checked, a Download again and a Never download song, and misses an
 *  own file with a better version waiting and a waiting song with no record yet that has an open question. */
const ENGINE_ONLY_IDS = new Set(['in_todo_own_file_upgrade', 'in_todo_sound_not_checked', 'in_todo_download_again_asked',
  'in_todo_never_without_file', 'in_todo_open_question_no_record',
  // V6.1, E1a3: the window's note says a day that has passed as that day, and never its year (its `next` comes from the
  // track details, where the engine has said "next_sync" already)
  'no_file_not_found_due', 'no_file_not_found_next_year',
  // the engine answers with the stored spelling (the playlists.txt line's, a folder's without the trailing slash); the
  // window asks by the route's text
  'library_target_playlist', 'library_target_trailing_slash',
  // V6.2: the window's detail line leaves a crashed sync's opening under "Something went wrong"; the engine drops it, as
  // it does under the Sync card's own "The sync stopped unexpectedly"
  'problem_detail_restated_sync',
  // V6.1, E1b2a: a resume count has its thousands; where the view has no button, Page.svelte's template says it, no
  // function
  'library_actions_resume_many', 'library_actions_no_files', 'library_actions_gone', 'library_actions_library_empty',
  // V6.1/V6.2, E1c1: the window's watched row says "Settings → Watched folders" for too many; the engine says the
  // Library header's sentence
  'watched_tip_too_many']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** The window's headline and button in the engine's field names (an address is the engine's `goto`). */
function windowWords(kind: string, service: PlaylistService | null) {
  const c = problemCopy(kind, { service });
  const goto = c.action?.retry ? 'retry' : c.action?.report ? 'report' : c.action?.href?.slice(2).replace('/', '_');
  return { title_text: c.title, action: c.action ? { label: c.action.label, goto } : null };
}

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  // a problem's words (V6.2): the window's headline and button, and the detail line
  problem_words: (kind: string, _message: string, service: PlaylistService | null) => windowWords(kind, service),
  problem_detail: (message: string | null, title: string) => detailLine(message, title) || null,
  // a holder's words as a sentence; the banner's block and why the header's Read playlists is off (ReadStatus.svelte's
  // line, without its running sync)
  sentence,
  read_words: (problem: ReadStatus['problem'], problem_service: PlaylistService | null, _message: string,
    services: ReadStatus['services'], noPlaylistsFile: boolean) => {
    const sp = { problem, problem_service, services } as ReadStatus;
    const block: ReadBlock | null = readBlockIn(sp);
    const needsSetup = readNeedsSetupIn(sp, { playlists: !noPlaylistsFile } as SetupStatus);
    return { login_block: block ? windowWords(block.kind, block.service) : null,
      blocked_text: block ? `Connect ${PLAYLIST_SERVICE_NAMES[block.service]} first.` : needsSetup ? READ_NEEDS_SETUP : null };
  },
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
  // what a song without a file says (V6.1, E1a3): the table's badge and the details' note
  next_try_text: nextTryLine,
  wait_mark: (wait: 'waiting' | 'not_found' | null, off: boolean, next_try: string | null, hidden: boolean, today: string) => {
    if (wait === null) return null;
    return wait === 'not_found' ? { tone: 'missing', text: NOT_FOUND_WORD, tip_text: notFoundTip({ next_try, hidden }, today) }
      : { tone: 'quiet', text: waitWords(off).word, tip_text: waitWords(off).tip };
  },
  no_file_text: (wait: 'waiting' | 'not_found', next: string | null, off: boolean, hidden: boolean) => noFileNote(wait, next, off, hidden),
  // the header: the engine has `songs` only for a read playlist, the one view whose count the window moves
  header_subtitle: (subtitle: string[], songs: { listed: number; with_file: number } | null, strip: boolean) =>
    subtitleParts({ subtitle, songs, view: songs ? 'playlist' : 'all', read_at: songs ? '2026-11-01T10:00:00' : null }, strip),
  library_filters: (chips: Parameters<typeof segOptions>[0], chosen: Parameters<typeof segOptions>[1]) =>
    segOptions(chips, chosen).map(({ key, label, count, dot }) => ({ key, label, count, dot })),
  // the window asks the sidebar for the folder's lines inside; it says the sentence of too many itself (its template)
  folder_crates: (kind: 'watched' | 'crate' | 'library' | null, below: number) => ({ has_subfolders: hasSubfolders(
    { view: kind === null ? 'all' : 'folder', folder_kind: kind, key: '/x', rows: [] },
    { watched: [kind === 'crate' ? { path: '/p', crate_count: 1, too_many: false, crates: [{ path: '/x', has_crates: below > 0 }] }
      : { path: '/x', crate_count: below, too_many: below > 25, crates: [] }] } as never) }),
  library_target: (view: 'all' | 'playlist' | 'folder', key: string | null, playlists: string[], folders: string[]) =>
    libraryCalls(view === 'all' ? { kind: 'all' } : view === 'playlist' ? { kind: 'playlist', name: key! } : { kind: 'folder', path: key! },
      { playlists: playlists.map((name) => ({ name })), library_folders: folders.map((name) => ({ name, path: `Library/${name}` })) } as never)[0],
  // what a song waits for (V6.1, E1b1a): the window reads the whole to-do list and says no item id
  track_decision: (id: string, e: Obj, check: Obj | null, duplicates: Obj[], upgrade: Obj | null) =>
    decisionFor([...(check ? [check] : []), ...duplicates] as Parameters<typeof decisionFor>[0],
      { track_id: id, path: e.path, upgrade: upgrade as TrackDetail['upgrade'],
        missing: e.missing_since ? ({} as NonNullable<TrackDetail['missing']>) : null }),
  // the Library header's one button (V6.1, E1b2a): the window's kind stands for the engine's action
  library_actions: (lib: { aiff_stopped: Parameters<typeof aiffHeader>[0] }) => {
    const h = aiffHeader(lib.aiff_stopped, false);
    return [{ id: h.kind === 'resume' ? 'batch_resume' : 'make_aiff', label: h.label, tip_text: h.tip }];
  },
  // what a To-do group's "all" button selects (V6.2, E1b1b): the window says item keys (`<group>/<song>`)
  group_all_ids: (group: string, items: Obj[]) =>
    (group === 'cdj' ? cdjAllKeys : upgradeAllKeys)({ items } as never).map((k) => k.slice(group.length + 1)),
  // why the AIFF button is off (V6.1, E1b2b)
  aiff_blocked_text: (why_not: string | null, action: TrackAiff['action'], state: 'none' | 'ready' | 'unreadable', running: boolean) =>
    aiffBlocked({ why_not, action } as TrackAiff, { state, running }),
  // the words of one song's details (V6.1, E1a4): the window says "" for a fact that isn't there, the engine null; the
  // window's "–" for a song in no playlist is its own (the engine says null and `in_playlists` tells)
  track_words: (t: Obj) => ({
    place_text: placeLine(t.place) || null,
    playlists_text: playlistsLine({ in_playlists: true, playlists: t.playlists }),
    file_name: fileName(t.path) || null,
    source_url_text: shortUrl(t.source_url) || null,
    source_how_text: sourceHowWords(t.source_how),
    quality_text: qualityWords(t.quality, t.quality_label, t.sound_checked),
    file_state_text: fileAwayWords(t as Parameters<typeof fileAwayWords>[0]),
  }),
  source_how_text: sourceHowWords,
  short_url: (url: string | null) => shortUrl(url) || null,
  // the sidebar's tooltips and a Favourite's row (V6.1/V6.2, E1c1)
  playlist_tip: (name: string, service: PlaylistService | null, songs: number | null, enabled: boolean) =>
    playlistTip({ name, service, songs, enabled }),
  watched_tip: (place: string, files: number, shown: number, crates: number, too_many: boolean, state: WatchedEntry['state']) =>
    watchedTip({ place, files, too_many, state, crate_count: crates,
      crates: Array.from({ length: crates }, (_, i) => ({ hidden: i >= shown })) } as unknown as WatchedEntry),
  crate_tip: (tip: string, files: number, state: WatchedEntry['state'], name: string, hidden: boolean, too_many: boolean,
    crate_count: number) => crateTip({ tip, files, hidden } as SidebarCrate, { name, state, too_many, crate_count } as WatchedEntry),
  library_folder_tip: (name: string, files: number) => libraryFolderTip({ name, files }),
  favourite_row: (key: string, playlists: Sidebar['playlists'], watched: WatchedEntry[],
    library_folders: Sidebar['library_folders']) => {
    const side = { playlists, watched, library_folders } as unknown as Sidebar;
    const f = favouriteOf(side, key)!;
    const row = favouriteRow(f, side);
    return { key: f.key, kind: f.kind, name: f.name, service: f.service, enabled: f.enabled, count: f.count, path: f.path,
      state: f.state, tip_text: row.tip, dim: f.kind === 'playlist' && !f.enabled };
  },
  // what a collection's row offers (V6.1/V6.2, E1c2a)
  reveal_path: (key: string, playlists: Sidebar['playlists'], watched: WatchedEntry[],
    library_folders: Sidebar['library_folders']) => {
    const side = { playlists, watched, library_folders } as unknown as Sidebar;
    return revealPath(favouriteRow(favouriteOf(side, key)!, side));
  },
  folders_around: (key: string, _playlists: Sidebar['playlists'], watched: WatchedEntry[]) =>
    foldersAround({ watched } as unknown as Sidebar, key.slice('folder:'.length)),
  crate_search_words: (watched: string, path: string) =>
    crateItems({ crates: cratesOf([`${path}/x.mp3`], [watched], {})[watched].crates } as never)[0].find,
  // the page signals and the note over a folder's crate switches (V6.2, E1c3): the window says them after the page's name
  todo_signal: (todo: number) => navTip('todo', '', { todo, sync: null, limitsWarning: false }).split(' · ')[1] ?? null,
  limits_signal: (limitsWarning: boolean) => navTip('limits', '', { todo: 0, sync: null, limitsWarning }).split(' · ')[1] ?? null,
  crates_too_many_note: (crates: number) => tooManyText({ crates: Array.from({ length: crates }) as never[] }),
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

// Fake mode only: the registry of the parity cases (tests/fixtures/parity/*.json): the name a case says -> the fake's
// function. tests/test_parity_cases.py holds the Python side of the same names; parity.test.ts runs every case here.
// A later area adds its functions here with its case file.
import { assessment, clearsText, dayLabel, dayTooltip, defaultService, downloadsCount, extraOptions, lastDownload,
  signalLatest, todayLine, verdictSub, verdictTitle, zoneIndex, zoneRange, zoneTone, backlog, compareDays, compareRun,
  serviceStatus, signalsByKind, suggestion, signalTitle, limitSuggestion, signalsCard, leftToday, daysUsed, usageDay,
  zoneRows } from './limitsWords';
import { accountView, checkResult, keychainTexts, ladder, loginMenu, loginOffer, qobuzShare, signInOffer, signOutConfirm } from './accountWords';
import { likedMusicPanel, reportsText, settingsRows, spotifyPanel, toolRows, toolValue, toolsBack, toolsFixText, toolsChangeLines, toolsWaiting,
  updateWords } from './settingsWords';
import { folderTexts, importView, musicCheck, musicStatus, phaseLine, phaseShare, removeWords, tooManyText } from './importWords';
import { setupDone, setupSetUp, setupSpotifyCard, setupSpotifyParts, setupSteps } from './setupWords';
import { batchUndo, libraryPlace, runWhenText, saveCount, saveHeadline, saveOutcome, skipTone, tidyCount, tidyFacts, tidyGroup, tidyPairs,
  undoBlocked, undoRowName, undoTexts } from './tidy';
import type { MissingAction, RemovalPreview, SaveFiles, SaveItem, TidyRow, TodoItem, TrackDetail, UndoRow, Upgrade } from '../types';
import {
  changeFolders, checklistText, folderProblem, foldersChange, listed, moveRoutes, overlapCards, overlapText, overlapUnit, rowsText,
  playlistFoundLine, playlistInfo, playlistLossless, playlistReadLine, playlistSetup, playlistTrackMarks, removeConfirm,
  tracksMove, undoCounts, undoGoing, unknownText,
} from './playlists';
import { cutoffOf, cutoffText, freeHint, freeLine, todoFilters, todoSub, type FakeState, type FakeTrack } from './data';
import {
  alsoHint, editedFavourites, limitsSignal, todoSignal, appliedSort, toDoWords, stripWords, cratesOf, crateTip, folderCrates, libraryFolderTip, playlistTip, sidebarRows, watchedTip, headerSubtitle, inTodo, libraryEmptyWords, libraryFilters, libraryState, libraryTarget, nextTryText,
  noFileText, rowPlace, rowPlaylists, rowState, rowWait, boughtName, boughtNameText, boughtDeletesText, shortUrl, trackDecision, trackWords, waitMark,
} from './library';
import { aiffBlockedText, groupAction, libraryActions, searchGap, trackActions } from './actions';
import { editWords, sameTrackShort, selectionBefore, selectionItems, selectionWays, upgradeWays } from './upgradeWays';
import { discardConfirm, rejectConfirm, skippedWhy, upgradeUndoConfirm } from './questions';
import { confirmFor, itemDetail, missingDetail, missingDim, noneLine, previewMissing, reasonWords, selectAllLabel, shortDay,
  summary, whyNot } from './missingFiles';
import { fileFormat, keepAllWords, keepFileText, noWinnerHintText } from './duplicateWords';
import { candidateWords } from './candidateWords';
import { fold, searchFold } from './names';
import { sourceHowWords } from '../../copy';
import { duration } from '../../format';
import { compareLines, recommend } from './folders';
import { awayMark, batchTipText, groupAllIds, todoEmpty, todoRow, todoRowState, type RowSource } from './todoRows';
import { problemDetail, problemWords, readWords, sentence } from './problemWords';

/** What the cutoff card reads of a song's record, as the fake's track has it. */
type CutoffRecord = { status: FakeTrack['status']; cutoff_hz: number | null; path?: string | null; import_state?: string };
/** As models.sound_judged, the other way round: the fake's `unchecked` for a record's `import_state`. */
const unchecked = (state?: string) => state !== undefined && state !== 'done';
const cutoffTrack = (e: CutoffRecord) => ({ status: e.status, cutoff_hz: e.cutoff_hz, unchecked: unchecked(e.import_state), path: e.path });
/** A song's record as the engine keeps it (the `in_todo` cases), as the fake's track. */
type SongRecord = { status: FakeTrack['status']; cutoff_hz: number | null; in_playlists: boolean; hidden?: boolean; upgrade?: object;
  import_state?: string; missing_since?: string; file_gone?: boolean };
const fakeTrackOf = (id: string, e: SongRecord) => ({ track_id: id, status: e.status, cutoff_hz: e.cutoff_hz, in_playlists: e.in_playlists,
  hidden: !!e.hidden, upgrade: e.upgrade ?? null, other: null, own: id.startsWith('local:'), unchecked: unchecked(e.import_state),
  missing: e.missing_since ? { since: e.missing_since } : undefined, fileGone: !!e.file_gone }) as unknown as FakeTrack;

/** A song as the `missing_*` cases describe it (tests/test_parity_cases.py `_missing_state` builds the engine's): a
 *  playlist song in "Techno 2019" whose file waits as missing, unless its case says otherwise. */
type MissingSong = { key?: string; folder?: string; since?: string; in_playlists?: boolean; never?: boolean; hidden?: boolean;
  missing?: boolean; has_file?: boolean; waiting?: boolean; refused?: string; asked?: boolean; check?: boolean;
  away?: 'offline' | 'folder_missing'; found?: string[] };
function missingState(songs: MissingSong[]): FakeState {
  const tracks = songs.map(({ key = 't1', folder = 'Techno 2019', since = '2026-11-12', ...c }) => ({
    track_id: key, artist: 'Artist', title: 'Song', folder, in_playlists: c.in_playlists ?? true, hidden: !!c.hidden,
    status: c.has_file === false ? 'missing' : 'lossless',
    missing: c.has_file === false || c.missing === false ? undefined
      : { since, found: c.found?.map((f) => `Library/${f}/Artist - Song.aiff`) },
    away: c.away, fileGone: !!c.asked, rekordbox_check: c.check ? { reason: 'renamed', since } : null,
    upgrade: c.waiting || c.refused ? { auto_refused: c.refused ? { message: c.refused } : undefined } : null,
  }));
  const never = songs.filter((c) => c.never).map((c) => c.key ?? 't1');
  return { now: new Date(2026, 10, 18, 12), never, tracks, playlists: [], imp: { folders: [] } } as unknown as FakeState;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
export const PARITY: Record<string, (...args: any[]) => unknown> = {
  // a To-do row's key, name, second line and badge, and a batch row's tooltip (V6.3/V6.4, E3c1); a batch's name and
  // second line are given
  todo_row: (item: RowSource, name?: string, sub?: string) =>
    todoRow(item, name === undefined || sub === undefined ? undefined : { name, sub }),
  batch_tip_text: batchTipText,
  // a row's away mark, and a To-do item's marks (V6.3/V6.4, E3c2)
  away_mark: awayMark,
  todo_row_state: todoRowState,
  // "Is this the same song?" line for line, and a song's length as shown (V6.3/V6.4, E3c3)
  question_lines: compareLines,
  song_length: duration,
  // what a version of "Wrong song?" offers and says (V6.3/V6.4, E3c4)
  candidate_words: candidateWords,
  // the filter strip, the free downloads' line and the header's second line (V6.3/V6.4, E3c3)
  todo_filters: todoFilters,
  // why a To-do list holds nothing, and its words (FX3-E7)
  todo_empty: todoEmpty,
  free_hint: freeHint,
  free_line: freeLine,
  todo_sub: todoSub,
  // the Library's row fields (V6.1, E1a1)
  row_state: rowState,
  row_place: rowPlace,
  row_playlists: rowPlaylists,
  in_todo: (k: string, e: SongRecord | null, held: string[], never: object) =>
    inTodo(k, e && fakeTrackOf(k, e), new Set(held), Object.keys(never)),
  // the Library's view state and empty words (V6.1, E1a2)
  library_state: libraryState,
  library_empty_words: libraryEmptyWords,
  also_text: alsoHint,
  // what a song without a file says, the header, the filter strip, a folder's folders inside, what is answered (V6.1, E1a3)
  next_try_text: nextTryText,
  wait_mark: waitMark,
  no_file_text: noFileText,
  header_subtitle: headerSubtitle,
  applied_sort: appliedSort,
  to_do_words: toDoWords,
  strip_words: stripWords,
  cutoff: (e: CutoffRecord) => cutoffOf(cutoffTrack(e)),
  cutoff_text: (e: CutoffRecord) => cutoffText(cutoffOf(cutoffTrack(e))),
  library_filters: libraryFilters,
  folder_crates: folderCrates,
  row_wait: rowWait,
  bought_name: boughtName,
  bought_name_text: boughtNameText,
  bought_deletes_text: boughtDeletesText,
  crate_labels: (files: string[], watched: string) => cratesOf(files, [watched], {})[watched].crates.map((c) => c.label),
  library_target: libraryTarget,
  // what a song waits for (V6.1, E1b1a): views.track_decision's arguments, handed to the fake's function as the items
  // `todo` lists
  track_decision: (id: string, e: { path: string | null; missing_since?: string }, check: TodoItem | null,
    duplicates: TodoItem[], upgrade: Upgrade | null) => trackDecision([...(check ? [check] : []), ...duplicates],
    { track_id: id, path: e.path, upgrade, missing: e.missing_since ? ({} as NonNullable<TrackDetail['missing']>) : null }),
  // what a To-do group's "all" button selects (V6.2, E1b1b)
  group_all_ids: groupAllIds,
  // the buttons of a Library view (V6.1, E1b2a)
  library_actions: libraryActions,
  // the buttons of one song's details and why the AIFF one is off (V6.1, E1b2b)
  track_actions: trackActions,
  search_gap: searchGap,
  aiff_blocked_text: aiffBlockedText,
  // the words of one song's details (V6.1, E1a4)
  track_words: trackWords,
  source_how_text: sourceHowWords,
  short_url: shortUrl,
  // names compared (names.py)
  fold,
  search_fold: searchFold,
  // the sidebar's rows (V6.1/V6.2, E1c1): the tooltips and what a Favourite says of its row
  playlist_tip: playlistTip,
  watched_tip: watchedTip,
  crate_tip: crateTip,
  library_folder_tip: libraryFolderTip,
  favourite_row: (key: string, playlists: Parameters<typeof sidebarRows>[0], watched: Parameters<typeof sidebarRows>[1],
    folders: Parameters<typeof sidebarRows>[2]) => ({ key, ...sidebarRows(playlists, watched, folders).targets.get(key)! }),
  // what a collection's row offers (V6.1/V6.2, E1c2a)
  reveal_path: (key: string, playlists: Parameters<typeof sidebarRows>[0], watched: Parameters<typeof sidebarRows>[1],
    folders: Parameters<typeof sidebarRows>[2]) => sidebarRows(playlists, watched, folders).targets.get(key)!.reveal_path,
  folders_around: (key: string, playlists: Parameters<typeof sidebarRows>[0], watched: Parameters<typeof sidebarRows>[1],
    folders: Parameters<typeof sidebarRows>[2]) => sidebarRows(playlists, watched, folders).targets.get(key)!.around,
  crate_search_words: (watched: string, path: string) =>
    cratesOf([`${path}/x.mp3`], [watched], {})[watched].crates[0].search_words,
  // the Favourites' list operations (V6.1, E1c3): api.HubApi._favourites_edited
  favourites_edit: editedFavourites,
  // the page signals and the note over a folder's crate switches (V6.2, E1c3)
  todo_signal: todoSignal,
  limits_signal: limitsSignal,
  crates_too_many_note: tooManyText,
  // a problem's words (V6.2): the headline, the message under it, the way on
  problem_words: problemWords,
  problem_detail: problemDetail,
  // a holder's words as a sentence and the read status's words (E1a5b)
  sentence,
  read_words: readWords,
  zone_index: zoneIndex,
  assessment,
  zone_tone: zoneTone,
  zone_range: zoneRange,
  verdict_title: verdictTitle,
  verdict_sub: verdictSub,
  compare_days: compareDays,
  compare_run: compareRun,
  extra_options: extraOptions,
  today_line: todayLine,
  last_download: lastDownload,
  backlog,
  service_status: serviceStatus,
  default_service: defaultService,
  signals_by_kind: signalsByKind,
  clears_text: clearsText,
  suggestion,
  day_label: dayLabel,
  day_tooltip: dayTooltip,
  signal_latest: signalLatest,
  downloads_count: downloadsCount,
  playlist_info: playlistInfo,
  playlist_setup: playlistSetup,
  playlist_lossless: playlistLossless,
  playlist_track_marks: playlistTrackMarks,
  overlap_cards: overlapCards,
  playlist_found_line: playlistFoundLine,
  playlist_read_line: playlistReadLine,
  rows_text: rowsText,
  overlap_unit: overlapUnit,
  overlap_text: overlapText,
  folders_change: foldersChange,
  undo_going: undoGoing,
  checklist_text: checklistText,
  unknown_text: unknownText,
  change_folders: changeFolders,
  move_routes: moveRoutes,
  tracks_move: tracksMove,
  folder_problem: folderProblem,
  listed,
  playlist_remove_confirm: removeConfirm,
  undo_counts: undoCounts,
  signal_title: signalTitle,
  limit_suggestion: limitSuggestion,
  signals_card: signalsCard,
  left_today: leftToday,
  days_used: daysUsed,
  usage_day: usageDay,
  zone_rows: zoneRows,
  account_view: accountView,
  qobuz_share: qobuzShare,
  ladder,
  sign_out_confirm: signOutConfirm,
  login_offer: loginOffer,
  login_menu: loginMenu,
  sign_in_phase: signInOffer,
  keychain_text: keychainTexts,
  check_tone: checkResult,
  settings_rows: settingsRows,
  update_words: updateWords,
  spotify_panel: spotifyPanel,
  liked_music_panel: likedMusicPanel,
  tool_rows: toolRows,
  tool_value: (t: { version: string | null; source: string }) => toolValue(t.version, t.source),
  tools_change_lines: toolsChangeLines,
  reports_text: reportsText,
  tools_fix_text: toolsFixText,
  tools_waiting: toolsWaiting,
  tools_back: toolsBack,
  // Tidy-up (V6.11, E11c): the tidy list's rows and facts, the count lines, the save's sums, the undo's rows, a skip's tone
  tidy_rows: (p: { rows: TidyRow[]; items?: unknown }) => ({
    rows: p.rows.map((r) => ({ group: tidyGroup(r.yours, r.skip !== null), from_text: libraryPlace(r.from), to_text: libraryPlace(r.to) })),
    ...tidyFacts(p.rows, p.rows, 'items' in p) }),
  tidy_count: (items: { from: string; to: string; n?: number }[]) => tidyCount(tidyPairs(items)),
  save_count: (answer: { items: SaveItem[] }, files: SaveFiles | null) => saveCount(answer.items, files),
  save_outcome: saveOutcome,
  save_headline: saveHeadline,
  run_when: runWhenText,
  batch_undo: batchUndo,
  undo_texts: undoTexts,
  undo_blocked: undoBlocked,
  undo_rows: (p: { rows: UndoRow[] }) => p.rows.map((r) => ({ from_text: libraryPlace(r.from), to_text: libraryPlace(r.to),
    name_text: undoRowName(r.label, r.kind) })),
  skip_tone: skipTone,
  // the music folder (V6.11, E11d1): a folder check's path and question, the status's marks
  music_check: musicCheck,
  music_status: musicStatus,
  // Setup (V6.11, E11d1): the six steps from the status's facts, Spotify's line by its state
  setup_steps: (status: Parameters<typeof setupDone>[0] & Parameters<typeof setupSetUp>[0]) => setupSteps(setupDone(status), setupSetUp(status)),
  setup_spotify: setupSpotifyParts,
  setup_spotify_card: setupSpotifyCard,
  // the import card (V6.11, E11d2a): the card from the job's facts and the two counts; a running phase's line and fill
  import_status: importView,
  import_phase: (phase: Parameters<typeof phaseLine>[0], done: number, total: number) => ({ text: phaseLine(phase, done, total),
    share: phaseShare(phase, done, total) }),
  // the watched folders (V6.11, E11d2b): each row's words and marks and the list's, the unreadable files' name and place, the
  // question before a removal
  folder_rows: (answer: Parameters<typeof folderTexts>[0], home: string) => {
    const out = folderTexts(answer, home);
    return { rows: out.folders.map(({ state_text, tone, files_text, label_text, path_text, crate_switches }) =>
      ({ state_text, tone, files_text, label_text, path_text, crate_switches })),
    watching: out.watching, unreadable_text: out.unreadable_text, row: out.row };
  },
  unreadable_files: (answer: Parameters<typeof folderTexts>[0], home: string) =>
    folderTexts(answer, home).unreadable.map(({ name, where_text }) => ({ name, where_text })),
  removal_confirm: (preview: Pick<RemovalPreview, 'name' | 'files' | 'redownload'>, where: string | null) => removeWords(preview, where),
  // a parked better version's ways and buttons (V6.3, E3a1)
  upgrade_ways: upgradeWays,
  selection_ways: selectionWays,
  selection_before: selectionBefore,
  selection_items: selectionItems,
  discard_confirm: discardConfirm,
  upgrade_undo_confirm: upgradeUndoConfirm,
  skipped_why: skippedWhy,
  missing_none_line: noneLine,
  missing_dim: missingDim,
  same_track_short: sameTrackShort,
  // the Edit line and a group's head button (V6.3/V6.4, E3a3)
  edit_words: editWords,
  group_action: groupAction,
  // what a duplicate group's files are called and what its buttons say (V6.3/V6.4, E3b2)
  file_format: fileFormat,
  keep_file_text: keepFileText,
  keep_all: keepAllWords,
  // which file of a duplicate group the panel picks, and the line when it picks none (V6.3/V6.4, FX3-E1b)
  recommend,
  no_winner_hint_text: noWinnerHintText,
  // "None of these"'s question (FX3-E3b)
  reject_confirm: rejectConfirm,
  // the missing files (V6.3/V6.4, FX3-Cb2): one song's line and details, the two actions' dry run, the words of a reason,
  // Don't want it's question, the one line of a run, the head link and a day
  missing_song: (song: MissingSong) => {
    const state = missingState([song]);
    return { detail: itemDetail(state, state.tracks[0]), missing: missingDetail(state, state.tracks[0]) };
  },
  missing_preview: (songs: MissingSong[], ids: string[], action: MissingAction) => previewMissing(missingState(songs), ids, action),
  missing_reason_words: reasonWords,
  confirm_for: confirmFor,
  missing_summary: summary,
  select_all_label: selectAllLabel,
  short_day: (iso: string, today: string) => shortDay(iso, new Date(`${today}T12:00:00`)),
};

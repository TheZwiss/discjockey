// Fake mode only: the registry of the parity cases (tests/fixtures/parity/*.json): the name a case says -> the fake's
// function. tests/test_parity_cases.py holds the Python side of the same names; parity.test.ts runs every case here.
// A later area adds its functions here with its case file.
import { assessment, clearsText, dayLabel, dayTooltip, defaultService, downloadsCount, extraOptions, lastDownload,
  signalLatest, todayLine, verdictSub, verdictTitle, zoneIndex, zoneRange, zoneTone, backlog, compareDays, compareRun,
  serviceStatus, signalsByKind, suggestion, signalTitle, limitSuggestion, signalsCard, leftToday, daysUsed, usageDay,
  zoneRows, dayLimit, dayLimitText, dayLimitTip } from './limitsWords';
import { accountView, checkResult, keychainTexts, ladder, loginMenu, loginOffer, qobuzShare, signInOffer, signOutConfirm } from './accountWords';
import { likedMusicPanel, reportsText, settingsRows, spotifyPanel, toolRows, toolValue, toolsBack, toolsFixText, toolsChangeLines, toolsWaiting,
  updateWords } from './settingsWords';
import { folderTexts, importView, musicCheck, musicStatus, phaseLine, phaseShare, removeWords, tooManyText } from './importWords';
import { setupDone, setupSetUp, setupSpotifyCard, setupSpotifyParts, setupSteps } from './setupWords';
import { neverTitle } from './switches';
import { lastEvents } from './replay';
import { batchUndo, libraryPlace, runWhenText, saveCount, saveHeadline, saveOutcome, skipTone, tidyCount, tidyFacts, tidyGroup, tidyPairs,
  undoBlocked, undoRowName, undoTexts } from './tidy';
import type { Budget, RemovalPreview, Result, SaveFiles, SaveItem, Service, TidyRow, TodoItem, TrackDetail, UndoRow,
  Upgrade } from '../types';
import {
  changeFolders, checklistText, folderProblem, foldersChange, listed, moveRoutes, overlapCards, overlapText, overlapUnit, playlistsCount,
  playlistFoundLine, playlistInfo, playlistLossless, playlistReadLine, playlistSetup, playlistTrackMarks, removeConfirm,
  tracksMove, undoCounts, undoGoing, unknownText,
} from './playlists';
import { cutoffOf, cutoffText, freeHint, todoFilters, todoSub, type FakeTrack } from './data';
import {
  alsoHint, editedFavourites, limitsSignal, todoSignal, appliedSort, toDoWords, stripWords, cratesOf, crateTip, folderCrates, libraryFolderTip, playlistTip, sidebarRows, watchedTip, headerSubtitle, inTodo, libraryEmptyWords, libraryFilters, libraryState, libraryTarget, nextTryText,
  noFileText, rowPlace, rowPlaylists, rowState, rowWait, boughtName, boughtNameText, shortUrl, trackDecision, trackWords, waitMark,
} from './library';
import { aiffBlockedText, groupAction, libraryActions, trackActions } from './actions';
import { editWords, sameTrackShort, selectionBefore, selectionWays, upgradeWays } from './upgradeWays';
import { discardConfirm, skippedWhy, undoWhyText, upgradeUndoConfirm } from './questions';
import { noneLine } from './missingFiles';
import { fileFormat, keepAllWords, keepFileText } from './duplicateWords';
import { candidateWords } from './candidateWords';
import { batchCard, batchProgress, checkButtons, checkCard, checkReplaced, dayText, itemText, keptText, notUndoneText, onDay, rekordboxNote }
  from './checks';
import { aiffCard, aiffPlanWords, undoneWords } from './convert';
import { batchEnd, batchEndLists, batchLine, batchNext } from './batchEnd';
import { fold, searchFold } from './names';
import { collectionSwitch } from './scope';
import { autoReadDue, collectionTips, deferredChecksText, inScope, planKinds, planScope, planSection, planSections, planWhy,
  runTime, startBlockedText, syncOutlook, type OutlookRow, waitingAnswersText, dayBar, leftOutText, leftOutWhere, limitsLine, planFold,
  upToDateLine, upgradesReady } from './syncPlan';
import { howMany } from './plan';
import { folderCount, folderTip, healthLine, nextSync } from './dashboard';
import { addResult, doneShare, fromText, jobLine, lengthCheckText, progressText, readingText, resultBadge, runPosition,
  secondsLeftText, songStart, stepWords, usageText } from './runWords';
import { noteLine, startNotes } from './auto';
import { endDetail, endLists, endNotes, endNotesText, runCounts, runDidText, runEnd, stoppedAfter, stoppedText, tookText, waitingText } from './runs';
import { blocksOf } from './console';
import type { Money } from './limitsWords';
import { sourceHowWords } from '../../copy';
import { duration, percent } from '../../format';
import { compareLines } from './folders';
import { awayMark, batchTipText, groupAllIds, todoRow, todoRowState, type RowSource } from './todoRows';
import { loginBlockLine, problemDetail, problemWords, readWords, sentence } from './problemWords';

/** What the cutoff card reads of a song's record, as the fake's track has it. */
type CutoffRecord = { status: FakeTrack['status']; cutoff_hz: number | null; path?: string | null; import_state?: string };
const cutoffTrack = (e: CutoffRecord) => ({ status: e.status, cutoff_hz: e.cutoff_hz, unchecked: e.import_state === 'identified', path: e.path });
/** A song's record as the engine keeps it (the `in_todo` cases), as the fake's track. */
type SongRecord = { status: FakeTrack['status']; cutoff_hz: number | null; in_playlists: boolean; hidden?: boolean; upgrade?: object;
  import_state?: string; missing_since?: string; file_gone?: boolean };
const fakeTrackOf = (id: string, e: SongRecord) => ({ track_id: id, status: e.status, cutoff_hz: e.cutoff_hz, in_playlists: e.in_playlists,
  hidden: !!e.hidden, upgrade: e.upgrade ?? null, other: null, own: id.startsWith('local:'), unchecked: e.import_state === 'identified',
  missing: e.missing_since ? { since: e.missing_since } : undefined, fileGone: !!e.file_gone }) as unknown as FakeTrack;

/* eslint-disable @typescript-eslint/no-explicit-any */
export const PARITY: Record<string, (...args: any[]) => unknown> = {
  // what each row of the Sync plan is, and the plan's sections (V6.7/V6.8, E7a1)
  plan_why: planWhy,
  in_scope: (row, off: string[], weekly_off: string[]) => inScope(row, { off, weekly_off }),
  plan_section: planSection,
  plan_sections: planSections,
  plan_kinds: planKinds,
  plan_scope: planScope,
  // the lines beside the plan, what a login holds up, and the automatic read (V6.7/V6.8, E7a3)
  waiting_answers_text: waitingAnswersText,
  deferred_checks_text: deferredChecksText,
  login_block_line: loginBlockLine,
  auto_read_due: autoReadDue,
  // what the ticked songs of a plan mean (V6.7/V6.8, E7a4a)
  run_time: runTime,
  sync_outlook: syncOutlook,
  // the day card's bar (V6.7/V6.8, E7b2)
  day_bar: dayBar,
  // today's limit as one whole, with the words the day card says of it (E7e2a)
  day_limit: (money: Partial<Record<Service, Budget>>) => {
    const day = dayLimit(money);
    return day && { used: day.used, allowance: day.allowance,
      text: dayLimitText(day.accounts.map((a) => a.name), day.allowance), tip_text: dayLimitTip(day.accounts) };
  },
  // the library's health and a folder in words (E7e2b)
  percent_text: percent,
  health_line: healthLine,
  folder_count: folderCount,
  folder_tip: folderTip,
  // what the switches leave out, the line under the bar, the closed lists and up to date (V6.7/V6.8, E7b3)
  left_out_text: leftOutText,
  left_out_where: leftOutWhere,
  limits_line: limitsLine,
  plan_fold: planFold,
  upgrades_ready: upgradesReady,
  never_title: neverTitle,
  // the song a run has in work (V6.7/V6.8, E7c1a, E7c1b)
  song_start: songStart,
  run_position: runPosition,
  job_line: jobLine,
  reading_text: readingText,
  step_words: stepWords,
  from_text: fromText,
  length_check_text: lengthCheckText,
  usage_text: usageText,
  // how far the download or the batch is (V6.7/V6.8, E7c3)
  progress_text: progressText,
  done_share: doneShare,
  seconds_left_text: secondsLeftText,
  // a finished song's badge, line and picture (V6.7/V6.8, E7c4a)
  result_badge: resultBadge,
  // the counts of a run's results so far (V6.7/V6.8, E7d5)
  add_result: addResult,
  // what a run did, counted once (V6.7/V6.8, E7d1a)
  run_counts: runCounts,
  // a run's rows as the end screen lists and counts them (V6.7/V6.8, E7d3a)
  end_lists: (results: Result[], auto: Parameters<typeof endLists>[1], order: string[]) => {
    const { lists, rest } = endLists(results, auto, order);
    return [lists, rest];
  },
  // the line under a song's name on the end screen (V6.7/V6.8, E7d4a)
  end_detail: endDetail,
  // what the numbers of a run's end can't say (V6.7/V6.8, E7d4b)
  end_notes: endNotes,
  end_notes_text: endNotesText,
  run_did_text: runDidText,
  stopped_after: stoppedAfter,
  took_text: tookText,
  // how a run ended (V6.7/V6.8, E7d2a)
  run_end: runEnd,
  stopped_text: stoppedText,
  waiting_text: waitingText,
  // a window that opens in the middle of a job (V6.7/V6.8, E7c2b)
  last_events: lastEvents,
  up_to_date_line: upToDateLine,
  collection_switch: collectionSwitch,
  blocks_of: blocksOf,
  collection_tips: collectionTips,
  start_blocked_text: startBlockedText,
  // the "how many" choices, what each does and which kept choice it means now (V6.7/V6.8, E7a6a); the engine answers
  // the pair (choices, default)
  how_many: (rows: Parameters<typeof howMany>[0], money: Money, sections: string[]) => {
    const made = howMany(rows, money, sections);
    return [made.presets, made.default_how_many];
  },
  // the next sync the Dashboard says (V6.7/V6.8, E7e1b): the engine answers its five facts of rows judged by the switches
  next_sync: (rows: (Parameters<typeof inScope>[0] & OutlookRow)[], off: string[], weekly_off: string[], money: Money) => {
    const judged = rows.map((a) => ({ ...a, section: '', left_out: !inScope(a, { off, weekly_off }) }));
    const { run_tracks, time_value_text, time_unit_text, limit_reached, blocked_text } = nextSync(judged, money);
    return { run_tracks, time_value_text, time_unit_text, limit_reached, blocked_text };
  },
  // the note under Start, by whether rekordbox runs (V6.7/V6.8, E7a6b)
  start_notes: startNotes,
  note_line: noteLine,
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
  // one check's card: its numbered steps, summary and note (V6.5, E5a1)
  check_card: checkCard,
  kept_text: keptText,
  // what a check's step replaced, a row's word about rekordbox and a day in words (V6.5, E5a2)
  check_replaced: checkReplaced,
  rekordbox_note: rekordboxNote,
  day_text: dayText,
  // a batch's card over its songs, and its day after the list's title (V6.5/V6.6, E5a4a)
  batch_card: batchCard,
  on_day: onDay,
  not_undone_text: notUndoneText,
  undone_words: undoneWords,
  item_text: itemText,
  batch_progress: batchProgress,
  // how a batch ended, in a page's words (V6.5/V6.6, E5b3a)
  batch_end: batchEnd,
  aiff_card: aiffCard,
  // a plan with the title of the files left as they are (V6.5/V6.6, E5c2)
  aiff_plan_words: aiffPlanWords,
  batch_line: batchLine,
  // the two lists of an end (V6.5/V6.6, E5b4)
  batch_end_lists: batchEndLists,
  // Resume or Try again (V6.5/V6.6, E5b5)
  batch_next: batchNext,
  // Done and Undo of one check, a batch or several, and why none can be undone (V6.5/V6.6, E5a3)
  check_buttons: checkButtons,
  undo_why_text: undoWhyText,
  // the filter strip, the free downloads' line and the header's second line (V6.3/V6.4, E3c3)
  todo_filters: todoFilters,
  free_hint: freeHint,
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
  crate_labels: (files: string[], watched: string) => cratesOf(files, [watched], {})[watched].crates.map((c) => c.label),
  library_target: libraryTarget,
  // what a song waits for (V6.1, E1b1a): views.track_decision's arguments, handed to the fake's function as the items
  // `todo` lists
  track_decision: (id: string, e: { path: string | null; missing_since?: string }, check: TodoItem | null,
    duplicates: TodoItem[], upgrade: Upgrade | null, today: string) => trackDecision(
    [...(check ? [check] : []), ...duplicates],
    { track_id: id, path: e.path, upgrade, missing: e.missing_since ? ({} as NonNullable<TrackDetail['missing']>) : null }, today),
  // what a To-do group's "all" button selects (V6.2, E1b1b)
  group_all_ids: groupAllIds,
  // the buttons of a Library view (V6.1, E1b2a)
  library_actions: libraryActions,
  // the buttons of one song's details and why the AIFF one is off (V6.1, E1b2b)
  track_actions: trackActions,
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
  playlists_count: playlistsCount,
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
  discard_confirm: discardConfirm,
  upgrade_undo_confirm: upgradeUndoConfirm,
  skipped_why: skippedWhy,
  missing_none_line: noneLine,
  same_track_short: sameTrackShort,
  // the Edit line and a group's head button (V6.3/V6.4, E3a3)
  edit_words: editWords,
  group_action: groupAction,
  // what a duplicate group's files are called and what its buttons say (V6.3/V6.4, E3b2)
  file_format: fileFormat,
  keep_file_text: keepFileText,
  keep_all: keepAllWords,
};

// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists, the accounts and the ladder, Settings' rows and panels, Setup) left no adapter.
import { describe, expect, it } from 'vitest';
import { sourceHowWords } from '../../copy';
import { problemWords } from './problemWords';
import { readBlockIn } from '../../stores/hub';
import type { FileSide, FreeDownload, PlaylistService, ReadStatus, TodoFilter, TrackAiff, TrackDetail,
  MissingAction, MissingPreview, QuestionPair, RekordboxCheckView, TodoItem, Candidate, AiffBatchResult, ProblemKind } from '../types';
import { artistTitle, duration, FILE_STATE_TAG, FILE_STATE_WORDS, fileAwayWords, qualityWords, rowAway } from '../../format';
import { compareLines, freeHint, itemKey, rowAwayTag, rowBadge, rowDim, rowSub, segOptions } from '../../../pages/todo/todoModel';
import { saveHeadline } from '../../../pages/playlists/tidyModel';
import { aiffBlocked } from '../../decisions/aiffModel';
import { aiffEndNote, madeWords } from '../../decisions/aiffBatchModel';
import {
  batchCheckCard, batchEnd, checkCard, endNote, endNoteSaysCount, endWords, checkRow, doneLabel, fileFormat, isOwnCheck, keepLabel, keepWords, keptLine, replacedCard, sameTrackWhy,
  sinceText, undoAsk, undoFoot, undoLabel, undoProblem, undoProblemLine, undoTitle,
} from '../../decisions/decisionModel';
import { missingButtons } from '../../decisions/missingModel';
import { summary } from './missingFiles';
import { canUse, lengthTone, matchTone, previewOffer, secondLine } from '../../../pages/todo/candidates';
import { CARD_PLACED, cardSummary, type UndoFacts } from './checks';
import { CASES, type ParityCase } from './parityCases';

/** The functions the window has no copy of: the engine says them (the Download limits page, V6.9, window W9a; the
 *  Playlists page and AddRow, V6.10, window W9b), the page reads the fields. */
const ENGINE_ONLY_FNS = new Set([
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
  'undo_counts', 'rows_text', 'overlap_unit', 'overlap_text', 'folders_change', 'undo_going', 'checklist_text', 'unknown_text',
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
  // a batch row's tooltip (V6.3/V6.4, E3c1): the window joins the names inline in the page's template
  'batch_tip_text',
  // the header's second line: the window shows the engine's `sub`
  'todo_sub',
  // the card, the head line and Discard's question of several selected upgrades (V6.3/V6.4, W3a2a): the window reads the
  // dry run's `ways`, `before_text` and `confirm`
  'selection_ways', 'selection_before', 'discard_confirm',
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
  'batch_progress']);

// Cases of a function the window has that its copy does not know the rule of: the engine and the fake have these.
const ENGINE_ONLY_IDS = new Set([
  // the window's own keep words put a badge ("FAKE · 16.0 kHz", "LOSSY") into the button, and tell two fake files
  // apart by their badges, where the engine says the plain words for both and so goes on to the folder
  'keep_fake', 'keep_lossy', 'keep_two_fakes',
  // the window's strip keeps the one chosen filter at zero; the engine keeps every one asked for (`todo list --group`)
  'filters_two_asked',
  // the window dims an own song under Upgrade ready; the engine's rule (never an own file) wins, as no playlist is
  // expected to hold it
  'state_off_own',
  // the window's dialog colours the score from 80 up; the engine's `matches` decides. It calls the current version
  // "marked as wrong" (a search marks nothing) and keeps the separator in front of a missing artist
  'cand_high_score_no_match', 'cand_low_score_match', 'cand_no_score', 'cand_current', 'cand_current_rejected',
  'cand_no_artist',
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
  // the window asks about a placement for a missing file as about a replace, as if there were an old file to bring back
  'undo_placed', 'undo_placed_in_rekordbox', 'undo_many_placed', 'undo_placed_and_upgrade', 'undo_placed_and_converted',
  // the window's copy says "new version" for a song with no parked one and has no words for a library swapped meanwhile
  'short_no_upgrade', 'short_other_library',
  // the window words a batch that did several things, or placed songs, as one kind, and counts "0 of 0" where Stop came
  // before the batch
  'end_converted_and_renamed', 'end_mixed', 'end_mixed_none_done', 'end_placed', 'end_stopped_before_start']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** The window's question in the engine's field names; a window without a tone leaves it out. */
const asConfirm = (q: { title: string; body?: string; confirmLabel?: string; tone?: string }) =>
  ({ title: q.title, body: q.body, confirm_label: q.confirmLabel, ...(q.tone ? { tone: q.tone } : {}) });

/** A file that is away, as the window's `AwayTag` says it. */
const windowMark = (a: ReturnType<typeof rowAway>) => (a ? { text: FILE_STATE_TAG[a], tip_text: FILE_STATE_WORDS[a] } : null);

/** Neighbouring plain pieces as one: the window splits a sentence where it picks words for one song or several. */
const joined = (parts: { text: string; strong: boolean }[]) => parts.reduce<typeof parts>((out, p) => {
  const last = out[out.length - 1];
  return last && !last.strong && !p.strong ? [...out.slice(0, -1), { text: last.text + p.text, strong: false }] : [...out, p];
}, []);

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  // what a version of "Wrong song?" offers and says, as the dialog still works it out (V6.3/V6.4, E3c4)
  candidate_words: (c: Candidate) => {
    const tone = (t: 'ok' | 'warn' | 'none') => (t === 'ok' ? 'good' : t === 'none' ? null : t);
    return { length_tone: tone(lengthTone(c)), match_tone: tone(matchTone(c)), can_use: canUse(c),
      no_preview_text: previewOffer(c).title, line_text: secondLine(c) };
  },
  // which login blocks a read, as Sync's card and the add row still work it out: the words of the window's block are
  // the engine's `login_block`
  read_words: (problem: ReadStatus['problem'], problem_service: PlaylistService | null, _message: string,
    services: ReadStatus['services']) => {
    const block = readBlockIn({ problem, problem_service, services } as ReadStatus);
    return { login_block: block ? problemWords(block.kind, null, block.service) : null };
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
  // Done and Undo as the foot still works them out (V6.5/V6.6): `undoLabel` for one check (CheckFoot), `undoFoot` for
  // several (BatchCheckFoot); the engine's commands and ids it can't say
  check_buttons: (songs: UndoFacts[], fromSync = false) => {
    const view = (s: UndoFacts) => (s.reason === null ? undefined
      : { reason: s.reason, rekordbox: { entries: s.in_rekordbox ? 1 : 0, kept: [] } });
    const foot = undoFoot(songs.map((s) => ({ track_id: s.key, can_undo: s.can_undo })), {}, fromSync);
    const undone = songs.filter((s) => s.can_undo).map(view);
    const label = songs.length === 1 ? undoLabel(view(songs[0])) : foot.label;
    return { done: { label: doneLabel(songs.map(view)) }, undo_ids: foot.ids, cant_text: foot.cant,
      undo: foot.ids.length ? { label, tip_text: undoTitle(undone) } : null };
  },
  // the note under a row of a batch or of several checks
  rekordbox_note: (check: RekordboxCheckView) => checkRow({ check } as TodoItem, '', 'detail').notes[0] ?? null,
  day_text: (started: string | null, today: string) => sinceText(started, today),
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
  question_lines: (pair: QuestionPair) => compareLines(pair).map((l) =>
    ({ key: l.key, song_text: l.song, file_text: l.file, differs: l.differs, tip_text: l.fileTitle ?? null })),
  song_length: duration,
  // the filter strip (V6.3/V6.4, E3c3): the window knows one chosen filter, the engine takes several
  todo_filters: (chips: Record<TodoFilter, number>, asked: TodoFilter[]) => segOptions(chips, asked[0] ?? 'all'),
  free_hint: (direct: boolean) => freeHint([{ direct } as FreeDownload]),
  same_track_short: sameTrackWhy,
  // Undo's question (V6.3, E3b1a): the window names the button `confirmLabel`; Undo takes the check, not its facts
  upgrade_undo_confirm: (checks: UndoFacts[]) => asConfirm(undoAsk(checks.map((c) =>
    ({ reason: c.reason!, rekordbox: { entries: c.in_rekordbox ? 1 : 0, kept: [] } })))),
  // a To-do row's words (V6.3/V6.4, E3c1): the window joins the name in the page's template, and takes a batch's from
  // the answer
  todo_row: (i: TodoItem, name?: string, sub?: string) => {
    const badge = rowBadge(i);
    return { item_key: itemKey(i), name: name ?? artistTitle(i.artist, i.title), sub: sub ?? rowSub(i),
      badge: { tone: badge.quality, text: badge.label } };
  },
  // a row's away mark and a To-do item's marks (V6.3/V6.4, E3c2): the window says the state in an `AwayTag` with the
  // panel's line as its tooltip, and has no words for why a row is dimmed; a batch has neither
  away_mark: (state: TodoItem['file_state']) => windowMark(rowAway({ file_state: state })),
  todo_row_state: (i: TodoItem) => ({ away: windowMark(i.batch ? null : rowAwayTag(i)), dim: rowDim(i) }),
  // a duplicate group's file words (V6.3/V6.4, E3b2): the window reads the format from the path, joins "Keep the …" to
  // the file's words, and writes the hint under its "keep all" row in the component
  file_format: fileFormat,
  keep_file_text: (file: FileSide, files: FileSide[]) => keepWords(files, file.file_id).label,
  keep_all: (n: number) => ({ keep_all_text: keepLabel(n) }),
  // the save question's heading counts the rows its list shows while the person switches renames: the sentence stays the window's
  save_headline: saveHeadline,
  // which of the two lines a selection with nothing to do says (V6.3/V6.4, E3b3): the window picks one of the two
  // previews' `words` by the songs' main actions
  missing_none_line: (songs: { main: MissingAction | null; runs: boolean }[]) => {
    const preview = (action: MissingAction, runs: boolean) => ({ button: runs ? 'x' : null, items: [], confirm: null,
      words: summary(action, { skipped: songs.length }) }) as unknown as MissingPreview;
    return missingButtons({ download_again: preview('download_again', false),
      dont_want: preview('dont_want', songs.some((x) => x.runs)) }, songs.flatMap((x) => (x.main ? [x.main] : []))).none;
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

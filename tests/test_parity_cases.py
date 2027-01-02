"""The parity cases (issue 39, phase 6, D4.4/D4.6): each file of `tests/fixtures/parity/` lists cases `{id, fn, args,
expect}` of one area's engine functions. The same cases run here on Python and in the window's tests on the fake's
twin (`hub-ui/src/lib/bridge/fake/parity.test.ts`) and, where the window still has its own function, on that one
(`parity.window.test.ts`), so an engine word or decision and its fake cannot drift apart.

A case names a function of `REGISTRY` below; a name that is not there fails, and so does a function no case uses. A
later area adds its file and its functions here and in `fake/parity.ts`."""
import json
from datetime import date
from pathlib import Path

import pytest

from discjockey import accounts, batches, events, missing, names, words
from discjockey import playlists_file as pf
from discjockey.hub import actions, jobs, views
from discjockey.hub.api import HubApi, rows_from, save_count as api_save_count
from discjockey.models import Action, SourceTrack

PARITY = Path(__file__).parent / "fixtures" / "parity"


def _folder_rows(answer: dict) -> dict:
    """The words of `views.folder_texts`' answer, as the cases pin them (not the facts the case gave)."""
    keys = ("state_text", "tone", "files_text", "label_text", "path_text", "crate_switches")
    return {"rows": [{k: r[k] for k in keys} for r in answer["folders"]], "watching": answer["watching"],
            "unreadable_text": answer["unreadable_text"], "row": answer["row"]}


def _song_start(kind: str, artists: list[str], title: str, index: int, total: int) -> dict:
    """What `ActionStarted` says of a song, filled by the event itself."""
    track = SourceTrack("t", title, tuple(artists), "", None, 0, None)
    said = events.ActionStarted(index, total, Action(kind, "t", "", track, (0, 0)))
    return {"name": said.name, "steps": said.steps, "text": said.text, "after_text": said.after_text}


def _run_position(index: int, total: int, downloads_left: int) -> dict:
    """Where the run stands as `ActionStarted` says it, filled by the event itself."""
    track = SourceTrack("t", "T", ("A",), "", None, 0, None)
    said = events.ActionStarted(index, total, Action("acquire", "t", "", track, (0, 0)), downloads_left=downloads_left)
    return {"position_text": said.position_text, "share": said.share, "left_text": said.left_text}


def _step_words(step: str) -> dict:
    """What `StepChanged` says of a step, filled by the event itself."""
    said = events.StepChanged("t", step)
    return {"text": said.text, "number": said.number}


def _next_sync(rows: list[dict], off: list[str], weekly_off: list[str], money: dict) -> dict:
    """The Dashboard's five facts of the next sync (`views.next_sync`), of rows the switches judge here as `plan_rows`
    does."""
    judged = [{**r, "section": "", "left_out": not views.in_scope(r, off, weekly_off)} for r in rows]
    outlook = views.next_sync(judged, money)
    return {k: outlook[k] for k in views.NEXT_SYNC_FIELDS}


def _day_limit(money: dict) -> dict | None:
    """Today's limit as one whole (`views.day_limit`) with the words the day card says of it."""
    day = views.day_limit(money)
    return day and {"used": day["used"], "allowance": day["allowance"],
                    "text": words.day_limit_text([a["name"] for a in day["accounts"]], day["allowance"]),
                    "tip_text": words.day_limit_tip(day["accounts"])}


REGISTRY = {
    "zone_index": accounts.zone_index,
    "assessment": accounts.assessment,
    "zone_tone": accounts.ZONE_TONES.__getitem__,
    "zone_range": words.zone_range,
    "verdict_title": words.verdict_title,
    "verdict_sub": words.verdict_sub,
    "compare_days": views.compare_days,
    "compare_run": views.compare_run,
    "extra_options": views.extra_options,
    "today_line": words.today_line,
    "last_download": words.last_download,
    "backlog": views.backlog,
    "service_status": views.service_status,
    "default_service": views.default_service,
    "signals_by_kind": views.signals_by_kind,
    "clears_text": words.clears_text,
    "suggestion": views.suggestion,
    "day_label": words.day_label,
    "day_tooltip": words.day_tooltip,
    "signal_latest": words.signal_latest,
    "downloads_count": words.downloads_count,
    "playlist_info": views.playlist_info,
    "playlist_setup": views.playlist_setup,
    "playlist_lossless": words.playlist_lossless,
    "playlist_track_marks": views.playlist_track_marks,
    "overlap_cards": views.overlap_cards,
    "playlist_found_line": views.found_line,
    "playlist_read_line": views.read_line,
    "playlists_count": words.playlists_count,
    "overlap_unit": words.overlap_unit,
    "overlap_text": words.overlap_text,
    "folders_change": words.folders_change,
    "undo_going": words.undo_going,
    "checklist_text": words.checklist_text,
    "unknown_text": words.unknown_text,
    "change_folders": views.change_folders,
    "move_routes": views.move_routes,
    "tracks_move": words.tracks_move,
    # the draft's lines as the engine reads them (`rows_from`); `own_link`: the line being renamed, none for an add
    "folder_problem": lambda name, lines, own_link: pf.folder_problem(
        name, rows_from(lines), pf.Row("x", own_link).ref if own_link else None),
    "listed": lambda lines, link: pf.listed(rows_from(lines), link) is not None,
    "playlist_remove_confirm": views.playlist_remove_confirm,
    "undo_counts": views.undo_counts,
    "signal_title": words.signal_title,
    "limit_suggestion": words.limit_suggestion,
    "signals_card": views.signals_card,
    "left_today": views.left_today,
    "days_used": views.days_used,
    "usage_day": views.usage_day,
    "zone_rows": views.zone_rows,
    "account_view": views.account_view,
    "qobuz_share": views.qobuz_share,
    "ladder": views.ladder,
    "sign_out_confirm": views.sign_out_confirm,
    "login_offer": views.login_offer,
    "login_menu": views.login_menu,
    "sign_in_phase": views.sign_in_offer,
    "keychain_text": views.keychain_texts,
    # Settings (V6.11, E11b): the rows and where the page opens, the update words, Spotify's panel, the Liked music panel, the
    # programs and the download tools' words
    "settings_rows": views.settings_rows,
    "update_words": views.update_words,
    "spotify_panel": views.spotify_view,
    "liked_music_panel": views.liked_music_panel,
    "tool_rows": views.tool_rows,
    "tool_value": lambda tool: words.tool_value(tool["version"], tool["source"]),
    "tools_change_lines": words.tools_change_lines,
    "reports_text": words.reports_text,
    "tools_fix_text": views.tools_fix_text,
    "tools_waiting": views.tools_waiting,
    "tools_back": views.tools_back,
    # Tidy-up (V6.11, E11c): the tidy list's rows and facts, the count lines, the save's sums, the undo's rows, a skip's tone
    "tidy_rows": lambda preview: {
        "rows": [{"group": views.tidy_group(r["yours"], r["skip"] is not None), "from_text": words.library_place(r["from"]),
                  "to_text": words.library_place(r["to"])} for r in preview["rows"]],
        **views.tidy_facts(preview["rows"], preview["rows"], "items" in preview, views.yours_movable(preview["rows"]))},
    "tidy_count": lambda items: words.tidy_count(views.tidy_pairs(items)),
    "save_count": api_save_count,
    "save_outcome": views.save_outcome,
    "save_headline": words.save_headline,
    "run_when": lambda iso, today: words.run_when(iso, date.fromisoformat(today)),
    "batch_undo": views.batch_undo,
    "undo_texts": views.undo_texts,
    "undo_blocked": views.undo_blocked,
    "undo_rows": lambda preview: [{"from_text": words.library_place(r["from"]), "to_text": words.library_place(r["to"]),
                                   "name_text": words.undo_row_name(r["label"], r["kind"])} for r in preview["rows"]],
    "skip_tone": views.skip_tone,
    # the music folder (V6.11, E11d1): a folder check's path and question (`open` the music status or null), the status's marks
    "music_check": lambda check, music, home: {
        "path_text": words.short_path(check["path"], home), **views.folder_line(check),
        **views.music_confirm(check, music["path"] if music and music["state"] == "ok" else None)},
    "music_status": lambda music, home: views.music_status(music["state"], music["path"], music["suggested"], home),
    # Setup (V6.11, E11d1): the six steps from the status's facts, Spotify's line by its state
    "setup_steps": lambda status: views.setup_steps(views.setup_done(status), views.setup_set_up(status)),
    "setup_spotify": words.setup_spotify_parts,
    "setup_spotify_card": views.setup_spotify_card,
    # the import card (V6.11, E11d2a): the card from the job's facts and the folders' answer; a running phase's line and fill
    "import_status": views.import_status,
    "import_phase": lambda phase, done, total: {"text": words.import_phase(phase, done, total),
                                                "share": words.import_share(phase, done, total)},
    # the watched folders (V6.11, E11d2b): each row's words and marks and the list's, the unreadable files' name and place,
    # the question before a removal
    "folder_rows": lambda answer, home: _folder_rows(views.folder_texts(answer, home)),
    "unreadable_files": lambda answer, home: [{k: u[k] for k in ("name", "where_text")}
                                               for u in views.folder_texts(answer, home)["unreadable"]],
    "removal_confirm": views.removal_confirm,
    # the Library's row fields (V6.1, E1a1): playable and dimmed, the place and playlist words, whether To-do shows the song
    "row_state": views.row_state,
    "row_place": views.row_place,
    "row_playlists": views.row_playlists,
    "in_todo": views.in_todo,
    # the Library's view state and empty words (V6.1, E1a2): the four facts of a view, the empty state's words, the Also hint
    "library_state": views.library_state,
    "library_empty_words": views.library_empty_words,
    "also_text": words.also_text,
    # what a song without a file says (V6.1, E1a3): the next try, the Quality column and the details' note
    "next_try_text": words.next_try_text,
    "wait_mark": views.wait_mark,
    "no_file_text": words.no_file_text,
    # the header's second line, the filter strip, a folder's folders inside and what a request is answered as
    "header_subtitle": views.header_subtitle,
    "library_filters": views.library_filters,
    # the order the rows are in, the strip's To-do words and the cutoff card (V6.1, FX1-E1b)
    "applied_sort": views.applied_sort,
    "to_do_words": views.to_do_words,
    "strip_words": views.strip_words,
    "cutoff": views.cutoff,
    "cutoff_text": lambda e: views.cutoff_text(views.cutoff(e)),
    "folder_crates": views.folder_crates,
    "row_wait": views.row_wait,
    "bought_name": views.bought_name,
    "bought_name_text": views.bought_name_text,
    "crate_labels": lambda files, watched: [c["label"] for c in views.crates(files, [watched], {})[watched]["crates"]],
    "library_target": views.library_target,
    # the words of one song's details (E1a4): the panel's eight from the answer's facts, how a source was found, a short link
    "track_words": views.track_words,
    "source_how_text": words.source_how_text,
    "short_url": words.short_url,
    "fold": names.fold,
    "search_fold": names.search_fold,
    # what a song waits for (E1b1a): its check, a duplicate group or a parked upgrade
    "track_decision": lambda key, entry, check, duplicates, upgrade, today:
        views.track_decision(key, entry, check, duplicates, upgrade, date.fromisoformat(today)),
    "group_all_ids": views.group_all_ids,
    # a To-do row's key, name, second line and badge, and a batch row's tooltip (V6.3/V6.4, E3c1)
    "todo_row": views.todo_row,
    # a row's away mark, and a To-do item's marks (V6.3/V6.4, E3c2)
    "away_mark": views.away_mark,
    "todo_row_state": views.todo_row_state,
    # "Is this the same song?" line for line, and a song's length as shown (V6.3/V6.4, E3c3)
    "question_lines": views.question_lines,
    "song_length": words.song_length,
    # the filter strip, the free downloads' line and the header's second line (V6.3/V6.4, E3c3)
    "todo_filters": views.todo_filters,
    "free_hint": words.free_hint,
    "todo_sub": words.todo_sub,
    "batch_tip_text": words.batch_tip_text,
    "library_actions": actions.library_actions,
    # the buttons of one song's details and why the AIFF one is off (V6.1, E1b2b)
    "track_actions": actions.track_actions,
    "aiff_blocked_text": words.aiff_blocked_text,
    # the sidebar's rows (V6.1/V6.2, E1c1): the tooltips and what a Favourite says of its row
    "playlist_tip": words.playlist_tip,
    "watched_tip": words.watched_tip,
    "crate_tip": words.crate_tip,
    "library_folder_tip": words.library_folder_tip,
    "favourite_row": lambda key, playlists, watched, folders: {
        "key": key, **views.sidebar_rows(playlists, watched, folders)[3][key]},
    # what a collection's row offers (E1c2a): Show in Finder, the folders around a crate, what the crate search adds
    "reveal_path": lambda key, playlists, watched, folders:
        views.sidebar_rows(playlists, watched, folders)[3][key]["reveal_path"],
    "folders_around": lambda key, playlists, watched, folders:
        views.sidebar_rows(playlists, watched, folders)[3][key]["around"],
    "crate_search_words": lambda watched, path:
        views.crates([f"{path}/x.mp3"], [watched], {})[watched]["crates"][0]["search_words"],
    # the Favourites' list operations (V6.1, E1c3): `add`, `add --to`, `remove` and `move` on a stored list
    "favourites_edit": lambda op, stored, keys, to, resolving:
        HubApi._favourites_edited(op, stored, keys, to, set(resolving), lambda k: k, lambda k: None),
    # the page signals and the note over a folder's crate switches (V6.2, E1c3)
    "todo_signal": words.todo_signal,
    "limits_signal": words.limits_signal,
    "crates_too_many_note": words.crates_too_many_note,
    # a problem's words (V6.2, E1a5a): the headline, the message under it, the way on
    "problem_words": words.problem_words,
    "problem_detail": words.problem_detail,
    # a holder's words as a sentence, and the read status's words (E1a5b)
    "sentence": words.sentence,
    "read_words": views.read_words,
    # a check's marks: its tone and the offer after Safari's refusal (`AccountSaved`)
    "check_tone": lambda service, browser, profile, check: {
        "tone": views.check_tone(check), "unreadable": views.check_unreadable(service, browser, profile, check)},
    # a parked better version's ways and buttons (V6.3, E3a1)
    "upgrade_ways": views.upgrade_ways,
    "selection_ways": views.selection_ways,
    "selection_before": views.selection_before,
    "discard_confirm": views.discard_confirm,
    "upgrade_undo_confirm": views.upgrade_undo_confirm,
    "skipped_why": words.skipped_why,
    "missing_none_line": missing.none_line,
    "same_track_short": words.same_track_short,
    # the Edit line and a group's head button (V6.3/V6.4, E3a3)
    "edit_words": views.edit_words,
    "group_action": actions.group_action,
    "file_format": words.file_format,
    "keep_file_text": words.keep_file_text,
    "keep_all": lambda n: {"keep_all_text": words.keep_all_text(n), "keep_all_hint_text": words.keep_all_hint_text(n)},
    # what a version of "Wrong song?" offers and says (V6.3/V6.4, E3c4)
    "candidate_words": views.candidate_words,
    # one check's card: its numbered steps, summary and note (V6.5, E5a1)
    "check_card": views.check_card,
    "kept_text": words.kept_text,
    # what a check's step replaced, a row's word about rekordbox and a day in words (V6.5, E5a2)
    "check_replaced": lambda item, today: views.check_replaced(item, date.fromisoformat(today)),
    "rekordbox_note": words.rekordbox_note,
    "day_text": lambda started, today: words.day_text(started, date.fromisoformat(today)),
    # Done and Undo of one check, a batch or several, and why none can be undone (V6.5/V6.6, E5a3)
    "check_buttons": lambda songs, from_sync=False, aiff_id=None:
        actions.check_buttons(songs, from_sync=from_sync, aiff_id=aiff_id),
    "undo_why_text": words.undo_why_text,
    # a batch's card over its songs, and its day after the list's title (V6.5/V6.6, E5a4a)
    "batch_card": views.batch_card,
    "on_day": lambda started, today: words.on_day(started, date.fromisoformat(today)),
    # what an undo left and what it says of the songs that went back (V6.5/V6.6, E5a4b)
    "not_undone_text": words.not_undone_text,
    "undone_words": words.undone_words,
    "item_text": batches.words,
    # what a running batch says on each BatchProgress (V6.5/V6.6, E5b2)
    "batch_progress": lambda did, done, total: dict(zip(("lead", "count"), words.batch_progress(did, done, total))),
    # how a batch ended, in a page's words (V6.5/V6.6, E5b3a)
    "batch_end": views.batch_end,
    "batch_line": words.batch_line,
    # the two lists of an end (V6.5/V6.6, E5b4)
    "batch_end_lists": views.batch_end_lists,
    # Resume or Try again (V6.5/V6.6, E5b5)
    "batch_next": actions.batch_next,
    # one file's AIFF card (V6.5/V6.6, E5c1)
    "aiff_card": views.aiff_card,
    # a plan with the title of the files left as they are (V6.5/V6.6, E5c2)
    "aiff_plan_words": views.aiff_plan_words,
    # what each row of the Sync plan is, and the plan's sections (V6.7/V6.8, E7a1)
    "plan_why": views.plan_why,
    "in_scope": views.in_scope,
    "plan_section": views.plan_section,
    "plan_sections": views.plan_sections,
    "plan_kinds": views.plan_kinds,
    "plan_scope": views.plan_scope,
    # what the switches leave out, the line under the bar, the closed lists and up to date (V6.7/V6.8, E7b3)
    "left_out_text": words.left_out_text,
    "left_out_where": words.left_out_where,
    "limits_line": words.limits_line,
    "plan_fold": words.plan_fold,
    "up_to_date_line": words.up_to_date_line,
    # the upgrades that wait and the heading of "Never download" (V6.7/V6.8, E7b4)
    "upgrades_ready": words.upgrades_ready,
    "never_title": words.never_title,
    # the song a run has in work (V6.7/V6.8, E7c1a)
    "song_start": _song_start,
    "step_words": _step_words,
    # where the run stands, and the one line a job's progress is said in (V6.7/V6.8, E7c5a)
    "run_position": _run_position,
    "job_line": words.job_line,
    # the line while the playlists are read (V6.7/V6.8, E7c6a)
    "reading_text": words.reading_text,
    "from_text": words.from_text,
    "length_check_text": words.length_check_text,
    "usage_text": words.usage_text,
    # how far the download or the batch is (V6.7/V6.8, E7c3)
    "progress_text": words.progress_text,
    "done_share": words.done_share,
    "seconds_left_text": words.seconds_left_text,
    # a finished song's badge, line and picture (V6.7/V6.8, E7c4a)
    "result_badge": views.result_badge,
    # the counts of a run's results so far, as each result carries them (V6.7/V6.8, E7d5)
    "add_result": views.add_result,
    "run_counts": views.run_counts,
    # a run's rows as the end screen lists and counts them (V6.7/V6.8, E7d3a)
    "end_lists": views.end_lists,
    # the line under a song's name on the end screen (V6.7/V6.8, E7d4a)
    "end_detail": words.end_detail,
    # what the numbers of a run's end can't say (V6.7/V6.8, E7d4b)
    "end_notes": views.end_notes,
    "end_notes_text": words.end_notes_text,
    "run_did_text": words.run_did_text,
    "stopped_after": views.stopped_after,
    "took_text": words.took_text,
    # how a run ended (V6.7/V6.8, E7d2a)
    "run_end": views.run_end,
    "stopped_text": words.stopped_text,
    "waiting_text": words.waiting_text,
    # a window that opens in the middle of a job (V6.7/V6.8, E7c2b)
    "last_events": jobs.last_events,
    # the lines beside the plan, what a login holds up, and the automatic read (V6.7/V6.8, E7a3)
    "waiting_answers_text": words.waiting_answers_text,
    "deferred_checks_text": words.deferred_checks_text,
    "login_block_line": words.login_block_line,
    "auto_read_due": views.auto_read_due,
    # what the ticked songs of a plan mean (V6.7/V6.8, E7a4a)
    "run_time": words.run_time,
    "sync_outlook": views.sync_outlook,
    "collection_switch": views.collection_switch,
    "collection_tips": views.collection_tips,
    "start_blocked_text": words.start_blocked_text,
    # the "how many" choices, what each does and which kept choice it means now (V6.7/V6.8, E7a6a)
    "how_many": views.how_many,
    # the next sync the Dashboard says (V6.7/V6.8, E7e1b)
    "next_sync": _next_sync,
    # the note under Start, by whether rekordbox runs (V6.7/V6.8, E7a6b)
    "start_notes": views.start_notes,
    "note_line": views.note_line,
    # what the running jobs keep from starting (V6.7/V6.8, E7b1a)
    "blocks_of": jobs.blocks_of,
    # the day card's bar (V6.7/V6.8, E7b2)
    "day_bar": views.day_bar,
    # which accounts count today, what they used and the day's sum (V6.7/V6.8, E7e2a)
    "day_limit": _day_limit,
    "percent_text": words.percent_text,
    "health_line": words.health_line,
    "folder_count": words.folder_count,
    "folder_tip": words.folder_tip,
}


def cases() -> list[dict]:
    return [c for path in sorted(PARITY.glob("*.json")) for c in json.loads(path.read_text("utf-8"))["cases"]]


def test_case_ids_are_unique():
    ids = [c["id"] for c in cases()]
    assert len(ids) == len(set(ids))


def test_every_case_names_a_function_and_every_function_has_a_case():
    named = {c["fn"] for c in cases()}
    assert named - set(REGISTRY) == set(), "a case names a function that is not in the registry"
    assert set(REGISTRY) - named == set(), "a registry function has no case"


@pytest.mark.parametrize("case", cases(), ids=lambda c: c["id"])
def test_case(case):
    got = REGISTRY[case["fn"]](*case["args"])
    assert json.loads(json.dumps(got)) == case["expect"]  # tuples are lists, as the file says them

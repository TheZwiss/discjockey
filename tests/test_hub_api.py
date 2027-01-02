import inspect
import json
import os
import re
import shlex
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from hub_helpers import (ID1, LOSSLESS, LOSSY, PLAYLISTS, QOBUZ_LINK, TRACKS, entry, fake_qobuz, fake_spotify, make_api,
                         make_root, refreshed, sync_plan, wait_job, write, window, write_state)

from discjockey import db, playlist_words, words
from discjockey.cli import call, parser
from discjockey.hub import actions, api as api_module, jobs, plan_store, registry, views
from discjockey.hub.api import CliApi, HubApi
from discjockey.library import load_state, save_state
from discjockey.models import DuplicateGroup, FileAudio, Question, SourceTrack
from discjockey.settings import Settings, save_settings
from discjockey.sources import qobuz as qobuz_source, spotify

# The bridge contract (plan, Part B): every method the page may call, and nothing else.
CONTRACT = {
    "dashboard", "sidebar", "sync_preview", "refresh", "stop_refresh", "job_status", "library", "track", "todo",
    "playlists", "limits", "limits_what_if", "save_limits", "mark_warnings_seen", "runs", "run", "spectrum",
    "setup_status",
    "search_candidates", "preview", "add_playlist", "preview_playlist_change",
    "start_sync", "stop", "save_playlists", "hide", "never_download", "add_bought_file", "use_candidate",
    "use_link", "reject_current", "upgrade", "upgrade_all", "undo_upgrade", "batch_resume", "batch_undo",
    "aiff_plan", "convert", "rename", "make_aiff", "rekordbox_checked", "rescan_library",
    "show_in_finder", "reveal", "open_report", "open_external", "app_update",
    "setup_check_tools", "setup_save_client_id", "setup_spotify_login", "setup_qobuz_login",
    "open_licenses", "update_tools", "rollback_tools", "quit",
    "setup_skip_qobuz", "setup_skip_spotify", "setup_account", "setup_forget_account", "downloads_view",
    "find_logins", "account_sign_in", "stop_sign_in", "open_privacy_settings", "qobuz_check_login", "spotify_sign_out",
    "pick_folder", "check_music_folder", "set_music_folder", "retry_music_folder",
    "tidy_preview", "move_batches", "undo_preview", "tidy_up", "undo_moves",
    "watched_folders", "import_status", "check_import_folder", "removal_preview", "add_watched_folder", "remove_watched_folder",
    "start_import", "answer_same_song", "keep_duplicates", "keep_file", "setup_skip_import",
    "edit_favourites", "set_crate_shown", "set_crates_shown", "set_read_liked_music", "add_liked_music",
    "set_auto_upgrade", "rekordbox_status", "job_events", "missing_files_preview", "missing_files", "move_to_trash_preview", "move_to_trash", "upgrade_preview", "undo_upgrade_preview", "sync_scope", "set_sync_scope", "sync_outlook",
}
READ_ONLY = ["dashboard", "sidebar", "sync_preview", "job_status", "library", "todo", "limits",
             "runs", "setup_status", "playlists", "downloads_view", "tidy_preview", "move_batches", "watched_folders"]


@pytest.fixture
def root(tmp_path, monkeypatch):
    fake_spotify(monkeypatch)
    return make_root(tmp_path, upgrade=True)


def public(api):
    return {name for name in dir(api) if not name.startswith("_")}


def test_the_page_sees_exactly_the_contract(root):
    api, _ = make_api(root)
    implemented = public(api) & CONTRACT
    assert public(api) <= CONTRACT  # nothing else is reachable from the page (pywebview exposes every public name)
    for name in implemented:
        assert inspect.ismethod(getattr(api, name))


def test_parameter_names_are_visible_to_pywebview(root):
    api, _ = make_api(root)
    assert inspect.getfullargspec(api.library).args == ["self", "view", "key", "query", "filter", "sort"]


@pytest.mark.parametrize("name", READ_ONLY)
def test_read_methods_answer_json(root, name):
    api, _ = make_api(root)
    answer = getattr(api, name)()
    assert answer["ok"] is True, answer
    json.dumps(answer)


def test_reads_never_write_anything(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    before = load_state(root)
    for name in READ_ONLY:
        getattr(api, name)()
    api.track("t2")
    api.run("2026-10-20_120000")
    api.limits_what_if("qobuz", 90, 10)
    assert load_state(root) == before
    assert not (root.data / "reports").exists() and not root.not_lossless_md.exists()


def test_errors_are_plain_json_never_a_traceback(root):
    api, _ = make_api(root)
    root.db_file.write_bytes(b"not a database, just some bytes" * 100)
    answer = api.dashboard()
    assert window(answer) == {"ok": False, "kind": "config_invalid", "message": answer["message"]}
    assert "library.db" in answer["message"] and "Traceback" not in answer["message"]


def test_a_problem_is_answered_in_the_windows_words_a_typed_word_that_names_nothing_is_not(root):
    api, _ = make_api(root)
    refused = api.library("all", None, "", "everything")
    assert refused["said"] == {"title_text": "That isn't possible.", "detail_text": refused["message"], "action": None}
    bad = api.todo("nonsense")
    assert bad["kind"] == "bad_args" and "said" not in bad


def test_wrong_arguments_from_the_page(root, capsys):
    api, _ = make_api(root)
    answer = api.track()
    assert answer["kind"] == "crashed" and answer["message"].startswith("Something unexpected went wrong.")
    assert "TypeError" not in answer["message"] and "TypeError" in capsys.readouterr().err  # the detail goes to the terminal
    assert api.library("all", None, "", "everything")["kind"] == "refused"
    assert api.library("somewhere")["kind"] == "refused" and api.library("playlist")["kind"] == "refused"  # no key


def test_dashboard_after_reading_spotify(root):
    api, rec = make_api(root)
    assert api.dashboard()["ready"] is None
    refreshed(api, rec)
    d = api.dashboard()
    assert d["ready"]["counts"]["new"] == 2 and d["read_status"]["read_at"] is not None  # when the read was stored
    assert d["needs_you"]["upgrades"] == 1 and d["tiles"]["lossless"]["total"] == 3


def test_sync_preview_lists_the_actions_with_ids(root):
    api, rec = make_api(root)
    assert api.sync_preview()["empty"] == "no_preview"
    refreshed(api, rec)
    p = api.sync_preview()
    assert [g["key"] for g in p["groups"]] == ["acquire:new"]
    rows = p["groups"][0]["actions"]
    assert [a["id"] for a in rows] == ["act:acquire:t4:1", "act:acquire:t5:2"] and not any("key" in a for a in rows)
    assert p["groups"][0]["actions"][0]["cover_url"] == "https://i.scdn.co/image/t4"  # not downloaded yet: Spotify's
    # issue 37: each row names the playlists it is in, by the browser column's keys, and the preview names them
    ins = [a["in"] for a in p["groups"][0]["actions"]]
    assert all(len(i) == 1 and i[0].startswith("playlist:") for i in ins) and ins[0] != ins[1]
    assert [p["collections"][i[0]] for i in ins] == ["Hard_Bounce", "Powertrance"]


def test_sync_preview_search_narrows_the_actions_like_the_librarys_search_and_nothing_else(root):
    api, rec = make_api(root)
    assert api.sync_preview("pegassi")["groups"] == [] and api.sync_preview("pegassi")["empty"] == "no_preview"  # no read yet
    refreshed(api, rec)
    whole = api.sync_preview()
    assert whole["search"] is None and api.sync_preview("") == whole and api.sync_preview("  ") == whole
    found = api.sync_preview(" Pégassi ")  # case, accents and the spaces around are not the words
    assert [(g["key"], [a["title"] for a in g["actions"]]) for g in found["groups"]] == [("acquire:new", ["AEIOU"])]
    assert found["search"] == "Pégassi"
    assert {k: v for k, v in found.items() if k not in ("groups", "search")} == {
        k: v for k, v in whole.items() if k not in ("groups", "search")}  # counts, estimate, presets, plan_id: the whole plan's
    assert found["groups"][0]["actions"][0] == whole["groups"][0]["actions"][0]  # the row is the whole plan's own row
    assert api.sync_preview("non stop")["groups"][0]["actions"][0]["id"] == whole["groups"][0]["actions"][1]["id"]
    assert api.sync_preview("torben")["groups"][0]["actions"][0]["artist"] == "torbentorben"  # the artist counts too
    assert api.sync_preview("no such song")["groups"] == [] and api.sync_preview("no such song")["counts"] == whole["counts"]
    assert len(list((root.support / "plans").iterdir())) == 1  # a search stores no plan of its own


def plan_file(root, plan_id):
    return root.support / "plans" / f"{plan_id.removeprefix('plan:')}.json"


def counted(outlook):
    return outlook["run_tracks"], outlook["today"], outlook["later"], outlook["later_days"], outlook["next_sync"]


def test_an_outlook_of_the_plan_the_window_read_reads_no_file_starts_no_process_and_saves_no_plan(root, monkeypatch):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)

    def never(*args, **kwargs):
        raise AssertionError("an outlook of the kept plan did this")
    for name in ("_state", "_settings", "_today", "_move_log", "_read_view", "_sync_preview_view"):
        monkeypatch.setattr(api, name, never)
    monkeypatch.setattr(api._svc, "rekordbox_running", never)
    monkeypatch.setattr(plan_store, "save", never)
    assert api.sync_outlook(plan_id, ids) == {
        "ok": True, "run_tracks": 2, "time_value_text": "~5", "time_unit_text": "min", "today": 2, "later": 0,
        "later_days": 0, "next_sync": [], "blocked": False, "blocked_text": None,
        "limit_reached": False, "waiting_text": None, "start_text": "Start sync · 2 tracks",
        "day_bar": {"used": None, "today": {"count": 2, "text": "Today 2"}, "later": None, "free": None,
                    "text": "Today 2", "note_text": None},
        "services": [{"service": "qobuz", "name": "Qobuz", "text": "Qobuz today: uses 2 of 80 left",
                      "short_text": "2 of 80", "share": 2 / 80}],
        "sections": [{"name": name, "total": 1, "ticked": 1, "text": "1 of 1 ticked", "all_wait": False,
                      "all_ticked": True, "none_ticked": False}
                     for name in ("Hard_Bounce", "Powertrance")]}
    assert counted(api.sync_outlook(plan_id, ids[:1])) == (1, 1, 1, 1, [])


def test_an_outlook_refuses_a_ticked_id_as_start_sync_does(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    for bad in ([ids[0], "act:acquire:t1:9"], [["acquire", "t1", "Library/A"]], 5, ids[0], {ids[0]: True}):
        outlook, start = api.sync_outlook(plan_id, bad), api.start_sync(plan_id, bad)
        assert (outlook["kind"], outlook["message"]) == (start["kind"], start["message"]) and outlook["kind"] == "refused", bad


def test_an_outlook_of_another_plan_id_plans_again_and_refuses_what_is_still_another(root, monkeypatch):
    api, rec = make_api(root)
    assert api.sync_outlook("plan:000000000000", [])["reason"] == "plan_expired"  # nothing read: there is no plan
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    plans = []
    real = api._sync_preview_view
    monkeypatch.setattr(api, "_sync_preview_view", lambda *a: plans.append(1) or real(*a))
    gone = api.sync_outlook("plan:000000000000", ids)
    assert (gone["ok"], gone["kind"], gone["reason"], gone["message"]) == (
        False, "refused", "plan_expired", "That plan is out of date, so nothing was done.")
    assert plans == [1]
    fresh, _ = make_api(root)  # a process that showed no preview yet: the plan is made once, then kept
    again = []
    real_fresh = fresh._sync_preview_view
    monkeypatch.setattr(fresh, "_sync_preview_view", lambda *a: again.append(1) or real_fresh(*a))
    assert fresh.sync_outlook(plan_id, ids)["run_tracks"] == 2 and fresh.sync_outlook(plan_id, ids)["run_tracks"] == 2
    assert again == [1]
    assert wait_job(api, rec, api.never_download(["t4"], True)).ok  # the plan changed: its old id is another one now
    new_id, new_ids = sync_plan(api)
    assert new_id != plan_id and api.sync_outlook(plan_id, ids)["reason"] == "plan_expired"
    assert api.sync_outlook(new_id, new_ids)["run_tracks"] == 1


def test_every_preview_replaces_the_kept_plan_and_a_switched_off_playlist_counts_nowhere(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    assert api.sync_outlook(plan_id, ids)["run_tracks"] == 2
    assert wait_job(api, rec, api.set_sync_scope([], [f"playlist:{ID1}"])).ok
    assert sync_plan(api)[0] == plan_id  # the same actions, so the same id; what they say has changed
    assert counted(api.sync_outlook(plan_id, ids)) == (1, 1, 0, 0, [])
    assert api.sync_preview("pegassi") and counted(api.sync_outlook(plan_id, ids)) == (1, 1, 0, 0, [])  # a search keeps the whole plan
    preview = api.sync_preview()  # the heads are the preview's sections: the one switched off has none
    assert [h["name"] for h in api.sync_outlook(plan_id, ids)["sections"]] == [s["name"] for s in preview["sections"]] == ["Powertrance"]
    assert wait_job(api, rec, api.never_download(["t4", "t5"], True)).ok
    empty, none = sync_plan(api)  # a plan with no action: it replaces the one kept
    assert none == [] and counted(api.sync_outlook(empty, [])) == (0, 0, 0, 0, [])


def test_a_preview_asked_earlier_that_ends_later_does_not_replace_the_kept_plan(root, monkeypatch):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    store = api._store_sync_plan

    def switched_meanwhile(*args):
        monkeypatch.setattr(api, "_store_sync_plan", store)
        assert wait_job(api, rec, api.set_sync_scope([], [f"playlist:{ID1}"])).ok
        api.sync_preview()  # asked after the one in progress, and done before it
        return store(*args)
    monkeypatch.setattr(api, "_store_sync_plan", switched_meanwhile)
    api.sync_preview()
    assert api.sync_outlook(plan_id, ids)["run_tracks"] == 1


def test_a_terminal_process_keeps_no_plan_and_answers_an_outlook_all_the_same(root):
    window_api, rec = make_api(root)
    refreshed(window_api, rec)
    plan_id, ids = sync_plan(window_api)
    api, _ = make_api(root, api_class=CliApi)
    assert api.sync_preview()["plan_id"] == plan_id and api._shown_plan is None
    assert api.sync_outlook(plan_id, ids)["run_tracks"] == 2 and api._shown_plan is None
    asked = call.run_method("sync_outlook", {"plan_id": plan_id, "selected": ids[:1]}, call.Flags(json=True), api=api)
    assert (asked["outcome"], asked["data"]["run_tracks"]) == ("ok", 1)  # the plan id is what it is asked about
    other = call.run_method("sync_outlook", {"plan_id": "plan:000000000000", "selected": []}, call.Flags(), api=api)
    assert (other["outcome"], other["reason"]) == ("refused", "plan_expired")


def test_sync_preview_gives_every_action_an_id_and_stores_its_plan(root):
    api, rec = make_api(root)
    before = api.sync_preview()
    assert (before["plan_id"], before["presets"], before["default_how_many"]) == (None, [], None)
    assert not (root.support / "plans").exists()  # no plan: nothing to store
    refreshed(api, rec)
    p = api.sync_preview()
    actions = p["groups"][0]["actions"]
    assert [a["id"] for a in actions] == ["act:acquire:t4:1", "act:acquire:t5:2"]  # n: the folder's place in playlists.txt
    assert re.fullmatch(r"plan:[0-9a-f]{12}", p["plan_id"])
    body = json.loads(plan_file(root, p["plan_id"]).read_text())
    assert body["items"] == {"act:acquire:t4:1": {"kind": "acquire", "track_id": "t4", "to_dir": "Library/Hard_Bounce"},
                             "act:acquire:t5:2": {"kind": "acquire", "track_id": "t5", "to_dir": "Library/Powertrance"}}
    assert body["kind"] == "sync" and body["root"] == str(root.root) and body["extra"]["read_id"] == "read:1"
    assert isinstance(body["extra"]["generation"], int) and body["extra"]["command"] == "sync run"  # what an expired one says to repeat
    assert [(x["key"], x["downloads"], x["selected"]) for x in p["presets"]] == [
        ("all", 2, ["act:acquire:t4:1", "act:acquire:t5:2"])] and p["default_how_many"] == "all"


def test_a_sync_preview_that_changed_nothing_saves_nothing_new_until_an_hour_passed(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    first = api.sync_preview()["plan_id"]
    file = plan_file(root, first)
    os.utime(file, ns=(1_000_000_000, 1_000_000_000))  # a mark to see a second save by
    assert api.sync_preview()["plan_id"] == first
    assert file.stat().st_mtime_ns == 1_000_000_000  # same plan, saved a moment ago: left alone
    api._saved_plan = (first, api._saved_plan[1], datetime.now() - timedelta(hours=2))
    api.sync_preview()
    assert file.stat().st_mtime_ns != 1_000_000_000  # over an hour: saved again, the 24 hours start over
    assert wait_job(api, rec, api.never_download(["t4"], True)).ok  # another plan: another id and file
    second = api.sync_preview()["plan_id"]
    assert second != first and plan_file(root, second).is_file()
    assert {f.name for f in (root.support / "plans").iterdir()} == {f"{first[5:]}.json", f"{second[5:]}.json"}


def test_a_target_that_changed_under_the_same_plan_id_is_saved_at_once(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    first = api.sync_preview()["plan_id"]
    root.playlists_file.write_text(root.playlists_file.read_text().replace("Powertrance =", "Powertrance2 ="))
    refreshed(api, rec)
    p = api.sync_preview()
    assert p["plan_id"] == first  # the id hashes the action ids only
    assert [a["to_dir"] for a in p["groups"][0]["actions"]] == ["Library/Hard_Bounce", "Library/Powertrance2"]
    items = json.loads(plan_file(root, first).read_text())["items"]
    assert items["act:acquire:t5:2"]["to_dir"] == "Library/Powertrance2"  # the stored plan follows what was shown


def test_never_download_and_back(root):
    api, rec = make_api(root)
    assert api.never_download(["t4"], True)["kind"] == "changed"  # not read yet: nothing to mark
    refreshed(api, rec)
    out = wait_job(api, rec, api.never_download(["t4"], True))
    assert out.ok
    saved = load_state(root)["never"]["t4"]
    assert out.result["title_text"] == f"Won't download {words.song_name(saved)}"
    assert (saved["folder"], saved["at"]) == ("Hard_Bounce", "2026-10-20")
    p = api.sync_preview()
    assert [r["track_id"] for r in p["never"]] == ["t4"]
    assert [a["track_id"] for a in p["groups"][0]["actions"]] == ["t5"]
    back = wait_job(api, rec, api.never_download(["t4"], False))
    assert back.ok and back.result["title_text"] == f"Back in the plan: {words.song_name(saved)}"  # by the names taken
    assert load_state(root)["never"] == {}
    assert api.sync_preview()["never"] == []
    # the log tells the two switches from issue 43's Download again of a missing file ("download again")
    lines = [json.loads(line) for line in root.operations_log.read_text().splitlines()]
    assert [(line["track_id"], line["operation"], line["result"]) for line in lines] == [
        ("t4", "never download", "done"), ("t4", "download allowed", "done")]


def test_a_changed_playlists_txt_is_read_again_by_itself(root):
    api, rec = make_api(root)
    api._watch_playlists_file(interval=0.02)
    time.sleep(0.1)
    assert not [e for e in rec.events if isinstance(e, jobs.JobStarted)]  # nothing changed yet
    root.playlists_file.write_text(root.playlists_file.read_text() + "\n# a comment\n")
    end = time.monotonic() + 5
    while not [e for e in rec.events if isinstance(e, jobs.JobFinished) and e.kind == "refresh"]:
        assert time.monotonic() < end, "no refresh started"
        time.sleep(0.02)
    api._jobs.close()


def started_reads(rec):
    return [e for e in rec.events if isinstance(e, jobs.JobStarted) and e.kind == "refresh"]


def test_spotify_is_read_by_itself_once_per_session(root):
    api, rec = make_api(root)
    assert api.job_status()["read_status"]["auto_read"] is False
    assert api.sync_preview()["auto_read_due"] is True
    assert wait_job(api, rec, api.refresh(auto=True)).ok  # the first automatic read
    preview = api.sync_preview()
    assert preview["read_status"]["auto_read"] is True and preview["auto_read_due"] is False
    again = api.refresh(auto=True)  # the Sync page opened again, or after a window reload
    assert again["ok"] is False and again["kind"] == "refused"
    assert len(started_reads(rec)) == 1
    assert refreshed(api, rec).ok  # "↻ Read Spotify" still reads
    assert len(started_reads(rec)) == 2 and api.dashboard()["read_status"]["auto_read"] is True


def test_a_qobuz_playlist_without_a_qobuz_login_blocks_the_read_under_qobuz(root, monkeypatch):
    fake_qobuz(monkeypatch, connected=False)
    root.playlists_file.write_text(PLAYLISTS + f"Example_Playlist = {QOBUZ_LINK}\n")
    api, rec = make_api(root)
    done = wait_job(api, rec, api.refresh())
    assert (done.ok, done.problem) == (False, "not_set_up")
    result = registry.Registry(root.support).get(done.job_id).result()  # what another process watching the job reads
    assert jobs.finished_of(done.job_id, done.kind, registry.Registry(root.support).get(done.job_id)).service == "qobuz"
    assert result["data"]["service"] == "qobuz"
    expected = [{"service": "spotify", "name": "Spotify", "connected": True},
                {"service": "qobuz", "name": "Qobuz", "connected": False}]
    for status in (api.job_status()["read_status"], api.sync_preview()["read_status"], api.dashboard()["read_status"]):
        assert (status["problem"], status["problem_service"]) == ("not_set_up", "qobuz")
        assert status["services"] == expected
        assert status["login_block_text"].startswith("Example_Playlist isn't read until Qobuz is connected.")


def test_only_the_services_the_switched_on_lines_use_are_listed(root, monkeypatch):
    fake_qobuz(monkeypatch, connected=False)
    root.playlists_file.write_text(PLAYLISTS + f"#off# Example_Playlist = {QOBUZ_LINK}\n")
    api, rec = make_api(root)
    assert [s["service"] for s in api.job_status()["read_status"]["services"]] == ["spotify"]
    root.playlists_file.write_text("# nothing yet\n")
    assert api.job_status()["read_status"]["services"] == []


def test_a_playlists_file_that_cannot_be_read_never_fails_the_poll(root):
    root.playlists_file.write_bytes(b"\xff\xfe")
    api, rec = make_api(root)
    status = api.job_status()
    assert status["ok"] and status["read_status"]["services"] == []


def test_a_playlists_file_saved_in_another_encoding_is_refused_in_words(root, monkeypatch):
    fake_spotify(monkeypatch, TRACKS)
    api, rec = make_api(root)
    assert wait_job(api, rec, api.refresh()).ok
    root.playlists_file.write_bytes(b"\xff\xfe")
    status = api.job_status()
    assert status["ok"] and status["read_status"]["lines_changed"] is False  # the poll holds
    assert api.dashboard()["ok"]  # it reads none of the lines
    for answer in (api.sidebar(), api.library(), api.playlists()):
        assert (answer["ok"], answer["kind"], answer["message"]) == (
            False, "config_invalid", playlist_words.PLAYLISTS_NOT_TEXT)
    done = wait_job(api, rec, api.refresh())
    assert (done.ok, done.problem, done.message) == (False, "config_invalid", playlist_words.PLAYLISTS_NOT_TEXT)


def test_reading_stays_off_for_a_missing_playlists_file_until_it_is_there(root):
    root.playlists_file.unlink()
    api, rec = make_api(root)
    assert wait_job(api, rec, api.refresh()).problem == "not_set_up"
    status = api.job_status()["read_status"]
    assert status["blocked_text"] == "Finish setup first." and status["login_block"] is None
    assert status["said"]["title_text"] == "Discjockey isn't set up yet."
    root.playlists_file.write_text("".join(f"#off# {line}\n" for line in PLAYLISTS.splitlines()))  # none switched on
    status = api.job_status()["read_status"]
    assert (status["blocked"], status["blocked_text"]) == (True, "Finish setup first.")
    root.playlists_file.write_text(PLAYLISTS)  # the stored problem is still there; the file says the read may run
    status = api.job_status()["read_status"]
    assert status["problem"] == "not_set_up" and (status["blocked"], status["blocked_text"]) == (False, None)


def test_a_login_file_that_makes_no_sense_never_fails_the_poll(root, monkeypatch):
    fake_qobuz(monkeypatch)

    def broken(paths):
        raise AttributeError("'str' object has no attribute 'get'")  # a [qobuz] entry that isn't a table

    monkeypatch.setattr(qobuz_source, "login_state", broken)
    root.playlists_file.write_text(PLAYLISTS + f"Example_Playlist = {QOBUZ_LINK}\n")
    api, rec = make_api(root)
    status = api.job_status()
    assert status["ok"]
    assert [(s["service"], s["connected"]) for s in status["read_status"]["services"]] == [
        ("spotify", True), ("qobuz", False)]


def test_a_failed_first_automatic_read_is_not_repeated_by_itself(root, monkeypatch):
    api, rec = make_api(root)

    def offline(s, line):
        raise spotify.SpotifyError("Cannot reach Spotify (no connection).", "offline")

    monkeypatch.setattr(spotify, "fetch_playlist", offline)
    assert wait_job(api, rec, api.refresh(auto=True)).problem == "offline"
    assert api.refresh(auto=True)["ok"] is False and len(started_reads(rec)) == 1


def test_a_stopped_first_automatic_read_is_not_repeated_by_itself(root, monkeypatch):
    api, rec = make_api(root)
    release = threading.Event()
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: release.wait(10) and None)
    answer = api.refresh(auto=True)
    deadline = time.monotonic() + 3
    while len(started_reads(rec)) != 1 and time.monotonic() < deadline:  # the thread sends JobStarted a moment after
        time.sleep(0.01)
    assert len(started_reads(rec)) == 1
    assert api.stop_refresh()["stopped"] is True
    assert wait_job(api, rec, answer, timeout=2).problem == "stopped"
    assert api.refresh(auto=True)["ok"] is False and len(started_reads(rec)) == 1
    release.set()


def test_an_automatic_read_that_could_not_start_does_not_count(root):
    api, rec = make_api(root)
    release = threading.Event()
    api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    assert api.refresh(auto=True)["kind"] == "busy"
    assert api.job_status()["read_status"]["auto_read"] is False
    release.set()
    api._jobs.wait(5)
    assert wait_job(api, rec, api.refresh(auto=True)).ok


def test_library_track_and_todo(root):
    api, rec = make_api(root)
    lib = api.library("folder", "Library/Hard_Bounce", "", "all", "title")
    assert [r["track_id"] for r in lib["rows"]] == ["t2", "t1"]
    t = api.track("t2")["track"]
    assert t["upgrade"]["cue_text"] == "matches exactly, cues stay" and t["quality"] == "weak"
    todo = api.todo()
    assert [g["key"] for g in todo["groups"]] == ["upgrade_ready", "not_found"]
    assert api.track("nope")["kind"] == "changed"


def test_track_says_what_the_song_waits_for_as_to_do_lists_it(root):
    """`track().decision`: the song's check as `todo` lists it with its card, a song of a batch its own check (never the
    batch's), else the parked upgrade."""
    state = load_state(root)
    state["tracks"]["t1"]["rekordbox_check"] = {"reason": "swapped", "since": "2026-10-19", "batch": 7}
    state["tracks"]["t2"]["rekordbox_check"] = {"reason": "swapped", "since": "2026-10-19", "batch": 7}
    state["tracks"]["t3"]["rekordbox_check"] = {"reason": "converted", "since": "2026-10-20"}
    write_state(root, state)
    api, _ = make_api(root)
    listed = {i["track_id"]: i for i in next(g for g in api.todo("all", True)["groups"]
                                             if g["key"] == "rekordbox_check")["items"]}
    today = api._today()
    singles = {**listed, **{t["track_id"]: t for t in listed["batch:7"]["batch"]["tracks"]}}
    for key in ("t1", "t2", "t3"):
        one = singles[key]
        song = views.undo_facts(key, one["can_undo"], one["check"])
        assert api.track(key)["track"]["decision"] == {"kind": "check", "item_id": key, "item": one,
                                                       "card": views.check_card(one["check"]),
                                                       "replaced": views.check_replaced(one, today),
                                                       "buttons": actions.check_buttons([song])}
    assert api.track("t1")["track"]["decision"]["replaced"]["files"][0]["name_text"].startswith("Your file, now ")
    state = load_state(root)
    for e in state["tracks"].values():
        e.pop("rekordbox_check", None)
    write_state(root, state)
    assert api.track("t2")["track"]["decision"] == {"kind": "upgrade", "item_id": "t2"}
    assert api.track("t1")["track"]["decision"] is None


def with_question(api, monkeypatch, *, questions=(), duplicates=()):
    """The last read's plan as `api` sees it, asking `questions` and listing `duplicates`."""
    plan = SimpleNamespace(questions=list(questions), duplicates=list(duplicates), actions=[], ambiguous=[])
    prep = SimpleNamespace(plan=plan, fetched=[], state={"tracks": {}})
    monkeypatch.setattr(api, "_plan", lambda: prep)


def store_facts(root, key, audio):
    """The audio facts of the song's file, as the facts fill stores them."""
    with db.connect(root.db_file) as conn:
        [file_id] = db.files_of_song(conn, key, None)
        db.set_file_facts(conn, file_id, audio)
        conn.commit()


def listed_in(api, key):
    """The To-do groups that list the song."""
    return [g["key"] for g in api.todo("all", True)["groups"] if any(i["track_id"] == key for i in g["items"])]


def test_track_offers_no_hide_for_the_file_a_question_asks_about(root, monkeypatch):
    """An own file the CDJs play badly, asked about by "Is this the same song?": To-do's CDJ group waits, and so does
    the Hide button of its details."""
    state = load_state(root)
    state["tracks"]["local:1"] = entry(artist="Example Artist", title="Own", folder=None, status="lossless",
                                       path=LOSSLESS.replace("Vatoz", "Own"), source="manual", placed_by="import",
                                       in_playlists=False)
    write(root, state["tracks"]["local:1"]["path"], b"own audio")
    write_state(root, state)
    store_facts(root, "local:1", FileAudio("flac", 192000, 24, None))
    api, _ = make_api(root)
    assert listed_in(api, "local:1") == ["cdj"]
    track = SourceTrack("t3", "Gone Track", ("Some Artist",), "Al", None, 180000, None)
    with_question(api, monkeypatch, questions=[Question("t3", track, "Hard_Bounce", "local:1", 9, "artist", None)])
    assert listed_in(api, "local:1") == []
    assert "hide" not in [a["id"] for a in api.track("local:1")["track"]["actions"]]


def test_track_puts_a_song_in_the_group_to_do_lists_it_in_while_a_check_and_a_duplicate_hold_it(root, monkeypatch):
    """A bought file the CDJs refuse with an open check, a duplicate group and a blocked move: To-do lists it under the
    check and Other (the duplicate holds back the CDJ group), so its details offer Show in Finder, and no Hide while the
    check is open."""
    state = load_state(root)
    state["tracks"]["t1"].update(source="manual", rekordbox_check={"reason": "swapped", "since": "2026-10-19"})
    write_state(root, state)
    store_facts(root, "t1", FileAudio("flac", 192000, 24, None))
    root.reports.mkdir(exist_ok=True, parents=True)
    report = {"results": [{"section": "conflicts", "track_id": "t1"}]}
    (root.reports / "2026-11-01_100000.json").write_text(json.dumps(report), encoding="utf-8")
    api, _ = make_api(root)
    with api._move_log() as conn:
        ids = sorted(i for key, path in (("t1", LOSSLESS), ("t2", LOSSY)) for i in db.files_of_song(conn, key, path))
    with_question(api, monkeypatch, duplicates=[DuplicateGroup(f"dup:{ids[0]}-{ids[1]}", "same_song", tuple(ids))])
    assert listed_in(api, "t1") == ["rekordbox_check", "other"]  # its duplicate is the group's own item
    assert listed_in(api, f"dup:{ids[0]}-{ids[1]}") == ["duplicate"]
    assert [a["id"] for a in api.track("t1")["track"]["actions"]] == ["search_candidates", "reject_current",
                                                                  "show_in_finder"]


def test_every_song_offers_buttons_whose_commands_the_parser_takes(root):
    """`track().actions` over the library's own songs: a parked upgrade's decision stands before "Open in To-do", and a
    song something blocks is To-do's Other, with Show in Finder."""
    api, _ = make_api(root)
    keys = list(load_state(root)["tracks"])
    for key in keys:
        offered = api.track(key)["track"]["actions"]
        assert len({a["id"] for a in offered}) == len(offered) and sum(a["primary"] for a in offered) <= 1
        for a in offered:
            line = parser.parse(shlex.split(a["command"]))
            assert a["id"] in {e.method for e in line.entries} and a["blocked"] == (a["blocked_text"] is not None)
    assert [a["id"] for a in api.track("t2")["track"]["actions"]] == ["search_candidates", "reject_current", "hide"]
    root.reports.mkdir(exist_ok=True, parents=True)
    report = {"results": [{"section": "conflicts", "track_id": "t1"}]}
    (root.reports / "2026-11-01_100000.json").write_text(json.dumps(report), encoding="utf-8")
    (root.reports / "2026-11-02_100000.json").write_text("{damaged", encoding="utf-8")  # read past
    api, _ = make_api(root)
    assert [a["id"] for a in api.track("t1")["track"]["actions"]] == ["search_candidates", "reject_current", "show_in_finder",
                                                                  "hide"]
    assert next(g for g in api.todo("other", False)["groups"] if g["key"] == "other")["items"][0]["track_id"] == "t1"


def test_a_todo_filter_that_is_no_group_is_the_command_lines_bad_args_and_cdj_is_a_group(root):
    api, _ = make_api(root)
    nope = api.todo("nope")
    assert (nope["ok"], nope["kind"], nope["outcome"], nope["reason"]) == (False, "bad_args", "bad_args", "usage")
    assert "cdj" in nope["message"]                       # the words name every group the page can ask for
    assert api.todo("cdj")["ok"] is True


def test_library_rows_carry_the_same_track_link_as_the_details(root):
    """The row menu's "Open in …" reads the row (there when the menu opens): the same link the details' head has,
    here from the keys (no read yet); asking for the rows makes no call to a service (fake_spotify only serves reads)."""
    api, _ = make_api(root)
    rows = api.library("folder", "Library/Hard_Bounce", "", "all", "title")["rows"]
    assert rows and all(r["track_link"] == api.track(r["track_id"])["track"]["track_link"] for r in rows)
    assert all(r["track_link"] and r["track_link"]["label"].startswith("Open in ") for r in rows)


def test_sidebar_counts(root):
    api, _ = make_api(root)
    sb = api.sidebar()
    assert sb["todo"] == 2 and sb["all_tracks"] == 2
    assert [(p["name"], p["enabled"]) for p in sb["playlists"]] == [("Hard_Bounce", True), ("Powertrance", True)]
    assert sb["library_folders"] == []


def test_sidebar_lists_every_playlists_line_with_its_service_and_switch(root):
    api, _ = make_api(root)
    root.playlists_file.write_text(PLAYLISTS + f"#off# Example_Playlist = {QOBUZ_LINK}\n")
    rows = api.sidebar()["playlists"]
    assert [(p["name"], p["service"], p["enabled"]) for p in rows] == [
        ("Hard_Bounce", "spotify", True), ("Powertrance", "spotify", True), ("Example_Playlist", "qobuz", False)]
    assert rows[2]["ref"].startswith("qobuz:") and rows[2]["songs"] is None  # never read


def test_a_finished_read_gives_the_sidebar_each_playlists_songs(root):
    api, rec = make_api(root)
    assert [p["songs"] for p in api.sidebar()["playlists"]] == [None, None]
    finished = refreshed(api, rec)  # B2.4: the page re-reads the sidebar on this JobFinished
    assert (finished.kind, finished.ok) == ("refresh", True)
    sb = api.sidebar()
    assert [(p["name"], p["songs"]) for p in sb["playlists"]] == [("Hard_Bounce", 4), ("Powertrance", 2)]
    assert (sb["favourites"], sb["watched"]) == ([], [])
    assert sb["library_folders"] == []


def test_library_subtitle_comes_from_the_playlists_lines(root):
    api, _ = make_api(root)
    assert api.library("folder", "Library/Hard_Bounce")["subtitle"] == ["2 tracks", "Library › Hard_Bounce"]  # in use
    assert api.library("playlist", "Hard_Bounce")["subtitle"] == ["Spotify playlist", "not read yet"]
    assert api.library()["subtitle"] == ["2 tracks", "every folder"]
    summary = api.library()["summary"]
    assert summary["not_lossless"] == 1 and summary["by_quality"]["lossless"] == 1


def test_a_playlist_view_comes_from_its_read_record_and_the_track_says_where_it_sits(root):
    api, rec = make_api(root)
    never = api.library("playlist", "hard_bounce")
    assert (never["rows"], never["read_at"], never["title"]) == ([], None, "Hard_Bounce")
    assert [r["track_id"] for r in never["also"]] == ["t2", "t1"]  # the folder's files by artist and title, before any read
    refreshed(api, rec)
    out = api.library("playlist", "Hard_Bounce")
    assert out["read_at"] and out["service"] == "spotify" and out["enabled"] is True and out["also"] == []
    assert [(r["track_id"], r["position"], r["file_state"], r["wait"]) for r in out["rows"]] == [
        ("t1", 1, "here", None), ("t2", 2, "here", None), ("t3", 3, "no_file", "not_found"),  # t3 is in the library
        ("t4", 4, "no_file", "waiting")]  # t4 isn't yet
    assert api.library("playlist", "Nowhere")["empty"] == "gone"
    assert api.library("folder", "Library/Nowhere")["empty"] == "gone"
    assert api.track("t2")["track"]["place"] == "Hard_Bounce"
    assert api.library()["rows"][0]["place"] == "Hard_Bounce"


def test_runs_and_one_run(root):
    api, _ = make_api(root)
    (root.reports).mkdir()
    (root.reports / "2026-10-19_214700.json").write_text(json.dumps(
        {"started": "2026-10-19T21:47:00", "finished": "2026-10-19T22:11:00", "exit_code": 0, "results": []}))
    (root.reports / "operations.jsonl").write_text("{}\n")
    assert [r["run_id"] for r in api.runs()["runs"]] == ["2026-10-19_214700"]
    assert api.run("2026-10-19_214700")["run"]["duration_s"] == 1440
    assert api.run("../../etc/passwd")["kind"] == "refused"


def test_the_new_files_folder_of_a_run_is_offered_only_while_it_is_there(root):
    api, _ = make_api(root)
    root.reports.mkdir(parents=True, exist_ok=True)
    rows = [{"section": "new_lossless", "folder": folder, "artist": "X", "title": folder, "track_id": folder,
             "note": "", "status": "lossless", "source": None, "cutoff_hz": None, "path": None, "error_kind": None}
            for folder in ("Hard_Bounce", "Renamed_Since")]
    (root.library / "Hard_Bounce").mkdir(parents=True, exist_ok=True)
    (root.reports / "2026-10-19_214700.json").write_text(
        json.dumps({"started": "2026-10-19T21:47:00", "exit_code": 0, "results": rows}), encoding="utf-8")
    parts = api.run("2026-10-19_214700")["run"]["lists"][0]["parts"]
    assert {p["title_text"]: p["path"] for p in parts} == {"Hard_Bounce": "Library/Hard_Bounce", "Renamed_Since": None}


@pytest.mark.parametrize("newer, offered", [
    ([], True), ([None], False), (["sync"], False), (["auto_upgrade_only"], True),
    (["auto_upgrade_only", "sync"], False), (["damaged"], False)])
def test_a_stopped_run_offers_its_rest_until_a_sync_has_run_since(root, newer, offered):
    root.reports.mkdir(parents=True, exist_ok=True)
    waiting = {"section": "queued", "folder": "A", "artist": "X", "title": "1", "track_id": "t1",
               "note": "stopped before this track was done", "status": None, "source": None, "cutoff_hz": None,
               "path": None, "error_kind": None}
    stopped = {"started": "2026-10-18T10:00:00", "exit_code": 130, "results": [waiting]}
    (root.reports / "2026-10-18_100000.json").write_text(json.dumps(stopped), encoding="utf-8")
    for n, kind in enumerate(newer):  # None: a sync's report, which has no `kind`
        report = {"started": "2026-10-19T10:00:00", "exit_code": 0, "results": [], **({"kind": kind} if kind else {})}
        (root.reports / f"2026-10-19_10000{n}.json").write_text(
            "{damaged" if kind == "damaged" else json.dumps(report), encoding="utf-8")
    api, _ = make_api(root)
    assert api.run("2026-10-18_100000")["run"]["sync_rest"] is offered


def test_one_run_reads_its_own_report_file_and_last_the_newest_that_reads(root, monkeypatch):
    root.reports.mkdir(parents=True, exist_ok=True)
    report = json.dumps({"started": "2026-10-18T10:00:00", "exit_code": 0, "results": []})
    for stamp, text in (("2026-10-17_100000", "{damaged"), ("2026-10-18_100000", report),
                        ("2026-10-19_100000", report), ("2026-10-20_100000", "{damaged")):
        (root.reports / f"{stamp}.json").write_text(text, encoding="utf-8")
    api, _ = make_api(root)
    opened = []
    read = api._read_report
    monkeypatch.setattr(api, "_read_report", lambda f: opened.append(f.stem) or read(f))
    for asked in ("2026-10-18_100000", "report:2026-10-18_100000"):
        assert api.run(asked)["run"]["run_id"] == "2026-10-18_100000"
    assert opened == ["2026-10-18_100000"] * 2  # the damaged others are not looked at
    opened.clear()
    assert api.run("last")["run"]["run_id"] == "2026-10-19_100000"
    assert opened == ["2026-10-20_100000", "2026-10-19_100000"]
    # only the newest report tells the upgrades ready; a later one that does not read is still the later one
    keys = lambda asked: [note["key"] for note in api.run(asked)["run"]["notes"]]
    assert "upgrades" not in keys("2026-10-19_100000")
    (root.reports / "2026-10-20_100000.json").unlink()
    assert "upgrades" in keys("2026-10-19_100000")
    gone = "That run report is not there any more."
    (root.reports / "2026-10-20_100000.json").write_text("{damaged", encoding="utf-8")
    for asked in ("2026-10-01_100000", "2026-10-20_100000", None):  # no such report; one that does not read
        answer = api.run(asked)
        assert (answer["kind"], answer["message"]) == ("refused", gone)
    for f in root.reports.glob("*.json"):
        f.write_text("{damaged", encoding="utf-8")
    assert api.run("last")["message"] == "There is no run report yet."


def test_the_dashboard_opens_only_the_reports_it_lists_and_passes_over_a_damaged_one(root, monkeypatch):
    root.reports.mkdir(parents=True, exist_ok=True)
    report = json.dumps({"started": "2026-10-18T10:00:00", "exit_code": 0, "results": []})
    stamps = [f"2026-09-01_1000{n:02}" for n in range(40)]
    for stamp in stamps:
        (root.reports / f"{stamp}.json").write_text(report, encoding="utf-8")
    (root.reports / f"{stamps[-1]}.json").write_text("{damaged", encoding="utf-8")
    (root.reports / f"{stamps[-3]}.json").write_text("[]", encoding="utf-8")  # JSON, but no report
    api, _ = make_api(root, api_class=CliApi)  # `_resolve_report` is the command line's
    opened = []
    read = api._read_report
    monkeypatch.setattr(api, "_read_report", lambda f: opened.append(f.stem) or read(f))
    d = api.dashboard()
    listed = [r["run_id"] for r in d["last_runs"]]
    assert len(listed) == views.LAST_RUNS == 30 and d["has_more_runs"]
    assert listed[:2] == [stamps[-2], stamps[-4]] and len(opened) == 33  # 31 that read and the two that don't
    assert len(api.runs()["runs"]) == 38  # "All runs" has every one that reads
    # naming one run opens that one file, `last` the newest up to the first that reads
    opened.clear()
    assert api._resolve_report(f"report:{stamps[5]}") == stamps[5] and opened == [stamps[5]]
    opened.clear()
    assert api._resolve_report("last") == stamps[-2] and opened == [stamps[-1], stamps[-2]]
    for stamp in stamps[:10]:
        (root.reports / f"{stamp}.json").unlink()
    assert len(api.dashboard()["last_runs"]) == 28 and not api.dashboard()["has_more_runs"]


def test_spectrum_needs_a_file(root):
    import numpy as np
    api, _ = make_api(root, decode=lambda p: (np.zeros(44100, dtype=np.float32), 44100))
    s = api.spectrum("t2")["spectrum"]
    assert s["cols"] == 400 and s["cutoff_hz"] == 16000 and s["which"] == "current"
    assert api.spectrum("t2", "upgrade")["spectrum"]["cutoff_hz"] is None
    assert api.spectrum("t3")["kind"] == "refused"  # not found: no file
    assert api.spectrum("t2", "elsewhere")["kind"] == "refused"


def test_show_in_finder_reveal_and_links(root):
    api, _ = make_api(root)
    api.show_in_finder("t1")
    assert api._svc.calls["reveal"] == [root.root / LOSSLESS]
    assert api.reveal("Library/Hard_Bounce")["ok"]
    assert api.reveal("../outside")["kind"] == "refused" and api.reveal("/etc")["kind"] == "refused"
    assert api.open_external("https://www.beatport.com/search?q=x")["ok"]
    assert api.open_external("file:///etc/passwd")["kind"] == "refused"
    assert api._svc.calls["open_url"] == ["https://www.beatport.com/search?q=x"]
    write(root, ".discjockey/reports/2026-10-19_214700.md", b"# report")
    assert api.open_report("2026-10-19_214700")["ok"] and api.open_report("x")["kind"] == "refused"


def test_the_openers_answer_what_they_opened_and_print_only_opens_nothing(root):
    api, _ = make_api(root)
    calls = api._svc.calls
    write(root, ".discjockey/reports/2026-10-19_214700.md", b"# report")
    url = "https://www.beatport.com/search?q=x"
    cases = [  # the call, the opener it uses, what it names
        (lambda **k: api.show_in_finder("t1", **k), "reveal", str(root.root / LOSSLESS)),
        (lambda **k: api.reveal("Library/Hard_Bounce", **k), "reveal", str(root.root / "Library/Hard_Bounce")),
        (lambda **k: api.open_report("2026-10-19_214700", **k), "open_path", str(root.root / ".discjockey/reports/2026-10-19_214700.md")),
        (lambda **k: api.open_external(url, **k), "open_url", url),
        (lambda **k: api.open_privacy_settings(**k), "open_url", api_module._PRIVACY_SETTINGS),
    ]
    for call, opener, target in cases:
        assert call(print_only=True) == {"ok": True, "target": target, "opened": False,
                                          "text": words.NOT_OPENED.format(target=target)}
        assert not any(calls.values()), target
        assert call() == {"ok": True, "target": target, "opened": True,
                          "text": words.OPENED.format(target=target)}
        assert len(calls[opener]) == 1, target
        calls[opener].clear()
    # every check still runs with print_only: nothing is told about a place the page may not open
    assert api.reveal("../outside", print_only=True)["kind"] == "refused"
    assert api.open_external("file:///etc/passwd", print_only=True)["kind"] == "refused"
    assert api.open_report("x", print_only=True)["kind"] == "refused"
    assert not any(calls.values())


def test_the_buy_list_is_a_report_file_open_report_names(root):
    api, _ = make_api(root)
    assert api.open_report("not-lossless", print_only=True)["message"] == words.NO_BUY_LIST
    write(root, ".discjockey/not_lossless.md", b"# buy")
    assert api.open_report("not-lossless") == {
        "ok": True, "target": str(root.not_lossless_md), "opened": True, "text": words.OPENED.format(target=root.not_lossless_md)}
    assert api._svc.calls["open_path"] == [root.not_lossless_md]


def test_setup_status_never_shows_secrets(root):
    api, _ = make_api(root)
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))
    root.spotify_token.write_text(json.dumps({"access_token": "SECRET-A", "refresh_token": "SECRET-R"}))
    cfg = root.streamrip_dir / "config.toml"
    cfg.parent.mkdir()
    cfg.write_text('[qobuz]\nemail_or_userid = "dj@example.com"\npassword_or_token = "SECRET-P"\n')
    s = api.setup_status()
    assert s["complete"] and s["next_step"] is None and s["tools"]["deno"]
    assert "SECRET" not in json.dumps(s) and "dj@example.com" not in json.dumps(s)
    api._svc.which = lambda tool: None if tool == "deno" else "/x"
    assert api.setup_status()["next_step"] == "tools"


def test_setup_status_names_the_downloads_step(root):
    # Qobuz neither signed in nor left out: the step to finish is Downloads (Qobuz and the other logins together)
    api, _ = make_api(root)
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))
    root.spotify_token.write_text(json.dumps({"access_token": "a", "refresh_token": "r"}))
    s = api.setup_status()
    assert not s["qobuz"] and not s["qobuz_skipped"]
    assert s["next_step"] == "downloads" and not s["complete"]


def test_the_window_s_selection_is_not_a_bridge_method(root):
    api, _ = make_api(root)
    assert not hasattr(api, "select") and not hasattr(api, "_selected")


def test_a_skipped_spotify_is_no_problem_until_playlists_txt_has_a_spotify_line(root, monkeypatch):
    fake_qobuz(monkeypatch, connected=True)
    save_settings(root.settings_file, Settings(spotify_skipped=True))
    root.playlists_file.write_text(f"Example_Playlist = {QOBUZ_LINK}\n")
    api, rec = make_api(root)
    assert api.setup_status()["next_step"] != "spotify"
    status = api.job_status()["read_status"]
    assert status["services"] == [{"service": "qobuz", "name": "Qobuz", "connected": True}]
    assert status["problem"] is None
    root.playlists_file.write_text(PLAYLISTS + f"Example_Playlist = {QOBUZ_LINK}\n")
    assert [s["service"] for s in api.job_status()["read_status"]["services"]] == ["spotify", "qobuz"]

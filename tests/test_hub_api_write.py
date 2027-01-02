import json
import os
import random
import re
import threading
import time
import types
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from hub_helpers import (ID1, ID2, LOSSY, PARKED, fake_import, fake_spotify, import_folder, make_api, make_root, music_root,
                         own_questions, refreshed, store_sync_read, sync_plan, track, wait_job, write, window)

from discjockey import candidates, db, importer, library, models, ops, run
from discjockey import words as engine_words
from discjockey.hub import api as api_mod
from discjockey.hub.api import CliApi
from discjockey import report as report_mod
from discjockey.sources import spotify
from discjockey.acquire import AcquireResult, Ready
from discjockey.align import Alignment
from discjockey.events import ImportProgress, Result, SourceChosen, Waiting
from discjockey.hub import ids, jobs, plan_store, registry, views
from discjockey.library import load_state, run_lock, save_state
from discjockey.models import Candidate, FetchedPlaylist, PlaylistLine, ScanSummary, WatchedFolder
from discjockey.pacing import Budget, NoPacer, SharedPacer
from pace_helpers import FakeClock
from discjockey.settings import Account, Settings, load_settings, save_settings


@pytest.fixture
def root(tmp_path, monkeypatch):
    fake_spotify(monkeypatch)
    return make_root(tmp_path, upgrade=True)


def oplog(root):
    return [json.loads(line) for line in (root.reports / "operations.jsonl").read_text().splitlines()]


def test_hide_through_the_bridge(root):
    api, rec = make_api(root)
    api.todo()  # what the page shows
    f = wait_job(api, rec, api.hide(["t2"], True))
    assert f.ok and f.kind == "hide" and f.result["switch"] == "hide"
    assert [(r["track_id"], r["state"], r["words"]) for r in f.result["results"]] == [
        ("t2", "done", engine_words.SWITCH_DONE["hide"])]
    assert load_state(root)["tracks"]["t2"]["hidden"] is True
    assert oplog(root)[-1]["operation"] == "hide" and "(hidden)" in root.not_lossless_md.read_text()
    assert [g["key"] for g in api.todo()["groups"]] == ["not_found"]
    assert api.todo("all", True)["hidden_count"] == 1


def rev_of(root, track_id="t2"):
    return models.rev(load_state(root)["tracks"][track_id])


def refusal(api, answer):
    """The job's final envelope (its `result.json`): what the command line prints for the refusal."""
    return api._jobs.registry.get(answer["job_id"]).result()


def a_bought_file(tmp_path):
    src = tmp_path / "Downloads" / "Get Naughty (Extended).wav"
    src.parent.mkdir()
    src.write_bytes(b"RIFF bought")
    return src


STALE = "0000000000"
SIX_WRITES = {  # name -> (api options as a function: some classes are defined further down, what to call with `expect`)
    "hide": (dict, lambda api, tmp, expect: api.hide(["t2"], True, expect)),
    "add_bought_file": (lambda: {"analyze": lambda p: ("pcm_s16le", None)},
                        lambda api, tmp, expect: api.add_bought_file("t2", str(a_bought_file(tmp)), expect)),
    "use_candidate": (lambda: {"fallback": FakeFallback, "process": fake_process},
                      lambda api, tmp, expect: api.use_candidate("t2", api.search_candidates("t2")["candidates"][1],
                                                                 expect)),
    "use_link": (lambda: {"fallback": FakeFallback, "process": fake_process},
                 lambda api, tmp, expect: api.use_link("t2", "https://youtu.be/zzzzzzzzzzz", expect)),
    "reject_current": (dict, lambda api, tmp, expect: api.reject_current("t2", expect)),
    "upgrade": (dict, lambda api, tmp, expect: api.upgrade(["t2"], "discard", None, expect)),
}


@pytest.mark.parametrize("name", SIX_WRITES)
def test_a_write_with_the_current_rev_runs(root, tmp_path, name):
    options, call = SIX_WRITES[name]
    api, rec = make_api(root, **options())
    f = wait_job(api, rec, call(api, tmp_path, rev_of(root)))
    assert f.ok, f


@pytest.mark.parametrize("name", SIX_WRITES)
def test_a_write_with_a_stale_rev_is_refused_and_writes_nothing(root, tmp_path, name):
    options, call = SIX_WRITES[name]
    api, rec = make_api(root, **options())
    before = library.load_state(root)
    f = wait_job(api, rec, call(api, tmp_path, STALE))
    assert (f.ok, f.problem) == (False, "changed") and "changed" in f.message
    assert library.load_state(root) == before
    assert oplog(root)[-1]["result"] == "changed"
    envelope = refusal(api, {"job_id": f.job_id})
    assert (envelope["outcome"], envelope["reason"]) == ("refused", "rev_changed")
    assert envelope["data"]["rev"] == rev_of(root) != STALE
    assert envelope["next"][0]["run"] == "track show t2"


def test_a_rev_that_went_stale_because_the_record_changed_is_refused(root):
    api, rec = make_api(root)
    read = api.track("t2")["track"]["rev"]
    assert read == rev_of(root)
    state = load_state(root)  # the console placed a lossless file a minute ago
    state["tracks"]["t2"].update(status="lossless", path="Library/Hard_Bounce/Armin Hermann - Get Naughty.aiff",
                                 upgrade=None)
    save_state(root, state)
    before = library.load_state(root)
    f = wait_job(api, rec, api.hide(["t2"], True, read))
    assert (f.ok, f.problem) == (False, "changed") and "changed in the meantime" in f.message
    assert library.load_state(root) == before
    assert oplog(root)[-1]["result"] == "changed"
    assert wait_job(api, rec, api.hide(["t2"], True, rev_of(root))).ok


def test_a_rev_read_before_another_version_took_the_same_path_is_refused(root):
    api, rec = make_api(root)
    read = api.track("t2")["track"]["rev"]
    state = load_state(root)  # `use_candidate` placed version B under the same name: same path, same status
    state["tracks"]["t2"]["source_id"] = "another-version"
    save_state(root, state)
    f = wait_job(api, rec, api.reject_current("t2", read))
    assert (f.ok, f.problem) == (False, "changed")
    assert refusal(api, {"job_id": f.job_id})["reason"] == "rev_changed"


def test_a_write_without_expect_acts_on_the_record_as_it_is(root):
    api, rec = make_api(root)  # no read before: the window keeps no memory of what it showed
    assert wait_job(api, rec, api.hide(["t2"], True)).ok and load_state(root)["tracks"]["t2"]["hidden"] is True
    f = wait_job(api, rec, api.hide(["nope"], True))  # a song that is gone is still refused
    assert f.problem == "changed"


def test_a_rev_with_more_than_one_song_is_a_usage_error_and_with_one_is_checked(root):
    api, rec = make_api(root)
    answer = api.upgrade(["t2", "t3"], "new_track", None, rev_of(root))
    assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "bad_args", "usage")
    assert "takes one song" in answer["message"]
    f = wait_job(api, rec, api.upgrade(["t2"], "same_track", None, STALE))  # Same track checks the one song too
    assert (f.ok, f.problem) == (False, "changed") and (root.root / LOSSY).read_bytes() == b"lossy audio"


def test_interrupted_steps_are_recovered_first_and_reported(root):
    api, rec = make_api(root)
    api.todo()
    src, dst = ".discjockey/.tmp/t9/x.aiff", "Library/Powertrance/Other - Nine.aiff"
    write(root, src, b"placed")
    state = load_state(root)
    state["pending"].append({"track_id": "t9", "renames": [[src, dst]],
                             "entry": {"artist": "Other", "title": "Nine", "folder": "Powertrance", "path": dst,
                                       "status": "lossless"}})
    save_state(root, state)
    f = wait_job(api, rec, api.hide(["t2"], True))
    assert f.ok and f.result["recovered"] == [["Finished an interrupted step for Other – Nine", True]]
    assert (root.root / dst).read_bytes() == b"placed"


def test_only_one_change_at_a_time_and_none_during_a_console_run(root):
    api, rec = make_api(root)
    api.todo()
    with run_lock(root.lock):
        answer = api.hide(["t2"], True)
    assert window(answer) == {"ok": False, "kind": "console", "message": jobs.CONSOLE_TEXT}
    release = threading.Event()
    api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    assert api.hide(["t2"], True)["kind"] == "busy"
    release.set()
    api._jobs.wait(5)


def test_rescan_library_runs_a_scan_job_and_counts_what_it_found(root, monkeypatch):
    api, rec = make_api(root)
    seen = {}

    def fake_scan(paths, emit):
        seen["paths"] = paths
        return ScanSummary(moved=1, new=2, gone=3, replaced=4, copies=5, offline=1, missing=6, back=7)
    monkeypatch.setattr(library, "scan_library", fake_scan)
    f = wait_job(api, rec, api.rescan_library())
    assert f.ok and f.kind == "scan" and seen["paths"] == root
    assert f.result == {"moved": 1, "new": 2, "gone": 3, "missing": 6, "back": 7, "changed": 4, "copies": 5}


def derivations(monkeypatch):
    """How often the plan is derived from the stored read (`run.prepared_from_read`)."""
    derived, real = [], run.prepared_from_read
    monkeypatch.setattr(run, "prepared_from_read", lambda paths, loaded: derived.append(loaded.id) or real(paths, loaded))
    return derived


def test_a_scan_that_changed_something_shows_in_the_derived_plan_without_reading_spotify(root, monkeypatch):
    api, rec = make_api(root)
    refreshed(api, rec)
    monkeypatch.setattr(spotify, "fetch_playlist", lambda *a, **k: pytest.fail("the scan read Spotify"))
    derived = derivations(monkeypatch)
    before = api._plan()
    assert derived == [1]
    assert wait_job(api, rec, api.rescan_library()).ok  # nothing changed: the plan is the one derived already
    assert api._plan() is before and derived == [1]
    (root.root / LOSSY).unlink()  # a song's file went: the scan finds it, so the song isn't taken for downloaded
    f = wait_job(api, rec, api.rescan_library())
    assert f.ok and f.result["missing"] == 1
    after = api._plan()  # no re-plan hook: the next ask derives from the same read on the records as they are
    assert after is not before and derived == [1, 1] and after.read_id == before.read_id == 1
    assert after.fetched == before.fetched


def test_a_scan_without_a_stored_read_derives_nothing(root, monkeypatch):
    api, rec = make_api(root)
    derived = derivations(monkeypatch)
    monkeypatch.setattr(library, "scan_library", lambda paths, emit: ScanSummary(gone=1))
    assert wait_job(api, rec, api.rescan_library()).ok and api._plan() is None and derived == []


def test_rescan_library_on_a_real_library_finishes_without_a_problem(root):
    api, rec = make_api(root)
    f = wait_job(api, rec, api.rescan_library())
    assert f.ok and set(f.result) == {"moved", "new", "gone", "missing", "back", "changed", "copies"}
    assert all(isinstance(n, int) for n in f.result.values())


def test_a_write_refused_for_a_terminal_job_names_it_in_the_answers_data(root):
    from discjockey.hub import outcomes, registry
    api, rec = make_api(root)
    api.todo()
    files = registry.Registry(root.support).create("sync", "sync run", {}, "terminal", {"music": str(root.root)})
    files.update(method="sync_run", library_lock=True, status="running", progress={"line": "4 of 60"})
    files.flush()
    answer = api.hide(["t2"], True)
    assert window(answer) == {"ok": False, "kind": "console", "message": jobs.CONSOLE_TEXT}  # the words stay
    assert answer["data"] == {"holder": {"job": files.id, "via": "terminal", "kind": "sync", "line": "4 of 60",
                                         "text": "Sync running in the Terminal · 4 of 60", "where": "In the Terminal", "sentence_text": "Sync running in the Terminal · 4 of 60."}}
    assert answer["outcome"] == "busy" and answer["reason"] == "console"
    files.release_claim()
    assert outcomes.KIND_OUTCOME["console"] == "busy"


def test_a_reloaded_window_learns_who_holds_the_library_from_job_status_at_once(root):
    nothing, _ = make_api(root)
    status = nothing.job_status()
    assert status["console_running"] is False and status["console"] is None
    with registered_job(root, "sync", "sync_run", library_lock=True) as files, run_lock(root.lock):
        files.update(via="terminal", progress={"line": "4 of 60"})
        files.flush()
        reloaded, _ = make_api(root)  # a new HubApi: no `ConsoleBusy` has been sent to it yet
        status = reloaded.job_status()
        assert status["console_running"] is True
        assert status["console"] == {"job": files.id, "via": "terminal", "kind": "sync", "line": "4 of 60",
                                     "text": "Sync running in the Terminal · 4 of 60", "where": "In the Terminal", "sentence_text": "Sync running in the Terminal · 4 of 60."}
    with run_lock(root.lock):  # a holder the registry knows nothing of: nobody can name it
        status = make_api(root)[0].job_status()
        assert status["console_running"] is True
        assert status["console"] == {"job": None, "via": None, "kind": None, "line": None,
                                     "text": "A Discjockey command is running in the Terminal", "where": None,
                                     "sentence_text": "A Discjockey command is running in the Terminal."}


def test_rescan_library_answers_busy_and_console_at_once(root):
    api, rec = make_api(root)
    with run_lock(root.lock):
        assert window(api.rescan_library()) == {"ok": False, "kind": "console", "message": jobs.CONSOLE_TEXT}
    release = threading.Event()
    api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    assert window(api.rescan_library()) == {"ok": False, "kind": "busy", "message": jobs.BUSY_TEXT}
    release.set()
    api._jobs.wait(5)


def test_a_change_while_a_scan_runs_hears_that_the_library_is_being_checked(root):
    api, rec = make_api(root)
    api.todo()
    release, running = threading.Event(), threading.Event()

    def slow(ctx):
        running.set()
        release.wait(5)
    api._jobs.start("scan", slow)
    assert running.wait(5)
    assert window(api.hide(["t2"], True)) == {"ok": False, "kind": "busy", "message": jobs.SCANNING_TEXT}
    release.set()
    api._jobs.wait(5)
    entered, done = threading.Event(), threading.Event()

    def preview_scan():  # the Sync preview's scan holds the lock without a job
        with api._jobs.scan_lock() as held:
            assert held
            entered.set()
            done.wait(5)
    t = threading.Thread(target=preview_scan)
    t.start()
    assert entered.wait(5)
    assert window(api.hide(["t2"], True)) == {"ok": False, "kind": "busy", "message": jobs.SCANNING_TEXT}
    done.set()
    t.join(5)


def test_swap_through_the_bridge(root):
    api, rec = make_api(root, compare=lambda cur, new: Alignment("exact", 0, 0.0, 0.0, "matches exactly"))
    api.track("t2")
    f = wait_job(api, rec, api.upgrade(["t2"], "same_track"))
    assert f.ok and f.kind == "upgrade_batch" and (f.result["done"], f.result["state"]) == (1, "done")
    e = load_state(root)["tracks"]["t2"]
    assert e["status"] == "lossless" and e["path"] == "Library/Hard_Bounce/Armin Hermann - Get Naughty.aiff"
    assert (root.root / e["path"]).read_bytes() == b"parked lossless"
    assert (root.root / "Superseded/Hard_Bounce/Armin Hermann - Get Naughty (lossy).aiff").read_bytes() == \
        b"lossy audio"
    assert not (root.root / PARKED).exists()


def test_swap_refused_when_the_versions_do_not_line_up(root):
    api, rec = make_api(root, compare=lambda cur, new: Alignment("different", text="doesn't line up"))
    api.track("t2")
    f = wait_job(api, rec, api.upgrade(["t2"], "same_track"))
    assert (f.ok, f.problem) == (False, "refused") and "Not swapped" in f.message
    assert (root.root / LOSSY).read_bytes() == b"lossy audio"


def test_an_upgrade_no_longer_waiting_is_called_a_better_version(tmp_path, monkeypatch):
    # a parked file can be a 256 kbps stream, so the refusal must not call it lossless
    fake_spotify(monkeypatch)
    root = make_root(tmp_path)
    api, rec = make_api(root)
    api.track("t2")
    f = wait_job(api, rec, api.upgrade(["t2"], "same_track"))
    assert (f.ok, f.problem) == (False, "refused")                  # a batch of one skips it with the reason
    assert f.result["results"][0]["reason"] == "no_upgrade" and "better version" in f.message


def test_add_new_and_discard(root):
    api, rec = make_api(root)
    api.track("t2")
    assert wait_job(api, rec, api.upgrade(["t2"], "discard")).ok
    e = load_state(root)["tracks"]["t2"]
    assert e["upgrade"] is None and "qobuz:q2" in e["rejected_sources"]
    assert api.upgrade(["t2"], "explode")["kind"] == "refused"


def test_add_new_measures_and_asks_rekordbox_through_the_services(root):
    """New track measures the two files again and asks where rekordbox's timeline sits for the old file, both
    through the hub's Services (tests replace them); same edit, d = 0: the download is renamed, lined up."""
    from types import SimpleNamespace
    seen = []
    api, rec = make_api(root, compare=lambda cur, new: Alignment("exact", 0, 0.0, 0.0, "matches exactly"),
                        timeline_offset=lambda old: seen.append(old) or SimpleNamespace(samples=0))
    api.track("t2")
    assert wait_job(api, rec, api.upgrade(["t2"], "new_track")).ok
    assert seen == [root.root / LOSSY]
    check = load_state(root)["tracks"]["t2"]["rekordbox_check"]
    assert (check["match"], check["aligned"]) == ("exact", True)


def test_undo_upgrade_through_the_bridge(root):
    api, rec = make_api(root)
    api.track("t2")
    assert wait_job(api, rec, api.upgrade(["t2"], "new_track")).ok
    [item] = [g for g in api.todo()["groups"] if g["key"] == "rekordbox_check"][0]["items"]
    assert item["track_id"] == "t2" and item["can_undo"] is True
    f = wait_job(api, rec, api.undo_upgrade(["t2"]))
    assert f.ok and f.kind == "undo_upgrade" and (f.result["undone"], f.result["results"][0]["state"]) == (1, "undone")
    e = load_state(root)["tracks"]["t2"]
    assert (e["path"], e["status"], e["upgrade"]["file"], e["rekordbox_check"]) == (LOSSY, "not_lossless", PARKED,
                                                                                      None)
    assert (root.root / LOSSY).read_bytes() == b"lossy audio" and (root.root / PARKED).read_bytes() == b"parked lossless"
    keys = [g["key"] for g in api.todo()["groups"]]
    assert "rekordbox_check" not in keys and "upgrade_ready" in keys
    f = wait_job(api, rec, api.undo_upgrade(["t2"]))  # nothing left to undo
    assert (f.ok, f.problem) == (False, "refused") and f.message == "There is no upgrade to undo for this track."


def test_undo_upgrade_refused_when_the_new_file_changed(root):
    api, rec = make_api(root)
    api.track("t2")
    assert wait_job(api, rec, api.upgrade(["t2"], "new_track")).ok
    new = load_state(root)["tracks"]["t2"]["path"]
    (root.root / new).write_bytes(b"edited elsewhere")
    api.todo()
    f = wait_job(api, rec, api.undo_upgrade(["t2"]))
    assert (f.ok, f.problem) == (False, "refused") and "changed since the upgrade" in f.message
    assert load_state(root)["tracks"]["t2"]["path"] == new


def test_save_the_qobuz_limit(root):
    api, rec = make_api(root)
    assert wait_job(api, rec, api.save_limits("qobuz", 90, 20)).ok
    assert json.loads(root.settings_file.read_text()) == {"daily_qobuz_limit": 90,
                                                         "extra_today": {"date": "2026-10-20", "amount": 20},
                                                         "qobuz_skipped": False, "spotify_skipped": False, "import_skipped": False,
                                                         "read_liked_music": False, "auto_upgrade": True,
                                                         "sync_scope": {"off": [], "weekly_off": []},
                                                             "warnings_seen": {},
                                                         "qobuz_last_check": None,
                                                         "accounts": {}}
    assert api.limits("qobuz")["usage"]["today"]["allowance"] == 90 + 30 + 20
    assert wait_job(api, rec, api.save_limits("qobuz", 60, 0)).ok
    assert json.loads(root.settings_file.read_text())["extra_today"] is None
    assert api.save_limits("qobuz", 0, 0)["kind"] == "refused" and api.save_limits("qobuz", 60, 500)["kind"] == "refused"


# --- a bought file dropped on the window ---

def drop(api, path):
    api._on_drop({"type": "drop", "dataTransfer": {"files": [{"name": path.name, "pywebviewFullPath": str(path)}]}})


def test_a_readable_drop_is_told_with_its_path_and_nothing_is_remembered(root, tmp_path):
    api, rec = make_api(root)
    src = a_bought_file(tmp_path)
    drop(api, src)
    assert rec.events[-1] == jobs.FileDropped(src.name, str(src), True, "")
    assert not hasattr(api, "_dropped") and not hasattr(api, "_selected") and not hasattr(api, "select")


def test_add_bought_file_by_path_needs_no_drop_before(root, tmp_path):
    api, rec = make_api(root, analyze=lambda p: ("pcm_s16le", None))
    api.todo()
    src = a_bought_file(tmp_path)
    f = wait_job(api, rec, api.add_bought_file("t2", str(src)))
    assert f.ok and f.result["result"]["section"] == "bought"
    e = load_state(root)["tracks"]["t2"]
    assert e["path"] == "Library/Hard_Bounce/Armin Hermann - Get Naughty.wav" and e["upgrade"] is None
    assert src.read_bytes() == b"RIFF bought"


def test_add_bought_file_refuses_a_missing_or_unreadable_file_before_a_job_starts(root, tmp_path):
    api, rec = make_api(root)
    api.todo()
    src = a_bought_file(tmp_path)
    for gone in (str(tmp_path / "nothing.wav"), str(src.parent), str(tmp_path / "a\0b.wav")):
        answer = api.add_bought_file("t2", gone)
        assert answer["kind"] == "refused" and answer["message"] == f"There is no file at {gone}."
    relative = api.add_bought_file("t2", "./relative.wav")
    assert relative["kind"] == "refused" and relative["message"] == (
        "Give the full path of the file: it starts with /. ./relative.wav is not one.")
    src.chmod(0)
    try:
        locked = api.add_bought_file("t2", str(src))
    finally:
        src.chmod(0o644)
    assert locked["kind"] == "refused" and "macOS didn't let Discjockey read this file" in locked["message"]
    for bad in ("", None, 5):  # a bad argument is the bridge's "refused" answer
        answer = api.add_bought_file("t2", bad)
        assert (answer["ok"], answer["kind"]) == (False, "refused")
    assert not api._jobs.running()


def test_add_bought_file_refuses_a_pipe_at_once_without_opening_it(root, tmp_path):
    api, rec = make_api(root)
    api.todo()
    fifo = tmp_path / "some.fifo"
    os.mkfifo(fifo)
    answer = api.add_bought_file("t2", str(fifo))  # opening a pipe would wait for a writer: this would hang
    assert answer["kind"] == "refused" and answer["message"] == f"There is no file at {fifo}."
    assert not api._jobs.running()


def test_a_dropped_folder_or_vanished_file_says_there_is_no_file(root, tmp_path):
    api, rec = make_api(root)
    drop(api, tmp_path)
    event = rec.events[-1]
    assert event == jobs.FileDropped(tmp_path.name, str(tmp_path), False, f"There is no file at {tmp_path}.")
    gone = tmp_path / "gone.wav"
    drop(api, gone)
    assert rec.events[-1].readable is False and rec.events[-1].message == f"There is no file at {gone}."


def test_a_file_macos_does_not_let_us_read(root, tmp_path):
    api, rec = make_api(root)
    src = tmp_path / "locked.wav"
    src.write_bytes(b"x")
    src.chmod(0)
    try:
        drop(api, src)
    finally:
        src.chmod(0o644)
    event = rec.events[-1]
    assert event == jobs.FileDropped("locked.wav", str(src), False, event.message)
    assert "macOS didn't let Discjockey read this file" in event.message


def test_a_drop_with_no_full_path_says_to_drag_from_finder(root):
    api, rec = make_api(root)
    api._on_drop({"type": "drop", "dataTransfer": {"files": [{"name": "x.wav"}]}})
    event = rec.events[-1]
    assert event.path is None and event.readable is False and "Drag it from a Finder window" in event.message


def test_a_broken_drop_event_is_ignored(root):
    api, rec = make_api(root)
    api._on_drop({"type": "drop"})
    api._on_drop(None)
    assert isinstance(rec.events[-1], jobs.FileDropped) and rec.events[-1].readable is False


# --- "Wrong song?" ---

class FakeFallback:
    def __init__(self, **kw):
        self.downloads = []

    def search(self, track):
        return [Candidate("youtube_music", "abc", "Get Naughty", "Armin Hermann - Topic", 268.0,
                          url="https://music.youtube.com/watch?v=abc")], []

    def download(self, cand, workdir, progress=None, section=None):
        self.downloads.append((cand.key, section))
        p = workdir / f"{cand.source}_{cand.id}.webm"
        p.write_bytes(b"downloaded")
        return p

    def lookup(self, source, url):
        return Candidate(source, "zzzzzzzzzzz", "Get Naughty", "Armin Hermann", 268.0, url=url)


def fake_process(downloaded, track, cand, workdir, tracker):
    out = workdir / "new.aiff"
    out.write_bytes(b"replacement")
    return Ready(out, "not_lossless", cand.source, cand.id, "opus", 20100, "YouTube Music OPUS · cutoff 20.1 kHz")


def test_search_candidates_lists_the_current_version_first(root):
    api, rec = make_api(root, fallback=FakeFallback)
    answer = api.search_candidates("t2")
    assert answer["ok"] and answer["track_duration_s"] == 268.0
    rows = answer["candidates"]
    assert [(r["key"], r["current"]) for r in rows] == [("youtube:abcdefghijk", True), ("youtube_music:abc", False)]
    assert rows[1]["score"] == 100 and rows[1]["can_preview"] and rows[1]["length_diff_s"] == 0.0
    words_of = ("length_tone", "match_tone", "can_use", "no_preview_text", "line_text")
    # the version in the library, which the search didn't find: no length, no score, not to be used again
    assert [rows[0][k] for k in words_of] == [None, None, False, None, "Armin Hermann · current version"]
    assert [rows[1][k] for k in words_of] == ["good", "good", True, None, rows[1]["artist"]]
    assert answer["notes"] == ["Qobuz is not set up, so only YouTube Music, SoundCloud and YouTube were searched."]


def test_use_a_candidate_from_the_list(root):
    api, rec = make_api(root, fallback=FakeFallback, process=fake_process)
    api.track("t2")
    row = api.search_candidates("t2")["candidates"][1]
    f = wait_job(api, rec, api.use_candidate("t2", row))
    assert f.ok and f.kind == "use_candidate" and f.result["result"]["section"] == "replaced"
    e = load_state(root)["tracks"]["t2"]
    assert (e["source"], e["source_id"]) == ("youtube_music", "abc") and "youtube:abcdefghijk" in e["rejected_sources"]
    assert (root.root / e["path"]).read_bytes() == b"replacement"
    assert SourceChosen("t2", "youtube_music", "chosen", "Get Naughty", 268.0) in rec.events


def test_use_a_pasted_link(root):
    api, rec = make_api(root, fallback=FakeFallback, process=fake_process)
    api.track("t2")
    f = wait_job(api, rec, api.use_link("t2", "https://youtu.be/zzzzzzzzzzz"))
    assert f.ok and load_state(root)["tracks"]["t2"]["source_id"] == "zzzzzzzzzzz"
    assert api.use_link("t2", "https://example.com/song")["kind"] == "refused"


def test_none_of_these(root):
    api, rec = make_api(root)
    api.track("t2")
    f = wait_job(api, rec, api.reject_current("t2"))
    assert f.ok and load_state(root)["tracks"]["t2"]["status"] == "missing"
    assert (root.root / "Superseded/Hard_Bounce/Armin Hermann - Get Naughty.aiff").exists()


def test_preview_through_the_media_server(root, monkeypatch):
    from discjockey.hub.media import MediaServer
    monkeypatch.setattr(candidates.audio, "convert_to_aiff", lambda src, dst, **kw: dst.write_bytes(b"AIFF"))
    api, rec = make_api(root, fallback=FakeFallback)
    api._media = MediaServer(root)
    row = api.search_candidates("t2")["candidates"][1]
    answer = api.preview("t2", row)
    url = answer["url"]
    assert "/cache/previews/youtube_music_abc.aiff?v=" in url
    assert answer["path"] == str(root.cache / "previews" / "youtube_music_abc.aiff")
    assert window(api.preview("t2", {**row, "source": "qobuz"})) == {"ok": False, "kind": "refused",
                                                             "message": "Qobuz versions have no preview."}


def assert_uses_wait(api, root):
    """"Use this" and a pasted link are paced downloads too: refused with the search's words, before any job."""
    before = load_state(root)["tracks"]["t2"]
    row = {"source": "youtube_music", "id": "abc", "title": "Get Naughty", "artist": "Armin Hermann - Topic",
           "duration_s": 268.0, "url": "https://music.youtube.com/watch?v=abc"}
    for answer in (api.use_candidate("t2", row), api.use_link("t2", "https://youtu.be/zzzzzzzzzzz")):
        assert answer["kind"] == "sync_running" and "job_id" not in answer
    assert load_state(root)["tracks"]["t2"] == before


def test_searches_and_previews_wait_while_a_sync_runs(root):
    api, rec = make_api(root, fallback=FakeFallback)
    release = threading.Event()
    api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    assert api.search_candidates("t2")["kind"] == "sync_running"
    assert api.preview("t2", {"source": "youtube", "id": "x", "url": "https://x"})["kind"] == "sync_running"
    assert_uses_wait(api, root)
    release.set()
    api._jobs.wait(5)
    with run_lock(root.lock):  # the console's sync too
        assert api.search_candidates("t2")["kind"] == "sync_running"


@contextmanager
def registered_job(root, kind, method, *, status="running", music="same", library_lock=None):
    """A job of another process in the registry (its `alive` claim held, so it counts as running)."""
    files = registry.Registry(root.support).create(
        kind, "x", {}, "terminal", {"music": str(root.root) if music == "same" else music, "support": str(root.support)})
    files.update(method=method, status=status, **({} if library_lock is None else {"library_lock": library_lock}))
    files.flush()
    try:
        yield files
    finally:
        files.release_claim()


def test_a_sync_of_any_music_folder_in_the_registry_stops_searches(root):
    api, rec = make_api(root, fallback=FakeFallback)
    assert api.search_candidates("t2")["ok"]
    with registered_job(root, "sync", "start_sync", music="/another/music/folder"):  # the accounts are the support folder's
        assert api.search_candidates("t2")["kind"] == "sync_running"
        assert api.preview("t2", {"source": "youtube", "id": "x", "url": "https://x"})["kind"] == "sync_running"
        assert_uses_wait(api, root)
    assert api.search_candidates("t2")["ok"]


def test_a_tidy_up_holding_the_library_no_longer_stops_a_search(root):
    api, rec = make_api(root, fallback=FakeFallback)
    with registered_job(root, "tidy", "tidy_up", library_lock=True), run_lock(root.lock):
        assert api.search_candidates("t2")["ok"]
    with run_lock(root.lock):  # a holder the registry knows nothing of is an older Discjockey's or the console's sync
        assert api.search_candidates("t2")["kind"] == "sync_running"


def test_a_queued_terminal_sync_stops_a_search_but_not_the_windows_own_sync(root):
    api, rec = make_api(root, fallback=FakeFallback)
    refreshed(api, rec)
    with registered_job(root, "start_sync", "start_sync", status="queued"):  # made the CLI way: its kind is its method
        assert api.search_candidates("t2")["kind"] == "sync_running"
        answer = api.start_sync(api.sync_preview()["plan_id"], [])
        assert answer["ok"]
        wait_job(api, rec, answer)


class SearchingQobuz:
    def __init__(self, order):
        self.order = order

    def search(self, query, limit=10):
        self.order.append("request")
        return []

    def close(self):
        pass


def test_every_qobuz_search_waits_for_its_slot(root):
    order = []

    def pacer(support, emit, token):
        assert support == root.support
        return types.SimpleNamespace(before_qobuz_search=lambda: order.append("slot"))

    api, rec = make_api(root, fallback=FakeFallback, open_qobuz=lambda p: SearchingQobuz(order), pacer=pacer)
    assert api.search_candidates("t2")["ok"]
    assert order and order[::2] == ["slot"] * (len(order) // 2) and order[1::2] == ["request"] * (len(order) // 2)


class LinkQobuz:
    def __init__(self, order):
        self.order = order

    def track(self, ref):
        self.order.append("request")
        raise ValueError("Qobuz has no such track.")

    def close(self):
        pass


@pytest.mark.parametrize("url, expected", [("https://open.qobuz.com/track/123", ["slot", "request"]),
                                           ("https://youtu.be/zzzzzzzzzzz", [])])
def test_use_link_takes_its_slot_before_a_qobuz_track_lookup(root, url, expected):
    order = []
    api, rec = make_api(root, fallback=FakeFallback, process=fake_process, open_qobuz=lambda p: LinkQobuz(order),
                        pacer=lambda support, emit, token: types.SimpleNamespace(
                            before_qobuz_search=lambda: order.append("slot"),
                            between_account_downloads=lambda s: None, between_fallback_downloads=lambda: None,
                            between_qobuz_downloads=lambda: None, downloaded=lambda s: None))
    api.track("t2")
    wait_job(api, rec, api.use_link("t2", url))
    assert order == expected


def test_a_paused_qobuz_is_left_out_of_a_search_with_a_note(root):
    calls = []
    state = load_state(root)
    state["qobuz_usage"]["streak"] = {"failures_in_a_row": 3, "download_failed_in_row": False, "stopped": True}
    save_state(root, state)
    api, rec = make_api(root, fallback=FakeFallback, open_qobuz=lambda p: calls.append(p))
    answer = api.search_candidates("t2")
    assert answer["ok"] and calls == []  # Qobuz was not opened
    assert answer["notes"] == ["Qobuz was not searched: it is paused after 3 failed requests in a row."]
    assert [r["key"] for r in answer["candidates"]] == ["youtube:abcdefghijk", "youtube_music:abc"]
    assert stored_streak(root) == {"failures_in_a_row": 3, "download_failed_in_row": False, "stopped": True}  # unchanged


def test_use_this_waits_for_the_slot_a_terminal_job_reserved(root):
    clock = FakeClock(time.time())
    ended = []

    def sleep(seconds):
        clock.sleep(seconds)
        if len(clock.slept) == 2:  # the other process's download ends
            ended.append(clock.now)
            (root.support / "pace.json").write_text(json.dumps({"v": 1, "services": {"qobuz": {
                "last_request_at": clock.now, "last_download_end_at": clock.now, "in_flight": None, "since_break": 1,
                "next_break": 12}}}))

    (root.support / "pace.json").write_text(json.dumps({"v": 1, "services": {"qobuz": {
        "last_request_at": clock.now, "last_download_end_at": clock.now,
        "in_flight": {"pid": os.getppid(), "since": clock.now}, "since_break": 1, "next_break": 12}}}))
    started = []

    class Qobuz:
        def download(self, cand, workdir, progress=None):
            started.append(clock.now)
            path = workdir / "q.flac"
            path.write_bytes(b"x")
            return path

        def close(self):
            pass

    api, rec = make_api(root, fallback=FakeFallback, process=fake_process, open_qobuz=lambda p: Qobuz(),
                        pacer=lambda support, emit, token: SharedPacer(support, emit, token, sleep=sleep, clock=clock.time,
                                                                       rng=random.Random(1)))
    api.track("t2")
    f = wait_job(api, rec, api.use_candidate("t2", QOBUZ_ROW))
    assert f.ok
    waits = [e for e in rec.events if isinstance(e, Waiting)]
    assert waits and waits[0].kind == "between" and waits[0].remaining == waits[0].total
    assert started and 20 <= started[0] - ended[0] <= 60 and waits[-1].remaining == 0


def test_a_sync_gets_its_pacer_from_the_services(root, monkeypatch):
    asked = []
    api, rec = make_api(root, pacer=lambda support, emit, token: asked.append(support) or NoPacer())
    refreshed(api, rec)

    class FastAcquirer:
        def acquire(self, track, rejected, workdir, lossless_only, tracker, exact=None, upload=None):
            f = workdir / "q.aiff"
            f.write_bytes(b"audio")
            return AcquireResult("ready", Ready(f, "lossless", "qobuz", "q" + track.id, "flac", None, "ok"))

    class FakeQobuz:
        check = None

        def close(self):
            pass

    seen_pacers = []
    monkeypatch.setattr(run, "Acquirer", lambda qobuz, fallback, budget, pacer, *a, **k: seen_pacers.append(pacer) or FastAcquirer())
    monkeypatch.setattr(run.QobuzSource, "open", classmethod(lambda cls, p: FakeQobuz()))
    f = wait_job(api, rec, api.start_sync(*sync_plan(api)))
    assert f.ok and asked == [root.support] and len(seen_pacers) == 1 and isinstance(seen_pacers[0], NoPacer)


def test_bad_candidates_from_the_page_are_refused(root):
    api, rec = make_api(root)
    assert api.use_candidate("t2", {"source": "spotify", "id": "x"})["kind"] == "refused"
    assert api.use_candidate("t2", {"source": "youtube", "id": "x", "url": "file:///etc/passwd"})["kind"] == "refused"


# --- the state rule (spec 6.2): only the job that holds the lock writes state.json ---

def test_reads_during_a_sync_never_write_state(root, monkeypatch):
    api, rec = make_api(root, fallback=FakeFallback)
    refreshed(api, rec)
    second = threading.Event()
    release = threading.Event()

    class SlowAcquirer:
        n = 0

        def acquire(self, track, rejected, workdir, lossless_only, tracker, exact=None, upload=None):
            SlowAcquirer.n += 1
            if SlowAcquirer.n == 2:
                second.set()
                release.wait(5)
            f = workdir / "q.aiff"
            f.write_bytes(b"audio")
            return AcquireResult("ready", Ready(f, "lossless", "qobuz", "q" + track.id, "flac", None, "ok"))

    class FakeQobuz:
        check = None

        def close(self):
            pass

    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: SlowAcquirer())
    monkeypatch.setattr(run.QobuzSource, "open", classmethod(lambda cls, p: FakeQobuz()))
    writers = []
    real_save = library.save_state

    def spy(paths, state, **kw):
        writers.append(threading.current_thread().name)
        real_save(paths, state, **kw)

    monkeypatch.setattr(library, "save_state", spy)
    answer = api.start_sync(*sync_plan(api))
    assert second.wait(5)
    before = library.load_state(root)
    for call in (api.dashboard, api.sidebar, api.sync_preview, api.job_status, api.todo, api.library,
                 api.limits, api.runs, api.setup_status, api.playlists):
        assert call()["ok"]
    api.track("t2")
    assert api.search_candidates("t2")["kind"] == "sync_running"
    assert api.refresh()["kind"] == "busy"  # ↻ is off while the hub's own sync runs
    assert library.load_state(root) == before
    release.set()
    f = wait_job(api, rec, answer)
    assert f.ok and f.result["exit_code"] == 0
    assert writers and all(name.startswith("hub-job-") for name in writers)
    snap = api.job_status()["job"]
    assert [r["result"]["track_id"] for r in snap["results"]] == ["t4", "t5"]


def test_stop_safely_from_the_page(root, monkeypatch):
    api, rec = make_api(root)
    refreshed(api, rec)
    started = threading.Event()

    class StopAware:
        def acquire(self, track, rejected, workdir, lossless_only, tracker, exact=None, upload=None):
            started.set()
            while True:
                tracker.progress(1, 10, "bytes")
                time.sleep(0.01)

    class FakeQobuz:
        check = None

        def close(self):
            pass

    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: StopAware())
    monkeypatch.setattr(run.QobuzSource, "open", classmethod(lambda cls, p: FakeQobuz()))
    answer = api.start_sync(*sync_plan(api))
    assert started.wait(5)
    assert api.job_status()["job"]["stopping"] is False
    assert api.stop() == {"ok": True, "stopped": True}
    f = wait_job(api, rec, answer)
    assert f.ok and f.result["exit_code"] == 130
    assert api.stop() == {"ok": True, "stopped": False}


def test_start_sync_with_nothing_read_refuses_not_set_up_and_says_to_read(root):
    api, rec = make_api(root)
    answer = api.start_sync()
    assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "refused", "not_set_up")
    assert answer["message"] == engine_words.SYNC_NEEDS_READ and [n["run"] for n in answer["next"]] == ["sync read"]
    assert api.start_sync(how_many="all")["reason"] == "not_set_up" and api.job_status()["job"] is None


def test_start_sync_takes_action_ids_only_with_a_plan_and_not_with_how_many(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    for answer, reason, message in (
            (api.start_sync(None, []), "usage", engine_words.SYNC_IDS_NEED_PLAN),
            (api.start_sync(None, ids[:1]), "usage", engine_words.SYNC_IDS_NEED_PLAN),
            (api.start_sync(plan_id, ids[:1], "5"), "conflicting_flags", engine_words.SYNC_IDS_OR_HOW_MANY),
            (api.start_sync(plan_id, [], "all"), "conflicting_flags", engine_words.SYNC_IDS_OR_HOW_MANY)):
        assert (answer["ok"], answer["kind"], answer["reason"], answer["message"]) == (False, "bad_args", reason, message)
    for bad in ("-1", "1.5", "", "many", "5 5", "fit", "١٢"):
        answer = api.start_sync(plan_id, None, bad)
        assert (answer["kind"], answer["reason"], answer["message"]) == ("bad_args", "usage", engine_words.BAD_HOW_MANY), bad
    assert api.job_status()["job"] is None


def test_start_sync_with_an_unknown_plan_stores_no_plan_of_its_own(root):
    """A refused start changes nothing: the plan it was given is looked up before anything is planned."""
    api, rec = make_api(root)
    refreshed(api, rec)
    assert not (root.support / "plans").exists()  # a read stores a read, no plan yet
    for how_many in (None, "all"):
        answer = api.start_sync("plan:000000000000", None, how_many)
        assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "bad_args", "unknown_id"), answer
    assert not (root.support / "plans").exists() and api.job_status()["job"] is None


@pytest.fixture
def started(monkeypatch):
    """Every `start_sync` records what its job would run (`sync_work`'s plan and chosen ids) and ends at once."""
    runs = []

    def fake_sync_work(paths, planned, chosen, *rest, **kw):
        runs.append((dict(planned), list(chosen)))
        return lambda ctx: {"exit_code": 0, "report": str(paths.reports / "x.md"), "actions": len(chosen), "new_since_plan": []}
    monkeypatch.setattr(api_mod, "sync_work", fake_sync_work)
    return runs


def test_start_sync_with_no_plan_id_plans_on_the_stored_read_and_runs_its_default_chip(root, started):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    assert len(ids) == 2 and api.sync_preview()["default_how_many"] == "all"
    assert wait_job(api, rec, api.start_sync()).ok
    assert started[-1][1] == ids and set(started[-1][0]) == set(ids)
    assert plan_store.load(root.support, plan_id, str(root.root)).extra["command"] == "sync run"


def test_start_sync_how_many_ticks_the_first_downloads_of_the_plan_in_run_order(root, started):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    for how_many, ticked in (("1", ids[:1]), (1, ids[:1]), ("2", ids), ("99", ids), ("0", []), ("all", ids),
                             ("fits", ids), ("ALL", ids), (" 1 ", ids[:1])):  # `fits`: today's allowance (80) covers both
        for plan in (None, plan_id):  # the preview's own plan, or the same plan named
            assert wait_job(api, rec, api.start_sync(plan, None, how_many)).ok
            assert started[-1][1] == ticked, (how_many, plan)
    assert wait_job(api, rec, api.start_sync(plan_id, [])).ok and started[-1][1] == []  # a list, even empty, is the choice
    assert wait_job(api, rec, api.start_sync(plan_id, ids[1:])).ok and started[-1][1] == ids[1:]


def test_start_sync_how_many_only_ticks_the_actions_of_the_plan_it_is_given(root, started):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    smaller = plan_store.save(root.support, "sync", str(root.root),
                              {ids[1]: {"kind": "acquire", "track_id": "t5", "to_dir": "Library/A"}},
                                  {"command": "sync run"})
    assert wait_job(api, rec, api.start_sync(smaller, None, "all")).ok
    assert started[-1][1] == [ids[1]] and set(started[-1][0]) == {ids[1]}
    assert wait_job(api, rec, api.start_sync(smaller)).ok and started[-1][1] == [ids[1]]


def test_start_sync_fits_follows_what_todays_allowance_leaves(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    preview = api.sync_preview()
    planned = {a["id"]: ("acquire", a["track_id"], a["to_dir"]) for g in preview["groups"] for a in g["actions"]}
    ids = list(planned)

    def ticked(left, how_many="fits"):
        shown = {**preview, "estimate": {**preview["estimate"], "left": left}}
        return api._ticked_by_how_many(shown, planned, how_many, api._how_many_n(how_many))
    assert (ticked(None), ticked(0), ticked(1), ticked(5)) == (ids, [], ids[:1], ids)
    assert api._ticked_by_how_many({**preview, "presets": [], "default_how_many": None}, planned, None, None) == []


def test_a_terminal_sync_records_the_plan_and_the_ids_it_runs_not_the_words_of_its_line(root, started):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    reg = api._jobs.registry
    files = reg.create("sync", "sync run --how-many 1", {"how_many": "1"}, "terminal",
                       {"music": str(root.root), "support": str(root.support)})
    api._jobs.adopt(files)
    with files.alive():
        assert api.start_sync(None, None, "1")["ok"]
    state = files.state()
    assert state["args"] == {"plan_id": plan_id, "selected": ids[:1], "how_many": "1"}
    assert started[-1][1] == ids[:1] and api.job_status()["last_sync"]["args"] == {"plan_id": plan_id, "selected": ids[:1]}


def test_sync_run_words_count_the_report_and_say_partial_or_failed_by_what_failed(root, tmp_path):
    sync_words = make_api(root)[0]._sync_words

    def words(*sections):
        log = report_mod.RunLog(datetime(2026, 11, 23, 9, 0))
        for i, (section, note) in enumerate(sections):
            log.add(Result(section, "A", f"Artist {i}", f"Title {i}", f"t{i}", note))
        path = report_mod.write_run(root, log, datetime(2026, 11, 23, 9, 5), 0)
        return sync_words({"report": str(path)})
    clean = words(("new_lossless", ""), ("new_lossless", ""), ("queued", "later"))
    assert clean == {"data": {"counts": {"new_lossless": 2, "queued": 1}, "failed": []}}  # no failure: no outcome
    mixed = words(("new_lossless", ""), ("errors", "network down"), ("errors", "403"))
    assert mixed["outcome"] == "partial" and mixed["data"]["counts"] == {"new_lossless": 1, "errors": 2}
    assert mixed["data"]["failed"] == [{"track_id": "t1", "artist": "Artist 1", "title": "Title 1", "text": "network down"},
                                       {"track_id": "t2", "artist": "Artist 2", "title": "Title 2", "text": "403"}]
    assert words(("errors", "403"), ("queued", ""))["outcome"] == "failed"
    assert words(("fake", ""), ("errors", "403"))["outcome"] == "failed"  # a fake is nothing done
    gone = str(tmp_path / "gone.md")  # a report that cannot be read says nothing, but a failing exit code is not `ok`
    assert sync_words({"report": gone}) == sync_words({"report": gone, "exit_code": 0}) == {}
    assert sync_words({"report": gone, "exit_code": 1}) == {"outcome": "failed"}
    api = CliApi.__new__(CliApi)
    assert CliApi.result_words.__wrapped__(api, "start_sync", {"exit_code": 0, "actions": 0, "new_since_plan": []}) == {}


def test_start_sync_answers_an_unknown_plan_as_bad_args(root):
    api, rec = make_api(root)
    for unknown in ("plan:0123456789ab", "plan:nonsense", "not a plan"):
        answer = api.start_sync(unknown, [])
        assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "bad_args", "unknown_id")
    assert api.job_status()["job"] is None


def test_start_sync_refuses_an_expired_plan_with_no_command_to_repeat(root):
    api, rec = make_api(root)
    old = plan_store.save(root.support, "sync", str(root.root), {"act:acquire:t1:1": {"kind": "acquire",
                          "track_id": "t1", "to_dir": "Library/A"}}, now=datetime.now() - timedelta(hours=25))
    answer = api.start_sync(old, ["act:acquire:t1:1"])
    assert (answer["ok"], answer["kind"], answer["reason"], answer["next"]) == (False, "refused", "plan_expired", [])
    other = plan_store.save(root.support, "sync", "/another/music", {})  # a plan made for another music folder
    assert api.start_sync(other, [])["reason"] == "plan_expired"
    assert api.job_status()["job"] is None


def test_start_sync_refuses_an_id_the_plan_does_not_hold_and_a_plan_of_another_kind(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    plan_id, ids = sync_plan(api)
    answer = api.start_sync(plan_id, [ids[0], "act:acquire:t1:9"])
    assert (answer["ok"], answer["kind"]) == (False, "refused") and "act:acquire:t1:9" in answer["message"]
    assert api.start_sync(plan_id, [["acquire", "t1", "Library/A"]])["kind"] == "refused"  # the old key is no id
    for not_a_list in (5, ids[0], {ids[0]: True}):  # no crash, and a string is not split into letters
        answer = api.start_sync(plan_id, not_a_list)
        assert (answer["ok"], answer["kind"]) == (False, "refused") and "`selected` is a list" in answer["message"]
    other = plan_store.save(root.support, "upgrade", str(root.root), {"upgrade:t1": {"track": "t1"}})
    assert (api.start_sync(other, [])["kind"], api.start_sync(other, [])["reason"]) == ("bad_args", "unknown_id")
    assert api.job_status()["job"] is None


def test_rekordbox_checked_through_the_bridge(root):
    state = load_state(root)
    state["tracks"]["t1"]["rekordbox_check"] = {"reason": "wrong_song", "since": "2026-10-16"}
    save_state(root, state)
    api, rec = make_api(root)
    assert "rekordbox_check" in [g["key"] for g in api.todo()["groups"]]
    f = wait_job(api, rec, api.rekordbox_checked(["t1"]))
    assert f.ok and f.kind == "rekordbox_checked" and f.result["checked"] == ["t1"]
    assert load_state(root)["tracks"]["t1"]["rekordbox_check"] is None
    assert "rekordbox_check" not in [g["key"] for g in api.todo()["groups"]]


class RefusingQobuz:
    """Qobuz rejects every download (an account warning sign)."""
    tries = 0

    def download(self, cand, workdir, progress=None):
        RefusingQobuz.tries += 1
        raise RuntimeError("403 forbidden")

    def close(self):
        pass


QOBUZ_ROW = {"source": "qobuz", "id": "q9", "title": "Get Naughty", "artist": "Armin Hermann", "duration_s": 268.0}


def stored_streak(root, service="qobuz"):
    return load_state(root).get(f"{service}_usage", {}).get("streak")


def test_failed_qobuz_downloads_in_a_row_pause_qobuz_for_every_process_until_a_sync_starts(root):
    RefusingQobuz.tries = 0
    api, rec = make_api(root, fallback=FakeFallback, process=fake_process, open_qobuz=lambda p: RefusingQobuz())
    api.track("t2")
    for _ in range(3):
        f = wait_job(api, rec, api.use_candidate("t2", QOBUZ_ROW))
        assert not f.ok and f.problem == "failed"
    assert stored_streak(root) == {"failures_in_a_row": 3, "download_failed_in_row": True, "stopped": True}
    assert [s["kind"] for s in load_state(root)["qobuz_usage"]["signals"]][-1] == "auto_stop"
    assert "paused until the next sync" in load_state(root)["qobuz_usage"]["signals"][-1]["message"]
    # another window (or a terminal) of the same folder starts from the stored streak: nothing is sent to Qobuz
    other, other_rec = make_api(root, fallback=FakeFallback, process=fake_process, open_qobuz=lambda p: RefusingQobuz())
    other.track("t2")
    f = wait_job(other, other_rec, other.use_candidate("t2", QOBUZ_ROW))
    assert not f.ok and f.problem == "refused" and "Qobuz is paused" in f.message
    assert RefusingQobuz.tries == 3  # the 4th click sent nothing to Qobuz
    f = wait_job(other, other_rec, other.use_link("t2", "https://open.qobuz.com/track/123"))
    assert not f.ok and "Qobuz is paused" in f.message
    refreshed(api, rec)
    wait_job(api, rec, api.start_sync(api.sync_preview()["plan_id"], []))  # a new sync ends the pause
    assert stored_streak(root) is None
    f = wait_job(other, other_rec, other.use_candidate("t2", QOBUZ_ROW))
    assert not f.ok and f.problem == "failed" and RefusingQobuz.tries == 4


def test_a_failed_download_through_an_account_pauses_it_for_the_next_window_too(root, tmp_path):
    class Refusing(FakeFallback):
        def download(self, cand, workdir, progress=None, section=None, account=False):
            raise RuntimeError("HTTP Error 403: Forbidden")

        def stream_kbps(self, source, sid, account=False, secret=None):
            return 256

    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    api, rec = make_api(root, fallback=Refusing, process=fake_process)
    api.track("t2")
    row = {"source": "youtube_music", "id": "abc", "title": "Get Naughty", "artist": "Armin Hermann - Topic",
           "duration_s": 268.0, "url": "https://music.youtube.com/watch?v=abc"}
    for _ in range(3):
        f = wait_job(api, rec, api.use_candidate("t2", row))
        assert not f.ok and f.problem == "failed"
    assert stored_streak(root, "youtube")["stopped"] is True and stored_streak(root) is None
    assert Budget(load_state(root), lambda: None, load_settings(root.settings_file), service="youtube").stopped


def counting_qobuz(calls):
    def open_qobuz(paths):
        calls.append(paths)
        return RefusingQobuz()
    return open_qobuz


def test_daily_limit_and_current_version_are_checked_before_qobuz_is_asked(root):
    from datetime import date
    calls = []
    api, rec = make_api(root, fallback=FakeFallback, process=fake_process, open_qobuz=counting_qobuz(calls))
    state = load_state(root)
    state["qobuz_usage"]["days"][date.today().isoformat()] = 1000
    save_state(root, state)
    api.track("t2")
    for start in (lambda: api.use_candidate("t2", QOBUZ_ROW),
                  lambda: api.use_link("t2", "https://open.qobuz.com/track/123")):
        f = wait_job(api, rec, start())
        assert not f.ok and f.problem == "refused" and "limit" in f.message
    state["qobuz_usage"]["days"] = {}
    state["tracks"]["t2"].update(source="qobuz", source_id="q9")
    save_state(root, state)
    api.track("t2")
    f = wait_job(api, rec, api.use_candidate("t2", QOBUZ_ROW))
    assert not f.ok and "the version you have now" in f.message
    assert calls == []  # no login, no link lookup


def test_a_refused_add_bought_file_job_can_be_asked_again(root, tmp_path):
    api, rec = make_api(root, analyze=lambda p: ("pcm_s16le", None))
    api.todo()
    src = tmp_path / "Get Naughty.wav"
    src.write_bytes(b"RIFF bought")
    with run_lock(root.lock):  # the console runs
        assert api.add_bought_file("t2", str(src))["kind"] == "console"
    f = wait_job(api, rec, api.add_bought_file("t2", str(src)))
    assert f.ok and f.result["result"]["section"] == "bought"


def test_use_this_is_refused_when_the_file_is_not_where_state_says(root):
    api, rec = make_api(root, fallback=FakeFallback, process=fake_process)
    api.track("t2")
    (root.root / load_state(root)["tracks"]["t2"]["path"]).unlink()  # moved in Finder
    row = api.search_candidates("t2")["candidates"][1]
    f = wait_job(api, rec, api.use_candidate("t2", row))
    assert not f.ok and f.problem == "refused" and "not where Discjockey expects it. Run a sync first" in f.message
    e = load_state(root)["tracks"]["t2"]
    assert e["source"] == "youtube" and e["path"]


def test_save_limits_keeps_the_other_services(root):
    save_settings(root.settings_file, Settings(70, None, 0, {"youtube": Account("chrome", 30)}))
    api, rec = make_api(root)
    assert wait_job(api, rec, api.save_limits("youtube", 25, 5)).ok
    s = load_settings(root.settings_file)
    assert s.daily_qobuz_limit == 70 and s.accounts["youtube"].daily_limit == 25
    assert s.accounts["youtube"].extra_amount == 5 and s.accounts["youtube"].browser == "chrome"


def test_saving_the_qobuz_limit_keeps_the_accounts(root):
    save_settings(root.settings_file, Settings(70, None, 0, {"youtube": Account("chrome", 30)}))
    api, rec = make_api(root)
    assert wait_job(api, rec, api.save_limits("qobuz", 90, 0)).ok
    assert load_settings(root.settings_file).accounts == {"youtube": Account("chrome", 30)}


def test_limits_of_a_service_that_is_not_set_up(root):
    api, _ = make_api(root)
    answer = api.limits("youtube")
    assert answer["ok"] and answer["usage"] is None and [c["set_up"] for c in answer["cards"]] == [True, False, False]
    assert window(api.save_limits("youtube", 30, 0)) == {"ok": False, "kind": "refused",
                                                 "message": "Set up YouTube Premium first."}
    assert api.limits("tidal")["ok"] is False


class AccountFailingFallback(FakeFallback):
    seen: list = []

    def stream_kbps(self, source, source_id, account=False):
        return 256  # the login gives a premium stream, so Use this downloads through the account

    def download(self, cand, workdir, progress=None, section=None, account=False):
        AccountFailingFallback.seen.append(account)
        if account:
            raise RuntimeError("HTTP Error 403: Forbidden")
        return super().download(cand, workdir, progress, section)


def test_use_this_keeps_the_account_streak_and_pauses_it(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    AccountFailingFallback.seen = []
    api, rec = make_api(root, fallback=AccountFailingFallback, process=fake_process)
    api.track("t2")
    row = api.search_candidates("t2")["candidates"][1]
    for _ in range(3):
        assert not wait_job(api, rec, api.use_candidate("t2", row)).ok
    assert wait_job(api, rec, api.use_candidate("t2", row)).ok
    assert AccountFailingFallback.seen == [True, True, True, False]


def test_got_it_marks_the_warning_signs_seen(root):
    st = load_state(root)
    st["qobuz_usage"]["signals"] = [{"time": "2026-10-20T20:00:00", "kind": "search_failed", "message": "x"}]
    save_state(root, st)
    api, rec = make_api(root)
    assert api.sidebar()["limits_warning"] is True and api.limits("qobuz")["cards"][0]["new_warnings"] == 1
    f = wait_job(api, rec, api.mark_warnings_seen("qobuz"))
    assert f.ok and f.result == {"service": "qobuz", "seen_until": "2026-10-20T21:47:00"}
    assert load_settings(root.settings_file).warnings_seen == {"qobuz": "2026-10-20T21:47:00"}
    page = api.limits("qobuz")
    assert page["cards"][0]["new_warnings"] == 0 and page["usage"]["signals"][0]["new"] is False
    assert api.sidebar()["limits_warning"] is False
    assert api.mark_warnings_seen("youtube")["kind"] == "refused"


# --- the import of the user's own music (plan library stage 4, group 5) ---

from discjockey.hub.jobs import IMPORTING_TEXT


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """A hub over a small library (`make_root`) in tmp_path/music, with an import folder of 3 files beside it."""
    fake_spotify(monkeypatch)
    paths = music_root(tmp_path, upgrade=True)
    return paths, import_folder(tmp_path, 3), fake_import(monkeypatch)


def own_songs(paths):
    return {k: e for k, e in load_state(paths)["tracks"].items() if k.startswith("local:")}


def test_adding_a_folder_watches_and_imports_it_in_one_job(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert (f.ok, f.kind, f.problem) == (True, "import", None)
    assert f.message == "Imported 3 files."
    assert f.result == {"files": 3, "own_songs": 3, "sound_checked": 3, "unreadable": 0, "left": 0, "stopped": False,
                        "link_note": None}
    assert sorted(e["title"] for e in own_songs(paths).values()) == ["Song 1", "Song 2", "Song 3"]
    rows = api.watched_folders()
    assert [(r["kind"], r["name"], r["state"], r["files"], r["waiting"]) for r in rows["folders"]] == [
        ("library", "Library", "online", 2, 0), ("import", "Music", "online", 3, 0)]
    progress = [e for e in rec.events if isinstance(e, ImportProgress)]
    assert {p.phase for p in progress} >= {"scan", "tags", "sound", "link"}


def test_one_file_is_imported_in_the_singular(lib):
    paths, folder, fakes = lib
    for extra in sorted(folder.iterdir())[1:]:
        extra.unlink()
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).message == "Imported 1 file."


def test_a_refused_folder_says_why_and_starts_nothing(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    inside = paths.library / "Hard_Bounce"
    a = api.add_watched_folder(str(inside))
    assert (a["ok"], a["kind"]) == (False, "refused")
    assert a["message"] == "This is inside your music folder, which Discjockey watches already."
    gone = api.add_watched_folder(str(folder / "nope"))
    assert gone["message"] == "That folder isn't there. If it is on a drive, connect the drive first."
    assert rec.events == [] and api.job_status()["job"] is None
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    again = api.add_watched_folder(str(folder))
    assert again["message"] == "Discjockey watches this folder already."


def test_every_other_write_answers_busy_with_the_import_words_while_it_runs(lib, tmp_path):
    paths, folder, fakes = lib
    other = import_folder(tmp_path, 1, "Example Drive/More")  # a folder the check passes: the job, not it, refuses
    gate, reading = threading.Event(), threading.Event()
    fakes.on_probe = lambda n: reading.set() or gate.wait(10)
    api, rec = make_api(paths)
    job = api.add_watched_folder(str(folder))
    try:
        assert job["ok"] and reading.wait(5)  # the job is past adding the folder, held at its first file
        for answer in (api.hide(["t2"], True), api.start_import(), api.add_watched_folder(str(other)),
                       api.setup_skip_import(), api.rescan_library()):
            assert (answer["ok"], answer["kind"], answer["message"]) == (False, "busy", IMPORTING_TEXT), answer
    finally:
        gate.set()
    assert wait_job(api, rec, job).ok


def test_stop_ends_the_import_between_two_files_and_continue_import_finishes_it(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    fakes.on_probe = lambda n: api.stop() if n == 2 else None
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert (f.ok, f.problem, f.kind) == (False, "stopped", "import")
    assert f.result["stopped"] is True and f.result["files"] == 2 and f.result["left"] == 3  # 1 not read + 2 to judge
    assert f.message == "Import stopped with 3 files to go. It carries on where it stopped."
    assert api.watched_folders()["stopped"] is True
    fakes.on_probe = None
    done = wait_job(api, rec, api.start_import())
    assert (done.ok, done.result["stopped"]) == (True, False)
    assert api.watched_folders()["stopped"] is False
    assert len(own_songs(paths)) == 3 and done.result["left"] == 0


def test_a_stop_with_one_file_to_go_says_so_in_the_singular(lib):
    paths, folder, fakes = lib
    for extra in sorted(folder.iterdir())[1:]:
        extra.unlink()
    api, rec = make_api(paths)
    fakes.on_probe = lambda n: api.stop()
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert f.result["left"] == 1 and f.message == "Import stopped with 1 file to go. It carries on where it stopped."


def test_the_import_card_says_idle_running_done_and_stopped_with_the_engines_words(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    idle = api.import_status()
    assert (idle["state"], idle["state_text"], idle["phase"], idle["share"], idle["can_continue"], idle["tone"]) == (
        "idle", None, None, None, False, "default")
    gate, reading = threading.Event(), threading.Event()
    fakes.on_probe = lambda n: reading.set() or gate.wait(10) if n == 2 else None
    job = api.add_watched_folder(str(folder))
    try:
        assert job["ok"] and reading.wait(5)
        running = api.import_status()
        live = [e for e in rec.events if isinstance(e, ImportProgress)][-1]
        assert running["state"] == "running" and running["can_continue"] is False
        assert (running["phase"], running["state_text"], running["share"]) == (live.phase, live.text, live.share)
    finally:
        gate.set()
    done = wait_job(api, rec, job)
    assert done.ok
    finished = api.import_status()
    assert (finished["state"], finished["state_text"], finished["tone"]) == ("done", "Imported 3 files.", "good")
    assert (finished["phase"], finished["share"], finished["waiting"], finished["can_continue"]) == (None, None, 0, False)


def test_the_import_card_names_the_running_job_and_says_when_it_is_stopping(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    gate, reading = threading.Event(), threading.Event()
    fakes.on_probe = lambda n: reading.set() or gate.wait(10) if n == 2 else None
    job = api.add_watched_folder(str(folder))
    try:
        assert job["ok"] and reading.wait(5)
        running = api.import_status()
        assert (running["job_id"], running["stopping"], running["mark_tone"]) == (job["job_id"], False, "warn")
        assert api.stop(job["job_id"])["stopped"] is True  # the window's own job, by its id
        assert api.import_status()["stopping"] is True
    finally:
        gate.set()
    assert not wait_job(api, rec, job).ok
    stopped = api.import_status()
    assert (stopped["state"], stopped["job_id"], stopped["stopping"], stopped["mark_tone"]) == ("stopped", None, False, "warn")


def test_the_import_card_keeps_the_end_of_the_import_after_another_job_ran(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    monkeypatch.setattr(api, "_watched_folders", lambda: pytest.fail("the card reads two counts, not the folders' answer"))
    done = api.import_status()
    assert (done["state"], done["state_text"], done["mark_tone"]) == ("done", "Imported 3 files.", "good")
    assert wait_job(api, rec, api.hide(["t2"], True)).ok  # another write job replaces `Jobs.current`
    assert api._jobs.current.kind != "import"
    assert api.import_status() == done


def test_a_stopped_import_says_so_offers_continue_and_ends_done_after_it(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    fakes.on_probe = lambda n: api.stop() if n == 2 else None
    assert not wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    stopped = api.import_status()
    assert (stopped["state"], stopped["waiting"], stopped["can_continue"], stopped["tone"]) == ("stopped", 3, True, "default")
    assert stopped["state_text"] == "Import stopped with 3 files to go. It carries on where it stopped."
    fakes.on_probe = None
    assert wait_job(api, rec, api.start_import()).ok
    again = api.import_status()
    assert (again["state"], again["state_text"], again["can_continue"]) == ("done", "Imported 3 files.", False)


def test_an_import_another_process_runs_shows_as_running_with_its_progress(lib):
    from discjockey.hub import registry
    paths, folder, fakes = lib
    api, _ = make_api(paths)
    files = registry.Registry(paths.support).create("import", "import run", {}, "terminal", {"music": str(paths.root)})
    files.update(method="start_import", library_lock=True, status="running",
                 progress={"step": "tags", "done": 340, "total": 1500, "line": "340 of 1500"})
    files.flush()
    try:
        seen = api.import_status()
        assert (seen["state"], seen["phase"], seen["state_text"]) == ("running", "tags", "Reading tags · 340 of 1,500")
        assert round(seen["share"], 3) == 0.227 and seen["can_continue"] is False
        assert (seen["job_id"], seen["stopping"]) == (files.id, False)
        files.update(progress={"step": None, "done": None, "total": None, "line": None})  # no progress yet: it looks for files
        files.flush()
        assert api.import_status()["state_text"] == "Looking for music files"
        assert api.stop(files.id)["stopped"] is True  # its stop file: the import ends after its current step
        files.update(status="stopping")
        files.flush()
        again = api.import_status()
        assert (again["state"], again["job_id"], again["stopping"]) == ("running", files.id, True)
    finally:
        files.release_claim()


def test_a_drive_that_came_back_leaves_files_waiting_without_a_stop(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET import_state = 'new' WHERE import_state = 'done'")  # files the import has not read yet
    waiting = api.import_status()
    assert (waiting["can_continue"], waiting["state"], waiting["waiting"] > 0) == (True, "done", True)


def import_jobs(rec):
    return [e for e in rec.events if isinstance(e, jobs.JobStarted) and e.kind == "import"]


def wait_idle(api):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and (api._jobs.current is None or not api._jobs.current.done.is_set()):
        time.sleep(0.01)


def test_the_import_starts_by_itself_after_the_opening_scan_when_files_wait(lib):
    paths, folder, fakes = lib
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, folder, datetime(2026, 10, 20))
    api, rec = make_api(paths)
    api._first_read()  # what the app does when it opens: no page is involved
    wait_idle(api)
    started = import_jobs(rec)
    assert len(started) == 1
    done = rec.finished(started[0].job_id)
    assert done is not None and done.ok and done.result["files"] == 3
    assert len(own_songs(paths)) == 3
    assert api.refresh(auto=True)["kind"] == "refused"  # the Sync page's own try finds the read done
    assert len(import_jobs(rec)) == 1


def test_the_automatic_import_does_not_wait_for_the_playlists_to_be_read(lib, monkeypatch):
    paths, folder, fakes = lib
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, folder, datetime(2026, 10, 20))
    gate, real = threading.Event(), spotify.fetch_playlist

    def slow(session, line):
        gate.wait(10)
        return real(session, line)

    monkeypatch.setattr(spotify, "fetch_playlist", slow)
    api, rec = make_api(paths)
    try:
        api._first_read()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not import_jobs(rec):
            time.sleep(0.01)
        assert len(import_jobs(rec)) == 1  # started while the read still waits on the network
    finally:
        gate.set()
    wait_idle(api)
    assert len(own_songs(paths)) == 3


def test_the_automatic_import_starts_without_spotify_set_up(lib, monkeypatch):
    paths, folder, fakes = lib
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, folder, datetime(2026, 10, 20))
    monkeypatch.setattr(spotify, "load_session", lambda p: (_ for _ in ()).throw(
        spotify.SourceError("Spotify isn't connected.", "not_set_up", "spotify")))
    monkeypatch.setattr(spotify, "login_state", lambda p: spotify.LoginState("missing", "Spotify isn't connected."))
    api, rec = make_api(paths)
    api._first_read()
    wait_idle(api)
    started = import_jobs(rec)
    assert len(started) == 1 and rec.finished(started[0].job_id).ok
    assert len(own_songs(paths)) == 3


def test_it_does_not_start_when_nothing_waits_or_for_a_read_the_user_asked_for(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    refreshed(api, rec)
    api._auto_import()  # no watched folder
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, folder, datetime(2026, 10, 20))
    wait_job(api, rec, api.refresh())  # "Read playlists" is not the window opening
    assert not [e for e in rec.events if isinstance(e, jobs.JobStarted) and e.kind == "import"]
    assert importer.files_waiting(paths) == 3  # the read's scan found them: they wait for Continue import


def test_a_stop_holds_the_automatic_start_for_the_session(lib):
    paths, folder, fakes = lib
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, folder, datetime(2026, 10, 20))
    api, rec = make_api(paths)
    refreshed(api, rec)
    fakes.on_probe = lambda n: api.stop() if n == 1 else None
    api._auto_import()
    first = api._jobs.current
    assert first.done.wait(10) and rec.finished(first.id).problem == "stopped"
    fakes.on_probe = None
    api._auto_import()
    api._auto_import()
    assert len([e for e in rec.events if isinstance(e, jobs.JobStarted) and e.kind == "import"]) == 1
    assert api.watched_folders()["stopped"] is True
    with db.connect(paths.db_file, read_only=True) as conn:
        assert db.import_stopped_at(conn) is not None  # kept in library.db, not in this window
    other, other_rec = make_api(paths)  # another window or process: it sees the stop and does not start the import
    refreshed(other, other_rec)
    assert other.watched_folders()["stopped"] is True
    other._auto_import()
    assert not [e for e in other_rec.events if isinstance(e, jobs.JobStarted) and e.kind == "import"]
    assert wait_job(api, rec, api.start_import()).ok  # Continue import still works, and lets it start by itself again
    assert api.watched_folders()["stopped"] is False and other.watched_folders()["stopped"] is False
    with db.connect(paths.db_file, read_only=True) as conn:
        assert db.import_stopped_at(conn) is None


def test_the_import_links_the_playlists_and_asks_what_is_plausible(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    refreshed(api, rec)  # the window's read: t4 "AEIOU" by Pegassi is new
    fakes.tags["Example Artist - Song 1.aiff"] = {"artist": "Other Artist", "title": "AEIOU"}
    fakes.seconds["Example Artist - Song 1.aiff"] = 180.0  # the playlist song's length
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert f.ok and f.result["link_note"] is None
    todo = api.todo()
    assert todo["chips"]["same_song"] == 1
    item = next(g for g in todo["groups"] if g["key"] == "same_song")["items"][0]
    assert item["track_id"] == "t4" and item["pair"]["own_key"] == "local:1" and item["pair"]["why"] == "artist"
    assert item["detail"] == "Same title, different artist"
    preview = api.sync_preview()
    assert preview["waiting_answers"] == 1
    assert "t4" not in [a["track_id"] for g in preview["groups"] for a in g["actions"]]  # held until the answer (D4)


def test_answering_yes_links_the_file_and_no_releases_the_download(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    refreshed(api, rec)
    fakes.tags["Example Artist - Song 1.aiff"] = {"artist": "Other Artist", "title": "AEIOU"}
    fakes.tags["Example Artist - Song 2.aiff"] = {"artist": "Other Artist", "title": "non stop"}
    fakes.seconds.update({"Example Artist - Song 1.aiff": 180.0, "Example Artist - Song 2.aiff": 180.0})
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    pairs = {i["track_id"]: i["pair"] for g in api.todo()["groups"] if g["key"] == "same_song" for i in g["items"]}
    assert set(pairs) == {"t4", "t5"}
    yes = wait_job(api, rec, api.answer_same_song("t4", pairs["t4"]["own_key"], True))
    assert (yes.ok, yes.kind, yes.result) == (True, "answer", {})
    no = wait_job(api, rec, api.answer_same_song("t5", pairs["t5"]["own_key"], False))
    assert no.ok
    planned = api._plan().plan.state["tracks"]  # the next plan: saved by the next sync or import
    linked = planned[pairs["t4"]["own_key"]]  # "Yes": the file's own song is the playlist song now
    assert (linked["aliases"], linked["in_playlists"]) == (["t4"], True)
    assert linked["path"].endswith("Example Artist - Song 1.aiff")
    assert planned[pairs["t5"]["own_key"]]["in_playlists"] is False  # "No": still only a file of the user's
    assert api.todo()["chips"]["same_song"] == 0 and api.sync_preview()["waiting_answers"] == 0
    wanted = [a["track_id"] for g in api.sync_preview()["groups"] for a in g["actions"]]
    assert "t5" in wanted and "t4" not in wanted  # "No, keep them apart" releases the download


def test_an_answer_the_records_cannot_take_fails_in_plain_words(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    bad = wait_job(api, rec, api.answer_same_song("local:1", "local:2", True))  # an own song is no playlist song
    assert (bad.ok, bad.problem) == (False, "changed") and "nothing to answer" in bad.message
    for args in ((1, "local:1", True), ("t4", "local:1", "yes"), ("t4", None, True)):
        a = api.answer_same_song(*args)
        assert (a["ok"], a["kind"]) == (False, "refused")
    for call in (lambda: api.keep_duplicates("not a group", []), lambda: api.keep_duplicates(5, []),
                 lambda: api.keep_duplicates("dup:1-2", "x"), lambda: api.keep_duplicates("dup:1-2", [1]),
                 lambda: api.keep_file("dup:1-2", "x", []), lambda: api.keep_file("nope", 1, []),
                 lambda: api.keep_file("dup:1-2", 1, None), lambda: api.keep_file("dup:1-2", True, [])):
        assert call()["kind"] == "refused"


def copies(paths, tmp_path, fakes, n=3):
    """n copies of one file in a watched folder (the same audio), imported."""
    folder = tmp_path / "outside" / "Copies"
    folder.mkdir(parents=True)
    for i in range(1, n + 1):
        (folder / f"Example Artist - Copy {i}.aiff").write_bytes(b"the very same audio" * 50)
    return folder


def test_a_group_of_copies_is_one_duplicate_item_and_keep_all_answers_the_whole_group(lib, tmp_path):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(copies(paths, tmp_path, fakes, 3))))
    group = next(g for g in api.todo()["groups"] if g["key"] == "duplicate")
    item = group["items"][0]
    assert item["detail"] == "The same audio in 3 files" and item["pair"]["why"] == "same_audio"
    assert [f["quality"] for f in item["pair"]["files"]] == ["lossless"] * 3
    gid = item["pair"]["group_id"]
    before = api.sidebar()["todo"]
    shown = [f["path"] for f in item["pair"]["files"]]
    wrong = wait_job(api, rec, api.keep_duplicates(gid, shown[:2]))  # not the files the card showed
    assert (wrong.ok, wrong.problem) == (False, "changed") and api.todo()["chips"]["duplicate"] == 1
    done = wait_job(api, rec, api.keep_duplicates(gid, shown))
    assert (done.ok, done.kind) == (True, "answer")
    assert api.todo()["chips"]["duplicate"] == 0 and api.sidebar()["todo"] == before - 1  # one answer, all three


def test_keeping_one_file_of_a_duplicate_moves_the_other_to_superseded(lib, tmp_path):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    copy_dir = copies(paths, tmp_path, fakes, 2)
    wait_job(api, rec, api.add_watched_folder(str(copy_dir)))
    pair = next(i for g in api.todo()["groups"] if g["key"] == "duplicate" for i in g["items"])["pair"]
    kept, moving = pair["files"]
    shown = [f["path"] for f in pair["files"]]
    other = wait_job(api, rec, api.keep_file(pair["group_id"], kept["file_id"], [shown[0], "/x/else.aiff"]))
    assert (other.ok, other.problem) == (False, "changed") and Path(moving["path"]).is_file()
    done = wait_job(api, rec, api.keep_file(pair["group_id"], kept["file_id"], shown))
    assert (done.ok, done.kind) == (True, "supersede")
    assert done.result["recovered"] == [] and [r["section"] for r in done.result["results"]] == ["replaced"]
    moved_to = paths.root / done.result["results"][0]["path"]
    assert moved_to.is_file() and not Path(moving["path"]).exists()  # moved, never deleted
    assert done.message == f"Moved to {done.result['results'][0]['path']}."
    assert done.result["results"][0]["track_id"] == moving["song_key"]
    assert done.result["kept_track"] == kept["song_key"] and Path(kept["path"]).is_file()
    assert api.todo()["chips"]["duplicate"] == 0
    stale = api.keep_file(pair["group_id"], kept["file_id"], shown)
    assert wait_job(api, rec, stale).problem == "changed"


def test_keeping_one_file_of_three_is_one_job_that_moves_the_other_two(lib, tmp_path):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(copies(paths, tmp_path, fakes, 3))))
    pair = next(i for g in api.todo()["groups"] if g["key"] == "duplicate" for i in g["items"])["pair"]
    kept = pair["files"][1]
    started = len(rec.events)
    done = wait_job(api, rec, api.keep_file(pair["group_id"], kept["file_id"], [f["path"] for f in pair["files"]]))
    assert done.ok and done.message == "Moved 2 files to Superseded/."
    assert len([e for e in rec.events[started:] if isinstance(e, jobs.JobStarted)]) == 1
    assert sorted(r["track_id"] for r in done.result["results"]) == sorted(
        f["song_key"] for f in pair["files"] if f is not kept)
    assert all((paths.root / r["path"]).is_file() for r in done.result["results"])
    assert done.result["kept_track"] == kept["song_key"] and Path(kept["path"]).is_file()
    assert [Path(f["path"]).exists() for f in pair["files"]] == [False, True, False]
    assert api.todo()["chips"]["duplicate"] == 0


def test_a_refused_move_of_keep_file_fails_the_job_with_the_files_moved_so_far(lib, tmp_path, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(copies(paths, tmp_path, fakes, 3))))
    pair = next(i for g in api.todo()["groups"] if g["key"] == "duplicate" for i in g["items"])["pair"]
    kept = pair["files"][2]
    real, calls = library.move_path, []

    def second_refused(*a, **kw):
        calls.append(a)
        if len(calls) == 2:
            raise PermissionError(13, "Permission denied")
        return real(*a, **kw)
    monkeypatch.setattr(library, "move_path", second_refused)
    done = wait_job(api, rec, api.keep_file(pair["group_id"], kept["file_id"], [f["path"] for f in pair["files"]]))
    assert (done.ok, done.problem) == (False, "failed") and done.message.startswith(
        "Moved 1 of 2 files to Superseded/, then stopped.")
    assert len(done.result["results"]) == 1 and done.result["kept_track"] is None
    assert (paths.root / done.result["results"][0]["path"]).is_file()
    assert [Path(f["path"]).exists() for f in pair["files"]] == [False, True, True]


def test_an_unexpected_error_between_the_moves_of_keep_file_still_lists_what_moved(lib, tmp_path, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(copies(paths, tmp_path, fakes, 3))))
    pair = next(i for g in api.todo()["groups"] if g["key"] == "duplicate" for i in g["items"])["pair"]
    kept = pair["files"][2]
    real, calls = report_mod.write_not_lossless, []

    def second_crashes(*a, **kw):
        calls.append(a)
        if len(calls) == 2:
            raise OSError(5, "Input/output error")
        return real(*a, **kw)
    monkeypatch.setattr(report_mod, "write_not_lossless", second_crashes)
    done = wait_job(api, rec, api.keep_file(pair["group_id"], kept["file_id"], [f["path"] for f in pair["files"]]))
    assert not done.ok and done.problem == "crashed"
    # both moved files are listed: the first, and the second whose report write failed after it had moved
    assert len(done.result["results"]) == 2 and done.result["kept_track"] is None
    assert all((paths.root / r["path"]).is_file() for r in done.result["results"])
    assert [Path(f["path"]).exists() for f in pair["files"]] == [False, False, True]


def test_supersede_duplicate_is_no_bridge_method_any_more(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    assert not hasattr(api, "supersede_duplicate") and callable(api.keep_file)


# --- the command line's questions and duplicates (issue 39 V4.5): ids, resolvers and the checks before the job ---

@pytest.fixture
def own(lib):
    """A CliApi over the library with a stored read (t4 "AEIOU" is asked about) and the import's two groups
    (`own_questions`): the api, its recorder, the paths and the question's and the group's pairs."""
    paths, folder, fakes = lib
    api, rec = make_api(paths, api_class=CliApi)
    refreshed(api, rec)
    pairs = own_questions(paths, fakes)
    return api, rec, paths, pairs


def log_lines(paths) -> list[str]:
    return paths.operations_log.read_text().splitlines() if paths.operations_log.exists() else []


def records_of(paths):
    with db.connect(paths.db_file, read_only=True) as conn:
        return db.decisions(conn), [tuple(r) for r in conn.execute("SELECT id, path FROM files ORDER BY id")]


def test_the_two_groups_carry_the_ids_the_command_line_takes(own):
    api, rec, paths, pairs = own
    question, group = pairs["question"], pairs["group"]
    assert (question["song_key"], question["own_key"]) == ("t4", "local:3")  # Copy 1, Copy 2, then Song 1
    assert question["id"] == "same:t4~local:3"
    assert question["file"]["id"] == f"file:{question['file']['file_id']}"
    assert group["group_id"].startswith("dup:")
    assert [f["id"] for f in group["files"]] == [f"file:{f['file_id']}" for f in group["files"]]
    assert group["group_id"] == "dup:" + "-".join(str(f["file_id"]) for f in group["files"])
    todo = api.todo()
    items = {g["key"]: g["items"] for g in todo["groups"]}
    assert items["same_song"][0]["pair"]["id"] == question["id"]
    assert items["duplicate"][0]["pair"]["files"][0]["id"] == group["files"][0]["id"]


def test_the_resolvers_of_questions_and_groups(own):
    api, rec, paths, pairs = own
    group = pairs["group"]
    shown = [f["path"] for f in group["files"]]
    assert api.resolve("question", ["same:t4~local:3"])["resolved"] == [{"song_key": "t4", "own_key": "local:3"}]
    assert api.resolve("question", ["same:qobuz:9~x~local:2"])["resolved"] == [
        {"song_key": "qobuz:9~x", "own_key": "local:2"}]
    assert api.resolve("duplicate", [group["group_id"]])["resolved"] == [
        {"group_id": group["group_id"], "paths": shown}]
    ids = [f["file_id"] for f in group["files"]]
    reversed_id = "dup:" + "-".join(str(i) for i in reversed(ids))
    assert api.resolve("duplicate", [reversed_id])["resolved"][0]["group_id"] == group["group_id"]  # normalised
    assert api.resolve("duplicate", ["dup:90-91"])["resolved"] == [{"group_id": "dup:90-91", "paths": []}]  # none there
    assert api.resolve("file", ["file:4"])["resolved"] == [4]
    for kind, text, reason in (("file", "4", "unknown_id"), ("file", "/a/b.aiff", "unknown_id"),
                               ("file", "dup:3-5", "bad_id_kind"), ("duplicate", "dup:3", "unknown_id"),
                               ("duplicate", "file:3", "bad_id_kind"), ("question", "same:t4", "unknown_id")):
        bad = api.resolve(kind, [text])
        assert (bad["ok"], bad["kind"], bad["reason"]) == (False, "bad_args", reason), (kind, text)
    assert api.resolve("same_answer", ["Yes", "no", " NO "])["resolved"] == [True, False, False]
    bad = api.resolve("same_answer", ["maybe"])
    assert (bad["kind"], bad["reason"], bad["message"]) == ("bad_args", "usage",
                                                           engine_words.BAD_SAME_ANSWER.format(text="maybe"))


def test_a_group_with_no_records_resolves_to_no_paths(tmp_path, monkeypatch):
    paths = music_root(tmp_path)
    api, rec = make_api(paths, api_class=CliApi)
    paths.db_file.unlink(missing_ok=True)  # attaching made an empty one
    assert api.resolve("duplicate", ["dup:3-5"])["resolved"] == [{"group_id": "dup:3-5", "paths": []}]


def test_question_open_is_the_rule_of_the_item_and_of_the_songs_held_for_it(own):
    from discjockey.hub import views
    api, rec, paths, pairs = own
    q = api._plan().plan.questions[0]
    state = api._state()
    assert views.question_open(q, state) is True
    assert views._question_item(q, state, None, None) is not None
    assert views.decided_songs(state, [q], [], {}, set(), None, {}) == {q.own_key}
    gone = {**state, "tracks": {k: e for k, e in state["tracks"].items() if k != q.own_key}}
    assert views.question_open(q, gone) is False
    assert views._question_item(q, gone, None, None) is None
    assert views.decided_songs(gone, [q], [], {}, set(), None, {}) == set()
    pathless = {**state, "tracks": {**state["tracks"], q.own_key: {**state["tracks"][q.own_key], "path": None}}}
    assert views.question_open(q, pathless) is False


def test_the_check_before_the_answer_changes_nothing_and_the_job_answers_once(own):
    api, rec, paths, pairs = own
    before = (records_of(paths), log_lines(paths), len(rec.events))
    assert api.prejob_answer_same_song("t4", "local:3", True) == {"ok": True}
    assert (records_of(paths), log_lines(paths), len(rec.events)) == before  # nothing written, no job
    first = wait_job(api, rec, api.answer_same_song("t4", "local:3", True))
    assert first.ok and first.message == engine_words.SAME_ANSWERED[True]
    answered = records_of(paths)
    assert answered[0]["same_song"] == [["t4", "local:3", "same"]]
    gone = api.prejob_answer_same_song("t4", "local:3", False)
    assert (gone["ok"], gone["kind"], gone["outcome"], gone["message"]) == (
        False, "changed", "refused", engine_words.QUESTION_GONE)
    assert [n["run"] for n in gone["next"]] == ["question list"]
    second = wait_job(api, rec, api.answer_same_song("t4", "local:3", False))  # the window's call, a click too late
    assert (second.ok, second.problem, second.message) == (False, "changed", engine_words.QUESTION_GONE)
    assert records_of(paths) == answered  # the first answer stays


def test_the_no_answer_has_its_own_words(own):
    api, rec, paths, pairs = own
    done = wait_job(api, rec, api.answer_same_song("t4", "local:3", False))
    assert done.ok and done.message == engine_words.SAME_ANSWERED[False]


def test_a_pair_that_is_not_a_question_is_refused_before_a_job(own):
    api, rec, paths, pairs = own
    before = (records_of(paths), len(rec.events))
    own_song = api.prejob_answer_same_song("local:1", "local:2", True)  # an own song as the playlist song
    assert (own_song["kind"], own_song["message"]) == ("changed", "That song isn't in your playlists any more, so there is nothing to answer.")
    unasked = api.prejob_answer_same_song("t5", "local:3", True)  # a playlist song nobody asked about
    assert (unasked["kind"], unasked["message"]) == ("changed", engine_words.QUESTION_GONE)
    assert api.prejob_answer_same_song("t4", "local:9", True)["kind"] == "changed"  # no such file of yours
    for args in ((1, "local:3", True), ("t4", None, True), ("t4", "local:3", "yes"), ("t4", "t5", True)):
        assert api.prejob_answer_same_song(*args)["kind"] == "refused", args
    assert (records_of(paths), len(rec.events)) == before


def test_the_checks_before_keep_file_and_keep_all(own):
    api, rec, paths, pairs = own
    group = pairs["group"]
    gid, shown = group["group_id"], [f["path"] for f in group["files"]]
    first, second = (f["file_id"] for f in group["files"])
    lines, records = log_lines(paths), records_of(paths)
    assert api.prejob_keep_file(gid, first, shown) == {"ok": True}
    assert api.prejob_keep_duplicates(gid, shown) == {"ok": True}
    stranger = api.prejob_keep_file(gid, 99, shown)  # a file that is not of the group
    assert (stranger["ok"], stranger["kind"], stranger["reason"], stranger["message"]) == (
        False, "bad_args", "unknown_id", engine_words.NOT_IN_GROUP.format(file="file:99", group=gid))
    assert [n["run"] for n in stranger["next"]] == ["duplicate list"]
    for bad in (api.prejob_keep_file(gid, True, shown), api.prejob_keep_file(gid, None, shown),
                api.prejob_keep_file("nope", 1, shown), api.prejob_keep_duplicates(gid, "x"),
                api.prejob_keep_duplicates(5, shown)):
        assert bad["kind"] == "refused"
    other = api.prejob_keep_file(gid, first, [shown[0], "/x/else.aiff"])  # not the files the card showed
    assert (other["kind"], other["outcome"], other["message"]) == ("changed", "refused", engine_words.GROUP_CHANGED)
    assert [n["run"] for n in other["next"]] == ["duplicate list"]
    Path(group["files"][1]["path"]).unlink()  # a file of the group is gone: the records know after the next scan
    wait_job(api, rec, api.rescan_library())
    lines, records = log_lines(paths), records_of(paths)
    gone = api.prejob_keep_duplicates(gid, shown)
    assert (gone["kind"], gone["message"]) == ("changed", engine_words.GROUP_CHANGED)
    assert (log_lines(paths), records_of(paths)) == (lines, records)  # nothing logged, nothing recorded
    assert not [e for e in rec.events if isinstance(e, jobs.JobStarted) and e.kind in ("supersede", "answer")]  # no job


def test_a_group_answered_keep_all_is_changed_for_both_checks(own):
    api, rec, paths, pairs = own
    group = pairs["group"]
    gid, shown = group["group_id"], [f["path"] for f in group["files"]]
    done = wait_job(api, rec, api.keep_duplicates(gid, shown))
    assert done.ok and done.message == engine_words.KEPT_ALL
    for gone in (api.prejob_keep_duplicates(gid, shown), api.prejob_keep_file(gid, group["files"][0]["file_id"], shown),
                 api.keep_preview(gid, shown, group["files"][0]["file_id"])):
        assert (gone["kind"], gone["message"]) == ("changed", engine_words.GROUP_CHANGED)


def test_the_preview_names_where_keep_file_then_puts_each_file(own):
    api, rec, paths, pairs = own
    group = pairs["group"]
    gid, shown = group["group_id"], [f["path"] for f in group["files"]]
    kept = group["files"][1]["file_id"]
    lines, records = log_lines(paths), records_of(paths)
    preview = api.keep_preview(gid, shown, kept)
    assert preview["ok"] and (preview["group_id"], preview["keep"]) == (gid, api_mod.fmt_id("file", kept))
    assert [m["id"] for m in preview["moves"]] == [f["id"] for f in group["files"] if f["file_id"] != kept]
    assert [m["from_path"] for m in preview["moves"]] == [group["files"][0]["path"]]
    assert preview["words"] == engine_words.KEEP_DRY_ONE + " " + engine_words.KEEP_NO_UNDO
    assert (log_lines(paths), records_of(paths)) == (lines, records) and Path(shown[0]).is_file()  # nothing moved
    done = wait_job(api, rec, api.keep_file(gid, kept, shown))
    assert done.ok and [m["to"] for m in preview["moves"]] == [r["path"] for r in done.result["results"]]


def test_the_preview_of_three_files_names_what_the_moves_then_give(lib, tmp_path):
    paths, folder, fakes = lib
    api, rec = make_api(paths, api_class=CliApi)
    pair = None
    wait_job(api, rec, api.add_watched_folder(str(copies(paths, tmp_path, fakes, 3))))
    pair = next(i for g in api.todo()["groups"] if g["key"] == "duplicate" for i in g["items"])["pair"]
    shown = [f["path"] for f in pair["files"]]
    kept = pair["files"][2]["file_id"]
    preview = api.keep_preview(pair["group_id"], shown, kept)
    assert preview["words"] == engine_words.KEEP_DRY.format(n=2) + " " + engine_words.KEEP_NO_UNDO
    assert len({m["to"] for m in preview["moves"]}) == 2  # two names of one folder: the second finds the first taken
    done = wait_job(api, rec, api.keep_file(pair["group_id"], kept, shown))
    assert done.ok and [m["to"] for m in preview["moves"]] == [r["path"] for r in done.result["results"]]


def test_the_preview_of_keep_all_moves_nothing(own):
    api, rec, paths, pairs = own
    group = pairs["group"]
    preview = api.keep_preview(group["group_id"], [f["path"] for f in group["files"]])
    assert (preview["keep"], preview["moves"], preview["words"]) == (None, [], engine_words.KEEP_ALL_DRY)
    assert api.result_words("keep_preview", preview) == {"ok": True, "message": preview["words"]}
    stranger = api.keep_preview(group["group_id"], [f["path"] for f in group["files"]], 99)
    assert (stranger["kind"], stranger["reason"]) == ("bad_args", "unknown_id")


def test_the_methods_of_the_two_groups_need_a_music_folder(tmp_path):
    import hub_helpers
    api = CliApi(tmp_path / "support", hub_helpers.Recorder(), hub_helpers.services())  # no music folder chosen
    hub_helpers._MADE.append(api)
    for call in (lambda: api.prejob_answer_same_song("t4", "local:1", True),
                 lambda: api.prejob_keep_file("dup:1-2", 1, []), lambda: api.prejob_keep_duplicates("dup:1-2", []),
                 lambda: api.keep_preview("dup:1-2", [])):
        assert call()["kind"] == "no_library"



def test_removing_a_folder_forgets_its_files_and_reports_what_downloads_again(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    fid = next(r["id"] for r in api.watched_folders()["folders"] if r["kind"] == "import")
    preview = api.removal_preview(fid)
    assert (preview["name"], preview["files"], preview["redownload"]) == ("Music", 3, 0)
    done = wait_job(api, rec, api.remove_watched_folder(fid))
    assert (done.ok, done.kind, done.result) == (True, "folders", {"name": "Music", "files": 3, "redownload": 0})
    assert [r["kind"] for r in api.watched_folders()["folders"]] == ["library"]
    assert not own_songs(paths) and all(p.is_file() for p in folder.iterdir())  # the files stay where they are
    for bad in (fid, 0, "x", True, None):
        assert api.remove_watched_folder(bad)["kind"] == "refused"
        assert api.removal_preview(bad)["kind"] == "refused"


def test_removing_the_folder_of_a_playlist_songs_only_file_makes_it_download_again(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    refreshed(api, rec)
    # t3 "Gone Track" by Some Artist has no file: this one is certainly it (same names, same length), so the import links it
    fakes.tags["Example Artist - Song 1.aiff"] = {"artist": "Some Artist", "title": "Gone Track"}
    fakes.seconds["Example Artist - Song 1.aiff"] = 180.0
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert load_state(paths)["tracks"]["t3"]["path"].endswith("Example Artist - Song 1.aiff")
    assert api.todo()["chips"]["same_song"] == 0 and "local:1" not in load_state(paths)["tracks"]
    fid = next(r["id"] for r in api.watched_folders()["folders"] if r["kind"] == "import")
    preview = api.removal_preview(fid)
    assert (preview["ok"], preview["name"], preview["files"], preview["redownload"]) == (True, "Music", 3, 1)
    assert preview["confirm"]["body"] == ("Discjockey forgets its 3 files. The files stay where they are. 1 song from your "
                                          "playlists had its only copy there. It will be downloaded again at the next sync.")
    done = wait_job(api, rec, api.remove_watched_folder(fid))
    assert done.result == {"name": "Music", "files": 3, "redownload": 1}
    assert load_state(paths)["tracks"]["t3"]["path"] is None
    wanted = [(a["kind"], a["track_id"]) for g in api.sync_preview()["groups"] for a in g["actions"]]
    assert ("acquire", "t3") in wanted  # the preview was planned again at once


def test_continue_import_clears_the_stop_before_the_job_can_be_stopped_again(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    with db.connect(paths.db_file) as conn:
        db.set_import_stopped(conn, datetime(2026, 11, 20, 9, 30, 0))
        before = db.import_stopped_at(conn)
    seen = []
    real = api._jobs.start

    def start(kind, work, *a, **kw):
        seen.append(api.watched_folders()["stopped"])
        raise jobs.Busy("busy", "busy")

    monkeypatch.setattr(api._jobs, "start", start)
    assert api.start_import()["kind"] == "busy"
    assert seen == [False]  # cleared before the job could stop itself again
    assert api.watched_folders()["stopped"] is True  # a refused start leaves the stop as it was
    with db.connect(paths.db_file, read_only=True) as conn:
        assert db.import_stopped_at(conn) == before  # the very time that was stored
    monkeypatch.setattr(api._jobs, "start", real)


def test_a_refused_start_whose_put_back_of_the_stop_fails_still_raises_the_start_error(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    with db.connect(paths.db_file) as conn:
        db.set_import_stopped(conn, datetime(2026, 11, 20, 9, 30, 0))
    real = api._store_import_stopped

    def store(at):
        if at is not None:  # clearing works, putting the stop back does not
            raise OSError(5, "Input/output error")
        real(at)

    def start(kind, work, *a, **kw):
        raise jobs.Busy("busy", "busy")
    monkeypatch.setattr(api._jobs, "start", start)
    monkeypatch.setattr(api, "_store_import_stopped", store)
    assert api.start_import()["kind"] == "busy"  # the Busy, not the OSError of the put-back


def test_a_stop_that_cannot_be_written_still_ends_the_import_stopped(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    real = spotify.fetch_playlist

    def stopping(session, line):
        api.stop()
        return real(session, line)

    def cannot_write(write):
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(spotify, "fetch_playlist", stopping)
    monkeypatch.setattr(api, "_brief_write", cannot_write)
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert (f.ok, f.problem, f.kind) == (False, "stopped", "import")  # logged, the job still ends as stopped
    assert f.result["stopped"] is True
    assert api.watched_folders()["stopped"] is False  # nothing was stored: the import starts by itself next window


def test_an_import_folders_file_plays_through_its_file_id(lib):
    from discjockey.hub.media import MediaServer
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    api._media = MediaServer(paths)
    api._media.bind(paths, api._file_path)  # what _attach does for the app's server
    with db.connect(paths.db_file) as conn:
        ids = {rel: i for i, rel in conn.execute("SELECT id, path FROM files WHERE folder = 2")}
    one = ids["Example Artist - Song 1.aiff"]
    entry = {"path": str(folder / "Example Artist - Song 1.aiff"), "file_id": one}
    url = api._audio("local:1", entry)
    assert url is not None and f"/file/{one}?v=" in url
    assert api._audio("local:1", {**entry, "file_id": 999}) is None  # not a row of the records
    assert api._audio("local:1", {"path": entry["path"]}) is None
    outside = folder.parent / "secret.aiff"
    outside.write_bytes(b"secret")
    (folder / "escape.aiff").symlink_to(outside)
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET path = 'escape.aiff' WHERE id = ?", (ids["Example Artist - Song 2.aiff"],))
    assert api._file_path(ids["Example Artist - Song 2.aiff"]) is None  # a link leading out of the folder
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET online = 0 WHERE id = ?", (one,))
    assert api._file_path(one) is None and api._audio("local:1", entry) is None  # its drive is offline
    assert api._file_path(ids["Example Artist - Song 3.aiff"]) == (folder / "Example Artist - Song 3.aiff").resolve()



def test_a_stop_while_the_import_reads_the_playlists_to_link_ends_it_stopped(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)  # no read yet: the link phase reads the playlists itself
    real = spotify.fetch_playlist

    def stopping(session, line):
        api.stop()
        return real(session, line)

    monkeypatch.setattr(spotify, "fetch_playlist", stopping)
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert (f.ok, f.problem, f.kind) == (False, "stopped", "import")
    assert f.result["stopped"] is True and f.message.startswith("Import stopped with")
    with db.connect(paths.db_file, read_only=True) as conn:
        assert db.import_stopped_at(conn) is not None  # no automatic start again; Continue import is offered
    assert api.watched_folders()["stopped"] is True



def test_the_plan_after_a_stopped_or_failed_import_shows_the_files_it_imported(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    refreshed(api, rec)  # the window's read: the plan exists
    derived = derivations(monkeypatch)
    fakes.on_probe = lambda n: api.stop() if n == 2 else None
    f = wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert f.problem == "stopped"
    imported = own_songs(paths)
    assert imported and set(imported) <= set(api._plan().state["tracks"])  # the files imported before the stop show
    fakes.on_probe = None

    def broken(*a, **kw):
        raise RuntimeError("the disk went away")

    monkeypatch.setattr(importer, "run_import", broken)
    f = wait_job(api, rec, api.start_import())
    assert (f.ok, f.problem) == (False, "crashed") and derived  # derived again from the records as they are


def test_a_folder_refused_inside_the_job_shows_the_w5_words():
    refused = db.FolderRefused("watched", "/Volumes/Example/Music/Inside", "/Volumes/Example/Music")
    assert jobs.problem_of(refused) == ("refused", "This is inside Music, which Discjockey watches already.")
    assert jobs.problem_of(db.FolderRefused("holds_music", "/Volumes/Example"))[1].startswith("This folder holds your")
    assert jobs.problem_of(ValueError("plain"))[1] == "plain"



def test_the_sidebar_counts_duplicate_groups_without_loading_their_files(lib, monkeypatch):
    import shutil
    paths, folder, fakes = lib
    shutil.copy(folder / "Example Artist - Song 1.aiff", folder / "Example Artist - Song 1 copy.aiff")
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    with db.connect(paths.db_file) as conn:
        assert len(db.duplicate_groups(conn)) == 1
    real, loaded = db.group_files, []
    monkeypatch.setattr(db, "group_files", lambda conn, gid: loaded.append(gid) or real(conn, gid))
    total = api.todo()["chips"]
    assert total["duplicate"] == 1 and len(loaded) == 1  # the page lists the group, so it loads its files
    loaded.clear()
    assert api.sidebar()["todo"] == total["all"] and loaded == []


def test_track_waits_for_the_duplicate_group_to_do_lists_and_for_none_while_its_drive_is_away(lib):
    import shutil
    paths, folder, fakes = lib
    shutil.copy(folder / "Example Artist - Song 1.aiff", folder / "Example Artist - Song 1 copy.aiff")
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    listed = next(g for g in api.todo("all", True)["groups"] if g["key"] == "duplicate")["items"]
    assert len(listed) == 1
    for side in listed[0]["pair"]["files"]:
        assert api.track(side["song_key"])["track"]["decision"] == {
            "kind": "duplicate", "item_id": listed[0]["track_id"], "item": listed[0]}
    assert api.track("t1")["track"]["decision"] is None  # in no group
    folder.rename(folder.with_name("Music (ejected)"))  # no scan has run: the rows still say online
    assert api.track(side["song_key"])["track"]["decision"] is None


def test_a_duplicate_group_in_a_folder_that_just_went_away_leaves_the_list_and_every_count(lib):
    import shutil
    paths, folder, fakes = lib
    shutil.copy(folder / "Example Artist - Song 1.aiff", folder / "Example Artist - Song 1 copy.aiff")
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.add_watched_folder(str(folder))).ok
    here = api.todo()["chips"]
    assert here["duplicate"] == 1 and api.sidebar()["todo"] == here["all"]
    gone = folder.with_name("Music (ejected)")
    folder.rename(gone)  # no scan has run: the rows still say online
    with db.connect(paths.db_file) as conn:
        assert len(db.duplicate_groups(conn)) == 1
    out = api.todo()
    assert out["chips"]["duplicate"] == 0 and not any(g["key"] == "duplicate" for g in out["groups"])
    assert api.todo("duplicate")["chips"] == out["chips"]
    assert api.sidebar()["todo"] == out["chips"]["all"] == here["all"] - 1  # the sidebar agrees with the page
    gone.rename(folder)
    assert api.todo()["chips"] == here and api.sidebar()["todo"] == here["all"]


def test_an_unplugged_import_folder_makes_its_files_offline_before_any_scan(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    key = sorted(own_songs(paths))[0]
    file_id = own_songs(paths)[key]["file_id"]
    with db.connect(paths.db_file) as conn:
        assert conn.execute("SELECT online FROM files WHERE id = ?", (file_id,)).fetchone()[0] == 1
    assert api.track(key)["track"]["file_state"] == "here"
    assert api._file_path(file_id) is not None
    gone = folder.with_name("Music (ejected)")
    folder.rename(gone)  # the drive goes: no scan has run, the row still says online
    with db.connect(paths.db_file) as conn:
        assert conn.execute("SELECT online FROM files WHERE id = ?", (file_id,)).fetchone()[0] == 1
    detail = api.track(key)["track"]
    assert (detail["file_state"], detail["audio_url"]) == ("folder_missing", None)  # not under /Volumes: not found
    rows = {r["track_id"]: r["file_state"] for r in api.library()["rows"]}
    assert rows[key] == "folder_missing" and set(rows.values()) == {"here", "folder_missing"}  # the list agrees
    assert api.watched_folders()["folders"][1]["state"] == "missing"  # the same answer as Settings
    assert api._file_path(file_id) is None  # the media vetting refuses too: the file can't be resolved
    gone.rename(folder)  # plugged back in
    assert api.track(key)["track"]["file_state"] == "here"
    assert {r["file_state"] for r in api.library()["rows"]} == {"here"}
    assert api.watched_folders()["folders"][1]["state"] == "online"
    assert api._file_path(file_id) is not None


def _drive_events(rec):
    return [e for e in rec.events if isinstance(e, jobs.DrivesChanged)]


def test_the_drives_watch_says_once_when_a_watched_folder_goes_and_once_when_it_is_back(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    api._check_drives()
    api._check_drives()
    assert _drive_events(rec) == []  # the first look is the baseline, the second saw nothing change
    gone = folder.with_name("Music (ejected)")
    folder.rename(gone)
    api._check_drives()
    api._check_drives()
    api._check_drives()
    assert _drive_events(rec) == [jobs.DrivesChanged(1)]  # once per change, however often it looks
    gone.rename(folder)
    api._check_drives()
    api._check_drives()
    assert _drive_events(rec) == [jobs.DrivesChanged(1), jobs.DrivesChanged(0)]


def test_the_drives_watch_tells_an_ejected_drive_from_a_missing_folder_and_waits_out_an_unreadable_db(lib, monkeypatch):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    stick = "/Volumes/Example Stick/Music"
    looks = iter([{}, {stick: "unmounted"}, {stick: "unmounted"}, {stick: "missing"}, None, {stick: "missing"}, {}])

    def away():
        now = next(looks)
        if now is None:
            raise db.unreadable(OSError("busy"))
        return now

    monkeypatch.setattr(api, "_away_roots", away)
    for _ in range(7):
        api._check_drives()
    # the reason changed with the same count (the stick is back, the folder on it is not): that is a change too; an
    # unreadable look says nothing and keeps the last answer, so the look after it is no change
    assert _drive_events(rec) == [jobs.DrivesChanged(1), jobs.DrivesChanged(1), jobs.DrivesChanged(0)]


def test_the_drives_watch_runs_in_the_background_and_stops_with_the_window(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    thread = api._watch_drives(interval=0.01)
    time.sleep(0.05)
    api._jobs.close()
    thread.join(1)
    assert not thread.is_alive() and _drive_events(rec) == []  # nothing came or went


def test_a_file_deleted_in_an_online_folder_says_file_missing_until_the_next_scan(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    key = sorted(own_songs(paths))[0]
    path = Path(api.track(key)["track"]["path"])
    assert path.exists()
    path.unlink()
    detail = api.track(key)["track"]
    assert (detail["file_state"], detail["audio_url"]) == ("file_missing", None)
    assert api.watched_folders()["folders"][1]["state"] == "online"  # the folder itself is there


def test_the_unplugged_drive_and_the_missing_folder_are_told_apart_by_the_mount(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    asked = []
    api._svc.mounted = lambda p: asked.append(p) or False
    assert api._away_folders([WatchedFolder(7, Path("/Volumes/Example Stick/Music"), "import")]) == {7: "unmounted"}
    assert asked == [Path("/Volumes/Example Stick")]
    api._svc.mounted = lambda p: True
    assert api._away_folders([WatchedFolder(7, Path("/Volumes/Example Stick/Music"), "import")]) == {7: "missing"}
    assert api._away_folders([WatchedFolder(8, folder, "import"), WatchedFolder(9, paths.library, "library")]) == {}


def test_a_stored_offline_file_stays_offline_even_when_its_folder_is_there(lib):
    paths, folder, fakes = lib
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    key = sorted(own_songs(paths))[0]
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET online = 0 WHERE id = ?", (own_songs(paths)[key]["file_id"],))
    assert api.track(key)["track"]["file_state"] == "offline"


# --- the sidebar, Favourites and crate switches (plan library stage 5, B2) ---

def crate_library(tmp_path, monkeypatch):
    """A hub with an import folder of crates: Hard/ (2 files), Hard/2019/ (1), House/ (1), a file in the folder itself."""
    fake_spotify(monkeypatch)
    paths = music_root(tmp_path, upgrade=True)
    folder = import_folder(tmp_path, 1)
    for sub, n in (("Hard", 2), ("Hard/2019", 1), ("House", 1)):
        (folder / sub).mkdir(parents=True, exist_ok=True)
        for i in range(n):
            (folder / sub / f"Example Artist - {sub.replace('/', ' ')} {i}.aiff").write_bytes(f"{sub}{i}".encode() * 50)
    fake_import(monkeypatch)
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    return api, rec, paths, folder


def test_the_sidebar_and_the_settings_rows_list_the_crates_of_a_watched_folder(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    [w] = api.sidebar()["watched"]
    assert (w["path"], w["name"], w["files"], w["state"], w["too_many"]) == (str(folder), "Music", 5, "here", False)
    assert [(c["label"], c["files"], c["has_crates"], c["hidden"]) for c in w["crates"]] == [
        ("Hard", 3, True, False), ("Hard › 2019", 1, False, False), ("House", 1, False, False)]
    row = api.watched_folders()["folders"][1]
    listed = ("target", "tip_text", "state_text", "favourite", "reveal_path", "around")  # the sidebar's, beside the facts
    assert (row["crates"], row["too_many"]) == ([{k: v for k, v in c.items() if k not in listed} for c in w["crates"]],
                                               False)
    assert api.watched_folders()["folders"][0]["crates"] == []  # the Library has none


def test_a_watched_folder_and_its_crates_have_their_views_with_crate_labels_as_places(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    whole = api.library("folder", str(folder))
    assert (whole["folder_kind"], whole["title"], whole["summary"]["tracks"], whole["empty"]) == ("watched", "Music", 5, None)
    assert sorted({r["subfolder"] for r in whole["rows"]}) == ["", "Hard", "Hard › 2019", "House"]
    hard = api.library("folder", str(folder / "Hard"))
    assert (hard["folder_kind"], hard["title"], hard["subtitle"][-1]) == ("crate", "Hard", "Music › Hard")
    assert sorted((r["subfolder"], r["place"]) for r in hard["rows"]) == [
        ("", "Music › Hard"), ("", "Music › Hard"), ("2019", "Music › Hard › 2019")]
    row = hard["rows"][0]
    assert api.track(row["track_id"])["track"]["place"] == row["place"]


def test_set_crate_shown_hides_and_shows_and_none_goes_back_to_the_default(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    house = str(folder / "House")
    assert api.set_crate_shown(house, False) == {"ok": True, "path": house, "shown": False}
    hidden = lambda: {c["name"]: c["hidden"] for c in api.sidebar()["watched"][0]["crates"]}  # noqa: E731
    assert hidden() == {"Hard": False, "2019": False, "House": True}
    assert {c["name"]: c["hidden"] for c in api.watched_folders()["folders"][1]["crates"]}["House"] is True
    assert api.set_crate_shown(house, True)["shown"] is True and hidden()["House"] is False
    api.set_crate_shown(house, False)
    assert api.set_crate_shown(house, None)["shown"] is None and hidden()["House"] is False
    assert api.set_crate_shown("", True)["kind"] == "refused"
    assert api.set_crate_shown(house, "yes")["kind"] == "refused"
    assert api.set_crate_shown(3, True)["kind"] == "refused"


def test_a_crate_switch_stores_only_a_state_that_differs_from_the_folders_default(tmp_path, monkeypatch):
    """D24: the engine decides what override to store; the window and the command line ask for the state they want."""
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    house, hard = str(folder / "House"), str(folder / "Hard")

    def stored():
        with db.connect(paths.db_file, read_only=True) as conn:
            return db.crate_overrides(conn)

    assert api.set_crate_shown(house, True)["shown"] is True and stored() == {}  # shown is this folder's default
    assert api.set_crate_shown(house, False)["shown"] is False and stored() == {house: False}
    assert api.set_crate_shown(house, True)["shown"] is True and stored() == {}  # back to the default state: no row
    api.set_crate_shown(house, False)
    assert api.set_crates_shown([house, hard], True)["shown"] is True and stored() == {}
    assert api.set_crates_shown([house, hard], False)["shown"] is False and stored() == {house: False, hard: False}
    assert api.set_crates_shown([house, hard], None)["shown"] is None and stored() == {}


def test_a_crate_switch_stores_a_shown_state_under_a_folder_with_more_crates_than_the_limit(tmp_path, monkeypatch):
    fake_spotify(monkeypatch)
    paths = music_root(tmp_path, upgrade=True)
    folder = import_folder(tmp_path, 1)
    for i in range(views.CRATE_LIMIT + 1):
        (folder / f"Crate {i:02d}").mkdir()
        (folder / f"Crate {i:02d}" / f"Example Artist - Crate {i}.aiff").write_bytes(f"crate{i}".encode() * 50)
    fake_import(monkeypatch)
    api, rec = make_api(paths)
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    crate = str(folder / "Crate 00")
    assert api._crate_defaults()[crate] is False and len(api._crate_defaults()) == views.CRATE_LIMIT + 1

    def stored():
        with db.connect(paths.db_file, read_only=True) as conn:
            return db.crate_overrides(conn)

    assert api.set_crate_shown(crate, False)["shown"] is False and stored() == {}  # hidden is the default here
    assert api.set_crate_shown(crate, True)["shown"] is True and stored() == {crate: True}
    assert [c["hidden"] for c in api.sidebar()["watched"][0]["crates"]].count(False) == 1
    assert api.set_crates_shown([crate], None)["shown"] is None and stored() == {}
    two = [crate, str(folder / "Crate 01")]
    assert api.set_crates_shown(two, False)["shown"] is False and stored() == {}
    assert api.set_crates_shown(two, True)["shown"] is True and stored() == dict.fromkeys(two, True)


def test_set_crate_shown_refuses_a_path_that_is_no_crate_of_a_watched_folder(tmp_path, monkeypatch):
    """Leftovers C2 (issue 29): only the type of `path` was checked, so any string became a stored switch."""
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    for bad in (str(folder), str(folder / "Nope"), "/etc", str(paths.root / "Library")):
        assert api.set_crate_shown(bad, False)["kind"] == "refused", bad
    with db.connect(paths.db_file) as conn:
        assert db.crate_overrides(conn) == {}
    assert api.set_crate_shown(str(folder / "Hard" / "2019"), False)["ok"]  # a crate inside a crate counts


def test_set_crates_shown_saves_all_of_them_at_once_or_none(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    hard, house, deep = (str(folder / n) for n in ("Hard", "House", "Hard/2019"))
    assert api.set_crates_shown([hard, house, hard], False) == {"ok": True, "paths": [hard, house], "shown": False}
    state = lambda: {c["name"]: c["hidden"] for c in api.sidebar()["watched"][0]["crates"]}  # noqa: E731
    assert state() == {"Hard": True, "2019": False, "House": True}
    assert api.set_crates_shown([hard, house], None)["shown"] is None and state() == {"Hard": False, "2019": False, "House": False}
    assert api.set_crates_shown([deep, "/etc"], True)["kind"] == "refused"  # one stranger: nothing is saved
    with db.connect(paths.db_file) as conn:
        assert db.crate_overrides(conn) == {}
    for bad in ([], "x", [3], [""]):
        assert api.set_crates_shown(bad, True)["kind"] == "refused", bad
    assert api.set_crates_shown([deep], "yes")["kind"] == "refused"


def test_the_sidebar_offers_show_in_finder_only_where_reveal_has_a_folder(tmp_path, monkeypatch):
    """A playlist gets its folder with its first download; until then reveal would refuse."""
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    playlists = lambda: api.sidebar()["playlists"]  # noqa: E731
    unmade = [p for p in playlists() if not (paths.library / p["name"]).is_dir()]
    assert unmade and all(p["reveal_path"] is None for p in unmade)
    for p in unmade:
        assert api.reveal(f"Library/{p['name']}")["kind"] == "refused"
        (paths.library / p["name"]).mkdir()
    assert [p["reveal_path"] for p in playlists()] == [f"Library/{p['name']}" for p in playlists()]
    for p in playlists():
        assert api.reveal(p["reveal_path"])["ok"]


def test_a_favourites_edit_does_not_build_the_sidebar(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    monkeypatch.setattr(type(api), "_sidebar_view", lambda *a, **k: pytest.fail("the sidebar was built"))
    hard = f"folder:{folder}/Hard"
    assert api.edit_favourites("add", [hard])["favourites"] == [hard]
    assert api.edit_favourites("remove", [hard])["favourites"] == []


def test_the_keys_a_save_checks_are_the_ones_the_sidebar_resolves(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    keys, crates = api._sidebar_targets()
    side = api.sidebar()
    assert crates == {c["path"] for w in side["watched"] for c in w["crates"]} != set()
    with db.connect(paths.db_file) as conn:
        db.store_favourites(conn, sorted(keys))
    assert {f["key"] for f in api.sidebar()["favourites"]} == keys  # every one resolves, none is missing from `keys`
    assert keys >= {f"folder:{folder}", f"folder:{folder}/Hard"} and all(k.startswith(("folder:", "playlist:")) for k in keys)


def test_reveal_opens_a_watched_folder_and_its_crates_but_no_other_absolute_path(tmp_path, monkeypatch):
    """Leftovers C2 (issue 29): Show in Finder for import folders and crates."""
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    calls = api._svc.calls["reveal"]
    for ok in (folder, folder / "Hard", folder / "Hard" / "2019"):
        assert api.reveal(str(ok))["ok"]
    assert calls == [folder, folder / "Hard", folder / "Hard" / "2019"]
    outside = tmp_path / "Elsewhere"
    outside.mkdir()
    (folder / "Link").symlink_to(outside)
    for bad in (str(outside), "/etc", str(folder.parent), f"{folder}/../Elsewhere", str(folder / "Link")):
        assert api.reveal(bad)["kind"] == "refused", bad
    assert api.reveal(str(folder / "Missing"))["kind"] == "refused"  # inside, but not there (a drive away)
    assert calls == [folder, folder / "Hard", folder / "Hard" / "2019"]
    assert api.reveal("Library")["ok"]  # relative paths in the music folder still work


def test_reveal_refuses_what_only_looks_like_a_watched_place(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    calls = api._svc.calls["reveal"]
    sibling = folder.parent / (folder.name + "2")  # the watched folder's name is a prefix of this one's
    (sibling / "Hard").mkdir(parents=True)
    for bad in (str(sibling), str(sibling / "Hard"), f"{folder}/Hard/../../{sibling.name}/Hard", "~", "~/Music", "Hard",
                "./Hard", f"{folder}/Hard/..", "//" + str(folder).lstrip("/"), str(folder).lower() + "x", "", "/"):
        assert api.reveal(bad)["kind"] == "refused", bad
    assert calls == []
    assert api.reveal(str(folder) + "/")["ok"] and api.reveal(f"{folder}//Hard")["ok"]  # a slash more or less is the same place
    assert calls == [folder, folder / "Hard"]


def test_the_report_folder_names_of_a_library_are_the_ones_sync_shows(tmp_path, monkeypatch):
    """run.folder_names: what sync_work and the console gives select_actions and execute for an own song (leftovers C2, issue 29)."""
    from types import SimpleNamespace
    from discjockey import playlists_file as pf
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    state = api._state()
    prep = SimpleNamespace(paths=paths, state=state, lines=pf.load(paths.playlists_file).rows)
    where = run.folder_names(prep)
    own = next(e["path"] for e in state["tracks"].values() if (e["path"] or "").startswith(str(folder / "Hard")))
    assert where(own) in ("Music › Hard", "Music › Hard › 2019")
    assert where(str(folder / "House" / "x.aiff")) == "Music › House"
    paths.db_file.unlink()
    assert run.folder_names(prep) is None  # no records: the report says "your music"


def stored_favourites(paths, keys=None):
    """The favourites in library.db; with `keys`, first replaces them by those."""
    with db.connect(paths.db_file) as conn:
        if keys is not None:
            db.store_favourites(conn, keys)
        return db.favourites(conn)


def shown_favourites(api):
    return [f["key"] for f in api.sidebar()["favourites"]]


def test_the_sidebar_resolves_the_favourites_in_their_order_and_leaves_out_a_gone_one(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    ref = api.sidebar()["playlists"][1]["ref"]
    hard, play = f"folder:{folder}/Hard", f"playlist:{ref}"
    stored_favourites(paths, ["playlist:gone"])
    assert api.edit_favourites("add", [hard, play])["favourites"] == ["playlist:gone", hard, play]
    assert [(f["key"], f["name"]) for f in api.sidebar()["favourites"]] == [(hard, "Hard"), (play, "Powertrance")]
    assert stored_favourites(paths) == ["playlist:gone", hard, play]  # the gone key stays stored, unshown


def test_an_edit_keeps_the_favourites_that_are_gone_right_now_in_their_places(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    ref = api.sidebar()["playlists"][1]["ref"]
    hard, house, play = f"folder:{folder}/Hard", f"folder:{folder}/House", f"playlist:{ref}"
    api.edit_favourites("add", [hard, house, play])
    # a watched folder removed: its crates are not in the sidebar, and no edit of what is takes them along
    fid = next(r["id"] for r in api.watched_folders()["folders"] if r["kind"] == "import")
    wait_job(api, rec, api.remove_watched_folder(fid))
    assert shown_favourites(api) == [play]
    assert api.edit_favourites("remove", [play])["favourites"] == [hard, house]
    assert api.edit_favourites("add", [play], 1)["favourites"] == [hard, house, play]
    # added back: they are shown again, in their places
    wait_job(api, rec, api.add_watched_folder(str(folder)))
    assert shown_favourites(api) == [hard, house, play]


def test_a_playlist_renamed_or_taken_out_of_the_file_and_added_again_keeps_its_favourite(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    ref = api.sidebar()["playlists"][1]["ref"]
    play, hard = f"playlist:{ref}", f"folder:{folder}/Hard"
    api.edit_favourites("add", [hard, play])
    text = paths.playlists_file.read_text()
    assert "Powertrance" in text
    paths.playlists_file.write_text(text.replace("Powertrance", "Renamed"))
    assert [(f["key"], f["name"]) for f in api.sidebar()["favourites"]] == [(hard, "Hard"), (play, "Renamed")]
    paths.playlists_file.write_text("\n".join(l for l in text.splitlines() if ref not in l) + "\n")
    assert shown_favourites(api) == [hard]
    assert api.edit_favourites("move", [hard], 1)["favourites"] == [hard, play]  # an edit meanwhile keeps it
    paths.playlists_file.write_text(text)
    assert shown_favourites(api) == [hard, play]


def test_a_favourite_or_a_crate_switch_saves_during_a_sync_and_a_console_run_without_a_job(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    hard = f"folder:{folder}/Hard"
    release = threading.Event()
    job = api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    assert api.edit_favourites("add", [hard])["ok"]
    assert api.set_crate_shown(str(folder / "House"), False)["ok"]
    release.set()
    api._jobs.wait(5)
    with run_lock(paths.lock):
        assert api.edit_favourites("remove", [hard])["ok"] and api.set_crate_shown(str(folder / "House"), None)["ok"]
    assert api._jobs.running() is None and rec.finished().job_id == job.id  # no job of its own


def test_a_save_that_cannot_get_the_database_answers_busy_and_changes_nothing(tmp_path, monkeypatch):
    import sqlite3
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    hard = f"folder:{folder}/Hard"
    api.edit_favourites("add", [hard])
    monkeypatch.setattr("discjockey.hub.api.BRIEF_WRITE_WAIT_MS", 50)
    other = sqlite3.connect(str(paths.db_file), isolation_level=None)
    other.execute("BEGIN IMMEDIATE")  # a running job's write transaction
    try:
        answers = [api.edit_favourites("remove", [hard]), api.set_crate_shown(str(folder / "House"), False)]
        assert api.sidebar()["ok"]  # reading still works beside the writer
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert [(a["ok"], a["kind"]) for a in answers] == [(False, "busy"), (False, "busy")]
    assert all("Try again" in a["message"] for a in answers)
    assert stored_favourites(paths) == [hard]
    with db.connect(paths.db_file) as conn:
        assert db.crate_overrides(conn) == {}
    assert not api.sidebar()["watched"][0]["crates"][2]["hidden"]
    assert api.edit_favourites("remove", [hard])["ok"]  # once the writer is done it works


def test_the_events_that_tell_the_page_to_read_the_sidebar_again(tmp_path, monkeypatch):
    """B2.4: no event was added. A finished read is JobFinished (kind refresh), a finished import JobFinished (kind
    import), a drive that came or went DrivesChanged; the page re-reads the sidebar on each (stores/hub.ts)."""
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    assert rec.finished().kind == "import" and rec.finished().ok
    assert api.sidebar()["watched"][0]["files"] == 5  # what the page reads on that event
    api._check_drives()
    gone = folder.with_name("Music (ejected)")
    folder.rename(gone)
    api._check_drives()
    assert [e for e in rec.events if isinstance(e, jobs.DrivesChanged)] == [jobs.DrivesChanged(1)]
    sb = api.sidebar()
    assert (sb["watched"][0]["state"], sb["watched"][0]["files"]) == ("folder_missing", 5)  # an away folder keeps its count
    refreshed(api, rec)
    assert rec.finished().kind == "refresh"


def test_a_save_that_fails_for_any_other_reason_than_a_lock_does_not_say_try_again(tmp_path, monkeypatch):
    import sqlite3
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)

    def fail(error):
        def write(conn, keys):
            raise error
        return write
    for error in (sqlite3.DatabaseError("file is not a database"),
                  sqlite3.OperationalError("attempt to write a readonly database")):
        monkeypatch.setattr(db, "_write_favourites", fail(error))
        answer = api.edit_favourites("add", [f"folder:{folder}/Hard"])
        assert (answer["ok"], answer["kind"]) == (False, "config_invalid"), error
        assert "Try again" not in answer["message"]
    locked = sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(db, "set_crates_shown", lambda conn, shown_by_path: (_ for _ in ()).throw(locked))
    assert api.set_crate_shown(str(folder / "House"), False)["kind"] == "busy"


def test_a_save_without_library_db_is_refused_and_says_what_to_do(tmp_path, monkeypatch):
    api, rec, paths, folder = crate_library(tmp_path, monkeypatch)
    api._jobs.wait(5)
    for name in ("library.db", "library.db-wal", "library.db-shm"):
        (paths.data / name).unlink(missing_ok=True)
    answers = [api.edit_favourites("add", [f"folder:{folder}/Hard"]), api.set_crate_shown(str(folder / "House"), False)]
    assert [(a["ok"], a["kind"]) for a in answers] == [(False, "refused")] * 2
    assert all("open Discjockey again" in a["message"] and "Try again" not in a["message"] for a in answers)


# --- the switches: hide, unhide, never download, download (issue 39 V4.6) ---

def oplog_names(root):
    return [(line["track_id"], line["operation"], line["result"]) for line in oplog(root)]


def the_support_files(root):
    """Everything a refused pre-job check must leave as it was: the operations log, the records, the job folders."""
    log = root.reports / "operations.jsonl"
    jobs_dir = root.support / "jobs"
    return (log.read_text() if log.exists() else "", load_state(root),
            sorted(p.name for p in jobs_dir.iterdir()) if jobs_dir.exists() else [])


def test_hide_takes_several_songs_and_each_gets_its_row_and_its_log_line(root):
    api, rec = make_api(root)
    f = wait_job(api, rec, api.hide(["t1", "t2"], True))
    assert f.ok and f.kind == "hide"
    assert [(r["track_id"], r["state"], r["reason"]) for r in f.result["results"]] == [
        ("t1", "done", None), ("t2", "done", None)]
    assert f.result["words"] == "2 songs are hidden from the to-do list." and f.result["done"] == ["t1", "t2"]
    assert f.result["skipped"] == [] and f.result["switch"] == "hide"
    assert oplog_names(root) == [("t1", "hide", "done"), ("t2", "hide", "done")]
    assert [load_state(root)["tracks"][k]["hidden"] for k in ("t1", "t2")] == [True, True]
    lines = len(oplog(root))
    again = wait_job(api, rec, api.hide(["t1", "t2"], True))  # already as asked: done, and nothing is logged
    assert again.ok and [r["words"] for r in again.result["results"]] == [engine_words.SWITCH_ALREADY["hide"]] * 2
    assert len(oplog(root)) == lines
    back = wait_job(api, rec, api.hide(["t2"], False))
    assert back.kind == "unhide" and back.result["switch"] == "unhide"
    assert back.result["words"] == "1 song is back on the to-do list."
    assert oplog(root)[-1]["operation"] == "unhide"


def test_a_song_that_is_gone_is_skipped_and_all_gone_is_changed_with_the_result_kept(root):
    api, rec = make_api(root)
    f = wait_job(api, rec, api.hide(["t2", "nope"], True))
    assert f.ok and f.result["words"] == "1 song is hidden from the to-do list. 1 song is skipped."
    assert [(r["track_id"], r["state"], r["reason"], r["words"]) for r in f.result["results"]] == [
        ("t2", "done", None, engine_words.SWITCH_DONE["hide"]),
        ("nope", "skipped", "changed", engine_words.SWITCH_GONE)]
    assert f.result["skipped"] == ["nope"]
    none = wait_job(api, rec, api.hide(["nope", "gone"], True))
    assert (none.ok, none.problem, none.message) == (False, "changed", engine_words.NONE_IN_LIBRARY)
    assert none.result["words"] == "2 songs are skipped." and none.result["done"] == []
    assert [r["state"] for r in none.result["results"]] == ["skipped", "skipped"]


def test_if_rev_takes_one_song_for_hide(root):
    api, rec = make_api(root)
    before = the_support_files(root)
    answer = api.hide(["t1", "t2"], True, "0123456789")
    assert (answer["ok"], answer["kind"], answer["reason"], answer["message"]) == (
        False, "bad_args", "usage", engine_words.IF_REV_ONE)
    assert the_support_files(root) == before and not [e for e in rec.events if isinstance(e, jobs.JobStarted)]


@pytest.fixture
def cli_root(root, monkeypatch):
    """`root` with a `CliApi` (its `prejob_*` and `resolve`), and t1, t2... accepted as song keys."""
    monkeypatch.setattr(ids, "SPOTIFY_ID", re.compile(r"[A-Za-z0-9]{2,22}"))
    return root


def test_the_prejob_checks_of_hide_refuse_as_the_job_would_and_write_nothing(cli_root):
    root = cli_root
    api, rec = make_api(root, api_class=CliApi)
    before = the_support_files(root)
    assert api.prejob_hide(["t1", "t2"], True) == {"ok": True}
    assert api.prejob_hide(["t2"], True, rev_of(root)) == {"ok": True}
    assert api.prejob_hide(["t1", "t2"], True, "0123456789")["message"] == engine_words.IF_REV_ONE
    stale = api.prejob_hide(["t2"], True, STALE)
    assert (stale["ok"], stale["kind"], stale["reason"]) == (False, "changed", "rev_changed")
    gone = api.prejob_hide(["nope"], True)  # no `expect` needed: a song that is gone is refused too
    assert (gone["kind"], gone["message"]) == ("changed", ops.CHANGED)
    none = api.prejob_hide(["nope", "gone"], True)
    assert (none["kind"], none["message"]) == ("changed", engine_words.NONE_IN_LIBRARY)
    assert api.prejob_hide(["nope", "t1"], True) == {"ok": True}  # one is enough: the other is skipped by the job
    assert the_support_files(root) == before


def test_never_download_takes_several_songs_and_skips_those_the_plan_lacks(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    assert wait_job(api, rec, api.never_download(["t4", "t5"], True)).ok
    assert sorted(r["track_id"] for r in api.sync_preview()["never"]) == ["t4", "t5"]
    assert [(line["track_id"], line["operation"]) for line in oplog(root)] == [
        ("t4", "never download"), ("t5", "never download")]
    f = wait_job(api, rec, api.never_download(["t4", "t5"], False))
    assert f.ok and f.result["switch"] == "download" and f.result["words"] == "2 songs can download again."
    assert load_state(root)["never"] == {}
    assert [line["operation"] for line in oplog(root)][-2:] == ["download allowed", "download allowed"]
    mixed = wait_job(api, rec, api.never_download(["t4", "t3"], True))
    assert mixed.ok and mixed.result["words"] == (
        "1 song is left out of every sync: to get it back, choose Download again for it under Never download on the Sync page. "
        "1 song is skipped.")
    assert [(r["track_id"], r["state"], r["reason"], r["words"]) for r in mixed.result["results"]] == [
        ("t4", "done", None, engine_words.SWITCH_DONE["never"]), ("t3", "skipped", "changed", engine_words.NOT_IN_PLAN)]
    assert [(r["artist"], r["title"]) for r in mixed.result["results"]] == [  # a skipped song the library knows is named
        ("Pegassi", "AEIOU"), ("Some Artist", "Gone Track")]
    lines = len(oplog(root))
    again = wait_job(api, rec, api.never_download(["t4"], True))  # already never: done, nothing logged
    assert again.ok and again.result["results"][0]["words"] == engine_words.SWITCH_ALREADY["never"]
    assert len(oplog(root)) == lines


@pytest.mark.parametrize("key", ("t1", "t2"))  # lossless, and lossy with its better version waiting: no row in the plan
def test_never_download_takes_a_playlist_song_that_has_its_file(root, key):
    api, rec = make_api(root)
    refreshed(api, rec)
    assert key not in {a["track_id"] for g in api.sync_preview()["groups"] for a in g["actions"]}
    f = wait_job(api, rec, api.never_download([key], True))
    assert f.ok, f
    assert f.result["words"] == engine_words.plural(1, *engine_words.NEVER_KEPT_COUNT)
    assert [(r["state"], r["words"]) for r in f.result["results"]] == [("done", engine_words.NEVER_KEPT_DONE)]
    assert "every sync" not in f.result["words"] and "Sync page" not in f.result["words"]
    entry = load_state(root)["never"][key]
    assert (entry["artist"], entry["folder"]) == (load_state(root)["tracks"][key]["artist"], "Hard_Bounce")
    assert api.sync_preview()["never"] == []
    for never in (False, True):  # history offers each as the other's undo
        assert wait_job(api, rec, api.never_download([key], never)).ok
    again = wait_job(api, rec, api.never_download([key], True))
    assert [r["words"] for r in again.result["results"]] == [engine_words.SWITCH_ALREADY["never"]]
    assert again.result["words"] == f.result["words"]


def test_never_download_words_each_of_several_songs_by_its_own_case(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.never_download(["t4", "t1", "t2"], True))
    assert f.ok, f
    assert [r["words"] for r in f.result["results"]] == [
        engine_words.SWITCH_DONE["never"], engine_words.NEVER_KEPT_DONE, engine_words.NEVER_KEPT_DONE]
    assert f.result["words"] == " ".join((engine_words.plural(1, *engine_words.SWITCH_COUNT["never"]),
                                          engine_words.plural(2, *engine_words.NEVER_KEPT_COUNT)))


def test_a_lossy_song_on_never_download_keeps_its_upgrade_checks(root):
    state = load_state(root)
    state["tracks"]["t2"]["upgrade"] = None
    save_state(root, state)
    api, rec = make_api(root)
    refreshed(api, rec)

    def checks():
        return [a["kind"] for g in api.sync_preview()["groups"] for a in g["actions"] if a["track_id"] == "t2"]
    assert checks() == ["upgrade"]
    f = wait_job(api, rec, api.never_download(["t2"], True))
    assert f.ok and f.result["results"][0]["words"] == engine_words.NEVER_KEPT_DONE  # it has a row, and it is not left out
    assert checks() == ["upgrade"] and api.sync_preview()["never"] == []


def test_never_download_still_refuses_an_own_song_and_a_song_that_waits_as_missing(root):
    state = load_state(root)
    state["tracks"]["local:1"] = dict(state["tracks"]["t1"], path="Library/Own/a.aiff", in_playlists=False,
                                      source="manual", folder="Own")
    state["tracks"]["t1"]["missing_since"] = "2026-12-02T09:00:00"  # its file waits; the sync plans no download yet
    (root.root / state["tracks"]["t1"]["path"]).unlink()
    write(root, "Library/Own/a.aiff", b"own")
    save_state(root, state)
    api, rec = make_api(root)
    refreshed(api, rec)
    for key in ("local:1", "t1"):
        refused = api.never_download([key], True)
        assert (refused["ok"], refused["message"]) == (False, engine_words.NOT_IN_PLAN), key


def test_a_failed_save_leaves_no_never_download_log_line(root, monkeypatch):
    api, rec = make_api(root)
    refreshed(api, rec)

    def failing(paths, state):
        raise library.StateError("disk full")
    monkeypatch.setattr(library, "save_state", failing)
    f = wait_job(api, rec, api.never_download(["t4"], True))
    assert not f.ok
    monkeypatch.undo()
    assert load_state(root)["never"] == {}
    assert not (root.reports / "operations.jsonl").exists()


def test_a_failing_hide_logs_the_song_it_failed_on_and_lists_the_songs_hidden_before(root, monkeypatch):
    api, rec = make_api(root)
    real = ops.set_hidden
    calls = []

    def second_fails(paths, state, key, hidden):
        calls.append(key)
        if len(calls) == 2:
            raise library.StateError("disk full")
        return real(paths, state, key, hidden)
    monkeypatch.setattr(ops, "set_hidden", second_fails)
    f = wait_job(api, rec, api.hide(["t2", "t3"], True))
    assert not f.ok
    assert [(line["track_id"], line["operation"], line["result"]) for line in oplog(root)] == [
        ("t2", "hide", "done"), ("t3", "hide", "failed")]
    assert "StateError" in oplog(root)[-1]["message"]
    assert "(hidden)" in root.not_lossless_md.read_text()  # the first song's marker is in the list


def test_never_download_refuses_before_a_job_when_no_song_is_in_the_plan(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    planned = {a["track_id"] for g in api.sync_preview()["groups"] for a in g["actions"]}
    assert not planned & {"t3", "t9"}
    one = api.never_download(["t3"], True)
    assert (one["ok"], one["kind"], one["message"]) == (False, "changed", engine_words.NOT_IN_PLAN)
    two = api.never_download(["t3", "t9"], True)
    assert (two["kind"], two["message"]) == ("changed", engine_words.NONE_IN_PLAN)
    off = wait_job(api, rec, api.never_download(["t4"], False))  # not set: done already, no line
    assert off.ok and off.result["results"][0]["words"] == engine_words.SWITCH_ALREADY["download"]
    assert not (root.reports / "operations.jsonl").exists()


def test_the_prejob_check_of_never_download_and_the_plan_track_resolver(cli_root):
    root = cli_root
    api, rec = make_api(root, api_class=CliApi)
    unread = api.resolve("plan_track", ["t4"])  # no read yet: the plan has no song t4
    assert (unread["ok"], unread["kind"], unread["message"]) == (False, "bad_args", engine_words.NO_PLAN_SONG.format(key="t4"))
    refreshed(api, rec)
    before = the_support_files(root)
    assert api.prejob_never_download(["t4", "t5"], True) == {"ok": True}
    assert api.prejob_never_download(["t1"], True) == {"ok": True}  # no row, but it has its file
    assert api.prejob_never_download(["t3", "t4"], True) == {"ok": True}
    assert api.prejob_never_download(["t3"], True)["message"] == engine_words.NOT_IN_PLAN
    assert api.prejob_never_download(["t3", "t9"], True)["message"] == engine_words.NONE_IN_PLAN
    assert api.prejob_never_download(["t3"], False) == {"ok": True}  # taking it back needs no plan row
    assert the_support_files(root) == before
    assert api.resolve("plan_track", ["t4"])["resolved"] == ["t4"]
    assert api.resolve("plan_track", [LOSSY])["resolved"] == ["t2"]  # a path goes through the records only
    assert api.resolve("plan_track", ["zz9zz"])["message"] == engine_words.NO_PLAN_SONG.format(key="zz9zz")
    assert api.resolve("track", ["t4"])["message"] == engine_words.NO_SONG.format(key="t4")  # `track` stays as it was
    state = load_state(root)  # a never song its playlist dropped: no plan row, but `track download` takes it
    state["never"]["dropped9"] = {"artist": "Gone Artist", "title": "Gone Title", "folder": "Hard_Bounce", "at": "2026-10-01"}
    save_state(root, state)
    assert api.resolve("plan_track", ["dropped9"])["resolved"] == ["dropped9"]
    assert api.prejob_never_download(["dropped9"], True) == {"ok": True}  # already never: nothing to change, not "gone"
    log = root.reports / "operations.jsonl"
    again = wait_job(api, rec, api.never_download(["dropped9"], True))
    assert again.ok and again.result["results"][0]["state"] == "done"
    assert again.result["results"][0]["words"] == engine_words.SWITCH_ALREADY["never"]
    assert not log.exists()  # nothing changed, nothing logged
    f = wait_job(api, rec, api.never_download(["dropped9"], False))
    assert f.ok and f.result["results"][0]["artist"] == "Gone Artist"
    assert load_state(root)["never"] == {}
    last = oplog(root)[-1]
    assert (last["operation"], last["artist"], last["title"]) == ("download allowed", "Gone Artist", "Gone Title")


# --- `version add-file` and `version reject`: their pre-job checks and dry runs (issue 39 V4.6a) ---

def test_the_prejob_check_of_add_bought_file_refuses_as_the_job_would_and_writes_nothing(root, tmp_path):
    api, rec = make_api(root, api_class=CliApi, analyze=lambda p: ("pcm_s16le", None))
    src = a_bought_file(tmp_path)
    before = the_support_files(root)
    assert api.prejob_add_bought_file("t2", str(src)) == {"ok": True}
    assert api.prejob_add_bought_file("t2", str(src), rev_of(root)) == {"ok": True}
    lossless = api.prejob_add_bought_file("t1", str(src))
    assert (lossless["kind"], lossless["message"]) == ("refused", "This track is lossless already, so it needs no bought file.")
    ogg = src.with_name("x.ogg")
    ogg.write_bytes(b"OggS")
    bad_format = api.prejob_add_bought_file("t2", str(ogg))
    assert (bad_format["kind"], bad_format["message"]) == ("refused", "Only WAV, AIFF, FLAC or MP3 files can be added.")
    stale = api.prejob_add_bought_file("t2", str(src), STALE)
    assert (stale["kind"], stale["reason"]) == ("changed", "rev_changed")
    gone = api.prejob_add_bought_file("nope", str(src))
    assert (gone["kind"], gone["message"]) == ("changed", ops.CHANGED)
    nothing = api.prejob_add_bought_file("t2", str(tmp_path / "none.wav"))
    assert (nothing["kind"], nothing["message"]) == ("refused", f"There is no file at {tmp_path / 'none.wav'}.")
    relative = api.prejob_add_bought_file("t2", "x.wav")
    assert relative["kind"] == "refused" and "starts with /" in relative["message"]
    assert api.prejob_add_bought_file("t2", "")["kind"] == "refused"
    taken = root.root / "Library/Hard_Bounce/Armin Hermann - Get Naughty.wav"  # where the copy would go
    taken.write_bytes(b"in the way")
    before = the_support_files(root)
    answer = api.prejob_add_bought_file("t2", str(src))
    assert (answer["kind"], "already taken" in answer["message"]) == ("refused", True)
    assert the_support_files(root) == before
    assert not (root.root / ".tmp").exists() and not api._jobs.running()


def test_add_file_preview_names_what_the_job_then_does(root, tmp_path):
    api, rec = make_api(root, api_class=CliApi, analyze=lambda p: ("pcm_s16le", None))
    src = a_bought_file(tmp_path)
    before = the_support_files(root)
    dry = api.add_file_preview("t2", str(src))
    assert dry["ok"] and the_support_files(root) == before and not (root.root / ".tmp").exists()
    assert (dry["track_id"], dry["file"], dry["rev"], dry["to_aiff"]) == ("t2", str(src), rev_of(root), False)
    assert (dry["current"], dry["parked"]) == (LOSSY, PARKED)  # a better version waits: the job deletes it
    assert dry["words"] == " ".join((engine_words.ADD_FILE_DRY.format(to=dry["to"]),
                                     engine_words.ADD_FILE_DRY_CURRENT.format(current=LOSSY),
                                     engine_words.DRY_PARKED.format(parked=PARKED), engine_words.ADD_FILE_DRY_CHECK))
    flac = src.with_name("Get Naughty.flac")
    flac.write_bytes(b"fLaC")
    as_aiff = api.add_file_preview("t2", str(flac))
    assert as_aiff["to_aiff"] is True and as_aiff["to"].endswith(".aiff")
    assert as_aiff["words"].startswith(engine_words.ADD_FILE_DRY_AIFF.format(to=as_aiff["to"]))
    assert api.add_file_preview("t1", str(src))["kind"] == "refused"
    f = wait_job(api, rec, api.add_bought_file("t2", str(src), dry["rev"]))
    assert f.ok and f.result["result"]["path"] == dry["to"]
    assert not (root.root / LOSSY).exists()  # the old file went to Superseded/, as the dry run said
    assert not (root.root / PARKED).exists()  # and the waiting better version went
    assert (root.root / "Superseded/Hard_Bounce/Armin Hermann - Get Naughty.aiff").is_file()
    assert api._result_words("add_bought_file", f.result) == {"message": engine_words.BOUGHT_ADDED.format(path=dry["to"])}


@pytest.mark.parametrize("there", [True, False])
def test_add_file_takes_the_name_of_the_songs_own_file_as_its_checks_say(root, tmp_path, there):
    own = "Library/Sets/2024/Armin Hermann - Get Naughty.wav"  # the expected name is the file's present place
    state = load_state(root)
    state["tracks"]["t2"]["path"] = own
    save_state(root, state)
    (root.root / own).parent.mkdir(parents=True)
    (root.root / own).write_bytes(b"old audio")
    if not there:
        (root.root / own).unlink()
    api, rec = make_api(root, api_class=CliApi, analyze=lambda p: ("pcm_s16le", None))
    src = a_bought_file(tmp_path)
    assert api.prejob_add_bought_file("t2", str(src)) == {"ok": True}
    dry = api.add_file_preview("t2", str(src))
    assert (dry["to"], dry["current"]) == (own, own if there else None)
    assert (engine_words.ADD_FILE_DRY_CURRENT.format(current=own) in dry["words"]) == there
    f = wait_job(api, rec, api.add_bought_file("t2", str(src), dry["rev"]))
    assert f.ok and f.result["result"]["path"] == own
    assert (root.root / own).read_bytes() == b"RIFF bought"
    kept = root.root / "Superseded/Sets/2024/Armin Hermann - Get Naughty.wav"
    assert kept.read_bytes() == b"old audio" if there else not (root.root / "Superseded").exists()


needs_ffmpeg = pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None, reason="ffmpeg not installed")


@needs_ffmpeg
@pytest.mark.parametrize("track_id", ["t2", "t3"])  # t2's file is in not_lossless/, t3 has no file
def test_the_add_file_preview_of_an_mp3_names_the_place_the_job_puts_it(root, tmp_path, track_id):
    import shutil

    from discjockey import quality
    api, rec = make_api(root, api_class=CliApi, analyze=quality.inspect)
    src = tmp_path / "Downloads" / "Get Naughty.mp3"
    src.parent.mkdir()
    shutil.copyfile(Path(__file__).parent / "fixtures" / "noise-128k.mp3", src)
    dry = api.add_file_preview(track_id, str(src))
    assert dry["ok"] and dry["to_aiff"] is True
    assert dry["to"].split("/")[-2] == "not_lossless"  # not the lossless place bought_dest names
    assert dry["words"].startswith(engine_words.ADD_FILE_DRY_LOSSY.format(to=dry["to"]))
    assert engine_words.ADD_FILE_DRY_CHECK not in dry["words"]
    f = wait_job(api, rec, api.add_bought_file(track_id, str(src), dry["rev"]))
    assert f.ok and f.result["result"]["path"] == dry["to"]
    assert f.result["result"]["status"] == "not_lossless" and (root.root / dry["to"]).is_file()


def test_a_song_with_no_file_has_no_current_in_its_add_file_preview(root, tmp_path):
    api, rec = make_api(root, api_class=CliApi)
    dry = api.add_file_preview("t3", str(a_bought_file(tmp_path)))
    assert dry["ok"] and (dry["current"], dry["parked"]) == (None, None)
    assert engine_words.ADD_FILE_DRY_CURRENT[:12] not in dry["words"] and "Upgrades ready" not in dry["words"]


def test_the_prejob_check_of_reject_current_and_its_preview(root):
    api, rec = make_api(root, api_class=CliApi)
    before = the_support_files(root)
    assert api.prejob_reject_current("t2") == {"ok": True}
    assert api.prejob_reject_current("t2", rev_of(root)) == {"ok": True}
    no_file = api.prejob_reject_current("t3")
    assert (no_file["kind"], no_file["message"]) == ("refused", "There is no file for this track yet.")
    stale = api.prejob_reject_current("t2", STALE)
    assert (stale["kind"], stale["reason"]) == ("changed", "rev_changed")
    assert api.prejob_reject_current("nope")["kind"] == "changed"
    dry = api.reject_preview("t2")
    assert dry["ok"] and the_support_files(root) == before
    assert (dry["track_id"], dry["rev"], dry["from_path"]) == ("t2", rev_of(root), LOSSY)
    assert dry["parked"] == PARKED  # the fixture's song has a better version waiting: the job deletes it too
    assert dry["words"] == (engine_words.REJECT_DRY.format(to=dry["to"]) + " " +
                            engine_words.DRY_PARKED.format(parked=PARKED))
    plain = engine_words.REJECT_CONFIRM_BODY
    assert dry["confirm"] == {"title": "None of these?", "body": f"{plain} {engine_words.DRY_PARKED.format(parked=PARKED)}",
                              "confirm_label": "None of these", "tone": "danger"}
    assert api.reject_preview("t3")["kind"] == "refused"
    f = wait_job(api, rec, api.reject_current("t2", dry["rev"]))
    assert f.ok and f.result["result"]["path"] == dry["to"] and (root.root / dry["to"]).is_file()
    assert api._result_words("reject_current", f.result) == {"message": engine_words.REJECTED.format(path=dry["to"])}
    (root.root / LOSSY).parent.mkdir(parents=True, exist_ok=True)
    state = load_state(root)  # a record whose file was taken away in the Finder
    state["tracks"]["t2"] = {**state["tracks"]["t2"], "status": "not_lossless", "path": LOSSY}
    save_state(root, state)
    assert api.prejob_reject_current("t2")["message"] == ops.NOT_THERE


# --- `version search`, `version preview`, `version use` (issue 39 V4.6b, the engine) ---

def a_row(**kw):
    return {"source": "youtube_music", "id": "abc", "title": "Get Naughty", "artist": "Armin Hermann - Topic",
            "duration_s": 268.0, "url": "https://music.youtube.com/watch?v=abc", **kw}


def test_a_search_remembers_its_versions_by_their_ids(root):
    api, rec = make_api(root, fallback=FakeFallback)
    rows = api.search_candidates("t2")["candidates"]
    assert [r["cand_id"] for r in rows] == ["cand:youtube:abcdefghijk", "cand:youtube_music:abc"]
    assert all(r["cand_id"] == "cand:" + r["key"] for r in rows)
    kept = candidates.remembered(root, "youtube_music:abc")
    assert kept == Candidate("youtube_music", "abc", "Get Naughty", "Armin Hermann - Topic", 268.0,
                             url="https://music.youtube.com/watch?v=abc")
    current = candidates.remembered(root, "youtube:abcdefghijk")  # the current version's row has its link too
    assert current.url == "https://www.youtube.com/watch?v=abcdefghijk" and current.title == "Get Naughty"
    assert rows[0]["url"] == current.url and rows[0]["can_preview"]


def test_a_remembered_version_never_holds_a_secret_or_a_direct_flag(root):
    class Private(FakeFallback):
        def search(self, track):
            return [Candidate("soundcloud", "55", "Get Naughty", "Armin Hermann", 268.0,
                              url="https://api.soundcloud.com/tracks/55", direct=True, secret="s3")], []

    api, rec = make_api(root, fallback=Private)
    assert api.search_candidates("t2")["ok"]
    text = (root.cache / "versions" / "soundcloud_55.json").read_text()
    assert set(json.loads(text)) == set(candidates.REMEMBERED_FIELDS) and "s3" not in text
    kept = candidates.remembered(root, "soundcloud:55")
    assert kept.secret is None and kept.direct is False


def test_a_refused_search_remembers_nothing(root):
    api, rec = make_api(root, fallback=FakeFallback)
    with run_lock(root.lock):
        assert api.search_candidates("t2")["kind"] == "sync_running"
    assert not (root.cache / "versions").exists()


def test_a_search_still_answers_when_its_versions_cannot_be_remembered(root, monkeypatch):
    def refuse(paths, cands):
        raise OSError("disk full")

    monkeypatch.setattr(candidates, "remember", refuse)
    api, rec = make_api(root, fallback=FakeFallback)
    assert len(api.search_candidates("t2")["candidates"]) == 2


def test_remembered_is_none_for_a_missing_broken_or_foreign_file(root):
    candidates.remember(root, [Candidate("youtube", "a_b", "T", "A", None)])
    folder = root.cache / "versions"
    assert candidates.remembered(root, "youtube:nope") is None
    (folder / "youtube_a_b.json").write_text("{not json")
    assert candidates.remembered(root, "youtube:a_b") is None
    candidates.remember(root, [Candidate("youtube", "a-b", "T", "A", None)])
    (folder / "youtube_a_b.json").write_text((folder / "youtube_a-b.json").read_text())  # another version's facts
    assert candidates.remembered(root, "youtube:a_b") is None and candidates.remembered(root, "youtube:a-b")


def test_two_searches_at_once_leave_one_valid_file(root):
    versions = [Candidate("youtube_music", "abc", f"Title {n}", "A", 1.0 * n, url="https://x") for n in range(40)]
    threads = [threading.Thread(target=candidates.remember, args=(root, versions)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    folder = root.cache / "versions"
    assert [p.name for p in folder.iterdir()] == ["youtube_music_abc.json"]  # no temporary file is left
    assert candidates.remembered(root, "youtube_music:abc").title.startswith("Title ")


def test_a_preview_without_a_media_server_answers_the_file(root, monkeypatch):
    monkeypatch.setattr(candidates.audio, "convert_to_aiff", lambda src, dst, **kw: dst.write_bytes(b"AIFF"))
    api, rec = make_api(root, fallback=FakeFallback)
    rows = api.search_candidates("t2")["candidates"]
    answer = api.preview("t2", rows[1])
    path = root.cache / "previews" / "youtube_music_abc.aiff"
    assert answer["path"] == str(path) and answer["url"] == path.as_uri() and path.read_bytes() == b"AIFF"
    assert api.preview("t2", rows[0])["ok"]  # the current version has its link now: it previews too
    assert [p.name for p in (root.cache / "previews").iterdir() if p.name.startswith(".work")] == []


def test_two_previews_of_one_version_use_their_own_work_folders(root, monkeypatch):
    seen = []

    class Slow(FakeFallback):
        def download(self, cand, workdir, progress=None, section=None):
            seen.append(workdir)
            return super().download(cand, workdir, progress, section)

    monkeypatch.setattr(candidates.audio, "convert_to_aiff", lambda src, dst, **kw: dst.write_bytes(b"AIFF"))
    cand = Candidate("youtube_music", "abc", "T", "A", 268.0, url="https://x")
    for _ in range(2):
        candidates.preview(root, cand, Slow())
        (root.cache / "previews" / "youtube_music_abc.aiff").unlink()  # so the second one downloads again
    assert seen[0] != seen[1] and all(not p.exists() for p in seen)


def test_a_preview_work_folder_of_a_killed_preview_is_swept_a_fresh_one_stays(root, monkeypatch):
    monkeypatch.setattr(candidates.audio, "convert_to_aiff", lambda src, dst, **kw: dst.write_bytes(b"AIFF"))
    previews = root.cache / "previews"
    previews.mkdir(parents=True, exist_ok=True)
    old, fresh = previews / ".work-x-1", previews / ".work-y-2"
    old.mkdir()
    fresh.mkdir()
    two_hours_ago = time.time() - 2 * 3600
    os.utime(old, (two_hours_ago, two_hours_ago))
    candidates.preview(root, Candidate("youtube_music", "abc", "T", "A", 268.0, url="https://x"), FakeFallback())
    assert not old.exists() and fresh.exists()


def test_the_prejob_checks_of_a_use_and_a_preview(root):
    api, rec = make_api(root, api_class=CliApi, fallback=FakeFallback, process=fake_process)
    before = the_support_files(root)
    row = a_row()
    assert api.prejob_use_candidate("t2", row) == {"ok": True}
    assert api.prejob_use_candidate("t2", row, rev_of(root)) == {"ok": True}
    current = api.prejob_use_candidate("t2", a_row(source="youtube", id="abcdefghijk",
                                                   url="https://www.youtube.com/watch?v=abcdefghijk"))
    assert (current["kind"], current["message"]) == ("refused", ops.CURRENT_VERSION)
    assert api.prejob_use_candidate("t2", {"source": "youtube", "id": "abcdefghijk"})["message"] == ops.CURRENT_VERSION
    assert api.prejob_use_candidate("t2", {"source": "spotify", "id": "x"})["message"] == (
        api.use_candidate("t2", {"source": "spotify", "id": "x"})["message"])
    stale = api.prejob_use_candidate("t2", row, STALE)
    assert (stale["kind"], stale["reason"]) == ("changed", "rev_changed")
    assert api.prejob_use_candidate("nope", row)["kind"] == "changed"
    assert api.prejob_use_link("t2", "https://example.com/song")["message"] == candidates.LINK_HELP
    assert api.prejob_use_link("t2", "https://youtu.be/zzzzzzzzzzz") == {"ok": True}
    assert api.prejob_preview("t2", row) == {"ok": True}
    qobuz = api.prejob_preview("t2", QOBUZ_ROW)
    assert (qobuz["kind"], qobuz["message"]) == ("refused", engine_words.no_preview_text("qobuz"))
    assert api.prejob_preview("nope", row)["kind"] == "changed"
    assert the_support_files(root) == before  # nothing was written
    (root.root / LOSSY).unlink()
    assert api.prejob_use_candidate("t2", row)["message"] == ops.NOT_THERE
    assert api.prejob_use_link("t2", "https://youtu.be/zzzzzzzzzzz")["message"] == ops.NOT_THERE


def test_the_prejob_check_of_a_use_knows_a_paused_qobuz(root):
    state = load_state(root)
    state["qobuz_usage"]["streak"] = {"failures_in_a_row": 3, "download_failed_in_row": False, "stopped": True}
    save_state(root, state)
    api, rec = make_api(root, api_class=CliApi)
    assert api.prejob_use_candidate("t2", QOBUZ_ROW)["message"] == ops.QOBUZ_PAUSED
    assert api.prejob_use_link("t2", "https://open.qobuz.com/track/123")["message"] == ops.QOBUZ_PAUSED
    assert api.prejob_use_candidate("t2", a_row()) == {"ok": True}  # a YouTube Music version still works


def test_none_of_these_of_a_song_with_nothing_waiting_asks_the_plain_question(root):
    state = load_state(root)
    state["tracks"]["t2"]["upgrade"] = None
    save_state(root, state)
    api, rec = make_api(root)
    assert api.reject_preview("t2")["confirm"]["body"] == engine_words.REJECT_CONFIRM_BODY


def test_none_of_these_is_refused_for_a_song_that_is_in_no_playlist(root):
    state = load_state(root)
    state["tracks"]["t2"]["in_playlists"] = False
    save_state(root, state)
    api, rec = make_api(root, api_class=CliApi)
    assert "reject_current" not in [a["id"] for a in api.track("t2")["track"]["actions"]]
    for answer in (api.prejob_reject_current("t2"), api.reject_preview("t2")):
        assert (answer["kind"], answer["message"]) == ("refused", engine_words.REJECT_NO_PLAYLIST)
    f = wait_job(api, rec, api.reject_current("t2"))
    assert (f.ok, f.message) == (False, engine_words.REJECT_NO_PLAYLIST)
    assert (root.root / LOSSY).is_file()


def test_a_record_that_does_not_say_whether_it_is_in_a_playlist_is_in_one(root):
    state = load_state(root)
    del state["tracks"]["t2"]["in_playlists"]
    save_state(root, state)
    api, rec = make_api(root, api_class=CliApi)
    assert api.prejob_reject_current("t2") == {"ok": True}
    assert views.track_row("t2", state["tracks"]["t2"])["in_playlists"] is True


def switch_off(paths, *folders):
    lines = paths.playlists_file.read_text().splitlines()
    paths.playlists_file.write_text("".join(
        f"#off# {line}\n" if line.split(" = ")[0] in folders else f"{line}\n" for line in lines))


def never_t2(paths):
    state = load_state(paths)
    state["never"] = {"t2": {"artist": "Armin Hermann", "title": "Get Naughty", "folder": "Hard_Bounce", "at": "2026-10-18"}}
    save_state(paths, state)


def all_off(paths):
    switch_off(paths, "Hard_Bounce", "Powertrance")  # t2 is in both


def all_off_and_synced(paths):
    all_off(paths)
    state = load_state(paths)
    state["tracks"]["t2"]["in_playlists"] = False  # what the next sync then writes: the song's records stay
    save_state(paths, state)


PLAYLISTS_OF_T2 = (f"playlist:{ID1}", f"playlist:{ID2}")  # Hard_Bounce and Powertrance, as the Sync page's switches name them


def switch_on_sync_page(paths, off=(), weekly_off=()):
    settings = load_settings(paths.settings_file)
    save_settings(paths.settings_file, replace(settings, scope_off=tuple(off), weekly_off=tuple(weekly_off)))


def left_out(paths):
    switch_on_sync_page(paths, off=PLAYLISTS_OF_T2)


def retries_off(paths):
    switch_on_sync_page(paths, weekly_off=("retry",))


@pytest.mark.parametrize("arrange, sentence", [(never_t2, "REJECT_NEVER"), (all_off, "REJECT_SWITCHED_OFF"),
                                              (all_off_and_synced, "REJECT_SWITCHED_OFF"), (left_out, "REJECT_SYNC_OFF"),
                                              (retries_off, "REJECT_RETRY_OFF")])
def test_none_of_these_is_blocked_while_no_sync_searches_for_the_song(root, arrange, sentence):
    api, rec = make_api(root, api_class=CliApi)
    refreshed(api, rec)  # the playlists' records: which of them hold the song
    arrange(root)
    said = getattr(engine_words, sentence)
    (button,) = [a for a in api.track("t2")["track"]["actions"] if a["id"] == "reject_current"]
    assert (button["blocked"], button["blocked_text"]) == (True, said)
    for answer in (api.prejob_reject_current("t2"), api.reject_preview("t2")):
        assert (answer["kind"], answer["message"]) == ("refused", said)
    f = wait_job(api, rec, api.reject_current("t2"))
    assert (f.ok, f.message) == (False, said)
    assert (root.root / LOSSY).is_file() and (root.root / PARKED).is_file()


def test_none_of_these_runs_while_one_of_the_songs_playlists_is_switched_on(root):
    api, rec = make_api(root, api_class=CliApi)
    refreshed(api, rec)
    switch_off(root, "Hard_Bounce")
    (button,) = [a for a in api.track("t2")["track"]["actions"] if a["id"] == "reject_current"]
    assert button["blocked"] is False
    assert api.prejob_reject_current("t2") == {"ok": True} and api.reject_preview("t2")["ok"]
    assert wait_job(api, rec, api.reject_current("t2")).ok


@pytest.mark.parametrize("off, weekly_off, searched", [
    ((), (), True), (PLAYLISTS_OF_T2[:1], (), True), ((), ("weekly",), True),
    (PLAYLISTS_OF_T2, (), False), ((), ("retry",), False)])
def test_none_of_these_runs_exactly_where_the_next_sync_would_still_search(root, off, weekly_off, searched):
    api, rec = make_api(root, api_class=CliApi)
    refreshed(api, rec)
    switch_on_sync_page(root, off, weekly_off)
    assert api.reject_preview("t2")["ok"] is searched
    switch_on_sync_page(root)
    assert wait_job(api, rec, api.reject_current("t2")).ok  # the song as the next sync meets it
    refreshed(api, rec)
    switch_on_sync_page(root, off, weekly_off)
    preview = api.sync_preview()
    (row,) = [a for g in preview["groups"] for a in g["actions"] if a["track_id"] == "t2"]
    ticked = preview["presets"][-1]["selected"] if preview["presets"] else []  # "All": what a Start would send
    assert (row["id"] in ticked) is searched


def test_a_song_with_a_file_is_taken_off_never_download_from_its_details(root):
    api, rec = make_api(root, api_class=CliApi)
    refreshed(api, rec)
    never_t2(root)
    offered = {a["id"]: a for a in api.track("t2")["track"]["actions"]}
    button = offered["never_download"]
    assert (button["label"], button["command"], button["blocked"]) == ("Allow downloads", "track download t2", False)
    assert engine_words.ALLOW_DOWNLOADS in offered["reject_current"]["blocked_text"]  # the sentence names the way out
    assert api.prejob_never_download(["t2"], False) == {"ok": True}
    f = wait_job(api, rec, api.never_download(["t2"], False))
    assert f.ok and f.result["words"] == "1 song can download again."
    assert load_state(root)["never"] == {}
    offered = {a["id"]: a for a in api.track("t2")["track"]["actions"]}
    assert "never_download" not in offered and not offered["reject_current"]["blocked"]


def test_a_song_only_in_liked_music_that_is_not_read_is_in_no_switched_on_playlist(root):
    root.playlists_file.write_text("Liked_music = https://music.youtube.com/playlist?list=LM\n")
    store_sync_read(root, [FetchedPlaylist(PlaylistLine("Liked_music", "LM", 1, "youtube_music"),
                                           [track("t2", "Get Naughty", "Armin Hermann", 268000)], [])])
    api, rec = make_api(root, api_class=CliApi)  # "Read my Liked music" is off: the sync leaves the line unread
    assert api.reject_preview("t2")["message"] == engine_words.REJECT_SWITCHED_OFF


def test_use_preview_says_what_the_job_does(root):
    api, rec = make_api(root, api_class=CliApi, fallback=FakeFallback, process=fake_process)
    row = api.search_candidates("t2")["candidates"][1]
    before = the_support_files(root)
    dry = api.use_preview("t2", row)
    assert dry["ok"] and the_support_files(root) == before and not list((root.support / "jobs").glob("*"))
    assert (dry["track_id"], dry["rev"], dry["source"], dry["source_name"]) == (
        "t2", rev_of(root), "youtube_music", "YouTube Music")
    assert (dry["cand_id"], dry["title"], dry["artist"], dry["duration_s"], dry["link"], dry["qobuz"],
            dry["account"], dry["current"], dry["parked"]) == (
        "cand:youtube_music:abc", "Get Naughty", "Armin Hermann - Topic", 268.0, None, False, None, LOSSY, PARKED)
    assert dry["words"] == (
        engine_words.USE_DRY.format(what="Armin Hermann - Topic – Get Naughty", source="YouTube Music") + " " +
        engine_words.USE_DRY_CURRENT.format(current=LOSSY, to=dry["to"]) + " " +
        engine_words.DRY_PARKED.format(parked=PARKED))
    f = wait_job(api, rec, api.use_candidate("t2", row, dry["rev"]))
    assert f.ok and (root.root / dry["to"]).read_bytes() == b"lossy audio"  # the old file is where the dry run said
    assert not (root.root / PARKED).exists()  # and the parked upgrade went
    assert api._result_words("use_candidate", f.result) == {
        "message": engine_words.USED.format(path=f.result["result"]["path"])}


def test_use_preview_of_a_qobuz_version_a_link_and_a_song_with_no_file(root):
    api, rec = make_api(root, api_class=CliApi)
    qobuz = api.use_preview("t2", QOBUZ_ROW)
    assert qobuz["qobuz"] and qobuz["source_name"] == "Qobuz" and qobuz["words"].endswith(engine_words.USE_DRY_QOBUZ)
    link = api.use_preview("t2", url="https://youtu.be/zzzzzzzzzzz")
    assert (link["cand_id"], link["title"], link["duration_s"], link["link"], link["source"]) == (
        None, None, None, "https://youtu.be/zzzzzzzzzzz", "youtube")
    assert link["words"].startswith(engine_words.USE_DRY.format(what=engine_words.USE_DRY_LINK, source="YouTube"))
    none = api.use_preview("t3", a_row())  # t3 has no file: nothing moves
    assert none["ok"] and none["current"] is None and none["to"] is None and none["parked"] is None
    assert engine_words.USE_DRY_CURRENT[:14] not in none["words"]
    assert api.use_preview("t2")["message"] == engine_words.NO_VERSION_GIVEN
    assert api.use_preview("t2", a_row(), "https://youtu.be/zzzzzzzzzzz")["message"] == engine_words.NO_VERSION_GIVEN


def test_use_preview_names_the_login_a_download_goes_through(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    api, rec = make_api(root, api_class=CliApi)
    dry = api.use_preview("t2", a_row())
    assert dry["account"] == "youtube"
    assert dry["words"].endswith(engine_words.USE_DRY_ACCOUNT.format(account="YouTube Premium"))
    assert api.use_preview("t2", a_row(source="soundcloud", id="5", url="https://api.soundcloud.com/tracks/5"))[
        "account"] is None  # no SoundCloud login
    assert api.use_preview("t2", QOBUZ_ROW)["account"] is None


def test_a_link_to_the_current_version_is_refused_before_a_lookup(root):
    api, rec = make_api(root, api_class=CliApi)
    for answer in (api.prejob_use_link("t2", "https://youtu.be/abcdefghijk"),
                   api.use_preview("t2", url="https://www.youtube.com/watch?v=abcdefghijk")):
        assert (answer["kind"], answer["message"]) == ("refused", ops.CURRENT_VERSION)
    # the same video on YouTube Music is another version (another key): the job allows it
    assert api.prejob_use_link("t2", "https://music.youtube.com/watch?v=abcdefghijk") == {"ok": True}


def test_use_preview_of_the_current_version_is_refused(root):
    api, rec = make_api(root, api_class=CliApi)
    answer = api.use_preview("t2", a_row(source="youtube", id="abcdefghijk"))
    assert (answer["kind"], answer["message"]) == ("refused", ops.CURRENT_VERSION)


def test_a_remembered_version_found_protected_is_no_longer_offered_or_resolved(root):
    api, rec = make_api(root, api_class=CliApi, fallback=FakeFallback)
    assert api.search_candidates("t2")["ok"]
    assert api.resolve("candidate", ["cand:youtube_music:abc"])["ok"]
    candidates.mark_protected(root, "youtube_music:abc")  # found protected since: never offered or used again
    answer = api.resolve("candidate", ["cand:youtube_music:abc"])
    assert (answer["kind"], answer["reason"]) == ("bad_args", "unknown_id")
    assert answer["message"].endswith(engine_words.VERSION_PROTECTED.format(id="cand:youtube_music:abc"))
    assert "cand:youtube_music:abc" not in [r["cand_id"] for r in api.search_candidates("t2")["candidates"]]


def test_a_version_id_resolves_to_what_the_search_remembered(root):
    api, rec = make_api(root, api_class=CliApi, fallback=FakeFallback)
    assert api.search_candidates("t2")["ok"]
    resolved = api.resolve("candidate", ["cand:youtube_music:abc"])
    assert resolved["kind"] == "candidate"
    assert resolved["resolved"] == [{**{f: getattr(candidates.remembered(root, "youtube_music:abc"), f)
                                        for f in api_mod.CANDIDATE_FIELDS}, "key": "youtube_music:abc"}]
    assert resolved["resolved"][0]["url"] == "https://music.youtube.com/watch?v=abc"
    for text, reason, words in (("cand:youtube_music:zzz", "unknown_id",
                                 engine_words.VERSION_UNKNOWN.format(id="cand:youtube_music:zzz")),
                                ("cand:spotify:x", "unknown_id", engine_words.VERSION_FORM),
                                ("cand:abc", "unknown_id", "is not a version id")):
        answer = api.resolve("candidate", [text])
        assert (answer["kind"], answer["reason"]) == ("bad_args", reason) and words in answer["message"], text
    wrong = api.resolve("candidate", ["youtube_music:abc"])
    assert (wrong["kind"], wrong["reason"]) == ("bad_args", "bad_id_kind")
    assert api.resolve("candidate", ["  cand:youtube_music:abc "])["ok"]
    assert engine_words.VERSION_UNKNOWN.format(id="cand:youtube_music:zzz") == api.resolve(
        "candidate", [" cand:youtube_music:zzz "])["message"]


def test_the_resolved_version_is_one_to_candidate_takes(root):
    api, rec = make_api(root, api_class=CliApi, fallback=FakeFallback, process=fake_process)
    assert api.search_candidates("t2")["ok"]
    row = api.resolve("candidate", ["cand:youtube_music:abc"])["resolved"][0]
    f = wait_job(api, rec, api.use_candidate("t2", row))
    assert f.ok and load_state(root)["tracks"]["t2"]["source_id"] == "abc"


def test_search_candidates_says_a_length_nobody_knows_as_null(root, monkeypatch):
    state = load_state(root)
    state["tracks"]["t2"]["duration_ms"] = None
    library.save_state(root, state)
    api, rec = make_api(root, fallback=FakeFallback)
    monkeypatch.setattr(api, "_spotify_track", lambda tid, e: models.track_of(tid, e))  # no playlist read knows it
    assert api.search_candidates("t2")["track_duration_s"] is None
    assert api.track("t2")["track"]["duration_s"] is None


def test_the_searchs_marks_are_the_songs(root):
    api, rec = make_api(root, fallback=FakeFallback)
    first = api.search_candidates("t2")["marks_rev"]
    assert first == api.track("t2")["track"]["marks_rev"]
    state = load_state(root)
    state["tracks"]["t2"]["rejected_sources"] = ["youtube_music:abc"]
    library.save_state(root, state)
    assert api.track("t2")["track"]["marks_rev"] != first
    assert api.search_candidates("t2")["marks_rev"] == api.track("t2")["track"]["marks_rev"]

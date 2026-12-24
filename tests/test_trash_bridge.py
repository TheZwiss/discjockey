"""Issue 51 G1b-2: Move to Trash through the bridge and the command line (plan §3.2, §7 G1b "Tests pin" 3, 7, 8, 9): the
Library rows' `removal` per kind of row (`views.removal_of`), `move_to_trash_preview` and the `move_to_trash` job (the
api's answer is the engine's: `trash.preview` / `trash.run_words`; `tests/test_trash.py` pins the engine itself) and
`track trash` (`--yes`, `--dry-run`, `--rows`, no `--all`, busy, Finder's refusal). Every Trash here is DISCJOCKEY_TRASH's
folder (conftest); nothing outside tmp_path is touched."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from hub_helpers import (choose_music, entry, fake_spotify, make_api, make_root, refreshed, wait_job, write,
                         write_state)
from rekordbox_helpers import make_master

from discjockey import db, library, macos_trash, trash
from discjockey.cli import follow
from discjockey.hub import catalog, ids, views
from discjockey.library import load_state
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

OK, BAD_ARGS, REFUSED, BUSY = 0, 2, 7, 3
SINCE = "2026-11-12T09:30:00"
OWN = "Library/Mine/Mine - Own Song.aiff"
LOSSLESS = "Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff"
LOSSY = "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"
PARKED = "Upgrades ready/Hard_Bounce/Armin Hermann - Get Naughty.aiff"
STRAY = "Library/Hard_Bounce/Stray Artist - Stray Song.aiff"
GONE = "Library/Hard_Bounce/Gone Artist - Gone Song.aiff"


def song(title, artist, **kw):
    path = kw.pop("path", f"Library/Hard_Bounce/{artist} - {title}.aiff")
    return entry(artist=artist, title=title, duration_ms=180000, folder="Hard_Bounce", path=path, status="lossless",
                 source="qobuz", source_id="q9", source_format="flac", **kw)


def make_library(tmp_path):
    """`make_root(upgrade=True)`'s t1 (a playlist song, file here), t2 (lossy file here, a parked better version), t3 (no
    file, nothing found, not due for a retry); plus m1 (a playlist song whose file waits as missing), s1 (a file in the
    playlist's folder no playlist song holds) and local:1 (a song of the user's own, file here)."""
    paths = make_root(tmp_path, upgrade=True)
    st = load_state(paths)
    st["tracks"]["m1"] = song("Gone Song", "Gone Artist")
    st["tracks"]["s1"] = song("Stray Song", "Stray Artist", in_playlists=False)
    st["tracks"]["local:1"] = entry(artist="Mine", title="Own Song", duration_ms=180000, folder="Mine", path=OWN,
                                    status="lossless", source="manual", source_id=None, source_format="flac",
                                    in_playlists=False, placed_by="import")
    for key in ("s1", "local:1"):
        write(paths, st["tracks"][key]["path"], b"audio " + key.encode())
    write_state(paths, st)
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET missing_since = ? WHERE path = ?", (SINCE, GONE.removeprefix("Library/")))
        conn.commit()
    return paths


@pytest.fixture
def lib(tmp_path, monkeypatch):
    fake_spotify(monkeypatch)
    paths = make_library(tmp_path)
    api, rec = make_api(paths)
    return api, rec, paths


def trashed() -> list[str]:
    return sorted(p.name for p in Path(os.environ[macos_trash.ENV]).iterdir())


def removal(rows: list[dict]) -> dict:
    return {r["track_id"]: (r["removal"] or {}).get("action") for r in rows}


# --- the Library rows' removal (D14) ---

def test_a_playlist_view_offers_each_row_what_gets_rid_of_its_song(lib):
    api, rec, paths = lib
    refreshed(api, rec)
    view = api.library("playlist", "Hard_Bounce")
    assert removal(view["rows"]) == {
        "t1": "trash",       # its file is here
        "t2": "trash",
        "t3": None,          # NOT FOUND and not due for another look: the sync plan lacks it, so Never download would refuse
        "t4": "never",       # Waiting: the plan downloads it
    }
    # the files in the playlist's own folder that no playlist song holds: an also row has its song's removal too
    assert removal(view["also"]) == {"s1": "trash", "m1": "dont_want"}
    assert {r["removal"]["label"] for r in view["rows"] if r["removal"]} == {"Move to Trash…", "Never download"}


def test_a_song_whose_file_waits_as_missing_offers_dont_want_it_and_an_own_song_trash(lib):
    api, rec, paths = lib
    rows = {r["track_id"]: r for r in api.library()["rows"]}
    assert rows["m1"]["file_state"] == "file_missing" and rows["m1"]["removal"] == {"action": "dont_want", "label": "Don't want it…"}
    assert rows["local:1"]["removal"] == {"action": "trash", "label": "Move to Trash…"}


def test_a_not_found_song_that_is_due_again_offers_never_download(lib):
    api, rec, paths = lib
    st = load_state(paths)
    st["tracks"]["t3"]["last_attempt"] = "2026-01-01"
    write_state(paths, st)
    refreshed(api, rec)
    rows = {r["track_id"]: r for r in api.library("playlist", "Hard_Bounce")["rows"]}
    assert rows["t3"]["wait"] == "not_found" and rows["t3"]["removal"]["action"] == "never"


@pytest.mark.parametrize("path,away,expected", [
    ("Library/H/a.aiff", {}, "trash"),
    ("/Volumes/Old/a.aiff", {}, "trash"),
    ("/Volumes/Old/a.aiff", {"/Volumes/Old": "unmounted"}, None),   # its drive isn't connected
    ("/Volumes/Old/a.aiff", {"/Volumes/Old": "missing"}, None),     # its folder isn't found
])
def test_removal_of_a_song_with_a_file_follows_where_the_file_is(path, away, expected):
    got = views.removal_of("k", entry(path=path, online=True), away, ())
    assert (got or {}).get("action") == expected


def test_removal_of_keeps_trash_while_a_rekordbox_check_is_open_and_dont_want_it_for_a_marked_file():
    here = views.removal_of("k", entry(path="Library/H/a.aiff", rekordbox_check={"reason": "renamed"}), {}, ())
    assert here["action"] == "trash"   # the preview says why it can't run now: the item does not come and go with the check
    marked = views.removal_of("k", entry(path="Library/H/a.aiff", missing_since=SINCE), {}, ())
    assert marked["action"] == "dont_want"


def test_removal_of_a_song_without_a_file_is_never_download_only_while_the_plan_holds_it():
    assert views.removal_of("k", None, {}, {"k"}) == {"action": "never", "label": "Never download"}
    assert views.removal_of("k", None, {}, {"other"}) is None
    assert views.removal_of("k", entry(path=None), {}, {"k"})["action"] == "never"


# --- move_to_trash_preview: the api's answer is the engine's ---

def test_the_preview_is_the_engines_answer_in_the_engines_words(lib):
    api, rec, paths = lib
    asked = ["t1", "m1", "t2", "nope"]
    got = api.move_to_trash_preview(asked)
    assert got["ok"]
    state = api._state()
    want = trash.preview(state, asked, paths.root, api._place(state), api._away_roots(), api._read_rekordbox)
    assert {k: v for k, v in got.items() if k != "ok"} == want
    assert got["words"] == "Moves 2 files to the Trash; 2 are skipped."
    assert got["ids"] == ["t1", "t2"]   # what a press sends: the files the question lists, in the order asked
    assert [(i["track_id"], i["will"], i["reason"]) for i in got["items"]] == [
        ("t1", True, None), ("m1", False, "not_here"), ("t2", True, None), ("nope", False, "no_song")]
    assert got["items"][0]["words"] == "Goes to the Trash; never downloaded again"   # a playlist song
    assert got["items"][2]["upgrade_waiting"] is True
    assert got["confirm"]["title"] == "Move 2 files to the Trash?"
    assert [f["name"] for f in got["confirm"]["files"]] == ["Vatoz Locoz - Gimme Gimme.aiff", "Armin Hermann - Get Naughty.aiff"]
    assert got["rekordbox"] == {"state": "none", "writing": False, "holding": 0}  # conftest's empty rekordbox folder


def test_the_preview_says_what_rekordbox_holds_and_changes_nothing(lib, tmp_path, monkeypatch):
    api, rec, paths = lib
    make_master(tmp_path / "rekordbox", [{"path": str(paths.root / LOSSLESS)}])
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(tmp_path / "rekordbox"))
    before = load_state(paths)
    got = api.move_to_trash_preview(["t1", "local:1"])
    assert got["rekordbox"] == {"state": "ready", "writing": False, "holding": 1}
    assert [i["in_rekordbox"] for i in got["items"]] == [1, 0]
    assert got["confirm"]["note"]["title"] == "In your rekordbox collection"
    assert load_state(paths) == before and trashed() == [] and (paths.root / LOSSLESS).exists()


def test_the_preview_reads_rekordbox_as_usual_while_it_runs_and_writes_nothing(tmp_path, monkeypatch):
    """Issue 51 plan §5: rekordbox open is no reason to hold Move to Trash back (it is read, never written)."""
    fake_spotify(monkeypatch)
    paths = make_library(tmp_path)
    master = make_master(tmp_path / "rekordbox", [{"path": str(paths.root / LOSSLESS)}])
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(tmp_path / "rekordbox"))
    api, rec = make_api(paths, rekordbox_running=lambda: True)
    assert api._svc.rekordbox_running()
    before = master.read_bytes()
    got = api.move_to_trash_preview(["t1", "local:1"])
    assert got["rekordbox"] == {"state": "ready", "writing": False, "holding": 1}
    assert (got["n"], got["skipped"]) == (2, 0) and got["confirm"]["note"]["title"] == "In your rekordbox collection"
    assert master.read_bytes() == before and trashed() == []


def test_the_preview_needs_songs(lib):
    api, rec, paths = lib
    for bad in ([], "t1", [""]):
        got = api.move_to_trash_preview(bad)
        assert not got["ok"] and got["kind"] == "refused"


# --- move_to_trash: the job ---

def test_the_job_moves_the_files_and_says_the_engines_line(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.move_to_trash(["t1", "m1", "local:1"]))
    assert f.ok and f.kind == "trash"
    assert f.result["done"] == ["t1", "local:1"] and f.result["skipped"] == ["m1"]
    assert f.result["words"] == "Moved 2 files to the Trash; 1 is skipped."
    assert [(r["state"], r["reason"]) for r in f.result["results"]] == [("done", None), ("skipped", "not_here"), ("done", None)]
    assert all(os.path.isabs(r["trashed_to"]) for r in f.result["results"] if r["state"] == "done")
    assert f.result["results"][1]["trashed_to"] is None and f.result["recovered"] == []
    assert trashed() == ["Mine - Own Song.aiff", "Vatoz Locoz - Gimme Gimme.aiff"]
    assert not (paths.root / LOSSLESS).exists() and not (paths.root / OWN).exists()
    st = load_state(paths)
    assert "t1" not in st["tracks"] and "local:1" not in st["tracks"] and "m1" in st["tracks"]
    assert "t1" in st["never"]                       # a playlist song goes on Never download; the user's own song does not
    assert "local:1" not in st["never"]


def test_the_jobs_line_is_the_engines(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.move_to_trash(["t1", "m1", "t2"]))
    rows = [trash.ItemResult(r["track_id"], r["state"], r["reason"], r["words"], r["trashed_to"]) for r in f.result["results"]]
    assert f.result["words"] == trash.run_words(rows) == "Moved 2 files to the Trash; 1 is skipped."


def test_every_song_skipped_ends_the_job_changed_with_the_result_kept(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.move_to_trash(["m1", "nope"]))
    assert not f.ok and f.problem == "changed" and f.message == "Nothing to move: 2 files are skipped."
    assert f.result["done"] == [] and f.result["skipped"] == ["m1", "nope"]
    assert trashed() == []


def test_songs_skipped_for_one_reason_say_it_as_the_jobs_message_and_in_the_preview(lib):
    api, rec, paths = lib
    why = "Discjockey has no record of these songs."
    assert api.move_to_trash_preview(["nope"])["why_text"] == "Discjockey has no record of this song."
    assert api.move_to_trash_preview(["nope", "nope2"])["why_text"] == why
    assert api.move_to_trash_preview(["nope", "m1"])["why_text"] is None  # two different reasons
    assert api.move_to_trash_preview(["t1", "nope"])["why_text"] is None  # t1 goes
    f = wait_job(api, rec, api.move_to_trash(["nope", "nope2"]))
    assert not f.ok and f.message == why and f.result["words"] == "Nothing to move: 2 files are skipped."


def test_a_stop_ends_the_job_stopped_with_what_went_kept(lib, monkeypatch):
    api, rec, paths = lib
    real = macos_trash.send

    def send_then_stop(path):
        where = real(path)
        api._jobs.running().token.cancel()   # the person presses Stop while the first file is on its way
        return where
    monkeypatch.setattr(macos_trash, "send", send_then_stop)
    f = wait_job(api, rec, api.move_to_trash(["t1", "t2", "local:1"]))
    assert not f.ok and f.problem == "stopped"
    assert f.result["done"] == ["t1"] and f.result["skipped"] == ["t2", "local:1"]
    assert [r["reason"] for r in f.result["results"]] == [None, "stopped", "stopped"]
    assert "t1" not in load_state(paths)["tracks"] and "t2" in load_state(paths)["tracks"]
    assert (paths.root / LOSSY).exists()


def test_the_window_names_discjockey_in_the_step_to_allow_finder(lib):
    api, _, _ = lib
    result = {"results": [{"track_id": "t1", "reason": macos_trash.FINDER_REFUSED}]}
    [step] = api._finder_steps(result)
    assert step["say"].startswith("Allow Discjockey to control Finder")
    assert api._finder_steps({"results": [{"track_id": "t1", "reason": "not_here"}]}) == []


def test_the_job_asks_each_song_again_when_it_runs(lib):
    api, rec, paths = lib
    asked = api.move_to_trash_preview(["t1"])
    assert asked["n"] == 1
    (paths.root / LOSSLESS).unlink()                   # the file went since the preview
    f = wait_job(api, rec, api.move_to_trash(["t1"]))
    assert not f.ok and f.result["results"][0]["reason"] in ("not_here", "no_file")


def test_a_busy_library_answers_busy_and_moves_nothing(lib):
    api, rec, paths = lib
    with library.run_lock(paths.lock):
        got = api.move_to_trash(["t1"])
    assert not got["ok"] and got["kind"] in ("console", "busy")
    assert trashed() == [] and (paths.root / LOSSLESS).exists()


# --- track trash (the command) ---

@pytest.fixture
def cli_lib(tmp_path, monkeypatch, inline_workers):
    monkeypatch.setattr(ids, "SPOTIFY_ID", re.compile(r"[A-Za-z0-9]{2,22}"))  # t1, m1... pass as song keys
    paths = make_library(tmp_path)
    choose_music(tmp_path, monkeypatch)
    make_master(tmp_path / "rekordbox", [])
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(tmp_path / "rekordbox"))
    return paths


def test_track_trash_without_yes_is_refused_with_the_question_and_the_preview_and_moves_nothing(cli_lib, capsys):
    code, env = run_json(["track", "trash", "t1"], capsys)
    assert code == REFUSED and (env["outcome"], env["reason"]) == ("refused", "needs_yes"), env
    asked = env["data"]["confirm"]  # the window's question, with the dry run it belongs to
    assert env["message"] == f"{asked['title']} {asked['body']}" and asked["title"] == "Move this file to the Trash?"
    assert [(i["track_id"], i["will"]) for i in env["data"]["items"]] == [("t1", True)]
    assert env["job"] is None and trashed() == [] and (cli_lib.root / LOSSLESS).exists()


def test_the_line_after_the_trash_question_names_the_files_the_question_listed(cli_lib, capsys):
    """Phase 6, F3a-1: a `--yes` run later asks every song again, so the line the refusal hands out names the dry run's."""
    code, env = run_json(["track", "trash", "t1", "m1"], capsys)
    assert code == 7 and env["reason"] == "needs_yes" and env["data"]["ids"] == ["t1"], env
    assert env["next"][0]["run"].removeprefix(follow.command_path() + " ") == "track trash t1 --yes"


def test_track_trash_dry_run_answers_the_preview_and_needs_no_yes(cli_lib, capsys):
    code, env = run_json(["track", "trash", "t1", "m1", "--dry-run"], capsys)
    assert code == OK and env["outcome"] == "ok", env
    assert env["message"] == "Moves 1 file to the Trash; 1 is skipped."
    assert env["data"]["confirm"]["files"] == [{"name": "Vatoz Locoz - Gimme Gimme.aiff", "place": "Hard_Bounce"}]
    assert trashed() == [] and "t1" in load_state(cli_lib)["tracks"]


def test_track_trash_with_yes_moves_the_file_and_forgets_the_song(cli_lib, capsys):
    code, env = run_json(["track", "trash", "t1", "m1", "--yes"], capsys)
    assert code == 6 and env["outcome"] == "partial" and env["data"]["done"] == ["t1"], env   # m1 was skipped
    assert env["message"] == "Moved 1 file to the Trash; 1 is skipped."
    assert trashed() == ["Vatoz Locoz - Gimme Gimme.aiff"]
    assert "t1" not in load_state(cli_lib)["tracks"] and "t1" in load_state(cli_lib)["never"]


def test_track_trash_of_songs_that_all_stay_is_ok_at_once_with_or_without_yes_and_makes_no_job(cli_lib, capsys):
    """Issue 51 X-1: a write that chooses nothing makes no job. The answer is the job's result with the dry run's words."""
    before = (cli_lib.db_file.read_bytes(), sorted(p.name for p in cli_lib.root.rglob("*.aiff")))
    for extra in ([], ["--yes"], ["--yes"]):
        code, env = run_json(["track", "trash", "m1", "t3", *extra], capsys)
        assert (code, env["outcome"], env["job"]) == (OK, "ok", None), env
        assert env["message"] == "Nothing to move: 2 files are skipped." == env["data"]["words"]
        assert env["data"]["done"] == [] and env["data"]["skipped"] == ["m1", "t3"] and env["data"]["recovered"] == []
        assert [(r["track_id"], r["state"], r["reason"], r["trashed_to"]) for r in env["data"]["results"]] == [
            ("m1", "skipped", "not_here", None), ("t3", "skipped", "no_file", None)]
    assert not (cli_lib.support / "jobs").exists() and trashed() == []
    assert before == (cli_lib.db_file.read_bytes(), sorted(p.name for p in cli_lib.root.rglob("*.aiff")))
    code, env = run_json(["track", "trash", "m1", "t3", "--dry-run"], capsys)             # the dry run is its own answer
    assert (code, env["outcome"], env["job"], env["data"]["n"], env["data"]["skipped"]) == (OK, "ok", None, 0, 2)
    code, env = run_json(["track", "trash", "m1", "t1", "--yes"], capsys)                  # one song goes: the job, as before
    assert code == 6 and env["job"] and env["data"]["done"] == ["t1"], env


def test_track_trash_takes_the_rows_of_a_listing_and_has_no_all(cli_lib, capsys):
    code, env = run_json(["track", "trash", "--rows", "--search", "Own Song", "--dry-run"], capsys)
    assert code == OK and [i["track_id"] for i in env["data"]["items"]] == ["local:1"], env
    code, out, err = run(["track", "trash", "--all", "--yes"], capsys)
    assert code == BAD_ARGS and trashed() == []                     # no "trash all": the window has no such button
    assert "t1" in load_state(cli_lib)["tracks"]


def test_track_trash_while_another_job_holds_the_library_is_busy_and_moves_nothing(cli_lib, capsys):
    with library.run_lock(cli_lib.lock):
        code, env = run_json(["track", "trash", "t1", "--yes"], capsys)
        assert (code, env["outcome"]) == (BUSY, "busy")
        code, env = run_json(["track", "trash", "t1", "--dry-run"], capsys)   # the dry run holds no library lock
        assert (code, env["outcome"]) == (OK, "ok")
    assert trashed() == [] and (cli_lib.root / LOSSLESS).exists()


def test_track_trash_when_macos_refuses_finder_says_what_the_person_does_and_forgets_nothing(cli_lib, capsys, monkeypatch):
    def refuse(path):
        raise macos_trash.TrashRefused(macos_trash.FINDER_REFUSED, "")
    monkeypatch.setattr(macos_trash, "send", refuse)
    monkeypatch.delenv("__CFBundleIdentifier", raising=False)
    monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    code, env = run_json(["track", "trash", "t1", "t2", "--yes"], capsys)
    assert code == REFUSED and env["outcome"] == "refused", env
    assert [s["id"] for s in env["person_steps"]] == ["step:allow_finder"]
    # macOS asks for the app the command runs in (the Terminal), not for Discjockey: the step names that app
    assert env["person_steps"][0]["say"].startswith("Allow Terminal to control Finder")
    assert "Discjockey ›" not in env["message"] and "Automation, then try again." in env["message"]
    assert [r["reason"] for r in env["data"]["results"]] == ["finder_refused", "finder_refused"]
    assert {"t1", "t2"} <= set(load_state(cli_lib)["tracks"]) and (cli_lib.root / LOSSLESS).exists()


def test_golden_the_page_of_a_track_trash(cli_lib, capsys, tmp_path):
    from test_cli_golden import WRITES, check_golden, golden_run
    code, out, err = golden_run(["track", "trash", "t1", "local:1", "--yes"], tmp_path, capsys,
                                also=((r'/[^ "\n]*/trash\d*/', "<trash>/"),))
    assert code == OK and "track_trash" in WRITES
    check_golden("track_trash", out)

"""Issue 51 G1b-1: Move to Trash, the engine (`discjockey/trash.py`; plan §2.5, §2.6, D7–D13, §4, §5): the reasons, the
dry run with its question and its rekordbox note, the run (files first, then the records), its journal and recovery.
The bridge, the command and the window are G1b-2's. Every Trash here is DISCJOCKEY_TRASH's folder (conftest)."""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest
from audio_helpers import music, needs_ffmpeg, write_aiff
from hub_helpers import entry, make_root, write, write_state
from rekordbox_helpers import make_master
from test_importer import Fakes
from test_importer import go as run_import

from discjockey import db, events, library, macos_trash, missing, trash
from discjockey.events import CancelToken
from discjockey.hub import outcomes
from discjockey.library import load_state
from discjockey.planner import plan
from discjockey.rekordbox import locate, match as rb_match
from test_planner import TODAY as PLAN_DAY, pl, tr

NOW = datetime(2026, 12, 8, 10, 0, 0)
OWN = "Library/Mine/Mine - Own Song.aiff"
PARKED = "Upgrades ready/Hard_Bounce/Armin Hermann - Get Naughty.aiff"


def own(title, n, **kw):
    return entry(artist="Mine", title=title, duration_ms=180000, folder="Mine", path=f"Library/Mine/Mine - {title}.aiff",
                 status="lossless", source="manual", source_id=None, source_format="flac", in_playlists=False,
                 placed_by="import", **kw)


@pytest.fixture
def lib(tmp_path):
    """t1 a playlist song with its file (Hard_Bounce), t2 one with a lossy file and a parked better version, t3 one with
    no file, local:1 and local:2 songs of the user's own with their files."""
    paths = make_root(tmp_path, upgrade=True)
    state = load_state(paths)
    state["tracks"]["local:1"] = own("Own Song", 1)
    state["tracks"]["local:2"] = own("Second Own", 2)
    for key in ("local:1", "local:2"):
        write(paths, state["tracks"][key]["path"], b"own " + key.encode())
    write_state(paths, state)
    return paths


def place_of(path: str) -> str:
    return "Crate of " + path.split("/")[1]


def nothing_read(reading):
    pytest.fail("rekordbox is not read when no file will go")


def no_rekordbox(reading):
    return {"state": "none", "state_text": "no rekordbox library on this Mac", "writing": False}, \
        "There is no rekordbox library on this Mac.", None


def read_rekordbox(reading):
    """What `HubApi._read_rekordbox` does for a library at DISCJOCKEY_REKORDBOX, minus the lock."""
    place = locate()
    return {"state": "ready", "state_text": "", "writing": False}, None, rb_match.read(place, False, reading)


def preview(paths, keys, away=None, read=no_rekordbox):
    return trash.preview(load_state(paths), keys, paths.root, place_of, away or {}, read)


def go(paths, keys, *, away=None, cancel=None, emit=None):
    state = library.open_state(paths)
    results = trash.run(paths, keys, now=lambda: NOW, state=state, cancel=cancel or CancelToken(), away=away or {},
                        emit=emit or events.no_emit)
    return results, state


def log(paths):
    return [json.loads(line) for line in paths.operations_log.read_text().splitlines()]


def in_trash():
    return sorted(p.name for p in macos_trash.seam().iterdir())


def file_rows(paths):
    with db.connect(paths.db_file, read_only=True) as conn:
        return sorted(r[0] for r in conn.execute("SELECT path FROM files"))


# --- the seam is set for every test (D10) ---

def test_the_engine_never_has_the_real_trash_to_reach_in_tests():
    assert macos_trash.seam() is not None and macos_trash.seam().is_dir()


# --- why a song can't go (plan §2.5, §5) ---

HERE = {"path": "Library/A/x.aiff", "online": True}


@pytest.mark.parametrize("e, away, exists, refusal, reason", [
    (None, {}, True, None, "no_song"),
    ({"path": None}, {}, True, None, "no_file"),
    (HERE, {}, True, None, None),
    (HERE, {}, False, None, "not_here"),                                                       # gone since the last scan
    ({**HERE, "missing_since": "2026-12-01T10:00:00"}, {}, True, None, "not_here"),            # the scan's missing mark
    ({**HERE, "online": False}, {}, True, None, "away"),
    ({"path": "/Volumes/Stick/Crates/x.aiff", "online": True}, {"/Volumes/Stick/Crates": "unmounted"}, True, None, "away"),
    ({"path": "/Volumes/Stick/Crates/x.aiff", "online": True}, {"/Volumes/Stick/Crates": "missing"}, True, None,
     "folder_missing"),
    ({**HERE, "rekordbox_check": {"reason": "swapped"}}, {}, True, None, "check_open"),
    (HERE, {}, True, "no_trash", "no_trash"),
    ({**HERE, "online": False}, {}, True, "no_trash", "away"),                                  # its drive can't be asked
])
def test_why_not_gives_the_first_reason(e, away, exists, refusal, reason):
    assert trash.why_not(e, away, exists, refusal) == reason


def test_every_reason_has_words_and_trash_failed_says_finders_message():
    assert set(trash.REASONS) == {"no_song", "no_file", "not_here", "away", "folder_missing", "check_open", "no_trash",
                                  "finder_refused", "trash_failed", "stopped"}
    assert trash.reason_words("not_here") == "Its file isn't there now: choose Don't want it for it."
    assert trash.reason_words("away") == "Its drive isn't connected; plug it in first."
    assert trash.reason_words("folder_missing") == "Its folder isn't found; put it back first."
    assert trash.reason_words("check_open") == missing.REASONS["check_open"]
    assert trash.reason_words("no_trash") == "Its drive has no Trash, so Discjockey leaves the file alone."
    assert trash.reason_words("trash_failed", "Can't delete. (-8060)") == \
        "Finder couldn't move it to the Trash: Can't delete. (-8060)"
    assert trash.reason_words("stopped") == "Stopped before its turn."
    assert trash.reason_words("finder_refused") == (
        "macOS didn't let this app ask Finder to move files to the Trash. Allow it in System Settings › Privacy & "
        "Security › Automation, then try again.")


def test_the_reasons_are_known_to_the_outcomes_table_as_refusals_with_a_step_to_allow_finder():
    for key in trash.REASONS:
        assert outcomes.REASONS[key].outcome == "refused", key
    assert outcomes.REASONS["finder_refused"].text == trash.REASONS["finder_refused"]
    assert outcomes.person_step("allow_finder", app="Discjockey")["say"].startswith("Allow Discjockey to control Finder")


def test_the_disk_decides_a_file_that_is_gone_and_the_drive_without_a_trash(lib, monkeypatch):
    (lib.root / OWN).unlink()
    assert trash.check(lib.root, load_state(lib)["tracks"]["local:1"], {}) == "not_here"
    monkeypatch.setattr(macos_trash, "refusal", lambda path: "no_trash")
    assert trash.check(lib.root, load_state(lib)["tracks"]["local:2"], {}) == "no_trash"
    assert trash.check(lib.root, load_state(lib)["tracks"]["t3"], {}) == "no_file"
    assert trash.check(lib.root, None, {}) == "no_song"


# --- the dry run (plan §3.2, §4) ---

def test_the_preview_says_per_song_what_happens_or_why_not_in_the_order_asked(lib):
    (lib.root / OWN).unlink()
    p = preview(lib, ["t1", "nope", "local:1", "t3", "t2", "t1"])
    assert [i["track_id"] for i in p["items"]] == ["t1", "nope", "local:1", "t3", "t2"]  # a key twice counts once
    by = {i["track_id"]: i for i in p["items"]}
    assert (by["t1"]["will"], by["t1"]["reason"], by["t1"]["never"]) == (True, None, True)
    assert by["t1"]["words"] == "Goes to the Trash; never downloaded again"
    assert by["t1"]["file"] == "Vatoz Locoz - Gimme Gimme.aiff" and by["t1"]["place"] == "Crate of Hard_Bounce"
    assert (by["t1"]["artist"], by["t1"]["title"]) == ("Vatoz Locoz", "Gimme Gimme")
    assert (by["t2"]["upgrade_waiting"], by["t1"]["upgrade_waiting"]) == (True, False)
    assert (by["nope"]["reason"], by["nope"]["words"], by["nope"]["file"]) == ("no_song", trash.REASONS["no_song"], "")
    assert (by["local:1"]["reason"], by["local:1"]["will"]) == ("not_here", False)
    assert (by["t3"]["reason"], by["t3"]["words"]) == ("no_file", "This song has no file.")
    assert (p["n"], p["skipped"]) == (2, 3)
    assert p["words"] == "Moves 2 files to the Trash; 3 are skipped."


def test_the_preview_changes_nothing(lib):
    before = (lib.db_file.read_bytes(), sorted(p.name for p in lib.root.rglob("*.aiff")), in_trash())
    preview(lib, ["t1", "local:1"])
    assert (lib.db_file.read_bytes(), sorted(p.name for p in lib.root.rglob("*.aiff")), in_trash()) == before


def test_a_file_in_an_import_folder_may_go_and_its_place_is_the_folders_words(tmp_path):
    paths = make_root(tmp_path / "music")
    crates = tmp_path / "Crates"
    crates.mkdir()
    (crates / "Dj - Crate Tune.aiff").write_bytes(b"crate")
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, crates, NOW)
    state = load_state(paths)
    state["tracks"]["local:9"] = entry(artist="Dj", title="Crate Tune", duration_ms=1, folder="Crates",
                                       path=str(crates / "Dj - Crate Tune.aiff"), status="lossless", source="manual",
                                       in_playlists=False, placed_by="import", online=True)
    write_state(paths, state)
    p = trash.preview(load_state(paths), ["local:9"], paths.root, lambda path: "Crates", {}, no_rekordbox)
    assert p["items"][0]["will"] and p["items"][0]["place"] == "Crates"
    results, _ = go(paths, ["local:9"])
    assert [r.state for r in results] == ["done"] and not (crates / "Dj - Crate Tune.aiff").exists()
    assert in_trash() == ["Dj - Crate Tune.aiff"] and "local:9" not in load_state(paths)["tracks"]


def test_the_question_for_one_playlist_song(lib):
    c = preview(lib, ["t1"])["confirm"]
    assert c == {"title": "Move this file to the Trash?", "confirm_label": "Move to Trash", "tone": "danger",
                 "body": ("Discjockey forgets its song, your answers about it and any better version waiting for it. "
                          "It is in your playlists and is never downloaded again: to get it back, choose Download for "
                          "it under Never download on the Sync page. Finder's Put Back returns a file to where it was; "
                          "Discjockey then adds it as a song of your own."),
                 "files": [{"name": "Vatoz Locoz - Gimme Gimme.aiff", "place": "Crate of Hard_Bounce"}], "note": None}


def test_the_question_for_one_own_song_has_no_never_sentence(lib):
    c = preview(lib, ["local:1"])["confirm"]
    assert c["title"] == "Move this file to the Trash?"
    assert c["body"] == ("Discjockey forgets its song, your answers about it and any better version waiting for it. "
                         "Finder's Put Back returns a file to where it was; Discjockey then adds it as a song of your own.")


def test_the_question_for_several_songs_mixed_and_all_playlist(lib):
    mixed = preview(lib, ["t1", "local:1", "local:2", "t2"])["confirm"]
    assert mixed["title"] == "Move 4 files to the Trash?"
    assert mixed["body"] == ("Discjockey forgets their songs, your answers about them and any better version waiting for "
                             "them. 2 of them are in your playlists and never downloaded again: to get one back, choose "
                             "Download for it under Never download on the Sync page. Finder's Put Back returns a file to "
                             "where it was; Discjockey then adds it as a song of your own.")
    assert [f["name"] for f in mixed["files"]] == ["Vatoz Locoz - Gimme Gimme.aiff", "Mine - Own Song.aiff",
                                                   "Mine - Second Own.aiff", "Armin Hermann - Get Naughty.aiff"]
    one_of_three = preview(lib, ["t1", "local:1", "local:2"])["confirm"]["body"]
    assert "1 of them is in your playlists and never downloaded again:" in one_of_three
    everyone = preview(lib, ["t1", "t2"])["confirm"]["body"]
    assert "They are in your playlists and are never downloaded again: to get one back," in everyone


def test_the_files_listed_are_only_those_that_will_go_and_none_means_no_question(lib):
    (lib.root / OWN).unlink()
    p = preview(lib, ["local:1", "t3", "local:2"])
    assert [f["name"] for f in p["confirm"]["files"]] == ["Mine - Second Own.aiff"]
    none = preview(lib, ["local:1", "t3"], read=nothing_read)
    assert none["confirm"] is None and none["n"] == 0
    assert none["words"] == "Nothing to move: 2 files are skipped."
    assert none["rekordbox"] == {"state": "none", "writing": False, "holding": 0}


@pytest.mark.parametrize("n, skipped, done, line", [
    (1, 0, False, "Moves 1 file to the Trash."), (3, 1, False, "Moves 3 files to the Trash; 1 is skipped."),
    (2, 2, True, "Moved 2 files to the Trash; 2 are skipped."), (0, 1, False, "Nothing to move: 1 file is skipped."),
    (0, 3, True, "Nothing to move: 3 files are skipped.")])
def test_the_line_in_the_dry_runs_grammar(n, skipped, done, line):
    assert trash.summary(n, skipped, done=done) == line


# --- the rekordbox note (plan §2.6, §4) ---

def holding(lib, monkeypatch, *keys):
    """rekordbox's collection (make_master at DISCJOCKEY_REKORDBOX) holds the files of `keys`."""
    rows = [{"path": str(lib.root / load_state(lib)["tracks"][k]["path"]), "artist": "A"} for k in keys]
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(make_master(lib.root / "rb-fixture", rows).parent))


def test_rekordbox_holding_one_of_the_files_says_so(lib, monkeypatch):
    holding(lib, monkeypatch, "local:1")
    p = preview(lib, ["local:1", "local:2"], read=read_rekordbox)
    assert p["rekordbox"] == {"state": "ready", "writing": False, "holding": 1}
    assert {i["track_id"]: i["in_rekordbox"] for i in p["items"]} == {"local:1": 1, "local:2": 0}
    assert p["confirm"]["note"] == {
        "title": "In your rekordbox collection",
        "text": ("rekordbox has 1 of these files and will show it as missing. Put a file back from the Trash and "
                 "rekordbox finds it again with its cues. Removing a track in rekordbox deletes its beat grid and cues.")}


def test_rekordbox_holding_a_single_file_and_several_use_the_matching_words(lib, monkeypatch):
    holding(lib, monkeypatch, "local:1", "local:2", "t1")
    one = preview(lib, ["local:1"], read=read_rekordbox)["confirm"]["note"]["text"]
    assert one.startswith("rekordbox has this file and will show it as missing.")
    many = preview(lib, ["local:1", "local:2", "t1", "t2"], read=read_rekordbox)
    assert many["rekordbox"]["holding"] == 3
    assert many["confirm"]["note"]["text"].startswith("rekordbox has 3 of these files and will show them as missing.")


def test_a_rekordbox_that_holds_none_of_the_files_has_no_note_and_the_files_are_counted_zero(lib, monkeypatch):
    holding(lib, monkeypatch, "t2")
    p = preview(lib, ["local:1"], read=read_rekordbox)
    assert p["confirm"]["note"] is None and p["items"][0]["in_rekordbox"] == 0
    assert p["rekordbox"] == {"state": "ready", "writing": False, "holding": 0}


def test_no_rekordbox_on_this_mac_has_no_note(lib):
    p = preview(lib, ["local:1"], read=no_rekordbox)
    assert p["confirm"]["note"] is None and p["rekordbox"]["state"] == "none" and p["items"][0]["in_rekordbox"] is None


@pytest.mark.parametrize("part, why", [
    ({"state": "unreadable", "state_text": "rekordbox's library can't be read", "writing": False},
     "rekordbox didn't close normally last time; open rekordbox, quit it, and try again"),
    ({"state": "unreadable", "state_text": "rekordbox's library can't be read", "writing": True},
     "Discjockey is changing your rekordbox library in another window or the Terminal; try again when it is done")])
def test_an_unreadable_or_busy_rekordbox_says_not_checked_with_its_reason(lib, part, why):
    p = preview(lib, ["local:1"], read=lambda reading: (part, why, None))
    assert p["confirm"]["note"] == {
        "title": "rekordbox not checked",
        "text": f"Discjockey couldn't look in rekordbox's collection just now ({why}). If rekordbox uses these files, it "
                "will show them as missing."}
    assert p["rekordbox"] == {"state": "unreadable", "writing": part["writing"], "holding": 0}
    assert p["items"][0]["in_rekordbox"] is None


def test_rekordbox_is_only_asked_about_the_files_that_will_go(lib):
    (lib.root / OWN).unlink()
    asked = []

    def reader(reading):
        asked.append(reading)
        return {"state": "ready", "state_text": "", "writing": False}, None, {str(lib.root / "Library/Mine/Mine - Second Own.aiff"): 0}
    p = trash.preview(load_state(lib), ["local:1", "local:2"], lib.root, place_of, {}, reader)
    assert len(asked) == 1 and p["n"] == 1 and [i["in_rekordbox"] for i in p["items"]] == [None, 0]


# --- the run: files first, then the records (plan §2.5, D7, D11) ---

def test_the_run_sends_the_files_then_forgets_the_songs_with_never_entries_and_deletes_the_parked_file(lib):
    state0 = load_state(lib)
    t1_tokens = state0["tracks"]["t1"]["aliases"]
    seen = []
    results, state = go(lib, ["t1", "local:1", "t2"], emit=seen.append)
    assert [(r.track_id, r.state, r.reason) for r in results] == [("t1", "done", None), ("local:1", "done", None),
                                                                  ("t2", "done", None)]
    assert [r.words for r in results] == ["Goes to the Trash; never downloaded again", "Goes to the Trash",
                                          "Goes to the Trash; never downloaded again"]
    assert in_trash() == ["Armin Hermann - Get Naughty.aiff", "Mine - Own Song.aiff", "Vatoz Locoz - Gimme Gimme.aiff"]
    assert all(Path(r.trashed_to).parent == macos_trash.seam() for r in results)
    for rel in (OWN, "Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff", "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"):
        assert not (lib.root / rel).exists()
    assert not (lib.root / PARKED).exists()                                     # the parked better version goes with t2
    after = load_state(lib)
    assert set(after["tracks"]) == {"t3", "local:2"}
    assert set(after["never"]) >= {"t1", "t2"} and "local:1" not in after["never"]
    assert after["never"]["t1"]["tokens"] == ["t1", *t1_tokens] and after["never"]["t1"]["folder"] == "Hard_Bounce"
    assert after["pending"] == [] and state["pending"] == []
    assert after["never"]["t1"]["at"] == "2026-12-08"
    songs = [("t1", "Vatoz Locoz – Gimme Gimme"), ("local:1", "Mine – Own Song"), ("t2", "Armin Hermann – Get Naughty"),
             (None, None)]
    assert [e for e in seen if isinstance(e, events.BatchProgress)] == [
        events.BatchProgress(0, n, 3, key, name, "Moving to the Trash", f"{n} of 3 moved")
        for n, (key, name) in enumerate(songs)]


def test_the_run_logs_each_song_with_where_its_file_went(lib):
    results, _ = go(lib, ["t1", "local:1"])
    lines = [x for x in log(lib) if x["operation"] == "moved to the Trash"]
    assert [(x["track_id"], x["result"]) for x in lines] == [("t1", "done"), ("local:1", "done")]
    assert [x["message"] for x in lines] == [f"Moved to the Trash: {r.trashed_to}" for r in results]
    assert str(macos_trash.seam()) in lines[0]["message"]


def test_the_result_words_and_dict(lib):
    results, _ = go(lib, ["t1", "t3", "local:1"])
    assert trash.run_words(results) == "Moved 2 files to the Trash; 1 is skipped."
    skipped = results[1].to_dict()
    assert skipped == {"track_id": "t3", "state": "skipped", "reason": "no_file", "words": "This song has no file.",
                       "trashed_to": None}
    assert set(results[0].to_dict()) == {"track_id", "state", "reason", "words", "trashed_to"}


def test_the_songs_file_row_is_gone_after_the_save_and_nothing_else_of_the_library_is_touched(lib):
    keep = {"Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff", "Mine/Mine - Second Own.aiff"}
    go(lib, ["t1", "local:1"])
    rows = file_rows(lib)
    assert not any("Gimme" in r or "Own Song" in r for r in rows) and keep <= set(rows)
    assert (lib.root / "Library/Mine/Mine - Second Own.aiff").read_bytes() == b"own local:2"


def test_a_song_asked_again_at_the_run_that_changed_since_the_preview_is_skipped_and_not_journaled(lib):
    (lib.root / OWN).unlink()
    results, state = go(lib, ["local:1"])
    assert [(r.state, r.reason) for r in results] == [("skipped", "not_here")]
    assert load_state(lib)["pending"] == [] and "local:1" in load_state(lib)["tracks"] and in_trash() == []
    assert trash.run_words(results) == "Nothing to move: 1 file is skipped."


def test_a_song_with_an_open_rekordbox_check_stays(lib):
    state = load_state(lib)
    state["tracks"]["local:1"]["rekordbox_check"] = {"reason": "swapped"}
    write_state(lib, state)
    results, _ = go(lib, ["local:1"])
    assert results[0].reason == "check_open" and (lib.root / OWN).exists() and "local:1" in load_state(lib)["tracks"]


def test_a_song_whose_send_failed_keeps_its_record_and_file_and_the_others_go(lib, monkeypatch):
    real = macos_trash.send

    def send(path):
        if "Gimme" in str(path):
            raise macos_trash.TrashRefused("trash_failed", "Can't delete. (-8060)")
        return real(path)
    monkeypatch.setattr(macos_trash, "send", send)
    results, _ = go(lib, ["t1", "local:1"])
    assert [(r.state, r.reason) for r in results] == [("skipped", "trash_failed"), ("done", None)]
    assert results[0].words == "Finder couldn't move it to the Trash: Can't delete. (-8060)"
    after = load_state(lib)
    assert "t1" in after["tracks"] and "t1" not in after.get("never", {}) and "local:1" not in after["tracks"]
    assert (lib.root / "Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff").exists() and after["pending"] == []


def test_stop_between_files_leaves_the_rest_with_their_songs(lib, monkeypatch):
    token = CancelToken()
    real = macos_trash.send
    sent = []

    def send(path):
        sent.append(path)
        done = real(path)
        token.cancel()  # Stop pressed while the first file was going
        return done
    monkeypatch.setattr(macos_trash, "send", send)
    results, _ = go(lib, ["t1", "local:1", "local:2"], cancel=token)
    assert [(r.state, r.reason) for r in results] == [("done", None), ("skipped", "stopped"), ("skipped", "stopped")]
    assert results[1].words == "Stopped before its turn." and len(sent) == 1
    after = load_state(lib)
    assert set(after["tracks"]) >= {"local:1", "local:2"} and "t1" not in after["tracks"] and after["pending"] == []
    assert (lib.root / OWN).exists()


def test_finder_refused_stops_the_run_and_forgets_nothing_for_files_not_sent(lib, monkeypatch):
    real = macos_trash.send

    def send(path):
        if "Own Song" in str(path):
            raise macos_trash.TrashRefused("finder_refused", "Not authorized (-1743)")
        return real(path)
    monkeypatch.setattr(macos_trash, "send", send)
    results, _ = go(lib, ["t1", "local:1", "local:2", "t2"])
    assert [(r.state, r.reason) for r in results] == [("done", None), ("skipped", "finder_refused"),
                                                     ("skipped", "finder_refused"), ("skipped", "finder_refused")]
    assert all(r.words == trash.REASONS["finder_refused"] for r in results[1:])
    after = load_state(lib)
    assert set(after["tracks"]) == {"t2", "t3", "local:1", "local:2"} and after["pending"] == []
    assert in_trash() == ["Vatoz Locoz - Gimme Gimme.aiff"] and (lib.root / PARKED).exists()


def test_an_interrupt_between_files_still_forgets_the_songs_whose_file_went(lib, monkeypatch):
    real = macos_trash.send

    def send(path):
        if "Own Song" in str(path):
            raise KeyboardInterrupt
        return real(path)
    monkeypatch.setattr(macos_trash, "send", send)
    with pytest.raises(KeyboardInterrupt):
        go(lib, ["t1", "local:1"])
    after = load_state(lib)
    assert "t1" not in after["tracks"] and "t1" in after["never"] and "local:1" in after["tracks"] and after["pending"] == []


def test_the_step_is_journaled_before_the_first_file_goes(lib, monkeypatch):
    real = macos_trash.send
    seen = []

    def send(path):
        with db.connect(lib.db_file, read_only=True) as conn:
            seen.append(db.pending_ops(conn))
        return real(path)
    monkeypatch.setattr(macos_trash, "send", send)
    go(lib, ["t1", "local:1"])
    [op] = seen[0]
    assert (op["kind"], op["songs"]) == ("trash", {"t1": {"path": "Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff"},
                                                   "local:1": {"path": OWN}})
    assert op["op_id"] and sorted(library.op_paths(op)) == sorted(
        [OWN, "Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff"])
    with db.connect(lib.db_file, read_only=True) as conn:
        assert db.pending_ops(conn) == []


def plan_of(paths, state, *lines):
    return plan(list(lines), state, [e["path"] for e in state["tracks"].values() if e.get("path")], PLAN_DAY)


def test_an_own_song_that_a_question_asks_about_leaves_to_do_when_it_is_trashed(lib):
    """Plan §5: "Is this the same song?" names an own file; with the file gone and the song forgotten the question is stale."""
    other = tr("n1", "Own Song", "Another Artist", 181000)               # plausibly the own song, not certainly
    line = pl("Mine", other)
    [q] = plan_of(lib, load_state(lib), line).questions
    assert (q.song_key, q.own_key) == ("n1", "local:1")
    results, state = go(lib, ["local:1"])
    assert [r.state for r in results] == ["done"] and "local:1" not in state["tracks"]
    assert plan_of(lib, state, line).questions == []


def test_trashing_one_song_of_a_duplicate_pair_dissolves_the_pair_at_the_next_plan(lib):
    state = load_state(lib)
    state["tracks"]["local:3"] = own("Gimme Gimme", 3)                    # certainly t1's song: the same name and length
    state["tracks"]["local:3"].update(artist="Vatoz Locoz", duration_ms=156000)
    write(lib, state["tracks"]["local:3"]["path"], b"the same song, another copy")
    write_state(lib, state)
    line = pl("Hard_Bounce", tr("t1", "Gimme Gimme", "Vatoz Locoz", 156000))
    [group] = plan_of(lib, load_state(lib), line).duplicates
    assert group.why == "same_song" and len(group.file_ids) == 2
    results, state = go(lib, ["local:3"])
    assert [r.state for r in results] == ["done"]
    assert plan_of(lib, state, line).duplicates == [] and "t1" in state["tracks"]


def test_a_song_already_on_never_download_gets_one_entry_with_the_tokens_merged_and_todays_day(lib):
    state = load_state(lib)
    state["tracks"]["t1"]["aliases"] = ["alias-1"]
    state["never"] = {"t1": {"artist": "Old", "title": "Old", "folder": "Z", "at": "2026-01-01", "tokens": ["t1", "old-2"]}}
    write_state(lib, state)
    results, state = go(lib, ["t1"])
    assert [r.state for r in results] == ["done"]
    assert list(state["never"]) == ["t1"] and state["never"]["t1"]["at"] == NOW.date().isoformat()
    assert state["never"]["t1"]["tokens"] == ["t1", "alias-1", "old-2"] and state["never"]["t1"]["artist"] == "Vatoz Locoz"
    assert "t1" not in load_state(lib)["tracks"] and load_state(lib)["never"] == state["never"]


# --- crash and recovery (D11) ---

def crashed(lib, keys, sent):
    """A run that journaled `keys` and sent the files of `sent`, then died before any save."""
    state = library.open_state(lib)
    op = {"kind": "trash", "label": trash.JOB_LABEL, "songs": {k: {"path": state["tracks"][k]["path"]} for k in keys}}
    library.journal_op(lib, state, op)
    for key in sent:
        macos_trash.send(lib.root / state["tracks"][key]["path"])


def test_recovery_forgets_the_song_whose_file_went_keeps_the_other_and_is_a_no_op_the_second_time(lib):
    crashed(lib, ["t1", "local:1"], sent=["t1"])
    state = library.open_state(lib)
    assert [op["kind"] for op in state["pending"]] == ["trash"]
    messages = library.recover_pending(lib, state)
    assert messages == [("Finished an interrupted Move to Trash: forgot 1 of 2; the others keep their files.", True)]
    after = load_state(lib)
    assert set(after["tracks"]) == {"t2", "t3", "local:1", "local:2"} and "t1" in after["never"]
    assert after["pending"] == [] and (lib.root / OWN).exists()
    assert [x["message"] for x in log(lib) if x["operation"] == "moved to the Trash"] == [trash.RECOVERED_NOTE]
    fresh = library.open_state(lib)
    assert library.recover_pending(lib, fresh) == [] and load_state(lib) == after


def test_recovery_of_every_song_gone_says_so_and_deletes_the_parked_file(lib):
    crashed(lib, ["t2", "local:2"], sent=["t2", "local:2"])
    messages = library.recover_pending(lib, library.open_state(lib))
    assert messages == [("Finished an interrupted Move to Trash: forgot 2 songs.", True)]
    after = load_state(lib)
    assert set(after["tracks"]) == {"t1", "t3", "local:1"} and "t2" in after["never"] and not (lib.root / PARKED).exists()


def test_recovery_when_no_file_went_keeps_every_song_and_drops_the_step(lib):
    crashed(lib, ["t1", "local:1"], sent=[])
    messages = library.recover_pending(lib, library.open_state(lib))
    assert messages == [(trash.NOTHING_WENT, True)]
    after = load_state(lib)
    assert {"t1", "local:1"} <= set(after["tracks"]) and after["pending"] == [] and not after.get("never")


def test_a_file_put_back_before_the_recovery_keeps_its_song(lib):
    crashed(lib, ["local:1"], sent=["local:1"])
    shutil.move(str(macos_trash.seam() / "Mine - Own Song.aiff"), str(lib.root / OWN))
    library.recover_pending(lib, library.open_state(lib))
    assert "local:1" in load_state(lib)["tracks"]


def test_a_song_the_records_no_longer_hold_or_whose_path_changed_is_left_alone(lib):
    crashed(lib, ["local:1", "local:2"], sent=["local:1", "local:2"])
    state = library.open_state(lib)
    state["tracks"]["local:1"]["path"] = "Library/Mine/Mine - Elsewhere.aiff"
    del state["tracks"]["local:2"]
    library.save_state(lib, state)
    messages = library.recover_pending(lib, library.open_state(lib))
    assert messages == [(trash.NOTHING_WENT, True)]
    after = load_state(lib)
    assert after["pending"] == [] and after["tracks"]["local:1"]["path"] == "Library/Mine/Mine - Elsewhere.aiff"
    assert not after.get("never")


def test_recovery_waits_for_a_drive_that_is_not_connected_and_decides_the_connected_songs(tmp_path):
    paths = make_root(tmp_path)
    stick = Path("/Volumes/Discjockey Test Stick Not Mounted/Crates")
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, stick, NOW)
    state = load_state(paths)
    for n, name in enumerate(("A", "B"), start=1):
        state["tracks"][f"local:{n}"] = entry(artist=name, title="Song", duration_ms=1, folder="Crates", status="lossless",
                                              source="manual", in_playlists=False, placed_by="import",
                                              path=str(stick / f"{name} - Song.aiff"), online=False)
    write_state(paths, state)
    state = library.open_state(paths)
    op = {"kind": "trash", "label": trash.JOB_LABEL,
          "songs": {"local:1": {"path": str(stick / "A - Song.aiff")}, "t1": {"path": state["tracks"]["t1"]["path"]}}}
    library.journal_op(paths, state, op)
    macos_trash.send(paths.root / state["tracks"]["t1"]["path"])  # the connected file went; the drive's file can't be known
    messages = library.recover_pending(paths, library.open_state(paths))
    assert len(messages) == 1 and messages[0][1] is False and "isn't connected" in messages[0][0]
    after = load_state(paths)
    assert "t1" not in after["tracks"] and "t1" in after["never"] and "local:1" in after["tracks"]
    [kept] = after["pending"]
    assert kept["songs"] == {"local:1": {"path": str(stick / "A - Song.aiff")}}   # only the song still to decide stays journaled
    with db.connect(paths.db_file, read_only=True) as conn:
        assert [o["songs"] for o in db.pending_ops(conn)] == [kept["songs"]]
    # the drive's file is on a drive that isn't connected: a later start asks again and still waits, forgetting nothing
    again = library.recover_pending(paths, library.open_state(paths))
    assert len(again) == 1 and again[0][1] is False and "local:1" in load_state(paths)["tracks"]


def test_a_scan_does_not_run_while_the_step_is_pending_so_it_cannot_mark_the_files_missing(lib):
    crashed(lib, ["t1"], sent=["t1"])
    summary = library.scan_library(lib)
    assert (summary.missing, summary.new) == (0, 0)
    assert "t1" in load_state(lib)["tracks"] and not load_state(lib)["tracks"]["t1"].get("missing_since")


def test_the_pending_step_names_its_files_so_no_new_file_takes_their_names(lib):
    crashed(lib, ["t1", "local:1"], sent=[])
    state = load_state(lib)
    reserver = library.NameReserver(lib.root, state)
    assert reserver.is_taken(OWN) and reserver.is_taken("Library/Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff")


# --- Put Back (D12): a file back from the Trash is a new song of the user's own ---

@needs_ffmpeg
def test_a_file_put_back_from_the_trash_becomes_a_new_own_song_at_its_old_place(tmp_path):
    paths = library.Paths(tmp_path / "music", support=tmp_path / ".support")
    paths.library.mkdir(parents=True)
    library.save_state(paths, library.empty_state())
    folder = tmp_path / "Example Drive" / "Music"
    folder.mkdir(parents=True)
    write_aiff(folder / "Example Artist - Song 1.aiff", music(1, seed=1))
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, folder, NOW)
    run_import(paths, Fakes())
    [(key, song)] = [(k, e) for k, e in load_state(paths)["tracks"].items() if k.startswith("local:")]
    old = song["path"]
    results, _ = go(paths, [key])
    assert results[0].state == "done" and not Path(old).exists() and key not in load_state(paths)["tracks"]
    shutil.move(results[0].trashed_to, old)  # Put Back
    run_import(paths, Fakes())
    again = {k: e for k, e in load_state(paths)["tracks"].items() if k.startswith("local:")}
    assert len(again) == 1 and next(iter(again.values()))["path"] == old and not next(iter(again.values()))["in_playlists"]


def real_library(tmp_path, *names):
    """A music folder whose Library/ holds a real AIFF at each of `names` (paths below Library/)."""
    paths = library.Paths(tmp_path / "music", support=tmp_path / ".support")
    paths.library.mkdir(parents=True)
    for i, name in enumerate(names, 1):
        (paths.library / name).parent.mkdir(parents=True, exist_ok=True)
        write_aiff(paths.library / name, music(1, seed=i))
    return paths


@needs_ffmpeg
def test_an_own_song_put_back_into_a_library_folder_becomes_an_own_song_at_its_old_place(tmp_path):
    """D12 for the Library-kind folder: a file dropped into Library/ by hand is the user's own song, and so is one put
    back there from the Trash (the rehearsal's R5: it stayed an invisible unlinked row)."""
    paths = real_library(tmp_path, "Mine/Example Artist - Song 1.aiff")
    library.save_state(paths, library.empty_state())
    run_import(paths, Fakes())                                       # the dropped file is a song of its own
    [(key, song)] = [(k, e) for k, e in load_state(paths)["tracks"].items() if k.startswith("local:")]
    old = song["path"]
    assert old == "Library/Mine/Example Artist - Song 1.aiff" and song["placed_by"] == "import"
    results, _ = go(paths, [key])
    assert results[0].state == "done" and not (paths.root / old).exists() and key not in load_state(paths)["tracks"]
    shutil.move(results[0].trashed_to, paths.root / old)             # Put Back
    run_import(paths, Fakes())
    [(_, again)] = [(k, e) for k, e in load_state(paths)["tracks"].items() if k.startswith("local:")]
    assert again["path"] == old and not again["in_playlists"] and again["placed_by"] == "import"
    assert file_rows(paths) == ["Mine/Example Artist - Song 1.aiff"]    # one row, tidy-up leaves it where it is


def trashed_playlist_song(tmp_path):
    """A playlist song with its real file in Library/, trashed (it is on Never download), then put back: (paths, its
    old place)."""
    name = "Hard_Bounce/Vatoz Locoz - Gimme Gimme.aiff"
    paths = real_library(tmp_path, name)
    state = library.empty_state()
    state["tracks"]["t1"] = entry(artist="Vatoz Locoz", title="Gimme Gimme", duration_ms=61000, folder="Hard_Bounce",
                                  path=f"Library/{name}", status="lossless", source="qobuz", source_id="q1",
                                  source_format="flac")
    write_state(paths, state)
    results, state = go(paths, ["t1"])
    assert results[0].state == "done" and "t1" in state["never"] and "t1" not in state["tracks"]
    shutil.move(results[0].trashed_to, paths.library / name)         # Put Back
    run_import(paths, Fakes())
    return paths, f"Library/{name}"


@needs_ffmpeg
def test_a_playlist_song_put_back_and_taken_off_never_download_is_linked_to_its_file_not_downloaded_again(tmp_path):
    paths, old = trashed_playlist_song(tmp_path)
    state = load_state(paths)
    [own_key] = [k for k in state["tracks"] if k.startswith("local:")]
    assert state["tracks"][own_key]["path"] == old and "t1" in state["never"]
    state["never"].pop("t1")                                         # Download on the Sync page
    certain = plan_of(paths, state, pl("Hard_Bounce", tr("t1", "Gimme Gimme", "Vatoz Locoz", 61000)))
    assert [a.kind for a in certain.actions] == [] and certain.questions == []
    linked = certain.state["tracks"][own_key]                        # the own song is the playlist song now, at its place
    assert linked["path"] == old and linked["aliases"] == ["t1"] and linked["in_playlists"] is True


@needs_ffmpeg
def test_a_playlist_song_put_back_and_taken_off_never_download_asks_when_the_file_is_only_plausibly_it(tmp_path):
    paths, old = trashed_playlist_song(tmp_path)
    state = load_state(paths)
    [own_key] = [k for k in state["tracks"] if k.startswith("local:")]
    state["never"].pop("t1")
    plausible = plan_of(paths, state, pl("Hard_Bounce", tr("t1", "Gimme Gimme", "Someone Else", 62000)))
    [q] = plausible.questions
    assert (q.song_key, q.own_key) == ("t1", own_key) and not [a for a in plausible.actions if a.kind == "acquire"]


# --- the names the log and the history know ---

def test_the_operation_name_is_known_to_the_history_with_its_cant_undo_words():
    from discjockey import words
    from discjockey.hub import history
    assert trash.OPERATION == "moved to the Trash"
    assert trash.OPERATION in history.OPERATIONS and trash.OPERATION in words.OPERATION_WORDS
    assert history._CANT[trash.OPERATION] == words.TRASH_CANT and "Put Back" in words.TRASH_CANT
    assert words.JOB_TITLES["trash"] == "Move to Trash" == words.job_title("trash")


def test_the_pending_step_of_the_journal_is_the_songs_files(lib):
    op = {"kind": "trash", "songs": {"a": {"path": "Library/A/a.aiff"}, "b": {"path": "/Volumes/X/b.aiff"}}}
    assert library.op_paths(op) == ["Library/A/a.aiff", "/Volumes/X/b.aiff"]

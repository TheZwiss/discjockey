"""The bridge side of issue 33 stage B (plan rekordbox B §4, §5.2 B7): upgrades as lists, the Same track batch as a job
with progress, Stop and Resume, `rekordbox_open` as a problem, Upgrade all, batch undo, the batch check item on
To-do, the upgrade block's new fields and the cached rekordbox state. A fixture rekordbox and a tmp music folder
(`batch_helpers.make_lib`); the services are replaced, so nothing real is touched."""
from __future__ import annotations

import shutil

import pytest

from batch_helpers import DIFFERENT, make_lib, needs_ffmpeg
from convert_helpers import EXACT, FIXTURES, NOW, song
from discjockey import batches, db, macos_trash, missing, rekordbox, trash, upgrades, words
from discjockey.events import BatchProgress
from discjockey.hub.api import CliApi
from discjockey.library import load_state, save_state
from discjockey.rekordbox.lock import writer_lock
from hub_helpers import window, make_api, wait_job

pytestmark = needs_ffmpeg


class Rekordbox:
    """The hub's view of rekordbox for one test: whether it runs, and the fixture library."""

    def __init__(self, lib, running=False):
        self.lib, self.running = lib, running

    def services(self, **kw):
        return {"compare": lambda a, b: EXACT, "rekordbox_running": lambda: self.running,
                "rekordbox_place": lambda: self.lib.place, **kw}


@pytest.fixture
def hub(tmp_path, monkeypatch):
    def build(kinds, running=False, **kw):
        lib = make_lib(tmp_path, monkeypatch, kinds)
        rb = Rekordbox(lib, running)
        api, rec = make_api(lib.paths, **rb.services(**kw))
        return lib, rb, api, rec
    return build


def group(api, key, show_hidden=False):
    return next((g for g in api.todo("all", show_hidden)["groups"] if g["key"] == key), None)


def progress(rec):
    return [(e.batch_id, e.done, e.total, e.track_id) for e in rec.events if isinstance(e, BatchProgress)]


def test_upgrade_takes_a_list_of_song_keys(hub):
    lib, rb, api, rec = hub(["mp3"])
    for bad in ("t0aaaaaaa", [], [3], None, ["t0aaaaaaa", ""]):
        assert api.upgrade(bad, "same_track")["kind"] == "refused"
    assert api.upgrade(lib.tracks, "explode")["kind"] == "refused"
    assert api.undo_upgrade("t0aaaaaaa")["kind"] == "refused"
    assert api.rekordbox_checked([])["kind"] == "refused"
    assert api.batch_resume(99)["kind"] == "refused" and api.batch_undo(True)["kind"] == "refused"


def test_same_track_for_a_list_is_one_batch_with_progress(hub):
    lib, rb, api, rec = hub(["mp3", "aiff"])
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert f.ok and f.kind == "upgrade_batch"
    r = f.result
    assert (r["state"], r["total"], r["done"], r["skipped"], r["failed"], r["recovered"]) == ("done", 2, 2, 0, 0, [])
    assert set(r) == {"batch", "state", "stop_reason", "total", "done", "skipped", "failed", "results", "backup",
                      "recovered"}
    assert [i["state"] for i in r["results"]] == ["done", "done"] and r["backup"]
    assert [p[1:] for p in progress(rec)] == [(0, 2, lib.tracks[0]), (1, 2, lib.tracks[1]), (2, 2, None)]
    assert lib.entry(0)["path"].endswith(".aiff") and lib.row(0)["FileType"] == 12
    with db.connect(lib.paths.db_file) as conn:
        assert db.aiff_batch(conn, r["batch"]).started_by == "user"


def test_one_track_is_a_list_of_one_and_a_refusal_keeps_its_words(hub):
    lib, rb, api, rec = hub(["stale"])
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem, f.kind) == (False, "refused", "upgrade_batch")
    assert f.result["skipped"] == 1 and f.result["results"][0]["reason"] == "needs_choice"


def test_rekordbox_open_stops_a_batch_and_resume_finishes_it(hub):
    lib, rb, api, rec = hub(["mp3", "mp3"], running=True)
    before = lib.dump()
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem) == (False, "rekordbox_open") and "Quit rekordbox" in f.message
    r = f.result
    assert (r["state"], r["stop_reason"], r["done"]) == ("stopped", "rekordbox_open", 0)
    assert [i["state"] for i in r["results"]] == ["planned", "planned"] and lib.dump() == before
    assert group(api, "upgrade_ready")["stopped"] == {"batch_id": r["batch"], "left": 2}
    rb.running = False                                  # the user quit rekordbox
    f = wait_job(api, rec, api.batch_resume(r["batch"]))
    assert f.ok and f.kind == "batch_resume" and (f.result["state"], f.result["done"]) == ("done", 2)
    assert group(api, "upgrade_ready") is None


def test_a_single_track_meeting_rekordbox_open_leaves_nothing_to_resume(hub):
    lib, rb, api, rec = hub(["mp3"], running=True)
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem) == (False, "rekordbox_open")
    assert f.result["state"] == "done" and f.result["results"][0]["reason"] == "rekordbox_open"
    ready = group(api, "upgrade_ready")
    assert ready["stopped"] is None and ready["items"][0]["same_track"] is None   # still there to try again


def test_stop_ends_the_batch_after_the_item_in_work_and_resume_does_the_rest(hub):
    stop = []
    lib, rb, api, rec = hub(["mp3", "mp3"], compare=lambda a, b: stop.append(api.stop()) or EXACT)
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem, f.message) == (False, "stopped", "Stopped after 1 of 2.")
    assert [i["state"] for i in f.result["results"]] == ["done", "planned"] and f.result["stop_reason"] == "stop"
    assert group(api, "upgrade_ready")["stopped"]["left"] == 1
    f = wait_job(api, rec, api.batch_resume(f.result["batch"]))
    assert f.ok and (f.result["done"], f.result["state"]) == (2, "done")


def test_busy_rekordbox_lock_is_a_busy_problem_with_the_batch(hub):
    from discjockey.rekordbox import session as rbsession
    lib, rb, api, rec = hub(["mp3", "aiff"])
    with rbsession.writer_lock(lib.paths.support):
        f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem, f.message) == (False, "busy", rbsession.BUSY)
    assert (f.result["state"], f.result["stop_reason"]) == ("stopped", "busy")


def test_upgrade_all_takes_what_the_list_counts_and_starts_as_upgrade_all(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "stale"])
    ready = group(api, "upgrade_ready")
    assert ready["all"] == {"n": 2, "m": 1, "k": 0, "ids": lib.tracks} and ready["stopped"] is None
    assert (ready["head_action"]["id"], ready["head_action"]["label"], ready["head_action"]["command"]) == (
        "upgrade_all", "Upgrade all · 2", "upgrade apply --all")
    assert [i["same_track"] for i in ready["items"]] == [None, None, "needs_choice"]
    f = wait_job(api, rec, api.upgrade_all())
    assert f.ok and f.kind == "upgrade_batch" and (f.result["total"], f.result["done"]) == (2, 2)
    with db.connect(lib.paths.db_file) as conn:
        assert db.aiff_batch(conn, f.result["batch"]).started_by == "upgrade_all"
    assert group(api, "upgrade_ready")["all"] == {"n": 0, "m": 1, "k": 0, "ids": [lib.tracks[2]]}
    assert group(api, "upgrade_ready")["head_action"] is None
    assert window(api.upgrade_all()) == {"ok": False, "kind": "refused", "message": "None of these can be upgraded right now."}


def test_the_checks_of_a_batch_are_one_item_and_batch_undo_puts_them_back(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "mp3_free"])
    r = wait_job(api, rec, api.upgrade(lib.tracks, "same_track")).result
    todo = api.todo()
    check = group(api, "rekordbox_check")
    [item] = check["items"]
    assert item["key"] == item["track_id"] == f"batch:{r['batch']}" and item["group"] == "rekordbox_check"
    b = item["batch"]
    assert (b["id"], b["size"], len(b["tracks"])) == (r["batch"], 3, 3) and b["started"]
    assert b["aiff_id"] == f"aiff:{r['batch']}"  # the id `check done --batch` takes
    assert [t["track_id"] for t in b["tracks"]] == lib.tracks and all(t["can_undo"] for t in b["tracks"])
    assert [t["check"]["batch"] for t in b["tracks"]] == [{"id": r["batch"], "size": 3}] * 3
    mp3, aiff, free = (t["check"] for t in b["tracks"])
    assert (mp3["reason"], mp3["reload_tag"], mp3["rekordbox"]) == ("repointed", False, {"entries": 1, "kept": []})
    assert (aiff["reason"], aiff["rekordbox"]["entries"]) == ("swapped", 1) and free["rekordbox"] is None
    assert todo["chips"]["rekordbox_check"] == 1 and todo["chips"]["all"] == 1       # a batch counts as one to-do
    rb.running = True                                                                  # undo needs rekordbox closed
    f = wait_job(api, rec, api.batch_undo(r["batch"]))
    assert (f.ok, f.problem) == (False, "rekordbox_open") and f.result["undone"] == 0
    assert {x["state"] for x in f.result["results"]} == {"waiting"}
    rb.running = False
    f = wait_job(api, rec, api.batch_undo(r["batch"]))
    assert f.ok and f.kind == "batch_undo" and (f.result["batch"], f.result["undone"], f.result["total"]) == (r["batch"], 3, 3)
    assert [x["track"] for x in f.result["results"]] == lib.tracks[::-1]               # newest first
    assert group(api, "rekordbox_check") is None and group(api, "upgrade_ready")["all"]["n"] == 3


def test_undo_upgrade_takes_a_list_and_fails_refused_when_nothing_could_be_undone(hub):
    lib, rb, api, rec = hub(["mp3", "aiff"])
    wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    f = wait_job(api, rec, api.undo_upgrade(lib.tracks))
    assert f.ok and f.kind == "undo_upgrade" and (f.result["undone"], f.result["batch"]) == (2, None)
    f = wait_job(api, rec, api.undo_upgrade(lib.tracks[:1]))                  # nothing left to undo
    assert (f.ok, f.problem) == (False, "refused") and f.message == f.result["results"][0]["message"]
    f = wait_job(api, rec, api.undo_upgrade(lib.tracks))
    assert (f.ok, f.problem, f.message) == (False, "refused", "None of these could be undone.")


def test_checked_for_a_list_ends_their_undo(hub):
    lib, rb, api, rec = hub(["mp3", "aiff"])
    wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    f = wait_job(api, rec, api.rekordbox_checked([*lib.tracks, "nope"]))
    assert f.ok and f.kind == "rekordbox_checked"
    assert (f.result["checked"], f.result["not_checked"]) == (lib.tracks, ["nope"])
    assert all(load_state(lib.paths)["tracks"][t]["rekordbox_check"] is None for t in lib.tracks)
    f = wait_job(api, rec, api.rekordbox_checked(lib.tracks))
    assert (f.ok, f.problem) == (False, "changed")


def test_new_track_and_discard_name_the_song_with_the_house_dash(hub):
    lib, rb, api, rec = hub(["mp3", "mp3"])
    state = load_state(lib.paths)
    for key in lib.tracks:
        state["tracks"][key].update(artist="Artist", title="Song - Radio Edit")  # its own hyphen stays
    save_state(lib.paths, state)
    wait_job(api, rec, api.upgrade(lib.tracks[:1], "discard"))
    api.todo()
    wait_job(api, rec, api.upgrade(lib.tracks[1:], "new_track"))
    assert [e.name for e in rec.events if isinstance(e, BatchProgress) and e.name] == ["Artist – Song - Radio Edit"] * 2


def test_new_track_and_discard_run_a_list_one_after_the_other(hub):
    lib, rb, api, rec = hub(["mp3", "mp3", "mp3"])
    f = wait_job(api, rec, api.upgrade([*lib.tracks[:2], "nope"], "discard"))
    assert f.ok and f.kind == "upgrade_discard" and f.result["batch"] is None
    assert (f.result["total"], f.result["done"], f.result["skipped"]) == (3, 2, 1)
    assert [(i["state"], i["reason"]) for i in f.result["results"]] == [("done", None)] * 2 + [("skipped", "no_upgrade")]
    assert [p[1:] for p in progress(rec)][-1] == (3, 3, None) and progress(rec)[0][0] == 0
    assert not lib.entry(0)["upgrade"] and lib.entry(2)["upgrade"]
    api.todo()                                                                    # the page shows the track
    f = wait_job(api, rec, api.upgrade(lib.tracks[2:], "new_track"))               # one track: the old single-track call
    assert f.ok and f.kind == "upgrade_add_new" and f.result["done"] == 1 and f.result["results"][0]["path"]
    f = wait_job(api, rec, api.upgrade(lib.tracks[:1], "discard"))               # no upgrade waits any more
    assert (f.ok, f.problem) == (False, "changed")


def test_stop_between_the_tracks_of_a_list_keeps_the_rest_planned(hub):
    lib, rb, api, rec = hub(["mp3", "mp3"], compare=lambda a, b: (api.stop(), EXACT)[1])
    f = wait_job(api, rec, api.upgrade(lib.tracks, "new_track"))
    assert (f.ok, f.problem, f.message) == (False, "stopped", "Stopped after 1 of 2."), f.result
    assert [i["state"] for i in f.result["results"]] == ["done", "planned"], f.result["results"]
    assert f.result["batch"] is None


def test_the_upgrade_block_says_how_same_track_goes_and_why_not(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "stale"])
    ups = [api.track(t)["track"]["upgrade"] for t in lib.tracks]
    assert [(u["swap_possible"], u["swap_how"], u["why_not"]) for u in ups] == [
        (True, "new_aiff", None), (True, "in_place", None), (False, "new_aiff", "needs_choice")]
    assert ups[0]["rekordbox"] == {"state": "ready", "running": False} and ups[0]["auto_refused"] is None


def test_an_unreadable_library_blocks_same_track_for_other_formats_only(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    lib.place.db.write_bytes(b"not a database")
    api, rec = make_api(lib.paths, compare=lambda a, b: EXACT, rekordbox_running=lambda: False,
                        rekordbox_place=lambda: lib.place)
    ups = [api.track(t)["track"]["upgrade"] for t in lib.tracks]
    assert [(u["swap_possible"], u["why_not"]) for u in ups] == [(False, "rekordbox_unreadable"), (True, None)]
    assert ups[0]["rekordbox"]["state"] == "unreadable"
    assert group(api, "upgrade_ready")["all"] == {"n": 1, "m": 0, "k": 1, "ids": lib.tracks}


def test_the_rekordbox_state_is_read_once_per_change_of_master_db(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3"])
    calls = []
    real = rekordbox.status
    monkeypatch.setattr(rekordbox, "status", lambda *a, **k: calls.append(1) or real(*a, **k))
    api.todo(), api.track(lib.tracks[0]), api.todo()
    assert len(calls) == 1
    rb.running = True                                       # rekordbox opened: another answer
    api.todo()
    assert len(calls) == 2
    with open(lib.place.db, "ab") as f:                     # master.db changed (size and time)
        f.write(b"\0")
    api.todo()
    assert len(calls) == 3
    api.todo()
    assert len(calls) == 3


def test_the_state_is_not_read_while_a_writer_holds_rekordbox_lock(hub, monkeypatch):
    """A writer of any Discjockey process (a batch's session, a recovery) holds `rekordbox.lock`: a reader never opens
    master.db then and answers its last value; a write job that holds no rekordbox session does not stop the read."""
    lib, rb, api, rec = hub(["mp3"])
    calls = []
    real = rekordbox.status
    monkeypatch.setattr(rekordbox, "status", lambda *a, **k: calls.append(1) or real(*a, **k))
    api.todo()
    assert len(calls) == 1
    rb.running = True                                       # rekordbox opened ...
    with open(lib.place.db, "ab") as f:                     # ... and master.db changed
        f.write(b"\0")
    with writer_lock(lib.paths.support):                    # another process (here: another descriptor) writes
        answer = api.todo()
        assert len(calls) == 1 and answer["groups"]         # the last value, no open
    api.todo()                                              # the writer is done: the new state is read
    assert len(calls) == 2


def test_upgrade_all_tried_again_leaves_one_stopped_batch(hub):
    lib, rb, api, rec = hub(["mp3", "mp3"], running=True)
    first = wait_job(api, rec, api.upgrade_all()).result
    second = wait_job(api, rec, api.upgrade_all()).result
    assert first["batch"] != second["batch"] and second["state"] == "stopped"
    assert group(api, "upgrade_ready")["stopped"] == {"batch_id": second["batch"], "left": 2}   # one Resume
    with db.connect(lib.paths.db_file) as conn:
        old = db.aiff_batch(conn, first["batch"])
    assert (old.state, [i.reason for i in old.items]) == ("done", ["later_batch"] * 2)
    rb.running = False
    f = wait_job(api, rec, api.batch_resume(second["batch"]))
    assert f.ok and f.result["done"] == 2
    assert api.batch_resume(first["batch"])["kind"] == "refused"          # nothing to resume on the first one


def test_no_rekordbox_on_this_mac_is_an_answer_not_a_problem(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    api, rec = make_api(lib.paths, compare=lambda a, b: EXACT, rekordbox_running=lambda: False,
                        rekordbox_place=lambda: None)
    u = api.track(lib.tracks[0])["track"]["upgrade"]
    assert (u["swap_possible"], u["rekordbox"]["state"]) == (True, "none")
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert f.ok and f.result["done"] == 1 and f.result["results"][0]["rekordbox"] is None
    assert DIFFERENT.result == "different"                  # (the stale kind above stores this alignment)


# --- the dry run the selection panel reads (`upgrade_preview`) ---

def preview_of(api, tracks, mode):
    answer = api.upgrade_preview(tracks, mode)
    assert answer["ok"], answer
    return answer


@pytest.mark.parametrize("mode", ["same_track", "new_track", "discard"])
def test_the_previews_ids_are_the_songs_the_job_does(hub, mode):
    lib, rb, api, rec = hub(["mp3", "aiff", "stale", "mp3"])
    (lib.paths.root / lib.entry(3)["path"]).unlink()  # a missing file goes neither way, and Discard leaves it too
    asked = [*lib.tracks, "nope"]
    seen = preview_of(api, asked, mode)
    assert seen["ids"] == [r["key"] for r in seen["items"] if r["state"] == "planned"] and seen["ids"]
    assert len(seen["ids"]) == seen["planned"]
    assert seen["ids"] == {"same_track": lib.tracks[:2], "new_track": lib.tracks[:3], "discard": lib.tracks[:3]}[mode]
    f = wait_job(api, rec, api.upgrade(seen["ids"], mode))
    assert f.ok and [r["state"] for r in f.result["results"]] == ["done"] * len(seen["ids"]), f.result


def test_a_preview_words_each_song_and_answers_the_same_card_for_both_ways(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "stale"])
    (lib.paths.root / lib.olds[2]).unlink()
    asked = [*lib.tracks, "nope"]
    same, new = preview_of(api, asked, "same_track"), preview_of(api, asked, "new_track")
    assert [r["what_text"] for r in same["items"]] == [
        "Same track", "Same track", "its file is missing", "no new version waiting"]
    assert [r["what_text"] for r in new["items"]] == [
        "New track", "New track", "its file is missing", "no new version waiting"]
    for key in ("ways", "discard"):
        assert same[key] == new[key], key
    # the line is about Same track, so only that answer carries it; a song with no new version waits for nothing
    assert (same["before_text"], new["before_text"]) == (
        "2 upgrades keep their cues. 1 waits for something else.", None)
    for seen in (same, new):
        assert [r["dim"] for r in seen["items"]] == [r["state"] == "skipped" for r in seen["items"]]
    options = same["ways"]["options"]
    assert [(o["way"], o["label"], o["button"]["label"], o["button"]["command"]) for o in options] == [
        ("same_track", "Same track · 2", "Replace 2 with lossless",
         f"upgrade apply {' '.join(lib.tracks[:2])} --way same-track"),
        ("new_track", "New track · 2", "Replace 2 with lossless",
         f"upgrade apply {' '.join(lib.tracks[:2])} --way new-track")]
    assert [r["key"] for r in same["items"] if r["state"] == "planned"] == lib.tracks[:2]
    assert same["discard"]["label"] == "Discard 2 new versions"  # a missing file's version is kept for Download again
    assert same["discard"]["command"] == f"upgrade discard {' '.join(lib.tracks[:2])}"
    gone = preview_of(api, asked, "discard")
    assert "ways" not in gone and "before_text" not in gone and "discard" not in gone
    assert all("what_text" not in r for r in gone["items"]) and gone["ids"] == lib.tracks[:2]


def test_without_rekordbox_the_selections_card_offers_no_choice_for_new_aiffs(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    api, rec = make_api(lib.paths, compare=lambda a, b: EXACT, rekordbox_running=lambda: False,
                        rekordbox_place=lambda: None)
    seen = preview_of(api, lib.tracks, "same_track")
    ways = seen["ways"]
    assert (ways["choice"], ways["title_text"], ways["reason_text"]) == (
        False, words.THE_NEW_FILES, words.NO_REKORDBOX_MANY)
    assert [(o["way"], [x["text"] for x in o["outcomes"]]) for o in ways["options"]] == [
        ("same_track", ["Become AIFF files"])]
    assert seen["before_text"] is None and seen["ids"] == lib.tracks


def plan_of(api, seen):
    """The plan id the command line's dry run stores for the answer `seen`."""
    return api.save_plan("upgrade apply", seen, "upgrade apply")


def test_without_rekordbox_no_row_says_same_track_and_the_plan_of_those_rows_still_runs(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    api, rec = make_api(lib.paths, api_class=CliApi, compare=lambda a, b: EXACT, rekordbox_running=lambda: False,
                        rekordbox_place=lambda: None)
    seen = preview_of(api, lib.tracks, "same_track")  # the card: one way, "the new files are new tracks"
    assert [r["what_text"] for r in seen["items"]] == [words.NEW_TRACK] * 2
    f = wait_job(api, rec, api.upgrade(seen["ids"], "same_track", plan_of(api, seen)))
    assert f.ok and [r["state"] for r in f.result["results"]] == ["done"] * 2, f.result


def test_where_no_song_can_stay_the_same_track_each_row_says_why(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    lib.place.db.write_bytes(b"not a database")
    api, rec = make_api(lib.paths, api_class=CliApi, compare=lambda a, b: EXACT, rekordbox_running=lambda: False,
                        rekordbox_place=lambda: lib.place)
    seen = preview_of(api, lib.tracks, "new_track")  # the card: "each row says why"
    assert seen["ways"]["reason_text"] == words.NONE_SAME_TRACK
    assert [r["what_text"] for r in seen["items"]] == [words.SAME_TRACK_SHORT["rekordbox_unreadable"]] * 2
    f = wait_job(api, rec, api.upgrade(seen["ids"], "new_track", plan_of(api, seen)))
    assert f.ok and [r["state"] for r in f.result["results"]] == ["done"] * 2, f.result


def test_new_track_is_blocked_exactly_when_the_dry_run_cannot_run_it(hub, tmp_path):
    """One song's card and the dry run of it agree about a file that is deleted, or whose folder isn't found."""
    lib, rb, api, rec = hub(["mp3"])
    crates = (tmp_path / "crates").resolve()
    old = crates / "A/Mine.mp3"
    old.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "clicks-lame.mp3", old)
    parked = "Upgrades ready/A/Artist - Mine.aiff"
    shutil.copyfile(lib.paths.root / lib.entry(0)["upgrade"]["file"], lib.paths.root / parked)
    with db.connect(lib.paths.db_file) as conn:
        db.add_watched_folder(conn, crates, NOW)
    state = load_state(lib.paths)
    state["tracks"]["t9aaaaaaa"] = song(str(old), title="Mine",
                                        upgrade={"file": parked, "source": "qobuz", "source_id": "q9",
                                                 "source_format": "flac", "found": "2026-10-10",
                                                 "alignment": DIFFERENT.to_dict()})
    save_state(lib.paths, state)

    def card(key):
        ways = api.track(key)["track"]["upgrade"]["ways"]
        [button] = [o["button"] for o in ways["options"] if o["way"] == "new_track"]
        seen = preview_of(api, [key], "new_track")
        assert button["blocked"] == (not seen["ids"]), (button, seen)
        return button["blocked_text"], ways["reason_text"], seen["items"][0]

    assert card("t9aaaaaaa")[0] is None
    crates.rename(tmp_path / "moved")
    blocked, reason, row = card("t9aaaaaaa")
    assert (blocked, reason) == (words.NEW_TRACK_NEEDS_FILE["folder_missing"], words.SAME_TRACK_LINE["folder_missing"])
    assert (row["reason"], row["what_text"]) == ("away", words.SAME_TRACK_SHORT["folder_missing"])
    (tmp_path / "moved").rename(crates)
    old.unlink()
    blocked, reason, row = card("t9aaaaaaa")
    assert (blocked, reason) == (words.NEW_TRACK_NEEDS_FILE["file_missing"], words.SAME_TRACK_LINE["file_missing"])
    assert row["reason"] == "file_missing"


def test_one_planned_song_comes_with_the_rev_upgrade_expects(hub):
    lib, rb, api, rec = hub(["mp3", "stale"])
    seen = preview_of(api, lib.tracks, "same_track")
    assert seen["ids"] == lib.tracks[:1] and seen["rev"]
    assert preview_of(api, lib.tracks, "new_track")["rev"] is None  # two songs would run
    assert preview_of(api, ["nope"], "same_track")["rev"] is None
    state = load_state(lib.paths)
    state["tracks"][lib.tracks[0]]["upgrade"]["found"] = "2026-10-11"  # the record changed meanwhile
    save_state(lib.paths, state)
    f = wait_job(api, rec, api.upgrade(seen["ids"], "same_track", None, seen["rev"]))
    assert (f.ok, f.problem) == (False, "changed")


def test_each_songs_names_are_asked_on_their_own(hub):
    """A row's names don't depend on the other songs in the list: a plan made of two same-named songs holds for one."""
    lib, rb, api, rec = hub(["mp3", "mp3"])
    state = load_state(lib.paths)
    for track in lib.tracks:
        state["tracks"][track]["title"] = "Same Name"
    save_state(lib.paths, state)
    both = preview_of(api, lib.tracks, "new_track")["items"]
    assert both[0]["new_file"] == both[1]["new_file"]
    assert preview_of(api, lib.tracks[1:], "new_track")["items"][0]["new_file"] == both[1]["new_file"]


def test_a_preview_asks_each_songs_file_once(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "aiff"])
    asked = []
    present = batches.present
    monkeypatch.setattr(batches, "present", lambda *a: asked.append(a[1]["path"]) or present(*a))
    preview_of(api, lib.tracks, "same_track")
    assert sorted(asked) == sorted(lib.olds)


def test_a_song_in_an_imported_folder_previews_its_files_and_the_room_they_need(hub, tmp_path):
    lib, rb, api, rec = hub(["mp3"])
    crates = (tmp_path / "crates").resolve()
    old = crates / "A/Mine.mp3"
    old.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "clicks-lame.mp3", old)
    parked = "Upgrades ready/A/Artist - Mine.aiff"
    shutil.copyfile(lib.paths.root / lib.entry(0)["upgrade"]["file"], lib.paths.root / parked)
    with db.connect(lib.paths.db_file) as conn:
        db.add_watched_folder(conn, crates, NOW)
    state = load_state(lib.paths)
    state["tracks"]["t9aaaaaaa"] = song(str(old), title="Mine",
                                        upgrade={"file": parked, "source": "qobuz", "source_id": "q9",
                                                 "source_format": "flac", "found": "2026-10-10",
                                                 "alignment": EXACT.to_dict()})
    save_state(lib.paths, state)
    for mode in ("same_track", "new_track"):
        seen = preview_of(api, ["t9aaaaaaa"], mode)
        [item] = seen["items"]
        assert item["new_file"] == str(crates / "A/Artist - Mine.aiff")
        assert item["superseded"] == str(lib.paths.root / "Superseded/crates/A/Mine.mp3")
        [place] = seen["space"]
        assert place["needed"] == (lib.paths.root / parked).stat().st_size and place["enough"]


# --- the questions Discard and Undo ask with their dry runs (V6.3) ---

def test_only_discard_asks_a_question_and_it_counts_the_songs_that_would_run(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "stale"])
    for mode in ("same_track", "new_track"):
        assert preview_of(api, lib.tracks, mode)["confirm"] is None, mode
    several = preview_of(api, [*lib.tracks, "nope"], "discard")["confirm"]
    assert (several["title"], several["tone"]) == ("Throw away 3 new versions?", "danger")
    one = preview_of(api, [lib.tracks[0], "nope"], "discard")["confirm"]  # one of two would run: the one-song question
    assert (one["title"], one["confirm_label"]) == ("Throw away the new version?", "Discard")
    assert preview_of(api, ["nope"], "discard")["confirm"] is None


def test_undo_asks_about_the_songs_it_will_undo_and_says_why_when_none_can(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "mp3"])
    asked = lib.tracks[:2]
    assert wait_job(api, rec, api.upgrade(asked, "same_track")).ok
    both = api.undo_upgrade_preview([*asked, "nope"])
    assert (both["planned"], both["why_text"]) == (2, None)
    assert (both["confirm"]["title"], both["confirm"]["confirm_label"]) == ("Undo 2 replaces?", "Undo 2")
    one = api.undo_upgrade_preview([asked[1], lib.tracks[2]])  # one of two can be undone: the one-song question
    assert (one["planned"], one["confirm"]["title"]) == (1, "Undo the replace?")
    assert one["confirm"]["body"].startswith("Your old audio goes back in the file.")  # the aiff was swapped in place
    none = api.undo_upgrade_preview([lib.tracks[2], "nope"])
    assert (none["planned"], none["confirm"]) == (0, None)
    assert none["why_text"] == "There is no upgrade to undo for these tracks."  # one reason, two songs
    state = load_state(lib.paths)
    state["tracks"][asked[0]]["upgrade"] = dict(state["tracks"][lib.tracks[2]]["upgrade"])  # a newer version waits
    save_state(lib.paths, state)
    differ = api.undo_upgrade_preview([asked[0], "nope"])
    assert (differ["planned"], differ["confirm"], differ["why_text"]) == (0, None, None)


def imported_song(lib, tmp_path, key="t9aaaaaaa"):
    """A second song `key` in a watched import folder `crates`, with a better version waiting. Returns (folder, file)."""
    crates = (tmp_path / "crates").resolve()
    old = crates / "A/Mine.mp3"
    old.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "clicks-lame.mp3", old)
    parked = "Upgrades ready/A/Artist - Mine.aiff"
    shutil.copyfile(lib.paths.root / lib.entry(0)["upgrade"]["file"], lib.paths.root / parked)
    with db.connect(lib.paths.db_file) as conn:
        db.add_watched_folder(conn, crates, NOW)
    state = load_state(lib.paths)
    state["tracks"][key] = song(str(old), title="Mine", upgrade={"file": parked, "source": "qobuz", "source_id": "q9",
                                                                 "source_format": "flac", "found": "2026-10-10",
                                                                 "alignment": EXACT.to_dict()})
    save_state(lib.paths, state)
    return crates, old


def test_an_undo_whose_folder_isnt_there_is_not_promised_and_says_so(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    rb = Rekordbox(lib, False)
    api, rec = make_api(lib.paths, api_class=CliApi, **rb.services())
    crates, _ = imported_song(lib, tmp_path)
    mine, here = "t9aaaaaaa", lib.tracks[0]
    done = wait_job(api, rec, api.upgrade([here, mine], "same_track")).result
    assert api.undo_upgrade_preview([mine])["planned"] == 1
    crates.rename(tmp_path / "moved")
    away = "Its folder isn't found; put it back first."
    for seen in (api.undo_upgrade_preview([mine, here]), api.batch_undo_preview(done["batch"])):
        row = next(r for r in seen["items"] if r["key"] == mine)
        assert (row["state"], row["reason"], row["message"], row["step"]) == ("skipped", "folder_missing", away, None)
        assert seen["planned"] == 1
    assert api.undo_upgrade_preview([mine])["why_text"] == away
    f = wait_job(api, rec, api.undo_upgrade([mine]))
    assert (f.ok, f.problem, f.message) == (False, "refused", away)
    assert (f.result["results"][0]["reason"], f.result["results"][0]["message"]) == ("folder_missing", away)
    assert "words" not in f.result  # nothing was undone, so nothing says it came back
    # a step that wrote rekordbox but can't be reached asks nothing of rekordbox
    state = load_state(lib.paths)
    state["tracks"][mine]["rekordbox_check"]["undo"]["repoint"] = {"left": "out"}
    save_state(lib.paths, state)
    rb.running = True
    f = wait_job(api, rec, api.undo_upgrade([mine]))
    assert (f.ok, f.problem, f.message) == (False, "refused", away)
    rb.running = False
    state["tracks"][mine]["rekordbox_check"]["undo"].pop("repoint")
    save_state(lib.paths, state)
    f = wait_job(api, rec, api.batch_undo(done["batch"]))  # the song that is there goes back, the other waits
    assert f.ok and f.result["undone"] == 1
    assert {r["track"]: r["state"] for r in f.result["results"]} == {mine: "refused", here: "undone"}
    (tmp_path / "moved").rename(crates)
    assert api.undo_upgrade_preview([mine])["planned"] == 1  # the step is kept for when the folder is back


@pytest.mark.parametrize("in_playlists,gone", [(True, words.DISCARD_MISSING_DOWNLOAD),
                                               (False, words.DISCARD_MISSING_DONT_WANT)])
def test_discard_leaves_a_song_whose_file_is_missing(hub, tmp_path, in_playlists, gone):
    """It says what can be done: the actions the song is offered (`missing.action_for`)."""
    lib, rb, api, rec = hub(["mp3"])
    crates, old = imported_song(lib, tmp_path)
    mine, here = "t9aaaaaaa", lib.tracks[0]
    old.unlink()
    state = load_state(lib.paths)
    state["tracks"][mine]["in_playlists"] = in_playlists
    save_state(lib.paths, state)
    parked = lib.paths.root / state["tracks"][mine]["upgrade"]["file"]
    seen = preview_of(api, [mine], "discard")
    [row] = seen["items"]
    assert (row["state"], row["reason"], row["message"], row["parked"]) == ("skipped", "file_missing", gone, None)
    assert (seen["planned"], seen["confirm"], seen["why_text"]) == (0, None, gone)
    card = preview_of(api, [mine], "same_track")["discard"]
    assert card["blocked"] and card["blocked_text"] == words.discard_missing_blocked(1)
    block = api.track(mine)["track"]["upgrade"]["discard"]
    assert block["blocked"] and block["blocked_text"] == words.discard_missing_blocked(1)
    both = preview_of(api, [mine, here], "same_track")["discard"]  # the button counts what Discard runs
    assert (both["label"], both["blocked"]) == (words.discard_label(1), False)
    f = wait_job(api, rec, api.upgrade([mine], "discard"))
    assert (f.ok, f.problem, f.message) == (False, "changed", gone) and parked.is_file()
    f = wait_job(api, rec, api.upgrade([mine, here], "discard"))  # a list: the other song's version goes
    assert f.ok and [(r["state"], r["reason"], r["message"]) for r in f.result["results"]] == [
        ("skipped", "file_missing", gone), ("done", None, "this Qobuz file won't be offered again")] and parked.is_file()


def test_a_skipped_reason_shared_by_several_songs_is_said_in_the_plural():
    """Every sentence a skip can share has a plural (one that carries one song's own detail has none)."""
    singles = [
        *(missing.REASONS[k] for k in missing.REASONS if k != "wrong_action"), missing.NO_SONG,
        *(missing.REASONS["wrong_action"].format(other=w) for w in missing.ACTION_WORDS.values()),
        *(v for v in trash.REASONS.values() if "{detail}" not in v),
        *upgrades.UNDO_BLOCKED.values(),
        words.NO_NEW_VERSION, words.DISCARD_MISSING_DOWNLOAD, words.DISCARD_MISSING_DONT_WANT]
    for one in singles:
        assert words.skipped_why([one]) == words.sentence(one), one
        several = words.skipped_why([one, one])
        assert several and (several != one or one == trash.REASONS[macos_trash.FINDER_REFUSED]), one
    for detail in ("Finder couldn't move it to the Trash: in use", "A refusal of its own."):
        assert words.skipped_why([detail]) and words.skipped_why([detail, detail]) is None

"""The bridge's tidy-up, move log and undo, and the save question (plan library stage 2, group 5)."""
import os
import re
from pathlib import Path

import pytest
from hub_helpers import ID1, ID2, LOSSY, PLAYLISTS, TRACKS, fake_spotify, make_api, make_root, refreshed, wait_job

from discjockey import db, library, playlist_words, tidy, words
from discjockey.events import no_emit
from discjockey.hub import jobs, plan_store, views
from discjockey.hub.api import CliApi, HubApi, SaveAsk, change_of, save_choice, save_keys, tidy_chosen, tidy_way
from discjockey.planner import TidyRow
from discjockey.hub.ids import BadId
from discjockey.library import Paths, load_state, run_lock
from discjockey import playlists_file as pf

HARD = ("Hard_Bounce", f"https://open.spotify.com/playlist/{ID1}", True)
POWER = ("Powertrance", f"https://open.spotify.com/playlist/{ID2}", True)
SWAPPED = [{"folder": f, "link": link, "enabled": on} for f, link, on in (POWER, HARD)]


@pytest.fixture
def root(tmp_path, monkeypatch):
    fake_spotify(monkeypatch, TRACKS)
    return make_root(tmp_path)


def moves(row):
    return [[row["file_id"], row["from_path"]]]


def swapped_preview(api, rec):
    """The save preview of the swapped playlists, after the hub has read them: its tidy rows."""
    refreshed(api, rec)
    return api.preview_playlist_change(SWAPPED, read_unread=True)["tidy"]["rows"]


def place_elsewhere(root, *keys):
    """The files of these songs in a folder the playlist order doesn't put them in."""
    state = load_state(root)
    (root.root / "Library" / "Elsewhere").mkdir(exist_ok=True)
    for key in keys:
        e = state["tracks"][key]
        new = f"Library/Elsewhere/{e['path'].rsplit('/', 1)[1]}"
        (root.root / e["path"]).rename(root.root / new)
        state["tracks"][key] = {**e, "path": new}
    library.save_state(root, state)


def place_t2_elsewhere(root):
    """t2's file in a folder the playlist order doesn't put it in, so a tidy-up has something to do."""
    state = load_state(root)
    e = state["tracks"]["t2"]
    new = "Library/Elsewhere/Armin Hermann - Get Naughty.aiff"
    (root.root / "Library" / "Elsewhere").mkdir()
    (root.root / e["path"]).rename(root.root / new)
    library.save_state(root, {**state, "tracks": {**state["tracks"], "t2": {**e, "path": new}}})
    return new


def test_the_reads_answer_empty_while_nothing_was_ever_moved(tmp_path, monkeypatch):
    fake_spotify(monkeypatch, TRACKS)
    root = Paths(tmp_path, support=tmp_path / ".support")
    (root.library).mkdir(parents=True)
    root.data.mkdir()
    root.support.mkdir(parents=True)
    root.playlists_file.write_text(PLAYLISTS)
    api, _ = make_api(root)
    assert api.move_batches() == {"ok": True, "batches": [], "total": 0}
    assert api.tidy_preview()["empty"] and api.tidy_preview()["rows"] == []
    assert api.undo_preview(1)["kind"] == "refused"
    assert api.playlists()["tidy"]["waiting"] == 0


def test_tidy_preview_lists_the_files_out_of_place_and_the_page_counts_them(root):
    place_t2_elsewhere(root)
    api, _ = make_api(root)
    page = api.tidy_preview()
    assert page["ok"] and [r["track_id"] for r in page["rows"]] == ["t2"] and page["ticked"] == 1
    assert (page["rows"][0]["from"], page["rows"][0]["to"]) == ("Elsewhere", "Hard_Bounce/not_lossless")
    assert api.playlists()["tidy"]["waiting"] == 1


def test_a_tidy_up_job_moves_the_file_logs_the_batch_and_undo_puts_it_back(root):
    old = place_t2_elsewhere(root)
    api, rec = make_api(root)
    row = api.tidy_preview()["rows"][0]
    f = wait_job(api, rec, api.tidy_up(moves(row)))
    assert f.ok and f.kind == "tidy"
    assert f.result["title"] == "Tidy-up" and f.result["moved"] == 1 and f.result["skipped"] == []
    assert f.result["headline"] == "Moved 1 file." and f.result["stopped"] is False
    assert load_state(root)["tracks"]["t2"]["path"] == LOSSY and not (root.root / old).exists()
    assert any(type(e).__name__ == "MovesProgress" for e in rec.events)
    log = api.move_batches()
    assert log["total"] == 1 and log["batches"][0]["summary"] == "1 file moved"
    assert (log["batches"][0]["id"], log["batches"][0]["undoable"]) == (f.result["batch_id"], 1)
    preview = api.undo_preview(f.result["batch_id"])
    assert preview["ok"] and preview["moving"] == 1 and preview["nothing_left"] is False
    assert preview["title"] == "Tidy-up" and preview["rows"][0]["skip"] is None
    undone = wait_job(api, rec, api.undo_moves(f.result["batch_id"]))
    assert undone.ok and undone.kind == "undo_moves" and undone.result["headline"] == "Moved 1 file back."
    assert undone.result["title"] == "Undo of: Tidy-up" and (root.root / old).exists()
    assert api.move_batches()["batches"][0]["undone_by"] is None
    assert api.move_batches()["batches"][1]["undone_by"] == undone.result["batch_id"]


def test_the_log_and_the_results_say_what_undo_can_do_in_the_engines_words(root):
    old = place_t2_elsewhere(root)
    api, rec = make_api(root)
    stale = wait_job(api, rec, api.tidy_up([[api.tidy_preview()["rows"][0]["file_id"], "Library/Somewhere/else.aiff"]]))
    assert stale.result["batch_id"] is None and stale.result["undo_blocked_text"] == "Nothing left to undo"  # nothing moved, nothing to undo
    f = wait_job(api, rec, api.tidy_up(moves(api.tidy_preview()["rows"][0])))
    assert f.result["undo_blocked_text"] is None
    [batch] = api.move_batches()["batches"]
    assert re.fullmatch(r"Today \d\d:\d\d", batch["when_text"])
    assert (batch["undo_text"], batch["blocked"], batch["blocked_text"]) == ("1 file moved", False, None)
    preview = api.undo_preview(batch["id"])
    assert (preview["nothing_left_text"], preview["confirm_text"]) == (None, "Move 1 file back")
    wait_job(api, rec, api.undo_moves(batch["id"]))
    undone = next(b for b in api.move_batches()["batches"] if b["id"] == batch["id"])
    assert (undone["undo_text"], undone["blocked"], undone["blocked_text"]) == ("Nothing left to undo", True, "Nothing left to undo")
    assert (root.root / old).exists()


def test_a_file_that_changed_since_the_list_is_not_moved_and_the_result_says_why(root):
    place_t2_elsewhere(root)
    api, rec = make_api(root)
    row = api.tidy_preview()["rows"][0]
    f = wait_job(api, rec, api.tidy_up([[row["file_id"], "Library/Somewhere/else.aiff"]]))
    assert f.ok and f.result["moved"] == 0 and f.result["headline"] == "Moved 0 files. 1 not moved:"
    assert f.result["skipped"][0]["text"] == "Changed since the list was shown"


def test_the_write_jobs_answer_busy_and_console_and_refuse_malformed_input(root):
    place_t2_elsewhere(root)
    api, rec = make_api(root)
    row = api.tidy_preview()["rows"][0]
    with run_lock(root.lock):
        assert api.tidy_up(moves(row))["kind"] == "console"
    for bad in ("x", [], [[1]], [[True, "a"]], [["1", "a"]], [[1, ""]], [[1, "a", "b"]], [{"file_id": 1}]):
        assert api.tidy_up(bad)["kind"] == "refused", bad
    assert api.undo_moves("1")["kind"] == "refused" and api.undo_moves(True)["kind"] == "refused"
    assert api._jobs.current is None  # none of them started a job
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Elsewhere/")


def test_a_move_list_that_is_not_a_list_is_malformed_and_an_empty_one_is_nothing_chosen(root):
    api, _ = make_api(root)
    for bad in ("x", {"a": 1}, 7):
        answer = api.tidy_up(bad)
        assert answer["kind"] == "refused" and answer["message"].startswith("Each file to move needs"), bad
    assert api.tidy_up([])["message"] == "No files were chosen to move."


def test_undoing_a_batch_nobody_recorded_is_refused_before_a_job_starts(root):
    api, rec = make_api(root)
    answer = api.undo_moves(99)  # no library.db yet
    assert answer["kind"] == "refused" and answer["message"] == "Discjockey has no record of these moves."
    place_t2_elsewhere(root)
    row = api.tidy_preview()["rows"][0]
    started = api.tidy_up(moves(row))
    assert wait_job(api, rec, started).ok  # now there is a batch 1, and no batch 99
    assert api.undo_moves(99)["kind"] == "refused" and api._jobs.current.id == started["job_id"]  # no second job started
    with run_lock(root.lock):
        assert api.undo_moves(1)["kind"] == "console"


def stop_after_the_first_move(api, monkeypatch):
    """Stop pressed after the first move: a folder's (run_op) or a file's (move_files)."""
    for name in ("run_op", "move_files"):
        def move(*args, _real=getattr(library, name), **kwargs):
            _real(*args, **kwargs)
            api.stop()
        monkeypatch.setattr(library, name, move)


def test_a_stopped_tidy_up_still_delivers_its_result_and_stays_stopped(root, monkeypatch):
    api, rec = make_api(root)
    place_elsewhere(root, "t1", "t2")
    rows = api.tidy_preview()["rows"]
    assert len(rows) == 2
    stop_after_the_first_move(api, monkeypatch)
    f = wait_job(api, rec, api.tidy_up([[r["file_id"], r["from_path"]] for r in rows]))
    assert (f.ok, f.problem) == (False, "stopped")
    assert f.result["stopped"] is True and f.result["moved"] == 1 and f.result["title"] == "Tidy-up"
    assert [s["text"] for s in f.result["skipped"]] == ["Not moved: the moves were stopped first"]


def test_a_stopped_undo_delivers_its_result_too(root, monkeypatch):
    api, rec = make_api(root)
    place_elsewhere(root, "t1", "t2")
    rows = api.tidy_preview()["rows"]
    done = wait_job(api, rec, api.tidy_up([[r["file_id"], r["from_path"]] for r in rows]))
    assert done.ok and done.result["moved"] == 2
    stop_after_the_first_move(api, monkeypatch)
    f = wait_job(api, rec, api.undo_moves(done.result["batch_id"]))
    assert (f.ok, f.problem) == (False, "stopped")
    assert f.result["stopped"] is True and f.result["moved"] == 1 and f.result["title"] == "Undo of: Tidy-up"
    assert f.result["headline"].startswith("Moved 1 file back.")


def save(api, rec, files):
    return wait_job(api, rec, api.save_playlists(SWAPPED, api.playlists()["version"], files))


def test_save_with_move_saves_then_moves_the_chosen_files(root):
    api, rec = make_api(root)
    row = swapped_preview(api, rec)[0]
    f = save(api, rec, {"choice": "move", "renames": [], "moves": moves(row)})
    assert f.ok and f.result["version"] == api.playlists()["version"]
    assert [b["title"] for b in f.result["batches"]] == ["Saved playlists"] and f.result["batches"][0]["moved"] == 1
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Powertrance/")
    assert root.playlists_file.read_text().index("Powertrance") < root.playlists_file.read_text().index("Hard_Bounce")
    assert any(type(e).__name__ == "MovesProgress" for e in rec.events)
    assert api.move_batches()["batches"][0]["title"] == "Saved playlists"


def test_save_with_leave_makes_the_files_the_users_and_a_tidy_up_lists_them_apart(root):
    api, rec = make_api(root)
    swapped_preview(api, rec)
    f = save(api, rec, {"choice": "leave", "renames": [], "moves": []})
    assert f.ok and f.result["batches"] == []
    assert load_state(root)["tracks"]["t2"]["path"] == LOSSY
    page = api.tidy_preview()
    assert [(r["track_id"], r["yours"], r["ticked"]) for r in page["rows"]] == [("t2", True, False)]
    assert page["ticked"] == 0 and page["yours"]["movable"] == 1
    assert api.playlists()["tidy"]["waiting"] == 0


def test_save_without_a_choice_only_saves(root):
    api, rec = make_api(root)
    f = save(api, rec, None)
    assert f.ok and f.result["batches"] == [] and load_state(root)["tracks"]["t2"]["path"] == LOSSY


def test_a_stopped_save_still_delivers_the_batches_so_far(root, monkeypatch):
    api, rec = make_api(root)
    place_elsewhere(root, "t1")  # a second file the order puts elsewhere
    rows = [*swapped_preview(api, rec), *api.tidy_preview()["rows"]]
    assert {r["track_id"] for r in rows} == {"t1", "t2"}
    stop_after_the_first_move(api, monkeypatch)
    f = save(api, rec, {"choice": "move", "renames": [], "moves": [m for r in rows for m in moves(r)]})
    assert (f.ok, f.problem) == (False, "stopped")
    assert root.playlists_file.read_text().index("Powertrance") < root.playlists_file.read_text().index("Hard_Bounce")
    assert f.result["version"] == api.playlists()["version"]
    [batch] = f.result["batches"]
    assert batch["stopped"] is True and batch["moved"] == 1 and batch["title"] == "Saved playlists"


def test_a_save_that_fails_after_the_file_was_written_still_delivers_the_new_version(root, monkeypatch):
    api, rec = make_api(root)
    row = swapped_preview(api, rec)[0]
    old = api.playlists()["version"]

    def boom(*args, **kwargs):
        raise RuntimeError("the records broke")
    monkeypatch.setattr(tidy, "after_save", boom)
    f = save(api, rec, {"choice": "move", "renames": [], "moves": moves(row)})
    assert not f.ok and f.problem != "stopped"
    new = api.playlists()["version"]
    assert new != old and f.result == {"version": new, "batches": [], "moved": 0, "moves_skipped": [],
                                       "undo_batch": None, "undo_list": False,
                                           "undo_blocked_text": "Nothing left to undo"}  # the page can save again from here


def test_save_refuses_a_malformed_choice_before_anything_starts(root):
    api, rec = make_api(root)
    version = api.playlists()["version"]
    for bad in ("move", {"choice": "x"}, {"choice": "move", "moves": [[1]]}, {"choice": "move", "renames": [["a"]]},
                {"choice": "move", "renames": [["a/b", "c"]]}, {"choice": "move", "moves": "x"}):
        assert api.save_playlists(SWAPPED, version, bad)["kind"] == "refused", bad
    assert root.playlists_file.read_text() == PLAYLISTS and api._jobs.current is None


def test_save_can_rename_the_folder_on_disk_and_move_the_rest(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    renamed = [{"folder": "Hard_New", "link": HARD[1], "enabled": True}, {"folder": "Powertrance", "link": POWER[1],
                                                                          "enabled": True}]
    change = api.preview_playlist_change(renamed, read_unread=True)
    assert [(r["from"], r["to"], r["offered"]) for r in change["renames"]] == [("Hard_Bounce", "Hard_New", True)]
    assert change["renames"][0]["name_text"] == "Hard_Bounce, the whole folder"  # the row's name, as an undo's folder row says it
    assert {r["by_rename"] for r in change["tidy"]["rows"]} == {"Hard_Bounce"}
    sent = [m for r in change["tidy"]["rows"] for m in moves(r)]
    f = wait_job(api, rec, api.save_playlists(renamed, api.playlists()["version"], {
        "choice": "move", "renames": [["Hard_Bounce", "Hard_New"]], "moves": sent}))
    assert f.ok and [b["title"] for b in f.result["batches"]][0] == "Renamed Hard_Bounce to Hard_New"
    assert (root.library / "Hard_New").is_dir() and not (root.library / "Hard_Bounce").exists()
    assert load_state(root)["tracks"]["t2"]["path"] == LOSSY.replace("Hard_Bounce", "Hard_New")


def test_a_save_passes_every_rename_of_the_change_to_the_engine_not_only_the_chosen(root, monkeypatch):
    api, rec = make_api(root)
    refreshed(api, rec)
    renamed = [{"folder": "Hard_New", "link": HARD[1], "enabled": True},
               {"folder": "Power_New", "link": POWER[1], "enabled": True}]
    seen = {}
    real = tidy.after_save

    def spy(*args, **kw):
        seen["all"] = kw["all_renames"]
        return real(*args, **kw)

    monkeypatch.setattr(tidy, "after_save", spy)
    f = wait_job(api, rec, api.save_playlists(renamed, api.playlists()["version"], {
        "choice": "move", "renames": [["Hard_Bounce", "Hard_New"]], "moves": []}))
    assert f.ok
    assert seen["all"] == [("Hard_Bounce", "Hard_New"), ("Powertrance", "Power_New")]
    assert (root.library / "Hard_New").is_dir()


# --- a change by `op` that puts files elsewhere (issue 39 V4.2a) ---

SWAP = {"op": "move", "playlist": "Powertrance", "to": 1}
RENAME = {"op": "rename", "playlist": "Hard_Bounce", "folder": "Hard_New"}


def job_text(api, finished):
    """The job's `result.json` as the file holds it: private links stay out of it (design: job files)."""
    return (api._jobs.registry.get(finished.job_id).dir / "result.json").read_text()


def test_a_change_that_puts_files_elsewhere_is_refused_until_the_files_are_answered(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op=SWAP))
    assert (f.ok, f.problem) == (False, "refused")
    assert f.message == ("This change puts 1 file in another folder: say whether to move it or leave it where it is. "
                         "Nothing was done.")
    envelope = api._jobs.registry.get(f.job_id).result()
    assert (envelope["outcome"], envelope["reason"]) == ("refused", "needs_choice")
    asked = api.preview_playlist_change(op=SWAP)["tidy"]
    assert envelope["data"]["tidy"] == asked and envelope["data"]["kind"] == "moves"
    assert not {"lines", "unknown", "next"} & set(envelope["data"])
    text = job_text(api, f)
    assert not any(secret in text for secret in (ID1, ID2, HARD[1], POWER[1]))
    assert root.playlists_file.read_text() == PLAYLISTS and load_state(root)["tracks"]["t2"]["path"] == LOSSY


def test_several_files_say_how_many(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op=RENAME))  # t1 and t2 sit in the folder the rename carries
    assert f.problem == "refused" and f.message.startswith("This change puts 2 files in another folder:")


def test_a_change_with_no_files_to_move_needs_no_answer(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op={"op": "disable", "playlist": "Powertrance"}))
    assert f.ok


def test_move_without_a_list_moves_what_the_window_would_tick(root):
    api, rec = make_api(root)
    place_elsewhere(root, "t1")  # a second file out of place: the question offers only the one the swap retargets
    ticked = [r for r in swapped_preview(api, rec) if r["ticked"] and not r["skip"]]
    f = wait_job(api, rec, api.save_playlists(op=SWAP, files={"choice": "move"}))
    assert f.ok
    [batch] = f.result["batches"]
    assert batch["title"] == "Saved playlists" and batch["moved"] == len(ticked) == 1
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Powertrance/")
    assert load_state(root)["tracks"]["t1"]["path"].startswith("Library/Elsewhere/")  # not offered, so not moved


def test_move_without_a_list_renames_the_offered_folder_and_leaves_the_files_it_carries_to_it(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move"}))
    assert f.ok and [b["title"] for b in f.result["batches"]] == ["Renamed Hard_Bounce to Hard_New"]
    assert (root.library / "Hard_New").is_dir() and not (root.library / "Hard_Bounce").exists()


def test_a_key_that_is_there_is_taken_as_it_is_and_the_other_is_filled_to_fit_it(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    # no rename chosen: the files the rename would have carried move one by one
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "renames": []}))
    assert f.ok and [(b["title"], b["moved"]) for b in f.result["batches"]] == [("Saved playlists", 2)]
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Hard_New/")


def test_a_null_key_is_an_absent_key_in_both_steps(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "renames": None}))
    assert f.ok and [b["title"] for b in f.result["batches"]] == ["Renamed Hard_Bounce to Hard_New"]  # as {"choice": "move"} does
    assert (root.library / "Hard_New").is_dir() and not (root.library / "Hard_Bounce").exists()


def test_leave_without_a_list_makes_the_files_the_users_own(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op=SWAP, files={"choice": "leave"}))
    assert f.ok and f.result["batches"] == [] and load_state(root)["tracks"]["t2"]["path"] == LOSSY
    assert api.tidy_preview()["rows"][0]["yours"] is True


def test_the_windows_own_save_may_leave_the_lists_out_too(root):
    api, rec = make_api(root)
    ticked = [r for r in swapped_preview(api, rec) if r["ticked"]]
    f = wait_job(api, rec, api.save_playlists(SWAPPED, api.playlists()["version"], {"choice": "move"}))
    assert f.ok and f.result["batches"][0]["moved"] == len(ticked)


# --- the save question's single choices (issue 39 V4.3): the offers, the one choosing rule, `--plan` ---

def offers(**kw) -> dict:
    """A change's offers as `views.save_items` makes them, by key: the rename A -> B carries files 1 and 2; file 3 moves
    alone; file 4 is not ticked."""
    def move(n, by=None, ticked=True):
        return {"key": f"file:{n}", "kind": "move", "from": "A", "to": "B", "file_id": n, "from_path": f"Library/A/{n}.aiff",
                "ticked": ticked, "by_rename": by, "files": None}
    items = [{"key": "rename:A", "kind": "rename", "from": "A", "to": "B", "file_id": None, "from_path": None,
              "ticked": True, "by_rename": None, "files": 2}, move(1, "A"), move(2, "A"), move(3), move(4, ticked=False)]
    return {i["key"]: i for i in items}


def pick(n):
    return [n, f"Library/A/{n}.aiff"]


SAVE_KEYS = [
    ({}, ["rename:A", "file:3"]),                                       # the window's default: the rename carries 1 and 2, 4 is not ticked
    ({"renames": [["A", "B"]]}, ["rename:A", "file:3"]),
    ({"renames": [["a", "b"]]}, ["rename:A", "file:3"]),                # folder names compare as everywhere: any case
    ({"no_rename": True}, ["file:1", "file:2", "file:3"]),              # the files a rename would have carried move one by one
    ({"renames": []}, ["file:1", "file:2", "file:3"]),                  # exactly no rename
    ({"moves": [pick(3)]}, ["rename:A", "file:3"]),
    ({"moves": [pick(4), pick(3)]}, ["rename:A", "file:3", "file:4"]),  # an unticked one chosen by name; in the items' order
    ({"moves": []}, ["rename:A"]),
    ({"no_rename": True, "moves": [pick(2)]}, ["file:2"]),
    ({"no_rename": True, "no_moves": [pick(1)]}, ["file:2", "file:3"]),
    ({"no_moves": [pick(3)]}, ["rename:A"]),
    ({"no_moves": [pick(4)]}, ["rename:A", "file:3"]),                  # leaving out what is not a default move: nothing changes
    ({"no_rename": False}, ["rename:A", "file:3"]),
]


@pytest.mark.parametrize("picks, keys", SAVE_KEYS, ids=lambda v: str(v))
def test_the_one_choosing_rule_picks_the_renames_then_the_moves_in_the_items_order(picks, keys):
    assert save_keys(offers(), {"choice": "move", **picks}) == keys


SAVE_REFUSALS = [
    ({"renames": [["A", "C"]]}, "unknown_id", playlist_words.SAVE_RENAME_NOT_OFFERED.format(old="A", new="C")),
    ({"renames": [["A", "B"]], "no_rename": True}, "conflicting_flags", playlist_words.SAVE_RENAME_TWO),
    ({"moves": [pick(9)]}, "unknown_id", playlist_words.SAVE_MOVE_NOT_OFFERED.format(file="file:9")),
    ({"no_rename": True, "no_moves": [pick(9)]}, "unknown_id", playlist_words.SAVE_MOVE_NOT_OFFERED.format(file="file:9")),
    ({"moves": [pick(1)]}, "conflicting_flags", playlist_words.SAVE_MOVE_CARRIED.format(file="file:1", old="A")),
    ({"no_moves": [pick(2)]}, "conflicting_flags", playlist_words.SAVE_MOVE_CARRIED.format(file="file:2", old="A")),
    ({"no_rename": True, "moves": [pick(1)], "no_moves": [pick(2)]}, "conflicting_flags", playlist_words.SAVE_MOVE_TWO),
]


@pytest.mark.parametrize("picks, reason, message", SAVE_REFUSALS, ids=lambda v: v if isinstance(v, str) else "")
def test_a_pick_that_names_no_offer_or_contradicts_another_is_refused_in_its_words(picks, reason, message):
    with pytest.raises(BadId) as refused:
        save_keys(offers(), {"choice": "move", **picks})
    assert (refused.value.reason, refused.value.message) == (reason, message)


def test_a_rename_whose_name_holds_an_equals_sign_still_matches():
    items = {k: {**i, "by_rename": "A=B" if i["by_rename"] else None} for k, i in offers().items()}
    items["rename:A"] = {**items["rename:A"], "key": "rename:A=B", "from": "A=B", "to": "C"}
    items = {i["key"]: i for i in items.values()}
    assert save_keys(items, {"choice": "move", "renames": [["A", "B=C"]]}) == ["rename:A=B", "file:3"]  # "A=B=C" is both ways of splitting it
    with pytest.raises(BadId):
        save_keys(items, {"choice": "move", "renames": [["A", "B=D"]]})


def test_save_choice_wants_move_for_the_picks_and_refuses_leave_with_them():
    for picks in ({"renames": [["A", "B"]]}, {"no_rename": True}, {"moves": [[1, "x"]]}, {"no_moves": [[1, "x"]]}):
        with pytest.raises(BadId) as refused:
            save_choice(picks)  # no `choice`
        assert (refused.value.reason, refused.value.message) == ("usage", playlist_words.SAVE_PICKS_NEED_MOVE)
        with pytest.raises(BadId) as refused:
            save_choice({"choice": "leave", **picks})
        assert (refused.value.reason, refused.value.message) == ("conflicting_flags", playlist_words.SAVE_PICKS_NOT_LEAVE)
        assert save_choice({"choice": "move", **picks}).files == "move"
    assert save_choice({"choice": "leave", "renames": [], "moves": []}).files == "leave"  # the window's leave
    assert save_choice({"choice": "leave", "no_rename": False, "renames": None}).files == "leave"
    with pytest.raises(ValueError):
        save_choice({})  # nothing chosen at all keeps its words
    for bad in ({"no_rename": "yes"}, {"no_moves": [[1]]}, {"no_moves": "x"}):
        with pytest.raises(ValueError):
            save_choice({"choice": "move", **bad})


def test_save_items_lists_the_offered_renames_then_the_rows_that_can_move(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    renamed = [{"folder": "Hard_New", "link": f"https://open.spotify.com/playlist/{ID1}", "enabled": True},
               {"folder": "Powertrance", "link": f"https://open.spotify.com/playlist/{ID2}", "enabled": True}]
    change = api.preview_playlist_change(renamed, read_unread=True)
    assert [i["key"] for i in change["items"]] == ["rename:Hard_Bounce", "file:1", "file:2"]
    rename, first, second = change["items"]
    assert rename == {"key": "rename:Hard_Bounce", "kind": "rename", "from": "Hard_Bounce", "to": "Hard_New", "file_id": None,
                      "from_path": None, "ticked": True, "by_rename": None, "files": 2}
    row = next(r for r in change["tidy"]["rows"] if r["file_id"] == 2)
    assert second == {"key": "file:2", "kind": "move", "from": row["from"], "to": row["to"], "file_id": 2,
                      "from_path": row["from_path"], "ticked": row["ticked"], "by_rename": "Hard_Bounce", "files": None}
    swap = api.preview_playlist_change(SWAPPED, read_unread=True)  # no rename: the one row that moves
    assert [(i["key"], i["kind"], i["by_rename"]) for i in swap["items"]] == [("file:2", "move", None)]


def test_a_rename_that_is_not_offered_and_a_row_that_cannot_move_are_no_items():
    answer = {"renames": [{"from": "A", "to": "B", "files": 1, "offered": False}, {"from": "C", "to": "D", "files": 3, "offered": True}],
              "tidy": {"rows": [{"file_id": 1, "from": "A", "to": "B", "from_path": "Library/A/x.aiff", "ticked": True,
                                 "by_rename": None, "skip": {"reason": "offline", "text": "Offline, skipped"}},
                                {"file_id": 2, "from": "A", "to": "B", "from_path": "Library/A/y.aiff", "ticked": False,
                                 "by_rename": None, "skip": None}]}}
    assert [(i["key"], i["ticked"]) for i in views.save_items(answer)] == [("rename:C", True), ("file:2", False)]
    assert views.save_items({"renames": [], "tidy": None}) == []


def test_a_chosen_offer_that_changed_is_skipped_and_one_the_plan_never_saw_is_listed():
    then = offers()
    answer = {"renames": [{"from": "A", "to": "B", "files": 3, "offered": True}],  # the folder carries one file more now
              "tidy": {"rows": [{"file_id": n, "from": "A", "to": "B", "from_path": f"Library/A/{n}.aiff" if n != 3 else "Library/A/moved.aiff",
                                 "ticked": True, "by_rename": "A" if n < 3 else None, "skip": None} for n in (1, 2, 3, 5)]}}
    ask = SaveAsk(save_choice({"choice": "move"}), None, {"op": "x"}, None, None, then, ["rename:A", "file:3", "file:4"])
    picked, left = HubApi._bound_choice(ask, answer)
    assert picked.renames == () and picked.moves == ()  # the rename, file 3 and the vanished file 4 did not stand
    assert [(s["label"], s["reason"], s["text"]) for s in left["skipped"]] == [
        ("A", "changed", "Changed since the list was shown"), ("3.aiff", "changed", "Changed since the list was shown"),
        ("4.aiff", "changed", "Changed since the list was shown")]
    assert left["new_since_plan"] == ["file:5"]
    stands = {**answer, "renames": [{"from": "A", "to": "B", "files": 2, "offered": True}]}
    picked, left = HubApi._bound_choice(SaveAsk(save_choice({"choice": "move"}), None, {"op": "x"}, None, None, then, ["rename:A"]), stands)
    assert (picked.renames, picked.moves, [k for k in left if k != "new_since_plan"]) == ((("A", "B"),), (), [])


def op_items(api, op):
    return {i["key"]: i for i in api.preview_playlist_change(op=op)["items"]}


def test_an_op_save_without_a_rename_moves_the_files_one_by_one(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "no_rename": True}))
    assert f.ok and [(b["title"], b["moved"]) for b in f.result["batches"]] == [("Saved playlists", 2)]  # no "Renamed ..." batch
    assert (root.library / "Hard_Bounce").is_dir()  # the folder keeps its name; the files sit in the new one
    assert all(load_state(root)["tracks"][k]["path"].startswith("Library/Hard_New/") for k in ("t1", "t2"))


def test_an_op_save_with_a_moves_subset_moves_only_those(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    items = op_items(api, RENAME)
    paths = {k: load_state(root)["tracks"][k]["path"] for k in ("t1", "t2")}
    second = items["file:2"]
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "no_rename": True,
                                                                  "moves": [[second["file_id"], second["from_path"]]]}))
    assert f.ok and [b["moved"] for b in f.result["batches"]] == [1]
    now = {k: load_state(root)["tracks"][k]["path"] for k in ("t1", "t2")}
    assert now["t1"] == paths["t1"] and now["t2"].startswith("Library/Hard_New/")


def test_an_op_save_that_names_no_offer_is_refused_before_a_job_and_writes_nothing(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    before = root.playlists_file.read_text()
    for files in ({"choice": "move", "renames": [["Hard_Bounce", "Nope"]]}, {"choice": "move", "moves": [[1, "x"]]},
                  {"choice": "move", "renames": [["Hard_Bounce", "Hard_New"]], "no_rename": True}):
        answer = api.save_playlists(op=RENAME, files=files)
        assert (answer["ok"], answer["outcome"], answer["reason"]) == (False, "bad_args", answer["reason"]), files
    assert root.playlists_file.read_text() == before and api._jobs.registry.list() == []


def test_a_window_save_with_both_lists_is_taken_as_sent_and_with_one_missing_goes_through_the_rule(root):
    api, rec = make_api(root)
    refreshed(api, rec)
    renamed = [{"folder": "Hard_New", "link": HARD[1], "enabled": True}, {"folder": "Powertrance", "link": POWER[1], "enabled": True}]
    # a stale entry of the page's own lists is skipped by the engine (as always)...
    f = wait_job(api, rec, api.save_playlists(renamed, api.playlists()["version"], {
        "choice": "move", "renames": [], "moves": [[2, "Library/Elsewhere/not-there.aiff"]]}))
    assert f.ok and [s["reason"] for s in f.result["batches"][0]["skipped"]] == ["changed"]
    # ... while a pick of the rule that names no offer is refused before the job
    api2, _ = make_api(root)
    answer = api2.save_playlists(renamed, None, {"choice": "move", "no_moves": [[7, "x"]]})
    assert (answer["ok"], answer["reason"]) == (False, "unknown_id")


# --- `--plan`: a change's plan binds the write to what its dry run saw ---

def plan_of(api, op, command=None):
    """The plan a dry run of `op` makes (`CliApi.save_plan`, as `call._dry_run` calls it)."""
    command = command or f"playlist {op['op']}"
    return api.save_plan(command, api.preview_playlist_change(op=op), command)


def cli_api(root):
    api, rec = make_api(root, api_class=CliApi)
    refreshed(api, rec)
    return api, rec


def test_the_plan_of_a_change_keeps_its_offers_its_version_and_its_change(root):
    api, _ = cli_api(root)
    plan = plan_store.load(root.support, plan_of(api, RENAME), str(root.root))
    assert list(plan.items) == ["rename:Hard_Bounce", "file:1", "file:2"] and plan.command == "playlist rename"
    assert plan.extra["version"] == api.playlists()["version"]
    assert plan.extra["change"] == api.preview_playlist_change(op=RENAME)["plan_extra"]["change"]
    assert plan.kind.endswith(f" {plan.extra['change']}")  # one plan per change, not per list of offers


def test_a_plan_that_stands_runs_what_the_choice_names(root):
    api, rec = cli_api(root)
    plan = plan_of(api, RENAME)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "no_rename": True}, plan_id=plan))
    assert f.ok and "skipped" not in f.result and "new_since_plan" not in f.result
    assert [(b["title"], b["moved"]) for b in f.result["batches"]] == [("Saved playlists", 2)]
    said = api._result_words("save_playlists", f.result)  # nothing partial: only the batch's name as the command line says it
    assert said == {"data": {"batches": [{**f.result["batches"][0], "batch_id": "moves:1"}]}}


def test_a_planned_file_moved_by_hand_since_is_skipped_changed_and_the_outcome_is_partial(root):
    api, rec = cli_api(root)
    plan = plan_of(api, RENAME)
    place_elsewhere(root, "t2")
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "no_rename": True}, plan_id=plan))
    assert f.ok and [b["moved"] for b in f.result["batches"]] == [1]
    [skipped] = f.result["skipped"]
    assert (skipped["label"], skipped["from"], skipped["reason"], skipped["text"]) == (
        "Armin Hermann - Get Naughty.aiff", "Hard_Bounce/not_lossless", "changed", "Changed since the list was shown")
    said = api._result_words("save_playlists", f.result)
    assert {k: v for k, v in said.items() if k != "data"} == {
        "outcome": "partial", "message": f"playlists.txt was saved. {playlist_words.SAVE_NOT_MADE_ONE}"}
    assert [b["batch_id"] for b in said["data"]["batches"]] == ["moves:1"]  # the batch that did move is named as `batch undo` takes it


def test_a_rename_that_carries_other_files_now_is_skipped_and_the_folder_keeps_its_name(root):
    api, rec = cli_api(root)
    plan = plan_of(api, RENAME)
    (root.library / "Hard_Bounce" / "stray.aiff").write_bytes(b"mine")
    library.scan_library(root)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move"}, plan_id=plan))
    assert f.ok and [s["label"] for s in f.result["skipped"]] == ["Hard_Bounce"]
    assert f.result["batches"] == [] or all(b["moved"] == 0 for b in f.result["batches"])
    assert (root.library / "Hard_Bounce").is_dir() and not (root.library / "Hard_New").exists()
    assert api._result_words("save_playlists", f.result) == {
        "outcome": "partial", "message": f"playlists.txt was saved. {playlist_words.SAVE_NOT_MADE_ONE}"}  # a folder, not a file


def test_the_words_of_a_save_name_the_files_a_batch_did_not_move_and_the_choices_left_out_each_in_its_own_place(root):
    api, _ = cli_api(root)
    left = [{"label": "Hard_Bounce", "reason": "changed"}] * 2
    batch = {"title": "Saved playlists", "moved": 1, "skipped": [{"label": "a.aiff"}]}
    assert api._result_words("save_playlists", {"batches": [batch], "skipped": left}) == {
        "outcome": "partial", "message": f"{playlist_words.SAVE_NOT_MOVED_ONE} "
                                         f"{playlist_words.SAVE_NOT_MADE.format(n=2)}"}
    assert api._result_words("save_playlists", {"batches": [batch]}) == {
        "outcome": "partial", "message": playlist_words.SAVE_NOT_MOVED_ONE}
    assert api._result_words("save_playlists", {"batches": [], "skipped": left}) == {
        "outcome": "partial", "message": f"playlists.txt was saved. {playlist_words.SAVE_NOT_MADE.format(n=2)}"}


def test_an_offer_the_plan_did_not_see_is_listed_and_not_done(root):
    api, rec = cli_api(root)
    plan = plan_store.load(root.support, plan_of(api, RENAME), str(root.root))
    seen = {k: v for k, v in plan.items.items() if k != "file:1"}  # as if file 1 had no offer when the plan was made
    older = plan_store.save(root.support, plan.kind, str(root.root), seen, plan.extra)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "no_rename": True}, plan_id=older))
    assert f.ok and f.result["new_since_plan"] == ["file:1"] and [b["moved"] for b in f.result["batches"]] == [1]
    assert load_state(root)["tracks"]["t1"]["path"].startswith("Library/Hard_Bounce/")


def test_a_plan_of_another_change_is_refused_with_its_dry_run_before_any_job(root):
    api, _ = cli_api(root)
    plan = plan_of(api, RENAME)
    other = {"op": "rename", "playlist": "Hard_Bounce", "folder": "Hard_Typo"}
    answer = api.save_playlists(op=other, files={"choice": "leave"}, plan_id=plan)
    assert (answer["ok"], answer["outcome"], answer["reason"], answer["message"]) == (
        False, "bad_args", "unknown_id", playlist_words.PLAN_OTHER_CHANGE)
    assert answer["next"] == [{"run": "playlist rename Hard_Bounce Hard_Typo --dry-run", "why": playlist_words.PLAN_DRY_RUN_WHY}]
    assert api._jobs.registry.list() == [] and root.playlists_file.read_text() == PLAYLISTS


def test_a_plan_of_another_command_is_refused_naming_it(root):
    api, _ = cli_api(root)
    other = plan_store.save(root.support, "tidy run", str(root.root), {}, {"command": "tidy run"})
    answer = api.save_playlists(op=RENAME, files={"choice": "leave"}, plan_id=other)
    assert (answer["outcome"], answer["reason"]) == ("bad_args", "unknown_id")
    assert answer["message"] == words.PLAN_OTHER_COMMAND.format(other="tidy run", command="playlist rename")
    assert answer["next"] == [{"run": "playlist rename --dry-run", "why": words.PLAN_COMMAND_WHY}]
    nameless = plan_store.save(root.support, "x", str(root.root), {}, {})
    assert words.PLAN_UNNAMED_COMMAND in api.save_playlists(op=RENAME, plan_id=nameless)["message"]
    assert api.save_playlists(op=RENAME, plan_id="plan:0123456789ab")["reason"] == "unknown_id"  # no such plan


def test_a_plan_stands_for_its_version_and_an_if_version_that_differs_is_refused(root):
    api, rec = cli_api(root)
    plan = plan_of(api, RENAME)
    version = api.playlists()["version"]
    answer = api.save_playlists(op=RENAME, files={"choice": "leave"}, plan_id=plan, loaded_version="a" * 64)
    assert (answer["outcome"], answer["reason"], answer["message"]) == ("bad_args", "conflicting_flags", playlist_words.PLAN_VERSION_TWO)
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "leave"}, plan_id=plan, loaded_version=version))
    assert f.ok  # the same version says it twice
    # leave with a plan moves nothing: no batch, the folder and the songs stay, the file holds the renamed line
    assert f.result["batches"] == [] and (root.library / "Hard_Bounce").is_dir() and not (root.library / "Hard_New").exists()
    paths = [t["path"] for t in load_state(root)["tracks"].values() if t.get("path")]
    assert paths and all(x.startswith("Library/Hard_Bounce/") for x in paths)
    assert "Hard_New = " in root.playlists_file.read_text() and "Hard_Bounce = " not in root.playlists_file.read_text()


def test_a_plan_on_a_file_that_changed_is_refused_with_the_dry_run_to_make_a_new_one(root):
    api, _ = cli_api(root)
    plan = plan_of(api, RENAME)
    root.playlists_file.write_text(PLAYLISTS + "# a note\n")
    answer = api.save_playlists(op=RENAME, files={"choice": "move"}, plan_id=plan)
    assert (answer["outcome"], answer["reason"]) == ("refused", "version_changed")
    assert answer["next"] == [{"run": "playlist rename Hard_Bounce Hard_New --dry-run", "why": playlist_words.PLAN_STALE_WHY}]
    assert api._jobs.registry.list() == []


def test_a_plan_does_not_answer_the_question_and_belongs_to_a_change_not_to_rows(root):
    api, _ = cli_api(root)
    plan = plan_of(api, RENAME)
    answer = api.prejob_save_playlists(op=RENAME, plan_id=plan)  # (the job's own answer is the same refusal)
    assert (answer["outcome"], answer["reason"]) == ("refused", "needs_choice") and answer["data"]["items"]
    answer = api.save_playlists(SWAPPED, plan_id=plan)
    assert (answer["ok"], answer["kind"], answer["message"]) == (False, "refused", playlist_words.SAVE_PLAN_NEEDS_OP)


def test_a_plan_of_a_change_with_no_files_to_move_binds_the_version_alone(root):
    api, rec = cli_api(root)
    disable = {"op": "disable", "playlist": "Powertrance"}
    plan = plan_of(api, disable)
    assert plan_store.load(root.support, plan, str(root.root)).items == {}
    assert wait_job(api, rec, api.save_playlists(op=disable, plan_id=plan)).ok
    assert api.save_playlists(op=disable, plan_id=plan)["reason"] == "version_changed"  # the file is another now


# --- `tidy run`: the ways, the dry run's selection and the plan ---

def row_of(file_id, placed_by="app", skip=None):
    return TidyRow(f"t{file_id}", file_id, f"Library/Old/{file_id}.aiff", f"Library/New/{file_id}.aiff", placed_by, skip)


@pytest.mark.parametrize("args, way", [
    ({}, None),
    ({"moves": [[1, "a"]]}, "files"),
    ({"every": True}, "all"),
    ({"every": True, "with_yours": True}, "all_with_yours"),
    ({"plan_id": "plan:0123456789ab"}, "plan"),
    ({"plan_id": "plan:0123456789ab", "moves": [[1, "a"]]}, "plan"),
])
def test_tidy_way_names_the_way_a_tidy_up_is_asked_for(args, way):
    assert tidy_way(args.get("moves"), args.get("every", False), args.get("with_yours", False), args.get("plan_id")) == way


@pytest.mark.parametrize("args, reason, message", [
    ({"moves": [[1, "a"]], "every": True}, "conflicting_flags", words.TIDY_ONE_WAY),
    ({"plan_id": "plan:0123456789ab", "every": True}, "conflicting_flags", words.TIDY_PLAN_CHOSE),
    ({"plan_id": "plan:0123456789ab", "every": True, "with_yours": True}, "conflicting_flags", words.TIDY_PLAN_CHOSE),
    ({"plan_id": "plan:0123456789ab", "with_yours": True}, "conflicting_flags", words.TIDY_PLAN_CHOSE),
    ({"with_yours": True}, "conflicting_flags", words.TIDY_YOURS_NEEDS_ALL),
    ({"moves": [[1, "a"]], "with_yours": True}, "conflicting_flags", words.TIDY_YOURS_NEEDS_ALL),
])
def test_tidy_way_refuses_ways_that_do_not_go_together_in_its_words(args, reason, message):
    with pytest.raises(BadId) as refused:
        tidy_way(args.get("moves"), args.get("every", False), args.get("with_yours", False), args.get("plan_id"))
    assert (refused.value.reason, refused.value.message) == (reason, message)


def test_tidy_way_takes_an_empty_list_of_files_for_nothing_chosen():
    with pytest.raises(ValueError, match="No files were chosen to move."):
        tidy_way([], False, False, None)


def test_tidy_chosen_picks_the_rows_each_way_names_in_the_previews_order():
    rows = [row_of(1), row_of(2, "user"), row_of(3, "import", "name_taken"), row_of(4, "user", "offline"), row_of(5)]
    ids = lambda picked: [r.file_id for r in picked]  # noqa: E731
    assert ids(tidy_chosen(rows, "all", ())) == [1, 5]
    assert ids(tidy_chosen(rows, "all_with_yours", ())) == [1, 2, 5]  # a yours row that can't move stays out
    assert ids(tidy_chosen(rows, "files", [(5, "x"), (2, "y"), (5, "z")])) == [2, 5]  # each once, the preview's order
    with pytest.raises(BadId) as refused:
        tidy_chosen(rows, "files", [(1, "x"), (9, "y")])
    assert (refused.value.reason, refused.value.message) == ("unknown_id", words.TIDY_NOT_LISTED.format(file="file:9"))
    with pytest.raises(ValueError):
        tidy_chosen(rows, "plan", ())


def out_of_place(root, *keys):
    """The api, with these songs' files in a folder the playlist order doesn't put them in, and their preview rows by key."""
    place_elsewhere(root, *keys)
    api, rec = cli_api(root)
    return api, rec, {r["track_id"]: r for r in api.tidy_preview()["rows"]}


def make_yours(root, key):
    """The file of `key` is the user's own placement (`placed_by` is the files table's own, not the save_state's)."""
    with db.connect(root.db_file) as conn:
        conn.execute("UPDATE files SET placed_by = 'user' WHERE id = ?", (load_state(root)["tracks"][key]["file_id"],))
        conn.commit()


def move_again(root, key, folder="Elsewhere2"):
    """The file of `key` moved by hand to another folder (and its record with it), as after a dry run."""
    state = load_state(root)
    e = state["tracks"][key]
    (root.root / "Library" / folder).mkdir(exist_ok=True)
    new = f"Library/{folder}/{e['path'].rsplit('/', 1)[1]}"
    (root.root / e["path"]).rename(root.root / new)
    state["tracks"][key] = {**e, "path": new}
    library.save_state(root, state)


def tidy_plan(api, **selection):
    """The plan a `tidy run` dry run makes (`call._dry_run`: the preview's answer saved under the command line)."""
    answer = api.tidy_preview(**selection)
    assert answer["ok"], answer
    return api.save_plan("tidy run", answer, "tidy run")


def test_a_bare_preview_gives_every_row_a_key_and_points_at_the_dry_runs_that_make_a_plan(root):
    api, rec, rows = out_of_place(root, "t1", "t2")
    page = api.tidy_preview()
    assert [r["key"] for r in page["rows"]] == [f"file:{r['file_id']}" for r in page["rows"]]
    assert "items" not in page and "plan_extra" not in page
    assert page["next"] == [{"run": "tidy run --all --dry-run", "why": words.TIDY_ALL_WHY}]  # nobody's own placement
    make_yours(root, "t1")
    assert [n["run"] for n in api.tidy_preview()["next"]] == ["tidy run --all --dry-run", "tidy run --all --with-yours --dry-run"]
    make_yours(root, "t2")
    assert api.tidy_preview()["next"] == [{"run": "tidy run --all --with-yours --dry-run", "why": words.TIDY_YOURS_WHY}]


def test_a_preview_that_has_nothing_to_point_at_says_no_next(root):
    api, _ = cli_api(root)
    page = api.tidy_preview()
    assert page["rows"] == [] and "next" not in page


def test_a_preview_with_a_selection_lists_the_chosen_rows_the_plan_items_and_the_way(root):
    api, rec, rows = out_of_place(root, "t1", "t2")
    make_yours(root, "t2")
    every = api.tidy_preview(every=True)
    assert [r["track_id"] for r in every["rows"]] == ["t1"] and every["ticked"] == 1
    assert every["plan_extra"] == {"way": "all"} and "next" not in every
    assert every["yours"]["movable"] == 1 and every["empty"] is False  # the whole library's, not the selection's
    assert every["items"] == [{"key": rows["t1"]["key"], "file_id": rows["t1"]["file_id"],
                               "from_path": rows["t1"]["from_path"], "to": rows["t1"]["to"]}]
    both = api.tidy_preview(every=True, with_yours=True)
    assert [r["track_id"] for r in both["rows"]] == [r["track_id"] for r in api.tidy_preview()["rows"]]
    assert both["plan_extra"] == {"way": "all_with_yours"} and [i["key"] for i in both["items"]] == [r["key"] for r in both["rows"]]
    named = api.tidy_preview(moves=moves(rows["t2"]))
    assert [r["track_id"] for r in named["rows"]] == ["t2"] and named["plan_extra"] == {"way": "files"}
    assert [i["key"] for i in named["items"]] == [rows["t2"]["key"]]


def test_a_preview_names_the_file_that_is_not_out_of_place_and_the_ways_that_clash(root):
    api, rec, rows = out_of_place(root, "t2")
    in_place = load_state(root)["tracks"]["t1"]
    answer = api.tidy_preview(moves=[[in_place["file_id"], in_place["path"]]])
    assert (answer["ok"], answer["outcome"], answer["reason"], answer["message"]) == (
        False, "bad_args", "unknown_id", words.TIDY_NOT_LISTED.format(file=f"file:{in_place['file_id']}"))
    answer = api.tidy_preview(moves=moves(rows["t2"]), every=True)
    assert (answer["reason"], answer["message"]) == ("conflicting_flags", words.TIDY_ONE_WAY)
    assert api.tidy_preview(with_yours=True)["reason"] == "conflicting_flags"


def test_every_moves_the_ticked_files_only_and_with_yours_the_users_own_too(root):
    api, rec, rows = out_of_place(root, "t1", "t2")
    make_yours(root, "t2")
    f = wait_job(api, rec, api.tidy_up(every=True))
    assert f.ok and f.result["moved"] == 1 and f.result["skipped"] == []
    paths = {k: t["path"] for k, t in load_state(root)["tracks"].items()}
    assert paths["t1"].startswith("Library/Hard_Bounce/") and paths["t2"].startswith("Library/Elsewhere/")
    assert api._result_words("tidy_up", f.result) == {"data": {"batch_id": f"moves:{f.result['batch_id']}"}, "next": [
        {"run": f"batch undo moves:{f.result['batch_id']} --dry-run", "why": words.TIDY_UNDO_WHY}]}
    g = wait_job(api, rec, api.tidy_up(every=True, with_yours=True))
    assert g.ok and g.result["moved"] == 1 and load_state(root)["tracks"]["t2"]["path"] == LOSSY


def test_a_way_that_chooses_nothing_makes_no_batch_and_says_so(root):
    api, rec = cli_api(root)
    f = wait_job(api, rec, api.tidy_up(every=True))
    assert f.ok and f.result["batch_id"] is None and f.result["moved"] == 0 and f.result["skipped"] == []
    assert api._result_words("tidy_up", f.result) == {"message": words.TIDY_NOTHING}
    assert api.move_batches()["total"] == 0


def test_a_tidy_up_that_says_no_way_or_two_is_refused_before_any_job(root):
    api, rec, rows = out_of_place(root, "t1")
    answer = api.tidy_up()
    assert (answer["outcome"], answer["reason"], answer["message"]) == ("bad_args", "usage", words.TIDY_SAY_WHICH)
    assert api.prejob_tidy_up() == answer
    for kwargs, reason in (({"moves": moves(rows["t1"]), "every": True}, "conflicting_flags"),
                           ({"every": True, "plan_id": "plan:0123456789ab"}, "conflicting_flags"),
                           ({"plan_id": "plan:0123456789ab"}, "unknown_id")):
        assert api.tidy_up(**kwargs)["reason"] == reason and api.prejob_tidy_up(**kwargs)["reason"] == reason
    assert api.prejob_tidy_up(every=True) == {"ok": True}
    assert api._jobs.registry.list() == [] and load_state(root)["tracks"]["t1"]["path"].startswith("Library/Elsewhere/")


def test_undo_moves_answers_its_refusal_before_a_job_too(root):
    api, _ = cli_api(root)
    answer = api.prejob_undo_moves(99)
    assert (answer["kind"], answer["message"]) == ("refused", "Discjockey has no record of these moves.")
    assert api.undo_moves(99) == answer and api.prejob_undo_moves("1")["kind"] == "refused"
    assert api._jobs.registry.list() == []


def test_a_plan_that_stands_moves_its_files_and_says_nothing_else(root):
    api, rec, rows = out_of_place(root, "t1", "t2")
    plan = tidy_plan(api, every=True)
    assert plan_store.load(root.support, plan, str(root.root)).extra == {"way": "all", "command": "tidy run"}
    f = wait_job(api, rec, api.tidy_up(plan_id=plan))
    assert f.ok and f.result["moved"] == 2 and f.result["skipped"] == [] and "new_since_plan" not in f.result
    assert api._result_words("tidy_up", f.result)["next"][0]["run"] == f"batch undo moves:{f.result['batch_id']} --dry-run"
    assert "outcome" not in api._result_words("tidy_up", f.result)


def test_a_planned_file_moved_by_hand_since_is_skipped_changed_and_the_outcome_is_partial_for_a_tidy_run(root):
    api, rec, rows = out_of_place(root, "t1", "t2")
    plan = tidy_plan(api, every=True)
    move_again(root, "t2")
    f = wait_job(api, rec, api.tidy_up(plan_id=plan))
    assert f.ok and f.result["moved"] == 1
    [skipped] = f.result["skipped"]
    assert (skipped["label"], skipped["from"], skipped["to"], skipped["reason"], skipped["text"]) == (
        "Armin Hermann - Get Naughty", "Elsewhere", "Hard_Bounce/not_lossless", "changed", "Changed since the list was shown")
    assert f.result["headline"] == "Moved 1 file. 1 not moved:"
    assert api._result_words("tidy_up", f.result)["outcome"] == "partial"
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Elsewhere2/")


def test_a_file_whose_target_changed_since_the_plan_is_changed_too(root):
    api, rec, rows = out_of_place(root, "t2")
    plan = tidy_plan(api, every=True)
    state = load_state(root)
    state["tracks"]["t2"] = {**state["tracks"]["t2"], "folder": "Powertrance"}  # another playlist order now
    library.save_state(root, state)
    answer = api.tidy_up(plan_id=plan)
    assert (answer["outcome"], answer["reason"]) == ("refused", "changed")  # its only file no longer stands


def test_a_file_out_of_place_since_the_plan_is_new_and_not_moved(root):
    api, rec, rows = out_of_place(root, "t1")
    plan = tidy_plan(api, every=True)
    place_elsewhere(root, "t2")
    f = wait_job(api, rec, api.tidy_up(plan_id=plan))
    new = [r for r in api.tidy_preview()["rows"] if r["track_id"] == "t2"][0]["key"]
    assert f.ok and f.result["moved"] == 1 and f.result["new_since_plan"] == [new] and f.result["skipped"] == []
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Elsewhere/")
    words_of = api._result_words("tidy_up", f.result)
    assert words_of["next"][-1] == {"run": "tidy run --dry-run", "why": words.TIDY_NEW_WHY} and "outcome" not in words_of


def test_a_plan_none_of_whose_files_stands_is_refused_as_changed_before_any_job(root):
    api, rec, rows = out_of_place(root, "t2")
    plan = tidy_plan(api, every=True)
    move_again(root, "t2")
    answer = api.tidy_up(plan_id=plan)
    assert (answer["outcome"], answer["reason"]) == ("refused", "changed")
    assert api.prejob_tidy_up(plan_id=plan) == answer and api._jobs.registry.list() == []


def test_named_files_with_a_plan_move_only_those_and_a_named_new_file_is_new(root):
    api, rec, rows = out_of_place(root, "t1", "t2")
    plan = tidy_plan(api, every=True)
    place_t1 = rows["t1"]
    f = wait_job(api, rec, api.tidy_up(moves=moves(place_t1), plan_id=plan))
    assert f.ok and f.result["moved"] == 1 and f.result["skipped"] == [] and "new_since_plan" not in f.result  # t2 is no skipped row
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Elsewhere/")
    one = tidy_plan(api, moves=moves(rows["t2"]))  # a plan of t2 only
    g = wait_job(api, rec, api.tidy_up(moves=moves(rows["t2"]), plan_id=one))
    assert g.ok and g.result["moved"] == 1


def test_a_named_file_the_plan_lacks_is_new_and_one_that_is_nowhere_is_refused(root):
    api, rec, rows = out_of_place(root, "t1")
    plan = tidy_plan(api, every=True)
    place_elsewhere(root, "t2")
    t2 = [r for r in api.tidy_preview()["rows"] if r["track_id"] == "t2"][0]
    f = wait_job(api, rec, api.tidy_up(moves=[*moves(rows["t1"]), *moves(t2)], plan_id=plan))
    assert f.ok and f.result["moved"] == 1 and f.result["new_since_plan"] == [t2["key"]]


def test_a_named_file_that_is_neither_in_the_plan_nor_out_of_place_is_refused_as_the_dry_run_does(root):
    api, rec, rows = out_of_place(root, "t1")
    plan = tidy_plan(api, every=True)
    t2 = load_state(root)["tracks"]["t2"]  # in place: no row, no item
    answer = api.tidy_up(moves=[*moves(rows["t1"]), [t2["file_id"], t2["path"]]], plan_id=plan)
    assert (answer["outcome"], answer["reason"], answer["message"]) == (
        "bad_args", "unknown_id", words.TIDY_NOT_LISTED.format(file=f"file:{t2['file_id']}"))
    assert api._jobs.registry.list() == []


def test_a_plan_with_all_or_with_yours_is_refused_and_a_plan_of_another_command_names_it(root):
    api, rec, rows = out_of_place(root, "t1")
    plan = tidy_plan(api, every=True)
    answer = api.tidy_up(every=True, plan_id=plan)
    assert (answer["reason"], answer["message"]) == ("conflicting_flags", words.TIDY_PLAN_CHOSE)
    other = plan_store.save(root.support, "sync run", str(root.root), {}, {"command": "sync run"})
    answer = api.tidy_up(plan_id=other)
    assert (answer["outcome"], answer["reason"]) == ("bad_args", "unknown_id")
    assert answer["message"] == words.PLAN_OTHER_COMMAND.format(other="sync run", command="tidy run")
    assert api.plan_checked(other, "tidy run")["reason"] == "unknown_id" and api.plan_checked(plan, "tidy run") == {"ok": True}
    assert api._jobs.registry.list() == []


def test_a_stopped_tidy_up_with_a_plan_still_carries_what_it_left_out(root, monkeypatch):
    api, rec, rows = out_of_place(root, "t1", "t2")
    plan = plan_store.load(root.support, tidy_plan(api, every=True), str(root.root))
    gone = {"key": "file:999", "file_id": 999, "from_path": "Library/Elsewhere/Gone.aiff", "to": "Hard_Bounce"}
    bigger = plan_store.save(root.support, plan.kind, str(root.root), {**plan.items, "file:999": gone}, plan.extra)
    stop_after_the_first_move(api, monkeypatch)  # file 999 has no record any more: left out by name; Stop after the first move
    f = wait_job(api, rec, api.tidy_up(plan_id=bigger))
    assert (f.ok, f.problem) == (False, "stopped")
    assert f.result["stopped"] is True and f.result["moved"] == 1
    assert [(s["reason"], s["label"]) for s in f.result["skipped"]] == [("stopped", "Vatoz Locoz - Gimme Gimme"),
                                                                      ("changed", "Gone.aiff")]
    assert f.result["headline"] == "Moved 1 file. 2 not moved:"


def test_an_undo_with_a_skipped_move_is_partial_and_only_names_its_batch(root):
    api, _ = cli_api(root)
    skipped = [{"label": "a", "from": "A", "to": "B", "reason": "place_taken", "text": "x"}]
    undone = {"batch_id": 2, "title": "Undo of: Tidy-up", "moved": 1, "headline": "h", "skipped": skipped, "stopped": False}
    assert api._result_words("undo_moves", undone) == {"outcome": "partial", "data": {"batch_id": "moves:2"}}
    assert api._result_words("undo_moves", {**undone, "skipped": []}) == {"data": {"batch_id": "moves:2"}}
    assert api._result_words("undo_moves", {**undone, "batch_id": None, "moved": 0, "skipped": []}) == {}  # its headline says it
    assert api._result_words("tidy_up", {**undone, "moved": 0}) == {"outcome": "partial", "data": {"batch_id": "moves:2"}}  # a batch that moved nothing: nothing to undo


# --- a batch undone already is refused; a run in which nothing moved leaves no batch; where a batch started ---

def moved_and_undone(root, api_class=HubApi):
    """t2 tidied and then undone: the api, its recorder, the tidy-up's batch and the undo's."""
    old = place_t2_elsewhere(root)
    api, rec = make_api(root, api_class=api_class)
    refreshed(api, rec)
    row = api.tidy_preview()["rows"][0]
    tidied = wait_job(api, rec, api.tidy_up(moves(row)))
    undone = wait_job(api, rec, api.undo_moves(tidied.result["batch_id"]))
    assert tidied.ok and undone.ok and (root.root / old).exists()
    return api, rec, tidied.result["batch_id"], undone.result["batch_id"]


def test_a_second_undo_of_a_batch_is_refused_before_any_job_and_the_real_undo_stays_its_undone_by(root):
    api, rec, first, undo = moved_and_undone(root, CliApi)
    jobs = len(api._jobs.registry.list())
    expected = words.UNDONE_ALREADY.format(id=undo)
    assert expected.startswith("These moves were undone already, by moves:") and f"by moves:{undo}." in expected
    for answer in (api.undo_moves(first), api.prejob_undo_moves(first)):
        assert (answer["kind"], answer["message"]) == ("refused", expected)
    assert len(api._jobs.registry.list()) == jobs  # no job record, no worker
    log = api.move_batches()
    assert [(b["id"], b["undone_by"]) for b in log["batches"]] == [(undo, None), (first, undo)] and log["total"] == 2
    assert api.prejob_undo_moves(undo) == {"ok": True}  # the undo itself is no batch undone: only a batch an undo did


def test_the_dry_run_of_an_undo_already_made_says_so_in_its_own_words(root):
    api, rec, first, undo = moved_and_undone(root, CliApi)
    preview = api.undo_preview(first)
    assert preview["ok"] and preview["undone_by"] == undo and preview["nothing_left"] is True and preview["moving"] == 0
    assert api.result_words("undo_preview", preview)["message"] == words.UNDONE_ALREADY.format(id=undo)
    assert "undone_by" not in api.undo_preview(undo) and "message" not in api.result_words("undo_preview", api.undo_preview(undo))


def test_an_undo_that_put_back_only_part_may_be_asked_again_while_the_rest_could_still_go_back(root):
    """A file stands in the old place of one of the two: that move is skipped (`place_taken`), the other goes back; the
    batch is undone in part, not "already", so the second undo moves the rest once the place is free."""
    place_elsewhere(root, "t1", "t2")
    api, rec = cli_api(root)
    rows = api.tidy_preview()["rows"]
    tidied = wait_job(api, rec, api.tidy_up([[r["file_id"], r["from_path"]] for r in rows]))
    assert tidied.result["moved"] == 2
    old = {r["track_id"]: r["from_path"] for r in rows}
    stray = root.root / old["t1"]
    stray.write_bytes(b"someone else's file")  # not a recorded file: the old place is taken for now
    first = wait_job(api, rec, api.undo_moves(tidied.result["batch_id"]))
    assert first.result["moved"] == 1 and [s["reason"] for s in first.result["skipped"]] == ["place_taken"]
    stray.unlink()
    tidy._begin(root, no_emit)  # the scan that notices it is gone
    assert api.prejob_undo_moves(tidied.result["batch_id"]) == {"ok": True}
    assert api.undo_preview(tidied.result["batch_id"]).get("undone_by") is None
    second = wait_job(api, rec, api.undo_moves(tidied.result["batch_id"]))
    assert second.ok and second.result["moved"] == 1 and (root.root / old["t1"]).exists()
    assert api.prejob_undo_moves(tidied.result["batch_id"])["kind"] == "refused"  # nothing left now


def test_a_tidy_up_in_which_nothing_moved_leaves_no_batch_and_the_job_still_lists_the_skips(root):
    place_t2_elsewhere(root)
    api, rec = make_api(root)
    row = api.tidy_preview()["rows"][0]
    f = wait_job(api, rec, api.tidy_up([[row["file_id"], "Library/Somewhere/else.aiff"]]))
    assert f.ok and f.result["batch_id"] is None and f.result["moved"] == 0
    assert [s["reason"] for s in f.result["skipped"]] == ["changed"] and f.result["headline"] == "Moved 0 files. 1 not moved:"
    assert api.move_batches() == {"ok": True, "batches": [], "total": 0}
    assert api._result_words("tidy_up", f.result)["outcome"] == "partial" and "next" not in api._result_words("tidy_up", f.result)


def test_a_save_whose_moves_were_all_skipped_still_lists_them_without_a_batch(root):
    place_t2_elsewhere(root)
    api, _ = make_api(root)
    row = api.tidy_preview()["rows"][0]
    skipped = tidy.tidy_up(root, [(row["file_id"], "Library/Somewhere/else.aiff")], started_by="save")
    nothing = tidy.tidy_up(root, [], started_by="save")
    shown = api._batch_results([skipped, nothing])
    assert [(b["batch_id"], b["moved"], [s["reason"] for s in b["skipped"]]) for b in shown] == [(None, 0, ["changed"])]


def test_a_batch_a_command_starts_says_terminal_and_the_windows_says_window(root):
    place_t2_elsewhere(root)
    for api_class, via in ((CliApi, "terminal"), (HubApi, "window")):
        api, rec = make_api(root, api_class=api_class)
        refreshed(api, rec)
        row = api.tidy_preview()["rows"][0]
        tidied = wait_job(api, rec, api.tidy_up(moves(row)))
        undone = wait_job(api, rec, api.undo_moves(tidied.result["batch_id"]))
        with db.connect(root.db_file, read_only=True) as conn:
            assert [db.batch(conn, b.result["batch_id"]).via for b in (tidied, undone)] == [via, via], api_class
        # the undo put t2 back in `Elsewhere`: the next round has something to tidy again


# --- the job's numbers, the save's sums and the count lines (issue 39 phase 6, V6.11 E11c) ---

RENAMED = [{"folder": "Hard_New", "link": HARD[1], "enabled": True}, {"folder": "Powertrance", "link": POWER[1], "enabled": True}]
FILES_MOVE = {"choice": "move"}
RENAME_ONLY = [["Hard_Bounce", "Hard_New"]]


def progress_of(rec):
    """The `MovesProgress` events as `(batch, done, total, job_done, job_total)`."""
    return [(e.batch_id, e.done, e.total, e.job_done, e.job_total) for e in rec.events if type(e).__name__ == "MovesProgress"]


def outcomes_of(rec):
    """What each `MovesProgress` says happened to its move."""
    return [e.outcome for e in rec.events if type(e).__name__ == "MovesProgress"]


def window_picks(change):
    """What the window sends for a change with the folder rename on: the rows that rename carries are not sent."""
    return [m for r in change["tidy"]["rows"] if not r["by_rename"] for m in moves(r)]


def rename_and_move_save(root, api, rec):
    """A save of one folder rename (which carries t2) and one file moved on its own (t1, which sits elsewhere): a folder
    batch, then a file batch. Returns the job's end."""
    place_elsewhere(root, "t1")
    refreshed(api, rec)
    change = api.preview_playlist_change(RENAMED, read_unread=True)
    assert [i["key"] for i in change["items"]] == ["rename:Hard_Bounce", "file:1", "file:2"]
    rec.events.clear()  # the save job's events alone
    return wait_job(api, rec, api.save_playlists(RENAMED, api.playlists()["version"], {
        "choice": "move", "renames": RENAME_ONLY, "moves": window_picks(change)}))


def test_moves_progress_job_counts(root):
    api, rec = make_api(root)
    f = rename_and_move_save(root, api, rec)
    assert f.ok and [b["moved"] for b in f.result["batches"]] == [1, 1]
    # one rename (of one file) and one move are two moves asked: the total stands from the first event and never shrinks, the done
    # count rises across both batches (each event says its batch's own done and total beside the job's)
    assert progress_of(rec) == [(1, 1, 1, 1, 2), (2, 1, 1, 2, 2)]
    assert api._jobs.registry.get(f.job_id).state()["progress"]["line"] == "2 of 2"  # `job show` says the job's numbers
    rec.events.clear()
    place_elsewhere(root, "t1", "t2")
    rows = api.tidy_preview()["rows"]
    t = wait_job(api, rec, api.tidy_up([m for r in rows for m in moves(r)]))
    assert t.ok and progress_of(rec) == [(3, 1, 2, 1, 2), (3, 2, 2, 2, 2)]  # one batch: the job's numbers are the batch's
    rec.events.clear()
    u = wait_job(api, rec, api.undo_moves(t.result["batch_id"]))
    assert u.ok and progress_of(rec) == [(4, 1, 2, 1, 2), (4, 2, 2, 2, 2)]


def test_a_refused_rename_still_ends_the_job_at_its_total(root):
    api, rec = make_api(root)
    place_elsewhere(root, "t1")
    refreshed(api, rec)
    change = api.preview_playlist_change(RENAMED, read_unread=True)
    (root.root / "Library" / "Hard_New").mkdir()  # the new name is taken since the page was shown: the rename is skipped at planning
    rec.events.clear()
    f = wait_job(api, rec, api.save_playlists(RENAMED, api.playlists()["version"], {
        "choice": "move", "renames": RENAME_ONLY, "moves": window_picks(change)}))
    assert f.ok and [(b["moved"], len(b["skipped"])) for b in f.result["batches"]] == [(0, 1), (1, 0)]
    # a rename and a file are two moves asked: the refused rename is handled and counted, the batch that held it is dropped (nothing moved)
    # and its id goes to the file batch, whose numbers add to the rename's: the job ends at 2 of 2
    assert progress_of(rec) == [(1, 1, 1, 1, 2), (1, 1, 1, 2, 2)]
    assert outcomes_of(rec) == ["skipped", "moved"]  # the refused rename is no move made: its row must not show a tick
    assert api._jobs.registry.get(f.job_id).state()["progress"]["line"] == "2 of 2"


def test_a_tidy_up_counts_the_moves_it_skipped_at_planning(root):
    api, rec = make_api(root)
    place_elsewhere(root, "t1", "t2")
    rows = api.tidy_preview()["rows"]
    stale = [moves(rows[0])[0], [rows[1]["file_id"], "Library/Elsewhere/wrong.aiff"]]
    rec.events.clear()
    t = wait_job(api, rec, api.tidy_up(stale))
    assert t.ok and t.result["moved"] == 1 and [m["reason"] for m in t.result["skipped"]] == ["changed"]
    assert progress_of(rec) == [(1, 1, 2, 1, 2), (1, 2, 2, 2, 2)]  # the changed file is a move of the run: 2 of 2
    assert outcomes_of(rec) == ["moved", "skipped"]


def test_an_undo_counts_only_the_moves_that_go_back(root):
    api, rec = make_api(root)
    place_elsewhere(root, "t1", "t2")
    t = wait_job(api, rec, api.tidy_up([m for r in api.tidy_preview()["rows"] for m in moves(r)]))
    assert t.ok and t.result["moved"] == 2
    state = load_state(root)
    e = state["tracks"]["t1"]
    (root.root / e["path"]).rename(root.root / "Library/Elsewhere/by hand.aiff")  # one of them is moved on by hand since
    library.save_state(root, {**state, "tracks": {**state["tracks"], "t1": {**e, "path": "Library/Elsewhere/by hand.aiff"}}})
    rec.events.clear()
    u = wait_job(api, rec, api.undo_moves(t.result["batch_id"]))
    assert u.ok and [m["reason"] for m in u.result["skipped"]] == ["moved_on"] and u.result["moved"] == 1
    # the page lists the one row that goes back: the skipped one is no move of the run (1 of 1)
    assert progress_of(rec) == [(2, 1, 1, 1, 1)]


MOVES_LOG = Path(__file__).parent / "fixtures" / "hub_events_moves.jsonl"


def test_the_recorded_moves_log_is_what_a_save_emits(root):
    """`hub_events_moves.jsonl` is the window's replay of a save of a folder rename and a file move (the rename's batch,
    then the file's: the job's numbers across both). Rerun with `DISCJOCKEY_RECORD_MOVES=1` to record it again."""
    api, rec = make_api(root)
    f = rename_and_move_save(root, api, rec)
    lines = [re.sub(r"job:[0-9a-f]{8}", "job:00000001", jobs.event_json(e)) for e in rec.events
             if not isinstance(e, jobs.BlocksChanged)]  # the window's alone, as `scripts/record_hub_events.py` leaves it out
    if os.environ.get("DISCJOCKEY_RECORD_MOVES"):
        MOVES_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert lines == MOVES_LOG.read_text(encoding="utf-8").splitlines()


def test_a_saves_result_sums_its_batches_and_says_where_undo_goes(root):
    api, rec = make_api(root)
    f = rename_and_move_save(root, api, rec)
    assert (f.result["moved"], f.result["undo_list"], f.result["undo_batch"]) == (2, True, None)  # two batches moved files
    assert f.result["moves_skipped"] == []


def test_a_saves_undo_goes_to_the_one_batch_that_moved_and_a_skip_tells_its_tone(root):
    api, rec = make_api(root)
    row = swapped_preview(api, rec)[0]
    stale = save(api, rec, {"choice": "move", "renames": [], "moves": [[row["file_id"], "Library/Elsewhere/wrong.aiff"]]})
    assert stale.ok and (stale.result["moved"], stale.result["undo_batch"], stale.result["undo_list"]) == (0, None, False)
    [skipped] = stale.result["moves_skipped"]
    assert (skipped["reason"], skipped["tone"]) == ("changed", "warn")  # nothing moved: no batch is kept, nothing to undo
    f = save(api, rec, {"choice": "move", "renames": [], "moves": moves(row)})
    assert f.ok and f.result["moved"] == 1 and f.result["undo_list"] is False
    assert f.result["undo_batch"] == f.result["batches"][0]["batch_id"] is not None


def test_the_count_line_is_asked_without_a_read_so_it_answers_next_to_a_sync_and_reads_nothing(root, monkeypatch):
    """The window's re-ask of the count (the person ticks, then rests) is `read_unread` false: it counts from the stored
    reads, so a running sync does not refuse it and no playlist is fetched again on every tick."""
    api, rec = make_api(root)
    place_elsewhere(root, "t1")
    refreshed(api, rec)
    monkeypatch.setattr(api._jobs, "sync_running", lambda: True)
    monkeypatch.setattr(api, "_read_unread", lambda rows: pytest.fail("a count re-ask reads the network"))
    counted = api.preview_playlist_change(RENAMED, None, False, FILES_MOVE)
    assert counted["ok"] and counted["tidy"]["count_text"] == "2 files move: 1 from Hard_Bounce to Hard_New, 1 from Elsewhere to Hard_New."
    assert api.preview_playlist_change(RENAMED, None, True, FILES_MOVE)["kind"] == "sync_running"


def test_the_count_line_of_a_preview_follows_the_answer_to_the_save_question(root):
    api, rec = make_api(root)
    place_elsewhere(root, "t1")
    refreshed(api, rec)
    both = api.preview_playlist_change(RENAMED, read_unread=True)
    # the default save: the rename is one route of the files its folder carries (t2), t1's own move another
    default = "2 files move: 1 from Hard_Bounce to Hard_New, 1 from Elsewhere to Hard_New."
    assert both["tidy"]["count_text"] == default
    sent = window_picks(both)
    all_rows = [m for r in both["tidy"]["rows"] for m in moves(r)]
    counted = lambda files: api.preview_playlist_change(RENAMED, files=files)["tidy"]["count_text"]  # noqa: E731
    assert counted(None) == default and counted(FILES_MOVE) == default
    assert counted({"choice": "leave"}) is None
    assert counted({"choice": "leave", "renames": [], "moves": []}) is None  # the window's leave
    # the window's own answer is counted as sent
    assert counted({"choice": "move", "renames": RENAME_ONLY, "moves": sent}) == default
    one_by_one = counted({"choice": "move", "renames": [], "moves": all_rows})
    assert one_by_one == "2 files move: 1 from Elsewhere to Hard_New, 1 from Hard_Bounce/not_lossless to Hard_New/not_lossless."
    assert counted({"choice": "move", "renames": [], "moves": []}) is None  # nothing ticked, no rename
    # a command's picks are held against the offers
    assert counted({"choice": "move", "no_rename": True}) == one_by_one
    assert counted({"choice": "move", "no_rename": True, "no_moves": [sent[0]]}) \
        == "1 file moves from Hard_Bounce/not_lossless to Hard_New/not_lossless."
    assert api.preview_playlist_change(RENAMED, files={"choice": "move", "renames": [["No", "Such"]]})["reason"] == "unknown_id"
    # a change by `op`, and a change with no files to move at all
    assert api.preview_playlist_change(op=RENAME, files={"choice": "move", "no_rename": True})["tidy"]["count_text"] == one_by_one
    assert api.preview_playlist_change(op=RENAME)["tidy"]["count_text"] == default
    assert api.preview_playlist_change(op={"op": "disable", "playlist": "Powertrance"}, files=FILES_MOVE)["tidy"] is None

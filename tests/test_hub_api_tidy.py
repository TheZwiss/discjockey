"""The bridge's tidy-up, move log and undo, and the save question (plan library stage 2, group 5)."""
import pytest
from hub_helpers import ID1, ID2, LOSSY, PLAYLISTS, TRACKS, fake_spotify, make_api, make_root, refreshed, wait_job

from discjockey import library, playlist_words, tidy, words
from discjockey.hub import plan_store, views
from discjockey.hub.api import CliApi, HubApi, SaveAsk, change_of, save_choice, save_keys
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
    assert api.playlists()["tidy"] == {"waiting": 0}


def test_tidy_preview_lists_the_files_out_of_place_and_the_page_counts_them(root):
    place_t2_elsewhere(root)
    api, _ = make_api(root)
    page = api.tidy_preview()
    assert page["ok"] and [r["track_id"] for r in page["rows"]] == ["t2"] and page["ticked"] == 1
    assert (page["rows"][0]["from"], page["rows"][0]["to"]) == ("Elsewhere", "Hard_Bounce/not_lossless")
    assert api.playlists()["tidy"] == {"waiting": 1}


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
    for bad in (None, "x", [], [[1]], [[True, "a"]], [["1", "a"]], [[1, ""]], [[1, "a", "b"]], [{"file_id": 1}]):
        assert api.tidy_up(bad)["kind"] == "refused", bad
    assert api.undo_moves("1")["kind"] == "refused" and api.undo_moves(True)["kind"] == "refused"
    assert api._jobs.current is None  # none of them started a job
    assert load_state(root)["tracks"]["t2"]["path"].startswith("Library/Elsewhere/")


def test_a_move_list_that_is_not_a_list_is_malformed_and_an_empty_one_is_nothing_chosen(root):
    api, _ = make_api(root)
    for bad in (None, "x", {"a": 1}, 7):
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
    assert api.playlists()["tidy"] == {"waiting": 0}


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
    assert new != old and f.result == {"version": new, "batches": []}  # the page can save again from here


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
    assert api._result_words("save_playlists", f.result) == {}


def test_a_planned_file_moved_by_hand_since_is_skipped_changed_and_the_outcome_is_partial(root):
    api, rec = cli_api(root)
    plan = plan_of(api, RENAME)
    place_elsewhere(root, "t2")
    f = wait_job(api, rec, api.save_playlists(op=RENAME, files={"choice": "move", "no_rename": True}, plan_id=plan))
    assert f.ok and [b["moved"] for b in f.result["batches"]] == [1]
    [skipped] = f.result["skipped"]
    assert (skipped["label"], skipped["from"], skipped["reason"], skipped["text"]) == (
        "Armin Hermann - Get Naughty.aiff", "Hard_Bounce/not_lossless", "changed", "Changed since the list was shown")
    assert api._result_words("save_playlists", f.result) == {
        "outcome": "partial", "message": f"playlists.txt was saved. {playlist_words.SAVE_NOT_MADE_ONE}"}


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

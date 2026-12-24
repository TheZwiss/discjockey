"""The bridge side of issue 33's stage D (plan rekordbox stage D §4, §5 D6b): `track().aiff`, the `aiff_plan` read with its
tag cache, the jobs `convert`, `rename` and `make_aiff` (kind `aiff_batch`), their refusals, a stopped Convert batch
resumed and undone through the unchanged `batch_resume` / `batch_undo` / `undo_upgrade` / `rekordbox_checked`, and the
wiring of D6a's views (the CDJ group's counts and Resume, Upgrade ready's Resume, the Library's `aiff_stopped`). Own
files and a fixture rekordbox in tmp_path (`batch_helpers.make_own_lib`); the services are replaced."""
from __future__ import annotations

import json
import threading
from datetime import datetime

import pytest

from batch_helpers import make_lib, make_own_lib, needs_ffmpeg
from convert_helpers import EXACT
from discjockey import aiff_plan, audio, batches, db, words
from discjockey.events import BatchProgress
from discjockey.hub.api import CliApi
from discjockey.rekordbox.lock import writer_lock
from hub_helpers import ended, listed, make_api, wait_job

pytestmark = needs_ffmpeg

# make_own_lib's songs, by index: 0 mp3 (in rekordbox), 1 mp3_free, 2 clean (a messy name, in rekordbox), 3 clean_free,
# 4 named (a clean AIFF at its clean name), 5 chain (an AIFF 24/96 at its clean name, in rekordbox)
KINDS = ["mp3", "mp3_free", "clean", "clean_free", "named", "chain"]
NOTHING = "Nothing to change: these are clean AIFFs already."


class Box:
    """The hub's view of rekordbox for one test: whether it runs, and the fixture library."""

    def __init__(self, lib, running=False):
        self.lib, self.running = lib, running

    def services(self):
        return {"compare": lambda a, b: EXACT, "rekordbox_running": lambda: self.running,
                "rekordbox_place": lambda: self.lib.place}


@pytest.fixture
def hub(tmp_path, monkeypatch):
    def build(kinds=KINDS, running=False, same_bytes=False):
        lib = make_own_lib(tmp_path, monkeypatch, kinds)
        if not same_bytes:
            apart(lib)
        box = Box(lib, running)
        api, rec = make_api(lib.paths, **box.services())
        return lib, box, api, rec
    return build


def apart(lib):
    """The fixture's files of one kind hold the same bytes, which To-do shows as a duplicate group (whose decision comes
    first, A8): every file gets a content key of its own, so these tests are about the convert side only."""
    with db.connect(lib.paths.db_file) as conn:
        conn.execute("UPDATE files SET content_key = 'own:' || id")


def progress(rec):
    return [(e.done, e.total, e.track_id) for e in rec.events if isinstance(e, BatchProgress)]


def batch_row(lib, batch_id):
    with db.connect(lib.paths.db_file) as conn:
        return db.aiff_batch(conn, batch_id)


def group(api, key):
    return next((g for g in api.todo("all")["groups"] if g["key"] == key), None)


def cdj_group(api):
    return group(api, "cdj")


def head_counts(api):
    """The head's numbers (`all` without its `ids`, which `cdj_all_is_what_convert_all_converts` pins)."""
    return {k: v for k, v in cdj_group(api)["all"].items() if k != "ids"}


def set_rate(lib, i, rate):
    """File i's stored rate: 192 kHz is a file the club players refuse (the CDJ group)."""
    with db.connect(lib.paths.db_file) as conn:
        conn.execute("UPDATE files SET file_rate = ? WHERE id = ?", (rate, db.file_id_at(conn, lib.olds[i])))


def set_kbps(lib, i, kbps):
    """File i's stored bitrate: above 320 kbps is a file the club players refuse (and Convert can still make an AIFF)."""
    with db.connect(lib.paths.db_file) as conn:
        conn.execute("UPDATE files SET file_kbps = ? WHERE id = ?", (kbps, db.file_id_at(conn, lib.olds[i])))


# --- track().aiff ---

def test_a_track_says_what_convert_or_rename_would_do(hub):
    lib, box, api, rec = hub()
    mp3 = api.track(lib.tracks[0])["track"]["aiff"]
    assert set(mp3) == {"action", "why_not", "kind", "from", "to", "name_now", "new_name", "bytes", "lossy", "cdj",
                        "rows", "outcomes", "lossy_text"}
    assert [(r["label"], r["text"] or (r["file_name"], r["new_name"])) for r in mp3["rows"][:3]] == \
        [("Now", mp3["from"]), ("Becomes", mp3["to"]), ("Name", ("Old 0.mp3", "Artist - Song 0.aiff"))]
    assert mp3["rows"][3]["text"] == words.aiff_space_text(mp3["bytes"]) and mp3["lossy_text"] == words.AIFF_LOSSY
    assert [o["tone"] for o in mp3["outcomes"]] == ["kept", "file"]  # rekordbox is there and closed
    assert (mp3["action"], mp3["why_not"], mp3["kind"], mp3["lossy"]) == ("convert", None, "mp3", True)
    assert mp3["to"] == "AIFF · 16-bit · 44.1 kHz" and mp3["from"].startswith("MP3") and mp3["bytes"] > 0
    assert (mp3["name_now"], mp3["new_name"]) == ("Old 0.mp3", "Artist - Song 0.aiff")
    name = api.track(lib.tracks[2])["track"]["aiff"]
    assert (name["action"], name["kind"], name["to"], name["bytes"], name["lossy"]) == ("rename", "name", None, 0, False)
    assert (name["name_now"], name["new_name"]) == ("Messy 2.aiff", "Artist - Song 2.aiff")
    clean = api.track(lib.tracks[4])["track"]["aiff"]
    assert (clean["action"], clean["why_not"], clean["new_name"]) == (None, "named_already", None)
    assert clean["from"] == "AIFF · 16-bit · 44.1 kHz" and clean["name_now"] == "Artist - Song 4.aiff"
    chain = api.track(lib.tracks[5])["track"]["aiff"]
    assert (chain["action"], chain["kind"], chain["name_now"], chain["new_name"]) == \
        ("convert", "aiff_hires", "Artist - Song 5.aiff", "Artist - Song 5.aiff")


def test_a_track_says_why_cdj_refuses_its_file(hub):
    lib, box, api, rec = hub(["clean"])
    set_rate(lib, 0, 192000)
    got = api.track(lib.tracks[0])["track"]["aiff"]
    assert got["cdj"]["short"] and got["cdj"]["words"]


def test_a_track_has_no_answer_without_a_file_for_a_download_or_with_a_better_version_waiting(hub, tmp_path, monkeypatch):
    lib, box, api, rec = hub(["mp3", "mp3_free"])
    (lib.paths.root / lib.olds[1]).unlink()
    assert api.track(lib.tracks[1])["track"]["aiff"] is None
    (tmp_path / "d").mkdir()
    down = make_lib(tmp_path / "d", monkeypatch, ["mp3"])        # a download with a parked upgrade
    api2, _ = make_api(down.paths, **Box(down).services())
    assert api2.track(down.tracks[0])["track"]["aiff"] is None


# --- aiff_plan ---

def test_the_plan_read_answers_every_scope_in_one_shape(hub):
    lib, box, api, rec = hub()
    one = api.aiff_plan({"kind": "tracks", "tracks": [lib.tracks[0], lib.tracks[4]]})["plan"]
    assert set(one) == {"scope", "items", "skipped", "waiting", "left_text", "kinds", "lossy", "total", "space",
                        "superseded_bytes", "rekordbox", "title_text", "sub_text", "empty_text", "run", "blocked_tone",
                        "format_text", "outcomes", "lossy_text"}
    assert (one["scope"]["label"], one["total"], one["lossy"]) == ("Selection", 1, 1)
    assert [s["reason"] for s in one["skipped"]] == ["named_already"]
    assert (one["waiting"], one["left_text"]) == ([], "1 left as it is")
    assert one["rekordbox"]["needs_closed"] is True
    every = api.aiff_plan({"kind": "lossless", "view": "all"})["plan"]
    assert every["scope"] == {"kind": "lossless", "view": "all", "key": None, "label": "All tracks"}
    assert [i["track"] for i in every["items"]] == [lib.tracks[2], lib.tracks[3], lib.tracks[5]]   # lossy mp3s are not in
    assert every["skipped"] == []
    assert api.aiff_plan({"kind": "cdj"})["plan"]["total"] == 0


def test_the_plan_read_while_a_writer_holds_rekordbox_lock_takes_rekordbox_as_last_seen_and_opens_nothing(hub, monkeypatch):
    lib, box, api, rec = hub(["mp3", "clean"])
    assert api.rekordbox_status()["state"] == "ready"         # the cached state the read will take
    def boom(*a, **kw):
        raise AssertionError("a plan read while a writer holds rekordbox.lock must not open rekordbox's library")
    monkeypatch.setattr(aiff_plan.master, "open_read", boom)
    with writer_lock(lib.paths.support):
        plan = api.aiff_plan({"kind": "tracks", "tracks": [lib.tracks[0], lib.tracks[1]]})["plan"]
    assert plan["total"] == 2 and plan["rekordbox"]["state"] == "ready"
    assert plan["rekordbox"]["needs_closed"] is True          # no lookup: any file may be in rekordbox
    assert plan["rekordbox"]["writing"] is True               # ... said before the words, which are the same then
    assert plan["run"]["label"] == "Make 2 files AIFF" and not plan["run"]["blocked"]


@pytest.mark.parametrize("scope", [None, "cdj", {}, {"kind": "all"}, {"kind": "tracks", "tracks": []},
                                   {"kind": "tracks", "tracks": "t0"}, {"kind": "lossless", "view": "elsewhere"},
                                   {"kind": "lossless", "view": "playlist"}, {"kind": "lossless", "view": "folder", "key": 3}])
def test_a_scope_that_is_none_is_refused(hub, scope):
    lib, box, api, rec = hub(["mp3"])
    assert api.aiff_plan(scope)["kind"] == "refused"


def test_the_tags_of_a_file_are_read_once_until_the_file_changes(hub, monkeypatch):
    lib, box, api, rec = hub(["clean", "named"])
    reads = []
    real = audio.file_facts
    monkeypatch.setattr(audio, "file_facts", lambda p: reads.append(p) or real(p))
    scope = {"kind": "lossless", "view": "all"}
    api.aiff_plan(scope)
    first = len(reads)
    assert first >= 2                                        # the two own AIFFs in the library format
    api.aiff_plan(scope)
    api.track(lib.tracks[0])
    assert len(reads) == first                               # the panel again, a details card: no file read
    file = lib.paths.root / lib.olds[0]
    file.write_bytes(file.read_bytes() + b"\0")              # the file changed: its key is new
    api.aiff_plan(scope)
    assert len(reads) > first


def test_the_plans_button_runs_it_the_way_of_its_scope(hub):
    lib, box, api, rec = hub(running=True)
    two = [lib.tracks[0], lib.tracks[1]]
    one = api.aiff_plan({"kind": "tracks", "tracks": two})["plan"]
    assert (one["run"]["id"], one["run"]["command"]) == ("convert", f"aiff convert {two[0]} {two[1]}")
    assert (one["run"]["blocked_text"], one["blocked_tone"]) == ("Quit rekordbox before you start", "muted")
    assert (one["title_text"], one["sub_text"], one["empty_text"]) == ("2 tracks selected", "2 can become clean AIFF",
                                                                       None)
    every = api.aiff_plan({"kind": "lossless", "view": "all"})["plan"]
    assert (every["run"]["id"], every["run"]["command"]) == ("make_aiff", "aiff convert --all")
    assert api.aiff_plan({"kind": "cdj"})["plan"]["run"] is None
    renamed = api.aiff_plan({"kind": "tracks", "tracks": two}, "rename")["plan"]
    assert renamed["run"] is None or renamed["run"]["id"] == "rename"
    todo = api.aiff_plan({"kind": "tracks", "tracks": two}, origin="todo")["plan"]
    assert (todo["title_text"], todo["run"]["label"]) == ("2 files for CDJs", "Convert 2 to AIFF")
    assert todo["run"]["command"] == one["run"]["command"]   # words only: the same files
    assert api.aiff_plan({"kind": "cdj"}, origin="nowhere")["kind"] == "refused"


# --- the jobs ---

def test_convert_runs_one_aiff_batch_and_lists_what_it_left_as_it_is(hub):
    lib, box, api, rec = hub()
    f = wait_job(api, rec, api.convert([lib.tracks[0], lib.tracks[2], lib.tracks[4]], "library"))
    assert f.ok and f.kind == "aiff_batch"
    r = f.result
    assert (r["state"], r["total"], r["done"], r["skipped"], r["failed"]) == ("done", 3, 2, 1, 0)
    assert [(i["track"], i["state"], i["reason"]) for i in r["results"]] == [
        (lib.tracks[0], "done", None), (lib.tracks[2], "done", None), (lib.tracks[4], "skipped", "named_already")]
    assert r["results"][2]["message"] == "A clean AIFF with its clean name already." and r["backup"]
    assert listed(r["end"]) == ended("1 made AIFF, 1 given its clean name", "files", lists=[
        ("1 left as it is", [(lib.tracks[4], "warn", r["results"][2]["message"])])])
    row = batch_row(lib, r["batch"])
    assert (row.kind, row.started_by, row.scope) == ("convert", "user", "library:selection")
    assert [i.action for i in row.items] == ["convert", "rename"]
    assert progress(rec)[-1] == (2, 2, None)
    assert lib.entry(0)["path"].endswith(".aiff") and lib.entry(2)["path"] == "Library/A/Artist - Song 2.aiff"
    assert (lib.paths.root / "Superseded").exists()


def test_a_convert_started_in_to_do_says_so_and_a_bad_origin_is_refused(hub):
    lib, box, api, rec = hub()
    assert api.convert([lib.tracks[0]], "sync")["kind"] == "refused"
    for bad in ([], "t0", [3], None):
        assert api.convert(bad)["kind"] == "refused" and api.rename(bad)["kind"] == "refused"
    f = wait_job(api, rec, api.convert([lib.tracks[0], lib.tracks[1]], "todo"))
    assert f.ok and batch_row(lib, f.result["batch"]).scope == "todo:selection"


def test_rename_gives_the_clean_name_only_and_leaves_a_file_that_needs_a_convert(hub):
    lib, box, api, rec = hub()
    f = wait_job(api, rec, api.rename([lib.tracks[2], lib.tracks[0]]))
    assert f.ok and f.kind == "aiff_batch"
    r = f.result
    assert (r["total"], r["done"], r["skipped"]) == (2, 1, 1)
    assert r["results"][1]["reason"] == "needs_convert" and r["results"][1]["action"] == "rename"
    assert batch_row(lib, r["batch"]).kind == "convert" and lib.entry(0)["path"].endswith(".mp3")


def test_a_selection_with_nothing_to_change_is_refused_with_the_engines_words(hub):
    lib, box, api, rec = hub()
    f = wait_job(api, rec, api.convert([lib.tracks[4]]))
    assert (f.ok, f.problem, f.kind) == (False, "refused", "aiff_batch")
    assert f.message == "A clean AIFF with its clean name already."
    assert f.result["batch"] is None and [i["reason"] for i in f.result["results"]] == ["named_already"]
    assert listed(f.result["end"]) == ended(note_text=f.message, note_tone="warn", song_text=f.message,
                                            lists=[("1 left as it is", [(lib.tracks[4], "warn", f.message)])])
    f = wait_job(api, rec, api.rename([lib.tracks[4], lib.tracks[0]]))     # two songs, none to do
    assert f.message == batches.NOTHING_FILE_ELIGIBLE and f.message != "None of these can be upgraded right now."
    f = wait_job(api, rec, api.rename([lib.tracks[0]]))
    assert f.problem == "refused" and f.result["results"][0]["reason"] == "needs_convert"
    with db.connect(lib.paths.db_file) as conn:
        assert db.aiff_batches(conn)[1] == 0                  # a refusal records no batch


def test_make_aiff_runs_the_views_lossless_files_and_names_where_it_started(hub):
    lib, box, api, rec = hub()
    assert api.make_aiff({"kind": "tracks", "tracks": ["t0aaaaaaa"]})["kind"] == "refused"
    f = wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "all"}))
    assert f.ok and f.kind == "aiff_batch"
    r = f.result
    assert (r["total"], r["done"]) == (3, 3)                  # clean, clean_free and the 24/96 chain: the mp3s stay
    row = batch_row(lib, r["batch"])
    assert (row.kind, row.started_by, row.scope) == ("convert", "make_aiff", "library:all")
    assert lib.entry(0)["path"].endswith(".mp3")
    f = wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "all"}))
    assert (f.ok, f.problem, f.message) == (False, "refused", NOTHING)
    assert f.result["batch"] is None and f.result["results"] == []
    assert listed(f.result["end"]) == ended(note_text=NOTHING, note_tone="warn")


@pytest.mark.parametrize("how", ["stopped", "crashed", "rekordbox_open"])
def test_a_convert_that_ends_early_says_why(hub, monkeypatch, how):
    lib, box, api, rec = hub(running=how == "rekordbox_open")
    if how == "stopped":
        real = batches.run
        monkeypatch.setattr(batches, "run", lambda *a, **kw: api.stop() and None or real(*a, **kw))
    if how == "crashed":
        def crash(*args, **kw):
            raise RuntimeError("secret detail")
        monkeypatch.setattr(batches, "_item", crash)
    f = wait_job(api, rec, api.convert([lib.tracks[0], lib.tracks[2]]))
    assert (f.ok, f.problem) == (False, how) and "secret" not in f.message
    left = [("2 still to do", [(k, None, None) for k in (lib.tracks[0], lib.tracks[2])])]
    assert listed(f.result["end"]) == ended(note_text=f.message, note_tone="info" if how == "stopped" else "warn",
                                            lists=left, resume=f"batch resume aiff:{f.result['batch']}")


def test_a_plan_of_no_songs_ends_done_with_nothing_to_count(hub):
    lib, box, _, _ = hub()
    api, rec = make_api(lib.paths, api_class=CliApi, **box.services())  # the command line's: it saves plans
    scope = {"kind": "tracks", "tracks": [lib.tracks[4]]}  # a clean AIFF at its clean name: nothing to plan
    plan_id = api.save_plan("aiff convert", api.aiff_plan(scope), "aiff convert")
    f = wait_job(api, rec, api.convert([lib.tracks[4]], "library", plan_id))
    assert f.ok and (f.result["batch"], f.result["total"]) == (None, 0)
    assert listed(f.result["end"]) == ended()


def test_make_aiff_for_a_folder_view_names_its_key_in_the_scope(hub):
    lib, box, api, rec = hub()
    f = wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "unlisted"}))
    assert f.ok and batch_row(lib, f.result["batch"]).scope == "library:unlisted"


def test_the_cdj_group_counts_and_convert_all_runs_it(hub):
    lib, box, api, rec = hub()
    set_kbps(lib, 0, 400)                                     # files the club players refuse
    set_kbps(lib, 1, 400)
    group = cdj_group(api)
    assert [i["track_id"] for i in group["items"]] == [lib.tracks[0], lib.tracks[1]]
    assert group["all"] == {"n": 2, "k": 0, "ids": lib.tracks[:2]} and group["stopped"] is None
    f = wait_job(api, rec, api.make_aiff({"kind": "cdj"}))
    assert f.ok
    row = batch_row(lib, f.result["batch"])
    assert (row.started_by, row.scope) == ("cdj_all", "todo:cdj") and f.result["done"] == 2


def test_the_cdj_group_opens_rekordbox_only_when_something_it_depends_on_changed(hub, monkeypatch):
    lib, box, api, rec = hub(["mp3", "mp3_free"])
    set_kbps(lib, 0, 400)
    set_kbps(lib, 1, 400)
    reads = []
    real = aiff_plan.read_plan
    monkeypatch.setattr(aiff_plan, "read_plan", lambda *a, **kw: reads.append(1) or real(*a, **kw))
    assert head_counts(api) == {"n": 2, "k": 0} and len(reads) == 1
    assert head_counts(api) == {"n": 2, "k": 0} and api.todo("cdj")["chips"]["cdj"] == 2
    api.todo("all", True)
    assert len(reads) == 1                                    # three more To-do reads, no library opened again
    api.sidebar()
    assert len(reads) == 1
    song = lib.paths.root / lib.olds[1]
    held = song.read_bytes()
    song.unlink()                                             # a file gone with no rescan is part of the key too
    assert head_counts(api) == {"n": 1, "k": 1} and len(reads) == 2
    song.write_bytes(held)                                    # and so is its coming back
    assert head_counts(api) == {"n": 2, "k": 0} and len(reads) == 3
    box.running = True                                        # rekordbox started: its state is part of the key
    assert cdj_group(api)["all"]["k"] == 0 and len(reads) == 4
    (lib.paths.root / lib.olds[1]).unlink()
    wait_job(api, rec, api.rescan_library())                  # a change of the records (their generation)
    assert cdj_group(api) is None or cdj_group(api)["all"]["n"] + cdj_group(api)["all"]["k"] == 1
    assert len(reads) == 5


def test_a_todo_read_with_the_cdj_group_asks_whether_rekordbox_runs_once(hub):
    """`ps` costs ~40 ms: To-do's rekordbox state, its Convert all plan and its reader lookup share one check."""
    lib, box, api, rec = hub(["mp3", "mp3_free"])
    set_kbps(lib, 0, 400)
    set_kbps(lib, 1, 400)
    calls = []
    api._svc.rekordbox_running = lambda: calls.append(1) or box.running
    assert head_counts(api) == {"n": 2, "k": 0}          # the plan is made now: the library is looked up
    assert len(calls) == 1


def test_a_cdj_file_in_a_duplicate_group_is_in_the_duplicate_group_only_until_it_is_answered(hub):
    lib, box, api, rec = hub(["mp3", "mp3_free", "chain"], same_bytes=True)   # songs 0 and 1 hold the same bytes
    for i in (0, 1):
        set_kbps(lib, i, 400)
    set_rate(lib, 2, 192000)                                  # a file of its own that CDJs refuse
    out = api.todo("all")
    dup = group(api, "duplicate")
    assert [g["key"] for g in out["groups"]] == ["duplicate", "cdj"]
    assert [i["track_id"] for i in cdj_group(api)["items"]] == [lib.tracks[2]]        # not the two copies
    assert head_counts(api) == {"n": 1, "k": 0}          # the head counts what the rows hold
    assert api.aiff_plan({"kind": "cdj"})["plan"]["total"] == 1
    assert out["chips"]["all"] == 2 and api.sidebar()["todo"] == 2          # the group and the lone file, each once
    f = wait_job(api, rec, api.make_aiff({"kind": "cdj"}))
    assert f.ok and f.result["done"] == 1
    assert all((lib.paths.root / lib.olds[i]).is_file() for i in (0, 1))   # the two copies were left alone
    answer = wait_job(api, rec, api.keep_duplicates(dup["items"][0]["pair"]["group_id"],
                                                    [s["path"] for s in dup["items"][0]["pair"]["files"]]))
    assert answer.ok
    assert [i["track_id"] for i in cdj_group(api)["items"]] == [lib.tracks[0], lib.tracks[1]]   # decided: they are in
    assert head_counts(api) == {"n": 2, "k": 0}


def test_the_cdj_groups_rows_and_head_agree_on_what_can_run_now(hub):
    lib, box, api, rec = hub(["mp3", "mp3_free", "clean"])
    for i in (0, 1):
        set_kbps(lib, i, 400)
    (lib.paths.root / lib.olds[1]).unlink()                   # waits: its file is gone
    group = cdj_group(api)
    rows = {i["track_id"]: i["aiff"] for i in group["items"]}
    assert rows == {lib.tracks[0]: None, lib.tracks[1]: "file_missing"}
    assert group["all"] == {"n": 1, "k": 1, "ids": [lib.tracks[0]]}


def cdj_all_is_what_convert_all_converts(api) -> list[str]:
    """The group's `all.ids`, checked against the `cdj` plan (what `aiff convert --cdj` runs) and the head's `n`."""
    head = cdj_group(api)["all"]
    assert head["ids"] == [i["track"] for i in api.aiff_plan({"kind": "cdj"})["plan"]["items"]]
    assert len(head["ids"]) == head["n"]
    return head["ids"]


def test_convert_alls_songs_are_the_cdj_plans_also_when_a_file_goes_or_comes_back_unscanned(hub):
    lib, box, api, rec = hub(["mp3", "mp3_free", "chain"])
    for i in (0, 1, 2):
        set_kbps(lib, i, 400)
    wait_job(api, rec, api.hide([lib.tracks[2]], True))
    assert cdj_all_is_what_convert_all_converts(api) == lib.tracks[:2]        # a hidden song is not Convert all's
    gone = lib.paths.root / lib.olds[1]
    kept = gone.read_bytes()
    gone.unlink()                                                             # no scan has seen it go
    assert cdj_all_is_what_convert_all_converts(api) == [lib.tracks[0]]
    assert cdj_group(api)["all"]["k"] == 1
    gone.write_bytes(kept)                                                    # and it is back, unscanned
    assert cdj_all_is_what_convert_all_converts(api) == lib.tracks[:2]


def test_a_stopped_convert_all_is_the_cdj_groups_resume(hub):
    lib, box, api, rec = hub(["mp3", "mp3_free"], running=True)
    set_kbps(lib, 0, 400)
    set_kbps(lib, 1, 400)
    assert head_counts(api) == {"n": 2, "k": 0}
    f = wait_job(api, rec, api.make_aiff({"kind": "cdj"}))
    assert (f.ok, f.problem) == (False, "rekordbox_open")
    assert cdj_group(api)["stopped"] == {"batch_id": f.result["batch"], "left": 2}
    assert api.library()["aiff_stopped"] is None
    box.running = False
    assert wait_job(api, rec, api.batch_resume(f.result["batch"])).ok
    assert cdj_group(api) is None                             # converted: no longer a file CDJs refuse


def test_the_windows_plan_read_probes_files_without_stored_facts_at_every_call_and_stores_nothing(hub, monkeypatch):
    """Panel = dry run = run (design 7.1): the window's `aiff_plan` reads the facts of own files that lack them in memory,
    again at every call (the contract says so); with more than `MOST_UNREAD` it plans on the stored facts alone."""
    lib, box, api, rec = hub(["clean", "chain"])
    with db.connect(lib.paths.db_file) as conn:
        conn.execute("UPDATE files SET file_codec = NULL, file_rate = NULL, file_bits = NULL, file_kbps = NULL")
    probed = []
    real = api._svc.probe
    api._svc.probe = lambda path: probed.append(path) or real(path)
    scope = {"kind": "lossless", "view": "all", "key": None}
    assert [i["track"] for i in api.aiff_plan(scope)["plan"]["items"]] == [lib.tracks[0], lib.tracks[1]]
    assert len(probed) == 2
    api.aiff_plan(scope)
    assert len(probed) == 4                                   # nothing is kept: the next call reads again
    with db.connect(lib.paths.db_file) as conn:
        assert db.facts_missing(conn) == 2                    # and nothing was stored
    monkeypatch.setattr(aiff_plan, "MOST_UNREAD", 1)          # more than a read takes: the command line's refusal ...
    answer = api.aiff_plan(scope)
    assert answer["ok"] and answer["plan"]["items"] == []     # ... is not the window's: its plan leaves them out
    assert len(probed) == 4


def test_the_facts_of_files_from_before_they_were_stored_are_filled_first(hub):
    lib, box, api, rec = hub(["clean", "chain"])
    with db.connect(lib.paths.db_file) as conn:
        conn.execute("UPDATE files SET file_codec = NULL, file_rate = NULL, file_bits = NULL, file_kbps = NULL")
    assert api.aiff_plan({"kind": "lossless", "view": "all"})["plan"]["total"] == 2     # read in memory, never stored
    with db.connect(lib.paths.db_file) as conn:
        assert db.facts_missing(conn) == 2
    f = wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "all"}))
    assert f.ok and f.result["done"] == 2
    progress = [(e.phase, e.done, e.total) for e in rec.events if type(e).__name__ == "ImportProgress"]
    assert progress == [("facts", 0, 2), ("facts", 2, 2)]     # its own phase: the hub says "Reading what your files are"


# --- stopped, resumed, undone ---

def test_a_stopped_convert_batch_offers_resume_where_it_started_and_nowhere_else(hub):
    lib, box, api, rec = hub(["mp3", "mp3", "clean"], running=True)
    before = lib.dump()
    f = wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "all"}))   # only the one clean AIFF: it needs rekordbox
    assert (f.ok, f.problem) == (False, "rekordbox_open") and f.result["stop_reason"] == "rekordbox_open"
    assert lib.dump() == before
    batch = f.result["batch"]
    assert api.library()["aiff_stopped"] == {"batch_id": batch, "left": 1}
    assert [(a["id"], a["label"], a["command"]) for a in api.library()["actions"]] == [
        ("batch_resume", "Resume · 1 left", f"batch resume aiff:{batch}")]
    assert cdj_group(api) is None
    f = wait_job(api, rec, api.convert([lib.tracks[0], lib.tracks[1]], "todo"))
    assert f.problem == "rekordbox_open"
    todo_batch = f.result["batch"]
    assert api.library()["aiff_stopped"]["batch_id"] == batch  # a todo:* batch is not the Library header's
    box.running = False
    r = wait_job(api, rec, api.batch_resume(batch)).result
    assert (r["state"], r["done"]) == ("done", 1) and api.library()["aiff_stopped"] is None
    r = wait_job(api, rec, api.batch_resume(todo_batch)).result
    assert (r["state"], r["done"]) == ("done", 2)


def test_a_job_snapshot_carries_its_batch_kind_so_a_reload_tells_whose_batch_runs(hub):
    lib, box, api, rec = hub(["mp3", "mp3"], running=True)
    snap = lambda: api.job_status()["job"]
    f = wait_job(api, rec, api.convert([lib.tracks[0], lib.tracks[1]], "todo"))
    assert f.problem == "rekordbox_open" and snap()["batch_kind"] == "convert"
    box.running = False
    f = wait_job(api, rec, api.batch_resume(f.result["batch"]))
    assert f.ok and snap()["kind"] == "batch_resume" and snap()["batch_kind"] == "convert"   # not Same track's
    assert wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "all"})).problem == "refused"
    assert snap()["kind"] == "aiff_batch" and snap()["batch_kind"] == "convert"
    assert wait_job(api, rec, api.rescan_library()).ok         # a job that is no batch has none
    assert snap()["batch_kind"] is None


def test_a_stopped_convert_batch_resumes_through_the_hub_with_the_batch_result_and_its_own_kind(hub):
    lib, box, api, rec = hub(["mp3", "mp3", "clean"], running=True)
    f = wait_job(api, rec, api.convert([lib.tracks[0], lib.tracks[1], lib.tracks[2]], "todo"))
    assert (f.ok, f.problem) == (False, "rekordbox_open")
    stopped = batch_row(lib, f.result["batch"])
    assert (stopped.kind, stopped.state, stopped.stop_reason) == ("convert", "stopped", "rekordbox_open")
    box.running = False
    answer = api.batch_resume(f.result["batch"])
    assert api.job_status()["job"]["batch_kind"] == "convert"          # from the start, not only once it ended
    done = wait_job(api, rec, answer)
    assert done.ok
    started = [e for e in rec.events if type(e).__name__ == "JobStarted" and e.kind == "batch_resume"]
    assert [e.batch_kind for e in started] == ["convert"]               # the live event says it too (A10): it comes from the job's thread, so look once the job ended
    assert (done.result["batch"], done.result["state"], done.result["done"]) == (f.result["batch"], "done", 3)
    assert api.job_status()["job"]["kind"] == "batch_resume" and api.job_status()["job"]["batch_kind"] == "convert"
    assert batch_row(lib, f.result["batch"]).state == "done"
    assert api.batch_resume(f.result["batch"])["kind"] == "refused"    # nothing stopped is left


def test_a_stopped_cdj_batch_is_the_groups_resume_and_not_upgrade_readys(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])      # downloads with a parked upgrade: Upgrade ready
    box = Box(lib, True)
    api, rec = make_api(lib.paths, **box.services())
    assert group(api, "upgrade_ready") is not None
    with db.connect(lib.paths.db_file) as conn:
        batch = db.start_aiff_batch(conn, "convert", "cdj_all", "todo:cdj", [(lib.tracks[0], "convert")],
                                    datetime(2026, 11, 13, 9, 0))
        db.set_aiff_batch(conn, batch, state="stopped", stop_reason="rekordbox_open")
    ready = group(api, "upgrade_ready")
    assert ready["stopped"] is None                            # a stopped Convert batch is no Resume for Same track
    with db.connect(lib.paths.db_file) as conn:
        same = db.start_aiff_batch(conn, "upgrade", "user", None, [(lib.tracks[1], "same_track")],
                                   datetime(2026, 11, 13, 9, 5))
        db.set_aiff_batch(conn, same, state="stopped", stop_reason="rekordbox_open")
    ready = group(api, "upgrade_ready")
    assert ready["stopped"] == {"batch_id": same, "left": 1}


def test_undo_check_and_undo_all_work_for_a_convert_batch_and_say_what_came_back(hub):
    lib, box, api, rec = hub(["mp3", "clean", "mp3"])
    f = wait_job(api, rec, api.convert(lib.tracks))
    assert f.ok and f.result["done"] == 3
    batch = f.result["batch"]
    group = api.todo()["groups"][0]
    assert group["key"] == "rekordbox_check" and group["items"][0]["batch"]["size"] == 3
    one = wait_job(api, rec, api.undo_upgrade([lib.tracks[1]]))
    assert one.ok and one.result["undone"] == 1 and one.result["words"] == "Clean name undone. Your old name is back."
    assert lib.entry(1)["path"] == lib.olds[1]
    two = wait_job(api, rec, api.undo_upgrade([lib.tracks[0]]))
    assert two.result["words"] == "Conversion undone. Your old file is back." and lib.entry(0)["path"] == lib.olds[0]
    f = wait_job(api, rec, api.batch_undo(batch))
    assert f.ok and f.result["undone"] == 1 and f.result["words"] == "Conversion undone. Your old file is back."
    assert lib.entry(2)["path"] == lib.olds[2]


def test_undoing_a_whole_convert_batch_says_it_for_several(hub):
    lib, box, api, rec = hub(["mp3", "clean"])
    batch = wait_job(api, rec, api.convert(lib.tracks)).result["batch"]
    f = wait_job(api, rec, api.batch_undo(batch))
    assert f.ok and f.result["undone"] == 2 and f.result["words"] == "Undone. Your old files and names are back."


def test_rekordbox_checked_ends_the_undo_of_a_convert(hub):
    lib, box, api, rec = hub(["mp3", "clean"])
    wait_job(api, rec, api.convert(lib.tracks))
    f = wait_job(api, rec, api.rekordbox_checked(lib.tracks))
    assert f.ok and f.result["checked"] == lib.tracks
    assert wait_job(api, rec, api.undo_upgrade([lib.tracks[0]])).ok is False


def test_one_song_alone_that_meets_an_open_rekordbox_leaves_no_resume(hub):
    lib, box, api, rec = hub(["mp3"], running=True)
    f = wait_job(api, rec, api.convert([lib.tracks[0]]))
    assert (f.ok, f.problem) == (False, "rekordbox_open")
    assert (f.result["state"], f.result["done"]) == ("done", 0)          # closed: nothing planned is left
    assert api.library()["aiff_stopped"] is None
    assert api.batch_resume(f.result["batch"])["kind"] == "refused"


# --- the shapes are pinned by discjockey/hub/shapes/ (tests/test_hub_shapes.py and the suite's test mode) ---


def test_a_stopped_make_aiff_batch_is_the_librarys_stopped_batch(tmp_path, monkeypatch):
    lib = make_own_lib(tmp_path, monkeypatch, ["mp3", "clean"])
    box = Box(lib, running=True)
    api, rec = make_api(lib.paths, **box.services())
    assert not wait_job(api, rec, api.make_aiff({"kind": "lossless", "view": "all"})).ok
    assert api.library()["aiff_stopped"] is not None

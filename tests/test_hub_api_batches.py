"""The bridge side of issue 33 stage B (plan rekordbox B §4, §5.2 B7): upgrades as lists, the Same track batch as a job
with progress, Stop and Resume, `rekordbox_open` as a problem, Upgrade all, batch undo, the batch check item on
To-do, the upgrade block's new fields and the cached rekordbox state. A fixture rekordbox and a tmp music folder
(`batch_helpers.make_lib`); the services are replaced, so nothing real is touched."""
from __future__ import annotations

import shlex
import shutil

import pytest

from batch_helpers import DIFFERENT, PowerOff, make_lib, needs_ffmpeg
from convert_helpers import EXACT, FIXTURES, NOW, song
from discjockey import batches, db, rekordbox, report, upgrades, words
from discjockey.cli import parser
from discjockey.events import BatchProgress
from discjockey.hub import actions, jobs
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


def ended(done_text=None, unit_text=None, note_text=None, note_tone=None, lists=(), resume=None, again=None):
    """`AiffBatchResult.end`; `lists`: `(title, [(song key, tone, text)])`, compared as `listed` gives them."""
    return {"done_text": done_text, "unit_text": unit_text, "note_text": note_text, "note_tone": note_tone,
            "resume": resume, "again": again, "lists": list(lists)}


def listed(end):
    """An end with its buttons as their commands and each list cut to what these tests look at (the rest is
    `actions.batch_next`' and `views.batch_end_lists`' own)."""
    return {**end, "resume": end["resume"] and end["resume"]["command"],
            "again": end["again"] and end["again"]["command"], "lists": [(x["title_text"], [(r["track_id"], r["tone"], r["text"]) for r in x["rows"]])
                             for x in end["lists"]]}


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
                      "recovered", "end"}
    assert listed(r["end"]) == ended("upgraded, your cues stayed", "tracks")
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
    why = f.result["results"][0]["message"]
    assert listed(f.result["end"]) == ended(note_text=f.message, note_tone="warn",
                                            lists=[("1 not upgraded", [(lib.tracks[0], "warn", why)])])
    row, entry = f.result["end"]["lists"][0]["rows"][0], lib.entry(0)  # named from the records
    assert (row["name"], row["folder"]) == (f"{entry['artist']} – {entry['title']}", entry["folder"])


def test_rekordbox_open_stops_a_batch_and_resume_finishes_it(hub):
    lib, rb, api, rec = hub(["mp3", "mp3"], running=True)
    before = lib.dump()
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem) == (False, "rekordbox_open") and "Quit rekordbox" in f.message
    r = f.result
    assert (r["state"], r["stop_reason"], r["done"]) == ("stopped", "rekordbox_open", 0)
    assert [i["state"] for i in r["results"]] == ["planned", "planned"] and lib.dump() == before
    left = [(k, None, None) for k in lib.tracks]
    assert listed(r["end"]) == ended(note_text=f.message, note_tone="warn", lists=[("2 left", left)],
                                     resume=f"batch resume aiff:{r['batch']}")
    assert r["end"]["resume"]["label"] == "Resume · 2 left" and r["end"]["resume"]["id"] == "batch_resume"
    assert group(api, "upgrade_ready")["stopped"] == {"batch_id": r["batch"], "left": 2}
    rb.running = False                                  # the user quit rekordbox
    f = wait_job(api, rec, api.batch_resume(r["batch"]))
    assert f.ok and f.kind == "batch_resume" and (f.result["state"], f.result["done"]) == ("done", 2)
    assert listed(f.result["end"]) == ended("upgraded, your cues stayed", "tracks")
    assert group(api, "upgrade_ready") is None


def test_a_single_track_meeting_rekordbox_open_leaves_nothing_to_resume(hub):
    lib, rb, api, rec = hub(["mp3"], running=True)
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem) == (False, "rekordbox_open")
    assert f.result["state"] == "done" and f.result["results"][0]["reason"] == "rekordbox_open"
    end = f.result["end"]  # the batch is closed: nothing to resume, the request goes once more
    assert end["resume"] is None
    assert end["again"] == actions.again_button("upgrade", f"upgrade apply {lib.tracks[0]} --way same-track")
    assert end["again"]["label"] == "Try again"
    ready = group(api, "upgrade_ready")
    assert ready["stopped"] is None and ready["items"][0]["same_track"] is None   # still there to try again


def test_stop_ends_the_batch_after_the_item_in_work_and_resume_does_the_rest(hub):
    stop = []
    lib, rb, api, rec = hub(["mp3", "mp3"], compare=lambda a, b: stop.append(api.stop()) or EXACT)
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem, f.message) == (False, "stopped", "Stopped after 1 of 2.")
    assert [i["state"] for i in f.result["results"]] == ["done", "planned"] and f.result["stop_reason"] == "stop"
    assert listed(f.result["end"]) == ended(note_text="Stopped after 1 of 2.", note_tone="info",  # the note counts
                                            lists=[("1 left", [(lib.tracks[1], None, None)])],
                                            resume=f"batch resume aiff:{f.result['batch']}")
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
    assert listed(f.result["end"]) == ended(note_text=rbsession.BUSY, note_tone="warn",
                                            lists=[("2 left", [(k, None, None) for k in lib.tracks[:2]])],
                                            resume=f"batch resume aiff:{f.result['batch']}")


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
    assert f.result["not_undone_text"] is None
    f = wait_job(api, rec, api.undo_upgrade(lib.tracks[:1]))                  # nothing left to undo
    assert (f.ok, f.problem) == (False, "refused") and f.message == f.result["results"][0]["message"]
    name = words.song_name(load_state(lib.paths)["tracks"][lib.tracks[0]])
    assert f.result["not_undone_text"] == f"{name} not undone" and "words" not in f.result  # nothing went back
    f = wait_job(api, rec, api.undo_upgrade(lib.tracks))
    assert (f.ok, f.problem, f.message) == (False, "refused", "None of these could be undone.")
    assert f.result["not_undone_text"] == "2 not undone: each row says why" and "words" not in f.result


def test_an_undo_with_a_failed_song_names_it_and_says_what_went_back(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "aiff", "mp3_free"])
    wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    real = upgrades.undo

    def fails_for_one(paths, state, track_id, **kw):
        if track_id == lib.tracks[1]:
            raise OSError("the disk is full")
        return real(paths, state, track_id, **kw)

    monkeypatch.setattr(upgrades, "undo", fails_for_one)
    f = wait_job(api, rec, api.undo_upgrade(lib.tracks))
    assert f.ok and (f.result["undone"], f.result["failed"]) == (2, 1)
    name = words.song_name(load_state(lib.paths)["tracks"][lib.tracks[1]])
    assert f.result["not_undone_text"] == f"{name} not undone"
    assert f.result["words"] == "Undone. Your old files are back."


@pytest.mark.parametrize("ended", ["rekordbox_open", "stopped"])
def test_an_undo_that_ends_early_says_what_went_back(hub, monkeypatch, ended):
    lib, rb, api, rec = hub(["mp3", "aiff"])
    batch = wait_job(api, rec, api.upgrade(lib.tracks, "same_track")).result["batch"]
    real = upgrades.undo

    def then_it_ends(*args, **kw):
        out = real(*args, **kw)
        if ended == "stopped":
            api.stop()
        else:
            rb.running = True
        return out

    monkeypatch.setattr(upgrades, "undo", then_it_ends)
    f = wait_job(api, rec, api.batch_undo(batch))
    assert (f.ok, f.problem) == (False, ended) and [x["state"] for x in f.result["results"]] == ["undone", "waiting"]
    assert f.result["words"] == "Upgrade undone. Your old file is back."
    assert f.result["not_undone_text"] is None                     # the job's message says why the other waits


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


def test_every_event_of_a_new_track_and_a_discard_list_has_its_words(hub):
    lib, rb, api, rec = hub(["mp3", "mp3", "mp3", "mp3"])
    said = lambda: [(e.lead, e.count) for e in rec.events if isinstance(e, BatchProgress)]
    wait_job(api, rec, api.upgrade(lib.tracks[:2], "discard"))
    assert said() == [("Discarding", f"{n} of 2 discarded") for n in (0, 1, 2)]
    rec.events.clear()
    api.todo()
    wait_job(api, rec, api.upgrade(lib.tracks[2:], "new_track"))
    assert said() == [("Adding as new tracks", f"{n} of 2 added as new") for n in (0, 1, 2)]


def test_new_track_and_discard_run_a_list_one_after_the_other(hub):
    lib, rb, api, rec = hub(["mp3", "mp3", "mp3"])
    f = wait_job(api, rec, api.upgrade([*lib.tracks[:2], "nope"], "discard"))
    assert f.ok and f.kind == "upgrade_discard" and f.result["batch"] is None
    assert (f.result["total"], f.result["done"], f.result["skipped"]) == (3, 2, 1)
    assert [(i["state"], i["reason"]) for i in f.result["results"]] == [("done", None)] * 2 + [("skipped", "no_upgrade")]
    assert [p[1:] for p in progress(rec)][-1] == (3, 3, None) and progress(rec)[0][0] == 0
    skipped = [("nope", "warn", f.result["results"][2]["message"])]
    assert listed(f.result["end"]) == ended("discarded", "new versions", lists=[("1 not discarded", skipped)])
    assert not lib.entry(0)["upgrade"] and lib.entry(2)["upgrade"]
    api.todo()                                                                    # the page shows the track
    f = wait_job(api, rec, api.upgrade(lib.tracks[2:], "new_track"))               # one track: the old single-track call
    assert f.ok and f.kind == "upgrade_add_new" and f.result["done"] == 1 and f.result["results"][0]["path"]
    assert listed(f.result["end"]) == ended("added as new", "track")
    f = wait_job(api, rec, api.upgrade(lib.tracks[:1], "discard"))               # no upgrade waits any more
    assert (f.ok, f.problem) == (False, "changed")
    assert (f.result["total"], f.result["results"]) == (0, [])     # the job failed before anything ran
    assert listed(f.result["end"]) == ended(note_text=f.message, note_tone="warn")


def test_stop_between_the_tracks_of_a_list_keeps_the_rest_planned(hub):
    lib, rb, api, rec = hub(["mp3", "mp3"], compare=lambda a, b: (api.stop(), EXACT)[1])
    f = wait_job(api, rec, api.upgrade(lib.tracks, "new_track"))
    assert (f.ok, f.problem, f.message) == (False, "stopped", "Stopped after 1 of 2."), f.result
    assert [i["state"] for i in f.result["results"]] == ["done", "planned"], f.result["results"]
    assert f.result["batch"] is None
    assert listed(f.result["end"]) == ended(note_text="Stopped after 1 of 2.", note_tone="info",
                                            lists=[("1 left", [(lib.tracks[1], None, None)])])


@pytest.mark.parametrize("way", ["same_track", "new_track", "discard", "resume"])
def test_a_crashed_job_of_every_kind_still_says_how_it_ended(hub, monkeypatch, way):
    lib, rb, api, rec = hub(["mp3", "mp3"], running=way == "resume")

    def crash(*args, **kw):
        raise RuntimeError("secret detail")

    if way == "resume":  # rekordbox open leaves a batch of two stopped
        batch = wait_job(api, rec, api.upgrade(lib.tracks, "same_track")).result["batch"]
        rb.running = False
    monkeypatch.setattr(batches, "_item", lambda *a: crash())
    monkeypatch.setattr(upgrades, "add_new", crash)
    monkeypatch.setattr(upgrades, "discard", crash)
    start = api.batch_resume(batch) if way == "resume" else api.upgrade(lib.tracks[:1], way)
    f = wait_job(api, rec, start)
    assert (f.ok, f.problem, f.message) == (False, "crashed", jobs.UNEXPECTED)
    if way in ("new_track", "discard"):  # no batch: nothing was done, so the request can go once more
        command = (f"upgrade discard {lib.tracks[0]}" if way == "discard"
                   else f"upgrade apply {lib.tracks[0]} --way new-track")
        assert (f.result["batch"], f.result["total"], f.result["results"]) == (None, 0, [])
        assert listed(f.result["end"]) == ended(note_text=jobs.UNEXPECTED, note_tone="warn", again=command)
    else:  # the batch is stopped where the crash left it, and waits for Resume
        planned = lib.tracks if way == "resume" else lib.tracks[:1]
        assert (f.result["state"], f.result["stop_reason"], f.result["done"]) == ("stopped", "crash", 0)
        assert listed(f.result["end"]) == ended(
            note_text=jobs.UNEXPECTED, note_tone="warn", resume=f"batch resume aiff:{f.result['batch']}",
            lists=[(f"{len(planned)} left", [(k, None, None) for k in planned])])


def test_a_crash_in_the_third_song_of_five_is_resumed_after_the_step_in_work_is_recovered(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "mp3", "aiff", "mp3", "mp3"])

    def die(*a, **k):
        raise PowerOff

    monkeypatch.setattr(upgrades, "_write_text", die)  # in the aiff's swap: after the file write, before the step ends
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.ok, f.problem) == (False, "crashed")
    r = f.result
    assert (r["state"], r["stop_reason"], r["done"], r["total"]) == ("stopped", "crash", 2, 5)
    assert [i["state"] for i in r["results"]] == ["done", "done", "planned", "planned", "planned"]
    assert listed(r["end"])["resume"] == f"batch resume aiff:{r['batch']}" and r["end"]["again"] is None
    assert r["end"]["resume"]["label"] == "Resume · 3 left"
    assert group(api, "upgrade_ready")["stopped"] == {"batch_id": r["batch"], "left": 3}
    monkeypatch.undo()
    f = wait_job(api, rec, api.batch_resume(r["batch"]))
    assert f.ok and (f.result["state"], f.result["done"]) == ("done", 5)
    assert f.result["recovered"] and f.result["end"]["resume"] is None


def test_a_crash_that_cannot_be_marked_or_read_is_still_the_answer(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "mp3"])

    def crash(*a, **k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(batches, "_item", crash)
    monkeypatch.setattr(batches.db, "set_aiff_batch", crash)  # the mark cannot be written
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.problem, f.message) == ("crashed", jobs.UNEXPECTED)
    assert f.result["state"] == "running"  # `recover` marks it at the next start; its Resume works then
    assert f.result["end"]["resume"]["label"] == "Resume · 2 left" and f.result["end"]["again"] is None
    monkeypatch.setattr(batches, "result_of", crash)  # ... and the batch cannot be read either
    f = wait_job(api, rec, api.upgrade(lib.tracks, "same_track"))
    assert (f.problem, f.message) == ("crashed", jobs.UNEXPECTED)
    assert (f.result["batch"], f.result["results"]) == (None, [])


def test_a_list_that_ends_late_in_a_crash_is_not_tried_again(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "mp3"])

    def full(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(report, "write_not_lossless", full)  # after both songs were added
    f = wait_job(api, rec, api.upgrade(lib.tracks, "new_track"))
    assert (f.ok, f.problem, f.result["done"]) == (False, "crashed", 2)
    assert f.result["end"]["again"] is None and f.result["end"]["resume"] is None


def test_every_button_of_an_end_names_the_songs_of_its_request_in_words_the_command_line_reads(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "mp3"], running=True)
    a, b = lib.tracks

    def offered(start):
        end = wait_job(api, rec, start).result["end"]
        return [button["command"] for button in (end["resume"], end["again"]) if button]

    def parsed(command):
        return parser.parse(shlex.split(command))

    one = offered(api.upgrade([a], "same_track"))
    two = offered(api.upgrade([a, b], "same_track"))
    assert one == [f"upgrade apply {a} --way same-track"] and two == ["batch resume aiff:2"]
    assert parsed(one[0]).args["track_ids"] == [a] and parsed(two[0]).args["batch_id"] == "aiff:2"

    def crash(*args, **kw):
        raise RuntimeError("boom")

    rb.running = False
    rev = api.track(a)["track"]["rev"]
    monkeypatch.setattr(api, "_begin", crash)  # every job fails before it did anything
    where = lib.entry(0)["folder"]
    asked = {f"upgrade apply {a} --way new-track --if-rev {rev}": lambda: api.upgrade([a], "new_track", expect=rev),
             f"upgrade discard {a}": lambda: api.upgrade([a], "discard"),
             "upgrade apply --all": api.upgrade_all,
             f"aiff convert {a} {b}": lambda: api.convert([a, b]),
             f"aiff rename {a}": lambda: api.rename([a]),
             "aiff convert --all --todo cdj": lambda: api.make_aiff({"kind": "cdj"}),
             "aiff convert --all": lambda: api.make_aiff({"kind": "lossless", "view": "all", "key": None}),
             shlex.join(["aiff", "convert", "--all", "--in", f"folder:{where}"]):
                 lambda: api.make_aiff({"kind": "lossless", "view": "folder", "key": where}),
             "batch resume aiff:2": lambda: api.batch_resume(2)}
    for command, start in asked.items():
        assert offered(start()) == [command]
        parsed(command)  # raises for a line the command line does not take
    assert parsed(f"aiff convert {a} {b}").args["track_ids"] == [a, b]


def test_an_end_reads_the_records_once_and_only_when_a_song_did_not_go(hub, monkeypatch):
    lib, rb, api, rec = hub(["mp3", "mp3"])
    reads = []
    state = api._state
    monkeypatch.setattr(api, "_state", lambda: reads.append(1) or state())

    def end(*states):
        keys = [*lib.tracks, "gone"]
        return api._end({"batch": None, "done": 0, "results": [{"track": keys[n], "action": "same_track", "state": s, "message": "why"}
                                                for n, s in enumerate(states)]}, None)

    assert end("done", "undone")["lists"] == [] and reads == []
    rows = [r for x in end("failed", "skipped", "planned")["lists"] for r in x["rows"]]
    assert reads == [1]
    assert [(r["track_id"], r["name"] == r["track_id"]) for r in rows] == [
        (lib.tracks[0], False), (lib.tracks[1], False), ("gone", True)]
    assert rows[2]["folder"] == "" and rows[2]["cover_url"] is None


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
    (lib.paths.root / lib.entry(3)["path"]).unlink()  # a missing file goes neither way, only Discard reaches it
    asked = [*lib.tracks, "nope"]
    seen = preview_of(api, asked, mode)
    assert seen["ids"] == [r["key"] for r in seen["items"] if r["state"] == "planned"] and seen["ids"]
    assert len(seen["ids"]) == seen["planned"]
    assert seen["ids"] == {"same_track": lib.tracks[:2], "new_track": lib.tracks[:3], "discard": lib.tracks}[mode]
    f = wait_job(api, rec, api.upgrade(seen["ids"], mode))
    assert f.ok and [r["state"] for r in f.result["results"]] == ["done"] * len(seen["ids"]), f.result


def test_a_preview_words_each_song_and_answers_the_same_card_for_both_ways(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "stale"])
    (lib.paths.root / lib.olds[2]).unlink()
    asked = [*lib.tracks, "nope"]
    same, new = preview_of(api, asked, "same_track"), preview_of(api, asked, "new_track")
    assert [r["what_text"] for r in same["items"]] == [
        "Same track", "Same track", "its file is missing", "no better version waiting"]
    assert [r["what_text"] for r in new["items"]] == [
        "New track", "New track", "its file is missing", "no better version waiting"]
    for key in ("ways", "before_text", "discard"):
        assert same[key] == new[key], key
    assert same["before_text"] == "2 upgrades keep their cues. 2 wait for something else."
    options = same["ways"]["options"]
    assert [(o["way"], o["label"], o["button"]["label"], o["button"]["command"]) for o in options] == [
        ("same_track", "Same track · 2", "Replace 2 with lossless",
         f"upgrade apply {' '.join(lib.tracks[:2])} --way same-track"),
        ("new_track", "New track · 2", "Replace 2 with lossless",
         f"upgrade apply {' '.join(lib.tracks[:2])} --way new-track")]
    assert [r["key"] for r in same["items"] if r["state"] == "planned"] == lib.tracks[:2]
    assert same["discard"]["label"] == "Discard 3 new versions"  # a missing file's parked version can be discarded
    assert same["discard"]["command"] == f"upgrade discard {' '.join(lib.tracks)}"
    gone = preview_of(api, asked, "discard")
    assert "ways" not in gone and "before_text" not in gone and "discard" not in gone
    assert all("what_text" not in r for r in gone["items"]) and gone["ids"] == lib.tracks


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


# --- Done and Undo of one check, a batch or several (V6.5/V6.6) ---

def test_the_buttons_of_a_batch_and_of_its_preview_act_on_the_same_songs(hub):
    lib, rb, api, rec = hub(["mp3", "aiff", "mp3"])
    assert wait_job(api, rec, api.upgrade(lib.tracks, "same_track")).ok
    (item,) = group(api, "rekordbox_check")["items"]
    batch = item["batch"]["buttons"]
    preview = api.undo_upgrade_preview(batch["undo_ids"])
    assert [r["state"] for r in preview["items"]] == ["planned"] * 3
    assert batch["undo_ids"] == [r["key"] for r in preview["items"]] == preview["buttons"]["undo_ids"]
    assert batch["undo"]["command"] == preview["buttons"]["undo"]["command"]
    assert (batch["undo"]["label"], batch["undo"]["tip_text"]) == ("Undo all 3", preview["buttons"]["undo"]["tip_text"])
    assert batch["done"]["label"] == preview["buttons"]["done"]["label"]
    assert batch["done"]["command"] == f"check done --batch {item['batch']['aiff_id']}"
    assert preview["buttons"]["done"]["command"] == f"check done {' '.join(batch['undo_ids'])}"
    # a song asked without an open check counts in the line, not in Done's command
    with_stray = api.undo_upgrade_preview([lib.tracks[0], "nope"])["buttons"]
    assert with_stray["done"]["command"] == f"check done {lib.tracks[0]}"
    assert (with_stray["undo"]["label"], with_stray["cant_text"]) == ("Undo 1", "1 can't be undone")
    assert api.undo_upgrade_preview(["nope"])["buttons"] == {
        "done": None, "undo": None, "undo_ids": [], "cant_text": "1 can't be undone"}
    # one song's decision has the buttons; its own list of actions (which the pages walk by id) doesn't
    one = api.track(lib.tracks[0])["track"]
    assert one["decision"]["buttons"]["undo"]["id"] == "undo_upgrade"
    assert not {"rekordbox_checked", "undo_upgrade"} & {a["id"] for a in one["actions"]}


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
    assert none["why_text"] == "There is no upgrade to undo for this track."
    state = load_state(lib.paths)
    state["tracks"][asked[0]]["upgrade"] = dict(state["tracks"][lib.tracks[2]]["upgrade"])  # a newer version waits
    save_state(lib.paths, state)
    differ = api.undo_upgrade_preview([asked[0], "nope"])
    assert (differ["planned"], differ["confirm"], differ["why_text"]) == (0, None, "None of these can be undone.")

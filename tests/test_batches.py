"""AIFF batches (discjockey/batches.py; plan stage B §1.10, §5.2 B5): one session and one backup for N tracks, a skip
or a failure that goes on, Stop, Resume, rekordbox opening mid-batch, batch undo, "checked", and a crash. Every library
and rekordbox library is built in tmp_path."""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from batch_helpers import D, DIFFERENT, Lib, PowerOff, make_lib, needs_ffmpeg
from convert_helpers import EXACT, FIXTURES, NOW, never, song
from discjockey import batches, convert, db, library, ops, quality, trash, upgrades
from discjockey.align import Alignment
from discjockey.audio import write_tags
from discjockey.events import BatchProgress, CancelToken
from discjockey.library import Paths, load_state
from discjockey.rekordbox import backup as rbbackup
from discjockey.rekordbox import master
from discjockey.rekordbox import write as rbwrite
from discjockey.rekordbox import session as rbsession
from discjockey.rekordbox.locate import Place
from rekordbox_helpers import (
    KEYS, _open, clicks, dump, make_anlz, make_master, ppth_tag, pqtz_tag, pwv3_from, pwv3_tag, save_library,
    write_wav,
)

pytestmark = needs_ffmpeg


def start(lib: Lib, indexes=None, started_by="user") -> int:
    return batches.start(lib.paths, [(lib.tracks[i], "same_track") for i in (indexes or range(len(lib.tracks)))],
                         started_by=started_by, now=lambda: NOW)


def go(lib: Lib, batch_id: int, *, resume=False, running=never, events=None, compare=lambda a, b: EXACT, token=None):
    fn = batches.resume if resume else batches.run
    return fn(lib.paths, batch_id, emit=(events.append if events is not None else (lambda e: None)), token=token,
              compare=compare, now=lambda: NOW, running=running, place=lib.place)


def states(lib: Lib, batch_id: int) -> list[str]:
    return [i.state for i in lib.batch(batch_id).items]


def backups_of(lib: Lib):
    return rbbackup.backups(lib.paths)


# --- a whole batch ---

def test_a_mixed_batch_uses_one_session_and_one_backup(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "mp3"])
    opened = []
    real = rbsession.Session.open.__func__
    monkeypatch.setattr(rbsession.Session, "open", classmethod(
        lambda cls, *a, **k: (opened.append(1), real(cls, *a, **k))[1]))
    events = []
    batch_id = start(lib)
    result = go(lib, batch_id, events=events)
    assert len(opened) == 1                                     # one session: one rekordbox.lock, one read open
    assert (result.state, result.stop_reason, result.total, result.done, result.skipped, result.failed) == \
        ("done", None, 3, 3, 0, 0)
    assert [(i.track, i.state) for i in result.results] == [(t, "done") for t in lib.tracks]
    [only] = backups_of(lib)                                    # one backup for all three, named by the batch
    assert result.backup == only.id == lib.batch(batch_id).backup and batch_id in only.batches
    assert lib.batch(batch_id).ended == NOW.isoformat(timespec="seconds")
    # the two MP3s became AIFFs that rekordbox's tracks play; the AIFF kept its file and got rekordbox's text
    for i in (0, 2):
        new = f"Library/A/Artist - Song {i}.aiff"
        assert lib.entry(i)["path"] == new and lib.row(i)["FolderPath"] == str(lib.paths.root / new)
        assert result.results[i].path == new and result.results[i].rekordbox == {"entries": [str(i + 1)], "kept": []}
        assert (lib.paths.root / "Superseded" / f"A/Old {i}.mp3").is_file()
    assert lib.entry(1)["path"] == lib.olds[1] and lib.row(1)["FileSize"] == (lib.paths.root / lib.olds[1]).stat().st_size
    assert result.results[1].rekordbox == {"entries": ["2"], "kept": []}
    assert lib.entry(1)["rekordbox_check"]["reload_tag"] is False
    assert [lib.entry(i)["rekordbox_check"]["batch"] for i in range(3)] == [batch_id] * 3   # the swap's too
    assert [(e.done, e.total, e.track_id) for e in events] == [
        (0, 3, lib.tracks[0]), (1, 3, lib.tracks[1]), (2, 3, lib.tracks[2]), (3, 3, None)]
    assert all(isinstance(e, BatchProgress) and e.batch_id == batch_id for e in events)
    assert events[0].name == "Artist – Song 0" and events[-1].name is None
    assert [(e.lead, e.count) for e in events] == [("Upgrading", f"{n} of 3 upgraded") for n in (0, 1, 2, 3)]
    log = lib.paths.operations_log.read_text()
    assert log.count('"operation": "upgrade_same_track"') == 3 and log.count('"result": "done"') == 3
    assert lib.paths.not_lossless_md.exists()


def test_a_batch_of_one(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    result = go(lib, start(lib))
    assert (result.state, result.total, result.done) == ("done", 1, 1)
    assert lib.entry(0)["rekordbox_check"]["reason"] == "repointed"


def test_a_skipped_item_goes_on_and_a_stale_alignment_is_asked_again(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3_plain", "mp3", "stale"])
    before = lib.music()
    rows_before = lib.row(0)
    batch_id = start(lib)
    result = go(lib, batch_id)
    assert (result.state, result.done, result.skipped, result.failed) == ("done", 1, 2, 0)
    assert [(i.state, i.reason) for i in result.results] == [("skipped", "not_analysed"), ("done", None),
                                                             ("skipped", "needs_choice")]
    assert "analysed" in result.results[0].message and result.results[0].path is None
    # the skipped ones were not touched: files, records and rekordbox's rows as they were
    assert lib.row(0) == rows_before and (lib.paths.root / lib.olds[0]).read_bytes() == before[lib.olds[0]]
    assert lib.entry(0)["upgrade"] and lib.entry(2)["upgrade"] and not lib.entry(1)["upgrade"]
    assert [i.reason for i in lib.batch(batch_id).items] == ["not_analysed", None, "needs_choice"]


def test_a_refusal_with_detail_is_stored(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    monkeypatch.setattr(convert, "free_space", lambda path: 10)
    with pytest.raises(batches.Refused) as err:
        go(lib, start(lib))
    [item] = err.value.result.results
    assert (item.state, item.reason) == ("skipped", "space") and "needed" in item.message
    with db.connect(lib.paths.db_file) as conn:
        [stored] = db.aiff_batch(conn, err.value.result.batch).items
    assert stored.result["detail"]["free"] and lib.entry(0)["upgrade"]


def test_nothing_eligible_is_refused(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["stale"])
    with pytest.raises(batches.Refused) as one:
        go(lib, start(lib))
    assert "Not swapped" not in str(one.value) and "different edit" in str(one.value)  # the one item's own words
    assert (one.value.result.state, one.value.result.skipped) == ("done", 1)
    (tmp_path / "two").mkdir()
    lib = make_lib(tmp_path / "two", monkeypatch, ["stale", "stale"])
    with pytest.raises(batches.Refused) as two:
        go(lib, start(lib))
    assert str(two.value) == batches.NOTHING_ELIGIBLE and [i.reason for i in two.value.result.results] == \
        ["needs_choice", "needs_choice"]


def test_a_failure_goes_on_with_its_plain_words(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    real = convert.build_staged
    calls = []

    def flaky(parked, staged, n):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("Input/output error")
        return real(parked, staged, n)

    monkeypatch.setattr(convert, "build_staged", flaky)
    batch_id = start(lib)
    result = go(lib, batch_id)
    assert (result.state, result.done, result.failed) == ("done", 1, 1)
    first = result.results[0]
    assert first.state == "failed" and first.reason is None and "Input/output error" in first.message
    assert lib.entry(0)["upgrade"] and not (lib.paths.tmp / lib.tracks[0]).exists()
    assert lib.batch(batch_id).items[0].reason == first.message       # the failure's words are the stored reason
    assert lib.paths.operations_log.read_text().count('"result": "failed"') == 1


def test_a_swap_that_does_not_line_up_when_measured_again_is_skipped(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3"])
    batch_id = start(lib)
    calls = iter([DIFFERENT])
    result = go(lib, batch_id, compare=lambda a, b: next(calls, EXACT))
    assert [(i.state, i.reason) for i in result.results] == [("skipped", "needs_choice"), ("done", None)]
    assert "Not swapped" in result.results[0].message


# --- Stop, Resume, rekordbox opening ---

def test_stop_between_items_then_resume(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "mp3"])
    token = CancelToken()
    batch_id = start(lib)
    seen = []

    def emit(event):
        seen.append(event)
        if event.track_id == lib.tracks[0]:
            token.cancel()                      # Stop while the first item is in work: it finishes, the next doesn't

    with pytest.raises(batches.Stopped) as stopped:
        batches.run(lib.paths, batch_id, emit=emit, token=token, compare=lambda a, b: EXACT, now=lambda: NOW,
                    running=never, place=lib.place)
    result = stopped.value.result
    assert (result.state, result.stop_reason, result.done) == ("stopped", "stop", 1)
    assert states(lib, batch_id) == ["done", "planned", "planned"]
    assert lib.entry(1)["upgrade"] and lib.entry(2)["upgrade"] and lib.entry(0)["path"].endswith("Song 0.aiff")
    first_entry = lib.entry(0)
    seen.clear()
    done = go(lib, batch_id, resume=True, events=seen)
    assert (done.state, done.stop_reason, done.done) == ("done", None, 3)
    assert lib.entry(0) == first_entry          # Resume runs only the planned ones
    assert [(e.done, e.total, e.track_id) for e in seen] == [(1, 3, lib.tracks[1]), (2, 3, lib.tracks[2]),
                                                             (3, 3, None)]
    with pytest.raises(ValueError):             # a finished batch is not resumed
        go(lib, batch_id, resume=True)


def test_a_song_is_planned_in_one_batch_only(tmp_path, monkeypatch):
    """A new batch takes over the unrun items of earlier stopped batches for its songs: no dead Resume is left, and
    the done items of those batches stay."""
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3", "mp3", "mp3"])
    first = start(lib, [0, 1, 2])
    with pytest.raises(batches.RekordboxOpen):
        go(lib, first, running=lambda: True)
    assert states(lib, first) == ["planned"] * 3 and lib.batch(first).state == "stopped"
    start(lib, [1, 3])                               # song 1 is planned again; song 3 is new
    assert states(lib, first) == ["planned", "skipped", "planned"] and lib.batch(first).state == "stopped"
    assert [i.reason for i in lib.batch(first).items] == [None, "later_batch", None]
    start(lib, [0, 2])                               # the rest of the first batch: nothing is left, so it ends
    assert states(lib, first) == ["skipped"] * 3
    assert (lib.batch(first).state, lib.batch(first).backup) == ("done", None)
    with pytest.raises(ValueError):
        go(lib, first, resume=True)                  # nothing to resume any more
    # a batch that did something keeps its done items when its remaining songs move on
    token = CancelToken()
    stopped = start(lib, [0, 1])
    emitted = []

    def stop_after_first(event):
        emitted.append(event)
        if event.track_id == lib.tracks[0]:
            token.cancel()
    with pytest.raises(batches.Stopped):
        batches.run(lib.paths, stopped, emit=stop_after_first, token=token, compare=lambda a, b: EXACT,
                    now=lambda: NOW, running=never, place=lib.place)
    assert states(lib, stopped) == ["done", "planned"]
    start(lib, [1])
    assert states(lib, stopped) == ["done", "skipped"] and lib.batch(stopped).state == "done"


def test_resume_asks_eligibility_again(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    token = CancelToken()
    token.cancel()                               # Stop pressed before the first item
    batch_id = start(lib)
    with pytest.raises(batches.Stopped):
        go(lib, batch_id, token=token)
    assert states(lib, batch_id) == ["planned", "planned"]
    state = load_state(lib.paths)
    state["tracks"][lib.tracks[1]] = {**state["tracks"][lib.tracks[1]], "upgrade": None}   # discarded meanwhile
    library.save_state(lib.paths, state)
    result = go(lib, batch_id, resume=True)
    assert [(i.state, i.reason) for i in result.results] == [("done", None), ("skipped", "no_upgrade")]


def test_resume_skips_a_song_that_was_moved_to_the_trash_since(tmp_path, monkeypatch):
    """Issue 51 plan §5: a stopped batch that names a forgotten song (Move to Trash forgets it) leaves that song out."""
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    token = CancelToken()
    token.cancel()                               # Stop pressed before the first item
    batch_id = start(lib)
    with pytest.raises(batches.Stopped):
        go(lib, batch_id, token=token)
    [went] = trash.run(lib.paths, [lib.tracks[1]], now=lambda: NOW, state=library.open_state(lib.paths),
                       cancel=CancelToken(), away={})
    assert went.state == "done" and lib.tracks[1] not in load_state(lib.paths)["tracks"]
    result = go(lib, batch_id, resume=True)
    assert [i.state for i in result.results] == ["done", "skipped"]
    assert result.results[1].reason == "no_upgrade"            # no record, so no parked version: nothing is done for it
    assert not (lib.paths.root / lib.olds[1]).exists()         # its file is in the Trash, not put back by the batch


def test_rekordbox_opening_while_an_item_is_in_work_rolls_it_back(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3", "mp3"])
    on = {"v": False}
    calls = []

    def compare(a, b):
        calls.append(1)
        if len(calls) == 2:
            on["v"] = True                       # rekordbox starts while the second track is being measured
        return EXACT

    batch_id = start(lib)
    row_before = lib.row(1)
    music_before = {k: v for k, v in lib.music().items() if k.startswith(("Library/A/Old 1", "Upgrades ready/A/Artist - Song 1"))}
    with pytest.raises(batches.RekordboxOpen) as opened:
        go(lib, batch_id, running=lambda: on["v"], compare=compare)
    result = opened.value.result
    assert (result.state, result.stop_reason, result.done) == ("stopped", "rekordbox_open", 1)
    assert "stopped after 1 of 3" in str(opened.value) and "Resume" in str(opened.value)
    assert states(lib, batch_id) == ["done", "planned", "planned"]
    assert lib.row(1) == row_before and lib.entry(1)["upgrade"]
    assert {k: v for k, v in lib.music().items() if k in music_before} == music_before
    assert load_state(lib.paths)["pending"] == []
    on["v"] = False                              # rekordbox quit: Resume does the rest
    done = go(lib, batch_id, resume=True, running=lambda: on["v"])
    assert (done.state, done.done) == ("done", 3)
    assert lib.batch(batch_id).backup == done.backup


def test_rekordbox_opening_between_items_stops_before_the_next_even_an_aiff_swap(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "aiff"])
    on = {"v": False}

    def compare(a, b):
        on["v"] = True                           # during the first swap
        return EXACT

    batch_id = start(lib)
    with pytest.raises(batches.RekordboxOpen) as opened:
        go(lib, batch_id, running=lambda: on["v"], compare=compare)
    assert states(lib, batch_id) == ["done", "planned"] and opened.value.result.stop_reason == "rekordbox_open"
    check = lib.entry(0)["rekordbox_check"]
    assert check["reload_tag"] is True and check.get("rekordbox") is None    # opened: no rekordbox write, Reload Tag
    assert lib.entry(1)["upgrade"] and lib.entry(1)["path"] == lib.olds[1]   # the second swap did not start


def test_rekordbox_open_at_the_start_changes_nothing(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3"])
    batch_id = start(lib)
    db_before, music_before = lib.dump(), lib.music()
    with pytest.raises(batches.RekordboxOpen) as opened:
        go(lib, batch_id, running=lambda: True)
    assert str(opened.value) == convert.REKORDBOX_OPEN
    assert (opened.value.result.state, opened.value.result.stop_reason) == ("stopped", "rekordbox_open")
    assert states(lib, batch_id) == ["planned", "planned"]
    assert lib.dump() == db_before and lib.music() == music_before and backups_of(lib) == []


def test_require_closed_refuses_a_batch_of_only_aiff_swaps_while_rekordbox_runs(tmp_path, monkeypatch):
    """Auto-upgrade's start (plan stage C §0.4): every item counts as a rekordbox write, an AIFF swap included."""
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "aiff"])
    batch_id = start(lib, started_by="auto_upgrade")
    db_before, music_before = lib.dump(), lib.music()
    with pytest.raises(batches.RekordboxOpen) as opened:
        batches.run(lib.paths, batch_id, compare=lambda a, b: EXACT, now=lambda: NOW, running=lambda: True,
                    place=lib.place, require_closed=True)
    assert (opened.value.result.state, opened.value.result.stop_reason) == ("stopped", "rekordbox_open")
    assert states(lib, batch_id) == ["planned", "planned"] and lib.batch(batch_id).backup is None
    assert lib.dump() == db_before and lib.music() == music_before and backups_of(lib) == []
    assert all(lib.entry(i)["upgrade"] for i in range(2)) and load_state(lib.paths)["pending"] == []
    # without it the same swaps go ahead (a user's batch: rekordbox is not written)
    again = go(lib, batch_id, resume=True, running=lambda: True)
    assert (again.state, again.done) == ("done", 2)


def test_require_closed_with_rekordbox_closed_runs_like_any_batch(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3"])
    batch_id = start(lib, started_by="auto_upgrade")
    result = batches.run(lib.paths, batch_id, compare=lambda a, b: EXACT, now=lambda: NOW, running=never,
                         place=lib.place, require_closed=True)
    assert (result.state, result.done) == ("done", 2) and result.backup == lib.batch(batch_id).backup
    assert len(backups_of(lib)) == 1


def test_a_batch_that_needs_no_rekordbox_write_goes_ahead_while_rekordbox_runs(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3_free"])
    db_before = lib.dump()
    result = go(lib, start(lib), running=lambda: True)
    assert (result.state, result.done) == ("done", 2)
    assert lib.dump() == db_before and backups_of(lib) == []           # rekordbox untouched, no backup needed
    assert lib.entry(0)["rekordbox_check"]["reload_tag"] is True       # the swap keeps its Reload Tag step
    assert "isn't in your rekordbox collection" in result.results[1].message and result.results[1].rekordbox is None


def test_another_window_holding_the_lock_is_busy(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    batch_id = start(lib)
    lib.paths.support.mkdir(parents=True, exist_ok=True)
    fd = os.open(lib.paths.support / "rekordbox.lock", os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        with pytest.raises(batches.Busy) as busy:
            go(lib, batch_id)
    finally:
        os.close(fd)
    assert str(busy.value) == batches.BUSY
    assert states(lib, batch_id) == ["planned"]
    assert (lib.batch(batch_id).state, lib.batch(batch_id).stop_reason) == ("stopped", "busy")   # not the user's Stop
    assert go(lib, batch_id, resume=True).done == 1


# --- crash ---

def test_a_crash_stops_the_batch_at_once_and_it_resumes_after_the_next_start(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    batch_id = start(lib)
    real = convert.same_track
    calls = []

    def dies(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise PowerOff()
        return real(*a, **k)

    monkeypatch.setattr(convert, "same_track", dies)
    with pytest.raises(PowerOff):
        go(lib, batch_id)
    row = lib.batch(batch_id)  # not left `running`: nothing starts a second batch beside it
    assert (row.state, row.stop_reason) == ("stopped", "crash") and states(lib, batch_id) == ["done", "planned"]
    monkeypatch.setattr(convert, "same_track", real)
    state = load_state(lib.paths)
    library.recover_pending(lib.paths, state)                           # the next start
    row = lib.batch(batch_id)
    assert (row.state, row.stop_reason) == ("stopped", "crash") and row.backup
    done = go(lib, batch_id, resume=True)
    assert (done.state, done.done) == ("done", 2)


def test_a_swap_a_crash_cut_off_is_finished_with_its_item(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3"])
    batch_id = start(lib)

    def die(*a, **k):
        raise PowerOff

    monkeypatch.setattr(upgrades, "_write_text", die)                   # after the file write, before the step ends
    with pytest.raises(PowerOff):
        go(lib, batch_id)
    monkeypatch.undo()
    assert states(lib, batch_id) == ["planned", "planned"]
    messages = library.recover_pending(lib.paths, load_state(lib.paths))
    assert messages == [("Finished an interrupted swap for Artist - Song 0", True)]
    row = lib.batch(batch_id)
    assert [i.state for i in row.items] == ["done", "planned"] and (row.state, row.stop_reason) == ("stopped", "crash")
    assert row.items[0].result["path"] == lib.olds[0] and lib.entry(0)["rekordbox_check"]["reload_tag"] is True
    assert go(lib, batch_id, resume=True).done == 2


def test_a_crash_that_cannot_be_marked_raises_itself_and_recover_stops_the_batch(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    batch_id = start(lib)

    def die(*a, **k):
        raise PowerOff

    def full(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(convert, "same_track", die)
    monkeypatch.setattr(batches.db, "set_aiff_batch", full)              # the mark cannot be written
    with pytest.raises(PowerOff):
        go(lib, batch_id)
    monkeypatch.undo()
    assert lib.batch(batch_id).state == "running"                        # as a process that died leaves it
    assert batches.recover(lib.paths, now=lambda: NOW) == [batch_id]
    assert (lib.batch(batch_id).state, lib.batch(batch_id).stop_reason) == ("stopped", "crash")


def test_recover_closes_what_has_nothing_left(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    batch_id = start(lib)
    go(lib, batch_id)
    with db.connect(lib.paths.db_file) as conn:
        db.set_aiff_batch(conn, batch_id, state="running")              # a crash right after the last item
    assert batches.recover(lib.paths, now=lambda: NOW) == []
    assert lib.batch(batch_id).state == "done"
    other = start(lib)                                                   # a running batch with a planned item
    assert batches.recover(lib.paths, now=lambda: NOW) == [other]
    assert (lib.batch(other).state, lib.batch(other).stop_reason) == ("stopped", "crash")


def stopped_auto_batch(lib: Lib, count: int = 3) -> int:
    """An Auto-upgrade batch of `count` tracks that Stop ended after the first one."""
    token = CancelToken()
    batch_id = start(lib, list(range(count)), started_by="auto_upgrade")
    with pytest.raises(batches.Stopped):
        batches.run(lib.paths, batch_id, emit=lambda e: token.cancel() if e.track_id == lib.tracks[0] else None, token=token,
                    compare=lambda a, b: EXACT, now=lambda: NOW, running=never, place=lib.place)
    assert states(lib, batch_id) == ["done"] + ["planned"] * (count - 1)
    return batch_id


def test_end_auto_skips_the_planned_items_ends_the_batch_and_keeps_its_backup(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3", "aiff"])
    batch_id = stopped_auto_batch(lib)
    backup = lib.batch(batch_id).backup
    assert backup and lib.batch(batch_id).state == "stopped"
    done_before = lib.batch(batch_id).items[0]
    result = batches.end_auto(lib.paths, batch_id, "not_reached", now=lambda: NOW)
    row = lib.batch(batch_id)
    assert (row.state, row.stop_reason, row.backup) == ("done", None, backup)                # no Resume, backup kept
    assert row.ended == NOW.isoformat(timespec="seconds")
    assert row.items[0] == done_before                                                       # the done item untouched
    assert [(i.state, i.reason) for i in row.items[1:]] == [("skipped", "not_reached")] * 2
    assert [i.result["message"] for i in row.items[1:]] == [
        "The sync stopped before it got to this one; it is tried again at your next sync. Nothing was changed."] * 2
    assert (result.state, result.backup, result.done, result.skipped) == ("done", backup, 1, 2)
    assert [r.state for r in result.results] == ["done", "skipped", "skipped"]
    with pytest.raises(ValueError):
        go(lib, batch_id, resume=True)                                                       # nothing to resume
    with db.connect(lib.paths.db_file) as conn:
        assert db.unfinished_aiff_batches(conn) == []
    assert [b.id for b in backups_of(lib)] == [backup] and lib.entry(0)["rekordbox_check"]["batch"] == batch_id
    assert lib.entry(1)["upgrade"] and lib.entry(2)["upgrade"]                               # the rest still waits


def test_end_auto_after_rekordbox_opened_at_the_start_has_no_backup_to_keep(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3"])
    batch_id = start(lib, started_by="auto_upgrade")
    with pytest.raises(batches.RekordboxOpen):
        batches.run(lib.paths, batch_id, now=lambda: NOW, running=lambda: True, place=lib.place, require_closed=True)
    result = batches.end_auto(lib.paths, batch_id, "rekordbox_open", now=lambda: NOW)
    assert (result.state, result.backup, result.done, result.skipped) == ("done", None, 0, 2)
    assert [(i.reason, i.message) for i in result.results] == [
        ("rekordbox_open", "rekordbox is open; quit rekordbox, then try again. Nothing was changed.")] * 2
    assert backups_of(lib) == []


def test_the_words_of_a_skipped_item_write_rekordbox_in_lower_case_even_at_the_start(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3_plain", "mp3"])
    batch_id = start(lib, [0, 1], started_by="auto_upgrade")
    with pytest.raises(batches.RekordboxOpen):
        batches.run(lib.paths, batch_id, now=lambda: NOW, running=lambda: True, place=lib.place, require_closed=True)
    said = batches.end_auto(lib.paths, batch_id, "rekordbox_open", now=lambda: NOW).results[0].message
    assert said == "rekordbox is open; quit rekordbox, then try again. Nothing was changed."
    third = start(lib, [0], started_by="auto_upgrade")
    assert batches.end_auto(lib.paths, third, "not_reached", now=lambda: NOW).results[0].message.startswith(
        "The sync stopped before")                                               # other words are capitalised as before
    assert batches.words("not_analysed").startswith("rekordbox hasn't analysed")


def test_end_auto_refuses_a_batch_the_user_started_an_unknown_reason_and_a_missing_batch(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    mine = start(lib)
    with pytest.raises(ValueError, match="Auto-upgrade"):
        batches.end_auto(lib.paths, mine, "not_reached", now=lambda: NOW)
    assert states(lib, mine) == ["planned"] and lib.batch(mine).state == "running"
    auto = start(lib, started_by="auto_upgrade")
    with pytest.raises(ValueError, match="not a reason"):
        batches.end_auto(lib.paths, auto, "because", now=lambda: NOW)
    with pytest.raises(ValueError, match="no AIFF batch"):
        batches.end_auto(lib.paths, 99, "not_reached", now=lambda: NOW)
    first = batches.end_auto(lib.paths, auto, "busy", now=lambda: NOW)
    assert batches.end_auto(lib.paths, auto, "not_reached", now=lambda: NOW) == first        # done already: as it is


def test_recover_ends_a_crashed_auto_batch_but_stops_a_crashed_user_batch(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3", "mp3", "mp3"])
    auto = start(lib, [0, 1], started_by="auto_upgrade")
    batches.run(lib.paths, auto, compare=lambda a, b: EXACT, now=lambda: NOW, running=never,
                place=lib.place, require_closed=True)
    with db.connect(lib.paths.db_file) as conn:
        db.set_aiff_batch(conn, auto, state="running")                   # a crash after both items were done
    other = start(lib, [2], started_by="auto_upgrade")
    mine = start(lib, [3])
    assert batches.recover(lib.paths, now=lambda: NOW) == [mine]         # only the user's batch waits for Resume
    assert (lib.batch(auto).state, lib.batch(auto).stop_reason) == ("done", None) and states(lib, auto) == ["done"] * 2
    row = lib.batch(other)
    assert (row.state, row.stop_reason, row.backup) == ("done", None, None)
    assert [(i.state, i.reason) for i in row.items] == [("skipped", "not_reached")]
    assert (lib.batch(mine).state, lib.batch(mine).stop_reason) == ("stopped", "crash")


def test_recover_also_ends_an_auto_batch_that_was_stopped_but_never_ended(tmp_path, monkeypatch):
    """The crash came between `run` stopping the batch and the phase's `end_auto`: still no Resume."""
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    batch_id = stopped_auto_batch(lib, 2)
    assert batches.recover(lib.paths, now=lambda: NOW) == []
    row = lib.batch(batch_id)
    assert (row.state, row.stop_reason) == ("done", None) and states(lib, batch_id) == ["done", "skipped"]
    mine = start(lib, [1])                                                # a stopped batch of the user's keeps Resume
    with pytest.raises(batches.Stopped):
        token = CancelToken()
        token.cancel()
        go(lib, mine, token=token)
    assert batches.recover(lib.paths, now=lambda: NOW) == [] and lib.batch(mine).state == "stopped"


def test_a_crash_in_an_auto_batch_finishes_the_step_first_and_closes_the_rest_not_reached(tmp_path, monkeypatch):
    """`recover_pending` finishes the interrupted swap (its item becomes done) before `batches.recover` runs, so only
    the items still planned are closed as `not_reached`: no Resume, the done swap keeps its undo."""
    lib = make_lib(tmp_path, monkeypatch, ["aiff", "mp3"])
    batch_id = start(lib, started_by="auto_upgrade")

    def die(*a, **k):
        raise PowerOff

    monkeypatch.setattr(upgrades, "_write_text", die)                   # after the file write, before the step ends
    with pytest.raises(PowerOff):
        batches.run(lib.paths, batch_id, compare=lambda a, b: EXACT, now=lambda: NOW, running=never, place=lib.place,
                    require_closed=True)
    monkeypatch.undo()
    assert states(lib, batch_id) == ["planned", "planned"] and lib.batch(batch_id).state == "stopped"
    library.recover_pending(lib.paths, load_state(lib.paths))
    row = lib.batch(batch_id)
    assert (row.state, row.stop_reason) == ("done", None)
    assert [(i.state, i.reason) for i in row.items] == [("done", None), ("skipped", "not_reached")]
    assert lib.entry(0)["rekordbox_check"]["batch"] == batch_id and lib.entry(1)["upgrade"]


# --- undo and "checked" ---

def test_batch_undo_goes_newest_first_and_lists_what_was_refused(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "mp3"])
    batch_id = start(lib)
    go(lib, batch_id)
    con = _open(lib.place.db, KEYS[0])                                   # the user relocates the first track
    con.execute("UPDATE djmdContent SET FolderPath = '/Users/dj/Music/Elsewhere.aiff' WHERE ID = '1'")
    con.commit()
    con.close()
    events = []
    result = batches.undo(lib.paths, batch_id, emit=events.append, running=never, place=lib.place,
                          now=lambda: NOW)
    assert [(r.track, r.state) for r in result.results] == [
        (lib.tracks[2], "undone"), (lib.tracks[1], "undone"), (lib.tracks[0], "refused")]
    assert (result.batch, result.total, result.undone, result.refused, result.failed) == (batch_id, 3, 2, 1, 0)
    assert result.results[2].reason == "relocated" and "moved or removed" in result.results[2].message
    assert states(lib, batch_id) == ["done", "undone", "undone"]
    assert lib.entry(2)["path"] == lib.olds[2] and lib.entry(2)["upgrade"] and lib.entry(0)["path"].endswith("Song 0.aiff")
    assert lib.row(2)["FolderPath"] == str(lib.paths.root / lib.olds[2])
    assert [(e.done, e.total) for e in events] == [(0, 3), (1, 3), (2, 3), (3, 3)]
    assert lib.paths.operations_log.read_text().count('"operation": "undo_upgrade"') == 2


def test_undo_with_rekordbox_open_at_the_start_changes_nothing(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    batch_id = start(lib)
    go(lib, batch_id)
    db_before, music_before = lib.dump(), lib.music()
    with pytest.raises(batches.RekordboxOpen) as opened:
        batches.undo(lib.paths, batch_id, running=lambda: True, place=lib.place)
    assert "Quit rekordbox" in str(opened.value)
    assert [(r.state, r.reason) for r in opened.value.result.results] == [("waiting", "rekordbox_open")] * 2
    assert opened.value.result.undone == 0 and states(lib, batch_id) == ["done", "done"]
    assert lib.dump() == db_before and lib.music() == music_before


def test_undo_stops_before_the_next_track_when_rekordbox_opens_meanwhile(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3", "mp3"])
    batch_id = start(lib)
    go(lib, batch_id)
    on = {"v": False}
    real = upgrades.undo

    def undo_then_open(*a, **k):
        done = real(*a, **k)
        on["v"] = True                           # rekordbox starts while the first track is undone
        return done

    monkeypatch.setattr(upgrades, "undo", undo_then_open)
    with pytest.raises(batches.RekordboxOpen) as opened:
        batches.undo(lib.paths, batch_id, running=lambda: on["v"], place=lib.place, now=lambda: NOW)
    result = opened.value.result
    assert [(r.track, r.state) for r in result.results] == [
        (lib.tracks[2], "undone"), (lib.tracks[1], "waiting"), (lib.tracks[0], "waiting")]   # the rest listed
    assert (result.total, result.undone) == (3, 1) and "stopped the undo after 1 of 3" in str(opened.value)
    assert states(lib, batch_id) == ["done", "done", "undone"]
    assert lib.entry(0)["path"].endswith("Song 0.aiff") and lib.entry(2)["path"] == lib.olds[2]
    on["v"] = False                              # rekordbox quit: the rest goes back
    monkeypatch.setattr(upgrades, "undo", real)
    rest = batches.undo(lib.paths, batch_id, running=lambda: on["v"], place=lib.place, now=lambda: NOW)
    assert [r.state for r in rest.results] == ["undone", "undone"]


def test_stop_during_a_batch_undo_wraps_up_and_lists_the_rest(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    batch_id = start(lib)
    go(lib, batch_id)
    token = CancelToken()

    def emit(event):
        if event.track_id == lib.tracks[1]:
            token.cancel()                       # Stop while the first (newest) track is being undone

    with pytest.raises(batches.UndoStopped) as stopped:
        batches.undo(lib.paths, batch_id, emit=emit, token=token, running=never, place=lib.place, now=lambda: NOW)
    result = stopped.value.result
    assert [(r.track, r.state) for r in result.results] == [(lib.tracks[1], "undone"), (lib.tracks[0], "waiting")]
    assert states(lib, batch_id) == ["done", "undone"] and lib.batch(batch_id).state == "done"  # wrapped up, not left


def test_undo_of_steps_that_wrote_no_rekordbox_goes_ahead_while_rekordbox_runs(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3_free"])
    batch_id = start(lib)
    go(lib, batch_id, running=lambda: True)
    result = batches.undo(lib.paths, batch_id, running=lambda: True, place=lib.place, now=lambda: NOW)
    assert [r.state for r in result.results] == ["undone"] and lib.entry(0)["path"] == lib.olds[0]


def test_a_failure_after_the_commit_leaves_the_item_done(tmp_path, monkeypatch):
    """The commit happened, then something raised (closing the connection, say): recovery finishes the step, and the
    batch must not overwrite its `done` item with `failed`."""
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    real = rbwrite.Writer.repoint
    calls = []

    def commit_then_fail(self, *a, **k):
        out = real(self, *a, **k)
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("closing the connection failed")
        return out

    monkeypatch.setattr(rbwrite.Writer, "repoint", commit_then_fail)
    batch_id = start(lib)
    result = go(lib, batch_id)
    assert (result.state, result.done, result.failed) == ("done", 2, 0)
    assert states(lib, batch_id) == ["done", "done"]
    assert lib.row(0)["FolderPath"] == str(lib.paths.root / lib.entry(0)["path"])   # rekordbox follows the new file
    assert batches.undo(lib.paths, batch_id, running=never, place=lib.place, now=lambda: NOW).undone == 2   # undoable


def test_undo_of_some_tracks_marks_their_items(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    batch_id = start(lib)
    go(lib, batch_id)
    result = batches.undo(lib.paths, [lib.tracks[0], lib.tracks[1], "nope"], running=never, place=lib.place)
    assert [r.track for r in result.results] == [lib.tracks[1], lib.tracks[0], "nope"]    # newest first
    assert [r.state for r in result.results] == ["undone", "undone", "refused"] and result.batch is None
    assert result.results[2].reason is None
    assert states(lib, batch_id) == ["undone", "undone"]
    again = batches.undo(lib.paths, [lib.tracks[0]], running=never, place=lib.place)
    assert again.results[0].state == "refused" and "no upgrade to undo" in again.results[0].message


def test_checked_ends_the_undo_and_frees_the_backup(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    batch_id = start(lib)
    result = go(lib, batch_id)
    held = [lib.entry(i)["rekordbox_check"]["undo"]["held"] for i in (0, 1)]
    assert all((lib.paths.root / h).is_file() for h in held)
    with db.connect(lib.paths.db_file) as conn:
        db.set_aiff_batch(conn, batch_id, state="stopped", stop_reason="stop")   # as if it had been stopped
        assert db.aiff_backups_in_use(conn) == {result.backup}
    done = batches.checked(lib.paths, [lib.tracks[0], lib.tracks[1], "nope"], now=lambda: NOW)
    assert [r.track_id for r in done] == lib.tracks and all(r.section == "rekordbox_checked" for r in done)
    assert all(lib.entry(i)["rekordbox_check"] is None for i in (0, 1))
    assert not any((lib.paths.root / h).exists() for h in held)
    assert batches.tracks_of(lib.paths, batch_id) == lib.tracks
    with db.connect(lib.paths.db_file) as conn:
        assert db.aiff_backups_in_use(conn) == set()                    # nothing left to resume: the batch ended
    assert lib.batch(batch_id).state == "done"
    again = batches.undo(lib.paths, [lib.tracks[0]], running=never, place=lib.place)
    assert again.results[0].state == "refused"                          # "checked" ended the undo
    assert batches.checked(lib.paths, lib.tracks) == []                 # nothing left to check


# --- records ---

def test_start_checks_its_items(tmp_path, monkeypatch):
    lib = make_lib(tmp_path, monkeypatch, ["mp3"])
    with pytest.raises(ValueError):
        batches.start(lib.paths, [], now=lambda: NOW)
    with pytest.raises(ValueError):
        batches.start(lib.paths, [(lib.tracks[0], "discard")], now=lambda: NOW)
    batch_id = start(lib, started_by="upgrade_all")
    row = lib.batch(batch_id)
    assert (row.kind, row.started_by, row.state) == ("upgrade", "upgrade_all", "running")
    shown = batches.result_of(lib.paths, batch_id)
    assert (shown.state, shown.total, shown.done) == ("running", 1, 0) and shown.results[0].state == "planned"
    with pytest.raises(ValueError):
        batches.result_of(lib.paths, 99)
    with pytest.raises(ValueError):
        go(lib, batch_id, resume=True)                                   # running, not stopped


def test_undo_of_a_list_goes_newest_first_even_when_the_steps_share_a_timestamp(tmp_path, monkeypatch):
    """New track steps leave no batch item and operations.log writes to the second: the order is the log's line
    order (and a batch item's row ids), never the timestamp."""
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3", "mp3"])
    state = library.load_state(lib.paths)
    for track in (lib.tracks[1], lib.tracks[0]):                     # finished in this order, in the same second
        up = state["tracks"][track]["upgrade"]
        done = upgrades.add_new(lib.paths, state, track, up, lambda a, b: EXACT, now=lambda: NOW)
        ops.log_operation(lib.paths, NOW, track, state["tracks"][track], "upgrade_add_new", "done", done.note)
    for given in (lib.tracks, lib.tracks[::-1], [lib.tracks[0], lib.tracks[2], lib.tracks[1]]):
        got = batches._newest_first(lib.paths, given)
        assert got[:2] == [lib.tracks[0], lib.tracks[1]], given    # the later step first; the one without a step last
        assert got[2] == lib.tracks[2]
    batch_id = start(lib, [2])                                       # a batch step is newer than both
    go(lib, batch_id)
    assert batches._newest_first(lib.paths, lib.tracks) == [lib.tracks[2], lib.tracks[0], lib.tracks[1]]

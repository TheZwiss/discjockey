"""A run_op step of several renames that stops part way (the table of `library._recover_step`): its records are written
only when every rename is where the step wanted it; else the files go back and the records keep saying what was there
before, and the step is tried again or dropped. And the waiting better version a step drops (`parked`): it goes exactly
when the records are written. Real files, real refusals (folder permissions, a file in the way, a folder that is
gone)."""
import os
from contextlib import contextmanager
from datetime import date, datetime

import pytest

from discjockey import auto_upgrade, db, library, missing, ops, upgrades
from discjockey.acquire import AcquireResult
from discjockey.hub import jobs
from discjockey.library import Paths, StepPending, empty_state, load_state, run_op, save_state
from discjockey.execute import Executor
from discjockey.models import FetchedPlaylist, PlaylistLine, SourceTrack
from discjockey.planner import ENTRY_KEYS, plan
from discjockey.report import RunLog
from discjockey.settings import Settings
from test_execute import FakeAcquirer, act, ready
from test_ops import NOW, QC, FakeSource, budget_for, fake_process

NEW = ".discjockey/.tmp/t1/new.aiff"
PARKED = "Upgrades ready/A/S.aiff"
PARKED_KEPT = ".discjockey/undo/S.aiff"
SONG = "Library/A/S.aiff"
# name: the renames of a step, and the song's file before it (None: it had none)
SHAPES = {
    "one": ([(NEW, SONG)], None),
    "two": ([("Library/A/S.wav", "Superseded/A/S.wav"), (NEW, SONG)], "Library/A/S.wav"),
    "same_name": ([(SONG, "Superseded/A/S.aiff"), (NEW, SONG)], SONG),
    "three": ([(SONG, "Superseded/A/S.aiff"), (NEW, SONG), (PARKED, PARKED_KEPT)], SONG),
}
FINISHED = [("Finished an interrupted step for A – S", True)]


@pytest.fixture
def paths(tmp_path):
    return Paths(tmp_path / "music", support=tmp_path / ".support")


def touch(paths, rel, data):
    p = paths.root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def entry(path, status="not_lossless", **kw):
    return {"aliases": [], "artist": "A", "title": "S", "duration_ms": 180000, "folder": "A", "path": path,
            "status": status, "in_playlists": True, **kw}


def prepare(paths, shape):
    """The files and the record a step of `shape` starts from: (the state, its renames, the entry it writes)."""
    renames, old = SHAPES[shape]
    for src, _ in renames:
        touch(paths, src, f"audio of {src}".encode())
    upgrade = {"file": PARKED, "source": "qobuz", "source_id": "q1",
               "alignment": {"result": "exact"}} if shape == "three" else None
    state = empty_state()
    state["tracks"]["t1"] = entry(old, "not_lossless" if old else "missing", upgrade=upgrade)
    save_state(paths, state)
    new = {**state["tracks"]["t1"], "path": SONG, "status": "lossless", "upgrade": None}
    if shape == "three":  # as add_new: the check's undo names the kept download, so the clean-up leaves it
        new["rekordbox_check"] = {"reason": "added_as_new", "undo": {"kind": "add_new", "held": PARKED_KEPT}}
    return load_state(paths), renames, new


def crash(paths, shape, done):
    """A step journaled as run_op does it, cut off after `done` renames. Returns (the files before it, after it)."""
    state, renames, new = prepare(paths, shape)
    before = files(paths)
    after = {**before}
    for src, dst in renames:
        after[dst] = after.pop(src)
    library.journal_op(paths, state, {"kind": db.STEP, "track_id": "t1", "renames": [list(r) for r in renames],
                                      "entry": new})
    for src, dst in renames[:done]:
        library.safe_rename(paths.root, src, dst)
    return before, after


def files(paths):
    """Every file under the music folder but Discjockey's own records, by its path there."""
    return {p.relative_to(paths.root).as_posix(): p.read_bytes() for p in paths.root.rglob("*")
            if p.is_file() and not p.name.startswith(("library.db", "state.json", ".lock"))}


@contextmanager
def locked(paths, *folders):
    """The folders made read-only: the system refuses to take a file out of them or to put one in."""
    for f in folders:
        os.chmod(paths.root / f, 0o500)
    try:
        yield
    finally:
        for f in folders:
            os.chmod(paths.root / f, 0o700)


def start(paths):
    """What the next writing job does first: (its messages, the records after it)."""
    state = load_state(paths)
    library.clear_tmp(paths, state)
    messages = library.recover_pending(paths, state)
    library.clear_tmp(paths, state)
    return messages, load_state(paths)


def song(state):
    e = state["tracks"]["t1"]
    return e["path"], e["status"]


def parent(rel):
    return rel.rsplit("/", 1)[0]


# every rename after the first, and every crash point up to it
LATER = [(shape, done, failing) for shape in ("two", "same_name", "three")
         for failing in range(1, len(SHAPES[shape][0])) for done in range(failing + 1)]


@pytest.mark.parametrize("shape, done, failing", LATER)
def test_a_rename_that_can_work_later_takes_the_step_back_until_it_does(paths, shape, done, failing):
    before, after = crash(paths, shape, done)
    was = song(load_state(paths))
    with locked(paths, parent(SHAPES[shape][0][failing][0])):
        for _ in range(2):  # said once at every start, and nothing else changes
            ((message, ok),), state = start(paths)
            assert not ok and "yet" in message and "could not move" in message
            assert files(paths) == before and song(state) == was
            assert len(state["pending"]) == 1 and library.pending_songs(state) == {"t1"}
    messages, state = start(paths)
    assert messages == FINISHED and state["pending"] == []
    assert files(paths) == after and song(state) == (SONG, "lossless")


@pytest.mark.parametrize("shape, done, failing", [("two", 0, 1), ("two", 1, 1), ("three", 0, 2), ("three", 2, 2)])
def test_a_target_another_file_has_taken_takes_the_step_back_and_drops_it(paths, shape, done, failing):
    before, _ = crash(paths, shape, done)
    was = song(load_state(paths))
    taken = SHAPES[shape][0][failing][1]
    touch(paths, taken, b"someone else's")
    ((message, ok),), state = start(paths)
    assert not ok and "exist" in message and "back where it was" in message
    assert state["pending"] == [] and song(state) == was
    # outside Discjockey's own folder, whose scratch files the clean-up removes, every file is where it was
    music = lambda found: {k: v for k, v in found.items() if not k.startswith(".discjockey/")}
    assert music(files(paths)) == music({**before, taken: b"someone else's"})
    assert start(paths)[0] == []


@pytest.mark.parametrize("shape", ["two", "same_name"])
@pytest.mark.parametrize("done", [0, 1])
def test_a_new_file_that_is_gone_takes_the_step_back_and_drops_it(paths, shape, done):
    before, _ = crash(paths, shape, done)
    was = song(load_state(paths))
    (paths.root / NEW).unlink()
    ((message, ok),), state = start(paths)
    assert not ok and "neither" in message
    assert state["pending"] == [] and song(state) == was
    assert files(paths) == {k: v for k, v in before.items() if k != NEW}


def test_an_old_file_that_is_gone_and_was_only_to_be_put_away_does_not_stop_the_step(paths):
    crash(paths, "two", 0)
    (paths.root / "Library/A/S.wav").unlink()
    ((message, ok),), state = start(paths)
    assert not ok and message.endswith("Library/A/S.wav isn't there any more")
    assert state["pending"] == [] and song(state) == (SONG, "lossless")
    assert files(paths) == {SONG: f"audio of {NEW}".encode()}


def test_when_the_old_place_is_taken_too_the_step_waits_and_says_what_to_move(paths):
    _, after = crash(paths, "same_name", 1)  # the old file is in Superseded/
    touch(paths, SONG, b"someone else's")
    half = files(paths)
    was = song(load_state(paths))
    for _ in range(2):
        ((message, ok),), state = start(paths)
        assert not ok and f"Move {SONG} somewhere else, then start Discjockey again." in message
        assert files(paths) == half and song(state) == was and len(state["pending"]) == 1
    os.rename(paths.root / SONG, paths.root.parent / "elsewhere.aiff")
    messages, state = start(paths)
    assert messages == FINISHED and files(paths) == after and song(state) == (SONG, "lossless")


def test_when_the_files_cannot_be_put_back_the_step_waits_with_them_as_they_are(paths):
    _, after = crash(paths, "two", 1)
    half = files(paths)
    with locked(paths, ".discjockey/.tmp/t1", "Superseded/A"):
        ((message, ok),), state = start(paths)
        assert not ok and "couldn't be put back" in message and "leaves this song alone" in message
        assert files(paths) == half and song(state) == ("Library/A/S.wav", "not_lossless")
    messages, state = start(paths)
    assert messages == FINISHED and files(paths) == after and song(state) == (SONG, "lossless")


# --- while the program runs (run_op itself): the same rule ---

@pytest.mark.parametrize("shape, failing", [("two", 1), ("same_name", 1), ("three", 1), ("three", 2)])
def test_run_op_takes_the_renames_back_when_a_later_one_is_refused(paths, shape, failing):
    state, renames, new = prepare(paths, shape)
    before = files(paths)
    with locked(paths, parent(renames[failing][0])):
        with pytest.raises(PermissionError):
            run_op(paths, state, "t1", renames, new)
    assert files(paths) == before and len(state["pending"]) == 1
    save_state(paths, state)  # the caller goes on saving its snapshot
    messages, after = start(paths)
    assert messages == FINISHED and after["pending"] == [] and song(after) == (SONG, "lossless")


def test_run_op_takes_the_first_rename_back_and_drops_the_step_when_the_target_is_taken(paths, monkeypatch):
    state, renames, new = prepare(paths, "two")
    before = files(paths)
    real = library.move_path

    def move(root, src, dst, *a):
        if src == NEW:
            touch(paths, dst, b"someone else's")  # appeared between the two renames
        real(root, src, dst, *a)
    monkeypatch.setattr(library, "move_path", move)
    with pytest.raises(FileExistsError):
        run_op(paths, state, "t1", renames, new)
    assert state["pending"] == [] and load_state(paths)["pending"] == []
    assert files(paths) == {**before, SONG: b"someone else's"}
    assert song(load_state(paths)) == ("Library/A/S.wav", "not_lossless")


def another_song(paths, state):
    touch(paths, "Library/B/T.aiff", b"another song")
    state["tracks"]["t2"] = entry("Library/B/T.aiff", title="T", folder="B")
    save_state(paths, state)


def test_run_op_takes_the_files_back_when_the_records_refuse_the_result(paths):
    state, renames, new = prepare(paths, "two")
    another_song(paths, state)
    before = files(paths)
    with pytest.raises(library.StateError, match="same file"):
        run_op(paths, state, "t1", renames, {**new, "path": "Library/B/T.aiff"})
    assert files(paths) == before and state["pending"] == [] and load_state(paths)["pending"] == []


@pytest.mark.parametrize("shape", ["one", "two"])
def test_a_step_the_records_refuse_at_the_next_start_is_taken_back_and_stops_no_other_job(paths, shape):
    state, renames, new = prepare(paths, shape)
    another_song(paths, state)
    before, was = files(paths), song(load_state(paths))
    library.journal_op(paths, state, {"kind": db.STEP, "track_id": "t1", "renames": [list(r) for r in renames],
                                      "entry": {**new, "path": "Library/B/T.aiff"}})
    for src, dst in renames:
        library.safe_rename(paths.root, src, dst)
    ((message, ok),), after = start(paths)
    assert not ok and "same file" in message and "back where it was" in message
    assert after["pending"] == [] and song(after) == was
    assert files(paths) == {k: v for k, v in before.items() if k != NEW}


def test_a_step_finished_later_keeps_what_was_decided_about_the_song_meanwhile(paths):
    crash(paths, "same_name", 1)
    state = load_state(paths)
    state["tracks"]["t1"].update(hidden=True, in_playlists=False)
    save_state(paths, state)
    messages, state = start(paths)
    e = state["tracks"]["t1"]
    assert messages == FINISHED and (e["status"], e["hidden"], e["in_playlists"]) == ("lossless", True, False)


def test_the_renames_are_taken_back_across_drives_too(paths, tmp_path, monkeypatch):
    state, _, new = prepare(paths, "two")
    ext = external(paths, tmp_path)
    monkeypatch.setattr(library, "device", lambda p: 2 if str(p).startswith(str(ext)) else 1)
    old, kept = "Library/A/S.wav", (ext / "S.wav").as_posix()  # the old file goes to the other drive: a copy
    before = files(paths)
    with locked(paths, ".discjockey/.tmp/t1"):
        with pytest.raises(PermissionError):
            run_op(paths, load_state(paths), "t1", [(old, kept), (NEW, SONG)], new)
    assert files(paths) == before and list(ext.iterdir()) == []  # back, and no staged copy left behind


def test_auto_upgrade_leaves_a_pending_song_alone(waiting, paths):
    def planned(state):
        found = auto_upgrade.plan(paths, state, (), Settings(), running=lambda: True, place=None, quick=True)
        return [k for k, _ in found.waiting]
    assert planned({**waiting, "pending": []}) == ["t1"] and planned(waiting) == []


# --- a drive away ---

def external(paths, tmp_path):
    """A watched folder outside the music folder, as on another drive."""
    ext = tmp_path / "ext"
    ext.mkdir()
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, ext, datetime(2026, 10, 20))
    return ext


def test_a_drive_away_for_the_second_rename_takes_the_first_back_and_the_scan_goes_on(paths, tmp_path):
    state, _, new = prepare(paths, "two")
    ext = external(paths, tmp_path)
    old, target = "Library/A/S.wav", (ext / "S.aiff").as_posix()
    library.journal_op(paths, load_state(paths), {
        "kind": db.STEP, "track_id": "t1", "renames": [[old, "Superseded/A/S.wav"], [NEW, target]],
        "entry": {**new, "path": target}})
    os.rename(ext, tmp_path / "unplugged")
    ((message, ok),), state = start(paths)
    assert (message, ok) == (library.DRIVE_WAITS_SCAN_GOES_ON.format(path=library.short_path(target)), False)
    assert (paths.root / old).is_file() and song(state) == (old, "not_lossless") and len(state["pending"]) == 1
    touch(paths, "Library/B/new.aiff", b"a file added by hand")
    assert library.scan_library(paths, analyze=lambda p: ("pcm_s16le", None)).new == 1
    os.rename(tmp_path / "unplugged", ext)
    messages, state = start(paths)
    assert messages == FINISHED and song(state) == (target, "lossless") and (ext / "S.aiff").is_file()


# --- everything else leaves a song with a pending step alone ---

@pytest.fixture
def waiting(paths):
    """t1 has a step pending (the system refused its second rename); t2 is an ordinary song."""
    state, renames, new = prepare(paths, "three")
    another_song(paths, state)
    with locked(paths, ".discjockey/.tmp/t1"):
        with pytest.raises(PermissionError):
            run_op(paths, state, "t1", renames, new)
    return state


def test_nothing_else_moves_a_pending_songs_files_or_changes_its_record(paths, waiting, tmp_path):
    before = files(paths)
    step = [(SONG, "Superseded/A/elsewhere.aiff")]
    with pytest.raises(StepPending):
        run_op(paths, waiting, "t1", step, None)
    with pytest.raises(StepPending):  # another song's step that names one of its files
        run_op(paths, waiting, "t2", step, None)
    with pytest.raises(StepPending):
        library.move_files(paths, "supersede", step, ref=1, label="S")
    with pytest.raises(StepPending):
        missing.dont_want(paths, ["t1"], now=datetime.now)
    for refused in (lambda: ops.bought_dest(paths, waiting, "t1", tmp_path / "x.wav"),
                    lambda: ops.rekordbox_checked(paths, waiting, "t1"),
                    lambda: ops.reject_current(paths, waiting, "t1", gap=None)):
        with pytest.raises(ops.OpProblem) as problem:
            refused()
        assert str(problem.value) == library.STEP_PENDING
    for refused in (lambda: upgrades.precondition(paths, waiting, "t1", waiting["tracks"]["t1"]["upgrade"],
                                                  need_current=False),
                    lambda: upgrades.undo(paths, waiting, "t1")):
        with pytest.raises(upgrades.UpgradeProblem) as problem:
            refused()
        assert str(problem.value) == library.STEP_PENDING
    assert jobs.problem_of(StepPending()) == ("refused", library.STEP_PENDING)
    assert files(paths) == before and load_state(paths)["tracks"]["t1"]["upgrade"]["file"] == PARKED
    run_op(paths, waiting, "t2", [("Library/B/T.aiff", "Superseded/B/T.aiff")], None)  # other songs go on
    assert (paths.root / "Superseded/B/T.aiff").is_file()


def test_a_sync_plans_nothing_for_a_pending_song(waiting):
    tracks = [SourceTrack(k, t, ("A",), "Album", None, 180000, None) for k, t in (("t1", "S"), ("t2", "T"))]
    playlist = [FetchedPlaylist(PlaylistLine("A", "plA", 1), tracks, [])]
    on_disk = [e["path"] for e in waiting["tracks"].values()]
    ids = lambda state: {a.track_id for a in plan(playlist, state, on_disk, date(2026, 10, 20)).actions}
    # without a parked version both are due an upgrade check
    due = {**waiting, "tracks": {**waiting["tracks"], "t1": {**waiting["tracks"]["t1"], "upgrade": None}}}
    assert ids({**due, "pending": []}) == {"t1", "t2"}
    assert ids(due) == {"t2"}


# --- the waiting better version a step drops: part of the step (`run_op`'s `parked`) ---

OTHER = "Library/B/T.aiff"
# the renames of a step that drops the waiting version: none (the records and the file only), or a replacement
DROPS = {"none": [], "two": [(SONG, "Superseded/A/S.aiff"), (NEW, SONG)]}
CUTS = [("none", "journaled"), ("none", "deleted"), ("two", "journaled"), ("two", "half"), ("two", "moved"),
        ("two", "deleted")]


class PowerOff(BaseException):
    """The Mac went off: nothing after it runs."""


def parked_song(paths, path=SONG, **kw):
    """t1 with a file at `path` (None: none) and a better version waiting."""
    if path:
        touch(paths, path, b"old audio")
    touch(paths, PARKED, b"better audio")
    state = empty_state()
    state["tracks"]["t1"] = {**dict.fromkeys(ENTRY_KEYS), **entry(
        path, "not_lossless" if path else "missing", rejected_sources=[],
        upgrade={"file": PARKED, "source": "qobuz", "source_id": "q1", "alignment": {"result": "exact"}}), **kw}
    save_state(paths, state)
    return load_state(paths)


def drop_step(paths, shape):
    """The state, renames and entry of a step that drops t1's waiting version."""
    state = parked_song(paths)
    if DROPS[shape]:
        touch(paths, NEW, b"new audio")
    return state, DROPS[shape], {**state["tracks"]["t1"], "upgrade": None, "status": "lossless"}


def journal(paths, state, renames, new, parked, done=0):
    """The step as run_op journals it, cut off after `done` renames."""
    library.journal_op(paths, state, {"kind": db.STEP, "track_id": "t1", "renames": [list(r) for r in renames],
                                      "entry": new, **({"parked": parked} if parked else {})})
    for src, dst in renames[:done]:
        library.safe_rename(paths.root, src, dst)


def waiting_version(paths):
    e = load_state(paths)["tracks"]["t1"]
    return (e.get("upgrade") or {}).get("file")


def assert_dropped(paths):
    state = load_state(paths)
    assert not (paths.root / PARKED).exists() and state["tracks"]["t1"]["upgrade"] is None and not state["pending"]


def assert_kept(paths):
    assert (paths.root / PARKED).read_bytes() == b"better audio" and waiting_version(paths) == PARKED


@pytest.mark.parametrize("shape, cut", CUTS)
def test_a_crash_at_any_point_of_a_dropping_step_is_finished_with_the_file_gone(paths, monkeypatch, shape, cut):
    state, renames, new = drop_step(paths, shape)
    if cut == "deleted":  # after the file went, before the records were committed: they roll back
        real = library.delete_parked

        def delete_then_die(*a):
            real(*a)
            raise PowerOff

        with monkeypatch.context() as m:
            m.setattr(library, "delete_parked", delete_then_die)
            with pytest.raises(PowerOff):
                run_op(paths, state, "t1", renames, new, parked=PARKED)
        assert not (paths.root / PARKED).exists()
    else:
        journal(paths, state, renames, new, PARKED, done={"journaled": 0, "half": 1, "moved": len(renames)}[cut])
        assert (paths.root / PARKED).exists()
    assert waiting_version(paths) == PARKED and load_state(paths)["pending"]  # the step still holds both
    messages, _ = start(paths)
    assert messages == FINISHED
    assert_dropped(paths)
    assert start(paths)[0] == []  # once


def test_a_step_that_runs_through_drops_the_file(paths):
    state, renames, new = drop_step(paths, "two")
    run_op(paths, state, "t1", renames, new, parked=PARKED)
    assert_dropped(paths)


def test_a_step_taken_back_keeps_the_waiting_version(paths):
    state, renames, new = drop_step(paths, "two")
    journal(paths, state, renames, new, PARKED, done=1)
    (paths.root / NEW).unlink()
    start(paths)
    assert not load_state(paths)["pending"]
    assert_kept(paths)


def test_a_pending_step_keeps_the_waiting_version_until_it_is_finished(paths):
    state, renames, new = drop_step(paths, "two")
    journal(paths, state, renames, new, PARKED, done=1)
    with locked(paths, parent(NEW)):
        start(paths)
        assert load_state(paths)["pending"]
        assert_kept(paths)
    start(paths)
    assert_dropped(paths)


def test_a_step_the_records_refuse_keeps_the_waiting_version(paths):
    state, renames, new = drop_step(paths, "two")
    another_song(paths, state)
    with pytest.raises(db.SharedFile):
        run_op(paths, state, "t1", renames, {**new, "path": OTHER}, parked=PARKED)
    assert_kept(paths)
    journal(paths, load_state(paths), renames, {**new, "path": OTHER}, PARKED, done=2)
    start(paths)
    assert_kept(paths)


def test_a_file_that_cannot_be_deleted_takes_the_step_back_until_it_can(paths):
    state, renames, new = drop_step(paths, "two")
    before = files(paths)
    with locked(paths, parent(PARKED)):
        with pytest.raises(PermissionError):
            run_op(paths, state, "t1", renames, new, parked=PARKED)
        assert files(paths) == before and load_state(paths)["pending"]
        messages, _ = start(paths)
        assert len(messages) == 1 and not messages[0][1] and f"could not delete {PARKED}" in messages[0][0]
        assert files(paths) == before
        assert_kept(paths)
    assert start(paths)[0] == FINISHED
    assert_dropped(paths)


@pytest.mark.parametrize("named", [OTHER, f"Upgrades ready/../{OTHER}", "absolute"])
def test_a_journal_naming_a_file_outside_upgrades_ready_deletes_nothing(paths, named):
    state, renames, new = drop_step(paths, "two")
    touch(paths, OTHER, b"somebody's music")
    journal(paths, state, renames, new, str(paths.root / OTHER) if named == "absolute" else named, done=2)
    assert start(paths)[0] == FINISHED
    assert (paths.root / OTHER).read_bytes() == b"somebody's music" and (paths.root / PARKED).exists()
    assert not load_state(paths)["pending"] and waiting_version(paths) is None


def test_a_version_another_song_names_as_waiting_is_not_deleted(paths):
    state, renames, new = drop_step(paths, "two")
    another_song(paths, state)
    state["tracks"]["t2"]["upgrade"] = dict(state["tracks"]["t1"]["upgrade"])
    save_state(paths, state)
    run_op(paths, state, "t1", renames, new, parked=PARKED)
    assert (paths.root / PARKED).exists() and waiting_version(paths) is None


def test_a_journal_from_before_the_field_is_finished_as_before(paths):
    state, renames, new = drop_step(paths, "two")
    journal(paths, state, renames, new, None, done=1)
    assert start(paths)[0] == FINISHED
    assert (paths.root / PARKED).exists() and waiting_version(paths) is None  # it names no file to delete


def acquire(paths, state, result):
    ex = Executor(paths, state, RunLog(NOW), FakeAcquirer(result), lambda p: ("pcm_s16le", None), now=lambda: NOW)
    ex.run([act("acquire", tid="t1", title="S", reason="retry")])


def use(paths, state):
    source = FakeSource()
    ops.use_candidate(paths, state, "t1", QC, qobuz=source, fallback=source, budget=budget_for(state, 0, paths),
                      process=fake_process(), now=lambda: NOW)


def add_bought(paths, state):
    bought = paths.root.parent / "bought.wav"
    bought.write_bytes(b"bought audio")
    ops.add_bought_file(paths, state, "t1", bought, analyze=lambda p: ("pcm_s16le", None), now=lambda: NOW)


# every way a song's waiting version is dropped: (the song's file before, the call)
CALLERS = {
    "none of these": (SONG, lambda paths, state: ops.reject_current(paths, state, "t1", gap=None)),
    "use this": (SONG, use),
    "bought file": (SONG, add_bought),
    "discard": (SONG, lambda paths, state: upgrades.discard(paths, state, "t1", state["tracks"]["t1"]["upgrade"])),
    "downloaded": (None, lambda paths, state: acquire(paths, state, ready())),
    "not found": (None, lambda paths, state: acquire(paths, state, AcquireResult("missing"))),
}


@pytest.mark.parametrize("caller", CALLERS)
def test_a_crash_before_the_records_are_written_leaves_no_waiting_version_behind(paths, monkeypatch, caller):
    path, call = CALLERS[caller]
    state = parked_song(paths, path)

    def die(*a):
        raise PowerOff

    with monkeypatch.context() as m:
        m.setattr(library, "_finish_step", die)
        m.setattr(db, "drop_pending", lambda conn, op_id: 0)  # nothing cleans up after a power cut
        with pytest.raises(PowerOff):
            call(paths, state)
    assert_kept(paths)
    start(paths)
    assert_dropped(paths)

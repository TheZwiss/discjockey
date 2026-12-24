"""library.db for the import: import rows, own songs, watched folders, decisions, duplicates and the file journal
(plan library stage 4, group 1)."""
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from discjockey import db
from discjockey.library import StateError, empty_state
from discjockey.models import FileAudio, OwnFacts, PlannedMove, ScanResult, SeenFile

NOW = datetime(2026, 10, 25, 12, 0, 0)
LATER = datetime(2026, 10, 26, 9, 0, 0)
DRIVE = "/Volumes/Example/Music"
IN_LIBRARY = "Library/House/Example Artist - Kept.aiff"


def facts_of(present):
    def facts(path):
        return db.FileFacts(100, 1000, f"key-{path}") if path in present else None
    return facts


def entry(artist, title, path=None, **kw):
    e = dict.fromkeys(db.ENTRY_KEYS)
    e.update(aliases=[], artist=artist, title=title, folder="House", in_playlists=True, added="2026-10-01T10:00:00",
             rejected_sources=[], path=path, status="lossless" if path else "missing")
    if path:
        e.update(source="qobuz", source_id="123", source_format="flac 16/44.1", cutoff_hz=22000)
    e.update(kw)
    return e


def own(artist="Example Artist", title="Own Track", duration_ms=200000):
    return OwnFacts(artist, title, "Example Album", None, duration_ms, "mp3", "not_lossless")


class Lib:
    """A library.db with a Library/ song (sp1) and helpers for an import folder on a made-up drive."""

    def __init__(self, tmp_path):
        self.library = tmp_path / "music" / "Library"
        self.library.mkdir(parents=True)
        self.path = tmp_path / "library.db"
        self.present = {IN_LIBRARY}
        db.create(self.path, {**empty_state(), "tracks": {"sp1": entry("Example Artist", "Kept", IN_LIBRARY)}},
                  library=self.library, facts=facts_of(self.present), now=NOW)

    def conn(self):
        return db.connect(self.path)

    def folder(self, path=DRIVE):
        with self.conn() as conn:
            return db.add_watched_folder(conn, Path(path), NOW)

    def scan(self, result, now=NOW):
        with self.conn() as conn:
            return db.apply_scan(conn, result, now)

    def add_files(self, folder, *rels, key=None):
        """New files found in `folder` by a scan; returns their file ids."""
        self.scan(ScanResult(new=[SeenFile(folder, rel, 100, 1000, key or f"key-{folder}-{rel}") for rel in rels]))
        return [self.file_id(folder, rel) for rel in rels]

    def file_id(self, folder, rel):
        return self.rows("SELECT id FROM files WHERE folder = ? AND path = ?", folder, rel)[0][0]

    def rows(self, sql, *args):
        with self.conn() as conn:
            return conn.execute(sql, args).fetchall()

    def snap(self):
        with self.conn() as conn:
            return db.snapshot(conn, self.library)

    def save(self, state):
        with self.conn() as conn:
            return db.save(conn, state, library=self.library, facts=facts_of(self.present), now=LATER)

    def own_song(self, file_id, facts=None):
        with self.conn() as conn:
            return db.add_own_song(conn, file_id, facts or own())

    def generation(self):
        return int(self.rows("SELECT value FROM meta WHERE key = 'generation'")[0][0])


@pytest.fixture
def lib(tmp_path):
    return Lib(tmp_path)


# --- 1.4 import rows and own songs ---

def test_new_files_of_an_import_folder_and_of_the_library_wait_for_the_import(lib):
    """Issue 51 D12: a file put back from the Trash or dropped into Library/ is the user's own music like one found in
    an import folder (nothing of Discjockey's own is ever found unlinked: a scan doesn't run while a step is pending)."""
    folder = lib.folder().id
    a, b = lib.add_files(folder, "A.mp3", "Sub/B.flac")
    lib.scan(ScanResult(new=[SeenFile(1, "House/New.aiff", 1, 1, "key-new")]))
    assert lib.rows("SELECT import_state, placed_by FROM files WHERE path = 'House/New.aiff'") == [("new", "import")]
    with lib.conn() as conn:
        waiting = db.import_waiting(conn)
    assert [(r.file_id, r.state) for r in waiting] == [
        (a, "new"), (b, "new"), (lib.file_id(1, "House/New.aiff"), "new")]
    assert [(r.folder, r.path.name) for r in waiting][2:] == [(1, "New.aiff")]


def test_copies_in_an_import_folder_wait_too(lib):
    folder = lib.folder().id
    lib.scan(ScanResult(copies=[SeenFile(folder, "Copy.aiff", 1, 1, f"key-{IN_LIBRARY}")]))
    assert lib.rows("SELECT import_state, placed_by FROM files WHERE path = 'Copy.aiff'") == [("new", "import")]


def test_own_song_keys_increase_and_are_never_reused(lib):
    folder = lib.folder().id
    a, b, c = lib.add_files(folder, "A.mp3", "B.mp3", "C.mp3")
    assert lib.own_song(a) == "local:1"
    assert lib.own_song(b) == "local:2"
    other = lib.folder("/Volumes/Other/Music").id
    (d,) = lib.add_files(other, "D.mp3")
    assert lib.own_song(d) == "local:3"
    with lib.conn() as conn:
        db.remove_watched_folder(conn, other, date(2026, 10, 26))  # local:3 goes with its folder
    assert lib.rows("SELECT key FROM songs WHERE key LIKE 'local:%' ORDER BY id") == [("local:1",), ("local:2",)]
    assert lib.own_song(c) == "local:4"


def test_an_own_song_links_its_file_with_the_provisional_quality(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    before = lib.generation()
    key = lib.own_song(a)
    assert lib.generation() == before + 1
    assert lib.rows("SELECT status, source, source_format, import_state, placed_by FROM files WHERE id = ?", a) == [
        ("not_lossless", "manual", "mp3", "identified", "import")]
    state = lib.snap()
    e = state["tracks"][key]
    assert (e["artist"], e["title"], e["album"], e["duration_ms"], e["in_playlists"]) == (
        "Example Artist", "Own Track", "Example Album", 200000, False)
    assert (e["path"], e["import_state"], e["first_seen"], e["file_id"]) == (
        f"{DRIVE}/A.mp3", "identified", "2026-10-25T12:00:00", a)
    assert lib.save(state) == 0  # an own song round-trips


def test_an_imported_file_linked_as_an_own_song_has_no_source_how_even_over_a_downloaded_one(lib):
    """Sources round E1: how a source was found belongs to a Discjockey download; an own file never has one, also when
    its row still held the value of the download whose audio the user replaced."""
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    with lib.conn() as conn:
        conn.execute("UPDATE files SET source = 'qobuz', source_id = '123', source_format = 'flac 16/44.1', "
                     "source_kbps = 256, source_how = 'isrc' WHERE id = ?", (a,))
    key = lib.own_song(a)
    assert lib.rows("SELECT source, source_id, source_kbps, source_how FROM files WHERE id = ?", a) == [
        ("manual", None, None, None)]
    assert lib.snap()["tracks"][key]["source_how"] is None


def test_a_row_with_a_song_is_left_alone(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    key = lib.own_song(a)
    before, generation = lib.rows("SELECT * FROM files WHERE id = ?", a), lib.generation()
    assert lib.own_song(a, own(title="Something Else")) == key
    assert lib.rows("SELECT * FROM files WHERE id = ?", a) == before and lib.generation() == generation
    with lib.conn() as conn, pytest.raises(ValueError):
        db.add_own_song(conn, 999, own())


def test_sound_and_unreadable_and_the_counts(lib):
    folder = lib.folder().id
    a, b, c, d = lib.add_files(folder, "A.mp3", "B.mp3", "C.mp3", "D.mp3")
    lib.own_song(a)
    lib.own_song(b)
    with lib.conn() as conn:
        db.set_sound(conn, a, "lossless", 22000, None)
        db.set_unreadable(conn, c, "the file is damaged")
        db.set_sound(conn, 999, "lossless", None, None)  # a row gone meanwhile: nothing
        counts = db.import_counts(conn)
        waiting = db.import_waiting(conn)
    assert lib.rows("SELECT status, cutoff_hz, import_state FROM files WHERE id = ?", a) == [("lossless", 22000, "done")]
    assert lib.rows("SELECT import_state, import_error FROM files WHERE id = ?", c) == [
        ("unreadable", "the file is damaged")]
    assert counts == {folder: db.ImportCounts(files=4, waiting=1, identified=1, unreadable=1)}
    assert [(r.file_id, r.state) for r in waiting] == [(c, "unreadable"), (d, "new")]


def test_a_missing_file_is_not_judged_by_the_import(lib):
    folder = lib.folder().id
    a, b = lib.add_files(folder, "A.mp3", "B.mp3")
    lib.own_song(a)
    lib.own_song(b)
    with lib.conn() as conn:
        assert [r.file_id for r in db.import_unjudged(conn)] == [a, b]
        lib.scan(ScanResult(missing=[a]))
        assert [r.file_id for r in db.import_unjudged(conn)] == [b]


def test_the_sound_of_a_file_with_no_song_yet_is_refused(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    with lib.conn() as conn, pytest.raises(ValueError):
        db.set_sound(conn, a, "lossless", 22000, None)
    assert lib.rows("SELECT status, import_state FROM files WHERE id = ?", a) == [(None, "new")]


def test_offline_and_unjudged_rows_arent_waiting(lib):
    folder = lib.folder().id
    other = lib.folder("/Volumes/Other/Music").id
    a, = lib.add_files(folder, "A.mp3")
    b, c = lib.add_files(other, "B.mp3", "C.mp3")
    lib.scan(ScanResult(offline=[folder], unjudged=[c]))
    with lib.conn() as conn:
        assert [r.file_id for r in db.import_waiting(conn)] == [b]
        assert db.import_counts(conn)[folder].waiting == 1  # counted, not offered


def test_import_left_counts_the_files_the_next_import_works_through(lib):
    folder = lib.folder().id
    other = lib.folder("/Volumes/Other/Music").id
    a, b, c = lib.add_files(folder, "A.mp3", "B.mp3", "C.mp3")
    lib.add_files(other, "D.mp3", "E.mp3")
    lib.own_song(a)  # identified: its sound check is still to come
    with lib.conn() as conn:
        db.set_unreadable(conn, b, "the file is damaged")
        assert db.import_left(conn) == 4  # a, c, d, e
    lib.own_song(c)
    with lib.conn() as conn:
        db.set_sound(conn, c, "lossless", 22000, None)
    lib.scan(ScanResult(offline=[other]))
    with lib.conn() as conn:
        assert db.import_left(conn) == 1  # a


# --- 1.5 watched folders ---

def test_a_folder_holding_import_folders_takes_them_over(lib):
    inner = lib.folder(f"{DRIVE}/Inner").id
    a, b = lib.add_files(inner, "A.mp3", "Deep/B.mp3")
    key = lib.own_song(a)
    before = lib.snap()["tracks"][key]
    added = lib.folder()
    assert added.merged == [f"{DRIVE}/Inner"]
    assert lib.rows("SELECT id, folder, path FROM files WHERE id IN (?, ?) ORDER BY id", a, b) == [
        (a, added.id, "Inner/A.mp3"), (b, added.id, "Inner/Deep/B.mp3")]
    assert lib.rows("SELECT id FROM watched_folders WHERE id = ?", inner) == []
    after = lib.snap()["tracks"][key]
    assert after == before  # the link, the absolute path and the import state stay


@pytest.mark.parametrize("where, reason", [
    (f"{DRIVE}/Sub", "watched"), (DRIVE, "already"), ("{library}/House", "music"), ("{music}", "music"),
    ("{music}/Other", "music"), ("{parent}", "holds_music"), ("/", "holds_music")])
def test_nested_folders_are_refused(lib, where, reason):
    lib.folder()
    path = where.format(library=lib.library, music=lib.library.parent, parent=lib.library.parent.parent)
    before = lib.rows("SELECT * FROM watched_folders")
    with lib.conn() as conn, pytest.raises(db.FolderRefused) as e:
        db.add_watched_folder(conn, Path(path), NOW)
    assert e.value.reason == reason
    assert lib.rows("SELECT * FROM watched_folders") == before


@pytest.mark.parametrize("where, reason", [
    (f"{DRIVE}/Sub/..", "already"), (f"{DRIVE}/Sub/../Sub/Deeper", "watched"), ("/VOLUMES/example/MUSIC", "already"),
    ("/Volumes/Example/MUSIC/Sub", "watched"), ("{library}/House/../..", "music"), ("{music_upper}/Other", "music"),
    ("{parent_upper}", "holds_music")])
def test_nesting_is_judged_on_the_resolved_path_ignoring_case(lib, where, reason):
    lib.folder()
    music = str(lib.library.parent)
    path = where.format(library=lib.library, music_upper=music.upper(), parent_upper=str(lib.library.parent.parent).upper())
    with lib.conn() as conn, pytest.raises(db.FolderRefused) as e:
        db.add_watched_folder(conn, Path(path), NOW)
    assert e.value.reason == reason


def test_a_folder_is_stored_resolved(lib, tmp_path):
    real = tmp_path / "Real Music"
    real.mkdir()
    (tmp_path / "Link").symlink_to(real)
    lib.folder(f"{DRIVE}/Sub/../Other")
    lib.folder(str(tmp_path / "Link"))
    assert lib.rows("SELECT path FROM watched_folders WHERE kind = 'import' ORDER BY id") == [
        (f"{DRIVE}/Other",), (str(real.resolve()),)]
    with lib.conn() as conn, pytest.raises(db.FolderRefused) as e:
        db.add_watched_folder(conn, real / "Inside", NOW)  # inside the folder the link names
    assert e.value.reason == "watched"


def test_a_relative_folder_is_refused(lib):
    with lib.conn() as conn, pytest.raises(ValueError):
        db.add_watched_folder(conn, Path("Music"), NOW)


def removal_setup(lib):
    """An import folder with: a playlist song whose only file is there (sp2), a playlist song gone from the
    playlists with its file there (sp3), an own song; and a Library song (sp1)."""
    folder = lib.folder().id
    a, b, c = lib.add_files(folder, "Wanted.aiff", "Old.aiff", "Own.mp3")
    lib.present.update({f"{DRIVE}/Wanted.aiff", f"{DRIVE}/Old.aiff"})
    state = lib.snap()
    state["tracks"]["sp2"] = entry("Example Artist", "Wanted", f"{DRIVE}/Wanted.aiff")
    state["tracks"]["sp3"] = entry("Example Artist", "Old", f"{DRIVE}/Old.aiff", in_playlists=False)
    lib.save(state)
    key = lib.own_song(c)
    return folder, (a, b, c), key


def test_removal_counts_the_playlist_songs_that_lose_their_only_file(lib):
    folder, _, _ = removal_setup(lib)
    with lib.conn() as conn:
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=3, redownload=1)
        with pytest.raises(ValueError):
            db.removal_counts(conn, 1)  # the Library folder


def test_removing_a_folder_drops_its_rows_and_own_songs_and_keeps_playlist_songs(lib):
    folder, (a, b, c), key = removal_setup(lib)
    other = lib.folder("/Volumes/Other/Music").id
    (d,) = lib.add_files(other, "Elsewhere.mp3")
    elsewhere = lib.own_song(d)
    sp1 = lib.snap()["tracks"]["sp1"]["file_id"]
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp9", key, "not_same", NOW)  # its own song goes
        db.set_decision(conn, "same_song", "sp8", elsewhere, "not_same", NOW)
        db.set_decision(conn, "keep_both", db.group_id([sp1, a]), "", "keep", NOW)  # one of its files goes
        db.set_decision(conn, "keep_both", db.group_id([sp1, d]), "", "keep", NOW)
        before = lib.generation()
        assert db.remove_watched_folder(conn, folder, date(2026, 10, 26)) == db.RemovalCounts(3, 1)
        assert db.decisions(conn) == {"same_song": [["sp8", elsewhere, "not_same"]],
                                      "keep_both": [db.group_id([sp1, d])]}
    assert lib.generation() == before + 1
    assert lib.rows("SELECT key, file_gone FROM songs ORDER BY id") == [
        ("sp1", None), ("sp2", "2026-10-26"), ("sp3", "2026-10-26"), (elsewhere, None)]
    assert lib.rows("SELECT COUNT(*) FROM files WHERE folder = ?", folder) == [(0,)]
    assert lib.rows("SELECT id FROM watched_folders WHERE id = ?", folder) == []
    tracks = lib.snap()["tracks"]
    assert tracks["sp2"]["path"] is None and tracks["sp1"]["path"] == IN_LIBRARY


def test_removing_a_folder_deletes_its_missing_rows_too_and_the_user_s_word_decides_the_songs(lib):
    """Issue 43 §3, D6: a row that waits as missing goes with the folder; a playlist song left with no file is marked
    for a download, an own song goes. Nothing waits for a folder nobody watches."""
    folder, (a, b, c), key = removal_setup(lib)
    lib.scan(ScanResult(missing=[a, b, c]))
    assert lib.rows("SELECT COUNT(*) FROM files WHERE missing_since IS NOT NULL") == [(3,)]
    with lib.conn() as conn:
        assert db.remove_watched_folder(conn, folder, date(2026, 10, 26)) == db.RemovalCounts(3, 1)
    assert lib.rows("SELECT COUNT(*) FROM files WHERE folder = ?", folder) == [(0,)]
    assert lib.rows("SELECT key, file_gone FROM songs ORDER BY id") == [
        ("sp1", None), ("sp2", "2026-10-26"), ("sp3", "2026-10-26")]
    assert lib.rows("SELECT COUNT(*) FROM songs WHERE key = ?", key) == [(0,)]


def link(lib, key, alias="sp9"):
    """What a "Yes, same song" answer leaves: the own song keeps its key, takes the playlist token as an alias and is in
    a playlist."""
    with lib.conn() as conn:
        conn.execute("UPDATE songs SET in_playlists = 1 WHERE key = ?", (key,))
        conn.execute("INSERT INTO song_ids (service, id, song) SELECT ?, ?, id FROM songs WHERE key = ?",
                     (*db.split_token(alias), key))


def test_removing_a_folder_counts_a_linked_own_song_as_a_redownload_and_gives_it_back_its_playlist_key(lib):
    folder, _, key = removal_setup(lib)
    link(lib, key)
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp9", key, "same", NOW)
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=3, redownload=2)
        assert db.remove_watched_folder(conn, folder, date(2026, 10, 26)) == db.RemovalCounts(3, 2)
        assert db.decisions(conn)["same_song"] == []  # it names an own song that has no key any more
    # as if it had never been linked: the playlist song's key, no trace of the own key
    assert lib.rows("SELECT key, file_gone, in_playlists FROM songs WHERE key IN (?, 'sp9')", key) == [
        ("sp9", "2026-10-26", 1)]
    assert lib.rows("SELECT service, id FROM song_ids WHERE service = 'local' OR id = ?", key) == []
    tracks = lib.snap()["tracks"]
    assert not any(k.startswith("local:") for k in tracks) and tracks["sp9"]["aliases"] == []
    assert (tracks["sp9"]["artist"], tracks["sp9"]["title"]) == ("Example Artist", "Own Track")


def test_superseding_the_only_file_of_a_linked_own_song_keeps_the_song(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    key = lib.own_song(a)
    link(lib, key)
    op = {"do": "supersede", "ref": a, "heir": None}
    with lib.conn() as conn:
        db.add_pending(conn, op)
        db.finish_file_op(conn, op)
    assert lib.rows("SELECT id FROM files WHERE id = ?", a) == []
    assert lib.rows("SELECT key FROM songs WHERE key = ?", key) == [(key,)]


def test_a_scan_that_loses_the_file_of_a_linked_own_song_makes_it_wait(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    key = lib.own_song(a)
    link(lib, key)
    lib.scan(ScanResult(missing=[a]))
    assert lib.rows("SELECT key, file_gone FROM songs WHERE key = ?", key) == [(key, None)]
    assert lib.rows("SELECT path, missing_since FROM files WHERE id = ?", a) == [("A.mp3", "2026-10-25T12:00:00")]
    e = lib.snap()["tracks"][key]
    assert (e["path"], e["missing_since"], e.get("file_gone")) == (f"{DRIVE}/A.mp3", "2026-10-25T12:00:00", None)
    assert e["file_id"] == a and f"{DRIVE}/A.mp3" not in lib.snap()["files"]  # a missing file isn't a file there


def test_the_library_folder_is_never_removed(lib):
    with lib.conn() as conn:
        for folder in (1, 42):
            with pytest.raises(ValueError):
                db.remove_watched_folder(conn, folder, date(2026, 10, 26))
    assert lib.rows("SELECT id FROM watched_folders") == [(1,)]


# --- 1.6 decisions and duplicates ---

def test_decisions_are_validated_replaced_and_in_the_snapshot(lib):
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp2", "local:1", "same", NOW)
        db.set_decision(conn, "same_song", "sp2", "local:1", "not_same", LATER)
        db.set_decision(conn, "keep_both", "dup:3-4", "", "keep", NOW)
        for bad in (("same_song", "sp2", "local:1", "keep"), ("keep_both", "dup:3-4", "x", "keep"),
                    ("keep_both", "sp2", "", "keep"), ("other", "a", "b", "same")):
            with pytest.raises(ValueError):
                db.set_decision(conn, *bad, NOW)
    assert lib.snap()["decisions"] == {"same_song": [["sp2", "local:1", "not_same"]], "keep_both": ["dup:3-4"]}
    assert lib.rows("SELECT at FROM decisions WHERE kind = 'same_song'") == [("2026-10-26T09:00:00",)]


def test_three_files_with_one_key_are_one_group_until_decided(lib):
    folder = lib.folder().id
    ids = lib.add_files(folder, "A.mp3", "B.mp3", "C.mp3", key="key-same")
    lib.add_files(folder, "Other.mp3")
    with lib.conn() as conn:
        groups = db.duplicate_groups(conn)
        assert groups == [db.DuplicateGroup("dup:" + "-".join(map(str, ids)), "same_audio", tuple(ids))]
        db.set_decision(conn, "keep_both", groups[0].id, "", "keep", NOW)
        assert db.duplicate_groups(conn) == []
    lib.scan(ScanResult(copies=[SeenFile(folder, "D.mp3", 100, 1000, "key-same")]))
    with lib.conn() as conn:
        (group,) = db.duplicate_groups(conn)  # a new copy: another group, asked again
    assert group.file_ids == (*ids, lib.file_id(folder, "D.mp3"))


def test_offline_unjudged_missing_and_ambiguous_files_are_left_out(lib):
    folder = lib.folder().id
    other = lib.folder("/Volumes/Other/Music").id
    a, b = lib.add_files(folder, "A.mp3", "B.mp3", key="key-one")
    (c,) = lib.add_files(other, "C.mp3", key="key-one")
    lib.add_files(folder, "D.mp3", "E.mp3", key="key-two")
    d, e = lib.file_id(folder, "D.mp3"), lib.file_id(folder, "E.mp3")
    lib.own_song(b)
    lib.scan(ScanResult(offline=[other], unjudged=[a], ambiguous=[(d, [f"{DRIVE}/X.mp3"])]))
    with lib.conn() as conn:
        assert db.duplicate_groups(conn) == []
    lib.scan(ScanResult(ambiguous=[(d, [f"{DRIVE}/X.mp3"])]))  # back online, nothing unjudged
    with lib.conn() as conn:
        assert [g.file_ids for g in db.duplicate_groups(conn)] == [(a, b, c)]
        lib.scan(ScanResult(missing=[b]))  # its file wasn't found: not a file there, so no copy of the others
        assert [g.file_ids for g in db.duplicate_groups(conn)] == [(a, c)]
        gid = db.group_id([a, b, c])
        assert [f.usable for f in db.group_files(conn, gid)] == [True, False, True]


def test_group_files_show_each_file_of_a_group(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.aiff", key=f"key-{IN_LIBRARY}")
    key = lib.own_song(a)
    sp1 = lib.snap()["tracks"]["sp1"]["file_id"]
    with lib.conn() as conn:
        (group,) = db.duplicate_groups(conn)
        files = db.group_files(conn, group.id)
        with pytest.raises(ValueError):
            db.group_files(conn, "dup:x")
        assert [f.file_id for f in db.group_files(conn, f"dup:{a}-999")] == [a]
    assert files == [
        db.DupFile(sp1, "sp1", IN_LIBRARY, "lossless", 22000, "flac 16/44.1", True, True),
        db.DupFile(a, key, f"{DRIVE}/A.aiff", "not_lossless", None, "mp3", True, False, checked=False)]  # not judged yet


@pytest.mark.parametrize("import_state,checked", [
    (None, True), ("done", True),                                 # a download (no import) and a judged import
    ("new", False), ("identified", False), ("unreadable", False)])  # only the codec's guess: no cutoff to rank by
def test_a_duplicate_file_says_whether_its_sound_is_judged(lib, import_state, checked):
    sp1 = lib.snap()["tracks"]["sp1"]["file_id"]
    with lib.conn() as conn:
        conn.execute("UPDATE files SET import_state = ? WHERE id = ?", (import_state, sp1))
        assert [f.checked for f in db.group_files(conn, f"dup:{sp1}-999")] == [checked]


# --- 1.7 scan and save ---

def test_a_linked_id_in_gone_is_marked_missing_and_nothing_is_deleted(lib):
    """The scanner never sends one; apply_scan defends the rule anyway: a scan deletes no song, no answer, no row of
    a song (issue 43)."""
    folder, (a, b, c), key = removal_setup(lib)
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp9", key, "not_same", NOW)
    lib.scan(ScanResult(gone=[a, c]), LATER)
    assert lib.rows("SELECT key, file_gone FROM songs ORDER BY id") == [
        ("sp1", None), ("sp2", None), ("sp3", None), (key, None)]
    assert lib.rows("SELECT id, missing_since FROM files WHERE id IN (?, ?, ?) ORDER BY id", a, b, c) == [
        (a, "2026-10-26T09:00:00"), (b, None), (c, "2026-10-26T09:00:00")]
    assert len(lib.rows("SELECT * FROM decisions")) == 1


def test_a_gone_row_of_nobodys_file_is_deleted_with_the_keep_both_answer_naming_it(lib):
    folder = lib.folder().id
    a, b = lib.add_files(folder, "A.mp3", "B.mp3", key="key-one")
    with lib.conn() as conn:
        db.set_decision(conn, "keep_both", db.group_id([a, b]), "", "keep", NOW)
    lib.scan(ScanResult(gone=[a]), LATER)
    assert lib.rows("SELECT id FROM files WHERE folder = ? ORDER BY id", folder) == [(b,)]
    assert lib.rows("SELECT * FROM decisions") == []


def test_a_missing_mark_keeps_the_first_scans_date_and_a_back_row_loses_it_and_its_download_again(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    key = lib.own_song(a)
    link(lib, key)
    lib.scan(ScanResult(missing=[a]), NOW)
    lib.scan(ScanResult(missing=[a]), LATER)  # still missing: the date stays the first scan's
    assert lib.rows("SELECT missing_since FROM files WHERE id = ?", a) == [("2026-10-25T12:00:00",)]
    with lib.conn() as conn:  # Download again, asked by the user and not done yet
        conn.execute("UPDATE songs SET file_gone = '2026-10-26' WHERE key = ?", (key,))
    lib.scan(ScanResult(back=[a], unchanged=1), LATER)
    assert lib.rows("SELECT missing_since FROM files WHERE id = ?", a) == [(None,)]
    assert lib.rows("SELECT file_gone FROM songs WHERE key = ?", key) == [(None,)]


def test_a_scan_marks_a_missing_row_missing_even_when_it_was_held(lib):
    """A v1.2.1 row left held = 1 for a missing file: the first scan of schema 11 sorts it."""
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    lib.own_song(a)
    with lib.conn() as conn:
        conn.execute("UPDATE files SET held = 1 WHERE id = ?", (a,))
    lib.scan(ScanResult(missing=[a]), LATER)
    assert lib.rows("SELECT held, missing_since FROM files WHERE id = ?", a) == [(0, "2026-10-26T09:00:00")]


def test_a_merge_through_save_keeps_placed_by_import(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "Track.aiff")
    path = f"{DRIVE}/Track.aiff"
    lib.present.add(path)
    key = lib.own_song(a)
    with lib.conn() as conn:
        db.set_sound(conn, a, "lossless", 22000, None)
    state = lib.snap()
    state["tracks"]["sp2"] = entry("Example Artist", "Track")
    lib.save(state)
    state = lib.snap()
    o = state["tracks"].pop(key)  # rule 2's merge: the playlist song takes the own song's file
    state["tracks"]["sp2"].update({k: o[k] for k in db.FILE_FIELDS})
    lib.save(state)
    assert lib.rows("SELECT s.key, f.placed_by, f.import_state, f.status FROM files f JOIN songs s ON s.id = f.song "
                    "WHERE f.id = ?", a) == [("sp2", "import", "done", "lossless")]
    assert lib.rows("SELECT key FROM songs WHERE key = ?", key) == []


def test_a_save_that_places_a_file_at_a_missing_rows_place_clears_the_mark(lib):
    """A redownload's placed file takes over the song's own row (Download again, issue 43): the file is there."""
    sp1 = lib.snap()["tracks"]["sp1"]["file_id"]
    lib.scan(ScanResult(missing=[sp1]))
    assert lib.rows("SELECT missing_since FROM files WHERE id = ?", sp1) == [("2026-10-25T12:00:00",)]
    state = lib.snap()
    assert state["tracks"]["sp1"]["missing_since"] == "2026-10-25T12:00:00" and IN_LIBRARY not in state["files"]
    state["tracks"]["sp1"]["status"] = "not_lossless"  # same place, another download's quality
    lib.save(state)
    assert lib.rows("SELECT missing_since, status FROM files WHERE id = ?", sp1) == [(None, "not_lossless")]
    assert IN_LIBRARY in lib.snap()["files"]
    lib.scan(ScanResult(missing=[sp1]), LATER)
    new = "Library/House/Example Artist - Kept (new).aiff"
    lib.present.add(new)
    state = lib.snap()
    state["tracks"]["sp1"]["path"] = new  # the download is placed under another name: the same row moves
    lib.save(state)
    assert lib.rows("SELECT id, path, missing_since FROM files WHERE song IS NOT NULL AND id = ?", sp1) == [
        (sp1, "House/Example Artist - Kept (new).aiff", None)]


def test_a_save_drops_the_answers_naming_what_it_removed(lib):
    folder = lib.folder().id
    a, b = lib.add_files(folder, "Track.aiff", "Copy.aiff")
    path = f"{DRIVE}/Track.aiff"
    lib.present.add(path)
    key, other = lib.own_song(a), lib.own_song(b)
    state = lib.snap()
    state["tracks"]["sp2"] = entry("Example Artist", "Track")
    lib.save(state)
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp2", key, "same", NOW)
        db.set_decision(conn, "same_song", "sp3", other, "not_same", NOW)
        db.set_decision(conn, "keep_both", db.group_id([a, b]), "", "keep", NOW)
    state = lib.snap()
    o = state["tracks"].pop(key)  # the merge: the own song goes
    state["tracks"]["sp2"].update({k: o[k] for k in db.FILE_FIELDS})
    state["tracks"].pop(other)  # an own song whose file is gone from disk: its row goes too
    lib.save(state)
    assert lib.rows("SELECT id FROM files WHERE id = ?", b) == []
    assert lib.snap()["decisions"] == {"same_song": [], "keep_both": []}


# --- 1.8 the file journal ---

def library_moves(lib, n):
    """`n` Library songs with files, and a tidy batch planning one move per file (House -> Techno)."""
    state = lib.snap()
    for i in range(n):
        p = f"Library/House/Example Artist - Move {i}.aiff"
        lib.present.add(p)
        state["tracks"][f"m{i}"] = entry("Example Artist", f"Move {i}", p)
    lib.save(state)
    tracks = lib.snap()["tracks"]
    moves = [PlannedMove("file", tracks[f"m{i}"]["file_id"], f"Example Artist - Move {i}",
                         tracks[f"m{i}"]["path"], tracks[f"m{i}"]["path"].replace("House", "Techno"),
                         None, "app", "user") for i in range(n)]
    with lib.conn() as conn:
        batch = db.start_batch(conn, started_by="tidy", about=None, undoes=None, moves=moves, now=NOW)
        return [m.id for m in db.batch_moves(conn, batch)]


def test_pending_ops_get_an_id_and_are_dropped_by_it(lib):
    op = {"do": "supersede", "ref": 1}
    with lib.conn() as conn:
        op_id = db.add_pending(conn, op)
        assert op["op_id"] == op_id and len(op_id) == 32
        assert db.add_pending(conn, {"do": "supersede", "ref": 2, "op_id": "fixed"}) == "fixed"
        assert lib.snap()["pending"] == [op, {"do": "supersede", "ref": 2, "op_id": "fixed"}]
        db.drop_pending(conn, op_id)
    assert lib.snap()["pending"] == [{"do": "supersede", "ref": 2, "op_id": "fixed"}]
    assert lib.generation() == 3


def test_a_tidy_move_finishes_exactly_as_finish_move(lib):
    first, second = library_moves(lib, 2)
    with lib.conn() as conn:
        generation = lib.generation()
        db.finish_move(conn, first)
        assert lib.generation() == generation + 1
        db.finish_move(conn, first)  # done already: nothing written
        assert lib.generation() == generation + 1
        op = {"do": "tidy_move", "ref": second}
        db.add_pending(conn, op)
        db.finish_file_op(conn, op)
        rows = {m.id: m for m in db.batch_moves(conn, db.open_batches(conn)[0])}
    assert rows[first].state == rows[second].state == "done"
    assert lib.rows("SELECT path, placed_by FROM files WHERE path LIKE 'Techno/%' ORDER BY path") == [
        ("Techno/Example Artist - Move 0.aiff", "user"), ("Techno/Example Artist - Move 1.aiff", "user")]
    assert lib.snap()["pending"] == []


def test_a_failing_file_op_leaves_pending_and_rows_as_they_were(lib):
    (move,) = library_moves(lib, 1)
    state = lib.snap()  # another song's linked file sits where the move goes
    target = "Library/Techno/Example Artist - Move 0.aiff"
    lib.present.add(target)
    state["tracks"]["sp7"] = entry("Example Artist", "In The Way", target)
    lib.save(state)
    before = {t: lib.rows(f"SELECT * FROM {t} ORDER BY rowid") for t in ("files", "songs", "moves", "pending")}
    op = {"do": "tidy_move", "ref": move}
    with lib.conn() as conn:
        db.add_pending(conn, op)
        pending = lib.rows("SELECT * FROM pending")
        generation = lib.generation()
        with pytest.raises(sqlite3.IntegrityError):
            db.finish_file_op(conn, op)
        with pytest.raises(ValueError):
            db.finish_file_op(conn, {"do": "rename", "ref": move, "op_id": op["op_id"]})
    assert lib.rows("SELECT * FROM pending") == pending and lib.generation() == generation
    assert {t: lib.rows(f"SELECT * FROM {t} ORDER BY rowid") for t in ("files", "songs", "moves")} == {
        t: before[t] for t in ("files", "songs", "moves")}


def test_supersede_without_heir_drops_the_row_and_an_own_song_left_with_none(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    key = lib.own_song(a)
    op = {"do": "supersede", "ref": a, "heir": None}
    with lib.conn() as conn:
        db.add_pending(conn, op)
        db.finish_file_op(conn, op)
    assert lib.rows("SELECT id FROM files WHERE id = ?", a) == []
    assert lib.rows("SELECT key FROM songs WHERE key = ?", key) == []
    assert lib.snap()["pending"] == []


def test_supersede_with_an_heir_hands_the_playlist_song_to_the_other_file(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "Better.aiff", key=f"key-{IN_LIBRARY}")
    key = lib.own_song(a)
    sp1 = lib.snap()["tracks"]["sp1"]["file_id"]
    bad = {"do": "supersede", "ref": sp1, "heir": sp1 + 1000}
    op = {"do": "supersede", "ref": sp1, "heir": a}
    with lib.conn() as conn:
        db.add_pending(conn, bad)
        with pytest.raises(ValueError):
            db.finish_file_op(conn, bad)
        db.drop_pending(conn, bad["op_id"])
        db.add_pending(conn, op)
        db.finish_file_op(conn, op)
    tracks = lib.snap()["tracks"]
    assert key not in tracks
    assert (tracks["sp1"]["path"], tracks["sp1"]["file_id"], tracks["sp1"]["placed_by"]) == (
        f"{DRIVE}/Better.aiff", a, "import")
    assert lib.rows("SELECT id FROM files WHERE id = ?", sp1) == []


def test_a_snapshot_from_before_a_journal_write_isnt_saved(lib):
    state = lib.snap()
    with lib.conn() as conn:
        db.add_pending(conn, {"do": "supersede", "ref": 1})
    state["never"] = {"sp9": {"artist": "Z"}}
    with pytest.raises(StateError):
        lib.save(state)


def test_finish_move_keeps_a_current_writer_saving_and_a_stale_one_stale(lib):
    first, second = library_moves(lib, 2)
    current, stale = lib.snap(), lib.snap()
    with lib.conn() as conn:
        db.finish_move(conn, first, state=current)
        assert current["generation"] == lib.generation()
        db.finish_move(conn, second, state=stale)  # stale since the first move
    assert stale["generation"] == lib.generation() - 2
    with pytest.raises(StateError):
        lib.save(stale)


def test_the_librarys_own_waiting_and_unreadable_files_are_counted_like_an_import_folders(lib):
    folder = lib.folder().id
    lib.add_files(folder, "A.mp3")
    lib.scan(ScanResult(new=[SeenFile(1, "House/New.aiff", 1, 1, "key-new"), SeenFile(1, "House/Bad.aiff", 1, 1, "key-bad")]))
    with lib.conn() as conn:  # files that came into Library/ before the import finished them
        conn.execute("UPDATE files SET import_state = 'new' WHERE path = 'House/New.aiff'")
        conn.execute("UPDATE files SET import_state = 'unreadable', import_error = 'the file is damaged' "
                     "WHERE path = 'House/Bad.aiff'")
        counts = db.library_counts(conn)
        library_root = Path(conn.execute("SELECT path FROM watched_folders WHERE kind = 'library'").fetchone()[0])
        assert db.import_unreadable(conn, "library") == [(library_root / "House/Bad.aiff", "the file is damaged")]
        assert db.import_unreadable(conn) == []  # the import folders' list is its own
        assert 1 not in db.import_counts(conn)
    assert counts == db.ImportCounts(files=3, waiting=1, identified=0, unreadable=1)


def test_removal_counts_a_playlist_song_that_waits_for_a_link_to_a_file_in_the_folder(lib):
    folder, _, key = removal_setup(lib)
    (f,) = lib.add_files(folder, "Other.mp3")
    other = lib.own_song(f, own(title="Other"))
    state = lib.snap()
    state["tracks"]["sp4"] = entry("Example Artist", "Other", duration_ms=200000)  # a certain match, not linked yet
    state["tracks"]["sp5"] = entry("Somebody Else", "Other", duration_ms=200000)  # only plausible: not counted
    lib.save(state)
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp9", key, "same", NOW)  # answered Yes; sp9 is not stored yet
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=4, redownload=3)  # sp2, sp9, sp4
        db.set_decision(conn, "same_song", "sp4", other, "not_same", NOW)
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=4, redownload=2)
        assert db.remove_watched_folder(conn, folder, date(2026, 10, 26)) == db.RemovalCounts(4, 2)


def record_read(lib, *tracks, playlist="p1"):
    """The last read of one playlist as library.db keeps it: (token, artist, title, duration_ms) per track."""
    with lib.conn() as conn:
        conn.execute("INSERT INTO playlist_reads (playlist, service, read_at) VALUES (?, 'spotify', ?)",
                     (playlist, NOW.isoformat()))
        conn.executemany("INSERT INTO playlist_tracks (playlist, position, token, artist, title, duration_ms) "
                         "VALUES (?, ?, ?, ?, ?, ?)", [(playlist, i, *t) for i, t in enumerate(tracks, 1)])


def test_removal_counts_a_playlist_track_that_only_the_last_read_has(lib):
    """The plan links an own song to a track of the read that no song stores yet; removing the folder takes the file
    from it, so it downloads: counted from the recorded read, not only from stored songs."""
    folder, _, _ = removal_setup(lib)
    (f,) = lib.add_files(folder, "Other.mp3")
    lib.own_song(f, own(title="Other"))
    with lib.conn() as conn:
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=4, redownload=1)  # sp2 only
    record_read(lib, ("sp7", "Example Artist", "Other", 200000), ("sp8", "Somebody Else", "Other", 200000))
    with lib.conn() as conn:
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=4, redownload=2)  # sp2, sp7 (sp8 only plausible)
        db.set_decision(conn, "same_song", "sp7", lib.rows("SELECT key FROM songs WHERE title = 'Other'")[0][0],
                        "not_same", NOW)
        assert db.removal_counts(conn, folder) == db.RemovalCounts(files=4, redownload=1)


def test_removal_does_not_count_a_yes_answer_for_a_track_that_left_every_playlist(lib):
    folder, _, key = removal_setup(lib)
    with lib.conn() as conn:
        db.set_decision(conn, "same_song", "sp9", key, "same", NOW)  # sp9 is stored nowhere
        assert db.removal_counts(conn, folder).redownload == 2  # no read recorded yet: the answer counts
    record_read(lib, ("sp4", "Somebody", "Else Entirely", 180000))  # the playlists were read; sp9 is not in them
    with lib.conn() as conn:
        assert db.removal_counts(conn, folder).redownload == 1  # sp2 only
    record_read(lib, ("sp9", "Example Artist", "Own Track", 200000), playlist="p2")
    with lib.conn() as conn:
        assert db.removal_counts(conn, folder).redownload == 2


def test_a_song_rekeyed_by_a_removal_gets_the_playlists_name_back(lib):
    folder, _, key = removal_setup(lib)
    link(lib, key)  # the playlist song sp9 took the own song's key and its tag name
    record_read(lib, ("sp9", "Playlist Artist", "Playlist Title", 200000))
    with lib.conn() as conn:
        db.remove_watched_folder(conn, folder, date(2026, 10, 26))
    assert lib.rows("SELECT key, artist, title FROM songs WHERE key = 'sp9'") == [
        ("sp9", "Playlist Artist", "Playlist Title")]


def test_a_file_the_drive_lists_but_cannot_open_is_listed_as_unreadable_in_an_import_folder_and_in_the_library(lib):
    folder = lib.folder().id
    scan = ScanResult(unopenable=[(folder, "Example Artist - Broken.wav"), (1, "House/Broken.aiff")])
    lib.scan(scan)
    with lib.conn() as conn:
        assert db.import_unreadable(conn) == [
            (Path(DRIVE) / "Example Artist - Broken.wav", "The drive lists this file, but it can't be opened.")]
        [(path, reason)] = db.import_unreadable(conn, "library")  # Library/ the same (issue 51 D12)
        assert path.name == "Broken.aiff" and reason == "The drive lists this file, but it can't be opened."
        assert db.import_left(conn) == 0 and db.import_counts(conn)[folder].unreadable == 1
        assert [r.file_id for r in db.import_waiting(conn)] == [lib.file_id(folder, "Example Artist - Broken.wav"),
                                                                lib.file_id(1, "House/Broken.aiff")]
    assert lib.rows("SELECT song, size, content_key, placed_by FROM files WHERE folder = ?", folder) == [
        (None, None, None, "import")]
    lib.scan(scan, LATER)  # the next scan lists it again: still one row each
    assert len(lib.rows("SELECT id FROM files WHERE folder = ?", folder)) == 1
    assert len(lib.rows("SELECT id FROM files WHERE path = 'House/Broken.aiff'")) == 1


def test_a_row_the_import_already_knows_keeps_its_own_state_when_its_entry_cannot_be_opened(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    lib.own_song(a)
    lib.scan(ScanResult(unopenable=[(folder, "A.mp3")]), LATER)
    assert lib.rows("SELECT import_state, import_error FROM files WHERE id = ?", a) == [("identified", None)]


# --- issue 33 stage D: the file's own facts (schema 8) ---

FLAC = FileAudio("flac", 96000, 24, 2100)


def facts_rows(lib, file_id):
    return lib.rows("SELECT file_codec, file_rate, file_bits, file_kbps FROM files WHERE id = ?", file_id)[0]


def test_an_own_song_made_with_audio_facts_stores_them_and_the_snapshot_shows_them_read_only(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.flac")
    key = lib.own_song(a, OwnFacts("X", "Y", None, None, 1000, "flac", "lossless", FLAC))
    assert facts_rows(lib, a) == ("flac", 96000, 24, 2100)
    e = lib.snap()["tracks"][key]
    assert (e["file_codec"], e["file_rate"], e["file_bits"], e["file_kbps"]) == ("flac", 96000, 24, 2100)
    assert lib.save({**lib.snap(), "tracks": {**lib.snap()["tracks"], key: {**e, "file_codec": "mp3"}}}) == 0
    assert facts_rows(lib, a) == ("flac", 96000, 24, 2100)  # a save never writes them
    assert lib.snap()["tracks"]["sp1"]["file_codec"] is None  # a download has none


def test_files_without_facts_lists_only_own_online_files_with_a_song_and_no_codec(lib):
    folder = lib.folder().id
    other = lib.folder("/Volumes/Other/Music").id
    a, b, c, d = lib.add_files(folder, "A.mp3", "B.flac", "C.wav", "D.wav")
    (e,) = lib.add_files(other, "E.mp3")
    for f in (a, b, c, e):
        lib.own_song(f)  # D has no song: the import's first pass hasn't read it
    with lib.conn() as conn:
        db.set_file_facts(conn, b, FLAC)
        lib.scan(ScanResult(unjudged=[c], offline=[other]))
        assert db.files_without_facts(conn) == [(a, Path(DRIVE) / "A.mp3")]  # b filled, c unjudged, d no song, e offline
        assert db.facts_missing(conn) == 1
        lib.scan(ScanResult(missing=[a], unjudged=[c], offline=[other]))  # its file wasn't found: nothing to read
        assert db.files_without_facts(conn) == [] and db.facts_missing(conn) == 0
        lib.scan(ScanResult(back=[a], unchanged=3))  # found again, and the others are released
        assert [f for f, _ in db.files_without_facts(conn)] == [a, c, e]
        # a download's row (sp1, source qobuz) is never listed
        download = conn.execute("SELECT id FROM files WHERE source = 'qobuz'").fetchone()[0]
        assert download not in [f for f, _ in db.files_without_facts(conn)]


def listed(lib):
    with lib.conn() as conn:
        return [f for f, _ in db.files_without_facts(conn)], db.facts_missing(conn)


def test_a_failed_probe_mark_leaves_the_file_out_until_its_size_or_mtime_changes(lib):
    folder = lib.folder().id
    a, b = lib.add_files(folder, "A.mp3", "B.mp3")
    lib.own_song(a)
    lib.own_song(b)
    with lib.conn() as conn:
        assert db.set_facts_failed(conn, a) == 1
    assert lib.rows("SELECT facts_failed FROM files WHERE id = ?", a)[0][0] == "100:1000"  # the size and mtime it had
    assert listed(lib) == ([b], 1)  # a is not tried again, b is
    lib.scan(ScanResult(retagged=[(a, SeenFile(folder, "A.mp3", 100, 1000, f"key-{folder}-A.mp3"))]), LATER)
    assert listed(lib) == ([b], 1)  # seen again, nothing changed
    lib.scan(ScanResult(retagged=[(a, SeenFile(folder, "A.mp3", 100, 2000, f"key-{folder}-A.mp3"))]), LATER)
    assert listed(lib) == ([a, b], 2)  # a new mtime: tried again
    with lib.conn() as conn:
        db.set_facts_failed(conn, a)
    lib.scan(ScanResult(retagged=[(a, SeenFile(folder, "A.mp3", 101, 2000, f"key-{folder}-A.mp3"))]), LATER)
    assert listed(lib) == ([a, b], 2)  # a new size: tried again


def test_a_scan_that_finds_other_audio_clears_the_failed_probe_mark_even_at_the_same_size_and_mtime(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    lib.own_song(a)
    with lib.conn() as conn:
        db.set_facts_failed(conn, a)
    assert listed(lib) == ([], 0)
    lib.scan(ScanResult(replaced=[(a, SeenFile(folder, "A.mp3", 100, 1000, "other-key"))]), LATER)
    assert lib.rows("SELECT facts_failed FROM files WHERE id = ?", a)[0][0] is None
    assert listed(lib) == ([a], 1)


def test_storing_the_facts_clears_the_mark_and_a_row_without_size_or_mtime_is_not_marked(lib):
    folder = lib.folder().id
    a, b = lib.add_files(folder, "A.mp3", "B.mp3")
    lib.own_song(a)
    lib.own_song(b)
    with lib.conn() as conn:
        db.set_facts_failed(conn, a)
        db.set_file_facts(conn, a, FLAC)
        conn.execute("UPDATE files SET size = NULL WHERE id = ?", (b,))
        assert db.set_facts_failed(conn, b) == 0 and db.set_facts_failed(conn, 9999) == 0
    assert lib.rows("SELECT facts_failed FROM files WHERE id = ?", a)[0][0] is None
    assert facts_rows(lib, a) == ("flac", 96000, 24, 2100)
    assert listed(lib) == ([b], 1)


def test_set_file_facts_writes_the_four_columns_without_bumping_the_generation(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.mp3")
    lib.own_song(a)
    before = lib.generation()
    with lib.conn() as conn:
        assert db.set_file_facts(conn, a, FileAudio("mp3", 44100, None, 320)) == 1
        assert db.set_file_facts(conn, 9999, FLAC) == 0  # a row gone meanwhile is left alone
    assert facts_rows(lib, a) == ("mp3", 44100, None, 320)
    assert lib.generation() == before


def test_a_scan_that_finds_the_audio_replaced_clears_the_facts_but_a_retag_keeps_them(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.flac")
    lib.own_song(a, OwnFacts("X", "Y", None, None, 1000, "flac", "lossless", FLAC))
    lib.scan(ScanResult(retagged=[(a, SeenFile(folder, "A.flac", 101, 2000, f"key-{folder}-A.flac"))]), LATER)
    assert facts_rows(lib, a) == ("flac", 96000, 24, 2100)
    lib.scan(ScanResult(replaced=[(a, SeenFile(folder, "A.flac", 55, 3000, "other-key"))]), LATER)
    assert facts_rows(lib, a) == (None, None, None, None)
    with lib.conn() as conn:
        assert db.facts_missing(conn) == 1  # the fill reads the new audio next


def test_a_save_keeps_the_facts_of_an_unchanged_file_and_clears_those_of_new_audio(lib):
    folder = lib.folder().id
    (a,) = lib.add_files(folder, "A.flac", key="same")
    key = lib.own_song(a, OwnFacts("X", "Y", None, None, 1000, "flac", "lossless", FLAC))
    lib.present.add(f"{DRIVE}/A.flac")
    state = lib.snap()
    state["tracks"][key]["status"] = "lossless"  # a quality change under the same content key
    lib.save(state)
    assert facts_rows(lib, a) == ("flac", 96000, 24, 2100)
    lib.present.discard(f"{DRIVE}/A.flac")
    lib.present.add(f"{DRIVE}/A.flac")
    state = lib.snap()
    state["tracks"][key]["source_format"] = "pcm_s16be"
    with lib.conn() as conn:  # new audio under the same entry: the facts the file's key reports differ now
        db.save(conn, state, library=lib.library, facts=lambda path: db.FileFacts(7, 7, "new-key"), now=LATER,
                rekeyed=[f"{DRIVE}/A.flac"])
    assert facts_rows(lib, a) == (None, None, None, None)

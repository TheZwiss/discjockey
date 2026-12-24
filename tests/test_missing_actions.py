"""Issue 43 E3b, issue 51 G1a: the two actions for a song whose file is missing (`missing.download_again`,
`missing.dont_want`), their dry run (`missing.preview`) and the hub's `missing_files` job and `missing_files_preview`
read (plan §4.2-§4.4, §6.1). What forgetting does to the records is `tests/test_forget.py`'s."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from hub_helpers import entry, fake_spotify, make_api, make_root, refreshed, wait_job, write, write_state

from discjockey import db, forget, missing
from discjockey.hub import select, shapes
from discjockey.library import load_state

SINCE = "2026-11-12T09:30:00"
NOW = datetime(2026, 11, 18, 10, 0, 0)
PARKED_OLD = "Upgrades ready/Hard_Bounce/Old Artist - Old Song.aiff"
DECOY = "Library/Hard_Bounce/Decoy - Mine.aiff"


def song(title, artist, **kw):
    path = kw.pop("path", f"Library/Hard_Bounce/{artist} - {title}.aiff")
    return entry(artist=artist, title=title, duration_ms=180000, folder="Hard_Bounce", path=path, status="lossless",
                 source="qobuz", source_id="q9", source_format="flac", **kw)


def parked(rel):
    return {"file": rel, "source": "qobuz", "source_id": "q2", "source_format": "flac", "found": "2026-10-18",
            "alignment": {"result": "exact", "offset_samples": 0, "offset_ms": 0.0, "drift_ms": 0.0,
                          "text": "matches exactly"}}


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """t1 a playlist song with its file missing, t2 a playlist song with a parked better version (its lossy file
    missing), t4 a song no playlist lists any more with a parked version (Don't want it), t5 the same with none, t6 one whose
    parked record names a file of the user's, t7 a playlist song whose file is there. Their files are gone from disk
    where the row says missing."""
    fake_spotify(monkeypatch)
    paths = make_root(tmp_path, upgrade=True)
    st = load_state(paths)
    st["tracks"]["t4"] = song("Old Song", "Old Artist", in_playlists=False, upgrade=parked(PARKED_OLD))
    st["tracks"]["t5"] = song("Plain Song", "Plain Artist", in_playlists=False)
    st["tracks"]["t6"] = song("Odd Song", "Odd Artist", in_playlists=False, upgrade=parked(DECOY))
    st["tracks"]["t7"] = song("Here Song", "Here Artist")
    for key in ("t4", "t5", "t6", "t7"):
        write(paths, st["tracks"][key]["path"], b"audio " + key.encode())
    write(paths, PARKED_OLD, b"parked old")
    write(paths, DECOY, b"the user's own file")
    write_state(paths, st)
    gone = [st["tracks"][k]["path"] for k in ("t1", "t2", "t4", "t5", "t6")]
    with db.connect(paths.db_file) as conn:
        for rel in gone:
            conn.execute("UPDATE files SET missing_since = ? WHERE path = ?", (SINCE, rel.removeprefix("Library/")))
        conn.commit()
    for rel in gone:
        (paths.root / rel).unlink()
    api, rec = make_api(paths)
    return api, rec, paths


def tree(paths):
    return sorted(p.relative_to(paths.root).as_posix() for p in paths.root.rglob("*")
                  if p.is_file() and ".discjockey" not in p.parts and ".support" not in p.parts)


def entries(paths):
    return load_state(paths)["tracks"]


def log(paths):
    return [json.loads(line) for line in paths.operations_log.read_text().splitlines()]


def rows(paths):
    """The file rows songs keep (the scan indexes a file nobody's song has, like the decoy, as an unlinked row)."""
    with db.connect(paths.db_file, read_only=True) as conn:
        return conn.execute("SELECT id, song, path, missing_since FROM files WHERE song IS NOT NULL ORDER BY id").fetchall()


# --- Download again (plan §4.2) ---

def test_download_again_sets_file_gone_and_nothing_else(lib):
    api, rec, paths = lib
    before, files, kept = entries(paths), rows(paths), tree(paths)
    f = wait_job(api, rec, api.missing_files(["t1", "t2"], "download_again"))
    assert f.ok and f.kind == "missing_files"
    assert f.result["action"] == "download_again" and f.result["done"] == ["t1", "t2"] and f.result["skipped"] == []
    assert [(r["state"], r["reason"]) for r in f.result["results"]] == [("done", None)] * 2
    assert f.result["results"][0]["words"] == "Downloads again at your next sync"
    assert f.result["results"][1]["words"].startswith("Gets the better version already waiting for it")
    assert f.result["words"] == "1 song downloads again and 1 gets the better version already waiting for it, at your next sync."
    after = entries(paths)
    for key in ("t1", "t2"):
        assert after[key]["file_gone"] == api._svc.now().date().isoformat()
        assert {k: v for k, v in after[key].items() if k != "file_gone"} == \
               {k: v for k, v in before[key].items() if k != "file_gone"}
    assert after["t2"]["upgrade"] == before["t2"]["upgrade"]                    # the parked upgrade stays
    assert rows(paths) == files and tree(paths) == kept                          # the row and every file stay
    for key in ("t3", "t4", "t5", "t6", "t7"):
        assert not after[key].get("file_gone")


def test_download_again_logs_each_song_and_uses_the_hub_clock(lib):
    api, rec, paths = lib
    day = api._svc.now().date().isoformat()
    wait_job(api, rec, api.missing_files(["t1"], "download_again"))
    assert entries(paths)["t1"]["file_gone"] == day
    line = log(paths)[-1]
    assert (line["track_id"], line["operation"], line["result"]) == ("t1", "download again", "done")
    assert line["message"] == "Downloads again at your next sync"


@pytest.mark.parametrize("key,action,reason", [
    ("t7", "download_again", "not_missing"),             # its file is there
    ("t3", "download_again", "not_missing"),             # no file row at all
    ("nope", "download_again", "not_missing"),           # no such song
    ("t4", "download_again", "wrong_action"),            # a song no playlist lists gets Don't want it
])
def test_a_song_the_action_does_not_fit_is_skipped_with_its_reason_not_switched(lib, key, action, reason):
    api, rec, paths = lib
    before = entries(paths)
    f = wait_job(api, rec, api.missing_files([key, "t1"], action))
    skipped = next(r for r in f.result["results"] if r["track_id"] == key)
    assert (skipped["state"], skipped["reason"]) == ("skipped", reason)
    assert skipped["words"] == missing.reason_words(reason, action, before.get(key, {}))
    assert f.result["skipped"] == [key] and len(f.result["done"]) == 1
    assert entries(paths).get(key) == before.get(key)                           # not switched to the other action either


def test_download_again_twice_and_after_a_change_since_the_click_are_skipped(lib):
    api, rec, paths = lib
    assert wait_job(api, rec, api.missing_files(["t1"], "download_again")).ok
    f = wait_job(api, rec, api.missing_files(["t1", "t2"], "download_again"))
    assert [(r["track_id"], r["state"], r["reason"]) for r in f.result["results"]] == [
        ("t1", "skipped", "asked"), ("t2", "done", None)]
    st = load_state(paths)
    st["never"] = {"t2": {"at": "2026-11-18"}}
    st["tracks"]["t2"]["file_gone"] = None
    write_state(paths, st)
    f = wait_job(api, rec, api.missing_files(["t2"], "download_again"))    # on Never download since: Download again can't run
    assert (f.ok, f.problem) == (False, "changed")
    assert f.result["results"][0]["reason"] == "wrong_action"


def test_a_song_found_in_several_places_is_skipped_for_download_again(lib):
    api, rec, paths = lib
    st = load_state(paths)
    st["ambiguous"] = {"t1": ["Library/Hard_Bounce/Copy a.aiff", "Library/Hard_Bounce/Copy b.aiff"]}
    missing_state = {**st, "version": 2}
    r = missing.download_again(paths, ["t1"], now=lambda: NOW, state=missing_state)
    assert [(x.state, x.reason) for x in r] == [("skipped", "found_twice")]
    assert not entries(paths)["t1"].get("file_gone")


def test_all_songs_skipped_ends_the_job_changed_with_the_results_kept(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.missing_files(["t7", "t4"], "download_again"))
    assert (f.ok, f.problem) == (False, "changed")
    assert f.result["done"] == [] and f.result["skipped"] == ["t7", "t4"]
    assert [r["reason"] for r in f.result["results"]] == ["not_missing", "wrong_action"]
    assert f.message == "Nothing to do: 2 songs are skipped."
    assert not any(e.get("file_gone") for e in entries(paths).values())


# --- Don't want it (issue 51 §2.2) ---

def test_dont_want_it_forgets_the_song_its_row_and_its_parked_download_and_no_other_file(lib):
    api, rec, paths = lib
    kept = tree(paths)
    f = wait_job(api, rec, api.missing_files(["t4", "t5"], "dont_want"))
    assert f.ok and f.result["done"] == ["t4", "t5"] and f.result["words"] == "Forgot 2 songs."
    assert {r["words"] for r in f.result["results"]} == {"Forgotten from your library"}
    assert set(f.result["results"][0]) == {"track_id", "name", "action", "state", "reason", "words"}  # the shape's fields
    after = entries(paths)
    assert "t4" not in after and "t5" not in after and {"t1", "t2", "t3", "t6", "t7"} <= set(after)
    assert load_state(paths)["never"] == {}                                    # in no playlist: nothing to leave out
    assert [r[2] for r in rows(paths) if r[2] in ("Hard_Bounce/Old Artist - Old Song.aiff",
                                                  "Hard_Bounce/Plain Artist - Plain Song.aiff")] == []
    assert tree(paths) == [p for p in kept if p != PARKED_OLD]                  # the parked download, nothing else
    assert (paths.root / DECOY).exists()
    logged = {(line["track_id"], line["operation"]) for line in log(paths)}
    assert {("t4", "don't want"), ("t5", "don't want")} <= logged


def test_a_hidden_song_is_forgotten_when_it_is_named(lib):
    """Issue 51 plan §5: Select all leaves a hidden song out (pinned in test_missing_views); naming it is allowed."""
    api, rec, paths = lib
    st = load_state(paths)
    st["tracks"]["t5"]["hidden"] = True
    write_state(paths, st)
    assert entries(paths)["t5"].get("hidden") is True
    f = wait_job(api, rec, api.missing_files(["t5"], "dont_want"))
    assert f.ok and f.result["done"] == ["t5"] and "t5" not in entries(paths)


def test_a_playlist_song_goes_on_never_download_and_the_words_say_so(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.missing_files(["t1", "t5"], "dont_want"))
    assert f.ok and f.result["done"] == ["t1", "t5"]
    assert [r["words"] for r in f.result["results"]] == ["Forgotten, and never downloaded again", "Forgotten from your library"]
    assert f.result["words"] == "Forgot 2 songs; 1 of them is never downloaded again."
    assert "t1" not in entries(paths) and set(load_state(paths)["never"]) == {"t1"}
    assert log(paths)[-2]["message"] == "Forgotten, and never downloaded again"


def test_dont_want_it_scans_first_so_a_file_put_back_since_the_last_scan_is_not_forgotten(lib):
    """Issue 43, FA (F6): the mark is only as new as the last scan; the file of t5 came back under another name."""
    api, rec, paths = lib
    st = load_state(paths)
    st["tracks"]["t5"]["upgrade"] = parked(PARKED_OLD)
    write_state(paths, st)
    write(paths, "Library/Hard_Bounce/Plain Artist - Restored.aiff", b"audio t5")  # not scanned yet
    assert entries(paths)["t5"]["missing_since"] == SINCE
    with db.connect(paths.db_file) as conn:
        db.set_decision(conn, "same_song", "t1", "t5", "not_same", NOW)
        conn.commit()
    f = wait_job(api, rec, api.missing_files(["t4", "t5"], "dont_want"))
    assert f.ok and f.result["done"] == ["t4"] and f.result["skipped"] == ["t5"]
    assert [r["reason"] for r in f.result["results"] if r["track_id"] == "t5"] == ["not_missing"]
    kept = entries(paths)["t5"]
    assert kept["path"] == "Library/Hard_Bounce/Plain Artist - Restored.aiff" and not kept.get("missing_since")
    assert kept["upgrade"] == parked(PARKED_OLD) and "t4" not in entries(paths)
    with db.connect(paths.db_file, read_only=True) as conn:
        assert db.decisions(conn)["same_song"] == [["t1", "t5", "not_same"]]


def test_dont_want_it_never_forgets_a_song_that_only_its_own_scan_found_missing(lib):
    """Phase 6, F3a-1: the question was about the records as they stood; the job's scan may take a song out of it (a
    file put back), never put one in (the file of t7 went since the last scan)."""
    api, rec, paths = lib
    (paths.root / entries(paths)["t7"]["path"]).unlink()
    f = wait_job(api, rec, api.missing_files(["t5", "t7"], "dont_want"))
    assert f.ok and f.result["done"] == ["t5"] and f.result["skipped"] == ["t7"]
    assert [(r["reason"], r["words"]) for r in f.result["results"] if r["track_id"] == "t7"] == [
        ("not_asked", missing.REASONS["not_asked"])]
    assert entries(paths)["t7"]["missing_since"]   # the scan's mark stays: the next question names it


def test_dont_want_it_never_deletes_a_file_that_is_not_discjockeys_parked_download(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.missing_files(["t6"], "dont_want"))
    assert f.ok and "t6" not in entries(paths)
    assert (paths.root / DECOY).read_bytes() == b"the user's own file"             # the record named it; it stays
    assert "left alone" in log(paths)[-1]["message"]


def test_dont_want_it_drops_the_answers_naming_the_song(lib):
    api, rec, paths = lib
    st = load_state(paths)
    own = {**song("Own Song", "Own Artist", in_playlists=False), "folder": "Hard_Bounce"}
    st["tracks"]["local:9"] = own
    write(paths, own["path"], b"own audio")
    write_state(paths, st)
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET missing_since = ? WHERE path = ?", (SINCE, own["path"].removeprefix("Library/")))
        db.set_decision(conn, "same_song", "t1", "local:9", "not_same", NOW)
        conn.commit()
    (paths.root / own["path"]).unlink()
    f = wait_job(api, rec, api.missing_files(["local:9"], "dont_want"))
    assert f.ok
    with db.connect(paths.db_file, read_only=True) as conn:
        assert db.decisions(conn)["same_song"] == []


def test_dont_want_it_deletes_the_parked_download_only_after_the_records_are_saved(lib, monkeypatch):
    """A save that fails leaves the song, its record of the parked file and the file itself; a crash after the save can
    leave at worst an orphan download, never a record naming a deleted file (plan §4.3)."""
    api, rec, paths = lib
    before, kept = entries(paths), tree(paths)

    def refuse(*a, **kw):
        raise RuntimeError("the save did not commit")
    monkeypatch.setattr(forget.library, "save_state", refuse)
    with pytest.raises(RuntimeError):
        missing.dont_want(paths, ["t4"], now=lambda: NOW)
    assert (paths.root / PARKED_OLD).exists() and tree(paths) == kept and entries(paths) == before
    monkeypatch.undo()
    seen = []
    real = forget.library.delete_parked
    monkeypatch.setattr(forget.library, "delete_parked", lambda p, rel: seen.append(("t4" in entries(paths), rel)) or real(p, rel))
    assert [r.state for r in missing.dont_want(paths, ["t4"], now=lambda: NOW)] == ["done"]
    assert seen == [(False, PARKED_OLD)]                                        # the song's record was gone when the file went


def test_dont_want_it_is_refused_for_a_song_found_in_several_places(lib):
    # F5 (amended at FB): both copies are there; after it they would be unlinked rows the import makes new songs of
    api, rec, paths = lib
    st = load_state(paths)
    st["ambiguous"] = {"t5": ["Library/Hard_Bounce/Copy a.aiff", "Library/Hard_Bounce/Copy b.aiff"]}
    r = missing.dont_want(paths, ["t5"], now=lambda: NOW, state=st)
    assert [(x.state, x.reason) for x in r] == [("skipped", "found_twice")] and "t5" in entries(paths)


def test_dont_want_it_skips_a_song_whose_rekordbox_check_is_open_and_one_that_is_back(lib):
    api, rec, paths = lib
    st = load_state(paths)
    st["tracks"]["t5"]["rekordbox_check"] = {"batch": 1, "reason": "swap"}
    write_state(paths, st)
    f = wait_job(api, rec, api.missing_files(["t5", "t7", "t4"], "dont_want"))
    assert [(r["track_id"], r["reason"]) for r in f.result["results"]] == [
        ("t5", "check_open"), ("t7", "not_missing"), ("t4", None)]
    assert f.result["words"] == "Forgot 1 song; 2 are skipped."
    assert {"t5", "t7"} <= set(entries(paths)) and "t4" not in entries(paths)
    assert (paths.root / PARKED_OLD).exists() is False


def test_a_song_changed_since_the_press_is_skipped_with_its_reason_and_all_skipped_ends_changed(lib):
    api, rec, paths = lib
    f = wait_job(api, rec, api.missing_files(["t7", "t3"], "dont_want"))
    assert (f.ok, f.problem) == (False, "changed")
    assert f.result["done"] == [] and f.result["skipped"] == ["t7", "t3"]
    assert [r["reason"] for r in f.result["results"]] == ["not_missing", "not_missing"]
    assert f.message == "Nothing to forget: 2 songs are skipped."  # one file is back, the other song never had one
    assert f.result["words"] == "Nothing to forget: 2 songs are skipped." and f.result["n_skipped"] == 2
    assert {"t7", "t3"} <= set(entries(paths)) and load_state(paths)["never"] == {}


def test_a_song_whose_download_again_was_asked_can_still_be_let_go(lib):
    api, rec, paths = lib
    assert wait_job(api, rec, api.missing_files(["t1"], "download_again")).ok
    f = wait_job(api, rec, api.missing_files(["t1"], "dont_want"))              # the user changed their mind
    assert f.ok and f.result["done"] == ["t1"] and "t1" not in entries(paths) and "t1" in load_state(paths)["never"]


def test_nothing_is_forgotten_without_the_action(lib):
    api, rec, paths = lib
    before, kept, files = entries(paths), tree(paths), rows(paths)
    assert api.missing_files_preview(["t4", "t5"], "dont_want")["ok"]            # a dry run forgets nothing
    assert api.missing_files(["t4"], "remove")["kind"] == "bad_args"             # the old word does nothing
    assert api.missing_files(["t4"], "delete")["kind"] == "bad_args"             # nor does an unknown one
    assert api.missing_files([], "dont_want")["ok"] is False
    wait_job(api, rec, api.rescan_library())                                     # a scan decides nothing about a song
    assert entries(paths).keys() == before.keys() and tree(paths) == kept and rows(paths) == files


# --- the dry run (plan §4.4) ---

def test_the_preview_says_per_song_what_would_happen(lib):
    api, rec, paths = lib
    out = api.missing_files_preview(["t1", "t2", "t4", "t7"], "download_again")
    assert out["ok"] and out["action"] == "download_again" and (out["n"], out["skipped"]) == (2, 2)
    by = {i["track_id"]: i for i in out["items"]}
    assert by["t1"] == {"track_id": "t1", "artist": "Vatoz Locoz", "title": "Gimme Gimme", "place": "Hard_Bounce",
                        "since": "2026-11-12", "will": True, "reason": None, "words": "Downloads again at your next sync",
                        "upgrade_waiting": False, "never": False}
    assert by["t2"]["upgrade_waiting"] is True and by["t2"]["words"].startswith("Gets the better version")
    assert (by["t4"]["will"], by["t4"]["reason"]) == (False, "wrong_action")
    assert by["t4"]["words"] == "This song gets Don't want it instead."
    assert (by["t7"]["reason"], by["t7"]["since"]) == ("not_missing", None)
    assert out["words"] == ("1 song downloads again and 1 gets the better version already waiting for it, at your next "
                            "sync; 2 are skipped.")
    assert (out["button"], out["confirm"]) == ("Download again · 2", None)         # nothing is lost: nothing is asked
    gen = load_state(paths)["generation"]
    assert load_state(paths)["generation"] == gen and not any(e.get("file_gone") for e in entries(paths).values())


def test_the_preview_of_dont_want_it_marks_the_parked_version_it_would_delete_and_the_songs_it_leaves_out(lib):
    api, rec, paths = lib
    out = api.missing_files_preview(["t4", "t5", "t1", "t7"], "dont_want")
    assert (out["n"], out["skipped"]) == (3, 1)
    assert out["words"] == "Forgets 3 songs; 1 of them is never downloaded again; 1 is skipped."
    assert [(i["track_id"], i["upgrade_waiting"], i["never"]) for i in out["items"]] == [
        ("t4", True, False), ("t5", False, False), ("t1", False, True), ("t7", False, False)]
    assert [i["words"] for i in out["items"][:3]] == ["Forgotten from your library", "Forgotten from your library",
                                                       "Forgotten, and never downloaded again"]
    assert out["button"] == "Don't want it · 3…"
    assert out["confirm"] == {"title": "Don't want these 3 songs?", "confirm_label": "Don't want it", "tone": "danger",
                              "body": missing.FORGETS_MANY + " " + missing.NEVER_SOME.format(k=1, is_are="is") + " "
                              + missing.OWN_MANY}


def test_the_confirm_words_for_one_several_and_mixed_songs_are_exact(lib):
    api, rec, paths = lib
    back = "to get {} back, choose Download again for it under Never download on the Sync page."
    own_one = api.missing_files_preview(["t4"], "dont_want")["confirm"]
    assert own_one["title"] == "Don't want this song?" and own_one["body"] == (
        "Discjockey forgets this song, your answers about it and any better version waiting for it. "
        "If its file comes back later, it is added as a new song.")
    playlist_one = api.missing_files_preview(["t1"], "dont_want")["confirm"]
    assert playlist_one["body"] == ("Discjockey forgets this song, your answers about it and any better version waiting "
                                    "for it. It is in your playlists and is never downloaded again: " + back.format("it"))
    own_many = api.missing_files_preview(["t4", "t5"], "dont_want")["confirm"]
    assert own_many["title"] == "Don't want these 2 songs?" and own_many["body"] == (
        "Discjockey forgets these songs, your answers about them and any better version waiting for them. "
        "If a file comes back later, it is added as a new song.")
    playlist_many = api.missing_files_preview(["t1", "t2"], "dont_want")["confirm"]
    assert playlist_many["body"] == ("Discjockey forgets these songs, your answers about them and any better version "
                                     "waiting for them. They are in your playlists and are never downloaded again: "
                                     + back.format("one"))
    mixed = api.missing_files_preview(["t1", "t2", "t4"], "dont_want")["confirm"]
    assert mixed["body"] == ("Discjockey forgets these songs, your answers about them and any better version waiting "
                             "for them. 2 of them are in your playlists and never downloaded again: " + back.format("one")
                             + " If a file comes back later, it is added as a new song.")
    assert api.missing_files_preview(["t1"], "download_again")["confirm"] is None


def test_a_song_on_a_drive_that_is_not_connected_is_skipped_by_both_actions_and_the_preview_says_why(lib, monkeypatch):
    api, rec, paths = lib
    # Remove scans first (FA); the rows are set offline by hand here, which a real scan of a reachable folder would undo
    monkeypatch.setattr("discjockey.library.scan_library", lambda *a, **k: None)
    with db.connect(paths.db_file) as conn:
        for key in ("t1", "t5"):
            conn.execute("UPDATE files SET online = 0 WHERE path = ?",
                         (entries(paths)[key]["path"].removeprefix("Library/"),))
        conn.commit()
    away = "Its drive isn't connected; plug it in to decide."
    for action, key, other in (("download_again", "t1", "t2"), ("dont_want", "t5", "t4")):
        out = api.missing_files_preview([key, other], action)
        by = {i["track_id"]: i for i in out["items"]}
        assert (by[key]["will"], by[key]["reason"], by[key]["words"]) == (False, "away", away)
        assert by[other]["will"] is True and out["n"] == 1 and out["skipped"] == 1
        f = wait_job(api, rec, api.missing_files([key, other], action))
        skipped = next(r for r in f.result["results"] if r["track_id"] == key)
        assert (skipped["state"], skipped["reason"], skipped["words"]) == ("skipped", "away", away)
        assert f.result["skipped"] == [key] and f.result["done"] == [other]
    assert "t5" in entries(paths) and not entries(paths)["t1"].get("file_gone")      # nothing of the offline songs changed


def in_import_folder(paths, folder, *keys):
    """The missing rows of `keys` now belong to the watched import folder `folder` (their files are gone either way)."""
    rels = [entries(paths)[k]["path"] for k in keys]
    with db.connect(paths.db_file) as conn:
        added = db.add_watched_folder(conn, folder, NOW)
        for rel in rels:
            conn.execute("UPDATE files SET folder = ?, path = ? WHERE path = ?",
                         (added.id, Path(rel).name, rel.removeprefix("Library/")))
        conn.commit()


@pytest.mark.parametrize("folder,reason", [("here", "folder_missing"), ("drive", "away")])
def test_a_folder_or_drive_that_is_away_now_holds_the_preview_the_run_the_head_counts_and_the_track_alike(
        lib, tmp_path, folder, reason):
    """K3 refined: asked live. The rows still say `online`, as the last scan saw them."""
    api, rec, paths = lib
    if folder == "drive":
        root = Path("/Volumes/Example Stick/Music")
        api._svc.mounted = lambda p: False
    else:
        root = tmp_path.parent / f"{tmp_path.name}-gone"  # outside the music folder (tmp_path), which it can't nest in
        root.mkdir(exist_ok=True)
    in_import_folder(paths, root, "t1", "t5")
    if folder == "here":
        root.rmdir()
    words = missing.REASONS[reason]
    for action, key, other in (("download_again", "t1", "t2"), ("dont_want", "t5", "t4")):
        out = api.missing_files_preview([key, other], action)
        by = {i["track_id"]: i for i in out["items"]}
        assert (by[key]["will"], by[key]["reason"], by[key]["words"]) == (False, reason, words)
        assert out["ids"] == [other]
    group = next(g for g in api.todo()["groups"] if g["key"] == "missing_file")
    items = {i["track_id"]: i for i in group["items"]}
    for key in ("t1", "t5"):
        assert (items[key]["file_state"], items[key]["missing"]["why_not"]) == (
            {"away": "offline", "folder_missing": "folder_missing"}[reason], reason)
        track = api.track(key)["track"]
        assert (track["missing"]["why_not"], track["missing"]["hint"]) == (reason, words)
    for action, listing in (("download_again", "todo --all download_again"), ("dont_want", "todo --all dont_want")):
        assert not {"t1", "t5"} & set((select.download_again_ids if action == "download_again"
                                       else select.dont_want_ids)(api.todo()))
        assert group["all"][action] == sum(1 for r in items.values() for b in (r["missing"], r["missing"]["also"])
                                           if b and b["action"] == action and b["why_not"] is None)
    f = wait_job(api, rec, api.missing_files(["t1", "t2"], "download_again"))
    assert f.result["skipped"] == ["t1"] and f.result["done"] == ["t2"]
    assert f.result["results"][0]["reason"] == reason
    assert not entries(paths)["t1"].get("file_gone")


def test_the_preview_sends_the_button_and_the_confirm_for_the_songs_that_run_only(lib):
    api, rec, paths = lib
    one = api.missing_files_preview(["t4", "t7"], "dont_want")                      # t7's file is there: skipped
    assert (one["n"], one["button"], one["confirm"]["title"]) == (1, "Don't want it · 1…", "Don't want this song?")
    none = api.missing_files_preview(["t7"], "dont_want")
    assert (none["n"], none["button"], none["confirm"]) == (0, None, None)
    assert none["words"] == "Nothing to forget: 1 song is skipped."
    assert api.missing_files_preview(["t4"], "download_again")["button"] is None


def test_the_previews_ids_are_the_songs_that_will_run_and_a_job_over_them_skips_none(lib):
    api, rec, paths = lib
    out = api.missing_files_preview(["t5", "t7", "t4"], "dont_want")
    assert out["ids"] == ["t5", "t4"] and len(out["ids"]) == out["n"]
    f = wait_job(api, rec, api.missing_files(out["ids"], "dont_want"))
    assert f.ok and f.result["done"] == out["ids"] and f.result["n_skipped"] == 0


def test_a_skipped_song_is_named_and_counted(lib):
    api, rec, paths = lib
    songs = entries(paths)
    names = {k: f"{songs[k]['artist']} – {songs[k]['title']}" for k in ("t4", "t7")}
    f = wait_job(api, rec, api.missing_files(["t4", "t7"], "dont_want"))  # t4 is forgotten, so named before it goes
    assert [(r["name"], r["state"]) for r in f.result["results"]] == [(names["t4"], "done"), (names["t7"], "skipped")]
    assert f.result["n_skipped"] == 1
    f = wait_job(api, rec, api.missing_files(["nope", "t7"], "dont_want"))  # a key no song has is named by itself
    assert [r["name"] for r in f.result["results"]] == ["nope", names["t7"]]


def test_the_line_for_nothing_to_do_is_the_same_in_both_actions_answers(lib):
    api, rec, paths = lib
    for keys, line in ((["t7"], "Nothing to do: 1 song is skipped."), (["t7", "t3"], "Nothing to do: 2 songs are skipped."),
                       (["t4", "t7"], None)):
        out = [api.missing_files_preview(keys, a)["none_text"] for a in ("download_again", "dont_want")]
        assert out == [line, line], keys
    st = load_state(paths)
    st["tracks"]["t5"]["rekordbox_check"] = {"batch": 1, "reason": "swap"}  # t5 gets Don't want it, which its check holds
    write_state(paths, st)
    assert api.missing_files_preview(["t5"], "download_again")["none_text"] == "Nothing to forget: 1 song is skipped."


def test_why_text_is_the_one_reason_all_songs_share_and_only_when_nothing_runs(lib):
    api, rec, paths = lib
    none = api.missing_files_preview(["t7", "t3"], "download_again")
    assert none["n"] == 0 and none["why_text"] is None  # one file is back, the other song never had one
    assert api.missing_files_preview(["t7"], "download_again")["why_text"] == "Its file is back."
    assert api.missing_files_preview(["t7", "t4"], "download_again")["why_text"] is None  # two different reasons
    assert api.missing_files_preview(["t4", "t7"], "dont_want")["why_text"] is None       # t4 runs


def test_a_song_that_never_had_a_file_is_not_said_to_have_it_back(lib):
    api, rec, paths = lib
    for action in ("download_again", "dont_want"):
        out = api.missing_files_preview(["t3"], action)
        assert [(i["reason"], i["words"]) for i in out["items"]] == [("not_missing", missing.NEVER_HAD_FILE)]
        assert out["why_text"] == missing.NEVER_HAD_FILE
    skipped = wait_job(api, rec, api.missing_files(["t3"], "dont_want"))
    assert (skipped.ok, skipped.message) == (False, missing.NEVER_HAD_FILE)


def test_a_key_no_song_has_is_not_said_to_have_its_file_back(lib):
    api, rec, paths = lib
    for action in ("download_again", "dont_want"):
        out = api.missing_files_preview(["nope"], action)
        assert [(i["reason"], i["words"]) for i in out["items"]] == [("not_missing", missing.NO_SONG)]
        assert out["why_text"] == missing.NO_SONG
    assert wait_job(api, rec, api.missing_files(["t4"], "dont_want")).ok
    again = wait_job(api, rec, api.missing_files(["t4"], "dont_want"))  # forgotten by now
    assert (again.ok, again.message) == (False, missing.NO_SONG)


def test_the_preview_refuses_an_unknown_action_and_an_empty_list(lib):
    api, rec, paths = lib
    bad = api.missing_files_preview(["t1"], "forget")
    assert (bad["ok"], bad["kind"], bad["outcome"]) == (False, "bad_args", "bad_args")
    assert api.missing_files_preview(["t1"], "remove")["kind"] == "bad_args"
    assert api.missing_files_preview([], "dont_want")["ok"] is False
    assert api.missing_files_preview("t1", "dont_want")["ok"] is False


@pytest.mark.parametrize("action,counts,words", [
    ("download_again", {"plain": 1}, "1 song downloads again at your next sync."),
    ("download_again", {"plain": 2, "skipped": 1}, "2 songs download again at your next sync; 1 is skipped."),
    ("download_again", {"placed": 1}, "1 song gets the better version already waiting for it at your next sync; nothing is downloaded."),
    ("download_again", {"placed": 2}, "2 songs get the better version already waiting for them at your next sync; nothing is downloaded."),
    ("download_again", {"plain": 1, "placed": 1}, "1 song downloads again and 1 gets the better version already waiting for it, at your next sync."),
    ("download_again", {"plain": 2, "placed": 2}, "2 songs download again and 2 get the better version already waiting for them, at your next sync."),
    ("download_again", {"skipped": 3}, "Nothing to do: 3 songs are skipped."),
    ("dont_want", {"forgotten": 1}, "Forgets 1 song."),
    ("dont_want", {"forgotten": 3, "skipped": 2}, "Forgets 3 songs; 2 are skipped."),
    ("dont_want", {"forgotten": 3, "never": 1}, "Forgets 3 songs; 1 of them is never downloaded again."),
    ("dont_want", {"forgotten": 3, "never": 3, "skipped": 1}, "Forgets 3 songs; 3 of them are never downloaded again; 1 is skipped."),
    ("dont_want", {"skipped": 1}, "Nothing to forget: 1 song is skipped."),
])
def test_the_summary_line(action, counts, words):
    assert missing.summary(action, **counts) == words


def test_the_summary_of_a_finished_run_says_forgot():
    assert missing.summary("dont_want", forgotten=2, never=1, skipped=1, done=True) == (
        "Forgot 2 songs; 1 of them is never downloaded again; 1 is skipped.")


# --- the hub: the job, the plan made again ---

def test_the_job_plans_the_sync_again_so_the_download_shows_at_once(lib):
    api, rec, paths = lib
    refreshed(api, rec)
    assert api.sync_preview()["groups"] == [] and api.sync_preview()["counts"]["redownloads"] == 0
    assert wait_job(api, rec, api.missing_files(["t1", "t2"], "download_again")).ok
    after = api.sync_preview()
    assert after["counts"]["redownloads"] == 1
    assert [(g["key"], [a["track_id"] for a in g["actions"]]) for g in after["groups"]] == [("acquire:redownload", ["t1"])]
    # t2 has a parked better version: the planner plans no download for it (D12; the sync's last phase places it, E4b)


# --- the contract: the shapes name what the hub sends ---

CONTRACT = Path(__file__).resolve().parents[1] / "docs" / "hub-bridge-contract.md"


def test_the_preview_and_the_result_fit_their_shapes(lib):
    api, rec, paths = lib
    out = api.missing_files_preview(["t1"], "download_again")
    assert shapes.validate({k: v for k, v in out.items() if k != "ok"}, "MissingPreview") == []
    f = wait_job(api, rec, api.missing_files(["t1"], "download_again"))
    assert shapes.validate(f.result, "MissingResult") == []
    assert shapes.validate(f.result["results"][0], "MissingItemResult") == []


def test_the_contract_doc_names_the_methods_their_problems_and_the_result():
    text = " ".join(CONTRACT.read_text(encoding="utf-8").split())
    for word in ("`missing_files_preview(track_ids, action)`", "`missing_files(track_ids, action)`", "`missing_files`",
                 "`bad_args`", "`changed`", "`Upgrades ready/`"):
        assert word in text

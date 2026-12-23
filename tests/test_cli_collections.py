"""Issue 39 V4.8b (half 1): `library favourites add|remove|move` and `folder crates show|hide|default`.

The library is the hub fixture's two playlists (Hard_Bounce, Powertrance) plus a watched import folder `Crate/` under
`tmp_path` with `House/` and `Techno/` holding a file each (the import's readers faked); the favourites stored first
are Powertrance's and Hard_Bounce's playlist keys, so every example answers `ok` (add says "Already", move moves,
remove removes). The tests of the engine (`HubApi.edit_favourites`, its resolvers) come first, the command line's
end to end after them. The window's own saves are pinned by tests/test_hub_api_write.py."""
from __future__ import annotations

import json
import shlex
import sqlite3

import pytest
from hub_helpers import choose_music, fake_import, make_api, music_root
from test_cli_upgrade import cmd, inline_workers, run, run_json  # noqa: F401 - fixtures

from discjockey import db
from discjockey import playlists_file as pf
from discjockey import words as engine_words
from discjockey.cli import parser
from discjockey.hub.api import BAD_FAVOURITES, CliApi

OK, BAD_ARGS, BUSY, REFUSED = 0, 2, 3, 7


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers, capsys):  # noqa: F811
    """`(paths, refs)`: the music folder with `Crate/` watched (House/ and Techno/ with a file each), the two playlists'
    keys stored as favourites; the working folder is `tmp_path`."""
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    fake_import(monkeypatch)
    crate = tmp_path / "Crate"
    for name in ("House", "Techno"):
        (crate / name).mkdir(parents=True)
        (crate / name / f"Example Artist - {name}.aiff").write_bytes(name.encode() * 50)
    monkeypatch.chdir(tmp_path)
    code, env = run_json(["folder", "add", str(crate)], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    rows = {r.folder: f"playlist:{r.ref}" for r in pf.load(paths.playlists_file).rows if r.ref}
    stored(paths, [rows["Powertrance"], rows["Hard_Bounce"]])
    return paths, rows


def stored(paths, keys=None):
    """The favourites in library.db; with `keys`, first replaces them by those."""
    with db.connect(paths.db_file) as conn:
        if keys is not None:
            db.store_favourites(conn, keys)
        return db.favourites(conn)


def overrides(paths):
    with db.connect(paths.db_file, read_only=True) as conn:
        return db.crate_overrides(conn)


@pytest.fixture
def api(lib):
    paths, _ = lib
    return make_api(paths, api_class=CliApi)[0]


def edit(api, op, *keys, to=None):
    return api.edit_favourites(op, list(keys), to)


# --- edit_favourites: add ---

def test_add_appends_in_typed_order_and_a_second_add_changes_nothing(lib, api, monkeypatch):
    paths, rows = lib
    house, techno = (f"folder:{paths.root.parent}/Crate/{n}" for n in ("House", "Techno"))
    answer = edit(api, "add", techno, house, techno)  # a key typed twice counts once
    assert answer["ok"] and (answer["op"], answer["changed"], answer["unchanged"], answer["place"]) == (
        "add", [techno, house], [], None)
    assert answer["favourites"] == stored(paths) == [rows["Powertrance"], rows["Hard_Bounce"], techno, house]
    assert answer["total"] == 4
    monkeypatch.setattr(db, "_write_favourites", lambda *a, **k: pytest.fail("an unchanged list was written"))
    again = edit(api, "add", house, rows["Powertrance"])
    assert (again["ok"], again["changed"], again["unchanged"], again["total"]) == (True, [], [house, rows["Powertrance"]], 4)
    assert stored(paths) == answer["favourites"]


def test_add_refuses_a_key_that_is_no_place_and_saves_nothing(lib, api):
    paths, rows = lib
    before = stored(paths)
    house = f"folder:{paths.root.parent}/Crate/House"
    for bad, name in (("folder:Library/Nope", "Nope"), (f"folder:{paths.root.parent}/Elsewhere", "Elsewhere"),
                      ("playlist:qobuz:nothing", "playlist:qobuz:nothing")):
        answer = edit(api, "add", house, bad)  # the good one before it is not saved either
        assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "bad_args", "unknown_id"), bad
        assert answer["message"] == engine_words.FAVOURITE_NOT_A_PLACE.format(name=name)
        assert stored(paths) == before


def test_a_stored_key_whose_place_is_gone_is_unchanged_by_add_and_can_be_removed(lib, api):
    paths, rows = lib
    gone = "folder:/Volumes/Away/Crates/Old"
    stored(paths, [rows["Powertrance"], gone])
    assert edit(api, "add", gone)["unchanged"] == [gone]
    answer = edit(api, "remove", gone, rows["Hard_Bounce"])  # one stored, one that is no favourite
    assert (answer["changed"], answer["unchanged"], answer["favourites"]) == ([gone], [rows["Hard_Bounce"]],
                                                                             [rows["Powertrance"]])
    assert stored(paths) == [rows["Powertrance"]] and answer["total"] == 1


def test_the_list_is_read_inside_the_write_transaction(lib, api, monkeypatch):
    """Two writers at once (the window and a Terminal) must not both read the old list: while the list is read, no other
    connection can start a write."""
    paths, rows = lib
    read, seen = db.favourites, []

    def read_while_another_tries(conn):
        other = sqlite3.connect(str(paths.db_file), timeout=0, isolation_level=None)
        try:
            other.execute("BEGIN IMMEDIATE")
            other.execute("ROLLBACK")
            seen.append("free")
        except sqlite3.OperationalError as e:
            seen.append(str(e))
        finally:
            other.close()
        return read(conn)

    monkeypatch.setattr(db, "favourites", read_while_another_tries)
    assert edit(api, "add", rows["Powertrance"])["ok"] and seen == ["database is locked"]


# --- edit_favourites: move ---

def test_move_counts_the_places_among_the_listed_favourites_and_gone_keys_keep_theirs(lib, api):
    paths, rows = lib
    power, bounce = rows["Powertrance"], rows["Hard_Bounce"]
    house = f"folder:{paths.root.parent}/Crate/House"
    gone = "folder:/Volumes/Away/Old"
    stored(paths, [power, gone, bounce, house])
    first = edit(api, "move", house, to=1)
    assert (first["changed"], first["place"], first["total"]) == ([house], 1, 3)
    assert stored(paths) == [house, power, gone, bounce]
    last = edit(api, "move", house, to=99)  # past the end is the last place: after the last listed favourite
    assert (last["changed"], last["place"]) == ([house], 3) and stored(paths) == [power, gone, bounce, house]
    middle = edit(api, "move", house, to=2)  # before the favourite now at place 2 (Hard_Bounce): the gone key stays
    assert middle["place"] == 2 and stored(paths) == [power, gone, house, bounce]


def test_a_move_to_the_place_a_favourite_has_already_writes_nothing(lib, api, monkeypatch):
    paths, rows = lib
    power, bounce = rows["Powertrance"], rows["Hard_Bounce"]
    stored(paths, [power, "folder:/Volumes/Away/Old", bounce])
    monkeypatch.setattr(db, "_write_favourites", lambda *a, **k: pytest.fail("an unchanged list was written"))
    for to, key in ((1, power), (2, bounce), (9, bounce)):
        answer = edit(api, "move", key, to=to)
        assert (answer["ok"], answer["changed"], answer["unchanged"], answer["place"], answer["total"]) == (
            True, [], [key], min(to, 2), 2)


# --- edit_favourites: add at a place ---

def test_add_with_a_place_puts_a_new_or_stored_key_there_in_one_save(lib, api):
    paths, rows = lib
    power, bounce = rows["Powertrance"], rows["Hard_Bounce"]
    house = f"folder:{paths.root.parent}/Crate/House"
    gone = "folder:/Volumes/Away/Old"
    stored(paths, [power, gone, bounce])
    new = edit(api, "add", house, to=2)  # before the favourite now at place 2
    assert (new["changed"], new["unchanged"], new["place"], new["total"]) == ([house], [], 2, 3)
    assert stored(paths) == [power, gone, house, bounce] == new["favourites"]
    moved = edit(api, "add", bounce, to=1)  # a key that is stored already moves there
    assert (moved["changed"], moved["place"]) == ([bounce], 1) and stored(paths) == [bounce, power, gone, house]
    last = edit(api, "add", bounce, to=99)
    assert (last["changed"], last["place"]) == ([bounce], 3) and stored(paths) == [power, gone, house, bounce]


def test_add_to_the_place_a_favourite_has_already_writes_nothing(lib, api, monkeypatch):
    paths, rows = lib
    power, bounce = rows["Powertrance"], rows["Hard_Bounce"]
    stored(paths, [power, bounce])
    monkeypatch.setattr(db, "_write_favourites", lambda *a, **k: pytest.fail("an unchanged list was written"))
    answer = edit(api, "add", bounce, to=5)
    assert (answer["ok"], answer["changed"], answer["unchanged"], answer["place"]) == (True, [], [bounce], 2)
    assert said(api, "edit_favourites", answer) == "Hard_Bounce is favourite 2 of 2 already. Nothing was changed."


def test_add_with_a_place_when_no_other_favourite_is_listed_puts_it_after_the_gone_ones(lib, api):
    paths, rows = lib
    gone = "folder:/Volumes/Away/Old"
    stored(paths, [gone])
    answer = edit(api, "add", rows["Powertrance"], to=1)
    assert (answer["place"], answer["total"]) == (1, 1) and stored(paths) == [gone, rows["Powertrance"]]
    assert said(api, "edit_favourites", answer) == "Powertrance is now favourite 1 of 1."


def test_every_refusal_of_a_favourites_edit_has_its_words_and_reason(lib, api):
    paths, rows = lib
    power, bounce = rows["Powertrance"], rows["Hard_Bounce"]
    stored(paths, [power, bounce, "folder:/Volumes/Away/Old"])
    before = stored(paths)

    def refused(answer, outcome, reason, words, run=None):
        assert (answer["ok"], answer["outcome"], answer["reason"], answer["message"]) == (False, outcome, reason, words)
        assert [n["run"] for n in answer["next"]] == ([] if run is None else [run])
        assert "`" not in words  # the window shows these: a command is in `next`
        assert stored(paths) == before

    refused(edit(api, "swap", power), "bad_args", "usage", engine_words.FAVOURITE_OP)
    refused(edit(api, "add", power, bounce, to=1), "bad_args", "usage", engine_words.FAVOURITE_ONE_PLACE)
    refused(edit(api, "add", "folder:Library/Hard_Bounce", to=2), "bad_args", "unknown_id",
            engine_words.FAVOURITE_NOT_A_PLACE.format(name="Hard_Bounce"),
            "library favourites add playlist:Hard_Bounce --to 2")
    refused(edit(api, "add", power, to=0), "bad_args", "usage", engine_words.FAVOURITE_TO)
    refused(edit(api, "add", "folder:Library/Nope", to=1), "bad_args", "unknown_id",
            engine_words.FAVOURITE_NOT_A_PLACE.format(name="Nope"))
    refused(edit(api, "add", "folder:/Volumes/Away/Old", to=1), "refused", "refused",
            engine_words.FAVOURITE_AWAY.format(name="Old"), "library favourites remove folder:/Volumes/Away/Old")
    refused(edit(api, "remove", power, to=1), "bad_args", "usage", engine_words.FAVOURITE_OP)
    refused(edit(api, "move", power, bounce, to=1), "bad_args", "usage", engine_words.FAVOURITE_MOVE_ONE)
    refused(edit(api, "move", power), "bad_args", "usage", engine_words.FAVOURITE_TO)
    refused(edit(api, "move", power, to=0), "bad_args", "usage", engine_words.FAVOURITE_TO)
    refused(edit(api, "move", f"folder:{paths.root.parent}/Crate/House", to=1), "bad_args", "unknown_id",
            engine_words.FAVOURITE_NOT_STORED.format(name="House"))
    refused(edit(api, "move", "folder:/Volumes/Away/Old", to=1), "refused", "refused",
            engine_words.FAVOURITE_AWAY.format(name="Old"), "library favourites remove folder:/Volumes/Away/Old")
    for bad in (["x:y"], [3], "playlist:x", None):  # no list of keys at all: only `call` can send it
        refused(api.edit_favourites("add", bad), "refused", "refused", BAD_FAVOURITES)


def test_a_favourites_edit_answers_busy_when_the_database_is_held_and_refused_with_no_records(lib, api, monkeypatch):
    paths, rows = lib
    monkeypatch.setattr("discjockey.hub.api.BRIEF_WRITE_WAIT_MS", 50)
    other = sqlite3.connect(str(paths.db_file), isolation_level=None)
    other.execute("BEGIN IMMEDIATE")  # a running job's write transaction
    try:
        answer = edit(api, "remove", rows["Powertrance"])
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert (answer["ok"], answer["outcome"], answer["reason"]) == (False, "busy", "library_lock")
    assert stored(paths) == [rows["Powertrance"], rows["Hard_Bounce"]]
    assert edit(api, "remove", rows["Powertrance"])["ok"]  # once the writer is done it works
    paths.db_file.unlink()
    answer = edit(api, "add", "folder:Library/Nope")  # refused before a target is read
    assert (answer["ok"], answer["outcome"], answer["message"]) == (False, "refused", "Discjockey has no records of your library yet, so it can't save that. Quit and open Discjockey again.")


# --- the resolvers ---

def resolved(api, kind, *words):
    answer = api.resolve(kind, list(words))
    return answer["resolved"] if answer["ok"] else (answer["reason"], answer["message"])


def test_a_library_folder_is_the_same_favourite_absolute_or_relative(lib, api):
    paths, _ = lib
    (paths.root / "Library" / "Empty").mkdir()  # a folder of the Library no playlist uses
    absolute, relative = (f"folder:{paths.root}/Library/Empty", "folder:Library/Empty")
    assert resolved(api, "favourite", absolute, relative) == ["folder:Library/Empty"] * 2
    for typed in (f"folder:{paths.root}/Library/Nope", "folder:Library/Nope"):
        assert resolved(api, "favourite", typed) == ("unknown_id", engine_words.NO_FOLDER.format(path=typed[7:]))
    assert (resolved(api, "favourite", f"folder:{paths.root}/Library/Hard_Bounce")
            == resolved(api, "favourite", "folder:Library/Hard_Bounce") == ["folder:Library/Hard_Bounce"])


def test_favourites_add_answers_an_absolute_library_folder_as_it_answers_the_relative_one(lib, capsys):
    """An empty Library folder is no place the Library lists, a playlist's folder is a playlist's: the same refusal
    either way it is typed (it used to be "No folder at ..." when absolute)."""
    paths, _ = lib
    (paths.root / "Library" / "Empty").mkdir()
    before = stored(paths)
    for name in ("Empty", "Hard_Bounce"):
        answers = [run_json(["library", "favourites", "add", f"folder:{where}Library/{name}"], capsys)
                   for where in (f"{paths.root}/", "")]
        assert answers[0][0] == answers[1][0] == BAD_ARGS
        assert answers[0][1]["reason"] == answers[1][1]["reason"] == "unknown_id"
        assert answers[0][1]["message"] == answers[1][1]["message"], name
        assert answers[0][1]["message"] == engine_words.FAVOURITE_NOT_A_PLACE.format(name=name)
        redo = [] if name == "Empty" else [cmd("library favourites add playlist:Hard_Bounce")]  # only a playlist's own folder
        assert [n["run"] for n in answers[0][1]["next"]] == redo
    assert stored(paths) == before


def test_a_favourite_is_a_playlist_by_name_in_any_case_or_a_folder(lib, api):
    paths, rows = lib
    power, bounce = rows["Powertrance"], rows["Hard_Bounce"]
    assert resolved(api, "favourite", "playlist:hard_bounce", "POWERTRANCE", "playlist:Powertrance") == [bounce, power, power]
    crate = f"{paths.root.parent}/Crate"
    assert resolved(api, "favourite", f"folder:{crate}", f"folder:{crate}/House") == [f"folder:{crate}", f"folder:{crate}/House"]
    stored_folder = resolved(api, "favourite", f"folder:{paths.root}/Library/Hard_Bounce")
    assert stored_folder == ["folder:Library/Hard_Bounce"]  # a playlist's folder resolves; `add` refuses it later
    assert resolved(api, "favourite", "all") == ("usage", engine_words.FAVOURITE_WORDS)
    assert resolved(api, "favourite", "unlisted") == ("usage", engine_words.FAVOURITE_WORDS)
    assert resolved(api, "favourite", "kind:retry") == ("usage", engine_words.FAVOURITE_WORDS)
    assert resolved(api, "favourite", "playlist:") == ("usage", engine_words.FAVOURITE_WORDS)
    assert resolved(api, "favourite", "Nothing") == ("unknown_id", engine_words.NO_PLAYLIST.format(name="Nothing"))
    assert resolved(api, "favourite", "folder:Nowhere")[0] == "unknown_id"


def test_a_favourite_that_names_nothing_is_taken_as_typed_when_it_is_stored_or_a_playlists_ref(lib, api):
    paths, rows = lib
    gone = "folder:/Volumes/Away/Old"
    assert resolved(api, "favourite", gone)[0] == "unknown_id"
    stored(paths, [rows["Powertrance"], gone, "playlist:spotify:taken_out"])
    assert resolved(api, "favourite", gone, "playlist:spotify:taken_out") == [gone, "playlist:spotify:taken_out"]
    assert resolved(api, "favourite", "playlist:spotify:never_stored")[0] == "unknown_id"
    ref = rows["Hard_Bounce"].removeprefix("playlist:")
    assert resolved(api, "favourite", f"playlist:{ref}") == [rows["Hard_Bounce"]]  # a playlist's ref, as `sync scope show` prints it


def test_a_crate_is_a_folder_with_music_inside_a_watched_folder(lib, api, tmp_path):
    paths, rows = lib
    crate = tmp_path / "Crate"
    house = str(crate / "House")
    assert resolved(api, "crate", house, f"folder:{house}", "Crate/House", "crate/hoUSE/", "Crate/Techno/../House") == [house] * 5
    assert resolved(api, "crate", "Crate") == ("unknown_id", engine_words.NOT_A_CRATE.format(path="Crate"))  # the watched folder itself
    assert resolved(api, "crate", "Crate/Nope")[0] == "unknown_id"
    assert resolved(api, "crate", str(paths.root / "Library"))[0] == "unknown_id"
    assert resolved(api, "crate", "folder:") == ("usage", engine_words.CRATE_WORDS)
    assert resolved(api, "crate", "  ") == ("usage", engine_words.CRATE_WORDS)


def test_a_crate_is_found_by_a_path_with_a_tilde_and_through_a_link(lib, api, tmp_path, monkeypatch):
    house = str(tmp_path / "Crate" / "House")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert resolved(api, "crate", "~/Crate/House") == [house]
    (tmp_path / "Link").symlink_to(tmp_path / "Crate")
    assert resolved(api, "crate", "Link/House") == [house]


def test_a_crate_in_a_library_with_no_folder_bound_is_taken_as_typed(tmp_path):
    api, _ = make_api(music_root(tmp_path), api_class=CliApi)
    api._bound = None
    assert api._resolve_crate("folder:Crate/House", {}) == "Crate/House"
    assert api._resolve_favourite(" playlist:Nothing ") == "playlist:Nothing"


# --- the words ---

def said(api, method, answer):
    return api.result_words(method, {k: v for k, v in answer.items() if k != "ok"})["message"]


def test_a_favourites_edit_says_what_it_changed_then_what_was_so_already(lib, api):
    paths, rows = lib
    house = f"folder:{paths.root.parent}/Crate/House"
    assert said(api, "edit_favourites", edit(api, "add", house, rows["Powertrance"])) == (
        "Added to your favourites: House. Already in your favourites: Powertrance.")
    assert said(api, "edit_favourites", edit(api, "add", house)) == "Already in your favourites: House. Nothing was changed."
    assert said(api, "edit_favourites", edit(api, "move", house, to=1)) == "House is now favourite 1 of 3."
    assert said(api, "edit_favourites", edit(api, "move", house, to=1)) == (
        "House is favourite 1 of 3 already. Nothing was changed.")
    assert said(api, "edit_favourites", edit(api, "remove", house, rows["Hard_Bounce"], "folder:Library/Nope")) == (
        "Removed from your favourites: House, Hard_Bounce. Not in your favourites: Nope.")
    assert said(api, "edit_favourites", edit(api, "remove", house)) == "Not in your favourites: House. Nothing was changed."
    assert said(api, "edit_favourites", edit(api, "add", house, to=1)) == "House is now favourite 1 of 2."


def test_a_crate_switch_says_the_state_asked_for(lib, api, tmp_path):
    house, techno = str(tmp_path / "Crate" / "House"), str(tmp_path / "Crate" / "Techno")
    assert said(api, "set_crate_shown", api.set_crate_shown(house, True)) == "House shows in the sidebar now."
    assert said(api, "set_crate_shown", api.set_crate_shown(house, False)) == (
        "House is hidden from the sidebar now. Library's filter still finds it; `folder crates show` brings it back.")
    assert said(api, "set_crates_shown", api.set_crates_shown([house, techno], None)) == (
        "2 folders are back to their folder's default: shown.")
    assert said(api, "set_crates_shown", api.set_crates_shown([house, techno], True)) == "2 folders show in the sidebar now."


# --- the commands, end to end ---

NEW = {("library", "favourites", "add"), ("library", "favourites", "remove"), ("library", "favourites", "move"),
       ("folder", "crates", "show"), ("folder", "crates", "hide"), ("folder", "crates", "default")}


def history_of(capsys):
    code, env = run_json(["history"], capsys)
    assert code == OK, env
    return env["data"]


def test_the_new_commands_are_built_and_their_examples_are_made_for_this_fixture(lib):
    rows = [e for e in parser.built() if e.command in NEW]
    assert {e.command for e in rows} == NEW and all(e.example for e in rows)
    for e in rows:
        assert parser.parse(shlex.split(e.example)).command == e.command


@pytest.mark.parametrize("command", sorted(NEW))
def test_every_example_runs_on_this_fixture(lib, capsys, command):
    for e in (e for e in parser.built() if e.command == command):
        code, env = run_json(shlex.split(e.example), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (e.example, env)


def test_favourites_are_edited_from_the_command_line_in_the_engines_words(lib, capsys):
    paths, rows = lib
    house = f"folder:{paths.root.parent}/Crate/House"  # a favourite folder is typed in full: it is no path of the music folder
    code, env = run_json(["library", "favourites", "add", "playlist:Hard_Bounce", house], capsys)
    assert (code, env["outcome"], env["message"]) == (
        OK, "ok", "Added to your favourites: House. Already in your favourites: Hard_Bounce.")
    assert stored(paths) == [rows["Powertrance"], rows["Hard_Bounce"], f"folder:{paths.root.parent}/Crate/House"]
    code, env = run_json(["library", "favourites", "move", house, "--to", "1"], capsys)
    assert (code, env["message"], env["data"]["place"], env["data"]["total"]) == (OK, "House is now favourite 1 of 3.", 1, 3)
    code, env = run_json(["library", "favourites", "move", house, "--to", "1"], capsys)
    assert (code, env["message"]) == (OK, "House is favourite 1 of 3 already. Nothing was changed.")
    code, env = run_json(["library", "favourites", "add", house, "--to", "2"], capsys)
    assert (code, env["message"], env["data"]["place"]) == (OK, "House is now favourite 2 of 3.", 2)
    code, env = run_json(["library", "favourites", "remove", "House", "Powertrance"], capsys)
    assert code == BAD_ARGS and env["reason"] == "unknown_id"  # a bare word is a playlist's name, never a folder's
    code, env = run_json(["library", "favourites", "remove", house, "playlist:powertrance"], capsys)
    assert (code, env["message"]) == (OK, "Removed from your favourites: House, Powertrance.")
    assert stored(paths) == [rows["Hard_Bounce"]]


def test_the_refusals_of_the_favourites_commands_are_bad_args_with_their_words(lib, capsys):
    paths, rows = lib
    house = f"folder:{paths.root.parent}/Crate/House"
    before = stored(paths)
    for argv, reason, words in (
            (["add", "all"], "usage", engine_words.FAVOURITE_WORDS),
            (["add", "folder:Library/Hard_Bounce"], "unknown_id",
             engine_words.FAVOURITE_NOT_A_PLACE.format(name="Hard_Bounce")),
            (["add", "playlist:Hard_Bounce", "playlist:Powertrance", "--to", "1"], "usage", engine_words.FAVOURITE_ONE_PLACE),
            (["move", "playlist:Hard_Bounce", "playlist:Powertrance", "--to", "1"], "usage", engine_words.FAVOURITE_MOVE_ONE),
            (["move", "playlist:Hard_Bounce", "--to", "0"], "usage", engine_words.FAVOURITE_TO),
            (["move", house, "--to", "1"], "unknown_id", engine_words.FAVOURITE_NOT_STORED.format(name="House"))):
        code, env = run_json(["library", "favourites", *argv], capsys)
        assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", reason, words), argv
        assert stored(paths) == before
    code, _, err = run(["library", "favourites", "move", "playlist:Hard_Bounce"], capsys)
    assert code == BAD_ARGS and "--to" in err  # `move` needs its place


def test_a_gone_favourite_can_be_removed_from_the_command_line_but_not_moved(lib, capsys):
    paths, rows = lib
    gone = "folder:/Volumes/Away/Crates/Old"
    stored(paths, [rows["Powertrance"], gone])
    code, env = run_json(["library", "favourites", "move", gone, "--to", "1"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", engine_words.FAVOURITE_AWAY.format(name="Old"))
    code, env = run_json(["library", "favourites", "remove", gone], capsys)
    assert (code, env["message"]) == (OK, "Removed from your favourites: Old.")


def test_a_favourites_command_with_no_records_is_refused_not_saved(lib, capsys):
    paths, _ = lib
    paths.db_file.unlink()
    code, env = run_json(["library", "favourites", "add", "playlist:Hard_Bounce"], capsys)
    assert (code, env["outcome"], env["message"]) == (
        REFUSED, "refused", "Discjockey has no records of your library yet, so it can't save that. Quit and open Discjockey again.")


def test_going_back_to_the_default_says_which_default_applies_to_each_folder():
    defaults = {"/w/big/A": False, "/w/big/B": False, "/w/small/C": True}
    words = lambda paths: CliApi._crates_words(paths, None, defaults)  # noqa: E731
    assert words(["/w/small/C"]) == "C is back to its folder's default: shown."
    assert words(["/w/big/A"]) == ("A is back to its folder's default: hidden, because its folder holds more than 25 "
                                   "folders with music.")
    assert words(["/w/small/C", "/w/small/C"]) == "2 folders are back to their folder's default: shown."
    assert words(["/w/big/A", "/w/big/B"]) == ("2 folders are back to their folder's default: hidden, because their "
                                              "folders hold more than 25 folders with music.")
    assert words(["/w/big/A", "/w/small/C"]) == ("2 folders are back to their folder's default: 1 shown, 1 hidden "
                                                "because their folders hold more than 25 folders with music.")


def test_crates_store_only_the_difference_from_the_default(lib, capsys, tmp_path):
    paths, _ = lib
    house, techno = str(tmp_path / "Crate" / "House"), str(tmp_path / "Crate" / "Techno")
    code, env = run_json(["folder", "crates", "show", "Crate/House"], capsys)
    assert (code, env["message"], overrides(paths)) == (OK, "House shows in the sidebar now.", {})
    code, env = run_json(["folder", "crates", "hide", "Crate/House", "folder:Crate/Techno"], capsys)
    assert (code, env["message"], overrides(paths)) == (OK, engine_words.CRATES_HIDDEN.format(n=2), {house: False, techno: False})
    code, env = run_json(["folder", "crates", "hide", "Crate/House"], capsys)
    assert (code, env["message"]) == (OK, engine_words.CRATES_HIDDEN_ONE.format(name="House"))
    code, env = run_json(["folder", "crates", "default", "Crate/House", "Crate/Techno"], capsys)
    assert (code, env["message"], overrides(paths)) == (OK, engine_words.CRATES_DEFAULT_SHOWN.format(n=2), {})
    _, listed = run_json(["folder", "list"], capsys)
    assert {c["name"]: c["hidden"] for f in listed["data"]["folders"] for c in f["crates"]} == {"House": False, "Techno": False}


def test_a_folder_that_is_no_crate_is_bad_args(lib, capsys, tmp_path):
    paths, _ = lib
    for word in ("Crate", "Crate/Nope", str(paths.root / "Library")):
        code, env = run_json(["folder", "crates", "hide", word], capsys)
        assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "unknown_id"), word
        assert env["message"] == engine_words.NOT_A_CRATE.format(path=word)
    assert overrides(paths) == {}


def test_a_favourites_edit_by_call_says_it_and_nothing_here_enters_the_history(lib, capsys):
    paths, rows = lib
    before = history_of(capsys)
    args = json.dumps({"op": "remove", "keys": [rows["Hard_Bounce"]]})
    code, env = run_json(["call", "edit_favourites", "--args", args], capsys)
    assert (code, env["message"]) == (OK, "Removed from your favourites: Hard_Bounce.")
    run_json(["library", "favourites", "add", "playlist:Hard_Bounce"], capsys)
    run_json(["folder", "crates", "hide", "Crate/House"], capsys)
    assert history_of(capsys) == before


def test_help_names_the_favourites_and_crates_commands_with_their_flags(capsys):
    code, env = run_json(["help", "library", "favourites", "move"], capsys)
    assert code == OK
    [row] = [c for c in env["data"]["commands"] if c["command"] == "library favourites move"]
    assert row["writes"] is True and row["dry_run"] is False and row["flag_values"] == {"--to": "N"}
    assert "playlist:NAME|folder:PATH" in json.dumps(row)


# --- the text pages ---

def test_golden_the_pages_of_the_favourites_and_crates_writes(lib, tmp_path, capsys):
    from test_cli_golden import WRITES, check_golden, golden_page
    house = f"folder:{tmp_path}/Crate/House"
    assert {"library_favourites_add", "library_favourites_move", "folder_crates_hide"} <= set(WRITES)
    for name, line in (("library_favourites_add", ["library", "favourites", "add", "playlist:Hard_Bounce", house]),
                       ("library_favourites_move", ["library", "favourites", "move", house, "--to", "1"]),
                       ("folder_crates_hide", ["folder", "crates", "hide", "Crate/House"])):
        code, page, _, _ = golden_page(line, tmp_path, capsys)
        assert code == OK
        check_golden(name, page)

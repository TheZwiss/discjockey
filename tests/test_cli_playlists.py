"""Issue 39 V4.2b: the commands that change playlists.txt, through the command line, end to end: `playlist add`, `remove`,
`rename`, `move`, `enable`, `disable`, `edit` and `add-liked`. A job's worker runs in this process
(`test_cli_upgrade.inline_workers`). The library is the hub fixture's (`hub_helpers.make_root`: Hard_Bounce and
Powertrance, Powertrance's one song in Hard_Bounce as well) with the playlists read stored (`test_cli_golden.with_read`:
without a read every playlist is unread and no change has files to move). The text pages of `playlist move`,
`playlist rename` (its dry run too) and `playlist add-liked` are pinned by `tests/cli_golden/playlist_{move,rename,rename_plan,add_liked}.txt`."""
from __future__ import annotations

import json
import shlex

import pytest
from hub_helpers import ID1, ID2, PLAYLISTS, QOBUZ_LINK, choose_music, make_root, write
from test_cli_golden import check_golden, golden_page, with_read
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures
from test_hub_api_playlists import SC_SET

from discjockey import playlist_words, playlists_file as pf, words
from discjockey.cli import parser
from discjockey.hub import catalog, plan_store
from discjockey.library import load_state
from discjockey.settings import Account, Settings, save_settings

OK, BAD_ARGS, PARTIAL, REFUSED = 0, 2, 6, 7
HARD = f"https://open.spotify.com/playlist/{ID1}"
POWER = f"https://open.spotify.com/playlist/{ID2}"
COMMANDS = [e for e in parser.built() if e.method in ("save_playlists", "add_liked_music")]


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers):
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    with_read(paths, monkeypatch)
    elsewhere = tmp_path / "elsewhere"  # where a person keeps a list of their own: the folder the command runs in
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    return paths


def liked_music(paths, on=True) -> None:
    save_settings(paths.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}, read_liked_music=on))


def rows(paths) -> list[tuple[str, str, bool]]:
    return [(r.folder, r.ref, r.enabled) for r in pf.load(paths.playlists_file).rows]


def jobs_of(paths) -> list[str]:
    folder = paths.support / "jobs"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def typed(line: dict) -> list[str]:
    """A `next` line as a person types it after the program's path."""
    return shlex.split(line["run"])[1:]


def line_of(env: dict, *start: str) -> list[str]:
    """The words of the first `next` line that starts with `start` (never "the last line": `library scan` may follow)."""
    found = [typed(n) for n in env["next"] if typed(n)[:len(start)] == list(start)]
    assert found, env["next"]
    return found[0]


def folder_on_disk(paths, name: str) -> bool:
    return (paths.root / "Library" / name).exists()


# --- the examples and the words ---

@pytest.mark.parametrize("entry", COMMANDS, ids=lambda e: " ".join(e.command))
def test_every_example_runs_on_the_fixture(entry, lib, tmp_path, capsys):
    (tmp_path / "elsewhere" / "my-playlists.txt").write_text(f"Powertrance = {POWER}\n")
    liked_music(lib)
    code, env = run_json(shlex.split(entry.example), capsys)
    assert code == OK and env["outcome"] == "ok" and env["command"] == " ".join(entry.command), env


def test_the_eight_commands_are_built_and_the_preview_has_no_command():
    assert {" ".join(e.command) for e in COMMANDS} == {f"playlist {w}" for w in (
        "add", "remove", "rename", "move", "enable", "disable", "edit", "add-liked")}
    assert catalog.entry_of("preview_playlist_change", "").command == ()


@pytest.mark.parametrize("line,message", [
    ("playlist move Powertrance", "--to is missing."),
    ("playlist rename Powertrance", "Say which folder: FOLDER."),
    ("playlist remove", "Say which playlist: PLAYLIST."),
    ("playlist edit", "--file is missing."),
    ("playlist add", "Say which url: URL."),
    ("playlist add x --at x", "--at takes a number, not x."),
])
def test_a_line_that_is_incomplete_says_what_is_missing(line, message, lib, capsys):
    code, env = run_json(shlex.split(line), capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", message)
    assert jobs_of(lib) == []


def test_if_version_with_a_dry_run_is_refused_in_the_words_of_the_rule(lib, capsys):
    code, env = run_json(["playlist", "remove", "Powertrance", "--if-version", "a" * 64, "--dry-run"], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "conflicting_flags")
    assert env["message"] == parser.IF_VERSION_ON_DRY_RUN
    code, env = run_json(["playlist", "remove", "Powertrance", "--files", "move", "--dry-run"], capsys)
    assert code == OK  # --files is fine on a dry run: the preview always lists what it answers


# --- the guided flow: a dry run, the line that makes the change, history and its undo ---

# (the line, what playlists.txt holds before it when not the fixture's, the answer to the save question it needs)
CHANGES = {
    "add": (["playlist", "add", SC_SET, "--folder", "A_set", "--at", "2"], None, None),
    "remove": (["playlist", "remove", "Powertrance"], None, None),
    "rename": (["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2"], None, "move"),
    "move": (["playlist", "move", "Powertrance", "--to", "1"], None, "move"),
    "enable": (["playlist", "enable", "Powertrance"], f"# my playlists\nHard_Bounce = {HARD}\n#off# Powertrance = {POWER}\n", None),
    "disable": (["playlist", "disable", "Powertrance"], None, None),
    "edit": (["playlist", "edit", "--file", "other.txt"], None, "move"),  # the list in the other order
}


def start(lib, tmp_path, op: str):
    """The line of `op` with playlists.txt as it needs it; returns (the line, the answer to the save question)."""
    line, before, files = CHANGES[op]
    if before is not None:
        lib.playlists_file.write_text(before)
    (tmp_path / "elsewhere" / "other.txt").write_text(f"Powertrance = {POWER}\nHard_Bounce = {HARD}\n")
    return line, files


@pytest.mark.parametrize("op", CHANGES)
def test_a_dry_runs_next_line_makes_the_change_and_history_offers_the_line_that_undoes_it(op, lib, tmp_path, capsys):
    line, files = start(lib, tmp_path, op)
    original = rows(lib)
    code, env = run_json([*line, "--dry-run"], capsys)
    assert code == OK and rows(lib) == original and jobs_of(lib) == []
    version = pf.load(lib.playlists_file).version
    if files is None:
        [offered] = [w for w in map(typed, env["next"]) if w[:2] == line[:2]]  # (an add may be told to check its link first)
        assert offered[-2:] == ["--if-version", version]
        assert words.APPLY_WHY in [n["why"] for n in env["next"]]
    else:  # a change that puts files elsewhere: one line for each answer
        both = [w for w in map(typed, env["next"]) if w[:2] == line[:2]]
        assert [w[-2:] for w in both] == [["--files", "move"], ["--files", "leave"]] and both[0][-4:-2] == ["--if-version", version]
        [offered] = both[:1]
    code, env = run_json(offered, capsys)  # run as typed
    assert code == OK and env["outcome"] == "ok", env
    assert rows(lib) != original
    code, env = run_json(["history"], capsys)
    undo = next(e["undo"] for e in env["data"]["entries"] if e["kind"] == "operation")
    assert undo.endswith(f"--if-version {pf.load(lib.playlists_file).version}") and undo.startswith("playlist ")
    code, env = run_json([*shlex.split(undo), *(["--files", files] if files else [])], capsys)  # run as typed
    assert code == OK and env["outcome"] == "ok", env
    assert rows(lib) == original  # the (folder, playlist, on or off) of each row, in order
    newer, older = [e for e in run_json(["history"], capsys)[1]["data"]["entries"] if e["kind"] == "operation"]
    assert (older["cant_text"], older["undo"]) == (words.UNDONE, None)  # the line the undo reversed, whatever the change
    assert newer["undo"] and newer["cant_text"] is None  # the undo itself is the newest: a redo


def test_the_undos_of_two_playlist_changes_run_one_after_the_other_through_history(lib, capsys):
    def offered():
        return [e["undo"] for e in run_json(["history"], capsys)[1]["data"]["entries"] if e["kind"] == "operation" and e["undo"]]

    original = rows(lib)
    assert run_json(["playlist", "disable", "Powertrance"], capsys)[0] == OK
    assert run_json(["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--files", "leave"], capsys)[0] == OK
    [newest] = offered()
    assert run_json([*shlex.split(newest), "--files", "leave"], capsys)[0] == OK
    redo, older = offered()  # the undo is the newest (a redo), and the change before the undone one is offered now
    assert older.startswith("playlist enable ")
    assert run_json(shlex.split(older), capsys)[0] == OK
    assert rows(lib) == original
    lines = [e for e in run_json(["history"], capsys)[1]["data"]["entries"] if e["kind"] == "operation"]
    assert [e["cant_text"] for e in lines][-2:] == [words.UNDONE, words.UNDONE]


def test_the_undo_of_a_change_is_refused_after_a_hand_edit_of_the_file(lib, capsys):
    assert run_json(["playlist", "disable", "Powertrance"], capsys)[0] == OK
    undo = next(e["undo"] for e in run_json(["history"], capsys)[1]["data"]["entries"] if e["kind"] == "operation")
    lib.playlists_file.write_text(lib.playlists_file.read_text() + "# a note\n")
    before = lib.playlists_file.read_text()
    code, env = run_json(shlex.split(undo), capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "version_changed")
    assert lib.playlists_file.read_text() == before
    assert [typed(n) for n in env["next"]] == [["playlist", "list"]]


def test_a_rename_dry_run_says_the_folder_carries_the_files_its_batch_counts(lib, capsys):
    """A file in the folder that no playlist song owns moves with the folder: the dry run says so beside the songs
    headline, and the batch counts the same files."""
    write(lib, "Library/Hard_Bounce/stray.aiff", b"mine")
    assert run_json(["library", "scan"], capsys)[0] == OK
    code, env = run_json(["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--dry-run"], capsys)
    assert env["data"]["tidy"]["headline"] == "2 files would sit in a different folder"  # the songs
    [offer] = env["data"]["renames"]
    assert (offer["files"], offer["detail"]) == (
        3, "One folder move carries every file in the folder: 3 files, 2 of them are songs this change moves.")
    code, env = run_json(["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--files", "move"], capsys)
    assert code == OK and [b["moved"] for b in env["data"]["batches"]] == [3]


def test_a_dry_run_counts_the_files_of_the_answer_it_is_given(lib, capsys):
    """`--files`, `--rename`, `--no-rename`, `--move` and `--no-move` reach the dry run: its `tidy.count_text` is the line
    over what that answer would move, while the offers (`items`) stay the same."""
    line = ["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--dry-run"]
    code, env = run_json(line, capsys)
    assert code == OK and env["data"]["tidy"]["count_text"] == "2 files move from Hard_Bounce to Hard_Bounce_2."
    keys = [i["key"] for i in env["data"]["items"]]
    code, env = run_json([*line, "--files", "move", "--no-rename"], capsys)
    assert code == OK and env["data"]["tidy"]["count_text"] == (
        "2 files move: 1 from Hard_Bounce to Hard_Bounce_2, 1 from Hard_Bounce/not_lossless to Hard_Bounce_2/not_lossless.")
    assert [i["key"] for i in env["data"]["items"]] == keys
    code, env = run_json([*line, "--files", "leave"], capsys)
    assert code == OK and env["data"]["tidy"]["count_text"] is None


def test_the_undo_of_a_rename_with_its_files_puts_the_file_and_the_folder_back(lib, capsys):
    original = lib.playlists_file.read_bytes()
    assert run_json(["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--files", "move"], capsys)[0] == OK
    assert folder_on_disk(lib, "Hard_Bounce_2") and not folder_on_disk(lib, "Hard_Bounce")
    entries = run_json(["history"], capsys)[1]["data"]["entries"]
    undo = next(e["undo"] for e in entries if e["kind"] == "operation")  # (the batch that moved the files is a line of its own)
    code, env = run_json([*shlex.split(undo), "--files", "move"], capsys)
    assert code == OK
    assert lib.playlists_file.read_bytes() == original
    assert folder_on_disk(lib, "Hard_Bounce") and not folder_on_disk(lib, "Hard_Bounce_2")


# --- the refusals, each before any job ---

def test_a_stale_version_is_refused_with_the_command_that_lists_the_playlists_and_starts_no_job(lib, capsys):
    code, env = run_json(["playlist", "remove", "Powertrance", "--if-version", "a" * 64], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "version_changed")
    assert env["message"] == playlist_words.PLAYLISTS_VERSION_CHANGED
    assert [typed(n) for n in env["next"]] == [["playlist", "list"]]
    assert len(rows(lib)) == 2 and jobs_of(lib) == []


# each op with a name or link the playlists file would refuse today: a stale line answers version_changed first
STALE_LINES = {
    "add": ["playlist", "add", HARD, "--folder", "A_set"],  # already in the list
    "remove": ["playlist", "remove", "Nope"],
    "rename": ["playlist", "rename", "Nope", "A_set"],
    "move": ["playlist", "move", "Nope", "--to", "1"],
    "enable": ["playlist", "enable", "Nope"],
    "disable": ["playlist", "disable", "Nope"],
    "edit": ["playlist", "edit", "--file", "other.txt"],
}


def test_every_playlist_write_has_a_stale_line_in_this_test():
    assert set(STALE_LINES) == set(CHANGES)


@pytest.mark.parametrize("op", STALE_LINES)
def test_a_stale_version_comes_before_the_name_and_link_checks_of_every_playlist_write(op, lib, tmp_path, capsys):
    (tmp_path / "elsewhere" / "other.txt").write_text(f"Powertrance = {POWER}\n")
    before = lib.playlists_file.read_bytes()
    code, env = run_json([*STALE_LINES[op], "--if-version", "a" * 64], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "version_changed")
    assert [typed(n) for n in env["next"]] == [["playlist", "list"]]
    assert lib.playlists_file.read_bytes() == before and jobs_of(lib) == []
    code, env = run_json([*STALE_LINES[op], "--if-version", pf.load(lib.playlists_file).version], capsys)
    assert env["reason"] != "version_changed"  # the file's own version passes the guard: the checks say their own words


def test_a_version_that_is_none_is_refused_in_its_words(lib, capsys):
    for bad in ("nonsense", "a" * 63, ""):
        code, env = run_json(["playlist", "remove", "Powertrance", "--if-version", bad], capsys)
        assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", words.BAD_PLAYLIST_VERSION)
    assert jobs_of(lib) == []
    version = pf.load(lib.playlists_file).version
    assert run_json(["playlist", "disable", "Powertrance", "--if-version", version.upper()], capsys)[0] == OK  # any case


def test_a_change_that_moves_files_is_refused_without_the_answer_and_says_the_two_lines(lib, capsys):
    before = lib.playlists_file.read_bytes()
    version = pf.load(lib.playlists_file).version
    code, env = run_json(["playlist", "move", "Powertrance", "--to", "1"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_choice")
    assert lib.playlists_file.read_bytes() == before and jobs_of(lib) == []
    base = ["playlist", "move", "Powertrance", "--to", "1", "--if-version", version]
    assert [typed(n) for n in env["next"]] == [[*base, "--files", "move"], [*base, "--files", "leave"]]
    assert [n["why"] for n in env["next"]] == [words.APPLY_MOVE_WHY, words.APPLY_LEAVE_WHY]
    code, env = run_json(typed(env["next"][1]), capsys)  # the second line, as typed: leave the files
    assert code == OK and [r[0] for r in rows(lib)] == ["Powertrance", "Hard_Bounce"]


def test_a_move_that_skips_a_file_is_partial_and_says_so(lib, capsys):
    write(lib, "Library/Powertrance/not_lossless/Armin Hermann - Get Naughty.aiff", b"in the way")  # the destination is taken
    code, env = run_json(["playlist", "move", "Powertrance", "--to", "1", "--files", "move"], capsys)
    assert (code, env["outcome"], env["reason"]) == (PARTIAL, "partial", None)
    assert env["message"] == playlist_words.SAVE_NOT_MOVED_ONE
    [batch] = env["data"]["batches"]
    assert batch["moved"] == 0 and [s["reason"] for s in batch["skipped"]] == ["name_taken"]
    assert [r[0] for r in rows(lib)] == ["Powertrance", "Hard_Bounce"]  # the file is saved
    code, env = run_json(["playlist", "move", "Hard_Bounce", "--to", "1", "--files", "leave"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", None)  # nothing in the way: ok, as before


def test_a_files_answer_that_is_neither_move_nor_leave_is_refused_in_its_words(lib, capsys):
    code, env = run_json(["playlist", "move", "Powertrance", "--to", "1", "--files", "bogus"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", "--files is move or leave, not bogus.")
    assert run_json(["playlist", "move", "Powertrance", "--to", "1", "--files", "LEAVE"], capsys)[0] == OK


def test_a_playlist_that_is_not_listed_is_refused_and_starts_no_job(lib, capsys):
    code, env = run_json(["playlist", "remove", "Nope"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused") and "Nope" in env["message"]
    assert jobs_of(lib) == []


def test_a_relative_file_resolves_against_the_folder_the_command_runs_in_and_a_missing_one_says_so(lib, tmp_path, capsys):
    (tmp_path / "elsewhere" / "list.txt").write_text(f"Hard_Bounce = {HARD}\nPowertrance = {POWER}\nAdded = {SC_SET}\n")
    code, env = run_json(["playlist", "edit", "--file", "list.txt"], capsys)
    assert code == OK and [r[0] for r in rows(lib)] == ["Hard_Bounce", "Powertrance", "Added"]
    code, env = run_json(["playlist", "edit", "--file", "gone.txt"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused")
    assert env["message"] == playlist_words.PLAYLIST_FILE_MISSING.format(path=str(tmp_path / "elsewhere" / "gone.txt"))
    assert len(jobs_of(lib)) == 1  # only the edit that went through
    code, env = run_json(["playlist", "edit", "--file", ""], capsys)
    assert (code, env["message"]) == (BAD_ARGS, words.LOCAL_PATH_MISSING)


def test_an_add_without_a_folder_needs_the_playlist_read_first_and_says_which_command(lib, capsys):
    code, env = run_json(["playlist", "add", SC_SET], capsys)
    assert (code, env["outcome"], env["message"]) == (BAD_ARGS, "bad_args", playlist_words.PLAYLIST_ADD_NEEDS_FOLDER)
    assert [typed(n) for n in env["next"]] == [["playlist", "check", SC_SET]]
    assert jobs_of(lib) == []
    code, env = run_json(["playlist", "add", f"https://open.spotify.com/playlist/{ID1}", "--folder", "Again"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused")  # already listed
    code, env = run_json(["playlist", "add", QOBUZ_LINK, "--folder", "Q", "--off"], capsys)
    assert code == OK and rows(lib)[-1][2] is False


# --- add-liked ---

def test_add_liked_adds_the_line_when_the_choice_is_on_and_says_when_it_is_off(lib, capsys):
    liked_music(lib, on=False)
    code, env = run_json(["playlist", "add-liked"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "setting_off")
    assert jobs_of(lib) == [] and len(rows(lib)) == 2  # refused before any job
    liked_music(lib)
    code, env = run_json(["playlist", "add-liked"], capsys)
    assert code == OK and env["data"] == {"folder": "Liked_music"} and rows(lib)[-1][0] == "Liked_music"
    code, env = run_json(["playlist", "add-liked"], capsys)
    assert (code, env["reason"]) == (REFUSED, "exists") and len(jobs_of(lib)) == 1


# --- the window's own call and the call command ---

def test_call_of_the_save_by_a_change_equals_the_noun_verb_dry_run(lib, capsys):
    _, direct = run_json(["playlist", "remove", "Powertrance", "--dry-run"], capsys)
    args = json.dumps({"op": {"op": "remove", "playlist": "Powertrance"}})
    code, called = run_json(["call", "save_playlists", "--args", args, "--dry-run"], capsys)
    assert code == OK and called == direct and called["command"] == "playlist remove"


def test_call_of_the_save_with_a_version_guard_refuses_a_dry_run_and_checks_it_otherwise(lib, capsys):
    stale = "a" * 64
    args = json.dumps({"op": {"op": "remove", "playlist": "Powertrance"}, "loaded_version": stale})
    code, env = run_json(["call", "save_playlists", "--args", args, "--dry-run"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "conflicting_flags",
                                                                     parser.IF_VERSION_ON_DRY_RUN)
    code, env = run_json(["call", "save_playlists", "--args", args], capsys)  # without --dry-run the version is checked
    assert (env["outcome"], env["reason"]) == ("refused", "version_changed")
    assert [r[0] for r in rows(lib)] == ["Hard_Bounce", "Powertrance"]


def test_call_of_the_whole_list_save_picks_no_entry_and_says_which_key_it_needs(lib, capsys):
    code, env = run_json(["call", "save_playlists", "--args", '{"lines": []}'], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "usage")
    assert env["message"] == "save_playlists needs op.op with one of the values it takes."


def test_call_of_the_preview_reads_nothing_on_the_network(lib, capsys):
    args = json.dumps({"op": {"op": "move", "playlist": "Powertrance", "to": 1}})
    code, env = run_json(["call", "preview_playlist_change", "--args", args], capsys)
    assert code == OK and env["data"]["kind"] == "moves"
    code, env = run_json(["call", "preview_playlist_change", "--args", json.dumps({"read_unread": True})], capsys)
    assert (code, env["reason"]) == (BAD_ARGS, "usage")
    assert env["message"] == ("preview_playlist_change takes read_unread false here, not true. "
                              "This call can't read playlists that are not read yet; `playlist check LINK` reads one.")


# --- help ---

CHOOSING = "[--rename OLD=NEW] [--no-rename] [--move file:N|PATH|TRACK] [--no-move file:N|PATH|TRACK] [--plan plan:ID]"


def test_help_names_the_flags_the_playlist_commands_cannot_run_without(lib, capsys):
    code, env = run_json(["help", "playlist", "move"], capsys)
    row = env["data"]["commands"][0]
    assert [a["name"] for a in row["args"]] == ["loaded_version", "files.choice", "files.renames", "files.no_rename",
                                                "files.moves", "files.no_moves", "op.playlist", "op.to", "plan_id"]
    assert row["required_flags"] == ["--to"] and {a["word"]: a["required"] for a in row["args"]}["--to"] is True
    assert row["usage"] == f"playlist move PLAYLIST --to TO [--if-version VERSION] [--files move|leave] {CHOOSING} [--dry-run] [--limit N] [--offset N]"
    assert row["flag_values"] == {"--to": "TO", "--if-version": "VERSION", "--files": "move|leave", "--rename": "OLD=NEW",
                                  "--move": "file:N|PATH|TRACK", "--no-move": "file:N|PATH|TRACK", "--plan": "plan:ID",
                                  "--limit": "N", "--offset": "N"}  # (its dry run pages its tidy rows)
    row = run_json(["help", "playlist", "rename"], capsys)[1]["data"]["commands"][0]
    assert row["usage"] == f"playlist rename PLAYLIST FOLDER [--if-version VERSION] [--files move|leave] {CHOOSING} [--dry-run] [--limit N] [--offset N]"
    row = run_json(["help", "playlist", "edit"], capsys)[1]["data"]["commands"][0]
    assert row["usage"] == f"playlist edit --file PATH [--if-version VERSION] [--files move|leave] {CHOOSING} [--dry-run] [--limit N] [--offset N]"
    by_flag = {a["word"]: a for a in row["args"]}
    assert (by_flag["--rename"]["many"], by_flag["--move"]["many"], by_flag["--no-move"]["many"]) == (True, True, True)
    assert by_flag["--no-rename"]["type"] == "bool"


def test_help_says_a_flag_the_all_word_stands_in_for_is_not_required(lib, capsys):
    row = run_json(["help", "upgrade", "apply"], capsys)[1]["data"]["commands"][0]
    assert next(a for a in row["args"] if a["word"] == "--way")["required"] is False


# --- the text pages ---

def test_golden_the_pages_of_a_move_a_rename_and_an_add_liked(lib, tmp_path, capsys):
    from test_cli_golden import WRITES
    assert {"playlist_move", "playlist_rename", "playlist_rename_plan", "playlist_add_liked"} <= set(WRITES)
    scrub = ((r"plan:[0-9a-f]{12}", "plan:<id>"),)
    code, page, _, _ = golden_page(["playlist", "move", "Powertrance", "--to", "1", "--dry-run"], tmp_path, capsys, also=scrub)
    assert code == OK
    check_golden("playlist_move", page)
    code, page, _, _ = golden_page(["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--dry-run"], tmp_path, capsys, also=scrub)
    assert code == OK  # a rename's offers: the folder rename and each file, each with its id
    check_golden("playlist_rename_plan", page)
    code, page, _, _ = golden_page(["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--files", "move"], tmp_path, capsys, also=scrub)
    assert code == OK
    check_golden("playlist_rename", page)
    liked_music(lib)
    code, page, _, _ = golden_page(["playlist", "add-liked"], tmp_path, capsys, also=scrub)
    assert code == OK
    check_golden("playlist_add_liked", page)


# --- what the commands need and leave behind ---

NO_LIBRARY_LINES = [shlex.split(e.example) for e in COMMANDS] + [
    ["playlist", "remove", "Powertrance", "--dry-run"],
    ["call", "preview_playlist_change", "--args", json.dumps({"op": {"op": "remove", "playlist": "Powertrance"}})]]


@pytest.mark.parametrize("argv", NO_LIBRARY_LINES, ids=lambda a: " ".join(a[:3]))
def test_the_commands_refuse_without_a_music_folder(argv, capsys, inline_workers):
    code, env = run_json(argv, capsys)  # conftest: an empty support folder, so Setup was never done
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "no_library"), env
    assert "music folder" in env["message"]


def test_a_path_with_a_tilde_is_read_from_the_home_folder(lib, tmp_path, capsys, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "mine.txt").write_text(f"Powertrance = {POWER}\n")
    monkeypatch.setenv("HOME", str(home))
    code, env = run_json(["playlist", "edit", "--file", "~/mine.txt", "--files", "leave"], capsys)
    assert code == OK and [r[0] for r in rows(lib)] == ["Powertrance"], env


def test_no_job_file_holds_a_link_of_the_file_only_the_one_typed(lib, capsys):
    typed_link = f"{SC_SET}/s-AbCdEf123"  # a private SoundCloud set: its token must not reach rows or results
    for argv in (["playlist", "add", typed_link, "--folder", "Private"], ["playlist", "remove", "Powertrance"]):
        assert run_json(argv, capsys)[0] == OK
    files = [p for p in (lib.support / "jobs").rglob("*") if p.is_file()]
    assert files
    for p in files:
        text = p.read_text(errors="replace")
        assert not any(other in text for other in (HARD, POWER, ID1, ID2)), p
    states = [json.loads(p.read_text()) for p in files if p.name == "state.json"]
    given = [{k: v for k, v in s["args"].items() if v is not None} for s in states]  # (the worker's args hold every parameter)
    assert {json.dumps(g, sort_keys=True) for g in given} == {  # the typed changes, no rows
        json.dumps({"op": {"op": "add", "url": typed_link, "folder": "Private"}}, sort_keys=True),
        json.dumps({"op": {"op": "remove", "playlist": "Powertrance"}}, sort_keys=True)} and len(given) == 2


# --- the save question's single choices and `--plan` (V4.3) ---

RENAME = ["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2"]


def dry_run(line, capsys):
    """The dry run of `line`: its data (every offer with its id) and its plan id."""
    code, env = run_json([*line, "--dry-run"], capsys)
    assert code == OK, env
    return env["data"], env["data"]["plan_id"]


def song_paths(paths) -> dict[str, str]:
    from discjockey.library import load_state
    return {k: e["path"] for k, e in load_state(paths)["tracks"].items() if e.get("path")}


def test_a_dry_run_lists_every_offer_with_its_id_and_stores_its_plan(lib, capsys):
    data, plan_id = dry_run(RENAME, capsys)
    assert [i["key"] for i in data["items"]] == ["rename:Hard_Bounce", "file:1", "file:2"]
    rename, *moves = data["items"]
    assert (rename["kind"], rename["from"], rename["to"], rename["files"], rename["file_id"]) == (
        "rename", "Hard_Bounce", "Hard_Bounce_2", 2, None)
    assert [(m["kind"], m["by_rename"], m["ticked"], m["files"]) for m in moves] == [("move", "Hard_Bounce", True, None)] * 2
    assert all(m["from_path"].startswith("Library/Hard_Bounce/") and m["to"].startswith("Hard_Bounce_2") for m in moves)
    assert "plan_extra" not in data  # the plan keeps it: the page and the JSON do not print it twice
    extra = plan_store.load(lib.support, plan_id, str(lib.root)).extra
    assert extra["version"] == pf.load(lib.playlists_file).version and extra["change"]
    assert len(list((lib.support / "plans").iterdir())) == 1 and plan_id.startswith("plan:")


def test_two_changes_with_the_same_offers_are_two_plans(lib, capsys):
    first = dry_run(RENAME, capsys)[1]
    second = dry_run(["playlist", "rename", "Hard_Bounce", "Hard_Typo"], capsys)[1]
    assert first != second
    assert len(list((lib.support / "plans").iterdir())) == 2


def test_a_plan_with_no_files_to_move_still_binds_the_version(lib, capsys):
    data, plan_id = dry_run(["playlist", "disable", "Powertrance"], capsys)
    assert data["items"] == []
    code, env = run_json(["playlist", "disable", "Powertrance", "--plan", plan_id], capsys)
    assert code == OK and [r[2] for r in rows(lib)] == [True, False]


def test_no_rename_moves_the_files_one_by_one_and_the_folder_keeps_its_name(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    code, env = run_json([*RENAME, "--files", "move", "--no-rename", "--plan", plan], capsys)
    assert code == OK, env
    assert [b["title"] for b in env["data"]["batches"]] == ["Saved playlists"] and env["data"]["batches"][0]["moved"] == 2
    assert all(p.startswith("Library/Hard_Bounce_2/") for p in song_paths(lib).values() if "Hard_Bounce" in p)
    assert folder_on_disk(lib, "Hard_Bounce")  # its folder was never renamed
    assert "skipped" not in env["data"] and "new_since_plan" not in env["data"]


def test_the_defaults_of_a_plan_rename_the_folder_and_leave_its_files_to_it(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan], capsys)
    assert code == OK and [b["title"] for b in env["data"]["batches"]] == ["Renamed Hard_Bounce to Hard_Bounce_2"]
    assert folder_on_disk(lib, "Hard_Bounce_2") and not folder_on_disk(lib, "Hard_Bounce")


def test_move_names_the_one_file_to_move_and_the_rest_stay(lib, capsys):
    data, plan = dry_run(RENAME, capsys)
    before = song_paths(lib)
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan, "--no-rename", "--move", "file:2"], capsys)
    assert code == OK, env
    after = song_paths(lib)
    assert [b["moved"] for b in env["data"]["batches"]] == [1]
    assert [k for k in after if after[k] != before[k]] == ["t2"] and "Hard_Bounce_2" in after["t2"]


def test_no_move_leaves_the_named_file_where_it_is(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    before = song_paths(lib)
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan, "--no-rename", "--no-move", "file:2"], capsys)
    assert code == OK, env
    after = song_paths(lib)
    assert [k for k in after if after[k] != before[k]] == ["t1"]


def test_a_rename_named_by_its_old_and_new_name_is_made(lib, capsys):
    code, env = run_json([*RENAME, "--files", "move", "--rename", "hard_bounce=Hard_Bounce_2"], capsys)  # any case
    assert code == OK and [b["title"] for b in env["data"]["batches"]] == ["Renamed Hard_Bounce to Hard_Bounce_2"], env


def test_ids_come_from_standard_input_with_a_dash(lib, capsys, monkeypatch):
    import io
    _, plan = dry_run(RENAME, capsys)
    before = song_paths(lib)
    monkeypatch.setattr("sys.stdin", io.StringIO("file:1\n"))
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan, "--no-rename", "--move", "-"], capsys)
    assert code == OK, env
    after = song_paths(lib)
    assert [k for k in after if after[k] != before[k]] == ["t1"]


def test_a_move_can_be_named_by_the_songs_file_path(lib, capsys):
    paths = song_paths(lib)
    code, env = run_json([*RENAME, "--files", "move", "--no-rename", "--move", paths["t2"],
                          "--move", str(lib.root / paths["t1"])], capsys)  # relative to the music folder, and absolute
    assert code == OK and [b["moved"] for b in env["data"]["batches"]] == [2], env


# each refusal is answered before any job: no job record, nothing written
REFUSALS = {
    "rename_not_offered": (["--files", "move", "--rename", "Hard_Bounce=Typo"], BAD_ARGS, "unknown_id",
                           playlist_words.SAVE_RENAME_NOT_OFFERED.format(old="Hard_Bounce", new="Typo")),
    "rename_and_no_rename": (["--files", "move", "--rename", "Hard_Bounce=Hard_Bounce_2", "--no-rename"], BAD_ARGS,
                             "conflicting_flags", playlist_words.SAVE_RENAME_TWO),
    "move_not_offered": (["--files", "move", "--no-rename", "--move", "file:99"], BAD_ARGS, "unknown_id", None),
    "move_carried_by_a_rename": (["--files", "move", "--move", "file:1"], BAD_ARGS, "conflicting_flags",
                                 playlist_words.SAVE_MOVE_CARRIED.format(file="file:1", old="Hard_Bounce")),
    "move_and_no_move": (["--files", "move", "--no-rename", "--move", "file:1", "--no-move", "file:2"], BAD_ARGS,
                         "conflicting_flags", playlist_words.SAVE_MOVE_TWO),
    "a_pick_without_files": (["--move", "file:1"], BAD_ARGS, "usage", playlist_words.SAVE_PICKS_NEED_MOVE),
    "a_pick_with_leave": (["--files", "leave", "--no-rename"], BAD_ARGS, "conflicting_flags", playlist_words.SAVE_PICKS_NOT_LEAVE),
    "a_bad_rename_word": (["--files", "move", "--rename", "Hard_Bounce"], BAD_ARGS, "usage", words.BAD_FOLDER_RENAME),
    "an_unknown_file": (["--files", "move", "--no-rename", "--move", "file:99"], BAD_ARGS, "unknown_id", words.NO_FILE_ID.format(file="file:99")),
}


@pytest.mark.parametrize("name", REFUSALS)
def test_a_pick_that_names_no_offer_is_refused_before_any_job(name, lib, capsys):
    flags, code, reason, message = REFUSALS[name]
    before = lib.playlists_file.read_bytes()
    got, env = run_json([*RENAME, *flags], capsys)
    assert (got, env["outcome"], env["reason"]) == (code, "bad_args", reason), env
    if message is not None:
        assert env["message"] == message
    assert lib.playlists_file.read_bytes() == before and jobs_of(lib) == [] and folder_on_disk(lib, "Hard_Bounce")


def test_a_plan_of_another_command_is_refused_with_its_dry_run_to_repeat(lib, capsys):
    _, plan = dry_run(["playlist", "move", "Powertrance", "--to", "1"], capsys)
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "unknown_id")
    assert env["message"] == words.PLAN_OTHER_COMMAND.format(other="playlist move", command="playlist rename")
    assert [typed(n) for n in env["next"]] == [["playlist", "rename", "--dry-run"]]
    assert jobs_of(lib) == [] and folder_on_disk(lib, "Hard_Bounce")


def test_a_plan_of_another_change_of_the_same_command_is_refused(lib, capsys):
    _, plan = dry_run(["playlist", "rename", "Hard_Bounce", "Hard_Typo"], capsys)
    before = lib.playlists_file.read_bytes()
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "unknown_id", playlist_words.PLAN_OTHER_CHANGE)
    assert [typed(n) for n in env["next"]] == [[*RENAME, "--dry-run"]]
    assert lib.playlists_file.read_bytes() == before and jobs_of(lib) == []


def test_a_plan_and_an_if_version_that_differ_are_refused(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    code, env = run_json([*RENAME, "--files", "leave", "--plan", plan, "--if-version", "a" * 64], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "conflicting_flags", playlist_words.PLAN_VERSION_TWO)
    version = pf.load(lib.playlists_file).version
    code, env = run_json([*RENAME, "--files", "leave", "--plan", plan, "--if-version", version], capsys)
    assert code == OK  # the same one
    # leave with a plan moves nothing: no batch, the folder and the songs stay, the file holds the renamed line
    assert env["data"]["batches"] == [] and folder_on_disk(lib, "Hard_Bounce") and not folder_on_disk(lib, "Hard_Bounce_2")
    paths = [t["path"] for t in load_state(lib)["tracks"].values() if t.get("path")]
    assert paths and all(x.startswith("Library/Hard_Bounce/") for x in paths)
    assert "Hard_Bounce_2 = " in lib.playlists_file.read_text() and "Hard_Bounce = " not in lib.playlists_file.read_text()


def test_a_plan_made_on_a_file_that_changed_since_is_refused_with_the_dry_run_to_make_a_new_one(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    lib.playlists_file.write_text(lib.playlists_file.read_text() + "# a note\n")
    before = lib.playlists_file.read_bytes()
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "version_changed")
    assert [(typed(n), n["why"]) for n in env["next"]] == [([*RENAME, "--dry-run"], playlist_words.PLAN_STALE_WHY)]
    assert lib.playlists_file.read_bytes() == before and jobs_of(lib) == []


def test_a_plan_does_not_answer_the_save_question(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    code, env = run_json([*RENAME, "--plan", plan], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_choice") and jobs_of(lib) == []


def test_a_file_added_to_a_renamed_folder_since_the_plan_leaves_the_rename_out(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    write(lib, "Library/Hard_Bounce/stray.aiff", b"mine")
    assert run_json(["library", "scan"], capsys)[0] == OK
    code, env = run_json([*RENAME, "--files", "move", "--plan", plan], capsys)
    assert (code, env["outcome"]) == (PARTIAL, "partial"), env
    [skipped] = env["data"]["skipped"]
    assert (skipped["label"], skipped["reason"], skipped["text"]) == ("Hard_Bounce", "changed", "Changed since the list was shown")
    assert folder_on_disk(lib, "Hard_Bounce") and not folder_on_disk(lib, "Hard_Bounce_2")
    assert env["data"]["batches"] == [] or all(b["moved"] == 0 for b in env["data"]["batches"])
    assert env["message"] == f"playlists.txt was saved. {playlist_words.SAVE_NOT_MADE_ONE}"  # a folder: no batch holds it


def test_a_file_moved_by_hand_since_the_plan_is_skipped_and_the_others_move(lib, capsys):
    _, plan = dry_run(RENAME, capsys)
    paths = song_paths(lib)
    (lib.root / "Library" / "Elsewhere").mkdir()
    (lib.root / paths["t2"]).rename(lib.root / "Library" / "Elsewhere" / paths["t2"].rsplit("/", 1)[1])
    assert run_json(["library", "scan"], capsys)[0] == OK
    code, env = run_json([*RENAME, "--files", "move", "--no-rename", "--plan", plan], capsys)
    assert (code, env["outcome"]) == (PARTIAL, "partial"), env
    assert [s["label"] for s in env["data"]["skipped"]] == ["Armin Hermann - Get Naughty.aiff"]
    assert [b["moved"] for b in env["data"]["batches"]] == [1]

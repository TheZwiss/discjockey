"""Issue 39 V4.5: `question list` / `question answer` and `duplicate list` / `duplicate keep` through the command line, end to
end. A job's worker runs in this process (`test_cli_upgrade.inline_workers`). The library is the import's own: three files of
the person's, outside the music folder, in a folder Discjockey watches (`hub_helpers.own_questions`): `Copy 1` and `Copy 2`
of the very same audio (the duplicate group `dup:3-4`, files `file:3` and `file:4`) and `Song 1`, which the playlist song
t4 might be (the question `same:t4~local:3`), with a stored read that holds t4. The engine's own rules (the open check, the
group's records, the preview's targets) are pinned by tests/test_hub_api_write.py; this file pins the words of the line. The
text pages are `tests/cli_golden/{question_list,duplicate_list,question_answer,duplicate_keep_dry_run,duplicate_keep,
duplicate_keep_all}.txt`."""
from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest
from hub_helpers import choose_music, fake_import, music_root, own_questions
from rekordbox_helpers import make_master
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

from discjockey import words
from discjockey.cli import bind, parser
from discjockey.hub import catalog

OK, BAD_ARGS, REFUSED = 0, 2, 7
SCRUB = ((r"plan:[0-9a-f]{12}", "plan:<id>"),)
QUESTION, GROUP, KEEP = "same:t4~local:3", "dup:3-4", "file:3"  # what the fixture below makes (import order: Copy 1, Copy 2, Song 1)


def own_library(tmp_path, monkeypatch, copies=2):
    """The library of this module's words, chosen as the music folder, rekordbox closed with no tracks (also the golden
    harness's, for the pages of `question list` and `duplicate list`). The file `music_root` makes is the music folder: the
    import folder is beside it, which `tmp_path` holds."""
    from test_cli_golden import with_read
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    with_read(paths, monkeypatch)
    own_questions(paths, fake_import(monkeypatch), copies)
    make_master(tmp_path / "rekordbox", [])
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(tmp_path / "rekordbox"))
    return paths


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers):
    return own_library(tmp_path, monkeypatch)


def jobs_of(lib) -> list[str]:
    folder = lib.support / "jobs"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def items(env) -> list[dict]:
    return [i for g in env["data"]["groups"] for i in g["items"]]


def group_of(capsys) -> dict:
    """The duplicate group's pair, as `duplicate list` answers it."""
    return items(run_json(["duplicate", "list"], capsys)[1])[0]["pair"]


def operations(lib) -> str:
    log = lib.reports / "operations.jsonl"
    return log.read_text() if log.exists() else ""


# --- the two reads ---

def test_the_track_page_of_a_duplicate_lists_the_groups_files(lib, capsys):
    code, text, _ = run(["track", "show", "local:1"], capsys)
    assert code == OK
    waiting = text.split("\nWaiting for you\n")[1].split("\n\n")[0].splitlines()
    assert waiting[0].startswith("Duplicate") and waiting[1].split() == ["Path", "Quality", "In", "playlist"]
    assert [line.endswith("LOSSLESS  no") for line in waiting[2:4]] == [True, True]
    assert "same_audio" not in text and "\nMore" not in text and "In To-do" not in text

def test_question_list_and_duplicate_list_are_the_to_do_group_each(lib, capsys):
    api = bind.default()
    for line, key in ((["question", "list"], "same_song"), (["duplicate", "list"], "duplicate")):
        code, env = run_json(line, capsys)
        assert (code, env["outcome"], env["command"]) == (OK, "ok", " ".join(line))
        assert [g["key"] for g in env["data"]["groups"]] == [key]
        assert env["data"] == {k: v for k, v in json.loads(json.dumps(api.todo(filter=key))).items() if k != "ok"}


def test_the_ids_a_person_types_are_the_ones_the_lists_show(lib, capsys):
    [question] = items(run_json(["question", "list"], capsys)[1])
    assert question["pair"]["id"] == QUESTION and question["pair"]["file"]["id"] == f"file:{question['pair']['file']['file_id']}"
    pair = group_of(capsys)
    assert pair["group_id"] == GROUP and [f["id"] for f in pair["files"]] == ["file:3", "file:4"]
    _, out, _ = run(["question", "list"], capsys)
    assert QUESTION in out
    _, out, _ = run(["duplicate", "list"], capsys)
    assert GROUP in out and "file:3" in out and "file:4" in out


def test_neither_list_takes_hidden(lib, capsys):
    for noun in ("question", "duplicate"):
        code, env = run_json([noun, "list", "--hidden"], capsys)
        assert (code, env["outcome"]) == (BAD_ARGS, "bad_args")


# --- question answer ---

def test_answering_yes_links_the_file_and_the_question_is_gone(lib, capsys):
    code, env = run_json(["question", "answer", QUESTION, "yes"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "question answer") and env["job"], env
    assert env["message"] == words.SAME_ANSWERED[True]
    assert items(run_json(["question", "list"], capsys)[1]) == []


def test_answering_no_keeps_them_apart_and_the_words_are_any_case(lib, capsys):
    code, env = run_json(["question", "answer", QUESTION, "No"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SAME_ANSWERED[False])
    assert items(run_json(["question", "list"], capsys)[1]) == []


def test_an_answer_that_is_neither_yes_nor_no_is_a_usage_error_and_no_job(lib, capsys):
    before = jobs_of(lib)
    code, env = run_json(["question", "answer", QUESTION, "maybe"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", words.BAD_SAME_ANSWER.format(text="maybe"))
    assert jobs_of(lib) == before and len(items(run_json(["question", "list"], capsys)[1])) == 1


def test_a_question_that_is_not_open_is_refused_changed_before_any_job(lib, capsys):
    assert run_json(["question", "answer", QUESTION, "yes"], capsys)[0] == OK
    before, log = jobs_of(lib), operations(lib)
    for line in (QUESTION, "same:t9~local:3"):  # answered already; one nobody asked
        code, env = run_json(["question", "answer", line, "no"], capsys)
        assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "changed", words.QUESTION_GONE)
        assert env["next"][0]["run"].endswith("question list")
    assert jobs_of(lib) == before and operations(lib) == log


@pytest.mark.parametrize("line, message", [
    (["question", "answer"], parser.MISSING_WORDS[("question answer", "song_key")]),
    (["question", "answer", QUESTION], parser.MISSING_WORDS[("question answer", "same")]),
])
def test_a_question_answer_without_its_words_says_which(lib, capsys, line, message):
    code, env = run_json(line, capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", message)


def test_a_wrong_kind_of_id_and_a_dry_run_are_refused_as_usage(lib, capsys):
    code, env = run_json(["question", "answer", GROUP, "yes"], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "bad_id_kind")
    code, env = run_json(["question", "answer", QUESTION, "yes", "--dry-run"], capsys)
    assert (code, env["outcome"]) == (BAD_ARGS, "bad_args") and "does not take --dry-run" in env["message"]


# --- duplicate keep ---

def test_a_dry_run_names_what_goes_where_and_makes_no_plan_and_changes_nothing(lib, capsys):
    before, log = jobs_of(lib), operations(lib)
    code, env = run_json(["duplicate", "keep", GROUP, KEEP, "--dry-run"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "duplicate keep"), env
    assert env["message"] == f"{words.KEEP_DRY_ONE} {words.KEEP_NO_UNDO}"
    data = env["data"]
    assert (data["group_id"], data["keep"], [m["id"] for m in data["moves"]]) == (GROUP, KEEP, ["file:4"])
    assert "Superseded" in data["moves"][0]["to"] and "plan_id" not in data
    assert jobs_of(lib) == before and operations(lib) == log
    assert [f["id"] for f in group_of(capsys)["files"]] == ["file:3", "file:4"]


def test_keeping_one_file_moves_the_others_to_superseded_where_the_dry_run_said(lib, capsys):
    preview = run_json(["duplicate", "keep", GROUP, KEEP, "--dry-run"], capsys)[1]["data"]["moves"]
    code, env = run_json(["duplicate", "keep", GROUP, KEEP], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "duplicate keep") and env["job"], env
    assert [r["path"] for r in env["data"]["results"]] == [m["to"] for m in preview]
    assert env["data"]["kept_track"]  # the file that stayed
    assert items(run_json(["duplicate", "list"], capsys)[1]) == []


def test_keep_all_keeps_every_file_and_the_group_is_not_asked_again(lib, capsys):
    shown = [f["path"] for f in group_of(capsys)["files"]]
    log = operations(lib)
    code, env = run_json(["duplicate", "keep", GROUP, "--all"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.KEPT_ALL) and env["job"], env
    assert items(run_json(["duplicate", "list"], capsys)[1]) == []
    assert all(Path(p).is_file() for p in shown) and not (lib.root / "Superseded").exists()  # nothing moved
    assert operations(lib) == log  # and nothing was recorded as a move


def test_keep_all_has_a_dry_run_that_moves_nothing(lib, capsys):
    shown = [f["path"] for f in group_of(capsys)["files"]]
    code, env = run_json(["duplicate", "keep", GROUP, "--all", "--dry-run"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.KEEP_ALL_DRY)
    assert env["data"]["moves"] == [] and env["data"]["keep"] is None and "plan_id" not in env["data"]
    assert all(Path(p).is_file() for p in shown) and not (lib.root / "Superseded").exists()


def test_all_with_a_file_is_conflicting_flags(lib, capsys):
    before = jobs_of(lib)
    code, env = run_json(["duplicate", "keep", GROUP, KEEP, "--all"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "conflicting_flags", parser.KEEP_ALL_WORDS)
    assert jobs_of(lib) == before and len(group_of(capsys)["files"]) == 2


@pytest.mark.parametrize("line, message", [
    (["duplicate", "keep"], parser.MISSING_WORDS[("duplicate keep", "group_id")]),
    (["duplicate", "keep", GROUP], parser.MISSING_WORDS[("duplicate keep", "file_id")]),
    (["duplicate", "keep", GROUP, "--dry-run"], parser.MISSING_WORDS[("duplicate keep", "file_id")]),
])
def test_a_keep_without_its_words_says_which(lib, capsys, line, message):
    code, env = run_json(line, capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", message)


def test_a_file_that_is_not_in_the_group_is_an_unknown_id(lib, capsys):
    before = jobs_of(lib)
    code, env = run_json(["duplicate", "keep", GROUP, "file:9"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "unknown_id", words.NOT_IN_GROUP.format(file="file:9", group=GROUP))
    assert env["next"][0]["run"].endswith("duplicate list") and jobs_of(lib) == before
    code, env = run_json(["duplicate", "keep", GROUP, "9"], capsys)  # the number alone is no id
    assert (code, env["reason"]) == (BAD_ARGS, "unknown_id")


@pytest.mark.parametrize("dry", [[], ["--dry-run"]])
def test_a_group_that_changed_is_refused_changed_with_the_list_next_and_no_job(lib, capsys, dry):
    assert run_json(["duplicate", "keep", GROUP, "--all"], capsys)[0] == OK  # answered Keep all: the group is no group now
    before, log = jobs_of(lib), operations(lib)
    code, env = run_json(["duplicate", "keep", GROUP, KEEP, *dry], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "changed", words.GROUP_CHANGED)
    assert env["next"][0]["run"].endswith("duplicate list") and jobs_of(lib) == before and operations(lib) == log
    code, env = run_json(["duplicate", "keep", GROUP, "--all", *dry], capsys)
    assert (code, env["reason"]) == (REFUSED, "changed") and jobs_of(lib) == before


def test_a_kept_file_gone_from_disk_is_refused_changed_and_nothing_moves(lib, capsys):
    shown = [Path(f["path"]) for f in group_of(capsys)["files"]]
    shown[0].unlink()  # `file:3`, deleted in the Finder: the records don't know yet
    log = operations(lib)
    code, env = run_json(["duplicate", "keep", GROUP, KEEP], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "changed", words.GROUP_CHANGED), env
    assert shown[1].is_file() and not (lib.root / "Superseded").exists()
    assert operations(lib) != log and operations(lib).count('"changed"') == 1  # one `changed` line, no move


def test_a_wrong_kind_of_id_for_the_group_or_the_file_is_bad_id_kind(lib, capsys):
    for line in (["duplicate", "keep", QUESTION, KEEP], ["duplicate", "keep", GROUP, GROUP]):
        code, env = run_json(line, capsys)
        assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "bad_id_kind")


def test_a_dry_run_of_a_bigger_group_pages_its_moves_like_a_read(tmp_path, monkeypatch, inline_workers, capsys):
    paths = own_library(tmp_path, monkeypatch, copies=3)
    group = group_of(capsys)
    assert len(group["files"]) == 3
    code, env = run_json(["duplicate", "keep", group["group_id"], KEEP, "--dry-run", "--limit", "1"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and len(env["data"]["moves"]) == 1, env
    assert env["page"] == {"list": "moves", "offset": 0, "limit": 1, "total": 2, "next_offset": 1}, env
    (row,) = run_json(["help", "duplicate", "keep"], capsys)[1]["data"]["commands"]
    assert row["pages"] == "moves" and {"--limit", "--offset"} <= set(row["flags"]), row
    assert not (paths.root / "Superseded").exists()


# --- the catalogue's rows ---

NEW = [("question", "list"), ("question", "answer"), ("duplicate", "list"), ("duplicate", "keep")]


def test_the_new_commands_are_built_and_their_examples_are_made_for_this_fixture(lib):
    rows = [e for e in parser.built() if e.command in NEW]
    assert {e.command for e in rows} == set(NEW) and all(e.example for e in rows)
    for e in rows:
        assert parser.parse(shlex.split(e.example)).command == e.command


@pytest.mark.parametrize("command", [e for e in NEW])
def test_every_example_runs_on_this_fixture(lib, capsys, command):
    for e in (e for e in parser.built() if e.command == command):
        code, env = run_json(shlex.split(e.example), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (e.example, env)


def test_the_keep_switch_is_all_and_a_file_is_not_required_with_it():
    assert catalog.SWITCHES["duplicate keep"] == ("--all", "keep_duplicates")
    keep = parser.parse(["duplicate", "keep", GROUP, "--all"])
    assert keep.flags.switch and not keep.flags.all and keep.missing is None and "file_id" not in keep.args
    assert not parser.parse(["duplicate", "keep", GROUP, KEEP]).flags.switch


# --- the text pages ---

def test_golden_the_pages_of_the_dry_run_and_of_keeping_one_file(lib, tmp_path, capsys):
    from test_cli_golden import WRITES, check_golden, golden_page
    assert {"duplicate_keep_dry_run", "duplicate_keep"} <= set(WRITES)
    for name, line in (("duplicate_keep_dry_run", ["duplicate", "keep", GROUP, KEEP, "--dry-run"]),
                       ("duplicate_keep", ["duplicate", "keep", GROUP, KEEP])):
        code, page, _, _ = golden_page(line, tmp_path, capsys, also=SCRUB)
        assert code == OK
        check_golden(name, page)


def test_golden_the_pages_of_keeping_every_file_and_of_an_answer(lib, tmp_path, capsys):
    from test_cli_golden import WRITES, check_golden, golden_page
    assert {"duplicate_keep_all", "question_answer"} <= set(WRITES)
    for name, line in (("duplicate_keep_all", ["duplicate", "keep", GROUP, "--all"]),
                       ("question_answer", ["question", "answer", QUESTION, "yes"])):
        code, page, _, _ = golden_page(line, tmp_path, capsys, also=SCRUB)
        assert code == OK
        check_golden(name, page)

"""Issue 39 V4.6b: `version search`, `version preview` and `version use` through the command line, end to end. A job's worker
runs in this process (`test_cli_upgrade.inline_workers`), with the sources faked: the fallback finds one YouTube Music
version of the song, a download writes a stub file (`sources.downloads` records each), the conversion and the audio check are
the fakes of tests/test_hub_api_write.py. The library is the hub fixture's (`hub_helpers.music_root`): t2 is the lossy
song with its file (its current version is the YouTube video `abcdefghijk`). The engine's own rules (the remembered
versions, the checks before a job, the dry run's words, the pacing) are pinned by tests/test_hub_api_write.py; this file
pins the words of the line. The text pages are `tests/cli_golden/{version_search,version_preview,version_use_dry_run,
version_use,version_use_link_dry_run}.txt`."""
from __future__ import annotations

import json
import re
import shlex
import types

import pytest
from hub_helpers import LOSSY, choose_music, music_root
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures
from test_hub_api_write import fake_process, registered_job

from discjockey import candidates, library, models, ops
from discjockey import words as engine_words
from discjockey.cli import bind, parser
from discjockey.hub import api as api_module, ids
from discjockey.models import Candidate

OK, BAD_ARGS, BUSY, REFUSED = 0, 2, 3, 7
STALE = "0000000000"
LINK = "https://music.youtube.com/watch?v=Qx2Lr0vB7sE"
FOUND = Candidate("youtube_music", "Qx2Lr0vB7sE", "Get Naughty", "Armin Hermann - Topic", 268.0, url=LINK)
FOUND_ID = f"cand:{FOUND.key}"
CURRENT_ID = "cand:youtube:abcdefghijk"
SCRUB = ((r"plan:[0-9a-f]{12}", "plan:<id>"), (r"\bjob:[0-9A-Za-z_-]+", "job:<id>"))
NEW = {("version", "search"), ("version", "preview"), ("version", "use")}


class Downloads(list):
    """What the fake fallback was asked to download, `(version key, section)` each."""


@pytest.fixture
def sources():
    """The fake sources: `fallback` (the class a worker's api builds per call) and `downloads`, what it was asked to download."""
    downloads = Downloads()

    class Fallback:  # built per call, as the window's tests do: `downloads` is the one list they share
        def __init__(self, **kw):
            pass

        def search(self, track):
            return [FOUND], []

        def download(self, cand, workdir, progress=None, section=None):
            downloads.append((cand.key, section))
            part = workdir / f"{cand.source}_{cand.id}.webm"
            part.write_bytes(b"downloaded")
            return part

        def lookup(self, source, url):
            return Candidate(source, "Qx2Lr0vB7sE", "Get Naughty", "Armin Hermann", 268.0, url=url)

    return types.SimpleNamespace(downloads=downloads, fallback=Fallback)


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers, sources):  # noqa: F811
    monkeypatch.setattr(ids, "SPOTIFY_ID", re.compile(r"[A-Za-z0-9]{2,22}"))  # t1, t2... pass as song keys
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    headless = bind.headless  # the worker's api (`inline_workers` wrapped it)

    def faked(resolved, **kw):
        api = headless(resolved, **kw)
        api._svc.fallback = sources.fallback
        api._svc.process = fake_process
        return api

    monkeypatch.setattr(bind, "headless", faked)
    monkeypatch.setattr(candidates.audio, "convert_to_aiff", lambda src, dst, **kw: dst.write_bytes(b"AIFF"))
    monkeypatch.setenv(library.SUPPORT_ENV, str(paths.support))
    monkeypatch.chdir(tmp_path)
    return paths


def jobs_of(lib) -> list[str]:
    folder = lib.support / "jobs"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def operations(lib) -> str:
    log = lib.reports / "operations.jsonl"
    return log.read_text() if log.exists() else ""


def tracks(lib) -> dict:
    return library.load_state(lib)["tracks"]


def rev_of(lib, track_id="t2") -> str:
    return models.rev(tracks(lib)[track_id])


def searched(lib, capsys) -> dict:
    """`version search LOSSY`, which remembers its versions so a later line can name one."""
    code, env = run_json(["version", "search", LOSSY], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    return env


def unchanged(lib):
    """The bytes a read or a refusal must leave alone: library.db (the records, the index) and the operations log."""
    return (lib.db_file.read_bytes(), operations(lib))


# --- version search ---

def test_search_lists_the_current_version_first_with_ids_and_is_a_read_job_that_holds_no_lock(lib, sources, capsys):
    before = unchanged(lib)
    env = searched(lib, capsys)
    rows = env["data"]["candidates"]
    assert env["job"] and [(r["cand_id"], r["current"]) for r in rows] == [(CURRENT_ID, True), (FOUND_ID, False)]
    api = bind.default()
    api._svc.fallback = sources.fallback
    assert env["data"] == {k: v for k, v in api.search_candidates("t2").items() if k != "ok"}  # T4: the window's answer
    state = json.loads((lib.support / "jobs" / env["job"] / "state.json").read_text())
    assert state["method"] == "search_candidates" and state["library_lock"] is False and state["status"] == "done"
    assert unchanged(lib) == before and sources.downloads == []  # a search downloads nothing and changes no record


def test_a_search_remembers_what_it_found_by_id(lib, capsys):
    searched(lib, capsys)
    remembered = candidates.remembered(lib, FOUND.key)
    assert remembered is not None and (remembered.title, remembered.url) == ("Get Naughty", LINK)
    assert candidates.remembered(lib, "youtube:abcdefghijk") is not None  # the current version too


# --- version preview ---

def test_preview_answers_a_file_under_the_support_cache_and_its_address(lib, sources, capsys):
    searched(lib, capsys)
    code, env = run_json(["version", "preview", LOSSY, FOUND_ID], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and env["job"]
    path = lib.cache / "previews" / "youtube_music_Qx2Lr0vB7sE.aiff"
    assert env["data"]["path"] == str(path) and path.read_bytes() == b"AIFF"
    assert env["data"]["url"] == path.as_uri()
    assert [key for key, _ in sources.downloads] == [FOUND.key]


def test_preview_of_a_qobuz_version_is_refused_before_any_job(lib, sources, capsys):
    candidates.remember(lib, [Candidate("qobuz", "q9", "Get Naughty", "Armin Hermann", 268.0)])
    before = jobs_of(lib)
    code, env = run_json(["version", "preview", LOSSY, "cand:qobuz:q9"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", engine_words.no_preview_text("qobuz"))
    assert jobs_of(lib) == before and sources.downloads == []


@pytest.mark.parametrize("version, reason, words", (
    ("cand:youtube_music:nope", "unknown_id", engine_words.VERSION_UNKNOWN.format(id="cand:youtube_music:nope")),
    ("cand:spotify:x", "unknown_id", engine_words.VERSION_FORM),
    ("cand:abc", "unknown_id", "is not a version id"),
    ("youtube_music:Qx2Lr0vB7sE", "bad_id_kind", "is a track id, but this command takes a version (cand:SOURCE:ID)")))
def test_a_version_that_is_not_one_is_a_usage_error_in_the_words_of_its_kind(lib, capsys, version, reason, words):
    searched(lib, capsys)
    before = jobs_of(lib)
    for command in (["version", "preview", LOSSY, version], ["version", "use", LOSSY, version]):
        code, env = run_json(command, capsys)
        assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", reason), env
        assert words in env["message"]
    assert jobs_of(lib) == before


def test_a_version_no_search_remembered_or_found_protected_says_to_search_the_song_as_typed(lib, capsys):
    """O1: the words say "run version search for the song"; an agent reads `next`, which carries that command with the
    song's id as typed, for both refusals and both commands."""
    searched(lib, capsys)
    candidates.mark_protected(lib, FOUND.key)
    before = jobs_of(lib)
    search = " version search " + shlex.quote(LOSSY)  # the envelope puts the launcher before the command
    for version, words in (("cand:youtube_music:nope", engine_words.VERSION_UNKNOWN), (FOUND_ID, engine_words.VERSION_PROTECTED)):
        for command in ("preview", "use"):
            code, env = run_json(["version", command, LOSSY, version], capsys)
            assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "unknown_id"), env
            assert env["message"] == words.format(id=version), env
            assert [r["why"] for r in env["next"]] == [engine_words.VERSION_SEARCH_WHY] and env["next"][0]["run"].endswith(search), env
    assert jobs_of(lib) == before


def test_a_version_missing_is_asked_for_in_the_words_of_the_command(lib, capsys):
    for command, words in ((["version", "preview", LOSSY], parser.MISSING_WORDS[("version preview", "candidate")]),
                           (["version", "use", LOSSY], parser.MISSING_WORDS[("version use", "candidate")])):
        code, env = run_json(command, capsys)
        assert (code, env["outcome"], env["message"]) == (BAD_ARGS, "bad_args", words)


# --- version use ---

def test_use_dry_run_says_where_the_file_goes_and_changes_nothing(lib, sources, capsys):
    searched(lib, capsys)
    before, dirs = unchanged(lib), jobs_of(lib)
    code, env = run_json(["version", "use", LOSSY, FOUND_ID, "--dry-run"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    data = env["data"]
    assert data["current"] == LOSSY and data["to"].startswith("Superseded/") and data["rev"] == rev_of(lib)
    assert data["cand_id"] == FOUND_ID and data["link"] is None and "plan_id" not in data
    assert env["message"] == data["words"] and unchanged(lib) == before
    assert jobs_of(lib) == dirs and sources.downloads == [] and (lib.root / LOSSY).is_file()


def test_use_dry_run_of_a_song_of_unknown_length_names_the_length_it_checks(lib, sources, capsys):
    searched(lib, capsys)  # the version ids are remembered
    state = library.load_state(lib)
    state["tracks"]["t2"]["duration_ms"] = None
    library.save_state(lib, state)
    for line, what in ((["version", "use", LOSSY, FOUND_ID], engine_words.song_name(
            {"artist": FOUND.artist, "title": FOUND.title})),
                       (["version", "use", LOSSY, "--link", LINK], engine_words.USE_DRY_LINK)):
        code, env = run_json([*line, "--dry-run"], capsys)
        assert code == OK, env
        assert env["message"].startswith(engine_words.USE_DRY_STATED.format(what=what, source="YouTube Music")), env


def test_use_of_a_link_to_the_current_version_is_refused_before_any_job(lib, sources, capsys):
    before = jobs_of(lib)
    for extra in ([], ["--dry-run"]):
        code, env = run_json(["version", "use", LOSSY, "--link", "https://youtu.be/abcdefghijk", *extra], capsys)
        assert (code, env["outcome"]) == (REFUSED, "refused"), env
        assert env["message"] == ops.CURRENT_VERSION
    assert jobs_of(lib) == before and sources.downloads == []


def test_use_with_the_dry_runs_rev_makes_the_version_the_songs_file_and_moves_the_old_one_where_it_said(lib, sources, capsys):
    searched(lib, capsys)
    old = (lib.root / LOSSY).read_bytes()
    _, dry = run_json(["version", "use", LOSSY, FOUND_ID, "--dry-run"], capsys)
    code, env = run_json(["version", "use", LOSSY, FOUND_ID, "--if-rev", dry["data"]["rev"]], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    record = tracks(lib)["t2"]
    assert env["message"] == engine_words.USED.format(path=record["path"])
    assert record["source_id"] == "Qx2Lr0vB7sE" and (lib.root / record["path"]).is_file()
    assert (lib.root / dry["data"]["to"]).read_bytes() == old  # the old file is where the dry run said
    assert (lib.root / record["path"]).read_bytes() == b"replacement"  # fake_process's file
    assert [key for key, _ in sources.downloads] == [FOUND.key]


def test_use_link_dry_run_names_the_link_and_a_use_without_it_makes_the_file(lib, sources, capsys):
    before = unchanged(lib)
    code, dry = run_json(["version", "use", LOSSY, "--link", LINK, "--dry-run"], capsys)
    assert (code, dry["outcome"]) == (OK, "ok")
    assert dry["data"]["link"] == LINK and dry["data"]["cand_id"] is None and "plan_id" not in dry["data"]
    assert unchanged(lib) == before and sources.downloads == []
    code, env = run_json(["version", "use", LOSSY, "--link", LINK, "--if-rev", dry["data"]["rev"]], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and tracks(lib)["t2"]["source_id"] == "Qx2Lr0vB7sE"
    assert (lib.root / dry["data"]["to"]).is_file()


def test_use_is_refused_before_any_job_in_the_engines_words(lib, sources, capsys):
    searched(lib, capsys)
    candidates.remember(lib, [Candidate("qobuz", "q9", "Get Naughty", "Armin Hermann", 268.0)])
    before = jobs_of(lib)
    code, env = run_json(["version", "use", LOSSY, CURRENT_ID], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", ops.CURRENT_VERSION)
    code, env = run_json(["version", "use", LOSSY, "--link", "https://example.com/song"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", candidates.LINK_HELP)
    code, env = run_json(["version", "use", LOSSY, FOUND_ID, "--if-rev", STALE], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "rev_changed")
    state = library.load_state(lib)
    state["qobuz_usage"]["streak"] = {"failures_in_a_row": 3, "download_failed_in_row": False, "stopped": True}
    library.save_state(lib, state)
    code, env = run_json(["version", "use", LOSSY, "cand:qobuz:q9"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", ops.QOBUZ_PAUSED)
    assert jobs_of(lib) == before and sources.downloads == [] and (lib.root / LOSSY).is_file()


def test_use_takes_one_way_of_naming_the_version_and_no_if_rev_on_a_dry_run(lib, capsys):
    searched(lib, capsys)
    before = jobs_of(lib)
    code, env = run_json(["version", "use", LOSSY, FOUND_ID, "--link", LINK], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "conflicting_flags", parser.SWITCH_WORDS["version use"])
    code, env = run_json(["version", "use", LOSSY, FOUND_ID, "--if-rev", STALE, "--dry-run"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "conflicting_flags", parser.IF_REV_ON_DRY_RUN)
    assert jobs_of(lib) == before


def test_use_has_a_dry_run_and_an_if_rev_but_no_yes_and_its_usage_shows_the_link_and_the_id(lib, capsys):
    code, env = run_json(["help", "version", "use"], capsys)
    assert code == OK
    row = env["data"]["commands"][0]
    assert "[--link URL]" in row["usage"] and "[cand:SOURCE:ID]" in row["usage"] and "--if-rev" in row["usage"]
    assert {"--dry-run", "--link"} <= set(row["flags"]) and "--yes" not in row["flags"] and not row["needs_yes"]


# --- while a sync runs ---

def test_a_search_and_a_use_say_sync_running_while_a_sync_of_another_folder_runs_and_download_nothing(lib, sources, capsys):
    searched(lib, capsys)
    before = unchanged(lib)
    with registered_job(lib, "sync", "start_sync", music="/another/music/folder"):
        for command in (["version", "search", LOSSY], ["version", "use", LOSSY, FOUND_ID]):
            code, env = run_json(command, capsys)
            assert (code, env["outcome"], env["reason"]) == (BUSY, "busy", "sync_running"), env
            assert env["message"] == api_module.SYNC_RUNNING  # its own words, not a `console` / `library_lock` holder's
    assert sources.downloads == [] and unchanged(lib) == before


# --- the catalogue's rows ---

def test_the_new_commands_are_built_and_their_examples_parse(lib):
    rows = [e for e in parser.built() if e.command[:1] == ("version",) and e.command[1:] and e.command in NEW]
    assert {e.command for e in rows} == NEW and all(e.example for e in rows)
    for e in rows:
        assert parser.parse(shlex.split(e.example)).command == e.command


@pytest.mark.parametrize("command", sorted(NEW))
def test_every_example_runs_on_this_fixture(lib, capsys, command):
    searched(lib, capsys)  # an agent searches first: the examples name the version the search lists
    candidates.remember(lib, [FOUND])
    for e in (e for e in parser.built() if e.command == command):
        code, env = run_json(shlex.split(e.example), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (e.example, env)


def test_without_a_music_folder_a_search_and_a_preview_are_refused_for_it(tmp_path, monkeypatch, inline_workers, capsys):  # noqa: F811
    monkeypatch.setenv(library.SUPPORT_ENV, str(tmp_path / "support"))
    for command in (["version", "search", "t2"], ["version", "preview", "t2", FOUND_ID]):
        code, env = run_json(command, capsys)
        assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "no_library")


# --- the text pages ---

def test_golden_the_pages_of_the_four_commands(lib, tmp_path, capsys):
    from test_cli_golden import WRITES, check_golden, golden_page
    searched(lib, capsys)  # the versions are named by what a search remembered
    assert {"version_search", "version_preview", "version_use_dry_run", "version_use", "version_use_link_dry_run"} <= set(WRITES)
    _, dry = run_json(["version", "use", LOSSY, FOUND_ID, "--dry-run"], capsys)
    rev = dry["data"]["rev"]  # the page of the real run must not hold a rev that moves: the record's rev is fixed by the fixture
    for name, line in (("version_search", ["version", "search", LOSSY]),
                       ("version_preview", ["version", "preview", LOSSY, FOUND_ID]),
                       ("version_use_dry_run", ["version", "use", LOSSY, FOUND_ID, "--dry-run"]),
                       ("version_use_link_dry_run", ["version", "use", LOSSY, "--link", LINK, "--dry-run"]),
                       ("version_use", ["version", "use", LOSSY, FOUND_ID, "--if-rev", rev])):
        code, page, _, _ = golden_page(line, tmp_path, capsys, also=SCRUB)
        assert code == OK, page
        check_golden(name, page)


# --- None of these ---

def test_the_command_of_none_of_these_runs_as_printed(lib, capsys):
    _code, env = run_json(["track", "show", LOSSY], capsys)
    offered = {a["id"]: a for a in env["data"]["track"]["actions"]}
    command = shlex.split(offered["reject_current"]["command"])
    before = unchanged(lib)
    code, env = run_json([*command, "--dry-run"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert unchanged(lib) == before

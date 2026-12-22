"""Issue 39 V4.8b (half 2): `tools update`, `tools rollback` and `app install-command` through the command line.

The tools jobs run in this process (`test_cli_upgrade.inline_workers`) against a faked PyPI and a faked `--check-tools`
child (`tools_helpers.FakePyPI` / `CheckRun`, set on the api's services like tests/test_cli_locks.py does); the support
folder is the test's, never a real `tools/`, and nothing reaches the network. The old word `update` says where it went
(tests/test_cli_frame.py). `app install-command` writes only under `tmp_path`: `HOME` is `tmp_path`, `--dir` is under it.
The engine's own cases of the short name are tests/test_short_name.py; the locks of the tools jobs are rows of T10
(`test_cli_locks.DRIVERS`), their pages' goldens are `tests/cli_golden/{tools_update,tools_rollback,app_install_command}.txt`."""
from __future__ import annotations

import os
import re
import shlex
import stat
import threading

import pytest
from hub_helpers import choose_music, make_unbound_api, music_root
from test_cli_golden import check_golden, golden_page
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures
from tools_helpers import CheckRun, FakePyPI, install_update

from discjockey import library, tool_updates, tools, words as engine_words
from discjockey.cli import bind, housekeeping
from discjockey.hub import registry, windows

OK, BAD_ARGS, BUSY, REFUSED, FAILED = 0, 2, 3, 7, 1
OLD, NEW = "2026.10.24", "2999.1.1"


@pytest.fixture
def pypi(monkeypatch, inline_workers):  # noqa: F811
    """The download and the check child of every api the command line binds, faked: `(FakePyPI, CheckRun)`."""
    fetch, check = FakePyPI(NEW), CheckRun()
    real = bind.headless

    def headless(resolved, **kw):
        api = real(resolved, **kw)
        api._svc.fetch, api._svc.run = fetch, check
        return api

    monkeypatch.setattr(bind, "headless", headless)
    return fetch, check


@pytest.fixture
def box(tmp_path, monkeypatch, pypi):
    """A chosen music folder, yt-dlp OLD installed in the support folder: `paths`."""
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    install_update(paths.support, OLD)
    return paths


def cmd(line: str) -> str:
    """A command to run next as the printed answer says it: with the program's path in front."""
    return f"{shlex.quote(housekeeping.command_path())} {line}"


def current(support) -> str:
    return tools.current_folder(support).name


def jobs_of(support) -> list[dict]:
    return registry.Registry(support).list(all=True)


# --- tools update ---

def test_tools_update_says_the_versions_what_comes_next_and_goes_to_the_support_folder_only(box, capsys):
    code, env = run_json(["tools", "update"], capsys)
    assert (code, env["outcome"], env["reason"]) == (OK, "ok", None), env
    assert env["message"] == engine_words.TOOLS_UPDATED.format(was=OLD, now=NEW) and env["job"]
    assert env["data"]["before"] == {"yt-dlp": OLD} and env["data"]["after"] == {"yt-dlp": NEW}
    assert env["data"]["restart"] is False and env["person_steps"] == []  # no window is open: the next command uses it
    assert env["next"] == [{"run": cmd("tools rollback --yes"), "why": engine_words.TOOLS_BACK_WHY.format(was=OLD)}]
    assert current(box.support) == NEW


def test_tools_update_with_a_window_open_says_to_reopen_it(box, capsys):
    window = windows.register(box.support, box.root)
    try:
        code, env = run_json(["tools", "update"], capsys)
    finally:
        window.close()
    assert code == OK and env["data"]["restart"] is True
    assert [s["id"] for s in env["person_steps"]] == ["step:reopen_window"]


def test_tools_update_when_it_is_the_newest_already_changes_nothing_and_offers_no_undo(box, capsys):
    install_update(box.support, NEW)
    code, env = run_json(["tools", "update"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert env["message"] == engine_words.TOOLS_NEWEST.format(now=NEW) and env["next"] == []
    assert current(box.support) == NEW


def test_tools_update_with_no_yt_dlp_of_its_own_yet_says_got(tmp_path, monkeypatch, pypi, capsys):
    """A first update: nothing was installed, so the version before is the built-in one's, and it still names both."""
    choose_music(music_root(tmp_path).root, monkeypatch)
    code, env = run_json(["tools", "update"], capsys)
    assert code == OK and env["data"]["after"] == {"yt-dlp": NEW}
    was = env["data"]["before"]["yt-dlp"]
    assert env["message"] == (engine_words.TOOLS_UPDATED.format(was=was, now=NEW) if was
                              else engine_words.TOOLS_GOT.format(now=NEW))


def test_tools_update_needs_no_music_folder(tmp_path, monkeypatch, pypi, capsys):
    monkeypatch.setenv(library.SUPPORT_ENV, str(tmp_path / "support"))  # none chosen
    code, env = run_json(["tools", "update"], capsys)
    assert (code, env["outcome"], env["reason"]) == (OK, "ok", None), env
    assert current(tmp_path / "support") == NEW


def test_tools_update_offline_is_failed_with_the_reason_offline_and_changes_nothing(box, monkeypatch, capsys):
    def offline(url):
        raise OSError("no network")

    served = bind.headless

    def headless(resolved, **kw):
        api = served(resolved, **kw)
        api._svc.fetch = offline
        return api

    monkeypatch.setattr(bind, "headless", headless)
    code, env = run_json(["tools", "update"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "offline"), env
    assert env["message"] == tool_updates.OFFLINE
    assert current(box.support) == OLD and sorted(p.name for p in tools.tools_root(box.support).iterdir()) == [OLD, "current"]


def test_tools_update_takes_no_dry_run(box, capsys):
    code, env = run_json(["tools", "update", "--dry-run"], capsys)
    assert (code, env["outcome"]) == (BAD_ARGS, "bad_args") and "does not take --dry-run" in env["message"]
    assert current(box.support) == OLD


# --- the one-at-a-time guard (it was the old `update`'s, and is the engine's now: the window gets it too) ---

@pytest.mark.parametrize("method", ["update_tools", "rollback_tools"])
def test_a_tools_job_of_another_process_in_the_registry_makes_both_commands_busy_before_any_job_record(box, capsys, method):
    files = registry.Registry(box.support).create(method, "x", {}, "terminal", {})
    files.update(status="running")
    files.flush()
    try:
        for argv in (["tools", "update"], ["tools", "rollback", "--yes"]):
            before = len(jobs_of(box.support))
            code, env = run_json(argv, capsys)
            assert (code, env["outcome"], env["reason"]) == (BUSY, "busy", "support_lock"), env
            assert env["message"] == engine_words.TOOLS_JOB_RUNNING and env["data"]["holder"]["job"] == files.id
            assert env["job"] is None and len(jobs_of(box.support)) == before  # refused before a job was made
    finally:
        files.update(status="done")
        files.flush()
        files.release_claim()
    assert current(box.support) == OLD
    assert run_json(["tools", "update"], capsys)[1]["outcome"] == "ok"  # the job is over: not refused any more


@pytest.mark.shapes_unchecked  # the tools update is a stub under its real kind
def test_the_windows_own_tools_update_makes_the_terminals_busy_until_it_ends(box, monkeypatch, capsys):
    """S8: a tools update the window started is in the registry (`via: window`) like a terminal's."""
    running, release = threading.Event(), threading.Event()

    def update(support, **kw):
        running.set()
        release.wait(20)
        return {"yt-dlp": OLD}, {"yt-dlp": NEW}, False

    monkeypatch.setattr(tool_updates, "update", update)
    window, _ = make_unbound_api(box.support)
    assert window.update_tools()["ok"] and running.wait(10)
    try:
        code, env = run_json(["tools", "update"], capsys)
        assert (code, env["reason"]) == (BUSY, "support_lock") and env["data"]["holder"]["via"] == "window"
    finally:
        release.set()
        assert window._jobs.wait(10)
    assert run_json(["tools", "update"], capsys)[0] == OK


def test_the_window_is_refused_by_a_terminals_tools_job_too(box):
    files = registry.Registry(box.support).create("update_tools", "x", {}, "terminal", {})
    files.update(status="running")
    files.flush()
    try:
        window, _ = make_unbound_api(box.support)
        answer = window.update_tools()
        assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "busy", "support_lock")
        assert window.rollback_tools()["reason"] == "support_lock"
    finally:
        files.update(status="done")
        files.flush()
        files.release_claim()


# --- tools rollback ---

def test_tools_rollback_without_yes_asks_with_the_confirm_words_once_there_is_something_to_go_back_to(box, capsys):
    assert run_json(["tools", "update"], capsys)[0] == OK
    code, env = run_json(["tools", "rollback"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_yes")
    assert env["message"] == "Go back to the yt-dlp from before the last update? Use this when downloads got worse after it."
    assert current(box.support) == NEW and len(jobs_of(box.support)) == 1  # the update's job only


def test_tools_rollback_with_yes_goes_back_one_step(box, capsys):
    run_json(["tools", "update"], capsys)
    code, env = run_json(["tools", "rollback", "--yes"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert env["message"] == engine_words.TOOLS_BACK.format(was=NEW, now=OLD)
    assert env["next"] == [] and env["data"]["restart"] is False
    assert current(box.support) == OLD


def test_a_second_tools_rollback_is_refused_before_yes_with_no_job_and_no_change(box, capsys):
    run_json(["tools", "update"], capsys)
    assert run_json(["tools", "rollback", "--yes"], capsys)[0] == OK
    jobs = len(jobs_of(box.support))
    for flags in ([], ["--yes"]):
        code, env = run_json(["tools", "rollback", *flags], capsys)
        assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "refused"), env
        assert env["message"] == tool_updates.NOTHING_TO_UNDO and env["job"] is None
    assert current(box.support) == OLD and len(jobs_of(box.support)) == jobs
    yt_dlp = {t["name"]: t for t in run_json(["tools", "status"], capsys)[1]["data"]["download_tools"]}["yt-dlp"]
    assert yt_dlp["previous"] is None


@pytest.mark.parametrize("flags", [[], ["--yes"]])
def test_tools_rollback_with_nothing_to_go_back_to_is_refused_before_yes_is_asked_and_makes_no_job(tmp_path, monkeypatch, pypi,
                                                                                                    capsys, flags):
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    code, env = run_json(["tools", "rollback", *flags], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "refused"), env
    assert env["message"] == tool_updates.NOTHING_TO_UNDO and env["job"] is None
    assert jobs_of(paths.support) == []


def test_tools_rollback_needs_no_music_folder(tmp_path, monkeypatch, pypi, capsys):
    monkeypatch.setenv(library.SUPPORT_ENV, str(tmp_path / "support"))  # none chosen
    code, env = run_json(["tools", "rollback", "--yes"], capsys)  # nothing to go back to: refused, not no_library
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "refused"), env
    assert env["message"] == tool_updates.NOTHING_TO_UNDO and env["job"] is None
    assert jobs_of(tmp_path / "support") == []
    before = run_json(["tools", "update"], capsys)[1]["data"]["before"]["yt-dlp"]
    code, env = run_json(["tools", "rollback", "--yes"], capsys)
    assert (code, env["outcome"], env["reason"]) == (OK, "ok", None), env
    assert env["data"]["after"]["yt-dlp"] == before
    assert tools.current_folder(tmp_path / "support") is None  # back at the built-in yt-dlp


def test_update_is_no_command_and_changes_nothing(box, capsys):
    for argv in (["update"], ["update", "--yes"]):
        code, out, _ = run(argv, capsys)
        assert code == BAD_ARGS
    assert current(box.support) == OLD and jobs_of(box.support) == []


# --- app install-command ---

@pytest.fixture
def home(tmp_path, monkeypatch):
    """`HOME` is `tmp_path` (nothing reaches the real `~/.local/bin`), `PATH` holds the system's folders only, and the
    working folder is `tmp_path`."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_app_install_command_writes_the_script_and_says_how_to_put_its_folder_on_the_path(home, capsys):
    code, env = run_json(["app", "install-command", "--dir", str(home / "bin")], capsys)
    file = home / "bin" / "discjockey"
    assert (code, env["outcome"], env["reason"]) == (OK, "ok", None), env
    assert env["data"] == {"file": str(file), "folder": str(home / "bin"), "runs": housekeeping.command_path(),
                           "on_path": False, "state": "written"}
    assert env["message"] == engine_words.SHORT_NAME_OFF_PATH.format(file=file)
    assert stat.S_IMODE(file.stat().st_mode) == 0o755 and file.read_text().startswith("#!/bin/sh\nexec ")
    step = env["person_steps"][0]
    assert step["id"] == "step:add_to_path" and step["then"] == cmd("where")
    assert step["say"].endswith(f'`export PATH="{home / "bin"}:$PATH"`.')


def test_app_install_command_again_is_already_and_a_folder_on_the_path_needs_no_step(home, monkeypatch, capsys):
    monkeypatch.setenv("PATH", f"/usr/bin:{home / 'bin'}")
    run_json(["app", "install-command", "--dir", "bin"], capsys)  # a relative folder: from where the line is typed
    code, env = run_json(["app", "install-command", "--dir", "bin"], capsys)
    assert (code, env["data"]["state"], env["data"]["on_path"], env["person_steps"]) == (OK, "already", True, [])
    assert env["message"] == engine_words.SHORT_NAME_SAME.format(file=home / "bin" / "discjockey")


def test_without_dir_the_folder_is_dot_local_bin_under_home(home, capsys):
    code, env = run_json(["app", "install-command", "--dry-run"], capsys)
    assert (code, env["data"]["state"], env["data"]["folder"]) == (OK, "would_write", str(home / ".local" / "bin"))
    assert not (home / ".local").exists()  # a dry run makes no folder and no file
    code, env = run_json(["app", "install-command"], capsys)
    assert code == OK and (home / ".local" / "bin" / "discjockey").is_file()


def test_the_dry_run_and_the_write_refuse_a_file_that_is_not_ours_the_same_way(home, capsys):
    (home / "bin").mkdir()
    (home / "bin" / "discjockey").write_text("#!/bin/sh\necho mine\n")
    for flags in ([], ["--dry-run"]):
        code, env = run_json(["app", "install-command", "--dir", str(home / "bin"), *flags], capsys)
        assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "exists"), env
        assert env["message"] == engine_words.SHORT_NAME_NOT_OURS.format(file=home / "bin" / "discjockey")
    assert (home / "bin" / "discjockey").read_text() == "#!/bin/sh\necho mine\n"


def test_a_dir_that_is_a_file_is_a_usage_error(home, capsys):
    (home / "bin").write_text("x")
    code, env = run_json(["app", "install-command", "--dir", str(home / "bin")], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "usage")


def test_the_job_flags_are_refused_and_nothing_is_written(home, capsys):
    code, env = run_json(["app", "install-command", "--dir", "bin", "--wait", "5"], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "usage") and "--wait" in env["message"]
    assert not (home / "bin").exists()


def test_help_describes_app_install_command(capsys):
    code, env = run_json(["help", "app", "install-command"], capsys)
    row = env["data"]["commands"][0]
    assert code == OK and row["command"] == "app install-command" and row["kind"] == "words"
    assert (row["writes"], row["dry_run"], row["flags"], row["flag_values"]) == (True, True, ["--dry-run"], {"--dir": "PATH"})
    assert row["example"] == "app install-command --dry-run" and set(row["reasons"]) >= {"usage", "exists", "failed"}
    assert row["usage"] == "app install-command [--dir PATH] [--dry-run]"
    assert "short name" in row["says"]


def test_the_script_runs_this_program(home, capsys):
    """The one line the script holds is the program `where` prints: the checkout's launcher or the app's binary."""
    run_json(["app", "install-command", "--dir", "bin"], capsys)
    _, where = run_json(["where"], capsys)
    text = (home / "bin" / "discjockey").read_text()
    assert text.splitlines()[1] == f'exec {shlex.quote(where["data"]["command"])} "$@"'


# --- the pages ---

def test_the_pages_of_the_three_commands(box, home, capsys):
    """Goldens (tests/cli_golden): the tools jobs' pages and the short name's, tmp and the program's path scrubbed."""
    from test_cli_golden import WRITES
    assert {"tools_update", "tools_rollback", "app_install_command"} <= set(WRITES)
    program = re.escape(housekeeping.command_path())
    for name, line in (("tools_update", ["tools", "update"]), ("tools_rollback", ["tools", "rollback", "--yes"]),
                       ("app_install_command", ["app", "install-command", "--dir", str(home / "bin")])):
        code, page, _, _ = golden_page(line, home, capsys, also=((program, "<program>"),))
        assert code == OK, name
        check_golden(name, page)
    assert os.path.isfile(home / "bin" / "discjockey")

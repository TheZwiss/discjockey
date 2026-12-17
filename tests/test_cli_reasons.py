"""The `reasons` of `help --json` (issue 39, phase 4): a command's list is what its catalogue columns give it
(`housekeeping.column_reasons`: locks, ids, plan, job, the music folder, a damaged records file) plus what its entry says
it `answers` on its own rules, less what it `never` answers. The columns cannot see what a method refuses on its own, so
these tests hold the lists of EVERY built command against the code of its methods:

- every raise of a problem (`OpProblem` / `Busy`, with its `reason`, else its kind's reason) in a method of `hub/api.py`
  (and the method that answers its `--dry-run`), and in the `HubApi` methods it calls, is in the command's list, unless it
  is named below with why it does not reach the command line;
- every reason an entry declares is raised there (`ValueError` is `refused`), a job's end of a playlist service
  (`catalog.SOURCE_ENDS`: rows of `outcomes.KIND_OUTCOME` that `jobs.problem_of` hands on), or named below with the test
  that pins it.

What the scan cannot catch: a reason raised outside `hub/api.py` (the engine modules: `batches`, `tidy`, `sources`, `run`;
a `Problem` subclass raised there reaches the answer through `jobs.problem_of`), a reason a method gets from a callee that
is no `HubApi` method or module function of `api.py`, and a raise that the command line's own checks make unreachable
(that is what the exemptions say). A reason the engine adds is found only when someone lists it in `answers` and a
test pins it; the tests of each command's refusals (`test_cli_*.py`) are those pins.

`config_invalid` is the one reason the scan cannot see for a whole class of commands (a damaged `library.db` or
`settings.json` raises `StateError` / `SettingsError` deep in the engine, and the answer wrapper makes it a reason), so
`test_a_damaged_records_or_settings_file_is_config_invalid_only_where_help_says_so` runs every built command's example
against each damaged file."""
import ast
import inspect
import json
import shlex

import pytest
from hub_helpers import choose_music, make_root
from test_cli_upgrade import inline_workers  # noqa: F401 - the fixture

import discjockey.cli as cli
from discjockey import library
from discjockey.cli import housekeeping, parser
from discjockey.hub import api as hub_api, catalog, outcomes

# (method, reason) a method raises in a path the command line never takes
UNREACHED = {
    ("refresh", "refused"): "`auto` is the window's own first read: the command fixes `auto` to False",
    ("refresh", "library_lock"): "`_auto_import` after the window's first read: only with `auto`",
    ("start_import", "refused"): "`_store_import_stopped` is guarded by `db_file.exists()`: no records, no refusal",
    ("find_logins", "refused"): "`_account(service)` names no browser: only its unknown-browser branch refuses, `BROWSER_UNKNOWN`",
    ("setup_forget_account", "refused"): "`_account(service)` names no browser: only its unknown-browser branch refuses, `BROWSER_UNKNOWN`",
    ("add_playlist", "exists"): "a listed playlist is refused only with the window's draft `lines`, which the command never sends",
}

# declared reasons the scan cannot see in `api.py`, with the test that pins each
PINNED = {
    ("sync read", "sync_running"): "jobs.start_refresh raises it; tests/test_cli_sync.py (a read while a sync runs)",
    ("sync read", "library_lock"): "jobs.start_refresh: the read runs already",
    ("playlist add-liked", "exists"): "_liked_music_checked; tests/test_cli_playlists.py",
    ("tools update", "offline"): "tool_updates._get; tests/test_cli_tools_app.py",
    ("tools rollback", "refused"): "tool_updates.rollback and CliApi.prejob_rollback_tools; tests/test_cli_tools_app.py",
    ("login qobuz", "refused"): "CliApi.prejob_setup_qobuz_login (no e-mail address, no password); tests/test_cli_logins.py",
}
# the commands that need no music folder and still answer `config_invalid`, by the file that is damaged: they read it
# themselves, so `answers` lists it and the damaged-file test below pins it
READS_DAMAGED = {"library.db": {"login list"},
                 "settings.json": {"settings show", "settings set auto-upgrade", "sync scope off", "sync scope on",
                                   "settings set read-liked-music", "setup skip-import", "login skip", "login sign-out"}}
PINNED[("login qobuz", "config_invalid")] = ("its example is refused first (the damaged-file test sends no password); tests/test_cli_logins.py "
                                              "test_login_qobuz_with_a_damaged_settings_file_is_config_invalid")
PINNED[("login check", "config_invalid")] = ("its example is refused first (no login saved); tests/test_cli_logins.py runs both rows with a "
                                              "saved login and a damaged settings.json (test_login_check_qobuz_with_a_damaged_settings_file_is_config_invalid, "
                                              "test_login_check_youtube_with_a_damaged_settings_file_is_config_invalid)")
PINNED.update({(command, "config_invalid"): "its example reads this Mac's browsers (`NOT_RUN`); tests/test_cli_logins.py runs it "
                                            "with a damaged settings.json" for command in ("login use", "login sign-in")})
# the three words of `_login_words`, which `login use`, `login check` and `login sign-in` share: a check that finds the login
# unusable says what only the person can do. The tests run them through `login use` and `login check` (the check is the same)
LOGIN_WORDS_TESTS = {"browser_sign_in": "test_login_use_without_a_login_in_the_browser_is_needs_person_with_the_sign_in_next",
                     "keychain": "test_an_unreadable_login_says_what_only_the_person_can_do",
                     "full_disk_access": "test_an_unreadable_login_says_what_only_the_person_can_do"}
PINNED.update({(command, reason): f"api._login_words; tests/test_cli_logins.py {test}"
               for command in ("login use", "login check", "login sign-in") for reason, test in LOGIN_WORDS_TESTS.items()})
PINNED[("login check", "browser_sign_in")] += " and test_login_check_youtube_uses_the_saved_browser_and_profile"
PINNED[("login check", "refused")] = ("tests/test_cli_logins.py test_login_check_refuses_a_saved_browser_that_is_not_installed "
                                      "(the saved login's browser is gone)")
PINNED.update({(command, "config_invalid"): "the damaged-file test at the end of this file"
               for commands in READS_DAMAGED.values() for command in commands})


def _api_functions() -> dict[str, list[ast.FunctionDef]]:
    found: dict[str, list[ast.FunctionDef]] = {}
    for node in ast.walk(ast.parse(inspect.getsource(hub_api))):
        if isinstance(node, ast.FunctionDef):
            found.setdefault(node.name, []).append(node)
    return found


FUNCTIONS = _api_functions()


def _raised(method: str, *, value_errors: bool) -> set[str]:
    """The reasons `method` and the functions of `api.py` it calls (`self.x(...)`, `x(...)`) raise as problems."""
    seen = {method}
    todo = [method]
    out: set[str] = set()
    while todo:
        for fn in FUNCTIONS.get(todo.pop(), ()):
            for n in ast.walk(fn):
                if isinstance(n, ast.Raise) and value_errors and isinstance(n.exc, ast.Call) \
                        and getattr(n.exc.func, "id", None) == "ValueError":
                    out.add("refused")
                if not isinstance(n, ast.Call):
                    continue
                f = n.func
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                if name in ("OpProblem", "Busy"):
                    kind = n.args[1].value if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) else (
                        "busy" if name == "Busy" else "failed")
                    reason = next((k.value.value for k in n.keywords if k.arg == "reason"
                                   and isinstance(k.value, ast.Constant)), None)
                    out.add(reason or outcomes.KIND_REASON[kind])
                callee = f.attr if isinstance(f, ast.Attribute) and getattr(f.value, "id", None) == "self" else (
                    f.id if isinstance(f, ast.Name) else None)
                if callee in FUNCTIONS and callee not in seen:
                    seen.add(callee)
                    todo.append(callee)
    return out


def _built() -> list[tuple[str, list[catalog.Entry]]]:
    return [(" ".join(c), entries) for c, entries in sorted(parser.commands().items())]


def _methods_of(e: catalog.Entry) -> list[str]:
    """The methods a command's entry runs: its own and the one that answers its `--dry-run`."""
    return [e.method, *([e.dry_run] if e.dry_run else [])]


def test_the_declared_extras_are_known_reasons_the_columns_do_not_already_give():
    for e in (e for e in catalog.ENTRIES if catalog._is_built(e)):
        label = f"{e.method} {' '.join(e.command)}"
        assert e.answers <= set(outcomes.REASONS) and e.never <= set(outcomes.REASONS), label
        assert not e.answers & housekeeping.column_reasons(e), f"{label}: its columns say that already"
        assert e.never <= housekeeping.column_reasons(e), f"{label}: its columns never give that reason"
        assert not e.answers & e.never, label


def test_every_built_entry_is_in_a_command_the_tests_below_go_through():
    built = {e.command for e in catalog.ENTRIES if catalog._is_built(e) and e.command}
    assert built == set(parser.commands())


@pytest.mark.parametrize("command, entries", _built(), ids=lambda v: v if isinstance(v, str) else "")
def test_a_command_lists_every_reason_its_method_raises(command, entries):
    listed = set(housekeeping.reasons_of(entries))
    for e in entries:
        raised = {r for m in _methods_of(e) for r in _raised(m, value_errors=False)}
        missing = {r for r in raised if r not in listed and (e.method, r) not in UNREACHED}
        assert not missing, f"`{command}` ({e.method}) can answer {sorted(missing)}, its `help` reasons do not say so"


def test_an_unreached_exemption_is_still_raised_by_its_method():
    for method, reason in UNREACHED:
        assert reason in _raised(method, value_errors=False), f"{method} no longer raises {reason}: drop the exemption"


@pytest.mark.parametrize("command, entries", _built(), ids=lambda v: v if isinstance(v, str) else "")
def test_an_extra_is_raised_by_its_method_or_is_the_end_of_a_playlist_job_or_is_pinned(command, entries):
    for e in entries:
        raised = {r for m in _methods_of(e) for r in _raised(m, value_errors=True)}
        for reason in e.answers:
            ends = reason in catalog.SOURCE_ENDS and reason in outcomes.KIND_OUTCOME
            assert reason in raised or ends or (command, reason) in PINNED, (
                f"`{command}` ({e.method}) says it answers {reason}: no raise of it in api.py and no pin")


def test_sync_run_waits_for_rekordbox_and_says_not_set_up(capsys):
    """The two the brief found: `sync run` never answers `rekordbox_open` (its upgrades wait: tests/test_cli_sync_phase.py
    answers `ok`) but answers `not_set_up` when no read was made; its lock still says `rekordbox_lock`."""
    reasons = set(housekeeping.reasons_of(parser.commands()[("sync", "run")]))
    assert "not_set_up" in reasons and "rekordbox_lock" in reasons and "rekordbox_open" not in reasons
    restore = set(housekeeping.reasons_of(parser.commands()[("rekordbox", "restore")]))
    assert "rekordbox_open" in restore  # a command that needs rekordbox closed still says it (tests/test_cli_batch_write.py)


def test_a_command_with_if_rev_says_rev_changed_and_one_without_does_not():
    """`ops.changed` raises `rev_changed` from ops.py, which the scan above does not read: the generated `--if-rev` (the
    method's `expect`) is what says it (`housekeeping.REV_REASONS`)."""
    for command in (("upgrade", "apply"), ("upgrade", "discard"), ("track", "hide"), ("track", "unhide"),
                    ("version", "add-file"), ("version", "reject")):
        assert "rev_changed" in housekeeping.reasons_of(parser.commands()[command]), command
    assert "rev_changed" not in housekeeping.reasons_of(parser.commands()[("track", "never")])
    for e in catalog.ENTRIES:  # a column reason repeats none of `answers`
        assert not set(housekeeping.REV_REASONS) & e.answers, e.command


def test_the_playlist_changes_say_a_stale_version_and_a_choice_only_the_person_makes():
    for op in ("add", "remove", "rename", "move", "enable", "disable", "edit"):
        reasons = set(housekeeping.reasons_of(parser.commands()[("playlist", op)]))
        assert {"needs_choice", "version_changed"} <= reasons, op


# The commands whose own example is not run against a damaged file: they ask the internet or the browsers, which a test
# must not (`playlist check` offline answers `offline` first, `login find` reads the browsers' logins, `app info` asks for
# the newest version), and the window.
NOT_RUN = {"playlist check", "login find", "app info", "app open", "folder add", "login use", "login sign-in"}


@pytest.mark.parametrize("damaged", ["library.db", "settings.json"])
def test_a_damaged_records_or_settings_file_is_config_invalid_only_where_help_says_so(
        damaged, tmp_path, monkeypatch, capsys, inline_workers):
    """`config_invalid` comes from deep in the engine (a `StateError` out of library.db, a `SettingsError` out of
    settings.json), which no scan of `api.py` sees: it is a column reason of every command that works in a music folder
    (`housekeeping.column_reasons`), `never` for those that read neither file, and `answers` for the settings readers that
    need no folder. This runs each command's own example with one of the two files damaged: a command that answers
    `config_invalid` must list it (its example may fail on an id first, which cannot show the opposite). A job that dies
    of a damaged records file is `config_invalid` too, never `crashed`."""
    make_root(tmp_path)
    paths = choose_music(tmp_path, monkeypatch)
    library.open_records(paths)
    (paths.db_file if damaged == "library.db" else paths.settings_file).write_bytes(b"this is not a database" * 100)
    answered = {}
    for command, entries in _built():
        if command in NOT_RUN:
            continue
        argv = shlex.split(next((e.example for e in entries if e.example), ""))
        wait = ["--wait", "20"] if housekeeping.choose(entries).kind in ("J", "RJ") and "--dry-run" not in argv else []
        cli.main([*argv, "--json", *wait])
        env = json.loads(capsys.readouterr().out.splitlines()[0])
        answered[command] = env.get("reason")
        if env.get("reason") == "config_invalid":
            assert "config_invalid" in housekeeping.reasons_of(entries), f"`{command}` answered config_invalid, help does not say so"
        if damaged == "library.db":
            assert env.get("reason") != "crashed", f"`{command}` crashed on a damaged library.db: {env}"
    assert {c for c, reason in answered.items() if reason == "config_invalid"} >= READS_DAMAGED[damaged]

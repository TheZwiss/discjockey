"""The `reasons` of `help --json` (issue 39, phase 4 wave A): a command's list is what its catalogue columns give it
(`housekeeping.column_reasons`: locks, ids, plan, job, the music folder) plus what its entry says it `answers` on its
own rules, less what it `never` answers. The columns cannot see what a method refuses on its own, so these tests hold
the lists against the code of the methods:

- every raise of a problem (`OpProblem` / `Busy`, with its `reason`, else its kind's reason) in a wave A method of
  `hub/api.py`, and in the `HubApi` methods it calls, is in the command's list, unless it is named below with why it does
  not reach the command line;
- every reason an entry declares is raised there (`ValueError` is `refused`), a job's end of a playlist service
  (`catalog.SOURCE_ENDS`: rows of `outcomes.KIND_OUTCOME` that `jobs.problem_of` hands on), or named below with the test
  that pins it.

What they cannot catch: a reason raised outside `hub/api.py` (the engine modules: `batches`, `tidy`, `sources`, `run`;
a `Problem` subclass raised there reaches the answer through `jobs.problem_of`), a reason a method gets from a callee that
is no `HubApi` method or module function of `api.py`, and a raise that the command line's own checks make unreachable
(that is what the exemptions say). A reason the engine adds is found only when someone lists it in `answers` and a
test pins it; the tests of each command's refusals (`test_cli_*.py`) are those pins."""
import ast
import inspect

import pytest

from discjockey.cli import housekeeping, parser
from discjockey.hub import api as hub_api, catalog, outcomes

WAVE_A = {"sync read", "sync run", "playlist add", "playlist remove", "playlist rename", "playlist move",
          "playlist enable", "playlist disable", "playlist edit", "playlist add-liked", "tidy run", "batch undo",
          "import run"}

# (method, reason) a method raises in a path the command line never takes
UNREACHED = {
    ("refresh", "refused"): "`auto` is the window's own first read: the command fixes `auto` to False",
    ("refresh", "library_lock"): "`_auto_import` after the window's first read: only with `auto`",
    ("start_import", "refused"): "`_store_import_stopped` is guarded by `db_file.exists()`: no records, no refusal",
}

# declared reasons the scan cannot see in `api.py`, with the test that pins each
PINNED = {
    ("sync read", "sync_running"): "jobs.start_refresh raises it; tests/test_cli_sync.py (a read while a sync runs)",
    ("sync read", "library_lock"): "jobs.start_refresh: the read runs already",
    ("playlist add-liked", "exists"): "_liked_music_checked; tests/test_cli_playlists.py",
}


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


def _wave_a() -> list[tuple[str, list[catalog.Entry]]]:
    return [(" ".join(c), entries) for c, entries in sorted(parser.commands().items()) if " ".join(c) in WAVE_A]


def test_the_declared_extras_are_known_reasons_the_columns_do_not_already_give():
    for e in (e for e in catalog.ENTRIES if catalog._is_built(e)):
        label = f"{e.method} {' '.join(e.command)}"
        assert e.answers <= set(outcomes.REASONS) and e.never <= set(outcomes.REASONS), label
        assert not e.answers & housekeeping.column_reasons(e), f"{label}: its columns say that already"
        assert e.never <= housekeeping.column_reasons(e), f"{label}: its columns never give that reason"
        assert not e.answers & e.never, label


def test_every_wave_a_command_is_built_and_found():
    assert {c for c, _ in _wave_a()} == WAVE_A


@pytest.mark.parametrize("command, entries", _wave_a(), ids=lambda v: v if isinstance(v, str) else "")
def test_a_wave_a_command_lists_every_reason_its_method_raises(command, entries):
    listed = set(housekeeping.reasons_of(entries))
    for e in entries:
        missing = {r for r in _raised(e.method, value_errors=False)
                   if r not in listed and (e.method, r) not in UNREACHED}
        assert not missing, f"`{command}` ({e.method}) can answer {sorted(missing)}, its `help` reasons do not say so"


def test_an_unreached_exemption_is_still_raised_by_its_method():
    for method, reason in UNREACHED:
        assert reason in _raised(method, value_errors=False), f"{method} no longer raises {reason}: drop the exemption"


@pytest.mark.parametrize("command, entries", _wave_a(), ids=lambda v: v if isinstance(v, str) else "")
def test_a_wave_a_extra_is_raised_by_its_method_or_is_the_end_of_a_playlist_job_or_is_pinned(command, entries):
    for e in entries:
        raised = _raised(e.method, value_errors=True)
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


def test_the_playlist_changes_say_a_stale_version_and_a_choice_only_the_person_makes():
    for op in ("add", "remove", "rename", "move", "enable", "disable", "edit"):
        reasons = set(housekeeping.reasons_of(parser.commands()[("playlist", op)]))
        assert {"needs_choice", "version_changed"} <= reasons, op

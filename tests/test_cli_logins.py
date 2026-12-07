"""Group V4.7a half 1 (issue 39 phase 4, wave B): the login commands that need no password, no OAuth and no browser:
`login skip qobuz|spotify`, `login sign-out youtube|soundcloud|spotify --yes` and `login check qobuz`. The service word
picks the entry (`catalog.match_row`, `parser.matched_entry`: tests/test_hub_catalog.py has the engine's own cases).

Nothing reaches a service or a real browser: Qobuz is a fake the test sets on the api's services (the client's and the
worker's alike), its login is a dummy `config.toml` in the test's own support folder, and every job runs in this process
(`test_cli_upgrade.inline_workers`). A planted `SECRET` (the Qobuz `password_or_token`, the Spotify token's
`refresh_token`) must appear in no answer, no file under `<support>/jobs/` and no golden. The locks rows of these
methods are T10's (`test_cli_locks.DRIVERS`); the pages are `tests/cli_golden/{login_skip,login_sign_out,
login_check_qobuz}.txt`."""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest

from discjockey import library, qobuz, words
from discjockey.cli import bind, parser
from discjockey.hub import catalog
from discjockey.settings import Account, Settings, load_settings, save_settings
from hub_helpers import choose_music, music_root
from test_cli_golden import GOLDEN, check_golden, golden_page
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

OK, BAD_ARGS, REFUSED, FAILED = 0, 2, 7, 1
SECRET = "planted-secret-4f2a"
NEW = {("login", "skip"), ("login", "sign-out"), ("login", "check")}
METHODS = ("setup_skip_qobuz", "setup_skip_spotify", "setup_forget_account", "spotify_sign_out", "qobuz_check_login")


class Qobuz:
    """The Qobuz of a test: what `open_qobuz` does (`opening`, set per test), what a search finds, and the calls made."""

    def __init__(self):
        self.hits, self.opened, self.opening = ["hit"], 0, None

    def open(self, support):
        self.opened += 1
        if self.opening is not None:
            raise self.opening
        return SimpleNamespace(search=lambda query, limit=10: self.hits, close=lambda: None)


@pytest.fixture
def fake_qobuz(monkeypatch):
    return Qobuz()


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers, fake_qobuz):
    """A music folder `tmp_path/music` with its own support folder; Qobuz is `fake_qobuz` for the client's api and the
    worker's, and the pacer asks for no waiting."""
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    monkeypatch.chdir(tmp_path)
    real = bind.headless

    def headless(resolved, **kw):
        api = real(resolved, **kw)
        api._svc.open_qobuz = fake_qobuz.open
        api._svc.pacer = lambda support, emit, token: SimpleNamespace(before_qobuz_search=lambda: None)
        return api
    monkeypatch.setattr(bind, "headless", headless)
    return paths


def save_qobuz_login(support: Path) -> Path:
    """A Qobuz login as the support folder's streamrip config keeps it (the password is the planted secret)."""
    config = support / "streamrip" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'[qobuz]\nemail_or_userid = "dj@example.com"\npassword_or_token = "{SECRET}"\n')
    return config


def save_spotify(support: Path) -> None:
    (support / ".spotify_app.json").write_text(json.dumps({"client_id": "a" * 32, "user": "DJ One"}))
    (support / ".spotify_token.json").write_text(json.dumps({"refresh_token": SECRET}))


def jobs_folder(paths) -> Path:
    return paths.support / "jobs"


def operations(capsys) -> list[dict]:
    """The operation lines of `history` (a settings change is one; a login never is)."""
    return [e for e in run_json(["history"], capsys)[1]["data"]["entries"] if e["kind"] == "operation"]


# --- login skip -----------------------------------------------------------------------------------------------------

def test_login_skip_qobuz_and_spotify_save_the_choice_say_it_and_log_nothing(lib, capsys):
    before = operations(capsys)
    for service, key, message in (("qobuz", "qobuz_skipped", words.QOBUZ_SKIPPED),
                                  ("spotify", "spotify_skipped", words.SPOTIFY_SKIPPED)):
        assert getattr(load_settings(lib.settings_file), key) is False
        code, env = run_json(["login", "skip", service], capsys)
        assert (code, env["outcome"], env["command"], env["message"]) == (OK, "ok", "login skip", message), env
        assert getattr(load_settings(lib.settings_file), key) is True
    assert operations(capsys) == before  # c8.3: a login logs nothing


def test_login_skip_names_the_services_it_takes(lib, capsys):
    code, env = run_json(["login", "skip", "youtube"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "usage", "login skip takes qobuz or spotify, not youtube.")
    code, env = run_json(["login", "skip"], capsys)
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "Say which service: qobuz|spotify.")
    assert not jobs_folder(lib).exists() and not lib.settings_file.exists()
    code, env = run_json(["help", "login", "skip"], capsys)
    [command] = env["data"]["commands"]
    assert command["args"] == [{"name": "service", "word": "qobuz|spotify", "positional": True, "many": False,
                                "required": True, "type": "str", "id": None}]
    assert command["dry_run"] is False and command["needs_yes"] is False


# --- login sign-out -------------------------------------------------------------------------------------------------

def test_login_sign_out_without_yes_asks_with_the_windows_question_and_makes_no_job(lib, capsys):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    save_spotify(lib.support)
    settings, token = lib.settings_file.read_bytes(), (lib.support / ".spotify_token.json").read_bytes()
    for service, key in (("youtube", "login sign-out"), ("spotify", "login sign-out spotify")):
        code, env = run_json(["login", "sign-out", service], capsys)
        assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_yes"), env
        assert env["message"] == catalog.CONFIRM[key] and env["job"] is None
    assert lib.settings_file.read_bytes() == settings and (lib.support / ".spotify_token.json").read_bytes() == token
    assert not jobs_folder(lib).exists()


def test_a_sign_out_of_a_service_it_does_not_know_is_bad_args_before_yes(lib, capsys):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, env = run_json(["login", "sign-out", "qobuz"], capsys)  # no --yes: the word is refused first
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "usage"), env
    assert env["message"] == "login sign-out takes youtube, soundcloud or spotify, not qobuz."
    assert not jobs_folder(lib).exists()
    code, env = run_json(["login", "sign-out", "YouTube", "--yes"], capsys)  # the word is lower-cased
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert "youtube" not in load_settings(lib.settings_file).accounts


def test_login_sign_out_youtube_forgets_the_saved_browser(lib, capsys):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30), "soundcloud": Account("safari", 20)}))
    before = operations(capsys)
    code, env = run_json(["login", "sign-out", "youtube", "--yes"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.LOGIN_FORGOTTEN.format(service="YouTube Premium")), env
    assert env["message"] == "Discjockey no longer uses a YouTube Premium login. Your browser stays signed in."
    assert sorted(load_settings(lib.settings_file).accounts) == ["soundcloud"]
    code, env = run_json(["login", "sign-out", "youtube", "--yes"], capsys)  # none saved any more: the same words
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.LOGIN_FORGOTTEN.format(service="YouTube Premium")), env
    code, env = run_json(["login", "sign-out", "soundcloud", "--yes"], capsys)
    assert env["message"] == words.LOGIN_FORGOTTEN.format(service="SoundCloud Go+") and not load_settings(lib.settings_file).accounts
    assert operations(capsys) == before


def test_login_sign_out_spotify_forgets_the_token_and_keeps_the_client_id(lib, capsys):
    save_spotify(lib.support)
    code, env = run_json(["login", "sign-out", "spotify", "--yes"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SPOTIFY_SIGNED_OUT), env
    assert not (lib.support / ".spotify_token.json").exists()
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": "a" * 32}  # the name goes with the login
    code, env = run_json(["login", "sign-out", "spotify", "--yes"], capsys)  # nothing left to forget: ok, the same words
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SPOTIFY_SIGNED_OUT)


# --- login check qobuz ----------------------------------------------------------------------------------------------

def test_login_check_qobuz_records_a_good_check_and_says_it(lib, capsys, fake_qobuz):
    save_qobuz_login(lib.support)
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.QOBUZ_LOGIN_WORKS), env
    assert load_settings(lib.settings_file).qobuz_last_check["ok"] is True and fake_qobuz.opened == 1


def test_login_check_qobuz_a_search_that_finds_nothing_is_failed_and_recorded(lib, capsys, fake_qobuz):
    save_qobuz_login(lib.support)
    fake_qobuz.hits = []
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        FAILED, "failed", "failed", "Logged in to Qobuz, but a test search found nothing."), env
    assert load_settings(lib.settings_file).qobuz_last_check["problem"] == "search_failed"


def test_login_check_qobuz_rejected_is_failed_with_qobuz_login_failed_and_is_recorded(lib, capsys, fake_qobuz):
    save_qobuz_login(lib.support)
    fake_qobuz.opening = qobuz.QobuzLoginRejected("Qobuz did not accept your login.")
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "qobuz_login_failed"), env
    assert env["message"] == "Qobuz did not accept your login."
    assert load_settings(lib.settings_file).qobuz_last_check["problem"] == "login_failed"


@pytest.mark.parametrize("error, reason", [
    (OSError("Network is unreachable"), "offline"),  # no Qobuz error at all: it could not be reached
    (qobuz.QobuzError("Qobuz did not answer within 30 seconds"), "failed"),  # Qobuz's own words, no reason of its own
])
def test_login_check_qobuz_that_cannot_ask_is_failed_and_records_nothing(lib, capsys, fake_qobuz, error, reason):
    save_qobuz_login(lib.support)
    fake_qobuz.opening = error
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", reason), env
    assert (env["message"] == "Couldn't reach Qobuz to check the login. Check the internet connection and try again.") == (
        reason == "offline")
    assert load_settings(lib.settings_file).qobuz_last_check is None


def test_login_check_qobuz_with_no_qobuz_login_is_refused_not_set_up_before_any_job(lib, capsys, fake_qobuz):
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "not_set_up"), env
    assert env["message"] == "No Qobuz login is saved yet, so there is nothing to check." and env["job"] is None
    assert not jobs_folder(lib).exists() and fake_qobuz.opened == 0 and not lib.settings_file.exists()


def test_the_method_itself_says_not_set_up_when_open_qobuz_finds_no_login(lib, capsys, fake_qobuz):
    """`call` reaches the method without the command's prejob: the method's own answer is the same refusal, recorded
    nowhere (its `JobFinished.problem` is `not_set_up`)."""
    fake_qobuz.opening = qobuz.QobuzNotSetUp("No streamrip config yet.")
    code, env = run_json(["call", "qobuz_check_login"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "not_set_up"), env
    assert env["message"] == "No Qobuz login is saved yet, so there is nothing to check."
    assert not lib.settings_file.exists()


def test_login_check_qobuz_with_a_damaged_settings_file_is_config_invalid(lib, capsys):
    save_qobuz_login(lib.support)
    lib.settings_file.write_bytes(b"this is not json" * 20)
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env


# --- no music folder, no secret -------------------------------------------------------------------------------------

def test_no_login_command_of_this_file_needs_a_music_folder(tmp_path, monkeypatch, capsys, inline_workers, fake_qobuz):
    """Setup works before a folder is chosen: each command answers as it does with one (`catalog.NEEDS_NO_LIBRARY`)."""
    assert set(METHODS) <= catalog.NEEDS_NO_LIBRARY
    support = tmp_path / "support"
    monkeypatch.setenv(library.SUPPORT_ENV, str(support))
    real = bind.headless

    def headless(resolved, **kw):
        api = real(resolved, **kw)
        api._svc.open_qobuz = fake_qobuz.open
        api._svc.pacer = lambda support, emit, token: SimpleNamespace(before_qobuz_search=lambda: None)
        return api
    monkeypatch.setattr(bind, "headless", headless)
    save_qobuz_login(support)
    save_spotify(support)
    for line in ("login skip qobuz", "login skip spotify", "login sign-out youtube --yes", "login sign-out spotify --yes",
                 "login check qobuz"):
        code, env = run_json(shlex.split(line), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (line, env)
    assert not (tmp_path / "music").exists()


def test_no_secret_reaches_an_answer_or_a_job_file(lib, capsys, fake_qobuz):
    save_qobuz_login(lib.support)
    save_spotify(lib.support)
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    seen = []
    for line in ("login check qobuz", "login skip qobuz", "login skip spotify", "login sign-out youtube", "login sign-out qobuz",
                 "login sign-out youtube --yes", "login sign-out spotify --yes", "login skip youtube", "help login check"):
        for flag in (["--json"], []):
            _, out, err = run([*shlex.split(line), *flag], capsys)
            seen += [out, err]
    fake_qobuz.opening = qobuz.QobuzLoginRejected("Qobuz did not accept your login.")
    seen += run(["login", "check", "qobuz", "--json"], capsys)[1:]
    assert not [text for text in seen if SECRET in text]
    files = [p for p in jobs_folder(lib).rglob("*") if p.is_file()]
    assert files and not [p for p in files if SECRET in p.read_text(errors="replace")]
    assert not [p for p in GOLDEN.glob("*.txt") if SECRET in p.read_text()]


# --- the catalogue's rows -------------------------------------------------------------------------------------------

def test_the_new_commands_are_built_and_their_examples_are_made_for_this_fixture(lib):
    rows = [e for e in parser.built() if e.command in NEW]
    assert {e.command for e in rows} == NEW and all(e.example for e in rows)
    assert {e.method for e in rows} == set(METHODS)
    for e in rows:
        assert parser.parse(shlex.split(e.example)).command == e.command


@pytest.mark.parametrize("command", sorted(NEW))
def test_every_example_runs_on_this_fixture(lib, capsys, command):
    save_qobuz_login(lib.support)
    save_spotify(lib.support)
    for e in (e for e in parser.built() if e.command == command):
        code, env = run_json(shlex.split(e.example), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (e.example, env)


# --- the pages ------------------------------------------------------------------------------------------------------

GOLDEN_LINES = {
    "login_skip": ["login", "skip", "qobuz"],
    "login_sign_out": ["login", "sign-out", "youtube", "--yes"],
    "login_check_qobuz": ["login", "check", "qobuz"],
}


@pytest.mark.parametrize("name", sorted(GOLDEN_LINES))
def test_the_page_is_the_golden_text(name, lib, tmp_path, capsys):
    save_qobuz_login(lib.support)
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, page, _, _ = golden_page(GOLDEN_LINES[name], tmp_path, capsys)
    assert code == OK
    check_golden(name, page)

"""Groups V4.7a and V4.7b (issue 39 phase 4, wave B): the login commands. V4.7a: those that need no password and no
OAuth: `login skip qobuz|spotify`, `login sign-out youtube|soundcloud|spotify --yes`, `login check
qobuz|youtube|soundcloud`, `login use youtube|soundcloud --browser B` and `login sign-in youtube|soundcloud --browser B`.
V4.7b: `login qobuz --email E --password-stdin` and `login spotify --client-id ID` (and `login sign-in spotify`). The service
word picks the entry (`catalog.match_row`, `parser.matched_entry`: tests/test_hub_catalog.py has the engine's own cases).

Nothing reaches a service or a real browser: Qobuz and the browsers are fakes the test sets on the api's services (the
client's and the worker's alike: `Browser` here, `browsers.installed` / `browsers.logins` patched, and conftest's guard
fails any test that reads real cookies), a Qobuz login is a dummy `config.toml` in the test's own support folder, and
every job runs in this process (`test_cli_upgrade.inline_workers`). A planted `SECRET` (the Qobuz `password_or_token`, the Spotify token's
`refresh_token`) must appear in no answer, no file under `<support>/jobs/` and no golden. The locks rows of these
methods are T10's (`test_cli_locks.DRIVERS`); the pages are `tests/cli_golden/{login_skip,login_sign_out,
login_check_qobuz}.txt`."""
from __future__ import annotations

import getpass
import io
import json
import os
import shlex
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from discjockey import browsers, library, qobuz, words
from discjockey.cli import bind, call, follow, parser
from discjockey.hub import api as api_mod, catalog, outcomes, registry
from discjockey.sources import spotify
from discjockey.settings import Account, Settings, load_settings, save_settings
from hub_helpers import choose_music, music_root
from test_cli_golden import GOLDEN, check_golden, golden_page
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

OK, BAD_ARGS, REFUSED, FAILED, BUSY = 0, 2, 7, 1, 3
SECRET = "planted-secret-4f2a"
NEEDS_PERSON, STOPPED = 4, 5
NEW = {("login", "skip"), ("login", "sign-out"), ("login", "check"), ("login", "use"), ("login", "sign-in"),
       ("login", "qobuz"), ("login", "spotify")}
METHODS = ("setup_skip_qobuz", "setup_skip_spotify", "setup_forget_account", "spotify_sign_out", "qobuz_check_login",
           "setup_account", "account_sign_in", "setup_qobuz_login", "setup_save_client_id", "setup_spotify_login")
NO_LOGIN = {"readable": True, "problem": None, "profiles": []}


class Qobuz:
    """The Qobuz of a test: what `open_qobuz` does (`opening`, set per test), what a search finds, and the calls made."""

    def __init__(self):
        self.hits, self.opened, self.opening = ["hit"], 0, None

    def open(self, support):
        self.opened += 1
        if self.opening is not None:
            raise self.opening
        return SimpleNamespace(search=lambda query, limit=10: self.hits, close=lambda: None)


class Browser:
    """The browsers of a test: which are installed, what each look at a browser's login finds (`scans`, in order, the last
    one repeats), what a check of the login says, and what was asked (`checked`, `opened`). `on_look(n)` and `on_check()` run
    in the worker, inside the call: a test reads the job's record or presses Stop there."""

    def __init__(self):
        self.installed = ["safari", "chrome", "firefox"]
        self.scans, self.looks = [NO_LOGIN], 0
        self.answer = {"ok": True, "problem": None, "kbps": 256, "detail": ""}
        self.checked, self.opened = [], []
        self.on_look = self.on_check = None
        self.worker_api = None  # the worker's api: its `_jobs.inline_token.cancel()` is Stop

    def logins(self, service, browser, home):
        self.looks += 1
        if self.on_look:
            self.on_look(self.looks)
        return self.scans[min(self.looks, len(self.scans)) - 1]

    def fallback(self, **kw):
        return SimpleNamespace(check_account=self.check_account)

    def check_account(self, service, browser, profile=None, pacer=None):
        self.checked.append((service, browser, profile))
        if self.on_check:
            self.on_check()
        return dict(self.answer)

    def open(self, browser, url, profile=None):
        self.opened.append((browser, url, profile))


def found(*profiles):
    """What a look at a browser finds when a login is in these profiles."""
    return {"readable": True, "problem": None, "profiles": list(profiles)}


@pytest.fixture
def fake_qobuz(monkeypatch):
    return Qobuz()


@pytest.fixture
def fake_browser(monkeypatch):
    browser = Browser()
    monkeypatch.setattr(browsers, "installed", lambda home, apps=None: list(browser.installed))
    monkeypatch.setattr(browsers, "logins", browser.logins)
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    monkeypatch.setattr(api_mod, "_SIGN_IN_TIMEOUT", 3.0)  # a test that forgot to show a login ends in seconds, not ten minutes
    return browser


def fake_services(api, tmp_path, fake_qobuz, fake_browser, **kw):
    """The api's outside world, for the client's and the worker's alike."""
    api._svc.open_qobuz = fake_qobuz.open
    api._svc.pacer = lambda support, emit, token: SimpleNamespace(before_qobuz_search=lambda: None)
    api._svc.fallback = fake_browser.fallback
    api._svc.open_in = fake_browser.open
    api._svc.home = tmp_path / "home"
    if kw.get("job") is not None:
        fake_browser.worker_api = api


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers, fake_qobuz, fake_browser):
    """A music folder `tmp_path/music` with its own support folder; Qobuz and the browsers are the fakes, for the client's
    api and the worker's, and the pacer asks for no waiting."""
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    monkeypatch.chdir(tmp_path)
    real = bind.headless

    def headless(resolved, **kw):
        api = real(resolved, **kw)
        fake_services(api, tmp_path, fake_qobuz, fake_browser, **kw)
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


def job_record(paths) -> dict:
    """The `state.json` of the one job the test ran."""
    [state] = [json.loads(p.read_text()) for p in jobs_folder(paths).glob("*/state.json")]
    return state


def nexts(env) -> list[dict]:
    """What to run next, as the command's own words: the printed line starts with the program's path."""
    prefix = follow.command_path() + " "
    return [{**n, "run": n["run"].removeprefix(prefix)} for n in env["next"]]


def operations(capsys) -> list[dict]:
    """The operation lines of `history` (a settings change is one; a login never is)."""
    return [e for e in run_json(["history"], capsys)[1]["data"]["entries"] if e["kind"] == "operation"]


class Stdin(io.StringIO):
    """A standard input with a say on whether it is a terminal (pytest replaces `sys.stdin`)."""

    def __init__(self, text: str = "", tty: bool = False):
        super().__init__(text)
        self.tty = tty

    def isatty(self) -> bool:
        return self.tty


def give_stdin(monkeypatch, text: str = "", tty: bool = False) -> None:
    monkeypatch.setattr(sys, "stdin", Stdin(text, tty))


@pytest.fixture
def qobuz_logins(monkeypatch):
    """`qobuz.password_login` as a fake that records `(email, password)` and saves nothing (no Qobuz is asked)."""
    made: list[tuple[str, str]] = []
    monkeypatch.setattr(qobuz, "password_login", lambda paths, email, password: made.append((email, password)))
    return made


def saved_check(lib) -> dict | None:
    return load_settings(lib.settings_file).qobuz_last_check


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


def test_a_job_record_keeps_the_service_word_and_the_method_still_gets_none(lib, capsys, monkeypatch):
    """B-5: `args {}` said nothing of which service `login skip qobuz` was about; the worker strips the word again."""
    save_spotify(lib.support)
    assert run_json(["login", "skip", "qobuz"], capsys)[0] == OK
    assert job_record(lib)["args"] == {"service": "qobuz"}
    for path in jobs_folder(lib).glob("*"):
        shutil.rmtree(path)
    assert run_json(["login", "sign-out", "spotify", "--yes"], capsys)[0] == OK
    assert job_record(lib)["args"] == {"service": "spotify"}
    for path in jobs_folder(lib).glob("*"):
        shutil.rmtree(path)
    code, env = run_json(["call", "setup_skip_spotify"], capsys)  # `call` picks the row by the method: the same record
    assert (code, env["outcome"]) == (OK, "ok") and job_record(lib)["args"] == {"service": "spotify"}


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
    for service, method in (("youtube", "setup_forget_account"), ("spotify", "spotify_sign_out")):
        code, env = run_json(["login", "sign-out", service], capsys)
        assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_yes"), env
        assert env["message"] == catalog.confirm_words(catalog.entry_of(method, "login sign-out")) and env["job"] is None
    assert lib.settings_file.read_bytes() == settings and (lib.support / ".spotify_token.json").read_bytes() == token
    assert not jobs_folder(lib).exists()


def test_a_sign_out_of_a_login_that_is_not_saved_is_ok_at_once_and_makes_no_job(lib, capsys):
    """B-2 of the V4.7b rehearsal, and the wave A rule (a write that chooses nothing changes nothing and makes no job):
    signing out of a login that is not saved is the same `ok` with or without `--yes`, says nothing was saved, and the
    check comes before the confirmation. A saved login is still asked about."""
    for service, name in (("youtube", "YouTube Premium"), ("soundcloud", "SoundCloud Go+"), ("spotify", "Spotify")):
        said = words.SIGN_OUT_NOTHING.format(service=name)
        assert said == f"No {name} login was saved: nothing to sign out of."
        for extra in ([], ["--yes"], ["--yes"]):  # the repeat of an agent succeeds too
            code, env = run_json(["login", "sign-out", service, *extra], capsys)
            assert (code, env["outcome"], env["message"]) == (OK, "ok", said), (service, env)
    assert not jobs_folder(lib).exists() and not lib.settings_file.exists()  # no job record, nothing written
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, env = run_json(["login", "sign-out", "soundcloud"], capsys)  # another service saved: still nothing to ask about
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SIGN_OUT_NOTHING.format(service="SoundCloud Go+")), env
    code, env = run_json(["login", "sign-out", "youtube"], capsys)
    assert (code, env["reason"]) == (REFUSED, "needs_yes") and "youtube" in load_settings(lib.settings_file).accounts, env
    assert not jobs_folder(lib).exists()


def test_a_saved_spotify_name_without_a_token_is_still_signed_out(lib, capsys):
    (lib.support / ".spotify_app.json").write_text(json.dumps({"client_id": "a" * 32, "user": "DJ One"}))
    code, env = run_json(["login", "sign-out", "spotify"], capsys)
    assert (code, env["reason"]) == (REFUSED, "needs_yes")
    code, env = run_json(["login", "sign-out", "spotify", "--yes"], capsys)
    assert (code, env["message"]) == (OK, words.SPOTIFY_SIGNED_OUT)
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": "a" * 32}


def test_a_sign_out_with_a_damaged_settings_file_is_config_invalid_before_any_question(lib, capsys):
    lib.settings_file.write_bytes(b"this is not json" * 20)
    code, env = run_json(["login", "sign-out", "youtube"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env


def test_a_refused_sign_out_names_the_line_that_does_it(lib, capsys):
    """Design §4.3: every refusal carries `next`; a `needs_yes` one says the typed line with `--yes` (not the output flags)."""
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, env = run_json(["login", "sign-out", "youtube"], capsys)
    assert (code, env["reason"]) == (REFUSED, "needs_yes")
    assert nexts(env) == [{"run": "login sign-out youtube --yes", "why": words.YES_WHY}]
    code, out, _ = run(["login", "sign-out", "youtube", "--no-color", "--verbose", "--json"], capsys)
    assert nexts(json.loads(out)) == nexts(env)  # the output flags never reach the line
    assert not jobs_folder(lib).exists()


@pytest.mark.parametrize("argv, line", [
    (["batch", "undo", "moves:1", "--limit", "5", "--json"], "batch undo moves:1 --yes"),  # `undo_preview` pages with these
    (["batch", "undo", "moves:1", "--offset=20", "--limit=5"], "batch undo moves:1 --yes"),
    (["--json", "login", "sign-out", "my account"], "login sign-out 'my account' --yes"),  # quoted for a shell
    (["call", "setup_forget_account", "--args", "-"], None),  # reads stdin: not runnable as it stands
    (["call", "setup_forget_account", "--args=-"], None),
    (["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], None),
    (["track", "undo", "-"], None),
])
def test_yes_next_is_the_typed_line_without_paging_and_output_flags_and_none_for_stdin(argv, line):
    refusal = {"outcome": "refused", "reason": "needs_yes", "next": []}
    env = call.yes_next(argv, dict(refusal))
    assert env["next"] == ([] if line is None else [{"run": line, "why": words.YES_WHY}])


def test_yes_next_leaves_every_other_answer_and_a_next_that_is_there_alone():
    named = {"outcome": "refused", "reason": "needs_yes", "next": [{"run": "x", "why": "y"}]}
    assert call.yes_next(["batch", "undo", "moves:1"], named) == named
    other = {"outcome": "refused", "reason": "no_library", "next": []}
    assert call.yes_next(["batch", "undo", "moves:1"], other) == other
    assert call.yes_next(["login", "list"], {"outcome": "ok", "reason": None, "next": []})["next"] == []


# --- login list shows Spotify ----------------------------------------------------------------------------------------

def spotify_of(capsys) -> dict:
    code, env = run_json(["login", "list"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    return env["data"]["spotify"]


def test_login_list_says_how_spotify_stands(lib, capsys):
    """B-1 (design §4.3): the command line shows what Settings shows. The states follow the window's rule."""
    lib.playlists_file.write_text("")  # no playlist line is Spotify's
    assert spotify_of(capsys) == {"state": "not_set_up", "app": False, "user": None, "text": words.SPOTIFY_STATE["not_set_up"],
                                  "tone": "problem", "card_tone": "problem", "title_text": "Not set up",
                                  "note_text": words.SPOTIFY_NOTE["other"], "row_text": "not set up"}
    (lib.support / ".spotify_app.json").write_text(json.dumps({"client_id": "a" * 32}))
    assert spotify_of(capsys) == {"state": "not_connected", "app": True, "user": None,
                                  "text": words.SPOTIFY_STATE["not_connected"], "tone": "problem", "card_tone": "problem",
                                  "title_text": "Not connected", "note_text": words.SPOTIFY_NOTE["other"],
                                  "row_text": "not connected"}
    save_settings(lib.settings_file, Settings(spotify_skipped=True))
    left_out = spotify_of(capsys)
    assert (left_out["state"], left_out["tone"], left_out["card_tone"], left_out["row_text"]) == ("left_out", "none", "default", "left out")  # chosen not to use it, and no line needs it
    assert left_out["note_text"] == words.SPOTIFY_NOTE["left_out"]  # the one state with its own note
    lib.playlists_file.write_text("Hard Bounce = https://open.spotify.com/playlist/0DiscjockeyExampleList\n")
    assert spotify_of(capsys)["state"] == "not_connected"  # a switched-on Spotify line makes the missing login a problem again
    save_spotify(lib.support)
    assert spotify_of(capsys) == {"state": "connected", "app": True, "user": "DJ One", "text": "Connected as DJ One.",
                                  "tone": "good", "card_tone": "good", "title_text": "Connected as DJ One",
                                  "note_text": words.SPOTIFY_NOTE["other"], "row_text": "connected as DJ One"}
    (lib.support / ".spotify_app.json").write_text(json.dumps({"client_id": "a" * 32}))  # a login whose account has no saved name
    assert spotify_of(capsys) == {"state": "connected", "app": True, "user": None, "text": words.SPOTIFY_STATE_NO_NAME,
                                  "tone": "good", "card_tone": "good", "title_text": "Connected",
                                  "note_text": words.SPOTIFY_NOTE["other"], "row_text": "connected"}


def test_login_list_prints_spotify_and_no_secret(lib, capsys):
    save_spotify(lib.support)
    code, out, _ = run(["login", "list"], capsys)
    assert code == OK and "Connected as DJ One." in out and SECRET not in out
    code, out, _ = run(["login", "list", "--json"], capsys)
    assert SECRET not in out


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
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30), "soundcloud": Account("safari", 20)},
                                              read_liked_music=True))
    before = operations(capsys)
    youtube = f"{words.LOGIN_FORGOTTEN.format(service='YouTube Premium')} {words.LIKED_MUSIC_OFF_AFTER_SIGN_OUT}"
    code, env = run_json(["login", "sign-out", "youtube", "--yes"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", youtube), env
    assert env["message"] == ("Discjockey no longer uses a YouTube Premium login. Your browser stays signed in. Reading your "
                              "Liked music is off now. Signing in again does not turn it back on: `settings set read-liked-music on`.")
    assert any(" ".join(e.command) == "settings set read-liked-music" for e in catalog.ENTRIES)  # the command the words name exists
    saved = load_settings(lib.settings_file)
    assert sorted(saved.accounts) == ["soundcloud"] and saved.read_liked_music is False
    jobs = len(list(jobs_folder(lib).glob("*")))
    code, env = run_json(["login", "sign-out", "youtube", "--yes"], capsys)  # none saved any more: ok, says so, no job
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SIGN_OUT_NOTHING.format(service="YouTube Premium")), env
    assert len(list(jobs_folder(lib).glob("*"))) == jobs
    code, env = run_json(["login", "sign-out", "soundcloud", "--yes"], capsys)  # SoundCloud changes no other setting: no Liked music words
    assert env["message"] == words.LOGIN_FORGOTTEN.format(service="SoundCloud Go+") and not load_settings(lib.settings_file).accounts
    assert operations(capsys) == before


def test_login_sign_out_spotify_forgets_the_token_and_keeps_the_client_id(lib, capsys):
    save_spotify(lib.support)
    code, env = run_json(["login", "sign-out", "spotify", "--yes"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SPOTIFY_SIGNED_OUT), env
    assert not (lib.support / ".spotify_token.json").exists()
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": "a" * 32}  # the name goes with the login
    jobs = len(list(jobs_folder(lib).glob("*")))
    code, env = run_json(["login", "sign-out", "spotify", "--yes"], capsys)  # nothing left to forget: ok, says so, no job
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SIGN_OUT_NOTHING.format(service="Spotify"))
    assert len(list(jobs_folder(lib).glob("*"))) == jobs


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


# --- login use and login check youtube|soundcloud -------------------------------------------------------------------

def test_login_use_checks_saves_and_says_the_check(lib, capsys, fake_browser):
    before = operations(capsys)
    code, env = run_json(["login", "use", "youtube", "--browser", "chrome", "--profile", "Profile 2"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (OK, "ok", None, "✓ YouTube Premium works (256 kbps).")
    assert fake_browser.checked == [("youtube", "chrome", "Profile 2")]
    account = load_settings(lib.settings_file).accounts["youtube"]
    assert (account.browser, account.profile, account.last_check["ok"]) == ("chrome", "Profile 2", True)
    assert operations(capsys) == before  # a login logs nothing
    assert job_record(lib)["library_lock"] is False and job_record(lib)["person_steps"] == []


def test_a_login_job_never_claims_the_library(lib, capsys, fake_browser):
    """A settings job holds the library for a moment inside its save, never for its run: its record says false from the
    queued job on (the sign-in that waits ten minutes would otherwise show the music folder as busy to everyone)."""
    seen = []
    fake_browser.on_check = lambda: seen.append(job_record(lib)["library_lock"])
    run_json(["login", "use", "youtube", "--browser", "chrome"], capsys)
    run_json(["login", "skip", "qobuz"], capsys)
    assert seen == [False] and job_record_of_last(lib)["library_lock"] is False


def test_a_waiting_sign_in_of_another_process_blocks_no_writer_a_library_job_does(lib, capsys):
    """A sign-in waiting in another terminal is a running record with `library_lock: false`: the writers go on. The same
    record with `library_lock: true` (a library job) makes the same two commands `busy` on `library_lock`."""
    def another_process(library_lock: bool):
        files = registry.Registry(lib.support).create("account_sign_in", "login sign-in youtube --browser chrome", {}, "terminal",
                                                      {"music": str(lib.root), "support": str(lib.support)})
        files.update(status="running", kind="account_sign_in", method="account_sign_in", library_lock=library_lock)
        return files

    with another_process(False).alive():
        code, env = run_json(["login", "skip", "qobuz"], capsys)
        assert (code, env["outcome"]) == (OK, "ok"), env
        code, env = run_json(["settings", "set", "auto-upgrade", "off"], capsys)
        assert (code, env["outcome"]) == (OK, "ok"), env
    with another_process(True).alive():
        for argv in (["login", "skip", "qobuz"], ["settings", "set", "auto-upgrade", "off"]):
            code, env = run_json(argv, capsys)
            assert (code, env["outcome"], env["reason"]) == (BUSY, "busy", "library_lock"), (argv, env)


def job_record_of_last(paths) -> dict:
    states = [json.loads(p.read_text()) for p in jobs_folder(paths).glob("*/state.json")]
    return max(states, key=lambda state: state["started"])


def test_login_use_without_a_login_in_the_browser_is_needs_person_with_the_sign_in_next(lib, capsys, fake_browser):
    fake_browser.answer = {"ok": False, "problem": "not_logged_in", "kbps": None, "detail": ""}
    code, env = run_json(["login", "use", "youtube", "--browser", "chrome", "--profile", "Profile 2"], capsys)
    assert (code, env["outcome"], env["reason"]) == (NEEDS_PERSON, "needs_person", "browser_sign_in"), env
    assert env["message"] == "You're not logged in to YouTube in Chrome. Log in there, then check again."
    [step] = nexts(env)
    assert step["run"] == "login sign-in youtube --browser chrome --profile 'Profile 2'"
    assert step["why"] == "opens the YouTube sign-in page in Chrome and waits until you have signed in"
    assert parser.parse(shlex.split(step["run"])).command == ("login", "sign-in")
    assert env["person_steps"] == [] and "youtube" not in load_settings(lib.settings_file).accounts


def test_an_unreadable_login_says_what_only_the_person_can_do(lib, capsys, fake_browser, monkeypatch):
    monkeypatch.delenv("__CFBundleIdentifier", raising=False)
    monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    fake_browser.answer = {"ok": False, "problem": "cookies_unreadable", "kbps": None, "detail": ""}
    code, env = run_json(["login", "use", "youtube", "--browser", "chrome"], capsys)
    assert (code, env["outcome"], env["reason"]) == (NEEDS_PERSON, "needs_person", "keychain"), env
    [step] = env["person_steps"]
    assert step["id"] == "step:keychain" and "Chrome Safe Storage" in step["say"] and step["then"] is None
    code, env = run_json(["login", "use", "youtube", "--browser", "safari"], capsys)
    assert (code, env["outcome"], env["reason"]) == (NEEDS_PERSON, "needs_person", "full_disk_access"), env
    [step] = env["person_steps"]
    assert step["id"] == "step:full_disk_access" and "Turn on Terminal in System Settings" in step["say"]
    assert nexts(env) == [{"run": "open privacy-settings", "why": "opens System Settings at Full Disk Access"}]
    assert parser.parse(shlex.split(nexts(env)[0]["run"])).command == ("open", "privacy-settings")
    fake_browser.answer = {"ok": False, "problem": "cookies_unreadable", "kbps": None, "detail": ""}
    code, env = run_json(["login", "use", "youtube", "--browser", "firefox"], capsys)  # nothing a person can do about Firefox
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "failed"), env


def test_login_use_shows_the_keychain_step_while_a_chrome_login_is_read(lib, capsys, fake_browser):
    during = []
    fake_browser.on_check = lambda: during.append(job_record_of_last(lib)["person_steps"])
    for browser in ("chrome", "safari"):
        during.clear()
        assert run_json(["login", "use", "youtube", "--browser", browser], capsys)[0] == OK
        record = job_record_of_last(lib)
        if browser == "chrome":
            [[step]] = during
            assert (step["id"], step["then"]) == ("step:keychain", f"job wait {record['id']}")
            assert "“Chrome Safe Storage”" in step["say"]
        else:
            assert during == [[]]  # Safari asks no Keychain question
        assert record["person_steps"] == []  # cleared after the read


def test_login_use_refuses_a_browser_it_does_not_know_or_that_is_not_installed_before_any_job(lib, capsys, fake_browser):
    code, env = run_json(["login", "use", "youtube", "--browser", "netscape"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", words.BROWSER_UNKNOWN.format(
        browser="netscape", keys="safari, chrome, firefox, brave, edge")), env
    assert env["message"] == "netscape is not a browser Discjockey knows. Say one of: safari, chrome, firefox, brave, edge."
    assert nexts(env) == [{"run": "login find youtube", "why": "the browsers on this Mac that are signed in to YouTube"}]
    code, env = run_json(["login", "use", "youtube", "--browser", "brave"], capsys)  # known, not installed
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", "Brave isn't installed on this Mac."), env
    assert nexts(env) == [{"run": "login find youtube", "why": "the browsers on this Mac that are signed in to YouTube"}]
    assert parser.parse(shlex.split(nexts(env)[0]["run"])).command == ("login", "find")
    assert not jobs_folder(lib).exists() and fake_browser.checked == []


def test_a_service_word_outside_the_words_of_the_command_is_bad_args_before_any_missing_flag(lib, capsys):
    """B-2 (V4.7b deviation 3): `login use qobuz` names the words `login use` takes, with or without `--browser`."""
    for line in (["login", "use", "qobuz"], ["login", "use", "qobuz", "--browser", "brave"], ["login", "use", "Spotify"]):
        code, env = run_json(line, capsys)
        assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "usage"), env
        assert env["message"] == f"login use takes youtube or soundcloud, not {line[2].lower()}."
    assert run_json(["login", "find", "qobuz"], capsys)[1]["message"] != ""  # `login find` lists no words: not this check's
    assert not jobs_folder(lib).exists()


def test_a_missing_browser_names_login_find_for_the_service_typed(lib, capsys):
    """B-3: `login use` and `login sign-in` without `--browser` say how to find the browsers that are signed in."""
    for line in (["login", "use", "youtube"], ["login", "sign-in", "soundcloud"]):
        code, env = run_json(line, capsys)
        assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "--browser is missing."), env
        service = line[2]
        assert nexts(env) == [{"run": f"login find {service}", "why": words.LOGIN_FIND_WHY.format(
            site={"youtube": "YouTube", "soundcloud": "SoundCloud"}[service])}]
        assert parser.parse(shlex.split(nexts(env)[0]["run"])).command == ("login", "find")
    code, env = run_json(["login", "use", "youtube", "--profile", "x"], capsys)
    assert (code, env["message"]) == (BAD_ARGS, "--browser is missing.")
    assert not jobs_folder(lib).exists()


def test_login_use_with_a_damaged_settings_file_is_config_invalid(lib, capsys):
    lib.settings_file.write_bytes(b"this is not json" * 20)
    code, env = run_json(["login", "use", "youtube", "--browser", "chrome"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env


def test_login_check_youtube_uses_the_saved_browser_and_profile(lib, capsys, fake_browser):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30, profile="Profile 2"),
                                                        "soundcloud": Account("safari", 20)}))
    code, env = run_json(["login", "check", "YouTube"], capsys)  # the word is lower-cased
    assert (code, env["outcome"], env["command"], env["message"]) == (OK, "ok", "login check", "✓ YouTube Premium works (256 kbps).")
    assert fake_browser.checked == [("youtube", "chrome", "Profile 2")]
    run_json(["login", "check", "soundcloud"], capsys)
    assert fake_browser.checked[1:] == [("soundcloud", "safari", None)]
    fake_browser.answer = {"ok": False, "problem": "not_logged_in", "kbps": None, "detail": ""}
    code, env = run_json(["login", "check", "youtube"], capsys)  # the saved login no longer works: said, and recorded on it
    assert (code, env["reason"]) == (NEEDS_PERSON, "browser_sign_in")
    assert nexts(env)[0]["run"] == "login sign-in youtube --browser chrome --profile 'Profile 2'"
    assert load_settings(lib.settings_file).accounts["youtube"].last_check["ok"] is False


def test_login_check_youtube_with_a_damaged_settings_file_is_config_invalid(lib, capsys, fake_browser):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    lib.settings_file.write_bytes(b"this is not json" * 20)  # the saved login cannot be read: not "none saved"
    code, env = run_json(["login", "check", "youtube"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env
    assert fake_browser.checked == []


def test_login_check_refuses_a_saved_browser_that_is_not_installed(lib, capsys, fake_browser):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("brave", 30)}))  # fake_browser has no Brave
    code, env = run_json(["login", "check", "youtube"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "refused", "Brave isn't installed on this Mac."), env
    assert env["job"] is None and not jobs_folder(lib).exists() and fake_browser.checked == []
    assert [n["run"] for n in nexts(env)] == ["login find youtube"]


def test_login_check_with_no_saved_login_is_refused_not_set_up_with_login_find_next_and_no_job(lib, capsys, fake_browser):
    code, env = run_json(["login", "check", "soundcloud"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "not_set_up"), env
    assert env["message"] == "No SoundCloud Go+ login is saved yet, so there is nothing to check." and env["job"] is None
    assert nexts(env) == [{"run": "login find soundcloud", "why": "the browsers on this Mac that are signed in to SoundCloud"}]
    assert not jobs_folder(lib).exists() and fake_browser.checked == []


def test_login_check_spotify_is_bad_args(lib, capsys):
    code, env = run_json(["login", "check", "spotify"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "usage", "login check takes qobuz, youtube or soundcloud, not spotify.")
    assert not jobs_folder(lib).exists()
    code, env = run_json(["help", "login", "check"], capsys)
    [command] = env["data"]["commands"]
    assert [(a["name"], a["word"]) for a in command["args"] if a["positional"]] == [("service", "qobuz|youtube|soundcloud")]
    assert not [a for a in command["args"] if a["name"] in ("browser", "profile")]  # the saved login's own: no word to type


# --- login sign-in --------------------------------------------------------------------------------------------------

def test_login_sign_in_runs_in_its_worker_says_step_sign_in_while_it_waits_then_saves(lib, capsys, fake_browser):
    seen = []
    fake_browser.scans = [NO_LOGIN, NO_LOGIN, NO_LOGIN, found("Profile 2")]  # the look before the page, two polls, the login
    fake_browser.on_look = lambda n: seen.append((n, job_record(lib))) if n == 2 else None
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "chrome", "--profile", "Profile 2"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", "✓ YouTube Premium works (256 kbps)."), env
    [(_, record)] = seen
    [step] = record["person_steps"]
    assert step["id"] == "step:sign_in" and step["then"] == f"job wait {record['id']}"
    assert step["say"] == "Sign in to YouTube in the Chrome window that just opened. I'll notice when you're done."
    assert record["library_lock"] is False and record["status"] == "running" and record["kind"] == "account_sign_in"
    assert fake_browser.opened == [("chrome", api_mod._SIGN_IN_URLS["youtube"], "Profile 2")]
    assert fake_browser.checked == [("youtube", "chrome", "Profile 2")]
    assert load_settings(lib.settings_file).accounts["youtube"].profile == "Profile 2"
    assert job_record(lib)["person_steps"] == [] and env["data"]["profile"] == "Profile 2"


def test_a_sign_in_while_it_waits_is_shown_by_job_show(lib, capsys, fake_browser):
    fake_browser.scans = [NO_LOGIN, NO_LOGIN, found("Default")]
    shown = []

    def look(n):
        if n == 2:
            record = job_record(lib)
            shown.append(run_json(["job", "show", record["id"]], capsys)[1])
    fake_browser.on_look = look
    assert run_json(["login", "sign-in", "soundcloud", "--browser", "chrome"], capsys)[0] == OK
    [env] = shown
    assert [s["id"] for s in env["person_steps"]] == ["step:sign_in"]


def test_a_sign_in_stopped_while_it_waits_saves_nothing(lib, capsys, fake_browser):
    fake_browser.on_look = lambda n: fake_browser.worker_api._jobs.inline_token.cancel() if n == 2 else None
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "chrome"], capsys)
    assert (code, env["outcome"]) == (STOPPED, "stopped"), env
    assert not lib.settings_file.exists() and fake_browser.checked == []
    assert job_record(lib)["person_steps"] == []


def test_a_sign_in_that_sees_no_login_in_time_is_failed_and_saves_nothing(lib, capsys, fake_browser, monkeypatch):
    monkeypatch.setattr(api_mod, "_SIGN_IN_TIMEOUT", 0.05)
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "chrome"], capsys)
    assert (code, env["outcome"], env["message"]) == (FAILED, "failed", "Didn't see a login in 10 minutes. Sign in again."), env
    assert not lib.settings_file.exists() and job_record(lib)["person_steps"] == []


def test_a_sign_in_to_safari_without_access_says_full_disk_access(lib, capsys, fake_browser, monkeypatch):
    monkeypatch.delenv("__CFBundleIdentifier", raising=False)
    monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    fake_browser.scans = [{"readable": False, "problem": "no_access", "profiles": []}]
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "safari"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "failed"), env  # the window's kind stays `failed`
    assert [s["id"] for s in env["person_steps"]] == ["step:full_disk_access"]
    assert "Turn on Terminal in System Settings" in env["person_steps"][0]["say"]
    assert nexts(env) == [{"run": "open privacy-settings", "why": "opens System Settings at Full Disk Access"}]
    assert fake_browser.opened == []  # nothing opened: it could not see the login anyway


def test_login_sign_in_refuses_before_any_job_what_it_cannot_do(lib, capsys, fake_browser):
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "brave"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", "Brave isn't installed on this Mac."), env
    assert nexts(env)[0]["run"] == "login find youtube"
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "netscape"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused"), env
    assert not jobs_folder(lib).exists() and fake_browser.opened == []


def test_help_shows_the_service_words_of_a_command_whose_rows_name_their_service(capsys):
    code, env = run_json(["help", "login", "sign-in"], capsys)
    [command] = env["data"]["commands"]
    [service] = [a for a in command["args"] if a["name"] == "service"]
    assert service["word"] == "youtube|soundcloud|spotify" and "--browser" in [a["word"] for a in command["args"]]
    assert [s for s in command["usage"].split(" or ")] == [
        "login sign-in youtube|soundcloud --browser BROWSER [--profile PROFILE]", "login sign-in spotify"]  # the forms, not one merged row


def test_the_usage_of_login_sign_in_shows_spotify_without_a_browser(capsys):
    """B-1 of the V4.7b rehearsal: spotify's row takes no `--browser`, so the usage is one form per set of services that
    take the same words, and `--browser` is required only where every form requires it."""
    expected = "login sign-in youtube|soundcloud --browser BROWSER [--profile PROFILE] or login sign-in spotify"
    code, env = run_json(["help", "login", "sign-in"], capsys)
    [command] = env["data"]["commands"]
    assert command["usage"] == expected
    assert command["required_flags"] == [] and not any(a["required"] for a in command["args"] if not a["positional"])
    code, out, _ = run(["help", "login", "sign-in"], capsys)
    assert expected in out


def test_a_command_whose_rows_take_the_same_words_has_one_usage(capsys):
    """`login check` and `login sign-out` have rows per service that take the same words: one form, the services listed."""
    code, env = run_json(["help", "login"], capsys)
    usage = {c["command"]: c["usage"] for c in env["data"]["commands"]}
    assert usage["login sign-out"] == "login sign-out youtube|soundcloud|spotify [--yes]"
    assert usage["login check"] == "login check qobuz|youtube|soundcloud"
    assert usage["login skip"] == "login skip qobuz|spotify"


def test_login_sign_in_names_the_services_it_takes_and_refuses_a_flag_its_service_does_not_take(lib, capsys):
    code, env = run_json(["login", "sign-in", "qobuz", "--browser", "chrome"], capsys)
    assert (code, env["message"]) == (BAD_ARGS, "login sign-in takes youtube, soundcloud or spotify, not qobuz.")
    code, env = run_json(["login", "sign-in", "spotify", "--browser", "chrome"], capsys)  # B-4 of V4.7a: never ignored
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "usage", "login sign-in spotify does not take --browser. `help login sign-in` lists what each "
                                       "service takes."), env
    assert not jobs_folder(lib).exists()


def test_a_sign_in_with_a_damaged_settings_file_is_config_invalid(lib, capsys, fake_browser):
    fake_browser.scans = [found("Default")]
    lib.settings_file.write_bytes(b"this is not json" * 20)
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "chrome"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env


# --- login sign-in spotify ------------------------------------------------------------------------------------------

class SpotifyLogin:
    """`spotify.login` as the test makes it: told the link first (`on_url`, as the real one is just before the browser
    opens), then `during()` runs in the worker (it reads the job's record or presses Stop), then the login either raises
    `raises` or saves a token (holding `SECRET`) through `spotify._save_token`, as the real one does."""

    def __init__(self):
        self.calls, self.steps, self.raises, self.during = [], [], None, None
        self.worker_api = None

    def login(self, client_id, token_path, open_browser=None, on_url=None, token=None):
        self.calls.append(client_id)
        if on_url:
            on_url("https://accounts.spotify.com/authorize?client_id=" + client_id)
        if self.during:
            self.during(token)
        if self.raises:
            raise self.raises
        spotify._save_token(token_path, {"access_token": "access", "refresh_token": SECRET, "expires_at": 4102444800})


@pytest.fixture
def fake_spotify(lib, monkeypatch):
    fake = SpotifyLogin()
    fake.during = lambda token: fake.steps.append(job_record_of_last(lib)["person_steps"])
    monkeypatch.setattr(spotify, "login", fake.login)
    monkeypatch.setattr(spotify, "current_user", lambda session: ("dj1", "DJ One"))
    return fake


def save_client_id(support: Path, user: str | None = None) -> None:
    (support / ".spotify_app.json").write_text(json.dumps({"client_id": CLIENT_ID, **({"user": user} if user else {})}))


def test_login_sign_in_spotify_waits_with_a_sign_in_step_then_connects_and_clears_it(lib, capsys, fake_spotify):
    save_client_id(lib.support)
    save_settings(lib.settings_file, Settings(spotify_skipped=True))
    before = operations(capsys)
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"], env["command"], env["message"]) == (
        OK, "ok", "login sign-in", words.SPOTIFY_CONNECTED.format(user="DJ One")), env
    [[step]] = fake_spotify.steps  # what `job show` printed while the login waited
    record = job_record(lib)
    assert (step["id"], step["then"]) == ("step:sign_in", f"job wait {record['id']}")
    assert step["say"] == "Sign in to Spotify in the web browser window that just opened. I'll notice when you're done."
    assert record["person_steps"] == [] and record["args"] == {"service": "spotify"} and record["library_lock"] is False
    assert load_settings(lib.settings_file).spotify_skipped is False
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": CLIENT_ID, "user": "DJ One"}
    assert json.loads((lib.support / ".spotify_token.json").read_text())["refresh_token"] == SECRET
    assert operations(capsys) == before and fake_spotify.calls == [CLIENT_ID]


def test_the_sign_in_step_names_the_default_browser(lib, capsys, fake_spotify):
    save_client_id(lib.support)
    plist = lib.support.parent.parent / "home" / browsers.LAUNCH_SERVICES
    handlers = {"LSHandlers": [{"LSHandlerURLScheme": "https", "LSHandlerRoleAll": "com.google.chrome"}]}
    import plistlib
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps(handlers))
    assert run_json(["login", "sign-in", "spotify"], capsys)[0] == OK
    [[step]] = fake_spotify.steps
    assert step["say"] == "Sign in to Spotify in the Chrome window that just opened. I'll notice when you're done."


def test_a_connected_spotify_without_a_name_says_so_without_one(lib, capsys, fake_spotify, monkeypatch):
    save_client_id(lib.support)
    monkeypatch.setattr(spotify, "current_user", lambda session: ("", ""))
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["message"]) == (OK, words.SPOTIFY_CONNECTED_NO_NAME)
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": CLIENT_ID}


def test_login_sign_in_spotify_without_a_client_id_is_refused_with_the_app_steps_and_no_job(lib, capsys, fake_spotify):
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "not_set_up", words.SPOTIFY_APP_MISSING), env
    [step] = env["person_steps"]
    assert step["id"] == "step:spotify_app" and spotify.REDIRECT_URI in step["say"]
    assert not jobs_folder(lib).exists() and fake_spotify.calls == []


def test_a_spotify_sign_in_that_fails_says_what_to_run_again_and_clears_the_step(lib, capsys, fake_spotify):
    save_client_id(lib.support)
    fake_spotify.raises = spotify.SpotifyError("Spotify's sign-in was not finished within 5 minutes. Connect Spotify again.",
                                              "login_failed")
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "login_failed"), env
    assert env["message"] == "Spotify's sign-in was not finished within 5 minutes. Connect Spotify again."
    assert nexts(env) == [{"run": "login sign-in spotify", "why": words.SPOTIFY_SIGN_IN_WHY}]
    assert job_record(lib)["person_steps"] == [] and not (lib.support / ".spotify_token.json").exists()
    fake_spotify.raises = spotify.SpotifyError("Cannot reach Spotify.", "offline")
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["reason"]) == (FAILED, "offline")


def test_a_spotify_sign_in_stopped_while_it_waits_saves_nothing(lib, capsys, fake_spotify):
    save_client_id(lib.support)
    fake_spotify.during = lambda token: (fake_browser_stop(lib, token))
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"]) == (STOPPED, "stopped"), env
    assert not (lib.support / ".spotify_token.json").exists() and job_record(lib)["person_steps"] == []
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": CLIENT_ID}
    assert not lib.settings_file.exists()


def test_a_damaged_settings_file_is_found_before_the_spotify_browser_opens(lib, capsys, fake_spotify):
    save_client_id(lib.support)
    lib.settings_file.write_bytes(b"this is not json" * 20)
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env
    assert fake_spotify.calls == [] and not jobs_folder(lib).exists() and not (lib.support / ".spotify_token.json").exists()


def test_a_connected_spotify_whose_name_cannot_be_read_is_still_connected(lib, capsys, fake_spotify, monkeypatch):
    save_client_id(lib.support)
    save_settings(lib.settings_file, Settings(spotify_skipped=True))

    def offline(session):
        raise spotify.SpotifyError("Cannot reach Spotify.", "offline")
    monkeypatch.setattr(spotify, "current_user", offline)
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SPOTIFY_CONNECTED_NO_NAME), env
    assert load_settings(lib.settings_file).spotify_skipped is False
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": CLIENT_ID}
    assert (lib.support / ".spotify_token.json").exists()


def test_a_client_id_saved_while_the_sign_in_waits_is_not_overwritten_and_the_old_apps_token_goes(lib, capsys, fake_spotify):
    save_client_id(lib.support)
    fake_spotify.during = lambda token: (lib.support / ".spotify_app.json").write_text(json.dumps({"client_id": OTHER_ID}))
    code, env = run_json(["login", "sign-in", "spotify"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "refused", words.SPOTIFY_ID_CHANGED), env
    assert nexts(env) == [{"run": "login sign-in spotify", "why": words.SPOTIFY_SIGN_IN_WHY}]
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": OTHER_ID}
    assert not (lib.support / ".spotify_token.json").exists() and not lib.settings_file.exists()


def fake_browser_stop(lib, token) -> None:
    """Stop (`job stop`, Ctrl-C) while the login waits: the job's own token is cancelled, the next check raises."""
    token.cancel()
    token.check()


def test_the_spotify_words_of_the_old_setup_say_connect_again():
    source = Path(spotify.__file__).read_text()
    assert "run setup again" not in source.lower()
    assert "Connect Spotify again." in source and "Close the program that uses it" in source


# --- no music folder, no secret -------------------------------------------------------------------------------------

def test_no_login_command_of_this_file_needs_a_music_folder(tmp_path, monkeypatch, capsys, inline_workers, fake_qobuz,
                                                            fake_browser, qobuz_logins):
    """Setup works before a folder is chosen: each command answers as it does with one (`catalog.NEEDS_NO_LIBRARY`)."""
    monkeypatch.setattr(spotify, "login", lambda client_id, token_path, **kw: spotify._save_token(
        token_path, {"access_token": "a", "refresh_token": SECRET, "expires_at": 4102444800}))
    monkeypatch.setattr(spotify, "current_user", lambda session: ("dj1", "DJ One"))
    assert set(METHODS) <= catalog.NEEDS_NO_LIBRARY
    support = tmp_path / "support"
    monkeypatch.setenv(library.SUPPORT_ENV, str(support))
    real = bind.headless

    def headless(resolved, **kw):
        api = real(resolved, **kw)
        fake_services(api, tmp_path, fake_qobuz, fake_browser, **kw)
        return api
    monkeypatch.setattr(bind, "headless", headless)
    save_qobuz_login(support)
    save_spotify(support)
    fake_browser.scans = [found("Default")]
    for line in ("login skip qobuz", "login skip spotify", "login use youtube --browser chrome", "login check youtube",
                 "login sign-in soundcloud --browser chrome", "login sign-out youtube --yes", "login sign-out spotify --yes",
                 "login check qobuz", "login qobuz --email dj@example.com --password-stdin",
                 f"login spotify --client-id {CLIENT_ID}", "login sign-in spotify"):
        give_stdin(monkeypatch, SECRET)
        code, env = run_json(shlex.split(line), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (line, env)
    assert qobuz_logins == [("dj@example.com", SECRET)] and not (tmp_path / "music").exists()


# the first mistakes with a password: a flag that does not exist, a bare word, a value for the flag that takes none
TYPED_SECRET_LINES = (f"login qobuz --email dj@example.com --password-stdin --password {SECRET}",
                      f"login qobuz {SECRET}", f"login qobuz --email dj@example.com --password-stdin={SECRET}",
                      f"login qobuz --email=dj@example.com --password-stdin={SECRET}", f"call setup_qobuz_login --password {SECRET}")


@pytest.mark.parametrize("line", TYPED_SECRET_LINES)
@pytest.mark.parametrize("flag", [["--json"], []])
def test_a_password_typed_on_the_line_is_never_echoed_in_a_usage_error(line, flag, lib, capsys, monkeypatch):
    give_stdin(monkeypatch, SECRET)
    code, out, err = run([*shlex.split(line), *flag], capsys)
    assert code == BAD_ARGS and SECRET not in out + err and not jobs_folder(lib).exists()
    command = "call" if line.startswith("call") else "login qobuz"
    message = words.SECRET_NOT_ON_LINE.format(command=command)
    if flag:
        env = json.loads(out)
        assert (env["outcome"], env["reason"], env["message"]) == ("bad_args", "usage", message), env
        # B-3 of the V4.7b rehearsal: the line that runs what was meant (the typed address kept, the placeholder one shell word)
        if command == "login qobuz":
            email = "dj@example.com" if "dj@example.com" in line else "'<e-mail>'"
            assert nexts(env) == [{"run": f"login qobuz --email {email} --password-stdin", "why": words.QOBUZ_LOGIN_WHY}], env
        else:
            assert env["next"] == []  # `call` has no line of its own
    else:
        assert message in out + err


def test_no_secret_reaches_an_answer_or_a_job_file(lib, capsys, fake_qobuz, fake_browser, monkeypatch, qobuz_logins,
                                                   fake_spotify):
    fake_browser.scans = [found("Default")]
    save_qobuz_login(lib.support)
    save_spotify(lib.support)
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    seen = []
    for line in ("login check qobuz", "login skip qobuz", "login skip spotify", "login sign-out youtube", "login sign-out qobuz",
                 "login sign-out youtube --yes", "login sign-out spotify --yes", "login skip youtube", "help login check",
                 "login use youtube --browser chrome", "login check youtube", "login sign-in soundcloud --browser chrome",
                 "help login use", "help login sign-in", "login qobuz --email dj@example.com --password-stdin",
                 f"login spotify --client-id {CLIENT_ID}", "login spotify --client-id nope", "help login qobuz", "help login spotify",
                 "login sign-in spotify", "help login sign-in spotify", *TYPED_SECRET_LINES):
        for flag in (["--json"], []):
            give_stdin(monkeypatch, SECRET)  # `login qobuz`'s password, a different answer for each
            _, out, err = run([*shlex.split(line), *flag], capsys)
            seen += [out, err]
    fake_qobuz.opening = qobuz.QobuzLoginRejected("Qobuz did not accept your login.")
    seen += run(["login", "check", "qobuz", "--json"], capsys)[1:]
    monkeypatch.setattr(qobuz, "password_login", lambda *a: (_ for _ in ()).throw(qobuz.QobuzLoginRejected("Qobuz said no.")))
    give_stdin(monkeypatch, SECRET)
    seen += run(["login", "qobuz", "--email", "dj@example.com", "--password-stdin", "--json"], capsys)[1:]
    give_stdin(monkeypatch, SECRET)
    seen += run(["call", "setup_qobuz_login", "--args", '{"email": "dj@example.com"}', "--password-stdin"], capsys)[1:]
    assert qobuz_logins and all(password == SECRET for _, password in qobuz_logins)  # the fake did get it
    assert not [text for text in seen if SECRET in text]
    files = [p for p in jobs_folder(lib).rglob("*") if p.is_file()]
    assert files and not [p for p in files if SECRET in p.read_text(errors="replace")]
    assert not [p for p in GOLDEN.glob("*.txt") if SECRET in p.read_text()]


# --- login qobuz ----------------------------------------------------------------------------------------------------

def test_login_qobuz_saves_through_the_method_says_it_and_keeps_the_password_out_of_the_record(lib, capsys, monkeypatch,
                                                                                               qobuz_logins):
    save_settings(lib.settings_file, Settings(qobuz_skipped=True))
    before = operations(capsys)
    give_stdin(monkeypatch, SECRET + "\n")
    code, env = run_json(["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], capsys)
    assert (code, env["outcome"], env["command"], env["message"]) == (OK, "ok", "login qobuz", words.QOBUZ_LOGIN_SAVED), env
    assert qobuz_logins == [("dj@example.com", SECRET)]  # the line break of the pipe is not part of the password
    settings = load_settings(lib.settings_file)
    assert settings.qobuz_skipped is False and settings.qobuz_last_check["ok"] is True
    assert job_record(lib)["args"] == {"email": "dj@example.com"}
    assert operations(capsys) == before  # c8.3: a login logs nothing


def test_login_qobuz_refuses_an_empty_password_and_an_email_without_at_before_any_job(lib, capsys, monkeypatch, qobuz_logins):
    """B-4 of the V4.7b rehearsal: each half has its own words, and the refusal carries the line that runs it (the address
    kept only once it is one)."""
    quoted = {"run": "login qobuz --email dj@example.com --password-stdin", "why": words.QOBUZ_LOGIN_WHY}
    placeholder = {"run": "login qobuz --email '<e-mail>' --password-stdin", "why": words.QOBUZ_LOGIN_WHY}
    for text, line, message, next_line in (
            ("", ["--email", "dj@example.com"], words.QOBUZ_PASSWORD_NEEDED, quoted),
            ("\n", ["--email", "dj@example.com"], words.QOBUZ_PASSWORD_NEEDED, quoted),
            (SECRET, ["--email", "dj.example.com"], words.QOBUZ_EMAIL_NEEDED, placeholder),
            (SECRET, ["--email", "  "], words.QOBUZ_EMAIL_NEEDED, placeholder)):
        give_stdin(monkeypatch, text)
        code, env = run_json(["login", "qobuz", *line, "--password-stdin"], capsys)
        assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "refused", message), env
        assert nexts(env) == [next_line], env
    assert not jobs_folder(lib).exists() and qobuz_logins == [] and not lib.settings_file.exists()
    code, env = run_json(["login", "qobuz", "--email", "dj@example.com"], capsys)  # the flag that sends the password
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "--password-stdin is missing.")
    code, env = run_json(["login", "qobuz", "--password-stdin"], capsys)
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "--email is missing.")
    assert not jobs_folder(lib).exists()


def test_a_login_qobuz_that_qobuz_rejects_is_failed_names_the_password_page_and_records_the_check(lib, capsys, monkeypatch):
    def rejected(paths, email, password):
        raise qobuz.QobuzLoginRejected(qobuz.login_problem(qobuz.AuthenticationError()))
    monkeypatch.setattr(qobuz, "password_login", rejected)
    email = "o'brien+dj@example.com"
    give_stdin(monkeypatch, SECRET)
    code, env = run_json(["login", "qobuz", "--email", email, "--password-stdin"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "qobuz_login_failed"), env
    assert env["message"].startswith("Qobuz did not accept your login.") and SECRET not in json.dumps(env)
    [step] = env["person_steps"]
    assert step["id"] == "step:qobuz_password" and "https://www.qobuz.com/signin/forget-password" in step["say"]
    prefix = follow.command_path() + " "
    assert shlex.split(step["then"].removeprefix(prefix)) == ["login", "qobuz", "--email", email, "--password-stdin"]
    assert parser.parse(shlex.split(step["then"].removeprefix(prefix))).command == ("login", "qobuz")
    assert nexts(env) == [{"run": "login qobuz --email '<e-mail>' --password-stdin", "why": words.QOBUZ_LOGIN_WHY}]
    assert saved_check(lib)["ok"] is False and saved_check(lib)["problem"] == "login_failed"
    assert operations(capsys) == []


def test_login_qobuz_with_a_damaged_settings_file_is_config_invalid(lib, capsys, monkeypatch, qobuz_logins):
    lib.settings_file.write_bytes(b"this is not json" * 20)
    give_stdin(monkeypatch, SECRET)
    code, env = run_json(["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env
    assert qobuz_logins == [] and not jobs_folder(lib).exists()  # found before the login was made and saved


def test_a_login_qobuz_that_cannot_reach_qobuz_is_failed_and_records_nothing(lib, capsys, monkeypatch):
    def offline(paths, email, password):
        raise qobuz.QobuzError("Could not log in to Qobuz (ConnectionError). Check the internet connection.")
    monkeypatch.setattr(qobuz, "password_login", offline)
    give_stdin(monkeypatch, SECRET)
    code, env = run_json(["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], capsys)
    assert (code, env["outcome"], env["reason"], env["person_steps"]) == (FAILED, "failed", "failed", []), env
    assert "Could not log in to Qobuz" in env["message"] and saved_check(lib) is None


def test_login_check_qobuz_and_the_skipped_words_name_the_way_in(lib, capsys, fake_qobuz):
    code, env = run_json(["login", "check", "qobuz"], capsys)  # no login saved
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "not_set_up"), env
    way = [{"run": "login qobuz --email '<e-mail>' --password-stdin", "why": words.QOBUZ_LOGIN_WHY}]
    assert nexts(env) == way and not jobs_folder(lib).exists()
    save_qobuz_login(lib.support)
    fake_qobuz.opening = qobuz.QobuzLoginRejected("Qobuz did not accept your login.")
    code, env = run_json(["login", "check", "qobuz"], capsys)
    assert (code, env["reason"]) == (FAILED, "qobuz_login_failed") and nexts(env) == way
    assert words.QOBUZ_SKIPPED.endswith("`login qobuz --email <e-mail> --password-stdin`.")
    assert words.SPOTIFY_SKIPPED.endswith("`login sign-in spotify`.")


def test_a_terminal_asks_for_the_password_without_echo_and_a_stop_or_an_end_of_input_starts_nothing(lib, capsys, monkeypatch,
                                                                                                    qobuz_logins):
    asked = []

    def hidden(prompt, stream=None):
        asked.append((prompt, stream))
        return SECRET
    monkeypatch.setattr(getpass, "getpass", hidden)
    give_stdin(monkeypatch, "", tty=True)
    code, out, err = run(["login", "qobuz", "--email", "dj@example.com", "--password-stdin", "--json"], capsys)
    assert code == OK and asked == [("Qobuz password (not shown): ", sys.stderr)] and qobuz_logins == [("dj@example.com", SECRET)]
    assert SECRET not in out and SECRET not in err
    for raised, expected in ((KeyboardInterrupt(), (STOPPED, "stopped", "stop")), (EOFError(), (REFUSED, "refused", "refused"))):
        def broken(prompt, stream=None, raised=raised):
            raise raised
        monkeypatch.setattr(getpass, "getpass", broken)
        before = job_count(lib)
        code, env = run_json(["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], capsys)  # one object, `--json`
        assert (code, env["outcome"], env["reason"]) == expected, env
        if expected[1] == "refused":
            assert env["message"] == words.QOBUZ_PASSWORD_NEEDED
        assert job_count(lib) == before and len(qobuz_logins) == 1  # no job for either


def test_no_standard_input_is_no_password(lib, capsys, monkeypatch, qobuz_logins):
    monkeypatch.setattr(sys, "stdin", None)  # `--password-stdin <&-`
    assert call.read_secret() == ""
    code, env = run_json(["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "refused", words.QOBUZ_PASSWORD_NEEDED), env
    assert not jobs_folder(lib).exists() and qobuz_logins == []


def test_a_refusal_that_needs_no_password_comes_before_the_hidden_prompt(lib, capsys, monkeypatch, qobuz_logins):
    def never_asked(prompt, stream=None):
        raise AssertionError("a password was asked for a line that is refused anyway")
    monkeypatch.setattr(getpass, "getpass", never_asked)
    give_stdin(monkeypatch, "", tty=True)
    code, env = run_json(["login", "qobuz", "--email", "nonsense", "--password-stdin"], capsys)
    assert (code, env["reason"], env["message"]) == (REFUSED, "refused", words.QOBUZ_EMAIL_NEEDED), env
    code, env = run_json(["call", "media_url", "--password-stdin"], capsys)
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "media_url is not offered: the command line does not have it."), env
    code, env = run_json(["call", "no_such_method", "--password-stdin"], capsys)
    assert (code, env["message"]) == (BAD_ARGS, "There is no method called no_such_method."), env
    code, env = run_json(["call", "rekordbox_status", "--password-stdin"], capsys)
    assert (code, env["message"]) == (BAD_ARGS, "rekordbox_status takes no password."), env
    assert not jobs_folder(lib).exists() and qobuz_logins == []


def test_call_asks_for_the_password_only_once_the_method_is_known(lib, capsys, monkeypatch, qobuz_logins):
    asked = []
    monkeypatch.setattr(getpass, "getpass", lambda prompt, stream=None: asked.append(prompt) or SECRET)
    give_stdin(monkeypatch, "", tty=True)
    code, env = run_json(["call", "setup_qobuz_login", "--args", json.dumps({"email": "dj@example.com"}), "--password-stdin"], capsys)
    assert code == OK and asked == [words.QOBUZ_PASSWORD_PROMPT] and qobuz_logins == [("dj@example.com", SECRET)], env


def job_count(paths) -> int:
    return len(list(jobs_folder(paths).glob("*/state.json")))


def test_call_setup_qobuz_login_with_the_password_on_stdin_runs_the_same_job(lib, capsys, monkeypatch, qobuz_logins):
    give_stdin(monkeypatch, SECRET + "\n")
    code, env = run_json(["call", "setup_qobuz_login", "--args", json.dumps({"email": "dj@example.com"}), "--password-stdin"],
                         capsys)
    assert (code, env["outcome"], env["command"], env["message"]) == (OK, "ok", "login qobuz", words.QOBUZ_LOGIN_SAVED), env
    assert qobuz_logins == [("dj@example.com", SECRET)] and job_record(lib)["args"] == {"email": "dj@example.com"}
    give_stdin(monkeypatch, "", tty=True)  # a terminal: the hidden prompt, here a Ctrl-C
    monkeypatch.setattr(getpass, "getpass", lambda prompt, stream=None: (_ for _ in ()).throw(KeyboardInterrupt()))
    code, env = run_json(["call", "setup_qobuz_login", "--args", json.dumps({"email": "dj@example.com"}), "--password-stdin"],
                         capsys)
    assert (code, env["outcome"], env["command"]) == (STOPPED, "stopped", "call"), env


class TerminalStdin(Stdin):
    """A terminal that would wait for a person: reading it fails the test."""

    def read(self, size=-1):
        raise AssertionError("the worker waited for a Ctrl-D")


@pytest.mark.parametrize("terminal", [False, True])
def test_a_worker_started_by_hand_without_the_password_says_so(terminal, lib, capsys, monkeypatch, qobuz_logins):
    real = call.spawn_worker
    monkeypatch.setattr(call, "spawn_worker", lambda files, argv=None, secrets=None: real_spawn(files))  # nothing comes on its stdin

    def real_spawn(files):
        from discjockey.cli import worker
        files.release_claim()
        monkeypatch.setattr(sys, "stdin", TerminalStdin("", tty=True) if terminal else Stdin(""))
        worker.main([files.id])
        return type("P", (), {"wait": lambda self, timeout=None: 0, "poll": lambda self: 0})()
    give_stdin(monkeypatch, SECRET)
    code, env = run_json(["login", "qobuz", "--email", "dj@example.com", "--password-stdin"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (FAILED, "failed", "crashed", words.SECRET_LOST), env
    assert qobuz_logins == [] and real is not None


def test_the_password_reaches_a_worker_only_through_its_stdin(tmp_path):
    """`call.spawn_worker` with secrets: the child reads them as one JSON object on its stdin; its argv and environment
    hold none, and without secrets its stdin is /dev/null. (No `lib`: the real spawner, not the inline one.)"""
    reg = registry.Registry(tmp_path / "support")
    marker = tmp_path / "read"
    argv = [sys.executable, "-c", "import sys\nopen(sys.argv[1], 'w').write(sys.stdin.read())", str(marker)]
    files = reg.create("setup_qobuz_login", "login qobuz", {}, "terminal", {"support": str(tmp_path / "support")})
    process = call.spawn_worker(files, argv, {"password": SECRET})
    files.release_claim()
    assert process.wait(30) == 0 and json.loads(marker.read_text()) == {"password": SECRET}
    assert SECRET not in " ".join(argv) and SECRET not in json.dumps(dict(os.environ))
    other = reg.create("setup_qobuz_login", "login qobuz", {}, "terminal", {"support": str(tmp_path / "support")})
    process = call.spawn_worker(other, argv)
    other.release_claim()
    assert process.wait(30) == 0 and marker.read_text() == ""
    assert SECRET not in "".join(p.read_text(errors="replace") for p in (tmp_path / "support").rglob("*") if p.is_file())


# --- login spotify --------------------------------------------------------------------------------------------------

CLIENT_ID = "0123456789abcdef0123456789abcdef"
OTHER_ID = "f" * 32


def test_login_spotify_saves_the_client_id_and_names_the_sign_in(lib, capsys):
    before = operations(capsys)
    code, env = run_json(["login", "spotify", "--client-id", f" {CLIENT_ID} "], capsys)
    assert (code, env["outcome"], env["command"], env["message"]) == (OK, "ok", "login spotify", words.SPOTIFY_APP_SAVED), env
    assert nexts(env) == [{"run": "login sign-in spotify", "why": words.SPOTIFY_SIGN_IN_WHY}]
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": CLIENT_ID}
    assert operations(capsys) == before


def test_the_same_client_id_keeps_the_token_and_the_name_and_a_new_one_removes_both(lib, capsys):
    save_spotify(lib.support)
    (lib.support / ".spotify_app.json").write_text(json.dumps({"client_id": CLIENT_ID, "user": "DJ One"}))
    code, env = run_json(["login", "spotify", "--client-id", CLIENT_ID], capsys)
    assert (code, env["message"], env["next"]) == (OK, words.SPOTIFY_APP_KEPT, []), env
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": CLIENT_ID, "user": "DJ One"}
    assert json.loads((lib.support / ".spotify_token.json").read_text()) == {"refresh_token": SECRET}
    code, env = run_json(["login", "spotify", "--client-id", OTHER_ID], capsys)  # another app: its login is not the old token
    assert (code, env["message"]) == (OK, words.SPOTIFY_APP_SAVED) and nexts(env)[0]["run"] == "login sign-in spotify"
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": OTHER_ID}
    assert not (lib.support / ".spotify_token.json").exists()


def test_another_client_id_removes_token_and_name_in_one_hold_of_the_support_lock(lib, capsys, monkeypatch):
    save_spotify(lib.support)
    (lib.support / ".spotify_app.json").write_text(json.dumps({"client_id": CLIENT_ID, "user": "DJ One"}))
    holds, real = [], library.support_lock

    def counting(support, **kw):
        holds.append(support)
        return real(support, **kw)
    monkeypatch.setattr(library, "support_lock", counting)
    code, env = run_json(["login", "spotify", "--client-id", OTHER_ID], capsys)
    assert code == OK and len(holds) == 1, (env, holds)  # a second hold between the two writes would let a sign-in in
    assert json.loads((lib.support / ".spotify_app.json").read_text()) == {"client_id": OTHER_ID}
    assert not (lib.support / ".spotify_token.json").exists()


def test_a_client_id_that_is_none_is_refused_with_the_steps_that_make_the_app_and_no_job(lib, capsys):
    for bad in ("abc", "g" * 32, "a" * 31, ""):
        code, env = run_json(["login", "spotify", "--client-id", bad], capsys)
        assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "refused", words.CLIENT_ID_BAD), env
        [step] = env["person_steps"]
        assert step["id"] == "step:spotify_app" and spotify.REDIRECT_URI in step["say"]
        assert "https://developer.spotify.com/dashboard" in step["say"]
    assert not jobs_folder(lib).exists() and not (lib.support / ".spotify_app.json").exists()
    assert catalog.entry_of("setup_save_client_id", "login spotify").example in ("login spotify --client-id " + CLIENT_ID,)
    code, env = run_json(["login", "spotify"], capsys)
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "--client-id is missing.")


def test_the_spotify_app_step_and_the_qobuz_password_step_say_their_urls(lib):
    assert spotify.REDIRECT_URI in outcomes.person_step("spotify_app")["say"]
    assert outcomes.person_step("spotify_app")["then"] == "login spotify --client-id '<Client ID>'"
    assert shlex.split(outcomes.person_step("spotify_app")["then"])[-1] == "<Client ID>"  # one argument, not a redirect
    assert shlex.split(api_mod.HubApi._qobuz_login_next()["run"])[3] == "<e-mail>"
    step = outcomes.person_step("qobuz_password", email="dj@example.com")
    assert "https://www.qobuz.com/signin/forget-password" in step["say"]
    assert step["then"] == "login qobuz --email dj@example.com --password-stdin"


# --- the catalogue's rows -------------------------------------------------------------------------------------------

def test_the_new_commands_are_built_and_their_examples_are_made_for_this_fixture(lib):
    rows = [e for e in parser.built() if e.command in NEW]
    assert {e.command for e in rows} == NEW and all(e.example for e in rows)
    assert {e.method for e in rows} == set(METHODS)
    for e in rows:
        assert parser.parse(shlex.split(e.example)).command == e.command


@pytest.mark.parametrize("command", sorted(NEW))
def test_every_example_runs_on_this_fixture(lib, capsys, command, fake_browser, monkeypatch, qobuz_logins, fake_spotify):
    give_stdin(monkeypatch, SECRET)  # `login qobuz`'s password; `qobuz_logins` is its fake
    save_qobuz_login(lib.support)
    save_spotify(lib.support)
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))  # `login check youtube`'s saved login
    fake_browser.scans = [found("Default")]
    for e in (e for e in parser.built() if e.command == command):
        code, env = run_json(shlex.split(e.example), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (e.example, env)


# --- the pages ------------------------------------------------------------------------------------------------------

GOLDEN_LINES = {
    "login_skip": ["login", "skip", "qobuz"],
    "login_sign_out": ["login", "sign-out", "youtube", "--yes"],
    "login_check_qobuz": ["login", "check", "qobuz"],
    "login_use": ["login", "use", "youtube", "--browser", "chrome"],
    "login_use_not_signed_in": ["login", "use", "youtube", "--browser", "chrome", "--profile", "Profile 2"],
    "login_sign_in": ["login", "sign-in", "soundcloud", "--browser", "chrome"],
    "login_qobuz": ["login", "qobuz", "--email", "dj@example.com", "--password-stdin"],
    "login_spotify": ["login", "spotify", "--client-id", CLIENT_ID],
    "login_sign_in_spotify": ["login", "sign-in", "spotify"],
}


@pytest.mark.parametrize("name", sorted(GOLDEN_LINES))
def test_the_page_is_the_golden_text(name, lib, tmp_path, capsys, fake_browser, monkeypatch, qobuz_logins, fake_spotify):
    give_stdin(monkeypatch, SECRET)  # `login qobuz`'s password
    if name == "login_use_not_signed_in":
        fake_browser.answer = {"ok": False, "problem": "not_logged_in", "kbps": None, "detail": ""}
    fake_browser.scans = [found("Default")]
    save_qobuz_login(lib.support)
    save_client_id(lib.support)  # `login sign-in spotify`'s Spotify app
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, page, _, _ = golden_page(GOLDEN_LINES[name], tmp_path, capsys)
    assert code == (NEEDS_PERSON if name == "login_use_not_signed_in" else OK)
    check_golden(name, page)

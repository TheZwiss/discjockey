"""Group V4.7a (issue 39 phase 4, wave B): the login commands that need no password and no OAuth: `login skip
qobuz|spotify`, `login sign-out youtube|soundcloud|spotify --yes`, `login check qobuz|youtube|soundcloud`, `login use
youtube|soundcloud --browser B` and `login sign-in youtube|soundcloud --browser B`. The service word picks the entry
(`catalog.match_row`, `parser.matched_entry`: tests/test_hub_catalog.py has the engine's own cases).

Nothing reaches a service or a real browser: Qobuz and the browsers are fakes the test sets on the api's services (the
client's and the worker's alike: `Browser` here, `browsers.installed` / `browsers.logins` patched, and conftest's guard
fails any test that reads real cookies), a Qobuz login is a dummy `config.toml` in the test's own support folder, and
every job runs in this process (`test_cli_upgrade.inline_workers`). A planted `SECRET` (the Qobuz `password_or_token`, the Spotify token's
`refresh_token`) must appear in no answer, no file under `<support>/jobs/` and no golden. The locks rows of these
methods are T10's (`test_cli_locks.DRIVERS`); the pages are `tests/cli_golden/{login_skip,login_sign_out,
login_check_qobuz}.txt`."""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest

from discjockey import browsers, library, qobuz, words
from discjockey.cli import bind, follow, parser
from discjockey.hub import api as api_mod, catalog, registry
from discjockey.settings import Account, Settings, load_settings, save_settings
from hub_helpers import choose_music, music_root
from test_cli_golden import GOLDEN, check_golden, golden_page
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

OK, BAD_ARGS, REFUSED, FAILED, BUSY = 0, 2, 7, 1, 3
SECRET = "planted-secret-4f2a"
NEEDS_PERSON, STOPPED = 4, 5
NEW = {("login", "skip"), ("login", "sign-out"), ("login", "check"), ("login", "use"), ("login", "sign-in")}
METHODS = ("setup_skip_qobuz", "setup_skip_spotify", "setup_forget_account", "spotify_sign_out", "qobuz_check_login",
           "setup_account", "account_sign_in")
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
    code, env = run_json(["login", "sign-out", "youtube", "--yes"], capsys)  # none saved any more: the same words
    assert (code, env["outcome"], env["message"]) == (OK, "ok", youtube), env
    code, env = run_json(["login", "sign-out", "soundcloud", "--yes"], capsys)  # SoundCloud changes no other setting: no Liked music words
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
    assert (code, env["outcome"]) == (REFUSED, "refused") and "browser must be one of" in env["message"], env
    code, env = run_json(["login", "use", "qobuz", "--browser", "chrome"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused") and "service must be one of" in env["message"], env
    code, env = run_json(["login", "use", "youtube", "--browser", "brave"], capsys)  # known, not installed
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", "Brave isn't installed on this Mac."), env
    assert nexts(env) == [{"run": "login find youtube", "why": "the browsers on this Mac that are signed in to YouTube"}]
    assert parser.parse(shlex.split(nexts(env)[0]["run"])).command == ("login", "find")
    assert not jobs_folder(lib).exists() and fake_browser.checked == []
    code, env = run_json(["login", "use", "youtube"], capsys)
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", "--browser is missing.")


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


def test_login_sign_in_spotify_is_not_built_yet_and_an_unknown_word_is_bad_args(lib, capsys):
    code, env = run_json(["login", "sign-in", "spotify"], capsys)  # no --browser typed: the Spotify row asks for none
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "usage", "login sign-in spotify is not built yet."), env
    code, env = run_json(["login", "sign-in", "qobuz", "--browser", "chrome"], capsys)
    assert (code, env["message"]) == (BAD_ARGS, "login sign-in takes youtube, soundcloud or spotify, not qobuz.")
    assert not jobs_folder(lib).exists()


def test_a_sign_in_with_a_damaged_settings_file_is_config_invalid(lib, capsys, fake_browser):
    fake_browser.scans = [found("Default")]
    lib.settings_file.write_bytes(b"this is not json" * 20)
    code, env = run_json(["login", "sign-in", "youtube", "--browser", "chrome"], capsys)
    assert (code, env["outcome"], env["reason"]) == (FAILED, "failed", "config_invalid"), env


# --- no music folder, no secret -------------------------------------------------------------------------------------

def test_no_login_command_of_this_file_needs_a_music_folder(tmp_path, monkeypatch, capsys, inline_workers, fake_qobuz,
                                                            fake_browser):
    """Setup works before a folder is chosen: each command answers as it does with one (`catalog.NEEDS_NO_LIBRARY`)."""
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
                 "login check qobuz"):
        code, env = run_json(shlex.split(line), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), (line, env)
    assert not (tmp_path / "music").exists()


def test_no_secret_reaches_an_answer_or_a_job_file(lib, capsys, fake_qobuz, fake_browser):
    fake_browser.scans = [found("Default")]
    save_qobuz_login(lib.support)
    save_spotify(lib.support)
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    seen = []
    for line in ("login check qobuz", "login skip qobuz", "login skip spotify", "login sign-out youtube", "login sign-out qobuz",
                 "login sign-out youtube --yes", "login sign-out spotify --yes", "login skip youtube", "help login check",
                 "login use youtube --browser chrome", "login check youtube", "login sign-in soundcloud --browser chrome",
                 "help login use", "help login sign-in"):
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
def test_every_example_runs_on_this_fixture(lib, capsys, command, fake_browser):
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
}


@pytest.mark.parametrize("name", sorted(GOLDEN_LINES))
def test_the_page_is_the_golden_text(name, lib, tmp_path, capsys, fake_browser):
    if name == "login_use_not_signed_in":
        fake_browser.answer = {"ok": False, "problem": "not_logged_in", "kbps": None, "detail": ""}
    fake_browser.scans = [found("Default")]
    save_qobuz_login(lib.support)
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, page, _, _ = golden_page(GOLDEN_LINES[name], tmp_path, capsys)
    assert code == (NEEDS_PERSON if name == "login_use_not_signed_in" else OK)
    check_golden(name, page)

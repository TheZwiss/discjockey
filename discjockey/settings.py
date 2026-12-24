"""User settings that the hub (and, for today's extra downloads, `limits set --extra-today`) can change: settings.json
in the support folder."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Callable, Mapping

from . import library
from .accounts import ACCOUNTS, BROWSERS, DEFAULT_LIMITS

DEFAULT_DAILY_LIMIT = 60
MAX_DAILY_LIMIT = 500
MAX_EXTRA = 200


class SettingsError(Exception):
    pass


CHECK_KEYS = frozenset({"ok", "problem", "kbps", "at"})  # a saved login check (spec settings-setup §6.2)


@dataclass(frozen=True)
class Account:
    """A YouTube Premium or SoundCloud Go+ login: which browser and browser profile hold it (never a cookie), its own
    daily limit, and the last check's outcome (Settings shows it without checking again)."""
    browser: str
    daily_limit: int
    extra_date: str | None = None
    extra_amount: int = 0
    profile: str | None = None  # the browser profile's folder (Chrome "Profile 2", a Firefox profile); None: default
    last_check: Mapping | None = field(default=None, hash=False)  # {ok, problem, kbps, at}
    # YouTube only: the last check that said anything about Premium found none. Stays until a check finds Premium or
    # the login changes, so a later check that fails to say (offline, login lost) does not make a free login a
    # download account (`Settings.download_accounts`)
    liked_only: bool = False


@dataclass(frozen=True)
class Settings:
    daily_qobuz_limit: int = DEFAULT_DAILY_LIMIT
    extra_date: str | None = None  # the day the one-time extra applies to (ISO date)
    extra_amount: int = 0
    accounts: Mapping[str, Account] = field(default_factory=dict, hash=False)  # missing: not set up
    qobuz_skipped: bool = False  # "I don't have Qobuz" in setup
    # "Got it" on the Download limits page: per service, the time up to which its warning signs were seen
    warnings_seen: Mapping[str, str] = field(default_factory=dict, hash=False)
    qobuz_last_check: Mapping | None = field(default=None, hash=False)  # {ok, problem, kbps, at} of the last login
    spotify_skipped: bool = False  # Spotify left out in setup (connect it later in Settings)
    import_skipped: bool = False  # "Your existing music" left out in setup (add folders later in Settings)
    # Settings' "Read my Liked music" (sources-round D5): YouTube Music's Liked music (`LM`) is read through the YouTube
    # login, the one thing a playlist read does with an account. Off by default; it can only be turned on with a
    # YouTube account set up
    read_liked_music: bool = False
    # Settings' / Setup's "Upgrade automatically when I sync" (issue 33 stage C): the user's standing go for the sync
    # to end with one AIFF batch of the upgrades that need no decision (`auto_upgrade.py`). On by default; a settings
    # file without the key reads as on
    auto_upgrade: bool = True
    # The Sync page's scope switches (issue 39 V2.5b): the collections left out of a sync (`playlist:<ref>` /
    # `folder:<path>` targets) and the weekly kinds switched off (`SCOPE_KINDS`). Nothing listed: everything is on
    scope_off: tuple[str, ...] = ()
    weekly_off: tuple[str, ...] = ()

    @property
    def reads_liked_music(self) -> bool:
        """Whether an `LM` line is read: the choice is on and a YouTube account is set up to read it with."""
        return self.read_liked_music and "youtube" in self.accounts

    @property
    def download_accounts(self) -> Mapping[str, Account]:
        """The accounts downloads go through: the one place that decides it. A YouTube login whose last check found no
        Premium is kept to read Liked music with and is never used for a download (no cookies, no limit, no usage
        row), so downloads behave as with no YouTube account; it stays that way through checks that say nothing about
        Premium (`Account.liked_only`). A SoundCloud login without Go+ is used on purpose (it tries Go+ on every
        track). A check that finds Premium makes the YouTube login a download account."""
        free = self.accounts.get("youtube")
        if free is not None and (free.liked_only or (free.last_check or {}).get("problem") == "no_premium"):
            return {k: v for k, v in self.accounts.items() if k != "youtube"}
        return self.accounts

    def extra_for(self, day: date) -> int:
        return self.extra_amount if self.extra_date == day.isoformat() else 0

    def limit_of(self, service: str) -> int:
        return self.daily_qobuz_limit if service == "qobuz" else self.accounts[service].daily_limit

    def extra_of(self, service: str, day: date) -> int:
        if service == "qobuz":
            return self.extra_for(day)
        a = self.accounts[service]
        return a.extra_amount if a.extra_date == day.isoformat() else 0

    def with_limit(self, service: str, limit: int, extra_date: str | None, extra_amount: int) -> Settings:
        if service == "qobuz":
            return replace(self, daily_qobuz_limit=limit, extra_date=extra_date, extra_amount=extra_amount)
        a = replace(self.accounts[service], daily_limit=limit, extra_date=extra_date, extra_amount=extra_amount)
        return replace(self, accounts={**self.accounts, service: a})

    def with_seen(self, service: str, until: str) -> Settings:
        return replace(self, warnings_seen={**self.warnings_seen, service: until})

    def with_account(self, service: str, browser: str | None, profile: str | None = None) -> Settings:
        """browser None forgets the login (its limit goes with it; the usage history in state.json stays). Another
        browser or profile keeps the limit and drops the last check (it was about the old login)."""
        accounts = {k: v for k, v in self.accounts.items() if k != service}
        if browser is None and service == "youtube":
            # nothing to read Liked music with any more; signing in again does not turn it back on by itself
            return replace(self, accounts=accounts, read_liked_music=False)
        if browser is not None:
            old = self.accounts.get(service)
            accounts[service] = (replace(old, browser=browser, profile=profile, last_check=None, liked_only=False) if old
                                 else Account(browser, DEFAULT_LIMITS[service], profile=profile))
        return replace(self, accounts=accounts)

    def with_check(self, service: str, check: Mapping) -> Settings:
        """The last login check of Qobuz or of a set-up account. A YouTube check that found no Premium marks the login
        `liked_only`, one that found Premium clears it, any other leaves it as it was."""
        if service == "qobuz":
            return replace(self, qobuz_last_check=dict(check))
        old = self.accounts[service]
        liked_only = old.liked_only
        if service == "youtube":
            liked_only = liked_only or (old.last_check or {}).get("problem") == "no_premium"
            if check.get("ok"):
                liked_only = False
            elif check.get("problem") == "no_premium":
                liked_only = True
        return replace(self, accounts={**self.accounts,
                                       service: replace(old, last_check=dict(check), liked_only=liked_only)})


def _extra(data: dict) -> tuple[str | None, int]:
    extra = data.get("extra_today") or {}
    return extra.get("date"), int(extra.get("amount", 0))


def _check(path: Path, name: str, limit: int, amount: int) -> None:
    if not 1 <= limit <= MAX_DAILY_LIMIT:
        raise SettingsError(f"{path.name}: {name} must be between 1 and {MAX_DAILY_LIMIT}.")
    if not 0 <= amount <= MAX_EXTRA:
        raise SettingsError(f"{path.name}: the extra amount must be between 0 and {MAX_EXTRA}.")


def _last_check(path: Path, raw: object) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != CHECK_KEYS or not isinstance(raw["ok"], bool):
        raise SettingsError(f"{path.name}: a last check must have ok, problem, kbps and at.")
    return dict(raw)


# The operation names a settings change is logged under (`history` reads them; `ops.log_change`, group `settings`)
LOGGED = {"auto_upgrade": "setting_auto_upgrade", "read_liked_music": "setting_read_liked_music",
          "limit": "setting_limit", "scope_off": "sync_scope_off", "scope_on": "sync_scope_on"}

SCOPE_KINDS = ("retry", "weekly")  # the weekly kinds the Sync page switches (`planModel.WEEKLY_KINDS`)
SCOPE_TARGET_PREFIXES = ("playlist:", "folder:")


def is_scope_target(item: str) -> bool:
    """Whether `item` names a collection the scope can leave out: `playlist:<ref>` or `folder:<path>`."""
    return item.startswith(SCOPE_TARGET_PREFIXES) and item.split(":", 1)[1] != ""


def _scope(path: Path, raw) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """settings.json's `sync_scope` as (off, weekly_off): absent is everything on; items that are not a known target
    or kind are dropped; repeats are dropped (the first keeps its place)."""
    if raw is None:
        return (), ()
    if not isinstance(raw, dict):
        raise SettingsError(f"{path.name}: sync_scope must have off and weekly_off.")

    def kept(key: str, ok: Callable[[str], bool]) -> tuple[str, ...]:
        items = raw.get(key) or []
        if not isinstance(items, list):
            raise SettingsError(f"{path.name}: sync_scope.{key} must be a list.")
        return tuple(dict.fromkeys(i for i in items if isinstance(i, str) and ok(i)))
    return kept("off", is_scope_target), kept("weekly_off", SCOPE_KINDS.__contains__)


def load_settings(path: Path) -> Settings:
    if not path.exists():
        return Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        limit = int(data.get("daily_qobuz_limit", DEFAULT_DAILY_LIMIT))
        day, amount = _extra(data)
        accounts = {}
        for service, a in (data.get("accounts") or {}).items():
            a_day, a_amount = _extra(a)
            profile = a.get("profile")
            if profile is not None and not isinstance(profile, str):
                raise SettingsError(f"{path.name}: accounts.{service}.profile must be a name.")
            liked_only = a.get("liked_only", False)
            if not isinstance(liked_only, bool):
                raise SettingsError(f"{path.name}: accounts.{service}.liked_only must be true or false.")
            accounts[str(service)] = Account(str(a["browser"]), int(a["daily_limit"]), a_day, a_amount, profile,
                                             _last_check(path, a.get("last_check")), liked_only)
        skipped = data.get("qobuz_skipped", False)
        if not isinstance(skipped, bool):
            raise SettingsError(f"{path.name}: qobuz_skipped must be true or false.")
        spotify_skipped = data.get("spotify_skipped", False)
        if not isinstance(spotify_skipped, bool):
            raise SettingsError(f"{path.name}: spotify_skipped must be true or false.")
        import_skipped = data.get("import_skipped", False)
        if not isinstance(import_skipped, bool):
            raise SettingsError(f"{path.name}: import_skipped must be true or false.")
        read_liked_music = data.get("read_liked_music", False)
        if not isinstance(read_liked_music, bool):
            raise SettingsError(f"{path.name}: read_liked_music must be true or false.")
        auto_upgrade = data.get("auto_upgrade", True)
        if not isinstance(auto_upgrade, bool):
            raise SettingsError(f"{path.name}: auto_upgrade must be true or false.")
        scope_off, weekly_off = _scope(path, data.get("sync_scope"))
        seen = data.get("warnings_seen") or {}
        if not isinstance(seen, dict) or not all(isinstance(v, str) for v in seen.values()):
            raise SettingsError(f"{path.name}: warnings_seen must map services to times.")
        s = Settings(limit, day, amount, accounts, skipped, {str(k): v for k, v in seen.items()},
                     _last_check(path, data.get("qobuz_last_check")), spotify_skipped, import_skipped,
                     read_liked_music, auto_upgrade, scope_off, weekly_off)
    except SettingsError:
        raise
    except OSError as e:
        raise SettingsError(f"{path.name} can't be read ({e.strerror or e}). Fix or delete it.") from None
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        raise SettingsError(f"{path.name} is not valid ({e}). Fix or delete it.") from None
    _check(path, "daily_qobuz_limit", s.daily_qobuz_limit, s.extra_amount)
    for service, a in s.accounts.items():
        if service not in ACCOUNTS:
            raise SettingsError(f"{path.name}: unknown account {service!r} (Discjockey knows {', '.join(ACCOUNTS)}).")
        if a.browser not in BROWSERS:
            raise SettingsError(f"{path.name}: unknown browser {a.browser!r} for {service} "
                                f"(use one of {', '.join(BROWSERS)}).")
        _check(path, f"accounts.{service}.daily_limit", a.daily_limit, a.extra_amount)
    return s


def extra_json(day: str | None, amount: int) -> dict | None:
    """The one-time extra as settings.json keeps it (`{date, amount}`, null when none is set)."""
    return {"date": day, "amount": amount} if day else None


def save_settings(path: Path, s: Settings) -> None:
    data = {"daily_qobuz_limit": s.daily_qobuz_limit, "extra_today": extra_json(s.extra_date, s.extra_amount),
            "qobuz_skipped": s.qobuz_skipped, "spotify_skipped": s.spotify_skipped,
            "import_skipped": s.import_skipped, "read_liked_music": s.read_liked_music,
            "auto_upgrade": s.auto_upgrade,
            "sync_scope": {"off": list(s.scope_off), "weekly_off": list(s.weekly_off)},
            "warnings_seen": dict(s.warnings_seen),
            "qobuz_last_check": dict(s.qobuz_last_check) if s.qobuz_last_check else None,
            "accounts": {k: {"browser": a.browser, "profile": a.profile, "daily_limit": a.daily_limit,
                             "extra_today": extra_json(a.extra_date, a.extra_amount),
                             "last_check": dict(a.last_check) if a.last_check else None,
                             "liked_only": a.liked_only}
                         for k, a in s.accounts.items()}}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def update_settings(path: Path, change: Callable[[Settings], Settings]) -> Settings:
    """The file as it is now, changed by `change`, saved: the one read-change-write of settings.json, under the support
    lock so that two processes (two windows, a terminal, a worker) never lose each other's change. Raises
    `library.SupportBusy` when the lock stays held, `SettingsError` for a file that can't be read. Returns what it saved."""
    with library.support_lock(path.parent):
        return update_settings_held(path, change)


def update_settings_held(path: Path, change: Callable[[Settings], Settings]) -> Settings:
    """`update_settings` for a caller that holds the support lock already (the hub, which takes the library lock briefly
    inside it: lock order support, library, rekordbox.lock). The lock is not re-entrant."""
    new = change(load_settings(path))
    save_settings(path, new)
    return new

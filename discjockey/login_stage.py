"""A running job's login saves, kept in the job's own folder until the job has let go of the library (issue 42).

Lock order is support lock, then library lock. A sync or download holds the library for its whole run, and while it runs
it must save two login files: Spotify's refreshed token and Qobuz's app id and secrets. Taking the support lock for those
saves would take it inside the library lock. So while a job holds the library, `staging` sends this process's saves to
`<support>/jobs/<id>/logins/` (no lock: the folder is the job's own), and `apply` writes them into the support folder
under the support lock once the library is let go. A job that never finished (a crash) leaves its folder behind; the
next job start applies it (`Registry.unapplied_logins`).

These files hold a secret (a Spotify token): mode 0600 in a 0700 folder, read by nothing but this module, removed once
applied. Everything here is engine code: no hub import (the hub's `Jobs` and `Registry` call in).

A staged Spotify token never outlives the login it refreshed. It names the refresh token of `.spotify_token.json` that it
replaces (`replaces`) and counts only while the file still holds that one. A sign-out, a new Client ID, a new login or
another process's refresh all change or remove the file, and then a staged copy would bring the old login back."""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path

from . import library

log = logging.getLogger(__name__)

LOGINS = "logins"  # the folder inside a job's folder
QOBUZ_APP = "qobuz_app.json"  # {"app_id": str, "secrets": [str, ...]}
SPOTIFY_TOKEN = ".spotify_token.json"  # keeps its name in the support folder: {"replaces": refresh token, "token": {...}}

_ACTIVE: dict[str, Path] = {}  # support folder -> the job folder this process's saves go to
_GUARD = threading.Lock()


def _key(support: Path) -> str:
    return str(Path(support).resolve())


@contextmanager
def staging(support: Path, job_dir: Path):
    """For the block, this process's login saves for `support` go to `job_dir/logins/`. A process holds the library for
    one job at a time, so a second staging for the same support folder is a bug."""
    key = _key(support)
    with _GUARD:
        if key in _ACTIVE:
            raise RuntimeError(f"Login saves for {support} are already staged in {_ACTIVE[key]}.")
        _ACTIVE[key] = Path(job_dir)
    try:
        yield
    finally:
        with _GUARD:
            _ACTIVE.pop(key, None)


def folder(support: Path) -> Path | None:
    """Where this process's login saves for `support` go right now, or None: they are written to the support folder."""
    with _GUARD:
        job_dir = _ACTIVE.get(_key(support))
    return None if job_dir is None else job_dir / LOGINS


def try_stage(support: Path, name: str, data: dict) -> bool:
    """Writes `name` into the staging folder if a job is staging for `support` now, whole or not at all (mode 0600,
    folder 0700; no support lock), and says whether it did. False: nothing is staged, the caller writes the support
    folder itself. The lookup and the write happen under one guard, and `staging` ends under the same guard, so a save
    never lands after the staging has ended (and `apply`, which runs after it, never misses one)."""
    with _GUARD:
        job_dir = _ACTIVE.get(_key(support))
        if job_dir is None:
            return False
        _write(job_dir / LOGINS / name, data)
    return True


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)  # also if an old .tmp file had other permissions
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def staged(support: Path, name: str) -> list[Path]:
    """Every `<support>/jobs/*/logins/<name>` that exists (the running job's and a crashed job's)."""
    try:
        return sorted(p for p in (Path(support) / "jobs").glob(f"*/{LOGINS}/{name}") if p.is_file())
    except OSError:
        return []


# --- Spotify's token ---------------------------------------------------------------------------------------------

def _file_refresh_token(support: Path) -> str | None:
    """The refresh token `.spotify_token.json` holds now (no lock: the file is replaced whole), or None."""
    data = _read(Path(support) / SPOTIFY_TOKEN)
    token = (data or {}).get("refresh_token")
    return token if isinstance(token, str) and token else None


def stage_spotify_token(support: Path, token: dict) -> bool:
    """A refreshed token while a job holds the library. False: nothing is being staged, the caller writes the file
    itself. True: handled; with no readable token file the login was removed during the run and there is nothing to
    keep, so nothing is written. Whether a job is staging, the token file's refresh token and the write all happen
    under the one guard `staging` ends under, so the staging cannot end between the decision and the write (a caller
    told True never needs to write, one told False never sees a staging that ended after its answer was counted)."""
    with _GUARD:
        job_dir = _ACTIVE.get(_key(support))
        if job_dir is None:
            return False
        replaces = _file_refresh_token(support)
        if replaces is None:
            return True
        _write(job_dir / LOGINS / SPOTIFY_TOKEN, {"replaces": replaces, "token": token})
    return True


def _current_token(data: dict | None, refresh_token: str | None) -> dict | None:
    """The token of a staged file when it still replaces the file's token as it is now, else None."""
    token = (data or {}).get("token")
    if refresh_token is None or not isinstance(token, dict) or data.get("replaces") != refresh_token:
        return None
    return token if token.get("access_token") and token.get("refresh_token") else None


def current_spotify_tokens(support: Path) -> list[dict]:
    """The staged Spotify tokens that still count (one helper for the readers and for `apply`)."""
    refresh_token = _file_refresh_token(support)
    return [t for p in staged(support, SPOTIFY_TOKEN) if (t := _current_token(_read(p), refresh_token)) is not None]


# --- applying ---------------------------------------------------------------------------------------------------

def apply(support: Path, job_dir: Path, wait_s: float) -> bool:
    """Writes what `job_dir/logins/` holds into the support folder, under the support lock, then removes the folder
    (stale copies too). Call it once the library lock is let go. False when the support lock stayed busy (nothing is
    removed: the next job start tries again) or the write failed; it never raises for a failed save, so a job's
    outcome never changes by it. True when there was nothing to apply or it was applied."""
    target = Path(job_dir) / LOGINS
    if not target.is_dir():
        return True
    try:
        with library.support_lock(support, wait_s=wait_s):
            if target.is_dir():  # another process may have applied it while this one waited for the lock
                _apply_held(Path(support), target)
                shutil.rmtree(target)
    except library.SupportBusy:
        log.warning("login saves of job %s wait: another Discjockey process holds the support folder", Path(job_dir).name)
        return False
    except Exception as e:  # noqa: BLE001  the files hold a secret: the log says what failed, never the content
        log.warning("login saves of job %s could not be applied (%s)", Path(job_dir).name, type(e).__name__)
        return False
    return True


def _apply_held(support: Path, target: Path) -> None:
    """The writes of `apply`; the caller holds the support lock. The two parts are independent: Spotify's token goes
    first (it cannot be fetched again), and one that fails never stops the other. Raises once both have run if either
    failed, so `apply` keeps the folder for the next start. Imported here: `qobuz` and `sources.spotify` import this
    module."""
    failed = False
    for part in (_apply_spotify, _apply_qobuz):
        try:
            part(support, target)
        except Exception as e:  # noqa: BLE001  the files hold a secret: the log says what failed, never the content
            log.warning("a login save of %s could not be applied (%s)", part.__name__[len("_apply_"):], type(e).__name__)
            failed = True
    if failed:
        raise RuntimeError("a login save could not be applied")


def _apply_spotify(support: Path, target: Path) -> None:
    from .sources import spotify

    file_token = _read(support / SPOTIFY_TOKEN)
    refresh_token = _file_refresh_token(support)
    token = _current_token(_read(target / SPOTIFY_TOKEN), refresh_token)
    if token is not None and token.get("expires_at", 0) > (file_token or {}).get("expires_at", 0):
        spotify._write_token_file(support / SPOTIFY_TOKEN, token)


def _apply_qobuz(support: Path, target: Path) -> None:
    from . import qobuz

    app = _read(target / QOBUZ_APP)
    if app is not None:
        qobuz._merge_secrets(library.SupportPaths(support=support), str(app.get("app_id") or ""),
                             [str(s) for s in app.get("secrets") or []])

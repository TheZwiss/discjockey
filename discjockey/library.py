"""Everything about the library on disk: where things live (the music folder, its .discjockey/, the support
folder), the lock, its records (library.db through db.py; state.json before the migration), names, safe renames,
the scan."""
from __future__ import annotations

import errno
import fcntl
import functools
import hashlib
import itertools
import json
import logging
import os
import shutil
import signal
import sqlite3
import stat
import threading
import time
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal

from .content_key import content_key
from .events import Emit, Message, no_emit
from .models import FileAudio, ScanSummary, named
from .names import fold, id_tags
from .problem import Problem

log = logging.getLogger(__name__)

STATE_VERSION = 1


SUPPORT_ENV = "DISCJOCKEY_SUPPORT"  # tests and developer runs against a scratch library
DATA_DIR = ".discjockey"  # the library's own files inside the music folder


@dataclass(frozen=True, kw_only=True)
class SupportPaths:
    """What belongs to this Mac and user, not to one library (spec public-release §4): the music folder's place,
    settings, logins, caches. ~/Library/Application Support/Discjockey, or $DISCJOCKEY_SUPPORT."""
    support: Path

    @property
    def config_file(self) -> Path:
        return self.support / "config.json"

    @property
    def settings_file(self) -> Path:
        return self.support / "settings.json"

    @property
    def spotify_app(self) -> Path:
        return self.support / ".spotify_app.json"

    @property
    def spotify_token(self) -> Path:
        return self.support / ".spotify_token.json"

    @property
    def streamrip_dir(self) -> Path:
        return self.support / "streamrip"

    @property
    def cache(self) -> Path:
        return self.support / "cache"

    @property
    def window_file(self) -> Path:
        """The window's page-server port, kept so its saved settings keep their address (hub/window_port.py)."""
        return self.support / "window.json"

    @property
    def window_lock(self) -> Path:
        """Held while a Discjockey window uses this support folder (hub/window_port.py)."""
        return self.support / ".window.lock"


@dataclass(frozen=True)
class Paths(SupportPaths):
    """One library: `root` is the music folder the user chose (what rekordbox points at), with Discjockey's own files
    for it in root/.discjockey/; `support` is this Mac's support folder. Every path in state.json is relative to
    root. .tmp/ is inside root on purpose: run_op renames from it into Library/, which is only atomic on one drive."""
    root: Path

    @property
    def db_file(self) -> Path:
        """The library's records (db.py owns what is in it)."""
        return self.data / "library.db"

    @property
    def state_backup(self) -> Path:
        """state.json as it was when it moved into library.db (the migration's backup)."""
        return self.data / "state.v1.json"

    @property
    def library(self) -> Path:
        return self.root / "Library"

    @property
    def superseded(self) -> Path:
        return self.root / "Superseded"

    @property
    def upgrades_ready(self) -> Path:
        return self.root / "Upgrades ready"

    @property
    def playlists_file(self) -> Path:
        return self.root / "playlists.txt"

    @property
    def data(self) -> Path:
        return self.root / DATA_DIR

    @property
    def state_file(self) -> Path:
        """Before the migration the records; after it a stub that stops an older Discjockey."""
        return self.data / "state.json"

    @property
    def playlist_copies(self) -> Path:
        """playlists.txt as it was before each change that `history` can undo by putting the file back (newest 20)."""
        return self.data / "playlists"

    @property
    def tmp(self) -> Path:
        return self.data / ".tmp"

    @property
    def reports(self) -> Path:
        return self.data / "reports"

    @property
    def undo(self) -> Path:
        """The parked downloads a swap used, kept (one folder per step) while the swap can still be undone."""
        return self.data / "undo"

    @property
    def pending_signs(self) -> Path:
        """Warning signs not written into library.db yet (pending_signs.py)."""
        return self.data / "pending_signs.json"

    @property
    def not_lossless_md(self) -> Path:
        return self.data / "not_lossless.md"

    @property
    def lock(self) -> Path:
        return self.data / ".lock"

    @property
    def operations_log(self) -> Path:
        return self.reports / "operations.jsonl"


@dataclass(frozen=True)
class Resolved:
    """Where Discjockey stands when it starts: `paths` when the chosen music folder is there; otherwise `problem` says
    why not — "not_chosen" (no folder chosen yet: Setup's first step) or "missing" (config.json names a folder that
    isn't there, e.g. on an unplugged drive; `music_folder` is that folder)."""
    support: Path
    paths: Paths | None
    problem: str | None
    music_folder: Path | None


def support_dir(environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    environ = os.environ if environ is None else environ
    if environ.get(SUPPORT_ENV):
        return Path(environ[SUPPORT_ENV]).expanduser()
    return (home or Path.home()) / "Library" / "Application Support" / "Discjockey"


def read_music_folder(support: Path) -> Path | None:
    """The music folder config.json names. None when none was chosen: no file, or a file that names no absolute
    path (a damaged file then asks for the folder again instead of guessing)."""
    try:
        data = json.loads(SupportPaths(support=support).config_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    folder = data.get("music_folder") if isinstance(data, dict) else None
    return Path(folder) if isinstance(folder, str) and Path(folder).is_absolute() else None


def resolve_in(support: Path) -> Resolved:
    folder = read_music_folder(support)
    if folder is None:
        return Resolved(support, None, "not_chosen", None)
    if not folder.is_dir():  # never made here: an unplugged drive must not get a fresh empty library
        return Resolved(support, None, "missing", folder)
    return Resolved(support, Paths(folder, support=support), None, folder)


def resolve_paths(environ: Mapping[str, str] | None = None, home: Path | None = None) -> Resolved:
    """The support folder ($DISCJOCKEY_SUPPORT or Application Support) and the
    music folder its config.json names."""
    return resolve_in(support_dir(environ, home))


class LockHeld(Problem):
    """The engine lock is held by another run (`Problem`'s fields; the bridge answers it as console)."""

    def __init__(self, message: str = "", *, reason: str | None = None, next: Iterable[Mapping] = (),
                 person_steps: Iterable[Mapping] = (), data: Mapping | None = None):
        super().__init__(message, reason=reason, next=next, person_steps=person_steps, data=data)


LOCK_PROBE = threading.Lock()
LOCK_TRIES, LOCK_RETRY_S = 6, 0.02


def try_flock(fd: int) -> bool:
    """One non-blocking try for the engine lock. LOCK_PROBE keeps the hub's console probe (jobs.lock_free) and a
    run_lock in this process from trying at the same moment, so the probe never makes the hub's own job "busy"."""
    with LOCK_PROBE:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


SUPPORT_LOCK = ".support.lock"
SUPPORT_WAIT_S, SUPPORT_RETRY_S = 2.0, 0.02
# a login file a running job must keep (a rotated Spotify token, Qobuz's app secrets): waits out a tools install
SUPPORT_LOGIN_WAIT_S = 60.0
SUPPORT_BUSY = "Another Discjockey process is saving its own settings. Try again in a moment."


class SupportBusy(Problem):
    """The support lock stayed held for the whole wait (`reason` support_lock; outcome busy, `Problem`'s fields)."""

    def __init__(self, *, next: Iterable[Mapping] = (), person_steps: Iterable[Mapping] = (),
                 data: Mapping | None = None):
        super().__init__(SUPPORT_BUSY, reason="support_lock", next=next, person_steps=person_steps, data=data)


@contextmanager
def support_lock(support: Path, *, wait_s: float | None = None):
    """`<support>/.support.lock`, exclusive for the block: one read-change-write of settings.json, config.json, the
    login files or the tools folder at a time across every Discjockey process of this support folder (two windows,
    a window before Setup, a terminal, a worker; design §6.1). Waits up to `wait_s` (`SUPPORT_WAIT_S`), then raises SupportBusy.
    The OS lets go of it if the process dies. Not re-entrant: a second hold in the same process waits like any other."""
    support.mkdir(parents=True, exist_ok=True)
    fd = os.open(support / SUPPORT_LOCK, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        deadline = time.monotonic() + (SUPPORT_WAIT_S if wait_s is None else wait_s)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise SupportBusy() from None
                time.sleep(SUPPORT_RETRY_S)
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)


class NoLibrary(Exception):
    """No music folder to work in: none chosen yet, or the chosen one isn't there (an unplugged drive). The hub
    answers it as no_library; the console prints it and exits 2."""


MUSIC_GONE_TITLE = "Your music folder isn't there any more."  # heads its own problem (words.OWN_HEADLINES)
MUSIC_GONE = f"{MUSIC_GONE_TITLE} Connect the drive it is on, or choose the folder again. Nothing was changed."


@contextmanager
def run_lock(path: Path):
    """Exclusive for the whole run; the OS releases it if the process dies. Tries for about 100 ms before it gives
    up, so that a short probe from another process (the hub checking for a terminal run) is not taken for a run.
    The lock sits in the music folder's .discjockey/, which is made when needed; the music folder itself never is:
    a folder that went away (an unplugged drive) is NoLibrary, never a fresh empty library."""
    try:
        path.parent.mkdir(exist_ok=True)
    except FileNotFoundError:
        raise NoLibrary(MUSIC_GONE) from None
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        for attempt in range(LOCK_TRIES):
            if try_flock(fd):
                break
            if attempt < LOCK_TRIES - 1:
                time.sleep(LOCK_RETRY_S)
        else:
            raise LockHeld()
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)


class StateError(Exception):
    pass


def empty_state() -> dict:
    """The snapshot of a library with no records yet (plan library stage 1, I2)."""
    return {"version": 2, "tracks": {}, "pending": [], "qobuz_usage": {"days": {}, "signals": []}, "never": {},
            "ambiguous": {}, "files": [], "generation": 0, "decisions": {"same_song": [], "keep_both": []}}


OLD_RECORDS = ("Discjockey tried to save its records in the old format (state.json) after they moved to "
               "library.db. Nothing was changed.")

_MIGRATING = threading.local()  # .on: this thread is migrating state.json, so an old-format save is allowed


def load_state(paths: Paths) -> dict:
    """The library's snapshot (I2), for reading: takes no lock and writes nothing. From library.db once there is
    one; before the migration from state.json (version 1, the read-only keys filled in), so the window can show a
    library before its first change migrates it; with neither, an empty library. library.db gone after the
    migration is StateError (spec library-and-sources §12), for readers and writers alike (db.migrate): the backup
    state.v1.json is never shown nor restored, it may not know what Discjockey did since."""
    from . import db
    if paths.db_file.exists():
        try:
            with db.connect(paths.db_file, read_only=True) as conn:
                db.check(conn)
                return db.snapshot(conn, paths.library)
        except sqlite3.Error as e:
            raise db.unreadable(e) from None
    if not paths.state_file.exists():
        return empty_state()
    if db.is_stub(paths.state_file):
        raise StateError(db.DB_MISSING)
    return _v1_snapshot(paths, _load_v1(paths.state_file))


def watched_root(paths: Paths, path: str) -> str | None:
    """The import folder holding the snapshot path `path` (db.watched_root), so a file's Superseded/ and Upgrades
    ready/ places mirror its folder relative to its watched folder (spec §7, §10.5). None for a Library/ path, without
    opening library.db."""
    from . import db
    if not PurePosixPath(path).is_absolute() or not paths.db_file.exists():
        return None
    return db.innermost_root(_import_roots(paths), path)


def _import_roots(paths: Paths) -> list[str]:
    from . import db
    try:
        with db.connect(paths.db_file, read_only=True) as conn:
            return db.import_roots(conn)
    except sqlite3.Error as e:
        raise db.unreadable(e) from None


def watched_lookup(paths: Paths) -> Callable[[str], str | None]:
    """`watched_root` for many files: the import folders are read once, at the first absolute path."""
    from . import db
    roots = functools.cache(functools.partial(_import_roots, paths))

    def of(path: str) -> str | None:
        if not PurePosixPath(path).is_absolute() or not paths.db_file.exists():
            return None
        return db.innermost_root(roots(), path)
    return of


def _v1_snapshot(paths: Paths, state: dict) -> dict:
    """A version-1 state.json with the read-only keys a snapshot has (nothing is indexed yet: every file the old
    records name counts as placed by the app and online)."""
    for e in state["tracks"].values():
        e["online"], e["placed_by"], e["held"] = bool(e.get("path")), "app" if e.get("path") else None, False
    state["ambiguous"] = {}
    state["files"] = _walk_files(paths)
    return state


def open_state(paths: Paths, emit: Emit = no_emit, *, recovered: list[tuple[str, bool]] | None = None,
               read_only: bool = False) -> dict:
    """The snapshot for a writer (the caller holds the lock): open_records, then load_state. `read_only` (a dry run:
    issue 39 design §7.1) is the snapshot with no open_records: nothing is created, migrated or recovered, library.db
    is opened `mode=ro`, and a library not yet moved into library.db is shown from state.json as it is. The music
    folder still has to be there."""
    if read_only:
        if not paths.root.is_dir():
            raise NoLibrary(MUSIC_GONE)
        return load_state(paths)
    open_records(paths, emit, recovered=recovered)
    return load_state(paths)


def open_records(paths: Paths, emit: Emit = no_emit, *, recover: bool = True,
                 recovered: list[tuple[str, bool]] | None = None) -> bool:
    """A writer's open without the snapshot (the caller holds the lock). Moves state.json into library.db first when
    that hasn't happened yet (spec library-and-sources §5.3; its pending steps are finished on the way), gives a
    library that has neither file an empty library.db, and does the version check of every open. Without `recover`
    (a dry run: no music file is changed) a state.json that still has steps pending is left as it is, records and
    files alike, and the result is False; else True. The steps the migration finished are emitted as messages and
    also appended to `recovered` as (message, ok), when given, so the caller can put them in its report."""
    from . import db
    if not paths.root.is_dir():
        raise NoLibrary(MUSIC_GONE)
    if not recover and _pending_in_v1(paths):
        return False
    paths.data.mkdir(exist_ok=True)  # .discjockey/ only, never the music folder above it

    def finish(state: dict) -> None:
        for message, ok in recover_pending(paths, state):
            emit(Message("info" if ok else "warning", message))
            if recovered is not None:
                recovered.append((message, ok))

    _MIGRATING.on = True
    try:
        db.migrate(paths, facts=file_facts(paths), now=datetime.now(), emit=emit, recover=finish)
    finally:
        _MIGRATING.on = False
    return True


def _pending_in_v1(paths: Paths) -> bool:
    """state.json still holds the records (version 1, not yet moved into library.db) and has steps pending: moving
    it would finish them first, which renames music files. Unreadable is False: the migration says why."""
    try:
        if not paths.state_file.exists() or json.loads(paths.state_file.read_bytes()).get("version") != STATE_VERSION:
            return False
        return bool(_load_v1(paths.state_file)["pending"])
    except (OSError, ValueError, StateError):
        return False


def _load_v1(path: Path) -> dict:
    """A version-1 state.json (empty when there is none). Any other version, among them the stub the migration
    to library.db leaves, is StateError with the words an older Discjockey prints for it."""
    if not path.exists():
        return {"version": STATE_VERSION, "tracks": {}, "pending": [], "qobuz_usage": {"days": {}, "signals": []},
                "never": {}}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("version") != STATE_VERSION:
        raise StateError(
            f"{path.name} has version {data.get('version')}, this Discjockey only knows version "
            f"{STATE_VERSION}. Nothing was changed."
        )
    data.setdefault("tracks", {})
    data.setdefault("pending", [])
    data.setdefault("qobuz_usage", {"days": {}, "signals": []})
    data.setdefault("never", {})  # Spotify id -> {artist, title, folder, at}: "never download" (the hub's Sync page)
    return data


def file_facts(paths: Paths) -> Callable[[str], object]:
    """db.py's `facts`: size, mtime and content key of the file at a snapshot path, None when no file is there. A
    file that is there but can't be read gets no key (NULL); the next scan reads it again."""
    from . import db

    def facts(path: str):
        p = paths.root / path  # an absolute path (a file of an import folder) stays itself
        try:
            st = os.stat(p)
        except (FileNotFoundError, NotADirectoryError):
            return None
        if not stat.S_ISREG(st.st_mode):
            return None
        try:
            key = content_key(p)
        except OSError:
            key = None
        return db.FileFacts(st.st_size, st.st_mtime_ns, key)
    return facts


def full_fsync(fd: int) -> None:
    """On macOS os.fsync only hands the data to the drive, which may still lose it in a power cut;
    F_FULLFSYNC asks the drive to write it out. Falls back to os.fsync where that is not supported."""
    try:
        fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
    except (AttributeError, OSError):
        os.fsync(fd)


def fsync_dir(path: Path) -> None:
    """Makes a rename into `path` survive a power cut."""
    fd = os.open(path, os.O_RDONLY)
    try:
        full_fsync(fd)
    finally:
        os.close(fd)


def write_json_atomic(path: Path, data, *, parents: bool = False, **dump) -> None:
    """The whole file or nothing, also across a power cut: a temp file beside it, written out to the drive, then
    renamed over it. Makes the folder it sits in (and, with parents=True, the folders above it)."""
    path.parent.mkdir(parents=parents, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, **dump)
        f.flush()
        full_fsync(f.fileno())
    os.replace(tmp, path)
    fsync_dir(path.parent)


def save_state(paths: Paths, state: dict, *, rekeyed: Collection[str] = ()) -> None:
    """Writes a snapshot back into library.db, only what changed, in one transaction (db.save). `rekeyed`: files
    whose audio Discjockey rewrote in place (a swap, a rename onto a name) without an entry field changing; their
    size and content key are read again so a later scan doesn't take them for files replaced outside Discjockey.
    A library with neither library.db nor state.json gets its library.db here (as open_state would). A version-1
    dict is written to state.json only during the migration (its pending steps are finished there), otherwise it
    is StateError. A vanished music folder (an unplugged drive) is NoLibrary, never a new empty library."""
    from . import db
    try:
        paths.data.mkdir(exist_ok=True)  # .discjockey/ itself, never the music folder above it
    except FileNotFoundError:
        raise NoLibrary(MUSIC_GONE) from None
    if state.get("version") == STATE_VERSION:
        if not getattr(_MIGRATING, "on", False):
            raise StateError(OLD_RECORDS)
        try:  # the new state.json (e.g. a pending swap) survives a power cut before going on
            write_json_atomic(paths.state_file, state, indent=2, ensure_ascii=False, sort_keys=True)
        except FileNotFoundError:
            raise NoLibrary(MUSIC_GONE) from None
        return
    facts, now = file_facts(paths), datetime.now()
    try:
        if not paths.db_file.exists():
            if paths.state_file.exists():  # migrated before (or still to migrate): never a fresh database over it
                raise StateError(db.DB_MISSING)
            db.create(paths.db_file, state, library=paths.library, facts=facts, now=now)
            return
        indexed = [p for p in rekeyed if p.startswith("Library/")]  # Superseded/ and .tmp/ have no rows
        with db.connect(paths.db_file) as conn:
            db.save(conn, state, library=paths.library, facts=facts, now=now, rekeyed=indexed)
    except sqlite3.Error as e:
        raise db.unreadable(e) from None


def write_music_folder(support: Path, folder: Path) -> None:
    """config.json: the music folder this Mac uses. Written whole or not at all, under the support lock."""
    with support_lock(support):
        write_music_folder_held(support, folder)


def write_music_folder_held(support: Path, folder: Path) -> None:
    """`write_music_folder` for a caller that holds the support lock already (the hub takes the library lock briefly
    inside it: lock order support, library, rekordbox.lock)."""
    write_json_atomic(SupportPaths(support=support).config_file, {"music_folder": str(folder)}, parents=True,
                      indent=2, ensure_ascii=False)


def _walk_files(paths: Paths) -> list[str]:
    """Every file in Library/ (root-relative, NFC), for a snapshot read from a state.json nothing has indexed yet."""
    out = []
    if not paths.library.exists():
        return out
    for dirpath, dirnames, filenames in os.walk(paths.library):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith("."):
                continue
            rel = Path(dirpath, name).relative_to(paths.root).as_posix()
            out.append(unicodedata.normalize("NFC", rel))
    return sorted(out)


SWAP_PATH_KEYS = ("target", "staged", "backup", "parked", "held", "home")
# a Same track step for a file that isn't AIFF (convert.py): its files, and `crossing` maps a move's name ("place",
# "supersede") to its staged copy on another drive
CONVERT_PATH_KEYS = ("old", "new", "superseded", "staged", "parked", "held", "crossing")
# a Give it its clean name step (rename.py) and its undo: the file's old and new name (one folder, so no staged copy)
RENAME_PATH_KEYS = ("old", "new")


def op_paths(op: dict) -> list[str]:
    """Every file a pending step names: its renames, for a swap (and its undo) also target, staged, backup, parked,
    held and home, for a convert step (and its undo) its CONVERT_PATH_KEYS, for a rename step (and its undo) its
    RENAME_PATH_KEYS, for a Move to Trash step (trash.py) the files of its songs, and for a step that crosses drives
    (run_op, move_files: `staged` maps a rename's index to its copy) the staged copies."""
    out = [p for pair in op.get("renames", []) for p in pair]
    kind = op.get("kind")
    if kind == "trash":
        return [s["path"] for s in (op.get("songs") or {}).values()]
    keys = (CONVERT_PATH_KEYS if kind in ("convert", "convert_undo")
            else RENAME_PATH_KEYS if kind in ("rename", "rename_undo") else SWAP_PATH_KEYS)
    for k in keys:
        v = op.get(k)
        if isinstance(v, dict):
            out += v.values()
        elif v:
            out.append(v)
    return out


STEP_PENDING = ("Discjockey still has to finish an earlier change to this song, so it was left alone. Nothing was "
                "changed. It is finished when Discjockey starts again and can move the files.")


class StepPending(Problem):
    """A step on a song, or a file, that a pending step still names: refused until that step is over, so nothing is
    planned on a record that step has yet to write, and what it writes is never out of date."""

    def __init__(self) -> None:
        super().__init__(STEP_PENDING)


def step_songs(op: dict) -> set[str]:
    """The songs a pending step is about: its track, the songs of its `entries` (a folder move) and a Move to Trash's."""
    keys = {op.get("track_id"), *(op.get("entries") or {}), *(op.get("songs") or {})}
    return {k for k in keys if k}


def pending_songs(state: dict) -> set[str]:
    """The songs with a step still pending in `state`. Nothing else may change their files or plan on their records."""
    return {k for op in state.get("pending", []) for k in step_songs(op)}


def pending_tmp(paths: Paths, state: dict) -> set[str]:
    """The folders of .tmp/ that a step still pending in `state` names (a file it moves waits there), as `names.fold`
    of their names: ask for `fold(name)`."""
    prefix = fold(paths.tmp.relative_to(paths.root).as_posix()) + "/"
    return {fold(p)[len(prefix):].split("/")[0] for op in state.get("pending", []) for p in op_paths(op)
            if fold(p).startswith(prefix)}


def clear_tmp(paths: Paths, state: dict | None = None) -> None:
    """Empties .tmp/, except the folders of steps still pending in `state`: their downloaded file waits there
    for the next attempt to finish the step."""
    keep = pending_tmp(paths, state or {})
    if paths.tmp.is_dir():
        for child in paths.tmp.iterdir():
            if fold(child.name) in keep:
                continue
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
    paths.tmp.mkdir(parents=True, exist_ok=True)
    if state is not None:
        _prune_undo(paths, state)


def upgrade_undo(entry: dict | None) -> dict | None:
    """The undo record of an upgrade (upgrades.add_new / swap), kept in the entry's `rekordbox_check` until the user
    says the rekordbox check is done; None for every other check and for steps from before undo existed."""
    return ((entry or {}).get("rekordbox_check") or {}).get("undo") or None


def undo_chain(undo: dict) -> list[dict]:
    """`undo` and the undo records nested in it: a clean name given in the same item as a Convert (rename.rename_file
    after convert_file) keeps the Convert's check, with its undo, in its own `before`, so a second undo goes on."""
    out = []
    while undo:
        out.append(undo)
        undo = (((undo.get("before") or {}).get("rekordbox_check") or {}).get("undo")) if undo.get("kind") == "rename" \
            else None
    return out


def undo_paths(undo: dict) -> list[str]:
    """Every file an upgrade's undo needs: where the old file and the parked one go back to, and the kept parked
    copy of a swap (also those of the undo records nested in it, `undo_chain`). NameReserver keeps them free,
    _prune_undo keeps the copy."""
    out = []
    for u in undo_chain(undo):
        before = u.get("before") or {}
        out += [before.get("path"), (before.get("upgrade") or {}).get("file"), u.get("held")]
        if u.get("kind") == "convert":  # the old file in Superseded/, which the undo brings back
            out.append(u.get("old"))
    return [p for p in out if p]


def forget_undo(paths: Paths, undo: dict | None) -> None:
    """The undo is gone (the rekordbox check is done): the kept parked copy of a swap, a rendered New track or a Same
    track that made a new AIFF (`convert`) is deleted. The old file stays in Superseded/; the rekordbox backup the
    record named is no longer kept for it (`_prune_undo`)."""
    held = (undo or {}).get("held")
    if not held:
        return
    prefix = fold(paths.undo.relative_to(paths.root).as_posix()) + "/"
    if not fold(held).startswith(prefix) or ".." in PurePosixPath(held).parts:
        raise ValueError(f"{held} is not a kept upgrade, so Discjockey does not delete it")
    (paths.root / held).unlink(missing_ok=True)
    try:
        (paths.root / held).parent.rmdir()
    except OSError:  # not empty, or already gone
        pass


def _prune_undo(paths: Paths, state: dict) -> None:
    """Deletes the kept parked copies no undo record and no pending step names any more (a check overwritten by a
    later step, an undo that finished, a crash in between), then the rekordbox backups beyond the newest 3 that no
    undo record, pending step or unfinished AIFF batch names (`backup.prune`)."""
    _prune_backups(paths, state)
    if not paths.undo.is_dir():
        return
    keep = {fold(p) for e in state.get("tracks", {}).values() if (u := upgrade_undo(e)) for p in undo_paths(u)}
    keep |= {fold(p) for op in state.get("pending", []) for p in op_paths(op)}
    for folder in paths.undo.iterdir():
        files = [folder] if not folder.is_dir() or folder.is_symlink() else list(folder.iterdir())
        for f in files:
            if fold(f.relative_to(paths.root).as_posix()) not in keep:
                if f.is_dir() and not f.is_symlink():
                    shutil.rmtree(f, ignore_errors=True)
                else:
                    f.unlink(missing_ok=True)
        if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
            folder.rmdir()


def _prune_backups(paths: Paths, state: dict) -> None:
    from .rekordbox import backup  # the rekordbox package builds on this module's paths only
    if not backup.backups_dir(paths).is_dir():
        return
    keep = {x["backup"] for e in state.get("tracks", {}).values() if (u := upgrade_undo(e))
            for x in undo_chain(u) if x.get("backup")}
    keep |= {rb["backup"] for op in state.get("pending", []) if (rb := op.get("rekordbox")) and rb.get("backup")}
    if paths.db_file.exists():
        from . import db
        with db.connect(paths.db_file) as conn:
            keep |= db.aiff_backups_in_use(conn)
    backup.prune(paths, keep)


def waiting_file(entry: Mapping | None) -> str | None:
    """The file in Upgrades ready/ that a song's record names as its waiting better version, or None."""
    return ((entry or {}).get("upgrade") or {}).get("file") or None


def delete_parked(paths: Paths, rel: str | None) -> None:
    """Deletes one of Discjockey's own parked downloads in Upgrades ready/, and refuses any other path."""
    if not rel:
        return
    prefix = fold(paths.upgrades_ready.relative_to(paths.root).as_posix()) + "/"
    if not fold(rel).startswith(prefix) or ".." in PurePosixPath(rel).parts:
        raise ValueError(f"{rel} is not a parked upgrade, so Discjockey does not delete it")
    (paths.root / rel).unlink(missing_ok=True)


def _drop_parked(paths: Paths, records: Mapping[str, Mapping], rel: str | None) -> None:
    """Deletes the waiting version a run_op step drops, unless one of `records` (as they are after the step) still
    names it as a waiting version. A path delete_parked refuses (the step's journal is read back from the disk) is
    left where it is: the step goes on."""
    if not rel or any(fold(waiting_file(e) or "") == fold(rel) for e in records.values()):
        return
    try:
        delete_parked(paths, rel)
    except ValueError as err:
        log.warning("%s", err)


def _names_held(e: Mapping) -> set[str]:
    """The names a song's record holds, folded: its file, its parked better version (in Upgrades ready/) and the
    places an upgrade's undo puts its files back."""
    held = [e.get("path"), waiting_file(e)]
    if (u := upgrade_undo(e)) is not None:
        held += undo_paths(u)
    return {fold(p) for p in held if p}


class NameReserver:
    """Picks final file names at execution time; never reuses a name on disk, in state or from this run. `watched`
    (`watched_lookup`): the import folder of a path, for a caller that asks about many files."""

    def __init__(self, root: Path, state: dict, watched: Callable[[str], str | None] | None = None):
        self.root = root
        self.watched = watched
        self.taken: set[str] = set()
        for e in state["tracks"].values():
            self.taken.update(_names_held(e))
        for op in state.get("pending", []):
            self.taken.update(fold(p) for p in op_paths(op))

    def is_taken(self, rel: str, *, leaving: str | None = None) -> bool:
        """`leaving`: a file that the same step moves away first, so that it being on disk doesn't take its name
        (a name that is reserved stays taken)."""
        if fold(rel) in self.taken:
            return True
        if leaving is not None and fold(rel) == fold(leaving):
            return False
        return (self.root / rel).exists()

    def fork(self) -> NameReserver:
        """A reserver that knows the same names as taken and reserves on its own, without reading the records again (a
        dry run asks one per song)."""
        other = object.__new__(type(self))
        other.root, other.watched, other.taken = self.root, self.watched, set(self.taken)
        return other

    def watched_root(self, paths: Paths, path: str) -> str | None:
        """`watched_root` of `path`, through this reserver's lookup when it has one."""
        return self.watched(path) if self.watched else watched_root(paths, path)

    def release(self, rel: str) -> None:
        self.taken.discard(fold(rel))

    def release_song(self, state: dict, track_id: str) -> None:
        """Frees the names only this song's record holds, for the file that takes the song's place. A name another
        song's record or a pending step holds too stays taken. A file on disk is still there (`is_taken`'s
        `leaving`)."""
        others = {name for key, e in state["tracks"].items() if key != track_id for name in _names_held(e)}
        others.update(fold(p) for op in state.get("pending", []) for p in op_paths(op))
        self.taken -= _names_held(state["tracks"][track_id]) - others

    def choose(self, dest_dir: str, stem: str, ext: str, track_id: str, *, leaving: str | None = None) -> str:
        """The stem, else with the song's ID tag (names.id_tags; none when `track_id` is "": a file of no song). In
        Superseded/ a counter follows ("<stem> (2)", ...), so a replaced file always finds a place there. `leaving`:
        `is_taken`'s."""
        names = [stem, *(f"{stem} {tag}" for tag in id_tags(track_id))]
        if fold(dest_dir).split("/")[0] == "superseded":
            names = itertools.chain(names, (f"{stem} ({n})" for n in itertools.count(2)))
        for candidate in names:
            rel = f"{dest_dir}/{candidate}{ext}"
            if not self.is_taken(rel, leaving=leaving):
                self.taken.add(fold(rel))
                return rel
        raise FileExistsError(f"no free file name for {stem}{ext} in {dest_dir}")


def safe_rename(root: Path, src: str, dst: str) -> None:
    """os.rename silently overwrites on macOS; this refuses instead."""
    s, d = root / src, root / dst
    if d.exists() and not (s.exists() and os.path.samefile(s, d)):
        raise FileExistsError(f"{dst} already exists")
    d.parent.mkdir(parents=True, exist_ok=True)
    os.rename(s, d)


# --- one rename, also across drives (plan library stage 4, I7) ---

STAGED_SUFFIX = ".discjockey-move"  # not an audio extension, so the scanner never sees a staged copy
COPY_MISMATCH = "the copy on the other drive didn't match the original"
DRIVE_GONE = "the drive of {path} isn't connected"
# W17 (plan library stage 4 I12): a pending step waits for a drive (recover_pending). Two forms: the scan is held
# with it (a file of the step is in a folder that is there) or it goes on with the other folders
SCAN_HELD_WORDS = "until then Discjockey doesn't look for new files"  # what only the held form says
DRIVE_WAITS = ("Couldn't finish a stopped change: the drive with {path} isn't connected. Connect it; " + SCAN_HELD_WORDS
               + ".")
DRIVE_WAITS_SCAN_GOES_ON = ("Couldn't finish a stopped change: the drive with {path} isn't connected. Connect it, "
                            "and Discjockey finishes the change.")
TWO_PLACES = ("{src} couldn't be removed from its drive ({reason}), so the file is in two places now: {src} and "
              "{dst}")
SOURCE_STAYS = "{src} couldn't be removed from its drive ({reason}), so it stays where it was"


class SourceKept(OSError):
    """A move to another drive whose source can't be removed (a read-only drive): the new copy was removed again,
    the file is only where it was."""


def device(path: Path) -> int:
    """The drive `path` is on (st_dev), or the drive of its nearest folder that exists. The one device test of a
    move: tests simulate a second drive by replacing it, never with a real volume."""
    while True:
        try:
            return os.stat(path).st_dev
        except FileNotFoundError:
            if path.parent == path:
                raise
            path = path.parent


def watched_roots(paths: Paths) -> list[Path]:
    """The music folder and the root of every import folder (library.db's), for `online`. Library/ is the music
    folder's (made by the first download when it isn't there), so its drive is the music folder's."""
    from . import db
    roots = [paths.root]
    if paths.db_file.exists():
        with db.connect(paths.db_file) as conn:
            roots += [f.path for f in db.watched_folders(conn) if f.kind != "library"]
    return roots


def online(path: Path, roots: Collection[Path]) -> bool:
    """Whether the drive `path` is on is there: the innermost of `roots` holding it is online (the scanner's rule:
    its folder exists, and a /Volumes drive is mounted); a path in none of them: its folder exists. A drive that
    isn't connected must never be mistaken for the folder above it (device() falls back that way): nothing is
    created or renamed into a mount point that is missing."""
    from .scanner import is_offline
    root = _innermost(path, roots)
    if root is None:
        return path.parent.is_dir()
    return not is_offline(root, os.path.ismount)


def folder_not_found(path: Path, roots: Collection[Path]) -> bool:
    """Whether `path`, which is not `online`, is so because its folder isn't found (moved, renamed, deleted) while its
    drive is there, not because a drive isn't connected (`scanner.away_reason`, of the folder `online` asks)."""
    from .scanner import away_reason
    return away_reason(_innermost(path, roots) or path.parent, os.path.ismount) == "missing"


def _innermost(path: Path, roots: Collection[Path]) -> Path | None:
    """The innermost of `roots` holding `path`, None when none does."""
    return max((r for r in roots if path.is_relative_to(r)), key=lambda r: len(r.parts), default=None)


def crosses(root: Path, src: str, dst: str) -> bool:
    """Whether moving `src` to `dst` goes to another drive (so it is a copy, then the source's removal). False when
    `src` is not there: the rename then fails or recovery decides, as for any other move."""
    try:
        return (root / src).exists() and device(root / src) != device((root / dst).parent)
    except FileNotFoundError:
        return False


def staging_path(dst: str) -> str:
    """Where a move across drives copies the file before it takes `dst`'s name: hidden, beside `dst`."""
    d = PurePosixPath(dst)
    return str(d.with_name(f".{d.name}{STAGED_SUFFIX}"))


def remove_staged(path: Path) -> None:
    """Removes a staged copy, and only a file with the staging name (hidden, STAGED_SUFFIX)."""
    if path.name.startswith(".") and path.name.endswith(STAGED_SUFFIX):
        path.unlink(missing_ok=True)


def _fsync_dir_quietly(path: Path) -> None:
    """fsync_dir after a rename that happened: best effort, the rename counts either way."""
    try:
        fsync_dir(path)
    except OSError:
        pass


def journal_crossings(root: Path, renames: list[tuple[str, str]]) -> tuple[dict[str, str], dict[str, int]]:
    """What a journaled step records before its first rename, for each rename that crosses drives (by its index,
    as a string: the op is JSON): the staged copy's path and the source's size (recovery's check of a staged copy
    whose source is gone)."""
    staged, size = {}, {}
    for i, (src, dst) in enumerate(renames):
        if crosses(root, src, dst):
            staged[str(i)] = staging_path(dst)
            size[str(i)] = os.stat(root / src).st_size
    return staged, size


def file_sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _copy_verified(src: Path, staged: Path) -> None:
    """src -> staged (a new file, never over one), written out to the drive, then read back and compared: the same
    SHA-256 as what was read, and the size the source had when the copy began and has now (a source cut short
    while it was read fails). A Ctrl-C held by deferred_interrupt stops it between chunks (KeyboardInterrupt)."""
    h = hashlib.sha256()
    with open(src, "rb") as fi, open(staged, "xb") as fo:
        size = os.fstat(fi.fileno()).st_size
        while chunk := fi.read(1 << 20):
            if interrupt_held():
                raise KeyboardInterrupt
            h.update(chunk)
            fo.write(chunk)
        fo.flush()
        full_fsync(fo.fileno())
    try:  # the modification time too, so the next scan sees the file unchanged; a drive that can't keep it is fine
        shutil.copystat(src, staged)
    except OSError:
        pass
    if not (os.stat(staged).st_size == size == os.stat(src).st_size) or file_sha256(staged) != h.hexdigest():
        raise OSError(errno.EIO, COPY_MISMATCH)


def move_path(root: Path, src: str, dst: str, staged: str | None, roots: Collection[Path] | None = None) -> None:
    """One rename of a journaled step (run_op, move_files and both recoveries). Refused (ENXIO, DRIVE_GONE) when
    `dst`'s drive isn't there (`online` against `roots`, default the music folder): no folder is ever made where a
    drive should be. On one drive, or without a recorded `staged` path: safe_rename (a leftover staged copy goes).
    To another drive: copy to `staged` (recorded in the step before this call), write it out, compare, take `dst`'s
    name (refused when it exists), and only then remove the source: the second half of a move, never the only copy.
    Any failure before that removes the staged copy and re-raises, the source untouched; when the source can't be
    removed (a read-only drive), the new copy goes again and SourceKept is raised: the file is in one place, its
    old one. A source that is already gone when the removal fails counts as removed: the copy is kept."""
    s, d = root / src, root / dst
    if not online(d, [root] if roots is None else roots):
        raise OSError(errno.ENXIO, DRIVE_GONE.format(path=dst))
    if staged is None or not crosses(root, src, dst):
        safe_rename(root, src, dst)
        if staged is not None:
            remove_staged(root / staged)
        return
    t = root / staged
    if d.exists():
        raise FileExistsError(f"{dst} already exists")
    remove_staged(t)  # a copy an earlier try left; the source is still there
    try:
        d.parent.mkdir(parents=True, exist_ok=True)
        _copy_verified(s, t)
        safe_rename(root, staged, dst)
    except BaseException:
        remove_staged(t)
        raise
    _fsync_dir_quietly(d.parent)
    try:
        os.unlink(s)
    except OSError as e:
        try:
            os.lstat(s)
            source_there = True
        except FileNotFoundError:
            source_there = False  # gone since (the user removed it): the copy at `dst` is the only one, it stays
        except OSError:
            source_there = True  # can't tell: assume it is there, and never keep the doubtful side
        if source_there:
            d.unlink(missing_ok=True)  # the verified copy; the original stays where it was
            raise SourceKept(e.errno, e.strerror or str(e)) from e


_HELD: list[list[int]] = []  # the Ctrl-Cs each open deferred_interrupt holds back, innermost last


def interrupt_held() -> bool:
    """A Ctrl-C arrived during the innermost deferred_interrupt block: a long copy stops for it. Only the main
    thread, the one that gets signals and opens the blocks, reads _HELD; any other thread gets False."""
    if threading.current_thread() is not threading.main_thread():
        return False
    return bool(_HELD and _HELD[-1])


@contextmanager
def deferred_interrupt():
    """Ctrl-C during the block is held back and raised when the block ends. A copy to another drive checks for it
    between chunks (interrupt_held) and stops with KeyboardInterrupt; the previous handler then hears of it too."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    received: list[int] = []
    old = signal.signal(signal.SIGINT, lambda signum, frame: received.append(signum))
    _HELD.append(received)
    try:
        yield
    except KeyboardInterrupt:
        if received and callable(old) and old is not signal.default_int_handler:
            old(signal.SIGINT, None)
        raise
    finally:
        for i in range(len(_HELD) - 1, -1, -1):  # by identity: equal (empty) lists of nested blocks are not the same
            if _HELD[i] is received:
                del _HELD[i]
                break
        signal.signal(signal.SIGINT, old)
    if received:  # hand the Ctrl-C to whoever was listening before (default: KeyboardInterrupt)
        if callable(old):
            old(signal.SIGINT, None)
        elif old != signal.SIG_IGN:
            raise KeyboardInterrupt


def run_op(paths: Paths, state: dict, track_id: str, renames: list[tuple[str, str]], entry: dict | None, *,
           entries: Mapping[str, dict] | None = None, label: str | None = None, parked: str | None = None) -> None:
    """A step that changes songs together with their files (issue 25: past the entry view, as move_files): the step
    is journaled in library.db first (db.journal_step: the renames, `entry` for `track_id`, `entries` (state key ->
    entry; a folder move changes many songs' paths in one step), `label` (names the step in recover_pending's
    messages) only when given, `parked` only when given, and `staged` and `size` (journal_crossings) only when a
    rename crosses drives), then each rename (move_path), then _finish_step writes those entries, only their songs and
    file rows, and ends the journal entry, in one transaction. Crash-safe: recover_pending finishes it.

    `parked`: the waiting better version (in Upgrades ready/) that the step's entries no longer name. It is part of
    the step (there may be no renames beside it): deleted inside that last transaction, once the records are accepted,
    so it goes exactly when they are written. A stop before the delete leaves record and file; one between the delete
    and the commit leaves the step journaled, and the next start writes the records. A caller never deletes it itself:
    a crash after the step would leave a file no record names.

    `state` is the caller's snapshot, which it goes on saving: it must be current (else StateError STALE, nothing
    moved, as its save would be refused), and it follows each write here: the new generation, and the entries once
    the step is done. A step on a song or file of a pending step is StepPending, nothing moved. A step that stops is
    dealt with as `_stopped_step` says (one rule with the next start's, `_recover_step`) and the error re-raised; one
    that stays journaled is in `state`'s pending too, so the caller's next saves keep it. A library without
    library.db gets it first (as save_state); an old-format state is StateError."""
    from . import db
    if state.get("version") != 2:
        raise StateError(OLD_RECORDS)
    if not paths.db_file.exists():
        save_state(paths, state)  # the library's first library.db (or the refusal when state.json is there)
    with deferred_interrupt():
        op = {"kind": db.STEP, "track_id": track_id, "renames": [list(r) for r in renames], "entry": entry}
        if entries is not None:
            op["entries"] = dict(entries)
        if label is not None:
            op["label"] = label
        if parked:
            op["parked"] = parked
        staged, size = journal_crossings(paths.root, renames)
        if staged:
            op.update(staged=staged, size=size)
        roots = watched_roots(paths)
        with _records(paths) as conn:
            state["generation"] = db.journal_step(conn, op, state.get("generation"))
        done = 0
        try:
            for i, (src, dst) in enumerate(renames):
                move_path(paths.root, src, dst, staged.get(str(i)), roots)
                done += 1
            with _records(paths) as conn:
                state["generation"] = _finish_step(paths, conn, state, op, db.step_entries(op))
        except BaseException as err:
            _stopped_step(paths, state, op, done, err, roots)
            raise
        _apply_entries(state, op)


# a rename that can't work as the disk is: taken back and the step dropped, never tried again
_NEVER_AGAIN = (FileExistsError, FileNotFoundError, SourceKept)


def _stopped_step(paths: Paths, state: dict, op: dict, done: int, err: BaseException,
                  roots: Collection[Path]) -> None:
    """A run_op step that stopped while the program runs, after `done` renames (the table of `_recover_step`). Nothing
    moved or deleted: the step is dropped. A rename the system refused, or a result the records refuse, after that: the renames
    are taken back, so the records say what is on the disk; the step is dropped when it can't work as it is, else it
    stays pending for the next start, as it does when a rename can't be taken back. Anything else (Ctrl-C, a power
    cut, records that can't be written just now) leaves it pending as it is: the next start finishes it."""
    from . import db
    # a step without renames has only its delete to show that it happened
    deleted = not op["renames"] and bool(op.get("parked")) and not (paths.root / op["parked"]).exists()
    if done or deleted:
        state.setdefault("pending", []).append(op)
        refused = isinstance(err, (db.SharedFile, ValueError))
        if not (refused or isinstance(err, OSError)):
            return
        stuck, _ = _take_back(paths.root, op["renames"], done, roots)
        if stuck or not (refused or isinstance(err, _NEVER_AGAIN)):
            return
        _mirror(state, op, keep=False)
    with _records(paths) as conn:
        state["generation"] = db.drop_pending(conn, op["op_id"])


def _take_back(root: Path, renames: list[list[str]], count: int,
               roots: Collection[Path]) -> tuple[str, str | None]:
    """The first `count` renames of a step undone, the last first, each only into a free place (a file that is gone
    has nothing to bring back). ("", None) when the files are where they were before the step; else why not, and the
    file the person has to move out of the way when one stands there. Journals nothing: `recover_renames` finishes a
    step from wherever a crash here leaves its files."""
    for src, dst in reversed(renames[:count]):
        old, new = root / src, root / dst
        if not (online(old, roots) and online(new, roots)):
            return DRIVE_GONE.format(path=short_path(new if online(old, roots) else old)), None
        try:
            if not new.exists():
                continue
            if old.exists() and not os.path.samefile(old, new):
                return f"another file is at {src} now", src
            move_path(root, dst, src, staging_path(src) if crosses(root, dst, src) else None, roots)
        except OSError as e:
            return f"could not move {dst} back ({e})", None
    return "", None


@contextmanager
def _records(paths: Paths):
    """A connection to library.db for one write of a step; a database error is StateError (db.unreadable), as in
    save_state."""
    from . import db
    try:
        with db.connect(paths.db_file) as conn:
            yield conn
    except sqlite3.Error as e:
        raise db.unreadable(e) from None


def _finish_step(paths: Paths, conn: sqlite3.Connection, state: dict, op: dict,
                 entries: Mapping[str, dict]) -> int:
    """The end of a run_op step whose renames are done, in one transaction: `entries` written, the files it put into
    Library/ read again (their audio may be new under an unchanged entry), and the waiting version it drops
    (`op["parked"]`; none in a journal from before the field) deleted (`run_op`). Returns the new generation."""
    drop = functools.partial(_drop_parked, paths, {**state["tracks"], **entries}, op.get("parked"))
    return _end_step(paths, conn, op["op_id"], entries, [dst for _, dst in op["renames"]], last=drop)


def _end_step(paths: Paths, conn: sqlite3.Connection, op_id: str, tracks: Mapping[str, dict],
              rekeyed: Collection[str], *, item: tuple[int, int, object] | None = None,
              app_placed: Collection[str] = (), audio: Mapping[str, FileAudio] | None = None,
              placed_by: Mapping[str, str] | None = None, missing: Mapping[str, dict] | None = None,
              last: Callable[[], None] | None = None) -> int:
    """db.end_step with this library's facts; of `rekeyed`, only files in Library/ (as save_state). `last`, `item` and
    `app_placed` go through (an AIFF batch's item done with the step; files Discjockey placed). Returns the new
    generation."""
    from . import db
    indexed = [p for p in rekeyed if p.startswith("Library/")]  # Superseded/ and .tmp/ have no rows
    return db.end_step(conn, op_id, tracks, library=paths.library, facts=file_facts(paths), now=datetime.now(),
                       rekeyed=indexed, item=item, app_placed=app_placed, audio=audio, placed_by=placed_by,
                       missing=missing, last=last)


# --- a step that keeps its journal entry in the caller's snapshot while it runs (the upgrade swap and its undo,
# issue 25): journaled in library.db past the entry view, mirrored in `state["pending"]`, so the caller's saves keep
# it; `state` follows each write (its generation, the step's entries once it ends) ---

def journal_op(paths: Paths, state: dict, op: dict) -> None:
    """Journals `op` before its first change on disk (db.journal_step: it gets an `op_id`; StateError STALE, nothing
    written, when `state` isn't current, as its save would be) and adds it to `state["pending"]`. A library without
    library.db gets it first (as save_state); an old-format state is StateError."""
    from . import db
    if state.get("version") != 2:
        raise StateError(OLD_RECORDS)
    if not paths.db_file.exists():
        save_state(paths, state)  # the library's first library.db (or the refusal when state.json is there)
    with _records(paths) as conn:
        state["generation"] = db.journal_step(conn, op, state.get("generation"))
    state.setdefault("pending", []).append(op)


def _mirror(state: dict, op: dict, keep: bool) -> None:
    """`state["pending"]` as library.db's rows: with `op` in place of its copy (matched by op_id; added when it has
    none), or without it."""
    pending = state.setdefault("pending", [])
    others = [o for o in pending if o.get("op_id") != op["op_id"]]
    if keep:
        at = next((i for i, o in enumerate(pending) if o.get("op_id") == op["op_id"]), len(others))
        others.insert(at, op)
    pending[:] = others


def mark_op(paths: Paths, state: dict, op: dict) -> None:
    """Stores a change to a journaled `op` made midway (db.replace_pending). An op journaled through the snapshot
    (no `op_id`: by a version before issue 25) is saved the way it was then, with `state`."""
    from . import db
    if "op_id" not in op:
        save_state(paths, state)
        return
    with _records(paths) as conn:
        state["generation"] = db.replace_pending(conn, op)
    _mirror(state, op, keep=True)


def end_op(paths: Paths, state: dict, op: dict, entries: Mapping[str, dict], *,
           rekeyed: Collection[str] = (), item: tuple[int, int, object] | None = None,
           app_placed: Collection[str] = (), audio: Mapping[str, FileAudio] | None = None,
           placed_by: Mapping[str, str] | None = None, missing: Mapping[str, dict] | None = None) -> None:
    """Ends a journaled `op`: `entries` (song key -> entry; none for a step that changed no entry) and the files
    `rekeyed` (as save_state's) written with the end of its journal entry, in one transaction (_end_step); then
    `state` takes the entries and loses the op. `item` (AIFF batch, seq, result) is marked done and the files
    `app_placed` become Discjockey's (`placed_by = 'app'`) and the file at each path of `audio` gets its `FileAudio`
    (`files.file_*`, which a changed content key cleared) in that transaction; `placed_by` (path -> who) gives a file
    its `placed_by` back (a Convert's undo); `missing` (path -> {since, size, mtime_ns, content_key}) makes the
    file's row a missing one again (the undo of a placement for a missing file, db.end_step). An op journaled through
    the snapshot (no `op_id`: by a version before issue 25) is ended the way it was then: the entries into `state`, the op out of its pending, save_state."""
    if "op_id" not in op:
        state["tracks"].update(entries)
        state["pending"].remove(op)
        save_state(paths, state, rekeyed=rekeyed)
        return
    with _records(paths) as conn:
        state["generation"] = _end_step(paths, conn, op["op_id"], entries, rekeyed, item=item,
                                        app_placed=app_placed, audio=audio, placed_by=placed_by, missing=missing)
    state["tracks"].update(entries)
    _mirror(state, op, keep=False)


def row_facts(paths: Paths, file_id: int | None) -> dict | None:
    """The size, mtime and content key the file row `file_id` holds (db.file_facts_of), or None."""
    from . import db
    if file_id is None:
        return None
    with _records(paths) as conn:
        return db.file_facts_of(conn, file_id)


def _apply_entries(state: dict, op: dict) -> None:
    if op.get("entry") is not None:
        state["tracks"][op["track_id"]] = op["entry"]
    for key, e in (op.get("entries") or {}).items():
        state["tracks"][key] = e


# --- the file journal (plan library stage 4, I7): single files moved outside the entry view ---

FileStep = Literal["tidy_move", "supersede"]
NOT_RECORDED = ("Finished an interrupted step for {name}, but Discjockey couldn't record the file's new place "
                "in its records.")


def move_files(paths: Paths, do: FileStep, renames: list[tuple[str, str]], *, ref: int, heir: int | None = None,
               label: str) -> None:
    """Moves single files past the entry view: the step is journaled in library.db first (db.add_pending, with
    `staged` and `size` for each rename that crosses drives), then each rename (move_path), then db.finish_file_op
    writes what it means for the rows and ends the journal entry in one transaction (`do`: `tidy_move` finishes the
    move `ref`; `supersede` drops the file row `ref`, `heir` taking over its song). Crash-safe: recover_pending
    finishes it. A step that moved nothing is dropped and the error re-raised. Each of these writes bumps the
    generation, so the caller holds no snapshot across this call. When the records refuse the result
    (sqlite3.IntegrityError: another song's row at the new place; ValueError) the step is dropped as well, since
    trying again can't help, and the error raised: the file is where the renames put it."""
    from . import db
    staged, size = journal_crossings(paths.root, renames)
    roots = watched_roots(paths)
    op = {"kind": "files", "do": do, "ref": ref, "heir": heir, "label": label,
          "renames": [list(r) for r in renames], "staged": staged, "size": size}
    with deferred_interrupt():
        with db.connect(paths.db_file) as conn:
            db.add_pending(conn, op)
        done = 0
        try:
            for i, (src, dst) in enumerate(renames):
                move_path(paths.root, src, dst, staged.get(str(i)), roots)
                done += 1
        except BaseException:
            if done == 0:
                with db.connect(paths.db_file) as conn:
                    db.drop_pending(conn, op["op_id"])
            raise
        with db.connect(paths.db_file) as conn:
            _finish_files(conn, op)


def _finish_files(conn: sqlite3.Connection, op: dict) -> None:
    from . import db
    try:
        db.finish_file_op(conn, op)
    except (sqlite3.IntegrityError, ValueError):
        db.drop_pending(conn, op["op_id"])
        raise


@dataclass(frozen=True)
class Recovered:
    problem: str  # "" when every rename is done
    done_any: bool  # a file is in its new place (a run_op step's records wait for all of them: `_recover_step`)
    wait: bool  # nothing decided: the step stays pending for the next start
    drive: str | None = None  # it waits for a drive that isn't connected: a file's path there (short_path)
    at: int = 0  # the index of the rename that couldn't be finished: those before it are done
    taken: bool = False  # the rename found its target taken just now (`wait` too: the callers that retry do)
    gone: tuple[str, ...] = ()  # files that were only to be put away (`unneeded`) and aren't there any more


def short_path(path: Path | str) -> str:
    """A path for the user's eyes: the home folder as `~`."""
    p, home = Path(path), Path.home()
    return "~/" + p.relative_to(home).as_posix() if p != home and p.is_relative_to(home) else p.as_posix()


@dataclass(frozen=True)
class Waits:
    """A step that stays pending, its message still to be worded: `holds` is whether it holds up the scan. `message`:
    the step's own words for what it waits for (a convert step waiting for rekordbox to quit), else they follow
    from `r`."""
    name: str
    r: Recovered
    holds: bool
    message: str | None = None


def waiting(w: Waits, scan_held: bool) -> tuple[str, bool]:
    """The message of a step that stays pending: W17 when it waits for a drive (`scan_held`: scan_library holds up
    the scan of the other folders, because any pending step does, else it goes on), else what stands in its way."""
    if w.message is not None:
        return w.message, False
    if w.r.drive is not None:
        return (DRIVE_WAITS if scan_held else DRIVE_WAITS_SCAN_GOES_ON).format(path=w.r.drive), False
    return f"Could not finish an interrupted step for {w.name} yet: {w.r.problem}", False


def recover_renames(root: Path, op: dict, roots: Collection[Path],
                    unneeded: Collection[str] = ()) -> Recovered:
    """A pending step's renames finished as far as the disk allows. A rename with an end on a drive that isn't
    connected waits (nothing is decided from a missing drive: its file may well be there). A rename found done
    counts; one not started is done now. One that crosses drives (op["staged"] has its index) is decided by its
    staged copy too (I7): source and target there with the same size and SHA-256 means only the source's removal
    was left; with the source gone and no target, a staged copy of the recorded size takes the target's name. A
    source that can't be removed ends the step with the file where it is, or in two places when the copy was
    already in place: never retried forever. Other staged copies go, except one of the wrong size with neither end
    there (kept, logged). A rename the system refuses otherwise waits. A rename with neither end there whose target is
    in `unneeded` (nothing will name the file: it was only to be put away) is no obstacle: its source is listed in
    `gone` and the rest goes on."""
    staged = op["staged"] if isinstance(op.get("staged"), dict) else {}  # a swap's `staged` is one path of its own
    sizes = op.get("size") or {}
    renames = op["renames"]
    done_any, gone = False, []
    for i, (src, dst) in enumerate(renames):
        copy = root / staged[str(i)] if str(i) in staged else None
        s_path, d_path = root / src, root / dst
        if not (online(s_path, roots) and online(d_path, roots)):
            away = short_path(d_path if online(s_path, roots) else s_path)
            return Recovered(DRIVE_GONE.format(path=away), done_any, True, drive=away, at=i)
        # the later renames of this step that take this one's old name (add as new, a bought file under the old name)
        refills = [later_src for later_src, later_dst in renames[i + 1:] if fold(src) == fold(later_dst)]
        try:
            s, d = s_path.exists(), d_path.exists()
            if d and not s:
                if copy:
                    remove_staged(copy)  # a spare copy beside the moved file
                done_any = True
                continue
            if s and d and any(not (root / later_src).exists() for later_src in refills):
                done_any = True  # moved away, then a later rename of this step took its name (add as new)
                continue
            if s and d and copy and s_path.stat().st_size == d_path.stat().st_size \
                    and file_sha256(s_path) == file_sha256(d_path):
                remove_staged(copy)
                try:
                    os.unlink(s_path)  # the verified copy has the target's name: the second half of the move
                except OSError as e:
                    return Recovered(TWO_PLACES.format(src=src, dst=dst, reason=e.strerror or e), done_any, False,
                                     at=i)
                done_any = True
                continue
            if s and d and refills:
                done_any = True  # done; another file stands at its old name now, which the later rename meets
                continue
            if s and not d:
                try:
                    move_path(root, src, dst, staged.get(str(i)), roots)  # it removes a leftover staged copy first
                except SourceKept as e:
                    return Recovered(SOURCE_STAYS.format(src=src, reason=e.strerror), done_any, False, at=i)
                done_any = True
                continue
            if not s and not d and copy and copy.is_file() and copy.stat().st_size == sizes.get(str(i)):
                safe_rename(root, staged[str(i)], dst)
                _fsync_dir_quietly(d_path.parent)
                done_any = True
                continue
        except OSError as e:  # e.g. permissions: keep the step pending and try again next start
            return Recovered(f"could not move {src} ({e})", done_any, True, at=i,
                             taken=isinstance(e, FileExistsError))
        if copy and s:
            remove_staged(copy)
        elif copy and copy.exists():  # neither end there: it may be the last remnant of a file the user removed
            log.warning("kept the staged copy %s: neither %s nor %s exists", copy, src, dst)
        if not s and not d and dst in unneeded and not refills:  # a reused name would not tell the two apart
            gone.append(src)
            continue
        return Recovered(f"both {src} and {dst} exist" if s else f"neither {src} nor {dst} exists", done_any, False,
                         at=i)
    return Recovered("", done_any, False, at=len(renames), gone=tuple(gone))


def _recovered(name: str, problem: str, done_any: bool) -> tuple[str, bool]:
    if not problem:
        return f"Finished an interrupted step for {name}", True
    if done_any:
        return f"Finished most of an interrupted step for {name}, but {problem}", False
    return f"Could not finish an interrupted step for {name}: {problem}", False


def _recover_files(paths: Paths, op: dict, roots: Collection[Path]) -> tuple[tuple[str, bool] | Waits, bool]:
    """A move_files step: its renames finished (recover_renames), then db.finish_file_op, or the journal entry
    dropped when no file moved. Returns the message (a Waits for a step that stays pending) and whether library.db was
    written."""
    from . import db
    name = op.get("label") or "a file"
    r = recover_renames(paths.root, op, roots)
    if r.wait and not r.done_any:
        return Waits(name, r, not waits_offline(op, paths.root, roots)), False
    with db.connect(paths.db_file) as conn:
        if not r.done_any:
            db.drop_pending(conn, op["op_id"])
        else:
            try:
                _finish_files(conn, op)
            except (sqlite3.IntegrityError, ValueError):
                return (NOT_RECORDED.format(name=name), False), True
    return _recovered(name, r.problem, r.done_any), True


def _step_name(op: dict) -> str:
    """How recover_pending's messages name a run_op step: its label, else its song."""
    e = op.get("entry") or {}
    return op.get("label") or named(e, op["track_id"])


NOT_FINISHED = "Could not finish an interrupted step for {name}: {problem}"
BACK = ". What the step had moved is back where it was."
HALF_WAY = ("Could not finish an interrupted step for {name} yet: {problem}. Its files couldn't be put back either: "
            "{stuck}. Discjockey leaves this song alone until it can finish.")
MOVE_AWAY = " Move {path} somewhere else, then start Discjockey again."
# of a song's record, what is decided about it and not about its file: a step finished later keeps the record's
_DECIDED_SINCE = ("hidden", "in_playlists")


def _unneeded(op: dict) -> set[str]:
    """The targets of a step's renames that its entry doesn't name as the song's file or its waiting version: a file
    only put away (Superseded/, .discjockey/undo/). Without an entry (a folder move) every target counts."""
    e = op.get("entry")
    if e is None:
        return set()
    named_now = {fold(p) for p in (e.get("path"), (e.get("upgrade") or {}).get("file")) if p}
    return {dst for _, dst in op["renames"] if fold(dst) not in named_now}


def _settle_step(paths: Paths, op: dict, roots: Collection[Path],
                 name: str) -> tuple[str, tuple[str, bool] | Waits]:
    """A pending run_op step's renames dealt with as `_recover_step`'s table says. Returns what becomes of the step
    ("write" its records, "drop" it, "keep" it pending) and the message."""
    r = recover_renames(paths.root, op, roots, unneeded=_unneeded(op))
    gone = " and ".join(f"{src} isn't there any more" for src in r.gone)
    if not r.problem:
        if gone and not r.done_any:  # every file it was to move is gone
            return "drop", (NOT_FINISHED.format(name=name, problem=gone), False)
        if gone:
            return "write", (f"Finished an interrupted step for {name}, but {gone}", False)
        return "write", (f"Finished an interrupted step for {name}", True)
    stuck, blocker = _take_back(paths.root, op["renames"], r.at, roots)
    if not stuck and (r.taken or not r.wait):
        problem = r.problem + BACK if r.done_any and r.at else r.problem
        return "drop", (NOT_FINISHED.format(name=name, problem=problem), False)
    said = _half_way(name, r.problem, stuck, blocker) if stuck and r.drive is None else None
    return "keep", Waits(name, r, holds_scan(op, paths.root, roots), said)


def _half_way(name: str, problem: str, stuck: str, blocker: str | None) -> str:
    """The message of a step that can neither go on nor be taken back."""
    said = HALF_WAY.format(name=name, problem=problem, stuck=stuck)
    return said + MOVE_AWAY.format(path=blocker) if blocker else said


def _recover_step(paths: Paths, state: dict, op: dict,
                  roots: Collection[Path]) -> tuple[tuple[str, bool] | Waits, bool]:
    """A run_op step an earlier run didn't finish. Its records are written only when every rename is where the step
    wanted it; else the records keep saying what was there before it, and the files are put back so that this is
    true. For the rename that can't be finished:

    The waiting version a step drops (`op["parked"]`) counts as its last action, after the renames: deleted as the
    records are written, kept while the step is pending and when it is dropped (`run_op`).

    | what stands in its way | the renames before it | the step |
    |---|---|---|
    | nothing: it is done, or can be done now | | goes on; records written after the last |
    | it can work later: a drive away, a permission, a file in use, a full drive (also: the parked file can't be deleted) | taken back | stays pending |
    | it can't work as it is: the target is another file's, the source can't be removed, the file is gone, the records refuse the result | taken back | dropped |
    | the file is gone and only was to be put away (Superseded/, the undo folder) | | goes on |
    | either, and they can't be taken back (a drive away, another file at the old place) | as they are | stays pending |

    A pending step's songs are left alone by everything else (`pending_songs`, `db.journal_step`): no sync, upgrade,
    tidy-up or Undo changes their files or plans on their records. A step whose files are all back doesn't hold the
    scan (`holds_scan`); a half done one does. Nothing is journaled for putting files back: `recover_renames` finishes
    a step from wherever a crash leaves them. `_stopped_step` is the same rule while the program runs.

    Returns the message (a Waits for a step that stays pending) and whether library.db was written."""
    from . import db
    name = _step_name(op)
    end, message = _settle_step(paths, op, roots, name)
    if end == "keep":
        return message, False
    if end == "write":
        entries = db.step_entries(op)
        for key, e in entries.items():
            now = state["tracks"].get(key) or {}
            entries[key] = {**e, **{k: now[k] for k in _DECIDED_SINCE if k in now}}
        try:
            with _records(paths) as conn:
                _finish_step(paths, conn, state, op, entries)
        except OSError as err:  # the waiting version it drops can't be deleted now
            problem = f"could not delete {op.get('parked')} ({err})"
            stuck, blocker = _take_back(paths.root, op["renames"], len(op["renames"]), roots)
            said = _half_way(name, problem, stuck, blocker) if stuck else None
            return Waits(name, Recovered(problem, False, True), holds_scan(op, paths.root, roots), said), False
        except (db.SharedFile, ValueError) as err:  # the records refuse it: the same answer at every start
            stuck, blocker = _take_back(paths.root, op["renames"], len(op["renames"]), roots)
            if stuck:
                said = _half_way(name, str(err).rstrip("."), stuck, blocker)
                return Waits(name, Recovered(str(err), True, True), holds_scan(op, paths.root, roots), said), False
            end, message = "drop", (NOT_FINISHED.format(name=name, problem=str(err).rstrip(".") + BACK), False)
    if end == "drop":
        with _records(paths) as conn:
            db.drop_pending(conn, op["op_id"])
    _remove_returned_copies(paths.root, op)
    return message, True


def _remove_returned_copies(root: Path, op: dict) -> None:
    """The staged copies a crash while a file went back to another drive left behind."""
    for i in (op.get("staged") or {}):
        remove_staged(root / staging_path(op["renames"][int(i)][0]))


def _refresh(paths: Paths, state: dict) -> None:
    """`state`'s contents replaced in place with a fresh snapshot, for a caller that goes on with it after a write
    past the entry view."""
    fresh = load_state(paths)
    state.clear()
    state.update(fresh)


def drive_away(op: dict, root: Path, roots: Collection[Path]) -> Path | None:
    """The first file a pending step names that is on a drive that isn't connected, or None."""
    return next((root / p for p in op_paths(op) if not online(root / p, roots)), None)


def waits_offline(op: dict, root: Path, roots: Collection[Path]) -> bool:
    """A pending step every file of which is on a drive that isn't connected: it waits for that drive, and the scan
    of the other folders goes on meanwhile (none of its files is in them)."""
    names = op_paths(op)
    return bool(names) and not any(online(root / p, roots) for p in names)


def holds_scan(op: dict, root: Path, roots: Collection[Path]) -> bool:
    """Whether the scan waits for a pending step: some of its files are between two places. Not when they are all on
    drives that aren't connected, and not for a run_op step none of whose renames stands (the files are as the records
    say)."""
    if op.get("kind") in (None, "step") and all((root / src).exists() for src, _ in op.get("renames") or []):
        return False
    return not waits_offline(op, root, roots)


def step_key(op: dict) -> str:
    """Names a pending step across its recovery, which changes neither of these (a row of an earlier version has no
    op_id)."""
    return json.dumps([op.get("kind"), op.get("track_id"), op.get("renames")], ensure_ascii=False)


def recover_pending(paths: Paths, state: dict, *, said: dict[str, str] | None = None) -> list[tuple[str, bool]]:
    """Finish or drop steps an earlier run was interrupted in, then close the move batches a crash left open
    (tidy.recover). Returns (message, ok) per step and per batch. A step with a file on a drive that isn't
    connected waits for it. A `trash` step (Move to Trash, issue 51) is decided by the disk, file by file (`trash.recover_trash`):
    a song whose file is gone is forgotten, one whose file is still there is kept; it writes through `state`. A `files` step (move_files), a `step` (run_op) and tidy.recover write library.db past `state`, so after
    either `state`'s contents are replaced in place with a fresh snapshot: the caller goes on saving a current one
    (a `step`'s records are written only when all its renames are there: `_recover_step`'s table). A
    `swap` / `swap_undo` / `convert` / `convert_undo` / `rename` / `rename_undo` step writes past it too (end_op), and `state`
    follows each of its writes. A convert or rename step (or a convert's undo) whose analysis files must come back
    while rekordbox runs waits for it to quit, as a step waits for a drive: the run goes on, the scan is held. Last, an AIFF batch a crash left `running`
    becomes `stopped` and offers Resume (`batches.recover`); the sync's Auto-upgrade batch ends instead, never resumed.
    `said` is filled with what each step was answered, by `step_key`: for a caller that a step still pending stops."""
    messages: list[tuple[str, bool] | Waits] = []
    roots = watched_roots(paths) if state.get("version") == 2 else [paths.root]
    steps = list(state.get("pending", []))  # each appends exactly one message, in this order
    for op in steps:
        if op.get("kind") == "swap":
            from .upgrades import recover_swap  # upgrades builds on this module
            messages.append(recover_swap(paths, state, op))
            continue
        if op.get("kind") == "swap_undo":
            from .upgrades import recover_swap_undo  # upgrades builds on this module
            messages.append(recover_swap_undo(paths, state, op))
            continue
        if op.get("kind") == "convert":
            from .convert import recover_convert  # convert builds on this module
            messages.append(recover_convert(paths, state, op, roots))
            continue
        if op.get("kind") == "convert_undo":
            from .convert import recover_convert_undo  # convert builds on this module
            messages.append(recover_convert_undo(paths, state, op, roots))
            continue
        if op.get("kind") == "rename":
            from .rename import recover_rename  # rename builds on this module
            messages.append(recover_rename(paths, state, op, roots))
            continue
        if op.get("kind") == "rename_undo":
            from .rename import recover_rename_undo  # rename builds on this module
            messages.append(recover_rename_undo(paths, state, op, roots))
            continue
        if op.get("kind") == "trash":
            from .trash import recover_trash  # trash builds on this module
            messages.append(recover_trash(paths, state, op, roots))
            continue
        if op.get("kind") in ("files", "step"):
            message, wrote = (_recover_files(paths, op, roots) if op["kind"] == "files"
                              else _recover_step(paths, state, op, roots))
            messages.append(message)
            if wrote:
                _refresh(paths, state)
            continue
        # a step journaled in the snapshot's pending (state.json's, or library.db's from before issue 25)
        end, message = _settle_step(paths, op, roots, _step_name(op))
        messages.append(message)
        if end == "keep":
            continue
        if end == "write":
            _apply_entries(state, op)
        state["pending"].remove(op)
        save_state(paths, state, rekeyed=[dst for _, dst in op["renames"]])
    if state.get("version") == 2 and paths.db_file.exists():
        from . import db
        with db.connect(paths.db_file) as conn:
            stopped = bool(db.open_batches(conn))
        if stopped:
            from .tidy import recover  # tidy builds on this module
            messages += recover(paths, state)
            _refresh(paths, state)
        from .batches import recover as recover_batches  # batches build on this module
        recover_batches(paths)  # after the steps: an AIFF batch a crash cut off offers Resume
    # W17's form is one for all steps: the scan is held when any step still pending holds it up
    scan_held = any(m.holds for m in messages if isinstance(m, Waits))
    worded = [waiting(m, scan_held) if isinstance(m, Waits) else m for m in messages]
    if said is not None:
        said.update((step_key(op), message) for op, (message, _) in zip(steps, worded))
    return worded


# --- the scan (spec library-and-sources §6) ---

SCANNED = "Checked your Library: {parts}."
SCAN_PARTS = (("moved", "file you moved", "files you moved"), ("new", "new file", "new files"),
              ("back", "missing file back", "missing files back"), ("missing", "file missing", "files missing"),
              ("replaced", "file changed", "files changed"))
MISSING_WAIT = "Missing files wait in To-do."  # added when the scan found a file missing (issue 43)
NOT_JUDGED = ("{path} was changed outside Discjockey, but Discjockey couldn't check its sound ({reason}). It keeps "
              "the quality it had and is tried again when it changes or the app's tools are updated.")


def scan_library(paths: Paths, emit: Emit = no_emit, *,
                 analyze: Callable[[Path], tuple[str, int | None]] | None = None,
                 key_of: Callable[[Path], str] = content_key, recover: bool = True,
                 shown: Collection[str] = ()) -> ScanSummary:
    """Indexes the watched folders (Library/) against library.db and writes what changed (the caller holds the
    lock; the records are opened, and migrated if needed, first): files moved by hand keep their song, new files
    are indexed, a file that isn't found waits as missing with everything its song has (it links back when a file
    with its content key shows up in any watched folder; issue 43), and a song's file whose audio was replaced outside
    Discjockey is judged again the way a bought file is (`analyze`, quality.inspect) and counts as the user's own
    file from now on. The new audio is judged before anything is written and recorded together with its quality;
    a file the check fails on keeps its row as it was and is judged again only when its bytes or the tools change
    (db.failure_stamp), not at every scan. Superseded/, Upgrades
    ready/ and .discjockey/ are never looked at. Nothing is scanned while a step is pending (its files are between
    two places; the next scan after it is finished sees them), unless every file of the step is on a drive that
    isn't connected (waits_offline: the scan can't see any of them); a step that holds the scan up because one of
    its files is on a drive that isn't connected says so in W17's words (DRIVE_WAITS), unless one of `shown` (the
    messages the caller has just emitted from recover_pending) said it already: only words already shown are left out. One message, only when something
    changed (copies count as new files; `gone` index rows of nobody's file are counted, not worded). `recover` as open_records: a dry run passes False, and a state.json with
    steps pending is then neither moved into library.db nor scanned."""
    from . import db, scanner
    from .quality import is_lossless_codec, tools_stamp, verdict
    if analyze is None:
        from .quality import inspect as analyze
    if not open_records(paths, emit, recover=recover):
        return ScanSummary()
    try:
        with db.connect(paths.db_file) as conn:
            folders = {f.id: f for f in db.watched_folders(conn)}
            roots = [paths.root, *(f.path for f in folders.values() if f.kind != "library")]  # as watched_roots
            blocking = [op for op in db.pending_ops(conn) if holds_scan(op, paths.root, roots)]
            if blocking:
                away = next((p for op in blocking if (p := drive_away(op, paths.root, roots)) is not None), None)
                if away is not None and not any(SCAN_HELD_WORDS in m for m in shown):  # W17, as recover_pending says it
                    emit(Message("warning", DRIVE_WAITS.format(path=short_path(away))))
                return ScanSummary()
            known = db.known_files(conn)

            def snapshot_path(folder: int, rel: str) -> str:
                return db.snapshot_path(folders[folder].kind, folders[folder].path.as_posix(), rel)

            result = scanner.scan(list(folders.values()), known,
                                  exclude=[paths.superseded, paths.upgrades_ready, paths.data],
                                  snapshot_path=snapshot_path, key_of=key_of)
            linked = {f.id for f in known if f.linked}
            judged, failed, stamps = {}, set(), {}
            failures = db.judge_failures(conn)
            tools = tools_stamp() if any(file_id in linked for file_id, _ in result.replaced) else ""
            for file_id, seen in result.replaced:
                if file_id not in linked:
                    continue  # nobody's file: nothing to judge it for
                path = snapshot_path(seen.folder, seen.rel)
                stamp = db.failure_stamp(seen.content_key, tools)
                if failures.get(file_id) == stamp:  # failed for these very bytes with these tools: not tried again
                    failed.add(file_id)
                    continue
                try:
                    codec, cutoff = analyze(paths.root / path)
                except Exception as e:  # noqa: BLE001 - a file the tools can't read keeps its old quality
                    emit(Message("warning", NOT_JUDGED.format(path=path, reason=str(e)[:200] or type(e).__name__)))
                    failed.add(file_id)
                    stamps[file_id] = stamp
                    continue
                judged[file_id] = (verdict(is_lossless_codec(codec), cutoff), cutoff, codec)
            if failed:  # their rows stay as they are (held), old key included
                result.replaced = [r for r in result.replaced if r[0] not in failed]
                result.unjudged = [*result.unjudged, *failed]
            was_missing = {f.id for f in known if f.missing}
            db.apply_scan(conn, result, datetime.now(), judged, stamps)
    except sqlite3.Error as e:
        raise db.unreadable(e) from None
    back = set(result.back)
    summary = ScanSummary(moved=len([i for i, _ in result.moved if i not in back]), new=len(result.new),
                          gone=len(result.gone), replaced=len(result.replaced), copies=len(result.copies),
                          offline=len(result.offline), back=len(back),
                          missing=len([i for i in result.missing if i not in was_missing]))
    counts = {"moved": summary.moved, "new": summary.new + summary.copies, "back": summary.back,
              "missing": summary.missing, "replaced": summary.replaced}
    parts = [f"{counts[k]} {one if counts[k] == 1 else many}" for k, one, many in SCAN_PARTS if counts[k]]
    if parts:
        message = SCANNED.format(parts=", ".join(parts))
        emit(Message("info", f"{message} {MISSING_WAIT}" if summary.missing else message))
    return summary


# --- choosing the music folder (Setup, Settings, `setup music`) ---

FOLDER_PROBLEMS = {
    "not_absolute": "Choose the folder with Choose…, or type its full path (starting with / or ~).",
    "not_a_folder": "That is a file, not a folder.",
    "system_folder": ("That folder belongs to macOS or holds your whole home folder. Choose a folder just for your "
                      "music, such as Music/Discjockey."),
    "inside_app": ("That folder is inside Discjockey itself, which is replaced on every update. Choose a folder "
                   "outside it."),
    "is_support_dir": "Discjockey keeps its own settings in that folder. Choose another one for your music.",
    "not_writable": "Discjockey can't write in that folder. Choose one of your own folders.",
}
SYSTEM_FOLDERS = (Path("/System"), Path("/Library"), Path("/Applications"), Path("/usr"), Path("/bin"), Path("/sbin"))
LIBRARY_MARKS = (DATA_DIR, "Library")  # folders that make a folder a Discjockey library (with playlists.txt)


@dataclass(frozen=True)
class FolderCheck:
    """What a folder would be as the music folder, or as a watched folder (folders.check_import_folder). `kind`
    (only when usable): new (Discjockey makes it) · empty · discjockey_library (has .discjockey/, Library/ or
    playlists.txt: used as it is) · other_files (the page asks first: Discjockey adds its folders next to what's
    there) · import (a watched folder). A watched folder's `other`: the watched folder a refused one is inside;
    `merges`: the watched folders a usable one holds and takes over (D11)."""
    path: Path
    exists: bool
    usable: bool
    problem: str | None
    kind: str | None
    other: str | None = None
    merges: tuple[str, ...] = ()


def _system_folder(folder: Path, home: Path) -> bool:
    if folder in (Path("/"), Path("/Users"), Path("/Volumes")) or home.is_relative_to(folder):
        return True  # the disk, every user's folders, the drives' list, the home folder or above it
    return folder.is_relative_to(home / "Library") or any(folder.is_relative_to(p) for p in SYSTEM_FOLDERS)


def place_problem(path: Path, *, support: Path, program: Path, home: Path) -> str | None:
    """Why the resolved folder `path` can hold no music Discjockey keeps or watches (a system folder, inside the
    app, the support folder), or None."""
    if _system_folder(path, home.resolve()):
        return "system_folder"
    if path.is_relative_to(program.resolve()):
        return "inside_app"
    if path.is_relative_to(support.resolve()):
        return "is_support_dir"
    return None


def check_music_folder(folder: Path | str, *, support: Path, program: Path, home: Path) -> FolderCheck:
    """Never changes anything. `program`: Discjockey's own folder (tools.program_dir(): the app bundle, or the
    source checkout); `home`: the user's home folder."""
    path = Path(folder).expanduser()
    if not path.is_absolute():
        return FolderCheck(path, False, False, "not_absolute", None)
    path = path.resolve()  # a folder still to be made resolves as far as it exists
    exists = path.exists()

    def refuse(problem: str) -> FolderCheck:
        return FolderCheck(path, exists, False, problem, None)

    if exists and not path.is_dir():
        return refuse("not_a_folder")
    if problem := place_problem(path, support=support, program=program, home=home):
        return refuse(problem)
    probe = path if exists else next(p for p in path.parents if p.exists())
    if not os.access(probe, os.W_OK | os.X_OK) or (exists and not os.access(path, os.R_OK)):
        return refuse("not_writable")
    if not exists:
        return FolderCheck(path, False, True, None, "new")
    try:
        names = [n for n in os.listdir(path) if not n.startswith(".")]
    except OSError:
        return refuse("not_writable")
    if any((path / m).is_dir() for m in LIBRARY_MARKS) or (path / "playlists.txt").is_file():
        kind = "discjockey_library"
    else:
        kind = "other_files" if names else "empty"
    return FolderCheck(path, True, True, None, kind)

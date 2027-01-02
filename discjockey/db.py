"""Owns library.db: the schema, the migration from state.json, every query. Nothing else writes SQL (spec
library-and-sources §5.5).

One connection per call: `with connect(path) as conn:` opens it with the binding settings and closes it at the end
of the block (plan library stage 1, "Global constraints"). Transactions are explicit (`BEGIN IMMEDIATE`); outside
one, every statement commits by itself."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, fields
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
from typing import NamedTuple, TypeVar

from . import library as disk  # "library" is the Library/ path argument everywhere here
from .events import Emit, Message
from .identify import compare
from .models import (FILE_AUDIO_KEYS, OWN_PREFIX, AddedFolder, AiffBatchRow, AiffItemRow, BatchRow, DupFile,
                     DuplicateGroup, FetchedPlaylist, FileAudio, ImportCounts, ImportRow, KnownFile, MoveRow,
                     NOT_OPENABLE, LoadedRead, OwnFacts, PlannedMove, PlaylistInfo, PlaylistLine, PlaylistRecord,
                     ReadHead, RecordedTrack, RemovalCounts, ScanResult, SourceTrack, StoredRead, WatchedFolder,
                     group_id, is_own, song_name, sound_judged, split_token, token)
from .names import expected_stem, fold
from .planner import ENTRY_KEYS

SCHEMA_VERSION = 13

NEWER = ("This music folder was last used by a newer Discjockey. Update Discjockey, then try again. "
         "Nothing was changed.")
OLDER = ("Discjockey's records of this music folder are from an older version. Run a sync once to update them. "
         "Nothing was changed.")
UNREADABLE = "Discjockey can't read its records of this music folder (.discjockey/library.db): {reason}. Nothing was changed."
DAMAGED = "the file is damaged or isn't one of Discjockey's"
STALE = ("Discjockey's records changed while this step was being prepared, so nothing was saved. Try again.")

# schema version 1 (plan library stage 1, I1), one statement per item: executescript would commit mid-transaction
SCHEMA_V1 = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE songs (
      id INTEGER PRIMARY KEY,
      key TEXT NOT NULL UNIQUE,
      artist TEXT NOT NULL, title TEXT NOT NULL,
      artists TEXT, album TEXT, image_url TEXT,
      duration_ms INTEGER, isrc TEXT,
      folder TEXT,
      in_playlists INTEGER NOT NULL DEFAULT 1, added TEXT,
      last_attempt TEXT, last_upgrade_check TEXT, upgrade TEXT, rejected_sources TEXT, declined_streams TEXT,
      free_downloads TEXT, originals_searched TEXT, qobuz_searched TEXT,
      -- the day the user asked for this song to be downloaded again (Download again, folder remove); the scanner
      -- never sets it (schema 11, issue 43)
      file_gone TEXT,
      extra TEXT)""",
    "CREATE INDEX songs_isrc ON songs (isrc)",
    """CREATE TABLE song_ids (service TEXT NOT NULL, id TEXT NOT NULL,
      song INTEGER NOT NULL REFERENCES songs (id) ON DELETE CASCADE, PRIMARY KEY (service, id))""",
    # a song's ids by song: rewriting its aliases and the cascade of deleting it would otherwise scan the table
    "CREATE INDEX song_ids_song ON song_ids (song)",
    """CREATE TABLE watched_folders (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE,
      kind TEXT NOT NULL CHECK (kind IN ('library', 'import')), added TEXT NOT NULL, last_scan TEXT)""",
    """CREATE TABLE files (
      id INTEGER PRIMARY KEY,
      song INTEGER REFERENCES songs (id) ON DELETE SET NULL,
      folder INTEGER NOT NULL REFERENCES watched_folders (id),
      path TEXT NOT NULL,
      size INTEGER, mtime_ns INTEGER, content_key TEXT,
      placed_by TEXT NOT NULL CHECK (placed_by IN ('app', 'user', 'import')),
      online INTEGER NOT NULL DEFAULT 1,
      -- 1: the file is at its path, its audio changed outside Discjockey and the sound check failed (ScanResult.
      -- unjudged); its song is left alone until it can be judged (schema 11, issue 43: a missing file is
      -- missing_since, not held)
      held INTEGER NOT NULL DEFAULT 0,
      -- last_seen: when a scan or a save last recorded the file's facts (an unchanged file's row is never
      -- rewritten); when its folder was last looked at is watched_folders.last_scan
      first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
      status TEXT, source TEXT, source_id TEXT, source_format TEXT, cutoff_hz INTEGER, source_kbps INTEGER,
      ambiguous TEXT,
      UNIQUE (folder, path))""",
    "CREATE INDEX files_key ON files (content_key)",
    "CREATE INDEX files_song ON files (song)",
    "CREATE TABLE never (song_key TEXT PRIMARY KEY, data TEXT NOT NULL)",
    # one row per service ("qobuz", "youtube", "soundcloud"): pacing.usage keeps a `<service>_usage` per service
    "CREATE TABLE usage (service TEXT PRIMARY KEY, data TEXT NOT NULL)",
    "CREATE TABLE pending (id INTEGER PRIMARY KEY, op TEXT NOT NULL)",
)

# step 1 -> 2 (plan library stage 2, I1): the move log of the tidy-up. Batches are never deleted (spec §8.4), except one in which
# nothing moved (drop_empty_batch); a files row may go, and its moves keep their label
SCHEMA_V2_STEP = (
    """CREATE TABLE move_batches (
      id INTEGER PRIMARY KEY,
      started TEXT NOT NULL, finished TEXT,       -- ISO seconds; finished NULL = still running or stopped by a crash
      started_by TEXT NOT NULL CHECK (started_by IN ('tidy', 'save', 'rename', 'undo')),
      about TEXT,                                 -- JSON {"from": old, "to": new} for 'rename', else NULL
      undoes INTEGER REFERENCES move_batches (id))""",
    """CREATE TABLE moves (
      id INTEGER PRIMARY KEY,
      batch INTEGER NOT NULL REFERENCES move_batches (id),
      seq INTEGER NOT NULL,                       -- order in the batch; an undo goes in reverse
      kind TEXT NOT NULL CHECK (kind IN ('file', 'folder')),
      file INTEGER REFERENCES files (id) ON DELETE SET NULL,   -- NULL for a folder move or a file row since gone
      label TEXT NOT NULL,                        -- a file's name (models.song_name), a folder move's folder
      src TEXT NOT NULL, dst TEXT NOT NULL,       -- snapshot paths: Library/<...>
      content_key TEXT,                           -- the file's key when planned; undo needs it unchanged
      placed_before TEXT, placed_after TEXT,      -- placed_by before / after this move (folder moves: NULL)
      state TEXT NOT NULL CHECK (state IN ('planned', 'done', 'skipped')),
      reason TEXT, detail TEXT,                   -- skip reason code and its detail (the failure's words)
      files INTEGER,                              -- a folder move: how many files it carried (set when it is done)
      UNIQUE (batch, seq))""",
    "CREATE INDEX moves_file ON moves (file)",
    "CREATE INDEX moves_batch ON moves (batch)",
)


# step 2 -> 3 (plan library stage 4, I1): the import's progress per file, the answers to To-do's questions, and
# the generation every write bumps (a stale snapshot is never saved)
SCHEMA_V3_STEP = (
    # NULL: a file the import has nothing to do with (a song's own download); new -> identified (tags read, own song) -> done (sound judged)
    """ALTER TABLE files ADD COLUMN import_state TEXT
      CHECK (import_state IN ('new', 'identified', 'done', 'unreadable'))""",
    "ALTER TABLE files ADD COLUMN import_error TEXT",  # the reason words of an unreadable file
    "CREATE INDEX files_import ON files (folder, import_state)",
    # same_song: a = the playlist song's key (its track token while it has none), b = the own song's key, answer
    # same | not_same; keep_both: a = the duplicate group id, b = '', answer keep
    """CREATE TABLE decisions (kind TEXT NOT NULL CHECK (kind IN ('same_song', 'keep_both')),
      a TEXT NOT NULL, b TEXT NOT NULL, answer TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (kind, a, b))""",
    "INSERT INTO meta (key, value) VALUES ('generation', '0')",
    # an import folder a stage 2/3 scan already filled: its unlinked rows wait for the import like new ones
    """UPDATE files SET import_state = 'new'
      WHERE song IS NULL AND folder IN (SELECT id FROM watched_folders WHERE kind = 'import')""",
)
# Stage 5 (plan library stage 5, I1, D1, D15): what the hub shows beside the library, never in the snapshot and
# never a generation bump. A playlist's last read (keyed by its playlists.txt line's ref) with its tracks as read;
# the user's Favourites in their order; the user's crate visibility overrides (no row: the default)
SCHEMA_V4_STEP = (
    "CREATE TABLE playlist_reads (playlist TEXT PRIMARY KEY, service TEXT NOT NULL, read_at TEXT NOT NULL)",
    """CREATE TABLE playlist_tracks (playlist TEXT NOT NULL REFERENCES playlist_reads (playlist) ON DELETE CASCADE,
      position INTEGER NOT NULL, token TEXT NOT NULL, artist TEXT NOT NULL, title TEXT NOT NULL, duration_ms INTEGER,
      PRIMARY KEY (playlist, position))""",
    "CREATE TABLE favourites (position INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE)",
    "CREATE TABLE crate_shown (path TEXT PRIMARY KEY, shown INTEGER NOT NULL)",
)


# Sources round (plan sources-round, D3, I1): how the file's source was found (acquire's `SourceChosen.query_kind`:
# exact | isrc | name | fallback | chosen | upload). NULL for every file from before, and for own and bought files
SCHEMA_V5_STEP = (
    "ALTER TABLE files ADD COLUMN source_how TEXT",
)


# Leftovers round C3 (issue 25): the key + tools of a judgment that failed (`judge_failed`, see
# `record_judge_failure`), so a file the check can never read is not judged again at every scan
SCHEMA_V6_STEP = (
    "ALTER TABLE files ADD COLUMN judge_failed TEXT",
)


# Issue 33 stage B (plan rekordbox stage B §1.7): the AIFF batches (Same track for any format, Upgrade all) and
# their items, kept beside the move log and outside library state (no generation bump, not in the snapshot)
SCHEMA_V7_STEP = (
    """CREATE TABLE aiff_batches (
      id INTEGER PRIMARY KEY,
      kind TEXT NOT NULL CHECK (kind IN ('upgrade', 'convert', 'mixed')),
      started_by TEXT NOT NULL CHECK (started_by IN ('user', 'upgrade_all', 'make_aiff', 'cdj_all', 'auto_upgrade')),
      scope TEXT,                                 -- what the user picked (a folder, a selection), for the words
      started TEXT NOT NULL, ended TEXT,          -- ISO seconds
      state TEXT NOT NULL CHECK (state IN ('running', 'stopped', 'done')),
      stop_reason TEXT CHECK (stop_reason IN ('stop', 'rekordbox_open', 'busy', 'crash')),
      backup TEXT)                                -- the rekordbox backup the batch's writes share""",
    """CREATE TABLE aiff_items (
      batch INTEGER NOT NULL REFERENCES aiff_batches (id) ON DELETE CASCADE,
      seq INTEGER NOT NULL,                       -- order in the batch
      track TEXT NOT NULL,                        -- the song's key
      action TEXT NOT NULL CHECK (action IN ('same_track', 'convert', 'rename')),
      state TEXT NOT NULL CHECK (state IN ('planned', 'done', 'skipped', 'failed', 'undone')),
      reason TEXT, result TEXT,                   -- a skip reason (eligible.REASONS) or the failure's words; JSON
      PRIMARY KEY (batch, seq))""",
    "CREATE INDEX aiff_items_track ON aiff_items (track)",
)


# Issue 33 stage D (plan rekordbox stage D §0.3): what the file at `path` is (`models.FileAudio`), for the CDJ rule and
# the Make-AIFF plan. NULL until known: an own file's row gets them at the import's first pass, from a bought file's
# add, from a convert/rename step, or from the facts fill (`files_without_facts`); a download's row never needs them
SCHEMA_V8_STEP = (
    "ALTER TABLE files ADD COLUMN file_codec TEXT",
    "ALTER TABLE files ADD COLUMN file_rate INTEGER",
    "ALTER TABLE files ADD COLUMN file_bits INTEGER",
    "ALTER TABLE files ADD COLUMN file_kbps INTEGER",
)
FILE_AUDIO_COLUMNS = FILE_AUDIO_KEYS  # the four columns carry the entry keys' names

# Issue 33 stage D (D5b): a file ffprobe answered for but found no audio facts in (`set_facts_failed`). The mark is the
# size and mtime the row had then ("<size>:<mtime_ns>"); `files_without_facts` skips the row while the row's size and
# mtime still say that, so the file is retried once it changes (and the scan's content-key change clears the mark)
SCHEMA_V9_STEP = (
    "ALTER TABLE files ADD COLUMN facts_failed TEXT",
)
# Issue 39 (command line, group 1.12): where a batch started, on both batch tables (`window` | `terminal`). A batch the old
# console started (scope `console`, the scope that goes with this step) was the terminal's, and its scope is cleared (a
# real scope is never recorded for it); every other old batch was the window's
SCHEMA_V10_STEP = (
    "ALTER TABLE aiff_batches ADD COLUMN via TEXT NOT NULL DEFAULT 'window' CHECK (via IN ('window', 'terminal'))",
    "ALTER TABLE move_batches ADD COLUMN via TEXT NOT NULL DEFAULT 'window' CHECK (via IN ('window', 'terminal'))",
    "UPDATE aiff_batches SET via = 'terminal', scope = NULL WHERE scope = 'console'",
)
# Issue 43 (missing files wait): `files.missing_since` is the ISO second of the first scan that read the file's folder
# and didn't find the file (NULL: found at the last scan that read its folder). A linked row never goes because one scan
# didn't see its file: it waits, with everything its song has, until its content key shows up in a watched folder or the
# user says what to do with the song. `held` keeps only "its audio changed and couldn't be judged" (schema 11).
# The same step lets the AIFF batch tables name the placement for a missing file (D9, `convert.place_parked`): the action
# `place` and the batch starter `download_again` (the sync's last phase with Auto-upgrade off). A CHECK can't be edited,
# so both tables are rebuilt with their rows (items first, so the cascade never meets a row).
SCHEMA_V11_STEP = (
    "ALTER TABLE files ADD COLUMN missing_since TEXT",
    """CREATE TABLE aiff_batches_new (
      id INTEGER PRIMARY KEY,
      kind TEXT NOT NULL CHECK (kind IN ('upgrade', 'convert', 'mixed')),
      started_by TEXT NOT NULL CHECK (started_by IN ('user', 'upgrade_all', 'make_aiff', 'cdj_all', 'auto_upgrade',
                                                      'download_again')),
      scope TEXT,
      started TEXT NOT NULL, ended TEXT,
      state TEXT NOT NULL CHECK (state IN ('running', 'stopped', 'done')),
      stop_reason TEXT CHECK (stop_reason IN ('stop', 'rekordbox_open', 'busy', 'crash')),
      backup TEXT,
      via TEXT NOT NULL DEFAULT 'window' CHECK (via IN ('window', 'terminal')))""",
    """CREATE TABLE aiff_items_new (
      batch INTEGER NOT NULL REFERENCES aiff_batches_new (id) ON DELETE CASCADE,
      seq INTEGER NOT NULL,
      track TEXT NOT NULL,
      action TEXT NOT NULL CHECK (action IN ('same_track', 'convert', 'rename', 'place')),
      state TEXT NOT NULL CHECK (state IN ('planned', 'done', 'skipped', 'failed', 'undone')),
      reason TEXT, result TEXT,
      PRIMARY KEY (batch, seq))""",
    "INSERT INTO aiff_batches_new (id, kind, started_by, scope, started, ended, state, stop_reason, backup, via) "
    "SELECT id, kind, started_by, scope, started, ended, state, stop_reason, backup, via FROM aiff_batches",
    "INSERT INTO aiff_items_new (batch, seq, track, action, state, reason, result) "
    "SELECT batch, seq, track, action, state, reason, result FROM aiff_items",
    "DROP INDEX aiff_items_track",
    "DROP TABLE aiff_items",
    "DROP TABLE aiff_batches",
    "ALTER TABLE aiff_batches_new RENAME TO aiff_batches",
    "ALTER TABLE aiff_items_new RENAME TO aiff_items",
    "CREATE INDEX aiff_items_track ON aiff_items (track)",
)
# Issue 39 phase 2 (plan v2 V2.2a, D21, D22): every playlists read stores itself, whole enough that the Sync plan can
# be worked out again from it. `reads`: one row per read (`kind` sync | check), `lines` / `unread` / `read_refs` as
# JSON (`read_refs`: the refs the read fetched, in fetch order: a line the read left out is neither fetched nor
# unread, and its old record stays). AUTOINCREMENT: a pruned id never comes back, `read:<n>` names one read for
# ever. `playlist_reads` says which read stored a record last; `playlist_tracks` gains the planner's SourceTrack facts
# (NULL on rows from schema 11: such a playlist cannot be rebuilt until it is read again); `playlist_infos` holds a
# playlist's name, owner and cover, apart from the reads because an info exists without tracks (an unreadable link).
# Never stored: a track's own link with its secret token (`_stored_link`), its `secret_token`, nor its record label. A
# private SET's token is part of its playlists.txt ref (`user/sets/name/s-<token>`), the identity of the record (it is
# in playlists.txt in the same folder), so the ref is stored in every column that names a record (`reads.lines`,
# `reads.read_refs`, `playlist_reads.playlist`, `playlist_tracks.playlist`, `playlist_infos.playlist` / `.info`) and in
# no track fact.
SCHEMA_V12_STEP = (
    """CREATE TABLE reads (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      kind TEXT NOT NULL CHECK (kind IN ('sync', 'check')),
      started TEXT NOT NULL, stored TEXT NOT NULL,
      problem TEXT, problem_service TEXT, message TEXT NOT NULL DEFAULT '',
      lines TEXT, unread TEXT, read_refs TEXT)""",
    "ALTER TABLE playlist_reads ADD COLUMN read_id INTEGER",
    "ALTER TABLE playlist_reads ADD COLUMN started TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN id TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN artists TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN album TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN image_url TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN isrc TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN link TEXT",
    "ALTER TABLE playlist_tracks ADD COLUMN streamable INTEGER",
    "ALTER TABLE playlist_tracks ADD COLUMN account_only INTEGER",
    "ALTER TABLE playlist_tracks ADD COLUMN service TEXT",
    "CREATE TABLE playlist_infos (playlist TEXT PRIMARY KEY, info TEXT NOT NULL, at TEXT NOT NULL)",
)
# Import state (issue 39 V2.5b): the one row (`id = 1`) that remembers "Import stopped". `stopped_at` is the UTC time
# the user stopped an import (`_stamp`), NULL (or no row) while none is stopped; it outlives the window, so every
# process reads it. How many files are left is counted live (`import_left`), never stored. Not library state, like the
# stored read: no generation bump, not in the snapshot.
SCHEMA_V13_STEP = (
    "CREATE TABLE import_state (id INTEGER PRIMARY KEY CHECK (id = 1), stopped_at TEXT)",
)
_FACT_COLUMNS = (*FILE_AUDIO_COLUMNS, "facts_failed")  # what a row's old facts say nothing about once the audio changes


def _statements(statements: tuple[str, ...]) -> Callable[[sqlite3.Connection], None]:
    def step(conn: sqlite3.Connection) -> None:
        for statement in statements:  # one execute each: executescript would commit mid-transaction
            conn.execute(statement)
    return step


# version n -> the step that turns a version-n database into version n+1, run inside the open transaction. `create`
# builds SCHEMA_V1 and then runs every step, so a fresh database and an upgraded one are the same
UPGRADES: dict[int, Callable[[sqlite3.Connection], None]] = {1: _statements(SCHEMA_V2_STEP),
                                                           2: _statements(SCHEMA_V3_STEP),
                                                           3: _statements(SCHEMA_V4_STEP),
                                                           4: _statements(SCHEMA_V5_STEP),
                                                           5: _statements(SCHEMA_V6_STEP),
                                                           6: _statements(SCHEMA_V7_STEP),
                                                           7: _statements(SCHEMA_V8_STEP),
                                                           8: _statements(SCHEMA_V9_STEP),
                                                           9: _statements(SCHEMA_V10_STEP),
                                                           10: _statements(SCHEMA_V11_STEP),
                                                           11: _statements(SCHEMA_V12_STEP),
                                                           12: _statements(SCHEMA_V13_STEP)}


class _Connection(sqlite3.Connection):
    """A connection whose `with` block also closes it (sqlite3's own only commits)."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


class _ReadConnection(_Connection):
    """A read-only connection. `made` are the `-wal` and `-shm` files this open created (a WAL database opened
    `mode=ro` creates them and, being read-only, cannot remove them): closing tidies them away again."""

    path: Path
    made: tuple[Path, ...] = ()

    def close(self) -> None:
        super().close()
        made, self.made = self.made, ()
        if made:
            _tidy_sidecars(self.path, made)


def _sidecars(path: Path) -> tuple[Path, Path]:
    return Path(f"{path}-wal"), Path(f"{path}-shm")


def _tidy_sidecars(path: Path, made: tuple[Path, ...]) -> None:
    """Takes away the `-wal` and `-shm` a read-only open made. Never by deleting them: another process may have
    started using them since, so a plain read-write open and close does it, and SQLite itself removes them only when
    that close is the last one on the database. A writer that committed while the read was open and closed before it
    leaves its pages in the log: this close is then the last one and checkpoints them, so it runs with the binding's
    fullfsync settings. Best effort: a folder that cannot be written leaves them as they are."""
    if not any(f.exists() for f in made):
        return
    try:
        conn = sqlite3.connect(str(path), timeout=0)
        try:
            conn.execute("PRAGMA fullfsync = ON")  # what `connect` sets: a checkpoint here must reach the drive
            conn.execute("PRAGMA checkpoint_fullfsync = ON")
            conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        pass


def _read_only_uri(path: Path) -> tuple[str, tuple[Path, ...]]:
    """`file:<path>?mode=ro` and the sidecars that open will create. SQLite's rules for `mode=ro` on a WAL database:
    it needs the `-shm` (and `-wal`); where they are absent it creates them (a writable folder) or fails with
    "attempt to write a readonly database" (a folder that is not writable). A folder nobody can write is also one no
    writer is working in, so there the database is opened `immutable=1` (no files, no locks); anywhere else with
    the sidecars absent the open is plain `mode=ro` and the files it makes are tidied on close."""
    from urllib.parse import quote
    uri = f"file:{quote(str(path))}?mode=ro"
    absent = tuple(f for f in _sidecars(path) if not f.exists())
    if absent and not os.access(path.parent, os.W_OK):
        return f"{uri}&immutable=1", ()
    return uri, absent


def connect(path: Path, *, wait_ms: int = 5000, read_only: bool = False) -> sqlite3.Connection:
    """Opens library.db with the binding settings: WAL (if the volume can't do WAL, the default journal: correctness
    doesn't depend on it), synchronous=FULL, foreign keys, F_FULLFSYNC for commits and checkpoints (the SQLite form
    of library.full_fsync), a 5 s wait for another writer (`wait_ms`: shorter for a best-effort write that must not
    hold its caller up). A file that isn't a database is StateError.
    `read_only` (every read of the records and every dry run: issue 39 design §7.1) opens `file:<path>?mode=ro`: no
    journal mode is set, nothing is created beside library.db, nothing is written to it. A file that is not there
    is an error, not a new database."""
    conn = None
    try:
        if read_only:
            uri, made = _read_only_uri(path)
            conn = sqlite3.connect(uri, uri=True, isolation_level=None, factory=_ReadConnection)
            conn.path, conn.made = path, made
            conn.execute(f"PRAGMA busy_timeout = {int(wait_ms)}")
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        conn = sqlite3.connect(str(path), isolation_level=None, factory=_Connection)
        conn.execute(f"PRAGMA busy_timeout = {int(wait_ms)}")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute("PRAGMA fullfsync = ON")
        conn.execute("PRAGMA checkpoint_fullfsync = ON")
        conn.execute("PRAGMA journal_mode = WAL").fetchone()
    except sqlite3.Error as e:
        if conn is not None:
            conn.close()
        raise unreadable(e) from None
    return conn


def unreadable(e: sqlite3.Error) -> disk.StateError:
    """The StateError for a database SQLite refused, in words for what went wrong."""
    text = str(e).lower()
    if "locked" in text or "busy" in text:
        reason = "another program is using it right now; try again in a moment"
    elif "readonly" in text or "read-only" in text or "unable to open" in text:
        reason = "it can't be opened for writing (the drive may be read-only or disconnected)"
    else:
        reason = DAMAGED
    return disk.StateError(UNREADABLE.format(reason=reason))


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One write transaction: all of it or nothing (also when COMMIT itself fails). IMMEDIATE takes the write lock
    at the start, so a second writer waits (busy_timeout) instead of failing halfway."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _stored_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.Error as e:
        raise unreadable(e) from None
    if row is None or not str(row[0]).isdigit():
        raise disk.StateError(UNREADABLE.format(reason="it has no version number"))
    return int(row[0])


def _upgrade(conn: sqlite3.Connection, version: int) -> None:
    """Runs the steps from `version` up to SCHEMA_VERSION inside the caller's transaction."""
    while version < SCHEMA_VERSION:
        step = UPGRADES.get(version)
        if step is None:
            raise disk.StateError(UNREADABLE.format(
                reason=f"it has version {version}, which this Discjockey can't update"))
        step(conn)
        version += 1
    conn.execute("UPDATE meta SET value = ? WHERE key = 'schema_version'", (str(version),))


def check(conn: sqlite3.Connection, *, upgrade: bool = False) -> None:
    """The version check every open does: a database from a newer Discjockey, or a file that isn't one, is
    StateError (nothing changed). An older one is brought up to SCHEMA_VERSION in one transaction (a failing step
    leaves it at its old version) only with `upgrade`, which only a writer holding the library lock passes
    (migrate); a reader refuses it (OLDER), as it takes no lock."""
    version = _stored_version(conn)
    if version > SCHEMA_VERSION:
        raise disk.StateError(NEWER)
    if version < SCHEMA_VERSION and not upgrade:
        raise disk.StateError(OLDER)
    if version < SCHEMA_VERSION:
        with transaction(conn):
            version = _stored_version(conn)  # another process may have upgraded it meanwhile
            if version < SCHEMA_VERSION:
                _upgrade(conn, version)


# --- the entry <-> rows mapping (plan library stage 1, I2) ---

class FileFacts(NamedTuple):
    """What `facts(snapshot path)` reports about a file on disk; `facts` returns None when no file is there."""
    size: int
    mtime_ns: int
    content_key: str


Facts = Callable[[str], "FileFacts | None"]

# songs columns, in table order; JSON columns hold a list/dict, in_playlists a bool
SONG_COLUMNS = ("artist", "title", "artists", "album", "image_url", "duration_ms", "isrc", "folder", "in_playlists",
                "added", "last_attempt", "last_upgrade_check", "upgrade", "rejected_sources", "declined_streams",
                "free_downloads", "originals_searched", "qobuz_searched", "file_gone")
JSON_COLUMNS = frozenset({"artists", "upgrade", "rejected_sources", "declined_streams", "free_downloads"})
# not in planner.ENTRY_KEYS: only in an entry while set (None and absent read the same with .get)
OPTIONAL_COLUMNS = frozenset({"artists", "album", "image_url", "declined_streams"})
# the linked file's fields; QUALITY are the ones copied onto the files row
FILE_FIELDS = ("path", "status", "source", "source_id", "source_format", "cutoff_hz", "source_kbps", "source_how")
QUALITY = FILE_FIELDS[1:]
# entry keys the snapshot adds and save ignores; file_id only on an entry with a linked file (plan library
# stage 2, I2)
# stage 4, I2: import_state and first_seen are the linked file's (None without one)
READ_ONLY = frozenset({"online", "placed_by", "held", "missing_since", "file_id", "import_state", "first_seen", *FILE_AUDIO_KEYS})
# top-level keys the snapshot adds and save ignores; `generation` save checks (I2), `decisions` has its own writer
SNAPSHOT_ONLY = frozenset({"version", "ambiguous", "files", "generation", "decisions"})
NOT_EXTRA = frozenset(SONG_COLUMNS) | frozenset(FILE_FIELDS) | READ_ONLY | {"aliases"}
# the keys every snapshot entry has unless the stored entry lacked them; `extra[ABSENT]` lists the ones it lacked
# (an entry written before free_downloads existed is a different case for rule 5 than free_downloads: None)
TRACKED = tuple(dict.fromkeys((*ENTRY_KEYS, *FILE_FIELDS)))
ABSENT = "_absent"
USAGE_SUFFIX = "_usage"  # `<service>_usage` -> the usage table
STATE_EXTRA = "state."  # meta key prefix for any other top-level key, so none is lost


def _dumps(value) -> str:
    return _ENCODER.encode(value)


# one encoder for every value: json.dumps with arguments builds a new one per call, which a save does per entry
_ENCODER = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _song_values(entry: dict) -> tuple:
    """The songs columns (SONG_COLUMNS order) and `extra` for an entry, encoded as stored, so equal entries give
    equal tuples."""
    out = []
    for col in SONG_COLUMNS:  # a save compares every entry: the common values skip json.dumps
        v = entry.get(col)
        if col in JSON_COLUMNS:
            v = None if v is None else "[]" if v == [] else _dumps(v)
        elif col == "in_playlists":
            v = 1 if entry.get(col, True) else 0  # rule 1 reads an absent in_playlists as True
        elif v is None and (col == "artist" or col == "title"):
            v = ""
        out.append(v)
    extra = {k: v for k, v in entry.items() if k not in NOT_EXTRA}
    absent = [k for k in TRACKED if k not in entry]
    if absent:
        extra[ABSENT] = absent
    out.append(_dumps(extra) if extra else None)
    return tuple(out)


def _entry(values: tuple, aliases: list[str], file: dict | None, path: str | None) -> dict:
    """An I2 entry from its songs columns (as _song_values gives them), its aliases and its linked file row."""
    e = dict.fromkeys(ENTRY_KEYS)
    for col, v in zip(SONG_COLUMNS, values):
        if col in OPTIONAL_COLUMNS and v is None:
            continue
        if col in JSON_COLUMNS and v is not None:
            v = json.loads(v)
        elif col == "in_playlists":
            v = bool(v)
        e[col] = v
    extra = {} if values[-1] is None else json.loads(values[-1])
    absent = extra.pop(ABSENT, [])
    e.update(extra)
    e["aliases"] = aliases
    if file is None:
        e.update(path=None, status="missing", source=None, source_id=None, source_format=None, cutoff_hz=None,
                 source_kbps=None, source_how=None, online=False, placed_by=None, held=False, missing_since=None, import_state=None,
                 first_seen=None,
                 **dict.fromkeys(FILE_AUDIO_KEYS))
    else:
        e.update({k: file[k] for k in QUALITY}, path=path, online=bool(file["online"]), placed_by=file["placed_by"],
                 held=bool(file["held"]), missing_since=file["missing_since"], file_id=file["id"], import_state=file["import_state"],
                 first_seen=file["first_seen"], **{k: file[k] for k in FILE_AUDIO_KEYS})
    for k in absent:  # keys the entry didn't have stay absent: the planner tells "absent" from None (rule 5)
        e.pop(k, None)
    return e


def snapshot_path(kind: str, folder: str, rel: str) -> str:
    """I2's path of a file: `Library/<rel>` in the library watched folder, else the absolute POSIX path."""
    return f"Library/{rel}" if kind == "library" else str(PurePosixPath(folder) / rel)


class _Folders:
    """The watched folders, for turning snapshot paths into (folder id, rel) and back."""

    def __init__(self, conn: sqlite3.Connection):
        self.rows = {i: (p, k) for i, p, k in conn.execute("SELECT id, path, kind FROM watched_folders")}
        self.library = next(i for i, (_, k) in self.rows.items() if k == "library")

    def path(self, folder: int, rel: str) -> str:
        p, k = self.rows[folder]
        return snapshot_path(k, p, rel)

    def locate(self, path: str) -> tuple[int, str]:
        """(folder id, rel) of a snapshot path; ValueError when it is in no watched folder."""
        path = unicodedata.normalize("NFC", path)
        if path.startswith("Library/") and len(path) > len("Library/"):
            return self.library, path[len("Library/"):]
        if path.startswith("/"):
            p = PurePosixPath(path)
            best = None
            for i, (root, _) in self.rows.items():
                r = PurePosixPath(unicodedata.normalize("NFC", root))
                if p != r and p.is_relative_to(r) and (best is None or len(r.parts) > len(best[1].parts)):
                    best = (i, r)
            if best is not None:
                return best[0], p.relative_to(best[1]).as_posix()
        raise ValueError(f"{path!r} is not a file in a watched folder (Library/... or an absolute path)")

    def find(self, path: str) -> tuple[int, str] | None:
        """locate, for a path a stored move names: None when no watched folder holds it (the import folder it was
        in has been removed since)."""
        try:
            return self.locate(path)
        except ValueError:
            return None


def sync_library_path(conn: sqlite3.Connection, library: Path) -> int:
    """Library/ always belongs to the music folder the user chose now: a moved music folder or a renamed drive would
    otherwise leave the row pointing at a stale path (and offline). Writers only (save, migrate on open): it reads
    first and writes only when the path really differs, so it takes no write lock otherwise. Returns rows changed."""
    row = conn.execute("SELECT id, path FROM watched_folders WHERE kind = 'library'").fetchone()
    if row is None or row[1] == library.as_posix():
        return 0
    return conn.execute("UPDATE watched_folders SET path = ? WHERE id = ?", (library.as_posix(), row[0])).rowcount


SHARED = ("Two songs in Discjockey's records point at the same file, {path} ({a} and {b}). "
          "Nothing was changed.")


class SharedFile(disk.StateError):
    """The records refuse what is to be saved: two songs would point at one file (SHARED)."""


def _shared(path: str, a: dict, b: dict) -> SharedFile:
    return SharedFile(SHARED.format(path=path, a=song_name(a), b=song_name(b)))


def _stored_song(conn: sqlite3.Connection, song: int) -> dict:
    """A stored song's artist and title, as an entry's (for SHARED)."""
    artist, title = conn.execute("SELECT artist, title FROM songs WHERE id = ?", (song,)).fetchone()
    return {"artist": artist, "title": title}


def _insert_song(conn: sqlite3.Connection, key: str, entry: dict) -> int:
    cols = ", ".join(SONG_COLUMNS)
    marks = ", ".join("?" * (len(SONG_COLUMNS) + 2))
    song = conn.execute(f"INSERT INTO songs (key, {cols}, extra) VALUES ({marks})",
                        (key, *_song_values(entry))).lastrowid
    # an id another song already has (as its key or an alias) stays with that song; create inserts every song's own
    # key before any alias, so there a song's key always points at it. Keys and aliases are tokens (`models.token`);
    # a song_ids row holds the token split into (service, id)
    conn.execute("INSERT OR IGNORE INTO song_ids (service, id, song) VALUES (?, ?, ?)", (*split_token(key), song))
    return song


def _write_aliases(conn: sqlite3.Connection, song: int, key: str, aliases, *, new: bool = False) -> int:
    """Replaces the song's alias rows (insertion order is the aliases' order); a `new` song has none yet. Returns
    rows written."""
    n = 0 if new else conn.execute("DELETE FROM song_ids WHERE song = ? AND NOT (service = ? AND id = ?)",
                                   (song, *split_token(key))).rowcount
    for a in aliases or []:
        if a != key:
            n += conn.execute("INSERT OR IGNORE INTO song_ids (service, id, song) VALUES (?, ?, ?)",
                              (*split_token(a), song)).rowcount
    return n


def _fact_values(facts: Facts, path: str) -> tuple:
    f = facts(path)
    return (None, None, None) if f is None else (f.size, f.mtime_ns, f.content_key)


# SQL for an UPDATE that gives a row new facts (size, mtime, content key = `?` once more per `_FACT_COLUMNS` column): the
# file's own audio facts stay while the content key is the same and are cleared when it differs (a row's old facts
# say nothing about new audio); the right-hand sides read the row as it was before the update
_KEEP_FILE_AUDIO = ", ".join(f"{c} = CASE WHEN content_key IS ? THEN {c} END" for c in _FACT_COLUMNS)
_CLEAR_FILE_AUDIO = ", ".join(f"{c} = NULL" for c in _FACT_COLUMNS)


def _insert_file(conn, song: int, folder: int, rel: str, entry: dict, facts: Facts, path: str, now: str,
                 placed_by: str = "app") -> int:
    return conn.execute(
        "INSERT INTO files (song, folder, path, size, mtime_ns, content_key, placed_by, online, first_seen, "
        f"last_seen, {', '.join(QUALITY)}) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, {', '.join('?' * len(QUALITY))})",
        (song, folder, rel, *_fact_values(facts, path), placed_by, now, now,
         *(entry.get(k) for k in QUALITY))).rowcount


def _usage_rows(state: dict) -> dict[str, str]:
    return {k[:-len(USAGE_SUFFIX)]: _dumps(v) for k, v in state.items()
            if k.endswith(USAGE_SUFFIX) and v is not None}


def _extra_rows(state: dict) -> dict[str, str]:
    """Top-level keys with no table of their own (none today), kept in meta so a save never drops one."""
    known = {"tracks", "pending", "never"} | SNAPSHOT_ONLY
    return {STATE_EXTRA + k: _dumps(v) for k, v in state.items() if k not in known and not k.endswith(USAGE_SUFFIX)}


def create(path: Path, state: dict, *, library: Path, facts: Facts, now: datetime) -> None:
    """A fresh library.db at `path` from a snapshot-shaped dict (a v1 state.json or an I2 snapshot; ✱ keys are
    ignored), in one transaction: the `library` watched folder, one song per entry, one file row per entry with a
    path (placed by the app, size/mtime/key from `facts`, NULL where it finds no file), pending/never/usage.
    Raises FileExistsError if `path` is there, ValueError for a path in no watched folder or one two entries share."""
    if path.exists():
        raise FileExistsError(path)
    stamp = now.isoformat(timespec="seconds")
    with connect(path) as conn, transaction(conn):
        for statement in SCHEMA_V1:
            conn.execute(statement)
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)",
                         [("schema_version", "1"), ("created", stamp)])
        _upgrade(conn, 1)
        conn.execute("INSERT INTO watched_folders (path, kind, added) VALUES (?, 'library', ?)",
                     (library.as_posix(), stamp))
        folders = _Folders(conn)
        tracks = state.get("tracks") or {}
        ids = {key: _insert_song(conn, key, entry) for key, entry in tracks.items()}
        taken: dict[tuple[int, str], str] = {}
        for key, entry in tracks.items():
            _write_aliases(conn, ids[key], key, entry.get("aliases"), new=True)
            if entry.get("path"):
                folder, rel = folders.locate(entry["path"])
                if (folder, rel) in taken:
                    raise _shared(entry["path"], tracks[taken[folder, rel]], entry)
                taken[folder, rel] = key
                _insert_file(conn, ids[key], folder, rel, entry, facts, entry["path"], stamp)
        conn.executemany("INSERT INTO pending (op) VALUES (?)", [(_dumps(op),) for op in state.get("pending") or []])
        conn.executemany("INSERT INTO never (song_key, data) VALUES (?, ?)",
                         [(k, _dumps(v)) for k, v in (state.get("never") or {}).items()])
        conn.executemany("INSERT INTO usage (service, data) VALUES (?, ?)", list(_usage_rows(state).items()))
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", list(_extra_rows(state).items()))
    if state.get("version") == 2:  # an I2 snapshot: its writer goes on saving it (save checks the generation)
        state["generation"] = 0  # a new database's (SCHEMA_V3_STEP)


_FILE_COLUMNS = ("id", "song", "folder", "path", "online", "held", "missing_since", "placed_by", "ambiguous", "import_state",
                 "first_seen") + QUALITY + FILE_AUDIO_COLUMNS


def _generation(conn: sqlite3.Connection) -> int:
    """The stored generation (plan library stage 4, I2): every write of songs, files or decisions bumps it."""
    return int(conn.execute("SELECT value FROM meta WHERE key = 'generation'").fetchone()[0])


def _bump(conn: sqlite3.Connection) -> int:
    """Bumps the generation inside the caller's transaction and returns the new value, so a snapshot taken before
    this write can't be saved over it (save: STALE)."""
    conn.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'generation'")
    return _generation(conn)


def _files(conn: sqlite3.Connection) -> list[dict]:
    return [dict(zip(_FILE_COLUMNS, row))
            for row in conn.execute(f"SELECT {', '.join(_FILE_COLUMNS)} FROM files ORDER BY id")]


def _linked(files: list[dict]) -> dict[int, dict]:
    """song id -> its linked file row (the lowest id: stage 1 links one file per song)."""
    out: dict[int, dict] = {}
    for f in files:
        if f["song"] is not None:
            out.setdefault(f["song"], f)
    return out


def _aliases(conn: sqlite3.Connection) -> dict[int, list[str]]:
    """song id -> its aliases as tokens, every service, in insertion order (the row of its own key left out)."""
    out: dict[int, list[str]] = {}
    for song, key, service, id in conn.execute(
            "SELECT i.song, s.key, i.service, i.id FROM song_ids i JOIN songs s ON s.id = i.song ORDER BY i.rowid"):
        alias = token(service, id)
        if alias != key:
            out.setdefault(song, []).append(alias)
    return out


def _songs(conn: sqlite3.Connection) -> dict[str, tuple[int, tuple]]:
    """key -> (song id, its columns as _song_values gives them)."""
    rows = conn.execute(f"SELECT id, key, {', '.join(SONG_COLUMNS)}, extra FROM songs ORDER BY id")
    return {r[1]: (r[0], tuple(r[2:])) for r in rows}


def _records(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """The top-level records as stored (JSON text): never, usage, the meta-kept extras."""
    return {"never": dict(conn.execute("SELECT song_key, data FROM never")),
            "usage": dict(conn.execute("SELECT service, data FROM usage")),
            "meta": dict(conn.execute("SELECT key, value FROM meta WHERE key LIKE 'state.%'"))}


def _pending(conn: sqlite3.Connection) -> list[str]:
    return [op for (op,) in conn.execute("SELECT op FROM pending ORDER BY id")]


def snapshot(conn: sqlite3.Connection, library: Path) -> dict:
    """The I2 snapshot the engine and the planner work on: one entry per song (joined with its linked file), the
    top-level records, and the read-only `ambiguous` and `files` (sorted online indexed files a scan didn't hold). Only reads: hub
    threads call it while a writer works, and it works on a read-only volume. `library` is the Library/ folder; the
    snapshot names its files `Library/<rel>` whatever path its row holds (writers keep that path current).
    `generation` is read first: a write that lands while the snapshot is read leaves it older than the stored one,
    so save refuses it rather than saving a mix (plan library stage 4, I2)."""
    generation = _generation(conn)
    folders = _Folders(conn)
    files = _files(conn)
    linked = _linked(files)
    aliases = _aliases(conn)
    tracks, ambiguous = {}, {}
    for key, (song, values) in _songs(conn).items():
        f = linked.get(song)
        path = None if f is None else folders.path(f["folder"], f["path"])
        tracks[key] = _entry(values, aliases.get(song, []), f, path)
        if f is not None and f["ambiguous"] is not None:
            ambiguous[key] = json.loads(f["ambiguous"])
    records = _records(conn)
    out = {"version": 2, "tracks": tracks, "pending": [json.loads(op) for op in _pending(conn)],
           "never": {k: json.loads(v) for k, v in records["never"].items()},
           "qobuz_usage": {"days": {}, "signals": []}}
    out.update({s + USAGE_SUFFIX: json.loads(v) for s, v in records["usage"].items()})
    out.update({k[len(STATE_EXTRA):]: json.loads(v) for k, v in records["meta"].items()})
    out["ambiguous"] = ambiguous
    out["files"] = sorted(folders.path(f["folder"], f["path"]) for f in files if f["online"] and not f["held"] and f["missing_since"] is None)
    out["generation"] = generation
    out["decisions"] = decisions(conn)
    return out


# --- the diffing save (plan library stage 1, task 1.3) ---

OLD_COPY = ("Discjockey tried to save an old copy of its records (version {version}) into library.db. "
            "Nothing was changed.")


def _sync_records(conn: sqlite3.Connection, table: str, key_col: str, value_col: str, old: dict[str, str],
                  new: dict[str, str]) -> int:
    """Makes a key -> JSON table hold `new`, writing only the rows that differ. Returns rows written."""
    n = 0
    for k in old.keys() - new.keys():
        n += conn.execute(f"DELETE FROM {table} WHERE {key_col} = ?", (k,)).rowcount
    for k, v in new.items():
        if old.get(k) != v:
            n += conn.execute(f"INSERT OR REPLACE INTO {table} ({key_col}, {value_col}) VALUES (?, ?)",
                              (k, v)).rowcount
    return n


def _save_songs(conn: sqlite3.Connection, tracks: dict, songs: dict, aliases: dict) -> tuple[dict[str, int], int]:
    """Updates changed songs (columns, extra, aliases) and inserts new ones. Returns key -> song id, rows written."""
    ids, n = {}, 0
    assignments = ", ".join(f"{c} = ?" for c in (*SONG_COLUMNS, "extra"))
    for key, e in tracks.items():
        values = _song_values(e)
        if key not in songs:
            ids[key] = _insert_song(conn, key, e)
            n += 2 + _write_aliases(conn, ids[key], key, e.get("aliases"), new=True)  # the song and its own id
            continue
        song, stored = songs[key]
        ids[key] = song
        if values != stored:
            n += conn.execute(f"UPDATE songs SET {assignments} WHERE id = ?", (*values, song)).rowcount
        if [a for a in e.get("aliases") or [] if a != key] != aliases.get(song, []):
            n += _write_aliases(conn, song, key, e.get("aliases"))
    return ids, n


def _save_files(conn: sqlite3.Connection, tracks: dict, ids: dict[str, int], removed: list[int],
                folders: _Folders, facts: Facts, stamp: str, rekeyed: Collection[str], *, part: bool = False) -> int:
    """Writes the linked file rows whose entry file fields changed (plan task 1.3). Rows are matched by place: the
    row already at an entry's new path is linked to it (a bought file a scan found), else the song's own row moves
    there (files.id stays with a renamed file), else a new row; each keeps the song's old file's placed_by ('app'
    for a song that had none), except a row found in an import folder, which keeps its own (a merge, stage 4). A row no song keeps is unlinked when its file is
    still there, deleted when it is gone. Two songs on one file is a ValueError. `part`: `tracks` are only some of
    the songs (finish_step), so a row at a new place that a song outside them keeps is that song's file: refused as
    SHARED, as a save of the whole snapshot (which holds that song's entry at that path) refuses it."""
    files = _files(conn)
    linked = _linked(files)
    by_place = {(f["folder"], f["path"]): f for f in files}
    changed, owners = [], {}
    for key, e in tracks.items():
        song = ids[key]
        old = linked.get(song)
        new = folders.locate(e["path"]) if e.get("path") else None
        if new is not None:
            owners.setdefault(new, []).append(key)
        if old is None and new is None:
            continue
        if old is not None and new == (old["folder"], old["path"]) and all(e.get(k) == old[k] for k in QUALITY):
            # unchanged, unless a step (`part`) wrote this song's entry with the mark cleared while the row still
            # holds it and a file is at the row's place: a redownload that came back under the same name with the
            # same fields (issue 43, D7). A step whose entry still carries the mark changes nothing about the row
            if not (part and old["missing_since"] is not None and not e.get("missing_since")
                    and facts(e["path"]) is not None):
                continue
        changed.append((song, e, old, new))
    shared = {p: keys for p, keys in owners.items() if len(keys) > 1}
    if shared:
        (folder, rel), keys = next(iter(shared.items()))
        raise _shared(folders.path(folder, rel), tracks[keys[0]], tracks[keys[1]])

    released = {old["id"]: old for _, _, old, new in changed if old is not None and new != (old["folder"], old["path"])}
    mine = set(ids.values())  # the songs being written (all of them, unless `part`)
    released.update({f["id"]: f for song in removed if (f := linked.get(song)) is not None})
    n = 0
    common = ("size = ?, mtime_ns = ?, content_key = ?, " + ", ".join(f"{k} = ?" for k in QUALITY)
              + f", judge_failed = NULL, {_KEEP_FILE_AUDIO}")
    for song, e, old, new in changed:
        if new is None:
            continue
        seen = _fact_values(facts, e["path"])
        values = (*seen, *(e.get(k) for k in QUALITY), *(seen[2],) * len(_FACT_COLUMNS))
        # a song's file stays the user's when the app replaces or renames it (stage 2's tidy-up leaves those alone);
        # a song that had no file gets one the app placed
        placed = "app" if old is None else old["placed_by"]
        if old is not None and new == (old["folder"], old["path"]) and seen[2] is None:
            # a quality change of a song whose file isn't there (missing, or its drive away): only the quality
            # columns; the row keeps its key, facts, `online`, `held` and `missing_since` (issue 43, FA)
            n += conn.execute("UPDATE files SET " + ", ".join(f"{k} = ?" for k in QUALITY) + " WHERE id = ?",
                              (*(e.get(k) for k in QUALITY), old["id"])).rowcount
            released.pop(old["id"], None)
            continue
        row = by_place.get(new)
        if part and row is not None and row["song"] is not None and row["song"] not in mine:
            raise _shared(folders.path(*new), _stored_song(conn, row["song"]), e)
        if row is not None and folders.rows[row["folder"]][1] == "import":
            placed = row["placed_by"]  # an imported file a playlist song takes over (stage 4, I4 rule 2) stays as placed
        if row is not None:  # the song's own row (new audio, same path) or one found there (a bought file)
            n += conn.execute(f"UPDATE files SET song = ?, {common}, placed_by = ?, online = 1, held = 0, "
                              "missing_since = NULL, last_seen = ?, ambiguous = NULL WHERE id = ?",
                              (song, *values, placed, stamp, row["id"])).rowcount
            released.pop(row["id"], None)
            row["song"] = song
        elif old is not None and old["id"] in released:  # renamed by the app: the same file, a new place
            n += conn.execute(f"UPDATE files SET folder = ?, path = ?, {common}, placed_by = ?, online = 1, "
                              "held = 0, missing_since = NULL, last_seen = ?, ambiguous = NULL WHERE id = ?",
                              (*new, *values, placed, stamp, old["id"])).rowcount
            released.pop(old["id"])
            by_place.pop((old["folder"], old["path"]), None)
            by_place[new] = old
        else:
            n += _insert_file(conn, song, *new, e, facts, e["path"], stamp, placed)
    written = {unicodedata.normalize("NFC", e["path"]) for _, e, _, new in changed if new is not None}
    for path in {unicodedata.normalize("NFC", p) for p in rekeyed} - written:  # new audio under an unchanged entry: only the facts change
        row = by_place.get(folders.locate(path))
        if row is not None and (f := facts(path)) is not None:  # a file gone meanwhile: its row is the scan's
            n += conn.execute(f"UPDATE files SET size = ?, mtime_ns = ?, content_key = ?, last_seen = ?, "
                              f"{_KEEP_FILE_AUDIO} WHERE id = ?",
                              (f.size, f.mtime_ns, f.content_key, stamp, *(f.content_key,) * len(_FACT_COLUMNS),
                               row["id"])).rowcount
    for f in released.values():
        if facts(folders.path(f["folder"], f["path"])) is not None:
            n += conn.execute("UPDATE files SET song = NULL, ambiguous = NULL WHERE id = ?", (f["id"],)).rowcount
        else:
            n += conn.execute("DELETE FROM files WHERE id = ?", (f["id"],)).rowcount
    return n


def save(conn: sqlite3.Connection, state: dict, *, library: Path, facts: Facts, now: datetime,
         rekeyed: Collection[str] = ()) -> int:
    """Writes an I2 snapshot back in one transaction, only what differs from the rows: changed, new and removed
    songs; the file rows of entries whose file fields changed (re-keyed through `facts`, since a swap writes new
    audio under the same path); pending (replaced whole when it differs, it is short); never; usage. ✱ keys are
    ignored. `rekeyed`: snapshot paths whose audio Discjockey rewrote in place with no entry field changing; their
    rows get size/mtime/key from `facts` again, so a later scan doesn't take them for a file replaced outside
    Discjockey. Returns the number of rows written. A v1 dict, or a file two entries share, is StateError; a path in
    no watched folder is ValueError (nothing is written either way).

    Generation (plan library stage 4, I2): a state whose `generation` isn't the stored one (taken before another
    write, or not from a snapshot at all) is StateError(STALE), nothing written: the save diffs paths against the
    rows, so a stale entry would move a row back to where its file used to be. A save that writes bumps the stored
    generation and sets `state["generation"]` to it, so one writer keeps saving its own state."""
    if state.get("version") != 2:
        raise disk.StateError(OLD_COPY.format(version=state.get("version")))
    stamp = now.isoformat(timespec="seconds")
    tracks = state.get("tracks") or {}
    with transaction(conn):
        if state.get("generation") != _generation(conn):
            raise disk.StateError(STALE)
        n = sync_library_path(conn, library)
        folders = _Folders(conn)
        songs = _songs(conn)
        ids, written = _save_songs(conn, tracks, songs, _aliases(conn))
        n += written
        removed = [song for key, (song, _) in songs.items() if key not in tracks]
        n += _save_files(conn, tracks, ids, removed, folders, facts, stamp, rekeyed)
        for song in removed:
            n += conn.execute("DELETE FROM songs WHERE id = ?", (song,)).rowcount
        n += _drop_dead_decisions(conn)  # a merge (I4 rule 2) removes the own song an answer named
        ops = [_dumps(op) for op in state.get("pending") or []]
        if ops != _pending(conn):
            n += conn.execute("DELETE FROM pending").rowcount
            n += sum(conn.execute("INSERT INTO pending (op) VALUES (?)", (op,)).rowcount for op in ops)
        records = _records(conn)
        n += _sync_records(conn, "never", "song_key", "data", records["never"],
                           {k: _dumps(v) for k, v in (state.get("never") or {}).items()})
        n += _sync_records(conn, "usage", "service", "data", records["usage"], _usage_rows(state))
        n += _sync_records(conn, "meta", "key", "value", records["meta"], _extra_rows(state))
        if n:
            state["generation"] = _bump(conn)
    return n


# --- the scan (spec library-and-sources §6, plan task 3.2) ---

def watched_folders(conn: sqlite3.Connection) -> list[WatchedFolder]:
    return [WatchedFolder(i, Path(p), k) for i, p, k in conn.execute(
        "SELECT id, path, kind FROM watched_folders ORDER BY id")]


def scan_times(conn: sqlite3.Connection) -> list[tuple[Path, str | None]]:
    """(each watched folder's path, when it was last scanned: an ISO time or None), for telling whether a folder
    changed after its scan (`HubApi.scan_next`)."""
    return [(Path(p), s) for p, s in conn.execute("SELECT path, last_scan FROM watched_folders ORDER BY id")]


def freshness(conn: sqlite3.Connection) -> tuple[str | None, str | None]:
    """How fresh the records are, read from what is stored (nothing is scanned or fetched): when a watched folder was
    last scanned (the newest `last_scan`) and when a playlist was last read (the newest `read_at`); None for each
    that never happened. Both are ISO strings of one format, so the newest is the largest."""
    scanned = conn.execute("SELECT MAX(last_scan) FROM watched_folders").fetchone()[0]
    read = conn.execute("SELECT MAX(read_at) FROM playlist_reads").fetchone()[0]
    return scanned, read


def watched_root(conn: sqlite3.Connection, path: str) -> str | None:
    """The import folder a snapshot path is in, as its absolute path (the innermost one), for mirroring the file's
    place in Superseded/ and Upgrades ready/ (planner.mirror_dir's `watched`); None for a Library/ path or one in no
    import folder."""
    return innermost_root(import_roots(conn), path) if PurePosixPath(path).is_absolute() else None


def import_roots(conn: sqlite3.Connection) -> list[str]:
    """The import folders' absolute paths."""
    return [root for (root,) in conn.execute("SELECT path FROM watched_folders WHERE kind = 'import'")]


def innermost_root(roots: Iterable[str], path: str) -> str | None:
    """The innermost of `roots` that holds the absolute `path` (`watched_root`'s answer), else None."""
    p = PurePosixPath(path)
    inside = [root for root in roots if p.is_relative_to(root)]
    return max(inside, key=len) if inside else None


def online_file(conn: sqlite3.Connection, file_id: int) -> tuple[Path, str] | None:
    """(the watched folder's root, the file's path inside it) of an online file row, else None (no such row, or its
    drive is offline). What the window plays: the caller checks that the path stays inside the root."""
    row = conn.execute("SELECT w.path, f.path FROM files f JOIN watched_folders w ON w.id = f.folder "
                       "WHERE f.id = ? AND f.online = 1", (file_id,)).fetchone()
    return None if row is None else (Path(row[0]), row[1])


def known_files(conn: sqlite3.Connection) -> list[KnownFile]:
    """Every file row, as the scanner sees it."""
    return [KnownFile(i, folder, rel, size, mtime, key, song is not None, ambiguous is not None, missing is not None)
            for i, folder, rel, size, mtime, key, song, ambiguous, missing in conn.execute(
                "SELECT id, folder, path, size, mtime_ns, content_key, song, ambiguous, missing_since "
                "FROM files ORDER BY id")]


def _inner(folders: dict[int, PurePosixPath], folder: int) -> list[tuple[int, str]]:
    """(outer folder id, rel prefix) of a watched folder that sits inside others: a scan records the files it finds
    there under the outer folder's id."""
    inner = folders[folder]
    return [(i, inner.relative_to(root).as_posix() + "/") for i, root in folders.items()
            if i != folder and inner != root and inner.is_relative_to(root)]


def has_pending(conn: sqlite3.Connection) -> bool:
    """A step (library.run_op) is still pending: its files are between two places."""
    return conn.execute("SELECT 1 FROM pending LIMIT 1").fetchone() is not None


def pending_ops(conn: sqlite3.Connection) -> list[dict]:
    """The pending steps, in the order they were journaled (the scan asks which of them wait for a drive)."""
    return [json.loads(op) for op in _pending(conn)]


def _stale_alignment(conn: sqlite3.Connection, file_id: int) -> int:
    """The song's parked upgrade was measured against the audio this file had; the audio is another now, so the
    measurement is marked `alignment_stale` (issue 43: a placement for a missing file must not take it for the file
    that is gone and line the cues up for the wrong audio; it places the upgrade as it is and leaves rekordbox alone).
    The measurement itself stays: Same track on a file that is there measures the two again when it runs, so what
    the quick answers offer for it is as before."""
    row = conn.execute("SELECT s.id, s.upgrade FROM songs s JOIN files f ON f.song = s.id WHERE f.id = ? "
                       "AND s.upgrade IS NOT NULL", (file_id,)).fetchone()
    if row is None:
        return 0
    upgrade = json.loads(row[1])
    if not isinstance(upgrade, dict) or not upgrade.get("alignment") or upgrade.get("alignment_stale"):
        return 0
    upgrade["alignment_stale"] = True
    return conn.execute("UPDATE songs SET upgrade = ? WHERE id = ?", (_dumps(upgrade), row[0])).rowcount


def apply_scan(conn: sqlite3.Connection, result: ScanResult, now: datetime,
               judged: Mapping[int, tuple[str, int | None, str]] | None = None,
               failed: Mapping[int, str] | None = None) -> int:
    """Writes a ScanResult in one transaction (rules: the ScanResult docstring), together with the quality `judged`
    for replaced files (file id -> status, cutoff, source format; set_quality), so a replaced file's new key is never
    recorded without its new quality. Offline folders' rows are marked
    offline and keep everything else; an online folder's rows are online again and the folder's last_scan is now
    (only rows that change are written: an unchanged scan writes one row per folder). Retagged and replaced
    rows get the file's size, mtime and key; a moved row takes its new place (placed by the user; a file the import
    found stays 'import', it is the user's own file wherever they put it), and an unlinked row already there gives way to it;
    ambiguous rows keep their candidates; new files and copies become unlinked
    rows (found there by a scan: placed by 'import', import_state `new` for the import to make an own song of, stage 4;
    in an import folder and in Library/ alike, issue 51 D12: a file put back from the Trash or dropped into Library/
    by hand is the user's own file, and nothing of Discjockey's own is ever found unlinked: its steps link what they
    place, and no scan runs while one is pending).
    A replaced file's song has its parked upgrade's `alignment` marked stale (measured against the old audio:
    `_stale_alignment`). Nothing a song has is deleted (issue 43): a `missing` or `ambiguous` row (its file isn't
    at its path) gets `missing_since` = this scan's stamp unless it has one (the first scan that missed it stays its
    date), and keeps everything else; a `back` row (missing before, seen again) loses the mark and its song's `file_gone` (a file that
    came back cancels a Download again the sync hasn't done yet). A `gone` row (nobody's file) is deleted, with the
    keep_both answers that named it; a `gone` id whose row is linked is marked missing instead, never deleted.
    `unjudged` rows keep everything but are marked held (the snapshot's `held`: the planner leaves their songs alone,
    as offline ones); unreadable rows stay as they are (a file the drive lists but can't open, new in an import
    folder or in Library/, gets an unreadable row with NOT_OPENABLE as its reason). `failed`: file id -> failure_stamp of a
    judgment that failed (record_judge_failure, in the same transaction). Returns the rows written."""
    stamp = now.isoformat(timespec="seconds")
    n = scanned = 0  # scanned: last_scan stamps, which no snapshot shows (they don't bump the generation)
    with transaction(conn):
        folders = {i: PurePosixPath(unicodedata.normalize("NFC", p))
                   for i, p in conn.execute("SELECT id, path FROM watched_folders")}
        offline = set(result.offline)
        online = [i for i in folders if i not in offline]
        held = set(result.unjudged)
        for i in online:  # back online, and read by this scan (a row that is no longer unjudged is released); only the rows that change
            n += conn.execute("UPDATE files SET online = 1 WHERE folder = ? AND online = 0", (i,)).rowcount
            n += conn.execute(
                f"UPDATE files SET held = 0 WHERE folder = ? AND held = 1 AND id NOT IN "
                f"({', '.join('?' * len(held))})", (i, *held)).rowcount
            scanned += conn.execute("UPDATE watched_folders SET last_scan = ? WHERE id = ?", (stamp, i)).rowcount
        for file_id in held:  # its file is there, its audio changed and couldn't be judged: its song is left alone
            n += conn.execute("UPDATE files SET held = 1 WHERE id = ? AND held = 0", (file_id,)).rowcount
        for i in offline:
            n += conn.execute("UPDATE files SET online = 0 WHERE folder = ? AND online = 1", (i,)).rowcount
            for outer, prefix in _inner(folders, i):  # its files a scan recorded under the outer folder
                n += conn.execute("UPDATE files SET online = 0 WHERE folder = ? AND online = 1 "
                                  "AND substr(path, 1, ?) = ?", (outer, len(prefix), prefix)).rowcount
        facts = "size = ?, mtime_ns = ?, content_key = ?, last_seen = ?, ambiguous = NULL"
        for file_id, seen in result.retagged:
            n += conn.execute(f"UPDATE files SET {facts} WHERE id = ?",
                              (seen.size, seen.mtime_ns, seen.content_key, stamp, file_id)).rowcount
        for file_id, seen in result.replaced:  # other audio: what the row knew of the old file's own audio is gone
            n += conn.execute(f"UPDATE files SET {facts}, {_CLEAR_FILE_AUDIO} WHERE id = ?",
                              (seen.size, seen.mtime_ns, seen.content_key, stamp, file_id)).rowcount
            n += _stale_alignment(conn, file_id)
        for file_id, seen in result.moved:
            # an earlier scan's candidate at the target (an unlinked row) gives way to the file that moved there
            n += conn.execute("DELETE FROM files WHERE folder = ? AND path = ? AND id != ? AND song IS NULL",
                              (seen.folder, seen.rel, file_id)).rowcount
            # a file the user moved by hand is the user's placement (tidy-up leaves it), but a file the import found
            # is their own file wherever they put it: it keeps 'import' (own-ness reads it)
            n += conn.execute("UPDATE files SET folder = ?, path = ?, online = 1, "
                              f"placed_by = CASE placed_by WHEN 'import' THEN 'import' ELSE 'user' END, {facts} "
                              "WHERE id = ?", (seen.folder, seen.rel, seen.size, seen.mtime_ns, seen.content_key,
                                               stamp, file_id)).rowcount
        for file_id, candidates in result.ambiguous:
            n += conn.execute("UPDATE files SET ambiguous = ? WHERE id = ?", (_dumps(candidates), file_id)).rowcount
        # a file nobody's row knows is the user's own music, in an import folder and in Library/ alike: every file
        # Discjockey itself puts there is linked to its song in the step that puts it there, and a scan never runs
        # while a step is pending (library.scan_library), so no file of the app's own is ever found unlinked
        for seen in (*result.new, *result.copies):  # a copy too is its own song to the import (D7)
            n += conn.execute(
                "INSERT INTO files (song, folder, path, size, mtime_ns, content_key, placed_by, online, first_seen, "
                "last_seen, import_state) VALUES (NULL, ?, ?, ?, ?, ?, 'import', 1, ?, ?, 'new') "
                "ON CONFLICT (folder, path) DO NOTHING",
                (seen.folder, seen.rel, seen.size, seen.mtime_ns, seen.content_key, stamp, stamp)).rowcount
        for folder, rel in result.unopenable:  # listed by the drive but not openable: shown under "Couldn't read"
            n += conn.execute(  # (a row it already has is left as it is)
                "INSERT INTO files (song, folder, path, placed_by, online, first_seen, last_seen, import_state, "
                "import_error) VALUES (NULL, ?, ?, 'import', 1, ?, ?, 'unreadable', ?) "
                "ON CONFLICT (folder, path) DO NOTHING", (folder, rel, stamp, stamp, NOT_OPENABLE)).rowcount
        for file_id in result.back:  # seen again: the song's file is there, so a Download again no longer applies
            n += conn.execute("UPDATE files SET missing_since = NULL WHERE id = ? AND missing_since IS NOT NULL",
                              (file_id,)).rowcount
            n += conn.execute("UPDATE songs SET file_gone = NULL WHERE file_gone IS NOT NULL "
                              "AND id = (SELECT song FROM files WHERE id = ?)", (file_id,)).rowcount
        for file_id in result.unambiguous:  # every copy it was found in is gone: it waits as plain missing
            n += conn.execute("UPDATE files SET ambiguous = NULL WHERE id = ? AND ambiguous IS NOT NULL",
                              (file_id,)).rowcount
        waiting = set(result.missing) | {i for i, _ in result.ambiguous}
        deleted = []
        for file_id in result.gone:
            if conn.execute("SELECT 1 FROM files WHERE id = ? AND song IS NOT NULL", (file_id,)).fetchone():
                waiting.add(file_id)  # a linked row is never deleted by a scan (the scanner never sends one)
            else:
                deleted.append(file_id)
        for file_id in waiting:  # the first scan that missed it stays its date
            n += conn.execute("UPDATE files SET missing_since = ? WHERE id = ? AND missing_since IS NULL",
                              (stamp, file_id)).rowcount
        for file_id in deleted:  # an index row of nobody's file
            n += conn.execute("DELETE FROM files WHERE id = ?", (file_id,)).rowcount
        if deleted:
            n += _drop_dead_decisions(conn)
        for file_id, (status, cutoff_hz, source_format) in (judged or {}).items():
            n += set_quality(conn, file_id, status, cutoff_hz, source_format)
        for file_id, stamp_of_failure in (failed or {}).items():
            scanned += record_judge_failure(conn, file_id, stamp_of_failure)
        if n:
            _bump(conn)
    return n + scanned


def set_quality(conn: sqlite3.Connection, file_id: int, status: str, cutoff_hz: int | None,
                source_format: str) -> int:
    """A file judged again after its audio was replaced outside Discjockey: it is no longer the download it was, so
    it counts as the user's own file (source 'manual', as a bought file) with the quality it has now."""
    n = conn.execute("UPDATE files SET status = ?, cutoff_hz = ?, source_format = ?, source = 'manual', "
                     "source_id = NULL, source_kbps = NULL, source_how = NULL, judge_failed = NULL "
                     "WHERE id = ?", (status, cutoff_hz, source_format, file_id)).rowcount
    if n:
        _bump(conn)
    return n


# --- the move log (spec library-and-sources §5.2, §8.4; plan library stage 2, group 1) ---

# the skip reasons a move can carry (plan library stage 2, I6); views word them
SKIP_REASONS = frozenset({"offline", "not_found", "name_taken", "changed", "failed", "stopped", "moved_on",
                          "place_taken", "playlist_renamed", "in_place"})
STARTED_BY = frozenset({"tidy", "save", "rename", "undo"})
VIA = frozenset({"window", "terminal"})  # where a batch started (both batch tables, schema 10)
_MOVE_COLUMNS = ("id", "batch", "seq", "kind", "file", "label", "src", "dst", "content_key", "placed_before",
                 "placed_after", "state", "reason", "detail", "files")


def _reason_code(reason: str) -> str:
    if reason not in SKIP_REASONS:
        raise ValueError(f"{reason!r} is not a skip reason")
    return reason


def start_batch(conn: sqlite3.Connection, *, started_by: str, about: dict | None, undoes: int | None,
                moves: Sequence[PlannedMove], now: datetime, via: str = "window") -> int:
    """Records a batch and every move it plans, in one transaction, before anything moves: each move `planned`, or
    `skipped` with its reason when its `skip` is set; `seq` is its position in `moves`. Paths are stored as snapshot
    paths (NFC); an unknown `started_by`, a planned move's path in no watched folder, a file move that would rename its file, a
    folder move between two watched folders or an unknown skip reason is a ValueError (nothing written). `via` is where
    the batch started (`window` | `terminal`). Returns the batch id."""
    if started_by not in STARTED_BY:
        raise ValueError(f"{started_by!r} is not a kind of batch")
    _one_of(via, VIA, "place a batch starts")
    folders = _Folders(conn)
    rows = []
    for seq, m in enumerate(moves):
        src, dst = (unicodedata.normalize("NFC", p) for p in (m.src, m.dst))
        if m.skip is None:  # a skipped move may name a folder no longer watched (an undo back into it, tidy.py)
            (src_folder, _), (dst_folder, _) = folders.locate(src), folders.locate(dst)
        if m.skip is None and m.kind == "folder" and src_folder != dst_folder:
            raise ValueError(f"a folder move stays in its watched folder: {src!r} -> {dst!r}")
        if m.kind == "file" and PurePosixPath(src).name != PurePosixPath(dst).name:
            raise ValueError(f"a move never renames a file: {src!r} -> {dst!r}")  # spec §8.3
        state, reason, detail = ("planned", None, None) if m.skip is None else ("skipped", _reason_code(m.skip[0]),
                                                                                  m.skip[1])
        rows.append((seq, m.kind, m.file_id, m.label, src, dst, m.content_key, m.placed_before, m.placed_after, state,
                     reason, detail, m.files))
    with transaction(conn):
        batch = conn.execute("INSERT INTO move_batches (started, started_by, about, undoes, via) VALUES (?, ?, ?, ?, ?)",
                             (now.isoformat(timespec="seconds"), started_by,
                              None if about is None else _dumps(about), undoes, via)).lastrowid
        conn.executemany(f"INSERT INTO moves (batch, {', '.join(_MOVE_COLUMNS[2:])}) "
                         f"VALUES (?, {', '.join('?' * len(_MOVE_COLUMNS[2:]))})", [(batch, *r) for r in rows])
    return batch


def _move(conn: sqlite3.Connection, move_id: int) -> dict:
    row = conn.execute(f"SELECT {', '.join(_MOVE_COLUMNS)} FROM moves WHERE id = ?", (move_id,)).fetchone()
    if row is None:
        raise ValueError(f"there is no move {move_id}")
    return dict(zip(_MOVE_COLUMNS, row))


def finish_move(conn: sqlite3.Connection, move_id: int, *, state: dict | None = None) -> None:
    """A move that happened on disk, written in one transaction: the move becomes `done`. A `file` move's file row
    (by id) takes `dst`'s place and `placed_after` (a no-op on the place when run_op's step already wrote it; an
    unlinked row left at `dst`, whose file isn't there, gives way, as in apply_scan); a move whose file row is gone
    is only marked done. A `folder` move gives every row of its watched folder under `src` + "/" the `dst` prefix
    instead, placed_by untouched (the target folder didn't exist, so no place collides). Finishing a done move again
    changes nothing; a skipped move is a ValueError. When a linked row of another song sits at `dst`, the call
    raises sqlite3.IntegrityError and writes nothing; the caller then records the move with skip_move(..., "failed").

    It bumps the generation (stage 4, I2). `state`: the snapshot of the writer whose run_op step just moved this
    file (tidy), which already holds the new place; when it was current before this write it gets the new
    generation, so that writer keeps saving it (as save does); a stale one stays stale."""
    with transaction(conn):
        current = state is not None and state.get("generation") == _generation(conn)
        if _finish_move(conn, move_id):
            generation = _bump(conn)
            if current:
                state["generation"] = generation


def _finish_move(conn: sqlite3.Connection, move_id: int) -> bool:
    """finish_move's body, inside the caller's transaction (finish_move, finish_file_op). Returns whether it wrote
    (False: the move was done already)."""
    m = _move(conn, move_id)
    if m["state"] == "done":
        return False
    if m["state"] == "skipped":
        raise ValueError(f"move {move_id} was skipped ({m['reason']}); it can't be finished")
    folders = _Folders(conn)
    folder, rel = folders.locate(m["dst"])
    if m["kind"] == "file" and m["file"] is not None:
        conn.execute("DELETE FROM files WHERE folder = ? AND path = ? AND id != ? AND song IS NULL",
                     (folder, rel, m["file"]))
        conn.execute("UPDATE files SET folder = ?, path = ?, placed_by = COALESCE(?, placed_by) WHERE id = ?",
                     (folder, rel, m["placed_after"], m["file"]))
    elif m["kind"] == "folder":
        src_folder, src_rel = folders.locate(m["src"])
        old, new = src_rel + "/", rel + "/"
        conn.execute("UPDATE files SET path = ? || substr(path, ?) WHERE folder = ? AND substr(path, 1, ?) = ?",
                     (new, len(old) + 1, src_folder, len(old), old))
        carried = conn.execute("SELECT COUNT(*) FROM files WHERE folder = ? AND substr(path, 1, ?) = ?",
                               (src_folder, len(new), new)).fetchone()[0]
        conn.execute("UPDATE moves SET files = ? WHERE id = ?", (carried, move_id))
    conn.execute("UPDATE moves SET state = 'done', reason = NULL, detail = NULL WHERE id = ?", (move_id,))
    return True


def skip_move(conn: sqlite3.Connection, move_id: int, reason: str, detail: str | None = None) -> None:
    """A move that didn't happen: `skipped` with its reason code and detail. Skipping a done move is a ValueError."""
    reason = _reason_code(reason)
    with transaction(conn):
        if _move(conn, move_id)["state"] == "done":
            raise ValueError(f"move {move_id} is done; it can't be skipped")
        conn.execute("UPDATE moves SET state = 'skipped', reason = ?, detail = ? WHERE id = ?",
                     (reason, detail, move_id))


def set_placed_by(conn: sqlite3.Connection, file_ids: Collection[int], value: str) -> int:
    """Marks who put these files where they are (plan library stage 2, P1: the save that leaves files where they
    are makes them the user's). Returns the rows that changed."""
    if not file_ids:
        return 0
    with transaction(conn):
        n = conn.executemany("UPDATE files SET placed_by = ? WHERE id = ? AND placed_by != ?",
                             [(value, i, value) for i in file_ids]).rowcount
        if n:
            _bump(conn)
        return n


def close_batch(conn: sqlite3.Connection, batch_id: int, now: datetime) -> None:
    """Ends a batch in one transaction: `finished` is now (kept when it is already closed), and every move still
    `planned` becomes skipped as `stopped` (plan library stage 2, P3)."""
    with transaction(conn):
        if conn.execute("SELECT 1 FROM move_batches WHERE id = ?", (batch_id,)).fetchone() is None:
            raise ValueError(f"there is no batch {batch_id}")
        conn.execute("UPDATE moves SET state = 'skipped', reason = 'stopped', detail = NULL "
                     "WHERE batch = ? AND state = 'planned'", (batch_id,))
        conn.execute("UPDATE move_batches SET finished = ? WHERE id = ? AND finished IS NULL",
                     (now.isoformat(timespec="seconds"), batch_id))


def drop_empty_batch(conn: sqlite3.Connection, batch_id: int) -> bool:
    """Removes a closed batch in which nothing moved (no `done` move: all skipped, stopped or refused) with its moves,
    in one transaction: a move that never happened is not part of the log, and an undo that put nothing back must not
    become the `undone_by` of the batch it tried. Kept (False): a batch with a done move, one that is still open, one
    an undo batch points at (`undoes`), or one that is not there. True when it was removed."""
    with transaction(conn):
        row = conn.execute("SELECT finished FROM move_batches WHERE id = ?", (batch_id,)).fetchone()
        if row is None or row[0] is None:
            return False
        if conn.execute("SELECT 1 FROM moves WHERE batch = ? AND state != 'skipped' LIMIT 1", (batch_id,)).fetchone() \
                or conn.execute("SELECT 1 FROM move_batches WHERE undoes = ?", (batch_id,)).fetchone():
            return False
        conn.execute("DELETE FROM moves WHERE batch = ?", (batch_id,))
        conn.execute("DELETE FROM move_batches WHERE id = ?", (batch_id,))
        return True


def open_batches(conn: sqlite3.Connection) -> list[int]:
    """The batches not closed yet: still running, or stopped by a crash (tidy.recover closes them)."""
    return [i for (i,) in conn.execute("SELECT id FROM move_batches WHERE finished IS NULL ORDER BY id")]


def batch_moves(conn: sqlite3.Connection, batch_id: int) -> list[MoveRow]:
    """A batch's moves in `seq` order, each with its file row's snapshot path and key today."""
    folders = _Folders(conn)
    out = []
    for row in conn.execute(
            f"SELECT {', '.join('m.' + c for c in _MOVE_COLUMNS)}, f.folder, f.path, f.content_key "
            "FROM moves m LEFT JOIN files f ON f.id = m.file WHERE m.batch = ? ORDER BY m.seq", (batch_id,)):
        m = dict(zip(_MOVE_COLUMNS, row))
        folder, rel, key = row[len(_MOVE_COLUMNS):]
        out.append(MoveRow(id=m["id"], batch=m["batch"], seq=m["seq"], kind=m["kind"], file_id=m["file"],
                           label=m["label"], src=m["src"], dst=m["dst"], content_key=m["content_key"],
                           placed_before=m["placed_before"], placed_after=m["placed_after"], state=m["state"],
                           reason=m["reason"], detail=m["detail"], files=m["files"],
                           now_path=None if folder is None else folders.path(folder, rel), now_key=key))
    return out


def _undoable(conn: sqlite3.Connection, folders: _Folders, batch_id: int) -> int:
    """The done moves of a batch whose undo could run today, from the rows alone (no disk): a file move whose row
    is at `dst` with its key unchanged and no row at `src`; a folder move while any row sits under `dst` + "/".
    A place no watched folder holds (the import folder a file was tidied out of is not watched any more) is never
    an error: tidy.undo_preview skips such a move back to it as `failed` (it would leave the records' sight) and
    one whose `dst` is gone as `moved_on`, so neither counts."""
    n = 0
    for kind, src, dst, key, folder, rel, now_key in conn.execute(
            "SELECT m.kind, m.src, m.dst, m.content_key, f.folder, f.path, f.content_key FROM moves m "
            "LEFT JOIN files f ON f.id = m.file WHERE m.batch = ? AND m.state = 'done'", (batch_id,)):
        target = folders.find(dst)
        if target is None:
            continue
        if kind == "folder":
            under, prefix = target
            prefix += "/"
            n += conn.execute("SELECT 1 FROM files WHERE folder = ? AND substr(path, 1, ?) = ? LIMIT 1",
                              (under, len(prefix), prefix)).fetchone() is not None
        elif folder is not None and (folder, rel) == target and now_key == key:
            old = folders.find(src)
            n += old is not None and conn.execute("SELECT 1 FROM files WHERE folder = ? AND path = ?",
                                                  old).fetchone() is None
    return n


_BATCH_SELECT = ("SELECT b.id, b.started, b.finished, b.started_by, b.about, b.undoes, b.via, "
                 "(SELECT COALESCE(SUM(CASE WHEN m.kind = 'folder' THEN COALESCE(m.files, 1) ELSE 1 END), 0) "
                 "FROM moves m WHERE m.batch = b.id AND m.state = 'done'), "
                 "(SELECT COUNT(*) FROM moves m WHERE m.batch = b.id AND m.state = 'skipped'), "
                 "(SELECT MAX(u.id) FROM move_batches u WHERE u.undoes = b.id) FROM move_batches b ")


def _batch_rows(conn: sqlite3.Connection, tail: str, args: tuple) -> list[BatchRow]:
    folders = _Folders(conn)
    return [BatchRow(id=i, started=started, finished=finished, started_by=started_by,
                     about=None if about is None else json.loads(about), undoes=undoes, moved=moved,
                     skipped=skipped, undoable=_undoable(conn, folders, i), undone_by=undone_by, via=via)
            for i, started, finished, started_by, about, undoes, via, moved, skipped, undone_by
            in conn.execute(_BATCH_SELECT + tail, args).fetchall()]


def batches(conn: sqlite3.Connection, limit: int = 20) -> tuple[list[BatchRow], int]:
    """The newest `limit` batches, newest first, with their counts, plus how many batches there are in all."""
    out = _batch_rows(conn, "ORDER BY b.id DESC LIMIT ?", (limit,))
    return out, conn.execute("SELECT COUNT(*) FROM move_batches").fetchone()[0]


def planned_moves(conn: sqlite3.Connection, batch_id: int) -> int:
    """How many moves of a batch are still `planned` (a batch that is running, or was stopped by a crash)."""
    return conn.execute("SELECT COUNT(*) FROM moves WHERE batch = ? AND state = 'planned'", (batch_id,)).fetchone()[0]


def batch(conn: sqlite3.Connection, batch_id: int) -> BatchRow | None:
    """One batch as `batches` lists it; None when there is no such batch."""
    found = _batch_rows(conn, "WHERE b.id = ?", (batch_id,))
    return found[0] if found else None


# --- the migration from state.json (spec library-and-sources §5.3, plan task 1.4) ---

# --- the import's records (plan library stage 4, I5, I6) ---
# Each writer here is one transaction and bumps the generation (I2), so no snapshot taken before it is saved over it.

_IS_OWN = f"substr(s.key, 1, {len(OWN_PREFIX)}) = '{OWN_PREFIX}'"  # SQL: songs row `s` is an own song (models.is_own)
# SQL: an own song nobody linked to a playlist song. A song linked by a "Yes, same song" answer keeps its `local:<n>`
# key but is in a playlist (in_playlists = 1): it is a playlist song for losing its file (file_gone, no deletion).
_IS_OWN_ONLY = f"{_IS_OWN} AND s.in_playlists = 0"
OWN_COUNTER = "last_own_song"  # meta: the highest n of a `local:<n>` key ever given out (keys are never reused)


def import_waiting(conn: sqlite3.Connection) -> list[ImportRow]:
    """The files the import's first pass still has to read: import_state `new` or `unreadable` (tried again), in
    every watched folder (a file found in an import folder keeps its progress when a tidy-up or Finder moves it into
    Library/: it is still the import's to finish), online and not held (an offline drive's files wait until it is
    back), by id."""
    return [ImportRow(i, Path(root) / rel, folder, state) for i, root, rel, folder, state in conn.execute(
        "SELECT f.id, w.path, f.path, f.folder, f.import_state FROM files f JOIN watched_folders w ON w.id = f.folder "
        "WHERE f.online = 1 AND f.held = 0 AND f.import_state IN ('new', 'unreadable') ORDER BY f.id")]


def import_unjudged(conn: sqlite3.Connection) -> list[ImportRow]:
    """The files the import's second pass (the sound check) still has to judge: a song already (the first pass is
    done for them), import_state `identified`, or `unreadable` (the sound check failed on them before; tried
    again), in every watched folder (Library/ too, as import_waiting), online and not held, by id."""
    return [ImportRow(i, Path(root) / rel, folder, state) for i, root, rel, folder, state in conn.execute(
        "SELECT f.id, w.path, f.path, f.folder, f.import_state FROM files f JOIN watched_folders w ON w.id = f.folder "
        "WHERE f.online = 1 AND f.held = 0 AND f.missing_since IS NULL AND f.song IS NOT NULL "
        "AND f.import_state IN ('identified', 'unreadable') ORDER BY f.id")]


def import_unreadable(conn: sqlite3.Connection, kind: str = "import") -> list[tuple[Path, str]]:
    """The files the import couldn't read, with the reason's words (W6 "Couldn't read": "{path}: {reason}"), in
    every import folder (offline ones too: the list says what waits), by path. `kind` "library": those of Library/
    (an import works through its files too, import_left)."""
    return sorted((Path(root) / rel, error or "") for root, rel, error in conn.execute(
        "SELECT w.path, f.path, f.import_error FROM files f JOIN watched_folders w ON w.id = f.folder "
        "WHERE w.kind = ? AND f.import_state = 'unreadable'", (kind,)))


LINK_PENDING = "import_link_pending"  # meta: own songs were made since the import last linked the playlists (D6)


def import_link_pending(conn: sqlite3.Connection) -> bool:
    """Whether an import made own songs and hasn't linked the playlists to them since (it stopped first)."""
    return conn.execute("SELECT 1 FROM meta WHERE key = ?", (LINK_PENDING,)).fetchone() is not None


def set_import_link_pending(conn: sqlite3.Connection, pending: bool) -> None:
    """Notes (or clears) that the import's link phase is still to come. Only this flag changes: no song or file, so
    the generation stays (a snapshot taken before is still current)."""
    with transaction(conn):
        if pending:
            conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (LINK_PENDING,))
        else:
            conn.execute("DELETE FROM meta WHERE key = ?", (LINK_PENDING,))


def import_counts(conn: sqlite3.Connection) -> dict[int, ImportCounts]:
    """Every import folder's progress (offline ones too), by folder id: its file rows, the ones not read yet
    (`new`), read but not judged (`identified`) and unreadable."""
    out = {i: ImportCounts(0, 0, 0, 0) for (i,) in conn.execute("SELECT id FROM watched_folders WHERE kind = 'import'")}
    for folder, files, waiting, identified, unreadable in conn.execute(
            "SELECT f.folder, COUNT(*), COALESCE(SUM(f.import_state = 'new'), 0), "
            "COALESCE(SUM(f.import_state = 'identified'), 0), COALESCE(SUM(f.import_state = 'unreadable'), 0) "
            "FROM files f JOIN watched_folders w ON w.id = f.folder WHERE w.kind = 'import' GROUP BY f.folder"):
        out[folder] = ImportCounts(files, waiting, identified, unreadable)
    return out


def library_counts(conn: sqlite3.Connection) -> ImportCounts:
    """The import's progress in Library/, like one import folder's (import_counts): a file moved there before the
    import finished it still waits."""
    files, waiting, identified, unreadable = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(f.import_state = 'new'), 0), COALESCE(SUM(f.import_state = 'identified'), 0), "
        "COALESCE(SUM(f.import_state = 'unreadable'), 0) FROM files f JOIN watched_folders w ON w.id = f.folder "
        "WHERE w.kind = 'library'").fetchone()
    return ImportCounts(files, waiting, identified, unreadable)


def import_left(conn: sqlite3.Connection) -> int:
    """The files the next import works through (plan library stage 4): in any watched folder
    (Library/ too: a file moved there before the import finished it, import_waiting), online, not held, not read yet
    (`new`) or read but not judged (`identified`). Unreadable ones are left out: the import tries them again, but
    they wait for no one."""
    return conn.execute(
        "SELECT COUNT(*) FROM files f "
        "WHERE f.online = 1 AND f.held = 0 AND f.import_state IN ('new', 'identified')").fetchone()[0]


def _next_own(conn: sqlite3.Connection) -> int:
    """The n of the next own song's key: one above every n given out so far, also deleted ones (OWN_COUNTER), so a
    key never names two songs over time (a decision or a report may still name the old one)."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (OWN_COUNTER,)).fetchone()
    if row is not None:
        n = int(row[0]) + 1
    else:  # the first own song (the counter is written with it)
        n = 1 + max((int(k[len(OWN_PREFIX):]) for (k,) in conn.execute(f"SELECT key FROM songs s WHERE {_IS_OWN}")
                     if k[len(OWN_PREFIX):].isdigit()), default=0)
    conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 (OWN_COUNTER, str(n)))
    return n


def add_own_song(conn: sqlite3.Connection, file_id: int, facts: OwnFacts) -> str:
    """The import's first pass for one file: a song of its own (key `local:<n>`, in no playlist) from what its tags
    say, linked to the file, whose row gets the provisional quality (status from the codec, source 'manual' as a
    bought file, D15) and import_state `identified`. A row that has a song already is left alone. Returns the key
    of the file's song. An unknown file id is ValueError."""
    with transaction(conn):
        row = conn.execute("SELECT f.song, s.key FROM files f LEFT JOIN songs s ON s.id = f.song WHERE f.id = ?",
                           (file_id,)).fetchone()
        if row is None:
            raise ValueError(f"there is no file {file_id}")
        if row[0] is not None:
            return row[1]
        key = f"{OWN_PREFIX}{_next_own(conn)}"
        entry = dict.fromkeys(ENTRY_KEYS)
        entry.update(artist=facts.artist, title=facts.title, album=facts.album, isrc=facts.isrc,
                     duration_ms=facts.duration_ms, in_playlists=False, rejected_sources=[], aliases=[])
        song = _insert_song(conn, key, entry)
        conn.execute("UPDATE files SET song = ?, status = ?, source = 'manual', source_id = NULL, source_format = ?, "
                     "cutoff_hz = NULL, source_kbps = NULL, source_how = NULL, import_state = 'identified', "
                     "import_error = NULL "
                     "WHERE id = ?", (song, facts.status, facts.codec, file_id))
        if facts.audio is not None:
            set_file_facts(conn, file_id, facts.audio)
        _bump(conn)
        return key


def file_facts_of(conn: sqlite3.Connection, file_id: int) -> dict | None:
    """The size, mtime and content key a file row holds (what a scan compares), or None for a row that isn't there.
    A placement for a missing file keeps them for its undo (`end_step(missing=…)`)."""
    row = conn.execute("SELECT size, mtime_ns, content_key FROM files WHERE id = ?", (file_id,)).fetchone()
    return None if row is None else {"size": row[0], "mtime_ns": row[1], "content_key": row[2]}


def set_file_facts(conn: sqlite3.Connection, file_id: int, audio: FileAudio) -> int:
    """What the file at the row's `path` is (plan rekordbox stage D §0.3): the codec, rate, bit depth and bitrate
    ffprobe found. Derived records, not library state: no generation bump (a snapshot taken before only lacks the
    values, and a save never writes them). A row gone meanwhile is left alone. Returns the rows written."""
    assignments = ", ".join(f"{c} = ?" for c in FILE_AUDIO_COLUMNS)
    return conn.execute(f"UPDATE files SET {assignments}, facts_failed = NULL WHERE id = ?",
                        (audio.codec, audio.rate, audio.bits, audio.kbps, file_id)).rowcount


# an own file (source 'manual': a bought or imported one) the facts fill still has to read: its song, a place to read
# it at (online, not held) and no codec stored yet, and no failed-probe mark that still fits the file (`facts_failed`
# is "<size>:<mtime_ns>" of the row when ffprobe found nothing in it; a row whose size or mtime moved on, or is unknown,
# is tried again)
_WITHOUT_FACTS = ("FROM files f JOIN watched_folders w ON w.id = f.folder WHERE f.source = 'manual' "
                  "AND f.song IS NOT NULL AND f.online = 1 AND f.held = 0 AND f.missing_since IS NULL "
                  "AND f.file_codec IS NULL "
                  "AND (f.facts_failed IS NULL OR f.facts_failed IS NOT f.size || ':' || f.mtime_ns)")


def set_facts_failed(conn: sqlite3.Connection, file_id: int) -> int:
    """Marks the file as one ffprobe answered for but found no audio facts in, keyed on the row's size and mtime:
    `files_without_facts` leaves it out until either changes (or the scan finds other audio and clears the mark).
    A row without a size or mtime, or gone, is not marked. Derived records, no generation bump. Returns the rows
    marked."""
    return conn.execute("UPDATE files SET facts_failed = size || ':' || mtime_ns "
                        "WHERE id = ? AND size IS NOT NULL AND mtime_ns IS NOT NULL", (file_id,)).rowcount


def files_without_facts(conn: sqlite3.Connection) -> list[tuple[int, Path]]:
    """(file id, absolute path) of every own file whose facts aren't stored yet (rows from before schema 8, a row
    whose audio the scan found replaced, one a caller couldn't read), online and not held, by id. A file ffprobe
    couldn't read is left out while its failed-probe mark fits (`set_facts_failed`). Downloads are never listed:
    the CDJ rule and the Make-AIFF plan look only at own files."""
    return [(i, Path(root) / rel)
            for i, root, rel in conn.execute(f"SELECT f.id, w.path, f.path {_WITHOUT_FACTS} ORDER BY f.id")]


def facts_missing(conn: sqlite3.Connection) -> int:
    """How many files `files_without_facts` lists."""
    return conn.execute(f"SELECT COUNT(*) {_WITHOUT_FACTS}").fetchone()[0]


def file_id_at(conn: sqlite3.Connection, path: str) -> int | None:
    """The id of the file row at a snapshot path (`Library/...` or an absolute path), else None. A path in no watched
    folder is ValueError."""
    folder, rel = _Folders(conn).locate(path)
    row = conn.execute("SELECT id FROM files WHERE folder = ? AND path = ?", (folder, rel)).fetchone()
    return None if row is None else row[0]


def set_sound(conn: sqlite3.Connection, file_id: int, status: str, cutoff_hz: int | None,
              source_kbps: int | None) -> None:
    """The import's second pass for one file: the quality the sound check judged; import_state `done`. A row gone
    meanwhile is left alone; a row with no song (the first pass hasn't made its own song) is ValueError, nothing
    written: a `done` row with no song would never be imported."""
    with transaction(conn):
        row = conn.execute("SELECT song FROM files WHERE id = ?", (file_id,)).fetchone()
        if row is not None and row[0] is None:
            raise ValueError(f"file {file_id} has no song yet; its sound is judged after its tags are read")
        if conn.execute("UPDATE files SET status = ?, cutoff_hz = ?, source_kbps = ?, import_state = 'done', "
                        "import_error = NULL, judge_failed = NULL WHERE id = ?",
                        (status, cutoff_hz, source_kbps, file_id)).rowcount:
            _bump(conn)


def set_unreadable(conn: sqlite3.Connection, file_id: int, reason: str) -> None:
    """A file the import couldn't read: import_state `unreadable` with the reason's words; the next import tries it
    again (import_waiting). A row gone meanwhile is left alone."""
    with transaction(conn):
        if conn.execute("UPDATE files SET import_state = 'unreadable', import_error = ? WHERE id = ?",
                        (reason, file_id)).rowcount:
            _bump(conn)


# --- a judgment that failed (issue 25) ---
# A judgment that fails is remembered as the file's key plus the tools' stamp (quality.tools_stamp), and tried again
# only when either changes.


def failure_stamp(content_key: str | None, tools: str) -> str:
    """What `files.judge_failed` holds for a judgment of this content that failed with these tools."""
    return f"{content_key or ''}|{tools}"


def record_judge_failure(conn: sqlite3.Connection, file_id: int, stamp: str) -> int:
    """Notes that judging the file failed (a failure_stamp), so the same content with the same tools is not tried
    again. Nothing the snapshot holds: no generation bump. Returns the rows written."""
    return conn.execute("UPDATE files SET judge_failed = ? WHERE id = ?", (stamp, file_id)).rowcount


def judge_failures(conn: sqlite3.Connection) -> dict[int, str]:
    """The failure_stamp of every file whose last judgment failed, by file id."""
    return dict(conn.execute("SELECT id, judge_failed FROM files WHERE judge_failed IS NOT NULL"))


def _drop_fileless_own(conn: sqlite3.Connection) -> int:
    """Deletes the own songs left with no file (their aliases go with them). Returns the songs deleted; the caller
    then drops the answers naming them (_drop_dead_decisions)."""
    return conn.execute(f"DELETE FROM songs AS s WHERE {_IS_OWN_ONLY} "
                        "AND NOT EXISTS (SELECT 1 FROM files f WHERE f.song = s.id)").rowcount


def _drop_dead_decisions(conn: sqlite3.Connection) -> int:
    """Deletes the answers naming what is gone, in the caller's transaction: a same_song answer whose own song (b)
    no longer exists (keys are never reused, so it could never be asked again), a keep_both answer whose group has
    a file row that no longer exists (the rest are another group). Returns the rows deleted."""
    n = conn.execute("DELETE FROM decisions WHERE kind = 'same_song' AND substr(b, 1, ?) = ? "
                     "AND b NOT IN (SELECT key FROM songs)", (len(OWN_PREFIX), OWN_PREFIX)).rowcount
    for (gid,) in conn.execute("SELECT a FROM decisions WHERE kind = 'keep_both'").fetchall():
        ids = _group_ids(gid, strict=False)
        if not ids or conn.execute(f"SELECT COUNT(*) FROM files WHERE id IN ({', '.join('?' * len(ids))})",
                                   tuple(ids)).fetchone()[0] < len(ids):
            n += conn.execute("DELETE FROM decisions WHERE kind = 'keep_both' AND a = ?", (gid,)).rowcount
    return n


class FolderRefused(ValueError):
    """add_watched_folder refused a folder (D11, W5): `reason` is "music" (it is in the music folder), "holds_music"
    (the music folder is in it), "watched" (it is in the watched folder `other`) or "already" (it is watched)."""

    def __init__(self, reason: str, path: str, other: str | None = None):
        super().__init__(f"{path!r} can't be watched: {reason}")
        self.reason = reason
        self.path = path
        self.other = other


def _resolved(path: str | Path) -> PurePosixPath:
    """A folder as it really is: symlinks and `..` resolved (as far as it exists; an unplugged drive's path is only
    normalised), NFC."""
    return PurePosixPath(unicodedata.normalize("NFC", os.path.realpath(path)))


def _folded(path: PurePosixPath) -> PurePosixPath:
    """For comparing folders: macOS volumes ignore case by default, so `Music` and `music` are one folder."""
    return PurePosixPath(path.as_posix().casefold())


def _nesting(watched: Sequence[tuple[int, str, str]], p: PurePosixPath) -> list[tuple[int, str, str]]:
    """D11's rules for the resolved folder `p` against the watched folders (`watched`: id, stored path, kind;
    compared resolved, ignoring case): FolderRefused when it can't be watched, else the import folders it would
    take over as (id, stored path, their path below `p`, spelled as the inner folder is)."""
    fp = _folded(p)
    rows = [(i, root, kind, _resolved(root)) for i, root, kind in watched]
    music = _folded(next(r for _, _, kind, r in rows if kind == "library").parent)
    if fp.is_relative_to(music):
        raise FolderRefused("music", str(p))
    if music.is_relative_to(fp):
        raise FolderRefused("holds_music", str(p))
    inner = []
    for i, root, _kind, r in rows:
        fr = _folded(r)
        if fp == fr:
            raise FolderRefused("already", str(p), root)
        if fp.is_relative_to(fr):
            raise FolderRefused("watched", str(p), root)
        if fr.is_relative_to(fp):
            inner.append((i, root, "/".join(r.parts[len(p.parts):])))
    return inner


def _watched_rows(conn: sqlite3.Connection) -> list[tuple[int, str, str]]:
    return conn.execute("SELECT id, path, kind FROM watched_folders ORDER BY id").fetchall()


def check_watched_folder(conn: sqlite3.Connection | None, path: Path, library: Path) -> list[str]:
    """What add_watched_folder would do with `path` (an absolute path), writing nothing: FolderRefused when it
    refuses, else the paths (as stored) of the import folders it would take over (D11). `conn` None: a library
    with no library.db yet, whose only watched folder is `library` (Library/)."""
    if not Path(path).is_absolute():
        raise ValueError(f"{str(path)!r} is not an absolute path")
    watched = _watched_rows(conn) if conn is not None else [(0, str(library), "library")]
    return [root for _, root, _ in _nesting(watched, _resolved(path))]


def add_watched_folder(conn: sqlite3.Connection, path: Path, now: datetime) -> AddedFolder:
    """Adds an import folder (an absolute path, stored resolved: _resolved). Watched folders never nest (D11),
    compared resolved and ignoring case: a folder in the music folder (Library/ is in it) or in a watched folder,
    one holding the music folder, or one already watched is FolderRefused, nothing written. One that holds import
    folders takes them over: their rows move to it with their path below it in front (song links, import_state and
    every other column kept) and their watched_folders rows go; snapshot paths are absolute, so no entry changes.
    Returns the new id and the merged folders' paths (as they were stored)."""
    if not Path(path).is_absolute():
        raise ValueError(f"{str(path)!r} is not an absolute path")
    p = _resolved(path)
    with transaction(conn):
        inner = _nesting(_watched_rows(conn), p)
        new = conn.execute("INSERT INTO watched_folders (path, kind, added) VALUES (?, 'import', ?)",
                           (str(p), now.isoformat(timespec="seconds"))).lastrowid
        for i, _, prefix in inner:  # the new folder has no rows yet: no (folder, path) collides
            conn.execute("UPDATE files SET folder = ?, path = ? || '/' || path WHERE folder = ?", (new, prefix, i))
            conn.execute("DELETE FROM watched_folders WHERE id = ?", (i,))
        _bump(conn)
    return AddedFolder(new, [root for _, root, _ in inner])


# songs of a playlist (not own) with a file in folder ?1 and none elsewhere: removing the folder leaves them none
_LOSING = (f"NOT ({_IS_OWN_ONLY}) AND EXISTS (SELECT 1 FROM files f WHERE f.song = s.id AND f.folder = ?1) "
           "AND NOT EXISTS (SELECT 1 FROM files f WHERE f.song = s.id AND f.folder != ?1)")


def _import_folder(conn: sqlite3.Connection, folder_id: int) -> None:
    row = conn.execute("SELECT kind FROM watched_folders WHERE id = ?", (folder_id,)).fetchone()
    if row is None:
        raise ValueError(f"there is no watched folder {folder_id}")
    if row[0] == "library":
        raise ValueError("the Library folder is always watched")


def _recorded_tracks(conn: sqlite3.Connection) -> tuple[bool, dict[str, tuple[str, str, int | None]]]:
    """(whether any playlist has been read and recorded, the recorded tracks by token: first artist, title, length),
    the first listing of a token in playlist order. What the playlists held at their last read, which is what the
    next plan starts from."""
    reads = conn.execute("SELECT EXISTS (SELECT 1 FROM playlist_reads)").fetchone()[0] == 1
    tracks: dict[str, tuple[str, str, int | None]] = {}
    for tok, artist, title, ms in conn.execute(
            "SELECT t.token, t.artist, t.title, t.duration_ms FROM playlist_tracks t ORDER BY t.playlist, t.position"):
        tracks.setdefault(tok, (artist, title, ms))
    return reads, tracks


def _waiting_links(conn: sqlite3.Connection, folder_id: int) -> int:
    """The playlist songs that would take a file of the folder at the next plan but have not yet (planner._resolve
    and its rule 2): an own song whose files are all in the folder, linked to a song by a "same" answer (the song
    may not be stored yet: the answer names its track token, and the track must still be in a playlist at its last
    read, unless none was recorded), else to a playlist song that identify.compare finds certain: a stored one with
    no file, or a track of the last read the plan has not stored yet (compared by name and length: the record has no
    ISRC). An own song serves one playlist song, as in the plan. Removing the folder takes the file away, so these
    download too."""
    own = conn.execute(
        f"SELECT s.key, s.artist, s.title, s.duration_ms, s.isrc FROM songs s WHERE {_IS_OWN_ONLY} AND EXISTS "
        "(SELECT 1 FROM files f WHERE f.song = s.id AND f.folder = ?1) AND NOT EXISTS "
        "(SELECT 1 FROM files f WHERE f.song = s.id AND f.folder != ?1) ORDER BY s.id", (folder_id,)).fetchall()
    if not own:
        return 0
    by_key = {key: dict(artist=a, title=t, duration_ms=ms, isrc=isrc) for key, a, t, ms, isrc in own}
    song_of = {token(service, id): song for service, id, song in conn.execute("SELECT service, id, song FROM song_ids")}
    open_songs = {song: (key, a, t, ms, isrc) for song, key, a, t, ms, isrc in conn.execute(
        f"SELECT s.id, s.key, s.artist, s.title, s.duration_ms, s.isrc FROM songs s WHERE s.in_playlists = 1 "
        f"AND NOT ({_IS_OWN}) AND NOT EXISTS (SELECT 1 FROM files f WHERE f.song = s.id) ORDER BY s.id")}
    tokens: dict[int, set[str]] = {}
    for tok, song in song_of.items():
        tokens.setdefault(song, set()).add(tok)
    reads, recorded = _recorded_tracks(conn)
    answers = conn.execute("SELECT a, b, answer FROM decisions WHERE kind = 'same_song'").fetchall()
    not_same = {(a, b) for a, b, answer in answers if answer == "not_same"}
    taken: set[str] = set()
    waiting: set[object] = set()  # a stored song's id, or the track token of one not stored yet
    for a, b, answer in answers:
        if answer == "same" and b in by_key and b not in taken:
            song = song_of.get(a)
            if song is None and reads and a not in recorded:
                continue  # the track left every playlist: nothing is downloaded for it
            if song is None or song in open_songs:
                taken.add(b)
                waiting.add(a if song is None else song)

    def match(artist: str, title: str, ms: int | None, isrc: str | None, rejects: Collection[str]) -> str | None:
        for b, e in by_key.items():
            if (b not in taken and not any((a, b) in not_same for a in rejects)
                    and (m := compare(artist, title, ms, isrc, e)) is not None and m[0] == "certain"):
                return b
        return None

    for song, (_, artist, title, ms, isrc) in open_songs.items():
        if song not in waiting and (b := match(artist, title, ms, isrc, tokens.get(song, ()))) is not None:
            taken.add(b)
            waiting.add(song)
    for tok, (artist, title, ms) in recorded.items():  # tracks the plan has not stored yet, in playlist order
        if tok not in song_of and tok not in waiting and (b := match(artist, title, ms, None, (tok,))) is not None:
            taken.add(b)
            waiting.add(tok)
    return len(waiting)


def _removal_counts(conn: sqlite3.Connection, folder_id: int) -> RemovalCounts:
    files = conn.execute("SELECT COUNT(*) FROM files WHERE folder = ?", (folder_id,)).fetchone()[0]
    redownload = conn.execute(f"SELECT COUNT(*) FROM songs s WHERE s.in_playlists = 1 AND {_LOSING}",
                              (folder_id,)).fetchone()[0]
    return RemovalCounts(files, redownload + _waiting_links(conn, folder_id))


def removal_counts(conn: sqlite3.Connection, folder_id: int) -> RemovalCounts:
    """What removing an import folder would take away (W4): its file rows, and the playlist songs that download
    again at the next sync: those whose only file is there, and those waiting to take a file there (a "same song"
    answer, a certain match the next plan links: _waiting_links). The Library folder or an unknown id is ValueError."""
    _import_folder(conn, folder_id)
    return _removal_counts(conn, folder_id)


def _unlink_own_keys(conn: sqlite3.Connection, folder_id: int) -> None:
    """A playlist song that got its file by a link to an own song keeps that song's `local:<n>` key (its track token
    is an alias). Losing the file here, it goes back to its first alias as its key, as if it had never been linked:
    no `local:` key reaches a view, the next plan finds the song by its token. The own key's answers go with it
    (_drop_dead_decisions, after). A song with no alias keeps its key."""
    for song, key in conn.execute(f"SELECT s.id, s.key FROM songs s WHERE s.in_playlists = 1 AND {_IS_OWN} "
                                  f"AND {_LOSING}", (folder_id,)).fetchall():
        alias = conn.execute("SELECT service, id FROM song_ids WHERE song = ? AND NOT (service = ? AND id = ?) "
                             "ORDER BY rowid LIMIT 1", (song, *split_token(key))).fetchone()
        if alias is not None:
            conn.execute("DELETE FROM song_ids WHERE song = ? AND service = ? AND id = ?", (song, *split_token(key)))
            conn.execute("UPDATE songs SET key = ? WHERE id = ?", (token(*alias), song))
            named = conn.execute("SELECT artist, title FROM playlist_tracks WHERE token = ? ORDER BY playlist, position "
                                 "LIMIT 1", (token(*alias),)).fetchone()
            if named is not None:  # the playlist's name again, not the file's tags it took over
                conn.execute("UPDATE songs SET artist = ?, title = ? WHERE id = ?", (*named, song))


def remove_watched_folder(conn: sqlite3.Connection, folder_id: int, today: date) -> RemovalCounts:
    """Stops watching an import folder (D12), in one transaction; its files stay where they are. Its file rows go;
    every playlist song left with no file gets file_gone today (rule 2 downloads it again if it is still wanted; one
    linked to an own song gets its playlist key back, _unlink_own_keys);
    own songs left with no file go (a parked upgrade's file stays in Upgrades ready/), with the answers naming
    them and the keep_both answers of groups with one of its files (_drop_dead_decisions). The Library folder or an unknown id is
    ValueError. Returns removal_counts as they were."""
    with transaction(conn):
        _import_folder(conn, folder_id)
        counts = _removal_counts(conn, folder_id)
        _unlink_own_keys(conn, folder_id)
        conn.execute(f"UPDATE songs AS s SET file_gone = ?2 WHERE {_LOSING}", (folder_id, str(today)))
        conn.execute("DELETE FROM files WHERE folder = ?", (folder_id,))
        conn.execute("DELETE FROM watched_folders WHERE id = ?", (folder_id,))
        _drop_fileless_own(conn)
        _drop_dead_decisions(conn)
        _bump(conn)
    return counts


DECISIONS = {"same_song": frozenset({"same", "not_same"}), "keep_both": frozenset({"keep"})}


def set_decision(conn: sqlite3.Connection, kind: str, a: str, b: str, answer: str, now: datetime) -> None:
    """Records (or replaces) the answer to a To-do question: `same_song` (a = the playlist song's key or track
    token, b = the own song's key; same | not_same) or `keep_both` (a = the duplicate group id, b = ''; keep). Any
    other kind, answer or a keep_both with a `b` is ValueError."""
    if answer not in DECISIONS.get(kind, ()):
        raise ValueError(f"{answer!r} is not an answer to a {kind!r} question")
    if kind == "keep_both" and (b != "" or not _group_ids(a)):
        raise ValueError(f"a keep_both answer names one duplicate group: {a!r}, {b!r}")
    with transaction(conn):
        conn.execute("INSERT OR REPLACE INTO decisions (kind, a, b, answer, at) VALUES (?, ?, ?, ?, ?)",
                     (kind, a, b, answer, now.isoformat(timespec="seconds")))
        _bump(conn)


def group_ids(gid: str) -> set[int]:
    """The file ids a duplicate group's id names (models.group_id); a malformed id is ValueError."""
    return _group_ids(gid)


def _group_ids(gid: str, *, strict: bool = True) -> set[int]:
    """The file ids of a group id; a malformed id is ValueError (`strict`) or no ids."""
    parts = gid[len("dup:"):].split("-") if gid.startswith("dup:") else []
    if not parts or not all(p.isdigit() for p in parts):
        if strict:
            raise ValueError(f"{gid!r} is not a duplicate group")
        return set()
    return {int(p) for p in parts}


def duplicate_groups(conn: sqlite3.Connection) -> list[DuplicateGroup]:
    """Files with the same audio (I5): rows sharing a content key, online, not held, not missing and not ambiguous (a
    moved file's old row, whose file isn't at its path), two or more per group, minus the groups answered keep_both.
    Covers copies (§6.3) and new files with one key. Sorted by their first file id."""
    by_key: dict[str, list[int]] = {}
    for key, i in conn.execute(
            "SELECT content_key, id FROM files WHERE online = 1 AND held = 0 AND missing_since IS NULL "
            "AND ambiguous IS NULL "
            "AND content_key IS NOT NULL ORDER BY id"):
        by_key.setdefault(key, []).append(i)
    kept = set(decisions(conn)["keep_both"])
    groups = [DuplicateGroup(group_id(ids), "same_audio", tuple(ids)) for ids in by_key.values() if len(ids) > 1]
    return sorted((g for g in groups if g.id not in kept), key=lambda g: g.file_ids[0])


def file_songs(conn: sqlite3.Connection, ids: Collection[int]) -> dict[int, str]:
    """File id -> the key of the song it is linked to, for the ids that have one (no file is read)."""
    ids = sorted(ids)
    out: dict[int, str] = {}
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        out.update(conn.execute(
            f"SELECT f.id, s.key FROM files f JOIN songs s ON s.id = f.song WHERE f.id IN ({', '.join('?' * len(part))})",
            part))
    return out


def files_of_song(conn: sqlite3.Connection, key: str, path: str | None) -> set[int]:
    """The ids of the files that are the song `key`'s or sit at `path` (a snapshot path; None: the song has no file)."""
    ids = {i for (i,) in conn.execute("SELECT f.id FROM files f JOIN songs s ON s.id = f.song WHERE s.key = ?", (key,))}
    if path and (at := _Folders(conn).find(path)) is not None:
        ids.update(i for (i,) in conn.execute("SELECT id FROM files WHERE folder = ? AND path = ?", at))
    return ids


def group_files(conn: sqlite3.Connection, gid: str) -> list[DupFile]:
    """The files of a duplicate group as the question shows them, by id; ids whose row is gone are left out. A
    malformed id is ValueError."""
    ids = sorted(_group_ids(gid))
    folders = _Folders(conn)
    rows = conn.execute(
        "SELECT f.id, s.key, f.folder, f.path, f.status, f.cutoff_hz, f.source_format, f.online, s.in_playlists, "
        "f.held = 0 AND f.missing_since IS NULL AND f.ambiguous IS NULL, "
        "f.import_state "
        f"FROM files f LEFT JOIN songs s ON s.id = f.song WHERE f.id IN ({', '.join('?' * len(ids))}) ORDER BY f.id",
        ids)
    return [DupFile(i, key, folders.path(folder, rel), status, cutoff, fmt, bool(online), bool(in_playlists),
                    bool(usable), sound_judged(import_state))
            for i, key, folder, rel, status, cutoff, fmt, online, in_playlists, usable, import_state in rows]


# --- the AIFF batches (plan rekordbox stage B §1.7): Same track / Convert runs over a list of tracks ---

AIFF_KINDS = frozenset({"upgrade", "convert", "mixed"})
AIFF_STARTED_BY = frozenset({"user", "upgrade_all", "make_aiff", "cdj_all", "auto_upgrade", "download_again"})
AIFF_ACTIONS = frozenset({"same_track", "convert", "rename", "place"})
AIFF_ITEM_STATES = ("planned", "done", "skipped", "failed", "undone")
AIFF_BATCH_STATES = frozenset({"running", "stopped", "done"})
AIFF_STOP_REASONS = frozenset({"stop", "rekordbox_open", "busy", "crash"})
_AIFF_COLUMNS = ("id", "kind", "started_by", "scope", "started", "ended", "state", "stop_reason", "backup", "via")


def _one_of(value, allowed, what: str):
    if value not in allowed:
        raise ValueError(f"{value!r} is not a {what}")
    return value


def start_aiff_batch(conn: sqlite3.Connection, kind: str, started_by: str, scope: str | None,
                     items: Sequence[tuple[str, str]], now: datetime, via: str = "window") -> int:
    """Records an AIFF batch and every item it plans, in one transaction, before anything runs: `items` are
    (song key, action) pairs, each `planned`, `seq` its position. `via` is where it started (`window` | `terminal`).
    An unknown kind, starter, place or action is a ValueError (nothing written). The batch starts `running`. Returns
    its id."""
    _one_of(kind, AIFF_KINDS, "kind of AIFF batch")
    _one_of(started_by, AIFF_STARTED_BY, "way to start an AIFF batch")
    _one_of(via, VIA, "place a batch starts")
    for _, action in items:
        _one_of(action, AIFF_ACTIONS, "kind of AIFF action")
    with transaction(conn):
        batch_id = conn.execute("INSERT INTO aiff_batches (kind, started_by, scope, started, state, via) "
                                "VALUES (?, ?, ?, ?, 'running', ?)",
                                (kind, started_by, scope, now.isoformat(timespec="seconds"), via)).lastrowid
        conn.executemany("INSERT INTO aiff_items (batch, seq, track, action, state) VALUES (?, ?, ?, ?, 'planned')",
                         [(batch_id, seq, track, action) for seq, (track, action) in enumerate(items)])
    return batch_id


def _aiff_counts(conn: sqlite3.Connection, batch_id: int) -> dict[str, int]:
    counts = dict.fromkeys(AIFF_ITEM_STATES, 0)
    counts.update(conn.execute("SELECT state, COUNT(*) FROM aiff_items WHERE batch = ? GROUP BY state", (batch_id,)))
    return counts


def _aiff_row(conn: sqlite3.Connection, row: tuple, items: bool) -> AiffBatchRow:
    fields = dict(zip(_AIFF_COLUMNS, row))
    found = ()
    if items:
        found = tuple(AiffItemRow(seq=seq, track=track, action=action, state=state, reason=reason,
                                  result=None if result is None else json.loads(result))
                      for seq, track, action, state, reason, result in conn.execute(
                          "SELECT seq, track, action, state, reason, result FROM aiff_items WHERE batch = ? "
                          "ORDER BY seq", (fields["id"],)))
    return AiffBatchRow(**fields, counts=_aiff_counts(conn, fields["id"]), items=found)


def aiff_batch(conn: sqlite3.Connection, batch_id: int) -> AiffBatchRow | None:
    """One AIFF batch with its items in `seq` order; None when there is no such batch."""
    row = conn.execute(f"SELECT {', '.join(_AIFF_COLUMNS)} FROM aiff_batches WHERE id = ?", (batch_id,)).fetchone()
    return None if row is None else _aiff_row(conn, row, True)


def aiff_batches(conn: sqlite3.Connection, limit: int = 20) -> tuple[list[AiffBatchRow], int]:
    """The newest `limit` AIFF batches, newest first, with their counts (no items), plus how many there are in all."""
    rows = conn.execute(f"SELECT {', '.join(_AIFF_COLUMNS)} FROM aiff_batches ORDER BY id DESC LIMIT ?",
                        (limit,)).fetchall()
    return ([_aiff_row(conn, r, False) for r in rows],
            conn.execute("SELECT COUNT(*) FROM aiff_batches").fetchone()[0])


def aiff_backups_in_use(conn: sqlite3.Connection) -> set[str]:
    """The rekordbox backups of the AIFF batches not yet `done` (`running` or `stopped`): kept by the prune."""
    return {b for (b,) in conn.execute("SELECT backup FROM aiff_batches WHERE state != 'done' AND backup IS NOT NULL")}


def running_aiff_batches(conn: sqlite3.Connection) -> list[int]:
    """The AIFF batches still `running`: after a crash nothing runs them (batches.recover stops them)."""
    return [i for (i,) in conn.execute("SELECT id FROM aiff_batches WHERE state = 'running' ORDER BY id")]


def unfinished_aiff_batches(conn: sqlite3.Connection) -> list[int]:
    """The AIFF batches not `done` (`running` or `stopped`), oldest first."""
    return [i for (i,) in conn.execute("SELECT id FROM aiff_batches WHERE state != 'done' ORDER BY id")]


def aiff_item_of(conn: sqlite3.Connection, track: str, batch: int | None = None) -> tuple[int, int] | None:
    """(batch, seq) of the newest `done` AIFF item of the song `track` (of `batch` when given): the item an undo
    marks `undone`. None when no batch did that song."""
    row = conn.execute("SELECT batch, seq FROM aiff_items WHERE track = ? AND state = 'done' "
                       "AND (? IS NULL OR batch = ?) ORDER BY batch DESC, seq DESC LIMIT 1",
                       (track, batch, batch)).fetchone()
    return None if row is None else (row[0], row[1])


def _set_aiff_item(conn: sqlite3.Connection, batch: int, seq: int, state: str, reason: str | None,
                   result: object | None) -> None:
    """set_aiff_item's body, inside the caller's transaction (also end_step's)."""
    _one_of(state, AIFF_ITEM_STATES, "state of an AIFF item")
    changed = conn.execute("UPDATE aiff_items SET state = ?, reason = ?, result = ? WHERE batch = ? AND seq = ?",
                           (state, reason, None if result is None else _dumps(result), batch, seq)).rowcount
    if not changed:
        raise ValueError(f"there is no item {seq} in AIFF batch {batch}")


def set_aiff_item(conn: sqlite3.Connection, batch: int, seq: int, state: str, reason: str | None = None,
                  result: object | None = None) -> None:
    """An item's new state with its reason (a skip reason, or the failure's words) and result (anything JSON can
    hold). A batch or item that isn't there, or an unknown state, is a ValueError (nothing written)."""
    with transaction(conn):
        _set_aiff_item(conn, batch, seq, state, reason, result)


def set_aiff_batch(conn: sqlite3.Connection, batch_id: int, *, state: str, stop_reason: str | None = None,
                   backup: str | None = None, ended: datetime | None = None) -> None:
    """A batch's state (`stop_reason` replaced with what is given: None clears it). `backup` is kept when None is
    given (the first rekordbox write names it once); `ended` is stored when given. A batch that isn't there is a
    ValueError."""
    _one_of(state, AIFF_BATCH_STATES, "state of an AIFF batch")
    if stop_reason is not None:
        _one_of(stop_reason, AIFF_STOP_REASONS, "reason a batch stopped")
    with transaction(conn):
        changed = conn.execute(
            "UPDATE aiff_batches SET state = ?, stop_reason = ?, backup = COALESCE(?, backup), "
            "ended = COALESCE(?, ended) WHERE id = ?",
            (state, stop_reason, backup, None if ended is None else ended.isoformat(timespec="seconds"),
             batch_id)).rowcount
        if not changed:
            raise ValueError(f"there is no AIFF batch {batch_id}")


# --- the file journal (plan library stage 4, I6, I7): moves of single files, past the entry view ---

_BY_OP_ID = "DELETE FROM pending WHERE json_extract(op, '$.op_id') = ?"
FILE_OPS = frozenset({"tidy_move", "supersede"})


def add_pending(conn: sqlite3.Connection, op: dict) -> str:
    """Journals a file step before it starts (library.move_files): the op gets an `op_id` (uuid4 hex) unless it has
    one, and is stored as a pending row. Returns the op id. A file a pending step names is `library.StepPending`,
    nothing written."""
    op_id = op.setdefault("op_id", uuid.uuid4().hex)
    with transaction(conn):
        _refuse_pending(conn, op)
        conn.execute("INSERT INTO pending (op) VALUES (?)", (_dumps(op),))
        _bump(conn)
    return op_id


def drop_pending(conn: sqlite3.Connection, op_id: str) -> int:
    """Drops a journaled step that did nothing (undone, or never started). Returns the generation after it."""
    with transaction(conn):
        if conn.execute(_BY_OP_ID, (op_id,)).rowcount:
            return _bump(conn)
        return _generation(conn)


# --- run_op's journal (issue 25): a step that changes songs together with their files, past the entry view ---

STEP = "step"  # the pending kind of a library.run_op step


def step_entries(op: dict) -> dict[str, dict]:
    """The entries a run_op step writes, by song key: `entry` under `track_id` (when given), then `entries`."""
    out = {} if op.get("entry") is None else {op["track_id"]: op["entry"]}
    out.update(op.get("entries") or {})
    return out


def _refuse_pending(conn: sqlite3.Connection, op: dict) -> None:
    """library.StepPending when `op` is about a song or names a file that a pending step already does: the one place
    every file change passes before it starts."""
    songs, names = disk.step_songs(op), {fold(p) for p in disk.op_paths(op)}
    for other in map(json.loads, _pending(conn)):
        if songs & disk.step_songs(other) or names & {fold(p) for p in disk.op_paths(other)}:
            raise disk.StepPending()


def journal_step(conn: sqlite3.Connection, op: dict, generation: int | None) -> int:
    """Journals a run_op step before its first rename (the op gets an `op_id`, uuid4 hex, unless it has one).
    `generation`: that of the caller's snapshot, which the step's entries come from; when it isn't the stored one
    the step is refused (StateError STALE) and nothing is written, as a save of that snapshot is refused. A song or
    file a pending step names is `library.StepPending`. Returns the new generation."""
    op.setdefault("op_id", uuid.uuid4().hex)
    with transaction(conn):
        if generation != _generation(conn):
            raise disk.StateError(STALE)
        _refuse_pending(conn, op)
        conn.execute("INSERT INTO pending (op) VALUES (?)", (_dumps(op),))
        return _bump(conn)


def finish_step(conn: sqlite3.Connection, op: dict, *, library: Path, facts: Facts, now: datetime,
                rekeyed: Collection[str] = ()) -> int:
    """A journaled run_op step that happened on disk, written in one transaction with the end of its journal entry:
    its entries (step_entries) as end_step writes them. Returns the new generation."""
    return end_step(conn, op["op_id"], step_entries(op), library=library, facts=facts, now=now, rekeyed=rekeyed)


def end_step(conn: sqlite3.Connection, op_id: str, tracks: Mapping[str, dict], *, library: Path, facts: Facts,
             now: datetime, rekeyed: Collection[str] = (), item: tuple[int, int, object] | None = None,
             app_placed: Collection[str] = (), audio: Mapping[str, FileAudio] | None = None,
             placed_by: Mapping[str, str] | None = None, missing: Mapping[str, dict] | None = None,
             last: Callable[[], None] | None = None) -> int:
    """The end of a journaled step (run_op's, the upgrade swap's and its undo's), in one transaction: `tracks`
    (song key -> entry; none for a step that changed no entry) as save writes them, but only those songs and their
    file rows (a new song is inserted; `rekeyed` as in save); the pending row `op_id` goes. A file a song outside
    the step keeps is StateError (SHARED), a path in no watched folder ValueError; either leaves every row as it
    was. Returns the new generation.

    `last` is run as the transaction's last action, once the records are accepted (nothing refuses them after it): the
    step's file removal (run_op's parked version). If it raises, nothing is written.

    `item` = (AIFF batch, seq, result): the batch's item becomes `done` with that result in the same transaction, so
    a crash never leaves a finished step beside a `planned` item (Resume would skip it as having no upgrade); an item
    that isn't there is a ValueError and nothing is written. The files at `app_placed` (entry paths) become
    Discjockey's (`placed_by = 'app'`): a file the step made and named itself (stage B's Same track for a file that
    isn't AIFF). `audio` (entry path -> FileAudio) stores the facts of the file at that path in the same transaction
    (stage D's Convert: the new AIFF's, or the old file's after its undo; the rows' facts were cleared with their
    content key). `placed_by` (entry path -> 'app' | 'user' | 'import') gives the file at that path its `placed_by`
    back (a Convert's undo: the user's own file is the user's again). `missing` (entry path -> `file_facts_of`'s dict
    plus `since`) makes the row at that path a missing one again (issue 43: the undo of a placement for a missing
    file): its first `missing_since` and its size, mtime and content key as they were, which a save of a path
    nothing is at clears."""
    stamp = now.isoformat(timespec="seconds")
    tracks = dict(tracks)
    with transaction(conn):
        sync_library_path(conn, library)
        folders = _Folders(conn)
        ids, _ = _save_songs(conn, tracks, _songs(conn), _aliases(conn))
        _save_files(conn, tracks, ids, [], folders, facts, stamp, rekeyed, part=True)
        _drop_dead_decisions(conn)
        for path in app_placed:
            conn.execute("UPDATE files SET placed_by = 'app' WHERE folder = ? AND path = ?", folders.locate(path))
        for path, who in (placed_by or {}).items():
            conn.execute("UPDATE files SET placed_by = ? WHERE folder = ? AND path = ?", (who, *folders.locate(path)))
        for path, m in (missing or {}).items():
            conn.execute("UPDATE files SET missing_since = ?, size = ?, mtime_ns = ?, content_key = ? "
                         "WHERE folder = ? AND path = ?",
                         (m["since"], m.get("size"), m.get("mtime_ns"), m.get("content_key"), *folders.locate(path)))
        for path, file_audio in (audio or {}).items():
            file_id = conn.execute("SELECT id FROM files WHERE folder = ? AND path = ?", folders.locate(path)).fetchone()
            if file_id is not None:
                set_file_facts(conn, file_id[0], file_audio)
        conn.execute(_BY_OP_ID, (op_id,))
        if item is not None:
            _set_aiff_item(conn, item[0], item[1], "done", None, item[2])
        generation = _bump(conn)
        if last is not None:
            last()
        return generation


def replace_pending(conn: sqlite3.Connection, op: dict) -> int:
    """A journaled step's row rewritten as `op` (matched by its `op_id`): a mark the step makes midway (the upgrade
    swap's `backed_up`, a backup name it had to choose again). A row that is gone is journaled again, so the step
    is never unjournaled while it runs. Returns the new generation."""
    row = _dumps(op)
    with transaction(conn):
        if not conn.execute("UPDATE pending SET op = ? WHERE json_extract(op, '$.op_id') = ?",
                            (row, op["op_id"])).rowcount:
            conn.execute("INSERT INTO pending (op) VALUES (?)", (row,))
        return _bump(conn)


def _supersede(conn: sqlite3.Connection, file_id: int, heir: int | None) -> None:
    """A file moved to Superseded/ (D10): its row goes. With an `heir` (a file row of an own song), the moved row's
    song takes the heir's file and the heir's own song goes (with the other own songs left with no file, after).
    A row gone already is left alone; an heir that isn't a file of an own song is ValueError."""
    row = conn.execute("SELECT song FROM files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        return
    conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
    if heir is None or row[0] is None:
        return
    h = conn.execute("SELECT s.key FROM files f LEFT JOIN songs s ON s.id = f.song WHERE f.id = ?", (heir,)).fetchone()
    if h is None or (h[0] is not None and not is_own(h[0])):
        raise ValueError(f"file {heir} can't take over: it isn't a file of a song of the user's own")
    conn.execute("UPDATE files SET song = ? WHERE id = ?", (row[0], heir))


def finish_file_op(conn: sqlite3.Connection, op: dict) -> None:
    """A journaled file step that happened on disk, written in one transaction with the end of its journal entry:
    `tidy_move` finishes the move `op["ref"]` (as finish_move), `supersede` drops the file row `op["ref"]` (heir
    rule: `op["heir"]`, _supersede); own songs left with no file go; the pending row `op["op_id"]` goes. Any
    failure leaves the rows and the pending row as they were; an unknown `do` is ValueError."""
    if op.get("do") not in FILE_OPS:
        raise ValueError(f"{op.get('do')!r} is not a file step")
    with transaction(conn):
        if op["do"] == "tidy_move":
            _finish_move(conn, op["ref"])
        else:
            _supersede(conn, op["ref"], op.get("heir"))
        _drop_fileless_own(conn)
        _drop_dead_decisions(conn)
        conn.execute(_BY_OP_ID, (op["op_id"],))
        _bump(conn)


def decisions(conn: sqlite3.Connection) -> dict:
    """The answers To-do's questions got, for the snapshot: {"same_song": [[a, b, answer], ...], "keep_both":
    [group id, ...]}, each sorted."""
    out: dict = {"same_song": [], "keep_both": []}
    for kind, a, b, answer in conn.execute("SELECT kind, a, b, answer FROM decisions ORDER BY kind, a, b"):
        if kind == "same_song":
            out["same_song"].append([a, b, answer])
        else:
            out["keep_both"].append(a)
    return out


# --- stage 5: what the hub shows beside the library (plan library stage 5, D1, D2, D15, I1, I2) ---
# The playlists' reads are the stored read now (issue 39 phase 2, `store_read` / `load_read`): the Sync plan is worked
# out from them, the Playlists page shows them. None of it is library state: the snapshot never holds it and no write
# here bumps the generation, so a read, a Favourite or a crate switch never makes a prepared step stale (STALE). The writers take no library lock
# (D15: they run while a sync or an import does); a write transaction of another connection makes them wait out the
# busy timeout (connect), after which they raise sqlite3.OperationalError and nothing of theirs was written.

def _stamp(moment: datetime) -> str:
    """A time as the `reads` / `playlist_reads` start columns keep it: UTC ISO with microseconds, so strings of one
    format compare as the times do, also across a clock change (a naive local time is read as local, `fold` honoured)."""
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


_T = TypeVar("_T")


def _rebuild(cls: type[_T], data: Mapping[str, object]) -> _T:
    """A dataclass from stored JSON: the keys it has today; a key added or dropped since the row was stored does not
    break the load (defaults fill the rest)."""
    names = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    return cls(**{k: v for k, v in data.items() if k in names})  # type: ignore[call-arg]


@contextmanager
def read_snapshot(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One read transaction: every statement inside sees the database as it was at the first, whatever another
    process stores meanwhile. Inside one already, it joins it."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")


def read_label(number: int) -> str:
    """The name of stored read `number` that the window and the command line show: `read:<n>`."""
    return f"read:{number}"


def read_number(label: str) -> int:
    """The number in a `read:<n>` name; ValueError for anything else."""
    prefix, _, digits = label.partition(":")
    if prefix != "read" or not digits.isdecimal() or not digits.isascii():
        raise ValueError(f"{label!r} is not a read id (read:<n>)")
    return int(digits)


def _stored_link(t: SourceTrack) -> str | None:
    """The track's page as stored. A link that carries a private track's secret is not stored (None: `SourceTrack`
    derives the player page from the id when loaded, which is what `public_link` shows)."""
    return t.link if t.link == t.public_link() else None


def _newest_sync_id(conn: sqlite3.Connection) -> int | None:
    """The id of the newest sync read that has lines, else of the newest sync read at all, else None."""
    row = conn.execute("SELECT COALESCE((SELECT MAX(id) FROM reads WHERE kind = 'sync' AND lines IS NOT NULL), "
                       "(SELECT MAX(id) FROM reads WHERE kind = 'sync'))").fetchone()
    return row[0]


def store_read(conn: sqlite3.Connection, read: StoredRead, keep: Collection[str] | None,
               *, now: datetime | None = None) -> int:
    """Stores one playlists read (D21, D22), in one transaction, and returns its id (`read_label`). It takes no library
    lock and bumps no generation (see the section's header). `now` is when it is stored (the real clock when None).
    - A sync read that started before the newest stored sync read (a slow read that finished after a newer one)
      stores nothing and returns the id of the newest sync read that has lines.
    - Otherwise it inserts its `reads` row and replaces the record (row and tracks) of each playlist it fetched,
      unless the stored record was made by a read that started later (a check read of one playlist and a sync read
      can interleave).
    - `keep` (a sync read's): records and infos of refs not in it are dropped, with the tracks. A check read passes
      None: it never prunes (its ref is a pasted link, not in playlists.txt yet).
    - `reads` rows older than the newest good sync read that no record names are pruned.
    Every column is written from named fields: a track's own link with its secret token, its `secret_token` and its
    record label never reach library.db (`_stored_link`). A private set's token is part of its ref (the record's
    identity, as in playlists.txt) and is stored with it."""
    started = _stamp(read.started)
    stored = (now or datetime.now()).isoformat(timespec="seconds")
    with transaction(conn):
        newest = conn.execute("SELECT MAX(started) FROM reads WHERE kind = 'sync'").fetchone()[0]
        if read.kind == "sync" and newest is not None and started < newest:
            return _newest_sync_id(conn)
        refs = [fp.line.ref for fp in read.fetched]
        read_id = conn.execute(
            "INSERT INTO reads (kind, started, stored, problem, problem_service, message, lines, unread, read_refs) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (read.kind, started, stored, read.problem, read.problem_service, read.message,
             None if read.lines is None else json.dumps([asdict(line) for line in read.lines]),
             json.dumps(read.unread) if read.lines is not None else None,
             json.dumps(refs) if read.lines is not None or read.kind == "check" else None)).lastrowid
        for fp in read.fetched:
            ref = fp.line.ref
            old = conn.execute("SELECT started FROM playlist_reads WHERE playlist = ?", (ref,)).fetchone()
            if old is not None and old[0] is not None and old[0] > started:
                continue
            conn.execute("DELETE FROM playlist_reads WHERE playlist = ?", (ref,))  # its tracks go with it (CASCADE)
            conn.execute("INSERT INTO playlist_reads (playlist, service, read_at, read_id, started) "
                         "VALUES (?, ?, ?, ?, ?)", (ref, fp.line.service, stored, read_id, started))
            conn.executemany(
                "INSERT INTO playlist_tracks (playlist, position, token, artist, title, duration_ms, id, artists, "
                "album, image_url, isrc, link, streamable, account_only, service) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(ref, i, t.key, t.first_artist, t.title, t.duration_ms or None, t.id, json.dumps(list(t.artists)),
                  t.album, t.image_url, t.isrc, _stored_link(t), int(t.streamable), int(t.account_only), t.service)
                 for i, t in enumerate(fp.tracks, start=1)])
        if keep is not None:
            wanted = set(keep)
            for table in ("playlist_reads", "playlist_infos"):
                conn.executemany(f"DELETE FROM {table} WHERE playlist = ?",
                                 [(ref,) for (ref,) in conn.execute(f"SELECT playlist FROM {table}")
                                  if ref not in wanted])
        newest_good = conn.execute("SELECT MAX(id) FROM reads WHERE kind = 'sync' AND lines IS NOT NULL").fetchone()[0]
        if newest_good is not None:
            conn.execute("DELETE FROM reads WHERE id < ? AND id NOT IN "
                         "(SELECT read_id FROM playlist_reads WHERE read_id IS NOT NULL)", (newest_good,))
    return read_id


def store_infos(conn: sqlite3.Connection, infos: Mapping[str, PlaylistInfo], at: datetime,
                drop: Collection[str] = ()) -> None:
    """Keeps the playlists' names, owners and covers (`infos`: ref -> PlaylistInfo) as read at `at`, in one
    transaction: a ref's info is replaced, the others stay, except the refs in `drop` (playlists the service now says
    it can't show): theirs go. Not tied to a read: an info exists without tracks."""
    stamp = at.isoformat(timespec="seconds")
    with transaction(conn):
        conn.executemany("DELETE FROM playlist_infos WHERE playlist = ?", [(ref,) for ref in drop])
        conn.executemany(
            "INSERT INTO playlist_infos (playlist, info, at) VALUES (?, ?, ?) "
            "ON CONFLICT (playlist) DO UPDATE SET info = excluded.info, at = excluded.at",
            [(ref, json.dumps(asdict(info)), stamp) for ref, info in infos.items()])


def current_read_id(conn: sqlite3.Connection) -> int | None:
    """The newest stored read's id, of any kind (a check read may replace a record a plan reads); None before any."""
    return conn.execute("SELECT MAX(id) FROM reads").fetchone()[0]


def read_head(conn: sqlite3.Connection) -> ReadHead | None:
    """The newest reads at a glance, in one query on `reads` (no track is rebuilt); None when none was stored. The
    problem, its service and the words are the newest sync read's, failed or not: a first read that failed (no good
    one yet) shows its problem too. `lines` are the good read's (folder, ref) pairs."""
    row = conn.execute(
        "SELECT (SELECT MAX(id) FROM reads), g.id, g.stored, g.lines, n.problem, n.problem_service, n.message "
        "FROM (SELECT 1) LEFT JOIN (SELECT id, stored, lines FROM reads WHERE kind = 'sync' AND lines IS NOT NULL "
        "ORDER BY id DESC LIMIT 1) g ON 1 LEFT JOIN (SELECT problem, problem_service, message FROM reads "
        "WHERE kind = 'sync' ORDER BY id DESC LIMIT 1) n ON 1").fetchone()
    if row[0] is None:
        return None
    current, sync_id, stored, lines, problem, service, message = row
    pairs = None if lines is None else tuple((ln.folder, ln.ref) for ln in
                                            (_rebuild(PlaylistLine, line) for line in json.loads(lines)))
    return ReadHead(current, sync_id, None if stored is None else datetime.fromisoformat(stored), problem, service,
                    message or "", pairs)


def stored_tracks(conn: sqlite3.Connection) -> dict[str, tuple[SourceTrack, ...]]:
    """Every stored record's tracks by playlist ref, check reads included, as `SourceTrack`s in playlist order. One
    query, so a record being replaced meanwhile is read whole. A record whose rows lack the planner's facts (written
    before schema 12) is left out: it cannot be rebuilt until it is read again."""
    tracks: dict[str, list[SourceTrack]] = {}
    complete: dict[str, bool] = {}
    for ref, position, id, title, artists, album, image, ms, isrc, service, link, streamable, account_only in \
            conn.execute("SELECT r.playlist, t.position, t.id, t.title, t.artists, t.album, t.image_url, "
                         "t.duration_ms, t.isrc, t.service, t.link, t.streamable, t.account_only "
                         "FROM playlist_reads r LEFT JOIN playlist_tracks t ON t.playlist = r.playlist "
                         "ORDER BY r.playlist, t.position"):
        tracks.setdefault(ref, [])
        complete.setdefault(ref, True)
        if position is None:  # a playlist read empty has no track rows
            continue
        if id is None:
            complete[ref] = False
            continue
        tracks[ref].append(SourceTrack(id, title, tuple(json.loads(artists)), album, image, ms or 0, isrc, service,
                                       link, bool(streamable), bool(account_only)))
    return {ref: tuple(found) for ref, found in tracks.items() if complete[ref]}


def stored_infos(conn: sqlite3.Connection) -> dict[str, PlaylistInfo]:
    """Every stored playlist info by ref."""
    return {ref: _rebuild(PlaylistInfo, json.loads(info))
            for ref, info in conn.execute("SELECT playlist, info FROM playlist_infos")}


def load_read(conn: sqlite3.Connection) -> LoadedRead | None:
    """The newest good sync read, rebuilt whole enough to plan from with no new read (`run.prepared_from_read`); None
    when there is none (`read_head(conn).sync_id` is None). `fetched` follows the read's own order and holds the
    records as they are now (a check read may have replaced one); a playlist the read fetched whose stored tracks
    cannot be rebuilt (written before schema 12) or are gone is named in `unread` instead, so the plan treats it as a
    playlist not read this time. The problem is the newest sync read's: a failed read keeps the last good tracks."""
    with read_snapshot(conn):  # the head, the row, the records and the infos are one read, whatever is stored meanwhile
        return _load_read(conn)


def _load_read(conn: sqlite3.Connection) -> LoadedRead | None:
    head = read_head(conn)
    if head is None or head.sync_id is None:
        return None
    row = conn.execute("SELECT lines, unread, read_refs FROM reads WHERE id = ?", (head.sync_id,)).fetchone()
    if row is None:
        return None
    lines_json, unread_json, refs_json = row
    lines = [_rebuild(PlaylistLine, line) for line in json.loads(lines_json)]
    by_ref = {line.ref: line for line in lines}
    checked, infos = stored_tracks(conn), stored_infos(conn)
    unread: list[str] = json.loads(unread_json)
    fetched: list[FetchedPlaylist] = []
    for ref in json.loads(refs_json):
        if ref in checked:
            fetched.append(FetchedPlaylist(by_ref[ref], list(checked[ref]), [], infos.get(ref)))
        elif ref not in unread:
            unread.append(ref)
    return LoadedRead(head.sync_id, lines, fetched, unread, head.read_at, head.problem, head.problem_service,
                      head.message, checked, infos)


def clear_read_problem(conn: sqlite3.Connection, service: str, kinds: frozenset[str] | None,
                       message: str | None) -> bool:
    """A login for `service` was just made: the newest sync read's problem, when it is about that service, is out of
    date. Cleared only when it is of one of `kinds` (a login cannot cure an offline service) and says exactly
    `message` (a login cures SoundCloud's likes hint, not a private set's "doesn't show this playlist"), where those
    are given. The tracks stay. True when it cleared one."""
    with transaction(conn):
        row = conn.execute("SELECT id, problem, problem_service, message FROM reads WHERE kind = 'sync' "
                           "ORDER BY id DESC LIMIT 1").fetchone()
        if row is None or row[1] is None or row[2] != service or (kinds is not None and row[1] not in kinds) \
                or (message is not None and row[3] != message):
            return False
        conn.execute("UPDATE reads SET problem = NULL, problem_service = NULL, message = '' WHERE id = ?", (row[0],))
        return True


def playlist_records(conn: sqlite3.Connection) -> dict[str, PlaylistRecord]:
    """Every playlist's last read, by its line's ref, its tracks in playlist order. One query, so a record being
    replaced meanwhile is read whole, before or after."""
    reads: dict[str, tuple[str, str]] = {}
    tracks: dict[str, list[RecordedTrack]] = {}
    for ref, service, read_at, *track in conn.execute(
            "SELECT r.playlist, r.service, r.read_at, t.position, t.token, t.artist, t.title, t.duration_ms "
            "FROM playlist_reads r LEFT JOIN playlist_tracks t ON t.playlist = r.playlist "
            "ORDER BY r.playlist, t.position"):
        reads[ref] = (service, read_at)
        if track[0] is not None:  # a playlist read empty has no track rows
            tracks.setdefault(ref, []).append(RecordedTrack(*track))
    return {ref: PlaylistRecord(service, read_at, tuple(tracks.get(ref, ())))
            for ref, (service, read_at) in reads.items()}


def import_stopped_at(conn: sqlite3.Connection) -> str | None:
    """When the user stopped an import (a UTC ISO time), None while no import is stopped: the import then starts by
    itself no more until Continue import (D14)."""
    row = conn.execute("SELECT stopped_at FROM import_state WHERE id = 1").fetchone()
    return None if row is None else row[0]


def set_import_stopped(conn: sqlite3.Connection, at: datetime | None) -> None:
    """Notes that an import was stopped at `at`, or (None) clears it: one transaction, outside library state like the
    stored read (no generation bump, not in the snapshot, no library lock)."""
    with transaction(conn):
        conn.execute("INSERT INTO import_state (id, stopped_at) VALUES (1, ?) "
                     "ON CONFLICT (id) DO UPDATE SET stopped_at = excluded.stopped_at",
                     (None if at is None else _stamp(at),))


def favourites(conn: sqlite3.Connection) -> list[str]:
    """The Favourites' keys (`playlist:<ref>`, `folder:<path>`, D3) in the user's order."""
    return [key for (key,) in conn.execute("SELECT key FROM favourites ORDER BY position")]


def change_favourites(conn: sqlite3.Connection, change: Callable[[list[str]], Sequence[str]]) -> list[str]:
    """Hands the stored Favourites list to `change` and stores what it answers (no key twice) in its place, the read and
    the write in one transaction: a second writer waits, and reads what this one wrote. A list that comes out as it was
    is not written; a raise from `change` stores nothing. Answers the list."""
    with transaction(conn):
        stored = favourites(conn)
        new = list(change(stored))
        if new != stored:
            _write_favourites(conn, new)
    return new


def store_favourites(conn: sqlite3.Connection, keys: Sequence[str]) -> None:
    """Stores the Favourites list `keys` (no key twice) in its order, in place of the one stored."""
    change_favourites(conn, lambda _: keys)


def _write_favourites(conn: sqlite3.Connection, keys: Sequence[str]) -> None:
    conn.execute("DELETE FROM favourites")
    conn.executemany("INSERT INTO favourites (position, key) VALUES (?, ?)", list(enumerate(keys)))


def crate_overrides(conn: sqlite3.Connection) -> dict[str, bool]:
    """The user's crate switches, by the crate's snapshot path: shown (True) or hidden (False). A crate without one
    has the default (shown, or hidden under a folder with too many crates, D8)."""
    return {path: bool(shown) for path, shown in conn.execute("SELECT path, shown FROM crate_shown")}


def set_crates_shown(conn: sqlite3.Connection, shown_by_path: Mapping[str, bool | None]) -> None:
    """Sets the crates' switches, by snapshot path, in one transaction (all or none): shown (True), hidden (False), or
    None, which removes the switch (back to the folder's default)."""
    with transaction(conn):
        for path, shown in shown_by_path.items():
            if shown is None:
                conn.execute("DELETE FROM crate_shown WHERE path = ?", (path,))
            else:
                conn.execute("INSERT INTO crate_shown (path, shown) VALUES (?, ?) "
                             "ON CONFLICT (path) DO UPDATE SET shown = excluded.shown", (path, int(shown)))


DB_NAME = "library.db"
BACKUP_NAME = "state.v1.json"
STUB = {"version": 2, "moved_to": DB_NAME}  # an older Discjockey reads it and stops with its version message
MIGRATING = "Updating Discjockey's records of your library (only this once; it can take a minute)..."
MIGRATION_FAILED = ("Discjockey couldn't update its records of your library ({reason}). Nothing was changed; it tries "
                    "again next time.")
SIDE_FILES = ("-wal", "-shm", "-journal")  # SQLite's files beside a database


def db_file(paths: disk.Paths) -> Path:
    return paths.data / DB_NAME


def _tmp(paths: disk.Paths) -> Path:
    return paths.data / (DB_NAME + ".tmp")


def _remove_with_side_files(path: Path) -> None:
    for p in (path, *(path.with_name(path.name + s) for s in SIDE_FILES)):
        p.unlink(missing_ok=True)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# the steps, one function each so a test can crash the migration after any of them
def _read_v1(paths: disk.Paths) -> dict:  # step 1
    return disk._load_v1(paths.state_file)


def _build(paths: disk.Paths, state: dict, raw: bytes | None, facts: Facts, now: datetime) -> None:  # step 3
    tmp = _tmp(paths)
    _remove_with_side_files(tmp)  # left over from a migration that crashed
    create(tmp, state, library=paths.library, facts=facts, now=now)
    with connect(tmp) as conn:
        if raw is not None:
            conn.execute("INSERT INTO meta (key, value) VALUES ('migrated_from', ?)", (_sha256(raw),))
        # folds the WAL into the file, so the rename below moves one complete file
        conn.execute("PRAGMA journal_mode = DELETE").fetchone()


def _place(paths: disk.Paths) -> None:  # step 4
    tmp, target = _tmp(paths), db_file(paths)
    fd = os.open(tmp, os.O_RDONLY)
    try:
        disk.full_fsync(fd)
    finally:
        os.close(fd)
    for s in SIDE_FILES:  # with no library.db these belong to nothing, and SQLite would apply them to the new one
        target.with_name(target.name + s).unlink(missing_ok=True)
    os.replace(tmp, target)
    disk.fsync_dir(paths.data)


def _backup(paths: disk.Paths) -> None:
    """Step 5: state.v1.json becomes a second name for state.json (overwriting an older backup: this is the newest
    copy), so state.json is never missing before the stub replaces it."""
    backup = paths.data / BACKUP_NAME
    tmp = backup.with_name(BACKUP_NAME + ".tmp")
    tmp.unlink(missing_ok=True)
    try:
        os.link(paths.state_file, tmp)
    except OSError:  # a volume without hard links: a copy, written out to the drive
        with open(tmp, "wb") as f:
            f.write(paths.state_file.read_bytes())
            f.flush()
            disk.full_fsync(f.fileno())
    os.replace(tmp, backup)
    disk.fsync_dir(paths.data)


SHARED_SETTLED = ("Two songs pointed at the same file, {path}: it stays with {keep}, and {other} will be "
                  "downloaded again.")
ALIAS_SHARED = "{song} and {other} share a Spotify link; it stays with {other}."
# no automatic restore from state.v1.json (plan stage 1, 3.1): it doesn't know what Discjockey did since, so
# rebuilding from it could download or misplace files; reader and writer both refuse
DB_MISSING = ("Discjockey's records (library.db) are missing from the .discjockey folder. Nothing was changed. Put "
              "the file back, for example from Time Machine, and open Discjockey again.")


def _settle(state: dict, emit: Emit) -> None:
    """Makes a state.json the database can hold, in memory only: a file two entries point at stays with the one
    whose name it has (expected_stem), else the one added first; the other becomes missing (its quality fields
    cleared) so the planner gets it again. An alias another song already has stays with that song (as create
    does). Each case is a warning."""
    tracks = state.get("tracks") or {}
    by_path: dict[str, list[str]] = {}
    for key, e in tracks.items():
        if e.get("path"):
            by_path.setdefault(unicodedata.normalize("NFC", e["path"]), []).append(key)
    for path, keys in by_path.items():
        if len(keys) < 2:
            continue
        stem = unicodedata.normalize("NFC", PurePosixPath(path).stem)

        def rank(k: str) -> tuple:
            e = tracks[k]
            named = unicodedata.normalize("NFC", expected_stem(e.get("artist") or "", e.get("title") or "")) == stem
            return not named, e.get("added") or "￿"

        keep = min(keys, key=rank)  # min keeps the first of equals: the earlier entry
        for k in keys:
            if k != keep:
                tracks[k] = {**tracks[k], "path": None, "status": "missing", **dict.fromkeys(QUALITY[1:])}
                emit(Message("warning", SHARED_SETTLED.format(path=path, keep=song_name(tracks[keep]),
                                                              other=song_name(tracks[k]))))
    holders = {k: k for k in tracks}
    for key, e in tracks.items():
        for a in e.get("aliases") or []:
            if a != key and (other := holders.setdefault(a, key)) != key:
                emit(Message("warning", ALIAS_SHARED.format(song=song_name(e), other=song_name(tracks[other]))))


def is_stub(path: Path) -> bool:
    try:
        return json.loads(path.read_bytes()).get("version") == STUB["version"]
    except (OSError, ValueError, AttributeError):
        return False


def _write_stub(paths: disk.Paths) -> None:  # step 6
    disk.write_json_atomic(paths.state_file, STUB, indent=2)


def _migrated_from(paths: disk.Paths) -> str | None:
    with connect(db_file(paths)) as conn:
        check(conn)
        row = conn.execute("SELECT value FROM meta WHERE key = 'migrated_from'").fetchone()
    return None if row is None else row[0]


def _resume(paths: disk.Paths) -> bool:
    """Finishes a migration that got as far as placing library.db. True when nothing is left to do; False when
    state.json changed since (an older Discjockey ran in between): library.db is set aside as library.db.discarded
    and the migration starts again."""
    if not paths.state_file.exists():
        _write_stub(paths)  # crashed after the backup (or a library made new): an older Discjockey must see the stub
        return True
    raw = paths.state_file.read_bytes()
    if json.loads(raw).get("version") == STUB["version"]:
        return True
    disk._load_v1(paths.state_file)  # any version but 1 and 2: its own message
    if _migrated_from(paths) == _sha256(raw):
        _backup(paths)
        _write_stub(paths)
        return True
    target = db_file(paths)
    discarded = target.with_name(DB_NAME + ".discarded")
    for s in ("", *SIDE_FILES):
        if target.with_name(target.name + s).exists():
            os.replace(target.with_name(target.name + s), discarded.with_name(discarded.name + s))
    return False


def _reason(e: Exception) -> str:
    if isinstance(e, OSError) and e.strerror:
        return e.strerror[:1].lower() + e.strerror[1:]
    return str(e) or type(e).__name__


def migrate(paths: disk.Paths, *, facts: Facts, now: datetime, emit: Emit,
            recover: Callable[[dict], None]) -> None:
    """state.json -> library.db (spec §5.3), all or nothing; the caller holds the lock. Safe to call on every open:
    with library.db in place and the stub written it does nothing, and it finishes a migration a crash interrupted.
    Steps: read state.json (v1), `recover` its pending steps (it saves to state.json as today), build
    library.db.tmp with content keys and the SHA-256 of state.json's bytes, write it out and rename it into place,
    rename state.json to state.v1.json, write the stub. Until the rename into place state.json is untouched by the
    migration itself; any failure is StateError (a state.json of another version keeps its own message)."""
    try:
        if db_file(paths).exists():
            with connect(db_file(paths)) as conn:  # every writer's open: the version check, Library/'s path
                check(conn, upgrade=True)
                sync_library_path(conn, paths.library)
            if _resume(paths):
                return
        if is_stub(paths.state_file):  # library.db was made and is gone: never rebuilt (DB_MISSING)
            raise disk.StateError(DB_MISSING)
        state = _read_v1(paths)
        recover(state)
        raw = paths.state_file.read_bytes() if paths.state_file.exists() else None
        emit(Message("info", MIGRATING))
        _settle(state, emit)
        _build(paths, state, raw, facts, now)
        _place(paths)
        if raw is not None:  # a new library has no state.json to keep
            _backup(paths)
        _write_stub(paths)
    except disk.StateError:
        _remove_with_side_files(_tmp(paths))
        raise
    except Exception as e:
        _remove_with_side_files(_tmp(paths))
        raise disk.StateError(MIGRATION_FAILED.format(reason=_reason(e))) from e

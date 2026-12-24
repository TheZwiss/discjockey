"""Plain data records shared by all modules."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import InitVar, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

SOURCE_NAMES = {
    "qobuz": "Qobuz",
    "youtube_music": "YouTube Music",
    "soundcloud": "SoundCloud",
    "youtube": "YouTube",
    "manual": "bought file",
}
OWN_FILE = "your own file"  # what SOURCE_NAMES["manual"] reads as for a file the import found (placed_by "import")


# Playlist services (where a playlist and its tracks are read from); SOURCE_NAMES above names the download sources.
# Registry order: it is the order the words list the services in (sources.service_list).
SERVICE_NAMES = {"spotify": "Spotify", "qobuz": "Qobuz", "soundcloud": "SoundCloud", "youtube_music": "YouTube Music"}
# A track's page on its service, derived from its id. A SoundCloud track's real page is its permalink, which a read
# passes as `link`; the player page below covers views without a read (stage 6 D8).
TRACK_LINKS = {
    "spotify": "https://open.spotify.com/track/{id}",
    "qobuz": "https://open.qobuz.com/track/{id}",
    "soundcloud": "https://w.soundcloud.com/player/?url=https%3A//api.soundcloud.com/tracks/{id}",
    "youtube_music": "https://music.youtube.com/watch?v={id}",
}


# A SoundCloud secret link token. A private upload's or set's page ends in it, as a part of its own after the upload's
# (`user/track/s-…`, `user/sets/name/s-…`), so a public song whose address is `user/s-o-s` has none; an API address
# carries it as `secret_token=`.
_PART = r"""[^/?#\s'"]+"""
_PAGE_SECRET = re.compile(rf"(soundcloud\.com/{_PART}/(?:sets/{_PART}|(?!sets/){_PART})/)(s-[\w-]+)")
_QUERY_SECRET = re.compile(r"""(secret_token=)[^&\s'"]+""")


def page_secret(url: str) -> str | None:
    """The secret token a SoundCloud page link ends in, or None."""
    found = _PAGE_SECRET.search(url)
    return found.group(2) if found else None


def scrub(text: str) -> str:
    """`text` without any SoundCloud secret link token: a token is a secret that no log, report, record or answer may
    hold, and yt-dlp names the address it asks for in its messages and errors."""
    return _QUERY_SECRET.sub(r"\1…", _PAGE_SECRET.sub(r"\1…", text))


def has_secret(url: str) -> bool:
    """True when the link holds a secret token, so nothing may store, send or print it."""
    return scrub(url) != url


def shown_offers(offers: list[dict] | None) -> list[dict]:
    """The artists' free-download offers a person can be given the link of. Left out: a private upload's direct offer
    (it has no link, `fallback.free_download`) and one a record from before still holds with its secret token."""
    return [o for o in offers or [] if o.get("url") and not has_secret(o["url"])]


def token(service: str, id: str) -> str:
    """The name of a song or playlist across services: a Spotify id stays bare (so nothing stored for Spotify
    changes), every other service's id gets `service:` in front."""
    return id if service == "spotify" else f"{service}:{id}"


def split_token(tok: str) -> tuple[str, str]:
    """(service, id) of a token; a string without `:` is a Spotify id."""
    service, sep, id = tok.partition(":")
    return (service, id) if sep else ("spotify", tok)


OWN_PREFIX = "local:"  # the key of a song of the user's own: a file imported from a watched folder (stage 4)


def is_own(key: str) -> bool:
    """A song of the user's own (`local:<n>`): made by the import from one of their files, in no playlist."""
    return key.startswith(OWN_PREFIX)


def in_playlists(e: Mapping) -> bool:
    """Whether the song is in a playlist, so a sync looks for it: `db.py` rule 1 reads a record that does not say as
    True. False for the user's own songs and for a song no playlist lists any more."""
    return bool(e.get("in_playlists", True))


def sound_judged(import_state: str | None) -> bool:
    """Whether a file's sound has been judged, from its row's `import_state`: None is a song's own download (judged by
    the sync), "done" a file the import checked. Until then (read but not checked yet, or the check failed: the next
    import tries it again) its quality is only the codec's guess, so no count, filter, recommendation or upgrade rule
    takes it."""
    return import_state in (None, "done")


def snapshot(entry: dict | None) -> dict | None:
    """What a read shows of an entry's record; its `rev` is made from it: the status, which file stands (path, and the
    source it came from) and which better version waits (its file, source and when it was found)."""
    if entry is None:
        return None
    up = entry.get("upgrade") or {}
    return {"status": entry.get("status"), "path": entry.get("path"),
            "source": entry.get("source"), "source_id": entry.get("source_id"),
            "upgrade_file": up.get("file"), "upgrade_source": up.get("source"),
            "upgrade_source_id": up.get("source_id"), "upgrade_found": up.get("found")}


def rev(entry: dict | None) -> str | None:
    """The record's revision: 10 hex characters of its `snapshot`, changing with every change of the record. A
    single-track write that is given it (`expect`, `--if-rev`) refuses when the record's `rev` differs."""
    snap = snapshot(entry)
    if snap is None:
        return None
    return hashlib.sha256(json.dumps(snap, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


def track_of(track_id: str, e: dict) -> SourceTrack:
    """The playlist side of an entry (its song key names the service), as far as the records know it (for actions run
    outside a sync, and the upgrade checks of the user's own songs). A record without a length (an own file the import
    couldn't measure) gives 0, an unknown length, as a playlist read does."""
    service, bare_id = split_token(track_id)
    return SourceTrack(bare_id, e["title"], (e["artist"],), "", None, e["duration_ms"] or 0, e.get("isrc"), service)


def track_link(tok: str) -> str | None:
    """The page of the track a token names, or None when its service has no link derivable from an id."""
    service, id = split_token(tok)
    pattern = TRACK_LINKS.get(service)
    return pattern.format(id=id) if pattern else None


@dataclass(frozen=True)
class PlaylistLine:
    folder: str
    playlist_id: str  # the service's own id
    line_no: int
    service: str = "spotify"

    @property
    def ref(self) -> str:
        return token(self.service, self.playlist_id)


def named(e: Mapping, fallback: str) -> str:
    """A song as a line names it, "Artist – Title" (the house dash, as the window's `artistTitle` words it): a part that
    is empty is left out; `fallback` (the song's id, say) for a song with neither. Every sentence, note, log and report
    line a person reads names a song through this rule (tests/test_song_names.py holds the code to it); a file is named
    by `names.expected_stem`."""
    parts = (e.get("artist"), e.get("title"))
    return " – ".join(p for p in parts if p and str(p).strip()) or fallback


def song_name(e: Mapping) -> str:
    """`named`, with "?" for a song with neither (one the records no longer know)."""
    return named(e, "?")


@dataclass(frozen=True)
class SourceTrack:
    id: str  # the service's own id (Spotify base62, Qobuz digits as text)
    title: str
    artists: tuple[str, ...]
    album: str
    image_url: str | None
    duration_ms: int  # 0: unknown (no service or file gave it)
    isrc: str | None
    service: str = "spotify"  # a key of SERVICE_NAMES
    link: str | None = None  # the track's page; filled from TRACK_LINKS when None
    streamable: bool = True  # False: the service lists it but won't deliver it now (Qobuz preview or region)
    account_only: bool = False  # True: only the service's account can deliver the full track (SoundCloud SNIP: Go+)
    # A private SoundCloud track's secret link token (the track's own, or its private set's). A secret: NOT a field,
    # so `asdict` (events, the hub) and `repr` never carry it; only `secret()` hands it to the download.
    secret_token: InitVar[str | None] = None
    # The record label, where the playlist read has it (Qobuz: the album's), tagged on a download. Not a field either,
    # so the events and the hub contract stay as they are (and two tracks differing only in it are equal).
    record_label: InitVar[str | None] = None

    def __post_init__(self, secret_token: str | None = None, record_label: str | None = None):
        if self.link is None:
            pattern = TRACK_LINKS.get(self.service)
            if pattern:
                object.__setattr__(self, "link", pattern.format(id=self.id))
        if isinstance(secret_token, str) and secret_token:
            object.__setattr__(self, "_secret", secret_token)
        if isinstance(record_label, str) and record_label:
            object.__setattr__(self, "_label", record_label)

    @property
    def label(self) -> str | None:
        """The record label of the track, or None."""
        return self.__dict__.get("_label")

    def secret(self) -> str | None:
        """The secret link token a download of this track needs (SoundCloud), or None."""
        return self.__dict__.get("_secret")

    def public_link(self) -> str | None:
        """The track's page with no secret in it. A private SoundCloud track's page link ends in its secret token
        (`.../s-<token>`), so its player page (`TRACK_LINKS`, which a stored read gives too) stands in."""
        if self.link and has_secret(self.link):
            return TRACK_LINKS[self.service].format(id=self.id)
        return self.link

    def with_label(self, label: str | None) -> "SourceTrack":
        """A copy with another record label (None: none). A copy by `copy.copy`, not `dataclasses.replace`, which
        would drop both non-field attributes (the label and the secret token) because they are InitVars."""
        new = copy.copy(self)
        new.__dict__.pop("_label", None)
        if label:
            object.__setattr__(new, "_label", label)
        return new

    @property
    def first_artist(self) -> str:
        return self.artists[0] if self.artists else ""

    @property
    def song_name(self) -> str:
        """The track as a line names it: its first artist, as its record keeps it, and its title."""
        return song_name({"artist": self.first_artist, "title": self.title})

    @property
    def has_title(self) -> bool:
        """Whether the track has a title. Without one a search by name asks for nothing (Qobuz answers 400, which
        counts as a failed request toward its auto-stop), so every name search is left out for such a track."""
        return bool(self.title.strip())

    @property
    def key(self) -> str:
        return token(self.service, self.id)


@dataclass(frozen=True)
class PlaylistInfo:
    """What the playlist page shows for a pasted link, whichever service it came from."""
    service: str
    id: str
    name: str
    owner_id: str
    owner_name: str  # "" when the name already says it (a SoundCloud likes list: "{username}'s likes")
    collaborative: bool
    image_url: str | None
    track_count: int | None
    yours: bool
    readable: bool  # set by the source, by its own rule (Spotify: yours or collaborative)


@dataclass
class FetchedPlaylist:
    line: PlaylistLine
    tracks: list[SourceTrack]
    skipped: list[str]
    # What the page shows for the playlist, when reading its tracks already told the source (Qobuz's first page does):
    # the hub then needs no second login to ask. Not part of what two reads of the same tracks compare by.
    info: PlaylistInfo | None = field(default=None, compare=False)


@dataclass(frozen=True)
class StoredRead:
    """One playlists read as library.db keeps it (`db.store_read`): `kind` "sync" (the Sync page's and a run's read of
    every playlists.txt line) or "check" (one pasted playlist, read for the Playlists page); when it started; the
    playlists it fetched, in fetch order; the lines it was asked to read (None for a check read and a failed read);
    the refs of the lines it did not read because of a pause (`sources.read`'s `unread`); and the problem a failed
    read ended in. A failed read is a StoredRead with `fetched=[]`, `lines=None` and a `problem` (a SetupProblem's
    kind, `message` the words the page shows). Not a secret's place: see `db.store_read`."""
    kind: str
    started: datetime
    fetched: list[FetchedPlaylist]
    lines: list[PlaylistLine] | None = None
    unread: list[str] = field(default_factory=list)
    problem: str | None = None
    problem_service: str | None = None
    message: str = ""


@dataclass(frozen=True)
class ReadHead:
    """The newest stored reads at a glance (`db.read_head`), one query and no track rebuilt: `current` the newest
    read's id (any kind); `sync_id` the newest sync read that has lines (None: no good read yet); `read_at` when it
    was stored; `problem`, `problem_service` and `message` are the newest sync read's, failed or not; `lines` the
    good read's lines as (folder, ref) pairs (None with no good read)."""
    current: int
    sync_id: int | None
    read_at: datetime | None
    problem: str | None
    problem_service: str | None
    message: str
    lines: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True)
class LoadedRead:
    """The newest good sync read as `db.load_read` rebuilds it, whole enough to plan from: `id`; `lines`; `fetched`
    (one per ref the read fetched, in order, tracks as the planner reads them; a playlist whose stored tracks lack
    the planner's facts is left out and named in `unread` instead); `unread` (refs); `read_at` (when it was stored);
    the newest sync read's `problem`, `problem_service` and `message` (a failed read keeps the last good tracks and
    stores its problem beside them); `checked` every stored record's tracks by ref (check reads included), `infos`
    every stored playlist info by ref."""
    id: int
    lines: list[PlaylistLine]
    fetched: list[FetchedPlaylist]
    unread: list[str]
    read_at: datetime
    problem: str | None
    problem_service: str | None
    message: str
    checked: dict[str, tuple[SourceTrack, ...]]
    infos: dict[str, PlaylistInfo]


@dataclass(frozen=True)
class Candidate:
    source: str  # qobuz | youtube_music | soundcloud | youtube
    id: str
    title: str
    artist: str
    duration_s: float | None
    url: str | None = None
    isrc: str | None = None
    album: str | None = None
    label: str | None = None
    image_url: str | None = None
    direct: bool = False  # SoundCloud: download the artist's original file (its download button), not the stream
    # SoundCloud: the secret link token of a private upload (never in `url`, `repr`, logs or events)
    secret: str | None = field(default=None, repr=False, compare=False)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    @property
    def song_name(self) -> str:
        """The version as a line names it."""
        return song_name({"artist": self.artist, "title": self.title})


@dataclass(frozen=True)
class Action:
    kind: str  # move | adopt | adopt_bought | acquire | upgrade
    track_id: str  # state key
    folder: str  # desired folder
    track: SourceTrack
    order: tuple[int, int]  # (playlists.txt line index, position in playlist)
    src: str | None = None  # root-relative file to move/adopt
    dest_dir: str | None = None  # root-relative target directory for move/adopt
    aliases: tuple[str, ...] = ()
    reason: str = ""  # acquire: new | retry | redownload
    qobuz_id: str | None = None  # acquire/upgrade: the Qobuz track to try first (a Qobuz playlist named it)
    # acquire/upgrade: the playlist's own upload (a SoundCloud or YouTube Music track that resolved to the song), tried
    # right after Qobuz and before the fallback search (plan library stage 6, D7)
    upload: SourceTrack | None = None


@dataclass(frozen=True)
class Question:
    """"Is this the same song?" (plan library stage 4, I4): a playlist song that a file of the user's own might be.
    Until the answer the song isn't downloaded (D4)."""
    song_key: str  # the playlist song's key, or its track token while it has none
    track: SourceTrack
    folder: str  # the playlist song's folder
    own_key: str
    file_id: int  # the own song's file
    why: str  # "artist" | "no_artist" | "length" | "no_length" (the same artist and title, a length unknown)
    delta_s: int | None  # own length - track length, whole seconds (signed); None when a length isn't known


@dataclass
class Plan:
    state: dict
    actions: list[Action]
    ambiguous: list[tuple[str, SourceTrack, str, list[str]]]  # (song key, its first fetched track, folder, files)
    dropped: list[str]
    notes: list[str] = field(default_factory=list)
    never: list[Action] = field(default_factory=list)  # downloads left out because the user said "never download"
    questions: list[Question] = field(default_factory=list)  # held songs waiting for "Is this the same song?"
    duplicates: list[DuplicateGroup] = field(default_factory=list)  # same-song groups (same-audio: db.duplicate_groups)
    deferred_checks: int = 0  # first upgrade checks left for later runs by the cap (D9)


@dataclass(frozen=True)
class Placed:
    path: str
    status: str
    source: str
    source_id: str | None
    source_format: str
    cutoff_hz: int | None
    kbps: int | None = None  # lossy downloads: the source's bitrate
    how: str | None = None  # how the source was found (SourceChosen.query_kind); None: bought (not a download)


@dataclass(frozen=True)
class Outcome:
    kind: str  # placed | parked | missing | checked | queued (an upgrade check) | errored | skipped
    placed: Placed | None = None
    rejected: tuple[str, ...] = ()
    message: str = ""
    upgrade: dict | None = None  # parked: the state entry's `upgrade` record
    free_downloads: tuple[dict, ...] | None = None  # the artists' free downloads found; None: not looked this time
    qobuz_searched: bool = False  # a queued upgrade check: Qobuz was searched without an error and had nothing


class Protected(RuntimeError):
    """The upload is DRM-protected. Discjockey never works around DRM, so this version can't be played or used."""
    permanent = True  # the sync never tries it again for this track


# --- the scanner's records (spec library-and-sources §6) -----------------------------------------------------------

@dataclass(frozen=True)
class WatchedFolder:
    id: int
    path: Path
    kind: str  # library | import


@dataclass(frozen=True)
class KnownFile:
    """A file row of the index, as the scanner sees it."""
    id: int
    folder: int  # watched folder id
    rel: str  # POSIX, NFC, relative to the watched folder
    size: int | None
    mtime_ns: int | None
    content_key: str | None  # None: a migrated file that wasn't on disk
    linked: bool  # linked to a song
    ambiguous: bool  # moved to one of several places; each scan decides again
    missing: bool = False  # missing_since is set: a linked row whose file an earlier scan didn't find (issue 43)


@dataclass(frozen=True)
class SeenFile:
    """An audio file a scan found on disk."""
    folder: int
    rel: str
    size: int
    mtime_ns: int
    content_key: str


NOT_OPENABLE = "The drive lists this file, but it can't be opened."  # W6's reason for a broken directory entry


@dataclass
class ScanResult:
    """How one scan sorted the files (spec library-and-sources §6.3; issue 43); db.apply_scan writes it. Nothing a
    song has is decided by one scan: a linked row whose file isn't seen waits as missing.

    Rules, per row of the index:
    - a linked row whose file is at its path is present (`unchanged`, `retagged`, `replaced`); `back` also lists it
      when it was missing before;
    - a linked row whose path is gone and whose content key is in exactly one new file or indexed unlinked row is
      `moved` (`back` too when it was missing); in two or more places it is `ambiguous` (it waits as missing too,
      apply_scan marks it, but it is not in `missing`);
    - a linked row whose path is gone and whose key nothing has is `missing`, whatever the walk could not see (an
      unlistable subfolder, an unreadable file): it waits, and the next scan matches it again;
    - a linked row under a subfolder that couldn't be listed is left as it was: present stays present, missing
      stays in `missing`;
    - an unlinked row whose path is gone is `gone` (an index row of nobody's file: deleted);
    - rows of an offline folder are kept (`offline`); a migrated row without a key is matched by its file name once.
    A row whose file is in `retagged`, `replaced` or `moved` is no longer ambiguous, nor is one in `unambiguous` (its
    candidates are all gone: it waits as plain missing). A `moved` target can be a file
    the index already has as an unlinked row (an earlier scan's ambiguous candidate): that row gives way to the moved
    one. `retagged` also carries an ambiguous row whose file is back at its own path.
    """
    offline: list[int] = field(default_factory=list)  # watched folder ids
    unchanged: int = 0
    retagged: list[tuple[int, SeenFile]] = field(default_factory=list)  # file id -> same key, new size/mtime
    replaced: list[tuple[int, SeenFile]] = field(default_factory=list)  # file id -> other key (audio replaced)
    moved: list[tuple[int, SeenFile]] = field(default_factory=list)  # file id -> its one new place
    ambiguous: list[tuple[int, list[str]]] = field(default_factory=list)  # file id -> snapshot paths of candidates
    new: list[SeenFile] = field(default_factory=list)  # unknown keys, incl. every ambiguous candidate
    copies: list[SeenFile] = field(default_factory=list)  # the key of a file that is still there
    gone: list[int] = field(default_factory=list)  # file ids of unlinked rows whose file is gone (deleted)
    missing: list[int] = field(default_factory=list)  # linked rows that wait (those missing before included; an
    # ambiguous row is in `ambiguous`)
    unambiguous: list[int] = field(default_factory=list)  # rows that were ambiguous and whose candidates are all
    # gone: they wait as plain missing (they are in `missing` too); apply_scan clears their candidates
    back: list[int] = field(default_factory=list)  # rows that were missing and are seen again (present, retagged,
    # replaced or moved)
    unjudged: list[int] = field(default_factory=list)  # file ids at their path whose audio changed and whose sound
    # check failed: left as they are and marked held (library.scan_library fills it)
    unreadable: list[tuple[int, str, str]] = field(default_factory=list)  # folder id, rel, reason; tried next scan
    unopenable: list[tuple[int, str]] = field(default_factory=list)  # folder id, rel: listed, but its entry can't be
    # looked at (a broken entry on the drive); db.apply_scan lists a new one as unreadable


@dataclass(frozen=True)
class ScanSummary:
    """What one scan of the watched folders changed, counted (library.scan_library)."""
    moved: int = 0  # files moved by hand (a missing file that came back is `back`, not `moved`)
    new: int = 0
    gone: int = 0  # index rows of nobody's file dropped
    replaced: int = 0  # audio replaced outside Discjockey
    copies: int = 0  # new files with the audio of a file that is still there
    offline: int = 0  # watched folders that couldn't be seen
    missing: int = 0  # linked rows newly missing at this scan (an ambiguous one isn't counted)
    back: int = 0  # missing rows seen again


# --- the move log (spec library-and-sources §5.2, §8.4; plan library stage 2, I3) ---

@dataclass(frozen=True)
class PlannedMove:
    """One move tidy.py asks db.start_batch to record. Paths are snapshot paths (`Library/<...>`)."""
    kind: str  # "file" | "folder"
    file_id: int | None  # the file row; None for a folder move
    label: str  # "Artist - Title" of a file, the folder name of a folder move
    src: str
    dst: str
    content_key: str | None  # the file's key when planned (undo needs it unchanged); None for a folder move
    placed_before: str | None  # the file row's placed_by before / after the move (folder moves: None)
    placed_after: str | None
    skip: tuple[str, str | None] | None = None  # (reason, detail): recorded skipped at once (undo's checks)
    files: int | None = None  # a folder move: the files it carried (an undo's plan knows it; a new rename doesn't)


@dataclass(frozen=True)
class MoveRow:
    """A moves row, joined with its file row as it is now."""
    id: int
    batch: int
    seq: int  # order in the batch; an undo goes in reverse
    kind: str
    file_id: int | None  # None: a folder move, or a file row since gone
    label: str
    src: str
    dst: str
    content_key: str | None
    placed_before: str | None
    placed_after: str | None
    state: str  # "planned" | "done" | "skipped"
    reason: str | None  # skip reason code (plan library stage 2, I6)
    detail: str | None  # the failure's words for "failed"
    now_path: str | None  # the file row's snapshot path today (None: no row)
    now_key: str | None  # the file row's content key today
    files: int | None = None  # a folder move: how many files it carried (set when it is done); None otherwise


@dataclass(frozen=True)
class BatchRow:
    """A move_batches row with its counts (db.batches)."""
    id: int
    started: str
    finished: str | None  # None: still running, or stopped by a crash
    started_by: str  # "tidy" | "save" | "rename" | "undo"
    about: dict | None  # {"from": old, "to": new} for "rename"
    undoes: int | None  # the batch an undo batch undoes
    moved: int  # files moved (a folder move counts the files it carried)
    skipped: int
    undoable: int  # done moves whose undo could run today
    undone_by: int | None  # the latest undo batch of this one
    via: str = "window"  # where it started: "window" | "terminal"

    @property
    def undone_already(self) -> int | None:
        """The undo batch that did this batch, when nothing of it can go back now (a second undo would only skip every
        move); None otherwise. A batch an undo put back in part, whose rest could still go back, is not undone yet."""
        return self.undone_by if self.undone_by is not None and not self.undoable else None


@dataclass(frozen=True)
class AiffItemRow:
    """An aiff_items row (db.aiff_batch): one track of an AIFF batch."""
    seq: int
    track: str  # the song's key
    action: str  # "same_track" | "convert" | "rename" | "place" (the placement for a missing file)
    state: str  # "planned" | "done" | "skipped" | "failed" | "undone"
    reason: str | None  # a skip reason (rekordbox.eligible.REASONS) or the failure's plain words
    result: object | None  # what the item produced (JSON: a dict, or words), None until it ran


@dataclass(frozen=True)
class AiffBatchRow:
    """An aiff_batches row with its counts per item state; `items` is filled for one batch (db.aiff_batch) and empty
    in a listing (db.aiff_batches)."""
    id: int
    kind: str  # "upgrade" | "convert" | "mixed"
    started_by: str  # "user" | "upgrade_all" | "make_aiff" | "cdj_all" | "auto_upgrade" | "download_again" (the sync's
    # last phase with the Auto-upgrade switch off: only placements for songs the user asked to download again)
    scope: str | None
    started: str
    ended: str | None
    state: str  # "running" | "stopped" | "done"
    stop_reason: str | None  # "stop" | "rekordbox_open" | "busy" | "crash"
    backup: str | None  # the rekordbox backup the batch's writes share
    via: str  # where it started: "window" | "terminal"
    counts: dict[str, int]  # item state -> how many; every state is there
    items: tuple[AiffItemRow, ...] = ()


@dataclass(frozen=True)
class BatchResult:
    """What every tidy.py entry point returns; views word it."""
    batch_id: int | None  # None: nothing was asked to move
    started_by: str
    moved: int
    skipped: tuple[MoveRow, ...]  # with reason/detail
    stopped: bool


@dataclass(frozen=True)
class SaveChoice:
    """What the Playlists page's save asks for the files it retargets (plan library stage 2, I4)."""
    files: str  # "leave" (they become placed by the user, P1) | "move"
    renames: tuple[tuple[str, str], ...] = ()  # (old folder, new folder) to rename on disk first
    moves: tuple[tuple[int, str], ...] = ()  # (file_id, src as the page showed it)


# --- the import (plan library stage 4, I5, I6) ---

@dataclass(frozen=True)
class ImportRow:
    """A file of an import folder still waiting for one of the import's passes (db.import_waiting: the first,
    db.import_unjudged: the second)."""
    file_id: int
    path: Path  # absolute
    folder: int  # watched folder id
    state: str  # first pass: "new" | "unreadable" (tried again); second: "identified" | "unreadable"


@dataclass(frozen=True)
class ImportCounts:
    """The import's progress in one import folder (db.import_counts); done = files - waiting - identified -
    unreadable."""
    files: int  # every file row of the folder
    waiting: int  # import_state "new": not read yet
    identified: int  # tags read, an own song made; the sound check still to come
    unreadable: int


class RecordedTrack(NamedTuple):
    """One track of a playlist's last read as library.db keeps it (plan library stage 5, D2): the fetched token plus
    what a row shows while no song of the library resolves it."""
    position: int  # 1, 2, ... in the playlist's order (a song listed twice has two positions)
    token: str  # the track's token as read (SourceTrack.key)
    artist: str  # the first artist, as the library's songs name it
    title: str
    duration_ms: int | None


class PlaylistRecord(NamedTuple):
    """A playlist's last successful read (db.playlist_records): its service, when, and its tracks in order."""
    service: str
    read_at: str  # ISO time, seconds
    tracks: tuple[RecordedTrack, ...]


@dataclass(frozen=True)
class FileAudio:
    """What the file at a row's `path` is (issue 33 stage D, plan §0.3): ffprobe's codec name, sample rate (Hz), bit
    depth (None for a lossy codec) and average bitrate (kbps; None when unknown). Not `source_format`, which says
    what a file was made from and stays the old file's after a Convert. Stored in `files.file_*`, read-only entry
    keys `file_codec`, `file_rate`, `file_bits`, `file_kbps`."""
    codec: str
    rate: int | None
    bits: int | None
    kbps: int | None


# the snapshot entry keys that carry a FileAudio, in FileAudio's field order (db.files has the columns)
FILE_AUDIO_KEYS = ("file_codec", "file_rate", "file_bits", "file_kbps")


def entry_audio(entry: dict) -> FileAudio | None:
    """The `FileAudio` an entry's file has stored, None while it isn't known (a download's file, which never needs
    it, or an own file the facts fill hasn't reached yet)."""
    codec = entry.get("file_codec")
    if not codec:
        return None
    return FileAudio(codec, entry.get("file_rate"), entry.get("file_bits"), entry.get("file_kbps"))


def file_missing(e: Mapping) -> bool:
    """Whether the song's file row waits as missing: its folder was read and the file wasn't found (issue 43,
    `missing_since`). The one name for the check, so a search finds every consumer."""
    return bool(e.get("missing_since"))


# how the player-facing words name a file's codec and container (the Library's format line, the CDJ rule's words)
FORMAT_NAMES = {"opus": "Opus", "aac": "AAC", "mp3": "MP3", "flac": "FLAC", "vorbis": "Vorbis", "alac": "ALAC"}
# the container a file's extension names; .m4a is AAC or ALAC by its codec
CONTAINER_NAMES = {".aiff": "AIFF", ".aif": "AIFF", ".wav": "WAV", ".flac": "FLAC", ".mp3": "MP3", ".ogg": "OGG",
                   ".opus": "Opus"}


@dataclass(frozen=True)
class OwnFacts:
    """What the import's first pass read from a file, for its own song (db.add_own_song). `audio`: the file's own
    facts (None where a caller has none: the facts fill reads them later)."""
    artist: str
    title: str
    album: str | None
    isrc: str | None
    duration_ms: int | None
    codec: str  # the file's source_format
    status: str  # provisional from the codec until the sound check (D1)
    audio: FileAudio | None = None


@dataclass(frozen=True)
class AddedFolder:
    """A watched folder just added (db.add_watched_folder): its id and the paths of the import folders inside it
    that it took over."""
    id: int
    merged: list[str]


@dataclass(frozen=True)
class RemovalCounts:
    """What removing a watched folder takes away (db.removal_counts): its file rows, and the playlist songs that
    lose their only file there and so download again at the next sync."""
    files: int
    redownload: int


@dataclass(frozen=True)
class DuplicateGroup:
    """Files that are the same audio or the same song (plan library stage 4, I4/I5)."""
    id: str  # "dup:" + "-".join(sorted file ids)
    why: str  # "same_audio" | "same_song"
    file_ids: tuple[int, ...]


def group_id(file_ids) -> str:
    """A duplicate group's id: its file ids, sorted (a new copy makes it another group, so asked again)."""
    return "dup:" + "-".join(str(i) for i in sorted(file_ids))


@dataclass(frozen=True)
class DupFile:
    """One file of a duplicate group, as the Duplicates question shows it (db.group_files)."""
    file_id: int
    song_key: str | None  # None: a file linked to no song
    path: str  # snapshot path
    status: str | None
    cutoff_hz: int | None
    source_format: str | None
    online: bool
    in_playlists: bool
    usable: bool = True  # not held, not ambiguous: a file a move may take (duplicate_groups leaves the others out)
    checked: bool = True  # False while its status is only the codec's guess (the import has not judged its sound)

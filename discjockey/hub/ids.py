"""Typed ids (issue 39, design §3): what a command line prints and accepts for a thing, with its kind in it, so an id
never means two things (`aiff:3` and `moves:3` are different batches). Pure: nothing here looks anything up. A path, a
playlist's name or a link is turned into an id by `HubApi.resolve`; `parse` only reads the typed forms and tells a
path from an id.

| kind | printed (`fmt`) | accepted by `parse` besides that |
|---|---|---|
| `track` | the song key as it is: a bare Spotify id, `qobuz:…`, `soundcloud:…`, `youtube_music:…`, `local:<n>` | `-` |
| `file` | `file:<n>` | |
| `aiff`, `moves` | `aiff:<n>`, `moves:<n>` (a bare number is refused) | |
| `job` | `job:<8 hex>` | `current` |
| `report` | `report:<YYYY-MM-DD_HHMMSS>` | the bare stamp, `last` |
| `plan` | `plan:<12 hex>` | |
| `folder` | `folder:<path>` | a bare path |
| `playlist` | `playlist:<folder>` | a bare folder name |
| `collection` | `all`, `unlisted`, `playlist:<folder>`, `folder:<path>` | |
| `duplicate` | `dup:<sorted file ids>`: the engine's own group id (`models.group_id`), as it is | the ids in any order |
| `question` | `same:<song key>~<own key>` | |
| `candidate` | `cand:<source>:<id>`: a version `version search` found (a song key's own form is a track, so the prefix) | |

A bare path where a track or a file is meant is `Ident("path", text)` for `resolve` to settle. `FORMS` is that table's
"what a person types" column, as the words `help` shows: the one place that knows the forms."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..models import SERVICE_NAMES

KINDS = ("track", "file", "aiff", "moves", "job", "report", "plan", "folder", "playlist", "collection", "duplicate",
         "question", "candidate")
BATCH_KINDS = ("aiff", "moves")
FORMS = {"track": "TRACK", "file": "file:N", "aiff": "aiff:N", "moves": "moves:N", "batch": "aiff:N|moves:N",
         "job": "job:ID|current", "report": "report:STAMP|last", "plan": "plan:ID", "folder": "FOLDER",
         "playlist": "PLAYLIST", "collection": "COLLECTION", "duplicate": "dup:IDS", "question": "same:ID",
         "candidate": "cand:SOURCE:ID",
         "action": "act:ID", "how_many": "5|10|25|50|fits|all|N"}  # kind -> what the person types (`help`, usage errors); the last two are `sync run`'s words, not id kinds
SERVICE_PREFIXES = tuple(f"{service}:" for service in SERVICE_NAMES if service != "spotify")  # a Spotify id is bare

NUMBER = re.compile(r"\d+")
SPOTIFY_ID = re.compile(r"[A-Za-z0-9]{22}")
LOCAL_KEY = re.compile(r"local:\d+")
JOB_ID = re.compile(r"[0-9a-f]{8}")
PLAN_ID = re.compile(r"[0-9a-f]{12}")
REPORT_ID = re.compile(r"\d{4}-\d{2}-\d{2}_\d{6}")
COLLECTION_WORDS = ("all", "unlisted")


class BadId(Exception):
    """An id that can't be used: `reason` is `unknown_id` (nothing it could name) or `bad_id_kind` (an id of another
    kind than the command takes) or `usage`; all are `bad_args`. `next`: the commands that move on (`{run, why}`)."""

    def __init__(self, reason: str, message: str, next: Iterable[Mapping] = ()):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.next = tuple(next)


@dataclass(frozen=True)
class Ident:
    """`kind` is one of `KINDS`, or `path` (text that names a file or folder, for `HubApi.resolve`). `value`: an int
    for `file`, `aiff` and `moves`; the song key, hex id, stamp, path, folder name or collection key for the rest."""
    kind: str
    value: int | str


def fmt(kind: str, value: int | str) -> str:
    """The printed id of `value`: `aiff:12`, `folder:/Music/Crate`, a song key as it is."""
    if kind not in KINDS:
        raise ValueError(f"no such id kind {kind!r}")
    if kind in ("track", "collection", "duplicate"):  # a group's id is `dup:…` already
        return str(value)
    if kind == "question":
        return f"same:{value}"
    if kind == "candidate":
        return f"cand:{value}"
    return f"{kind}:{value}"


def parse(text: str, kinds: Iterable[str]) -> Ident:
    """The id `text` is, among `kinds` (in the order the command prefers them). Raises `BadId`."""
    allowed = tuple(kinds)
    unknown = [k for k in allowed if k not in KINDS]
    if unknown:
        raise ValueError(f"no such id kind {unknown[0]!r}")
    text = text.strip()
    if not text:
        raise BadId("unknown_id", "An id is missing.")
    if NUMBER.fullmatch(text):
        return _bare_number(text, allowed)
    prefix, sep, rest = text.partition(":")
    if sep:
        found = _prefixed(text, prefix, rest, allowed)
        if found is not None:
            return found
    return _bare(text, allowed)


def _wrong_kind(kind: str, allowed: tuple[str, ...], text: str) -> BadId:
    return BadId("bad_id_kind", f"{text} is {_article(kind)} id, but this command takes {_names(allowed)}.")


def _not_an_id(text: str, allowed: tuple[str, ...]) -> BadId:
    """`text` names nothing the command takes. The kind names carry their own parenthesised form (`a version
    (cand:SOURCE:ID)`), so the sentence puts them after a full stop, never inside parentheses."""
    return BadId("unknown_id", f"{text} is not an id this command takes. It takes {_names(allowed)}.")


def _article(kind: str) -> str:
    return {"aiff": "an aiff batch", "moves": "a move batch", "duplicate": "a duplicate group",
            "question": "a question", "candidate": "a version"}.get(kind, f"a {kind}")


def _names(allowed: tuple[str, ...]) -> str:
    words = [_KIND_WORDS[k] for k in allowed]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


_KIND_WORDS = {"track": "a track", "file": "a file", "aiff": f"an aiff batch ({FORMS['aiff']})",
               "moves": f"a move batch ({FORMS['moves']})",
               "job": "a job", "report": "a report", "plan": "a plan", "folder": "a folder", "playlist": "a playlist",
               "collection": "a collection", "duplicate": f"a duplicate group ({FORMS['duplicate']})",
               "question": f"a question ({FORMS['question']})", "candidate": f"a version ({FORMS['candidate']})"}


def _bare_number(text: str, allowed: tuple[str, ...]) -> Ident:
    if any(k in allowed for k in BATCH_KINDS):
        raise BadId("bad_id_kind", f"A batch id names its kind: say aiff:{text} or moves:{text}.")
    if "track" in allowed and SPOTIFY_ID.fullmatch(text):
        return Ident("track", text)  # a Spotify id that happens to be all digits
    raise _not_an_id(text, allowed)


def _prefixed(text: str, prefix: str, rest: str, allowed: tuple[str, ...]) -> Ident | None:
    """The id of a `<prefix>:<rest>` text, or None when the prefix is no id kind (then it is a bare text)."""
    if prefix in ("aiff", "moves", "file"):
        kind = prefix
        if kind not in allowed:
            raise _wrong_kind(kind, allowed, text)
        if not NUMBER.fullmatch(rest):
            raise BadId("unknown_id", f"{text} is not {_article(kind)} id: {kind}:<number> is.")
        return Ident(kind, int(rest))
    if prefix == "dup":
        if "duplicate" not in allowed:
            raise _wrong_kind("duplicate", allowed, text)
        return Ident("duplicate", _group_id(text, rest))
    if prefix == "same":
        if "question" not in allowed:
            raise _wrong_kind("question", allowed, text)
        return Ident("question", _question_id(text, rest))
    if prefix == "cand":
        if "candidate" not in allowed:
            raise _wrong_kind("candidate", allowed, text)
        source, _, sid = rest.partition(":")
        if not source or not sid:
            raise BadId("unknown_id", f"{text} is not a version id: {FORMS['candidate']} is.")
        return Ident("candidate", rest)
    if prefix in ("job", "plan", "report"):
        kind = prefix
        if kind not in allowed:
            raise _wrong_kind(kind, allowed, text)
        pattern = {"job": JOB_ID, "plan": PLAN_ID, "report": REPORT_ID}[kind]
        if not pattern.fullmatch(rest):
            raise BadId("unknown_id", f"{text} is not a {kind} id.")
        return Ident(kind, rest)
    if prefix in ("folder", "playlist"):
        if not rest:
            raise BadId("unknown_id", f"{text} names nothing: say {prefix}:<name>.")
        for kind in (prefix, "collection"):
            if kind in allowed:
                return Ident(kind, rest if kind == prefix else text)
        raise _wrong_kind(prefix, allowed, text)
    if LOCAL_KEY.fullmatch(text) or text.startswith(SERVICE_PREFIXES):
        if "track" not in allowed:
            raise _wrong_kind("track", allowed, text)
        if not rest:
            raise BadId("unknown_id", f"{text} is not a track id.")
        return Ident("track", text)
    if prefix == "local":
        raise BadId("unknown_id", f"{text} is not a track id: local:<number> is.")
    return None


def _group_id(text: str, rest: str) -> str:
    """`dup:<ids>` with the ids sorted as `models.group_id` writes them: two or more different whole numbers."""
    parts = rest.split("-")
    numbers = [int(p) for p in parts] if all(NUMBER.fullmatch(p) for p in parts) else []
    if len(numbers) < 2 or len(set(numbers)) != len(numbers):
        raise BadId("unknown_id", f"{text} is not a duplicate group id: dup: and two or more file ids joined by - is.")
    return "dup:" + "-".join(str(n) for n in sorted(numbers))


def _question_id(text: str, rest: str) -> str:
    """`<song key>~<own key>`, split at the last `~`: an own key is always `local:<n>`, a song key may hold anything."""
    song, sep, own = rest.rpartition("~")
    if not sep or not song or not LOCAL_KEY.fullmatch(own):
        raise BadId("unknown_id", f"{text} is not a question id: same:<song>~local:<n> is.")
    return rest


def _path_like(text: str) -> bool:
    return "/" in text or text.startswith("~")


def _bare(text: str, allowed: tuple[str, ...]) -> Ident:
    """A text with no id prefix: a word (`last`, `current`, `all`), a path, a name, a bare Spotify id."""
    if text == "-" and "track" in allowed:
        return Ident("track", "-")
    if text == "last" and "report" in allowed:
        return Ident("report", "last")
    if text == "current" and "job" in allowed:
        return Ident("job", "current")
    if text in COLLECTION_WORDS and "collection" in allowed:
        return Ident("collection", text)
    if REPORT_ID.fullmatch(text) and "report" in allowed:
        return Ident("report", text)
    if _path_like(text):
        if "track" in allowed or "file" in allowed:
            return Ident("path", text)
        if "folder" in allowed:
            return Ident("folder", text)
        if "collection" in allowed:
            return Ident("collection", f"folder:{text}")
    else:
        if "track" in allowed and SPOTIFY_ID.fullmatch(text):
            return Ident("track", text)
        if "playlist" in allowed:
            return Ident("playlist", text)
    raise _not_an_id(text, allowed)

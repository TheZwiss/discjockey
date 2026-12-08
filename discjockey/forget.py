"""Forgetting a song (issue 51, plan `docs/2026-12-08-issue51-dont-want-plan.md` §2.1): the one place that knows what
"I don't want this song any more" does to the records. Don't want it (`missing.dont_want`, for a song whose file is
missing) and Move to Trash (`trash.py`, for one whose file is there) both end here, so the two cannot drift.

Forgetting a song:
- removes its entry from `state["tracks"]` (`db.save` then deletes the released file row, the aliases and the answers
  naming it: the song's answers, rejected sources and rekordbox check go for good);
- for a song in a playlist, adds a Never download entry that carries every playlist token the song was known by
  (D4): once the record is gone nothing else knows that tokens X, Y and Z were one song, and the planner and the views
  map each of them to the entry's key (`planner._resolve`, `views._resolver`), so the sync leaves the song out, the
  Sync page's undo finds it and the user's own file is never linked to a song they said they don't want;
- deletes the song's parked better version in `Upgrades ready/` after the save (Discjockey's own download, never
  placed in the library: the one file this module deletes, and `library.delete_parked` refuses any other path).

`forget` changes the snapshot and does not save; `apply` saves, deletes, logs and rewrites the not-lossless list. No
music file of the user's is touched here: the caller has moved it (Trash) or it was never there (missing).
"""
from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from . import library, ops, report as rep
from .models import is_own

PARKED_LEFT = "Its parked file could not be deleted, so it was left alone."


@dataclass(frozen=True)
class Forgotten:
    """One forgotten song: its `key`, its entry `before` it went (a copy, for the log), the `never_key` it went on
    Never download under (None: it was in no playlist) and the `parked` file of its better version, to delete after
    the save (None: none waited)."""
    key: str
    before: dict
    never_key: str | None
    parked: str | None


def tokens(key: str, e: Mapping) -> list[str]:
    """Every playlist token of a song, its key first: the key (a playlist song's own token; an own song's `local:<n>`
    is no token) and the non-own aliases, each once. An own song linked to a playlist song holds the playlist tokens in
    `aliases` (the planner adds them when it links)."""
    found = [t for t in (key, *(e.get("aliases") or [])) if not is_own(t)]
    return list(dict.fromkeys(found))


def goes_on_never(key: str, e: Mapping) -> bool:
    """Whether forgetting the song puts it on Never download: it is in a playlist and holds a playlist token (an own
    song linked to a playlist song holds them in `aliases`; one in a playlist with none cannot be left out of a sync
    that never names it)."""
    return bool(e.get("in_playlists")) and bool(tokens(key, e))


def never_entry(key: str, e: Mapping, today: date | str) -> tuple[str, dict] | None:
    """The Never download entry a song goes on when it is forgotten: `(never_key, {artist, title, folder, at, tokens})`,
    keyed by the song's playlist token (an own song linked to a playlist song: its first playlist token). None for a
    song that `goes_on_never` not."""
    if not goes_on_never(key, e):
        return None
    held = tokens(key, e)
    at = today if isinstance(today, str) else today.isoformat()
    return held[0], {"artist": e.get("artist"), "title": e.get("title"), "folder": e.get("folder"), "at": at,
                     "tokens": held}


def forget(state: dict, keys: Sequence[str], today: date | str) -> list[Forgotten]:
    """Forgets each song of `keys` in the snapshot `state`: its entry leaves `state["tracks"]` and a song in a playlist
    gets (or, when its key already has one, replaces and merges the tokens of) its Never download entry; an own song
    linked to a playlist song that is already on Never download under its own key moves that entry to the playlist token. Returns one
    `Forgotten` per song in the order given (a key twice counts once, a key no song has is left out). Does not save."""
    out: list[Forgotten] = []
    never = state.setdefault("never", {})
    for key in dict.fromkeys(keys):
        e = (state.get("tracks") or {}).get(key)
        if e is None:
            continue
        before = copy.deepcopy(e)
        entry = never_entry(key, before, today)
        if entry is not None:
            never_key, data = entry
            kept = (never.get(never_key) or {}).get("tokens") or []
            if never_key != key and key in never:  # an own song already on Never download under its own key
                kept = [*kept, *(never.pop(key).get("tokens") or [])]
            data["tokens"] = list(dict.fromkeys([*data["tokens"], *kept]))
            never[never_key] = data
        del state["tracks"][key]
        up = before.get("upgrade") or {}
        out.append(Forgotten(key, before, entry[0] if entry else None, up.get("file") or None))
    return out


def apply(paths: library.Paths, state: dict, forgotten: Sequence[Forgotten], *, when: datetime, what: str,
          notes: Mapping[str, str] | None = None) -> None:
    """Writes what `forget` changed, under the caller's library lock: one `save_state`, then each parked better version
    is deleted (`library.delete_parked`; a record pointing outside `Upgrades ready/`, or a file that cannot be deleted,
    leaves that file alone and the log says so), then one `ops.log_operation` per song named `what` (`notes`: song key -> the line's message), then the
    not-lossless list is written again (the forgotten songs leave it). Nothing happens for no song. The save comes
    first, so a crash leaves at worst an orphan download, never a record naming a deleted file."""
    if not forgotten:
        return
    library.save_state(paths, state)
    left_alone: set[str] = set()
    for f in forgotten:
        if not f.parked:
            continue
        try:
            library.delete_parked(paths, f.parked)
        except (ValueError, OSError):  # not Discjockey's download, or not deletable: the file stays where it is
            left_alone.add(f.key)
    for f in forgotten:
        message = " ".join(m for m in ((notes or {}).get(f.key), PARKED_LEFT if f.key in left_alone else None) if m)
        ops.log_operation(paths, when, f.key, f.before, what, "done", message)
    rep.write_not_lossless(paths, state)

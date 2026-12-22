"""The track page (issue 39, design §4.2): `track show` prints the window's details panel as a page: the verdict (the
payload's `quality_line`, `quality_label` and `quality_text`), the cutoff sentence (`cutoff_text`, the engine's words
for where the highs end; `cutoff` is the same as the window's card splits it), then the current file's facts under the window's own labels, and, for a song whose file waits as missing,
the engine's lines about it (`missing.line`, `hint`, `will`, `words`). Nothing is worded here: the page prints what
the payload carries. `generic.rest` prints every other field under "More". The raw facts that the words above stand
for (`cutoff_hz`, `quality`, `status`, `source`, `source_how`, `file_state`), the window's shorter forms of what the
page prints whole (`place_text`, `playlists_text`, `file_name`, `source_url_text`) and the record's `rev` come back with
`--verbose`. So does what `decision` repeats of the song: its item is a to-do row, with the song's own facts again."""
from __future__ import annotations

from collections.abc import Mapping

from . import generic
from .layout import Page, Row, Section

WORDED = {"track_id", "artist", "title", "quality_label", "quality_text", "quality_line", "cutoff", "cutoff_text", "format_line",
          "source_full", "source_format_line", "source_how_text", "playlists", "added", "path", "place",
          "file_state_text"}
# facts the words on the page stand for, and the window's cut forms of what the page prints whole: `--verbose`
RAW = {"cutoff_hz", "quality", "status", "source", "source_name", "source_how", "file_state", "rev", "place_text",
       "playlists_text", "file_name", "source_url_text"}


def _rows(t: Mapping, labels: tuple[tuple[str, str], ...]) -> list[Row]:
    return [Row(label, generic.cell(t[key])) for key, label in labels if t.get(key) is not None]


def _decision(track: Mapping) -> dict:
    """`decision` as the page says it: its item's own words (a check's steps, a duplicate group's files), not the facts
    of the song the page has said, nor an id twice."""
    decision = track["decision"]
    said = {k: v for k, v in decision.items() if not (k == "item_id" and v == track["track_id"])}
    if "item" in said:
        said["item"] = {k: v for k, v in decision["item"].items()
                        if not (k in track and track[k] == v) and not (k == "track_id" and v == decision["item_id"])}
    return said


def page(payload: Mapping, *, message: str | None = None, verbose: bool = False, limit: int = generic.DEFAULT_LIMIT,
         offset: int = 0) -> Page:
    t = payload.get("track")
    if not isinstance(t, Mapping):
        return generic.page(payload, message=message, verbose=verbose, limit=limit, offset=offset)
    quality = _rows(t, (("quality_label", "Rating"), ("quality_text", "Meaning"), ("quality_line", "Verdict"),
                        ("cutoff_text", "Cutoff")))
    current = _rows(t, (("format_line", "Format"), ("source_full", "Source"), ("source_format_line", "Made from"),
                        ("source_how_text", "How it was found"), ("playlists", "Playlists"), ("added", "Added"),
                        ("place", "Folder"), ("path", "File")))
    if t.get("file_state") is not None:  # the words say why a file isn't there; a file that is says "here"
        current.append(Row("File state", generic.cell(t.get("file_state_text") or t["file_state"])))
    sections = [Section(None, [Row("Id", t["track_id"]), *quality])]
    if current:
        sections.append(Section("Current file", current))
    if isinstance(t.get("missing"), Mapping):  # a file that waits as missing: the engine's lines, not the raw keys
        sections.append(Section("Missing", _rows(t["missing"], (("line", "Status"), ("hint", "What to do"),
                                                                 ("label", "Button"), ("will", "Will"),
                                                                 ("words", "Held back"),
                                                                 ("in_missing_files", "In To-do")))))
    if verbose:  # everything is printed: a field the page skips as null says "none" under "More"
        placed = {k for k in WORDED if t.get(k) is not None}
    else:  # `--verbose` prints the raw keys of the missing file too
        placed = WORDED | RAW | ({"missing"} if isinstance(t.get("missing"), Mapping) else set())
    if not verbose and t.get("decision"):
        t = {**t, "decision": _decision(t)}
    sections += generic.rest(t, placed, verbose=verbose, limit=limit, offset=offset)
    return Page(f"{t['artist']} - {t['title']}", sections)

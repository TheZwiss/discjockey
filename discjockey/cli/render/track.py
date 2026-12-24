"""The track page (issue 39, design §4.2): `track show` prints the window's details panel as a page. In order: the song
and its verdict, the file (`Current file`; `Song` for one without a file) and what Convert makes of it (`AIFF`), the
engine's lines for a file that waits as missing, `Waiting for you` (the song's `decision`: a check's steps in rekordbox
and, under its own head, what the check's step replaced; a duplicate group's files; or a parked better version), the
buttons with their command lines (`Actions`) and its `Links`. Nothing is worded here: the page lays out what the payload
carries. `generic.rest` prints whatever else it holds under `More`, without its empty fields, and without the facts the
words above stand for (`RAW`): those, and every other raw field, come back with `--verbose`."""
from __future__ import annotations

from collections.abc import Mapping

from . import generic
from .layout import Page, Row, Section
from .todo import kept_note, second_button

# facts the page prints as its own rows
WORDED = {"track_id", "artist", "title", "quality_label", "quality_text", "quality_line", "cutoff", "cutoff_text",
          "format_line", "source_full", "source_format_line", "source_how_text", "playlists", "added", "duration_s",
          "isrc", "place", "path", "file_state_text", "next_qobuz_check_text", "rejected_sources", "in_todo", "actions",
          "bought_name_text"}
# facts the words on the page stand for, and what only the window draws with: `--verbose`
RAW = {"cutoff_hz", "quality", "status", "source", "source_name", "source_how", "file_state", "rev", "place_text",
       "playlists_text", "file_name", "source_url", "source_url_text", "folder", "cover_url", "audio_url",
       "sound_checked", "in_playlists", "in_playlist_count", "own", "hidden", "upgrade_ready", "bought_name",
       "next_qobuz_check", "upgrade", "decision", "aiff", "missing", "track_link", "buy_links", "wait_mark"}
FILE_COLUMNS = (("path", "Path"), ("quality_label", "Quality"), ("in_playlist", "In playlist"))


def _rows(source: Mapping, labels: tuple[tuple[str, str], ...]) -> list[Row]:
    """A row for each of `labels` (field, heading) that has something to say."""
    return [Row(label, generic.cell(source[key])) for key, label in labels if source.get(key) not in (None, [], "")]


def _head(track: Mapping) -> list[Row]:
    mark = track.get("wait_mark") or {}  # a song without a file is headed by what it waits for, as the window heads it
    rating = " · ".join(v for v in (mark.get("text") or track.get("quality_label"), track.get("quality_text")) if v)
    return [Row("Id", track["track_id"]), *([Row("Rating", rating)] if rating else []),
            *_rows(mark, (("tip_text", "Status"),)),
            *_rows(track, (("quality_line", "Verdict"), ("cutoff_text", "Cutoff")))]


def _current(track: Mapping, verbose: bool) -> Section | None:
    shown = dict(track)
    if not verbose:
        if track.get("missing"):  # the Missing section says why the file isn't there
            shown.pop("file_state_text", None)
        if not track.get("duration_s"):  # 0: the length isn't known
            shown.pop("duration_s", None)
        if track.get("decision") and not track.get("in_todo"):  # "no" beside what waits for the person would mislead
            shown.pop("in_todo", None)
    rows = _rows(shown, (("format_line", "Format"), ("source_full", "Source"), ("source_format_line", "Made from"),
                         ("source_how_text", "How it was found"), ("playlists", "Playlists"), ("added", "Added"),
                         ("duration_s", "Length in seconds"), ("isrc", "ISRC"), ("place", "Folder"), ("path", "File"),
                         ("file_state_text", "File state"), ("next_qobuz_check_text", "Next Qobuz check"),
                         ("rejected_sources", "Rejected sources"), ("in_todo", "In To-do")))
    # the drop zone's target, where the window shows one
    if verbose or any(a["id"] == "add_bought_file" for a in track.get("actions") or []):
        rows += _rows(shown, (("bought_name_text", "A bought file goes to"),))
    if track.get("hidden"):
        rows.append(Row("Hidden", generic.scalar(True)))
    return Section("Current file" if track.get("path") else "Song", rows) if rows else None


def _aiff(track: Mapping) -> Section | None:
    """The AIFF card of the file: its rows, what a Convert promises and what a lossy one costs (only beside that button:
    a decision that stands comes first), and what the CDJs refuse in it."""
    aiff = track.get("aiff")
    if not aiff:
        return None
    rows = []
    if any(a["id"] in ("convert", "rename") for a in track.get("actions") or []):
        rows += [Row(r["label"], r["text"] or " → ".join(filter(None, (r["file_name"], r["new_name"]))))
                 for r in aiff["rows"]]
        # "Becomes an AIFF file" (tone `file`) is the Becomes row above
        rows += [Row("First" if o["tone"] == "step" else "Will", o["text"])
                 for o in aiff["outcomes"] if o["tone"] != "file"]
        rows += _rows(aiff, (("lossy_text", "Note"),))
    rows += _rows(aiff.get("cdj") or {}, (("words", "CDJs"),))
    return Section("AIFF", rows) if rows else None


def _missing(track: Mapping) -> Section | None:
    """A file that waits as missing: the engine's lines and its buttons."""
    missing = track.get("missing")
    if not missing:
        return None
    rows = _rows(missing, (("line", "Status"), ("hint", "What to do")))
    if label := missing.get("label"):
        rows.append(Row("Action", generic.button_words(label)))
    rows += _rows(missing, (("will", "Will"),))
    if other := second_button(missing):
        rows.append(Row("Or don't want it", other))
    return Section("Missing", rows + _rows(missing, (("words", "Held back"),)))


def _better_version(upgrade: Mapping) -> list[Row]:
    return [Row("Better version", f"{upgrade['what']} · {upgrade['quality_line']}"), Row("Cues", upgrade["cue_text"])]


def _waiting(track: Mapping) -> list[Section]:
    """What the song waits for, the person's to act on: the decision, then a better version parked behind it."""
    decision = track.get("decision")
    if not decision:
        return []
    kind, item, upgrade = decision["kind"], decision.get("item") or {}, track.get("upgrade")
    table = None
    if kind == "check":
        check = item.get("check") or {}
        rows = _rows(item, (("detail", "Check in rekordbox"),))
        steps = check.get("person_steps") or []
        rows += [Row(str(n), step["say"]) for n, step in enumerate(steps, 1)]
        if steps:  # every step ends the same way: once they are all done
            rows += _rows(steps[0], (("then", "Then"),))
        else:
            rows += _rows(check, (("text", "Do"),))
        if note := kept_note(check):
            rows.append(Row("Note", note))
        if undo := decision["buttons"]["undo"]:  # the step's own "then" says Done's line; this one is Undo's
            rows.append(Row(undo["label"], undo["command"]))
    elif kind == "duplicate":
        rows = _rows(item, (("detail", "Duplicate"),))
        table = generic.table(item["pair"]["files"], columns=FILE_COLUMNS, limit=0)
    else:
        rows = _better_version(upgrade)
    sections = [Section("Waiting for you", rows, table)]
    if replaced := decision.get("replaced"):
        sections.append(_replaced(replaced))
    if upgrade and kind != "upgrade":
        sections.append(Section("Waiting after that", _better_version(upgrade)))
    return sections


def _replaced(replaced: Mapping) -> Section:
    """What a check's step replaced: the window's card, its lines and what Undo puts back."""
    title = " · ".join(filter(None, (replaced["title_text"], replaced["since_text"])))
    rows = [Row(line["name_text"], line["where_text"]) for line in replaced["files"]]
    return Section(title, rows + _rows(replaced, (("undo_text", "To go back"),)))


def _links(track: Mapping) -> Section | None:
    rows = []
    if link := track.get("track_link"):
        rows.append(Row(link["label"], link["url"]))
    rows += _rows(track, (("source_url", "Source page"),))
    rows += _rows(track.get("buy_links") or {}, (("beatport", "Beatport search"), ("bandcamp", "Bandcamp search")))
    return Section("Links", rows) if rows else None


def page(payload: Mapping, *, message: str | None = None, verbose: bool = False, limit: int = generic.DEFAULT_LIMIT,
         offset: int = 0) -> Page:
    t = payload.get("track")
    if not isinstance(t, Mapping):
        return generic.page(payload, message=message, verbose=verbose, limit=limit, offset=offset)
    actions = t.get("actions")
    sections = [Section(None, _head(t)), _current(t, verbose), _aiff(t), _missing(t), *_waiting(t),
                Section("Actions", table=generic.table(actions, verbose=verbose, limit=0)) if actions else None,
                _links(t)]
    if verbose:  # everything is printed: what the page has no row of its own for says "none" under "More"
        rest, placed = t, {k for k in WORDED if t.get(k) is not None}
    else:
        rest, placed = {k: v for k, v in t.items() if v not in (None, [], {})}, WORDED | RAW
    sections = [s for s in sections if s] + generic.rest(rest, placed, verbose=verbose, limit=limit, offset=offset)
    return Page(f"{t['artist']} - {t['title']}", sections)

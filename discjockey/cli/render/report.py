"""The run report's pages (issue 39, design §4.2): `report list` and `report show` print the generic page, except that a
run says how it ended in words (what its `end` holds, without the state's key; a crashed run with its problem as the
note), the report's id is printed once and a row's badge by its words alone. The run summary carries the id twice, bare
(`run_id`, the file's stem) and as the id commands take (`id`, `report:<stamp>`); the page keeps `id`. A badge's colour
and picture and a row's cover are how the window draws it, and `sync_rest` its button.

A run's `notes` are plain lines under its head; what one of them says is not said a second time above (the
Auto-upgrade's line, the upgrades ready).

A run's rows (`lists` and `rest`) are a section each part, headed by its title and count, with the folder Show in Finder
opens. A row says one line, its note (the whole sentence); where it has none, the window's short line (`detail_text`)
unless the row's folder or badge says that already. The window's button (`act_text`) is the column "To do". What says
the same rows a second time (`sections`, `needs_you`) and the words and orders the headings already
hold are left out. `--verbose` prints all of it."""
from __future__ import annotations

from collections.abc import Collection, Mapping

from ... import words
from . import generic
from .layout import Page, Row, Section

HIDDEN = ("run_id",  # the same fact as `id`, without its kind
          "sync_rest",  # the window's button; the note says what waits
          # said by the parts of `lists` and `rest`: the rows again, their headings' words and order, their counts
          "sections", "needs_you", "section_labels", "part_labels", "folder_order", "queued", "for_rekordbox",
          "upgrades_ready",  # the window's count; a note says what To-do has ready
          "lists", "rest", "notes")  # printed by `_parts` and `page`
# a person reads the badge's `text` and `line_text`: `row_text` is `text` with the Source column's word, and `chip` the
# window's filter
BADGE_DRAWING = ("tone", "quality", "picture", "row_text", "chip")


def _row(row: Mapping, without: Collection[str] = ()) -> Mapping:
    shown = {k: v for k, v in row.items() if k not in ("cover_url", "detail_text", "act_text") and k not in without}
    line, said = row.get("detail_text"), (row.get("folder"), (row.get("badge") or {}).get("line_text"))
    if line and not row.get("note") and line not in said:
        shown["note"] = line
    if "act_text" in row:
        shown["to_do"] = row["act_text"]
    if badge := shown.get("badge"):
        shown["badge"] = {k: v for k, v in badge.items() if k not in BADGE_DRAWING}
    return shown


def _parts(run: Mapping, limit: int, offset: int) -> list[Section]:
    """The run's rows: a section for each part of its lists, then one for each part it only counts (whose rows all are
    of the section in the heading)."""
    parts = [(part, ()) for found in run.get("lists", ()) for part in found["parts"]]
    parts += [(part, ("section",)) for part in run.get("rest", ())]
    out = []
    for part, without in parts:
        sections = generic.object_list([_row(r, without) for r in part["rows"]],
                                       f"Run › {part['title_text']} ({part['count_text']})", False, limit, offset)
        if part["path"]:
            sections[0].rows = [Row("Folder", part["path"])]
        out += sections
    return out


def _ended(run: Mapping) -> dict:
    """`ended` and `note`: how the run ended. A crash has no note of its own: its problem says what happened."""
    said, note = run.get("said"), run["end"]["note_text"]
    if said:
        note = " ".join(filter(None, (words.sentence(said["title_text"]), said["detail_text"])))
    return {"ended": run["end"]["title_text"], "note": note}


def _run(run: Mapping) -> dict:
    out = {}
    for key, value in run.items():
        if key == "end":
            out.update(_ended(run))
        elif key == "auto_upgrade" and value:
            out[key] = {k: v for k, v in value.items() if k != "line"}  # a note
        elif key not in HIDDEN:
            out[key] = value
    return out


def _shown(value: object) -> object:
    """`run` of `report show`, the `runs` of `report list`."""
    if isinstance(value, Mapping):
        return _run(value)
    return [_run(run) for run in value] if isinstance(value, list) else value


def page(payload: Mapping, *, message: str | None = None, verbose: bool = False, limit: int = generic.DEFAULT_LIMIT,
         offset: int = 0) -> Page:
    """The report as the generic page, without what is said twice or only drawn (all of it with `--verbose`)."""
    if verbose:
        return generic.page(payload, message=message, verbose=verbose, limit=limit, offset=offset)
    page = generic.page({key: _shown(value) for key, value in payload.items()}, message=message, limit=limit,
                        offset=offset)
    if run := payload.get("run"):
        if notes := run.get("notes"):  # under the run's head, the page's first section
            page.sections.insert(1, Section("Run › Notes", lines=[note["text"] for note in notes]))
        page.sections += _parts(run, limit, offset)
    return page

"""The run report's pages (issue 39, design §4.2): `report list` and `report show` print the generic page, except that a
run says how it ended in words (what its `end` holds, without the state's key; a crashed run with its problem as the
note), the report's id is printed once and a row's badge by its words alone. The run summary carries the id twice, bare
(`run_id`, the file's stem) and as the id commands take (`id`, `report:<stamp>`); the page keeps `id`. A badge's colour
and picture are how the window draws it, and `sync_rest` its button. `--verbose` prints all of it."""
from __future__ import annotations

from collections.abc import Mapping

from ... import words
from . import generic
from .layout import Page

HIDDEN = ("run_id",  # the same fact as `id`, without its kind
          "sync_rest")  # the window's button; the note says what waits
BADGE_DRAWING = ("tone", "quality", "picture")  # a person reads the badge's `text` and `line_text`


def _row(row: Mapping) -> Mapping:
    badge = row.get("badge")
    return {**row, "badge": {k: v for k, v in badge.items() if k not in BADGE_DRAWING}} if badge else row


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
        elif key not in HIDDEN:
            out[key] = value
    if "sections" in out:
        out["sections"] = {key: [_row(r) for r in rows] for key, rows in out["sections"].items()}
    if "needs_you" in out:
        out["needs_you"] = [_row(r) for r in out["needs_you"]]
    return out


def _shown(value: object) -> object:
    """`run` of `report show`, the `runs` of `report list`."""
    if isinstance(value, Mapping):
        return _run(value)
    return [_run(run) for run in value] if isinstance(value, list) else value


def page(payload: Mapping, *, message: str | None = None, verbose: bool = False, limit: int = generic.DEFAULT_LIMIT,
         offset: int = 0) -> Page:
    """The report as the generic page, without what is said twice or only drawn (all of it with `--verbose`)."""
    shown = payload if verbose else {key: _shown(value) for key, value in payload.items()}
    return generic.page(shown, message=message, verbose=verbose, limit=limit, offset=offset)

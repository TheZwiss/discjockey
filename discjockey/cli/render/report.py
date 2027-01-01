"""The run report's page (issue 39, design §4.2): `report show` prints the generic page, except that the report's id is
printed once and a row's badge by its words alone. The run summary carries the id twice, bare (`run_id`, the file's
stem) and as the id commands take (`id`, `report:<stamp>`); the page keeps `id`. A badge's colour and picture are how
the window draws it. `--verbose` prints all of it."""
from __future__ import annotations

from collections.abc import Mapping

from . import generic
from .layout import Page

HIDDEN = ("run_id",)  # the same fact as `id`, without its kind
BADGE_DRAWING = ("tone", "quality", "picture")  # a person reads the badge's `text` and `line_text`


def _row(row: Mapping) -> Mapping:
    badge = row.get("badge")
    return {**row, "badge": {k: v for k, v in badge.items() if k not in BADGE_DRAWING}} if badge else row


def _run(run: Mapping) -> dict:
    out = {k: v for k, v in run.items() if k not in HIDDEN}
    if "sections" in out:
        out["sections"] = {key: [_row(r) for r in rows] for key, rows in out["sections"].items()}
    if "needs_you" in out:
        out["needs_you"] = [_row(r) for r in out["needs_you"]]
    return out


def page(payload: Mapping, *, message: str | None = None, verbose: bool = False, limit: int = generic.DEFAULT_LIMIT,
         offset: int = 0) -> Page:
    """The report as the generic page, without what is said twice or only drawn (all of it with `--verbose`)."""
    shown = payload if verbose else {key: _run(value) if isinstance(value, Mapping) else value
                                     for key, value in payload.items()}
    return generic.page(shown, message=message, verbose=verbose, limit=limit, offset=offset)

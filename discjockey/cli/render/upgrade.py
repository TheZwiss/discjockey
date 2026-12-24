"""The pages of `upgrade apply`, `upgrade discard` and `track undo` (issue 39, design §4.2): the generic page, without
what the dry run holds for the window. The selection panel's card, buttons, ids and before-line, and the question Discard
and Undo ask (with the reason why nothing can be undone), say again what the rows say (state, reason, message, the
counts), and the Terminal asks in its own words (`needs_yes`). A row of an upgrade's dry run has one thing only the
window's words say: why a skipped song stays (`what_text`), which is the page's Reason. `--verbose` and `--json` keep
every field."""
from __future__ import annotations

from collections.abc import Mapping

from . import generic
from .layout import Page

WINDOW_FIELDS = ("ids", "ways", "discard", "before_text", "confirm", "why_text")
WINDOW_ITEM_FIELDS = ("what_text", "dim")


def _row(item: Mapping) -> dict:
    """One row without the window's fields. A skipped row of an upgrade's dry run keeps its `what_text` as the words of
    its `reason` (`reason_text`, which the generic table prints in the raw key's place); a planned row's `what_text`
    only says the way again."""
    row = {}
    for key, value in item.items():
        if key not in WINDOW_ITEM_FIELDS:
            row[key] = value
        if key == "reason" and "what_text" in item:
            row["reason_text"] = item["what_text"] if item["state"] == "skipped" else None
    return row


def page(payload: Mapping, *, headline_key: str | None = None, message: str | None = None, verbose: bool = False,
         limit: int = generic.DEFAULT_LIMIT, offset: int = 0) -> Page:
    """The answer as the generic page, without the window's fields (all of them with `--verbose`); the write's own
    result has none of them."""
    shown = payload if verbose else {key: value for key, value in payload.items() if key not in WINDOW_FIELDS}
    if not verbose and "items" in shown:
        shown["items"] = [_row(item) for item in shown["items"]]
    return generic.page(shown, headline_key=headline_key, message=message, verbose=verbose, limit=limit, offset=offset)

"""The pages of `upgrade apply`, `upgrade discard` and `track undo` (issue 39, design §4.2): the generic page, without
what the dry run holds for the window. The selection panel's card, buttons, ids, row words and before-line, the question
Discard and Undo ask (with the reason why nothing can be undone) and Done and Undo of the checks say again what the rows
say (state, reason, message, the counts), and the Terminal asks in its own words (`needs_yes`); `--verbose` and `--json`
keep them."""
from __future__ import annotations

from collections.abc import Mapping

from . import generic
from .layout import Page

WINDOW_FIELDS = ("ids", "ways", "discard", "before_text", "confirm", "why_text", "buttons")
WINDOW_ITEM_FIELDS = ("what_text",)


def page(payload: Mapping, *, headline_key: str | None = None, message: str | None = None, verbose: bool = False,
         limit: int = generic.DEFAULT_LIMIT, offset: int = 0) -> Page:
    """The answer as the generic page, without the window's fields (all of them with `--verbose`); the write's own
    result has none of them."""
    shown = payload if verbose else {key: value for key, value in payload.items() if key not in WINDOW_FIELDS}
    if not verbose and "items" in shown:
        shown["items"] = [{k: v for k, v in item.items() if k not in WINDOW_ITEM_FIELDS} for item in shown["items"]]
    return generic.page(shown, headline_key=headline_key, message=message, verbose=verbose, limit=limit, offset=offset)

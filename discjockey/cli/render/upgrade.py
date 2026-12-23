"""The pages of `upgrade apply` and `upgrade discard` (issue 39, design §4.2): the generic page, without what the dry
run holds for the window's selection panel. The panel's card, buttons, ids, row words and before-line say again what the
rows say (state, reason, the counts); `--verbose` and `--json` keep them."""
from __future__ import annotations

from collections.abc import Mapping

from . import generic
from .layout import Page

WINDOW_FIELDS = ("ids", "ways", "discard", "before_text")
WINDOW_ITEM_FIELDS = ("what_text",)


def page(payload: Mapping, *, headline_key: str | None = None, message: str | None = None, verbose: bool = False,
         limit: int = generic.DEFAULT_LIMIT, offset: int = 0) -> Page:
    """The answer as the generic page, without the panel's fields (all of them with `--verbose`); the write's own
    result has none of them."""
    shown = payload if verbose else {key: value for key, value in payload.items() if key not in WINDOW_FIELDS}
    if not verbose and "items" in shown:
        shown["items"] = [{k: v for k, v in item.items() if k not in WINDOW_ITEM_FIELDS} for item in shown["items"]]
    return generic.page(shown, headline_key=headline_key, message=message, verbose=verbose, limit=limit, offset=offset)

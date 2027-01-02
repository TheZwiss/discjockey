"""The generic printer (issue 39, plan v2 §3.1; design R30: a headline is the verdict or the state): turns any payload
into a page, so a command needs no renderer of its own. A headline (`message`, else the field the payload's shape marks
with `F(..., headline=True)` (`render.headline_key` reads it; `status --ready`'s `ready_text`, `rekordbox status`'s
`state_text`), else the payload's `headline`, else its own `text`; never an unmarked `<fact>_text`, which is one fact's
words and not the page's verdict), scalars as label/value rows (a
`<fact>` with a `<fact>_text` prints the words, the raw fact only with `--verbose`; a fact whose words are null prints
itself, never "none": `blocked: false` with `blocked_text: null` is one row "Blocked  no"), lists of objects as
tables in payload order (`--limit` rows, default 200, `--offset`, a count line), nested objects as sections. What a
table row carries nested is never one cell: an object of only scalars is columns (`Removal action`, `Track link url`);
an object of objects or a list of objects prints under the table as its own section or table, headed by the table's
name and the row's first words. A hand page names the top-level fields it
places; `rest(payload, placed)` prints the others under "More". Labels are field names in words until the window's
labels are carried over.

`leaves(value)` is every scalar of a payload as this printer writes it: the test T7' (every leaf of `data` occurs in
the text with `--verbose`) walks it. Pages may reorder and word, never drop."""
from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence

from ... import words
from ...hub.shapes.cli import Blocks
from ...hub.shapes.common import Action, ByQuality, Outcome
from ...hub.shapes.library import DashboardFolder, DashboardLossless, DashboardReady, Estimate
from ...hub.shapes.setup import AiffPlan, AiffPlanKind, AiffPlanSpace, Candidate
from ...hub.shapes.todo import (CompareLine, FileSide, FreeDownload, QuestionPair, QuestionPairTrack, SwitchResult,
                              TrackLink)
from .layout import Page, Row, Section, Table

DEFAULT_LIMIT = 200
TEXT = "_text"
# words for a fact no other field carries, and the label each takes: where a run's file comes from, which song of a sync
# is in work, and how long a download or a run still takes
FACTLESS_TEXTS = {"from_text": "From", "position_text": "Position", "left_text": "Time left"}
# fields only `--verbose` prints: a record's revision; what a command prints already (a problem's `said` and
# `login_block` beside `message` and `blocked_text`, a holder's `text` as a sentence, a collection row's `favourite`
# beside the Favourites list); and what only the window works with (how it selects: a To-do group's `multi`; a
# collection row's addresses for Show in Finder and the switches around it, `reveal_path` and `around`, and the words
# its crate search adds, `search_words`); and the window's short forms of numbers the page prints (the Library strip's
# To-do words beside `to_do` and `not_lossless`, its line under the share and its quality bar in words beside
# `by_quality` and `songs`, the count in the head over a playlist's other files). A raw fact whose
# words are among these prints itself. A To-do group's head button (`head_action`) is null in most groups; the To-do page
# prints it under Actions. And a row's dimming (`dim`, `dim_text`): it says again what `enabled`,
# `in_playlists` and `file_state` say. And the words of a duplicate group's buttons (`keep_text` of a file,
# `keep_all_text` and its hint): the command line takes `duplicate keep`, and they restate the files' own facts. And the
# filter strips of To-do and the Library (`filters`): their counts are under Chips, the rest is drawing. A "how many"
# choice's short words on its chip (`chip_text`, beside `label`), the kept choices it means now (`stands_for`) and what
# it does (`outlook`): a block and a table of every section per choice would bury the plan
VERBOSE_ONLY = frozenset({"rev", "said", "login_block", "sentence_text", "multi", "favourite", "reveal_path", "around",
                          "search_words", "to_do_text", "to_do_tip_text", "lossless_share_text",
                          "by_quality_text", "also_count_text", "dim", "dim_text", "head_action", "keep_text",
                          "keep_all_text", "keep_all_hint_text", "filters",
                          # a dry run's and a result's own words, again: the ids are the items that will run, `why_text`
                          # their rows' words and `none_text` the line, `n_skipped` counts `skipped`
                          "ids", "none_text", "why_text", "n_skipped",
                          # an undo's line for the songs that did not go back: the rows say each
                          "not_undone_text",
                          # how a batch ended, as a page says it (`BatchEnd`): the message and the rows say it here
                          "end",
                          # the window's own cue to start its automatic read: no command reads by itself
                          "auto_read_due",
                          # a run's start in few words ("Today 21:47"): the plain page prints the time itself (`started`,
                          # and a move batch's `at`)
                          "when_text",
                          # how long a run took in few words ("24 min"): `duration_s` is printed itself
                          "took_text",
                          "chip_text", "stands_for", "outlook",
                          # the column's Sync switches and their tooltips: tables headed by ids that only say again which
                          # rows are on (`sync scope show`) and what the groups of the plan hold
                          "switches", "collections_text",
                          # the Dashboard's weekly checks: the ready plan's counts say them
                          "next_checks"})
# a file of a question or a duplicate group (`FileSide`): its name, folder and format are in `path` already, and which
# file the panel picks the pair says (`recommended`). Known by the file's keys: `name` and `recommended` say other
# things elsewhere
FILE_KEYS = frozenset(FileSide.__annotations__)
FILE_REPEATS = frozenset({"name", "folder_text", "format_text", "recommended"})
# "Is this the same song?" (`QuestionPair`): its lines put the song beside the file, name by name, length by length and
# place by place, and mark the line the why is about, so the pair's `why` and `delta_s`, the song's own fields and the
# file's names and length are said by them (and the why in words by the item's detail). A question's file is the one
# bare `FileSide`; a duplicate's files carry more keys
PAIR_KEYS = frozenset(QuestionPair.__annotations__)
PAIR_REPEATS = frozenset({"why", "delta_s"})
SONG_KEYS = frozenset(QuestionPairTrack.__annotations__)
SONG_REPEATS = frozenset({"artist", "title", "duration_s", "folder"})
QUESTION_FILE_REPEATS = frozenset({"artist", "title", "duration_s"})
# the columns of those lines, under the words the window heads them with
LINE_KEYS = frozenset(CompareLine.__annotations__)
LINE_HEADERS = {"key": "Line", "song_text": "Playlist song", "file_text": "Your file"}
# a song's page (`TrackLink`): one row, its words and the address, as `track show` prints it
LINK_KEYS = frozenset(TrackLink.__annotations__)
# a To-do item (known by its `item_key`): the row's name, second line and badge are its artist, title, folder, detail and
# quality again, and the key is how the window tells the rows apart
ITEM_REPEATS = frozenset({"item_key", "name", "sub", "badge"})
# a row's away mark says its `file_state` again (a Library row, a To-do item; a count of rekordbox's `away` tracks does
# not stand beside a `file_state`)
AWAY_REPEATS = frozenset({"away"})
# a row of the Sync plan (`PreviewAction`, known by these keys): `why` says its kind and reason again. Its `section` is
# printed only when some row stands under another one than its folder (`_columns`), and the plan's `sections` are the
# order the window draws the rows in, which their folders and `left_out` already say
PREVIEW_ROW_KEYS = frozenset({"why", "kind", "reason", "to_dir"})
PREVIEW_ROW_REPEATS = frozenset({"why"})
PREVIEW_KEYS = frozenset({"presets", "default_how_many", "sections"})  # the preview itself, by its own keys
# what its page says without `--verbose` some other way, or not at all: the plan's sections and the two switchable kinds
# (under the groups and Kinds); the words that point at the window's switches (`sync scope show` says what is off) and
# at its chips' ✦ (the limit is under Estimate); the count of the notes (they are printed); and the line under "Up to
# date" (Folders and In playlists)
PREVIEW_REPEATS = frozenset({"sections", "weekly_kinds", "left_out_where_text", "limits_text", "notes_text",
                             "up_to_date_text"})
# Auto-upgrade before a start (`SyncPreviewAutoUpgrade`, known by its `start_note`): the sentences for each state of
# rekordbox are the window's to pick from; `start_note` says the one that holds
AUTO_PREVIEW_REPEATS = frozenset({"place_notes", "notes"})
# the event that names a download's source (`events.SourceChosen`, in `job show`'s table of events): its line says the
# source and how it was found
SOURCE_CHOSEN_KEYS = frozenset({"from_text", "query_kind"})
SOURCE_CHOSEN_REPEATS = frozenset({"source", "source_name", "query_kind"})
# the Dashboard's plan that is ready (`DashboardReady`): `status` says the next sync in one line (`_ready_parts`), and the
# facts that line holds are said by it. The estimate and `actions` count the whole plan, switched-off rows included
READY_KEYS = frozenset(DashboardReady.__annotations__)
NEXT_SYNC_KEYS = ("run_tracks", "time_value_text", "time_unit_text", "limit_reached", "blocked_text", "up_to_date_text")
READY_REPEATS = frozenset(Estimate.__annotations__) | {"actions", *NEXT_SYNC_KEYS}
DAY_KEYS = frozenset({"day_bar", "limits_text", "limits_tip_text"})  # its day card, said in lines of their own
# the Dashboard's lossless tile and folder bars (`_lossless_parts`, `_folder_parts`)
LOSSLESS_KEYS = frozenset(DashboardLossless.__annotations__)
FOLDER_KEYS = frozenset(DashboardFolder.__annotations__)
# the result of a switch job (`SwitchResult`): a toast's heading says `words` and the rows again
SWITCH_KEYS = frozenset(SwitchResult.__annotations__)
SWITCH_REPEATS = frozenset({"title_text"})
# a kind of the Sync plan (`PlanKind`): its label stands for the key, and the tooltip, the why words and the ⊘ are the
# page's; its weekly pair only says again two of the kinds (`sync scope show` says their switches), and the counts by
# kind are the kinds' table (with the switches' collections taken into account)
PLAN_KIND_KEYS = frozenset({"key", "label", "tip_text", "why_text", "count", "off", "can_never"})
PLAN_KIND_REPEATS = frozenset({"key", "tip_text", "why_text", "can_never"})
PLAN_KIND_HEADERS = {"label": "Kind", "off": "Switched off"}
# an AIFF plan (`AiffPlan`): the lines its panel puts over it say the scope and the totals again, the dry run's message
# says how many files and why none, the originals' line says their size, and the tone is the window's colour of the
# button's reason. Its empty lines (no format for clean names, no room needed) are not printed
AIFF_PLAN_KEYS = frozenset(AiffPlan.__annotations__)
# (and `left_text` there is the title a page puts over the files left, which `skipped` or `waiting` count: no time, so
# `--verbose` keeps its own name)
AIFF_PLAN_REPEATS = frozenset({"title_text", "sub_text", "empty_text", "blocked_tone", "superseded_bytes", "total",
                               "left_text"})
AIFF_PLAN_HEADERS = {"left_text": "Left text"}
# a drive's room (`AiffPlanSpace`): its words name the drive and the bytes, and a drive that is too full blocks the run
# with its own words
AIFF_SPACE_KEYS = frozenset(AiffPlanSpace.__annotations__)
AIFF_SPACE_REPEATS = frozenset({"drive", "needed", "enough"})
AIFF_SPACE_HEADERS = {"needs_text": "Room"}
# the lines of what a confirmation promises (a list of `Outcome`): the tone is the window's colour of each
OUTCOME_KEYS = frozenset(Outcome.__annotations__)
BY_QUALITY_KEYS = frozenset(ByQuality.__annotations__)  # a count per quality (`_counted`)
# a kind of a plan's files (`AiffPlanKind`): its words stand for the id, under the heading "Kind"
AIFF_KIND_KEYS = frozenset(AiffPlanKind.__annotations__)
AIFF_KIND_REPEATS = frozenset({"kind"})
AIFF_KIND_HEADERS = {"label": "Kind"}
# a free download (`FreeDownload`): whether it is SoundCloud's own button is said by its hint
FREE_KEYS = frozenset(FreeDownload.__annotations__)
FREE_REPEATS = frozenset({"direct"})
FREE_HEADERS = {"hint_text": "About"}
# a To-do group's count is the number of rows listed under it (known by its `items` and `hint`)
GROUP_REPEATS = frozenset({"n"})
# a version of "Wrong song?" (`Candidate`): its tones are the window's colours of the columns Matches and Length ok;
# Current and Rejected say whether it can be used and, beside Artist, the row's second line; Can preview says why ▶ is off
CANDIDATE_KEYS = frozenset(Candidate.__annotations__)
CANDIDATE_REPEATS = frozenset({"length_tone", "match_tone", "can_use", "no_preview_text", "line_text"})
# a button's row (`Action`): `id` and `primary` only say how the window draws it, a person reads its words and command
# under headings of their own; a tip or a block no button has gets no column, and a button without one an empty cell
BUTTON_KEYS = frozenset(Action.__annotations__)
BUTTON_DRAWING = frozenset({"id", "primary"})
BUTTON_HEADERS = {"label": "Action", "tip_text": "What it does"}
# what the running jobs keep from starting (`Blocks`, `status` and `job_status`): worth its lines only while something is
BLOCKS_KEYS = frozenset(Blocks.__annotations__)
# fields that are not printed when they say the `message` of the same object word for word
REPEATS_MESSAGE = frozenset({"blocked_text"})


# a field name whose words the field name alone does not make (Missing files' `all.dont_want`, the sidebar's `todo` count)
LABELS = {"dont_want": "Don't want it", "todo": "To-do", "to_do": "To-do", "in_todo": "In To-do",
          "not_lossless_in_todo": "Not lossless in To-do", "format_text": "Format", "scope_tracks": "To sync",
          "scope_text": "Scope", "left_out_text": "Left out"}


def label(key: str) -> str:
    """A field name in words: `scanned_at` is "Scanned at"."""
    if key in LABELS:
        return LABELS[key]
    words = key.replace("_", " ").replace(".", " ").strip()  # a "." is a flattened object's key (`removal.action`)
    return words[:1].upper() + words[1:]


def _header(key: str, keys: Collection[str], verbose: bool) -> str:
    """The label of the field `key` of an object with these keys. A `<fact>_text` that stands for its fact takes the
    fact's label; one of `FACTLESS_TEXTS`, where no field of its fact stands beside it, the label listed there."""
    fact = key.removesuffix(TEXT)
    if key in FACTLESS_TEXTS and fact not in keys:
        return FACTLESS_TEXTS[key]
    return label(fact if fact != key and fact in keys and not verbose else key)


def button_words(words: str) -> str:
    """A button's words on a plain page, without the trailing "…" that says in the window that it asks first."""
    return words.removesuffix("…")


def scalar(value: object) -> str:
    """A scalar as the printer writes it: yes / no, none, the number or the text, its lines joined by " · " (a
    tooltip's lines: a line break would break the table)."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).replace("\n", " · ")


def cell(value: object) -> str:
    """Any value on one line: a list joined by commas (a list of sentences, each ending in `.`, `!` or `?`, by a space:
    a comma after a full stop reads as a typo), an object as `key: value` pairs."""
    if isinstance(value, Mapping):
        return ", ".join(f"{k}: {cell(v)}" for k, v in value.items()) or "none"
    if isinstance(value, Sequence) and not isinstance(value, str):
        sentences = bool(value) and all(isinstance(v, str) and v.endswith((".", "!", "?")) for v in value)
        return (" " if sentences else ", ").join(cell(v) for v in value) or "none"
    return scalar(value)


def leaves(value: object) -> Iterator[str]:
    """Every scalar inside `value`, as `scalar` writes it."""
    if isinstance(value, Mapping):
        for v in value.values():
            yield from leaves(v)
    elif isinstance(value, Sequence) and not isinstance(value, str):
        for v in value:
            yield from leaves(v)
    else:
        yield scalar(value)


def _is_object_list(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, str) and bool(value) and all(
        isinstance(v, Mapping) for v in value)


def _hidden(key: str, verbose: bool) -> bool:
    """A field `--verbose` alone prints, by its name or as a flattened column of it (`said.title_text`)."""
    return not verbose and key.split(".")[0] in VERBOSE_ONLY


def _repeats(keys: Collection[str], verbose: bool) -> frozenset:
    """The fields of an object with these keys that only say again what it says elsewhere (without `--verbose`)."""
    if verbose:
        return frozenset()
    keys = frozenset(keys)
    return ((FILE_REPEATS if FILE_KEYS <= keys else frozenset()) | (ITEM_REPEATS if "item_key" in keys else frozenset())
            | (QUESTION_FILE_REPEATS if keys == FILE_KEYS else frozenset())
            | (PAIR_REPEATS if keys == PAIR_KEYS else frozenset())
            | (SONG_REPEATS if keys == SONG_KEYS else frozenset())
            | (FREE_REPEATS if keys == FREE_KEYS else frozenset())
            | (CANDIDATE_REPEATS if keys == CANDIDATE_KEYS else frozenset())
            | (AWAY_REPEATS if "file_state" in keys else frozenset())
            | (AIFF_PLAN_REPEATS if keys == AIFF_PLAN_KEYS else frozenset())
            | (AIFF_KIND_REPEATS if keys == AIFF_KIND_KEYS else frozenset())
            | (AIFF_SPACE_REPEATS if keys == AIFF_SPACE_KEYS else frozenset())
            | (GROUP_REPEATS if {"items", "hint"} <= keys else frozenset())
            | (PREVIEW_ROW_REPEATS if PREVIEW_ROW_KEYS <= keys else frozenset())
            | (SWITCH_REPEATS if SWITCH_KEYS <= keys else frozenset())
            | (PLAN_KIND_REPEATS if keys == PLAN_KIND_KEYS else frozenset())
            | (SOURCE_CHOSEN_REPEATS if SOURCE_CHOSEN_KEYS <= keys else frozenset()))


def _worded(key: str, keys: Collection[str], verbose: bool) -> bool:
    """The words of `key` (`<key>_text`) are among `keys` and are printed, so they stand for it."""
    return key + TEXT in keys and not _hidden(key + TEXT, verbose)


def _headline(payload: Mapping, message: str | None, declared: str | None = None) -> tuple[str | None, str | None]:
    """The headline and the payload key it came from (None when it is the message). `declared`: the field the payload's
    shape marks as its headline (`F(..., headline=True)`)."""
    if message:
        return message, None
    for key in (declared, "headline", "text"):
        if key is None:
            continue  # not a `<fact>_text`: most facts have one, so the first would be an arbitrary fact
        if isinstance(payload.get(key), str) and payload[key]:
            return payload[key], key
    return None, None


def _is_nested(value: object) -> bool:
    """A value a table cell cannot hold: a non-empty object, or a list of objects (the printer gives it its own page part)."""
    return (isinstance(value, Mapping) and bool(value)) or _is_object_list(value)


def _columns(rows: Sequence[Mapping], verbose: bool) -> list[tuple[str, str]]:
    """(key, header) of a table in payload order; a fact with words shows its words (the raw fact: `--verbose`)."""
    keys: list[str] = []
    for row in rows:
        keys += [k for k in row if k not in keys]
    buttons = BUTTON_KEYS == frozenset(keys)
    drawing = BUTTON_DRAWING if buttons else frozenset()
    # a collection's row (the browser column's, a Favourite) has its tooltip's facts in its columns already; and where
    # it names its playlist (`ref`) or folder (`path`), its key `target` only says that again
    repeated = frozenset({"tip_text"}) if "target" in keys or "key" in keys else frozenset()
    if "target" in keys and ("ref" in keys or "path" in keys):
        repeated |= {"target"}
    repeated |= _repeats(keys, verbose)
    if not verbose and OUTCOME_KEYS == frozenset(keys):  # a lone tone and text elsewhere is a page's own block
        repeated |= {"tone"}
    shown = [k for k in keys if verbose or (not _worded(k, keys, verbose) and not _hidden(k, verbose)
                                            and k.split(".")[0] not in drawing | repeated)]
    if buttons and not verbose:
        shown = [k for k in shown if any(row.get(k) for row in rows)]
    if not verbose and PREVIEW_ROW_KEYS <= frozenset(keys) and all(r.get("section", r["folder"]) == r["folder"]
                                                                  for r in rows):
        shown = [k for k in shown if k != "section"]
    by_shape = {LINE_KEYS: LINE_HEADERS, FREE_KEYS: FREE_HEADERS, AIFF_KIND_KEYS: AIFF_KIND_HEADERS,
                AIFF_SPACE_KEYS: AIFF_SPACE_HEADERS, PLAN_KIND_KEYS: PLAN_KIND_HEADERS}
    headers = {} if verbose else BUTTON_HEADERS if buttons else by_shape.get(frozenset(keys), {})
    return [(k, headers[k] if k in headers else _header(k, keys, verbose)) for k in shown]


def _table(rows: Sequence[Mapping], *, verbose: bool, limit: int, offset: int,
           columns: Sequence[tuple[str, str]] | None = None) -> Table:
    page = list(rows[offset:] if limit == 0 else rows[offset:offset + limit])
    columns = list(columns) if columns is not None else _columns(rows, verbose)
    note = f"{len(page)} of {len(rows)} shown" + (" · --limit 0 for all" if len(page) < len(rows) else "")
    return Table([header for _, header in columns], [[_cell_of(r, k, verbose) if k in r else "" for k, _ in columns]
                                                     for r in page], note)


def _cell_of(row: Mapping, key: str, verbose: bool) -> str:
    """One cell: the words of a fact when its column stands for the words and this row has some, else the value."""
    if not verbose and BUTTON_KEYS == frozenset(row):
        if key == "label":
            return button_words(row[key])
        if key in ("tip_text", "blocked_text") and row.get(key) is None:
            return ""
    if not verbose and key.endswith(TEXT) and row.get(key) is None and key[:-len(TEXT)] in row:
        return cell(row[key[:-len(TEXT)]])
    return cell(row.get(key))


def table(rows: Sequence[Mapping], *, verbose: bool = False, limit: int = DEFAULT_LIMIT, offset: int = 0,
          columns: Sequence[tuple[str, str]] | None = None) -> Table:
    """A list of objects as a table, paged: all the keys in payload order, or `columns` ((key, header) pairs) when a
    hand page chooses them. The count line is the generic one."""
    return _table(rows, verbose=verbose, limit=limit, offset=offset, columns=columns)


def scalar_rows(payload: Mapping, skip: Collection[str] = (), *, verbose: bool = False) -> list[Row]:
    """The scalar fields of `payload` as label/value rows, in payload order (what the generic page prints under a
    heading); a hand page uses it for the fields it does not word itself."""
    return _rows(payload, skip, verbose)


def _rows(payload: Mapping, skip: Collection[str], verbose: bool) -> list[Row]:
    """The scalar fields of `payload` as rows, in payload order; short lists of plain values too."""
    out = []
    repeated = _repeats(payload, verbose)
    button = not verbose and frozenset(payload) == BUTTON_KEYS  # one button: as a row of a table of buttons
    plan = not verbose and frozenset(payload) == AIFF_PLAN_KEYS
    for key, value in payload.items():
        if key in skip or key in repeated or _hidden(key, verbose):
            continue
        if (button and (key in BUTTON_DRAWING or value is None)) or (plan and value in (None, [])):
            continue
        # a sentence with nothing to say, of a fact the plain page does not print: no "Login block  none"
        if value is None and key.endswith(TEXT) and _hidden(key[:-len(TEXT)], verbose):
            continue
        if _one_row(value, verbose):
            out.append(Row(value["label"], value["url"]))
            continue
        if isinstance(value, Mapping) or _is_object_list(value):
            continue
        if not verbose and not key.endswith(TEXT) and _worded(key, payload, verbose):
            continue  # its words stand for it
        if not verbose and key in REPEATS_MESSAGE and value and value == payload.get("message"):
            continue
        by_shape = BUTTON_HEADERS if button else AIFF_PLAN_HEADERS if frozenset(payload) == AIFF_PLAN_KEYS else {}
        said = by_shape.get(key)
        out.append(Row(said or _header(key, payload, verbose), _cell_of(payload, key, verbose)))
    return out


def _one_row(value: object, verbose: bool) -> bool:
    """A link to a song's page, printed as one row among its object's scalars (`--verbose` prints its fields apart)."""
    return not verbose and isinstance(value, Mapping) and frozenset(value) == LINK_KEYS


def _plan_parts(plan: Mapping) -> dict:
    """An AIFF plan with its nested parts as its page prints them: of the scope the label (its songs are the items and
    the files left out, its view is the label); of a file the kind's words, not the action, and no bytes (the room per
    drive says them); of a file left out or waiting the words of its reason, not the key. A column no file fills (nothing
    goes to Superseded/, nothing the CDJs refuse) is left out."""
    def without(rows: Sequence[Mapping], keys: Collection[str]) -> list[dict]:
        return [{k: v for k, v in row.items() if k not in keys} for row in rows]

    unused = {"action", "bytes", *(k for k in ("superseded", "cdj") if all(i[k] is None for i in plan["items"]))}
    return {**plan, "scope": {"label": plan["scope"]["label"]}, "items": without(plan["items"], unused),
            "skipped": without(plan["skipped"], {"reason"}), "waiting": without(plan["waiting"], {"reason"})}


def _ready_parts(ready: Mapping) -> dict:
    """The Dashboard's plan that is ready as its page prints it: the next sync in one line (`words.next_sync_line`) in
    place of the facts it says (`READY_REPEATS`), the day's bar in one line (its words and, without a daily limit, the
    note) in place of a section per part, the limit and where it comes from where there is one, and every other field as
    it is."""
    line = words.next_sync_line(*(ready[k] for k in NEXT_SYNC_KEYS))
    bar = ready["day_bar"]
    day = {"day": None if bar is None else " · ".join(t for t in (bar["text"], bar["note_text"]) if t),
           "day_limit": ready["limits_text"], "day_limit_from": ready["limits_tip_text"]}
    return {"next_sync": line, **{k: v for k, v in day.items() if v is not None},
            **{k: v for k, v in ready.items() if k not in READY_REPEATS | DAY_KEYS}}


def _lossless_parts(tile: Mapping) -> dict:
    """The Dashboard's lossless tile as its page prints it: the share and the line under it as one (the line holds the
    counts and what is not found), then the bar in words; no bar when it is empty."""
    share, line = tile["share"], tile["share_text"]
    bar = tile["by_quality_text"]
    return {"share": line if share is None else f"{words.percent_text(share)} {line}",
            **({} if bar is None else {"by_quality": bar})}


def _folder_parts(folder: Mapping) -> dict:
    """A folder of the Dashboard as its row prints it: the share and the bar in words, each once (`count_text` and
    `tip_text` say the row again)."""
    return {"folder": folder["folder"], "tracks": folder["tracks"],
            "lossless": words.percent_text(folder["lossless_share"]), "by_quality": folder["by_quality_text"]}


def _sections(payload: Mapping, heading: str | None, skip: Collection[str], verbose: bool, limit: int,
              offset: int) -> list[Section]:
    """The scalar rows under `heading`, then a section per nested object and a table per list of objects."""
    if not verbose and frozenset(payload) == AIFF_PLAN_KEYS:
        payload = _plan_parts(payload)
    if not verbose and frozenset(payload) == READY_KEYS:
        payload = _ready_parts(payload)
    if not verbose and frozenset(payload) == LOSSLESS_KEYS:
        payload = _lossless_parts(payload)
    if not verbose and PREVIEW_KEYS <= frozenset(payload):
        repeated = PREVIEW_REPEATS | ({"counts"} if payload.get("kinds") else set())
        payload = {k: v for k, v in payload.items() if k not in repeated}
    if not verbose and "start_note" in payload and "places" in payload:
        payload = {k: v for k, v in payload.items() if k not in AUTO_PREVIEW_REPEATS}
    out = []
    rows = _rows(payload, skip, verbose)
    if rows:
        out.append(Section(heading, rows))
    for key, value in payload.items():
        if key in skip or _hidden(key, verbose) or _one_row(value, verbose):
            continue
        name = f"{heading} › {label(key)}" if heading else label(key)
        if isinstance(value, Mapping) and value:
            if not verbose and frozenset(value) == BLOCKS_KEYS and not any(value.values()):
                continue  # nothing is kept from starting
            out += _sections(value, name, (), verbose, limit, offset)
        elif _is_object_list(value):
            out += object_list(value, name, verbose, limit, offset)
    return out


BELOW = "below"  # a table cell whose value is printed under the table (a column some rows fill with a scalar, others nest)
IDENT_WIDTH = 40  # a longer word (a link, a path) does not name a row in a heading


def _is_flat(value: object) -> bool:
    """An object that holds only scalars (and plain lists): one table row can carry it as columns."""
    return isinstance(value, Mapping) and bool(value) and not any(_is_nested(v) for v in value.values())


def _counted(value: object) -> object:
    """A row's object with a count per quality inside it (a run's `counts.by_quality`) written as the words of one cell:
    nested, it would take the whole object out of the table and print it below, row by row."""
    if not isinstance(value, Mapping):
        return value
    return {k: ", ".join(f"{label(q)} {n}" for q, n in v.items())
            if isinstance(v, Mapping) and frozenset(v) == BY_QUALITY_KEYS else v for k, v in value.items()}


def _flatten(rows: Sequence[Mapping]) -> list[Mapping]:
    """`rows` with each field whose objects are flat (in at least one row, and none holds deeper nesting there) replaced by
    one field per key of the objects, named `field.key` (the header reads "Field key"). A row that has no object there (a
    null, an empty one) keeps its value in the first of them, so no leaf is lost."""
    rows = [{k: _counted(v) for k, v in row.items()} for row in rows]
    keys: list[str] = []
    for row in rows:
        keys += [k for k in row if k not in keys]
    subs: dict[str, list[str]] = {}
    for key in keys:
        values = [r.get(key) for r in rows]
        if any(_is_flat(v) for v in values) and not any(_is_nested(v) and not _is_flat(v) for v in values):
            subs[key] = []
            for v in values:
                if _is_flat(v):
                    subs[key] += [k for k in v if k not in subs[key]]
    out = []
    for row in rows:
        flat: dict = {}
        for key, value in row.items():
            if key not in subs:
                flat[key] = value
            elif _is_flat(value):
                flat.update({f"{key}.{k}": v for k, v in value.items()})
            else:
                flat[f"{key}.{subs[key][0]}"] = value
        out.append(flat)
    return out


BELOW = "below"  # a table cell whose value is printed under the table (a column some rows fill with a scalar, others nest)
IDENT_WIDTH = 40  # a longer word (a link, a path) does not name a row in a heading


def object_list(rows: Sequence[Mapping], name: str, verbose: bool, limit: int, offset: int) -> list[Section]:
    """A list of objects as a table named `name`: an object of only scalars is columns (`Removal action`), and what a row
    nests deeper (an object of objects, a list of objects) is printed under the table as sections headed `name › the
    row's first two short words › the field`. A field every row nests is not a column; one only some rows nest is, and
    says "below" where a row nests it. One row's whole nested part is shown: the paging is the table's."""
    if not verbose and rows and frozenset(rows[0]) == FOLDER_KEYS:
        rows = [_folder_parts(r) for r in rows]
    rows = _flatten(rows)
    keys: list[str] = []
    for row in rows:
        keys += [k for k in row if k not in keys]
    nested = [k for k in keys if not _hidden(k, verbose) and any(_is_nested(r.get(k)) for r in rows)]
    mixed = {k for k in nested if any(not _is_nested(r.get(k)) for r in rows)}
    columns = [(k, h) for k, h in _columns(rows, verbose) if k not in nested or k in mixed]
    shown = [{k: BELOW if k in mixed and _is_nested(v) else v for k, v in r.items()} for r in rows]
    out = [Section(name, table=_table(shown, verbose=verbose, limit=limit, offset=offset, columns=columns))]
    first = offset
    for n, row in enumerate(rows[first:] if limit == 0 else rows[first:first + limit], start=first + 1):
        words = [w for w in (_cell_of(row, k, verbose) for k, _ in columns if "." not in k and isinstance(row.get(k), str) and row[k])
                 if len(w) <= IDENT_WIDTH]
        heading = f"{name} › {' · '.join(words[:2]) or f'#{n}'}"
        for key in nested:
            value = row.get(key)
            if isinstance(value, Mapping) and value:
                out += _sections(value, f"{heading} › {label(key)}", (), verbose, 0, 0)
            elif _is_object_list(value):
                out += object_list(value, f"{heading} › {label(key)}", verbose, 0, 0)
    return out


def page(payload: Mapping, *, message: str | None = None, verbose: bool = False, limit: int = DEFAULT_LIMIT,
         offset: int = 0, headline_key: str | None = None) -> Page:
    """Any payload as a page. `headline_key`: the field the payload's shape declares as its headline."""
    headline, used = _headline(payload, message, headline_key)
    return Page(headline, _sections(payload, None, {used} if used else (), verbose, limit, offset))


def rest(payload: Mapping, placed: Collection[str], *, heading: str | None = "More", verbose: bool = False,
         limit: int = DEFAULT_LIMIT, offset: int = 0) -> list[Section]:
    """The fields of `payload` a hand page did not place (its top-level keys), as sections under `heading` ("More")."""
    return _sections({k: v for k, v in payload.items() if k not in placed}, heading, (), verbose, limit, offset)

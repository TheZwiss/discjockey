"""Missing files (issue 43; plan `docs/2026-11-17-missing-files-plan.md` §4; issue 51, plan
`docs/2026-12-08-issue51-dont-want-plan.md` §2.2): the rules of the two actions the user can take for a song whose
file waits as missing (`models.file_missing`), and the words around them. The rules, the words and the dry run
(`preview`) are pure: no I/O, no clock (`today` comes in), so the views, the hub and the commands all ask this one
place. Only `download_again` and `dont_want` (the writes, at the bottom) touch the records, under the caller's library
lock.

- `action_for(key, e, state)`: the song's main action follows what can run (issue 51 D2): a song in a playlist that is
  not on Never download gets Download again, any other song (an own song, a song on Never download) gets Don't want it.
  `also_for`: the second button a Download again song gets, Don't want it.
- `why_not(key, e, state, action, away)`: the first reason the action can't run for the song now, else None. `away`
  (import folder -> why it is not there right now) is asked live by the caller, so a drive unplugged since the last scan
  counts. A song found in
  several places (`found_twice`) gets neither action; a placement the sync refused and still holds (`place_refused`)
  keeps the song in To-do with the refusal's own words.
- `will_words(action, upgrade_waiting)`: what the action does for this song (D9: a song with a parked upgrade gets
  that version put in, nothing is downloaded). The window shows these words and decides nothing.
- `view(...)`: the `missing` object of a To-do item; `detail_view(...)` the one of `track()` (the item's fields plus the
  `line` and the `hint`); `item_detail(...)` the item's one line.
- `preview(...)`: the dry run of both actions (`missing_files_preview`, `missing download|dont-want --dry-run`).
- `place_keys(state)`: the songs the sync's last phase puts their parked better version in for (D9, §4.5.4).
- `download_again(...)` / `dont_want(...)`: the two actions, one `ItemResult` per song. Neither touches a music file:
  Download again sets `file_gone` and nothing else; Don't want it (final, no undo of its own) forgets the song
  (`forget.py`: its records, and for a playlist song a Never download entry that keeps all its tokens) and deletes its
  parked upgrade's file in `Upgrades ready/`, Discjockey's own download, never anything else.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime

from . import forget, library, ops
from .models import file_missing, named
from .names import fold

DOWNLOAD_AGAIN = "download_again"
DONT_WANT = "dont_want"
ACTIONS = (DOWNLOAD_AGAIN, DONT_WANT)
ACTION_WORDS = {DOWNLOAD_AGAIN: "Download again", DONT_WANT: "Don't want it"}  # the buttons' words, without the dots

HINT_TWICE = "Delete or move away the copies you don't want; the one left links again."

NO_SONG = "Discjockey has no record of this song."  # also Move to Trash's `no_song` (`trash.REASONS`)
NEVER_HAD_FILE = "This song has no missing file."  # `not_missing` for a song without a file

# `why_not`'s reasons, in the order they are tried, with their words (plan §5.4). `wrong_action` names the action the
# song gets instead (`reason_words`). The last, `not_asked`, is no `why_not` answer: only a Don't want it run gives it
# (`dont_want`'s `asked`).
REASONS = {
    "not_missing": "Its file is back.",
    "away": "Its drive isn't connected; plug it in to decide.",
    "folder_missing": "Its folder isn't found; put it back to decide.",
    "wrong_action": "This song gets {other} instead.",
    "found_twice": HINT_TWICE,
    "check_open": "Its rekordbox check is still open: finish it first.",
    "place_refused": "The sync couldn't put its better version in; it tries again when that changes.",
    "asked": "You asked for it already: it happens at your next sync.",
    "not_asked": "It was only just found to be missing, so it was left. Ask again to forget it.",
}

# where `views.file_state` puts a file that nothing can be decided about yet, as the reason
AWAY_REASONS = {"offline": "away", "folder_missing": "folder_missing"}

# the `why_not` reasons whose words the To-do note's `hint` says already: `view`'s `foot_note` leaves them out
SAID_BY_HINT = ("found_twice", "away", "folder_missing")

WILL = {
    "download": "Downloads again at your next sync",
    "place": "Gets the better version already waiting for it at your next sync; nothing is downloaded",
    "dont_want_never": "Forgotten, and never downloaded again",
    "dont_want": "Forgotten from your library",
}

# Don't want it's question (issue 51 §4): the sentences of the preview's `confirm` body, in this order, each only when it
# applies. `FORGETS` is also the first sentence of Move to Trash's question (`trash.py`, with "its song" for "this song").
FORGETS_ONE = "Discjockey forgets this song, your answers about it and any better version waiting for it."
FORGETS_MANY = "Discjockey forgets these songs, your answers about them and any better version waiting for them."
NEVER_BACK = "to get {one} back, choose Download again for it under Never download on the Sync page."
NEVER_ONE = f"It is in your playlists and is never downloaded again: {NEVER_BACK.format(one='it')}"
NEVER_SOME = "{k} of them {is_are} in your playlists and never downloaded again: " + NEVER_BACK.format(one="one")
NEVER_ALL = f"They are in your playlists and are never downloaded again: {NEVER_BACK.format(one='one')}"
OWN_ONE = "If its file comes back later, it is added as a new song."
OWN_MANY = "If a file comes back later, it is added as a new song."

COMES_BACK = "Put the file back in any watched folder and it links again with everything it had."
HINT_DOWNLOAD = f"{COMES_BACK} Or download it again at your next sync, or let it go with Don't want it."
HINT_PLACE = (f"{COMES_BACK} Or press Download again: the better version already waiting for it goes in at your next "
              "sync, and nothing is downloaded. Or let it go with Don't want it.")
HINT_DONT_WANT = f"{COMES_BACK} Or let it go with Don't want it."
# the Library has no such buttons (its foot offers "Open in To-do"): the same first sentence, the end points at To-do
HINT_DOWNLOAD_LIBRARY = (f"{COMES_BACK} Or open it in To-do to download it again, or right-click it and choose "
                         "Don't want it.")
HINT_PLACE_LIBRARY = (f"{COMES_BACK} Or open it in To-do to download it again: the better version already waiting for "
                      "it goes in, and nothing is downloaded. Or right-click it and choose Don't want it.")
HINT_DONT_WANT_LIBRARY = f"{COMES_BACK} Or right-click it and choose Don't want it."
# a song hidden from To-do is listed there only under Show hidden, which the Library has no button for: these name it
HIDDEN_DOWNLOAD = f"{COMES_BACK} You hid it from To-do: show hidden tracks there to download it again"
HINT_DOWNLOAD_LIBRARY_HIDDEN = f"{HIDDEN_DOWNLOAD}, or right-click it and choose Don't want it."
HINT_PLACE_LIBRARY_HIDDEN = (f"{HIDDEN_DOWNLOAD}. The better version already waiting for it then goes in, and nothing "
                             "is downloaded. Or right-click it and choose Don't want it.")
HINT_DONT_WANT_PARKED = " Its better version waiting in Upgrade ready goes with it."


def other_action(action: str) -> str:
    return DONT_WANT if action == DOWNLOAD_AGAIN else DOWNLOAD_AGAIN


def action_for(key: str, e: Mapping, state: Mapping) -> str:
    """A song's main action (issue 51 D2): `download_again` for a song in a playlist (an own key linked to a playlist
    song included: `in_playlists`) that is not on Never download, else `dont_want`. The action follows what can run: a
    song on Never download is never downloaded, so Download again could only be a disabled button."""
    return DOWNLOAD_AGAIN if e.get("in_playlists") and key not in (state.get("never") or {}) else DONT_WANT


def also_for(key: str, e: Mapping, state: Mapping) -> str | None:
    """The second button of a song whose main action is Download again: `dont_want` (the user changed their mind about
    a song they could have downloaded again). None for a song whose main action is Don't want it already."""
    return DONT_WANT if action_for(key, e, state) == DOWNLOAD_AGAIN else None


def place_refused(e: Mapping) -> str | None:
    """The words of a refusal the sync's last phase recorded on the song's parked upgrade (`upgrade.auto_refused`, §4.5.4:
    the drive is full, the track is in Cloud Library Sync) and that still holds, else None. The record's own `message`
    is the engine's sentence; the phase keeps it out of every later sync until the fact changes."""
    record = (e.get("upgrade") or {}).get("auto_refused")
    message = record.get("message") if isinstance(record, Mapping) else None
    return message if isinstance(message, str) and message else None


def in_group(e: Mapping) -> bool:
    """Whether To-do's Missing files group lists a song whose file is marked missing (the one rule `views._group` and the
    Library's `in_missing_files` share): not once Download again is asked (`file_gone`: the sync downloads it or puts its
    parked version in), unless the sync's phase refused that placement and the refusal holds (`place_refused`)."""
    return not e.get("file_gone") or place_refused(e) is not None


def why_not(key: str, e: Mapping, state: Mapping, action: str,
            away: Mapping[str, str] | None = None) -> str | None:
    """Why `action` can't run for song `key` now (a `REASONS` key), else None. The first that applies:
    `not_missing` (its file is back, or it has no file row: `reason_words` says which), `away` / `folder_missing` (`views.file_state`: its drive
    isn't connected, or its watched folder isn't found; `away` is import folder -> why, looked up live, and the row's
    `online` says what the last scan saw; both actions: there is nothing to tell about the file), `wrong_action`
    (Download again only: the song's main action is Don't want it, which every missing song can have, so Don't want it
    has no such reason), `found_twice` (in several places; both actions, amended at FB: both copies are there, and after
    Don't want it they would be unlinked rows the import turns into new songs), `check_open` (an open rekordbox check;
    Don't want it only: its undo store would be left behind), `place_refused` (`file_gone` set and the sync's phase
    recorded a held refusal for the placement; Download again only), `asked` (`file_gone` already set; Download again
    only). Don't want it also runs for a song whose Download again was asked: the user changed their mind."""
    if not file_missing(e):
        return "not_missing"
    from .hub import views  # the one rule of where a file is; views imports this module
    if reason := AWAY_REASONS.get(views.file_state(dict(e), away)):
        return reason
    if action == DOWNLOAD_AGAIN and action_for(key, e, state) != DOWNLOAD_AGAIN:
        return "wrong_action"
    if key in (state.get("ambiguous") or {}):
        return "found_twice"
    if action == DOWNLOAD_AGAIN:
        if e.get("file_gone"):
            return "place_refused" if place_refused(e) else "asked"
    elif e.get("rekordbox_check"):
        return "check_open"
    return None


def reason_words(reason: str, action: str, e: Mapping | None = None) -> str:
    """The words of a `why_not` reason for `action` (`wrong_action` names the action the song gets instead).
    `place_refused` says the refusal record's own message when the song's entry `e` is given (`REASONS`' sentence
    otherwise). Nothing came back for `not_missing` of a key no song has (`e` empty: there is no record) or of a song
    that has no file (no `path`): they say so."""
    if reason == "not_missing" and e is not None:
        if not e:
            return NO_SONG
        if not e.get("path"):
            return NEVER_HAD_FILE
    if reason == "place_refused" and e is not None and place_refused(e):
        return place_refused(e)
    return REASONS[reason].format(other=ACTION_WORDS[other_action(action)])


def will_words(action: str, upgrade_waiting: bool, never: bool = False) -> str:
    """What `action` does for a song: the one sentence the item, the dry run and the selection panel show. Which of the
    two Download again outcomes happens is the engine's decision (D9: the parked version goes in, nothing is
    downloaded), and whether Don't want it also puts the song on Never download (`never`, `forget.goes_on_never`) is
    the engine's too, so the window gets the words, never the rule."""
    if action == DONT_WANT:
        return WILL["dont_want_never" if never else "dont_want"]
    return WILL["place"] if upgrade_waiting else WILL["download"]


def _was_in(e: Mapping, place: Callable[[str], str] | None) -> str:
    path = e.get("path")
    return place(path) if place is not None and path else ""


def _since(e: Mapping, today: date) -> str:
    """The day of the first scan that missed the file, in few words ("12 Nov"). `words` imports `hub.outcomes`, which
    reads this module's reasons, so it is imported here."""
    from .words import short_day
    return short_day(date.fromisoformat(e["missing_since"][:10]), today)


def _candidates(key: str, state: Mapping) -> list[str]:
    return list((state.get("ambiguous") or {}).get(key) or [])


def item_detail(key: str, e: Mapping, state: Mapping, place: Callable[[str], str] | None, today: date) -> str:
    """The one line of a To-do item: "Missing since 12 Nov · was in Techno 2019"; a song found in several places: "In 2
    places now · keep one and it links again"."""
    found = _candidates(key, state)
    if found:
        return f"In {len(found)} places now · keep one and it links again"
    since = _since(e, today)
    where = _was_in(e, place)
    return f"Missing since {since} · was in {where}" if where else f"Missing since {since}"


def action_label(action: str) -> str:
    """The one-song button's words (and the head of `button_label`): Don't want it asks first, so its label has the
    dots."""
    return ACTION_WORDS[action] + ("…" if action == DONT_WANT else "")


def _button(key: str, e: Mapping, state: Mapping, action: str, away: Mapping[str, str] | None) -> dict:
    """One button of a song: `action`, `label`, `tone` ("Download again" filled, "Don't want it…" danger), `why_not` and
    its `words`, `foot_note` (the words under a disabled button: `words`, unless the note above says them already, which
    `hint` does for `found_twice`, `away` and `folder_missing`; amended at FC) and `will` (what the action does for this
    song)."""
    reason = why_not(key, e, state, action, away)
    words = reason_words(reason, action, e) if reason else None
    return {"action": action, "label": action_label(action), "tone": "danger" if action == DONT_WANT else "filled",
            "why_not": reason, "words": words, "foot_note": None if reason in SAID_BY_HINT else words,
            "will": will_words(action, bool(e.get("upgrade")), forget.goes_on_never(key, e))}


def dimmed(v: Mapping) -> bool:
    """`MissingView.dim` of the buttons of `view`: neither the main one nor `also` can run, so the song is skipped
    whichever is pressed. A main action held back (a refused placement) leaves a song that Don't want it still takes."""
    return all(b["why_not"] for b in (v, v.get("also")) if b)


def view(key: str, e: Mapping, state: Mapping, place: Callable[[str], str] | None, today: date,
         away: Mapping[str, str] | None = None) -> dict | None:
    """The `missing` object of an item (plan §5.2), None when the song's file isn't missing: `since` (the ISO day of the
    first scan that missed it), `place` (where it was, the Folder column's words), the main button (`action`, `label`,
    `tone`, `why_not`, `words`, `foot_note`, `will`: `_button`), `also` (a song whose main action is Download again gets
    Don't want it as a second button: the same fields, `tone` danger; None for any other song), `upgrade_waiting` (a
    parked better version: Download again puts it in instead of a download, Don't want it deletes it),
    `in_missing_files` (To-do lists the song: `in_group`) and `dim` (`dimmed`). `today` is unused here (`since` is the ISO day, the line words
    it); it keeps plan §4.1's signature, the one `item_detail` and `detail_view` share. `away`: see `why_not`."""
    if not file_missing(e):
        return None
    second = also_for(key, e, state)
    v = {"since": e["missing_since"][:10], "place": _was_in(e, place),
         **_button(key, e, state, action_for(key, e, state), away),
         "also": _button(key, e, state, second, away) if second else None, "upgrade_waiting": bool(e.get("upgrade")),
         "in_missing_files": in_group(e)}
    return {**v, "dim": dimmed(v)}


def _line(key: str, e: Mapping, state: Mapping, place: Callable[[str], str] | None, today: date) -> str:
    found = _candidates(key, state)
    if found:
        where = [place(p) if place is not None else p for p in found]
        names = f"{', '.join(where[:-1])} and {where[-1]}" if len(where) > 1 else where[0]
        return f"Found in {len(found)} places: {names}."
    since = _since(e, today)
    where = _was_in(e, place)
    return f"Missing since {since}. It was in {where}." if where else f"Missing since {since}."


def _hint(e: Mapping, v: Mapping, *, library: bool = False) -> str:
    """What can be done, by the action of the song's buttons `v` (`view`): the To-do panel's words (`library` False:
    those buttons) or the Library's (`library` True: its foot only opens To-do, and the row's right-click has Don't want
    it). Both follow the buttons' `why_not` first, so neither advises what a disabled one refuses (a drive or folder that
    is away takes the right-click item with it too); an open rekordbox check that holds only the second button, Don't
    want it, leaves the first sentence."""
    action, reason = v["action"], v["why_not"]
    if reason == "found_twice":
        return HINT_TWICE
    if reason in ("away", "folder_missing"):
        return REASONS[reason]
    if reason in ("check_open", "place_refused"):
        return COMES_BACK
    if reason == "asked":
        return f"{COMES_BACK} {REASONS['asked']}"
    if v["also"] and v["also"]["why_not"] == "check_open":  # every other reason holds both buttons
        return COMES_BACK
    waiting = bool(e.get("upgrade"))
    if action == DOWNLOAD_AGAIN:
        if not library:
            return HINT_PLACE if waiting else HINT_DOWNLOAD
        if e.get("hidden"):
            return HINT_PLACE_LIBRARY_HIDDEN if waiting else HINT_DOWNLOAD_LIBRARY_HIDDEN
        return HINT_PLACE_LIBRARY if waiting else HINT_DOWNLOAD_LIBRARY
    return (HINT_DONT_WANT_LIBRARY if library else HINT_DONT_WANT) + (HINT_DONT_WANT_PARKED if waiting else "")


def detail_view(key: str, e: Mapping, state: Mapping, place: Callable[[str], str] | None, today: date,
                away: Mapping[str, str] | None = None) -> dict | None:
    """`track()`'s `missing` (plan §5.3): `view`'s fields plus `line` ("Missing since 12 Nov. It was in Techno 2019.";
    in several places: "Found in 2 places: Techno 2019 and Old crates.") `hint` (what can be done, by action) and `hint_library` (the same for the Library, whose foot has no such buttons: it
    opens To-do; a reason that holds one of the song's buttons back says the same in both)."""
    v = view(key, e, state, place, today, away)
    if v is None:
        return None
    return {**v, "line": _line(key, e, state, place, today), "hint": _hint(e, v),
            "hint_library": _hint(e, v, library=True)}


def place_keys(state: Mapping) -> list[str]:
    """The songs the sync's last phase puts their parked better version in for (plan §4.5.4, D9): a missing file row
    (`file_missing`), Download again asked (`file_gone`), a parked upgrade, not found in several places (`ambiguous`:
    the placement's save would clear that answer, and a third file would be added; it links again once one copy goes)
    and not offline (`online` false: its drive isn't connected). Hidden songs are in (the user asked for each), in
    To-do's order (folder, artist, title). Pure: whether the file is back on disk, rekordbox and the parked file are
    for the phase to ask (`eligible.place_quick`)."""
    ambiguous = state.get("ambiguous") or {}
    found = [(k, e) for k, e in (state.get("tracks") or {}).items()
             if file_missing(e) and e.get("file_gone") and e.get("upgrade") and k not in ambiguous
             and e.get("online", True)]
    found.sort(key=lambda kv: (fold(kv[1].get("folder") or ""), fold(kv[1].get("artist") or ""),
                               fold(kv[1].get("title") or "")))
    return [k for k, _ in found]


# --- the dry run (plan §4.4) ---

def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def button_label(action: str, n: int) -> str | None:
    """The selection panel's button for `action` over `n` songs that run (plan §5.4): "Download again · {n}" or
    "Don't want it · {n}…" (the dots: it asks first); None when none runs."""
    if not n:
        return None
    return f"{ACTION_WORDS[action]} · {n}" + ("…" if action == DONT_WANT else "")


def confirm_for(action: str, rows: Sequence[Mapping]) -> dict | None:
    """Don't want it's question for the songs that run (issue 51 §4; the plural for several): `{title, body,
    confirm_label, tone}`. `rows` are the preview's items that will run (each says whether it goes `never`). None for
    Download again (nothing is lost, so it asks nothing) and for no song. The body's sentences, each only when it
    applies: what is forgotten; the playlist songs, which are never downloaded again, and the way back; the own songs,
    which come back as new songs if their file does."""
    n = len(rows)
    if action != DONT_WANT or not n:
        return None
    k = sum(1 for r in rows if r["never"])
    body = [FORGETS_ONE if n == 1 else FORGETS_MANY]
    if k:
        body.append(NEVER_ONE if n == 1 else NEVER_ALL if k == n
                    else NEVER_SOME.format(k=k, is_are="is" if k == 1 else "are"))
    if k < n:
        body.append(OWN_ONE if n == 1 else OWN_MANY)
    return {"title": "Don't want this song?" if n == 1 else f"Don't want these {n} songs?", "body": " ".join(body),
            "confirm_label": "Don't want it", "tone": "danger"}


def select_all_label(k: int) -> str | None:
    """The group head's link (plan §5.4): "Select all · {k}", from two songs (with one, the row's own button does it)."""
    return f"Select all · {k}" if k >= 2 else None


def summary(action: str, *, plain: int = 0, placed: int = 0, forgotten: int = 0, never: int = 0, skipped: int = 0,
            done: bool = False) -> str:
    """The one line the dry run, the job's result and the commands print. `plain`: songs that download again,
    `placed`: songs that get the parked better version instead (D9), `forgotten`: songs Don't want it forgets, `never`:
    how many of those go on Never download (all four count the songs that run), `skipped`: those that don't. `done`: the
    run is over (Don't want it then says "Forgot")."""
    tail = f"; {skipped} {'is' if skipped == 1 else 'are'} skipped" if skipped else ""
    if action == DONT_WANT:
        if not forgotten:
            return f"Nothing to forget: {_plural(skipped, 'song is', 'songs are')} skipped."
        also = f"; {never} of them {'is' if never == 1 else 'are'} never downloaded again" if never else ""
        return f"{'Forgot' if done else 'Forgets'} {_plural(forgotten, 'song', 'songs')}{also}{tail}."
    if not plain and not placed:
        return f"Nothing to do: {_plural(skipped, 'song is', 'songs are')} skipped."
    if plain and placed:
        return (f"{_plural(plain, 'song downloads', 'songs download')} again and "
                f"{_plural(placed, 'gets', 'get')} the better version already waiting for "
                f"{'it' if placed == 1 else 'them'}, at your next sync{tail}.")
    if placed:
        return (f"{_plural(placed, 'song gets', 'songs get')} the better version already waiting for "
                f"{'it' if placed == 1 else 'them'} at your next sync; nothing is downloaded{tail}.")
    return f"{_plural(plain, 'song downloads', 'songs download')} again at your next sync{tail}."


def _counts(action: str, rows: Sequence[Mapping]) -> dict[str, int]:
    """`summary`'s counts of rows that carry `will`, `upgrade_waiting` and, for Don't want it, `never`."""
    will = [r for r in rows if r["will"]]
    skipped = len(rows) - len(will)
    if action == DONT_WANT:
        return {"forgotten": len(will), "never": sum(1 for r in will if r["never"]), "skipped": skipped}
    placed = sum(1 for r in will if r["upgrade_waiting"])
    return {"plain": len(will) - placed, "placed": placed, "skipped": skipped}


def _checked(key: str, state: Mapping, action: str, away: Mapping[str, str] | None) -> tuple[Mapping, str | None]:
    """(the song's entry, why `action` can't run for it now). A key no song has is `not_missing`."""
    e = (state.get("tracks") or {}).get(key) or {}
    return e, why_not(key, e, state, action, away)


def none_line(songs: Sequence[Mapping]) -> str | None:
    """The panel's line for a selection with nothing to do, from each song's `main` action (None: its file is not
    missing, so it has none) and whether any action `runs` for it; None when one does, or for no song."""
    if not songs or any(s["runs"] for s in songs):
        return None
    mains = [s["main"] for s in songs if s["main"]]
    from .words import missing_none_text  # at call time: words imports this module
    return missing_none_text(bool(mains) and all(m == DONT_WANT for m in mains), len(songs))


def none_text(state: Mapping, keys: Sequence[str], away: Mapping[str, str] | None = None) -> str | None:
    """`none_line` for the songs `keys`: the same whichever action was asked."""
    songs = []
    for key in keys:
        e = (state.get("tracks") or {}).get(key) or {}
        songs.append({"main": action_for(key, e, state) if file_missing(e) else None,
                      "runs": any(why_not(key, e, state, a, away) is None for a in ACTIONS)})
    return none_line(songs)


def preview(state: Mapping, keys: Sequence[str], action: str, place: Callable[[str], str] | None,
            today: date, away: Mapping[str, str] | None = None) -> dict:
    """What `action` would do for `keys`, answered before it runs (plan §4.4): `{action, items, n, ids, skipped, words,
    button, none_text, why_text, confirm}`. One item per song, `{track_id, artist, title, place, since, will, reason,
    words, upgrade_waiting, never}`:
    `will` says whether the action runs for it now, `reason` (a `REASONS` key) and `words` why not otherwise, and `words`
    is `will_words` when it does; `upgrade_waiting` marks a song whose parked version Download again puts in instead of
    a download (D9) or Don't want it deletes (D10); `never` says Don't want it puts the song on Never download
    (`forget.goes_on_never`; false for Download again and for a song that will not run). `n` counts what will run and
    `ids` names them in the order asked, `skipped` the rest, `words` is the one line, `button` the selection panel's button over the
    `n` (None when none runs), `none_text` the panel's line when neither action runs for any song (`none_line`),
    `why_text` the one reason all the songs share when this action runs for none (else None) and `confirm` Don't want
    it's question for them (None for Download again and for none). Reads only. `away`: see `why_not`. An unknown `action`
    is ValueError (the hub checks it first)."""
    if action not in ACTIONS:
        raise ValueError(f"action must be one of {', '.join(ACTIONS)}")
    items = []
    for key in keys:
        e, reason = _checked(key, state, action, away)
        waiting = bool(e.get("upgrade"))
        never = reason is None and action == DONT_WANT and forget.goes_on_never(key, e)
        items.append({"track_id": key, "artist": e.get("artist") or "", "title": e.get("title") or "",
                      "place": _was_in(e, place), "since": (e.get("missing_since") or "")[:10] or None,
                      "will": reason is None, "reason": reason,
                      "words": will_words(action, waiting, never) if reason is None else reason_words(reason, action, e),
                      "upgrade_waiting": waiting, "never": never})
    going = [i for i in items if i["will"]]
    from .words import skipped_why  # at call time: words imports this module
    return {"action": action, "items": items, "n": len(going), "ids": [i["track_id"] for i in going],
            "skipped": len(items) - len(going), "words": summary(action, **_counts(action, items)),
            "button": button_label(action, len(going)), "none_text": none_text(state, keys, away),
            "why_text": None if going else skipped_why(i["words"] for i in items),
            "confirm": confirm_for(action, going)}


# --- the writes (plan §4.2; issue 51 §2.2) ---

@dataclass(frozen=True)
class ItemResult:
    """One song of a run: `state` `done` | `skipped`; `reason` (a skip's `REASONS` key) and `words` (what was done, or
    the reason's sentence). `name`: the song's "Artist – Title" as it was when asked, its key when it has neither. `never`: the song went on Never download (Don't want it for a playlist song); it is the
    run's own count for `run_words` and is not part of the answer (`to_dict`: the `words` already say it).
    `batches.ItemResult` carries rekordbox and file fields these actions never have."""
    track_id: str
    name: str
    action: str
    state: str
    reason: str | None
    words: str | None
    never: bool = False

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "never"}


def run_words(action: str, results: Sequence[ItemResult], state: Mapping | None = None) -> str:
    """The one line of a finished run (the job's `words`), in the dry run's grammar. `state`: the records the run
    started from, to tell the songs that got their parked version from those that download (Download again; Don't want
    it needs no record: each result says whether it went on Never download)."""
    waiting = {r.track_id for r in results if r.state == "done"
               and (((state or {}).get("tracks") or {}).get(r.track_id) or {}).get("upgrade")}
    rows = [{"will": r.state == "done", "upgrade_waiting": r.track_id in waiting, "never": r.never} for r in results]
    return summary(action, **_counts(action, rows), done=True)


def _skip(key: str, action: str, reason: str, e: Mapping) -> ItemResult:
    return ItemResult(key, named(e, key), action, "skipped", reason, reason_words(reason, action, e))


def skipped_results(p: Mapping) -> list[ItemResult]:
    """The results of a run in which every song is skipped, read off the dry run `p` (`preview` with `n` 0): one skipped
    `ItemResult` per item, with the reason and words the dry run gave. What the command line answers at once, with no
    job, when nothing would run."""
    return [ItemResult(i["track_id"], named(i, i["track_id"]), p["action"], "skipped", i["reason"], i["words"])
            for i in p["items"]]


def download_again(paths: library.Paths, keys: Sequence[str], *, now: Callable[[], datetime],
                   state: dict | None = None, away: Mapping[str, str] | None = None) -> list[ItemResult]:
    """Download again (plan §4.2) for `keys`, under the caller's library lock: the records are opened fresh (or the
    caller's `state`, opened under the same lock), `why_not` asked again per song (a song that changed since the click is
    `skipped` with its reason, never switched to the other action), and `file_gone` set to today for the rest, saved in
    one save and logged per song. Nothing else changes: the row, the parked upgrade and every answer stay until the
    sync places a file (D7): a download, or for a song with a parked upgrade the parked version (D9). `away`: see
    `why_not`."""
    state = library.open_state(paths) if state is None else state
    when, keys = now(), list(dict.fromkeys(keys))
    results: list[ItemResult] = []
    asked: list[tuple[dict, ItemResult]] = []
    for key in keys:
        e, reason = _checked(key, state, DOWNLOAD_AGAIN, away)
        if reason:
            results.append(_skip(key, DOWNLOAD_AGAIN, reason, e))
            continue
        results.append(ItemResult(key, named(e, key), DOWNLOAD_AGAIN, "done", None,
                                  will_words(DOWNLOAD_AGAIN, bool(e.get("upgrade")))))
        asked.append((dict(e), results[-1]))
        e["file_gone"] = when.date().isoformat()
    if asked:
        library.save_state(paths, state)
        for before, r in asked:
            ops.log_operation(paths, when, r.track_id, before, "download again", "done", r.words or "")
    return results


def dont_want(paths: library.Paths, keys: Sequence[str], *, now: Callable[[], datetime],
              state: dict | None = None, asked: Collection[str] | None = None,
              away: Mapping[str, str] | None = None) -> list[ItemResult]:
    """Don't want it (issue 51 D1) for `keys`, under the caller's library lock; final, no undo of its own (a playlist
    song comes back with Download under Never download on the Sync page). Fresh records (or the caller's `state`,
    opened under the same lock), `why_not` per song again (a changed song is `skipped` with its reason), then
    `forget.forget` takes the songs out of `state["tracks"]` and puts each playlist song on Never download with all its
    tokens, and `forget.apply` saves once, deletes each parked better version (`library.delete_parked`, which refuses
    any path outside `Upgrades ready/`) only after the save has committed and logs each song. No music file of the
    user's is touched: the song's own file is not there. The caller scans the folders first (a file put back since the
    last scan links again, and its song is skipped as `not_missing`). `asked` (the `ids` of the dry run of the records
    as they stood before that scan): a song outside it is skipped as `not_asked`, so the scan can take a song out of
    what the question named and never put one in. `away`: see `why_not`, looked up after that scan."""
    state = library.open_state(paths) if state is None else state
    when, keys = now(), list(dict.fromkeys(keys))
    if library.pending_songs(state).intersection(keys):  # its stopped step would write the song back
        raise library.StepPending()
    results: list[ItemResult] = []
    going: list[str] = []
    for key in keys:
        e, reason = _checked(key, state, DONT_WANT, away)
        if reason is None and asked is not None and key not in asked:
            reason = "not_asked"
        if reason:
            results.append(_skip(key, DONT_WANT, reason, e))
            continue
        never = forget.goes_on_never(key, e)
        results.append(ItemResult(key, named(e, key), DONT_WANT, "done", None,
                                  will_words(DONT_WANT, bool(e.get("upgrade")), never), never))
        going.append(key)
    notes = {r.track_id: r.words or "" for r in results if r.state == "done"}
    forget.apply(paths, state, forget.forget(state, going, when.date()), when=when, what="don't want", notes=notes)
    return results

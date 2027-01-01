"""Issue 43 E3a: the rules of the two actions for a missing file (`discjockey/missing.py`, plan §4.1) and their words
(§5.4): the action by song, `why_not` per reason, `will_words`, the item's `missing` object and the details' line and hint."""
from __future__ import annotations

from datetime import date

import pytest

from discjockey import missing
from discjockey.hub import outcomes, views
from discjockey.planner import ENTRY_KEYS

TODAY = date(2026, 11, 18)
SINCE = "2026-11-12T09:30:00"
PARKED = {"file": "Upgrades ready/A/x.aiff", "alignment": {"result": "exact"}}


def e(status="lossless", folder="A", in_playlists=True, **kw):
    entry = dict.fromkeys(ENTRY_KEYS)
    entry.update(aliases=[], artist="Artist", title="Song", duration_ms=180000, folder=folder, status=status,
                 path=None if status == "missing" else f"Library/{folder}/Artist - Song.aiff",
                 source=None if status == "missing" else "qobuz", rejected_sources=[], in_playlists=in_playlists)
    entry.update(kw)
    return entry


def gone(**kw):
    """A playlist song whose file waits as missing."""
    return e(**{"missing_since": SINCE, **kw})


def own(**kw):
    """The user's own song (a file of an import folder) whose file waits as missing."""
    return e(**{"folder": None, "in_playlists": False, "source": "manual", "missing_since": SINCE,
                "placed_by": "import", "path": "/Volumes/Example/Music/Artist - Song.aiff", **kw})


def state(_top=None, **tracks):
    """The records; `_top`: the keys beside the tracks (`never`, `ambiguous`)."""
    return {"version": 1, "tracks": tracks, "pending": [], "qobuz_usage": {"days": {}, "signals": []}, **(_top or {})}


def place(path):
    return "Techno 2019" if path.startswith("Library/") else "Old crates"


def group(out, key="missing_file"):
    return next((g for g in out["groups"] if g["key"] == key), None)


# --- the rules (missing.py, plan §4.1) ---

def test_the_action_follows_what_can_run_and_a_playlist_song_also_gets_dont_want_it():
    # issue 51 D2: Download again for a playlist song not on Never download (with Don't want it as its second button),
    # Don't want it for every other song (no second button)
    assert missing.action_for("sp1", gone(), state()) == "download_again"
    assert missing.also_for("sp1", gone(), state()) == "dont_want"
    assert missing.action_for("local:1", own(), state()) == "dont_want"
    assert missing.also_for("local:1", own(), state()) is None
    # an own key linked to a playlist song is a playlist song: Download again
    assert missing.action_for("local:2", own(in_playlists=True), state()) == "download_again"
    # a song on Never download is never downloaded: its action is Don't want it, nothing is left to hide
    on_never = state({"never": {"sp1": {}}})
    assert missing.action_for("sp1", gone(), on_never) == "dont_want"
    assert missing.also_for("sp1", gone(), on_never) is None
    assert missing.ACTIONS == ("download_again", "dont_want")


@pytest.mark.parametrize("key,entry,action,extra,reason", [
    ("t1", e(), "download_again", {}, "not_missing"),                              # its file is back
    ("t1", e("missing", path=None), "download_again", {}, "not_missing"),          # no file row at all
    ("t1", gone(online=False), "download_again", {}, "away"),                      # its drive isn't connected
    ("local:1", own(online=False), "dont_want", {}, "away"),                       # offline wins for Don't want it too
    ("t1", gone(online=False), "dont_want", {}, "away"),                           # ... before the action is checked
    ("t1", gone(), "dont_want", {}, None),                                         # a playlist song can be let go of too
    ("local:1", own(), "download_again", {}, "wrong_action"),                      # an own song gets no Download again
    ("t1", gone(), "download_again", {"never": {"t1": {}}}, "wrong_action"),       # nor a song on Never download
    ("t1", gone(), "download_again", {"ambiguous": {"t1": ["a.aiff", "b.aiff"]}}, "found_twice"),
    ("t1", gone(file_gone="2026-11-18"), "download_again", {}, "asked"),
    ("t1", gone(file_gone="2026-11-18"), "dont_want", {}, None),                   # asked for, then changed its mind
    ("local:1", own(rekordbox_check={"reason": "swapped"}), "dont_want", {}, "check_open"),
    ("t1", gone(), "download_again", {}, None),
    ("local:1", own(), "dont_want", {}, None),
    ("t1", gone(), "dont_want", {"never": {"t1": {}}}, None),                      # on Never download: its main action
])
def test_why_not_names_the_first_reason(key, entry, action, extra, reason):
    assert missing.why_not(key, entry, {**state(), **extra}, action) == reason


def test_found_twice_stops_both_actions_and_check_open_only_dont_want_it():
    # F5 (amended at FB): both copies are there, so Don't want it would turn them into new songs: it is refused too
    twice = {"ambiguous": {"local:1": ["a.aiff", "b.aiff"]}}
    assert missing.why_not("local:1", own(), twice, "dont_want") == "found_twice"
    assert missing.why_not("local:1", own(), twice, "download_again") == "wrong_action"   # (an own song: not its action)
    assert missing.why_not("local:1", own(in_playlists=True), twice, "download_again") == "found_twice"
    assert missing.why_not("t1", gone(rekordbox_check={"reason": "swapped"}), state(), "download_again") is None
    assert missing.why_not("t1", gone(rekordbox_check={"reason": "swapped"}), state(), "dont_want") == "check_open"
    # a song on Never download whose Download again was asked before: the wrong action comes before `asked`
    first = missing.why_not("t1", gone(file_gone="2026-11-18"), {"never": {"t1": {}}}, "download_again")
    assert first == "wrong_action"


def test_every_reason_has_words_and_wrong_action_names_the_other_action():
    assert list(missing.REASONS) == ["not_missing", "away", "folder_missing", "wrong_action", "found_twice",
                                     "check_open", "place_refused", "asked", "not_asked"]
    assert missing.reason_words("folder_missing", "dont_want") == "Its folder isn't found; put it back to decide."
    assert missing.reason_words("not_missing", "dont_want") == "Its file is back."
    assert missing.reason_words("away", "dont_want") == "Its drive isn't connected; plug it in to decide."
    assert missing.reason_words("wrong_action", "dont_want") == "This song gets Download again instead."
    assert missing.reason_words("wrong_action", "download_again") == "This song gets Don't want it instead."
    assert missing.reason_words("found_twice", "download_again") == missing.HINT_TWICE == (
        "Delete or move away the copies you don't want; the one left links again.")
    assert missing.reason_words("check_open", "dont_want") == "Its rekordbox check is still open: finish it first."
    assert missing.reason_words("asked", "download_again") == "You asked for it already: it happens at your next sync."
    assert missing.reason_words("not_asked", "dont_want") == (
        "It was only just found to be missing, so it was left. Ask again to forget it.")


@pytest.mark.parametrize("why,reason", [("unmounted", "away"), ("missing", "folder_missing")])
def test_a_folder_that_is_away_right_now_holds_both_actions_back_though_the_last_scan_saw_it(why, reason):
    """K3 refined, B-9: where the file's drive and folder are is asked live, by `views.file_state`; the row's
    `online` is still true. A drive and a folder that is not found each say their own words."""
    away = {"/Volumes/Example/Music": why}
    for action in missing.ACTIONS:
        assert missing.why_not("local:1", own(), state(), action, away) == reason
    assert missing.why_not("local:1", own(), state(), "dont_want", {"/Volumes/Other": why}) is None
    v = missing.view("local:1", own(), state(), place, TODAY, away)
    assert (v["why_not"], v["words"], v["foot_note"], v["dim"]) == (reason, missing.REASONS[reason], None, True)
    d = missing.detail_view("local:1", own(), state(), place, TODAY, away)
    assert d["why_not"] == reason and d["hint"] == missing.REASONS[reason]
    p = missing.preview(state(**{"local:1": own()}), ["local:1"], "dont_want", place, TODAY, away)
    assert (p["n"], p["items"][0]["reason"], p["why_text"]) == (0, reason, missing.REASONS[reason])


REFUSED = {"reason": "space", "message": "Not enough free space on that drive.", "at": "2026-11-18T09:00:00"}


def test_a_held_refusal_of_the_placement_is_its_own_reason_with_the_records_words():
    # F3 (FB): Download again asked (`file_gone`), the sync's phase met a space or cloud refusal and recorded it on the
    # parked upgrade: the song says so, with the engine's own message, instead of "it happens at your next sync"
    held = gone(file_gone="2026-11-18", upgrade={**PARKED, "auto_refused": REFUSED})
    assert missing.place_refused(held) == "Not enough free space on that drive."
    assert missing.place_refused(gone(file_gone="2026-11-18", upgrade=PARKED)) is None
    assert missing.place_refused(gone()) is None
    assert missing.why_not("t1", held, state(), "download_again") == "place_refused"
    assert missing.why_not("t1", gone(file_gone="2026-11-18", upgrade=PARKED), state(), "download_again") == "asked"
    # a refusal recorded before Download again was asked is the upgrade's own: not this reason
    assert missing.why_not("t1", gone(upgrade={**PARKED, "auto_refused": REFUSED}), state(), "download_again") is None
    v = missing.view("t1", held, state(), place, TODAY)
    assert (v["why_not"], v["words"]) == ("place_refused", "Not enough free space on that drive.")
    assert missing.reason_words("place_refused", "download_again", held) == "Not enough free space on that drive."
    assert missing.reason_words("place_refused", "download_again") == missing.REASONS["place_refused"]
    p = missing.preview(state(t1=held), ["t1"], "download_again", place, TODAY)
    assert (p["items"][0]["reason"], p["items"][0]["words"]) == ("place_refused", "Not enough free space on that drive.")


def test_the_reasons_are_known_to_the_outcome_table_as_refused():
    for key in missing.REASONS:
        assert outcomes.REASONS[key].outcome == "refused" and outcomes.REASONS[key].text.endswith(".")


def test_will_words_say_which_of_the_outcomes_happens():
    assert missing.will_words("download_again", False) == "Downloads again at your next sync"
    assert missing.will_words("download_again", True) == (
        "Gets the better version already waiting for it at your next sync; nothing is downloaded")
    assert missing.will_words("dont_want", False) == "Forgotten from your library"
    assert missing.will_words("dont_want", True) == "Forgotten from your library"
    assert missing.will_words("dont_want", False, never=True) == "Forgotten, and never downloaded again"


def test_the_view_of_a_song_whose_file_is_not_missing_is_none():
    assert missing.view("t1", e(), state(), place, TODAY) is None
    assert missing.detail_view("t1", e(), state(), place, TODAY) is None


def test_the_view_carries_the_day_the_place_the_action_and_the_words():
    v = missing.view("t1", gone(), state(), place, TODAY)
    assert v == {"since": "2026-11-12", "place": "Techno 2019", "action": "download_again",
                 "label": "Download again", "tone": "filled", "why_not": None, "words": None, "foot_note": None,
                 "will": "Downloads again at your next sync",
                 "also": {"action": "dont_want", "label": "Don't want it…", "tone": "danger", "why_not": None,
                          "words": None, "foot_note": None, "will": "Forgotten, and never downloaded again"},
                 "upgrade_waiting": False, "in_missing_files": True, "dim": False}
    parked = missing.view("t1", gone(upgrade=PARKED), state(), place, TODAY)
    assert parked["upgrade_waiting"] is True and parked["will"].startswith("Gets the better version")
    refused = missing.view("local:1", own(), state({"never": {"local:1": {}}}), place, TODAY)
    assert (refused["action"], refused["why_not"], refused["words"], refused["also"]) == ("dont_want", None, None, None)
    assert (refused["label"], refused["tone"]) == ("Don't want it…", "danger")
    assert refused["will"] == "Forgotten from your library"     # an own song: in no playlist, so not on Never download
    asked = missing.view("t1", gone(file_gone="2026-11-18"), state(), place, TODAY)
    assert (asked["why_not"], asked["words"]) == ("asked", missing.REASONS["asked"])
    assert missing.view("t1", gone(), state(), None, TODAY)["place"] == ""            # no place words: empty, not None


def test_the_view_dims_a_song_only_when_neither_button_can_take_it():
    # F4-1: a refused placement blocks Download again with its reason, but Don't want it still takes the song
    held = gone(file_gone="2026-11-18", upgrade={**PARKED, "auto_refused": REFUSED})
    assert missing.view("t1", held, state(), place, TODAY)["dim"] is False
    assert missing.view("local:1", own(rekordbox_check={"reason": "swapped"}), state(), place, TODAY)["dim"] is True
    assert missing.view("t1", gone(online=False), state(), place, TODAY)["dim"] is True
    assert missing.view("t1", gone(), state(), place, TODAY)["dim"] is False


def test_the_view_says_the_buttons_label_tone_and_foot_note_and_whether_to_do_lists_the_song():
    # M1: the window makes none of it. `foot_note` is the reason's words under a disabled button, null when the note
    # above says them already (found in several places; its drive away) or nothing holds the action back.
    never = state({"never": {"t1": {}}})
    v = missing.view("t1", gone(), never, place, TODAY)    # on Never download: Don't want it, nothing holds it back
    assert (v["action"], v["why_not"], v["foot_note"], v["also"]) == ("dont_want", None, None, None)
    v = missing.view("local:1", own(rekordbox_check={"reason": "swapped"}), state(), place, TODAY)
    assert (v["label"], v["tone"], v["foot_note"]) == ("Don't want it…", "danger", v["words"])
    assert v["foot_note"] == "Its rekordbox check is still open: finish it first."
    twice = state({"ambiguous": {"t1": ["Library/A/x.aiff", "/Volumes/Example/y.aiff"]}})
    assert missing.view("t1", gone(), twice, place, TODAY)["foot_note"] is None
    away = missing.view("t1", gone(online=False), state(), place, TODAY)
    assert (away["why_not"], away["foot_note"]) == ("away", None) and away["words"] == missing.REASONS["away"]
    refused = {"reason": "space", "message": "Not enough free space on that drive.", "at": "2026-11-18T09:00:00"}
    held = missing.view("t1", gone(file_gone="2026-11-18", upgrade={**PARKED, "auto_refused": refused}), state(), place,
                        TODAY)
    assert held["foot_note"] == "Not enough free space on that drive." and held["in_missing_files"] is True
    # the second button has its own reason: found in several places holds both back, check_open only Don't want it
    assert held["also"]["why_not"] is None
    checked = missing.view("t1", gone(rekordbox_check={"reason": "swapped"}), state(), place, TODAY)
    assert (checked["why_not"], checked["also"]["why_not"]) == (None, "check_open")
    assert missing.view("t1", gone(), state(), place, TODAY)["foot_note"] is None


def test_in_missing_files_is_the_rule_that_decides_whether_to_do_lists_the_song():
    # W3: one rule (`in_group`) for the group, the Library's rows and the details
    refused = {"reason": "space", "message": "No room.", "at": "2026-11-18T09:00:00"}
    assert missing.in_group(gone()) and missing.in_group(own())
    assert not missing.in_group(gone(file_gone="2026-11-18"))
    assert missing.in_group(gone(file_gone="2026-11-18", upgrade={**PARKED, "auto_refused": refused}))
    asked = missing.view("t1", gone(file_gone="2026-11-18"), state(), place, TODAY)
    assert (asked["why_not"], asked["in_missing_files"]) == ("asked", False)
    for entry in (gone(), own(), gone(file_gone="2026-11-18", upgrade={**PARKED, "auto_refused": refused})):
        assert (views._group(entry) == "missing_file") is missing.in_group(entry)


def test_the_item_line_says_since_when_and_where_it_was():
    assert missing.item_detail("t1", gone(), state(), place, TODAY) == "Missing since 12 Nov · was in Techno 2019"
    assert missing.item_detail("t1", gone(missing_since="2025-12-30T08:00:00"), state(), place, TODAY) == (
        "Missing since 30 Dec 2025 · was in Techno 2019")
    assert missing.item_detail("t1", gone(), state(), None, TODAY) == "Missing since 12 Nov"
    assert missing.detail_view("t1", gone(), state(), None, TODAY)["line"] == "Missing since 12 Nov."
    twice = state({"ambiguous": {"t1": ["Library/A/x.aiff", "/Volumes/Example/y.aiff"]}})
    assert missing.item_detail("t1", gone(), twice, place, TODAY) == "In 2 places now · keep one and it links again"


def test_the_details_line_and_hint_by_action():
    d = missing.detail_view("t1", gone(), state(), place, TODAY)
    assert d["line"] == "Missing since 12 Nov. It was in Techno 2019."
    assert d["hint"] == ("Put the file back in any watched folder and it links again with everything it had. "
                         "Or download it again at your next sync, or let it go with Don't want it.")
    assert d["hint_library"] == ("Put the file back in any watched folder and it links again with everything it had. "
                                 "Or open it in To-do to download it again, or right-click it and choose "
                                 "Don't want it.")
    d = missing.detail_view("t1", gone(upgrade=PARKED), state(), place, TODAY)
    assert d["hint"] == ("Put the file back in any watched folder and it links again with everything it had. "
                         "Or press Download again: the better version already waiting for it goes in at your next "
                         "sync, and nothing is downloaded. Or let it go with Don't want it.")
    assert d["hint_library"] == ("Put the file back in any watched folder and it links again with everything it had. "
                                 "Or open it in To-do to download it again: the better version already waiting for it "
                                 "goes in, and nothing is downloaded. Or right-click it and choose Don't want it.")
    d = missing.detail_view("local:1", own(), state(), place, TODAY)
    assert d["hint"] == ("Put the file back in any watched folder and it links again with everything it had. "
                         "Or let it go with Don't want it.")
    assert d["hint_library"] == ("Put the file back in any watched folder and it links again with everything it had. "
                                 "Or right-click it and choose Don't want it.")
    d = missing.detail_view("local:1", own(upgrade=PARKED), state(), place, TODAY)
    assert d["hint"].endswith("Or let it go with Don't want it. Its better version waiting in Upgrade ready goes "
                              "with it.")
    assert d["hint_library"].endswith("Or right-click it and choose Don't want it. Its better version waiting in "
                                      "Upgrade ready goes with it.")
    assert d["action"] == "dont_want" and d["upgrade_waiting"] is True       # the item's fields are in it too


def test_the_librarys_hint_of_a_hidden_song_says_where_to_find_it():
    """To-do lists a hidden song only under Show hidden, which "Open in To-do" doesn't switch on (the Library offers
    no such button for it)."""
    back = "Put the file back in any watched folder and it links again with everything it had. "
    d = missing.detail_view("t1", gone(hidden=True), state(), place, TODAY)
    assert d["hint_library"] == back + ("You hid it from To-do: show hidden tracks there to download it again, or "
                                        "right-click it and choose Don't want it.")
    assert d["hint"] == missing.HINT_DOWNLOAD  # To-do's own hint: its buttons are there
    d = missing.detail_view("t1", gone(hidden=True, upgrade=PARKED), state(), place, TODAY)
    assert d["hint_library"] == back + (
        "You hid it from To-do: show hidden tracks there to download it again. The better version already waiting for "
        "it then goes in, and nothing is downloaded. Or right-click it and choose Don't want it.")
    d = missing.detail_view("local:1", own(hidden=True), state(), place, TODAY)
    assert d["hint_library"] == missing.HINT_DONT_WANT_LIBRARY


def test_the_hint_does_not_advise_an_action_the_button_below_it_refuses():
    # M3: both hints follow why_not. The Library's points at To-do's buttons and the row's right-click, so a reason that
    # disables the one (and, for a drive or folder that is away, removes the other) is what it says too
    back = missing.COMES_BACK
    check = missing.detail_view("local:1", own(rekordbox_check={"reason": "swapped"}), state(), place, TODAY)
    assert check["why_not"] == "check_open" and check["hint"] == check["hint_library"] == back
    # beside a Download again that runs, the open check holds only Don't want it: neither hint advises it
    for entry in (gone(rekordbox_check={"reason": "swapped"}),
                  gone(rekordbox_check={"reason": "swapped"}, upgrade=PARKED, hidden=True)):
        beside = missing.detail_view("t1", entry, state(), place, TODAY)
        assert (beside["why_not"], beside["also"]["why_not"]) == (None, "check_open")
        assert beside["hint"] == beside["hint_library"] == back
    refused = {"reason": "space", "message": "No room.", "at": "2026-11-18T09:00:00"}
    held = missing.detail_view("t1", gone(file_gone="2026-11-18", upgrade={**PARKED, "auto_refused": refused}), state(),
                               place, TODAY)
    assert held["why_not"] == "place_refused" and held["hint"] == held["hint_library"] == back
    for key, entry in (("t1", gone(online=False)), ("local:1", own(online=False))):  # "put it back" is wrong advice offline
        away = missing.detail_view(key, entry, state(), place, TODAY)
        assert away["why_not"] == "away" and away["hint"] == away["hint_library"] == missing.REASONS["away"]
    twice = state({"ambiguous": {"t1": ["Library/A/x.aiff", "/Volumes/Example/y.aiff"]}})
    assert missing.detail_view("t1", gone(), twice, place, TODAY)["hint"] == missing.HINT_TWICE
    there = missing.detail_view("t1", gone(), state(), place, TODAY, {"Library": "missing"})  # the live look, not the row
    assert there["why_not"] == "folder_missing"
    assert there["hint"] == there["hint_library"] == missing.REASONS["folder_missing"]


def test_a_song_asked_for_already_says_it_happens_at_the_next_sync_not_to_do_it_again():
    # W3: To-do doesn't list it (in_missing_files false); the Library's note says what is true instead of "open it in To-do"
    said = f"{missing.COMES_BACK} You asked for it already: it happens at your next sync."
    for entry in (gone(file_gone="2026-11-18"), gone(file_gone="2026-11-18", upgrade=PARKED)):
        d = missing.detail_view("t1", entry, state(), place, TODAY)
        assert (d["why_not"], d["in_missing_files"]) == ("asked", False)
        assert d["hint"] == d["hint_library"] == said


def test_a_song_found_in_two_places_says_where_and_what_to_do():
    twice = state({"ambiguous": {"t1": ["Library/A/x.aiff", "/Volumes/Example/y.aiff"]}})
    d = missing.detail_view("t1", gone(), twice, place, TODAY)
    assert d["line"] == "Found in 2 places: Techno 2019 and Old crates."
    assert d["hint"] == d["hint_library"] == "Delete or move away the copies you don't want; the one left links again."
    assert d["why_not"] == "found_twice"
    three = state({"ambiguous": {"t1": ["Library/A/x.aiff", "/V/y.aiff", "/V/z.aiff"]}})
    assert missing.detail_view("t1", gone(), three, place, TODAY)["line"] == (
        "Found in 3 places: Techno 2019, Old crates and Old crates.")

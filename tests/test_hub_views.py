import copy
import json
import unicodedata
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import time

import pytest

from discjockey import accounts, models, pacing, report, words
from discjockey.cli.render import generic, layout
from discjockey.hub import actions, views
from discjockey.rekordbox.master import Status
from discjockey.models import (Action, BatchResult, BatchRow, FetchedPlaylist, MoveRow, Plan, PlannedMove, PlaylistInfo,
                               PlaylistLine, PlaylistRecord, RecordedTrack, SourceTrack)
from discjockey.planner import ENTRY_KEYS, TidyRow, tidy_rows
from discjockey import playlists_file as pf
from discjockey.playlists_file import Loaded, Row
from discjockey import tidy
from discjockey.tidy import rename_offer
from discjockey.run import Prepared
from discjockey.library import empty_state
from discjockey.settings import Account, Settings

TODAY = date(2026, 10, 20)
NOW = datetime(2026, 10, 20, 21, 47)
SETUP_OK = {"complete": True, "playlists": True}


def e(status="lossless", folder="A", cutoff=None, in_playlists=True, **kw):
    entry = dict.fromkeys(ENTRY_KEYS)
    entry.update(aliases=[], artist="Artist", title="Song", duration_ms=180000, folder=folder, status=status,
                 path=None if status == "missing" else f"Library/{folder}/x.aiff", cutoff_hz=cutoff,
                 source=None if status == "missing" else "qobuz", rejected_sources=[], in_playlists=in_playlists)
    entry.update(kw)
    return entry


def state(**tracks):
    return {"version": 1, "tracks": tracks, "pending": [], "qobuz_usage": {"days": {}, "signals": []}}


def t(tid):
    return SourceTrack(tid, f"Song {tid}", ("Artist",), "Al", None, 180000, None)


def a(kind, tid, reason="", **kw):
    return Action(kind, tid, "A", t(tid), (0, 0), reason=reason, **kw)


def read_with(actions, st=None):
    st = st or state()
    return views.ReadView(Prepared(None, st, Settings(), Plan(st, actions, [], []), None), datetime(2026, 10, 20, 21, 45))


@pytest.mark.parametrize("entry,cls,label", [
    (e(), "lossless", "LOSSLESS"),
    (e("not_lossless", cutoff=20000), "good_lossy", "20.0 kHz"),
    (e("not_lossless", cutoff=17000), "weak", "17.0 kHz"),
    (e("not_lossless", cutoff=16000), "weak", "16.0 kHz"),
    (e("not_lossless", cutoff=None), "good_lossy", "LOSSY"),
    (e("fake_lossless", cutoff=16000), "fake", "FAKE · 16.0 kHz"),
    (e("missing"), "missing", "NOT FOUND"),
])
def test_quality_classes(entry, cls, label):
    assert (views.quality_class(entry), views.quality_label(entry)) == (cls, label)


def test_lossless_share_counts_tracks_in_playlists_hidden_ones_too():
    s = state(a=e(), b=e("not_lossless", cutoff=16000, hidden=True), c=e("missing"), d=e(in_playlists=False),
              f=e())
    share = views.lossless_share(s)
    assert (share["share"], share["lossless"], share["total"]) == (0.5, 2, 4)
    assert share["by_quality"] == {"lossless": 2, "good_lossy": 0, "weak": 1, "fake": 0, "missing": 1}


def test_lossless_share_without_tracks_is_a_dash():
    assert views.lossless_share(state())["share"] is None


@pytest.mark.parametrize("lossless,other,share", [(0, 0, None), (3, 0, 1.0), (0, 3, 0.0), (1, 2, 0.3333),
                                                  (99999, 1, 0.9999), (1, 99999, 0.0001)])
def test_a_share_is_rounded_to_all_or_none_only_when_it_is(lossless, other, share):
    by = {"lossless": lossless, "good_lossy": other, "weak": 0, "fake": 0, "missing": 0}
    assert views.share_of(by) == share


def test_the_health_line_counts_songs_that_are_not_checked_yet_as_songs():
    st = state(a=e(import_state="identified"), b=e(import_state="identified"))
    tile = views.lossless_share(st)
    assert (tile["share"], tile["total"], tile["share_text"], tile["by_quality_text"]) == \
        (None, 0, "lossless · none checked yet", None)
    assert views.lossless_share(state())["share_text"] == "lossless · no tracks yet"


def test_each_folder_bar_says_its_own_songs_in_words():
    st = state(a=e(), b=e("missing"), c=e("not_lossless", folder="B", cutoff=16000, import_state="identified"))
    folders = {f["folder"]: f for f in views.folder_bars(st, ["A", "B", "Nothing {yet}"])}
    assert (folders["A"]["count_text"], folders["A"]["by_quality_text"], folders["A"]["tip_text"]) == \
        ("2 · 50 %", "1 lossless · 1 missing", "A · 2 tracks · 50 % lossless · 1 not found")
    assert (folders["B"]["count_text"], folders["B"]["by_quality_text"], folders["B"]["tip_text"]) == \
        ("1 · —", None, "B · 1 track · none checked yet")
    assert (folders["Nothing {yet}"]["count_text"], folders["Nothing {yet}"]["tip_text"]) == \
        ("empty", "Nothing {yet} · empty")


def test_the_dashboard_and_the_library_say_the_same_quality_words():
    st = state(a=e(), b=e("not_lossless", cutoff=16000), c=e("not_lossless", cutoff=20000), d=e("fake_lossless"),
               f=e(folder="B"))
    for key, entry in st["tracks"].items():
        entry["path"] = f"Library/{entry['folder']}/{key}.aiff"
    d = views.dashboard(st, Settings(), read_with([], st), [], ["A", "B"], SETUP_OK, TODAY, NOW, False)

    def strip(view, key=None):
        return views.library(st, view, key, "", "all", "artist", today=TODAY, lines=[])["summary"]["by_quality_text"]
    assert d["tiles"]["lossless"]["by_quality_text"] == strip("all") == "2 lossless · 1 good lossy · 1 weak · 1 fake"
    assert d["folders"][0]["by_quality_text"] == strip("folder", "Library/A")
    assert d["folders"][1]["by_quality_text"] == strip("folder", "Library/B") == "1 lossless"


def test_the_status_page_says_the_health_and_each_folder_once():
    st = state(a=e(), b=e("missing"), c=e(folder="B", import_state="identified"))
    d = views.dashboard(st, Settings(), read_with([], st), [], ["A", "B", "C"], SETUP_OK, TODAY, NOW, False)
    text = layout.render(generic.page({"lossless": d["tiles"]["lossless"], "folders": d["folders"]}))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    assert {"Share 50 % lossless · 1 of 2 tracks · 1 not found", "By quality 1 lossless · 1 missing",
            "Folder Tracks Lossless By quality", "A 2 50 % 1 lossless · 1 missing", "B 1 — none",
            "C 0 — none"} <= set(lines)
    # nothing checked: the line alone, no share and no bar
    empty = views.dashboard(state(), Settings(), read_with([]), [], [], SETUP_OK, TODAY, NOW, False)
    text = layout.render(generic.page({"lossless": empty["tiles"]["lossless"]}))
    assert [" ".join(line.split()) for line in text.splitlines()][-1] == "Share lossless · no tracks yet"


@pytest.mark.parametrize("downloads,minutes", [(0, 0), (1, 5), (4, 5), (12, 15), (21, 25), (60, 70)])
def test_run_minutes(downloads, minutes):
    assert views.run_minutes(downloads) == minutes


@pytest.mark.parametrize("rest,remaining,limit,days", [
    (0, 10, 60, 0), (12, 43, 60, 1), (43, 43, 60, 1), (44, 43, 60, 2), (250, 23, 60, 1 + 4),
    (108, 30, 66, 1 + 2),  # some left today: today counts as a day
    (250, 0, 60, 5), (108, 0, 66, 2), (1, 0, 60, 1),  # nothing left today: it starts tomorrow, today isn't a day
])
def test_days_to_load(rest, remaining, limit, days):
    assert views.days_to_load(rest, remaining, limit) == days


def test_still_to_load_with_nothing_left_today_does_not_fit_today():
    read = read_with([a("acquire", f"t{i}", "new") for i in range(108)])
    assert views.still_to_load(read.prep, {"remaining": 0, "limit": 66}, state()) == {
        "count": 108, "days": 2, "fits_today": False}
    one = read_with([a("acquire", "t0", "new")])
    assert views.still_to_load(one.prep, {"remaining": 0, "limit": 66}, state()) == {
        "count": 1, "days": 1, "fits_today": False}


@pytest.mark.parametrize("limit,level,label", [(10, 1, "careful"), (40, 1, "careful"), (41, 2, "normal"),
                                               (60, 2, "normal"), (80, 4, "fast"), (90, 4, "fast"),
                                               (100, 4, "fast"), (101, 5, "risky")])
def test_assessment(limit, level, label):
    got = views.assessment(limit)
    assert (got["level"], got["label"]) == (level, label)
    assert got["tone"] == ("good", "good", "warn", "warn", "problem")[level - 1]
    assert got["title_text"] and got["sub_text"]


def test_budget_numbers_with_carry_over_and_extra():
    s = state()
    s["qobuz_usage"]["days"] = {"2026-10-19": 40, "2026-10-20": 37}
    money = views.budget(s, Settings(60, "2026-10-20", 5), TODAY)
    assert money == {"used": 37, "allowance": 85, "limit": 60, "carry_over": 20, "extra": 5, "remaining": 48}


def test_plan_counts_and_estimate():
    actions = [a("acquire", "t1", "new"), a("acquire", "t2", "retry"), a("adopt_bought", "t4"), a("upgrade", "t5")]
    assert views.plan_counts(actions) == {"new": 1, "retries": 1, "redownloads": 0, "bought": 1,
                                          "weekly_checks": 1}
    assert views.estimate(actions, {"remaining": 2, "limit": 60}) == {
        "duration_min": 5, "qobuz_limit": 60, "qobuz_needed": 3, "qobuz_left": 2, "qobuz_uses": 2,
        "accounts": [], "left": 2, "limit": 60}
    many = [a("acquire", f"n{i}") for i in range(195)]
    assert views.estimate(many, {"remaining": 10, "limit": 60})["duration_min"] == 10  # the rest waits, quickly
    assert views.estimate(many, {"remaining": 0, "limit": 60})["duration_min"] == 0


def test_minutes_table_is_the_formula_once():
    table = views.minutes_by_downloads(200)
    assert len(table) == 201 and table[0] == 0
    assert [table[n] for n in (1, 10, 45, 195)] == [5, 10, 50, 230]  # round(10.5) == 10, round(45.5) == 46
    assert table == [views.run_minutes(n) for n in range(201)]
    assert views.minutes_by_downloads(0) == [0]


def test_sync_preview_gives_the_minutes_for_every_count_the_page_can_tick():
    actions = [a("acquire", f"n{i}", "new") for i in range(12)] + [a("adopt_bought", "m1"), a("upgrade", "u1")]
    st = state()
    p = views.sync_preview(read_with(actions, st), st, Settings(), TODAY, NOW, False)
    est = p["estimate"]
    assert est["qobuz_needed"] == 13
    # one entry for 0 .. the downloads that fit today: the page ticks any subset of them
    assert est["minutes_by_downloads"] == views.minutes_by_downloads(est["qobuz_uses"])
    assert est["duration_min"] == est["minutes_by_downloads"][-1]
    assert "minutes_by_downloads" not in views.estimate(actions, None)  # the dashboard's estimate stays as it was


def test_sync_preview_names_the_folder_of_an_own_song_never_blank():
    # an upgrade check of an imported file belongs to no playlist: its action has no folder (live check, 2026-10-31)
    own = Action("upgrade", "own1", "", t("own1"), (1, 0))
    st = state(own1=e(folder="", path="/Music/Old/Techno/x.mp3"), own2=e(folder="", path=None))
    actions = [a("upgrade", "u1"), own, Action("upgrade", "own2", "", t("own2"), (1, 1))]
    read = read_with(actions, st)
    rows = {r["track_id"]: r for g in views.sync_preview(read, st, Settings(), TODAY, NOW, False,
                                                         where=lambda path: "Techno")["groups"] for r in g["actions"]}
    assert (rows["u1"]["folder"], rows["own1"]["folder"], rows["own2"]["folder"]) == ("A", "Techno", views.OWN_MUSIC)
    bare = views.sync_preview(read, st, Settings(), TODAY, NOW, False)["groups"][0]["actions"]
    assert all(r["folder"] for r in bare)


def test_sync_preview_says_why_where_and_whether_each_row_is_left_out():
    lines = [PlaylistLine("A", "pa", 1), PlaylistLine("B", "pb", 2)]
    fetched = [FetchedPlaylist(lines[0], [t("both"), t("solo")], []),
               FetchedPlaylist(lines[1], [t("both"), t("never")], [])]
    st = state()
    st["never"] = {"never": {"artist": "Artist", "title": "x", "folder": "B", "at": "2026-10-18"}}
    actions = [a("acquire", "solo", "retry"), a("acquire", "both", "new"), a("acquire", "never", "new")]
    read = views.ReadView(Prepared(None, st, Settings(), Plan(st, actions, [], []), None, lines, fetched), NOW)

    def preview(settings):
        p = views.sync_preview(read, st, settings, TODAY, NOW, False)
        return p, {r["track_id"]: r for g in p["groups"] for r in g["actions"]}

    p, rows = preview(Settings())
    assert {k: (r["why"], r["section"], r["left_out"]) for k, r in rows.items()} == {
        "solo": ("retry", "A", False), "both": ("new", "A", False)}
    assert p["sections"] == [{"name": "A", "marked": True}]
    assert p["never"][0]["why"] == "new" and not {"section", "left_out", "run"} & set(p["never"][0])
    # A switched off: the song only it holds is left out, the one in B too stands under B
    p, rows = preview(Settings(scope_off=("playlist:pa",)))
    assert (rows["solo"]["section"], rows["solo"]["left_out"]) == ("A", True)
    assert (rows["both"]["section"], rows["both"]["left_out"]) == ("B", False)
    assert p["sections"] == [{"name": "B", "marked": False}]
    # everything off: no section to draw, every row still in the groups
    p, rows = preview(Settings(scope_off=("playlist:pa", "playlist:pb")))
    assert p["sections"] == [] and len(rows) == 2 and all(r["left_out"] for r in rows.values())
    assert views.sync_preview(views.ReadView(), st, Settings(), TODAY, NOW, False)["sections"] == []


def mixed_plan():
    """A plan with every group, an own song's weekly check, a song without a file and one set to "never download"."""
    lines = [PlaylistLine("A", "pa", 1), PlaylistLine("B", "pb", 2)]
    st = state(old=e("missing"), gone=e(path=None), mine=e("not_lossless", path="Library/A/z.aiff"),
               own=e("not_lossless", folder="", path="/Volumes/Ex/Techno/x.mp3", in_playlists=False))
    st["never"] = {"never": {"artist": "Artist", "title": "x", "folder": "B", "at": "2026-10-18"}}
    fetched = [FetchedPlaylist(lines[0], [t("new"), t("old"), t("bought")], []),
               FetchedPlaylist(lines[1], [t("gone"), t("mine"), t("never")], [])]
    actions = [Action("adopt_bought", "bought", "A", t("bought"), (0, 0), src="Library/A/y.wav"),
               a("acquire", "new", "new"), a("acquire", "old", "retry"),
               Action("acquire", "gone", "B", t("gone"), (1, 0), reason="redownload"),
               Action("acquire", "never", "B", t("never"), (1, 2), reason="new"),
               Action("upgrade", "mine", "B", t("mine"), (1, 1)), Action("upgrade", "own", "", t("own"), (2, 0))]
    watched = [WatchedFolder(1, Path("/m/Library"), "library"), WatchedFolder(2, Path("/Volumes/Ex/Techno"), "import")]
    places = views.song_places(st, [Row(ln.folder, f"https://open.spotify.com/playlist/{ln.playlist_id}", True)
                                    for ln in lines], watched, {})
    read = views.ReadView(Prepared(None, st, Settings(), Plan(st, actions, [], []), None, lines, fetched), NOW)
    return read, st, places


def test_plan_rows_say_the_six_facts_of_every_row_of_the_preview():
    read, st, places = mixed_plan()
    settings = Settings(scope_off=("playlist:pb",), weekly_off=("retry",))
    where = lambda path: "Techno"
    p = views.sync_preview(read, st, settings, TODAY, NOW, False, where=where, places=places)
    shown = [r for g in p["groups"] for r in g["actions"]]
    todo, never = views.planned(read.prep, st)
    rows = views.plan_rows(read.prep, todo, settings.scope_off, settings.weekly_off,
                           views.plan_index(read.prep, places), where)
    assert rows == [{k: r[k] for k in ("id", "kind", "in", "run", "left_out", "section")} for r in shown]
    assert [g["key"] for g in p["groups"]] == ["acquire:new", "acquire:retry", "acquire:redownload", "adopt_bought",
                                              "upgrade"]
    assert {r["track_id"]: (r["run"], r["section"], r["left_out"]) for r in shown} == {
        "bought": (0, "A", False), "new": (1, "A", False), "old": (2, "A", True), "gone": (3, "B", True),
        "mine": (4, "B", True), "own": (5, "Techno", False)}
    assert [r["track_id"] for r in p["never"]] == ["never"] and p["never"][0]["id"] not in {r["id"] for r in rows}
    # the order a row's fields have had on the wire
    assert list(shown[0])[-6:] == ["why", "id", "in", "run", "section", "left_out"]
    # only the own song's section is read from `where`
    bare = views.plan_rows(read.prep, todo, settings.scope_off, settings.weekly_off, views.plan_index(read.prep, places))
    assert [r["id"] for r, b in zip(rows, bare) if r != b] == [shown[-1]["id"]]


def test_the_dashboards_next_sync_needs_the_folders_only_while_a_collection_is_off():
    read, st, places = mixed_plan()

    def ready(settings, folders):
        return views.dashboard(st, settings, read, [], [], SETUP_OK, TODAY, NOW, False, places=folders)["ready"]

    for weekly_off in ((), ("retry",), ("weekly", "retry")):
        assert ready(Settings(weekly_off=weekly_off), places) == ready(Settings(weekly_off=weekly_off), None)
    # a playlist off: a song its folder keeps in the sync is lost without the folders, so the api looks them up then
    folders = lambda path: [("folder:/Volumes/Ex/Techno", "Techno")] if path.endswith("z.aiff") else places(path)
    off = Settings(scope_off=("playlist:pb",))
    assert ready(off, folders)["run_tracks"] == ready(off, places)["run_tracks"] + 1 == ready(off, None)["run_tracks"] + 1


def test_the_dashboard_has_one_thing_to_say_of_the_next_sync():
    read, st, places = mixed_plan()
    for off in ((), ("playlist:pa",), ("playlist:pa", "playlist:pb", "folder:/Volumes/Ex/Techno")):
        ready = views.dashboard(st, Settings(scope_off=off), read, [], [], SETUP_OK, TODAY, NOW, False,
                                places=places)["ready"]
        said = (ready["up_to_date_text"] is not None, ready["blocked_text"] is not None, ready["run_tracks"] > 0)
        assert sum(said) == 1, (off, ready)
    # a plan whose only song is "never download" has no action
    only_never = views.ReadView(Prepared(None, st, Settings(), Plan(st, [a("acquire", "never", "new")], [], []), None,
                                         [PlaylistLine("B", "pb", 2)],
                                         [FetchedPlaylist(PlaylistLine("B", "pb", 2), [t("never")], [])]), NOW)
    ready = views.dashboard(st, Settings(), only_never, [], [], SETUP_OK, TODAY, NOW, False)["ready"]
    assert (ready["up_to_date_text"], ready["blocked_text"], ready["run_tracks"]) == ("1 playlist · 1 track", None, 0)


def day_card(settings, used=None, actions=(), st=None):
    """The Dashboard's day card of a plan of `actions`, `used` downloads today by account: (counts of the bar's parts,
    the bar, limits_text, limits_tip_text). Without `st`, yesterday used every account's day up: nothing carried over."""
    if st is None:
        st = state()
        for service in accounts.SERVICES:
            st[f"{service}_usage"] = {"days": {"2026-10-19": 1000}, "signals": []}
    for service, n in (used or {}).items():
        st[f"{service}_usage"]["days"][TODAY.isoformat()] = n
    ready = views.dashboard(st, settings, read_with(list(actions), st), [], [], SETUP_OK, TODAY, NOW, False)["ready"]
    bar = ready["day_bar"]
    counts = None if bar is None else {k: bar[k]["count"] for k in ("used", "today", "later", "free") if bar[k]}
    return counts, bar, ready["limits_text"], ready["limits_tip_text"]


NEW = [a("acquire", f"n{i}", "new") for i in range(3)]
NO_QOBUZ = {"qobuz_skipped": True, "accounts": {"youtube": Account("chrome", 40), "soundcloud": Account("firefox", 30)}}


def test_the_day_card_sums_what_every_account_that_counts_used_and_has_left():
    # without Qobuz both accounts count: not what the first used plus what both have left, and not one name
    counts, _, text, tip = day_card(Settings(**NO_QOBUZ), {"youtube": 4, "soundcloud": 30}, NEW)
    assert counts == {"used": 34, "today": 3, "free": 33}
    assert (text, tip) == ("Both accounts · 70 today", "YouTube Premium: 40 a day\nSoundCloud Go+: 30 a day")
    # with Qobuz the accounts behind it don't add to the day
    counts, _, text, _ = day_card(Settings(accounts={"youtube": Account("chrome", 40)}), {"youtube": 4}, NEW)
    assert counts == {"today": 3, "free": 57} and text == "Qobuz · 60 today"


@pytest.mark.parametrize("used", [0, 30, 60, 90])
@pytest.mark.parametrize("limit", [1, 2, 60])
def test_the_parts_of_the_day_card_add_up_to_the_day(used, limit):
    # a limit lowered below today's use leaves the bar full: no part is negative, nothing is over its end
    counts, bar, text, _ = day_card(Settings(daily_qobuz_limit=limit), {"qobuz": used}, NEW)
    day = used + max(limit - used, 0)
    assert all(n > 0 for n in counts.values())
    assert counts.get("used", 0) + counts.get("today", 0) + counts.get("free", 0) == day
    assert counts.get("today", 0) + counts.get("later", 0) == len(NEW) and text == f"Qobuz · {day} today"
    assert "free" not in counts or "later" not in counts


def test_a_used_up_day_and_an_up_to_date_library_each_give_a_bar_that_is_true():
    counts, bar, _, _ = day_card(Settings(daily_qobuz_limit=5), {"qobuz": 5}, NEW)
    assert counts == {"used": 5, "later": 3} and bar["text"] == "Used 5 · Tomorrow 3"
    counts, bar, text, _ = day_card(Settings(daily_qobuz_limit=5), {"qobuz": 2})
    assert counts == {"used": 2, "free": 3} and bar["note_text"] is None and text == "Qobuz · 5 today"
    # no daily limit: nothing to draw while up to date, else this sync's own bar, and no words about a limit
    assert day_card(Settings(qobuz_skipped=True)) == (None, None, None, None)
    counts, bar, text, tip = day_card(Settings(qobuz_skipped=True), actions=NEW)
    assert counts == {"today": 3} and bar["note_text"] == words.NO_DAILY_LIMIT and (text, tip) == (None, None)


def test_the_status_page_says_the_day_in_one_line_and_the_limit_only_where_there_is_one():
    def lines(settings, actions):
        d = views.dashboard(state(), settings, read_with(actions), [], [], SETUP_OK, TODAY, NOW, False)
        text = layout.render(generic.page({"ready": d["ready"]}))
        return [" ".join(line.split()) for line in text.splitlines()]

    assert {"Day This sync 3 · 77 left", "Day limit Qobuz · 80 today",
            "Day limit from Qobuz: 60 + 20 carried over"} <= set(lines(Settings(), NEW))
    free = lines(Settings(qobuz_skipped=True), NEW)
    assert "Day Today 3 · No daily limit" in free and not any(line.startswith("Day limit") for line in free)
    assert not any(line.startswith("Day") for line in lines(Settings(qobuz_skipped=True), []))  # up to date: no bar


def test_the_day_limit_says_where_todays_allowance_comes_from():
    st = state()
    st["qobuz_usage"]["days"] = {"2026-10-19": 40}
    extra = Settings(extra_date=TODAY.isoformat(), extra_amount=10)  # yesterday left 20: they carry over
    assert day_card(extra, st=st)[3] == "Qobuz: 60 + 20 carried over + 10 extra"


def test_sync_preview_says_its_kinds_and_scope_line():
    lines = [PlaylistLine("A", "pa", 1)]
    st = state()
    actions = [a("acquire", "one", "new"), a("upgrade", "two")]
    read = views.ReadView(Prepared(None, st, Settings(), Plan(st, actions, [], []), None, lines,
                                   [FetchedPlaylist(lines[0], [t("one"), t("two")], [])]), NOW)
    p = views.sync_preview(read, st, Settings(weekly_off=("weekly",)), TODAY, NOW, False)
    assert [(k["key"], k["count"], k["off"]) for k in p["kinds"]] == [("new", 1, False), ("weekly", 1, True)]
    assert [(k["key"], k["count"]) for k in p["weekly_kinds"]] == [("retry", 0), ("weekly", 1)]
    assert (p["scope_tracks"], p["scope_text"]) == (1, "to sync in 1 playlist")
    empty = views.sync_preview(views.ReadView(), st, Settings(), TODAY, NOW, False)
    assert (empty["kinds"], empty["weekly_kinds"], empty["scope_tracks"], empty["scope_text"]) == ([], [], 0, "")


def test_sync_preview_words_the_note_on_what_is_left_out():
    lines = [PlaylistLine("A", "pa", 1), PlaylistLine("B", "pb", 2), PlaylistLine("C", "pc", 3)]
    fetched = [FetchedPlaylist(lines[0], [t("both"), t("solo")], []), FetchedPlaylist(lines[1], [t("both"), t("weak")], []),
               FetchedPlaylist(lines[2], [t("here")], [])]
    st = state()
    actions = [a("acquire", "solo", "new"), a("acquire", "both", "new"), a("upgrade", "weak"), a("acquire", "here", "new")]
    read = views.ReadView(Prepared(None, st, Settings(), Plan(st, actions, [], []), None, lines, fetched), NOW)

    def said(**settings):
        p = views.sync_preview(read, st, Settings(**settings), TODAY, NOW, False)
        return p["left_out_text"], p["left_out_where_text"]

    assert said() == (None, None)
    assert said(scope_off=("playlist:pa",)) == ("1 more track left out", "Playlists you switched off on the left.")
    assert said(weekly_off=("weekly",)) == ("1 more track left out", "Weekly checks you switched off on the right.")
    assert said(scope_off=("playlist:pa",), weekly_off=("weekly",)) == (
        "2 more tracks left out", "Playlists switched off on the left and weekly checks switched off on the right.")
    # a playlist that is off and keeps no row out is not named: each of its songs stands in another one too
    assert said(scope_off=("playlist:nowhere",), weekly_off=("weekly",))[1] == "Weekly checks you switched off on the right."
    assert said(scope_off=("playlist:pa", "playlist:pb", "playlist:pc")) == (
        "4 tracks left out", "Playlists you switched off on the left.")
    before = views.sync_preview(views.ReadView(), st, Settings(), TODAY, NOW, False)
    assert [before[k] for k in PLAN_WORDS] == [None] * len(PLAN_WORDS)


PLAN_WORDS = ("left_out_text", "left_out_where_text", "limits_text", "never_text", "dropped_text", "ambiguous_text",
              "notes_text", "up_to_date_text")


def test_sync_preview_words_its_closed_lists_the_limits_and_up_to_date():
    lines = [PlaylistLine("A", "pa", 1)]
    fetched = [FetchedPlaylist(lines[0], [t("never"), t("gone")], [])]
    st = state(gone=e("missing"), two=e())
    st["never"] = {"never": {"artist": "Artist", "title": "x", "folder": "A", "at": "2026-10-18"}}
    plan = Plan(st, [a("acquire", "never", "new")], [("two", t("two"), "A", ["1.aiff", "2.aiff"])], ["gone"],
                ["A note."])
    read = views.ReadView(Prepared(None, st, Settings(), plan, None, lines, fetched), NOW)
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False)
    assert (p["never_text"], p["dropped_text"], p["ambiguous_text"], p["notes_text"], p["up_to_date_text"]) == (
        "1 track · your choice, the sync skips it", "1 track · nothing is deleted", "1 track · the sync leaves it alone",
        "1 note", "1 playlist · 2 tracks")
    assert p["empty"] == "up_to_date" and p["limits_text"] == "60 a day"  # nothing to choose: the limit alone
    full = views.sync_preview(read_with([a("acquire", f"n{i}", "new") for i in range(40)]), state(),
                              Settings(daily_qobuz_limit=10), TODAY, NOW, False)
    assert full["up_to_date_text"] is None and full["never_text"] is None
    assert full["limits_text"] == "✦ fits today · 10 a day"


def test_sync_preview_lists_every_collection_a_song_belongs_to():
    # issue 37: a row is in every playlist whose read holds it (a song in two playlists is in both, playlists.txt
    # order) and in every folder of the column its file sits in, outer to inner; a hidden crate has no row, so it is
    # left out; a file in a playlist's own Library folder is in no folder; a Library folder no playlist uses is one
    lines = [PlaylistLine("A", "pa", 1), PlaylistLine("B", "pb", 2), PlaylistLine("C", "pc", 3)]
    st = state(both=e("not_lossless", path="/Volumes/Ex/Music/Techno/2019/Deep/x.mp3"),
               lib=e("not_lossless", folder="", path="Library/Old Stuff/y.mp3", in_playlists=False),
               mine=e("not_lossless", folder="A", path="Library/A/z.aiff"),
               hid=e("not_lossless", folder="", path="/Volumes/Ex/Music/Techno/Hidden/w.mp3", in_playlists=False),
               other=e("not_lossless", folder="", path="/Volumes/Ex/Music/Techno/Loose/v.mp3", in_playlists=False))
    fetched = [FetchedPlaylist(lines[0], [t("both"), t("mine")], []), FetchedPlaylist(lines[1], [t("both")], [])]
    st["never"] = {"both": {"artist": "Artist", "title": "x", "folder": "A", "at": "2026-10-18"}}
    actions = [a("upgrade", k) for k in ("both", "lib", "mine", "hid")] + [a("acquire", "both", "new")]
    read = views.ReadView(Prepared(None, st, Settings(), Plan(st, actions, [], []), None, lines, fetched), NOW)
    watched = [WatchedFolder(1, Path("/m/Library"), "library"), WatchedFolder(2, Path("/Volumes/Ex/Music/Techno"), "import")]
    places = views.song_places(st, [Row(ln.folder, f"https://open.spotify.com/playlist/{ln.playlist_id}", True)
                                    for ln in lines], watched, {"/Volumes/Ex/Music/Techno/Hidden": False})
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False, places=places)
    rows = {r["track_id"]: r["in"] for g in p["groups"] for r in g["actions"]}
    techno = "folder:/Volumes/Ex/Music/Techno"
    assert rows["both"] == ["playlist:pa", "playlist:pb", techno, f"{techno}/2019/Deep"]  # 2019 holds no file: no crate
    assert rows["lib"] == ["folder:Library/Old Stuff"]
    assert rows["mine"] == ["playlist:pa"]
    assert rows["hid"] == [techno]  # its crate is hidden from the sidebar: it goes by its watched folder
    assert p["never"][0]["in"] == rows["both"]
    names = p["collections"]
    assert (names["playlist:pa"], names["playlist:pc"], names[techno], names["folder:Library/Old Stuff"]) == (
        "A", "C", "Techno", "Old Stuff")
    assert names[f"{techno}/2019/Deep"].startswith("Techno › ")
    assert views.sync_preview(views.ReadView(), st, Settings(), TODAY, NOW, False)["collections"] == {}


def test_sync_preview_membership_of_a_playlist_not_read_this_time():
    # a line not read this time (paused Liked music) holds its songs by its last stored read, else by their folder
    lines = [PlaylistLine("Liked", "LM", 1, "youtube_music"), PlaylistLine("Old", "po", 2)]
    st = state(s1=e("not_lossless", folder="Liked"), s2=e("not_lossless", folder="Old"), s3=e("not_lossless", folder="Z"))
    plan = Plan(st, [a("upgrade", "s1"), a("upgrade", "s2"), a("upgrade", "s3")], [], [])
    read = views.ReadView(Prepared(None, st, Settings(), plan, None, lines, [], unread_folders=frozenset({"Liked", "Old"}),
                                      unread_members={"Liked": ["s1"]}), NOW)
    rows = {r["track_id"]: r["in"] for g in views.sync_preview(read, st, Settings(), TODAY, NOW, False)["groups"]
            for r in g["actions"]}
    assert rows == {"s1": ["playlist:youtube_music:LM"], "s2": ["playlist:po"], "s3": []}


def test_sync_preview_covers_come_from_the_tracks_own_file_when_the_service_has_none():
    # the live card of the Sync page takes these links for a track whose service gave no picture (a folder track, or
    # one that is not on Spotify): its file's artwork, else nothing (the page draws its placeholder)
    own = Action("upgrade", "own1", "", t("own1"), (1, 0))
    bare = Action("upgrade", "own2", "", t("own2"), (1, 1))
    st = state(own1=e(folder="", path="/Music/Old/Techno/Ko-lab - Song.aiff"), own2=e(folder="", path="/Music/Old/x.aiff"))
    read = read_with([own, bare], st)
    links = {"own1": "cache/covers/own1.jpg"}
    rows = {r["track_id"]: r for g in views.sync_preview(read, st, Settings(), TODAY, NOW, False,
                                                         cover=lambda tid, entry: links.get(tid))["groups"]
            for r in g["actions"]}
    assert rows["own1"]["cover_url"] == "cache/covers/own1.jpg" and rows["own2"]["cover_url"] is None


def test_still_to_load():
    money = {"remaining": 10, "limit": 60}
    read = read_with([a("acquire", f"t{i}", "new") for i in range(12)] + [a("upgrade", "u")])
    assert views.still_to_load(read.prep, money, state()) == {"count": 12, "days": 2, "fits_today": False}
    assert views.still_to_load(None, money, state()) == {"count": None, "days": None, "fits_today": None}
    never = state()
    never["never"] = {"t0": {}, "t1": {}, "t2": {}}
    assert views.still_to_load(read.prep, money, never) == {"count": 9, "days": 1, "fits_today": True}


def test_read_status():
    read = read_with([])
    st = views.read_status(read, NOW, False, [])
    assert st["read_at"] == "2026-10-20T21:45:00" and st["minutes_ago"] == 2 and not st["offline"]
    assert st["problem_service"] is None and st["services"] == [] and st["lines_changed"] is False
    read = replace(read, problem="offline", message="Cannot reach Spotify.")
    st = views.read_status(read, NOW, True, [])
    assert st["offline"] and st["problem"] == "offline" and st["reading"] and st["read_at"] == "2026-10-20T21:45:00"
    assert st["problem_service"] is None
    assert views.read_status(replace(read, lines_changed=True), NOW, False, [])["lines_changed"] is True


def test_read_status_names_the_service_of_a_problem_and_each_login():
    read = read_with([])
    read = replace(read, problem="not_set_up", problem_service="qobuz", message="Qobuz isn't set up yet.")
    st = views.read_status(read, NOW, False, [("spotify", True), ("qobuz", False)])
    assert (st["problem"], st["problem_service"]) == ("not_set_up", "qobuz")
    assert st["services"] == [{"service": "spotify", "name": "Spotify", "connected": True},
                              {"service": "qobuz", "name": "Qobuz", "connected": False}]
    read = replace(read, problem=None, problem_service=None, message="")  # a good read clears the problem, service included
    assert views.read_status(read, NOW, False, [])["problem_service"] is None
    assert views.dashboard(state(), Settings(), read, [], [], SETUP_OK, TODAY, NOW, False,
                           [("qobuz", True)])["read_status"]["services"][0]["connected"] is True
    assert views.sync_preview(read, state(), Settings(), TODAY, NOW, False,
                              logins=[("qobuz", True)])["read_status"]["services"][0]["service"] == "qobuz"


def test_playlist_rows_name_their_service_and_info_carries_the_hint():
    loaded = Loaded([Row("A", "https://open.spotify.com/playlist/0DiscjockeyExampleList"),
                     Row("B", "https://open.qobuz.com/playlist/900000001")], "v", None)
    infos = {"qobuz:900000001": PlaylistInfo("qobuz", "900000001", "Example", "7", "Example Curator", False, None, 3,
                                             False, True)}
    rows = views.playlists(loaded, {}, infos, state())["rows"]
    assert [(r["playlist_id"], r["service"], r["service_name"]) for r in rows] == [
        ("0DiscjockeyExampleList", "spotify", "Spotify"), ("qobuz:900000001", "qobuz", "Qobuz")]
    assert rows[0]["info"] is None
    assert rows[1]["info"]["hint"] == "Make it public in Qobuz, or use one of your own playlists." and rows[1]["tracks"] == 3
    spotify_info = PlaylistInfo("spotify", "x", "N", "o", "O", False, None, 1, False, False)
    assert views.info_dict(spotify_info)["hint"].startswith("Follow ≠ own")


def test_the_new_services_are_listed_connected_and_their_rows_and_hints_are_worded():
    st = views.read_status(read_with([]), NOW, False, [("spotify", True), ("soundcloud", True), ("youtube_music", True)])
    assert st["services"] == [{"service": "spotify", "name": "Spotify", "connected": True},
                              {"service": "soundcloud", "name": "SoundCloud", "connected": True},
                              {"service": "youtube_music", "name": "YouTube Music", "connected": True}]
    loaded = Loaded([Row("S", "https://soundcloud.com/example-label/sets/example-set"),
                     Row("Y", "https://music.youtube.com/playlist?list=PLEXAMPLE0001")], "v", None)
    infos = {"soundcloud:example-label/sets/example-set": PlaylistInfo(
        "soundcloud", "example-label/sets/example-set", "Example Set", "9", "Example Label", False, None, None, False, True)}
    rows = views.playlists(loaded, {}, infos, state())["rows"]
    assert [(r["playlist_id"], r["service"], r["service_name"]) for r in rows] == [
        ("soundcloud:example-label/sets/example-set", "soundcloud", "SoundCloud"),
        ("youtube_music:PLEXAMPLE0001", "youtube_music", "YouTube Music")]
    assert rows[0]["info"]["track_count"] is None  # a likes list or a set SoundCloud gave no count for
    assert rows[0]["info"]["hint"] == "Make it public in SoundCloud, or use its private share link."
    yt = PlaylistInfo("youtube_music", "x", "N", "o", "O", False, None, 1, False, False)
    assert views.info_dict(yt)["hint"] == "Set it to public or unlisted in YouTube Music."


REPORT = {"started": "2026-10-19T21:47:00", "finished": "2026-10-19T22:11:00", "exit_code": 1, "results": [
    {"section": "new_lossless", "folder": "A", "artist": "X", "title": "1", "track_id": "t1", "status": "lossless",
     "path": "Library/A/X - 1.aiff"},
    {"section": "new_not_lossless", "folder": "B", "artist": "X", "title": "2", "track_id": "t2",
     "status": "not_lossless", "path": "Library/B/not_lossless/X - 2.aiff"},
    {"section": "bought", "folder": "A", "artist": "X", "title": "3", "track_id": "t3", "status": "fake_lossless",
     "path": "Library/A/not_lossless/X - 3.wav"},
    {"section": "moved", "folder": "A", "artist": "X", "title": "4", "track_id": "t4"},
    {"section": "missing", "folder": "A", "artist": "X", "title": "5", "track_id": "t5", "error_kind": "not_found"},
    {"section": "errors", "folder": "A", "artist": "X", "title": "6", "track_id": "t6", "error_kind": "network"},
    {"section": "recovered", "folder": "", "artist": "", "title": "", "track_id": None, "note": "Finished ..."},
]}


def test_run_summary():
    s = views.run_summary("2026-10-19_214700", REPORT, TODAY)
    assert s["duration_s"] == 24 * 60 and s["exit_code"] == 1 and s["stopped_after"] is None
    assert s["counts"] == {"lossless": 1, "lossy": 2, "problems": 2, "moved": 1, "added": 3,
                           "by_quality": {"lossless": 1, "good_lossy": 1, "weak": 0, "fake": 1, "missing": 0},
                           "upgraded": 0, "needs_you": 2, "not_found": 1}
    assert s["when_text"] == "Yesterday 21:47"
    assert views.run_summary("x", {}, TODAY)["when_text"] is None  # a report without a start


def test_the_runs_the_run_and_the_dashboard_count_one_report_alike():
    run_id = "2026-10-19_214700"
    listed = views.runs([(run_id, REPORT)], TODAY)[0]["counts"]
    assert views.run_detail(run_id, REPORT, state(), TODAY)["counts"] == listed
    d = views.dashboard(state(), Settings(), views.ReadView(), [(run_id, REPORT)], [], SETUP_OK, TODAY, NOW, False)
    assert d["last_runs"][0]["counts"] == listed


def test_an_old_run_that_only_moved_files_says_so():
    data = {"started": "2026-10-19T21:47:00", "exit_code": 0, "results": [
        {"section": "moved", "track_id": f"t{n}", "status": "lossless"} for n in range(4)]}
    counts = views.run_summary("x", data, TODAY)["counts"]
    assert (counts["added"], counts["upgraded"], counts["moved"], counts["by_quality"]) == (0, 0, 4, None)
    assert words.run_did_text(counts) == "4 moved"


def test_a_report_of_the_first_release_is_counted():
    row = {"folder": "A", "artist": "X", "title": "1", "note": "", "source": "qobuz", "cutoff_hz": None,
           "path": None, "error_kind": None}  # no `found_status`
    data = {"started": "2026-10-19T21:47:00", "finished": "2026-10-19T22:11:00", "exit_code": 0, "results": [
        {**row, "section": "new_lossless", "track_id": "t1", "status": "lossless"},
        {**row, "section": "upgrade_ready", "track_id": "t2", "status": "not_lossless"}]}  # no `kind`, `crashed`
    s = views.run_summary("x", data, TODAY)
    assert (s["counts"]["added"], s["counts"]["upgraded"], s["auto_upgrade"]) == (1, 0, None)
    assert words.run_did_text(s["counts"]) == "1 added"


def test_stopped_run_says_after_how_many_tracks():
    data = {**REPORT, "exit_code": 130, "results": REPORT["results"] + [
        {"section": "queued", "track_id": "t7", "note": "stopped before this track was done"},
        {"section": "queued", "track_id": "t8", "note": "left out of this run by you"},
        {"section": "queued", "track_id": "t9", "note": "left out of this run by you"}]}
    assert views.run_summary("x", data, TODAY)["stopped_after"] == 6  # unticked tracks are not "after N tracks"


def test_a_stopped_run_counts_a_song_once_and_none_it_did_not_work_on():
    rows = [("queued", "t1"), ("checked", "t2"), ("upgraded", "t2"), ("new_lossless", "t3"), ("rekordbox_check", "t4"),
            ("upgrade_waits", "t5"), ("dropped", "t6"), ("ambiguous", "t7"), ("rekordbox_check", "t2")]
    data = {"exit_code": 130, "results": [{"section": s, "track_id": t} for s, t in rows]}
    assert views.run_summary("x", data, TODAY)["stopped_after"] == 2


def test_a_run_says_how_it_ended():
    assert views.run_summary("x", REPORT, TODAY)["end"] == {
        "state": "problems", "title_text": "Sync finished with some problems", "note_text": None}
    rows = [{"section": "new_lossless", "track_id": "t1"},
            {"section": "queued", "track_id": "t2", "note": "stopped before this track was done"}]
    assert views.run_summary("x", {"exit_code": 130, "results": rows}, TODAY)["end"] == {
        "state": "stopped", "title_text": "Sync stopped",
        "note_text": "Stopped by you after 1 track. Nothing is half done; 1 track waits for the next sync."}


def test_a_crashed_run_says_its_problem_as_the_jobs_end_did():
    data = {"exit_code": 1, "results": [], "crashed": "an old report's note"}
    d = views.run_detail("x", data, state(), TODAY)
    assert d["said"] == words.problem_words("crashed", report.CRASH_MESSAGE, None)
    assert (d["end"]["state"], d["sync_rest"]) == ("crashed", False)
    assert views.run_detail("x", {"exit_code": 1, "results": []}, state(), TODAY)["said"] is None


def test_the_rest_of_a_stopped_run_is_offered_until_a_sync_has_run_since():
    waiting = {"section": "queued", "track_id": "t1", "note": "stopped before this track was done"}
    asked = []

    def offered(code, rows, later=False):
        def since():
            asked.append(1)
            return later
        return views.run_detail("x", {"exit_code": code, "results": rows}, state(), TODAY, synced_since=since)["sync_rest"]

    assert offered(130, [waiting]) is True
    assert offered(130, [waiting], later=True) is False
    assert len(asked) == 2
    for code, rows in ((0, [waiting]), (130, []), (130, [{**waiting, "note": "left out of this run by you"}])):
        assert offered(code, rows) is False
    assert len(asked) == 2  # nothing else is looked at where nothing waits


def test_the_upgrades_ready_and_the_songs_new_since_the_preview_are_told_by_the_newest_report_alone():
    upgrade = {"file": "Upgrades ready/A/x.aiff", "alignment": {"result": "exact"}}
    st = state(u=e("not_lossless", upgrade=upgrade), q=e("not_lossless", upgrade=upgrade),
               h=e("not_lossless", upgrade=upgrade, hidden=True))

    def notes(newest, results):
        d = views.run_detail("x", {"exit_code": 0, "results": results}, st, TODAY, newest=newest)
        return [(n["key"], n["text"], n["act_text"]) for n in d["notes"]]

    rows = [{"section": "queued", "track_id": "t1", "note": report.NEW_SINCE_PREVIEW}]
    assert notes(True, rows) == [("upgrades", "2 upgrades ready to review", "Review"),
                                 ("new_since", "1 new since the check, it waits for the next sync", None)]
    assert notes(False, rows) == [("waiting", "1 track waits for the next sync", None)]
    st["tracks"] = {"h": st["tracks"]["h"]}  # only a hidden one is left: To-do has none ready
    assert notes(True, []) == []


@pytest.mark.parametrize("service", ["qobuz", "youtube", "soundcloud"])
def test_the_notes_know_a_wait_by_the_sentence_the_budget_wrote(service):
    budget = pacing.Budget(empty_state(), lambda: None, Settings(), service=service)
    name = accounts.SERVICE_NAMES[service]
    rows = [{"section": "queued", "track_id": "t1", "note": budget.why_exhausted()}]
    budget.stopped = True
    rows.append({"section": "queued", "track_id": "t2", "note": budget.why_exhausted()})
    assert [(n["key"], name in n["text"]) for n in views.end_notes(rows, None, 0, True)] == [
        ("paused", True), ("limit", True)]


@pytest.mark.parametrize("finished, seconds, text", [
    ("2026-10-19T22:11:00", 1440, "24 min"), ("2026-10-19T21:47:20", 20, "under a minute"),
    (None, None, None), ("2026-10-19T20:47:00", None, None),  # never finished; a clock set back
])
def test_how_long_a_run_took(finished, seconds, text):
    s = views.run_summary("x", {"started": "2026-10-19T21:47:00", "finished": finished}, TODAY)
    assert (s["duration_s"], s["took_text"]) == (seconds, text)


def test_runs_newest_first():
    assert [r["run_id"] for r in views.runs([("2026-10-12_100000", REPORT), ("2026-10-19_214700", REPORT)], TODAY)] == [
        "2026-10-19_214700", "2026-10-12_100000"]


def test_run_detail_for_the_end_screen():
    s = state(u=e("not_lossless", upgrade={"file": "Upgrades ready/A/x.aiff", "alignment": {"result": "exact"}}))
    d = views.run_detail("2026-10-19_214700", REPORT, s, TODAY)
    assert [r["track_id"] for r in _listed(d, "needs_you")] == ["t5", "t6"]
    assert [(p["key"], [r["path"] for r in p["rows"]]) for p in _list(d, "added")["parts"]] == [
        ("A", ["Library/A/X - 1.aiff", "Library/A/not_lossless/X - 3.wav"]),
        ("B", ["Library/B/not_lossless/X - 2.aiff"])]
    assert d["upgrades_ready"] == 1 and d["report_md"] == "reports/2026-10-19_214700.md"
    assert [r["title"] for r in d["sections"]["new_lossless"]] == ["1"]
    assert "queued" not in [p["key"] for p in d["rest"]] and "cover_url" not in d["sections"]["new_lossless"][0]


def test_run_detail_gives_each_row_its_cover_and_the_playlist_order():
    data = {**REPORT, "exit_code": 130, "results": REPORT["results"] + [
        {"section": "queued", "track_id": "t7", "note": "stopped before this track was done"},
        {"section": "queued", "track_id": "t8", "note": "left out of this run by you"}]}
    asked = []

    def cover(track_id, e):
        asked.append(track_id)
        return f"cover/{track_id}" if track_id != "t2" else None
    d = views.run_detail("x", data, state(t1=e()), TODAY, cover=cover, folder_order=["B", "A"])
    assert d["sections"]["new_lossless"][0]["cover_url"] == "cover/t1"
    assert d["sections"]["new_not_lossless"][0]["cover_url"] is None
    assert _listed(d, "needs_you")[0]["cover_url"] == "cover/t5"
    assert "t7" not in asked and "t8" not in asked  # the tracks still waiting get no cover (not shown one by one)
    assert [(p["key"], len(p["rows"])) for p in d["rest"]] == [("queued", 2), ("recovered", 1)]
    assert [p["key"] for p in _list(d, "added")["parts"]] == ["B", "A"]


def test_run_detail_gives_each_row_shown_one_by_one_its_badge_and_leaves_the_report_as_it_is():
    data = {**REPORT, "results": REPORT["results"] + [{"section": "queued", "track_id": "t7", "note": ""}]}
    stored = copy.deepcopy(data)
    d = views.run_detail("x", data, state(), TODAY)
    assert d["sections"]["new_lossless"][0]["badge"] == {
        "tone": "lossless", "quality": "lossless", "text": "LOSSLESS", "row_text": "LOSSLESS", "chip": "lossless",
        "line_text": "full spectrum up to 22 kHz", "picture": "current"}
    assert [r["badge"]["text"] for r in _listed(d, "needs_you")] == ["NOT FOUND", "NO INTERNET"]
    assert "badge" not in d["sections"]["queued"][0] and "badge" not in d["sections"]["recovered"][0]
    assert data == stored


# the part of the end screen a row of each section stands in, when it names a song: (list or "rest", part)
END_PART_OF = {
    "new_lossless": ("added", "A"), "new_not_lossless": ("added", "A"), "fake": ("added", "A"),
    "added_new": ("added", "A"), "bought": ("added", "A"), "replaced": ("added", "A"), "redownloaded": ("added", "A"),
    "missing": ("needs_you", "needs_you"), "errors": ("needs_you", "needs_you"),
    "ambiguous": ("needs_you", "needs_you"),
    "upgraded": ("auto_upgrade", "upgraded"), "upgrade_waits": ("auto_upgrade", "waiting"),
    "placed_missing": ("placed", "placed"),
    "upgrade_ready": ("other", "other"), "swapped": ("other", "other"), "converted": ("other", "other"),
    "renamed": ("other", "other"), "discarded": ("other", "other"), "rejected": ("other", "other"),
    "hidden": ("other", "other"), "unhidden": ("other", "other"), "dropped": ("other", "other"),
    "rekordbox_check": ("rekordbox", "rekordbox"),
    "checked": ("rest", "checked"), "queued": ("rest", "queued"), "skipped": ("rest", "skipped"),
    "recovered": ("rest", "recovered"),
}


def _row(section, track_id="t1", **kw):
    return {"section": section, "folder": "A", "artist": "X", "title": "1", "track_id": track_id, "note": "", **kw}


def _list(d, key):
    """The run's list `key`."""
    return next(found for found in d["lists"] if found["key"] == key)


def _listed(d, key):
    """The rows of the run's list `key`, part by part."""
    return [r for p in _list(d, key)["parts"] for r in p["rows"]]


def _places(lists, rest):
    """(list or "rest", part, row) of every row the two answers hold."""
    return [(found["key"], part["key"], r) for found in lists for part in found["parts"] for r in part["rows"]] + [
        ("rest", part["key"], r) for part in rest for r in part["rows"]]


@pytest.mark.parametrize("section", [key for key, _ in report.SECTIONS])
@pytest.mark.parametrize("song", ["t1", None])
def test_a_row_of_every_section_stands_in_exactly_one_part(section, song):
    row = _row(section, song)
    placed = _places(*views.end_lists([row], None, ["A"]))
    assert placed == [(*(END_PART_OF[section] if song else ("rest", section)), row)]


def test_a_row_of_a_section_this_version_does_not_know_is_listed():
    assert _places(*views.end_lists([_row("new_kind")], None, []))[0][:2] == ("other", "other")
    lists, rest = views.end_lists([_row("new_kind", None)], None, [])
    assert (lists, [(p["key"], p["title_text"]) for p in rest]) == ([], [("new_kind", "New kind")])


def _reports_of_the_tests():
    """The rows of the reports this file and the parity cases have, each once as a run's report."""
    yield REPORT["results"]
    for path in sorted((Path(__file__).parent / "fixtures" / "parity").glob("*.json")):
        for case in json.loads(path.read_text("utf-8"))["cases"]:
            if case["fn"] in ("end_lists", "run_counts", "stopped_after"):
                yield case["args"][0]
            elif case["fn"] == "run_end":
                yield case["args"][0]["results"]


def test_the_lists_have_as_many_rows_as_the_counts_say():
    seen = 0
    for rows in _reports_of_the_tests():
        rows = [{"folder": "", "artist": "", "title": "", "note": "", **r} for r in rows]
        lists, _ = views.end_lists(rows, None, [])
        counted = views.run_counts(rows)
        got = {found["key"]: sum(len(p["rows"]) for p in found["parts"]) for found in lists}
        assert (got.get("needs_you", 0), got.get("added", 0)) == (counted["needs_you"], counted["added"]), rows
        seen += 1
    assert seen > 20


def test_run_detail_decorates_the_rows_of_the_lists_and_not_those_it_only_counts():
    rows = REPORT["results"] + [{**_row("queued", "t7"), "artist": "X"}]
    d = views.run_detail("x", {**REPORT, "results": rows}, state(), TODAY, cover=lambda tid, e: f"cover/{tid}")
    listed = [r for found in d["lists"] for p in found["parts"] for r in p["rows"]]
    assert [found["key"] for found in d["lists"]] == ["needs_you", "added", "other"]
    assert all(r["cover_url"] == f"cover/{r['track_id']}" and r["badge"]["text"] for r in listed)
    assert [p["key"] for p in d["rest"]] == ["queued", "recovered"]
    assert not any("badge" in r or "cover_url" in r for p in d["rest"] for r in p["rows"])


def test_a_new_songs_row_is_badged_by_the_file_it_has_at_the_end_of_the_run():
    rows = [_row("new_not_lossless", status="not_lossless", cutoff_hz=16000),
            _row("upgraded", status="lossless", cutoff_hz=None)]
    d = views.run_detail("x", {"exit_code": 0, "results": rows}, state(), TODAY)
    added, upgraded = d["lists"]
    assert (added["key"], added["parts"][0]["rows"][0]["badge"]["text"]) == ("added", "LOSSLESS")
    assert d["counts"]["by_quality"]["lossless"] == 1 and upgraded["key"] == "auto_upgrade"


def test_show_in_finder_opens_only_a_folder_that_is_there():
    rows = [_row("new_lossless", "t1"), _row("new_lossless", "t2", folder="Gone"),
            _row("new_lossless", "t3", folder="")]
    d = views.run_detail("x", {"exit_code": 0, "results": rows}, state(), TODAY, folder_order=["A", "Gone"],
                         folder_there=lambda path: path == "Library/A")
    assert [(p["title_text"], p["path"]) for p in d["lists"][0]["parts"]] == [
        ("A", "Library/A"), ("Gone", None), ("Your music", None)]


def _ended(rows, st, held=()):
    """(list or part, song, line, button) of every listed row of a run of `rows`."""
    block = {"results": [{"track": r["track_id"], "state": "refused" if r["track_id"].startswith("r") else "waiting",
                          "reason": "timing" if r["track_id"].startswith("r") else "rekordbox_open"}
                         for r in rows if r["section"] == "upgrade_waits"]}
    d = views.run_detail("x", {"results": rows, "auto_upgrade": block}, st, TODAY, held=held)
    assert all("detail_text" not in r and "act_text" not in r for p in d["rest"] for r in p["rows"])
    return [(p["key"] if found["key"] == "auto_upgrade" else found["key"], r["track_id"], r["detail_text"],
             r["act_text"]) for found in d["lists"] for p in found["parts"] for r in p["rows"]]


@pytest.mark.parametrize("entry, button", [
    (e("missing"), "Fix"),                        # on the list: Not found
    (e("weak", cutoff=16000), "Fix"),             # its problem became another one: To-do lists it there
    (e(), None),                                  # gone from the list: it has its file now
    (e("missing", hidden=True), None),            # hidden
    (e("missing", in_playlists=False), None),     # left the playlists
    (None, None),                                 # the records no longer have it
], ids=["listed", "another_problem", "gone", "hidden", "left", "no_record"])
def test_an_end_rows_button_is_there_only_while_to_do_lists_the_song(entry, button):
    st = state(**({"a": entry} if entry is not None else {}))
    assert _ended([_row("missing", "a")], st) == [("needs_you", "a", "A", button)]


def test_an_end_rows_button_opens_a_song_to_do_lists_for_its_open_question():
    assert _ended([_row("missing", "a")], state(a=e()), held={"a"})[0][3] == "Fix"


def test_each_kind_of_end_row_has_its_own_line_and_button():
    upgrade = {"file": "Upgrades ready/A/x.aiff", "alignment": {"result": "exact"}}
    st = state(w=e("not_lossless", upgrade=upgrade), r=e("not_lossless", upgrade=upgrade),
               u=e("not_lossless", upgrade=upgrade), m=e(), c=e(rekordbox_check={"reason": "converted"}), n=e())
    rows = [_row("upgrade_waits", "w"), _row("upgrade_waits", "r"), _row("upgrade_ready", "u"), _row("moved", "m"),
            _row("rekordbox_check", "c", note="analyse it again"), _row("new_lossless", "n")]
    assert _ended(rows, st) == [
        ("added", "n", None, None), ("waiting", "w", "Waits for rekordbox to be closed", "Review"),
        ("refused", "r", "Couldn't line it up", "Fix"), ("other", "u", "a better version waits for you", "Review"),
        ("other", "m", None, None), ("rekordbox", "c", "analyse it again", "Review")]
    for key in ("w", "r", "u", "c"):  # done with since: no button on a song To-do no longer lists
        st["tracks"][key] = e()
    assert [button for *_, button in _ended(rows, st)] == [None] * 6


@pytest.mark.parametrize("entry, line", [
    (e(in_playlists=False), "no longer in a playlist; the file stays"),
    (e("missing", in_playlists=False), "no longer in a playlist"),
    (e(in_playlists=False, missing_since="2026-10-01"), "no longer in a playlist"),
    (None, "no longer in a playlist"),
], ids=["has_file", "never_had_one", "file_gone", "no_record"])
def test_a_dropped_song_says_the_file_stays_only_while_it_has_one(entry, line):
    st = state(**({"a": entry} if entry is not None else {}))
    assert _ended([_row("dropped", "a")], st) == [("other", "a", line, None)]


def test_every_report_section_gives_a_badge_with_a_text():
    badges = {key: views.result_badge({"section": key, "folder": "A", "track_id": "t1"}) for key, _ in report.SECTIONS}
    assert all(b["text"] for b in badges.values())
    # the lines that, without a sound check, say their section's key, so that a new section is a choice (the first three
    # always come with a status and then say its quality; `upgrade_ready`'s own words happen to be its key's)
    assert {key for key, b in badges.items() if b["text"] == key.replace("_", " ").upper()} == {
        "new_lossless", "new_not_lossless", "fake", "swapped", "placed_missing", "added_new", "upgraded",
        "upgrade_ready",
        "upgrade_waits", "converted", "renamed", "discarded", "checked", "bought", "replaced", "rejected", "hidden",
        "unhidden", "redownloaded", "dropped", "queued", "skipped", "rekordbox_check", "recovered"}


def test_dashboard():
    s = state(a=e(), b=e("not_lossless", cutoff=16000), c=e("missing"),
              u=e("not_lossless", cutoff=20000, upgrade={"file": "f", "alignment": {"result": "shifted"}}))
    s["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": 37}
    read = read_with([a("acquire", "n1", "new"), a("adopt_bought", "m1"), a("upgrade", "u1")], s)
    d = views.dashboard(s, Settings(), read, [("2026-10-19_214700", REPORT)], ["A"], SETUP_OK, TODAY, NOW, False)
    assert d["greeting"] == "Good evening" and d["empty"] is None
    assert d["tiles"]["lossless"]["share"] == 0.25 and d["tiles"]["qobuz_today"]["used"] == 37
    assert d["tiles"]["still_to_load"] == {"count": 1, "days": 1, "fits_today": True}
    assert d["ready"]["counts"]["new"] == 1 and d["ready"]["duration_min"] == 5 and d["ready"]["actions"] == 3
    assert d["needs_you"] == {"upgrades": 1, "upgrades_text": "1 upgrade ready", "swappable": 1, "not_found": 1,
                              "weak": 1}
    assert d["folders"][0]["folder"] == "A" and d["folders"][0]["tracks"] == 4 and d["folders_text"] == "1 playlist"
    assert d["last_runs"][0]["run_id"] == "2026-10-19_214700" and d["next_checks"] == 1


@pytest.mark.parametrize("setup,tracks,empty", [
    ({"complete": False, "playlists": False}, {}, "no_playlists"),
    ({"complete": False, "playlists": True}, {}, "not_set_up"),
    (SETUP_OK, {}, "empty_library"),
])
def test_dashboard_first_run_states(setup, tracks, empty):
    d = views.dashboard(state(**tracks), Settings(), views.ReadView(), [], [], setup, TODAY, NOW, False)
    assert d["empty"] == empty and d["ready"] is None and d["last_runs"] == []
    assert d["tiles"]["lossless"]["share"] is None and d["tiles"]["still_to_load"]["count"] is None


def test_limits_page_for_qobuz():
    s = state()
    s["qobuz_usage"]["days"] = {"2026-10-07": 12, "2026-10-19": 60, "2026-10-20": 37}
    s["qobuz_usage"]["signals"] = [
        {"time": "2026-09-01T10:00:00", "kind": "login_failed", "message": "old"},
        {"time": "2026-10-19T22:00:00", "kind": "duration_mismatch", "message": "a preview"},
        {"time": "2026-10-20T10:00:00", "kind": "auto_stop", "message": "3 failed"},
    ]
    read = read_with([a("acquire", f"t{i}", "new") for i in range(250)], s)
    q = views.limits("qobuz", s, Settings(60), read.prep, TODAY)["usage"]
    assert q["today"]["used"] == 37 and q["today"]["allowance"] == 60
    assert len(q["days"]) == 14 and q["days"][0]["date"] == "2026-10-07" and q["days"][0]["used"] == 12
    assert q["days"][-1]["date"] == "2026-10-20" and q["days"][-1]["used"] == 37
    assert q["still_to_load"] == {"count": 250, "days": 1 + 4, "fits_today": False}
    assert [x["kind"] for x in q["signals"]] == ["duration_mismatch", "auto_stop"]
    assert q["signal_summary"]["auto_stop"] == 1 and q["signal_summary"]["login_failed"] == 0
    assert q["assessment"]["level"] == 2 and q["assessment"]["label"] == "normal"
    assert q["setting"]["recommended"] == 60


def test_limits_what_if_for_qobuz():
    s = state()
    s["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": 37}
    read = read_with([a("acquire", f"t{i}", "new") for i in range(250)], s)
    w = views.limits_what_if("qobuz", 90, 20, s, Settings(60), read.prep, TODAY)
    assert (w["assessment"]["level"], w["assessment"]["label"]) == (4, "fast")
    assert (w["allowance_today"], w["remaining_today"]) == (90 + 30 + 20, 103)  # carry-over follows the limit
    assert w["days_to_load"] == 1 + 2 and w["run_minutes"] == 105


# --- tracks, library, to-do, sync preview, playlists ---

UPGRADE = {"file": "Upgrades ready/A/Artist - Song.aiff", "source": "qobuz", "source_id": "q1",
           "source_format": "flac", "found": "2026-10-18",
           "alignment": {"result": "shifted", "offset_samples": -1014, "offset_ms": -23.0, "drift_ms": 0.2,
                         "text": "lines up after shifting by 23 ms"}}


def cover(tid, entry):
    return f"cover:{tid}"


def media(tid, entry):
    return f"media:{entry['path']}"


def test_track_row():
    entry = e("not_lossless", cutoff=16000, source="youtube", duration_ms=268000, upgrade=UPGRADE)
    row = views.track_row("t1", entry, cover)
    assert row.pop("rev") == models.rev(entry)
    assert row == {"track_id": "t1", "artist": "Artist", "title": "Song", "folder": "A", "duration_s": 268.0,
                   "status": "not_lossless", "quality": "weak", "quality_label": "16.0 kHz", "cutoff_hz": 16000,
                   "source": "youtube", "source_name": "YouTube", "in_playlists": True, "own": False,
                   "hidden": False, "upgrade_ready": True, "path": "Library/A/x.aiff", "added": None, "cover_url": "cover:t1"}


@pytest.mark.parametrize("alignment,text", [
    ({"result": "exact"}, "matches exactly, cues stay"),
    ({"result": "shifted", "offset_ms": -23.0}, "aligned by 23 ms, cues stay"),
    ({"result": "different"}, "doesn't match: would be a new rekordbox entry"),
    (None, "could not compare the two versions"),
])
def test_cue_text(alignment, text):
    assert views.cue_text(alignment) == text
    assert views.cue_text(alignment, can_swap=True) == text


# a file that can't be swapped (MP3, WAV...) goes in as a new file: a new rekordbox entry, cues only by relocating
NO_SWAP_SAME = "same edit, but a new rekordbox entry: set its cues there"


@pytest.mark.parametrize("alignment,can_swap,text", [
    ({"result": "exact"}, True, "matches exactly, cues stay"),
    ({"result": "exact"}, False, NO_SWAP_SAME),
    ({"result": "shifted", "offset_ms": -23.0}, True, "aligned by 23 ms, cues stay"),
    ({"result": "shifted", "offset_ms": -23.0}, False,
     "same edit, 23 ms apart, but a new rekordbox entry: set its cues there"),
    ({"result": "different"}, True, "doesn't match: would be a new rekordbox entry"),
    ({"result": "different"}, False, "doesn't match: would be a new rekordbox entry"),
    ({"result": "unknown"}, True, "could not compare the two versions"),
    ({"result": "unknown"}, False, "could not compare the two versions"),
    (None, False, "could not compare the two versions"),
])
def test_cue_text_by_match_and_swap(alignment, can_swap, text):
    assert views.cue_text(alignment, can_swap) == text


@pytest.mark.parametrize("path,result,swap_safe,swap_possible,text", [
    ("Library/A/x.aiff", "exact", True, True, "matches exactly, cues stay"),
    ("Library/A/x.aif", "exact", True, True, "matches exactly, cues stay"),
    ("Library/A/x.mp3", "exact", True, True, "matches exactly, cues stay"),     # stage B: Same track for any format
    ("Library/A/x.wav", "exact", True, True, "matches exactly, cues stay"),
    ("Library/A/x.mp3", "different", False, False, "doesn't match: would be a new rekordbox entry"),
    ("Library/A/x.aiff", "different", False, False, "doesn't match: would be a new rekordbox entry"),
    ("Library/A/x.mp3", "unknown", False, False, "could not compare the two versions"),
])
def test_the_card_and_the_todo_row_say_what_the_file_can_do(path, result, swap_safe, swap_possible, text):
    """The card line combines the measurement with whether Same track can run (any format since stage B; `swap_possible`
    is the quick answer, so a different edit is not possible); the To-do row says the same."""
    entry = e("not_lossless", path=path, upgrade={**UPGRADE, "alignment": {"result": result, "offset_ms": 0.0}})
    up = views.track_detail("t1", entry, [], TODAY)["upgrade"]
    assert (up["swap_safe"], up["swap_possible"], up["cue_text"]) == (swap_safe, swap_possible, text)
    row = {i["track_id"]: i for g in views.todo(state(t1=entry), None, False, {}, TODAY)["groups"]
           for i in g["items"]}["t1"]
    assert row["group"] == "upgrade_ready" and row["detail"] == ROW_STATUS[(result, swap_possible)]


@pytest.mark.parametrize("result", ["exact", "different", "unknown"])
def test_a_parked_version_can_always_be_discarded_and_has_its_ways(result):
    """Whatever the measurement says (and so whatever the ways offer), Discard stays; the button names the song."""
    entry = e("not_lossless", upgrade={**UPGRADE, "alignment": {"result": result, "offset_ms": 0.0}})
    up = views.track_detail("t1", entry, [], TODAY)["upgrade"]
    assert up["discard"]["command"] == "upgrade discard t1"
    assert up["ways"] == views.upgrade_ways(up, "t1")
    assert up["ways"]["options"][0]["button"]["command"].startswith("upgrade apply t1 --way ")
    assert up["ways"]["choice"] == (result == "exact")


# the To-do row's short line (the panel says the rest)
ROW_STATUS = {("exact", True): "Lossless ready · cues can stay", ("exact", False): "Lossless ready · new rekordbox track",
              ("different", False): "Lossless ready · different edit", ("different", True): "Lossless ready · different edit",
              ("unknown", False): "Lossless ready · not compared"}


@pytest.mark.parametrize("up,can_swap,text", [
    ({"alignment": {"result": "shifted"}}, True, "Lossless ready · cues can stay"),
    ({"alignment": {"result": "shifted"}}, False, "Lossless ready · new rekordbox track"),
    ({"alignment": None}, True, "Lossless ready · not compared"),
    ({"status": "not_lossless", "kbps": 256, "alignment": {"result": "exact"}}, False,
     "256 kbps ready · new rekordbox track"),
])
def test_upgrade_status_is_short(up, can_swap, text):
    assert views.upgrade_status(up, can_swap) == text


@pytest.mark.parametrize("up,text", [
    ({"source_format": "flac"}, "FLAC · lossless"),
    ({}, "FLAC · lossless"),
    ({"source_format": "aac", "status": "not_lossless", "kbps": 256}, "AAC · 256 kbps"),
    ({"source_format": "pcm_s16be"}, "PCM · lossless"),
])
def test_upgrade_format_says_the_new_quality(up, text):
    assert views.upgrade_format(up) == text


def test_track_detail():
    entry = e("not_lossless", cutoff=16000, source="youtube", source_id="abcdefghijk", source_format="opus",
              aliases=["t9"], last_upgrade_check="2026-10-17", upgrade=None, path="Library/A/not_lossless/x.aiff")
    fetched = [FetchedPlaylist(PlaylistLine("A", "p1", 1), [t("t1")], []),
               FetchedPlaylist(PlaylistLine("B", "p2", 2), [t("t9")], []),
               FetchedPlaylist(PlaylistLine("C", "p3", 3), [t("other")], [])]
    d = views.track_detail("t1", entry, fetched, TODAY, cover, media, playlists=["A", "B"])
    assert d["playlists"] == ["A", "B"] and d["in_playlist_count"] == 2
    assert d["quality_line"] == "YouTube OPUS · cutoff 16.0 kHz"
    assert d["source_url"] == "https://www.youtube.com/watch?v=abcdefghijk"
    assert d["next_qobuz_check"] == "2026-10-24" and d["audio_url"] == "media:Library/A/not_lossless/x.aiff"
    assert d["bought_name"] == "Library/A/Artist - Song.wav" and d["bought_name_text"] == "Library/A/Artist – Song"
    assert d["buy_links"]["beatport"] == "https://www.beatport.com/search?q=Artist+Song"
    assert d["upgrade"] is None and "spotify_url" not in d
    assert d["track_link"] == {"url": "https://open.spotify.com/track/t1", "label": "Open in Spotify", "service": "spotify"}


def test_track_detail_says_its_words_and_whether_to_do_lists_the_song():
    path = "Library/A/not_lossless/x.aiff"
    entry = e("not_lossless", cutoff=16000, source="youtube", source_id="abcdefghijk", source_format="opus",
              source_how="fallback", path=path)
    fetched = [FetchedPlaylist(PlaylistLine("A", "p1", 1), [t("t1")], [])]
    d = views.track_detail("t1", entry, fetched, TODAY, place="Techno 2019", playlists=["A"])
    assert {k: d[k] for k in ("in_todo", "place_text", "playlists_text", "file_name", "source_url_text",
                              "source_how_text", "quality_text", "file_state_text")} == {
        "in_todo": True, "place_text": "in Techno 2019", "playlists_text": "A", "file_name": "x.aiff",
        "source_url_text": "youtube.com/watch?v=…", "source_how_text": "found by name",
        "quality_text": "lossy, audible", "file_state_text": None}
    gone = views.track_detail("t1", entry, fetched, TODAY, exists=False)
    assert gone["file_state_text"] == "This file isn't there any more." and gone["place_text"] is None
    # the same rule as the row's: an open "same song" question puts a lossless song on the list, a hidden one stays off it
    fine = e("lossless", path=path)
    assert not views.track_detail("t1", fine, [], TODAY)["in_todo"]
    assert views.track_detail("t1", fine, [], TODAY, held={"t1"})["in_todo"]
    assert not views.track_detail("t1", {**entry, "hidden": True}, [], TODAY)["in_todo"]
    never = views.track_detail("t1", e("missing"), [], TODAY, stored=state(t1=e("missing")) | {"never": {"t1": {}}})
    assert not never["in_todo"] and never["file_name"] is None and never["playlists_text"] is None


def test_track_detail_says_why_the_file_is_not_there():
    there = e("lossless", path="/Volumes/Example Drive/x.wav", online=True)
    away = e("lossless", path="/Volumes/Example Drive/x.wav", online=False)
    detail = lambda entry, **kw: views.track_detail("t1", entry, [], TODAY, media=lambda k, en: "media:" + en["path"], **kw)
    assert detail(there)["file_state"] == "here" and detail(there)["audio_url"] == "media:/Volumes/Example Drive/x.wav"
    assert "online" not in detail(there)
    assert detail(away)["file_state"] == "offline" and detail(away)["audio_url"] is None  # the row says it was away
    assert detail(e("lossless", path="Library/A/x.wav"))["file_state"] == "here"  # no key: there
    assert detail(e("missing", online=False))["file_state"] == "no_file"  # no file: not "here", nothing away
    gone = detail(there, exists=False)  # its folder is there, the file is not (since the last scan)
    assert gone["file_state"] == "file_missing" and gone["audio_url"] is None
    assert detail(e("missing"), exists=False)["file_state"] == "no_file"  # a track without a file has nothing to miss


GATE = {"url": "https://hypeddit.com/a/b", "host": "hypeddit.com", "direct": False, "page": "https://sc/1",
        "title": "Song (Free DL)", "uploader": "Artist"}


def test_track_detail_shows_bitrate_and_the_artists_free_downloads():
    d = views.track_detail("t1", e("not_lossless", cutoff=20100, source="youtube_music", source_format="opus",
                                   source_kbps=135, free_downloads=[GATE]), [], TODAY)
    assert d["quality_line"] == "YouTube Music OPUS 135 kbps · cutoff 20.1 kHz"
    assert d["format_line"] == "AIFF · 16-bit" and d["source_format_line"] == "Opus · 135 kbps"
    assert d["source_full"] == "YouTube Music"
    assert d["free_downloads"] == [{"url": "https://hypeddit.com/a/b", "host": "hypeddit.com", "direct": False,
                                    "title": "Song (Free DL)", "uploader": "Artist",
                                    "hint_text": "For a follow, a like or an e-mail · usually WAV or 320 kbps MP3"}]
    direct = views.track_detail("t1", e("not_lossless", free_downloads=[{**GATE, "direct": True}]), [], TODAY)
    assert direct["free_downloads"][0]["hint_text"] == "The artist's own file · usually WAV or 320 kbps MP3"
    assert views.track_detail("t1", e("lossless", free_downloads=[GATE]), [], TODAY)["free_downloads"] == []
    assert views.track_detail("t1", e("missing"), [], TODAY)["free_downloads"] == []  # never looked


def test_source_format_line():
    # the old format_line: what the download was made from
    assert views.source_format_line(e("lossless", source="qobuz", source_format="flac")) == "FLAC"
    assert views.source_format_line(e("lossless", source="manual", source_format="pcm_s16be")) == "uncompressed PCM"
    assert views.source_format_line(e("not_lossless", source="soundcloud", source_format="aac")) == "AAC"
    assert views.source_format_line(e("not_lossless", source="youtube_music", source_format="opus",
                                      source_kbps=135)) == "Opus · 135 kbps"
    assert views.source_format_line(e("fake_lossless", source="qobuz", source_format="flac",
                                      source_kbps=900)) == "FLAC"
    assert views.source_format_line(e("missing")) is None


@pytest.mark.parametrize("entry, line", [
    (e("lossless", source="qobuz", source_format="flac"), "AIFF · 16-bit"),  # every download is converted
    (e("not_lossless", source="youtube_music", source_format="opus", source_kbps=135), "AIFF · 16-bit"),
    (e("lossless", source="manual", source_format="pcm_s24le", path="Music/a.wav"), "WAV · 24-bit"),
    (e("lossless", source="manual", source_format="pcm_s16be", path="Music/a.aif"), "AIFF · 16-bit"),
    (e("lossless", source="manual", source_format="flac", path="Music/a.flac"), "FLAC"),
    (e("not_lossless", source="manual", source_format="mp3", path="Music/a.mp3"), "MP3"),
    (e("not_lossless", source="manual", source_format="aac", path="Music/a.m4a"), "AAC"),
    (e("lossless", source="manual", source_format="alac", path="Music/a.m4a"), "ALAC"),
    (e("missing"), None),
])
def test_file_format_line_is_what_the_file_is(entry, line):
    assert views.file_format_line(entry) == line


def test_track_detail_says_how_the_source_was_found_and_for_a_bought_file_nothing():
    d = views.track_detail("t1", e("lossless", source_format="flac", source_how="isrc"), [], TODAY)
    assert (d["source_how"], d["format_line"], d["source_format_line"]) == ("isrc", "AIFF · 16-bit", "FLAC")
    bought = e("lossless", source="manual", source_format="pcm_s24le", path="Music/a.wav", placed_by="app")
    d = views.track_detail("t1", bought, [], TODAY)
    assert (d["source_how"], d["format_line"], d["source_format_line"]) == (None, "WAV · 24-bit", None)
    gone = views.track_detail("t1", e("missing"), [], TODAY)
    assert (gone["source_how"], gone["format_line"], gone["source_format_line"]) == (None, None, None)


def test_source_url_is_dropped_when_it_is_the_songs_own_page():
    own = e("not_lossless", source="youtube_music", source_id="abc123", source_format="aac", source_how="upload")
    d = views.track_detail("youtube_music:abc123", own, [], TODAY)
    assert d["track_link"]["url"] == "https://music.youtube.com/watch?v=abc123" and d["source_url"] is None
    # a download from another page keeps its link: the Spotify track's page is a different one
    other = views.track_detail("t1", e("not_lossless", source="youtube", source_id="abc123", source_format="opus"),
                               [], TODAY)
    assert other["source_url"] == "https://www.youtube.com/watch?v=abc123"



def test_todo_rows_say_when_a_free_download_exists():
    s = state(t1=e("not_lossless", cutoff=17900, source="soundcloud", free_downloads=[GATE], source_kbps=160),
              t2=e("missing", title="Gone", free_downloads=[GATE]), t3=e("not_lossless", title="Other", cutoff=20000))
    rows = {i["track_id"]: i for g in views.todo(s, None, False, {}, TODAY)["groups"] for i in g["items"]}
    assert rows["t1"]["free"] and rows["t2"]["free"] and not rows["t3"]["free"]
    assert rows["t1"]["detail"] == "SoundCloud · 160 kbps"  # the kHz is the badge


def test_the_todo_strip_keeps_every_group_asked_for():
    s = state(t1=e("not_lossless", cutoff=16000), t2=e("missing", title="Gone"))
    out = views.todo(s, ["fake", "cdj"], False, {}, TODAY)
    strip = [(f["key"], f["count"]) for f in out["filters"]]
    assert strip == [("all", 2), ("cdj", 0), ("not_found", 1), ("weak", 1), ("fake", 0)]
    assert all(f["count"] == out["chips"][f["key"]] for f in out["filters"])
    assert [f["key"] for f in views.todo(s, None, False, {}, TODAY)["filters"]] == ["all", "not_found", "weak"]


def test_track_detail_with_a_parked_upgrade():
    d = views.track_detail("t1", e("not_lossless", cutoff=20000, source="youtube_music", source_format="opus",
                                   upgrade=UPGRADE), [], TODAY, cover, media)
    up = d["upgrade"]
    assert up["cue_text"] == "aligned by 23 ms, cues stay" and up["swap_safe"] and up["swap_possible"]
    assert up["quality_line"] == "Qobuz FLAC · verified lossless"
    assert up["audio_url"] == "media:Upgrades ready/A/Artist - Song.aiff"
    assert d["next_qobuz_check"] is None and d["playlists"] is None


def test_wav_files_go_through_same_track_unless_rekordbox_cannot_be_read():
    wav = e("not_lossless", path="Library/A/x.wav", upgrade=UPGRADE)
    up = views.track_detail("t1", wav, [], TODAY)["upgrade"]
    assert up["swap_safe"] and up["swap_possible"] and (up["swap_how"], up["why_not"]) == ("new_aiff", None)
    unreadable = Status("unreadable", False, None, None, "schema", None, None)
    up = views.track_detail("t1", wav, [], TODAY, rb=unreadable)["upgrade"]
    assert not up["swap_possible"] and up["why_not"] == "rekordbox_unreadable"
    assert up["rekordbox"] == {"state": "unreadable", "running": False} and up["auto_refused"] is None
    assert up["cue_text"].endswith(", but a new rekordbox entry: set its cues there")
    aiff = e("not_lossless", path="Library/A/x.aiff", upgrade=UPGRADE)
    up = views.track_detail("t1", aiff, [], TODAY, rb=unreadable)["upgrade"]
    assert up["swap_possible"] and up["swap_how"] == "in_place"   # an AIFF takes the audio in place
    gone = views.track_detail("t1", aiff, [], TODAY, exists=False)["upgrade"]
    assert not gone["swap_possible"] and gone["why_not"] == "file_missing"


@pytest.mark.parametrize("entry,when", [
    (e("missing", last_attempt="2026-10-16"), "2026-10-23"),
    (e("missing", last_attempt="2026-10-01"), "next_sync"),
    (e("not_lossless", last_upgrade_check=None), "next_sync"),
    (e("lossless"), None),
    (e("missing", in_playlists=False), None),
])
def test_next_check(entry, when):
    assert views.next_check(entry, TODAY) == when


LIB = state(
    a=e(folder="Hard_Bounce", artist="Vatoz Locoz", title="Gimme Gimme", duration_ms=156000, source="qobuz"),
    b=e("not_lossless", folder="Hard_Bounce", artist="Armin Hermann", title="Get Naughty", cutoff=16000,
        source="youtube", duration_ms=268000, upgrade=UPGRADE),
    c=e("not_lossless", folder="Hard_Bounce", artist="Balling", title="Balling (LÄUFF Remix)", cutoff=20000,
        source="youtube_music", duration_ms=192000),
    d=e(folder="Bouncy", artist="DJ TALLBOY", title="THE WEEKEND"),
    f=e(folder="Hard_Bounce", artist="Someone", title="Old Favourite", in_playlists=False),
    g=e("missing", folder="Hard_Bounce", artist="Some Artist", title="Gone Track"),
)


def test_library_folder_chips_and_sort():
    lib = views.library(LIB, "folder", "Library/Hard_Bounce", "", "all", "title", today=TODAY, lines=[])
    assert [r["title"] for r in lib["rows"]] == ["Balling (LÄUFF Remix)", "Get Naughty", "Gimme Gimme", "Old Favourite"]
    assert lib["chips"] == {"all": 4, "lossless": 2, "good_lossy": 1, "weak": 1, "fake": 0, "upgrade_ready": 1}
    assert lib["summary"] == {"tracks": 4, "lossless_share": 0.5, "upgrades_ready": 1, "to_do": 2, "not_lossless": 2,
                              "lossless_share_text": "2 of 4 checked tracks",
                              "by_quality_text": "2 lossless · 1 good lossy · 1 weak",
                              "not_lossless_in_todo": 2, "to_do_text": "all in To-do", "to_do_tip_text": None,
                              "by_quality": {"lossless": 2, "good_lossy": 1, "weak": 1, "fake": 0, "missing": 0}}
    assert lib["empty"] is None
    assert [r["title"] for r in views.library(LIB, "folder", "Library/Hard_Bounce", "", "weak", "title", today=TODAY, lines=[])["rows"]] == ["Get Naughty"]
    assert [r["title"] for r in views.library(LIB, "folder", "Library/Hard_Bounce", "", "all", "-length", today=TODAY, lines=[])["rows"]][0] == "Get Naughty"


def test_library_summary_ignores_search_and_filter():
    """The panel's folder overview stays the folder's, whatever the table shows."""
    whole = views.library(LIB, "folder", "Library/Hard_Bounce", "", "all", "artist", today=TODAY, lines=[])["summary"]
    assert views.library(LIB, "folder", "Library/Hard_Bounce", "gimme", "weak", "artist", today=TODAY, lines=[])["summary"] == whole


def test_library_summary_counts_the_checked_files_that_are_not_lossless():
    s = state(a=e(folder="A"), b=e("not_lossless", folder="A", cutoff=20000), c=e("not_lossless", folder="A", cutoff=16000),
              d=e("fake_lossless", folder="A", cutoff=16000), g=e("missing", folder="A"),
              **{"local:1": own(import_state="identified")})
    summary = views.library(s, "all", None, "", "all", "artist", today=TODAY, lines=[])["summary"]
    assert summary["not_lossless"] == 3 and summary["by_quality"]["lossless"] == 1  # the unchecked own file is in neither
    assert views.library(s, "folder", "Library/A", "", "weak", "artist", today=TODAY, lines=[])["summary"]["not_lossless"] == 3  # not narrowed by the filter


LINES = [Row("Hard_Bounce", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
         Row("Powertrance", "https://open.qobuz.com/playlist/900000001"),
         Row("Off_Set", "https://open.qobuz.com/playlist/900000002", enabled=False)]


def test_library_subtitle_per_view():
    records = {LINES[0].ref: record("a", "b", "c", "f"), LINES[2].ref: record("a", service="qobuz")}

    def sub(view, key=None, st=LIB, lines=LINES, query=""):
        return views.library(st, view, key, query, "all", "artist", today=TODAY, lines=lines, records=records)["subtitle"]
    assert sub("all") == ["5 tracks", "every folder"]
    assert sub("unlisted") == ["1 track", "in no playlist"]
    assert sub("playlist", "Hard_Bounce") == ["Spotify playlist", "4 tracks", "Library › Hard_Bounce"]
    assert sub("playlist", "hard_bounce")[-1] == "Library › Hard_Bounce"  # the line's spelling, not the route's
    assert sub("playlist", "Off_Set") == ["Qobuz playlist", "1 track", "switched off", "Library › Off_Set"]
    assert sub("playlist", "Powertrance") == ["Qobuz playlist", "not read yet"]  # no record of it
    assert sub("playlist", "Hard_Bounce", query="gimme")[1] == "4 tracks"  # the search never changes the count
    assert sub("playlist", "Nowhere") == [] and sub("folder", "Library/Nowhere") == []
    assert sub("folder", "Library/Bouncy") == ["1 track", "no playlist uses it", "Library › Bouncy"]
    assert sub("folder", "Library/Hard_Bounce") == ["4 tracks", "Library › Hard_Bounce"]  # a playlist uses it
    assert sub("folder", "Library/Hard_Bounce", lines=[])[1:] == ["no playlist uses it", "Library › Hard_Bounce"]


def test_library_to_do_counts_only_what_the_to_do_list_shows():
    s = state(**{**LIB["tracks"], "h": e("not_lossless", folder="Hard_Bounce", cutoff=16000, hidden=True)})
    # b (upgrade) and c (good lossy) are to-dos; a is lossless, f is in no playlist, h is hidden
    assert views.library(s, "folder", "Library/Hard_Bounce", "", "all", "artist", today=TODAY, lines=[])["summary"]["to_do"] == 2


def test_the_strips_to_do_words_count_only_the_files_that_are_not_lossless():
    """A lossless file with a better version waiting is a to-do, and must not stand in for a lossy one that isn't."""
    s = state(a=e(folder="Hard_Bounce", upgrade=UPGRADE), b=e("not_lossless", folder="Hard_Bounce", cutoff=16000, hidden=True))
    summary = views.library(s, "folder", "Library/Hard_Bounce", "", "all", "artist", today=TODAY, lines=[])["summary"]
    assert (summary["to_do"], summary["not_lossless"], summary["not_lossless_in_todo"]) == (1, 1, 0)
    assert summary["to_do_text"] == "none in To-do"


def test_library_to_do_counts_an_own_file_with_a_better_version_waiting():
    s = state(**{"local:1": own("not_lossless", cutoff=16000, upgrade=UPGRADE)})
    lib = views.library(s, "unlisted", None, "", "all", "artist", today=TODAY, lines=[])
    assert lib["summary"]["to_do"] == 1 and lib["rows"][0]["in_todo"]
    assert [i["track_id"] for g in views.todo(s, None, False, {}, TODAY)["groups"] for i in g["items"]] == ["local:1"]


def test_a_library_rows_in_todo_is_the_to_do_lists_rule_for_every_kind_of_song():
    missed = "2026-11-12T10:00:00"
    weak = {"status": "not_lossless", "cutoff": 16000}
    st = state(lossless=e(), weak=e(**weak), ready=e(**weak, upgrade=UPGRADE), unchecked=e(**weak, import_state="identified"),
               hidden=e(**weak, hidden=True), left=e(**weak, in_playlists=False), gone=e(missing_since=missed),
               again=e(**weak, missing_since=missed, file_gone=True), asked=e("missing"), found=e("missing"),
               **{"local:1": own(**weak, upgrade=UPGRADE)})
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")]
    records = {lines[0].ref: record(*[k for k in st["tracks"] if k != "local:1"], "sp-fresh")}
    held = {"asked", "sp-fresh"}  # waiting for "Is this the same song?", one with no record yet
    rows = {r["track_id"]: r for view, key in (("all", None), ("playlist", "A"))
            for r in views.library(st, view, key, "", "all", "artist", today=TODAY, lines=lines, records=records,
                                   held=held)["rows"]}
    assert {k: r["in_todo"] for k, r in rows.items()} == {
        "lossless": False, "weak": True, "ready": True, "unchecked": False, "hidden": False, "left": False, "gone": True,
        "again": False, "asked": True, "found": True, "sp-fresh": True, "local:1": True}
    listed = views.todo(st, None, False, {}, TODAY, None, [question(song_key=k) for k in held])["groups"]
    assert {i["track_id"] for g in listed for i in g["items"]} == {k for k, r in rows.items() if r["in_todo"]}
    never = state(a=e("missing"))  # a song on Never download without a file: no playlist view lists it, To-do neither
    never["never"] = {"a": {}}
    assert not views.in_todo("a", never["tracks"]["a"], (), never["never"])


def test_an_open_question_puts_a_file_on_to_do_but_counts_no_work_of_its_own():
    s = state(a=e("not_lossless", folder="A", cutoff=16000))
    lib = views.library(s, "all", None, "", "all", "artist", today=TODAY, lines=[], held={"a"})
    assert lib["rows"][0]["in_todo"] and lib["summary"]["to_do"] == 0


def test_a_library_view_says_its_state_and_its_empty_words():
    """The facts and the words are the answer's own: the file count ignores search and filter, a playlist that isn't in
    the list is gone and not "not in the last read", and beside the folder's other files the playlist gets one line."""
    lines = [Row("Hard_Bounce", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")]

    def lib(st, view="playlist", key="Hard_Bounce", query="", filt="all", records=None, lines=lines):
        return views.library(st, view, key, query, filt, "artist", today=TODAY, lines=lines, records=records or {})

    def facts(a):
        return {k: a[k] for k in ("gone", "library_empty", "has_files", "never_read")}

    def empty_of(a):
        return a["empty"], a["empty_kind"], a["empty_text"], a["empty_body_text"], a["also_text"]

    read = {lines[0].ref: record("a", "w")}
    waiting = state(a=e("missing"), w=e("missing"), other=e(folder="Elsewhere"))
    out = lib(waiting, records=read, query="gimme")  # nothing matches, but the view has no file either way
    assert facts(out) == {"gone": False, "library_empty": False, "has_files": False, "never_read": False}
    assert len(lib(waiting, records=read)["rows"]) == 2 and not lib(waiting, records=read)["has_files"]
    have = state(a=e(), left=e(folder="Hard_Bounce"))
    out = lib(have, records={lines[0].ref: record("a")}, query="nothing like it")
    assert out["has_files"] and empty_of(out) == ("no_match", "search", "Nothing in Hard_Bounce matches “nothing like it”.",
                                                   None, None)

    gone = lib(have, key="Nowhere")
    assert facts(gone) == {"gone": True, "library_empty": False, "has_files": False, "never_read": False}
    assert empty_of(gone) == ("gone", "gone", "This playlist isn't in your list any more.", None, None)

    unread = lib(state(a=e(folder="Elsewhere")))
    assert facts(unread)["never_read"] and empty_of(unread)[1] == "never_read"
    assert empty_of(unread)[3].startswith("It was added since")
    beside = lib(have)  # never read: every file of its folder stands beside the empty part
    assert beside["also"] and empty_of(beside) == (None, None, "This playlist wasn't in the last read.", None,
                                                   "files in Hard_Bounce, until the playlist is read")
    read_beside = lib(have, records={lines[0].ref: record()}, filt="weak")
    assert empty_of(read_beside)[1:3] == ("filter", "No tracks with this quality here.")  # also is filtered away too
    assert lib(have, records={lines[0].ref: record()})["also_text"] == "files in Hard_Bounce that aren't in this playlist"

    first_run = lib(state(), view="all", key=None)
    assert first_run["library_empty"] and first_run["empty_kind"] == "library"
    waits = lib(state(w=e("missing")), records={lines[0].ref: record("w")})  # a first run whose playlist already has songs
    assert waits["library_empty"] and waits["rows"] and waits["empty_kind"] is None and waits["empty_text"] is None


def test_every_library_row_says_what_the_table_shows_of_it():
    """The fields that follow from a row's own ones are on every row, `also` rows too; the place words are a playlist
    view's, for a file outside the playlist's own folder."""
    st = state(own_folder=e(folder="A", title="1"), elsewhere=e(folder="B", title="2"), left=e(folder="A", in_playlists=False),
               waiting=e("missing", folder="A", title="4"))
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
             Row("B", "https://open.qobuz.com/playlist/900000001")]
    records = {lines[0].ref: record("own_folder", "elsewhere", "waiting"), lines[1].ref: record("elsewhere")}
    lib = views.library(st, "playlist", "A", "", "all", None, today=TODAY, lines=lines, records=records)
    rows = {r["track_id"]: r for r in lib["rows"] + lib["also"]}
    fields = ("playable", "dim", "dim_text", "place_text", "playlists_text", "playlists_more")
    assert {k: tuple(r[f] for f in fields) for k, r in rows.items()} == {
        "own_folder": (True, False, None, None, "A", 0),
        "elsewhere": (True, False, None, "in B", "A, B", 1),
        "waiting": (False, True, None, None, "A", 0),
        "left": (True, True, "Not in any playlist any more", None, None, 0)}
    assert [r["track_id"] for r in lib["also"]] == ["left"]
    assert all(r["place_text"] is None for r in views.library(st, "all", None, "", "all", None, today=TODAY, lines=lines,
                                                                records=records)["rows"])


def lib_of(st, view="playlist", key="A", *, lines=LINES, records=None, watched=(), filt="all", query=""):
    return views.library(st, view, key, query, filt, None, today=TODAY, lines=lines, records=records or {},
                         watched=watched)


def test_library_says_the_order_its_rows_are_in():
    """`sort` is the order applied: the one asked for, else the view's own default; only a playlist has `order`."""
    st = state(a=e(folder="Old_Sets"), b=e(folder="Hard_Bounce"))

    def said(view, key, sort):
        return views.library(st, view, key, "", "all", sort, today=TODAY, lines=LINES, records={})["sort"]

    assert [said(v, k, None) for v, k in (("all", None), ("unlisted", None), ("folder", "Library/Old_Sets"),
                                          ("playlist", "Hard_Bounce"), ("playlist", "Nowhere"))] == [
        "artist", "artist", "artist", "order", "order"]
    assert said("all", None, "-added") == "-added"
    assert said("all", None, "-order") == "-artist"
    assert said("playlist", "Hard_Bounce", "-order") == "-order"


def test_library_words_its_counts_with_thousands():
    """A header of 1,500 tracks, and the count over a playlist's other files."""
    st = state(**{f"t{i}": e(folder="Hard_Bounce", title=f"T{i}") for i in range(1500)})
    assert views.library(st, "all", None, "", "all", None, today=TODAY, lines=[])["subtitle"][0] == "1,500 tracks"
    lib = views.library(st, "playlist", "Hard_Bounce", "", "all", None, today=TODAY, lines=LINES, records={})
    assert (len(lib["also"]), lib["also_count_text"]) == (1500, "1,500")
    none = views.library(st, "all", None, "", "all", None, today=TODAY, lines=[])
    assert (none["also"], none["also_count_text"]) == (None, None)


def test_library_resolves_what_is_asked_to_what_is_answered():
    """A name no playlist has but a Library folder does (an old link to a folder no playlist uses) is that folder; a
    playlist line wins over a folder of the same name; a folder with no file left stays a gone playlist; a folder's key
    is its stored path, so it equals the sidebar's."""
    st = state(a=e(folder="Old_Sets"), b=e(folder="Hard_Bounce"))

    def asked(view, key):
        a = lib_of(st, view, key)
        return a["view"], a["key"], a["gone"], [r["track_id"] for r in a["rows"]]

    assert asked("playlist", "old_sets") == ("folder", "Library/Old_Sets", False, ["a"])
    assert asked("playlist", "HARD_BOUNCE")[:3] == ("playlist", "Hard_Bounce", False)
    assert asked("playlist", "Nowhere") == ("playlist", "Nowhere", True, [])
    assert asked("folder", "Library/Old_Sets/") == ("folder", "Library/Old_Sets", False, ["a"])
    assert asked("all", None)[:2] == ("all", None)
    sidebar_paths = [f["path"] for f in views.sidebar(st, LINES, 0)["library_folders"]]
    assert lib_of(st, "playlist", "old_sets")["key"] in sidebar_paths
    nfd = unicodedata.normalize("NFD", "Läufer")  # the disk may hand a name back decomposed
    assert lib_of(state(a=e(folder=nfd)), "playlist", "LÄUFER")["view"] == "folder"


def test_a_library_song_without_a_file_says_what_it_waits_for():
    """The Quality column, the next try and the details' note come with the row; a song nothing was found for stays NOT
    FOUND in a switched-off playlist, only a waiting one says Switched off."""
    def ago(days):
        return (TODAY - timedelta(days=days)).isoformat()

    st = state(looked=e("missing", last_attempt=ago(1)), old=e("missing", last_attempt=ago(30)), here=e(folder="A"))
    # "waits" has no record yet: the playlist's read is all that knows it
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")]
    records = {lines[0].ref: record("waits", "looked", "old", "here")}

    def rows(lines):
        return {r["track_id"]: r for r in lib_of(st, records=records, lines=lines)["rows"]}

    on = rows(lines)
    assert [on["here"][f] for f in ("wait_mark", "next_try_text", "no_file_text")] == [None, None, None]
    assert (on["waits"]["wait"], on["waits"]["wait_mark"]["text"], on["waits"]["next_try_text"]) == ("waiting", "Waiting", None)
    assert on["looked"]["wait_mark"] == {
        "tone": "missing", "text": "NOT FOUND",
        "tip_text": "Nothing usable found yet, next try in 6 days. To-do has other ways to get it."}
    assert on["looked"]["next_try_text"] == "next try in 6 days"
    assert on["looked"]["no_file_text"] == ("No source had a usable copy when the sync looked. Qobuz looks again on "
                                            "26\u00a0Oct. To-do has links to buy it or get it another way.")
    assert on["old"]["next_try"] < TODAY.isoformat() and on["old"]["next_try_text"] == "tried again at the next sync"
    assert "Qobuz looks again at the next sync." in on["old"]["no_file_text"]
    off = rows([replace(lines[0], enabled=False)])
    assert off["waits"]["wait_mark"]["text"] == "Switched off" and "switched off" in off["waits"]["no_file_text"]
    assert off["looked"]["wait_mark"]["text"] == "NOT FOUND"


def test_the_details_of_a_song_without_a_file_say_the_wait_of_its_library_row():
    """One rule (issue 55): the details head a song that waits as its row does, and only a song nothing usable was found
    for reads NOT FOUND."""
    on = Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")
    off = Row("B", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQe", enabled=False)
    st = state(looked=e("missing", last_attempt=TODAY.isoformat()), again=e("missing", file_gone=TODAY.isoformat()),
               asked=e("missing"), only_off=e("missing", folder="B", file_gone=TODAY.isoformat()),
               both=e("missing", file_gone=TODAY.isoformat()))
    records = {on.ref: record("looked", "again", "asked", "both"), off.ref: record("only_off", "both")}
    held = {"asked"}

    def detail(k):
        lines = [on, off]
        return views.track_detail(k, st["tracks"][k], [], TODAY, stored=st, held=held,
                                  playlists=views.song_playlists(k, st, lines, records),
                                  switched_off=views.switched_off_names(lines))

    def row(k, key):
        rows = views.library(st, "playlist", key, "", "all", None, today=TODAY, lines=[on, off], records=records,
                             watched=(), held=held)["rows"]
        return next(r for r in rows if r["track_id"] == k)

    for k, key in [("looked", "A"), ("again", "A"), ("asked", "A"), ("only_off", "B"), ("both", "A")]:
        assert detail(k)["wait_mark"] == row(k, key)["wait_mark"], k
    assert [detail(k)["wait_mark"]["text"] for k in ("looked", "again", "asked", "only_off", "both")] == [
        "NOT FOUND", "Waiting", "Waiting", "Switched off", "Waiting"]
    # a song that waits isn't looked for, so it has no next Qobuz check; a song nothing was found for keeps it
    assert detail("looked")["next_qobuz_check_text"] == "next try in 7 days"
    assert all(detail(k)["next_qobuz_check"] is None for k in ("again", "asked", "only_off"))
    assert views.track_detail("t1", e(), [], TODAY)["wait_mark"] is None  # it has a file
    # no row, no wait: Never download, and a song no playlist holds any more
    assert views.track_detail("t1", e("missing"), [], TODAY, stored={"never": {"t1": {}}})["wait_mark"] is None
    assert views.track_detail("t1", e("missing", in_playlists=False), [], TODAY)["wait_mark"] is None


@pytest.mark.parametrize("days_ago", [None, 0, 1, 6, 7, 30])
def test_a_rows_next_try_words_as_the_track_details_next_qobuz_check(days_ago):
    """The note of a song without a file words the row's `next_try`; the details' `next_qobuz_check` differs from it
    only for a day that has come (it says the next sync), which the note's words say too."""
    last = None if days_ago is None else (TODAY - timedelta(days=days_ago)).isoformat()
    entry = e("missing", last_attempt=last)
    due = views.next_due(entry)
    check = views.next_check(entry, TODAY)
    assert check == due or (check == "next_sync" and due <= TODAY.isoformat())
    today = TODAY.isoformat()
    assert words.no_file_text("not_found", due, False, False, today) == words.no_file_text("not_found", check, False, False, today)


def test_library_knows_the_folders_with_music_inside_a_folder_view():
    """Hidden folders count too; a Library folder and the other views have none."""
    watched = [WatchedFolder(1, Path("/m/Library"), "library"), WatchedFolder(2, Path(W), "import")]
    flat = state(**{"local:1": own(path=f"{W}/Example Artist - A.aiff")})
    deep = state(**{f"local:{i}": own(path=f"{W}/Crate {i:02d}/Sub/Example Artist - {i}.aiff") for i in range(30)})
    nested = state(**{"local:1": own(path=f"{W}/Hard/Example Artist - A.aiff"),
                      "local:2": own(path=f"{W}/Hard/2019/Example Artist - B.aiff")})

    def facts(st, view, key):
        a = lib_of(st, view, key, lines=[], watched=watched)
        return a["has_subfolders"], a["too_many_text"]

    assert facts(flat, "folder", W) == (False, None)
    has, too_many = facts(deep, "folder", W)  # 30 is past the limit, so the sidebar hides them all
    assert has and too_many == "30 folders with music, too many for the sidebar: switch on the ones you want there."
    assert facts(deep, "folder", f"{W}/Crate 00/Sub") == (False, None)  # no folder below it
    assert facts(nested, "folder", f"{W}/Hard") == (True, None)
    # a watched folder inside this one is no crate of it, but its rows say it as their Subfolder
    inner = [WatchedFolder(2, Path(W), "import"), WatchedFolder(3, Path(f"{W}/N"), "import")]
    both = state(**{"local:1": own(path=f"{W}/Example Artist - B.aiff"),
                    "local:2": own(path=f"{W}/N/Example Artist - A.aiff")})
    a = lib_of(both, "folder", W, lines=[], watched=inner)
    assert sorted(r["subfolder"] for r in a["rows"]) == ["", "N"] and a["has_subfolders"]
    assert lib_of(both, "folder", W, lines=[], watched=inner, query="- B")["has_subfolders"]  # before the search
    assert facts(LIB, "folder", "Library/Hard_Bounce") == (False, None) and facts(LIB, "all", None) == (False, None)


def test_library_header_and_filter_strip():
    records = {LINES[0].ref: record("a", "b", "g")}
    lib = lib_of(LIB, "playlist", "Hard_Bounce", records=records)
    assert lib["subtitle"][1] == "2 tracks"
    assert lib["header_subtitle"] == ["Spotify playlist", "Library › Hard_Bounce"]  # the strip says the count
    assert [f["key"] for f in lib["filters"]] == ["all", "lossless", "good_lossy", "weak", "upgrade_ready"]
    assert [f["count"] for f in lib["filters"]] == [lib["chips"][f["key"]] for f in lib["filters"]]
    assert "fake" in [f["key"] for f in lib_of(LIB, "all", None, filt="fake")["filters"]]
    unread = lib_of(state(g=e("missing")), "playlist", "Hard_Bounce", records={LINES[0].ref: record("g")})
    assert unread["header_subtitle"] == ["Spotify playlist", "0 of 1 downloaded", "Library › Hard_Bounce"]
    assert lib_of(LIB, "playlist", "Nowhere")["header_subtitle"] == []


def test_library_sorts_by_folder_with_unlisted_tracks_last():
    rows = views.library(LIB, "all", None, "", "all", "folder", today=TODAY, lines=[])["rows"]
    assert [r["folder"] for r in rows] == ["Bouncy", "Hard_Bounce", "Hard_Bounce", "Hard_Bounce", "Hard_Bounce"]
    assert rows[-1]["track_id"] == "f"


def test_library_search_all_tracks_and_not_in_a_playlist():
    assert [r["track_id"] for r in views.library(LIB, "all", None, "läuff", "all", "artist", today=TODAY, lines=[])["rows"]] == ["c"]
    assert [r["track_id"] for r in views.library(LIB, "all", None, "lauff", "all", "artist", today=TODAY, lines=[])["rows"]] == ["c"]  # accents ignored
    assert views.library(LIB, "all", None, "", "all", "artist", today=TODAY, lines=[])["summary"]["tracks"] == 5  # not found ones have no file
    nip = views.library(LIB, "unlisted", None, "", "all", "artist", today=TODAY, lines=[])
    assert nip["title"] == "Not in a playlist" and [r["track_id"] for r in nip["rows"]] == ["f"]
    assert views.library(LIB, "all", None, "nothing like this", "all", "artist", today=TODAY, lines=[])["empty"] == "no_match"
    assert views.library(state(), "all", None, "", "all", "artist", today=TODAY, lines=[])["empty"] == "empty_library"


def test_sidebar():
    lines = [Row("Hard_Bounce", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
             Row("Powertrance", "https://open.qobuz.com/playlist/900000001", enabled=False)]
    sb = views.sidebar(LIB, lines, 3)
    assert set(sb.pop("switches")) == {  # one for every row, whether its line is on or not; what each says: its own tests
        "playlist:37i9dQZF1DX0XUsuxWHRQd", "playlist:qobuz:900000001", "folder:Library/Bouncy"}
    words_ = ("target", "tip_text", "dim", "dim_text", "favourite", "reveal_path")  # what each row says and offers: its own tests
    sb["playlists"] = [{k: v for k, v in p.items() if k not in words_} for p in sb["playlists"]]
    sb["library_folders"] = [{k: v for k, v in f.items() if k not in words_} for f in sb["library_folders"]]
    assert sb == {"todo": 3, "todo_text": "3 to look at", "all_tracks": 5, "not_in_playlist": 1,
                  "limits_warning": False, "limits_warning_text": None, "favourites": [],
                  "playlists": [{"name": "Hard_Bounce", "ref": "37i9dQZF1DX0XUsuxWHRQd", "service": "spotify",
                                 "enabled": True, "songs": None},
                                {"name": "Powertrance", "ref": "qobuz:900000001", "service": "qobuz",
                                 "enabled": False, "songs": None}],
                  "watched": [], "library_folders": [{"path": "Library/Bouncy", "name": "Bouncy", "files": 1}]}


def test_sidebar_matches_folders_by_folded_name_and_sorts_the_unused_ones():
    st = state(a=e(folder="Zeta"), b=e(folder="alpha"), c=e(folder="Hard_bounce"), d=e("missing", folder="Gone"))
    sb = views.sidebar(st, [Row("Hard_Bounce", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")], 0)
    assert [(f["path"], f["name"], f["files"]) for f in sb["library_folders"]] == [
        ("Library/alpha", "alpha", 1), ("Library/Zeta", "Zeta", 1)]  # the disk ignores case
    assert [f["name"] for f in views.sidebar(st, [], 0)["library_folders"]] == ["alpha", "Hard_bounce", "Zeta"]
    assert views.sidebar(st, [], 0)["playlists"] == []


def test_todo_groups_in_order_with_details():
    s = state(**{**LIB["tracks"],
                 "h": e("not_lossless", cutoff=16100, source="soundcloud", artist="Felix Krull", title="Rave Tag",
                        hidden=True),
                 "k": e("fake_lossless", cutoff=16000, artist="Bootleg Crew", title="Party Edit"),
                 "m": e(artist="DJ", title="THE WEEKEND 2"),
                 "n": e("missing", artist="Z", title="Due", last_attempt="2026-10-01")})
    s["tracks"]["g"]["last_attempt"] = "2026-10-16"
    out = views.todo(s, None, False, {"m": "MOVE BLOCKED · a file is in the way"}, TODAY, cover)
    assert [g["key"] for g in out["groups"]] == ["upgrade_ready", "not_found", "good_lossy", "fake", "other"]
    by = {i["track_id"]: i for g in out["groups"] for i in g["items"]}
    assert by["b"]["detail"] == "Lossless ready · cues can stay" and by["b"]["group"] == "upgrade_ready"
    assert by["g"]["detail"] == "next try in 3 days" and by["n"]["detail"] == "tried again at the next sync"
    assert by["c"]["detail"] == "YT Music" and by["k"]["detail"] == "Qobuz"
    assert by["m"]["detail"] == "MOVE BLOCKED · a file is in the way"
    assert "h" not in by and "f" not in by and out["hidden_count"] == 1
    assert out["chips"] == {"all": 6, "rekordbox_check": 0, "missing_file": 0, "same_song": 0, "duplicate": 0, "upgrade_ready": 1,
                            "cdj": 0, "not_found": 2, "weak": 0, "good_lossy": 1, "fake": 1, "other": 1}
    shown = views.todo(s, ("weak",), True, {}, TODAY)
    assert [g["key"] for g in shown["groups"]] == ["weak"] and shown["groups"][0]["items"][0]["track_id"] == "h"
    assert shown["groups"][0]["items"][0]["hidden"] is True


def test_group_multi_says_which_groups_allow_a_selection_of_several_items():
    """`groups[].multi`: ⇧ and ⌘ pick several items of these groups; every other group takes one pick at a time."""
    s = state(**{**LIB["tracks"], "m": e("missing", artist="Z", title="Gone", missing_since="2026-10-01T10:00:00"),
                 "n": e(artist="Z", title="Checked", rekordbox_check={"reason": "replaced", "since": "2026-10-01"})})
    s["tracks"]["m"]["path"] = "Library/alpha/Z - Gone.aiff"
    groups = views.todo(s, None, False, {"c": "blocked"}, TODAY)["groups"]
    multi = {g["key"]: g["multi"] for g in groups}
    assert {"rekordbox_check", "missing_file", "upgrade_ready", "not_found"} <= set(multi)
    assert multi == {key: key in ("upgrade_ready", "rekordbox_check", "cdj", "missing_file") for key in multi}
    assert set(views.MULTI_GROUPS) <= set(views.TODO_GROUP_KEYS)


def test_todo_takes_a_collection_of_group_keys_never_a_bare_string():
    """`"all" in "all"` is true for a key that is only part of a word: a string must fail loudly."""
    with pytest.raises(TypeError, match="not a string"):
        views.todo(state(), "all", False, {}, TODAY)
    assert views.todo(state(), None, False, {}, TODAY)["groups"] is not None


def test_todo_a_collection_of_groups_keeps_only_those_groups_in_the_pages_order():
    s = state(m=e("missing"), w=e("not_lossless", cutoff=16000), f=e("fake_lossless", cutoff=16000, title="F"))
    every = [g["key"] for g in views.todo(s, None, False, {}, TODAY)["groups"]]
    assert len(every) > 2
    two = views.todo(s, ("weak", "fake"), False, {}, TODAY)
    assert [g["key"] for g in two["groups"]] == [k for k in every if k in ("weak", "fake")]  # the window's order, not the typed one
    assert two["chips"]["all"] == views.todo(s, None, False, {}, TODAY)["chips"]["all"]      # the chips count every group
    assert views.todo(s, (), False, {}, TODAY)["groups"] == []


def test_todo_empty_states():
    assert views.todo(state(a=e()), None, False, {}, TODAY)["empty"] == "all_lossless"
    assert views.todo(state(a=e("missing", hidden=True)), None, False, {}, TODAY)["empty"] == "all_hidden"
    assert views.todo(state(a=e("missing")), ("fake",), False, {}, TODAY)["empty"] == "nothing_here"
    for filt, tracks in ((None, state(a=e())), (None, state(a=e("missing", hidden=True))), (("fake", "weak"), state(a=e("missing")))):
        out = views.todo(tracks, filt, False, {}, TODAY)
        assert out["empty_text"] == {"all_lossless": "Everything is lossless.", "all_hidden": "Only hidden tracks are left.",
                                     "nothing_here": "Nothing here."}[out["empty"]]
    assert views.todo(state(a=e("missing")), None, False, {}, TODAY)["empty_text"] is None


def test_a_listing_of_one_group_says_its_own_empty_words():
    """`question list`, `duplicate list`, `missing list`... name one group: "Everything is lossless." is wrong for
    them (issue 39 wave B); several groups or the whole page keep the page's words."""
    from discjockey.words import TODO_GROUP_EMPTY
    assert set(TODO_GROUP_EMPTY) == set(views.TODO_GROUP_KEYS)
    words = {"same_song": "No questions are waiting.", "duplicate": "No duplicates to look at.",
             "missing_file": "No files are missing."}
    for key, say in words.items():
        for tracks in (state(), state(a=e("missing"))):  # nothing at all, and a song in another group
            out = views.todo(tracks, (key,), False, {}, TODAY)
            assert out["groups"] == [] and out["empty_text"] == say
    assert views.todo(state(), ("weak", "fake"), False, {}, TODAY)["empty_text"] == "Everything is lossless."
    assert views.todo(state(a=e("missing")), ("weak", "fake"), False, {}, TODAY)["empty_text"] == "Nothing here."
    assert views.todo(state(), None, False, {}, TODAY)["empty_text"] == "Everything is lossless."
    # a group whose items are all hidden: the hidden words, and with them shown the group is listed (no empty words)
    hidden = state(a=e("missing", hidden=True))
    assert views.todo(hidden, ("not_found",), False, {}, TODAY)["empty_text"] == "Only hidden tracks are left."
    assert views.todo(hidden, ("not_found",), True, {}, TODAY)["empty_text"] is None
    assert views.todo(hidden, ("weak",), False, {}, TODAY)["empty_text"] == "No weak tracks."


def test_todo_others_from_the_last_run_and_the_preview():
    report = {"results": [{"section": "conflicts", "track_id": "m"}, {"section": "moved", "track_id": "x"}]}
    st = state()
    read = views.ReadView(Prepared(None, st, Settings(), Plan(st, [], [("amb", t("amb"), "A", ["Library/A/x.aiff"])], []), None),
                          NOW)
    assert views.todo_others(read.prep, report) == {
        "m": "MOVE BLOCKED · a file is in the way", "amb": "SEVERAL FILES · could be this track, nothing done"}
    assert views.todo_others(None, None) == {}


def test_sync_preview_groups_with_keys():
    st = state(m1=e(folder="Bouncy", artist="DJ TALLBOY", title="THE WEEKEND"))
    bought = Action("adopt_bought", "m1", "Hard_Bounce", t("m1"), (0, 0),
                    src="Library/Hard_Bounce/DJ TALLBOY - THE WEEKEND.wav")
    plan = Plan(st, [a("acquire", "n1", "new"), a("acquire", "n2", "new"), bought], [], ["m9"], ["a note"])
    st["tracks"]["m9"] = e(artist="Gone", title="Dropped", in_playlists=False)
    read = views.ReadView(Prepared(None, st, Settings(), plan, None), datetime(2026, 10, 20, 21, 45))
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False, cover)
    assert [g["key"] for g in p["groups"]] == ["acquire:new", "adopt_bought"]
    row = p["groups"][1]["actions"][0]
    assert row["id"].startswith("act:adopt_bought:m1:") and "key" not in row and "from_folder" not in row
    assert (row["artist"], row["to_not_lossless"], row["cover_url"]) == ("DJ TALLBOY", False, "cover:m1")
    new_row = p["groups"][0]["actions"][0]
    assert new_row["id"].startswith("act:acquire:n1:") and new_row["to_dir"] == "Library/A" and new_row["artist"] == "Artist"
    assert p["estimate"]["qobuz_needed"] == 2 and p["counts"]["bought"] == 1
    assert p["dropped"] == [{"track_id": "m9", "artist": "Gone", "title": "Dropped", "folder": "A"}]
    assert p["notes"] == ["a note"] and p["empty"] is None and p["read_status"]["minutes_ago"] == 2


def test_sync_preview_never_download_moves_at_once():
    st = state(m=e("missing"))
    st["never"] = {"n2": {"artist": "Artist", "title": "x", "folder": "A", "at": "2026-10-18"}}
    plan = Plan(st, [a("acquire", "n1", "new"), a("acquire", "n2", "new")], [], [],
                never=[a("acquire", "n3", "new")])  # n3 was marked before the read, then marked back
    read = views.ReadView(Prepared(None, st, Settings(), plan, None), datetime(2026, 10, 20, 21, 45))
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False)
    assert [r["track_id"] for r in p["groups"][0]["actions"]] == ["n1", "n3"]
    assert [r["track_id"] for r in p["never"]] == ["n2"] and p["counts"]["new"] == 2
    assert [r["run"] for r in p["groups"][0]["actions"]] == [0, 1]
    st["never"]["n1"] = st["never"]["n3"] = {}
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False)
    assert p["groups"] == [] and p["empty"] == "up_to_date" and len(p["never"]) == 3


def test_never_download_is_not_a_to_do():
    st = state(m=e("missing"), k=e("missing"))
    st["never"] = {"m": {}}
    assert [i["track_id"] for g in views.todo(st, None, False, {}, TODAY)["groups"] for i in g["items"]] == ["k"]
    assert views.needs_you(st)["not_found"] == 1


def test_sync_preview_without_a_read_yet_and_up_to_date():
    assert views.sync_preview(views.ReadView(), state(), Settings(), TODAY, NOW, True)["empty"] == "no_preview"
    assert views.sync_preview(read_with([]), state(), Settings(), TODAY, NOW, False)["empty"] == "up_to_date"


ID1, ID2 = "0DiscjockeyExampleList", "3DiscjockeyExampleList"
OLD = [Row("Hard_Bounce", f"spotify:playlist:{ID1}"), Row("Powertrance", f"spotify:playlist:{ID2}")]
PL_STATE = state(a=e(folder="Hard_Bounce", title="A", path="Library/Hard_Bounce/a.aiff", file_id=1, placed_by="app"),
                 b=e(folder="Hard_Bounce", title="B", path="Library/Hard_Bounce/b.aiff", file_id=2, placed_by="app"),
                 c=e("not_lossless", folder="Hard_Bounce", title="C", cutoff=20000,
                     path="Library/Hard_Bounce/not_lossless/c.aiff", file_id=3, placed_by="app"),
                 d=e(folder="Powertrance", title="D", path="Library/Powertrance/d.aiff", file_id=4, placed_by="app"))
PL_FILES = [x["path"] for x in PL_STATE["tracks"].values()]
PL_STATE["files"] = PL_FILES
PL_TRACKS = {ID1: [t("a"), t("b"), t("c")], ID2: [t("b"), t("c"), t("d"), t("new1")]}
MONEY = {"remaining": 10, "limit": 60}


DIRS = {"Hard_Bounce", "Powertrance"}


def call_change(old, new, tracks, st, files, today, money, cover=None, **kw):
    """views.playlist_change as the api calls it: the maps from the rows, the real offer, the folders of the Library."""
    kw.setdefault("library_dirs", DIRS)
    kw.setdefault("rename_offer", rename_offer)
    kw.setdefault("before", pf.placement(old, tracks, st))
    kw.setdefault("after", pf.placement(new, tracks, st))
    return views.playlist_change(old, new, tracks, st, files, today, money, cover, **kw)


def change(new, tracks=PL_TRACKS, **kw):
    return call_change(OLD, new, tracks, PL_STATE, PL_FILES, TODAY, MONEY, **kw)


def test_a_playlist_that_was_not_read_has_a_quality_of_all_zeros_never_null():
    # a switched-off playlist is never read: the page's row type says ByQuality, and the row reads it as soon as it
    # is switched on (a null there crashed the page, issue 38)
    zeros = {"lossless": 0, "good_lossy": 0, "weak": 0, "fake": 0, "missing": 0}
    page = views.playlists(Loaded([OLD[0], Row("Powertrance", OLD[1].link, False)], "v1", None),
                           {ID1: PL_TRACKS[ID1]}, {}, PL_STATE)
    first, second = page["rows"]
    assert second["enabled"] is False and second["tracks"] is None and second["info"] is None
    assert second["quality"] == zeros
    assert first["quality"] == {"lossless": 2, "good_lossy": 1, "weak": 0, "fake": 0, "missing": 0}
    unread_on = views.playlists(Loaded(OLD, "v1", None), {}, {}, PL_STATE)
    assert [r["quality"] for r in unread_on["rows"]] == [zeros, zeros]


def test_playlists_page():
    from discjockey.models import PlaylistInfo
    info = PlaylistInfo("spotify", ID1, "Hard Bounce 2026", "dj1", "DJ One", False, "big", 3, True, True)
    page = views.playlists(Loaded(OLD, "v1", None), PL_TRACKS, {ID1: info}, PL_STATE)
    assert page["version"] == "v1" and page["empty"] is None
    first, second = page["rows"]
    assert first["info"]["name"] == "Hard Bounce 2026" and first["info"]["readable"] and first["tracks"] == 3
    assert second["info"] is None and second["quality"] == {"lossless": 2, "good_lossy": 1, "weak": 0, "fake": 0,
                                                            "missing": 1}
    assert [o["track_id"] for o in page["overlaps"]] == ["b", "c"] and page["overlaps"][0]["lands_in"] == "Hard_Bounce"
    assert views.playlists(Loaded([], "", None), {}, {}, state())["empty"] == "no_playlists"
    assert page["tidy"] == {"waiting": 0, "blocked": False, "blocked_text": None}
    moved = {**PL_STATE, "tracks": {**PL_STATE["tracks"], "a": {**PL_STATE["tracks"]["a"], "folder": "Powertrance"},
                                    "b": {**PL_STATE["tracks"]["b"], "folder": "Powertrance", "placed_by": "user"}}}
    assert views.playlists(Loaded(OLD, "v1", None), PL_TRACKS, {}, moved)["tidy"]["waiting"] == 1  # yours: not counted


def test_playlists_page_fields():
    # the list's words come with the answer: each row's lines, each track's badge and note, the overlap cards, the
    # tidy-up's gate (the sentences themselves are pinned by tests/fixtures/parity/playlists.json)
    info = PlaylistInfo("spotify", ID1, "Hard Bounce 2026", "dj1", "DJ One", False, None, 3, True, True)
    page = views.playlists(Loaded(OLD, "v1", None), PL_TRACKS, {ID1: info}, PL_STATE)
    first, second = page["rows"]
    assert (first["info_text"], first["info_tone"]) == ('"Hard Bounce 2026" · yours', "muted")
    assert (first["setup_text"], first["setup_tone"]) == ('"Hard Bounce 2026" · yours · 3 tracks', "muted")
    assert first["lossless_text"] == "2 of 3 lossless"
    assert (second["info_text"], second["setup_text"], second["lossless_text"]) == (
        "not read yet", "not read yet", "2 of 4 lossless")
    off = views.playlists(Loaded([OLD[0], Row("Powertrance", OLD[1].link, False)], "v1", None), {}, {}, PL_STATE)["rows"][1]
    assert (off["setup_text"], off["setup_tone"], off["lossless_text"]) == ("switched off · files stay", "muted", None)
    assert all(isinstance(t["badge"], bool) and "note_text" in t for t in page["overlaps"])
    # the question before a row leaves the list names the folder the files sit in now, whatever a draft renames it to
    assert [r["remove_confirm"] for r in page["rows"]] == [
        {"title": "Remove this playlist from Discjockey?", "body": f"Its files stay in Library/{r['folder']}.",
         "confirm_label": "Remove", "tone": "danger"} for r in page["rows"]]
    assert page["tidy"]["blocked"] is False and page["tidy"]["blocked_text"] is None
    # b and c are in both lists: Powertrance (second) loses them to Hard_Bounce
    assert [(c["folder"], c["hint_text"], c["split"], [t["track_id"] for t in c["tracks"]]) for c in page["overlap_cards"]
            ] == [("Powertrance", "lands in Hard_Bounce", False, ["b", "c"])]
    none = views.playlists(Loaded([], "", None), {}, {}, state())
    assert none["empty"] == "no_playlists" and none["overlaps"] == [] and none["overlap_cards"] == []
    assert none["tidy"] == {"waiting": 0, "blocked": True, "blocked_text": "Add a playlist first."}


def test_a_listed_line_that_needs_a_setting_says_so_in_its_lines():
    liked = Loaded([Row("Liked", "https://music.youtube.com/playlist?list=LM")], "v", None)
    off = views.playlists(liked, {}, {}, state())["rows"][0]
    assert off["needs_setting"] == "read_liked_music"
    assert (off["info_text"], off["info_tone"]) == ("Liked music is off in Settings", "muted")
    assert off["setup_text"] == "Liked music is off in Settings"
    on = views.playlists(liked, {}, {}, state(), liked_music_on=True)["rows"][0]
    assert (on["needs_setting"], on["info_text"]) == (None, "not read yet")


def test_playlists_overlaps_have_covers_and_say_whether_a_track_has_a_file():
    spotify_only = SourceTrack("n1", "Fresh", ("Newcomer",), "Al", "https://i.scdn.co/image/n1", 180000, None)
    tracks = {ID1: [t("a"), t("b"), spotify_only], ID2: [t("b"), spotify_only]}
    page = views.playlists(Loaded(OLD, "v1", None), tracks, {}, PL_STATE, lambda k, e: f"cover:{k}" if e else None)
    b, n1 = page["overlaps"]
    assert (b["artist"], b["title"], b["cover_url"], b["downloaded"], b["quality"]) == (
        "Artist", "B", "cover:b", True, "lossless")
    assert (n1["artist"], n1["title"], n1["cover_url"], n1["downloaded"], n1["quality"], n1["quality_label"]) == (
        "Newcomer", "Fresh", "https://i.scdn.co/image/n1", False, "missing", None)
    assert n1["folders"] == ["Hard_Bounce", "Powertrance"] and n1["lands_in"] == "Hard_Bounce"


def test_change_reorder():
    c = change([OLD[1], OLD[0]])
    assert c["kind"] == "moves" and c["headline"] == "2 files would sit in a different folder"
    assert c["tidy"]["headline"] == c["headline"] and c["renames"] == []
    assert c["folders"] == [{"folder": "Powertrance", "before": 2, "after": 4, "delta": 2, "shown": True},
                            {"folder": "Hard_Bounce", "before": 3, "after": 1, "delta": -2, "shown": True}]
    assert "moves" not in c
    assert [(m["track_id"], m["file_id"], m["from"], m["to"], m["from_path"], m["ticked"], m["by_rename"])
            for m in c["tidy"]["rows"]] == [
        ("b", 2, "Hard_Bounce", "Powertrance", "Library/Hard_Bounce/b.aiff", True, None),
        ("c", 3, "Hard_Bounce/not_lossless", "Powertrance/not_lossless", "Library/Hard_Bounce/not_lossless/c.aiff",
         True, None)]
    assert c["checklist"] == ["No downloads, no Qobuz quota used", "Nothing is deleted",
                              "Files move only if you choose to", "Moves can be undone on this page"]


def test_change_rename():
    c = change([Row("Hard Bounce", OLD[0].link), OLD[1]])
    assert (c["kind"], c["headline"]) == ("rename", "3 files would sit in a different folder")
    assert c["renames"] == [{"from": "Hard_Bounce", "to": "Hard Bounce", "files": 3, "files_text": "3 files", "offered": True,
                             "why_not": None, "option": "Rename the folder on disk too",
                             "detail": "One folder move instead of 3 file moves.",
                                 "name_text": "Hard_Bounce, the whole folder"}]
    assert [(r["track_id"], r["by_rename"], r["to"]) for r in c["tidy"]["rows"]] == [
        ("a", "Hard_Bounce", "Hard Bounce"), ("b", "Hard_Bounce", "Hard Bounce"),
        ("c", "Hard_Bounce", "Hard Bounce/not_lossless")]


def test_change_rename_is_not_offered_when_the_new_folder_exists_or_the_old_one_is_still_used():
    taken = call_change(OLD, [Row("Powertrance", OLD[0].link), OLD[1]], PL_TRACKS, PL_STATE, PL_FILES, TODAY,
                                  MONEY)
    assert [(r["offered"], r["why_not"]) for r in taken["renames"]] == [
        (False, "A folder called Powertrance is already in your Library.")]
    assert [r["by_rename"] for r in taken["tidy"]["rows"]] == ["Hard_Bounce"] * len(taken["tidy"]["rows"])
    other = Row("Hard_Bounce", "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M")  # another playlist takes the old name
    used = call_change(OLD, [Row("Hard Bounce", OLD[0].link), OLD[1], other], PL_TRACKS,
                                 PL_STATE, PL_FILES, TODAY, MONEY)
    assert [(r["offered"], r["why_not"]) for r in used["renames"]] == [
        (False, "Hard_Bounce is still the folder of another playlist.")]
    assert call_change(OLD, [Row("Hard Bounce", OLD[0].link), OLD[1]], PL_TRACKS, PL_STATE, PL_FILES, TODAY,
                                 MONEY, library_dirs={"Powertrance"})["renames"] == []  # no_folder


def test_change_by_rename_only_when_the_rename_lands_the_file_on_its_target():
    # b and c move to Powertrance for another reason: renaming Hard_Bounce does not put them there
    c = change([OLD[1], Row("Hard Bounce", OLD[0].link)])
    assert {r["track_id"]: r["by_rename"] for r in c["tidy"]["rows"]} == {"a": "Hard_Bounce", "b": None, "c": None}


def test_by_rename_compares_folder_names_by_fold():
    row = TidyRow("a", 1, "Library/hard_bounce/a.aiff", "Library/Hard_New/a.aiff", "app", None)
    assert views._by_rename(row, [("Hard_Bounce", "Hard_New")]) == "Hard_Bounce"
    assert views._by_rename(row, [("Hard_Bounce", "Other")]) is None


def test_change_takes_the_api_placements_and_works_none_out_itself():
    # only c changes folder between the placements the api hands over, whatever the rows say
    c = change([OLD[1], OLD[0]], before={"b": "Powertrance", "c": "Hard_Bounce"},
               after={"b": "Powertrance", "c": "Powertrance"})
    assert [r["track_id"] for r in c["tidy"]["rows"]] == ["c"]
    assert c["tidy"]["headline"] == "1 file would sit in a different folder"


def test_change_ticks_follow_placed_by_and_a_name_in_the_way_is_a_skip():
    st = {**PL_STATE, "tracks": {**PL_STATE["tracks"], "b": {**PL_STATE["tracks"]["b"], "placed_by": "user"}},
          "files": PL_FILES + ["Library/Powertrance/not_lossless/c.aiff"]}
    c = call_change(OLD, [OLD[1], OLD[0]], PL_TRACKS, st, st["files"], TODAY, MONEY)
    by = {r["track_id"]: r for r in c["tidy"]["rows"]}
    assert (by["b"]["ticked"], by["b"]["yours"], by["b"]["skip"]) == (False, True, None)
    assert (by["c"]["ticked"], by["c"]["skip"]) == (False, {
        "reason": "name_taken", "text": "A file with this name is already in Powertrance/not_lossless"})


def test_change_add():
    ID3 = "37i9dQZF1DXcBWIGoYBM5M"
    tracks = {**PL_TRACKS, ID3: [t("a"), t("x1"), t("x2")]}
    c = change(OLD + [Row("New", f"spotify:playlist:{ID3}")], tracks)
    assert c["kind"] == "add" and c["headline"] == "2 new downloads, about 1 day at the current limit"
    assert c["checklist"] == ["2 downloads, counted toward your Qobuz limit", "Nothing is deleted",
                              "Happens at the next sync, not right away"]
    assert change(OLD + [Row("New", f"spotify:playlist:{ID3}")])["kind"] == "unknown"


def test_change_switch_off_and_nothing():
    c = change([OLD[0], Row("Powertrance", OLD[1].link, False)])
    assert (c["kind"], c["headline"], c["stopped"]) == ("switch_off", "Left out of the sync, its files stay", 1)
    assert c["tidy"] is None and c["renames"] == [] and c["checklist"][-1] == "Happens at the next sync, not right away"
    assert change(list(OLD))["kind"] == "none"


def test_change_switch_off_of_a_playlist_that_was_never_read_still_says_so():
    # nothing of it was read, so no song counts as stopped; the edit is still a switch-off, not "nothing changes"
    off = [OLD[0], Row("Powertrance", OLD[1].link, False)]
    c = change(off, {ID1: PL_TRACKS[ID1]})
    assert (c["kind"], c["headline"], c["stopped"]) == ("switch_off", "Left out of the sync, its files stay", 0)
    both = change([Row("Hard_Bounce", OLD[0].link, False), Row("Powertrance", OLD[1].link, False)])
    assert both["kind"] == "switch_off" and both["stopped"] == 4  # a, b, c and d: each file stays
    # a switch that is on in both files is no switch-off, and a row that was off already is not switched off by this edit
    assert change(list(OLD))["kind"] == "none"
    was_off = [OLD[0], Row("Powertrance", OLD[1].link, False)]
    assert call_change(was_off, was_off, PL_TRACKS, PL_STATE, PL_FILES, TODAY, MONEY)["kind"] == "none"


def test_todo_check_in_rekordbox_group_also_for_lossless_and_hidden_tracks():
    s = state(a=e(rekordbox_check={"reason": "wrong_song", "since": "2026-10-16"}),
              h=e("missing", hidden=True, rekordbox_check={"reason": "added_as_new", "since": "2026-10-16"}))
    out = views.todo(s, None, False, {}, TODAY)
    assert [g["key"] for g in out["groups"]] == ["rekordbox_check"]
    group = out["groups"][0]
    assert group["label"] == "Check in rekordbox"
    by = {i["track_id"]: i for i in group["items"]}
    assert by["a"]["detail"] == "now the right song: analyse again"
    assert by["a"]["check"]["text"] == ("This track now plays the right song. In rekordbox: analyse it again and delete "
                                        "the old cues (they belong to the wrong song).")
    assert by["h"]["detail"] == "analyse, set the cues again"
    assert by["h"]["check"] == {"reason": "added_as_new", "since": "2026-10-16", "match": None, "offset_ms": None,
                                "moved": False, "aligned": False, "relocate": False,
                                "reload_tag": True, "batch": None, "rekordbox": None, "in_rekordbox": False, "old_path": None, "old_name": None,
                                "rekordbox_text": None, "file_name": None, "undo_text": "Undo the replace",
                                "text": "This is a different edit. In rekordbox: analyse it again and set the cues again.",
                                "person_steps": [
                                    {"id": "step:add_new_track", "say": report.NO_RELOCATE, "then": "check done h"},
                                    {"id": "step:analyse_again",
                                     "say": "Analyse it again and set the cues again · it couldn't be compared.",
                                     "then": "check done h"}]}
    assert out["chips"]["rekordbox_check"] == 2 and out["chips"]["all"] == 2 and out["hidden_count"] == 1
    both = views.todo(s, None, True, {}, TODAY)
    assert [g["key"] for g in both["groups"]] == ["rekordbox_check", "not_found"] and both["chips"]["all"] == 2


def test_a_check_names_the_songs_file_and_the_persons_step_its_whole_path():
    """`file_name` is the record's file wherever the music folder is; the step of an added file names it absolutely."""
    s = state(a=e(path="Library/A/A - x.aiff", rekordbox_check={"reason": "added_as_new", "since": "2026-10-16"}))
    check = views.open_check_item(s, "a")["check"]
    assert check["file_name"] == "A - x.aiff" and "The new file" not in check["person_steps"][0]["say"]
    rooted = views.open_check_item(s, "a", root=Path("/Volumes/Example Drive/Music"))["check"]
    assert rooted["person_steps"][0]["say"].endswith(" The new file: /Volumes/Example Drive/Music/Library/A/A - x.aiff")


def test_todo_check_tracks_counts_tracks_where_chips_count_items():
    chk = {"reason": "added_as_new", "since": "2026-10-16"}
    s = state(a=e(rekordbox_check={**chk, "batch": 7}), b=e(title="B", rekordbox_check={**chk, "batch": 7}),
              c=e(title="C", rekordbox_check={**chk, "batch": 7}), d=e(title="D", rekordbox_check=chk),
              h=e("missing", hidden=True, rekordbox_check=chk), w=e("not_lossless", cutoff=16000))
    for filt in (None, ("rekordbox_check",), ("weak",)):
        out = views.todo(s, filt, False, {}, TODAY)
        assert out["check_tracks"] == 5, filt          # a batch of 3, one single check, one hidden track
    out = views.todo(s, None, False, {}, TODAY)
    assert out["chips"]["rekordbox_check"] == 3        # the batch is one item
    assert views.todo(state(w=e("not_lossless", cutoff=16000)), None, False, {}, TODAY)["check_tracks"] == 0


def test_todo_check_in_rekordbox_words_an_added_file_by_what_was_measured():
    s = state(a=e(rekordbox_check={"reason": "added_as_new", "since": "2026-10-16", "match": "exact", "relocate": True}),
              b=e(title="B", rekordbox_check={"reason": "added_as_new", "since": "2026-10-16", "match": "different"}))
    by = {i["track_id"]: i for i in views.todo(s, None, False, {}, TODAY)["groups"][0]["items"]}
    assert by["a"]["detail"] == "relocate, analyse again" and by["a"]["check"]["match"] == "exact"
    assert by["a"]["check"]["text"] == "This is the same edit. In rekordbox: relocate the old entry to the new file, its cues fit."
    assert by["b"]["detail"] == "analyse, set the cues again"
    assert by["b"]["check"]["text"] == "This is a different edit. In rekordbox: analyse it again and set the cues again."


@pytest.mark.parametrize("check,text", [
    ({"reason": "swapped"}, "Reload Tag, analyse again"),
    ({"reason": "swapped", "moved": True}, "relocate, Reload Tag, analyse again"),
    ({"reason": "swapped", "reload_tag": True}, "Reload Tag, analyse again"),
    ({"reason": "swapped", "reload_tag": False}, "analyse again"),  # Discjockey wrote rekordbox's text (stage B)
    ({"reason": "swapped", "reload_tag": False, "moved": True}, "relocate, analyse again"),
    ({"reason": "repointed", "rekordbox": {"entries": ["1"], "kept": []}}, "analyse again"),
    ({"reason": "repointed", "rekordbox": None}, "a new AIFF, not in rekordbox"),
    ({"reason": "added_as_new", "match": "shifted", "relocate": True}, "relocate, analyse again"),
    ({"reason": "added_as_new", "match": "shifted"}, "add as a new track, set the cues"),  # an old file that isn't an AIFF
    ({"reason": "added_as_new", "match": "unknown"}, "analyse, set the cues again"),
    ({"reason": "wrong_song"}, "now the right song: analyse again"),
    (None, "check it in rekordbox"),
])
def test_check_status_is_short(check, text):
    assert views.check_status(check) == text


def test_check_view_says_where_the_old_file_is_from_the_undo_record():
    c = {"reason": "swapped", "since": "2026-10-31", "match": "shifted", "offset_ms": 12.0, "moved": False,
         "undo": {"kind": "swap", "file": "Library/A/x.aiff", "old": "Superseded/A/x (lossy).aiff"}}
    v = views.check_view(c)
    assert v["old_path"] == "Superseded/A/x (lossy).aiff" and v["match"] == "shifted" and v["offset_ms"] == 12.0
    assert "undo" not in v and v["text"].startswith("The lossless audio is in your file")


def test_check_view_says_whether_the_new_file_was_lined_up():
    base = {"reason": "added_as_new", "since": "2026-11-08", "match": "exact", "offset_ms": 0.0, "relocate": True}
    aligned = views.check_view({**base, "aligned": True})
    assert aligned["aligned"] is True and aligned["text"] == report.ALIGNED_EDIT_CHECK
    old_record = views.check_view(base)  # made before `aligned` existed
    assert old_record["aligned"] is False and old_record["text"] == report.SAME_EDIT_CHECK
    other_type = views.check_view({**base, "relocate": False, "aligned": True})  # the old file isn't an AIFF
    assert other_type["text"] == report.NO_RELOCATE_ALIGNED
    assert aligned["relocate"] is True and other_type["relocate"] is False  # the window's words follow this fact
    assert views.check_view({"reason": "added_as_new"})["relocate"] is False  # a record without it names no AIFF
    assert views.check_view({**base, "aligned": False})["aligned"] is False
    assert views.check_view(None)["aligned"] is False
    assert views.check_view({"reason": "swapped", "aligned": True})["text"] == report.SWAPPED_CHECK


def test_change_of_tracks_without_a_file_says_where_they_will_go():
    tracks = {ID1: [t("a"), t("n1"), t("n2")], ID2: [t("n1"), t("n2"), t("d")]}
    c = change([OLD[1], OLD[0]], tracks)
    assert (c["kind"], c["headline"]) == ("reroute", "2 tracks will go to Powertrance instead of Hard_Bounce")
    assert c["tidy"] is None and [(r["track_id"], r["from"], r["to"], r["downloaded"])
                                  for route in c["routes"] for r in route["tracks"]] == [
        ("n1", "Hard_Bounce", "Powertrance", False), ("n2", "Hard_Bounce", "Powertrance", False)]
    assert "reroutes" not in c  # each track is in exactly one route
    assert c["folders"] == [{"folder": "Powertrance", "before": 1, "after": 3, "delta": 2, "shown": True},
                            {"folder": "Hard_Bounce", "before": 3, "after": 1, "delta": -2, "shown": True}]
    one = change([OLD[1], OLD[0]], {ID1: [t("a"), t("n1")], ID2: [t("n1"), t("d")]})
    assert one["headline"] == "1 track will go to Powertrance instead of Hard_Bounce"
    renamed = call_change([Row("Fresh", OLD[1].link)], [Row("Fresh 2026", OLD[1].link)],
                                    {ID2: [t("n1")]}, PL_STATE, PL_FILES, TODAY, MONEY)
    assert (renamed["kind"], renamed["headline"]) == ("rename", "1 track will go to the new folder name")


def test_change_folders_say_their_delta_and_whether_it_is_a_change_to_show():
    c = change([OLD[0], Row("Powertrance", OLD[1].link, False)])  # Powertrance is switched off by this edit
    assert c["kind"] == "switch_off"
    # the engine counts a folder by the playlists that are on: the off folder "loses" all of its songs, its files stay
    assert {f["folder"]: (f["delta"], f["shown"]) for f in c["folders"]} == {
        "Hard_Bounce": (0, False), "Powertrance": (-2, False)}
    moved = change([OLD[1], OLD[0]])
    assert [(f["folder"], f["delta"], f["shown"]) for f in moved["folders"]] == [
        ("Powertrance", 2, True), ("Hard_Bounce", -2, True)]
    assert views.change_folders([{"folder": "A", "before": 3, "after": 3}], []) == [
        {"folder": "A", "before": 3, "after": 3, "delta": 0, "shown": False}]
    # a folder name compares by `fold`: NFD against NFC is the same folder
    nfd = unicodedata.normalize("NFD", "Café")
    assert views.change_folders([{"folder": "Café", "before": 2, "after": 0}],
                                [{"folder": nfd, "link": "l", "enabled": False}])[0]["shown"] is False


def test_change_says_the_words_of_its_heads_and_the_folder_of_a_removed_playlist_is_shown():
    c = change([OLD[1], OLD[0]])
    assert c["folders_text"] == "2 folders change" and c["unknown_text"] is None and c["changed"] is None
    assert c["checklist_text"] == ". ".join(c["checklist"]) + "."
    assert change(list(OLD))["folders_text"] is None  # no folder changes
    gone = change([OLD[0]])  # Powertrance is removed from the list: its folder is in no line, and its count changes
    assert [(f["folder"], f["delta"], f["shown"]) for f in gone["folders"] if f["folder"] == "Powertrance"] == [
        ("Powertrance", -2, True)]
    unread = change(OLD + [Row("New", "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M")])
    assert unread["unknown"] and unread["unknown_text"] == " · ".join(unread["unknown"])
    kept = views.playlist_change(OLD, OLD, PL_TRACKS, PL_STATE, PL_FILES, TODAY, MONEY, library_dirs=DIRS,
                                 rename_offer=rename_offer, before={}, after={}, written=OLD[1])
    assert kept["changed"] == {"folder": "Powertrance", "link": OLD[1].link, "enabled": True}


def test_the_page_counts_its_overlaps_and_says_what_they_are_and_a_row_says_its_off_line():
    loaded = Loaded(OLD, "v1", None)
    page = views.playlists(loaded, PL_TRACKS, {}, PL_STATE)
    assert page["overlap_count"] == len(page["overlaps"]) and page["overlap_count"] > 0
    assert page["overlap_unit"] == ("track" if page["overlap_count"] == 1 else "tracks")
    assert page["overlap_text"] == "in several playlists, downloaded once"
    assert {r["off_text"] for r in page["rows"]} == {"switched off · files stay"}
    alone = views.playlists(Loaded([OLD[0]], "v1", None), PL_TRACKS, {}, PL_STATE)
    assert (alone["overlap_count"], alone["overlap_unit"], alone["overlap_text"]) == (0, "tracks", "in several playlists")


def test_the_page_says_how_many_playlists_it_lists_and_the_badge_waits_for_a_playlist():
    assert views.playlists(Loaded(OLD, "v1", None), PL_TRACKS, {}, PL_STATE)["rows_text"] == f"{len(OLD)} playlists"
    assert views.playlists(Loaded([OLD[0]], "v1", None), PL_TRACKS, {}, PL_STATE)["rows_text"] == "1 playlist"
    # files out of place with no playlist left: nothing to tidy into, so no badge
    away = {**PL_STATE, "tracks": {**PL_STATE["tracks"], "a": {**PL_STATE["tracks"]["a"], "folder": "Powertrance"}}}
    assert views.playlists(Loaded(OLD, "v1", None), PL_TRACKS, {}, away)["tidy"]["waiting"] == 1
    none = views.playlists(Loaded([], "", None), {}, {}, away)
    assert (none["rows_text"], none["tidy"]["waiting"]) == ("0 playlists", 0)


def test_an_added_playlist_says_its_found_line_its_read_line_and_what_it_says_switched_off():
    info = {"name": "x", "owner_name": "Example Curator", "yours": False, "collaborative": False, "readable": True,
            "image_url": None, "track_count": None, "hint": "h"}
    added = views.added_playlist({"playlist_id": pf.LIKED_MUSIC_REF, "service": "youtube_music",
                                  "service_name": "YouTube Music", "link": "l", "info": info, "tracks": 12,
                                  "readable": True, "suggested_folder": "X", "hint": None})
    assert added["found_text"] == "YouTube Music · Example Curator · 12 tracks"  # no count of its own: the read found 12
    assert added["read_text"] == "Discjockey reads it through your YouTube login"
    assert added["off_text"] == "switched off · files stay" and added["info_tone"] == "muted"


def test_change_routes_group_the_reroutes_biggest_first_and_say_how_many_move():
    rr = lambda i, frm, to: {"track_id": i, "from": frm, "to": to}  # noqa: E731
    routes = views.move_routes([rr("a", "H", "P"), rr("b", "H", "S"), rr("c", "B", "S"), rr("d", "H", "S"),
                                rr("e", "B", "P")])
    assert [(r["from"], r["to"], [t["track_id"] for t in r["tracks"]]) for r in routes] == [
        ("H", "S", ["b", "d"]), ("H", "P", ["a"]), ("B", "S", ["c"]), ("B", "P", ["e"])]  # ties keep the order they came
    assert views.move_routes([]) == []
    tracks = {ID1: [t("a"), t("n1"), t("n2")], ID2: [t("n1"), t("n2"), t("d")]}
    c = change([OLD[1], OLD[0]], tracks)
    assert [(r["from"], r["to"], len(r["tracks"])) for r in c["routes"]] == [("Hard_Bounce", "Powertrance", 2)]
    assert c["reroutes_text"] == "2 tracks move"
    assert change([OLD[1], OLD[0]], {ID1: [t("a"), t("n1")], ID2: [t("n1"), t("d")]})["reroutes_text"] == "1 track moves"
    none = change(list(OLD))
    assert none["routes"] == [] and none["reroutes_text"] is None


@pytest.mark.parametrize("why", sorted(set(tidy.OFFER_SKIP) - {"no_folder"}))
def test_change_renames_all_shown(why):
    # every refusal code of a rename offer that can reach the answer (`no_folder` is left out: nothing to rename) has
    # words, so each sent offer is offered or says why not
    c = call_change([Row("Old", OLD[1].link)], [Row("New", OLD[1].link)], {ID2: [t("a")]}, PL_STATE, PL_FILES, TODAY,
                    MONEY, rename_offer=lambda *a, **kw: why)
    assert [(r["offered"], bool(r["why_not"])) for r in c["renames"]] == [(False, True)]


def test_a_rename_offer_the_save_question_cannot_show_is_not_sent():
    c = call_change([Row("Old", OLD[1].link)], [Row("New", OLD[1].link)], {ID2: [t("a")]}, PL_STATE, PL_FILES, TODAY,
                    MONEY, rename_offer=lambda *a, **kw: "no_folder")
    assert c["renames"] == []


def test_change_headline_for_one_track():
    c = change([OLD[1], OLD[0]], {ID1: [t("a"), t("b"), t("c")], ID2: [t("c"), t("d")]})
    assert c["kind"] == "moves" and c["headline"] == "1 file would sit in a different folder"


def test_limits_tell_the_time_of_the_last_download():
    s = state()
    assert views.limits("qobuz", s, Settings(60), None, TODAY)["usage"]["last_download"] is None
    s["qobuz_usage"]["last_download"] = "2026-10-20T21:47:03"
    assert views.limits("qobuz", s, Settings(60), None, TODAY)["usage"]["last_download"] == "2026-10-20T21:47:03"


def test_rename_headline_for_one_file():
    c = change([Row("Hard Bounce", OLD[0].link), OLD[1]], {ID1: [t("a")], ID2: [t("c"), t("d")]})
    assert (c["kind"], c["headline"]) == ("rename", "1 file would sit in a different folder")


YT = Settings(accounts={"youtube": Account("chrome", 30)})
BOTH = Settings(accounts={"youtube": Account("chrome", 30), "soundcloud": Account("firefox", 60)})


def test_a_free_youtube_login_has_no_limit_card_but_still_reads_no_premium():
    free = {"ok": False, "problem": "no_premium", "kbps": 129, "at": "2026-10-20T09:00:00"}
    s = Settings(accounts={"youtube": Account("chrome", 30, last_check=free)})
    assert views.services_of(s) == ["qobuz"]
    assert [c["set_up"] for c in views.limit_cards({"tracks": {}}, s, TODAY)] == [True, False, False]
    assert views.downloads({"tracks": {}}, s, True, {}, TODAY)["youtube"]["state"] == "no_premium"


def test_services_of():
    assert views.services_of(Settings()) == ["qobuz"]
    assert views.services_of(BOTH) == ["qobuz", "youtube", "soundcloud"]
    assert views.services_of(Settings(qobuz_skipped=True, accounts=YT.accounts)) == ["youtube"]


def test_qobuz_only_estimate_is_unchanged():
    s = state()
    s["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": 50}
    m = views.moneys(s, Settings(), TODAY)
    assert views.gate(m) == {"remaining": 10, "limit": 60}
    e = views.estimate([a("acquire", f"n{i}") for i in range(12)], views.gate(m), views.split(12, m))
    assert (e["qobuz_left"], e["qobuz_uses"], e["left"], e["limit"]) == (10, 10, 10, 60)
    assert e["accounts"] == [{"service": "qobuz", "name": "Qobuz", "uses": 10, "left": 10, "limit": 60,
                              "about": False}]


def test_with_qobuz_the_accounts_only_catch_what_qobuz_lacks():
    s = state()
    s["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": 50}
    m = views.moneys(s, BOTH, TODAY)
    assert views.gate(m) == {"remaining": 10, "limit": 60}
    youtube = views.split(12, m)[1]
    assert youtube == {"service": "youtube", "name": "YouTube Premium", "uses": None, "left": 40, "limit": 30,
                       "about": True}  # 30 + 10 carried over from a quiet yesterday


def test_without_qobuz_the_accounts_fill_up_in_order():
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-19": 30, "2026-10-20": 26}, "signals": []}
    settings = Settings(qobuz_skipped=True, accounts=BOTH.accounts)
    m = views.moneys(s, settings, TODAY)
    assert views.gate(m) == {"remaining": 4 + 80, "limit": 90}
    assert [(x["service"], x["uses"], x["about"]) for x in views.split(10, m)] == [("youtube", 4, True),
                                                                                    ("soundcloud", 6, True)]


def test_the_estimate_table_agrees_with_split_for_every_count():
    qobuz_low = state()
    qobuz_low["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": 50}
    yt_low = state()
    yt_low["youtube_usage"] = {"days": {"2026-10-19": 30, "2026-10-20": 26}, "signals": []}
    cases = [(qobuz_low, Settings()), (qobuz_low, BOTH),  # Qobuz first, the accounts behind it
             (yt_low, Settings(qobuz_skipped=True, accounts=BOTH.accounts)),  # the accounts fill up in order
             (state(), Settings(qobuz_skipped=True))]  # no limit at all
    for st, settings in cases:
        m = views.moneys(st, settings, TODAY)
        for needed in (0, 3, 12, 120):
            est = views.sync_estimate([a("acquire", f"n{i}") for i in range(needed)], m)
            most = est["qobuz_uses"]
            for count in range(most + 1):  # every subset the page can tick
                for row, want in zip(est["accounts"], views.split(count, m)):
                    table = row["uses_by_downloads"]
                    assert (table is None) == (want["uses"] is None)
                    assert table is None or len(table) == most + 1
                    assert (None if table is None else table[count]) == want["uses"], (row["service"], count)
            for row, whole in zip(est["accounts"], views.split(needed, m)):  # the whole plan is the last entry
                assert row["uses"] == whole["uses"]
                assert row["uses_by_downloads"] is None or row["uses_by_downloads"][-1] == row["uses"]


def test_no_limit_without_any_account():
    m = views.moneys(state(), Settings(qobuz_skipped=True), TODAY)
    assert m == {} and views.gate(m) is None
    e = views.estimate([a("acquire", f"n{i}") for i in range(5)], None)
    assert (e["left"], e["qobuz_uses"], e["duration_min"]) == (None, 5, 5)
    read = read_with([a("acquire", f"t{i}", "new") for i in range(12)])
    assert views.still_to_load(read.prep, None, state()) == {"count": 12, "days": 1, "fits_today": True}


def test_limit_cards():
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-19": 30, "2026-10-20": 3}, "signals": [
        {"time": "2026-10-20T10:00:00", "kind": "bot_check", "message": "x"},
        {"time": "2026-10-20T10:01:00", "kind": "auto_stop", "message": "y"}]}
    cards = views.limit_cards(s, YT, TODAY)
    assert [c["service"] for c in cards] == ["qobuz", "youtube", "soundcloud"]
    assert cards[1] == {"service": "youtube", "name": "YouTube Premium", "set_up": True, "used": 3, "allowance": 30,
                        "warnings": 2, "new_warnings": 2, "paused": True,
                        "status": {"tone": "problem", "text": "Paused today"}}
    assert cards[2]["set_up"] is False and cards[2]["status"] is None


def test_a_card_is_paused_by_the_stored_streak_until_the_next_sync_starts():
    s = state()
    s["qobuz_usage"] = {"days": {}, "signals": [{"time": "2026-10-19T10:00:00", "kind": "auto_stop", "message": "x"}],
                        "streak": {"failures_in_a_row": 3, "download_failed_in_row": False, "stopped": True}}
    assert views.limit_cards(s, YT, TODAY)[0]["paused"] is True  # yesterday's signal, today still paused
    s["qobuz_usage"]["streak"] = None  # a sync started and cleared it
    s["qobuz_usage"]["signals"].append({"time": "2026-10-20T08:00:00", "kind": "auto_stop", "message": "y"})
    assert views.limit_cards(s, YT, TODAY)[0]["paused"] is False  # Qobuz: the streak only


def test_an_account_card_is_also_paused_on_the_day_of_its_auto_stop_signal():
    s = state()
    s["youtube_usage"] = {"days": {}, "signals": [{"time": "2026-10-20T10:01:00", "kind": "auto_stop", "message": "y"}]}
    assert views.limit_cards(s, YT, TODAY)[1]["paused"] is True  # no streak: the signal of today still counts
    s["youtube_usage"]["signals"][0]["time"] = "2026-10-19T10:01:00"
    assert views.limit_cards(s, YT, TODAY)[1]["paused"] is False
    s["youtube_usage"]["streak"] = {"failures_in_a_row": 3, "download_failed_in_row": False, "stopped": True}
    assert views.limit_cards(s, YT, TODAY)[1]["paused"] is True


def test_limits_for_youtube_use_its_own_zones_signals_and_numbers():
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-19": 30, "2026-10-20": 3}, "signals": [
        {"time": "2026-10-20T10:00:00", "kind": "premium_missing", "message": "x"}]}
    read = read_with([a("acquire", f"t{i}", "new") for i in range(12)], s)
    u = views.limits("youtube", s, YT, read.prep, TODAY)["usage"]
    assert (u["service"], u["name"], u["behind"]) == ("youtube", "YouTube Premium", "Qobuz")
    assert u["setting"]["recommended"] == 30 and u["setting"]["zones"][1] == {
        "name": "normal", "from": 21, "to": 30, "tone": "good", "range_text": "21–30"}
    assert u["signal_summary"] == {"cookies_unreadable": 0, "bot_check": 0, "rate_limited": 0, "refused": 0,
                                   "premium_missing": 1, "download_rejected": 0, "auto_stop": 0}
    assert views.limits("soundcloud", s, YT, read.prep, TODAY)["usage"] is None


def test_limits_what_if_for_an_account():
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-19": 45, "2026-10-20": 3}, "signals": []}  # no carry-over at 45
    settings = Settings(qobuz_skipped=True, accounts=YT.accounts)
    read = read_with([a("acquire", f"t{i}", "new") for i in range(50)], s)
    w = views.limits_what_if("youtube", 45, 0, s, settings, read.prep, TODAY)
    assert (w["assessment"]["level"], w["assessment"]["label"]) == (3, "faster")
    assert (w["allowance_today"], w["remaining_today"], w["days_to_load"]) == (45, 42, 2)


def test_limits_what_if_reads_the_plan_once_and_the_saved_limit_is_its_own_comparison(monkeypatch):
    """The slider asks every 150 ms: the downloads left do not depend on the limit, so the plan is read once, and the
    saved limit (what `limits` asks about) needs no second set of numbers."""
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-19": 45, "2026-10-20": 3}, "signals": []}
    settings = Settings(qobuz_skipped=True, accounts=YT.accounts)
    read = read_with([a("acquire", f"t{i}", "new") for i in range(50)], s)
    reads, numbers = [], []
    real_rest, real_numbers = views._acquisitions, views._what_if_numbers
    monkeypatch.setattr(views, "_acquisitions", lambda *args: reads.append(1) or real_rest(*args))
    monkeypatch.setattr(views, "_what_if_numbers", lambda *args: numbers.append(1) or real_numbers(*args))
    saved = settings.limit_of("youtube")
    same = views.limits_what_if("youtube", saved, settings.extra_of("youtube", TODAY), s, settings, read.prep, TODAY)
    assert (len(reads), len(numbers)) == (1, 1)
    assert same["days_compare"]["was_text"] is None and same["run_compare"]["was_text"] is None
    views.limits_what_if("youtube", saved + 10, 0, s, settings, read.prep, TODAY)
    assert (len(reads), len(numbers)) == (2, 3)


def test_limits_page_fields():
    """The words and facts the Download limits page shows, said once (phase 6, V6.9)."""
    # a paused account behind Qobuz: its auto-stop signal of today
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-19": 30, "2026-10-20": 3}, "last_download": "2026-10-20T21:47:03", "signals": [
        {"time": "2026-10-20T10:00:00", "kind": "bot_check", "message": "x"},
        {"time": "2026-10-20T10:01:00", "kind": "auto_stop", "message": "y"}]}
    read = read_with([a("acquire", f"t{i}", "new") for i in range(12)], s)
    page = views.limits("youtube", s, YT, read.prep, TODAY)
    u = page["usage"]
    assert (page["any_set_up"], page["default_service"], "name" in page) == (True, "qobuz", False)  # the card's name is the page's
    assert u["name"] == "YouTube Premium"
    assert page["cards"][1]["status"] == {"tone": "problem", "text": "Paused today"}
    assert (u["paused"], u["left_today"], u["signals_tone"], u["signals_seen_tone"]) == (True, 0, "problem", "problem")
    assert (u["any_new"], u["warning_kinds"]) == (True, 2)
    rows = {r["kind"]: r for r in u["signals_by_kind"]}
    assert [r["kind"] for r in u["signals_by_kind"]][:2] == ["auto_stop", "bot_check"]  # newest first
    assert rows["auto_stop"]["tone"] == "problem" and rows["bot_check"]["tone"] == "warn"
    assert rows["auto_stop"]["latest_text"] == "20 Oct 10:01 · y" and rows["auto_stop"]["clears_text"] == "clears in 14 days"
    assert rows["refused"] == {"kind": "refused", "ok": True, "title": "No refused requests", "count": 0,
                               "latest_text": None, "new": False, "clears_in": None, "clears_text": None, "tone": "good"}
    assert u["watched_text"].startswith("Browser login always readable · No “not a bot” checks") and u["watched_text"].endswith(".")
    assert u["last_download_text"] == "last download 21:47" and u["today_text"] == "30 a day"
    # behind Qobuz: the count and the days are Qobuz's
    assert u["behind"] == "Qobuz" and u["backlog"] == {"count": None, "unit_text": "", "line_text": "Qobuz sets the pace",
                                                        "done": False}
    assert u["what_if"]["days_compare"] is None and u["what_if"]["days_to_load_text"] == "set by Qobuz"
    # the days: `today` only on the last one, its words and zone
    assert [d["today"] for d in u["days"]] == [False] * 13 + [True]
    assert (u["days"][-1]["label_text"], u["days"][-2]["label_text"], u["days"][-2]["zone"], u["days"][-2]["tone"]) == (
        "today", "19", "normal", "good")
    assert u["days"][-2]["tooltip_text"] == "19 Oct · 30 downloads · normal"
    assert (u["days"][0]["zone"], u["days"][0]["tooltip_text"]) == ("careful", "7 Oct · 0 downloads")
    assert (u["days_used"], u["days_used_text"]) == (33, "33 downloads")
    # two new pace signs above the careful top (20): a tie of one each, so not the auto-stop names it
    assert u["suggestion"] == {"limit": 20, "text": "YouTube Premium asked once whether you're a bot this week.",
                               "tone": "problem"}
    # a service that is not set up: no usage, but the page still says whose it is
    off = views.limits("soundcloud", s, YT, read.prep, TODAY)
    assert off["usage"] is None and "name" not in off and off["any_set_up"] is True
    assert views.limits("qobuz", s, Settings(qobuz_skipped=True), read.prep, TODAY)["default_service"] == "qobuz"
    nothing = views.limits("youtube", s, Settings(qobuz_skipped=True), read.prep, TODAY)
    assert (nothing["any_set_up"], nothing["usage"], nothing["cards"][0]["status"]) == (False, None, None)
    # Qobuz with a saved extra of 15: the strip keeps it, and the saved what-if compares with itself
    q = state()
    q["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": 37}
    big = read_with([a("acquire", f"t{i}", "new") for i in range(250)], q)
    qu = views.limits("qobuz", q, Settings(60, "2026-10-20", 15), big.prep, TODAY)["usage"]
    assert [o["amount"] for o in qu["setting"]["extra_options"]] == [0, 5, 10, 15, 20, 40]
    assert [o["label"] for o in qu["setting"]["extra_options"]][:2] == ["None", "+5"]
    assert qu["what_if"]["days_compare"]["was_text"] is None and qu["what_if"]["days_compare"]["better"] is False
    assert qu["what_if"]["run_compare"]["was_text"] is None
    assert qu["backlog"]["count"] == 250 and qu["backlog"]["unit_text"] == "tracks" and qu["backlog"]["done"] is False
    assert qu["backlog"]["line_text"] == "about 5 days at 60 a day"
    assert qu["today_text"] == "60 + 15 extra"
    assert qu["left_today"] == qu["today"]["remaining"] and qu["paused"] is False
    # another limit is compared with the saved one
    w = views.limits_what_if("qobuz", 90, 0, q, Settings(60, "2026-10-20", 15), big.prep, TODAY)
    assert w["days_compare"]["unit_text"] == "days" and w["days_compare"]["better"] is True
    assert w["days_compare"]["was_text"].startswith("instead of ")
    assert w["run_compare"]["better"] is False and w["run_compare"]["was_text"].startswith("instead of ~")
    assert w["days_to_load_text"] is None


def test_the_suggestion_names_the_most_frequent_pace_sign():
    s = state()
    s["qobuz_usage"]["signals"] = [{"time": "2026-10-20T10:00:00", "kind": "auto_stop", "message": "x"},
                                   {"time": "2026-10-20T10:01:00", "kind": "download_rejected", "message": "y"},
                                   {"time": "2026-10-20T10:02:00", "kind": "download_rejected", "message": "z"}]
    read = read_with([], s)
    u = views.limits("qobuz", s, Settings(60), read.prep, TODAY)["usage"]
    assert u["suggestion"] == {"limit": 40, "text": "Qobuz refused 2 downloads this week.", "tone": "warn"}


def test_sidebar_warning_dot():
    on, off = views.sidebar(state(), [], 0, warnings=True), views.sidebar(state(), [], 0)
    assert (on["limits_warning"], off["limits_warning"]) == (True, False)
    assert (on["limits_warning_text"], off["limits_warning_text"]) == (words.limits_signal(True), None)
    assert off["todo_text"] is None


def test_the_upgrade_block_says_waiting_first_and_keeps_the_refusal_on_the_record():
    refused = {"reason": "cloud", "message": "In Cloud Library Sync.", "at": "2026-11-08T21:00:00"}
    up = {**UPGRADE, "auto_waits": "2026-11-09T10:00:00", "auto_refused": refused}
    song = e("not_lossless", path="Library/A/x.aiff", upgrade=up)
    waiting = views.upgrade_block(up, None, "t1", song)
    assert (waiting["auto_waits"], waiting["auto_refused"]) == (True, None)
    for off in (views.upgrade_block(up, None, "t1", song, auto_on=False),           # the switch is off
                views.upgrade_block(up, None, "t1", song, present="away")):         # Same track can't run now
        assert (off["auto_waits"], off["auto_refused"]) == (False, refused)
    assert up["auto_refused"] == refused                                              # the record is untouched


def test_upgrade_block_of_a_256_kbps_version():
    up = {**UPGRADE, "source": "youtube_music", "source_format": "aac", "status": "not_lossless", "kbps": 256,
          "cutoff_hz": 20000}
    b = views.upgrade_block(up, None, "t1", {"path": "Library/A/not_lossless/x.aiff"})
    assert b["what"] == "256 kbps version" and "256 kbps" in b["quality_line"]
    assert views.upgrade_block(UPGRADE, None, "t1", {"path": "x.aiff"})["what"] == "lossless version"


def test_warning_signs_say_whether_they_are_new_and_when_they_clear():
    s = state()
    s["qobuz_usage"]["signals"] = [
        {"time": "2026-10-07T09:00:00", "kind": "search_failed", "message": "oldest still shown"},
        {"time": "2026-10-19T22:00:00", "kind": "download_rejected", "message": "seen"},
        {"time": "2026-10-20T10:00:00", "kind": "preview_only", "message": "after Got it"}]
    seen = replace(Settings(60), warnings_seen={"qobuz": "2026-10-19T23:00:00"})
    read = read_with([], s)
    sig = views.limits("qobuz", s, seen, read.prep, TODAY)["usage"]["signals"]
    assert [(x["message"], x["new"], x["clears_in"]) for x in sig] == [
        ("oldest still shown", False, 1), ("seen", False, 13), ("after Got it", True, 14)]
    card = views.limit_cards(s, seen, TODAY)[0]
    assert (card["warnings"], card["new_warnings"]) == (3, 1)
    assert views.limit_cards(s, Settings(60), TODAY)[0]["new_warnings"] == 3  # never marked: all new


# --- downloads (Settings and Setup: the source ladder, spec settings-setup §6.4) ---

FAILED = {"ok": False, "problem": "no_premium", "kbps": 160, "at": "2026-10-20T09:00:00"}


def test_downloads_counts_the_library_by_rung():
    s = state(a=e(source="qobuz"),
              b=e("not_lossless", source="youtube_music", source_kbps=256),
              c=e("not_lossless", source="youtube", source_kbps=130),
              d=e("not_lossless", source="soundcloud", source_kbps=None),
              f=e(source="soundcloud", source_kbps=None),  # an artist's lossless original: not a free stream
              g=e(source="qobuz", in_playlists=False),
              h=e("not_lossless", source="youtube", source_kbps=130, hidden=True))
    d = views.downloads(s, Settings(), True, {}, TODAY)
    assert d["library"] == {"lossless": 2, "account": 1, "free": 2, "total": 5}
    assert (d["qobuz"]["state"], d["qobuz"]["last_check"], d["qobuz"]["tracks"]) == ("on", None, 1)
    yt = d["youtube"]
    assert (yt["state"], yt["browser"], yt["browser_name"], yt["profile"], yt["profile_name"], yt["last_check"],
            yt["tracks"]) == ("off", None, None, None, None, None, 1)
    assert d["qobuz"]["share"] == 1 / 5 and d["qobuz"]["gain_text"] == "1 of your tracks came from Qobuz."
    assert yt["gain_text"] == "2 of your tracks came from free streams at about 130 kbps."


def test_downloads_carries_the_words_of_each_source_and_the_ladder():
    yt = Account("chrome", 30, profile="Profile 2", last_check={"ok": True, "problem": None, "kbps": 256,
                                                                "at": "2026-10-20T09:00:00"})
    d = views.downloads(state(), Settings(accounts={"youtube": yt}), True, {"youtube": "DJ"}, TODAY)
    assert d["youtube"]["row_text"] == "via Chrome (DJ) · 256 kbps · checked today"
    assert (d["youtube"]["tone"], d["youtube"]["card_tone"], d["youtube"]["works"], d["youtube"]["download_account"]) == (
        "good", "good", True, True)
    assert d["youtube"]["sign_out_confirm"]["title"] == "Sign out of YouTube Premium?"
    assert d["soundcloud"]["row_text"] == "not set up · about 256 kbps instead of 130"
    assert d["soundcloud"]["download_account"] is False and d["qobuz"]["name"] == "Qobuz"
    assert [r["rung"] for r in d["ladder"]] == ["qobuz", "own", "premium", "free"]
    assert [r["lit"] for r in d["ladder"]] == [True, True, True, True]
    assert d["ladder"][2]["text"] == "through YouTube Premium"
    assert d["ladder_text"] == "Songs Qobuz doesn't have come in at about 256 kbps through YouTube Premium."


def test_a_non_qobuz_source_carries_its_plan_and_the_two_stream_qualities_once():
    d = views.downloads(state(), Settings(), True, {}, TODAY)
    assert [(d[s]["plan_text"], d[s]["gain_with_kbps"], d[s]["gain_without_kbps"], d[s]["gain_without_share"])
            for s in ("youtube", "soundcloud")] == [("Premium", 256, 130, 51), ("Go+", 256, 130, 51)]
    assert "plan_text" not in d["qobuz"]


def test_downloads_keychain_text_follows_the_saved_checks():
    """The hint is built at every `downloads`, so it is as current as the saved check (the panel's offers are copies)."""
    checked = Account("chrome", 30, last_check={"ok": True, "problem": None, "kbps": 256, "at": "2026-10-20T09:00:00"})
    assert set(views.downloads(state(), Settings(), True, {}, TODAY)["keychain_text"]) == {"chrome", "brave", "edge"}
    d = views.downloads(state(), Settings(accounts={"soundcloud": checked}), True, {}, TODAY)
    assert set(d["keychain_text"]) == {"brave", "edge"}  # a check of either account's login in Chrome counts


def test_the_ladder_follows_the_download_accounts_not_the_login_state():
    """A YouTube login kept only for Liked music is no download account: its chip is `off` and it lights nothing, also
    when its login says `on` (the engine's rule, `Settings.download_accounts`)."""
    liked = Account("chrome", 30, liked_only=True)
    d = views.downloads(state(), Settings(accounts={"youtube": liked}), True, {}, TODAY)
    assert d["youtube"]["state"] == "on" and d["youtube"]["download_account"] is False
    premium = d["ladder"][2]
    assert premium["lit"] is False and premium["text"] == "needs YouTube Premium or SoundCloud Go+"
    assert premium["chips"][0]["state"] == "off" and premium["chips"][0]["tone"] == "none"
    assert premium["chips"][0]["label_text"] == "YouTube Premium: not set up"


def test_downloads_reads_nothing_from_the_library_database():
    """`doctor` reads `downloads` without records: an empty state gives zero counts and still every field."""
    d = views.downloads({"tracks": {}}, Settings(), True, {}, TODAY)
    assert d["library"]["total"] == 0 and d["qobuz"]["share"] is None
    assert d["qobuz"]["share_text"] == "lossless from Qobuz · 16-bit AIFF"


def test_downloads_states_from_settings_and_checks():
    yt = Account("chrome", 30, profile="Profile 2", last_check=FAILED)
    sc = Account("firefox", 60, last_check={**FAILED, "problem": "not_logged_in"})
    d = views.downloads(state(), Settings(qobuz_skipped=True, accounts={"youtube": yt, "soundcloud": sc}), False,
                        {"youtube": "DJ"}, TODAY)
    assert d["qobuz"]["state"] == "skipped"
    assert d["youtube"]["state"] == "no_premium" and d["youtube"]["profile_name"] == "DJ"
    assert d["youtube"]["browser_name"] == "Chrome" and d["youtube"]["last_check"] == FAILED
    assert d["soundcloud"]["state"] == "off"  # its last check found no login
    unreadable = Account("safari", 30, last_check={**FAILED, "problem": "cookies_unreadable"})
    assert views.downloads(state(), Settings(accounts={"youtube": unreadable}), True, {},
                           TODAY)["youtube"]["state"] == "unreadable"


def test_downloads_qobuz_off_when_not_signed_in_or_rejected():
    assert views.downloads(state(), Settings(), False, {}, TODAY)["qobuz"]["state"] == "off"
    rejected = Settings(qobuz_last_check={"ok": False, "problem": "login_failed", "kbps": None, "at": "2026-10-19T09:00:00"})
    assert views.downloads(state(), rejected, True, {}, TODAY)["qobuz"]["state"] == "off"


def test_downloads_paused_and_used_up():
    s = state()
    s["youtube_usage"] = {"days": {"2026-10-20": 3}, "signals": [
        {"time": "2026-10-20T10:01:00", "kind": "auto_stop", "message": "y"}]}
    s["soundcloud_usage"] = {"days": {"2026-10-20": 500}, "signals": []}  # past any carry-over
    d = views.downloads(s, BOTH, True, {}, TODAY)
    assert d["youtube"]["state"] == "paused" and d["soundcloud"]["state"] == "used_up"
    assert d["qobuz"]["state"] == "on"


# --- tidy-up words (plan library stage 2, I5, I6) ---

def test_folder_of():
    assert views.folder_of("Library/F/x.aiff") == "F"
    assert views.folder_of("Library/x.aiff") == ""
    assert views.folder_of("Library/F/not_lossless/x.aiff") == "F/not_lossless"


@pytest.mark.parametrize("reason, detail, kw, text", [
    ("offline", None, {}, "Offline, skipped"),
    ("not_found", None, {}, "Not where Discjockey last saw it"),
    ("name_taken", None, {"to": "Powertrance"}, "A file with this name is already in Powertrance"),
    ("name_taken", None, {"to": ""}, "A file with this name is already in Library"),
    ("changed", None, {}, "Changed since the list was shown"),
    ("failed", "the drive is full", {}, "Couldn't move it: the drive is full"),
    ("stopped", None, {}, "Not moved: the moves were stopped first"),
    ("moved_on", None, {}, "Moved or changed since"),
    ("moved_on", None, {"old": "Old", "new": "New"}, "The folder New isn't there any more"),
    ("place_taken", None, {}, "Another file is in its old place now"),
    ("place_taken", "folder_there", {"old": "Old", "new": "New"}, "A folder called Old is in your Library again."),
    ("place_taken", "name_used", {"old": "Old", "new": "New"}, "Another playlist is called Old now."),
    ("place_taken", None, {"old": "Old", "new": "New"}, "A folder or another playlist is called Old now."),
    ("playlist_renamed", None, {"old": "Old", "new": "New"}, "The playlist isn't called New any more"),
    ("name_taken", "folder_taken", {"to": "New", "frm": "Old"}, "A folder called New is already in your Library."),
    ("changed", "folder_in_use", {"to": "New", "frm": "Old"}, "Old is still the folder of another playlist."),
    ("not_found", "no_folder", {"to": "New", "frm": "Old"}, "Not where Discjockey last saw it"),
])
def test_skip_text(reason, detail, kw, text):
    assert views.skip_text(reason, detail, **{"to": "X", **kw}) == text


def tidy_state():
    return state(
        a=e(title="A", path="Library/Old/a.aiff", file_id=1, placed_by="app", folder="New"),
        b=e(title="B", path="Library/Old/b.aiff", file_id=2, placed_by="user", folder="New"),
        c=e(title="C", path="Library/Old/c.aiff", file_id=3, placed_by="import", folder="New"),
        d=e(title="D", path="Library/Old/d.aiff", file_id=4, placed_by="app", folder="New", online=False))


def tidy_of(st):
    st["files"] = [x["path"] for x in st["tracks"].values()]
    return views.tidy_preview(tidy_rows(st), st)


def test_tidy_preview_ticks_follow_placed_by_and_yours_is_marked():
    p = tidy_of(tidy_state())
    by = {r["track_id"]: r for r in p["rows"]}
    assert [(k, r["ticked"], r["yours"]) for k, r in by.items()] == [
        ("a", True, False), ("b", False, True), ("c", False, True), ("d", False, False)]
    assert (by["a"]["file_id"], by["a"]["from"], by["a"]["to"], by["a"]["from_path"], by["a"]["by_rename"]) == (
        1, "Old", "New", "Library/Old/a.aiff", None)
    assert by["a"]["skip"] is None and by["a"]["title"] == "A"
    assert by["d"]["skip"] == {"reason": "offline", "text": "Offline, skipped"}
    assert p["ticked"] == 1 and p["empty"] is False and p["empty_text"] is None
    assert [r["group"] for r in p["rows"]] == ["main", "yours", "yours", "skipped"]  # skip first, then yours
    assert p["tickable"] == 3 and p["count_text"] == "1 file moves from Old to New."  # only the default-ticked row
    assert p["rekordbox"] == ["rekordbox may show the moved tracks as missing.",
                              "Its Relocate finds them again by file name: Discjockey never renames them."]
    assert p["undo_note"] == "You can undo this afterwards."
    assert p["yours"] == {"count": 2, "movable": 2, "mark": "You put this here", "header": "You put these here",
                          "control": "Put these in playlist order too"}


def test_tidy_preview_empty_and_only_yours():
    nothing = views.tidy_preview([], state())
    assert (nothing["empty"], nothing["empty_text"]) == (True, "Every file is where the playlist order puts it.")
    assert (nothing["tickable"], nothing["count_text"]) == (0, None)
    assert views.tidy_preview([], state())["yours"] is None
    st = tidy_state()
    del st["tracks"]["a"]
    del st["tracks"]["d"]
    p = tidy_of(st)
    assert p["ticked"] == 0
    assert p["empty"] is True and p["count_text"] is None  # the button stays usable: yours rows are still tickable
    assert p["empty_text"] == "2 files are where you put them, not where the playlist order puts them."
    del st["tracks"]["c"]
    assert tidy_of(st)["empty_text"] == "1 file is where you put it, not where the playlist order puts it."


def test_tidy_preview_with_only_rows_that_cannot_move_has_no_empty_text():
    st = tidy_state()
    for k in "abc":
        del st["tracks"][k]
    p = tidy_of(st)
    assert p["ticked"] == 0 and p["empty"] is False and p["empty_text"] is None
    assert p["rows"][0]["skip"]["reason"] == "offline" and (p["rows"][0]["group"], p["tickable"]) == ("skipped", 0)


def test_tidy_preview_with_a_selection_lists_only_the_chosen_rows_and_their_plan_items():
    st = tidy_state()
    st["files"] = [x["path"] for x in st["tracks"].values()]
    rows = tidy_rows(st)
    p = views.tidy_preview(rows, st, None, {2, 1})
    assert [r["track_id"] for r in p["rows"]] == ["a", "b"] and p["ticked"] == 1  # preview order, ticked of the chosen
    assert p["items"] == [{"key": "file:1", "file_id": 1, "from_path": "Library/Old/a.aiff", "to": "New"},
                          {"key": "file:2", "file_id": 2, "from_path": "Library/Old/b.aiff", "to": "New"}]
    assert p["items"][0] == views.tidy_item(rows[0])
    whole = views.tidy_preview(rows, st)
    assert (p["empty_text"], p["yours"]) == (whole["empty_text"], whole["yours"]) and p["yours"]["count"] == 2  # of every row
    # a selection counts the chosen rows that can move, ticked or not; the whole preview those ticked by default
    assert (p["tickable"], p["count_text"]) == (2, "2 files move from Old to New.")
    assert whole["count_text"] == "1 file moves from Old to New."
    assert "items" not in whole and [r["key"] for r in whole["rows"]] == ["file:1", "file:2", "file:3", "file:4"]
    nothing = views.tidy_preview(rows, st, None, set())
    assert (nothing["rows"], nothing["items"], nothing["ticked"]) == ([], [], 0)


def test_skip_text_of_a_file_already_in_place():
    assert views.skip_text("in_place", None, to="B") == "Nothing to move: the playlist order doesn't put it anywhere else now"


def batch(id=1, by="tidy", moved=3, skipped=0, about=None, undoes=None, **kw):
    return BatchRow(id, "2026-10-24T10:00:00", "2026-10-24T10:00:05", by, about, undoes, moved, skipped,
                    kw.get("undoable", moved), kw.get("undone_by"))


LOG_DAY = date(2026, 10, 24)  # the day of `batch()`


def test_a_batch_that_nothing_can_undo_says_so_and_blocks_its_button():
    rows = [batch(2, "tidy", moved=2, undoable=0), batch(1, "tidy", moved=2, skipped=1, undoable=1)]
    out = views.move_batches(rows, 2, date(2026, 10, 25))
    assert [b["when_text"] for b in out["batches"]] == ["Yesterday 10:00"] * 2
    assert [(b["undo_text"], b["blocked"], b["blocked_text"]) for b in out["batches"]] == [
        ("Nothing left to undo", True, "Nothing left to undo"), ("2 files moved \u00b7 1 not moved", False, None)]


def test_batch_titles_and_summaries():
    rows = [batch(4, "undo", undoes=3), batch(3, "rename", about={"from": "Old", "to": "New"}, skipped=2),
            batch(2, "save", moved=1), batch(1, "tidy", moved=0)]
    out = views.move_batches(rows, 7, LOG_DAY)
    assert out["total"] == 7
    assert [b["title"] for b in out["batches"]] == ["Undo of: Renamed Old to New", "Renamed Old to New",
                                                    "Saved playlists", "Tidy-up"]
    assert [b["summary"] for b in out["batches"]] == ["3 files moved", "3 files moved \u00b7 2 not moved",
                                                       "1 file moved", "0 files moved"]
    assert out["batches"][0] == {"id": 4, "at": "2026-10-24T10:00:00", "when_text": "Today 10:00",
                                 "title": "Undo of: Renamed Old to New", "moved": 3, "skipped": 0, "undoable": 3,
                                 "undone_by": None, "summary": "3 files moved", "undo_text": "3 files moved",
                                 "blocked": False, "blocked_text": None}
    assert views.move_batches([batch(5, "undo", undoes=1)], 9, LOG_DAY)["batches"][0]["title"] == "Undo"  # older one not listed
    assert views.batch_title(batch(5, "undo", undoes=1), "Tidy-up") == "Undo of: Tidy-up"
    older = views.move_batches([batch(6, "undo", undoes=1), batch(5, "undo", undoes=4), batch(4, "save")], 9, LOG_DAY,
                               {1: "Tidy-up"})
    assert [b["title"] for b in older["batches"]] == ["Undo of: Tidy-up", "Undo of: Saved playlists",
                                                      "Saved playlists"]
    assert views.batch_title(batch(6, "rename")) == "Renamed a folder"


def move_row(id, kind="file", reason=None, detail=None, src="Library/A/x.aiff", dst="Library/B/x.aiff"):
    return MoveRow(id, 1, id, kind, None, "Artist - Song", src, dst, None, None, None, "skipped", reason, detail,
                   None, None)


def test_batch_result_headlines_and_skips():
    ok = views.batch_result(BatchResult(1, "tidy", 3, (), False), "Tidy-up")
    assert ok == {"batch_id": 1, "title": "Tidy-up", "moved": 3, "headline": "Moved 3 files.", "skipped": [],
                  "stopped": False, "undo_blocked_text": None}
    assert views.batch_result(BatchResult(None, "tidy", 0, (), False), "Tidy-up")["undo_blocked_text"] == "Nothing left to undo"
    assert views.batch_result(BatchResult(1, "tidy", 1, (), False), "Tidy-up")["headline"] == "Moved 1 file."
    back = views.batch_result(BatchResult(2, "undo", 2, (), False), "Undo of: Tidy-up")
    assert back["headline"] == "Moved 2 files back."
    assert views.batch_result(BatchResult(2, "undo", 1, (), False), "x")["headline"] == "Moved 1 file back."
    r = views.batch_result(BatchResult(3, "tidy", 1, (
        move_row(1, reason="failed", detail="the drive is full"),
        move_row(2, reason="name_taken", dst="Library/x.aiff")), True), "Tidy-up")
    assert r["headline"] == "Moved 1 file. 2 not moved:" and r["stopped"]
    assert r["skipped"] == [
        {"label": "Artist - Song", "from": "A", "to": "B", "reason": "failed",
         "tone": "problem", "text": "Couldn't move it: the drive is full"},
        {"label": "Artist - Song", "from": "A", "to": "", "reason": "name_taken", "tone": "warn",
         "text": "A file with this name is already in Library"}]


def test_batch_result_counts_the_moves_a_plan_left_out_after_the_batchs_own():
    own = move_row(1, reason="failed", detail="the drive is full")
    left = [views.tidy_left({"key": "file:7", "file_id": 7, "from_path": "Library/Old/a.aiff", "to": "New"}, "A - a")]
    r = views.batch_result(BatchResult(3, "tidy", 1, (own,), False), "Tidy-up", left)
    assert r["headline"] == "Moved 1 file. 2 not moved:"
    assert [(s["label"], s["reason"]) for s in r["skipped"]] == [("Artist - Song", "failed"), ("A - a", "changed")]
    assert r["skipped"][1] == {"label": "A - a", "from": "Old", "to": "New", "reason": "changed", "tone": "warn",
                               "text": "Changed since the list was shown"}
    alone = views.batch_result(BatchResult(None, "tidy", 0, (), False), "Tidy-up", left)
    assert alone["headline"] == "Moved 0 files. 1 not moved:" and len(alone["skipped"]) == 1


def pm(kind="file", skip=None, src="Library/B/x.aiff", dst="Library/A/x.aiff", label="Artist - Song"):
    return PlannedMove(kind, None if kind == "folder" else 1, label, src, dst, None, None, None, skip)


def test_undo_preview_of_files():
    b = batch(1, "tidy")
    p = views.undo_preview(b, [pm(), pm(), pm(skip=("moved_on", None)), pm(skip=("place_taken", None))])
    assert (p["batch_id"], p["title"], p["moving"], p["nothing_left"]) == (1, "Tidy-up", 2, False)
    assert p["warning"] == ["2 files go back to where they were. rekordbox may show them as missing again; "
                            "Relocate finds them by file name."]
    assert [(r["from"], r["to"], r["skip"] and r["skip"]["text"]) for r in p["rows"]] == [
        ("B", "A", None), ("B", "A", None), ("B", "A", "Moved or changed since"),
        ("B", "A", "Another file is in its old place now")]
    one = views.undo_preview(b, [pm()])
    assert one["warning"] == ["1 file goes back to where it was. rekordbox may show it as missing again; "
                              "Relocate finds it by file name."]
    nothing = views.undo_preview(b, [pm(skip=("moved_on", None))])
    assert nothing["nothing_left"] and nothing["moving"] == 0 and nothing["warning"] == []
    assert views.undo_preview(b, [])["nothing_left"]
    assert [(x["going"], x["skipped"]) for x in (p, one, nothing, views.undo_preview(b, []))] == [
        (2, 2), (1, 0), (0, 1), (0, 0)]
    assert views.undo_counts(p["rows"]) == (2, 2)
    assert [x["going_text"] for x in (p, one, nothing)] == ["2 of 4 go back", "1 of 1 go back", "0 of 1 go back"]


def test_undo_preview_rows_say_their_kind_and_a_folder_its_files():
    b = batch(2, "rename", moved=7, about={"from": "Old", "to": "New"})
    p = views.undo_preview(b, [pm(), PlannedMove("folder", None, "New", "Library/New", "Library/Old", None, None, None,
                                                  None, 7)])
    assert [(r["kind"], r["files"]) for r in p["rows"]] == [("file", None), ("folder", 7)]  # none on disk: the count it carried
    assert p["moving"] == 8
    inside = [f"Library/New/{i}.aiff" for i in range(9)]  # nine are in it now
    assert views.undo_preview(b, [pm("folder", src="Library/New", dst="Library/Old")], inside)["rows"][0]["files"] == 9


def test_undo_preview_of_a_folder_rename():
    b = batch(2, "rename", moved=1, about={"from": "Old", "to": "New"})
    inside = ["Library/New/a.aiff", "Library/New/not_lossless/b.aiff", "Library/Newer/c.aiff", "Library/Other/d.aiff"]
    p = views.undo_preview(b, [pm("folder", src="Library/New", dst="Library/Old", label="New")], inside)
    assert p["title"] == "Renamed Old to New" and p["moving"] == 2 and not p["nothing_left"]
    assert p["warning"] == ["2 files go back to where they were. rekordbox may show them as missing again; Relocate "
                            "finds them by file name.",
                            "The folder goes back to its old name Old, with everything in it, and the playlist is "
                            "called Old again."]
    assert p["rows"] == [{"label": "New", "kind": "folder", "from": "New", "to": "Old", "files": 2, "skip": None,
                          "from_text": "New", "to_text": "Old", "name_text": "New, the whole folder"}]
    gone = views.undo_preview(b, [pm("folder", src="Library/New", dst="Library/Old", label="New",
                                     skip=("playlist_renamed", None))], inside)
    assert gone["nothing_left"] and gone["warning"] == []
    assert gone["rows"][0]["skip"] == {"reason": "playlist_renamed", "text": "The playlist isn't called New any more"}
    taken = views.undo_preview(b, [pm("folder", src="Library/New", dst="Library/Old", skip=("place_taken", "folder_there")),
                                   pm("folder", src="Library/New", dst="Library/Old", skip=("place_taken", "name_used")),
                                   pm("folder", src="Library/New", dst="Library/Old", skip=("moved_on", None))])
    assert [r["skip"]["text"] for r in taken["rows"]] == [
        "A folder called Old is in your Library again.", "Another playlist is called Old now.",
        "The folder New isn't there any more"]


def test_change_file_missing_from_disk_is_on_the_tidy_list_only():
    st = {**PL_STATE, "files": [f for f in PL_FILES if not f.endswith("/b.aiff")]}
    c = call_change(OLD, [OLD[1], OLD[0]], PL_TRACKS, st, st["files"], TODAY, MONEY)
    assert c["kind"] == "moves" and c["headline"] == "2 files would sit in a different folder"
    assert {r["track_id"]: r["skip"] and r["skip"]["reason"] for r in c["tidy"]["rows"]} == {
        "b": "not_found", "c": None}
    assert c["routes"] == [] and c["reroutes_text"] is None


def test_change_of_a_file_outside_the_library_is_no_tidy_up():
    outside = {**PL_STATE["tracks"]["b"], "path": "Elsewhere/Hard_Bounce/b.aiff"}
    st = {**PL_STATE, "tracks": {**PL_STATE["tracks"], "b": outside},
          "files": PL_FILES + ["Elsewhere/Hard_Bounce/b.aiff"]}
    c = call_change(OLD, [OLD[1], OLD[0]], {ID1: [t("a"), t("b")], ID2: [t("b"), t("d")]}, st, st["files"],
                              TODAY, MONEY)
    assert c["tidy"] is None and c["kind"] == "none" and c["headline"] == "Nothing changes in your library"
    assert c["checklist"][-1] == "Happens at the next sync, not right away"


def test_a_refused_folder_rename_is_worded_by_its_offer_code():
    rows = [move_row(1, "folder", "name_taken", "folder_taken", src="Library/Old", dst="Library/New"),
            move_row(2, "folder", "changed", "folder_in_use", src="Library/Old", dst="Library/New"),
            move_row(3, "folder", "not_found", "no_folder", src="Library/Old", dst="Library/New")]
    r = views.batch_result(BatchResult(1, "rename", 0, tuple(rows), False), "Renamed Old to New")
    assert [(x["from"], x["to"], x["text"]) for x in r["skipped"]] == [
        ("Old", "New", "A folder called New is already in your Library."),
        ("Old", "New", "Old is still the folder of another playlist."),
        ("Old", "New", "Not where Discjockey last saw it")]
    file_row = move_row(4, reason="changed")  # a file's `changed` keeps its own words
    assert views.batch_result(BatchResult(1, "tidy", 0, (file_row,), False), "x")["skipped"][0]["text"] == \
        "Changed since the list was shown"


def test_a_rename_offer_counts_the_files_of_a_folder_spelled_another_way_on_disk():
    files = ["Library/Hard_Bounce/a.aiff", "Library/Hard_Bounce/b.aiff", "Library/Other/c.aiff"]
    items = views._rename_items([("hard_bounce", "Hard Bounce")], [], files, {"Hard_Bounce", "Other"},
                                lambda *a, **k: None)
    assert [(i["files"], i["detail"]) for i in items] == [(2, "One folder move instead of 2 file moves.")]


def test_a_rename_offer_says_when_the_folder_carries_more_files_than_the_songs_the_change_moves():
    """The folder move of a rename carries every file in the folder (its batch counts them all), the headline of the
    preview counts the songs: when they differ the detail says both."""
    files = [f"Library/Old/{n}.aiff" for n in "abc"]
    song = TidyRow("k1", 1, "Library/Old/a.aiff", "Library/New/a.aiff", "app", None)
    songs = [song, TidyRow("k2", 2, "Library/Old/b.aiff", "Library/New/b.aiff", "app", None)]
    pairs, offer = [("Old", "New")], (lambda *a, **k: None)
    [item] = views._rename_items(pairs, [], files, {"Old"}, offer, songs)
    assert (item["files"], item["detail"]) == (
        3, "One folder move carries every file in the folder: 3 files, 2 of them are songs this change moves.")
    [item] = views._rename_items(pairs, [], files, {"Old"}, offer, [song])
    assert "3 files, 1 of them is a song this change moves." in item["detail"]
    assert views._rename_items(pairs, [], files[:2], {"Old"}, offer, songs)[0]["detail"] == \
        "One folder move instead of 2 file moves."  # as many songs as files: the old words


def test_track_detail_link_is_the_first_fetched_tracks_else_the_keys():
    qobuz = SourceTrack("900000001", "Song", ("Artist",), "Al", None, 180000, None, service="qobuz")
    entry = e("lossless", aliases=["qobuz:900000001"])
    fetched = [FetchedPlaylist(PlaylistLine("A", "p1", 1, "qobuz"), [qobuz], []),
               FetchedPlaylist(PlaylistLine("B", "p2", 2), [t("t1")], [])]
    d = views.track_detail("t1", entry, fetched, TODAY)
    assert d["track_link"] == {"url": "https://open.qobuz.com/track/900000001", "label": "Open in Qobuz", "service": "qobuz"}
    lines = [Row("A", "https://open.qobuz.com/playlist/900000001"),
             Row("B", "https://open.spotify.com/playlist/3DiscjockeyExampleList")]
    records = {lines[0].ref: record("qobuz:900000001", service="qobuz"), lines[1].ref: record("t1")}
    # a Qobuz track is found by its token, not its bare id
    assert views.song_playlists("t1", state(t1=entry), lines, records) == ["A", "B"]
    d = views.track_detail("t1", entry, [], TODAY)  # nothing read yet: the link its key gives
    assert d["track_link"] == {"url": "https://open.spotify.com/track/t1", "label": "Open in Spotify", "service": "spotify"}
    d = views.track_detail("qobuz:900000001", e("lossless"), [], TODAY)
    assert d["track_link"] == {"url": "https://open.qobuz.com/track/900000001", "label": "Open in Qobuz", "service": "qobuz"}
    assert views.track_detail("soundcloud:900000101", e("lossless"), [], TODAY)["track_link"] == {
        "url": "https://w.soundcloud.com/player/?url=https%3A//api.soundcloud.com/tracks/900000101",
        "label": "Open in SoundCloud", "service": "soundcloud"}
    assert views.track_detail("youtube:1", e("lossless"), [], TODAY)["track_link"] is None


def test_track_link_names_its_service_for_every_playlist_service():
    """The hub's logo beside "Open in …" reads `service`, never the label's words: a fetched track's own service, else
    the one its key names."""
    sc = SourceTrack("900000105", "Song", ("Artist",), "Al", None, 180000, None, service="soundcloud",
                     link="https://soundcloud.com/artist/song")
    entry = e("lossless", aliases=["soundcloud:900000105"])
    fetched = [FetchedPlaylist(PlaylistLine("A", "p1", 1, "soundcloud"), [sc], [])]
    assert views.track_detail("t1", entry, fetched, TODAY)["track_link"]["service"] == "soundcloud"
    for key, service in [("t1", "spotify"), ("qobuz:1", "qobuz"), ("soundcloud:2", "soundcloud"),
                         ("youtube_music:abc", "youtube_music")]:
        link = views.track_detail(key, e("lossless"), [], TODAY)["track_link"]
        assert link["service"] == service and link["label"] == f"Open in {views.PLAYLIST_SERVICES[service]}"


def test_library_rows_carry_the_track_link_from_data_already_held():
    """The row menu's "Open in {Service}" reads the row, so it is there when the menu opens. The link is the details'
    (the read's link by the song's keys and aliases, else the key's), worked out from `fetched` in memory: one index
    for the view, no call to a service per row."""
    qobuz = SourceTrack("900000001", "Song", ("Artist",), "Al", None, 180000, None, service="qobuz")
    st = state(t1=e(title="One"), qobuz_9=e(title="Two"), **{"youtube:1": e(title="Three"),
                                                             "qobuz:900000002": e(title="Four")})
    fetched = [FetchedPlaylist(PlaylistLine("A", "p1", 1, "qobuz"), [qobuz], [])]
    # t1 is tied to the Qobuz token only by the last read's linking: `planned`, as HubApi passes prep's aliases
    out = views.library(st, "all", None, "", "all", "title", today=TODAY, lines=[], fetched=fetched,
                        planned={"t1": ["qobuz:900000001"]})
    links = {r["track_id"]: r["track_link"] for r in out["rows"]}
    assert links["t1"] == {"url": "https://open.qobuz.com/track/900000001", "label": "Open in Qobuz", "service": "qobuz"}
    assert links["qobuz:900000002"]["service"] == "qobuz"  # the key's own link
    assert links["qobuz_9"] == {"url": "https://open.spotify.com/track/qobuz_9", "label": "Open in Spotify",
                                "service": "spotify"}
    assert links["youtube:1"] is None  # unknown: absent from the start, never later
    for r in out["rows"]:  # the same link the details' head carries
        aliases = ["qobuz:900000001"] if r["track_id"] == "t1" else []
        d = views.track_detail(r["track_id"], {**st["tracks"][r["track_id"]], "aliases": aliases}, fetched, TODAY)
        assert r["track_link"] == d["track_link"]


def test_a_waiting_playlist_row_and_an_also_row_carry_a_track_link_too(monkeypatch):
    qobuz = SourceTrack("900000001", "Song", ("Artist",), "Al", None, 180000, None, service="qobuz",
                        link="https://open.qobuz.com/track/900000001")
    st = state(a=e(folder="Mix", title="Here"), b=e(folder="Mix", title="Also here"))
    line = Row("Mix", "https://open.qobuz.com/playlist/900000001")
    rec = PlaylistRecord("qobuz", "2026-11-05T10:00:00",
                         (RecordedTrack(1, "a", "Artist", "Here", 180000),
                          RecordedTrack(2, "qobuz:900000001", "Artist", "Waiting", 180000)))
    built = []
    real = views.link_finder
    monkeypatch.setattr(views, "link_finder", lambda f: built.append(1) or real(f))
    fetched = [FetchedPlaylist(PlaylistLine("Mix", "p1", 1, "qobuz"), [qobuz], [])]
    out = views.library(st, "playlist", "Mix", "", "all", None, today=TODAY, lines=[line], records={line.ref: rec}, fetched=fetched)
    waiting = next(r for r in out["rows"] if r["file_state"] == "no_file")
    assert waiting["track_link"]["service"] == "qobuz" and waiting["rev"] is None  # no record to read a rev from
    assert all(r["rev"] == models.rev(st["tracks"][r["track_id"]]) for r in out["rows"] if r["file_state"] != "no_file")
    assert out["also"] and all(r["track_link"] for r in [*out["rows"], *out["also"]])
    assert built == [1]  # one index for the whole view, not one per row


def test_a_qobuz_keyed_ambiguous_song_shows_on_the_todo_and_in_the_preview_under_its_song_key():
    q = SourceTrack("900000001", "Song", ("Artist",), "Al", None, 180000, None, service="qobuz")
    st = state(**{"qobuz:900000001": e("lossless"), "t1": e("lossless")})
    plan = Plan(st, [], [("qobuz:900000001", q, "A", ["Library/A/x.aiff", "Library/B/x.aiff"]),
                         ("t1", q, "A", ["Library/A/y.aiff", "Library/B/y.aiff"])], [])  # t1: linked to the Qobuz track
    read = views.ReadView(Prepared(None, st, Settings(), plan, None, [], [FetchedPlaylist(PlaylistLine("A", "p", 1, "qobuz"), [q], [])]),
                          NOW)
    assert set(views.todo_others(read.prep, None)) == {"qobuz:900000001", "t1"}
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False)
    assert [r["track_id"] for r in p["ambiguous"]] == ["qobuz:900000001", "t1"]
    assert p["in_playlists"] == 1  # counted by song key


# --- the import: questions, duplicates, own songs, watched folders (plan library stage 4, group 5) ---

from discjockey.models import DupFile, DuplicateGroup, ImportCounts, Question, WatchedFolder


def own(status="lossless", cutoff=None, **kw):
    """A song of the user's own: from an import folder, in no playlist, no folder of its own."""
    return e(status, folder=None, cutoff=cutoff, in_playlists=False, source="manual", file_id=kw.pop("file_id", 7),
             online=True, import_state=kw.pop("import_state", "done"),
             path=kw.pop("path", "/Volumes/Example/Music/Example Artist - Song.aiff"),
             artist="Example Artist", title="Song", **kw)


def question(why="artist", delta=None, song_key="t1", own_key="local:1", file_id=7):
    track = SourceTrack("t1", "Song", ("Example Artist",), "Al", "https://example.com/c.jpg", 200000, None)
    return Question(song_key, track, "A", own_key, file_id, why, delta)


def dup_file(file_id, song_key=None, status="lossless", cutoff=None, online=True, in_playlists=False, usable=True,
             path=None):
    return DupFile(file_id, song_key, path or f"/Volumes/Example/Music/Copy {file_id}.aiff", status, cutoff, "aiff",
                   online, in_playlists, usable)


@pytest.mark.parametrize("why,delta,words", [
    ("artist", None, "Same title, different artist"),
    ("no_artist", None, "Same title, no artist in your file"),
    ("length", 4, "Same artist and title, 4 s longer"),
    ("length", -7, "Same artist and title, 7 s shorter"),
    ("no_length", None, "Same artist and title, the length couldn't be read"),
])
def test_a_question_is_a_todo_item_with_its_pair_and_its_why_in_words(why, delta, words):
    st = state(t1=e("missing", folder="A"), **{"local:1": own()})
    out = views.todo(st, None, False, {}, TODAY, None, [question(why, delta)])
    assert [g["key"] for g in out["groups"]] == ["same_song"]
    assert (out["groups"][0]["label"], out["groups"][0]["hint"]) == (
        "Is this the same song?", "a file of yours might be a playlist song")
    item = out["groups"][0]["items"][0]
    assert (item["group"], item["detail"], item["track_id"]) == ("same_song", words, "t1")
    pair = item["pair"]
    assert (pair["song_key"], pair["own_key"], pair["why"], pair["delta_s"]) == ("t1", "local:1", why, delta)
    assert pair["track"] == {"artist": "Example Artist", "title": "Song", "duration_s": 200.0, "folder": "A",
                             "link": {"url": "https://open.spotify.com/track/t1", "label": "Open in Spotify",
                                      "service": "spotify"}}
    assert [line["key"] for line in pair["lines"]] == ["title", "artist", "length", "where"]
    assert [line["key"] for line in pair["lines"] if line["differs"]] == ["artist" if "artist" in why else "length"]
    assert pair["id"] == "same:t1~local:1"
    assert pair["file"] == {"file_id": 7, "id": "file:7", "song_key": "local:1",
                            "path": "/Volumes/Example/Music/Example Artist - Song.aiff",
                            "name": "Example Artist - Song.aiff", "folder_text": "Music", "format_text": "AIFF",
                            "artist": "Example Artist", "title": "Song", "duration_s": 180.0, "quality": "lossless",
                            "quality_label": "LOSSLESS", "online": True, "audio_url": None, "in_playlist": False}
    assert out["chips"]["same_song"] == 1 and out["chips"]["all"] == 1


def question_track(st, track):
    q = Question("t1", track, "A", "local:1", 7, "artist", None)
    return views.todo(st, None, False, {}, TODAY, None, [q])["groups"][0]["items"][0]["pair"]["track"]


@pytest.mark.parametrize("service,url,name", [
    ("spotify", "https://open.spotify.com/track/900", "Spotify"),
    ("qobuz", "https://open.qobuz.com/track/900", "Qobuz"),
    ("soundcloud", "https://soundcloud.com/artist/song", "SoundCloud"),
    ("youtube_music", "https://music.youtube.com/watch?v=900", "YouTube Music"),
])
def test_a_questions_song_links_to_its_page_on_each_service(service, url, name):
    st = state(t1=e("missing", folder="A"), **{"local:1": own()})
    track = SourceTrack("900", "Song", ("Artist",), "Al", None, 200000, None, service=service, link=url)
    assert question_track(st, track)["link"] == {"url": url, "label": f"Open in {name}", "service": service}


def test_a_questions_private_soundcloud_song_never_links_with_its_secret():
    st = state(t1=e("missing", folder="A"), **{"local:1": own()})
    track = SourceTrack("900", "Song", ("Artist",), "Al", None, 200000, None, service="soundcloud",
                        link="https://soundcloud.com/artist/song/s-s3cr3t", secret_token="s-s3cr3t")
    link = question_track(st, track)["link"]
    assert link["url"] == "https://w.soundcloud.com/player/?url=https%3A//api.soundcloud.com/tracks/900"
    assert "s3cr3t" not in str(link)


def test_a_question_holds_its_song_back_from_not_found_and_a_song_without_an_entry_still_shows():
    st = state(t1=e("missing", folder="A"), **{"local:1": own()})
    out = views.todo(st, None, False, {}, TODAY, None, [question()])
    assert [g["key"] for g in out["groups"]] == ["same_song"]  # not also "Not found"
    fresh = views.todo(state(**{"local:1": own()}), None, False, {}, TODAY, None, [question()])  # not stored yet
    item = fresh["groups"][0]["items"][0]
    assert (item["track_id"], item["folder"], item["quality"]) == ("t1", "A", "missing")


def test_a_question_whose_own_song_is_gone_is_left_out():
    out = views.todo(state(), None, False, {}, TODAY, None, [question()])
    assert out["groups"] == [] and out["chips"]["same_song"] == 0 and out["empty"] == "all_lossless"


def test_own_songs_are_on_the_todo_only_as_upgrade_ready():
    up = {"file": "Upgrades ready/x.aiff", "alignment": {"result": "exact"}}
    st = state(**{"local:1": own("not_lossless", cutoff=15000), "local:2": own("fake_lossless", cutoff=16000),
                  "local:3": own("not_lossless", cutoff=20000), "local:4": own("missing"),
                  "local:5": own("not_lossless", cutoff=16000, upgrade=up)})
    out = views.todo(st, None, False, {"local:3": "SEVERAL FILES"}, TODAY)
    assert [(g["key"], [i["track_id"] for i in g["items"]]) for g in out["groups"]] == [
        ("upgrade_ready", ["local:5"])]
    assert out["chips"]["all"] == 1 and out["chips"]["weak"] == 0 and out["chips"]["fake"] == 0
    assert out["groups"][0]["items"][0]["folder"] == ""  # no folder: the page shows none


def test_a_duplicate_group_of_three_files_and_its_words():
    st = state(t1=e(path="/Volumes/Example/Music/Copy 3.aiff", folder="A"),
               **{"local:1": own(file_id=4, path="/Volumes/Example/Music/Copy 4.aiff"),
                  "local:2": own("not_lossless", cutoff=16000, file_id=5, path="/Volumes/Example/Music/Copy 5.aiff")})
    g = DuplicateGroup("dup:3-4-5", "same_song", (3, 4, 5))
    files = {g.id: [dup_file(4, "local:1"), dup_file(3, "t1", in_playlists=True),
                    dup_file(5, "local:2", "not_lossless", 16000)]}
    out = views.todo(st, None, False, {}, TODAY, None, [], [g], files)
    item = out["groups"][0]["items"][0]
    assert (out["groups"][0]["key"], item["group"], item["detail"]) == ("duplicate", "duplicate",
                                                                       "3 files of the same song")
    assert (item["track_id"], item["pair"]["group_id"], item["pair"]["why"]) == ("dup:3-4-5", "dup:3-4-5", "same_song")
    assert [f["file_id"] for f in item["pair"]["files"]] == [3, 4, 5]  # by file id
    assert [(f["quality"], f["in_playlist"], f["song_key"]) for f in item["pair"]["files"]] == [
        ("lossless", True, "t1"), ("lossless", False, "local:1"), ("weak", False, "local:2")]
    assert item["artist"] == "Artist" and item["in_playlists"] is True  # the playlist song's file names the group
    assert out["chips"]["duplicate"] == 1


@pytest.mark.parametrize("path, name, folder, fmt", [
    ("Library/Hard_Bounce/A - x.aiff", "A - x.aiff", "Hard_Bounce", "AIFF"),
    ("/Volumes/Example/Music › Old/A › x.mp3", "A › x.mp3", "Music › Old", "MP3"),
    ("/Volumes/Example/Music/.x.flac", ".x.flac", "Music", "FLAC"),
    ("/x.m4a", "x.m4a", "", "M4A"),
    ("/Volumes/Example/Music/noext", "noext", "Music", ""),
])
def test_a_side_names_its_file_its_folder_and_its_format(path, name, folder, fmt):
    side = views.file_side(3, None, path, None, {"status": "lossless", "cutoff_hz": None}, True, False)
    assert (side["name"], side["folder_text"], side["format_text"]) == (name, folder, fmt)


@pytest.mark.parametrize("second, pick", [(("not_lossless", 16000), 4), (("lossless", None), None)])
def test_the_recommended_file_is_the_pairs_recommended(second, pick):
    st = state(**{"local:1": own(file_id=4), "local:2": own(*second[:1], cutoff=second[1], file_id=5)})
    g = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    files = {g.id: [dup_file(4, "local:1"), dup_file(5, "local:2", *second)]}
    pair = views.todo(st, None, False, {}, TODAY, None, [], [g], files)["groups"][0]["items"][0]["pair"]
    assert pair["recommended"] == pick
    assert [f["file_id"] for f in pair["files"] if f["recommended"]] == ([pick] if pick else [])
    assert (pair["keep_all_text"], pair["keep_all_hint_text"]) == ("Keep both", "Both stay; this to-do goes away")
    assert [f["keep_text"] for f in pair["files"]] == (["Keep the lossless file", "Keep the 16.0 kHz file"] if pick
                                                       else ["Keep this file", "Keep this file"])


def test_the_same_audio_pair_in_both_sources_shows_once_as_the_same_audio():
    st = state(**{"local:1": own(file_id=4), "local:2": own(file_id=5)})
    from_plan = DuplicateGroup("dup:4-5", "same_song", (4, 5))
    from_records = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    files = {"dup:4-5": [dup_file(4, "local:1"), dup_file(5, "local:2")]}
    for order in ([from_plan, from_records], [from_records, from_plan]):
        out = views.todo(st, None, False, {}, TODAY, None, [], order, files)
        items = [i for g in out["groups"] for i in g["items"]]
        assert [(i["pair"]["group_id"], i["pair"]["why"], i["detail"]) for i in items] == [
            ("dup:4-5", "same_audio", "The same audio in 2 files")]
        assert out["chips"]["duplicate"] == 1


def test_a_song_two_duplicate_groups_hold_waits_for_the_first_in_to_dos_order():
    st = state(**{"local:1": own(file_id=4)})
    zed, abe = DuplicateGroup("dup:1-4", "same_song", (1, 4)), DuplicateGroup("dup:2-4", "same_audio", (2, 4))
    mine = dup_file(4, "local:1")
    files = {zed.id: [dup_file(1, path="/Volumes/Example/Music/Zed - Song.aiff"), mine],
             abe.id: [dup_file(2, path="/Volumes/Example/Music/Abe - Song.aiff"), mine]}
    items = views.duplicate_items([zed, abe], files, st)
    listed = next(g for g in views.todo(st, None, False, {}, TODAY, None, [], [zed, abe], files)["groups"])
    assert [i["track_id"] for i in items] == [i["track_id"] for i in listed["items"]] == [abe.id, zed.id]
    decision = views.track_decision("local:1", st["tracks"]["local:1"], None, items, None, TODAY)
    assert decision == {"kind": "duplicate", "item_id": abe.id, "item": items[0]}


def test_a_duplicate_group_with_a_file_offline_held_or_gone_is_not_shown():
    st = state(**{"local:1": own(file_id=4), "local:2": own(file_id=5)})
    g = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    for files in ([dup_file(4, "local:1"), dup_file(5, "local:2", online=False)],
                  [dup_file(4, "local:1"), dup_file(5, "local:2", usable=False)],
                  [dup_file(4, "local:1")], []):
        out = views.todo(st, None, False, {}, TODAY, None, [], [g], {g.id: files})
        assert out["groups"] == [] and out["chips"]["duplicate"] == 0 and out["empty"] == "all_lossless"


def test_a_duplicate_group_with_a_file_in_a_folder_away_now_is_neither_listed_nor_counted():
    st = state(**{"local:1": own(file_id=4), "local:2": own(file_id=5)})
    g = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    files = {g.id: [dup_file(4, "local:1"), dup_file(5, "local:2", path="/Volumes/Example/Other/b.aiff")]}
    here = views.todo(st, ("duplicate",), False, {}, TODAY, None, [], [g], files, away={})
    assert here["chips"]["duplicate"] == 1 and here["chips"]["all"] == 1 and len(here["groups"]) == 1
    for filt in (None, ("duplicate",)):
        for why in ("unmounted", "missing"):  # the rows still say online: no scan has seen the folder go
            out = views.todo(st, filt, False, {}, TODAY, None, [], [g], files, away={"/Volumes/Example/Other": why})
            assert out["groups"] == [] and out["chips"]["duplicate"] == 0 and out["chips"]["all"] == 0
    # the sidebar's known-there groups: the api only passes them as counted when nothing is away
    out = views.todo(st, None, False, {}, TODAY, None, [], [g], {}, counted={g.id})
    assert out["chips"]["all"] == 1 and out["groups"] == []


def test_a_filter_keeps_only_its_group():
    st = state(t1=e("missing"), **{"local:1": own()})
    q = [question()]
    assert [g["key"] for g in views.todo(st, ("same_song",), False, {}, TODAY, None, q)["groups"]] == ["same_song"]
    out = views.todo(st, ("duplicate",), False, {}, TODAY, None, q)
    assert out["groups"] == [] and out["empty"] == "nothing_here"


def test_the_library_marks_files_whose_sound_is_not_checked_yet_and_copes_with_own_songs():
    st = state(a=e(), **{"local:1": own(import_state="identified"), "local:2": own(file_id=8)})
    out = views.library(st, "all", None, "", "all", "folder", today=TODAY, lines=[])
    assert {r["track_id"]: r["sound_checked"] for r in out["rows"]} == {"a": True, "local:1": False, "local:2": True}
    assert [r["folder"] for r in out["rows"] if r["track_id"].startswith("local")] == ["", ""]
    assert views.library(st, "folder", "Library/A", "", "all", "artist", today=TODAY, lines=[])["summary"]["tracks"] == 1  # own songs are in no folder
    assert views.library(st, "unlisted", None, "", "all", "artist", today=TODAY, lines=[])["summary"]["tracks"] == 2
    sb = views.sidebar(st, [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")], 0)
    assert (sb["all_tracks"], sb["not_in_playlist"], [p["songs"] for p in sb["playlists"]],
            sb["library_folders"]) == (3, 2, [None], [])


def test_sync_preview_counts_the_songs_waiting_for_an_answer_and_the_checks_left_for_later():
    st = state(t1=e("missing"), **{"local:1": own()})
    plan = Plan(st, [], [], [], questions=[question(), question(song_key="t2", own_key="local:2")], deferred_checks=40)
    read = views.ReadView(Prepared(None, st, Settings(), plan, None, [], []), NOW)
    p = views.sync_preview(read, st, Settings(), TODAY, NOW, False)
    assert (p["waiting_answers"], p["deferred_checks"]) == (2, 40)
    assert p["waiting_answers_text"] == words.waiting_answers_text(2)
    assert p["deferred_checks_text"] == words.deferred_checks_text(40)
    none = views.sync_preview(views.ReadView(), st, Settings(), TODAY, NOW, False)
    assert (none["waiting_answers"], none["deferred_checks"]) == (0, 0)
    assert (none["waiting_answers_text"], none["deferred_checks_text"]) == (None, None)


def test_a_missing_login_names_the_switched_on_playlists_of_its_service_only():
    rows = [Row("Peak", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
            Row("Picks", "https://play.qobuz.com/playlist/900000001"),
            Row("Off", "https://play.qobuz.com/playlist/900000002", enabled=False)]
    st = views.read_status(read_with([]), NOW, False, [("spotify", True), ("qobuz", False)], rows)
    assert st["login_block_text"] == "Picks isn't read until Qobuz is connected."
    assert views.read_status(read_with([]), NOW, False, [("qobuz", True)], rows)["login_block_text"] is None
    board = views.dashboard(state(), Settings(), read_with([]), [], [], SETUP_OK, TODAY, NOW, False,
                            [("qobuz", False)], rows)
    preview = views.sync_preview(read_with([]), state(), Settings(), TODAY, NOW, False,
                                 logins=[("qobuz", False)], lines=rows)
    assert board["read_status"]["login_block_text"] == preview["read_status"]["login_block_text"] == (
        st["login_block_text"])


def test_the_automatic_read_is_due_until_one_started_and_only_after_setup():
    preview = views.sync_preview(views.ReadView(), state(), Settings(), TODAY, NOW, False)
    assert preview["auto_read_due"] is True and preview["empty"] == "no_preview"
    for read, reading, running in ((views.ReadView(auto_read=True), False, False), (views.ReadView(), True, False),
                                   (views.ReadView(), False, True),
                                   (views.ReadView(problem="not_set_up"), False, False)):
        assert views.sync_preview(read, state(), Settings(), TODAY, NOW, reading,
                                  sync_running=running)["auto_read_due"] is False
    status = views.read_status(views.ReadView(), NOW, False, [])
    assert views.auto_read_due(status, "not_set_up", False) is False


HOME = "/Users/you"
FOLDER_FACTS = ("id", "path", "name", "kind", "state", "files", "waiting", "unreadable", "crates", "too_many")  # a row before its words


def facts(rows):
    """The rows of `views.watched_folders` as the facts give them, without the words they carry."""
    return [{k: r[k] for k in FOLDER_FACTS} for r in rows]


def test_a_folder_is_named_apart_when_another_watched_folder_has_its_name_case_aside():
    lib = WatchedFolder(1, Path("/m/Library"), "library")
    mine = WatchedFolder(2, Path("/Users/you/Music/Crates"), "import")
    drive = WatchedFolder(3, Path("/Volumes/Drive/crates"), "import")
    other = WatchedFolder(4, Path("/Volumes/Drive/Other"), "import")
    rows = [lib, mine, drive, other]
    assert [views.folder_named_apart(rows, f) for f in rows] == [False, True, True, False]
    assert [views.folder_name(f) for f in rows] == ["Library", "Crates", "crates", "Other"]
    # the Library's own name counts: an import folder called Library is told from it
    clash = WatchedFolder(5, Path("/Volumes/Drive/library"), "import")
    assert views.folder_named_apart([lib, clash], clash) and views.folder_named_apart([lib, clash], lib)
    # "case aside" as the disk reads names (names.fold), not lower case alone
    assert views.named_apart(["Straße", "STRASSE"], "Straße")
    # the same rule gives `label_text`
    out = views.watched_folders(rows, {}, {}, {}, [], 0, False, None, HOME)
    assert [r["label_text"] for r in out["folders"]] == [
        "Library", "Crates (~/Music/Crates)", "crates (/Volumes/Drive/crates)", "Other"]
    # the Remove button's name says the same label; the Library is never removed
    assert [r["remove_text"] for r in out["folders"]] == [
        None, "Remove Crates (~/Music/Crates)", "Remove crates (/Volumes/Drive/crates)", "Remove Other"]


def test_the_watched_folders_with_their_states_counts_and_unreadable_files():
    lib = WatchedFolder(1, Path("/m/Library"), "library")
    one = WatchedFolder(2, Path("/Volumes/Example/Music"), "import")
    two = WatchedFolder(3, Path("/Volumes/Gone"), "import")
    counts = {2: ImportCounts(120, 20, 5, 2), 3: ImportCounts(7, 7, 0, 0)}
    unreadable = [(Path("/Volumes/Example/Music/Sub/bad.aiff"), "macOS doesn't let Discjockey read it")]

    def view(phase, stopped=False, away={3: "unmounted"}):
        return views.watched_folders([lib, one, two], counts, away, {1: 500, 2: 120, 3: 0}, unreadable, 25, stopped, phase, HOME)

    out = view(None)
    assert facts(out["folders"]) == [
        {"id": 1, "path": "/m/Library", "name": "Library", "kind": "library", "state": "online", "files": 500,
         "waiting": 0, "unreadable": 0, "crates": [], "too_many": False},
        {"id": 2, "path": "/Volumes/Example/Music", "name": "Music", "kind": "import", "state": "online",
         "files": 120, "waiting": 25, "unreadable": 2, "crates": [], "too_many": False},
        {"id": 3, "path": "/Volumes/Gone", "name": "Gone", "kind": "import", "state": "offline", "files": 0,
         "waiting": 7, "unreadable": 0, "crates": [], "too_many": False}]
    assert out["unreadable"] == [{"folder_id": 2, "path": "/Volumes/Example/Music/Sub/bad.aiff",
                                  "reason": "macOS doesn't let Discjockey read it", "name": "bad.aiff", "where_text": "Sub"}]
    assert (out["waiting"], out["stopped"]) == (25, False)
    assert [r["state"] for r in view("scan")["folders"]] == ["scanning", "scanning", "offline"]
    assert [r["state"] for r in view("tags")["folders"]] == ["online", "importing", "offline"]
    assert [r["state"] for r in view("tags", away={})["folders"]] == ["online", "importing", "importing"]
    # a folder that is there but not a folder any more is "missing", not "offline": two states, two sentences
    assert [r["state"] for r in view("tags", away={2: "missing", 3: "unmounted"})["folders"]] == [
        "online", "missing", "offline"]
    assert view(None, stopped=True)["stopped"] is True
    done = views.watched_folders([lib, one], {2: ImportCounts(120, 0, 0, 0)}, {}, {1: 500, 2: 120}, [], 0, False, "link", HOME)
    assert [r["state"] for r in done["folders"]] == ["online", "online"]  # nothing of it left to import



def test_a_file_side_hands_its_file_id_to_the_player():
    seen = []
    st = state(t1=e("missing", folder="A"), **{"local:1": own()})
    out = views.todo(st, None, False, {}, TODAY, None, [question()], audio=lambda key, e: seen.append((key, e)) or "u")
    assert seen == [("local:1", {"path": "/Volumes/Example/Music/Example Artist - Song.aiff", "file_id": 7})]
    assert out["groups"][0]["items"][0]["pair"]["file"]["audio_url"] == "u"



def test_a_stale_question_does_not_hide_its_playlist_song_from_not_found():
    st = state(t1=e("missing", folder="A"))  # the question's own song is gone from the records
    out = views.todo(st, None, False, {}, TODAY, None, [question()])
    assert [g["key"] for g in out["groups"]] == ["not_found"] and out["chips"]["all"] == 1
    st = state(t1=e("missing", folder="A"), **{"local:1": own()})  # a live one still holds it
    out = views.todo(st, None, False, {}, TODAY, None, [question()])
    assert [g["key"] for g in out["groups"]] == ["same_song"] and out["chips"]["all"] == 1


def test_counted_duplicate_groups_count_without_files_and_are_not_listed():
    from discjockey.models import DuplicateGroup
    g = DuplicateGroup("dup:3-4", "same_audio", (3, 4))
    st = state(t1=e("lossless", folder="A"))
    plain = views.todo(st, None, False, {}, TODAY, None, [], [g])
    assert plain["chips"]["duplicate"] == 0 and plain["chips"]["all"] == 0  # no files loaded: nothing to act on
    counted = views.todo(st, None, False, {}, TODAY, None, [], [g], counted={"dup:3-4"})
    assert counted["chips"]["all"] == 1 and counted["chips"]["duplicate"] == 0 and counted["groups"] == []


def test_listed_counts_count_the_files_at_or_below_each_watched_folder():
    lib = WatchedFolder(1, Path("/m/Library"), "library")
    outer = WatchedFolder(2, Path("/Volumes/Example/Music"), "import")
    inner = WatchedFolder(3, Path("/Volumes/Example/Music/Old"), "import")
    paths = ["Library/House/a.aiff", "Library/not_lossless/b.mp3", "/Volumes/Example/Music/c.aiff",
             "/Volumes/Example/Music/Old/d.aiff", "/Volumes/Example/Musical/e.aiff", "/Volumes/Other/f.aiff"]
    assert views.listed_counts(paths, [lib, outer, inner]) == {1: 2, 2: 2, 3: 1}
    assert views.listed_counts([], [lib, outer]) == {1: 0, 2: 0}


def test_the_library_row_counts_its_own_waiting_and_unreadable_files():
    lib = WatchedFolder(1, Path("/m/Library"), "library")
    one = WatchedFolder(2, Path("/Volumes/Example/Music"), "import")
    counts = {1: ImportCounts(500, 3, 1, 2), 2: ImportCounts(120, 20, 5, 0)}
    unreadable = [(Path("/m/Library/House/bad.aiff"), "macOS doesn't let Discjockey read it"),
                  (Path("/m/Library/worse.wav"), "Discjockey can't find sound it can read in it")]
    out = views.watched_folders([lib, one], counts, (), {1: 500, 2: 120}, unreadable, 29, False, None, HOME)
    assert facts(out["folders"])[0] == {"id": 1, "path": "/m/Library", "name": "Library", "kind": "library",
                                 "state": "online", "files": 500, "waiting": 4, "unreadable": 2, "crates": [],
                                 "too_many": False}
    assert out["folders"][1]["waiting"] == 25 and out["folders"][1]["unreadable"] == 0
    assert [(u["folder_id"], u["path"]) for u in out["unreadable"]] == [(1, "/m/Library/House/bad.aiff"),
                                                                        (1, "/m/Library/worse.wav")]


def test_only_a_folder_with_too_many_crates_says_so_over_its_switches():
    lib = WatchedFolder(1, Path("/m/Library"), "library")
    many, few = (WatchedFolder(i, Path(f"/Volumes/Example/{n}"), "import") for i, n in ((2, "Many"), (3, "Few")))
    found = views.crates(under(str(many.path), *(f"Crate {i:02d}" for i in range(26))) + under(str(few.path), "One"),
                         [str(many.path), str(few.path)], {})
    out = views.watched_folders([lib, many, few], {}, (), {}, [], 0, False, None, HOME, found)
    assert [r["too_many_text"] for r in out["folders"]] == [None, words.crates_too_many_note(26), None]


# --- a file of the user's own is not a bought file ---

def test_the_detail_of_an_own_file_says_so_and_shows_the_day_it_was_first_seen():
    entry = own(placed_by="import", first_seen="2026-10-25T12:00:00", source_format="pcm_s16le", added=None)
    d = views.track_detail("local:1", entry, [], TODAY)
    assert d["source_full"] == "your own file" and d["source_name"] == "own file"
    assert d["quality_line"] == "Your own file (PCM) · verified lossless"
    assert d["added"] == "2026-10-25T12:00:00"
    assert views.track_row("local:1", entry)["added"] == "2026-10-25T12:00:00"


def test_track_row_says_whether_a_file_is_the_users_own():
    # the table dims a row only when it is in no playlist and not an own file: the engine says which is which
    assert views.track_row("local:1", own(placed_by="import"))["own"] is True
    assert views.track_row("t1", e("lossless", source="manual", placed_by="app"))["own"] is False  # bought
    assert views.track_row("t2", e("not_lossless", source="youtube", cutoff=16000, in_playlists=False))["own"] is False


def test_a_bought_file_the_sync_adopted_stays_bought_with_its_own_added_day():
    entry = e("lossless", source="manual", source_format="pcm_s16be", placed_by="app", first_seen="2026-10-25T12:00:00",
              added="2026-10-01T10:00:00")
    d = views.track_detail("t1", entry, [], TODAY)
    assert d["source_full"] == "bought" and d["source_name"] == "bought" and d["added"] == "2026-10-01T10:00:00"
    assert d["quality_line"].startswith("bought file ")
    without = e("lossless", source="manual", placed_by="app", first_seen="2026-10-25T12:00:00", added=None)
    assert views.track_row("t1", without)["added"] is None  # first_seen stands in for an own file only


def test_files_whose_sound_is_not_checked_yet_are_left_out_of_every_quality_count():
    st = state(a=e(), b=e("not_lossless", cutoff=16000), **{"local:1": own(import_state="identified"),
                                                           "local:2": own(import_state="identified", file_id=8, path="/x/b.mp3"),
                                                           "local:3": own(file_id=9)})
    out = views.library(st, "all", None, "", "all", "artist", today=TODAY, lines=[])
    assert out["summary"]["tracks"] == 5 and out["chips"]["all"] == 5
    assert out["summary"]["by_quality"] == {"lossless": 2, "good_lossy": 0, "weak": 1, "fake": 0, "missing": 0}
    assert out["summary"]["lossless_share"] == round(2 / 3, 4)
    assert (out["chips"]["lossless"], out["chips"]["good_lossy"], out["chips"]["weak"]) == (2, 0, 1)
    assert {r["track_id"] for r in views.library(st, "all", None, "", "lossless", "artist", today=TODAY, lines=[])["rows"]} == {"a", "local:3"}
    # sorted by quality they come after every checked file, whatever the direction of the codec's guess
    assert [r["track_id"] for r in views.library(st, "all", None, "", "all", "quality", today=TODAY, lines=[])["rows"]][-2:] == ["local:1", "local:2"]


def test_a_playlist_file_whose_sound_is_not_checked_yet_is_not_counted_nor_a_to_do():
    st = state(a=e(), b=e(import_state="identified", source="manual", placed_by="import"))
    assert views.lossless_share(st)["by_quality"]["lossless"] == 1 and views.lossless_share(st)["total"] == 1
    assert views.folder_bars(st, ["A"])[0]["tracks"] == 2
    assert views.folder_bars(st, ["A"])[0]["lossless_share"] == 1.0
    lossy = e("not_lossless", import_state="identified")
    assert views._group(lossy) is None and views._group(e("not_lossless")) == "good_lossy"


def test_the_detail_of_a_file_whose_sound_is_not_checked_yet_says_so():
    d = views.track_detail("local:1", own(import_state="identified", source_format="pcm_s16le", placed_by="import"), [], TODAY)
    assert d["sound_checked"] is False and d["quality_line"] == "Your own file (PCM) · sound not checked yet"
    d = views.track_detail("local:2", own(source_format="pcm_s16le", placed_by="import"), [], TODAY)
    assert d["sound_checked"] is True and d["quality_line"] == "Your own file (PCM) · verified lossless"
    assert views.track_detail("t1", e(), [], TODAY)["sound_checked"] is True


def test_a_file_in_an_import_folder_that_is_away_now_is_offline_or_in_a_folder_not_found():
    mine = e("lossless", path="/Volumes/Example Drive/Music/x.wav", online=True)
    other = e("lossless", path="/Volumes/Example Drive 2/x.wav", online=True)
    file_state = lambda entry, away, **kw: views.track_detail("t1", entry, [], TODAY, away=away, **kw)["file_state"]
    unplugged, renamed = {"/Volumes/Example Drive": "unmounted"}, {"/Volumes/Example Drive": "missing"}
    assert file_state(mine, unplugged) == "offline" and file_state(mine, renamed) == "folder_missing"
    assert file_state(other, unplugged) == "here"  # another folder, same name start
    assert file_state(mine, {}) == "here" and file_state(mine, None) == "here"
    stored = e("lossless", path="/Volumes/Elsewhere/x.wav", online=False)
    assert file_state(stored, unplugged) == "offline"  # a stored 0 stays offline
    assert file_state(e("missing"), unplugged) == "no_file"  # no file, nothing away
    inner = {"/Volumes/Example Drive": "unmounted", "/Volumes/Example Drive/Music": "missing"}
    assert file_state(mine, inner) == "folder_missing"  # the innermost watched folder decides
    assert file_state(mine, renamed, exists=False) == "folder_missing"  # the folder comes before the file


def test_library_rows_say_whether_their_file_is_here_offline_or_in_a_folder_not_found():
    st = {"tracks": {"local:1": own(path="/Volumes/Example Stick/Music/a.aiff"),
                     "local:2": {**own(path="/Volumes/Example Stick/Music/b.aiff"), "online": False},
                     "local:3": own(path="/Users/you/Old Music/c.aiff"),
                     "t1": e("lossless")}}

    def states(away):
        return {r["track_id"]: r["file_state"] for r in views.library(st, "all", None, "", "all", "title", away=away, today=TODAY, lines=[])["rows"]}

    # no folder away: only the row a scan stored as offline is, read as the panel reads it (file_state)
    assert states(None) == {"local:1": "here", "local:2": "offline", "local:3": "here",
                            "t1": "here"}
    assert states({"/Volumes/Example Stick/Music": "unmounted"}) == {
        "local:1": "offline", "local:2": "offline", "local:3": "here", "t1": "here"}
    assert states({"/Users/you/Old Music": "missing"}) == {
        "local:1": "here", "local:2": "offline", "local:3": "folder_missing", "t1": "here"}
    # decided per folder: a row never asks whether its own file is there, so "file_missing" stays the panel's
    assert "file_missing" not in states({"/Volumes/Example Stick/Music": "missing"}).values()

# --- crates (plan library stage 5, D8) ---

W = "/Volumes/Example Drive/Crates"
OTHER = "/Users/dj/Music/Sets"


def under(root, *folders):
    return [f"{root}/{folder}/Example Artist - Song.aiff" for folder in folders]


def crate_rows(files, watched=(W,), overrides=None, root=W):
    return views.crates(files, list(watched), overrides or {})[root]["crates"]


def test_a_crate_is_a_folder_that_holds_a_file_and_a_wrapper_gets_no_row():
    files = [f"{W}/Example Artist - Root.aiff", *under(W, "Old Sets/Bounce", "Old Sets/Bounce/Peak", "Techno")]
    got = views.crates(files, [W], {})[W]
    assert [(c["label"], c["files"], c["has_crates"]) for c in got["crates"]] == [
        ("Bounce", 2, True), ("Bounce › Peak", 1, False), ("Techno", 1, False)]  # "Old Sets" holds no file itself
    assert (got["too_many"], got["crate_count"]) == (False, 3)
    assert [c["tip"] for c in got["crates"]] == ["Crates › Old Sets › Bounce", "Crates › Old Sets › Bounce › Peak",
                                                 "Crates › Techno"]
    assert [c["path"] for c in got["crates"]][0] == f"{W}/Old Sets/Bounce"


def test_files_in_the_watched_folder_itself_belong_to_no_crate():
    got = views.crates([f"{W}/Example Artist - Song.aiff"], [W], {})
    assert got == {W: {"too_many": False, "crate_count": 0, "crates": []}}
    assert views.crates([], [W, OTHER], {}) == {W: got[W], OTHER: got[W]}  # every watched folder has its entry


def test_crates_count_the_files_at_or_below_them_and_a_prefix_is_not_a_parent():
    files = under(W, "Hard", "Hard", "Hard/2019", "Hard 2")
    assert [(c["label"], c["files"]) for c in crate_rows(files)] == [("Hard", 3), ("Hard 2", 1), ("Hard › 2019", 1)]


def test_a_crate_in_a_crate_reads_its_nearest_crate_ancestor_then_its_own_name():
    files = under(W, "Hardtechno", "Hardtechno/2019", "Hardtechno/2019/Peak", "Wrapper/Deep/House")
    assert [c["label"] for c in crate_rows(files)] == [
        "2019 › Peak", "Hardtechno", "Hardtechno › 2019", "House"]  # a wrapper in the way changes nothing


def test_crates_sharing_a_name_read_with_their_parent_folder_in_one_watched_folder_and_in_two():
    files = under(W, "Old Sets/Bounce", "New Sets/Bounce", "Techno") + under(OTHER, "bounce", "Tech")
    got = views.crates(files, [W, OTHER], {})
    assert [c["label"] for c in got[W]["crates"]] == ["Bounce · New Sets", "Bounce · Old Sets", "Techno"]
    assert [c["label"] for c in got[OTHER]["crates"]] == ["bounce · Sets", "Tech"]  # fold-equal across watched folders
    # a crate inside another crate has a many-name label and is not compared with the single-name ones
    nested = under(W, "Bounce", "Bounce/Peak", "Peak")
    assert [c["label"] for c in crate_rows(nested)] == ["Bounce", "Bounce › Peak", "Peak"]


@pytest.mark.parametrize("name", ["②", "2²", "٣"])
def test_a_folder_named_with_a_digit_sign_that_is_no_number_is_listed(name):
    rows = crate_rows(under(W, name, "b"))
    assert sorted(c["label"] for c in rows) == sorted([name, "b"])


def test_crates_come_in_natural_case_folded_label_order():
    files = under(W, "Set 10", "set 2", "Set 1", "Zeta", "alpha")
    assert [c["label"] for c in crate_rows(files)] == ["alpha", "Set 1", "set 2", "Set 10", "Zeta"]


def test_a_label_never_changes_with_what_is_hidden():
    files = under(W, "Old Sets/Bounce", "New Sets/Bounce")
    shown = crate_rows(files)
    hidden = crate_rows(files, overrides={f"{W}/Old Sets/Bounce": False})
    assert [c["label"] for c in hidden] == [c["label"] for c in shown] == ["Bounce · New Sets", "Bounce · Old Sets"]
    assert [c["hidden"] for c in shown] == [False, False]
    assert [c["hidden"] for c in hidden] == [False, True]
    assert crate_rows(files, overrides={f"{W}/Old Sets/Bounce": True})[1]["hidden"] is False


def test_more_than_25_crates_make_a_too_many_folder_with_every_crate_hidden_unless_switched_on():
    folders = [f"Crate {i:02d}" for i in range(26)]
    got = views.crates(under(W, *folders), [W], {f"{W}/Crate 03": True, f"{W}/Crate 04": False})[W]
    assert (got["too_many"], got["crate_count"], len(got["crates"])) == (True, 26, 26)
    assert {c["name"] for c in got["crates"] if not c["hidden"]} == {"Crate 03"}
    exactly = views.crates(under(W, *folders[:25]), [W], {})[W]
    assert (exactly["too_many"], any(c["hidden"] for c in exactly["crates"])) == (False, False)


def test_a_few_thousand_crates_are_worked_out_in_linear_time():
    # 3000 flat crates, 30 of them with one more inside: the quadratic version took over a minute here, this under a
    # second; the result is checked as well, so a fast wrong answer fails too
    folders = [f"Crate {i:04d}" for i in range(3000)]
    nested = [f"{f}/Inner" for f in folders[:30]]
    start = time.monotonic()
    rows = crate_rows(under(W, *folders, *nested))
    assert time.monotonic() - start < 3
    assert len(rows) == 3030
    assert {r["name"] for r in rows if r["has_crates"]} == set(folders[:30])
    assert not any(r["has_crates"] for r in rows if r["name"] == "Inner" or r["name"] in folders[30:])


def test_a_file_under_two_watched_folders_belongs_to_the_deeper_one():
    inner = f"{W}/Deep"
    got = views.crates(under(inner, "A"), [W, inner], {})
    assert [c["label"] for c in got[W]["crates"]] == [] and [c["tip"] for c in got[inner]["crates"]] == ["Deep › A"]


# --- the sidebar's records, Favourites and watched folders (D3, D5, I4) ---

def record(*tokens, service="spotify"):
    return PlaylistRecord(service, "2026-10-30T10:00:00", tuple(
        RecordedTrack(i, t, "Artist", f"Title {t}", 180000) for i, t in enumerate(tokens, start=1)))


def test_a_playlists_songs_are_the_distinct_songs_of_its_record_and_unread_is_none():
    st = state(a=e(folder="A"), b=e(folder="A", aliases=["sp-b"]), c=e("missing", folder="A"))
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
             Row("B", "https://open.spotify.com/playlist/3DiscjockeyExampleList"),
             Row("C", "https://open.qobuz.com/playlist/900000001", enabled=False),
             Row("D", "https://open.qobuz.com/playlist/900000002")]
    refs = [r.ref for r in lines]
    records = {refs[0]: record("a", "sp-b", "b", "a", "c", "unknown", "unknown"), refs[1]: record(),
               refs[2]: record("a", service="qobuz")}
    out = views.sidebar(st, lines, 0, records=records)["playlists"]
    # a listed twice, "sp-b" is b's alias, "unknown" has no song yet but is one row of the view: a, b, c, unknown
    assert [p["songs"] for p in out] == [4, 0, 1, None]
    assert [p["enabled"] for p in out] == [True, True, False, True]  # a switched-off playlist keeps its number


def test_the_watched_folders_come_by_name_with_place_files_state_and_crates():
    lib = WatchedFolder(1, Path("/m/Library"), "library")
    crates_ = WatchedFolder(2, Path(W), "import")
    sets = WatchedFolder(3, Path(OTHER), "import")
    st = state(a=e(folder="A"), **{
        "local:1": own(path=f"{W}/Hard/Example Artist - Song.aiff"), "local:2": own(path=f"{W}/Example Artist - B.aiff"),
        "local:3": own(path=f"{OTHER}/House/2019/Example Artist - C.aiff"),
        "local:4": own(path=f"{W}Extra/Example Artist - D.aiff")})  # "Crates" is not a parent of "CratesExtra"
    out = views.sidebar(st, [], 0, watched=[lib, crates_, sets], away={2: "unmounted"})["watched"]
    assert [(w["name"], w["place"], w["files"], w["state"], w["too_many"], w["crate_count"]) for w in out] == [
        ("Crates", "Example Drive › Crates", 2, "offline", False, 1), ("Sets", "~/Music/Sets", 1, "here", False, 1)]
    assert out[0]["crates"] == [{"path": f"{W}/Hard", "label": "Hard", "name": "Hard", "tip": "Crates › Hard",
                                 "files": 1, "hidden": False, "has_crates": False, "target": f"folder:{W}/Hard",
                                 "tip_text": "Crates › Hard\n1 track\nOffline: connect the drive",
                                 "state_text": "Offline: connect the drive", "search_words": "", "favourite": False,
                                 "reveal_path": None, "around": [{"target": f"folder:{W}", "name": "Crates"}]}]
    assert [w["state_text"] for w in out] == ["Offline: connect the drive", None]
    assert views.sidebar(st, [], 0, watched=[sets], away={3: "missing"})["watched"][0]["state"] == "folder_missing"
    assert views.sidebar(st, [], 0)["watched"] == []  # no library.db: nothing watched


def test_place_words_a_folder_as_the_watched_folder_list_does():
    assert views.place("/Users/dj/Music/Sets") == "~/Music/Sets"
    assert views.place("/Users/dj") == "~" and views.place("/Users/dj/") == "~"
    assert views.place("/Volumes/Example Drive") == "Example Drive"
    assert views.place("/Volumes/Example Drive/Music/Old") == "Example Drive › Music/Old"
    assert views.place("/srv/music/Old") == "/srv/music/Old"


def test_favourites_resolve_in_their_stored_order_and_a_gone_key_is_left_out():
    crate = WatchedFolder(2, Path(W), "import")
    st = state(a=e(folder="A"), b=e(folder="Zeta"), c=e(folder="Hard_Bounce"),
               **{"local:1": own(path=f"{W}/Old Sets/Hard/Example Artist - Song.aiff"),
                  "local:2": own(path=f"{W}/Old Sets/Hard/Peak/Example Artist - B.aiff")})
    lines = [Row("Hard_Bounce", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd", enabled=False)]
    ref = lines[0].ref
    keys = [f"folder:{W}/Old Sets/Hard/Peak", "folder:Library/Zeta", f"playlist:{ref}", "playlist:qobuz:1",
            "folder:Library/Gone", f"folder:{W}", "folder:Library/Zeta", "folder:Library/Hard_Bounce"]
    out = views.sidebar(st, lines, 0, records={ref: record("c", "x")}, favourites=keys, watched=[crate],
                        away={2: "unmounted"}, overrides={f"{W}/Old Sets/Hard/Peak": False})["favourites"]
    assert [(f["key"], f["kind"], f["name"], f["count"], f["path"], f["state"]) for f in out] == [
        (f"folder:{W}/Old Sets/Hard/Peak", "folder", "Hard › Peak", 1, f"{W}/Old Sets/Hard/Peak", "offline"),
        ("folder:Library/Zeta", "folder", "Zeta", 1, "Library/Zeta", "here"),
        (f"playlist:{ref}", "playlist", "Hard_Bounce", 2, None, "here"),
        (f"folder:{W}", "folder", "Crates", 2, W, "offline")]  # a hidden crate and a folder in use stay as they are
    assert out[2]["service"] == "spotify" and out[2]["enabled"] is False
    assert views.sidebar(st, lines, 0, favourites=[f"playlist:{ref}"])["favourites"][0]["count"] is None  # never read


def test_every_row_has_its_own_key_and_they_are_the_keys_a_save_checks():
    outer, inner = WatchedFolder(2, Path(W), "import"), WatchedFolder(3, Path(f"{W}/Mix/Deep"), "import")
    st = state(a=e(folder="A"), b=e(folder="Zeta"), **{
        "local:1": own(path=f"{W}/Mix/Example Artist - A.aiff"), "local:2": own(path=f"{W}/Mix/Deep/Example Artist - B.aiff"),
        "local:3": own(path=f"{W}/Mix/Deep/Sets/Example Artist - C.aiff")})
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")]
    sb = views.sidebar(st, lines, 0, watched=[outer, inner])
    rows = [*sb["playlists"], *sb["library_folders"], *sb["watched"], *(c for w in sb["watched"] for c in w["crates"])]
    targets = [r["target"] for r in rows]
    assert len(targets) == len(set(targets))
    assert set(targets) == views.sidebar_targets(st, lines, [outer, inner])[0]
    # the inner watched folder is its own row, no crate of the outer one, whose counts still hold its files
    assert [(w["name"], [(c["label"], c["files"]) for c in w["crates"]]) for w in sb["watched"]] == [
        ("Crates", [("Mix", 3)]), ("Deep", [("Sets", 1)])]


def test_a_switched_off_playlist_is_dimmed_and_an_away_folder_is_not():
    folder = WatchedFolder(2, Path(W), "import")
    st = state(**{"local:1": own(path=f"{W}/Hard/Example Artist - Song.aiff")})
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd", enabled=False)]
    keys = [f"playlist:{lines[0].ref}", f"folder:{W}"]
    sb = views.sidebar(st, lines, 0, watched=[folder], away={2: "unmounted"}, favourites=keys)
    assert (sb["playlists"][0]["dim"], sb["playlists"][0]["dim_text"]) == (True, "switched off")
    assert [(f["dim"], f["dim_text"], f["state_text"]) for f in sb["favourites"]] == [
        (True, "switched off", None), (False, None, "Offline: connect the drive")]


def test_a_song_of_a_switched_off_playlist_reads_the_same_in_the_table_and_in_the_details():
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd", enabled=False)]
    records = {lines[0].ref: record("t1")}
    st = state(t1=e(in_playlists=False))  # as a sync with the line off leaves it
    for view, key in (("all", None), ("playlist", "A"), ("unlisted", None)):
        [row] = lib_of(st, view, key, lines=lines, records=records)["rows"]
        assert (row["playlists"], row["dim"], row["dim_text"]) == (["A"], True, "Its playlist is switched off")
    assert views.song_playlists("t1", st, lines, records) == ["A"]
    assert views.song_playlists("t1", st, lines, {}) is None  # nothing read yet


def test_a_song_held_by_its_question_waits_for_the_answer_not_for_a_sync():
    st = state(g=e("missing", folder="Hard_Bounce", last_attempt="2026-10-17"))
    records = {LINES[0].ref: record("g", "new")}
    lib = views.library(st, "playlist", "Hard_Bounce", "", "all", None, today=TODAY, lines=LINES, records=records,
                        held={"g", "new"})
    for row in lib["rows"]:  # a song with a record that found nothing, and one with no record yet
        assert (row["wait"], row["next_try"], row["next_try_text"], row["in_todo"]) == ("waiting", None, None, True)
        assert row["wait_mark"] == {"tone": "quiet", "text": "Waiting", "tip_text": "Waits for your answer in To-do"}
        assert row["no_file_text"] == ("To-do asks whether a file of yours is this song. It downloads only if you "
                                       "answer no.")


def test_every_row_says_whether_it_is_a_favourite():
    folder = WatchedFolder(2, Path(W), "import")
    st = state(a=e(folder="A"), b=e(folder="Zeta"), **{"local:1": own(path=f"{W}/Hard/Example Artist - Song.aiff"),
                                                        "local:2": own(path=f"{W}/House/Example Artist - Song.aiff")})
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")]
    pinned = [f"playlist:{lines[0].ref}", f"folder:{W}/House", "folder:Library/Zeta", "folder:Library/Gone"]
    sb = views.sidebar(st, lines, 0, watched=[folder], favourites=pinned)
    rows = [*sb["playlists"], *sb["library_folders"], *sb["watched"], *(c for w in sb["watched"] for c in w["crates"])]
    assert {r["target"] for r in rows if r["favourite"]} == {f["key"] for f in sb["favourites"]} == set(pinned[:3])
    assert [r["favourite"] for r in views.sidebar(st, lines, 0, watched=[folder])["playlists"]] == [False]


def test_a_playlist_with_no_folder_yet_has_nothing_to_show_in_finder():
    st = state(a=e(folder="Zeta"))
    lines = [Row("A", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd"),
             Row("B", "https://open.spotify.com/playlist/3DiscjockeyExampleList")]
    keys = [f"playlist:{r.ref}" for r in lines] + ["folder:Library/Zeta"]
    sb = views.sidebar(st, lines, 0, favourites=keys, unmade={"B"})
    assert [p["reveal_path"] for p in sb["playlists"]] == ["Library/A", None]
    assert [f["reveal_path"] for f in sb["favourites"]] == ["Library/A", None, "Library/Zeta"]


def test_a_crates_search_words_are_the_folders_between_it_and_its_watched_folder():
    found = views.crates([f"{W}/Albums/Aphex/Night Tapes/x.mp3", f"{W}/Bounce/y.mp3"], [W], {})[W]["crates"]
    assert [(c["label"], c["search_words"]) for c in found] == [("Bounce", ""), ("Night Tapes", "Albums Aphex")]


def test_a_watched_folders_path_is_the_same_text_in_the_sidebar_and_in_settings(tmp_path):
    """Added with a decomposed name (as some drives spell it): stored NFC, and both answers send what is stored."""
    from discjockey import db
    music = tmp_path / "Music" / "Discjockey"
    (music / "Library").mkdir(parents=True)
    folder = tmp_path / "Cafe\u0301 Sets"
    folder.mkdir()
    db_file = tmp_path / "library.db"
    db.create(db_file, {"tracks": {}}, library=music / "Library", facts=lambda path: None, now=datetime(2026, 1, 1))
    with db.connect(db_file) as conn:
        db.add_watched_folder(conn, Path(f"{folder}/"), datetime(2026, 1, 1))
        rows = db.watched_folders(conn)
    [side] = views.sidebar(state(), [], 0, watched=rows)["watched"]
    settings = views.watched_folders(rows, {}, {}, {}, [], 0, False, None, str(tmp_path))["folders"][1]
    assert side["path"] == settings["path"] == str(rows[1].path)
    assert side["path"].endswith("/Caf\u00e9 Sets")


def test_a_favourite_says_its_rows_tooltip_but_a_hidden_crates_leaves_out_that_it_is_hidden():
    folder = WatchedFolder(2, Path(W), "import")
    st = state(**{"local:1": own(path=f"{W}/Hard/Example Artist - Song.aiff")})
    sb = views.sidebar(st, [], 0, watched=[folder], favourites=[f"folder:{W}/Hard", f"folder:{W}"],
                       overrides={f"{W}/Hard": False})
    crate, watched = sb["watched"][0]["crates"][0], sb["watched"][0]
    assert crate["tip_text"] == "Crates › Hard\n1 track\nHidden from the sidebar: Settings brings it back"
    assert [f["tip_text"] for f in sb["favourites"]] == ["Crates › Hard\n1 track", watched["tip_text"]]
    assert [f["hidden"] for f in sb["favourites"]] == [True, False]  # a hidden crate has no switch of its own
    assert watched["tip_text"] == f"{views.place(W)}\n1 track · 0 of 1 folders shown"


# --- the playlist and folder views (plan library stage 5, B3: D6, D9-D12, I4) ---

TECHNO = Row("Techno", "https://open.spotify.com/playlist/37i9dQZF1DX0XUsuxWHRQd")
HOUSE = Row("House", "https://open.qobuz.com/playlist/900000001", enabled=False)


def mine(path, status="lossless", artist="Ann", title="Song", **kw):
    """An own file the import found (`own`), named, with its place marked as the import's."""
    return {**own(status, path=path, **kw), "artist": artist, "title": title, "placed_by": "import"}


def song(folder, name, path, **kw):
    return e(folder=folder, artist="Example Artist", title=name, path=path, **kw)


def playlist_state():
    """Techno holds a (own folder), b (in not_lossless/ of Techno), c (sits in House's folder), g (not found); d sits in
    Techno's folder but the playlist doesn't hold it; h sits in House's folder and House holds it."""
    return state(
        a=song("Techno", "One", "Library/Techno/Example Artist - One.aiff", aliases=["alias-a"]),
        b=song("Techno", "Two", "Library/Techno/not_lossless/Example Artist - Two.mp3", status="not_lossless", cutoff=20000),
        c=song("Techno", "Three", "Library/House/Example Artist - Three.aiff"),
        d=song("Techno", "Four", "Library/techno/Example Artist - Four.aiff"),
        g=e("missing", folder="Techno", artist="Example Artist", title="Gone"),
        h=song("House", "Five", "Library/House/Example Artist - Five.aiff"))


def techno_records():
    # alias-a is a's alias and a again at 7, b and c once, g has no file, "unheard" is no song of the library yet
    return {TECHNO.ref: record("a", "b", "alias-a", "c", "g", "unheard", "a"), HOUSE.ref: record("h", "a", service="qobuz")}


def playlist_view(st=None, key="Techno", query="", filt="all", sort=None, **kw):
    return views.library(st or playlist_state(), "playlist", key, query, filt, sort, today=TODAY, lines=[TECHNO, HOUSE],
                         records=kw.pop("records", techno_records()), **kw)


def test_a_playlist_lists_its_songs_in_order_each_once_with_a_row_for_a_song_without_a_file():
    out = playlist_view()
    assert [(r["track_id"], r["position"], r["file_state"]) for r in out["rows"]] == [
        ("a", 1, "here"), ("b", 2, "here"), ("c", 4, "here"), ("g", 5, "no_file"), ("unheard", 6, "no_file")]
    assert (out["view"], out["key"], out["folder"], out["title"], out["folder_kind"]) == (
        "playlist", "Techno", "Techno", "Techno", None)
    assert (out["read_at"], out["enabled"], out["service"], out["empty"]) == ("2026-10-30T10:00:00", True, "spotify", None)
    assert views.library(playlist_state(), "playlist", "house", "", "all", None, today=TODAY, lines=[TECHNO, HOUSE],
                         records=techno_records())["enabled"] is False


def test_a_song_without_a_file_waits_or_is_not_found():
    rows = {r["track_id"]: r for r in playlist_view()["rows"]}
    assert (rows["g"]["wait"], rows["unheard"]["wait"], rows["a"]["wait"]) == ("not_found", "waiting", None)
    waiting = rows["unheard"]  # the record's own words stand in for the song
    assert (waiting["artist"], waiting["title"], waiting["duration_s"], waiting["quality"]) == (
        "Artist", "Title unheard", 180.0, "missing")
    assert (waiting["place"], waiting["path"], waiting["cover_url"], waiting["playlists"]) == (None, None, None, ["Techno"])
    assert rows["g"]["playlists"] == ["Techno"] and rows["g"]["title"] == "Gone"  # the library's own naming


def test_a_not_found_row_says_when_it_is_looked_for_again_and_no_other_row_does():
    st = playlist_state()
    st["tracks"]["g"]["last_attempt"] = "2026-11-01T10:00:00"
    rows = {r["track_id"]: r for r in playlist_view(st)["rows"]}
    due = (date(2026, 11, 1) + views.timedelta(days=views.WAIT_DAYS)).isoformat()
    assert (rows["g"]["next_try"], rows["unheard"]["next_try"], rows["a"]["next_try"]) == (due, None, None)
    del st["tracks"]["g"]["last_attempt"]  # never looked yet: the next sync does
    assert {r["track_id"]: r for r in playlist_view(st)["rows"]}["g"]["next_try"] == "next_sync"
    assert views.next_check(st["tracks"]["g"] | {"last_attempt": "2026-11-01"}, date.fromisoformat(due)) == "next_sync"
    assert views.next_check(st["tracks"]["g"] | {"last_attempt": "2026-11-01"}, date(2026, 11, 2)) == due
    out = views.library(st, "all", None, "", "all", None, today=TODAY, lines=[TECHNO, HOUSE])
    assert all(r["next_try"] is None for r in out["rows"])


def test_a_file_outside_the_playlists_folder_says_where_it_sits_and_the_rest_says_nothing():
    rows = {r["track_id"]: r for r in playlist_view()["rows"]}
    assert (rows["a"]["place"], rows["b"]["place"], rows["c"]["place"]) == (None, None, "House")  # not_lossless/ is inside


def test_the_files_of_the_playlists_folder_it_does_not_hold_come_below_as_also():
    out = playlist_view()
    assert [(r["track_id"], r["position"], r["place"]) for r in out["also"]] == [("d", None, None)]  # "techno" is "Techno"
    assert views.library(playlist_state(), "all", None, "", "all", None, today=TODAY, lines=[])["also"] is None
    assert [r["track_id"] for r in playlist_view(sort="-title")["also"]] == ["d"]


def test_a_view_offers_its_button_exactly_when_all_would_act_on_a_file_whatever_the_search_or_filter():
    """`has_files` is the view's own rows; the header's button goes by `library_files`, `also` files included."""
    lines = [TECHNO, HOUSE]
    cases = [("all", None, {}), ("unlisted", None, {}), ("playlist", "Techno", {}),
             ("playlist", "Techno", {"records": {}}),  # never read: only the files under "Also in this folder"
             ("playlist", "Nowhere", {}), ("folder", "Library/Nothing", {})]
    for view, key, more in cases:
        records = more.get("records", techno_records())
        out = views.library(playlist_state(), view, key, "zzz", "weak", None, today=TODAY, lines=lines, records=records)
        files = views.library_files(playlist_state(), view, key, lines=lines, records=records).keys
        assert bool(actions.library_actions(out)) == out["has_any_file"] == bool(files), (view, key, more)
    only_also = playlist_view(records={})
    assert (only_also["has_files"], only_also["has_any_file"]) == (False, True)
    assert [a["command"] for a in actions.library_actions(only_also)] == ["aiff convert --all --in playlist:Techno"]


def test_a_playlists_summary_and_quality_chips_count_its_rows_with_a_file_and_the_search_narrows_rows_and_also():
    out = playlist_view()
    assert out["summary"]["tracks"] == 3 and out["summary"]["by_quality"]["lossless"] == 2
    assert out["chips"] == {"all": 5, "lossless": 2, "good_lossy": 1, "weak": 0, "fake": 0, "upgrade_ready": 0}
    assert out["subtitle"] == ["Spotify playlist", "3 tracks", "Library › Techno"]
    hit = playlist_view(query="four")
    assert ([r["track_id"] for r in hit["rows"]], [r["track_id"] for r in hit["also"]]) == ([], ["d"])
    assert hit["chips"]["all"] == 0 and hit["summary"]["tracks"] == 3 and hit["empty"] is None
    lossy = playlist_view(filt="good_lossy")  # a quality filter leaves out the rows without a file, and the lossless also
    assert ([r["track_id"] for r in lossy["rows"]], lossy["also"]) == (["b"], [])
    nothing = playlist_view(query="zzz")
    assert (nothing["rows"], nothing["also"], nothing["empty"]) == ([], [], "no_match")


def test_a_playlist_sorts_by_its_own_order_and_other_views_fall_back_to_artist():
    assert [r["track_id"] for r in playlist_view(sort="-order")["rows"]] == ["unheard", "g", "c", "b", "a"]
    out = views.library(playlist_state(), "all", None, "", "all", "order", today=TODAY, lines=[TECHNO, HOUSE])
    assert [r["title"] for r in out["rows"]] == sorted(r["title"] for r in out["rows"])  # artist, then title


def test_every_row_names_the_playlists_that_hold_the_song_in_playlists_txt_order():
    out = views.library(playlist_state(), "all", None, "", "all", "title", today=TODAY, lines=[TECHNO, HOUSE], records=techno_records())
    assert {r["track_id"]: r["playlists"] for r in out["rows"]} == {
        "a": ["Techno", "House"], "b": ["Techno"], "c": ["Techno"], "d": [], "h": ["House"]}


def test_a_playlist_never_read_has_no_rows_but_its_folders_files_and_one_that_is_gone_says_so():
    never = playlist_view(records={})
    assert (never["rows"], never["read_at"], never["empty"], never["subtitle"]) == (
        [], None, None, ["Spotify playlist", "not read yet"])
    assert {r["track_id"] for r in never["also"]} == {"a", "b", "d"}
    gone = playlist_view(key="Nowhere")
    assert (gone["empty"], gone["rows"], gone["also"], gone["subtitle"], gone["read_at"]) == ("gone", [], None, [], None)
    read_empty = playlist_view(records={TECHNO.ref: record()})
    assert (read_empty["rows"], read_empty["read_at"]) == ([], "2026-10-30T10:00:00")


def test_all_tracks_and_not_in_a_playlist_say_where_each_file_sits():
    folder = f"{W}/Hard/2019"
    st = state(a=song("Techno", "One", "Library/Techno/Example Artist - One.aiff"),
               b=song("Techno", "Two", "Library/techno/not_lossless/Example Artist - Two.mp3"),
               **{"local:1": mine(f"{folder}/Example Artist - A.aiff"),
                  "local:2": mine(f"{W}/Example Artist - B.aiff"), "local:6": mine(f"{W}/Hard/Example Artist - F.aiff"),
                  "local:3": mine(f"{OTHER}/Bounce/Example Artist - C.aiff"),
                  "local:4": mine(f"{W}/Old Sets/Bounce/Example Artist - D.aiff"),
                  "local:5": mine(f"{W}/Wrap/Deep/Example Artist - E.aiff")})
    imports = [WatchedFolder(2, Path(W), "import"), WatchedFolder(3, Path(OTHER), "import")]
    out = views.library(st, "all", None, "", "all", "title", today=TODAY, lines=[TECHNO], watched=imports)
    assert {r["track_id"]: r["place"] for r in out["rows"]} == {
        "a": "Techno", "b": "Techno", "local:1": "Crates › Hard › 2019", "local:2": "Crates", "local:6": "Crates › Hard", "local:3": "Sets › Bounce · Sets",
        "local:4": "Crates › Bounce · Old Sets", "local:5": "Crates › Deep"}
    unlisted = views.library(st, "unlisted", None, "", "all", "title", today=TODAY, lines=[TECHNO], watched=imports)
    assert {r["track_id"] for r in unlisted["rows"]} == {f"local:{i}" for i in range(1, 7)}
    assert unlisted["rows"][0]["place"] is not None


WATCHED = [WatchedFolder(1, Path("/m/Library"), "library"), WatchedFolder(2, Path(W), "import")]


def folder_state():
    return state(
        t=song("Techno", "One", "Library/Techno/Example Artist - One.aiff"),
        n=song("Techno", "Two", "Library/Techno/not_lossless/Example Artist - Two.mp3", status="not_lossless", cutoff=20000),
        x=song("Technology", "Three", "Library/Technology/Example Artist - Three.aiff"),
        **{"local:1": mine(f"{W}/Hard/2019/Example Artist - A.aiff", title="A"),
           "local:2": mine(f"{W}/Hard/Example Artist - B.aiff", title="B"),
           "local:3": mine(f"{W}/Example Artist - C.aiff", title="C"),
           "local:4": mine(f"{W}Extra/Example Artist - D.aiff"),
           "local:5": mine(f"{W}/Wrap/Deep/Example Artist - E.aiff", title="E")})


def folder_view(key, st=None, **kw):
    return views.library(st or folder_state(), "folder", key, "", "all", "title", today=TODAY, lines=[TECHNO], watched=WATCHED, **kw)


def test_a_watched_folder_lists_what_lies_at_or_below_it_with_each_files_crate():
    out = folder_view(W)
    assert (out["folder_kind"], out["title"], out["view"], out["key"], out["empty"]) == ("watched", "Crates", "folder", W, None)
    assert {r["track_id"]: r["subfolder"] for r in out["rows"]} == {
        "local:1": "Hard › 2019", "local:2": "Hard", "local:3": "", "local:5": "Deep"}  # "" = the folder itself
    assert out["subtitle"] == ["4 tracks", "3 folders with music", views.place(W)]
    assert out["summary"]["tracks"] == 4 and out["also"] is None


def test_a_crate_lists_its_files_with_the_path_below_it_and_a_deeper_route_still_has_its_view():
    hard = folder_view(f"{W}/Hard")
    assert (hard["folder_kind"], hard["title"], hard["subtitle"]) == ("crate", "Hard", ["2 tracks", "Crates › Hard"])
    assert {r["track_id"]: r["subfolder"] for r in hard["rows"]} == {"local:1": "2019", "local:2": ""}
    wrapper = folder_view(f"{W}/Wrap")  # no crate itself, but a route to it still shows what lies below
    assert (wrapper["folder_kind"], wrapper["title"], wrapper["empty"]) == ("crate", "Wrap", None)
    assert [(r["track_id"], r["subfolder"]) for r in wrapper["rows"]] == [("local:5", "Deep")]
    assert folder_view(f"{W}/Hard/2019")["title"] == "Hard › 2019"  # a crate in a crate reads as its label


def test_a_folder_is_found_by_path_prefix_with_a_boundary_and_by_nfc():
    assert [r["track_id"] for r in folder_view("Library/Techno")["rows"]] == ["t", "n"]  # not Technology
    assert folder_view(f"{W}/Hard/")["summary"]["tracks"] == 2  # a closing slash is the same folder
    umlaut = unicodedata.normalize("NFC", "Süß")
    st = state(**{"local:1": mine(f"{W}/{umlaut}/Example Artist - A.aiff")})
    nfd = unicodedata.normalize("NFD", f"{W}/{umlaut}")
    assert nfd != f"{W}/{umlaut}"
    assert [r["track_id"] for r in folder_view(nfd, st)["rows"]] == ["local:1"]
    assert folder_view(nfd, st)["title"] == umlaut


def test_not_lossless_under_a_library_folder_is_never_a_subfolder():
    out = folder_view("Library/Techno")
    assert (out["folder_kind"], out["subtitle"]) == ("library", ["2 tracks", "Library › Techno"])
    assert {r["track_id"]: (r["subfolder"], r["place"]) for r in out["rows"]} == {"t": (None, "Techno"), "n": (None, "Techno")}
    assert views.library(folder_state(), "folder", "Library/Techno", "", "all", "title", today=TODAY, lines=[],
                         watched=WATCHED)["subtitle"] == ["2 tracks", "no playlist uses it", "Library › Techno"]
    assert folder_view("Library/Techno/not_lossless")["folder_kind"] == "library"  # still a view, never a crate


def test_a_folder_that_is_not_there_any_more_is_gone_and_an_empty_watched_folder_is_not():
    for key in ("Library/Nowhere", f"{W}Extra", "/Somewhere/else", f"{W}/Hard/2020", "Library", ""):
        out = folder_view(key)
        assert (out["empty"], out["rows"], out["subtitle"], out["folder_kind"] in (None, "crate", "library")) == (
            "gone", [], [], True), key
    assert folder_view("/Somewhere/else")["folder_kind"] is None
    empty = folder_view(W, state(t=song("Techno", "One", "Library/Techno/Example Artist - One.aiff")))
    assert (empty["empty"], empty["rows"], empty["folder_kind"]) == ("no_match", [], "watched")
    assert empty["subtitle"] == ["0 tracks", views.place(W)]  # no folders with music: that part is left out


def test_an_offline_folder_keeps_its_files_and_says_so_second():
    out = folder_view(f"{W}/Hard", away={W: "unmounted"})
    assert {r["file_state"] for r in out["rows"]} == {"offline"}
    assert out["subtitle"] == ["2 tracks", "Offline: connect the drive", "Crates › Hard"]
    assert folder_view(W, away={W: "missing"})["subtitle"][1] == "Folder not found"
    assert folder_view("Library/Techno", away={W: "missing"})["subtitle"] == ["2 tracks", "Library › Techno"]  # not that one


def test_a_folder_of_own_files_in_no_playlist_counts_its_lossy_files_and_has_nothing_in_the_to_do_list():
    st = state(**{"local:1": mine(f"{OTHER}/Rips/Example Artist - A.mp3", "not_lossless", cutoff=20000),
                  "local:2": mine(f"{OTHER}/Rips/Example Artist - B.mp3", "not_lossless", cutoff=16000),
                  "local:3": mine(f"{OTHER}/Rips/Example Artist - C.aiff")})
    out = views.library(st, "folder", f"{OTHER}/Rips", "", "all", "title", today=TODAY, lines=[],
                        watched=[WatchedFolder(3, Path(OTHER), "import")])
    assert out["summary"]["not_lossless"] == 2 and out["summary"]["to_do"] == 0 and out["summary"]["tracks"] == 3
    assert {r["own"] for r in out["rows"]} == {True} and out["folder_kind"] == "crate"


def test_a_folder_view_searches_filters_and_counts_like_the_others():
    out = views.library(folder_state(), "folder", W, "ann", "lossless", "-title", today=TODAY, lines=[], watched=WATCHED)
    assert [r["title"] for r in out["rows"]] == ["E", "C", "B", "A"]
    assert out["summary"]["tracks"] == 4 and out["chips"]["all"] == 4


def test_track_detail_carries_the_place_it_is_given():
    assert views.track_detail("t1", e(), [], TODAY, place="Techno")["place"] == "Techno"
    assert views.track_detail("t1", e(), [], TODAY)["place"] is None


# --- stage review of step B: the browser's counts are the views' rows; the playlist's songs; hidden; the order of also ---

def browser_state():
    """Every kind of place at once: a file outside its song's folder (`far`), an own file in a Library folder no song
    uses (`local:9`) and one in a playlist's folder (`local:8`), plus the playlist and folder states."""
    return state(**playlist_state()["tracks"], **folder_state()["tracks"],
                 far=song("Techno", "Far", "Library/Loose/Example Artist - Far.aiff"),
                 **{"local:9": mine("Library/Extra/Example Artist - Own.aiff", title="Own"),
                    "local:8": mine("Library/Techno/Example Artist - Mine.aiff", title="Mine")})


def test_every_count_in_the_browser_is_the_length_of_the_rows_of_the_view_it_opens():
    st, records = browser_state(), {**techno_records(), TECHNO.ref: record("a", "b", "far", "g", "unheard", "a")}
    kw = dict(lines=[TECHNO, HOUSE], records=records, watched=WATCHED)
    side = views.sidebar(st, [TECHNO, HOUSE], 0, records=records, watched=WATCHED)

    def rows(view, key=None):
        return views.library(st, view, key, "", "all", None, today=TODAY, **kw)["rows"]

    assert side["all_tracks"] == len(rows("all")) and side["not_in_playlist"] == len(rows("unlisted"))
    assert [p["songs"] for p in side["playlists"]] == [len(rows("playlist", p["name"])) for p in side["playlists"]]
    assert [f["name"] for f in side["library_folders"]] == ["Extra", "Loose", "Technology"]
    assert [f["files"] for f in side["library_folders"]] == [1, 1, 1]  # `far` counts under Loose, `local:9` under Extra
    folders = [*side["library_folders"], *side["watched"], *(c for w in side["watched"] for c in w["crates"])]
    assert len(folders) > 6 and all(f["files"] == len(rows("folder", f["path"])) for f in folders)


def test_a_folder_that_holds_only_own_files_has_a_sidebar_row_and_a_file_outside_its_songs_folder_is_counted_where_it_sits():
    st = state(a=song("Techno", "One", "Library/Techno/Example Artist - One.aiff"),
               far=song("Techno", "Far", "Library/Loose/Example Artist - Far.aiff"),
               **{"local:1": mine("Library/Extra/not_lossless/Example Artist - Own.mp3", "not_lossless", cutoff=20000)})
    side = views.sidebar(st, [TECHNO], 0)
    assert [(f["path"], f["name"], f["files"]) for f in side["library_folders"]] == [
        ("Library/Extra", "Extra", 1), ("Library/Loose", "Loose", 1)]
    assert [r["track_id"] for r in views.library(st, "folder", "Library/Extra", "", "all", None, today=TODAY, lines=[TECHNO])["rows"]] == [
        "local:1"]


def test_a_playlist_view_says_how_many_of_its_songs_have_a_file_whatever_the_search_and_filter():
    out = playlist_view()
    assert out["songs"] == {"listed": 5, "with_file": 3} and out["summary"]["tracks"] == 3  # a, b, c | g, unheard
    assert playlist_view(query="one", filt="lossless")["songs"] == out["songs"]
    assert playlist_view(records={})["songs"] is None  # never read
    assert views.library(playlist_state(), "all", None, "", "all", None, today=TODAY, lines=[TECHNO])["songs"] is None
    assert views.library(playlist_state(), "playlist", "Nowhere", "", "all", None, today=TODAY, lines=[TECHNO])["songs"] is None


def test_a_playlist_views_all_chip_counts_every_row_it_lists_and_the_quality_chips_only_files():
    out = playlist_view()
    assert out["chips"]["all"] == len(out["rows"]) == out["songs"]["listed"] == 5  # 3 files + 2 songs waiting
    assert sum(out["chips"][f] for f in ("lossless", "good_lossy", "weak", "fake")) <= out["songs"]["with_file"]
    narrowed = playlist_view(query="one")
    assert narrowed["chips"]["all"] == len(narrowed["rows"])


def test_a_hidden_song_that_was_not_found_still_says_it_is_hidden_so_the_page_sends_nobody_to_the_to_do_list():
    st = state(**{**playlist_state()["tracks"], "g": {**playlist_state()["tracks"]["g"], "hidden": True}})
    rows = {r["track_id"]: r for r in playlist_view(st)["rows"]}
    assert (rows["g"]["wait"], rows["g"]["hidden"]) == ("not_found", True)
    assert {r["track_id"]: r["hidden"] for r in playlist_view()["rows"]}["g"] is False
    assert "not_found" not in [g["key"] for g in views.todo(st, None, False, {}, TODAY)["groups"]]  # nothing to open


def test_the_also_rows_come_by_artist_then_title_and_the_playlists_own_rows_keep_their_order():
    st = state(**playlist_state()["tracks"],
               e1=song("Techno", "Zed", "Library/Techno/Example Artist - Zed.aiff"),
               e2=e(folder="Techno", artist="Abe", title="Mid", path="Library/Techno/Abe - Mid.aiff"),
               e3=song("Techno", "Aaa", "Library/Techno/Example Artist - Aaa.aiff"))
    for sort in (None, "order"):
        out = playlist_view(st, sort=sort)
        assert [r["track_id"] for r in out["also"]] == ["e2", "e3", "d", "e1"]  # Abe; Example Artist: Aaa, Four, Zed
        assert [r["track_id"] for r in out["rows"]][:3] == ["a", "b", "c"]
    assert [r["track_id"] for r in playlist_view(st, sort="-order")["also"]] == ["e1", "d", "e3", "e2"]


def _df(file_id, status="lossless", cutoff=None, path=None, in_playlists=False):
    return DupFile(file_id, None, path or f"/Volumes/Example/Music/x{file_id}.aiff", status, cutoff, None, True,
                   in_playlists)


@pytest.mark.parametrize("files,pick", [
    # the better sound wins: lossless before lossy, then the higher cutoff
    ([_df(1, "not_lossless", 20000), _df(2)], (2, views.RECOMMEND_QUALITY)),
    ([_df(1, "not_lossless", 16000), _df(2, "not_lossless", 20000), _df(3, "not_lossless", 17000)],
     (2, views.RECOMMEND_QUALITY)),
    # same sound: AIFF before another format (it keeps tags)
    ([_df(1, path="/Volumes/Example/Music/x.wav"), _df(2, path="Library/A/x.aiff")], (2, views.RECOMMEND_AIFF)),
    ([_df(1, path="/Volumes/Example/Music/x.aif"), _df(2, path="/Volumes/Example/Music/x.flac")],
     (1, views.RECOMMEND_AIFF)),
    # no clear winner: same sound and format; a playlist or Library/ breaks no tie
    ([_df(1, in_playlists=True), _df(2, path="Library/A/x.aiff")], (None, None)),
    ([_df(1, path="/a/x.wav"), _df(2, path="/b/x.flac")], (None, None)),
    ([_df(1), _df(2), _df(3, "not_lossless", 20000)], (None, None)),  # the two best tie
])
def test_recommend_picks_the_file_to_keep_or_none(files, pick):
    assert views.recommend(files) == pick


def test_a_duplicate_item_carries_the_recommendation():
    st = state(**{"local:1": own(file_id=4), "local:2": own("not_lossless", cutoff=16000, file_id=5)})
    g = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    files = {g.id: [dup_file(4, "local:1"), dup_file(5, "local:2", "not_lossless", 16000)]}
    pair = views.todo(st, None, False, {}, TODAY, None, [], [g], files)["groups"][0]["items"][0]["pair"]
    assert (pair["recommended"], pair["recommended_why"]) == (4, "Recommended: best quality")


def test_sorted_by_length_a_song_with_no_length_goes_last_either_way_and_the_playlist_gives_a_missing_length():
    """Leftovers C2 (issue 29): a song without a file has duration 0 and sorted first; the playlist's length stands in."""
    st = playlist_state()
    st["tracks"]["g"]["duration_ms"] = 0  # no length stored; the playlist's record has 180 s for it
    st["tracks"]["a"]["duration_ms"] = 120000
    st["tracks"]["b"]["duration_ms"] = 300000
    st["tracks"]["c"]["duration_ms"] = 0  # a file with no length at all and no help from the playlist
    ms = {"a": 1, "b": 1, "c": None, "g": 180000, "unheard": 180000}
    recs = {TECHNO.ref: PlaylistRecord("spotify", "2026-10-30T10:00:00", tuple(
        RecordedTrack(i, t, "Artist", f"Title {t}", ms[t]) for i, t in enumerate(ms, start=1)))}
    asc = playlist_view(st, sort="length", records=recs)["rows"]
    desc = playlist_view(st, sort="-length", records=recs)["rows"]
    assert [r["track_id"] for r in asc if r["duration_s"] > 0] == ["a", "g", "unheard", "b"]
    assert [r["track_id"] for r in desc if r["duration_s"] > 0] == ["b", "g", "unheard", "a"]
    assert asc[-1]["track_id"] == desc[-1]["track_id"] == "c"


def test_todo_items_carry_the_file_state_of_their_file_like_library_rows():
    """Leftovers C2 (issue 27): an item whose file is on an ejected drive must be told apart from any other row."""
    up = {"file": "Upgrades ready/x.aiff", "alignment": {"result": "exact"}}
    st = state(**{"local:1": own("not_lossless", cutoff=16000, upgrade=up, path="/Volumes/Example Stick/Music/a.aiff"),
                  "local:2": own("not_lossless", cutoff=16000, upgrade=up, path="/Users/you/Old Music/b.aiff"),
                  "local:3": own("not_lossless", cutoff=16000, upgrade=up, path="/Users/you/Music/c.aiff"),
                  "t1": e("missing", folder="A"), "t2": e("not_lossless", cutoff=16000, folder="A")})

    def states(away=None, **kw):
        out = views.todo(st, None, False, {}, TODAY, None, away=away, **kw)
        return {i["track_id"]: i["file_state"] for g in out["groups"] for i in g["items"]}

    away = {"/Volumes/Example Stick/Music": "unmounted", "/Users/you/Old Music": "missing"}
    assert states(away) == {"local:1": "offline", "local:2": "folder_missing", "local:3": "here",
                            "t1": "no_file", "t2": "here"}
    assert states()["local:1"] == "here"
    # a question is about the user's own file, wherever the playlist song stands
    assert states(away, questions=[question()])["t1"] == "offline"  # its own file local:1 is on the ejected drive
    assert states(questions=[question()])["t1"] == "here"


def test_the_upgrade_ready_keys_are_the_todo_lists_upgrade_ready_group():
    """The window's Upgrade all and the console's `upgrade list` / `apply --all` share one answer (plan B §2)."""
    up = {"file": "Upgrades ready/x.aiff", "alignment": {"result": "exact"}}
    st = state(t1=e("not_lossless", upgrade=up), t2=e("not_lossless", upgrade=up, hidden=True),
               t3=e("not_lossless", upgrade=up, import_state="identified"),
               t4=e("not_lossless", upgrade=up, in_playlists=False),     # nobody's: not on To-do
               t5=e("not_lossless", upgrade=up),                          # waits for a "same song?" answer
               t6=e("not_lossless"),                                      # no better version
               **{"local:1": own("not_lossless", cutoff=16000, upgrade=up)})
    listed = [i["track_id"] for g in views.todo(st, None, False, {}, TODAY, None, [question(song_key="t5")])["groups"]
              if g["key"] == "upgrade_ready" for i in g["items"]]
    assert sorted(views.upgrade_ready_keys(st, {"t5"})) == sorted(listed) == ["local:1", "t1"]
    assert "t5" in views.upgrade_ready_keys(st)          # without a plan (the console) nothing is held


def test_todo_takes_the_files_presence_as_a_map_and_does_no_file_check():
    up = {"file": "Upgrades ready/x.aiff", "alignment": {"result": "exact"}}
    st = state(t1=e("not_lossless", path="Library/A/x.aiff", upgrade=up))
    here = views.todo(st, None, False, {}, TODAY, present={"t1": "here"})["groups"][0]["items"][0]
    away = views.todo(st, None, False, {}, TODAY, present={"t1": "away"})["groups"][0]["items"][0]
    unknown = views.todo(st, None, False, {}, TODAY)["groups"][0]["items"][0]
    assert (here["same_track"], away["same_track"]) == (None, "away") and unknown["same_track"] is None



# --- stage D: the CDJ group, Convert and clean-name checks, stopped batches, undo words ---

from discjockey import cdj as cdj_rule
from discjockey.models import AiffBatchRow


def cdj_own(codec, rate=44100, bits=16, kbps=None, ext=".aiff", **kw):
    """An own file of the import with its stored facts."""
    entry = own(file_codec=codec, file_rate=rate, file_bits=bits, file_kbps=kbps,
                path=kw.pop("path", f"/Volumes/Example/Music/Example Artist - Song{ext}"))
    entry.update(kw)
    return entry


def cdj_state():
    return state(**{
        "local:1": cdj_own("flac", 192000, 24, ext=".flac", title="B Rate"),
        "local:2": cdj_own("opus", 48000, None, 128, ".opus", title="A Format"),
        "local:3": cdj_own("pcm_s16be"),                                    # a clean AIFF: plays everywhere
        "local:4": cdj_own("mp3", 44100, None, 320, ".mp3"),                 # at the limit, not above
        "local:5": cdj_own("pcm_f32le", 44100, 32, ext=".wav", hidden=True, title="C Bits"),
        "local:6": cdj_own("opus", 48000, None, 128, ".opus",
                           upgrade={"file": "Upgrades ready/x.aiff", "alignment": {"result": "exact"}}),
        "local:7": own(),                                                   # facts not stored yet
        "t1": e("lossless", source="qobuz", file_codec="opus"),             # a download: never in it
    })


def cdj_group(out):
    return next((g for g in out["groups"] if g["key"] == "cdj"), None)


def test_the_cdj_group_lists_the_members_of_cdj_group_members_after_upgrade_ready():
    st = cdj_state()
    members = cdj_rule.group_members(st)
    out = views.todo(st, None, False, {}, TODAY)
    assert [g["key"] for g in out["groups"]] == ["upgrade_ready", "cdj"]
    group = cdj_group(out)
    assert (group["label"], group["hint"]) == ("Won't play well on CDJs", "CDJs refuse or stutter on these files")
    assert {i["track_id"] for i in group["items"]} == set(members) == {"local:1", "local:2"}
    assert [i["title"] for i in group["items"]] == ["A Format", "B Rate"]  # the list's own order
    for item in group["items"]:
        found = members[item["track_id"]]
        assert item["group"] == "cdj" and item["detail"] == found.short and item["free"] is False
        assert item["cdj"] == {"reason": found.reason, "short": found.short, "words": found.words}
        assert item["file_state"] == "here" and item["aiff"] is None
    assert (group["items"][0]["cdj"]["reason"], group["items"][1]["cdj"]["reason"]) == ("format", "rate_high")
    assert out["chips"]["cdj"] == 2 and out["chips"]["all"] == 3 and out["hidden_count"] == 1
    assert cdj_group(views.todo(st, ("cdj",), False, {}, TODAY))["key"] == "cdj"


def test_a_songs_own_group_is_the_one_todo_lists_it_in():
    """`own_group` (the buttons of `track().actions`) says of each song what `todo` does."""
    mixed = cdj_state()
    mixed["tracks"].update({"w": e("not_lossless", cutoff=12000.0), "n": e("missing"), "m": e("lossless"),
                            "loose": e("not_lossless", cutoff=12000.0, in_playlists=False),
                            "nv": e("missing"), "q": e("missing")})
    mixed["never"] = {"nv": {}}
    others = {"m": "MOVE BLOCKED · a file is in the way"}
    questions = [question(song_key="q", own_key="local:1")]  # the question's own file is not its playlist song
    held = views.held_songs(mixed, questions)
    decided = views.decided_songs(mixed, questions, [], {}, (), None, {})
    assert (held, decided) == ({"q"}, {"local:1"})
    groups = views.todo(mixed, None, True, others, TODAY, None, questions, decided=decided)["groups"]
    listed = {i["track_id"]: g["key"] for g in groups if g["key"] != "same_song" for i in g["items"]}
    never = mixed["never"]
    got = {k: views.own_group(k, entry, held, decided, never, others) for k, entry in mixed["tracks"].items()}
    assert got == {k: listed.get(k) for k in mixed["tracks"]}
    assert {got["local:2"], got["w"], got["n"], got["m"], got["local:6"]} == {
        "cdj", "weak", "not_found", "other", "upgrade_ready"}
    assert (got["local:1"], got["q"], got["nv"], got["loose"]) == (None, None, None, None)
    # while a duplicate group holds an own file its CDJ group waits, and nothing else lists it
    assert views.own_group("local:1", mixed["tracks"]["local:1"], set(), {"local:1"}, {}, {}) is None


def test_a_hidden_cdj_item_is_left_out_unless_shown_and_a_filter_keeps_only_its_group():
    st = cdj_state()
    shown = cdj_group(views.todo(st, None, True, {}, TODAY))
    assert [i["track_id"] for i in shown["items"]] == ["local:2", "local:1", "local:5"]
    assert [i["hidden"] for i in shown["items"]] == [False, False, True]
    assert {k for k in cdj_rule.group_members(st, include_hidden=True)} == {"local:1", "local:2", "local:5"}
    assert "local:5" not in cdj_rule.group_members(st)
    only = views.todo(st, ("cdj",), False, {}, TODAY)
    assert [g["key"] for g in only["groups"]] == ["cdj"]
    other = views.todo(st, ("weak",), False, {}, TODAY)
    assert other["groups"] == [] and other["empty"] == "nothing_here" and other["chips"]["cdj"] == 2
    solo = state(a=cdj_own("opus", 48000, None, 128, ".opus", hidden=True))
    assert views.todo(solo, None, False, {}, TODAY)["empty"] == "all_hidden"


def test_the_cdj_group_carries_the_plans_counts_and_the_stopped_todo_batch():
    st = cdj_state()
    bare = cdj_group(views.todo(st, None, False, {}, TODAY))
    assert (bare["all"]["n"], bare["all"]["k"]) == (0, 0) and bare["stopped"] is None
    convert = views.todo(st, None, False, {}, TODAY, cdj_all=(2, 3))["groups"]
    assert {g["key"]: g["head_action"] and g["head_action"]["command"] for g in convert} == {
        "upgrade_ready": None, "cdj": "aiff convert --all --todo cdj"}  # one parked version: the row's own button
    assert cdj_group({"groups": convert})["head_action"]["label"] == "Convert all · 2"
    out = cdj_group(views.todo(st, None, False, {}, TODAY, cdj_all=(2, 3), cdj_stopped=(9, 4)))
    assert (out["all"]["n"], out["all"]["k"]) == (2, 3) and out["stopped"] == {"batch_id": 9, "left": 4}
    up = next(g for g in views.todo(st, None, False, {}, TODAY, stopped=(5, 2), cdj_stopped=(9, 4))["groups"]
              if g["key"] == "upgrade_ready")
    assert up["stopped"] == {"batch_id": 5, "left": 2}  # Upgrade ready keeps its own
    assert up["head_action"]["command"] == "batch resume aiff:5" and out["head_action"]["command"] == "batch resume aiff:9"


def test_a_cdj_items_quick_answer_is_aiff_actions_with_the_stored_facts():
    st = cdj_state()
    st["tracks"]["local:2"]["artist"] = ""
    st["tracks"]["local:1"]["path"] = "/Volumes/Example/Music/b.flac"

    def answers(**kw):
        return {i["track_id"]: i["aiff"] for i in cdj_group(views.todo(st, None, False, {}, TODAY, **kw))["items"]}

    assert answers() == {"local:2": "no_name", "local:1": None}
    assert answers(rb=Status("unreadable", False, None, None, None, None, None))["local:1"] == "rekordbox_unreadable"
    assert answers(present={"local:1": "away"})["local:1"] == "away"
    assert answers(present={"local:1": "missing"})["local:1"] == "file_missing"
    assert answers(away={"/Volumes/Example/Music": "unmounted"}) == {"local:2": "away", "local:1": "away"}  # where first


def test_a_song_in_the_cdj_group_is_listed_nowhere_else():
    st = state(a=cdj_own("opus", 48000, None, 128, ".opus", in_playlists=True, status="not_lossless", cutoff=16000))
    out = views.todo(st, None, False, {}, TODAY)
    assert [g["key"] for g in out["groups"]] == ["cdj"] and out["chips"]["all"] == 1 and out["chips"]["weak"] == 0


def test_todo_with_no_cdj_file_has_no_group():
    out = views.todo(state(a=e()), None, False, {}, TODAY)
    assert cdj_group(out) is None and out["chips"]["cdj"] == 0


CONVERT_UNDO = {"kind": "convert", "source": "file", "file": "Library/A/x.aiff", "old": "Superseded/A/x.flac"}
RENAME_UNDO = {"kind": "rename", "old": "Library/A/old name.aiff", "file": "Library/A/x.aiff", "before": {}}


@pytest.mark.parametrize("check,text", [
    ({"reason": "converted", "rekordbox": {"entries": ["1"], "kept": []}}, "an AIFF now: nothing to redo"),
    ({"reason": "converted", "rekordbox": None}, "an AIFF now, not in rekordbox"),
    ({"reason": "renamed", "rekordbox": {"entries": ["1"], "kept": []}}, "clean name now"),
    ({"reason": "renamed", "rekordbox": None}, "clean name now"),
])
def test_check_status_knows_converted_and_renamed(check, text):
    assert views.check_status(check) == text


@pytest.mark.parametrize("check,text", [
    ({"reason": "placed_missing", "repointed": True, "aligned": True, "match": "shifted"},
     "better version in place: play it once"),
    ({"reason": "placed_missing", "repointed": True, "aligned": False, "match": "exact"},
     "better version in place: check cues and grid"),
    ({"reason": "placed_missing", "repointed": False, "aligned": True, "match": "exact"},
     "better version in place, not in rekordbox"),
    ({"reason": "placed_missing", "repointed": False, "aligned": True, "match": "shifted"},
     "better version in place, not in rekordbox"),
    ({"reason": "placed_missing", "repointed": False, "aligned": True, "match": "different"},
     "add as a new track, set the cues"),
    ({"reason": "placed_missing", "repointed": False, "aligned": False, "match": "different"},
     "check cues and grid"),
])
def test_check_status_knows_a_placement_for_a_missing_file(check, text):
    assert views.check_status(check) == text


def test_check_view_of_a_convert_says_where_the_old_file_is_and_uses_the_converted_words():
    c = {"reason": "converted", "since": "2026-11-13", "batch": 4, "undo": CONVERT_UNDO,
         "rekordbox": {"entries": ["1", "2"], "kept": ["title"]}}
    v = views.check_view(c, 3)
    assert v["old_path"] == "Superseded/A/x.flac" and v["old_name"] is None
    assert v["batch"] == {"id": 4, "size": 3} and v["rekordbox"] == {"entries": 2, "kept": ["title"]}
    assert v["text"] == report.CONVERTED_CHECK and v["reason"] == "converted"
    assert views.check_view({**c, "rekordbox": None, "undo": None})["text"] == report.CONVERTED_NO_TRACK_CHECK


def test_check_view_of_a_chain_takes_the_converts_old_file_not_the_id_name():
    outer = {**RENAME_UNDO, "old": "Library/A/x [t1aaaa].aiff",
             "before": {"rekordbox_check": {"reason": "converted", "undo": CONVERT_UNDO}}}
    v = views.check_view({"reason": "converted", "since": "2026-11-13", "undo": outer,
                          "rekordbox": {"entries": ["1"], "kept": []}})
    assert v["old_path"] == "Superseded/A/x.flac" and v["old_name"] is None


def test_check_view_of_a_clean_name_has_no_old_file_but_says_the_old_name():
    c = {"reason": "renamed", "since": "2026-11-13", "undo": RENAME_UNDO, "rekordbox": {"entries": ["1"], "kept": []}}
    v = views.check_view(c)
    assert v["old_path"] is None and v["old_name"] == "old name.aiff" and v["text"] == report.RENAMED_CHECK
    assert views.check_view({**c, "rekordbox": None})["text"] == report.RENAMED_NO_TRACK_CHECK
    assert views.check_view({"reason": "renamed"})["old_path"] is None


def batch_state(reason, n=2, **extra):
    return state(**{f"t{i}": e(rekordbox_check={"reason": reason, "since": "2026-11-13", "batch": 8, **extra},
                               title=f"Song {i}") for i in range(n)})


def batch_item(st, **kw):
    return views.todo(st, None, False, {}, TODAY, **kw)["groups"][0]["items"][0]


def test_a_batch_items_buttons_close_the_batch_and_undo_the_songs_that_can():
    swapped = batch_state("swapped", n=3)
    def undoable(t):  # an undo record that still fits the track's file (`upgrades.undo_blocker`)
        t["rekordbox_check"]["undo"] = {"kind": "swap", "file": t["path"]}
    undoable(swapped["tracks"]["t0"])  # the only one Undo can still put back
    buttons = batch_item(swapped, batch_kinds={8: "upgrade"})["batch"]["buttons"]
    assert (buttons["done"]["command"], buttons["done"]["primary"]) == ("check done --batch aiff:8", True)
    assert (buttons["undo_ids"], buttons["undo"]["command"]) == (["t0"], "track undo t0")
    assert (buttons["undo"]["label"], buttons["cant_text"]) == ("Undo 1", "2 can't be undone")
    for t in swapped["tracks"].values():
        undoable(t)
    every = batch_item(swapped, batch_kinds={8: "upgrade"})["batch"]["buttons"]
    assert (every["undo"]["label"], every["cant_text"]) == ("Undo all 3", None)
    synced = batch_item(swapped, batch_kinds={8: "upgrade"}, started_by={8: "auto_upgrade"})["batch"]["buttons"]
    assert synced["undo"]["label"] == "Undo all from this sync"


def test_a_batch_item_says_what_the_batch_did_by_its_kind():
    swapped = batch_state("swapped")
    assert batch_item(swapped)["detail"] == "2026-11-13 · Same track"
    assert batch_item(swapped, batch_kinds={8: "upgrade"})["detail"] == "2026-11-13 · Same track"
    assert batch_item(swapped, batch_kinds={8: "upgrade"}, started_by={8: "auto_upgrade"})["detail"] == (
        "2026-11-13 · Upgraded during your sync")
    converted = batch_item(batch_state("converted"), batch_kinds={8: "convert"}, started_by={8: "make_aiff"})
    assert converted["detail"] == "2026-11-13 · Made AIFF" and converted["batch"]["kind"] == "convert"
    assert batch_item(batch_state("converted"), batch_kinds={8: "mixed"})["detail"] == "2026-11-13 · Made AIFF"
    names = batch_item(batch_state("renamed"), batch_kinds={8: "convert"})
    assert names["detail"] == "2026-11-13 · Clean name" and names["batch"]["tracks"][0]["detail"] == "clean name now"
    assert batch_item(swapped)["batch"]["kind"] is None


def test_a_batch_says_whether_the_syncs_last_phase_made_it_whichever_way_the_switch_was_set():
    swapped = batch_state("swapped")
    from_sync = lambda by: batch_item(swapped, started_by={8: by} if by else {})["batch"]["from_sync"]  # noqa: E731
    assert [from_sync(by) for by in ("auto_upgrade", "download_again", "user", "upgrade_all", "make_aiff", None)] == [
        True, True, False, False, False, False]
    assert views.SYNC_STARTERS == ("auto_upgrade", "download_again")
    again = batch_item(swapped, started_by={8: "download_again"})
    assert again["detail"] == "2026-11-13 · Upgraded during your sync"


def test_a_batch_item_carries_the_rows_and_lists_words_so_the_window_prints_them():
    swapped = batch_item(batch_state("swapped"), batch_kinds={8: "upgrade"})
    assert (swapped["name"], swapped["batch"]["list_title"], swapped["batch"]["card_summary"]) == (
        "2 tracks upgraded", "Upgraded", "same tracks, cues kept")
    assert swapped["batch"]["placed_summary"] is None
    assert swapped["sub"] == "13\u00a0Nov · Same track"
    conv = batch_item(batch_state("converted", n=3), batch_kinds={8: "convert"})
    assert (conv["name"], conv["sub"].split(" · ")[1], conv["batch"]["list_title"]) == ("3 tracks", "Made AIFF", "Made AIFF")
    names = batch_item(batch_state("renamed"), batch_kinds={8: "convert"})
    assert (names["sub"].split(" · ")[1], names["batch"]["list_title"]) == ("Clean name", "Clean names")
    assert batch_item(batch_state("converted"), batch_kinds={8: "mixed"})["name"] == "2 tracks"


def test_a_batch_item_says_its_own_four_row_words_never_its_first_tracks():
    item = batch_item(batch_state("swapped"), batch_kinds={8: "upgrade"})
    assert (item["item_key"], item["badge"]) == ("rekordbox_check/batch:8", {"tone": "lossless", "text": "LOSSLESS"})
    assert item["batch"]["tip_text"] == "Artist – Song 0\nArtist – Song 1"
    first = item["batch"]["tracks"][0]
    assert (first["item_key"], first["name"]) == ("rekordbox_check/t0", "Artist – Song 0")
    mixed = state(t0=e(rekordbox_check={"reason": "swapped", "since": "2026-11-13", "batch": 8}),
                  t1=e("not_lossless", cutoff=16000,
                       rekordbox_check={"reason": "swapped", "since": "2026-11-13", "batch": 8}))
    assert batch_item(mixed)["badge"] == {"tone": "muted", "text": "MIXED"}


ROW_FIELDS = ("item_key", "name", "sub", "badge")


def test_every_item_of_an_answer_has_its_four_row_words_and_its_key_is_unique():
    st = state(
        up=e("not_lossless", upgrade={"file": "Upgrades ready/x.aiff", "alignment": {"result": "exact"}}),
        checked=e("not_lossless", cutoff=16000, rekordbox_check={"reason": "swapped", "since": "2026-10-19"}),
        b1=e(title="One", rekordbox_check={"reason": "swapped", "since": "2026-10-19", "batch": 8}),
        b2=e(title="Two", rekordbox_check={"reason": "swapped", "since": "2026-10-19", "batch": 8}),
        gone=e(missing_since="2026-10-01"), none=e("missing"), good=e("not_lossless", cutoff=20000),
        fake=e("fake_lossless", cutoff=16000), t1=e("missing"), **{"local:1": own(), "local:2": own(path="/Volumes/Example/b.mp3")})
    dup = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    files = {"dup:4-5": (dup_file(4), dup_file(5))}
    out = views.todo(st, None, False, {}, TODAY, None, [question(), question(own_key="local:2", file_id=8)], [dup], files)
    items = [i for g in out["groups"] for i in g["items"]]
    assert {g["key"] for g in out["groups"]} >= {"rekordbox_check", "same_song", "duplicate", "upgrade_ready", "weak"}
    assert all(set(ROW_FIELDS) <= set(i) for i in items)
    keys = [i["item_key"] for i in items]
    assert len(keys) == len(set(keys))
    assert {"rekordbox_check/checked", "weak/checked", "same_song/t1/local:1", "same_song/t1/local:2",
            "duplicate/dup:4-5"} <= set(keys)


def test_a_songs_decision_item_has_its_row_words():
    st = state(a=e(rekordbox_check={"reason": "swapped", "since": "2026-10-19", "batch": 8}),
               b=e(rekordbox_check={"reason": "swapped", "since": "2026-10-19", "batch": 8}))
    assert views.open_check_item(st, "a")["item_key"] == "rekordbox_check/a"
    dup = DuplicateGroup("dup:4-5", "same_audio", (4, 5))
    (item,) = views.duplicate_items([dup], {"dup:4-5": (dup_file(4), dup_file(5))}, state())
    assert (item["item_key"], item["sub"]) == ("duplicate/dup:4-5", item["detail"])
    checked = views.open_check_item(st, "a", away={"Library": "unmounted"})
    assert (checked["away"], checked["dim"], checked["dim_text"]) == (views.away_mark("offline"), True, None)
    assert (item["away"], item["dim"], item["dim_text"]) == (None, False, None)


def missing_state():
    gone = {"missing_since": "2026-10-01"}
    return state(a=e(title="B Gone", **gone), b=e(title="A Hidden", hidden=True, **gone), c=e(title="C Gone", **gone),
                 d=e(title="D Unplugged", path="/Volumes/Example/d.mp3", online=False, **gone))


def test_a_group_counts_the_items_it_lists_a_batch_as_one_and_a_hidden_one_when_shown():
    st = missing_state()
    st["tracks"].update(batch_state("swapped")["tracks"])
    plain = views.todo(st, None, False, {}, TODAY)
    assert [(g["key"], g["n"]) for g in plain["groups"]] == [("rekordbox_check", 1), ("missing_file", 3)]
    shown = views.todo(st, None, True, {}, TODAY)
    assert [(g["key"], g["n"]) for g in shown["groups"]] == [("rekordbox_check", 1), ("missing_file", 4)]
    assert all(g["n"] == len(g["items"]) for g in (*plain["groups"], *shown["groups"]))


def test_missing_files_select_all_takes_every_item_that_is_not_hidden_in_list_order():
    away = {"/Volumes/Example": "unmounted"}  # one song waits for its drive: listed and selected all the same
    (group,) = views.todo(missing_state(), None, True, {}, TODAY, away=away)["groups"]
    assert [i["track_id"] for i in group["items"]] == ["b", "a", "c", "d"]
    assert group["all"]["ids"] == ["a", "c", "d"]
    assert group["all"]["label"] == "Select all · 3"
    assert group["items"][-1]["missing"]["why_not"] is not None
    (one,) = views.todo(state(a=e(missing_since="2026-10-01")), None, False, {}, TODAY)["groups"]
    assert (one["all"]["ids"], one["all"]["label"]) == (["a"], None)


def test_in_missing_files_the_head_says_missing_and_a_drive_or_folder_is_said_on_the_row():
    (group,) = views.todo(missing_state(), None, False, {}, TODAY, away={"/Volumes/Example": "missing"})["groups"]
    rows = {i["track_id"]: (i["away"] and i["away"]["text"], i["dim"]) for i in group["items"]}
    assert rows == {"a": (None, False), "c": (None, False), "d": ("Folder not found", True)}


def test_a_row_that_is_away_is_dimmed_and_the_library_says_the_same_mark():
    st = state(here=e("not_lossless", cutoff=16000),
               away=e("not_lossless", cutoff=16000, path="/Volumes/Example/x.mp3"),
               none=e("missing"), b1=e(path="/Volumes/Example/1.mp3",
                                       rekordbox_check={"reason": "swapped", "since": "2026-10-19", "batch": 8}),
               b2=e(rekordbox_check={"reason": "swapped", "since": "2026-10-19", "batch": 8}))
    away = {"/Volumes/Example": "unmounted"}
    items = {i["track_id"]: i for g in views.todo(st, None, False, {}, TODAY, away=away)["groups"] for i in g["items"]}
    assert all(i["dim"] for i in items.values() if i["away"])
    assert (items["here"]["away"], items["here"]["dim"]) == (None, False)
    assert (items["none"]["away"], items["none"]["dim"]) == (None, False)  # no file: nothing is away
    batch = items["batch:8"]
    assert (batch["away"], batch["dim"], batch["dim_text"]) == (None, False, None)
    assert batch["batch"]["tracks"][0]["away"] == views.away_mark("offline")
    rows = {r["track_id"]: r for r in views.library(st, "all", None, "", "all", None, away=away, today=TODAY,
                                                     lines=[])["rows"]}
    assert rows["away"]["away"] == items["away"]["away"] == views.away_mark("offline")
    assert rows["here"]["away"] is None


def test_a_cdj_file_whose_convert_waits_is_dimmed_and_says_why_where_it_has_words():
    for why, words_for in (("cloud", words.AIFF_CLOUD), ("no_name", None)):
        items = cdj_group(views.todo(cdj_state(), None, False, {}, TODAY, cdj_waits={"local:1": why}))["items"]
        rows = {i["track_id"]: (i["dim"], i["dim_text"]) for i in items}
        assert rows == {"local:1": (True, words_for), "local:2": (False, None)}


def test_a_batch_row_says_today_yesterday_or_the_day():
    for since, want in ((TODAY.isoformat(), "today"), ((TODAY - timedelta(days=1)).isoformat(), "yesterday"),
                        ("2026-01-02", words.day_month("2026-01-02", TODAY.isoformat()))):
        st = state(**{f"t{i}": e(rekordbox_check={"reason": "swapped", "since": since, "batch": 8}, title=f"S{i}")
                      for i in range(2)})
        assert batch_item(st)["sub"] == f"{want} · Same track"


def placed_state(reasons):
    return state(**{f"t{i}": e(rekordbox_check={"reason": r, "since": "2026-11-13", "batch": 8}, title=f"Song {i}")
                    for i, r in enumerate(reasons)})


def test_a_batch_of_placements_says_so_in_every_word_of_its_row_and_card():
    for by in ("download_again", "auto_upgrade"):
        b = batch_item(placed_state(["placed_missing"] * 3), batch_kinds={8: "upgrade"}, started_by={8: by})
        assert b["detail"] == "2026-11-13 · Better versions put in during your sync"
        assert (b["name"], b["batch"]["list_title"], b["batch"]["card_summary"]) == (
            "3 better versions put in", "Better versions put in", "better versions in")
        assert b["sub"].endswith(" · Better versions put in during your sync")
    assert views._batch_row_name(1, "upgrade", 1) == "1 better version put in"


def test_a_batch_of_placements_and_upgrades_is_a_batch_of_changes():
    b = batch_item(placed_state(["placed_missing", "swapped", "swapped"]), batch_kinds={8: "upgrade"},
                   started_by={8: "auto_upgrade"})
    assert (b["name"], b["batch"]["list_title"], b["batch"]["card_summary"]) == (
        "3 tracks changed", "Changed", "same tracks, cues kept")
    assert b["detail"] == "2026-11-13 · Upgraded during your sync"


def test_a_batch_sends_its_cards_summary_for_every_shape_of_batch():
    summary = lambda reasons, **kw: {k: batch_item(placed_state(reasons), **kw)["batch"][k]  # noqa: E731
                                     for k in ("card_summary", "placed_summary")}
    assert summary(["swapped", "swapped"]) == {"card_summary": "same tracks, cues kept", "placed_summary": None}
    assert summary(["swapped", "converted"])["card_summary"] == "same track, cues kept"  # a Convert rekordbox has no track for has no step
    assert summary(["converted", "converted"]) == {"card_summary": None, "placed_summary": None}
    assert summary(["renamed", "renamed"])["card_summary"] is None
    assert summary(["placed_missing"] * 2) == {"card_summary": "better versions in", "placed_summary": "better versions in"}
    # a mix: the card says the upgrades' words, the placements' stay at hand for a panel held after an undo
    assert summary(["placed_missing", "swapped", "swapped"]) == {"card_summary": "same tracks, cues kept",
                                                                "placed_summary": "better versions in"}
    assert summary(["placed_missing", "converted"])["card_summary"] == "better versions in"
    # a swapped check rekordbox had no entry for has no step either
    lone = state(**{"a": e(rekordbox_check={"reason": "swapped", "since": "2026-11-13", "batch": 8,
                                            "rekordbox": {"entries": [], "kept": []}}, title="A"),
                    "b": e(rekordbox_check={"reason": "swapped", "since": "2026-11-13", "batch": 8}, title="B")})
    assert batch_item(lone)["batch"]["card_summary"] == "same track, cues kept"


def test_a_batch_items_card_and_day_are_about_the_checks_still_open():
    """An undo or a Done takes a check out of the batch: the next read's card names and counts only the ones left."""
    st = batch_state("repointed", n=4, reload_tag=True, rekordbox={"entries": [1], "kept": []})
    st["tracks"]["t3"]["rekordbox_check"]["reload_tag"] = False
    batch = batch_item(st)["batch"]
    reload, *_ = batch["card"]["steps"]
    assert reload["songs"] == ["Artist – Song 0", "Artist – Song 1", "Artist – Song 2"]
    assert batch["card"]["summary_text"] == batch["card_summary"] == "same tracks, cues kept"
    assert batch["day_text"] == f"on {words.day_month('2026-11-13', TODAY.isoformat())}"
    del st["tracks"]["t0"]["rekordbox_check"]
    reload, *_ = batch_item(st)["batch"]["card"]["steps"]
    assert reload["songs"] == ["Artist – Song 1", "Artist – Song 2"]


def test_a_batch_item_without_a_step_or_a_day_has_neither():
    batch = batch_item(batch_state("renamed", since=None))["batch"]
    assert batch["card"] is None and batch["day_text"] is None


def test_run_detail_titles_its_parts_with_the_reports_own_words():
    rows = [_row("placed_missing", "p"), _row("upgraded", "u"), _row("upgrade_waits", "w"), _row("upgrade_waits", "r"),
            _row("queued", "q")]
    block = {"results": [{"track": "r", "state": "refused", "reason": "space"}]}
    d = views.run_detail("x", {"results": rows, "auto_upgrade": block}, state(), TODAY)
    assert [p["title_text"] for found in d["lists"] for p in found["parts"]] == [
        "Upgraded", "Still waiting", "Couldn't go in", "Better versions put in (their files were missing)"]
    assert [p["title_text"] for p in d["rest"]] == [dict(report.SECTIONS)["queued"]]


def aiff_batch(batch_id, state="stopped", scope=None, kind="convert", planned=2):
    return AiffBatchRow(batch_id, kind, "user", scope, "2026-11-13T10:00:00", None, state, "stop", None,
                        "window", {"planned": planned, "done": 1, "skipped": 0, "failed": 0, "undone": 0})


def test_stopped_batch_is_the_newest_stopped_one_with_items_left_in_its_scope():
    rows = [aiff_batch(9, scope="library:all"), aiff_batch(8, scope="todo:cdj"), aiff_batch(7, scope="todo:selection"),
            aiff_batch(6, "done", "todo:cdj"), aiff_batch(5, scope="todo:cdj", planned=0),
            aiff_batch(4, scope=None, kind="upgrade")]
    assert views.stopped_batch(rows, scope="todo:") == (8, 2)
    assert views.stopped_batch(rows, scope="library:") == (9, 2)
    assert views.stopped_batch(rows, kinds=("upgrade",)) == (4, 2)
    assert views.stopped_batch(rows) == (9, 2)
    assert views.stopped_batch(rows[2:], scope="library:") is None and views.stopped_batch([]) is None
    assert views.stopped_batch([aiff_batch(3, scope="todo:cdj", planned=5)], scope="todo:") == (3, 5)


def test_the_library_says_which_stopped_convert_batch_to_resume():
    st = state(a=e())
    assert views.library(st, "all", None, "", "all", None, today=TODAY, lines=[])["aiff_stopped"] is None
    out = views.library(st, "all", None, "", "all", None, today=TODAY, lines=[], aiff_stopped=(9, 4))
    assert out["aiff_stopped"] == {"batch_id": 9, "left": 4}
    assert [r["track_id"] for r in out["rows"]] == ["a"] and "aiff" not in out["rows"][0]  # rows unchanged
    for view, key in (("unlisted", None), ("folder", "Library/A")):
        assert views.library(st, view, key, "", "all", None, today=TODAY, lines=[], aiff_stopped=(2, 1))["aiff_stopped"] == {
            "batch_id": 2, "left": 1}


# --- A8: a file a question or a duplicate group asks about is not in the CDJ group as well ---

def test_the_songs_an_open_question_or_a_listed_duplicate_group_asks_about_are_decided_first():
    st = state(t1=e("missing", folder="A"), **{"local:1": cdj_own("opus", 48000, None, 128, ".opus", title="Q"),
                                                "local:2": cdj_own("opus", 48000, None, 128, ".opus", title="D1"),
                                                "local:3": cdj_own("opus", 48000, None, 128, ".opus", title="D2"),
                                                "local:4": cdj_own("opus", 48000, None, 128, ".opus", title="Far"),
                                                "local:5": cdj_own("opus", 48000, None, 128, ".opus", title="Own")})
    group = DuplicateGroup("dup:2-3", "same_song", (2, 3))
    away = DuplicateGroup("dup:4-9", "same_audio", (4, 9))
    files = {group.id: [dup_file(2, "local:2"), dup_file(3, "local:3")],
             away.id: [dup_file(4, "local:4"), dup_file(9, None, online=False)]}      # a copy is not here: not listed
    held = views.decided_songs(st, [question(own_key="local:1")], [group, away], files, set(), None, {})
    assert held == {"local:1", "local:2", "local:3"}
    counted = views.decided_songs(st, [], [group], {}, {group.id}, None, {2: "local:2", 3: "local:3"})
    assert counted == {"local:2", "local:3"}                       # a counted group's files are not read: db.file_songs
    gone = views.decided_songs(st, [question(own_key="local:99")], [], {}, set(), None, {})
    assert gone == set()                                           # a stale question holds nothing back
    out = views.todo(st, None, False, {}, TODAY, None, [question(own_key="local:1")], [group, away], files, decided=held)
    assert [i["track_id"] for i in cdj_group(out)["items"]] == ["local:4", "local:5"]
    assert cdj_rule.group_members(st, held=held).keys() == {"local:4", "local:5"}
    assert len(cdj_group(views.todo(st, None, False, {}, TODAY))["items"]) == 5                       # none held: all five


# --- the Sync's scope and "how many" (issue 39 phase 2: the window's planModel words as engine answers) ---

S_A, S_B, S_TECHNO, S_CRATE, S_OLD = ("playlist:pa", "playlist:pb", "folder:/Volumes/Ex/Techno",
                              "folder:/Volumes/Ex/Techno/2019", "folder:Library/Old Stuff")


def srow(kind, tid, order=0, held=(), reason=None):
    return {"id": f"act:{kind}:{tid}:1", "kind": kind, "reason": reason, "in": list(held), "run": order}


def test_a_row_is_in_scope_while_any_collection_it_belongs_to_is_on():
    two, mixed = srow("upgrade", "two", held=[S_A, S_B]), srow("acquire", "mixed", held=[S_A, S_TECHNO, S_CRATE], reason="retry")
    own, lib, loose = (srow("upgrade", "own", held=[S_TECHNO, S_CRATE]), srow("upgrade", "lib", held=[S_OLD]),
                       srow("upgrade", "loose"))
    assert views.in_scope(two, [S_A], []) and views.in_scope(two, [S_B], [])  # one of two playlists on keeps it
    assert not views.in_scope(two, [S_A, S_B], [])
    assert views.in_scope(mixed, [S_TECHNO], []) and views.in_scope(mixed, [S_A], [])  # a playlist and a folder: either
    assert not views.in_scope(mixed, [S_A, S_TECHNO], [])
    assert not views.in_scope(lib, [S_OLD], []) and views.in_scope(lib, [S_A, S_TECHNO], [])
    assert views.in_scope(loose, [S_A, S_TECHNO, S_OLD], [])  # a row in no collection has no switch
    assert views.in_scope(own, [], [])


def test_a_folder_off_takes_its_crates_and_a_crate_off_inside_a_folder_that_is_on_is_off():
    own, mixed = srow("upgrade", "own", held=[S_TECHNO, S_CRATE]), srow("acquire", "mixed", held=[S_A, S_TECHNO, S_CRATE])
    assert not views.in_scope(own, [S_TECHNO], []) and not views.in_scope(own, [S_CRATE], [])
    assert not views.in_scope(mixed, [S_A, S_CRATE], []) and views.in_scope(mixed, [S_CRATE], [])  # playlist A keeps it


def test_a_weekly_kind_off_leaves_its_rows_out_whatever_their_collections_say():
    retry, weekly = srow("acquire", "r", held=[S_A], reason="retry"), srow("upgrade", "w", held=[S_A])
    new, bought = srow("acquire", "n", held=[S_A], reason="new"), srow("adopt_bought", "b", held=[S_A])
    assert not views.in_scope(retry, [], ["retry"]) and views.in_scope(retry, [], ["weekly"])
    assert not views.in_scope(weekly, [], ["weekly"]) and views.in_scope(weekly, [], ["retry"])
    assert views.in_scope(new, [], ["retry", "weekly"]) and views.in_scope(bought, [], ["retry", "weekly"])


def n_downloads(n, start=0):
    return [srow("acquire", f"d{i}", i, reason="new") for i in range(start, start + n)]


def outlook_rows(rows, off=(), weekly_off=()):
    return [{**r, "section": "A", "left_out": not views.in_scope(r, off, weekly_off)} for r in rows]


def choices_of(rows, left, off=(), weekly_off=()):
    """`views.how_many` with Qobuz's `left` of today (None: no daily limit)."""
    return views.how_many(outlook_rows(rows, off, weekly_off), {} if left is None else qobuz(left, 60), ["A"])


def labels_of(rows, left, off=(), weekly_off=()):
    return [p["label"] for p in choices_of(rows, left, off, weekly_off)[0]]


def test_how_many_offers_the_round_numbers_below_the_total_what_fits_today_and_all():
    assert labels_of(n_downloads(195), 10) == ["5", "10 · fits today", "25", "50", "All 195"]  # 10 == left: one chip
    assert labels_of(n_downloads(30), 0) == ["5", "10", "25", "All 30"]  # nothing left today: no "fits"
    assert labels_of(n_downloads(30), None) == ["5", "10", "25", "All 30"]  # no daily limit
    assert labels_of(n_downloads(8), 60) == ["5", "All 8"]
    assert labels_of(n_downloads(3), 2) == ["2 · fits today", "All 3"]
    assert labels_of(n_downloads(3), 3) == ["All 3"]  # everything fits: no "fits" chip
    assert labels_of(n_downloads(1200), 1100)[-2:] == ["1,100 · fits today", "All 1,200"]


def test_a_chip_says_the_label_but_marks_what_fits_today():
    chips = [p["chip_text"] for p in choices_of(n_downloads(1200), 1100)[0]]
    assert chips == ["5", "10", "25", "50", "1,100 ✦", "All 1,200"]


def test_how_many_keys_downloads_and_default():
    presets, default = choices_of(n_downloads(195), 10)
    assert [(p["key"], p["downloads"]) for p in presets] == [("5", 5), ("fits", 10), ("25", 25), ("50", 50), ("all", 195)]
    assert default == "fits"
    presets, default = choices_of(n_downloads(8), 60)
    assert [(p["key"], p["downloads"]) for p in presets] == [("5", 5), ("all", 8)] and default == "all"
    assert choices_of(n_downloads(8), 0)[1] == "all"


def test_how_many_with_nothing_in_scope_offers_nothing_and_with_no_downloads_only_all():
    assert choices_of([], 10) == ([], None)
    assert choices_of([srow("upgrade", "u", held=[S_A])], 10, [S_A]) == ([], None)  # left out by its playlist
    only = [srow("adopt_bought", "m1", 0), srow("adopt_bought", "m2", 1)]
    (preset,), default = choices_of(only, 10)
    assert (preset["key"], preset["label"], preset["downloads"]) == ("all", "All", 0)
    assert preset["selected"] == [only[0]["id"], only[1]["id"]] and default == "all"


@pytest.mark.parametrize("total,left", [(0, 0), (0, None), (1, 0), (3, None), (3, 3), (8, 60), (12, 0), (12, 5),
                                        (12, 10), (60, 25), (60, 7), (195, 10), (195, 0)])
def test_a_kept_choice_means_the_offered_one_or_else_the_one_with_as_many_downloads(total, left):
    rows = n_downloads(total) or [srow("adopt_bought", "m", 0)]
    presets, _ = choices_of(rows, left)
    asked = {**{str(n): min(n, total) for n in views.HOW_MANY_STEPS},
             "fits": total if left is None else min(left, total), "all": total}
    for choice, downloads in asked.items():
        offered = [p for p in presets if p["key"] == choice] or [p for p in presets if p["downloads"] == downloads]
        assert [p["key"] for p in presets if choice in p["stands_for"]] == [p["key"] for p in offered[:1]], choice
    assert all(p["stands_for"][0] == p["key"] for p in presets)
    # "fits today" with nothing left today asks for nothing, so no choice stands for it (the page takes the default)
    assert any("fits" in p["stands_for"] for p in presets) == (not (left == 0 and total))


@pytest.mark.parametrize("money", [{}, "none_left", "some", "no_limit"])
def test_the_outlook_of_a_preset_is_the_outlook_of_its_ticks(money):
    money = {"none_left": qobuz(0, 60), "some": qobuz(7, 0), "no_limit": {}}.get(money, money) if money else money
    rows = outlook_rows([srow("adopt_bought", "m", 0, [S_A]), *n_downloads(30, 1),
                         srow("upgrade", "u", 40, [S_A]), srow("acquire", "x", 41, [S_B], "new")], [S_B])
    for i, r in enumerate(rows):
        r["section"] = "AB"[i % 2]
    presets, _ = views.how_many(rows, money, ["A", "B"])
    assert len(presets) > 1
    for p in presets:
        assert p["outlook"] == views.sync_outlook(rows, p["selected"], money, ["A", "B"]), p["key"]


def test_a_preset_ticks_every_non_download_in_scope_and_the_first_downloads_in_run_order():
    rows = [srow("adopt_bought", "m", 0, [S_A]), srow("acquire", "a", 1, [S_A], "new"), srow("acquire", "b", 2, [S_B], "new"),
            srow("acquire", "c", 3, [S_A], "new"), srow("upgrade", "u", 4, [S_A])]
    by_key = lambda off, weekly=(): {p["key"]: [i.split(":")[2] for i in p["selected"]]  # noqa: E731
                                     for p in choices_of(list(reversed(rows)), None, off, weekly)[0]}
    assert by_key([])["all"] == ["m", "a", "b", "c", "u"]  # whatever order the rows come in: the run order
    only_two = [srow("acquire", f"x{i}", i, reason="new") for i in range(7)]
    assert [i.split(":")[2] for i in choices_of(only_two, None)[0][0]["selected"]] == [f"x{i}" for i in range(5)]
    assert by_key([S_B])["all"] == ["m", "a", "c", "u"]  # B's download is out of scope: not counted, not ticked
    assert by_key([], ["weekly"])["all"] == ["m", "a", "b", "c"]  # the weekly check is out
    assert labels_of(rows, None, [S_B], ["weekly"]) == ["All 2"]


def test_ticks_is_what_each_preset_ticks_and_any_other_number_and_none_is_every_download():
    rows = [srow("adopt_bought", "m", 0, [S_A]), srow("acquire", "a", 1, [S_A], "new"), srow("acquire", "b", 2, [S_B], "new"),
            srow("acquire", "c", 3, [S_A], "new"), srow("upgrade", "u", 4, [S_A])]
    for presets_rows, off in ((n_downloads(60), []), (rows, [S_B])):
        finished = outlook_rows(presets_rows, off)
        for p in choices_of(presets_rows, 10, off)[0]:
            assert views.ticks(list(reversed(finished)), p["downloads"]) == p["selected"]
    names = lambda n, off=(), weekly_off=(): [  # noqa: E731
        i.split(":")[2] for i in views.ticks(outlook_rows(rows, off, weekly_off), n)]
    assert names(2) == ["m", "a", "b"]  # the run order; the upgrade check is a download too
    assert names(0) == ["m"]  # what is no download is ticked whatever n
    assert names(None) == ["m", "a", "b", "c", "u"]
    assert names(None, [S_B], ["weekly"]) == ["m", "a", "c"]  # what is left out stays left out
    assert views.ticks([], 5) == []


def outlook_of(rows, selected, money):
    return views.sync_outlook(rows, selected, money, ["A"])


def qobuz(remaining, limit):
    return {"qobuz": {"remaining": remaining, "limit": limit}}


def test_the_outlook_says_the_numbers_of_the_day_and_of_the_days_after():
    rows = outlook_rows(n_downloads(195))
    four = [r["id"] for r in rows[:4]]
    o = outlook_of(rows, four, qobuz(10, 60))  # 6 still fit today, so today counts among the days
    assert (o["run_tracks"], o["today"], o["later"], o["later_days"], o["next_sync"]) == (4, 4, 191, 5, [])
    rows = outlook_rows(n_downloads(108))
    o = outlook_of(rows, [r["id"] for r in rows], qobuz(0, 66))  # 108 to go, the day used up: 2 more days
    assert (o["run_tracks"], o["today"], o["later"], o["later_days"]) == (0, 0, 108, 2)
    assert (o["time_value_text"], o["next_sync"]) == ("0", [r["id"] for r in rows])
    o = outlook_of(rows, [r["id"] for r in rows[:4]], qobuz(30, 66))
    assert (o["today"], o["later"], o["later_days"]) == (4, 104, 3)


def test_the_outlook_of_a_limit_of_nothing_names_no_days():
    rows = outlook_rows(n_downloads(10))
    o = outlook_of(rows, [r["id"] for r in rows], qobuz(3, 0))  # extra downloads on top of no limit
    assert (o["today"], o["later"], o["later_days"]) == (3, 7, None)


def test_the_outlook_counts_an_id_no_row_has_nowhere():
    rows = outlook_rows(n_downloads(2))
    o = outlook_of(rows, [rows[0]["id"], "act:acquire:gone:1"], qobuz(0, 5))
    assert (o["run_tracks"], o["next_sync"]) == (0, [rows[0]["id"]])


def test_a_day_bar_of_the_whole_day_never_counts_below_nothing_and_needs_a_daily_limit():
    lowered = views.day_bar(0, 0, None, "Nothing ticked", used=90, allowance=80)  # the limit was lowered today
    assert (lowered["text"], lowered["free"]) == ("Used 90", None)
    unlimited = views.day_bar(12, None, None, "Nothing ticked", used=4, allowance=0)
    assert (unlimited["text"], unlimited["used"], unlimited["note_text"]) == ("Today 12", None, "No daily limit")


@pytest.mark.parametrize("off,weekly_off,selected,planned,empty", [
    ((S_A,), (), "all", True, "Everything switched off"),
    ((), (), "none", True, "Nothing ticked"),
    ((), (), "none", False, "Nothing ticked"),  # no row at all: nothing is switched off, there is nothing to tick
    ((), (), "bought", True, "No downloads"),
])
def test_an_empty_day_bar_gives_the_reason_start_gives(off, weekly_off, selected, planned, empty):
    rows = outlook_rows([srow("adopt_bought", "m", 0, [S_A])], off, weekly_off) if planned else []
    ids = {"all": [r["id"] for r in rows], "none": [], "bought": [r["id"] for r in rows]}[selected]
    o = outlook_of(rows, ids, qobuz(10, 60))
    assert (o["day_bar"]["text"], [o["day_bar"][p] for p in ("used", "today", "later", "free")]) == (empty, [None] * 4)
    if o["blocked_text"]:
        assert o["blocked_text"].replace("is ", "") == empty
    else:
        assert empty == "No downloads"  # bought files run; only the bar has nothing to draw


@pytest.mark.parametrize("left", [None, 0, 1, 2, 10])
def test_the_run_tracks_of_a_chips_ticks_are_what_sync_run_how_many_runs_today(left):
    rows = [srow("adopt_bought", "m", 0, [S_A]), srow("upgrade", "u", 1, [S_A]),
            *[srow("acquire", f"d{i}", i + 2, [S_A], "new") for i in range(12)], srow("acquire", "x", 20, [S_B], "new")]
    off = [S_B]
    money = {} if left is None else qobuz(left, 5)
    finished = outlook_rows(rows, off)
    presets, _ = views.how_many(finished, money, ["A"])
    for p in presets:  # `sync run --how-many` sends `ticks`; the sync downloads what today's allowance holds of them
        ids = views.ticks(finished, p["downloads"])
        ran = [SimpleNamespace(kind=r["kind"]) for r in rows if r["id"] in ids]
        downloads = views.downloads_in(ran)
        today = views.estimate(ran, views.gate(money))["qobuz_uses"]
        o = p["outlook"]
        assert (o["today"], o["run_tracks"]) == (today, len(ran) - downloads + today), p["key"]


def test_sync_preview_gives_every_action_an_id_and_the_presets_of_the_scope():
    lines = [PlaylistLine("A", "pa", 1), PlaylistLine("B", "pb", 2)]
    st = state()
    fetched = [FetchedPlaylist(lines[0], [t("a1"), t("a2")], []), FetchedPlaylist(lines[1], [t("b1")], [])]
    actions = [Action("acquire", "a1", "A", t("a1"), (0, 0), reason="new"),
               Action("acquire", "a2", "A", t("a2"), (0, 1), reason="retry"),
               Action("acquire", "b1", "B", t("b1"), (1, 0), reason="new")]

    def preview(**scope):
        read = views.ReadView(Prepared(None, st, Settings(**scope), Plan(st, actions, [], []), None, lines, fetched), NOW)
        return views.sync_preview(read, st, Settings(**scope), TODAY, NOW, False)
    p = preview()
    assert [a["id"] for g in p["groups"] for a in g["actions"]] == ["act:acquire:a1:1", "act:acquire:b1:2",
                                                                      "act:acquire:a2:1"]  # by group, then the run order
    assert [(x["key"], x["downloads"]) for x in p["presets"]] == [("all", 3)] and p["default_how_many"] == "all"
    assert p["plan_id"] is None  # the api stores the plan and gives its id
    assert [x["label"] for x in preview(scope_off=("playlist:pb",))["presets"]] == ["All 2"]  # B's download not counted
    assert [x["label"] for x in preview(weekly_off=("retry",))["presets"]] == ["All 2"]
    gone = preview(scope_off=("playlist:pa", "playlist:pb"))
    assert (gone["presets"], gone["default_how_many"]) == ([], None) and gone["groups"]
    none = views.sync_preview(views.ReadView(), st, Settings(), TODAY, NOW, False)
    assert (none["plan_id"], none["presets"], none["default_how_many"]) == (None, [], None)


def test_the_settings_list_leaves_out_the_watched_folders_and_opens_at_the_first_row_that_needs_the_user():
    status = {"music": {"state": "ok", "path": "/Users/you/Music", "suggested": ""},
              "tools": {"ffmpeg": True, "ffprobe": True, "deno": False}, "auto_upgrade": True, "version": "1.0.0",
              "youtube_music": {"liked_music": False, "can_turn_on": False, "listed": False}}
    source = {"row_text": "not set up", "tone": "none", "card_tone": "default"}
    downloads = {"qobuz": source, "youtube": source, "soundcloud": {**source, "tone": "warn", "card_tone": "warn"}}
    spotify = views.spotify_view(True, True, "DJ One", False, False)
    update = {"state": "up_to_date", "latest": None, "url": None}
    got = views.settings_rows(status, downloads, spotify, update, 3, "/Users/you")
    assert "folders" not in [r["id"] for r in got["rows"]]
    assert got["attention"] == "soundcloud"  # before Programs, which is missing too
    assert {r["id"]: r["line_text"] for r in got["rows"]}["programs"] == "deno missing"
    assert {r["id"]: r["tone"] for r in got["rows"]}["programs"] == views.tools_tone(status["tools"]) == "problem"
    marks = {r["id"]: r["tone"] for r in got["rows"]}
    assert (marks["qobuz"], marks["about"], marks["reports"]) == ("none", None, None)  # a ring for "not set up", no mark else
    assert got["rows"][-1] == {"id": "reports", "tone": None, "line_text": "3 sync reports", "card_tone": "default"}
    quiet = views.settings_rows({**status, "tools": {**status["tools"], "deno": True}}, {**downloads, "soundcloud": source},
                                spotify, update, 0, "/Users/you")
    assert quiet["attention"] == "qobuz"


def test_go_back_asks_only_while_there_is_an_earlier_yt_dlp_and_no_version_waits_for_a_reopen():
    tool = {"version": "1", "source": "built_in", "waiting": None, "previous": None}
    assert views.tools_back({"yt-dlp": tool}) == {"back_text": None, "back_confirm": None}
    earlier = views.tools_back({"yt-dlp": {**tool, "previous": "1"}})
    assert earlier["back_text"] == "Go back to yt-dlp 1" and earlier["back_confirm"] == {
        "title": "Go back to yt-dlp 1?", "body": words.TOOLS_BACK_BODY, "confirm_label": "Go back", "tone": "primary"}
    # a version waits for a reopen: Go back would only cancel it, so the person reopens first
    assert views.tools_back({"yt-dlp": {**tool, "waiting": "2", "previous": "1"}}) == {"back_text": None, "back_confirm": None}
    assert views.tools_back(None) == {"back_text": None, "back_confirm": None}


def test_the_reopen_card_follows_what_waits():
    tool = {"version": "1", "source": "built_in", "waiting": None, "previous": "0"}
    waiting = views.tools_waiting({"yt-dlp": {**tool, "waiting": "2"}})
    assert waiting == {"needs_reopen": True, "reopen_title": words.REOPEN_TITLE,
                       "reopen_text": "Quit Discjockey and open it again to start using yt-dlp 2.",
                       "reopen_quit_text": "Open Discjockey again to start using yt-dlp 2."}
    nothing = {"needs_reopen": False, "reopen_title": None, "reopen_text": None, "reopen_quit_text": None}
    assert views.tools_waiting({"yt-dlp": tool}) == nothing and views.tools_waiting(None) == nothing


def test_the_download_tools_come_in_order_each_named():
    got = views.download_tools_words({"yt-dlp": {"version": "2026.1", "source": "updated", "waiting": None, "previous": None},
                                      "streamrip": {"version": None, "source": "built_in", "waiting": None, "previous": None}})
    assert [(t["name"], t["value_text"]) for t in got] == [("yt-dlp", "2026.1 (updated)"), ("streamrip", "not installed")]


def test_the_settings_rows_are_the_shape_s_in_its_order():
    from typing import get_args
    from discjockey.hub.shapes.setup import SettingsRowId
    assert views.SETTINGS_ROW_ORDER == get_args(get_args(SettingsRowId)[0])


def test_every_program_says_what_it_does_and_how_to_get_it():
    from discjockey import tools
    assert set(words.TOOL_PURPOSE) == set(tools.TOOL_HINTS)  # a new tool needs both, or tool_rows would fail


def test_a_step_s_card_is_good_only_where_the_thing_itself_is_set_up():
    status = {"music": {"state": "ok"}, "import_folders": 0, "spotify_login": False}
    assert views.setup_set_up(status) == ["music"]
    assert views.setup_set_up({"music": {"state": "missing"}, "import_folders": 2, "spotify_login": True}) == ["existing", "spotify"]
    done = dict.fromkeys(views.SETUP_STEP_ORDER, True)
    framed = {r["id"]: r["card_tone"] for r in views.setup_steps(done, views.setup_set_up(status))}
    assert framed == {"music": "good", "existing": "default", "tools": "default", "spotify": "default",
                      "downloads": "default", "playlists": "default"}  # done by being skipped is not set up
    assert {r["card_tone"] for r in views.setup_steps(done)} == {"default"}


def test_the_setup_steps_are_the_shape_s_six_in_its_order():
    from typing import get_args
    from discjockey.hub.shapes.setup import SetupStepId
    assert views.SETUP_STEP_ORDER == get_args(get_args(SetupStepId)[0])
    assert [r["id"] for r in views.setup_steps(dict.fromkeys(views.SETUP_STEP_ORDER, False))] == list(views.SETUP_STEP_ORDER)


def test_a_step_blocks_continue_only_while_it_is_required_and_not_done():
    done = dict.fromkeys(views.SETUP_STEP_ORDER, False)
    rows = {r["id"]: r for r in views.setup_steps(done)}
    assert [r["id"] for r in rows.values() if r["blocked"]] == ["music", "tools", "spotify", "downloads", "playlists"]
    assert not rows["existing"]["blocked"] and rows["existing"]["blocked_text"] is None
    assert not rows["existing"]["continue_filled"]  # Continue skips it: its own button is the filled one
    assert all(not r["continue_filled"] for r in rows.values())
    rows = {r["id"]: r for r in views.setup_steps({**done, "existing": True})}
    assert rows["existing"]["continue_filled"] and not rows["existing"]["blocked"]


def test_the_first_open_required_step_locks_the_later_ones_but_not_the_optional_one():
    done = {"music": True, "existing": False, "tools": True, "spotify": False, "downloads": True, "playlists": False}
    reach = {r["id"]: r["reachable"] for r in views.setup_steps(done)}
    assert reach == {"music": True, "existing": True, "tools": True, "spotify": True, "downloads": True, "playlists": False}
    reach = {r["id"]: r["reachable"] for r in views.setup_steps({**done, "music": False})}
    assert [k for k, v in reach.items() if v] == ["music"]  # no folder: nothing else opens, done or not


def test_setup_done_reads_the_status_facts():
    status = {"music": {"state": "missing"}, "tools": {"ffmpeg": True, "ffprobe": True, "deno": False}, "spotify_state": "left_out",
              "qobuz": False, "qobuz_skipped": False, "existing": 0, "playlists": True}
    assert views.setup_done(status) == {"music": False, "existing": False, "tools": False, "spotify": True,
                                        "downloads": False, "playlists": True}


@pytest.mark.parametrize("state, done", [("connected", True), ("left_out", True), ("not_connected", False), ("not_set_up", False)])
def test_the_spotify_step_is_done_in_the_states_settings_calls_connected_or_left_out(state, done):
    status = {"music": {"state": "ok"}, "tools": {"ffmpeg": True}, "spotify_state": state, "qobuz": True,
              "qobuz_skipped": False, "existing": 0, "playlists": True}
    assert views.setup_done(status)["spotify"] is done


@pytest.mark.parametrize("state, skipped, card", [
    ("connected", False, {"tone": "good", "can_skip": False}),
    ("not_set_up", False, {"tone": "none", "can_skip": True}),
    ("not_connected", False, {"tone": "none", "can_skip": True}),
    ("left_out", True, {"tone": "none", "can_skip": False}),
    ("not_connected", True, {"tone": "none", "can_skip": False}),  # skipped, but a Spotify playlist needs the login
])
def test_setup_spotify_card_marks_the_line_and_offers_the_skip(state, skipped, card):
    assert views.setup_spotify_card(state, skipped) == card


def test_a_tool_fix_is_the_brew_line_of_a_hint_once_per_command():
    hints = {"ffmpeg": "Run: brew install ffmpeg", "ffprobe": "brew install ffmpeg (ffprobe comes with it)", "deno": "get deno"}
    assert views.tool_fixes({"ffmpeg": False, "ffprobe": False, "deno": False}, hints) == {
        "ffmpeg": "brew install ffmpeg", "ffprobe": None, "deno": "get deno"}
    assert views.tool_fixes({"ffmpeg": True, "ffprobe": False, "deno": True}, hints) == {
        "ffmpeg": None, "ffprobe": "brew install ffmpeg", "deno": None}
    assert views.tool_fixes({"ffmpeg": False, "ffprobe": True, "deno": True}, {}) == {"ffmpeg": None, "ffprobe": None, "deno": None}


@pytest.mark.parametrize("reason", ["wrong_song", "added_as_new", "swapped", "repointed", "converted", "renamed",
                                    "placed_missing"])
def test_a_checks_undo_button_says_what_its_question_confirms(reason):
    record = {"reason": reason}
    song = views.undo_facts("t1", True, views.check_view(record))
    question = views.upgrade_undo_confirm([song])
    assert actions.check_buttons([song])["undo"]["label"] == question["confirm_label"]
    assert views.check_view(record)["undo_text"] == question["confirm_label"]
    assert question["title"] == f"{question['confirm_label']}?" and question["tone"] == "primary"


@pytest.mark.parametrize("record, in_rekordbox", [
    ({"reason": "converted", "rekordbox": {"entries": [{}], "kept": []}}, True),
    ({"reason": "converted", "rekordbox": {"entries": [], "kept": []}}, False),
    ({"reason": "converted", "rekordbox": None}, False),
    ({"reason": "swapped"}, True),  # a swap from before rekordbox was written is why it left a check
])
def test_undo_reads_from_the_record_whether_rekordbox_has_the_track(record, in_rekordbox):
    assert views.check_view(record)["in_rekordbox"] is in_rekordbox
    assert views.undo_facts("t1", False, views.check_view(record)) == {
        "key": "t1", "can_undo": False, "reason": record["reason"], "in_rekordbox": in_rekordbox}


@pytest.mark.parametrize("reason", ["wrong_song", "added_as_new", "swapped", "repointed", "converted", "renamed",
                                    "placed_missing", "a_reason_from_later"])
@pytest.mark.parametrize("rekordbox", [{"entries": [1], "kept": []}, None])
def test_every_check_has_a_card_with_steps_or_with_its_whole_text(reason, rekordbox):
    view = views.check_view({"reason": reason, "rekordbox": rekordbox})
    card = views.check_card(view)
    if card["steps"]:
        assert card["tone"] == "warn" and card["summary_text"]
    else:
        assert card["summary_text"] is None and card["lead_text"] == view["text"] and card["hint_text"] is None


def test_an_offset_on_the_half_millisecond_reads_the_same_in_the_step_and_in_the_text():
    check = {"reason": "added_as_new", "match": "shifted", "offset_ms": -12.5, "relocate": True}
    view = views.check_view(check)
    assert "13 ms apart" in view["text"] and "within 13 ms" in view["text"]
    assert views.check_card(view)["steps"][1]["note_text"] == "· your cues fit to within 13\u00a0ms"
    assert views.cue_text({"result": "shifted", "offset_ms": -12.5}) == "aligned by 13 ms, cues stay"

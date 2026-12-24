"""Issue 51 G1a: forgetting a song (`discjockey/forget.py`) and what the planner and the Library views do with the
Never download entry it leaves (plan `docs/2026-12-08-issue51-dont-want-plan.md` §2.1, §2.3, D4, D5, D6)."""
from __future__ import annotations

from datetime import date, datetime

import pytest
from test_hub_views import HOUSE, TECHNO, e, playlist_state, playlist_view, techno_records
from test_planner import TODAY as PLAN_DAY, entry, kinds, own_entry, own_state, pl, st, tr

from discjockey import forget, library
from discjockey.hub import views
from discjockey.planner import desired_folders, plan

DAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 10, 0, 0)


# --- the rules (forget.py) ---

def test_a_song_in_a_playlist_goes_on_never_download_with_every_token_it_was_known_by():
    song = e(aliases=["alias-1", "alias-2"], in_playlists=True, folder="Techno", artist="A", title="T")
    state = {"tracks": {"sp1": song}, "never": {}}
    [f] = forget.forget(state, ["sp1"], DAY)
    assert "sp1" not in state["tracks"]
    assert state["never"] == {"sp1": {"artist": "A", "title": "T", "folder": "Techno", "at": "2026-12-08",
                                       "tokens": ["sp1", "alias-1", "alias-2"]}}
    assert (f.key, f.never_key, f.parked) == ("sp1", "sp1", None) and f.before["aliases"] == ["alias-1", "alias-2"]


def test_a_song_in_no_playlist_gets_no_never_entry():
    state = {"tracks": {"local:1": e(in_playlists=False)}}
    [f] = forget.forget(state, ["local:1"], DAY)
    assert state["tracks"] == {} and state.get("never", {}) == {} and f.never_key is None


def test_an_own_song_linked_to_a_playlist_song_is_left_out_under_its_first_playlist_token():
    # the planner adds the playlist tokens to the own song's aliases when it links (`tracks[key]["aliases"]`)
    state = {"tracks": {"local:7": e(in_playlists=True, aliases=["t1", "t2"], folder="Techno")}}
    [f] = forget.forget(state, ["local:7"], DAY)
    assert f.never_key == "t1" and state["never"]["t1"]["tokens"] == ["t1", "t2"]
    assert "local:7" not in state["never"] and "local:7" not in state["never"]["t1"]["tokens"]


def test_an_own_song_in_a_playlist_with_no_playlist_token_goes_on_no_list():
    song = e(in_playlists=True, aliases=[])
    assert forget.goes_on_never("local:3", song) is False
    state = {"tracks": {"local:3": song}}
    [f] = forget.forget(state, ["local:3"], DAY)
    assert f.never_key is None and state.get("never", {}) == {}


def test_an_entry_the_key_already_has_is_replaced_and_its_tokens_are_merged():
    state = {"tracks": {"sp1": e(aliases=["b"], in_playlists=True)},
             "never": {"sp1": {"artist": "Old", "title": "Old", "folder": "Z", "at": "2026-01-01", "tokens": ["sp1", "a"]}}}
    forget.forget(state, ["sp1"], DAY)
    entry_ = state["never"]["sp1"]
    assert entry_["at"] == "2026-12-08" and entry_["tokens"] == ["sp1", "b", "a"] and entry_["artist"] == "Artist"


def test_an_own_song_already_on_never_download_under_its_own_key_leaves_no_ghost_entry():
    state = {"tracks": {"local:1": e(in_playlists=True, aliases=["qobuz:9"], folder="Techno")},
             "never": {"local:1": {"artist": "Old", "title": "Old", "folder": "Z", "at": "2026-01-01",
                                   "tokens": ["qobuz:5"]}}}
    [f] = forget.forget(state, ["local:1"], DAY)
    assert f.never_key == "qobuz:9"
    assert "local:1" not in state["never"]
    assert state["never"]["qobuz:9"]["tokens"] == ["qobuz:9", "qobuz:5"]
    # an own song with no playlist token has no entry to move: what is under its key stays
    state = {"tracks": {"local:2": e(in_playlists=True, aliases=[])}, "never": {"local:2": {"at": "2026-01-01"}}}
    forget.forget(state, ["local:2"], DAY)
    assert state["never"] == {"local:2": {"at": "2026-01-01"}}


def test_a_key_twice_or_no_song_is_forgotten_once_or_left_out_and_the_parked_file_is_named():
    state = {"tracks": {"x": e(upgrade={"file": "Upgrades ready/A/x.aiff"})}}
    out = forget.forget(state, ["x", "x", "nope"], DAY)
    assert [f.key for f in out] == ["x"] and out[0].parked == "Upgrades ready/A/x.aiff"


# --- apply (forget.py) ---

def test_apply_saves_once_deletes_the_parked_file_after_the_save_and_logs_each_song(tmp_path, monkeypatch):
    paths = library.Paths(tmp_path, support=tmp_path / '.support')
    (tmp_path / "Upgrades ready" / "A").mkdir(parents=True)
    parked = tmp_path / "Upgrades ready" / "A" / "x.aiff"
    parked.write_bytes(b"parked")
    order: list[str] = []
    monkeypatch.setattr(forget.library, "save_state", lambda p, s: order.append(f"save:{parked.exists()}"))
    monkeypatch.setattr(forget.ops, "log_operation", lambda p, when, key, before, what, result, msg: order.append(f"log:{key}:{what}:{msg}"))
    monkeypatch.setattr(forget.rep, "write_not_lossless", lambda p, s: order.append("list"))
    state = {"tracks": {"x": e(upgrade={"file": "Upgrades ready/A/x.aiff"}), "y": e()}}
    done = forget.forget(state, ["x", "y"], DAY)
    forget.apply(paths, state, done, when=NOW, what="don't want", notes={"x": "Forgotten from your library"})
    assert order == ["save:True", "log:x:don't want:Forgotten from your library", "log:y:don't want:", "list"]
    assert not parked.exists()                                              # deleted after the save, not before


def test_apply_never_deletes_a_file_outside_upgrades_ready(tmp_path, monkeypatch):
    paths = library.Paths(tmp_path, support=tmp_path / '.support')
    mine = tmp_path / "Library" / "A"
    mine.mkdir(parents=True)
    (mine / "mine.aiff").write_bytes(b"the user's own")
    logged: list[str] = []
    monkeypatch.setattr(forget.library, "save_state", lambda p, s: None)
    monkeypatch.setattr(forget.ops, "log_operation", lambda p, when, key, before, what, result, msg: logged.append(msg))
    monkeypatch.setattr(forget.rep, "write_not_lossless", lambda p, s: None)
    state = {"tracks": {"x": e(upgrade={"file": "Library/A/mine.aiff"})}}
    forget.apply(paths, state, forget.forget(state, ["x"], DAY), when=NOW, what="don't want")
    assert (mine / "mine.aiff").read_bytes() == b"the user's own"
    assert logged == [forget.PARKED_LEFT]


def test_a_parked_file_that_cannot_be_deleted_does_not_stop_the_other_songs_or_the_log(tmp_path, monkeypatch):
    paths = library.Paths(tmp_path, support=tmp_path / '.support')
    (tmp_path / "Upgrades ready" / "A").mkdir(parents=True)
    first = tmp_path / "Upgrades ready" / "A" / "x.aiff"
    second = tmp_path / "Upgrades ready" / "A" / "y.aiff"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    real = forget.library.delete_parked

    def locked(p, rel):
        if rel.endswith("x.aiff"):
            raise PermissionError("locked")
        return real(p, rel)
    logged: list[tuple[str, str]] = []
    listed: list[str] = []
    monkeypatch.setattr(forget.library, "delete_parked", locked)
    monkeypatch.setattr(forget.library, "save_state", lambda p, s: None)
    monkeypatch.setattr(forget.ops, "log_operation", lambda p, when, key, before, what, result, msg: logged.append((key, msg)))
    monkeypatch.setattr(forget.rep, "write_not_lossless", lambda p, s: listed.append("list"))
    state = {"tracks": {"x": e(upgrade={"file": "Upgrades ready/A/x.aiff"}),
                        "y": e(upgrade={"file": "Upgrades ready/A/y.aiff"})}}
    forget.apply(paths, state, forget.forget(state, ["x", "y"], DAY), when=NOW, what="don't want")
    assert logged == [("x", forget.PARKED_LEFT), ("y", "")] and listed == ["list"]
    assert first.exists() and not second.exists()
    assert forget.PARKED_LEFT == "Its parked file could not be deleted, so it was left alone."


def test_apply_with_no_song_does_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(forget.library, "save_state", lambda *a: pytest.fail("saved"))
    forget.apply(library.Paths(tmp_path, support=tmp_path / '.support'), {"tracks": {}}, [], when=NOW, what="don't want")


# --- the planner (D4, D6) ---

def forgotten(song, key, *others):
    """The state after the song was forgotten (its entry on the never list, no record)."""
    state = st(**{k: v for k, v in others})
    state["tracks"].pop(key, None)
    forget.forget({"tracks": {key: song}, "never": state.setdefault("never", {})}, [key], DAY)
    return state


def never_actions(p):
    return [(a.kind, a.track_id) for a in p.never]


def test_after_the_forget_any_of_the_songs_tokens_plans_one_never_action_in_any_order():
    song = entry(aliases=["t2", "t3"])
    state = forgotten(song, "t1")
    for order in (("t1", "t2", "t3"), ("t3", "t1", "t2"), ("t2", "t3", "t1")):
        p = plan([pl("A", *(tr(t) for t in order))], state, [], PLAN_DAY)
        assert kinds(p) == [] and never_actions(p) == [("acquire", "t1")], order
    # the same song in two playlists is still one song
    p = plan([pl("A", tr("t3")), pl("B", tr("t2"))], state, [], PLAN_DAY)
    assert kinds(p) == [] and never_actions(p) == [("acquire", "t1")]


def test_a_forgotten_song_is_never_linked_to_the_users_own_file():
    song = entry(aliases=["t2"], title="Night Drive", artist="Example Artist", duration_ms=200000)
    state = forgotten(song, "t1")
    mine = own_state(n1=own_entry(1))
    state["tracks"] = mine["tracks"]
    state["decisions"] = mine["decisions"]
    p = plan([pl("A", tr("t2", "Night Drive", "Example Artist", 200000))], state, [e["path"] for e in state["tracks"].values()],
             PLAN_DAY)
    assert kinds(p) == [] and p.questions == [] and never_actions(p) == [("acquire", "t1")]
    assert state["tracks"]["local:1"]["aliases"] == [] and p.state["tracks"]["local:1"]["aliases"] == []   # linked to nothing
    assert p.state["tracks"]["local:1"]["in_playlists"] is False


def test_taking_the_song_off_never_download_plans_a_download_again():
    state = forgotten(entry(aliases=["t2"]), "t1")
    same = [tr("t1", "Same Song"), tr("t2", "Same Song")]
    p = plan([pl("A", *same)], state, [], PLAN_DAY)
    assert kinds(p) == []
    state["never"].pop("t1")                                                 # `never_download(..., never=False)`
    p = plan([pl("A", *same)], state, [], PLAN_DAY)
    assert kinds(p) == [("acquire", "t1")] and p.never == []               # its old record is gone: it is a new song
    assert p.state["tracks"] == {} or "t1" not in p.state["tracks"]        # (the download adds the record)


def test_a_record_that_holds_a_token_wins_over_the_never_entry():
    state = forgotten(entry(aliases=["t2"]), "t1")
    state["tracks"]["t9"] = entry(aliases=["t2"], title="Other", path="Library/A/o.aiff")   # a live song holds t2 now
    p = plan([pl("A", tr("t2"))], state, ["Library/A/o.aiff"], PLAN_DAY)
    assert never_actions(p) == [] and p.state["tracks"]["t9"]["in_playlists"] is True


def test_an_old_never_entry_without_tokens_plans_as_before():
    state = st()
    state["never"] = {"t1": {"artist": "Artist", "title": "x", "folder": "A", "at": "2026-10-18"}}
    p = plan([pl("A", tr("t1"), tr("t2"))], state, [], PLAN_DAY)
    assert kinds(p) == [("acquire", "t2")] and never_actions(p) == [("acquire", "t1")]


def test_the_folder_a_never_song_belongs_in_is_known_through_every_token():
    state = forgotten(entry(aliases=["t2"]), "t1")
    assert desired_folders([pl("A", tr("t2"))], state) == {"t1": "A"}


# --- the Library views (D5) ---

def test_a_playlist_view_and_its_count_leave_out_songs_on_never_download():
    state = playlist_state()
    before = [r["track_id"] for r in playlist_view(state)["rows"]]
    assert before == ["a", "b", "c", "g", "unheard"]
    state["never"] = {"g": {"artist": "Artist", "title": "Gone", "folder": "Techno", "at": "2026-12-01"}}
    state["tracks"].pop("g")                                                  # forgotten: the entry alone is left
    out = playlist_view(state)
    assert [r["track_id"] for r in out["rows"]] == ["a", "b", "c", "unheard"]
    assert out["songs"] == {"listed": 4, "with_file": 3}                      # `songs.listed` leaves it out too
    # the sidebar's number is the distinct songs of the read, never ones included no more
    side = views.sidebar(state, [TECHNO, HOUSE], 0, records=techno_records())
    assert [p["songs"] for p in side["playlists"]] == [4, 2]


def test_a_forgotten_playlist_songs_other_tokens_leave_the_view_too():
    state = playlist_state()
    state["tracks"].pop("a")                                                  # a (alias-a) was forgotten
    state["never"] = {"a": {"artist": "Example Artist", "title": "One", "folder": "Techno", "at": "2026-12-01",
                            "tokens": ["a", "alias-a"]}}
    out = playlist_view(state)
    assert [r["track_id"] for r in out["rows"]] == ["b", "c", "g", "unheard"]   # a and alias-a were one song, both gone
    files = views.library_files(state, "playlist", "Techno", lines=[TECHNO, HOUSE], records=techno_records()).keys
    assert "a" not in files


def test_a_song_that_has_its_file_stays_in_its_playlist_on_never_download():
    """A view leaves out the Never download songs it has no file of. A song whose file is there is still the playlist's:
    the mark then only means it isn't downloaded again if that file is rejected or lost. One that waits as missing is
    left out again."""
    state = playlist_state()
    state["never"] = {"a": {"artist": "Example Artist", "title": "One", "folder": "Techno", "at": "2026-12-01"}}
    out = playlist_view(state)
    assert [r["track_id"] for r in out["rows"]] == ["a", "b", "c", "g", "unheard"]
    assert [r["track_id"] for r in out["also"]] == ["d"] and out["songs"] == {"listed": 5, "with_file": 3}
    side = views.sidebar(state, [TECHNO, HOUSE], 0, records=techno_records())
    assert [p["songs"] for p in side["playlists"]] == [5, 2]
    assert "a" in views.library_files(state, "playlist", "Techno", lines=[TECHNO, HOUSE], records=techno_records()).keys
    state["tracks"]["a"]["missing_since"] = "2026-12-02T09:00:00"
    assert [r["track_id"] for r in playlist_view(state)["rows"]] == ["b", "c", "g", "unheard"]


def test_a_song_not_on_never_download_stays_in_the_view():
    state = playlist_state()
    state["never"] = {"somebody-else": {"artist": "X", "title": "Y", "folder": "Techno", "at": "2026-12-01"}}
    assert [r["track_id"] for r in playlist_view(state)["rows"]] == ["a", "b", "c", "g", "unheard"]


"""The engine's own words that need no screen to test (`discjockey/words.py`)."""
from datetime import date, datetime

import pytest

from discjockey import batches, candidates, convert, events, models, rbstep, rename, upgrades, words
from discjockey.hub import shapes
from discjockey.rekordbox import eligible
from discjockey.rekordbox.write import WriteRefused


@pytest.mark.parametrize("day, today, said", [
    (date(2026, 11, 12), date(2026, 11, 17), "12 Nov"),  # this year: no year
    (date(2026, 1, 1), date(2026, 12, 31), "1 Jan"),  # no zero in front of the day
    (date(2025, 11, 12), date(2026, 11, 17), "12 Nov 2025"),  # another year says it
    (date(2027, 3, 9), date(2026, 11, 17), "9 Mar 2027"),
    (date(2026, 12, 31), date(2026, 1, 1), "31 Dec"),
])
def test_short_day_names_the_month_in_english_and_the_year_only_when_it_isnt_this_one(day, today, said):
    assert words.short_day(day, today) == said


def test_short_day_never_follows_the_locale(monkeypatch):
    import locale
    monkeypatch.setattr(locale, "setlocale", lambda *a, **k: pytest.fail("the locale must not be used"))
    assert [words.short_day(date(2026, m, 1), date(2026, 6, 1)) for m in range(1, 13)] == [
        f"1 {mon}" for mon in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")]


def test_every_step_of_a_run_has_its_words():
    assert tuple(words.STEP_WORDS) == events.STEPS


@pytest.mark.parametrize("kind", ["acquire", "upgrade"])
def test_a_step_s_number_is_its_place_among_the_song_s_steps(kind):
    """`step_number` needs no kind only while every song's steps are the first ones of the table."""
    names = words.step_names(kind)
    said = tuple(words.STEP_WORDS[step].name for step in events.STEPS if words.step_number(step) <= len(names))
    assert names == said
    assert [words.step_number(step) for step in events.STEPS[:len(names)]] == list(range(1, len(names) + 1))


def test_a_step_the_table_lacks_says_its_own_key_and_has_no_place():
    assert (words.step_doing("polish"), words.step_number("polish")) == ("polish", 0)


def test_a_source_or_service_the_lists_lack_says_its_own_key():
    assert words.from_text("tidal", "name") == "tidal · found by name"
    assert words.usage_text("tidal", 1, 5) == "tidal 1 of 5 today"


def test_no_length_check_line_without_the_file_s_length():
    assert words.length_check_text(0.0, 192.0, False) is None


@pytest.mark.parametrize("fields, said", [
    ({"done": 3, "total": 12, "item": "Armin Hermann – Get Naughty", "message": "x"}, "3 of 12 · Armin Hermann – Get Naughty"),
    ({"done": 3, "total": 12, "position_text": "4 of 12", "item": "A - B"}, "4 of 12 · A - B"),  # a sync's song in work
    ({"done": 0, "total": 5, "item": None, "message": "Half way."}, "0 of 5"),  # a known total wins over the message
    ({"done": None, "total": None, "item": "A - B", "message": "Half way."}, "Half way."),  # no total: the message
    ({"done": None, "total": None, "item": "A - B", "message": None}, None),  # nothing to say
])
def test_job_line_says_the_count_then_the_message(fields, said):
    assert words.job_line(fields) == said


@pytest.mark.parametrize("minutes, said", [(5, "~5 min left"), (25, "~25 min left"), (180, "~3 h left"), (0, None)])
def test_the_time_a_run_has_left_is_said_as_a_plan_says_a_time(minutes, said):
    assert words.run_left_text(minutes) == said


def test_a_position_in_a_long_run_has_its_thousands_separator():
    assert words.position_text(1001, 1500) == "1,001 of 1,500"


@pytest.mark.parametrize("kind, said", [
    ("sync", "Sync"), ("refresh", "Playlists read"), ("tidy", "Tidy-up"), ("scan", "Library scan"),
    ("import", "Import"), ("aiff_batch", "AIFF conversion"), ("batch_resume", "AIFF batch"),
    ("upgrade_batch", "Upgrade"), ("auto_upgrade", "Auto-upgrade"), ("missing_files", "Missing files"),
    ("undo_moves", "Undo of a tidy-up"), ("undo_upgrade", "Undo of an upgrade"),
    ("use_candidate", "Download of a version"), ("use_link", "Download from a link"),
    ("supersede", "Same-song choice"), ("update_tools", "Tools update"), ("rollback_tools", "Tools rollback"),
    ("hide", "Hide"),  # a kind with no entry says its own name
    ("set_sync_scope", "Set sync scope"),
])
def test_job_title_names_the_job_kind_in_sentence_case(kind, said):
    assert words.job_title(kind) == said


def test_every_job_kind_with_a_result_has_a_title():
    from discjockey.hub import shapes
    titles = {kind: words.job_title(kind) for kind in shapes.RESULTS}
    assert all(title and "_" not in title and title[0].isupper() for title in titles.values()), titles


@pytest.mark.parametrize("kind, via, line, said", [
    ("sync", "terminal", "4 of 60", "Sync running in the Terminal · 4 of 60"),
    ("sync", "terminal", None, "Sync running in the Terminal"),  # no progress yet: no dangling dot
    ("tidy", "window", "12 of 80 · Techno", "Tidy-up running in another window · 12 of 80 · Techno"),
    ("scan", "window", None, "Library scan running in another window"),
    ("sync", None, "1 of 2", "Sync running in the Terminal · 1 of 2"),  # a record without `via` is told as the Terminal's
    (None, None, None, "A Discjockey command is running in the Terminal"),  # no registry entry: nobody can name it
    (None, "terminal", "4 of 60", "A Discjockey command is running in the Terminal"),  # a line alone names nothing
])
def test_holder_text_says_which_job_where_and_how_far(kind, via, line, said):
    assert words.holder_text(kind, via, line) == said


@pytest.mark.parametrize("via, said", [
    ("terminal", "In the Terminal"), ("window", "In another window"),
    (None, "In the Terminal"),  # a record without `via` is told as the Terminal's, as `holder_text` does
])
def test_holder_where_says_where_the_holder_runs(via, said):
    assert words.holder_where(via) == said


# --- Download limits (V6.9; the sentences themselves are pinned by tests/fixtures/parity/limits.json) ---

@pytest.mark.parametrize("minutes, said", [(None, ("—", "")), (0, ("~0", "min")), (75, ("~75", "min")),
                                           (119, ("~119", "min")), (120, ("~2", "h")), (135, ("~2.5", "h")),
                                           (200, ("~3.5", "h")), (210, ("~3.5", "h"))])
def test_minutes_estimate_is_minutes_below_two_hours_then_half_hours(minutes, said):
    assert words.minutes_estimate(minutes) == said


def test_a_stored_time_is_read_as_the_local_clock():
    assert words.clock("2026-10-19T21:47:03") == "21:47"
    assert words.day_month("2026-10-19T23:59:00", "2026-10-20") == "19 Oct"
    assert words.day_month("2025-12-31T10:00:00", "2026-01-02") == "31 Dec 2025"  # the year only when another
    aware = "2026-10-19T21:47:03+00:00"  # a time with an offset is converted to this Mac's clock
    assert words.clock(aware) == datetime.fromisoformat(aware).astimezone().strftime("%H:%M")


def test_last_download_compares_the_local_day_with_today():
    assert words.last_download("2026-10-20T00:05:00", "2026-10-20") == "last download 00:05"
    assert words.last_download("2026-10-19T23:55:00", "2026-10-20") == "last download 19 Oct"


def test_the_verdict_clamps_its_level():
    assert words.verdict_title(0) == words.verdict_title(1) and words.verdict_sub(99) == words.verdict_sub(5)


def test_every_kind_has_both_titles_and_a_pace_word_for_a_pace_kind_only():
    from discjockey.accounts import SERVICE_SIGNALS
    kinds = {k for kinds in SERVICE_SIGNALS.values() for k in kinds}
    assert set(words.SIGNAL_OK) == set(words.SIGNAL_BAD) == kinds
    assert set(words.PACE) < kinds and not {"login_failed", "cookies_unreadable"} & set(words.PACE)
    assert words.limit_suggestion("Qobuz", "search_failed", 3) == "Qobuz failed 3 searches this week."
    assert words.limit_suggestion("Qobuz", "auto_stop", 1) == "Qobuz made Discjockey pause once this week."


# --- Playlists (V6.10; the sentences themselves are pinned by tests/fixtures/parity/playlists.json) ---

def test_every_setting_a_row_can_need_has_its_line():
    from typing import get_args
    from discjockey.hub.shapes.common import SettingKey
    assert set(words.NEEDS_SETTING_LINE) == set(get_args(get_args(SettingKey)[0]))


@pytest.mark.parametrize("n, route, said", [
    (1, None, "1 track will go to another folder"),
    (3, None, "3 tracks will go to another folder"),
    (1, ("Hard_Bounce", "Powertrance"), "1 track will go to Powertrance instead of Hard_Bounce"),
    (2, ("Hard_Bounce", "Powertrance"), "2 tracks will go to Powertrance instead of Hard_Bounce"),
])
def test_the_reroute_headline_says_where_the_tracks_go(n, route, said):
    assert words.reroute_headline(n, route) == said


def test_the_headlines_of_a_change_count_in_the_singular_and_plural():
    assert words.rename_headline(1) == "1 track will go to the new folder name"
    assert words.rename_headline(4) == "4 tracks will go to the new folder name"
    assert words.add_headline(1, 1) == "1 new download, about 1 day at the current limit"
    assert words.add_headline(24, 3) == "24 new downloads, about 3 days at the current limit"
    assert words.check_downloads(1) == "1 download, counted toward your Qobuz limit"
    assert words.check_downloads(30) == "30 downloads, counted toward your Qobuz limit"
    assert words.save_headline(1) == "1 file would sit in a different folder"
    assert words.save_headline(5) == "5 files would sit in a different folder"


def test_a_found_playlist_line_leaves_out_what_is_not_known_and_a_track_note_needs_no_badge():
    assert words.playlist_found_line("Qobuz", "yours", 18) == "Qobuz · yours · 18 tracks"
    assert words.playlist_found_line("Spotify", "", None) == "Spotify"
    assert words.playlist_found_line("Spotify", "", 1) == "Spotify · 1 track"
    assert words.playlist_read_line(True) != words.playlist_read_line(False)
    assert words.playlist_track_note(False, True, False) == "never download"
    assert words.playlist_track_note(False, True, True) == "never download"
    assert words.playlist_track_note(False, False, False) == "not downloaded yet"
    assert words.playlist_track_note(True, True, True) is None and words.playlist_track_note(True, False, True) is None
    assert words.playlist_track_note(False, False, True) is None  # a file whose quality is not known says nothing


def test_an_account_says_its_state_in_four_forms_and_a_check_of_another_year_says_its_year():
    rung = {"state": "on", "browser": "chrome", "browser_name": "Chrome", "profile": "Profile 2", "profile_name": "DJ",
            "last_check": {"ok": True, "problem": None, "kbps": 256, "at": "2025-12-30T09:00:00"}, "tracks": 0}
    assert words.account_row("youtube", rung, "2026-10-22") == "via Chrome (DJ) · 256 kbps · checked 30 Dec 2025"
    assert words.account_title("youtube", rung) == "Signed in via Chrome (DJ)"  # the title never says when
    assert words.account_sub("youtube", rung, "2026-10-22") == "256 kbps · checked 30 Dec 2025"
    assert words.account_compact("youtube", rung, "2026-10-22") == words.account_row("youtube", rung, "2026-10-22")


def test_a_login_not_set_up_says_what_it_gives_in_the_row_and_the_compact_head():
    rung = {"state": "off", "browser": None, "browser_name": None, "profile": None, "profile_name": None,
            "last_check": None, "tracks": 0}
    assert words.account_row("soundcloud", rung, "2026-10-22") == "not set up · about 256 kbps instead of 130"
    assert words.account_compact("soundcloud", rung, "2026-10-22") == "about 256 kbps instead of 130"
    assert words.account_title("soundcloud", rung) == "Not set up yet"
    assert words.account_sub("soundcloud", rung, "2026-10-22") is None


def test_the_ladder_says_each_rung_in_the_full_and_the_compact_form():
    ladder = {"qobuz": "paused", "youtube": "paused", "soundcloud": "off", "accounts": False}
    assert [words.ladder_rung_text(r, ladder, False) for r in ("qobuz", "own", "premium", "free")] == [
        "signed in · paused today", "SoundCloud download button · no login needed", "YouTube Premium paused today",
        "YouTube Music, SoundCloud, YouTube · the last resort"]
    assert [words.ladder_rung_text(r, ladder, True) for r in ("qobuz", "own", "premium", "free")] == [
        "paused today", "no login needed", "YouTube paused today", "the last resort"]
    assert words.ladder_line(ladder) == "Songs Qobuz doesn't have come from free YouTube at about 130 kbps."


def test_a_chip_and_the_sign_out_question_name_the_account():
    assert words.ladder_chip_label("soundcloud", "no_premium") == "SoundCloud Go+: Go+ not confirmed"
    assert words.ladder_chip_label("youtube", "off") == "YouTube Premium: not set up"
    assert words.sign_out_title("youtube") == "Sign out of YouTube Premium?"
    assert words.gain_caption("soundcloud") == "with Go+ · about 130 without"
    assert words.qobuz_share_text(443) == "lossless from Qobuz · of 443"


def test_a_login_offer_says_what_was_found_or_not_and_what_signing_in_does():
    found = {"kind": "found", "browser": "chrome", "browser_name": "Chrome", "profile_name": "DJ", "searched": []}
    none = {"kind": "none", "browser": "chrome", "browser_name": "Chrome", "profile_name": None,
            "searched": ["Chrome", "Firefox", "Brave"]}
    assert words.login_offer_text("youtube", found) == "Found your YouTube login in Chrome (DJ)."
    assert words.login_offer_hint("youtube", found, "Chrome") == "Use it, and Discjockey checks one song for the 256 kbps."
    assert words.login_offer_text("soundcloud", none) == "No SoundCloud login in Chrome, Firefox or Brave."
    noticed = "Discjockey notices the login by itself."
    assert words.login_offer_hint("youtube", none, "Chrome") == f"Sign in opens YouTube in Chrome, your default browser. {noticed}"
    assert words.login_offer_hint("youtube", {**none, "profile_name": "DJ"}, "Chrome") == f"Sign in opens YouTube in Chrome (DJ). {noticed}"
    assert words.login_offer_hint("youtube", {**none, "browser_name": "Firefox"}, "Chrome") == f"Sign in opens YouTube in Firefox. {noticed}"
    nobody = {**none, "browser": None, "browser_name": None, "searched": []}
    assert words.login_offer_text("youtube", nobody) == "No browser Discjockey can read is on this Mac."
    assert words.login_offer_hint("youtube", nobody, None) == "Install Chrome or Firefox, sign in there, then look again."
    safari = {"kind": "unreadable", "browser": "safari", "browser_name": "Safari", "profile_name": None, "searched": [],
              "needs_full_disk_access": True}
    assert "Full Disk Access" in words.login_offer_hint("youtube", safari, None)
    assert words.login_offer_text("youtube", safari) == "macOS didn't let Discjockey read Safari's logins."
    other = {**safari, "browser": "chrome", "browser_name": "Chrome", "needs_full_disk_access": False}
    assert words.login_offer_text("youtube", other) == "macOS didn't let Discjockey read Chrome's login."
    assert "Always Allow" in words.login_offer_hint("youtube", other, None)
    assert [words.or_list(n) for n in ([], ["A"], ["A", "B"])] == ["", "A", "A or B"]


def test_the_keychain_warning_names_the_browser_until_it_was_checked_once():
    assert words.keychain_hint("chrome", False) == "macOS will ask about “Chrome Safe Storage” once. Click Always Allow."
    assert "Microsoft Edge Safe Storage" in words.keychain_hint("edge", False)
    assert [words.keychain_hint(b, c) for b, c in (("chrome", True), ("firefox", False), ("safari", False), (None, False))] \
        == [None] * 4


def test_the_browser_menu_marks_a_row_and_a_sign_in_says_where_it_stands():
    assert words.login_choice_note(True, True, True) == "needs Full Disk Access"
    assert words.login_choice_note(False, True, True) == "signed in"
    assert words.login_choice_note(False, False, True) == "default browser"
    assert words.login_choice_note(False, False, False) is None
    assert words.login_choice_label("Chrome", "Work") == "Chrome · Work" and words.login_choice_label("Safari", None) == "Safari"
    assert words.sign_in_phase("waiting", "Chrome") == "Waiting for your sign-in in Chrome…"
    assert words.sign_in_phase("checking", "Chrome") == "Checking one song…"
    assert words.sign_in_hint("waiting") == "Use the window that just opened to sign in. Discjockey keeps watching for 10 minutes."
    assert words.sign_in_hint("checking") is None


def test_a_path_shows_the_home_folder_as_a_tilde_and_only_for_that_folder():
    assert words.short_path("/Users/you/Music/Discjockey", "/Users/you") == "~/Music/Discjockey"
    assert words.short_path("/Users/you", "/Users/you/") == "~"
    assert words.short_path("/Users/you/Musical", "/Users/you/Music") == "/Users/you/Musical"  # a sibling folder is no part of home
    assert words.short_path("/Volumes/DJ SSD/Music", "/Users/you") == "/Volumes/DJ SSD/Music"


def test_a_version_drops_a_zero_patch_only_when_it_is_x_y_z():
    assert [words.short_version(v) for v in ("1.8.0", "1.10.0", "1.8.1", "1.8.0rc1", "odd", "1.8")] \
        == ["1.8", "1.10", "1.8.1", "1.8.0rc1", "odd", "1.8"]
    assert words.update_about("available", None) is None and words.update_about("unknown", "1.8.0") is None
    assert words.update_link("available", "1.8.0", None) is None


def test_the_tools_say_what_changed_and_what_waits_for_a_reopen():
    assert words.tools_change_lines({"yt-dlp": "a", "streamrip": None}, {"yt-dlp": "a", "streamrip": "2"}) \
        == ["yt-dlp a (already the newest)", "streamrip not installed → 2"]
    assert words.tool_value("2025.10.22", "updated") == "2025.10.22 (updated)"
    assert words.tool_value(None, "updated") == "not installed"
    assert words.tool_line("deno", False) == "missing · helps with YouTube downloads"
    assert words.reopen_text("2026.1.1", False).startswith("Quit Discjockey") and words.reopen_text("2026.1.1", True).startswith("Open")


def test_the_tidy_count_line_says_the_routes_and_how_many_folders():
    assert words.library_place("") == "Library" and words.library_place("Sets/not_lossless") == "Sets/not_lossless"
    assert words.tidy_count([]) is None and words.tidy_count([("A", "B", 0)]) is None
    assert words.tidy_count([("", "Sets", 3)]) == "3 files move from Library to Sets."
    assert words.tidy_count([("A", "B", 1), ("C", "B", 2)]) == "3 files move: 1 from A to B, 2 from C to B."
    assert words.tidy_count([("A", "B", 1), ("B", "C", 1), ("C", "D", 1), ("D", "A", 1)]) == "4 files move between 4 folders."
    assert words.undo_row_name("Sets_2025", "folder") == "Sets_2025, the whole folder"
    assert words.undo_row_name("A - B", "file") == "A - B"


def test_setup_says_why_continue_is_off_for_every_required_step_and_never_for_the_optional_one():
    assert [words.setup_step_blocked(s) for s in ("music", "tools", "spotify", "downloads", "playlists")] == [
        "Choose your music folder first.", "Install the missing programs, then Check again.",
        "Connect Spotify, or choose I don't use Spotify.", "Sign in to Qobuz, or choose I don't have Qobuz.",
        "Add a playlist first."]
    with pytest.raises(KeyError):
        words.setup_step_blocked("existing")


def test_the_spotify_line_of_setup_joins_into_its_sentence():
    line = lambda state, user=None: "".join(p["text"] for p in words.setup_spotify_parts(state, user))
    assert line("left_out") == "Left out. Connect it here or in Settings when a playlist of yours is on Spotify."
    assert [p["text"] for p in words.setup_spotify_parts("left_out", None) if p["strong"]] == ["Left out."]
    assert line("connected", "dj") == "Connected as dj" and line("connected") == "Connected"
    assert not any(p["strong"] for p in words.setup_spotify_parts("not_set_up", None))


def test_counts_carry_their_thousands_and_files_say_one_in_the_singular():
    assert (words.count(0), words.count(999), words.count(1240), words.count(1234567)) == ("0", "999", "1,240", "1,234,567")
    assert (words.files_count(0), words.files_count(1), words.files_count(2), words.files_count(12400)) == (
        "0 files", "1 file", "2 files", "12,400 files")


def test_the_import_card_says_each_phase_with_counts_where_it_counts():
    assert words.import_phase("scan", 0, 0) == "Looking for music files"
    assert words.import_phase("facts", 12, 40) == "Reading what your files are · 12 of 40"
    assert words.import_phase("tags", 340, 1500) == "Reading tags · 340 of 1,500"
    assert words.import_phase("sound", 1, 2) == "Checking the sound · 1 of 2"
    assert words.import_phase("link", 0, 0) == "Linking to your playlists"
    assert words.import_share("tags", 375, 1500) == 0.25 and words.import_share("facts", 10, 40) == 0.25
    assert words.import_share("scan", 0, 0) is None and words.import_share("link", 0, 0) is None
    assert words.import_share("tags", 0, 0) is None  # no files in the phase: nothing to fill
    assert words.import_share("sound", 1600, 1500) == 1.0  # a phase never fills past the bar
    assert words.done_share(-1, 10) == 0.0 and words.done_share(3, -1) is None


def test_a_stopped_or_finished_import_counts_its_files_in_the_singular_and_with_thousands():
    assert words.import_stopped(1) == "Import stopped with 1 file to go. It carries on where it stopped."
    assert words.import_stopped(1160) == "Import stopped with 1,160 files to go. It carries on where it stopped."
    assert (words.import_done(1), words.import_done(1240)) == ("Imported 1 file.", "Imported 1,240 files.")


def test_a_folders_state_line_never_carries_the_imports_run_numbers_only_how_many_of_its_files_wait():
    assert words.folder_state("library", "scanning", 4) == "Always watched"
    assert [words.folder_state("import", s, 0) for s in ("online", "offline", "missing", "scanning")] == [
        "Online", words.OFFLINE_WORDS, words.FOLDER_NOT_FOUND_LINE, "Checking for new files"]
    assert [words.folder_state("import", "importing", n) for n in (0, 1, 1500)] == [
        "Importing", "1 file waiting", "Importing · 1,500 waiting"]


def test_a_folder_is_named_by_its_short_path_only_when_another_has_its_name():
    assert words.folder_label("Crates", "/Users/you/Music/Crates", True, "/Users/you") == "Crates (~/Music/Crates)"
    assert words.folder_label("Crates", "/Users/you/Music/Crates", False, "/Users/you") == "Crates"
    assert words.folders_count(1) == "1 folder" and words.folders_count(1240) == "1,240 folders"


def test_settings_row_of_the_folders_names_the_first_folder_away_else_counts():
    away = {"state": "offline", "name": "Crates", "path": "/Volumes/D/Crates", "shared": True}
    assert words.folders_row_line(away, 2, 10, "/Users/you") == "Crates (/Volumes/D/Crates) is offline"
    assert words.folders_row_line({**away, "state": "missing", "shared": False}, 2, 10, "") == "Crates isn't found"
    assert words.folders_row_line(None, 0, 0, "") == "Library only"
    assert words.folders_row_line(None, 2, 1240, "") == "2 folders · 1,240 files"
    assert words.folders_row_line(None, 1, 1, "") == "1 folder · 1 file"


def test_an_unreadable_file_says_where_it_is_and_the_list_heads_with_its_count():
    assert words.unreadable_label(3) == "Couldn't read (3)" and words.unreadable_label(1240) == "Couldn't read (1,240)"
    root = ("/Volumes/D/Music", "Music")
    assert words.unreadable_where("/Volumes/D/Music/Old/Sets/a.wav", *root, "/Users/you") == "Old/Sets"
    assert words.unreadable_where("/Volumes/D/Music/a.wav", *root, "/Users/you") == "Music"
    assert words.unreadable_where("/Volumes/D/Musical/a.wav", *root, "/Users/you") == "Music"  # not inside it
    assert words.unreadable_where("/Users/you/Crates/a.wav", None, None, "/Users/you") == "~/Crates"


def test_the_removal_question_names_the_folder_and_leads_with_its_place_when_two_share_a_name():
    assert words.removal_title("Music") == "Remove Music?"
    assert words.removal_body(1, 0, None) == "Discjockey forgets its 1 file. The files stay where they are."
    assert words.removal_body(10, 0, "~/Music").startswith("This is the folder at ~/Music. Discjockey forgets its 10 files.")
    assert words.removal_body(10, 1200, None).endswith("1,200 songs from your playlists had their only copy there. "
                                                       "They will be downloaded again at the next sync.")


def test_a_link_cut_short_stays_whole_where_it_is_no_link():
    assert words.short_url(None) is None and words.short_url("") is None
    assert words.short_url("mailto:someone") == "mailto:someone" and words.short_url("https://[bad") == "https://[bad"
    assert words.short_url("https://WWW.Example.com/?q=1") == "example.com?q=1"


def test_every_problem_kind_has_a_headline_and_every_goto_a_problem_that_leads_there():
    kinds = shapes.values("ProblemKind")
    assert set(words.PROBLEM_TITLES) == set(kinds)
    assert set(words.PROBLEM_ACTIONS) <= set(kinds)
    reached = {action["goto"] for kind in kinds for service in (None, *models.SERVICE_NAMES)
               if (action := words.problem_action(kind, service))}
    assert reached == set(shapes.values("ProblemGoto"))


def test_the_librarys_row_words():
    assert words.row_dim_text(off=True, here=True, playlists=0) == "Not in any playlist any more"
    assert words.row_dim_text(off=True, here=True, playlists=1) == "Its playlist is switched off"
    assert words.row_dim_text(off=True, here=True, playlists=2) == "Its playlists are switched off"
    assert words.row_dim_text(off=True, here=False, playlists=1) is None
    assert words.row_dim_text(off=False, here=True, playlists=1) is None
    assert words.in_place("Techno 2019") == "in Techno 2019" and words.in_place(None) is None
    assert words.names_text(["Hard_Bounce", "Bouncy"]) == "Hard_Bounce, Bouncy" and words.names_text([]) is None


def test_the_sidebars_tooltips_count_with_thousands():
    assert words.songs_count(1) == "1 song" and words.songs_count(1240) == "1,240 songs"
    assert words.tracks_count(1) == "1 track" and words.tracks_count(1240) == "1,240 tracks"
    assert "1,240 folders with music" in words.watched_tip("~/Sets", 5, 0, 1240, True, "here")
    assert "has 1,240 folders with music" in words.crate_tip("Sets › A", 1, "here", "Sets", True, True, 1240)


def test_the_replace_button_names_the_result_and_how_many():
    assert words.replace_label(True) == "Replace with lossless"
    assert words.replace_label(False) == "Replace with the better version"
    assert words.replace_label(True, 3) == "Replace 3 with lossless"
    assert words.replace_label(False, 1240) == "Replace 1,240 with the better versions"
    assert words.moved_text(1200) == "Moved 1,200 ms to sit on your cues"


def test_the_words_of_a_selection_count_with_thousands_and_say_one_in_the_singular():
    assert (words.way_label("same_track", None), words.way_label("new_track", 1240)) == ("Same track", "New track · 1,240")
    assert words.keeps_text(1) == "1 keeps its cues, playlists and history"
    assert words.keeps_text(1240) == "1,240 keep their cues, playlists and history"
    assert words.may_differ_text(1240) == "1,240 may be another edit: listen first"
    assert words.before_text(1240, 1, 0) == "1,240 upgrades keep their cues. 1 needs your choice and stays."
    assert words.before_text(1, 0, 2) == "1 upgrade keeps its cues. 2 wait for something else."
    assert words.before_text(0, 2, 2) is None and words.before_text(3, 0, 0) is None
    assert (words.discard_label(1), words.discard_label(1240)) == ("Discard the new version", "Discard 1,240 new versions")


def test_the_questions_count_with_thousands_and_name_the_one_reason_shared_by_all():
    assert words.discard_title(1200) == "Throw away 1,200 new versions?"
    assert words.undo_many_label(1200) == "Undo 1,200"
    assert words.undo_many_question(["converted"] * 1200)[0] == "Undo 1,200 conversions?"
    assert words.skipped_why(["a", "a"]) == "a."  # said as a sentence, also when a reason ends without a stop
    assert words.skipped_why(["a", "b"]) is None and words.skipped_why([]) is None


def test_a_song_is_named_by_the_parts_it_has_and_a_question_mark_only_without_both():
    assert words.song_name({"artist": "Artist", "title": "Song"}) == "Artist – Song"
    assert words.song_name({"artist": "", "title": "Song"}) == "Song"
    assert words.song_name({"artist": "Artist", "title": None}) == "Artist"
    assert words.song_name({"artist": "  ", "title": ""}) == "?"
    assert words.song_name({}) == "?"


def test_a_rows_second_line_leaves_out_an_empty_part():
    assert words.row_sub("Techno", "128 kbps") == "Techno · 128 kbps"
    assert words.row_sub("", "128 kbps") == "128 kbps"
    assert words.row_sub("Techno", "") == "Techno"


def test_every_file_state_that_has_a_line_has_a_short_tag_and_the_others_have_none():
    assert set(words.AWAY_TAG) == set(words.FILE_STATE_TEXT)
    assert (words.away_tag("offline"), words.away_tag("here"), words.away_tag("no_file")) == ("Offline", None, None)



def test_a_versions_second_line_is_its_artist_and_what_it_is_to_the_song():
    assert words.version_line("Armin Hermann", False, False) == "Armin Hermann"
    assert words.version_line("Armin Hermann", True, True) == "Armin Hermann · current version · rejected before"
    assert words.version_line("", False, True) == "rejected before"


def test_only_a_source_that_cannot_preview_says_why():
    said = {source: words.no_preview_text(source) for source in candidates.SOURCE_RANK}
    assert {s for s, why in said.items() if why is None} == set(candidates.FALLBACK)


def test_every_refusal_of_an_undo_reads_as_a_sentence_in_its_row():
    """The window shows `UndoItem.message` as it comes: a capital at the start, a full stop at the end. rekordbox is
    written as it is, and a sentence about one file starts with the file's name."""
    said = [*upgrades.UNDO_REFUSED.values(), *upgrades.UNDO_REFUSED_RENAMED.values(), *upgrades.UNDO_BLOCKED.values(),
            batches.NEWER_BATCH]
    assert [s for s in said if not ((s[0].isupper() or s.startswith("rekordbox ")) and s.endswith("."))] == []


# --- one list of reasons (V6.5): the sentence of an item that did not go ---

ITEM_ACTIONS = (*batches.RUNNABLE, "add_new", "discard")


def test_every_item_that_did_not_go_reads_as_a_sentence():
    said = [batches.words(reason, action) for reason in eligible.REASONS for action in ITEM_ACTIONS]
    said += [batches.words("rename_blocked", "rename", rename.NO_FREE_NAME)]
    assert [s for s in said if not ((s[0].isupper() or s.startswith("rekordbox ")) and s.endswith("."))] == []
    assert [s for s in said if "{" in s] == []


def test_a_placement_never_offers_new_track():
    assert [r for r in eligible.REASONS if "New track" in batches.words(r, "place")] == []


def test_a_placements_write_refusal_does_not_offer_new_track():
    """The journal entry of a placement is Same track's (`source` upgrade), its check says `placed_missing`."""
    for reason in ("rekordbox_unreadable", "unclean", "changed", "cloud"):
        with pytest.raises(rbstep.Skipped) as refused:
            rbstep.raise_refusal(WriteRefused(reason), {"source": "upgrade", "check": {"reason": "placed_missing"}})
        assert str(refused.value) == batches.words(reason, "place")
    with pytest.raises(rbstep.Skipped, match="Choose New track"):
        rbstep.raise_refusal(WriteRefused("rekordbox_unreadable"), {"source": "upgrade", "check": {}})


def test_a_reason_the_list_no_longer_knows_says_the_general_sentence():
    for action in ITEM_ACTIONS:
        assert batches.words("a_reason_of_an_older_batch", action) == words.SKIPPED_UNKNOWN


def rows(*pairs):
    return [{"action": action, "state": state} for action, state in pairs]


@pytest.mark.parametrize("did, not_done, left", [
    ("same_track", "2 not upgraded", "1 left"),
    ("add_new", "2 not added", "1 left"),
    ("discard", "2 not discarded", "1 left"),
    ("place", "2 not put in", "1 left"),
    ("convert", "2 left as they are", "1 still to do"),
    ("rename", "2 left as they are", "1 still to do"),
])
def test_the_titles_of_a_batchs_lists_say_what_it_did_not_do(did, not_done, left):
    results = rows((did, "done"), (did, "skipped"), (did, "failed"), (did, "planned"))
    assert (words.not_done_title(results), words.left_title(results)) == (not_done, left)
    assert (words.not_done_title(results[:1]), words.left_title(results[:1])) == (None, None)


def test_the_files_a_plan_or_a_batch_leaves_are_titled_with_their_number():
    assert [words.aiff_left_title(n) for n in (0, 1, 2, 1200)] == [
        None, "1 left as it is", "2 left as they are", "1,200 left as they are"]


def test_a_kind_of_a_plan_reads_as_its_fixed_words_else_its_format_becoming_aiff():
    assert words.aiff_kind_text("name", "AIFF") == "Clean name only"
    assert words.aiff_kind_text("wavpack", "WavPack") == "WavPack → AIFF"


def test_a_batch_of_several_things_is_one_of_files_only_without_a_same_track():
    files = rows(("convert", "failed"), ("rename", "planned"))
    assert (words.not_done_title(files), words.left_title(files)) == ("1 left as it is", "1 still to do")
    mixed = rows(("same_track", "failed"), ("convert", "planned"))
    assert (words.not_done_title(mixed), words.left_title(mixed)) == ("1 not upgraded", "1 left")
    many = rows(*[("discard", "skipped")] * 1200)
    assert words.not_done_title(many) == "1,200 not discarded"


@pytest.mark.parametrize("results, line", [
    (rows(("add_new", "done"), ("add_new", "done")), "2 tracks added as new."),
    (rows(("discard", "done")), "1 new version discarded."),
    (rows(("convert", "done"), ("rename", "done")), "2 files: 1 made AIFF, 1 given its clean name."),
    (rows(("same_track", "done"), ("same_track", "done"), ("convert", "done")),
     "3 tracks: 2 upgraded, 1 made AIFF."),
    (rows(("convert", "done"), ("rename", "failed")), "1 file made AIFF. 1 left as it is."),
    (rows(("convert", "skipped")), "1 left as it is."),
    (rows(("same_track", "failed"), ("convert", "skipped")), "2 not upgraded."),
    (rows(("same_track", "done"), ("same_track", "planned")), "1 track upgraded, your cues stayed. 1 left."),
    ([], None),
])
def test_the_line_of_a_finished_batch(results, line):
    assert words.batch_line({"results": results}) == line


@pytest.mark.parametrize("size, text", [(35_000_000, "+35 MB"), (1_240_000_000, "+1.2 GB"), (1, "+1 MB")])
def test_the_space_a_convert_takes(size, text):
    assert words.aiff_space_text(size) == f"{text}; your original goes to Superseded/"


def test_what_a_plan_promises_counts_with_a_thousands_separator_and_says_one_as_one():
    assert words.aiff_plan_lossy(0) is None and words.aiff_format_text(0) is None
    assert words.aiff_plan_lossy(1200).startswith("1,200 of these are lossy: an AIFF made from them sounds")
    assert words.aiff_originals_text(1, 60_000_000) == "Your original (60 MB) goes to Superseded/ on the same drive."
    assert words.aiff_keeps_text(2).startswith("Your tracks keep their ")


@pytest.mark.parametrize("actions, line", [
    (["convert", "convert"], "2 files would be made AIFF."),
    (["convert"], "1 file would be made AIFF."),
    (["rename"], "1 file would be given its clean name."),
    (["rename"] * 3, "3 files would be given their clean names."),
    (["convert", "rename", "convert"], "2 files would be made AIFF, 1 given its clean name."),
    (["convert", "rename", "rename"], "1 file would be made AIFF, 2 given their clean names."),
    (["convert"] * 1200, "1,200 files would be made AIFF."),
])
def test_the_line_over_the_dry_run_of_a_plan_says_what_would_happen(actions, line):
    plan = {"total": len(actions), "empty_text": None, "items": [{"action": a} for a in actions]}
    assert words.aiff_plan_line(plan) == line


def test_the_line_of_a_plan_with_no_file_to_change_is_its_empty_words_or_says_that_some_are_left():
    empty = {"total": 0, "items": [], "empty_text": words.aiff_empty_text("lossless", "rename")}
    assert words.aiff_plan_line(empty) == "Nothing to rename: every clean AIFF here has its clean name."
    assert words.aiff_plan_line({**empty, "empty_text": None}) == "Nothing can be changed now."
    assert words.aiff_none_text("cdj", None, False) == words.NOTHING_TO_CHANGE
    assert words.aiff_none_text("lossless", None, False) == words.EMPTY_VIEW
    assert words.aiff_none_text("lossless", "rename", True) == words.AIFF_NONE_NOW


@pytest.mark.parametrize("row, note, said", [
    ({"state": "skipped", "message": "Analyse it again."}, "rekordbox is open.", "Analyse it again."),
    ({"state": "failed", "message": "Disk full."}, None, "Disk full."),
    ({"state": "planned"}, "rekordbox is open.", "rekordbox is open."),
    ({"state": "done", "message": None}, "Stopped.", None),
])
def test_why_the_one_song_of_a_batch_did_not_go(row, note, said):
    assert words.one_song_text({"results": [row]}, note) == said


def test_the_sync_scope_line_groups_the_thousands_of_its_counts():
    assert words.plan_scope_text(9, 1200, 1, False) == "to sync in 1,200 playlists and 1 folder"


def test_the_lines_beside_the_sync_plan_group_their_thousands():
    assert words.waiting_answers_text(1200) == "1,200 songs wait for your answer on the To-do page."
    assert words.deferred_checks_text(1200).startswith("1,200 first upgrade checks of your imported music wait ")
    folders = [f"F{n}" for n in range(1204)]
    assert words.login_block_line("not_set_up", "qobuz", folders) == (
        "F0, F1, F2 and 1,201 more aren't read until Qobuz is connected.")


def test_the_heads_and_the_accounts_of_an_outlook_group_their_thousands():
    assert words.section_ticks(1200, 5000, 1100) == "1,200 of 5,000 ticked · 1,100 next sync"
    row = {"service": "youtube", "name": "YouTube Premium", "uses": 1000, "left": 1500, "about": True}
    assert words.service_use(row) == ("YouTube Premium: uses about 1,000 of 1,500 left", "~1,000 of 1,500")
    assert words.service_use({**row, "uses": None}) == (
        "YouTube Premium: 1,500 left today · for tracks Qobuz doesn't have", "1,500 left")


def test_the_day_bar_and_start_group_their_thousands_and_count_one_as_one():
    assert [words.day_segment(part, 1200, 1200, False) for part in ("used", "today", "later", "free")] == [
        "Used 1,200", "Today 1,200", "Later 1,200 · ~1,200 days", "1,200 left"]
    assert words.day_segment("today", 1200, None, True) == "This sync 1,200"
    assert words.day_segment("later", 1200, 1, False) == "Tomorrow 1,200"
    assert words.day_segment("later", 1200, None, False) == "Later 1,200"
    assert words.outlook_waiting(1) == "1 ticked waits for the next sync"
    assert words.outlook_waiting(1200) == "1,200 ticked wait for the next sync"
    assert [words.start_label(n) for n in (0, 1, 1200)] == ["Start sync", "Start sync · 1 track",
                                                             "Start sync · 1,200 tracks"]



def test_an_upgraded_songs_line_finds_the_notes_the_upgrade_writes():
    done = "new file Library/A/x.aiff, lined up with rekordbox; the old one moved to Superseded/x.mp3"
    kept = convert.kept_note(["title", "artist"])
    assert words.upgraded_detail(f"{done}. {kept}", "new_aiff") == kept.removesuffix(".")
    assert words.upgraded_detail(f"{done}. {rbstep.NO_TRACK_NOTE}", "new_aiff") == rbstep.NO_TRACK_NOTE.removesuffix(".")
    assert words.upgraded_detail(done, "placed") is None


@pytest.mark.parametrize("facts,said", [
    ((1, "~5", "min", False, None, None), "1 track · ~5 min"),
    ((1240, "~24", "h", False, None, None), "1,240 tracks · ~24 h"),
    ((2, "1–2", "min", True, None, None), "2 tracks · 1–2 min · downloads start tomorrow"),
    ((0, "0", "min", True, "Nothing to run today · downloads start tomorrow", None),
     "Nothing to run today · downloads start tomorrow"),
    ((0, "0", "min", False, None, "5 playlists · 49 tracks"), "Up to date · 5 playlists · 49 tracks"),
])
def test_the_next_sync_is_one_line(facts, said):
    assert words.next_sync_line(*facts) == said

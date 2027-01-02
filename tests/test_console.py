import io

import pytest

from discjockey.console import ConsolePrinter
from discjockey.events import (
    AccountUsage, ActionFinished, ActionStarted, BatchProgress, Checked, Message, Progress, ReadingPlaylist, Result, SourceChosen,
    StepChanged, Waiting,
)
from discjockey.models import Action, SourceTrack

A = Action("acquire", "t1", "Hard_Bounce", SourceTrack("t1", "Song", ("Artist",), "Al", None, 1, None), (0, 0))


def printer(verbose=False):
    out = io.StringIO()
    return ConsolePrinter(verbose, out), out


def test_action_lines():
    p, out = printer()
    p(ActionStarted(3, 12, A))
    p(ActionFinished(A, Result("new_lossless", "Hard_Bounce", "Artist", "Song", "t1", "Qobuz FLAC · verified lossless",
                               "lossless")))
    text = out.getvalue()
    assert "[3/12] Downloading [Hard_Bounce] Artist - Song\n" in text
    assert "-> LOSSLESS · full spectrum up to 22 kHz (Qobuz FLAC · verified lossless)\n" in text


@pytest.mark.parametrize("result, said", [
    # the badge and the words beside it, as the window's card says them
    (dict(section="new_not_lossless", status="not_lossless", cutoff_hz=16000), "16.0 kHz · audibly lossy"),
    # a lossy file's source, as the window's list of songs says it; not twice where the note or the words say it
    (dict(section="checked", status="not_lossless", cutoff_hz=16000, source="youtube_music"),
     "no better version yet · 16.0 kHz · YT Music · audibly lossy"),
    (dict(section="new_not_lossless", status="not_lossless", cutoff_hz=16000, source="youtube_music",
          note="YouTube Music AAC · 16.0 kHz cutoff"),
     "16.0 kHz · audibly lossy (YouTube Music AAC · 16.0 kHz cutoff)"),
    (dict(section="bought", status="not_lossless", cutoff_hz=16000, source="manual"),
     "bought file added · 16.0 kHz · audibly lossy"),
    (dict(section="errors", error_kind="network"), "NO INTERNET · tried again next run"),
    (dict(section="missing", status="missing", error_kind="not_found"), "NOT FOUND"),
    # and what happened, where the badge only speaks of the quality
    (dict(section="bought", status="lossless"), "bought file added · LOSSLESS · full spectrum up to 22 kHz"),
    (dict(section="redownloaded", status="not_lossless", cutoff_hz=19500),
     "downloaded again · 19.5 kHz · lossy, hard to hear"),
    (dict(section="checked", status="not_lossless", cutoff_hz=16000),
     "no better version yet · 16.0 kHz · audibly lossy"),
])
def test_a_finished_song_says_what_its_card_says(result, said):
    p, out = printer()
    p(ActionFinished(A, Result(folder="Hard_Bounce", artist="Artist", title="Song", track_id="t1", **result)))
    assert out.getvalue() == f"    -> {said}\n"


def test_upgrade_lines_say_better_version_since_it_can_be_a_256_kbps_stream():
    u = Action("upgrade", "t1", "Hard_Bounce", SourceTrack("t1", "Song", ("Artist",), "Al", None, 1, None), (0, 0))
    p, out = printer()
    p(ActionStarted(1, 2, u))
    p(ActionFinished(u, Result("upgrade_ready", "Hard_Bounce", "Artist", "Song", "t1", "lines up")))
    p(ActionStarted(2, 2, u))
    p(ActionFinished(u, Result("checked", "Hard_Bounce", "Artist", "Song", "t1", "")))
    text = out.getvalue()
    assert "[1/2] Looking for a better version [Hard_Bounce] Artist - Song\n" in text
    assert "-> UPGRADE READY · a better version waits for you (lines up)\n" in text
    assert "-> no better version yet\n" in text and "lossless" not in text


def test_progress_and_pauses_overwrite_one_line():
    p, out = printer()
    p(StepChanged("t1", "download"))
    p(Progress("t1", "download", 19_800_000, 31_000_000, "bytes"))
    p(Waiting("between", "Protection pause", 34, 40))
    p(Waiting("between", "Protection pause", 0, 40))
    text = out.getvalue()
    assert "\r    Downloading..." in text and "\r    Downloading · 19.8 of 31.0 MB" in text
    assert "\r    Protection pause: 34 s" in text
    assert "\n" not in text  # nothing scrolls while waiting


def test_a_download_says_the_time_left_and_a_conversion_how_far_through_the_song():
    p, out = printer()
    p(Progress("t1", "download", 3_200_000, 41_000_000, "bytes", "12 s left"))
    assert out.getvalue() == "\r    Downloading · 3.2 of 41.0 MB · 12 s left"
    p, out = printer()
    p(Progress("t1", "convert", 5.0, 192.0, "seconds"))
    assert out.getvalue() == "\r    Converting · 0:05 of 3:12"
    p, out = printer()
    p(Progress("t1", "download", 3_200_000, None, "bytes"))
    assert out.getvalue() == "\r    Downloading · 3.2 MB"


def test_debug_messages_only_when_verbose():
    p, out = printer()
    p(Message("debug", "Qobuz search by ISRC: X -> 3 results"))
    assert out.getvalue() == ""
    p, out = printer(verbose=True)
    p(Message("debug", "Qobuz search by ISRC: X -> 3 results"))
    assert "Qobuz search by ISRC" in out.getvalue()


def test_each_playlist_read_gets_its_line():
    p, out = printer()
    p(Message("info", "Reading your playlists..."))
    p(ReadingPlaylist(1, 2, "Hard_Bounce"))
    p(ReadingPlaylist(2, 2, "Bouncy"))
    assert out.getvalue() == ("Reading your playlists...\n"
                              "Reading your playlists · 1 of 2 · Hard_Bounce\n"
                              "Reading your playlists · 2 of 2 · Bouncy\n")


def test_info_and_warning_messages():
    p, out = printer()
    p(Message("info", "Reading your playlists..."))
    p(Message("warning", "Qobuz is paused for the rest of this run."))
    assert out.getvalue() == "Reading your playlists...\n  ! Qobuz is paused for the rest of this run.\n"


def test_tracks_that_only_wait_for_the_next_run_share_one_line():
    p, out = printer()
    for i in (1, 2, 3):
        p(ActionStarted(i, 3, A))
        p(ActionFinished(A, Result("queued", "Hard_Bounce", "Artist", "Song", "t1", "--limit reached")))
    assert out.getvalue() == "  Further downloads wait for the next run (--limit reached).\n"


def test_a_track_that_waits_after_work_was_shown_keeps_its_own_line():
    p, out = printer()
    p(ActionStarted(1, 3, A))
    p(StepChanged("t1", "search"))
    p(ActionFinished(A, Result("queued", "Hard_Bounce", "Artist", "Song", "t1", "Qobuz limit for today reached")))
    text = out.getvalue()
    assert "[1/3] Downloading [Hard_Bounce] Artist - Song\n" in text
    assert "-> waiting for the next run (Qobuz limit for today reached)\n" in text


def test_a_song_of_the_users_own_is_labelled_your_music():
    own = Action("upgrade", "local:1", "", SourceTrack("1", "Night Drive", ("Example Artist",), "", None, 1, None,
                                                       service="local"), (1, 0))
    p, out = printer()
    p(ActionStarted(1, 1, own))
    p(ActionFinished(own, Result("checked", "", "Example Artist", "Night Drive", "local:1", "")))
    assert "[1/1] Looking for a better version [your music] Example Artist - Night Drive\n" in out.getvalue()


def test_the_upgrade_phase_prints_one_line_per_track_and_none_for_the_end():
    p, out = printer()
    p(BatchProgress(3, 0, 12, "t1", "Artist - Title", "Upgrading", "0 of 12 upgraded"))
    p(BatchProgress(3, 11, 12, "t12", "Other - Song", "Upgrading", "11 of 12 upgraded"))
    p(BatchProgress(3, 12, 12, None, None, "Upgrading", "12 of 12 upgraded"))
    assert out.getvalue() == "Upgrading 1 of 12: Artist - Title\nUpgrading 12 of 12: Other - Song\n"


def test_a_batch_prints_in_its_own_words():
    p, out = printer()
    p(BatchProgress(3, 0, 2, "t1", "Artist - Title", "Making AIFF", "0 of 2 made AIFF"))
    p(BatchProgress(0, 1, 2, "t2", "Other - Song", "Adding as new tracks", "1 of 2 added as new"))
    assert out.getvalue() == "Making AIFF 1 of 2: Artist - Title\nAdding as new tracks 2 of 2: Other - Song\n"


def test_a_song_keeps_its_source_its_length_check_and_the_count_as_lines():
    p, out = printer()
    p(AccountUsage("qobuz", 12, 60))  # a sync's start: before the first song, so at the margin
    p(ActionStarted(1, 1, A))
    p(SourceChosen("t1", "qobuz", "exact", "Song", 192.0))
    p(StepChanged("t1", "download"))
    p(AccountUsage("qobuz", 13, 60))
    p(Checked("t1", 192.0, 192.0, "flac", True))
    p(ActionFinished(A, Result("new_lossless", "Hard_Bounce", "Artist", "Song", "t1", "", "lossless")))
    lines = [line.split("\r")[-1] for line in out.getvalue().split("\n")]
    assert lines == ["Qobuz 12 of 60 today", "[1/1] Downloading [Hard_Bounce] Artist - Song",
                     "    Qobuz · exact Qobuz track", "    Qobuz 13 of 60 today",
                     "    Length matches (3:12 = playlist 3:12)",
                     "    -> LOSSLESS · full spectrum up to 22 kHz", ""]


def test_a_length_that_differs_is_a_warning_and_an_unknown_one_prints_nothing():
    p, out = printer()
    p(Checked("t1", 192.0, 0.0, "flac", False))
    assert out.getvalue() == ""
    p(Checked("t1", 192.0, 268.0, "flac", False))
    assert out.getvalue() == "  ! Length differs (3:12, playlist 4:28)\n"


def test_a_song_s_header_says_the_run_s_time_left_while_downloads_are_left():
    p, out = printer()
    p(ActionStarted(1, 2, A, downloads_left=22))
    p(StepChanged("t1", "download"))
    p(ActionStarted(2, 2, A))
    p(StepChanged("t1", "download"))
    lines = [line.split("\r")[-1] for line in out.getvalue().split("\n")]
    assert "[1/2] Downloading [Hard_Bounce] Artist - Song · ~25 min left" in lines
    assert "[2/2] Downloading [Hard_Bounce] Artist - Song" in lines

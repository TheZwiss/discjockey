import threading

import pytest

from discjockey.events import (IMPORT_PHASES, BatchProgress, Cancelled, CancelToken, ImportProgress, Progress,
                               StepChanged, Tracker, error_kind, null_tracker)
from discjockey.hub import jobs


def test_cancelled_is_not_swallowed_by_except_exception():
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        try:
            token.check()
        except Exception:  # how the executor guards single actions
            pytest.fail("Cancelled must pass through 'except Exception'")


def test_token_can_be_set_from_another_thread():
    token = CancelToken()
    t = threading.Thread(target=token.cancel)
    t.start()
    t.join()
    assert token.cancelled


def test_tracker_reports_steps_and_throttles_progress():
    events, clock = [], [0.0]
    tracker = Tracker(events.append, CancelToken(), "t1", min_interval=0.25, clock=lambda: clock[0])
    tracker.step("download")
    tracker.progress(1, 100, "bytes")
    clock[0] = 0.1
    tracker.progress(2, 100, "bytes")  # too soon, dropped
    clock[0] = 0.4
    tracker.progress(50, 100, "bytes")
    tracker.progress(100, 100, "bytes")  # the final value is always shown
    assert events[0] == StepChanged("t1", "download")
    assert [e.done for e in events if isinstance(e, Progress)] == [1, 50, 100]
    assert all(e.step == "download" for e in events if isinstance(e, Progress))


def test_progress_words_the_amount_and_the_share_itself():
    assert (Progress("t1", "download", 3_200_000, 41_000_000, "bytes").text,
            Progress("t1", "convert", 12.004, 12.0, "seconds").share,
            Progress("t1", "download", 5, None, "bytes").share) == ("3.2 of 41.0 MB", 1.0, None)
    assert Progress("t1", "download", 1, 2, "bytes").left_text is None


def test_a_batch_has_its_share_and_an_empty_one_none():
    assert BatchProgress(1, 2, 8, "t1", "A – B", "Upgrading", "2 of 8 upgraded").share == 0.25
    assert BatchProgress(1, 0, 0, None, None, "Upgrading", "0 of 0 upgraded").share is None


def downloading(clock, events, min_interval=0.25):
    tracker = Tracker(events.append, CancelToken(), "t1", min_interval=min_interval, clock=lambda: clock[0])
    tracker.step("download")
    return tracker


def lefts(events):
    return [e.left_text for e in events if isinstance(e, Progress)]


def samples(tracker, clock, *parts, total=4000, unit="bytes"):
    for done in parts:
        clock[0] += 1.0
        tracker.progress(done, total, unit)


def test_the_time_left_comes_from_two_samples_and_goes_at_the_end():
    events, clock = [], [0.0]
    samples(downloading(clock, events), clock, 1000, 2000, 3000, 4000)
    assert lefts(events) == [None, "2 s left", "1 s left", None]


def test_the_rate_is_smoothed_by_the_newest_sample():
    events, clock = [], [0.0]
    # 1000 a second, then 2000: 0.3 * 2000 + 0.7 * 1000 = 1300 a second, 10000 - 3000 to go
    samples(downloading(clock, events), clock, 0, 1000, 3000, total=10_000)
    assert lefts(events) == [None, "9 s left", "6 s left"]


def test_a_second_download_of_the_song_starts_without_the_first_ones_rate():
    events, clock = [], [0.0]
    tracker = downloading(clock, events)
    samples(tracker, clock, 1000, 2000)
    tracker.step("download")
    samples(tracker, clock, 1000, 2000)
    assert lefts(events) == [None, "2 s left", None, "2 s left"]


def test_less_done_than_before_is_a_download_that_started_over():
    events, clock = [], [0.0]
    samples(downloading(clock, events), clock, 1000, 2000, 500, 1500)
    assert lefts(events) == [None, "2 s left", None, "3 s left"]


@pytest.mark.parametrize("total,unit", [(None, "bytes"), (0, "bytes"), (4000, "seconds")])
def test_no_time_left_without_a_size_or_for_a_conversion(total, unit):
    events, clock = [], [0.0]
    samples(downloading(clock, events), clock, 1000, 2000, 3000, total=total, unit=unit)
    assert lefts(events) == [None, None, None]


def test_no_time_left_while_nothing_arrives_or_no_time_passes():
    events, clock = [], [0.0]
    tracker = downloading(clock, events, min_interval=0)
    tracker.progress(1000, 4000, "bytes")
    tracker.progress(2000, 4000, "bytes")  # the same instant: no rate
    samples(tracker, clock, 2000)  # a second without a byte: a rate of 0
    assert lefts(events) == [None, None, None]


def test_a_size_of_0_is_no_end_and_is_throttled_like_an_unknown_one():
    events, clock = [], [0.0]
    tracker = downloading(clock, events)
    tracker.progress(10, 0, "bytes")
    tracker.progress(20, 0, "bytes")
    assert len(lefts(events)) == 1


def test_tracker_stops_on_cancel():
    token = CancelToken()
    tracker = Tracker(lambda e: None, token, "t1")
    token.cancel()
    with pytest.raises(Cancelled):
        tracker.progress(1, 2, "bytes")
    with pytest.raises(Cancelled):
        tracker.step("convert")


def test_null_tracker_never_stops():
    tracker = null_tracker()
    tracker.step("search")
    tracker.progress(1, None, "bytes")


@pytest.mark.parametrize("errors,kind", [
    (["Qobuz search by ISRC failed: Cannot connect to host www.qobuz.com:443 ssl:default "
      "[nodename nor servname provided, or not known]"], "network"),
    (["Download from qobuz (1) failed: download failed (HTTPSConnectionPool(host='x'): Max retries exceeded)"],
     "network"),
    (["YouTube Music search failed: ERROR: Unable to download webpage: <urlopen error [Errno 8] nodename>"],
     "network"),
    (["Qobuz search by name failed: Qobuz did not answer within 30 seconds"], "network"),
    (["Download from qobuz (1) failed: Qobuz only offers a 30-second preview of this track."], "qobuz"),
    (["Could not convert the youtube file: Invalid data found when processing input"], "other"),
    ([], "other"),
])
def test_error_kind(errors, kind):
    assert error_kind(errors) == kind


def test_token_sleep_wakes_up_on_stop():
    import time
    token = CancelToken()
    threading.Timer(0.1, token.cancel).start()
    started = time.monotonic()
    with pytest.raises(Cancelled):
        token.sleep(30)
    assert time.monotonic() - started < 1


def test_token_sleep_waits_without_stop():
    import time
    token = CancelToken()
    started = time.monotonic()
    token.sleep(0.05)
    assert time.monotonic() - started >= 0.04


def test_import_progress_is_a_hub_event_with_its_phases():
    assert ImportProgress in jobs.EVENT_TYPES
    assert IMPORT_PHASES == ("scan", "facts", "tags", "sound", "link")
    assert jobs.event_dict(ImportProgress("sound", 3, 10, 1, "Checking the sound · 3 of 10", 0.3)) == {
        "type": "ImportProgress", "phase": "sound", "done": 3, "total": 10, "unreadable": 1,
        "text": "Checking the sound · 3 of 10", "share": 0.3}
